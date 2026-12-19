"""Isolated CPU worker. Only the Studio process chooses the output and model paths."""
import json
import sys
import wave
from pathlib import Path

deps=Path(__file__).with_name("voice-runtime")
if deps.is_dir():
    sys.path.insert(0,str(deps))

import numpy as np
from kokoro_onnx import Kokoro


def main():
    job = json.loads(sys.stdin.buffer.read())
    folder = Path(job["folder"])
    k = Kokoro(str(folder / "kokoro-v1.0.onnx"), str(folder / "voices-v1.0.bin"))
    samples, sr = k.create(job["text"], voice=job["voice"], speed=job["speed"], trim=False,
                           lang="en-gb" if job["voice"].startswith("b") else "en-us")
    with wave.open(job["out"], "wb") as file:
        file.setparams((1, 2, sr, 0, "NONE", ""))
        file.writeframes((np.clip(samples, -1, 1)*32766).astype("<i2").tobytes())


if __name__ == "__main__":
    main()
