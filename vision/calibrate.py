"""BuildPulse FF-180 Camera Scale Calibrator.

Shows one frame from a camera, video, or image, lets the user click two points
of known real-world distance on graph paper, asks for the distance in mm, and
saves mm_per_px to vision/vision_config.yaml.
"""

import argparse
import math
from pathlib import Path

import cv2
import yaml


DEFAULT_CONFIG_PATH = Path(__file__).with_name("vision_config.yaml")


def load_one_frame(image: Path | None, video: Path | None, camera: int | None):
    """Read a single frame from an image file, video file, or webcam."""
    if image is not None:
        frame = cv2.imread(str(image))
        if frame is None:
            raise RuntimeError(f"Could not read image: {image}")
        return frame

    source = str(video) if video is not None else int(camera if camera is not None else 0)
    cap = cv2.VideoCapture(source)
    try:
        ok, frame = cap.read()
    finally:
        cap.release()
    if not ok or frame is None:
        raise RuntimeError(f"Could not read frame from source: {source}")
    return frame


def compute_mm_per_px(p1: tuple[float, float], p2: tuple[float, float], real_mm: float) -> float:
    """Compute millimetres per pixel from two pixel points and the real distance."""
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    pixel_dist = math.hypot(dx, dy)
    if pixel_dist <= 0:
        raise ValueError("The two points must be at different pixel coordinates.")
    if real_mm <= 0:
        raise ValueError("Real distance in mm must be positive.")
    return real_mm / pixel_dist


def save_mm_per_px(config_path: Path, mm_per_px: float) -> None:
    """Update mm_per_px in vision_config.yaml and mark calibrated=true."""
    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    cfg["mm_per_px"] = round(float(mm_per_px), 6)
    cfg["calibrated"] = True
    config_path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")


def pick_two_points_gui(frame) -> tuple[tuple[int, int], tuple[int, int]]:
    """Open an OpenCV window and let the user click two reference points."""
    clicked: list[tuple[int, int]] = []
    preview = frame.copy()

    def on_mouse(event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN and len(clicked) < 2:
            clicked.append((x, y))
            cv2.circle(preview, (x, y), 6, (0, 255, 0), -1)
            if len(clicked) == 2:
                cv2.line(preview, clicked[0], clicked[1], (0, 255, 0), 2)
            cv2.imshow("Click 2 Known Points (press q to cancel)", preview)

    cv2.imshow("Click 2 Known Points (press q to cancel)", preview)
    cv2.setMouseCallback("Click 2 Known Points (press q to cancel)", on_mouse)

    while len(clicked) < 2:
        if cv2.waitKey(20) & 0xFF == ord("q"):
            break

    cv2.destroyAllWindows()
    if len(clicked) != 2:
        raise RuntimeError("Calibration cancelled before selecting two points.")
    return clicked[0], clicked[1]


def parse_points_arg(raw: str) -> tuple[tuple[float, float], tuple[float, float]]:
    """Parse --points x1,y1,x2,y2 for non-interactive tests."""
    nums = [float(part.strip()) for part in raw.split(",")]
    if len(nums) != 4:
        raise ValueError("--points must have 4 numbers: x1,y1,x2,y2")
    return (nums[0], nums[1]), (nums[2], nums[3])


def parse_args() -> argparse.Namespace:
    """Parse CLI options for image, video, or camera calibration."""
    parser = argparse.ArgumentParser(description="Calibrate mm_per_px from graph paper")
    src = parser.add_mutually_exclusive_group()
    src.add_argument("--image", type=Path, default=None, help="Calibration image path")
    src.add_argument("--video", type=Path, default=None, help="Calibration video path")
    src.add_argument("--camera", type=int, default=None, help="Camera index")

    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH, help="Path to vision_config.yaml")
    parser.add_argument("--points", default=None, help="Optional x1,y1,x2,y2 (skips GUI click)")
    parser.add_argument("--distance-mm", type=float, default=None, help="Known distance in mm")
    return parser.parse_args()


def main() -> int:
    """Load one frame, measure pixel distance, and save mm_per_px to YAML."""
    args = parse_args()
    frame = load_one_frame(args.image, args.video, args.camera)

    if args.points:
        p1, p2 = parse_points_arg(args.points)
    else:
        print("Click two points of known distance on the graph paper window...", flush=True)
        p1, p2 = pick_two_points_gui(frame)

    if args.distance_mm is not None:
        real_mm = float(args.distance_mm)
    else:
        real_mm = float(input("Enter the real distance between those two points in mm: ").strip())

    mm_per_px = compute_mm_per_px(p1, p2, real_mm)
    save_mm_per_px(args.config, mm_per_px)
    print(f"[calibrate] Saved mm_per_px={mm_per_px:.6f} to {args.config}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
