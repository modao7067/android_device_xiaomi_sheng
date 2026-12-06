#!/usr/bin/env python3
"""Generate deterministic, low-level stereo float32 PCM for ViPER offline runs."""
import math
import os
import struct
from pathlib import Path

report = Path(os.environ.get("VIPER_REPORT", "/mnt/e/XiaomiPad6SProPort6.18-artifacts/reports/viper-sheng-legacy-20261206"))
out = report / "arm64-bionic"
out.mkdir(parents=True, exist_ok=True)
for frames, suffix in ((1920, "1920"), (19200, "1920x10")):
    with (out / f"input-48k-stereo-f32-{suffix}.raw").open("wb") as f:
        for n in range(frames):
            t = n / 48000
            env = 0.65 + 0.35 * math.sin(2 * math.pi * 2 * t)
            left = 0.13 * env * (math.sin(2 * math.pi * 110 * t) + 0.55 * math.sin(2 * math.pi * 431 * t) + 0.20 * math.sin(2 * math.pi * 8800 * t))
            right = 0.11 * env * (math.sin(2 * math.pi * 137 * t + 0.2) + 0.5 * math.sin(2 * math.pi * 523 * t + 0.4) + 0.18 * math.sin(2 * math.pi * 9200 * t))
            f.write(struct.pack("<ff", left, right))
