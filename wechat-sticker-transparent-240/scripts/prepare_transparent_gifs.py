#!/usr/bin/env python3
"""Convert flat-background MP4 sticker animations to compact transparent GIFs."""

from __future__ import annotations

import argparse
from collections import deque
import json
from pathlib import Path
import shutil
import subprocess

import numpy as np
from PIL import Image, ImageFilter


PROFILES = (
    (10, 96, 45),
    (10, 80, 55),
    (10, 64, 70),
    (8, 80, 55),
    (8, 64, 70),
    (8, 48, 90),
    (6, 64, 85),
    (6, 48, 105),
    (6, 32, 135),
    (5, 32, 160),
)


def run(command: list[str]) -> None:
    subprocess.run(command, check=True)


def edge_background(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    height, width, _ = rgb.shape
    border = np.concatenate(
        (
            rgb[:4].reshape(-1, 3),
            rgb[-4:].reshape(-1, 3),
            rgb[:, :4].reshape(-1, 3),
            rgb[:, -4:].reshape(-1, 3),
        )
    )
    key = np.median(border, axis=0).astype(np.float32)
    distance = np.sqrt(np.sum((rgb.astype(np.float32) - key) ** 2, axis=2))
    border_distance = np.sqrt(
        np.sum((border.astype(np.float32) - key) ** 2, axis=1)
    )
    threshold = min(
        68.0,
        max(36.0, float(np.percentile(border_distance, 99)) + 24.0),
    )
    candidate = distance <= threshold
    background = np.zeros((height, width), dtype=bool)
    queue: deque[tuple[int, int]] = deque()

    for x in range(width):
        for y in (0, height - 1):
            if candidate[y, x] and not background[y, x]:
                background[y, x] = True
                queue.append((y, x))
    for y in range(height):
        for x in (0, width - 1):
            if candidate[y, x] and not background[y, x]:
                background[y, x] = True
                queue.append((y, x))

    while queue:
        y, x = queue.popleft()
        for next_y, next_x in (
            (y - 1, x),
            (y + 1, x),
            (y, x - 1),
            (y, x + 1),
        ):
            if (
                0 <= next_y < height
                and 0 <= next_x < width
                and candidate[next_y, next_x]
                and not background[next_y, next_x]
            ):
                background[next_y, next_x] = True
                queue.append((next_y, next_x))

    adjacent = np.zeros_like(background)
    adjacent[1:] |= background[:-1]
    adjacent[:-1] |= background[1:]
    adjacent[:, 1:] |= background[:, :-1]
    adjacent[:, :-1] |= background[:, 1:]
    background |= adjacent & (distance <= threshold + 12.0)
    return background, distance, threshold


def reference_protection(reference: Path, size: int) -> np.ndarray:
    image = Image.open(reference).convert("RGBA").resize(
        (size, size),
        Image.Resampling.LANCZOS,
    )
    array = np.asarray(image)
    alpha = array[:, :, 3]
    rgb = array[:, :, :3].astype(np.float32)
    white_distance = np.sqrt(np.sum((rgb - 255.0) ** 2, axis=2))
    y, x = np.ogrid[:size, :size]
    center_x = size / 2
    protection = (alpha > 8) & (
        (white_distance > 90.0)
        | (y < size * 0.25)
        | (
            (x >= size * 0.30)
            & (x <= size * 0.70)
            & (y >= size * 0.20)
            & (y <= size * 0.95)
        )
    )
    expanded = Image.fromarray(
        np.where(protection, 255, 0).astype(np.uint8),
        "L",
    ).filter(ImageFilter.MaxFilter(3))
    return np.asarray(expanded) > 0


def find_reference(reference_dir: Path | None, label: str) -> Path | None:
    if reference_dir is None:
        return None
    candidates = (
        reference_dir / f"{label}-500.png",
        reference_dir / f"{label}.png",
    )
    return next((path for path in candidates if path.is_file()), None)


def extract_frames(
    video: Path,
    frame_root: Path,
    fps: int,
    size: int,
    reference: Path | None,
    remove_enclosed: bool,
) -> int:
    raw_dir = frame_root / "原始帧"
    alpha_dir = frame_root / "透明帧"
    shutil.rmtree(raw_dir, ignore_errors=True)
    shutil.rmtree(alpha_dir, ignore_errors=True)
    raw_dir.mkdir(parents=True)
    alpha_dir.mkdir(parents=True)

    run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(video),
            "-vf",
            f"fps={fps},scale={size}:{size}:flags=lanczos",
            str(raw_dir / "原始帧-%03d.png"),
        ]
    )

    protection = (
        reference_protection(reference, size)
        if reference is not None and remove_enclosed
        else None
    )
    raw_frames = sorted(raw_dir.glob("原始帧-*.png"))
    for index, source in enumerate(raw_frames, 1):
        rgb = np.asarray(Image.open(source).convert("RGB"))
        background, distance, _ = edge_background(rgb)
        if protection is not None:
            background |= (distance <= 115.0) & ~protection
        rgba = np.dstack(
            (rgb, np.where(background, 0, 255).astype(np.uint8))
        )
        Image.fromarray(rgba, "RGBA").save(
            alpha_dir / f"透明帧-{index:03d}.png",
            optimize=True,
        )
    shutil.rmtree(raw_dir)
    return len(raw_frames)


def encode(
    alpha_dir: Path,
    output: Path,
    fps: int,
    colors: int,
    lossy: int,
) -> None:
    temporary = output.with_name(f"{output.stem}-待优化.gif")
    run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-framerate",
            str(fps),
            "-i",
            str(alpha_dir / "透明帧-%03d.png"),
            "-filter_complex",
            (
                "[0:v]split[a][b];"
                f"[a]palettegen=max_colors={colors}:reserve_transparent=1:"
                "transparency_color=ffffff[p];"
                "[b][p]paletteuse=dither=sierra2_4a:alpha_threshold=128"
            ),
            "-loop",
            "0",
            str(temporary),
        ]
    )
    run(
        [
            "gifsicle",
            "-O3",
            "--colors",
            str(colors),
            f"--lossy={lossy}",
            "--loopcount=0",
            str(temporary),
            "-o",
            str(output),
        ]
    )
    temporary.unlink()


def inspect_gif(path: Path) -> dict:
    image = Image.open(path)
    initial = dict(image.info)
    durations: list[int] = []
    transparent_frames = 0
    for index in range(image.n_frames):
        image.seek(index)
        durations.append(int(image.info.get("duration", 0)))
        if image.convert("RGBA").getchannel("A").getextrema()[0] == 0:
            transparent_frames += 1
    return {
        "size": list(image.size),
        "frames": image.n_frames,
        "duration_ms": sum(durations),
        "loop": initial.get("loop"),
        "transparency": initial.get("transparency"),
        "transparent_frames": transparent_frames,
        "bytes": path.stat().st_size,
    }


def verify(info: dict, size: int, max_bytes: int) -> None:
    if info["size"] != [size, size]:
        raise ValueError("wrong GIF dimensions")
    if info["loop"] != 0:
        raise ValueError("GIF is not set to loop forever")
    if info["transparency"] is None:
        raise ValueError("GIF has no transparent color index")
    if info["transparent_frames"] != info["frames"]:
        raise ValueError("one or more frames have no transparent pixels")
    if info["bytes"] >= max_bytes:
        raise ValueError("GIF exceeds byte limit")
    if not 3900 <= info["duration_ms"] <= 4200:
        raise ValueError("GIF duration is not approximately four seconds")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--frames-dir", type=Path)
    parser.add_argument("--reference-dir", type=Path)
    parser.add_argument(
        "--remove-enclosed",
        action="append",
        default=[],
        help="Video stem whose enclosed flat background also needs removal.",
    )
    parser.add_argument("--size", type=int, default=240)
    parser.add_argument("--max-bytes", type=int, default=500_000)
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not shutil.which("ffmpeg") or not shutil.which("gifsicle"):
        raise SystemExit("ffmpeg and gifsicle are required")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = args.frames_dir or args.out_dir / "透明帧"
    frames_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict] = []

    for video in args.inputs:
        if not video.is_file():
            raise FileNotFoundError(video)
        label = video.stem
        output = args.out_dir / f"{label}-{args.size}x{args.size}-透明.gif"
        if output.exists() and not args.overwrite:
            info = inspect_gif(output)
            verify(info, args.size, args.max_bytes)
            results.append({"label": label, "output": str(output), **info})
            continue

        reference = find_reference(args.reference_dir, label)
        current_fps: int | None = None
        frame_count = 0
        for fps, colors, lossy in PROFILES:
            if fps != current_fps:
                frame_count = extract_frames(
                    video,
                    frames_dir / label,
                    fps,
                    args.size,
                    reference,
                    label in args.remove_enclosed,
                )
                current_fps = fps
            encode(
                frames_dir / label / "透明帧",
                output,
                fps,
                colors,
                lossy,
            )
            if output.stat().st_size < args.max_bytes:
                break

        info = inspect_gif(output)
        verify(info, args.size, args.max_bytes)
        results.append(
            {
                "label": label,
                "output": str(output),
                "fps": current_fps,
                "source_frames": frame_count,
                **info,
            }
        )
        print(
            f"{output} | {info['bytes']} bytes | "
            f"{info['frames']} frames | {info['duration_ms']} ms"
        )

    (args.out_dir / "转换汇总.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
