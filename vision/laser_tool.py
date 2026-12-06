"""BuildPulse FF-180 Vision Laser Dot Tracker.

IMPORTANT SETUP RULES FOR REAL ACCURACY:
- Fix the camera on a tripod and never touch it after calibration.
- Fix the exposure if the camera allows it and shade the target.
- Room light changes, camera auto-exposure, and a too-bright bloomed dot are the
  usual causes of error.
- Re-run vision/calibrate.py whenever the camera or lighting changes.
"""

import argparse
import json
import math
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import paho.mqtt.client as mqtt
import yaml


DEFAULT_CONFIG_PATH = Path(__file__).with_name("vision_config.yaml")

# Placeholder defaults committed in vision_config.yaml before real calibration.
PLACEHOLDER_MM_PER_PX = 0.1
PLACEHOLDER_REF_X0 = 320.0
PLACEHOLDER_REF_Y0 = 240.0


def load_config(config_path: Path) -> dict:
    """Load camera, HSV colour, calibration, and MQTT settings from YAML."""
    with config_path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def warn_if_uncalibrated(cfg: dict) -> None:
    """Print a startup warning when vision_config.yaml still uses placeholders."""
    is_calibrated = bool(cfg.get("calibrated", False))
    mm_per_px = float(cfg.get("mm_per_px", PLACEHOLDER_MM_PER_PX))
    ref_x0 = float(cfg.get("reference_x0", PLACEHOLDER_REF_X0))
    ref_y0 = float(cfg.get("reference_y0", PLACEHOLDER_REF_Y0))

    reasons = []
    if not is_calibrated:
        reasons.append("calibrated is false")
    if math.isclose(mm_per_px, PLACEHOLDER_MM_PER_PX, rel_tol=0.0, abs_tol=1e-9):
        reasons.append("mm_per_px is still the placeholder default")
    if math.isclose(ref_x0, PLACEHOLDER_REF_X0, rel_tol=0.0, abs_tol=1e-9) and math.isclose(
        ref_y0, PLACEHOLDER_REF_Y0, rel_tol=0.0, abs_tol=1e-9
    ):
        reasons.append("reference position is still the placeholder default")

    if reasons:
        print(
            "[WARNING] NOT CALIBRATED (" + "; ".join(reasons) + "): "
            "run vision/calibrate.py and vision/laser_tool.py --set-reference before trusting readings.",
            file=sys.stderr,
            flush=True,
        )


def save_reference(config_path: Path, x0: float, y0: float) -> None:
    """Save the measured healthy baseline dot pixel (x0, y0) into YAML."""
    cfg = load_config(config_path)
    cfg["reference_x0"] = round(float(x0), 2)
    cfg["reference_y0"] = round(float(y0), 2)
    cfg["calibrated"] = True
    config_path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")


def build_color_mask(frame_bgr: np.ndarray, cfg: dict) -> np.ndarray:
    """Convert BGR frame to HSV, keep bright pixels in the laser hue range, and clean noise."""
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
    color = str(cfg.get("laser_color", "red")).lower()
    ranges = cfg["hsv_ranges"].get(color)
    if not ranges:
        raise ValueError(f"Unsupported laser_color '{color}' in vision_config.yaml")

    v_min = int(cfg.get("brightness_threshold", 200))
    combined = None
    for band in ranges:
        lower = np.array(band["lower"], dtype=np.uint8)
        upper = np.array(band["upper"], dtype=np.uint8)
        # Ensure the V (brightness) lower bound is at least brightness_threshold.
        lower[2] = max(int(lower[2]), v_min)
        part = cv2.inRange(hsv, lower, upper)
        combined = part if combined is None else cv2.bitwise_or(combined, part)

    # Remove tiny isolated bright pixels and fill small gaps inside the laser spot.
    kernel = np.ones((3, 3), dtype=np.uint8)
    cleaned = cv2.morphologyEx(combined, cv2.MORPH_OPEN, kernel)
    cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_CLOSE, kernel)
    return cleaned


def detect_laser_dot(frame_bgr: np.ndarray, cfg: dict) -> dict:
    """Find the largest sensible laser dot contour and return pixel coords + confidence."""
    mask = build_color_mask(frame_bgr, cfg)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    min_area = float(cfg.get("min_dot_area", 15))
    max_area = float(cfg.get("max_dot_area", 5000))

    best_contour = None
    best_area = 0.0
    for contour in contours:
        area = cv2.contourArea(contour)
        if min_area <= area <= max_area and area > best_area:
            best_area = area
            best_contour = contour

    if best_contour is None:
        return {"dot_found": False, "x": None, "y": None, "confidence": 0.0}

    moments = cv2.moments(best_contour)
    if moments["m00"] <= 0:
        return {"dot_found": False, "x": None, "y": None, "confidence": 0.0}

    cx = moments["m10"] / moments["m00"]
    cy = moments["m01"] / moments["m00"]

    # Measure circularity (1.0 for a perfect circle) to estimate how clean the dot is.
    perimeter = cv2.arcLength(best_contour, True)
    circularity = (4.0 * math.pi * best_area / (perimeter * perimeter)) if perimeter > 0 else 0.0
    circularity = max(0.0, min(1.0, circularity))

    # Penalize dots near max_area (likely bloomed glare) and combine with circularity.
    bloom_factor = 1.0 - max(0.0, (best_area - 0.5 * max_area) / (0.5 * max_area))
    confidence = round(max(0.1, min(1.0, 0.7 * circularity + 0.3 * bloom_factor)), 3)

    return {"dot_found": True, "x": cx, "y": cy, "confidence": confidence}


def build_vision_message(detection: dict, cfg: dict, ts_epoch: int | None = None) -> dict:
    """Convert pixel detection into the contract/schemas/vision.schema.json message."""
    ts = int(time.time()) if ts_epoch is None else int(ts_epoch)
    base = {
        "schema_version": int(cfg.get("schema_version", 1)),
        "node_id": str(cfg.get("node_id", "pillar1")),
        "ts": ts,
    }

    if not detection["dot_found"]:
        return {
            **base,
            "dot_found": False,
            "dx_mm": None,
            "dy_mm": None,
            "confidence": float(detection["confidence"]),
            "tilt_est_deg": None,
        }

    x0 = float(cfg["reference_x0"])
    y0 = float(cfg["reference_y0"])
    mm_per_px = float(cfg["mm_per_px"])
    L_mm = float(cfg["L_mm"])

    dx_mm = (detection["x"] - x0) * mm_per_px
    dy_mm = (detection["y"] - y0) * mm_per_px
    tilt_est_deg = math.degrees(math.atan(dx_mm / L_mm)) if L_mm > 0 else 0.0

    return {
        **base,
        "dot_found": True,
        "dx_mm": round(dx_mm, 3),
        "dy_mm": round(dy_mm, 3),
        "confidence": float(detection["confidence"]),
        "tilt_est_deg": round(tilt_est_deg, 4),
    }


def open_video_source(camera: int | None, video: Path | None) -> tuple[cv2.VideoCapture, bool]:
    """Open either a live webcam or a recorded video file."""
    if video is not None:
        cap = cv2.VideoCapture(str(video))
        if not cap.isOpened():
            raise RuntimeError(f"Could not open video file: {video}")
        return cap, True

    cap = cv2.VideoCapture(int(camera if camera is not None else 0))
    if not cap.isOpened():
        raise RuntimeError(f"Could not open camera index: {camera}")
    return cap, False


def parse_args() -> argparse.Namespace:
    """Parse CLI options for camera/video input, dry-run, preview, and reference setup."""
    parser = argparse.ArgumentParser(description="BuildPulse FF-180 laser dot tracker")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--camera", type=int, default=None, help="Camera index (e.g. 0)")
    source.add_argument("--video", type=Path, default=None, help="Path to test video file")

    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH, help="Path to vision_config.yaml")
    parser.add_argument("--dry-run", action="store_true", help="Print JSON messages without MQTT")
    parser.add_argument("--show", action="store_true", help="Show OpenCV window with detected dot")
    parser.add_argument(
        "--set-reference",
        action="store_true",
        help="Average dot position over 30 frames and save x0, y0 to vision_config.yaml",
    )
    return parser.parse_args()


def main() -> int:
    """Capture frames, track the laser dot, and publish or set reference."""
    args = parse_args()
    cfg = load_config(args.config)
    if not args.set_reference:
        warn_if_uncalibrated(cfg)
    cam_index = args.camera if args.camera is not None else int(cfg.get("camera_index", 0))
    cap, is_video = open_video_source(cam_index, args.video)

    fps = cap.get(cv2.CAP_PROP_FPS) or 10.0
    publish_interval = float(cfg.get("publish_interval_s", 1.0))

    client = None
    topic = cfg["broker"]["topic"]
    if not args.dry_run and not args.set_reference:
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        client.connect(cfg["broker"]["host"], int(cfg["broker"]["port"]), keepalive=60)
        client.loop_start()

    ref_points: list[tuple[float, float]] = []
    frame_idx = 0
    last_pub_t = -publish_interval

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break

            detection = detect_laser_dot(frame, cfg)

            if args.set_reference:
                if detection["dot_found"]:
                    ref_points.append((detection["x"], detection["y"]))
                    if len(ref_points) >= 30:
                        avg_x = sum(pt[0] for pt in ref_points) / len(ref_points)
                        avg_y = sum(pt[1] for pt in ref_points) / len(ref_points)
                        save_reference(args.config, avg_x, avg_y)
                        print(f"[ref] Saved reference x0={avg_x:.2f}, y0={avg_y:.2f} (30 frames)", flush=True)
                        return 0
            else:
                elapsed = (frame_idx / fps) if is_video else time.monotonic()
                if elapsed - last_pub_t >= publish_interval:
                    last_pub_t = elapsed
                    msg = build_vision_message(detection, cfg)
                    payload = json.dumps(msg)
                    if args.dry_run:
                        print(payload, flush=True)
                    else:
                        info = client.publish(topic, payload, qos=0)
                        info.wait_for_publish()
                        print(f"[mqtt] {payload}", flush=True)

            if args.show:
                display = frame.copy()
                if detection["dot_found"]:
                    center = (int(round(detection["x"])), int(round(detection["y"])))
                    cv2.circle(display, center, 10, (0, 255, 0), 2)
                cv2.imshow("BuildPulse Laser Tracker", display)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

            frame_idx += 1

        if args.set_reference and len(ref_points) < 30:
            print(f"[ref] Only found {len(ref_points)}/30 valid dot frames; reference not updated.", flush=True)
            return 1
    finally:
        cap.release()
        if args.show:
            cv2.destroyAllWindows()
        if client is not None:
            client.loop_stop()
            client.disconnect()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
