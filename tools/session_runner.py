"""BuildPulse FF-180 Guided Session Runner.

Wraps tools/logger.py (SessionLogger) to guide an operator step by step through
tools/session_protocol.yaml while keeping the serial port open once across the
entire run (with DTR/RTS disabled so the ESP32 is not reset between steps).
"""

from __future__ import annotations

import argparse
import json
import math
import queue
import statistics
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import serial
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.logger import DEFAULT_OK_KEYS, SessionLogger  # noqa: E402
from tools.session_check import is_valid_label  # noqa: E402

DEFAULT_PROTOCOL_PATH = REPO_ROOT / "tools" / "session_protocol.yaml"
DEFAULT_OUT_DIR = REPO_ROOT / "data" / "sessions"


def load_protocol(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Load protocol defaults and steps from YAML."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    defaults = dict(data.get("defaults") or {})
    steps = list(data.get("steps") or [])
    return defaults, steps


def _median_and_mad(values: list[float]) -> tuple[float, float]:
    med = statistics.median(values)
    mad = statistics.median([abs(v - med) for v in values])
    return med, mad


def is_within_baseline(
    baseline_values: list[float],
    recent_values: list[float],
    mad_k: float = 3.0,
) -> bool:
    """Return True if median of recent_values is within mad_k * MAD of baseline."""
    if not baseline_values or not recent_values:
        return False
    base_med, base_mad = _median_and_mad(baseline_values)
    recent_med = statistics.median(recent_values)
    tol = max(mad_k * base_mad, 1e-6)
    return abs(recent_med - base_med) <= tol


def rename_as_aborted(csv_path: Path, json_path: Path) -> tuple[Path, Path]:
    """Rename a failed/redone attempt's CSV and JSON with an '_aborted' suffix."""
    aborted_csv = csv_path.with_name(f"{csv_path.stem}_aborted{csv_path.suffix}")
    aborted_json = json_path.with_name(f"{json_path.stem}_aborted{json_path.suffix}")
    idx = 1
    while aborted_csv.exists() or aborted_json.exists():
        aborted_csv = csv_path.with_name(f"{csv_path.stem}_aborted_{idx}{csv_path.suffix}")
        aborted_json = json_path.with_name(f"{json_path.stem}_aborted_{idx}{json_path.suffix}")
        idx += 1

    if csv_path.exists():
        csv_path.rename(aborted_csv)
    if json_path.exists():
        json_path.rename(aborted_json)
    return aborted_csv, aborted_json


class SafeSessionRecorder:
    """Manages one SessionLogger attempt with safety checks and sidecar metadata."""

    def __init__(
        self,
        out_dir: Path,
        operator: str,
        mode: str,
        initial_label: str,
        session_id: str | None = None,
        hardware_state: str = "bench_test",
        notes: str = "",
        clock: Callable[[], float] = time.time,
    ) -> None:
        if not is_valid_label(initial_label):
            raise ValueError(f"Unknown label: {initial_label!r}")

        now = datetime.now()
        self.date_str = now.strftime("%Y-%m-%d")
        self.session_id = session_id or now.strftime("%H%M%S_%f")[:13]
        base_name = f"{self.date_str}_{self.session_id}"
        out_dir.mkdir(parents=True, exist_ok=True)
        self.csv_path = out_dir / f"{base_name}.csv"
        self.json_path = out_dir / f"{base_name}.json"

        if self.csv_path.exists() or self.json_path.exists():
            raise FileExistsError(f"Session file already exists: {self.csv_path}")

        self.operator = operator
        self.mode = mode
        self.hardware_state = hardware_state
        self.notes = notes
        self.clock = clock
        self.started_at = now.isoformat(timespec="seconds")
        self.logger = SessionLogger(
            csv_path=self.csv_path,
            session_id=self.session_id,
            initial_label=initial_label,
        )
        self.label_changes: list[dict[str, Any]] = [
            {"ts": round(self.clock(), 3), "label": initial_label}
        ]
        self.latest_packet: dict[str, Any] | None = None
        self.samples: list[tuple[float, dict[str, Any]]] = []
        self._sensors_false: set[str] = set()
        self._lock = threading.Lock()
        self._write_metadata(ended_at=None)

    def set_label(self, new_label: str) -> None:
        if not is_valid_label(new_label):
            raise ValueError(f"Unknown label: {new_label!r}")
        self.logger.set_label(new_label)
        with self._lock:
            self.label_changes.append({"ts": round(self.clock(), 3), "label": new_label})

    def process_line(self, raw_line: str, mono_ts: float | None = None) -> bool:
        text = raw_line.strip()
        if not text:
            return False
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return self.logger.process_line(raw_line)

        if not isinstance(data, dict):
            return False
        if data.get("seq") is None or data.get("ts") is None:
            with self._lock:
                self.logger.skipped_count += 1
            return False

        # Normalize fixed ok keys before passing to SessionLogger so columns never drift
        raw_ok = data.get("ok")
        norm_ok: dict[str, Any] = {}
        if isinstance(raw_ok, dict):
            for key in DEFAULT_OK_KEYS:
                val = raw_ok.get(key)
                norm_ok[key] = val
                if val is False:
                    with self._lock:
                        self._sensors_false.add(key)
        else:
            for key in DEFAULT_OK_KEYS:
                norm_ok[key] = None
        data["ok"] = norm_ok

        # Ensure exclusive create ("x") before SessionLogger opens CSV
        with self.logger._lock:
            if self.logger._writer is None and self.csv_path.exists():
                raise FileExistsError(f"Refusing to overwrite existing CSV: {self.csv_path}")

        saved = self.logger.process_line(json.dumps(data))
        if saved:
            t_mono = time.monotonic() if mono_ts is None else mono_ts
            with self._lock:
                self.latest_packet = data
                self.samples.append((t_mono, data))
        return saved

    def get_latest_ok(self) -> dict[str, Any]:
        with self._lock:
            if self.latest_packet and isinstance(self.latest_packet.get("ok"), dict):
                return dict(self.latest_packet["ok"])
            return {}

    def get_column_values(self, col: str, since_mono: float, until_mono: float | None = None) -> list[float]:
        vals: list[float] = []
        with self._lock:
            for t, pkt in self.samples:
                if t < since_mono:
                    continue
                if until_mono is not None and t > until_mono:
                    continue
                v = pkt.get(col)
                if isinstance(v, (int, float)) and not math.isnan(float(v)):
                    vals.append(float(v))
        return vals

    def close(self, aborted: bool = False) -> tuple[Path, Path]:
        self.logger.close()
        ended_at = datetime.now().isoformat(timespec="seconds")
        self._write_metadata(ended_at=ended_at, aborted=aborted)
        if aborted:
            self.csv_path, self.json_path = rename_as_aborted(self.csv_path, self.json_path)
        return self.csv_path, self.json_path

    def _write_metadata(self, ended_at: str | None, aborted: bool = False) -> None:
        saved, skipped, last_label = self.logger.get_stats()
        with self._lock:
            changes = list(self.label_changes)
            missing = sorted(self._sensors_false)
        meta: dict[str, Any] = {
            "operator": self.operator,
            "date": self.date_str,
            "session_id": self.session_id,
            "mode": self.mode,
            "hardware_state": self.hardware_state,
            "notes": self.notes,
            "csv_file": self.csv_path.name,
            "started_at": self.started_at,
            "data_source": "real",
            "sensors_missing": missing,
            "label_changes": changes,
            "aborted": aborted,
        }
        if ended_at is not None:
            meta["ended_at"] = ended_at
            meta["saved_rows"] = saved
            meta["skipped_lines"] = skipped
            meta["last_label"] = last_label
        self.json_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")


class SerialSource:
    """Single-open serial reader with DTR/RTS kept low to avoid resetting ESP32."""

    def __init__(self, port: str, baud: int = 115200) -> None:
        self.port = port
        self.baud = baud
        self._ser = serial.Serial()
        self._ser.port = port
        self._ser.baudrate = baud
        self._ser.timeout = 0.5
        self._ser.dsrdtr = False
        self._ser.rtscts = False
        self._ser.open()
        self._ser.dtr = False
        self._ser.rts = False

    def readline(self) -> str:
        raw = self._ser.readline()
        if not raw:
            return ""
        return raw.decode("utf-8", errors="replace")

    def close(self) -> None:
        if self._ser.is_open:
            self._ser.close()


class FileLineSource:
    """Offline JSON-lines source for tests/dry-runs."""

    def __init__(self, lines: list[str], delay_s: float = 0.0) -> None:
        self._lines = list(lines)
        self._idx = 0
        self._delay_s = delay_s

    def readline(self) -> str:
        if self._idx >= len(self._lines):
            time.sleep(0.05)
            return ""
        if self._delay_s > 0:
            time.sleep(self._delay_s)
        line = self._lines[self._idx]
        self._idx += 1
        return line

    def close(self) -> None:
        pass


def check_step_safety(
    step: dict[str, Any],
    latest_ok: dict[str, Any],
    prompt_fn: Callable[[str], str],
    out_fn: Callable[[str], None],
) -> tuple[bool, str]:
    """Verify live sensor ok flags and operator safety confirmations before a step."""
    requires_ok = list(step.get("requires_ok") or [])
    for sensor in requires_ok:
        if latest_ok.get(sensor) is not True:
            return False, f"Refusing step '{step['name']}': ok_{sensor} is not True in live packets ({latest_ok.get(sensor)!r})."

    safety = step.get("safety_confirm")
    if safety == "gas":
        ans = prompt_fn(
            "GAS SAFETY CHECK: Type YES to confirm a well-ventilated area with NO flame or spark: "
        ).strip()
        if ans != "YES":
            return False, f"Refusing gas step '{step['name']}': operator did not type YES."
    elif safety == "piezo":
        ans = prompt_fn(
            "PIEZO SAFETY CHECK: Type YES to confirm piezo electrical protection is installed: "
        ).strip()
        if ans.upper() != "YES":
            return False, f"Refusing piezo step '{step['name']}': protection not confirmed."

    return True, ""


def run_protocol(
    source: Any,
    defaults: dict[str, Any],
    steps: list[dict[str, Any]],
    out_dir: Path,
    operator: str,
    mode: str,
    only_steps: set[str] | None = None,
    prompt_fn: Callable[[str], str] = input,
    out_fn: Callable[[str], None] = print,
    sleep_fn: Callable[[float], None] = time.sleep,
    mono_fn: Callable[[], float] = time.monotonic,
    nonblocking_cmd_queue: queue.Queue[str] | None = None,
) -> dict[str, Any]:
    """Execute the guided recording protocol over a single open serial/line source."""
    active_recorder: list[SafeSessionRecorder | None] = [None]
    stop_reader = threading.Event()
    rec_lock = threading.Lock()

    def reader_worker() -> None:
        while not stop_reader.is_set():
            line = source.readline()
            if not line:
                continue
            with rec_lock:
                rec = active_recorder[0]
            if rec is not None:
                rec.process_line(line, mono_ts=mono_fn())

    reader_thread = threading.Thread(target=reader_worker, daemon=True)
    reader_thread.start()

    # Wait briefly for a live packet so safety checks know ok_mq2 / ok_mpu
    latest_ok_cache: dict[str, Any] = {}
    summary_sessions: list[dict[str, Any]] = []
    aborted_sessions: list[dict[str, Any]] = []
    skipped_steps: list[str] = []
    quit_early = False

    def poll_cmd() -> str | None:
        if nonblocking_cmd_queue is None:
            return None
        try:
            return nonblocking_cmd_queue.get_nowait().strip().lower()
        except queue.Empty:
            return None

    try:
        selected_steps = [s for s in steps if not only_steps or s["name"] in only_steps]
        for step in selected_steps:
            step_name = step["name"]
            step_label = step["label"]
            pre_wait_s = float(step.get("pre_wait_s", defaults.get("pre_wait_s", 5)))
            stimulus_s = float(step.get("stimulus_s", defaults.get("stimulus_s", 60)))
            recovery_max_s = float(step.get("recovery_max_s", defaults.get("recovery_max_s", 180)))
            settle_window_s = float(step.get("settle_window_s", defaults.get("settle_window_s", 20)))
            settle_hold_s = float(step.get("settle_hold_s", defaults.get("settle_hold_s", 20)))
            mad_k = float(step.get("settle_mad_k", defaults.get("settle_mad_k", 3.0)))
            watch_cols = list(step.get("watch_columns") or [])

            while True:
                out_fn("=" * 68)
                out_fn(f"STEP: {step_name} (label={step_label})")
                out_fn(f"Instruction: {step['instruction']}")
                out_fn(f"Sensors: {', '.join(step.get('sensors', []))}")

                ans = prompt_fn(
                    "Press Enter when READY (n = skip step, q = quit): "
                ).strip().lower()
                if ans == "q":
                    quit_early = True
                    break
                if ans == "n":
                    skipped_steps.append(step_name)
                    out_fn(f"[skip] Skipped step '{step_name}'.")
                    break

                # Open a fresh session recorder (CSV + sidecar) BEFORE safety/pre-wait if needed,
                # or probe live ok flags from any incoming packet first if cache is empty.
                rec = SafeSessionRecorder(
                    out_dir=out_dir,
                    operator=operator,
                    mode=mode,
                    initial_label=step_label,
                    notes=f"Guided step {step_name}: {step['instruction']}",
                )
                with rec_lock:
                    active_recorder[0] = rec

                # Give reader up to 2.5 s for live packet if we haven't seen ok flags yet
                probe_start = mono_fn()
                while not rec.get_latest_ok() and (mono_fn() - probe_start) < 2.5:
                    sleep_fn(0.05)

                cur_ok = rec.get_latest_ok() or latest_ok_cache
                if cur_ok:
                    latest_ok_cache.update(cur_ok)

                ok_safe, reason = check_step_safety(step, latest_ok_cache, prompt_fn, out_fn)
                if not ok_safe:
                    out_fn(f"[refused] {reason}")
                    with rec_lock:
                        active_recorder[0] = None
                    c_path, j_path = rec.close(aborted=True)
                    aborted_sessions.append({"step": step_name, "csv": str(c_path), "json": str(j_path), "reason": reason})
                    skipped_steps.append(step_name)
                    break

                # Label is ALREADY set to step_label BEFORE physical change; wait pre_wait_s
                out_fn(f"[label] Label='{step_label}' set. Waiting {pre_wait_s:.0f} s pre-stimulus baseline...")
                t_pre_start = mono_fn()
                cmd_during = None
                while (mono_fn() - t_pre_start) < pre_wait_s:
                    sleep_fn(min(0.1, max(0.01, pre_wait_s - (mono_fn() - t_pre_start))))
                    cmd_during = poll_cmd()
                    if cmd_during in {"n", "r", "q"}:
                        break
                t_pre_end = mono_fn()

                if cmd_during in {"n", "r", "q"}:
                    with rec_lock:
                        active_recorder[0] = None
                    c_path, j_path = rec.close(aborted=True)
                    aborted_sessions.append({"step": step_name, "csv": str(c_path), "json": str(j_path)})
                    if cmd_during == "r":
                        out_fn("[redo] Redoing step as a new session...")
                        continue
                    if cmd_during == "n":
                        skipped_steps.append(step_name)
                        break
                    quit_early = True
                    break

                out_fn(f"NOW apply {step_name} (holding for {stimulus_s:.0f} s)...")
                t_stim_start = mono_fn()
                while (mono_fn() - t_stim_start) < stimulus_s:
                    sleep_fn(min(0.1, max(0.01, stimulus_s - (mono_fn() - t_stim_start))))
                    cmd_during = poll_cmd()
                    if cmd_during in {"", "done", "n", "r", "q"}:
                        break

                if cmd_during in {"n", "r", "q"}:
                    with rec_lock:
                        active_recorder[0] = None
                    c_path, j_path = rec.close(aborted=True)
                    aborted_sessions.append({"step": step_name, "csv": str(c_path), "json": str(j_path)})
                    if cmd_during == "r":
                        out_fn("[redo] Redoing step as a new session...")
                        continue
                    if cmd_during == "n":
                        skipped_steps.append(step_name)
                        break
                    quit_early = True
                    break

                # Recovery phase if configured
                if recovery_max_s > 0:
                    rec_label = f"{step_label}_recovery"
                    out_fn(f"remove {step_name} -> switching label to '{rec_label}' (max {recovery_max_s:.0f} s)...")
                    rec.set_label(rec_label)
                    t_rec_start = mono_fn()
                    baselines = {
                        col: rec.get_column_values(col, t_pre_start, t_pre_end)
                        for col in watch_cols
                    }
                    settled_since: float | None = None

                    while (mono_fn() - t_rec_start) < recovery_max_s:
                        sleep_fn(0.2)
                        now = mono_fn()
                        cmd_during = poll_cmd()
                        if cmd_during in {"n", "r", "q"}:
                            break
                        if watch_cols:
                            all_settled = True
                            has_any_base = False
                            for col in watch_cols:
                                base_vals = baselines.get(col) or []
                                if not base_vals:
                                    continue
                                has_any_base = True
                                recent_vals = rec.get_column_values(col, now - settle_window_s, now)
                                if not is_within_baseline(base_vals, recent_vals, mad_k=mad_k):
                                    all_settled = False
                                    break
                            if has_any_base and all_settled:
                                if settled_since is None:
                                    settled_since = now
                                elif (now - settled_since) >= settle_hold_s:
                                    out_fn(f"[settled] Readings settled within {mad_k} MAD for {settle_hold_s:.0f} s.")
                                    break
                            else:
                                settled_since = None

                    if cmd_during in {"n", "r", "q"}:
                        with rec_lock:
                            active_recorder[0] = None
                        c_path, j_path = rec.close(aborted=True)
                        aborted_sessions.append({"step": step_name, "csv": str(c_path), "json": str(j_path)})
                        if cmd_during == "r":
                            out_fn("[redo] Redoing step as a new session...")
                            continue
                        if cmd_during == "n":
                            skipped_steps.append(step_name)
                            break
                        quit_early = True
                        break

                done_ans = prompt_fn(
                    "Press Enter when DONE (r = redo step, n = skip/abort step, q = quit): "
                ).strip().lower()

                with rec_lock:
                    active_recorder[0] = None

                if done_ans == "r":
                    c_path, j_path = rec.close(aborted=True)
                    aborted_sessions.append({"step": step_name, "csv": str(c_path), "json": str(j_path)})
                    out_fn(f"[redo] Kept aborted attempt as {c_path.name}; starting new attempt...")
                    continue
                if done_ans == "n":
                    c_path, j_path = rec.close(aborted=True)
                    aborted_sessions.append({"step": step_name, "csv": str(c_path), "json": str(j_path)})
                    skipped_steps.append(step_name)
                    break

                c_path, j_path = rec.close(aborted=False)
                saved, skipped, _ = rec.logger.get_stats()
                summary_sessions.append(
                    {"step": step_name, "csv": str(c_path), "json": str(j_path), "rows": saved, "skipped_lines": skipped}
                )
                out_fn(f"[saved] {c_path.name} ({saved} rows)")
                if done_ans == "q":
                    quit_early = True
                break

            if quit_early:
                out_fn("[quit] Stopping protocol early; partial summary:")
                break
    finally:
        stop_reader.set()
        reader_thread.join(timeout=2.0)

    return {
        "sessions": summary_sessions,
        "aborted": aborted_sessions,
        "skipped": skipped_steps,
        "quit_early": quit_early,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="BuildPulse guided hardware session recorder")
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--serial", metavar="PORT", help="Serial port (e.g. COM9)")
    src.add_argument("--file", type=Path, help="Offline JSON-lines file for dry runs")
    parser.add_argument("--baud", type=int, default=115200, help="Serial baud rate")
    parser.add_argument("--operator", required=True, help="Operator name (required)")
    parser.add_argument("--protocol", type=Path, default=DEFAULT_PROTOCOL_PATH, help="Protocol YAML path")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="Output directory")
    parser.add_argument("--only", nargs="*", help="Optional step name(s) to run")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    defaults, steps = load_protocol(args.protocol)
    only_set = set(args.only) if args.only else None

    if args.serial:
        source = SerialSource(args.serial, baud=args.baud)
        mode = f"serial:{args.serial}"
    else:
        lines = args.file.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
        source = FileLineSource(lines, delay_s=0.05)
        mode = f"file:{args.file}"

    try:
        result = run_protocol(
            source=source,
            defaults=defaults,
            steps=steps,
            out_dir=args.out_dir,
            operator=args.operator,
            mode=mode,
            only_steps=only_set,
        )
    finally:
        source.close()

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
