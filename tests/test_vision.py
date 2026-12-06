"""Offline unit and synthetic-frame tests for vision/laser_tool.py and vision/calibrate.py."""

import json
from pathlib import Path

import cv2
import jsonschema
import numpy as np
import yaml

from vision import calibrate, laser_tool


REPO_ROOT = Path(__file__).resolve().parent.parent
VISION_SCHEMA = json.loads((REPO_ROOT / "contract" / "schemas" / "vision.schema.json").read_text(encoding="utf-8"))


def test_no_dot_and_synthetic_dot_validate_against_schema() -> None:
    """Blank frame gives dot_found=False/nulls/0.0; synthetic red dot validates."""
    cfg = laser_tool.load_config(laser_tool.DEFAULT_CONFIG_PATH)

    blank = np.zeros((480, 640, 3), dtype=np.uint8)
    det_blank = laser_tool.detect_laser_dot(blank, cfg)
    msg_blank = laser_tool.build_vision_message(det_blank, cfg, ts_epoch=1796432002)
    jsonschema.validate(instance=msg_blank, schema=VISION_SCHEMA)
    assert msg_blank["dot_found"] is False
    assert msg_blank["dx_mm"] is None
    assert msg_blank["dy_mm"] is None
    assert msg_blank["tilt_est_deg"] is None
    assert msg_blank["confidence"] == 0.0

    # Draw a bright red circle shifted +50 px right of placeholder reference (320, 240).
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    cv2.circle(frame, (370, 240), 10, (0, 0, 255), -1)
    det = laser_tool.detect_laser_dot(frame, cfg)
    msg = laser_tool.build_vision_message(det, cfg, ts_epoch=1796432003)
    jsonschema.validate(instance=msg, schema=VISION_SCHEMA)
    assert msg["dot_found"] is True
    assert 4.5 <= msg["dx_mm"] <= 5.5
    assert msg["tilt_est_deg"] > 0.0


def test_calibration_sets_flag_and_clears_warning(tmp_path: Path, capsys) -> None:
    """Default config warns; calibrate and save_reference both set calibrated=True."""
    cfg_path = tmp_path / "vision_config.yaml"
    cfg_path.write_text(laser_tool.DEFAULT_CONFIG_PATH.read_text(encoding="utf-8"), encoding="utf-8")

    laser_tool.warn_if_uncalibrated(laser_tool.load_config(cfg_path))
    assert "NOT CALIBRATED" in capsys.readouterr().err

    mm_per_px = calibrate.compute_mm_per_px((0, 0), (200, 0), 50.0)
    calibrate.save_mm_per_px(cfg_path, mm_per_px)
    laser_tool.save_reference(cfg_path, 350.0, 260.0)

    updated = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    assert updated["calibrated"] is True
    assert updated["mm_per_px"] == 0.25

    capsys.readouterr()
    laser_tool.warn_if_uncalibrated(updated)
    assert capsys.readouterr().err == ""
