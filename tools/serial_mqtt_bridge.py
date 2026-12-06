"""Bridge live Contract v1 JSON telemetry & commands between ESP32 USB Serial and MQTT."""

from __future__ import annotations

import argparse
import json
import threading
import time
from pathlib import Path

import paho.mqtt.client as mqtt
import serial
import serial.tools.list_ports

REPO_ROOT = Path(__file__).resolve().parents[1]
USB_UART_HINTS = ("cp210", "ch340", "ch910", "ftdi", "usb-serial", "uart", "silicon labs", "espressif", "esp32")


def resolve_serial_port(requested: str) -> str | None:
    """Return requested COM port if available, or auto-detect a connected ESP32 USB-UART port."""
    ports = list(serial.tools.list_ports.comports())
    if requested.lower() != "auto":
        if any(p.device.upper() == requested.upper() for p in ports):
            return requested
        return None

    for p in ports:
        desc = f"{p.description} {p.manufacturer or ''} {p.hwid or ''}".lower()
        if any(hint in desc for hint in USB_UART_HINTS):
            return p.device
    for p in ports:
        if "bluetooth" not in (p.description or "").lower():
            return p.device
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="BuildPulse ESP32 Serial-to-MQTT Bridge")
    ap.add_argument("--port", default="auto", help="COM port (e.g. COM3) or 'auto' to detect USB-UART")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--broker", default="localhost")
    ap.add_argument("--mqtt-port", type=int, default=1883)
    ap.add_argument("--baseline-json", type=Path, default=REPO_ROOT / "ml" / "models" / "baseline_dev.json")
    ap.add_argument(
        "--enable-vision-buzzer",
        action="store_true",
        help="Only beep ESP32 on live camera vision tilt (off for synthetic video)",
    )
    ap.add_argument("--vision-tilt-deg", type=float, default=0.4, help="Trigger ESP32 buzzer on vision tilt >= deg")
    args = ap.parse_args()

    ser_ref: list[serial.Serial | None] = [None]
    ser_lock = threading.Lock()
    last_vis_beep = [0.0]

    def send_serial_cmd(payload_bytes: bytes) -> bool:
        line = payload_bytes.decode("utf-8", errors="replace").strip() + "\n"
        with ser_lock:
            ser = ser_ref[0]
            if ser is None or not ser.is_open:
                return False
            try:
                ser.write(line.encode("utf-8"))
                ser.flush()
                return True
            except (serial.SerialException, OSError) as exc:
                print(f"[bridge->COM] write error: {exc}", flush=True)
                return False

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="buildpulse-serial-bridge")
    client.will_set("buildpulse/pillar1/status", "offline", qos=0, retain=False)

    def on_connect(c, _u, _f, rc, _p):
        if not rc.is_failure:
            c.subscribe("buildpulse/pillar1/cmd", qos=1)
            c.subscribe("buildpulse/pillar1/vision", qos=0)

    def on_message(c, _u, msg):
        if msg.topic == "buildpulse/pillar1/cmd":
            if send_serial_cmd(msg.payload):
                print(f"[bridge->COM] cmd forwarded: {msg.payload.decode('utf-8', 'replace')}", flush=True)
            else:
                print("[bridge->COM] cmd dropped (ESP32 serial reconnecting)", flush=True)
        elif msg.topic == "buildpulse/pillar1/vision" and args.enable_vision_buzzer:
            try:
                vis = json.loads(msg.payload.decode("utf-8"))
            except Exception:
                return
            tilt = vis.get("tilt_est_deg")
            if vis.get("dot_found") and tilt is not None and abs(float(tilt)) >= args.vision_tilt_deg:
                now = time.monotonic()
                if (now - last_vis_beep[0]) >= 3.0:
                    last_vis_beep[0] = now
                    cmd = json.dumps({"id": f"vis-{int(now * 1000)}", "cmd": "buzzer_test"}, separators=(",", ":"))
                    if send_serial_cmd(cmd.encode("utf-8")):
                        print(f"[bridge->COM] laser tilt={tilt} deg -> buzzer beep", flush=True)

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(args.broker, args.mqtt_port, keepalive=30)
    client.loop_start()
    client.publish("buildpulse/pillar1/status", "online", qos=0).wait_for_publish()

    if args.baseline_json.exists():
        base_txt = args.baseline_json.read_text(encoding="utf-8")
        client.publish("buildpulse/pillar1/baseline", base_txt, qos=0).wait_for_publish()
        print(f"[bridge] Published baseline from {args.baseline_json}", flush=True)

    count = 0
    try:
        while True:
            port_name = resolve_serial_port(args.port)
            if not port_name:
                print(f"[bridge] Waiting for ESP32 serial port ({args.port})...", flush=True)
                time.sleep(2.0)
                continue

            ser: serial.Serial | None = None
            try:
                ser = serial.Serial()
                ser.port = port_name
                ser.baudrate = args.baud
                ser.timeout = 1.0
                ser.dtr = False
                ser.rts = False
                ser.open()
                ser.reset_input_buffer()
                with ser_lock:
                    ser_ref[0] = ser
                client.publish("buildpulse/pillar1/status", "online", qos=0)
                print(f"[bridge] Streaming {port_name} <-> mqtt://{args.broker}:{args.mqtt_port}", flush=True)

                while True:
                    raw = ser.readline().decode("utf-8", errors="replace").strip()
                    if not raw.startswith("{"):
                        continue
                    try:
                        pkt = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(pkt, dict):
                        continue
                    if "id" in pkt and "ok" in pkt and "detail" in pkt and "seq" not in pkt:
                        client.publish(
                            "buildpulse/pillar1/ack", json.dumps(pkt, separators=(",", ":")), qos=0
                        ).wait_for_publish()
                        print(f"[COM->bridge] ack={pkt}", flush=True)
                        continue
                    if "seq" not in pkt or "ok" not in pkt:
                        continue
                    payload = json.dumps(pkt, separators=(",", ":"))
                    client.publish("buildpulse/pillar1/telemetry", payload, qos=0).wait_for_publish()
                    count += 1
                    print(
                        f"[bridge] #{count} seq={pkt.get('seq')} alert={pkt.get('local_alert')} "
                        f"rain={pkt.get('rain_raw')} soil={pkt.get('soil_raw')} water={pkt.get('water_raw')} "
                        f"mq2={pkt.get('mq2_raw')} T={pkt.get('temp_c')} H={pkt.get('humidity')} "
                        f"tilt=({pkt.get('tilt_x_deg')},{pkt.get('tilt_y_deg')}) vib={pkt.get('vib_g')} pz={pkt.get('piezo_peak')}",
                        flush=True,
                    )
            except (serial.SerialException, OSError, UnicodeDecodeError) as exc:
                print(f"[bridge] Serial disconnected ({exc}); reconnecting in 1.5s...", flush=True)
                time.sleep(1.5)
            finally:
                with ser_lock:
                    ser_ref[0] = None
                if ser is not None:
                    try:
                        ser.close()
                    except Exception:
                        pass
    except KeyboardInterrupt:
        pass
    finally:
        try:
            client.publish("buildpulse/pillar1/status", "offline", qos=0).wait_for_publish()
        except Exception:
            pass
        client.loop_stop()
        client.disconnect()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
