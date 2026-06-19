#!/usr/bin/env python3
"""Remove a flat chroma background and make transparent sticker sizes."""

from __future__ import annotations

import argparse
import os
import subprocess
import tempfile
from pathlib import Path

from PIL import Image


def image_has_transparency(image: Image.Image) -> bool:
    if "A" not in image.getbands():
        return False
    low, high = image.getchannel("A").getextrema()
    return low < 255 and high > 0


def remove_chroma(source: Path, output: Path, edge_contract: int) -> None:
    codex_home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    helper = codex_home / "skills/.system/imagegen/scripts/remove_chroma_key.py"
    if not helper.exists():
        raise FileNotFoundError(f"imagegen chroma helper not found: {helper}")

    command = [
        "python3",
        str(helper),
        "--input",
        str(source),
        "--out",
        str(output),
        "--auto-key",
        "border",
        "--soft-matte",
        "--transparent-threshold",
        "12",
        "--opaque-threshold",
        "220",
        "--despill",
        "--force",
    ]
    if edge_contract:
        command.extend(["--edge-contract", str(edge_contract)])
    subprocess.run(command, check=True)


def fit_complete_canvas(image: Image.Image, size: int) -> Image.Image:
    image = image.convert("RGBA")
    scale = min(size / image.width, size / image.height)
    resized = image.resize(
        (
            max(1, round(image.width * scale)),
            max(1, round(image.height * scale)),
        ),
        Image.Resampling.LANCZOS,
    )
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    position = ((size - resized.width) // 2, (size - resized.height) // 2)
    canvas.alpha_composite(resized, position)
    return canvas


def verify(output: Path, size: int) -> None:
    image = Image.open(output).convert("RGBA")
    if image.size != (size, size):
        raise ValueError(f"{output}: expected {size}x{size}, got {image.size}")

    alpha = image.getchannel("A")
    if alpha.getbbox() is None:
        raise ValueError(f"{output}: no visible foreground remains")

    corners = (
        alpha.getpixel((0, 0)),
        alpha.getpixel((size - 1, 0)),
        alpha.getpixel((0, size - 1)),
        alpha.getpixel((size - 1, size - 1)),
    )
    if any(value != 0 for value in corners):
        raise ValueError(f"{output}: one or more corners are not transparent")


def prepare(source: Path, output: Path, size: int, edge_contract: int) -> None:
    if not source.is_file():
        raise FileNotFoundError(source)

    with Image.open(source) as original:
        already_transparent = image_has_transparency(original)

    with tempfile.TemporaryDirectory(prefix="wechat-sticker-") as temp_dir:
        transparent_source = Path(temp_dir) / "transparent.png"
        if already_transparent:
            with Image.open(source) as image:
                image.convert("RGBA").save(transparent_source)
        else:
            remove_chroma(source, transparent_source, edge_contract)

        with Image.open(transparent_source) as image:
            final = fit_complete_canvas(image, size)
            output.parent.mkdir(parents=True, exist_ok=True)
            final.save(output, "PNG", optimize=True, compress_level=9)

    verify(output, size)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Remove a flat chroma background while preserving the complete "
            "composition, then output transparent square PNG stickers."
        )
    )
    parser.add_argument("inputs", nargs="+", type=Path, help="Input PNG files.")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument(
        "--sizes",
        nargs="+",
        type=int,
        default=[240],
        help="Output square sizes. Default: 240. Example: --sizes 240 500",
    )
    parser.add_argument("--edge-contract", type=int, choices=range(0, 5), default=0)
    args = parser.parse_args()
    if any(size <= 0 for size in args.sizes):
        parser.error("all sizes must be positive integers")
    args.sizes = list(dict.fromkeys(args.sizes))
    return args


def main() -> None:
    args = parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    for source in args.inputs:
        for size in args.sizes:
            stem = source.stem
            for known_size in (240, 500):
                suffix = f"-{known_size}"
                if stem.endswith(suffix):
                    stem = stem[: -len(suffix)]
                    break
            output = args.out_dir / f"{stem}-{size}.png"
            prepare(source, output, size, args.edge_contract)
            image = Image.open(output).convert("RGBA")
            visible_bbox = image.getchannel("A").getbbox()
            print(
                f"{output} | {image.width}x{image.height} | "
                f"mode=RGBA | alpha_bbox={visible_bbox}"
            )


if __name__ == "__main__":
    main()
