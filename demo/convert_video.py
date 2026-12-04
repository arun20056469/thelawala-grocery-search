"""Convert the Playwright WebM recording to a shareable H.264 MP4."""
from __future__ import annotations

import subprocess
from pathlib import Path

import imageio_ffmpeg

ROOT = Path(__file__).resolve().parents[1]
VIDEO_DIR = ROOT / "demo" / "video"
SOURCE = VIDEO_DIR / "thelawala-search-demo.webm"
DESTINATION = VIDEO_DIR / "thelawala-search-demo.mp4"


def main() -> None:
    if not SOURCE.exists():
        raise FileNotFoundError(f"Record the demo first: {SOURCE}")
    subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
            "-i", str(SOURCE), "-c:v", "libx264", "-preset", "slow",
            "-crf", "24", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            str(DESTINATION),
        ],
        check=True,
    )
    if not DESTINATION.exists() or DESTINATION.stat().st_size == 0:
        raise RuntimeError("MP4 conversion did not produce a usable video")
    print(f"MP4 video saved to {DESTINATION}")


if __name__ == "__main__":
    main()
