"""Append-only SQLite storage with WAL mode and a single dedicated writer thread."""

from __future__ import annotations

import json
import logging
import queue
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger("buildpulse.storage")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS telemetry (
 id INTEGER PRIMARY KEY, node_id TEXT, seq INTEGER, ts INTEGER,
 recv_ts REAL, uptime_ms INTEGER,
 rain_raw INTEGER, soil_raw INTEGER, water_raw INTEGER, mq2_raw INTEGER,
 temp_c REAL, humidity REAL, tilt_x_deg REAL, tilt_y_deg REAL, vib_g REAL,
 piezo_peak INTEGER, piezo_bursts INTEGER,
 ok_json TEXT, mode TEXT, local_alert INTEGER, fw TEXT, raw_json TEXT);
CREATE INDEX IF NOT EXISTS idx_telemetry_recv ON telemetry(recv_ts);
CREATE TABLE IF NOT EXISTS vision (
 id INTEGER PRIMARY KEY, recv_ts REAL, ts INTEGER, dot_found INTEGER,
 dx_mm REAL, dy_mm REAL, confidence REAL, tilt_est_deg REAL);
CREATE TABLE IF NOT EXISTS baselines (
 id INTEGER PRIMARY KEY, node_id TEXT, ts INTEGER, stable INTEGER,
 n_samples INTEGER, fw TEXT, data_json TEXT);
CREATE TABLE IF NOT EXISTS risk_events (
 id INTEGER PRIMARY KEY, recv_ts REAL, risk_index REAL, level TEXT,
 confidence REAL, contributions_json TEXT, rules_fired_json TEXT, ml_json TEXT);
CREATE TABLE IF NOT EXISTS alerts (
 id INTEGER PRIMARY KEY, ts REAL, level TEXT, title TEXT,
 channels_json TEXT, result_json TEXT);
CREATE TABLE IF NOT EXISTS commands (
 id INTEGER PRIMARY KEY, ts REAL, cmd_json TEXT, ack_json TEXT);
CREATE TABLE IF NOT EXISTS labels (
 id INTEGER PRIMARY KEY, session_id TEXT, start_ts REAL, end_ts REAL,
 label TEXT, notes TEXT);
CREATE TABLE IF NOT EXISTS rejected (
 id INTEGER PRIMARY KEY, recv_ts REAL, topic TEXT, reason TEXT, payload TEXT);
"""

_TELEMETRY_SQL = """
INSERT INTO telemetry (
 node_id, seq, ts, recv_ts, uptime_ms,
 rain_raw, soil_raw, water_raw, mq2_raw,
 temp_c, humidity, tilt_x_deg, tilt_y_deg, vib_g,
 piezo_peak, piezo_bursts, ok_json, mode, local_alert, fw, raw_json
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

_VISION_SQL = """
INSERT INTO vision (recv_ts, ts, dot_found, dx_mm, dy_mm, confidence, tilt_est_deg)
VALUES (?, ?, ?, ?, ?, ?, ?)
"""

_BASELINE_SQL = """
INSERT INTO baselines (node_id, ts, stable, n_samples, fw, data_json)
VALUES (?, ?, ?, ?, ?, ?)
"""

_REJECTED_SQL = """
INSERT INTO rejected (recv_ts, topic, reason, payload)
VALUES (?, ?, ?, ?)
"""

_RISK_EVENT_SQL = """
INSERT INTO risk_events (
 recv_ts, risk_index, level, confidence, contributions_json, rules_fired_json, ml_json
) VALUES (?, ?, ?, ?, ?, ?, ?)
"""

_COMMAND_SQL = """
INSERT INTO commands (ts, cmd_json, ack_json)
VALUES (?, ?, ?)
"""

_ALERT_SQL = """
INSERT INTO alerts (ts, level, title, channels_json, result_json)
VALUES (?, ?, ?, ?, ?)
"""

_LABEL_SQL = """
INSERT INTO labels (session_id, start_ts, end_ts, label, notes)
VALUES (?, ?, ?, ?, ?)
"""

_COMMAND_ACK_UPDATE_SQL = """
UPDATE commands
SET ack_json = ?
WHERE id = (
 SELECT id FROM commands WHERE json_extract(cmd_json, '$.id') = ? ORDER BY id DESC LIMIT 1
)
"""


class TransactionTimeoutError(TimeoutError):
    """Raised when a StorageManager transaction times out with an explicit outcome state."""

    def __init__(self, message: str, *, outcome: str) -> None:
        super().__init__(message)
        self.outcome = outcome  # "cancelled" | "aborted" | "unknown"


class _TxRequest:
    def __init__(self, fn: Callable[[sqlite3.Connection], Any]) -> None:
        self.fn = fn
        self.done = threading.Event()
        self._lock = threading.Lock()
        self.state: str = "pending"
        self.result: Any = None
        self.error: BaseException | None = None


class StorageManager:
    """Single-writer-thread SQLite storage manager using WAL mode."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._queue: queue.Queue[tuple[str, tuple[Any, ...]] | threading.Event | _TxRequest | None] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._started = False
        self._startup_error: BaseException | None = None
        self.writer_pragmas: dict[str, Any] = {}
        self.write_errors: int = 0
        self.last_write_error: str | None = None

    def is_alive(self) -> bool:
        """Return True iff the writer thread is started and alive."""
        return bool(self._started and self._thread is not None and self._thread.is_alive())

    def start(self, startup_timeout_s: float = 10.0) -> None:
        """Create database schema and start the single writer thread."""
        if self._started:
            return
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._ready.clear()
        self._startup_error = None
        self._thread = threading.Thread(target=self._writer_loop, name="sqlite-writer", daemon=True)
        self._thread.start()
        if not self._ready.wait(timeout=startup_timeout_s):
            self._started = False
            raise TimeoutError(f"StorageManager writer thread failed to initialize within {startup_timeout_s}s")
        if self._startup_error is not None:
            self._thread.join(timeout=1.0)
            self._thread = None
            self._started = False
            raise self._startup_error
        if not self._thread.is_alive():
            self._thread = None
            self._started = False
            raise RuntimeError("StorageManager writer thread exited unexpectedly during startup")
        self._started = True

    def stop(self) -> None:
        """Flush pending writes and stop the writer thread cleanly."""
        if not self._started or self._thread is None:
            return
        self._queue.put(None)
        self._thread.join(timeout=5.0)
        self._thread = None
        self._started = False

    def flush(self, timeout: float = 5.0) -> bool:
        """Block until all currently queued writes have committed; False on timeout or dead writer."""
        if not self._started:
            return True
        if self._thread is None or not self._thread.is_alive():
            return False
        done = threading.Event()
        self._queue.put(done)
        return done.wait(timeout=timeout)

    def enqueue_telemetry(self, packet: dict[str, Any], recv_ts: float, raw_json: str) -> None:
        """Queue an append-only telemetry row."""
        params = (
            packet["node_id"],
            int(packet["seq"]),
            int(packet["ts"]),
            float(recv_ts),
            int(packet["uptime_ms"]),
            packet.get("rain_raw"),
            packet.get("soil_raw"),
            packet.get("water_raw"),
            packet.get("mq2_raw"),
            packet.get("temp_c"),
            packet.get("humidity"),
            packet.get("tilt_x_deg"),
            packet.get("tilt_y_deg"),
            packet.get("vib_g"),
            packet.get("piezo_peak"),
            packet.get("piezo_bursts"),
            json.dumps(packet["ok"], separators=(",", ":")),
            packet["mode"],
            1 if packet["local_alert"] else 0,
            packet["fw"],
            raw_json,
        )
        self._queue.put((_TELEMETRY_SQL, params))

    def enqueue_vision(self, packet: dict[str, Any], recv_ts: float) -> None:
        """Queue a vision message row."""
        params = (
            float(recv_ts),
            int(packet["ts"]),
            1 if packet["dot_found"] else 0,
            packet.get("dx_mm"),
            packet.get("dy_mm"),
            float(packet["confidence"]),
            packet.get("tilt_est_deg"),
        )
        self._queue.put((_VISION_SQL, params))

    def enqueue_baseline(self, packet: dict[str, Any], data_json: str) -> None:
        """Queue a baseline message row."""
        params = (
            packet["node_id"],
            int(packet["ts"]),
            1 if packet["stable"] else 0,
            int(packet["n_samples"]),
            packet["fw"],
            data_json,
        )
        self._queue.put((_BASELINE_SQL, params))

    def enqueue_rejected(self, recv_ts: float, topic: str, reason: str, payload: str) -> None:
        """Queue a rejected payload row."""
        self._queue.put((_REJECTED_SQL, (float(recv_ts), topic, reason, payload)))

    def enqueue_risk_event(
        self,
        recv_ts: float,
        risk_index: float | None,
        level: str,
        confidence: float,
        contributions: list[dict[str, Any]],
        rules_fired: list[dict[str, str]],
        ml_output: dict[str, Any] | None = None,
    ) -> None:
        """Queue an explainable risk evaluation row into risk_events."""
        params = (
            float(recv_ts),
            risk_index,
            level,
            float(confidence),
            json.dumps(contributions, separators=(",", ":")),
            json.dumps(rules_fired, separators=(",", ":")),
            json.dumps(ml_output, separators=(",", ":")) if ml_output is not None else None,
        )
        self._queue.put((_RISK_EVENT_SQL, params))

    def enqueue_command(self, ts: float, cmd_json: str, ack_json: str | None) -> None:
        """Queue a sent command and its ack (or None on timeout)."""
        self._queue.put((_COMMAND_SQL, (float(ts), cmd_json, ack_json)))

    def enqueue_alert(self, ts: float, level: str, title: str, channels: dict[str, Any], details: str) -> None:
        """Queue an alert notification record."""
        self._queue.put((
            _ALERT_SQL,
            (float(ts), level, title, json.dumps(channels, separators=(",", ":")), json.dumps({"details": details}, separators=(",", ":"))),
        ))

    def enqueue_label_session(
        self,
        session_id: str,
        start_ts: float,
        end_ts: float,
        label: str,
        notes: str = "",
    ) -> None:
        """Queue a session label/replay marker row."""
        self._queue.put((_LABEL_SQL, (session_id, float(start_ts), float(end_ts), label, notes)))

    def latest_alert_level(self) -> str | None:
        """Return the most recently persisted alert level, or None if alerts is empty."""
        try:
            rows = self.query("SELECT level FROM alerts ORDER BY id DESC LIMIT 1")
            return str(rows[0]["level"]) if rows else None
        except sqlite3.Error:
            return None

    def update_command_ack(self, cmd_id: str, ack_json: str) -> None:
        """Update the stored ack_json for a previously timed-out command ID."""
        self._queue.put((_COMMAND_ACK_UPDATE_SQL, (ack_json, cmd_id)))

    def max_command_id_num(self, prefix: str) -> int | None:
        """Return the highest numeric command ID suffix stored in commands, if any."""
        rows = self.query("SELECT json_extract(cmd_json, '$.id') AS cmd_id FROM commands")
        nums: list[int] = []
        for row in rows:
            cid = row["cmd_id"]
            if isinstance(cid, str) and cid.startswith(prefix):
                suffix = cid[len(prefix):]
                if suffix.isdigit():
                    nums.append(int(suffix))
        return max(nums) if nums else None

    def run_transaction(self, fn: Callable[[sqlite3.Connection], Any], timeout: float = 30.0) -> Any:
        """Execute `fn(conn)` atomically inside BEGIN IMMEDIATE on the writer thread."""
        if not self._started:
            raise RuntimeError("StorageManager must be started before running transactions")
        if self._thread is None or not self._thread.is_alive():
            raise RuntimeError("StorageManager writer thread is dead")
        req = _TxRequest(fn)
        self._queue.put(req)
        if not req.done.wait(timeout=timeout):
            with req._lock:
                cur_state = req.state
                if cur_state == "pending":
                    req.state = "cancelled"
                    raise TransactionTimeoutError(
                        f"SQLite transaction timed out after {timeout}s (cancelled before execution)",
                        outcome="cancelled",
                    )
                if cur_state == "running":
                    req.state = "abort_requested"
                    raise TransactionTimeoutError(
                        f"SQLite transaction timed out during execution after {timeout}s (rollback requested)",
                        outcome="aborted",
                    )
                if cur_state == "committing":
                    raise TransactionTimeoutError(
                        f"SQLite transaction timed out during commit after {timeout}s (outcome unknown)",
                        outcome="unknown",
                    )
                if cur_state == "committed":
                    return req.result
                if req.error is not None:
                    raise req.error
                raise TransactionTimeoutError(
                    f"SQLite transaction timed out after {timeout}s",
                    outcome="unknown",
                )
        if req.error is not None:
            raise req.error
        return req.result

    def query(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        """Execute a read query on a short-lived WAL connection."""
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA busy_timeout=5000;")
            return conn.execute(sql, params).fetchall()
        finally:
            conn.close()

    def _writer_loop(self) -> None:
        conn: sqlite3.Connection | None = None
        try:
            try:
                conn = sqlite3.connect(self.db_path, timeout=10.0)
                conn.execute("PRAGMA busy_timeout=5000;")
                for attempt in range(25):
                    try:
                        mode = str(conn.execute("PRAGMA journal_mode;").fetchone()[0]).lower()
                        if mode != "wal":
                            conn.execute("PRAGMA journal_mode=WAL;")
                        conn.execute("PRAGMA synchronous=NORMAL;")
                        self.writer_pragmas = {
                            "journal_mode": conn.execute("PRAGMA journal_mode;").fetchone()[0],
                            "synchronous": conn.execute("PRAGMA synchronous;").fetchone()[0],
                        }
                        conn.executescript(SCHEMA_SQL)
                        conn.commit()
                        break
                    except sqlite3.OperationalError as exc:
                        if ("locked" in str(exc).lower() or "busy" in str(exc).lower()) and attempt < 24:
                            time.sleep(0.02)
                            continue
                        raise
            except BaseException as exc:  # noqa: BLE001
                self._startup_error = exc
                return
            finally:
                self._ready.set()

            while True:
                item = self._queue.get()
                if item is None:
                    break
                if isinstance(item, threading.Event):
                    conn.commit()
                    item.set()
                    continue
                if isinstance(item, _TxRequest):
                    with item._lock:
                        if item.state == "cancelled":
                            item.done.set()
                            continue
                        item.state = "running"
                    try:
                        conn.execute("BEGIN IMMEDIATE;")
                        result = item.fn(conn)
                        should_commit = True
                        with item._lock:
                            if item.state == "abort_requested":
                                should_commit = False
                            else:
                                item.state = "committing"
                        if not should_commit:
                            conn.rollback()
                            with item._lock:
                                item.state = "rolled_back"
                            continue
                        conn.commit()
                        item.result = result
                        with item._lock:
                            item.state = "committed"
                    except BaseException as exc:  # noqa: BLE001
                        try:
                            conn.rollback()
                        except sqlite3.Error:
                            pass
                        self.write_errors += 1
                        self.last_write_error = str(exc)
                        item.error = exc
                        with item._lock:
                            item.state = "rolled_back"
                    finally:
                        item.done.set()
                    continue
                sql, params = item
                try:
                    conn.execute(sql, params)
                    conn.commit()
                except sqlite3.Error as exc:
                    self.write_errors += 1
                    self.last_write_error = str(exc)
                    logger.error("SQLite write error: %s", exc)
        finally:
            if conn is not None:
                conn.close()
