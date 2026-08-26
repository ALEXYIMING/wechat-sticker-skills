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


def feather_alpha(
    background: np.ndarray,
    edge_contract: int,
    edge_feather: float,
) -> np.ndarray:
    """Create a softened alpha matte from a binary edge-connected mask."""
    alpha = Image.fromarray(
        np.where(background, 0, 255).astype(np.uint8),
        "L",
    )
    for _ in range(max(0, edge_contract)):
        alpha = alpha.filter(ImageFilter.MinFilter(3))
    if edge_feather > 0:
        alpha = alpha.filter(ImageFilter.GaussianBlur(radius=edge_feather))
    result = np.asarray(alpha).copy()
    # Keep the anti-aliased matte from creating a one-pixel canvas-edge halo.
    result[[0, -1], :] = 0
    result[:, [0, -1]] = 0
    return result


def unmatte_against_key(
    rgb: np.ndarray,
    alpha: np.ndarray,
    key: np.ndarray,
) -> np.ndarray:
    """Reduce dark/light background contamination in softened edge pixels."""
    alpha_f = alpha.astype(np.float32) / 255.0
    key_f = key.reshape(1, 1, 3).astype(np.float32)
    denominator = np.maximum(alpha_f[:, :, None], 0.08)
    recovered = (
        rgb.astype(np.float32) - (1.0 - alpha_f[:, :, None]) * key_f
    ) / denominator
    partial = (alpha_f > 0.08) & (alpha_f < 0.999)
    result = np.where(partial[:, :, None], recovered, rgb.astype(np.float32))
    result[alpha == 0] = 255.0
    return np.clip(result, 0, 255).astype(np.uint8)


def dynamic_foreground_protection(
    distance: np.ndarray,
    radius: int = 3,
) -> np.ndarray:
    """Protect current-frame details near non-background colors."""
    protection = distance > 115.0
    size = radius * 2 + 1
    expanded = Image.fromarray(
        np.where(protection, 255, 0).astype(np.uint8),
        "L",
    ).filter(ImageFilter.MaxFilter(size))
    return np.asarray(expanded) > 0


def clean_dark_edge_halo(
    background: np.ndarray,
    distance: np.ndarray,
    threshold: float,
    passes: int,
) -> np.ndarray:
    """Remove only dark pixels immediately adjacent to transparent background."""
    result = background.copy()
    for _ in range(max(0, passes)):
        adjacent = Image.fromarray(
            np.where(result, 255, 0).astype(np.uint8),
            "L",
        ).filter(ImageFilter.MaxFilter(3))
        near_background = np.asarray(adjacent) > 0
        result |= (~result) & near_background & (distance <= threshold)
    return result


def remove_enclosed_dark_blocks(
    distance: np.ndarray,
    seed_threshold: float,
    top_limit: int = 80,
    right_limit: int = 180,
    min_area: int = 40,
    max_area: int = 220,
    max_width: int = 20,
    max_height: int = 26,
) -> np.ndarray:
    """Find small enclosed dark background blocks in the top reaction area."""
    height, width = distance.shape
    candidate = distance <= seed_threshold
    visited = np.zeros_like(candidate)
    target = np.zeros_like(candidate)
    for start_y in range(min(top_limit, height)):
        for start_x in range(width):
            if not candidate[start_y, start_x] or visited[start_y, start_x]:
                continue
            queue: deque[tuple[int, int]] = deque([(start_y, start_x)])
            visited[start_y, start_x] = True
            points: list[tuple[int, int]] = []
            min_x = max_x = start_x
            min_y = max_y = start_y
            touches_edge = False
            while queue:
                y, x = queue.popleft()
                points.append((y, x))
                min_x = min(min_x, x)
                max_x = max(max_x, x)
                min_y = min(min_y, y)
                max_y = max(max_y, y)
                if x in (0, width - 1) or y in (0, height - 1):
                    touches_edge = True
                for next_y, next_x in (
                    (y - 1, x),
                    (y + 1, x),
                    (y, x - 1),
                    (y, x + 1),
                ):
                    if (
                        0 <= next_y < height
                        and 0 <= next_x < width
                        and next_y < top_limit
                        and candidate[next_y, next_x]
                        and not visited[next_y, next_x]
                    ):
                        visited[next_y, next_x] = True
                        queue.append((next_y, next_x))
            area = len(points)
            component_width = max_x - min_x + 1
            component_height = max_y - min_y + 1
            if (
                not touches_edge
                and min_area <= area <= max_area
                and component_width <= max_width
                and component_height <= max_height
                and max_x < right_limit
                and max_y < top_limit
            ):
                for y, x in points:
                    target[y, x] = True

    # Include one anti-aliased dark pixel around the seed, but never eat the
    # neighboring white outline or any other non-dark foreground detail.
    expanded = Image.fromarray(
        np.where(target, 255, 0).astype(np.uint8),
        "L",
    ).filter(ImageFilter.MaxFilter(3))
    return (np.asarray(expanded) > 0) & (distance <= seed_threshold + 80.0)


def extract_frames(
    video: Path,
    frame_root: Path,
    fps: int,
    size: int,
    reference: Path | None,
    remove_enclosed: bool,
    edge_contract: int,
    edge_feather: float,
    duration: float,
    unmatte: bool,
    edge_clean_threshold: float,
    edge_clean_passes: int,
    remove_dark_blocks: bool,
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
            "-t",
            str(duration),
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
        background, distance, background_threshold = edge_background(rgb)
        if edge_clean_threshold > 0:
            background = clean_dark_edge_halo(
                background,
                distance,
                edge_clean_threshold,
                edge_clean_passes,
            )
        if remove_dark_blocks:
            background |= remove_enclosed_dark_blocks(
                distance,
                background_threshold,
            )
        if protection is not None:
            current_protection = dynamic_foreground_protection(distance)
            current_protection |= protection
            background |= (distance <= 115.0) & ~current_protection
        border = np.concatenate(
            (
                rgb[:4].reshape(-1, 3),
                rgb[-4:].reshape(-1, 3),
                rgb[:, :4].reshape(-1, 3),
                rgb[:, -4:].reshape(-1, 3),
            )
        )
        key = np.median(border, axis=0).astype(np.float32)
        alpha = feather_alpha(background, edge_contract, edge_feather)
        if unmatte:
            rgb = unmatte_against_key(rgb, alpha, key)
        else:
            rgb = rgb.copy()
            rgb[alpha == 0] = 255
        rgba = np.dstack((rgb, alpha))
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
    empty_frames = 0
    edge_touch_frames = 0
    for index in range(image.n_frames):
        image.seek(index)
        durations.append(int(image.info.get("duration", 0)))
        alpha = image.convert("RGBA").getchannel("A")
        if alpha.getextrema()[0] == 0:
            transparent_frames += 1
        if alpha.getextrema()[1] == 0:
            empty_frames += 1
        pixels = alpha.load()
        width, height = alpha.size
        if any(pixels[x, y] > 0 for x in range(width) for y in (0, height - 1)) or any(
            pixels[x, y] > 0 for y in range(height) for x in (0, width - 1)
        ):
            edge_touch_frames += 1
    return {
        "size": list(image.size),
        "frames": image.n_frames,
        "duration_ms": sum(durations),
        "loop": initial.get("loop"),
        "transparency": initial.get("transparency"),
        "transparent_frames": transparent_frames,
        "empty_frames": empty_frames,
        "edge_touch_frames": edge_touch_frames,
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
    if info["empty_frames"]:
        raise ValueError("one or more frames are empty")
    if info["edge_touch_frames"]:
        raise ValueError("one or more frames touch the canvas edge")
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
    parser.add_argument(
        "--edge-contract",
        type=int,
        default=1,
        help="Shrink the visible matte by this many pixels before feathering (default: 1).",
    )
    parser.add_argument(
        "--edge-feather",
        type=float,
        default=1.0,
        help="Gaussian feather radius in output pixels (default: 1.0).",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=4.0,
        help="Maximum source duration to convert, in seconds.",
    )
    parser.add_argument(
        "--unmatte",
        action="store_true",
        help="Recover foreground colors against the sampled key; off by default to preserve source pixels.",
    )
    parser.add_argument(
        "--edge-clean-threshold",
        type=float,
        default=100.0,
        help="Remove only near-key pixels adjacent to the transparent edge (default: 100).",
    )
    parser.add_argument(
        "--edge-clean-passes",
        type=int,
        default=1,
        help="Number of one-pixel dark-edge cleanup passes.",
    )
    parser.add_argument(
        "--remove-enclosed-dark-blocks",
        action="append",
        default=[],
        help="Video stem whose small enclosed dark blocks in the top reaction area should be removed.",
    )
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
                    args.edge_contract,
                    args.edge_feather,
                    args.duration,
                    args.unmatte,
                    args.edge_clean_threshold,
                    args.edge_clean_passes,
                    label in args.remove_enclosed_dark_blocks,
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
