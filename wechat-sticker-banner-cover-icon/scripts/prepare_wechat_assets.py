#!/usr/bin/env python3
"""Prepare five WeChat sticker pack presentation deliverables."""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image


SPECS = {
    "banner": ((750, 400), 500 * 1024),
    "cover": ((240, 240), 500 * 1024),
    "icon": ((50, 50), 100 * 1024),
    "appreciation_guide": ((750, 560), 500 * 1024),
    "appreciation_thanks": ((750, 750), 500 * 1024),
}


def resample_filter() -> Image.Resampling:
    return Image.Resampling.LANCZOS


def center_crop(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    target_w, target_h = size
    scale = max(target_w / image.width, target_h / image.height)
    resized = image.resize(
        (round(image.width * scale), round(image.height * scale)),
        resample_filter(),
    )
    left = (resized.width - target_w) // 2
    top = (resized.height - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))


def alpha_bbox(image: Image.Image) -> tuple[int, int, int, int]:
    if image.mode != "RGBA":
        raise ValueError("transparent input must use an RGBA alpha channel")
    bbox = image.getchannel("A").getbbox()
    if bbox is None:
        raise ValueError("transparent input contains no visible subject")
    return bbox


def fit_transparent(
    image: Image.Image, size: tuple[int, int], occupancy: float
) -> Image.Image:
    image = image.convert("RGBA")
    subject = image.crop(alpha_bbox(image))
    max_w = round(size[0] * occupancy)
    max_h = round(size[1] * occupancy)
    scale = min(max_w / subject.width, max_h / subject.height)
    subject = subject.resize(
        (max(1, round(subject.width * scale)), max(1, round(subject.height * scale))),
        resample_filter(),
    )
    canvas = Image.new("RGBA", size, (0, 0, 0, 0))
    position = ((size[0] - subject.width) // 2, (size[1] - subject.height) // 2)
    canvas.alpha_composite(subject, position)
    return canvas


def save_opaque(source: Path, output: Path, kind: str) -> None:
    image = Image.open(source).convert("RGBA")
    canvas = Image.new("RGBA", image.size, (250, 244, 234, 255))
    canvas.alpha_composite(image)
    final = center_crop(canvas.convert("RGB"), SPECS[kind][0])

    for quality in range(92, 49, -4):
        final.save(output, "JPEG", quality=quality, optimize=True, progressive=True)
        if output.stat().st_size <= SPECS[kind][1]:
            return
    raise ValueError(f"{kind} could not be compressed below its size limit")


def save_transparent(
    source: Path, output: Path, kind: str, occupancy: float
) -> None:
    image = Image.open(source)
    if "A" not in image.getbands():
        raise ValueError(f"{kind} input has no alpha channel")
    final = fit_transparent(image, SPECS[kind][0], occupancy)
    final.save(output, "PNG", optimize=True, compress_level=9)

    if output.stat().st_size <= SPECS[kind][1]:
        return

    for colors in (256, 128):
        compact = final.quantize(colors=colors, method=Image.Quantize.FASTOCTREE)
        compact.save(output, "PNG", optimize=True, compress_level=9)
        if output.stat().st_size <= SPECS[kind][1]:
            return
    raise ValueError(f"{kind} could not be compressed below its size limit")


def verify(path: Path, kind: str) -> None:
    image = Image.open(path)
    expected_size, max_bytes = SPECS[kind]
    if image.size != expected_size:
        raise ValueError(f"{kind}: expected {expected_size}, got {image.size}")
    if path.stat().st_size > max_bytes:
        raise ValueError(f"{kind}: file exceeds {max_bytes} bytes")
    if kind in {"banner", "appreciation_guide", "appreciation_thanks"}:
        if "A" in image.getbands():
            raise ValueError(f"{kind} must be opaque")
    if kind in {"cover", "icon"}:
        if "A" not in image.getbands() and image.mode != "P":
            raise ValueError(f"{kind}: transparent output is required")
        if image.convert("RGBA").getpixel((0, 0))[3] != 0:
            raise ValueError(f"{kind}: top-left corner is not transparent")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--banner", type=Path)
    parser.add_argument("--cover", type=Path)
    parser.add_argument("--icon", type=Path)
    parser.add_argument("--appreciation-guide", type=Path)
    parser.add_argument("--appreciation-thanks", type=Path)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    if not any(
        (
            args.banner,
            args.cover,
            args.icon,
            args.appreciation_guide,
            args.appreciation_thanks,
        )
    ):
        parser.error(
            "provide at least one asset input: --banner, --cover, --icon, "
            "--appreciation-guide, or --appreciation-thanks"
        )
    return args


def main() -> None:
    args = parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[tuple[str, Path]] = []

    if args.banner:
        path = args.out_dir / "wechat-sticker-banner-750x400.jpg"
        save_opaque(args.banner, path, "banner")
        outputs.append(("banner", path))
    if args.cover:
        path = args.out_dir / "wechat-sticker-cover-240x240.png"
        save_transparent(args.cover, path, "cover", 0.82)
        outputs.append(("cover", path))
    if args.icon:
        path = args.out_dir / "wechat-sticker-icon-50x50.png"
        save_transparent(args.icon, path, "icon", 0.88)
        outputs.append(("icon", path))
    if args.appreciation_guide:
        path = args.out_dir / "wechat-sticker-appreciation-guide-750x560.jpg"
        save_opaque(args.appreciation_guide, path, "appreciation_guide")
        outputs.append(("appreciation_guide", path))
    if args.appreciation_thanks:
        path = args.out_dir / "wechat-sticker-appreciation-thanks-750x750.jpg"
        save_opaque(args.appreciation_thanks, path, "appreciation_thanks")
        outputs.append(("appreciation_thanks", path))

    for kind, path in outputs:
        verify(path, kind)
        image = Image.open(path)
        alpha = "yes" if image.convert("RGBA").getextrema()[3] != (255, 255) else "no"
        print(
            f"{kind}: {path} | {image.width}x{image.height} | "
            f"{path.stat().st_size} bytes | alpha={alpha}"
        )


if __name__ == "__main__":
    main()
