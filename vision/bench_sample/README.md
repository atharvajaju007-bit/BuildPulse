# BuildPulse P6 Bench Laser Sample (`L_mm = 1530.0 mm`)

Real bench footage recorded on `2026-12-06` using the physical red laser module on `GPIO18` shining onto `1 cm` / `1 mm` graph paper at `L_mm = 1530.0 mm` (`153 cm`).

## Contents

- `combined_bench_aligned.mp4` (`410x630`, `30 fps`, `580` frames): Stabilized and cropped from 4 raw bench clips onto clip 1's graph-paper frame (removing background red soda can clutter and inter-clip camera framing shifts).
  - Frames `0..153`: baseline `0 mm`
  - Frames `154..281`: `+10 mm` (`+1 cm` tick)
  - Frames `282..451`: `+20 mm` (`+2 cm` tick)
  - Frames `452..579`: laser completely blocked (`dot_found = false`)
- `vision_config_bench.yaml`: Calibrated config with tuned red HSV bounds (`S >= 60, V >= 190`, `brightness_threshold: 190` for red laser on white graph paper), `L_mm: 1530.0`, `mm_per_px: 0.510204` (`100.0 mm / 196 px` across `-5 cm` to `+5 cm`), and `--set-reference` output (`reference_x0: 185.5`, `reference_y0: 301.89`).

> **Note:** `+1 mm`, `+2 mm`, and `+5 mm` intermediate holds were not separately recorded in these 4 bench clips; only `0 mm`, `+10 mm`, `+20 mm`, and `blocked` were captured.

## Reproduce

```powershell
# Optional: re-run calibration on frame 0 (-5 cm to +5 cm = 100 mm)
python -m vision.calibrate --video vision/bench_sample/combined_bench_aligned.mp4 --config vision/bench_sample/vision_config_bench.yaml --points 85,220,281,220 --distance-mm 100.0

# Optional: re-run 30-frame baseline reference capture
python -m vision.laser_tool --video vision/bench_sample/combined_bench_aligned.mp4 --config vision/bench_sample/vision_config_bench.yaml --set-reference

# Dry-run vision telemetry output
python -m vision.laser_tool --video vision/bench_sample/combined_bench_aligned.mp4 --config vision/bench_sample/vision_config_bench.yaml --dry-run --show
```

## Verified Results (`vision/laser_tool.py`, `L_mm = 1530.0`)

| Segment | Frames | Dot Detected | Mean `dx_mm` | Error vs Target | Std (`dx`) | Mean `dy_mm` | Mean `tilt_est_deg` | Expected `tilt_est_deg` | Mean Confidence |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `0 mm` | 154 | 153 / 154 | `+0.05 mm` | `+0.05 mm` | `0.55 mm` | `+0.16 mm` | `+0.0018 deg` | `+0.0000 deg` | `0.671` |
| `+10 mm` | 128 | 128 / 128 | `+11.11 mm` | `+1.11 mm` | `0.38 mm` | `-1.24 mm` | `+0.4159 deg` | `+0.3745 deg` | `0.754` |
| `+20 mm` | 170 | 170 / 170 | `+18.56 mm` | `-1.44 mm` | `0.24 mm` | `-2.59 mm` | `+0.6950 deg` | `+0.7489 deg` | `0.791` |
| `blocked` | 128 | 0 / 128 (`dot_found=False`) | `—` | `0` false positives | `—` | `—` | `—` | `—` | `0.000` |
