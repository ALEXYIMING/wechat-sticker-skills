#!/usr/bin/env python3
"""Convert flat-background MP4 sticker animations to compact transparent GIFs."""

from __future__ import annotations

import argparse
from collections import deque
import json
import hashlib
import math
from tempfile import TemporaryDirectory
from pathlib import Path
import shutil
import subprocess

import numpy as np
from PIL import Image, ImageFilter

from sticker_matte import edge_connected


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


def green_or_magenta(key):
    red, green, blue = key
    return green - max(red, blue) >= 100 or min(red, blue) - green >= 100


def edge_background(rgb: np.ndarray, *, remove_chroma=False):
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
    if remove_chroma:
        # Opt in per file only. Do not infer white, black or a scene as chroma.
        if not green_or_magenta(key) or np.mean(border_distance <= 50) < .85:
            raise ValueError("enclosed key removal requires a consistent green or magenta screen")
        background = distance <= threshold
    else:
        candidate = Image.fromarray(np.where(distance <= threshold, 255, 0).astype(np.uint8))
        background = np.asarray(edge_connected(candidate)) > 0

    adjacent = np.zeros_like(background)
    adjacent[1:] |= background[:-1]
    adjacent[:-1] |= background[1:]
    adjacent[:, 1:] |= background[:, :-1]
    adjacent[:, :-1] |= background[:, 1:]
    background |= adjacent & (distance <= threshold + 12.0)
    return background, distance, threshold, key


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
        np.where(background, 0, 255).astype(np.uint8)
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
            np.where(result, 255, 0).astype(np.uint8)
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
    ).filter(ImageFilter.MaxFilter(3))
    result = (np.asarray(expanded) > 0) & (distance <= seed_threshold + 80.0)
    result[top_limit:, :] = False
    result[:, right_limit:] = False
    return result


def decode_opencv(video, raw_dir, fps, size, duration, grid_cell):
    import cv2
    cap = cv2.VideoCapture(str(video))
    try:
        rate = cap.get(cv2.CAP_PROP_FPS)
        if not cap.isOpened() or rate <= 0 or not math.isfinite(rate):
            raise ValueError(f"cannot decode {video}")
        current = -1
        reported = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        if reported > 0 and reported / rate + 0.5 / rate < duration:
            raise ValueError("source shorter than requested duration")
        count = round(fps * duration)
        for i in range(count):
            wanted = int(i * rate / fps)
            while current < wanted:
                ok, bgr = cap.read()
                if not ok:
                    raise ValueError("source shorter than requested duration")
                current += 1
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            if grid_cell is not None:
                row, col = divmod(grid_cell, 3)
                height, width = rgb.shape[:2]
                if width != height:
                    raise ValueError("3x3 master must be square")
                cuts = [round(n * width / 3) for n in range(4)]
                rgb = rgb[cuts[row]:cuts[row + 1], cuts[col]:cuts[col + 1]]
            frame = Image.fromarray(rgb)
            width, height = frame.size
            if width != height:
                color = tuple(int(x) for x in np.median(np.vstack((rgb[0], rgb[-1])), axis=0))
                canvas = Image.new("RGB", (max(width, height),) * 2, color)
                canvas.paste(frame, ((canvas.width - width) // 2, (canvas.height - height) // 2))
                frame = canvas
            frame.resize((size, size), Image.Resampling.LANCZOS).save(raw_dir / f"原始帧-{i+1:03d}.png")
    finally:
        cap.release()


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
    backend="ffmpeg",
    grid_cell=None,
    remove_chroma=False,
    padding=0,
):
    if grid_cell is not None:
        import cv2
        capture = cv2.VideoCapture(str(video))
        cell_width = capture.get(cv2.CAP_PROP_FRAME_WIDTH) / 3
        capture.release()
        if cell_width <= 48:
            raise ValueError("grid too small for 24px cell margin")
    raw_dir = frame_root / "原始帧"
    alpha_dir = frame_root / "透明帧"
    raw_dir.mkdir(parents=True)
    alpha_dir.mkdir(parents=True)

    if backend == "opencv":
        decode_opencv(video, raw_dir, fps, size, duration, grid_cell)
    else:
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
                f"fps={fps},scale={size}:{size}:force_original_aspect_ratio=decrease:flags=lanczos",
                str(raw_dir / "原始帧-%03d.png"),
            ]
        )

    protection = (
        reference_protection(reference, size)
        if reference is not None and remove_enclosed
        else None
    )
    raw_frames = sorted(raw_dir.glob("原始帧-*.png"))
    keys = []
    for index, source in enumerate(raw_frames, 1):
        with Image.open(source) as decoded:
            original = decoded.convert("RGB")
        if original.size != (size, size):
            border_pixels = np.asarray(original)
            color = tuple(int(x) for x in np.median(np.vstack((border_pixels[0], border_pixels[-1])), axis=0))
            canvas = Image.new("RGB", (size, size), color)
            canvas.paste(original, ((size - original.width) // 2, (size - original.height) // 2))
            original = canvas
        rgb = np.asarray(original)
        background, distance, background_threshold, key = edge_background(rgb, remove_chroma=remove_chroma)
        keys.append(key)
        if edge_clean_threshold > 0:
            background = clean_dark_edge_halo(
                background,
                distance,
                edge_clean_threshold,
                edge_clean_passes,
            )
        # Distance to a white key must never be interpreted as darkness.
        if remove_dark_blocks and key.max() <= 80:
            background |= remove_enclosed_dark_blocks(
                distance,
                background_threshold,
            )
        if protection is not None:
            current_protection = dynamic_foreground_protection(distance)
            current_protection |= protection
            background |= (distance <= 115.0) & ~current_protection
        alpha = feather_alpha(background, edge_contract, edge_feather)
        if unmatte:
            rgb = unmatte_against_key(rgb, alpha, key)
        else:
            rgb = rgb.copy()
            rgb[alpha == 0] = 255
        rgba = np.dstack((rgb, alpha))
        frame = Image.fromarray(rgba)
        if grid_cell is not None or padding:
            pad = round(24 * size / cell_width) if grid_cell is not None else padding
            if not 0 < 2 * pad < size:
                raise ValueError("grid too small for 24px cell margin")
            padded = Image.new("RGBA", (size, size))
            padded.alpha_composite(frame.resize((size - 2*pad,) * 2, Image.Resampling.LANCZOS), (pad, pad))
            frame = padded
        frame.save(
            alpha_dir / f"透明帧-{index:03d}.png",
            optimize=True,
        )
    shutil.rmtree(raw_dir)
    return len(raw_frames), np.median(keys, axis=0) if keys else None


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


def inspect_gif(path: Path, key=None) -> dict:
    with Image.open(path) as image:
        return inspect_frames(image, path.stat().st_size, key)


def inspect_frames(image, byte_count, key):
    suspected = []
    check_screen = key is not None and green_or_magenta(key)
    initial = dict(image.info)
    visible = set()
    durations: list[int] = []
    transparent_frames = 0
    empty_frames = 0
    edge_touch_frames = 0
    for index in range(image.n_frames):
        image.seek(index)
        durations.append(int(image.info.get("duration", 0)))
        rgba = image.convert("RGBA")
        visible.add(hashlib.sha256(rgba.convert("RGBa").tobytes()).digest())
        if check_screen:
            pixels_rgba = np.asarray(rgba)
            close = np.max(np.abs(pixels_rgba[:, :, :3].astype(np.float32) - key), axis=2) <= 50
            count = int(np.count_nonzero(close & (pixels_rgba[:, :, 3] > 0)))
            if count:
                suspected.append({"index": index, "pixels": count})
        alpha = rgba.getchannel("A")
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
        "distinct_frames": len(visible),
        "loop": initial.get("loop"),
        "transparency": initial.get("transparency"),
        "transparent_frames": transparent_frames,
        "empty_frames": empty_frames,
        "edge_touch_frames": edge_touch_frames,
        "bytes": byte_count,
        "screen_rgb": [int(v) for v in key] if check_screen else None,
        "possible_key_residue": suspected,
    }


def verify(info: dict, size: int, max_bytes: int, duration=4) -> None:
    if info["distinct_frames"] < 2:
        raise ValueError("GIF has no visible animation")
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
    if abs(info["duration_ms"] - round(duration * 1000)) > 100:
        raise ValueError(f"GIF duration differs from {duration}s")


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
    parser.add_argument("--remove-enclosed-for", action="append", default=[], metavar="STEM",
                        help="Remove enclosed green/magenta for a reviewed video stem. Repeat per stem")
    parser.add_argument("--padding", type=int, default=0, help="Inset the entire animation by N output pixels")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--backend", choices=["auto", "opencv", "ffmpeg"], default="auto")
    parser.add_argument("--grid-labels", nargs=9, help="Split one reviewed 3x3 video by rows, using nine labels")
    return parser.parse_args()


def convert(args, video, label, grid_cell, backend, frame_dest, output):
    reference = find_reference(args.reference_dir, label)
    with TemporaryDirectory(dir=frame_dest.parent) as tmp, TemporaryDirectory(dir=output.parent) as draft:
        candidate = Path(draft) / "encoded.gif"
        current_fps = None
        for fps, colors, lossy in PROFILES:
            if round(args.duration * fps) < 2:
                continue
            if fps != current_fps:
                frame_root = Path(tmp) / f"frames-{fps}"
                count, key = extract_frames(
                    video, frame_root, fps, args.size, reference, label in args.remove_enclosed,
                    args.edge_contract, args.edge_feather, args.duration, args.unmatte,
                    args.edge_clean_threshold, args.edge_clean_passes,
                    label in args.remove_enclosed_dark_blocks, backend, grid_cell,
                    remove_chroma=label in args.remove_enclosed_for, padding=args.padding,
                )
                current_fps = fps
                if count < 2:
                    raise ValueError("Insufficient decoded frames")
            alpha_dir = frame_root / "透明帧"
            if backend == "opencv":
                from sticker_animation import encode as pillow_encode
                frames = []
                for path in sorted(alpha_dir.glob("*.png")):
                    with Image.open(path) as image:
                        frames.append(image.convert("RGBA"))
                ticks = round(args.duration * 100)
                marks = [round(i * ticks / count) for i in range(count + 1)]
                delays = [10 * (y - x) for x, y in zip(marks, marks[1:])]
                candidate.write_bytes(pillow_encode(frames, delays, colors))
            else:
                encode(alpha_dir, candidate, fps, colors, lossy)
            if candidate.stat().st_size < args.max_bytes:
                break
        else:
            raise ValueError(f"{label}: no encoding profile met timing and size constraints")
        info = inspect_gif(candidate, key)
        verify(info, args.size, args.max_bytes, args.duration)
        frame_root.rename(frame_dest)
        candidate.replace(output)
    return dict(label=label, output=str(output), backend=backend, fps=current_fps,
                sha256=hashlib.sha256(output.read_bytes()).hexdigest(), source_frames=count,
                enclosed_key_removal=label in args.remove_enclosed_for,
                visual_review="pending", **info)


def main() -> None:
    args = parse_args()
    if not math.isfinite(args.duration) or args.duration < .2 or args.size <= 0 or args.max_bytes <= 0:
        raise ValueError("invalid duration, size or byte limit")
    if args.padding < 0 or 2 * args.padding >= args.size or (args.grid_labels and args.padding):
        raise ValueError("choose a nonnegative inset below half the size, only for single-cell videos")
    backend = args.backend
    if backend == "auto":
        backend = ("ffmpeg" if not args.grid_labels and shutil.which("ffmpeg") and
                   shutil.which("gifsicle") else "opencv")
    jobs = [(video, video.stem, None) for video in args.inputs]
    if args.grid_labels:
        if len(args.inputs) != 1 or backend != "opencv":
            raise ValueError("grid requires one source and OpenCV")
        if any("/" in label or "\\" in label or not label.strip() for label in args.grid_labels):
            raise ValueError("use nonempty labels without path separators")
        jobs = [(args.inputs[0], f"{i+1:02d}-{name}", i) for i, name in enumerate(args.grid_labels)]
    if len({label.casefold() for _, label, _ in jobs}) != len(jobs):
        raise ValueError("duplicate names")
    selected = set(args.remove_enclosed) | set(args.remove_enclosed_dark_blocks)
    if selected.intersection(args.remove_enclosed_for):
        raise ValueError("do not combine key removal and other enclosed cleanup on the same video")
    selected.update(args.remove_enclosed_for)
    unknown = selected.difference(label for _, label, _ in jobs)
    if unknown:
        raise ValueError(f"unknown cleanup label(s): {', '.join(sorted(unknown))}")
    for label in args.remove_enclosed:
        if find_reference(args.reference_dir, label) is None:
            raise ValueError(f"{label} needs a matching reference")
    frames_dir = args.frames_dir or args.out_dir / "透明帧"
    summary = args.out_dir / "转换汇总.json"
    if summary.exists() and not args.overwrite:
        raise FileExistsError(summary)
    targets = []
    for video, label, grid_cell in jobs:
        if not video.is_file():
            raise FileNotFoundError(video)
        output = args.out_dir / f"{label}-{args.size}x{args.size}-透明.gif"
        frame_dest = frames_dir / label
        if frame_dest.exists() or (output.exists() and not args.overwrite):
            raise FileExistsError(f"preserve old results, use new output and frame directories for {label}")
        if output.resolve() in {p.resolve() for p in args.inputs}:
            raise ValueError("output cannot replace a source")
        targets.append((video, label, grid_cell, backend, frame_dest, output))
    frames_dir.mkdir(parents=True, exist_ok=True)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for job in targets:
        info = convert(args, *job)
        results.append(info)
        if info["possible_key_residue"]:
            print(f"{info['label']}: {len(info['possible_key_residue'])} 帧存在近键色，请对照原片核实")
        print(info["output"], info["bytes"], "bytes", info["duration_ms"], "ms")
    summary.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
