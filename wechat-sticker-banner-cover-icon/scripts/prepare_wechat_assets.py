#!/usr/bin/env python3
"""Prepare five WeChat sticker pack presentation deliverables."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from sticker_matte import contrast_warnings, corners, load_static, remove_key


SPECS = {
    "banner": ((750, 400), 499_999),
    "cover": ((240, 240), 499_999),
    "icon": ((50, 50), 99_999),
    "appreciation_guide": ((750, 560), 499_999),
    "appreciation_thanks": ((750, 750), 499_999),
}


def resample_filter() -> Image.Resampling:
    return getattr(Image, "Resampling", Image).LANCZOS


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


def save_opaque(source: Path, output: Path, kind: str) -> str:
    image = load_static(source)
    if image.getchannel("A").getbbox() is None:
        raise ValueError(f"{kind}: empty artwork")
    canvas = Image.new("RGBA", image.size, (250, 244, 234, 255))
    canvas.alpha_composite(image)
    final = center_crop(canvas.convert("RGB"), SPECS[kind][0])

    for quality in range(92, 49, -4):
        final.save(output, "JPEG", quality=quality, optimize=True, progressive=True)
        if output.stat().st_size <= SPECS[kind][1]:
            # Compare decoded scenes before cropping them to different aspect ratios.
            digest = hashlib.sha256(str(canvas.size).encode("ascii"))
            digest.update(canvas.tobytes())
            return digest.hexdigest()
    raise ValueError(f"{kind} could not be compressed below its size limit")


def save_transparent(
    source: Path, output: Path, kind: str, occupancy: float
) -> None:
    image = remove_key(load_static(source))
    final = fit_transparent(image, SPECS[kind][0], occupancy)
    final.save(output, "PNG", optimize=True, compress_level=9)

    if output.stat().st_size <= SPECS[kind][1]:
        return

    for colors in (256, 128):
        compact = final.quantize(colors=colors, method=Image.Quantize.FASTOCTREE)
        compact.convert("RGBA").save(output, "PNG", optimize=True, compress_level=9)
        if output.stat().st_size <= SPECS[kind][1]:
            return
    raise ValueError(f"{kind} could not be compressed below its size limit")


def verify(path: Path, kind: str) -> None:
    with Image.open(path) as saved:
        expected = ("PNG", "RGBA") if kind in {"cover", "icon"} else ("JPEG", "RGB")
        if (saved.format, saved.mode) != expected:
            raise ValueError(f"{kind}: expected {expected}")
        image = saved.copy()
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
        alpha = image.convert("RGBA").getchannel("A")
        if alpha.getbbox() is None or any(corners(alpha)):
            raise ValueError(f"{kind}: expected a visible subject and four transparent corners")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--banner", type=Path)
    parser.add_argument("--cover", type=Path)
    parser.add_argument("--icon", type=Path)
    parser.add_argument("--appreciation-guide", type=Path)
    parser.add_argument("--appreciation-thanks", type=Path)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--description")
    parser.add_argument("--appreciation")
    parser.add_argument("--previews", action="store_true")
    args = parser.parse_args()
    if not any(
        (
            args.description is not None, args.appreciation is not None,
            args.banner,
            args.cover,
            args.icon,
            args.appreciation_guide,
            args.appreciation_thanks,
        )
    ):
        parser.error(
            "provide copy or at least one asset input: --banner, --cover, --icon, "
            "--appreciation-guide, or --appreciation-thanks"
        )
    return args


def make_previews(outputs, folder, scenes):
    folder.mkdir(exist_ok=True)
    files, warnings = {}, []
    for kind, path in outputs.items():
        with Image.open(path) as image:
            alerts = contrast_warnings(image) if kind in {"cover", "icon"} else []
            files[kind] = dict(file=path.name, format=image.format, size=image.size,
                               bytes=path.stat().st_size, warnings=alerts)
            for warning in alerts:
                print(f"{kind}: {warning}")
    if ("appreciation_guide" in scenes and
            scenes["appreciation_guide"] == scenes.get("appreciation_thanks")):
        warnings.append("赞赏引导和致谢的原画相同，请分别检查动作、道具和构图")
        print(warnings[-1])
    report = dict(files=files, warnings=warnings, technical_status="passed",
                  visual_review="pending", user_acceptance="pending", platform_acceptance="not_checked")
    (folder / "检查.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                      encoding="utf-8")
    transparent = [outputs[k] for k in ("cover", "icon") if k in outputs]
    if transparent:
        images = [load_static(path) for path in transparent]
        width = sum(im.width + 12 for im in images) + 12
        height = max(im.height for im in images) + 24
        preview = Image.new("RGB", (width, height * 2), "#f5f5f5")
        preview.paste("#191919", (0, height, width, height * 2))
        x = 12
        for image in images:
            y = (height - image.height) // 2
            for top in (y, y + height):
                preview.paste(image, (x, top), image)
            x += image.width + 12
        preview.save(folder / "透明配图-原尺寸浅深底.png")
    if {"appreciation_guide", "appreciation_thanks"} <= outputs.keys():
        preview = Image.new("RGB", (762, 375), "#ececec")
        for x, kind in ((0, "appreciation_guide"), (387, "appreciation_thanks")):
            with Image.open(outputs[kind]) as image:
                image.thumbnail((375, 375))
                preview.paste(image, (x, (375 - image.height) // 2))
        preview.save(folder / "赞赏引导与致谢.jpg", quality=95)


def main():
    args = parse_args()
    lines = []
    for field, value, minimum, maximum in (("表情专辑介绍", args.description, 1, 80),
                                         ("赞赏引导语", args.appreciation, 5, 15)):
        if value is None:
            continue
        if not minimum <= len(value.strip()) <= maximum or any(c in value for c in "\r\n\t"):
            raise ValueError(f"{field} 需要 {minimum} 至 {maximum} 个字符的单行文字")
        lines.append(f"{field}：{value.strip()}")
    target = args.out_dir
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp)
        outputs, scenes = {}, {}
        for kind, ((width, height), _) in SPECS.items():
            source = getattr(args, kind)
            if not source:
                continue
            stem = "wechat-sticker-" + kind.replace("_", "-") + f"-{width}x{height}"
            if kind in ("cover", "icon"):
                path = stage / (stem + ".png")
                save_transparent(source, path, kind, 0.82 if kind == "cover" else 0.88)
            else:
                path = stage / (stem + ".jpg")
                scenes[kind] = save_opaque(source, path, kind)
            verify(path, kind)
            outputs[kind] = path
        if lines:
            (stage / "文案.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        if args.previews and outputs:
            make_previews(outputs, stage / "预览", scenes)
        files = [(p, target / p.relative_to(stage)) for p in stage.rglob("*") if p.is_file()]
        for _, dest in files:
            if dest.exists() or dest.is_symlink():
                raise FileExistsError(f"请使用新目录，拒绝覆盖 {dest}")
        for path, dest in files:
            dest.parent.mkdir(parents=True, exist_ok=True)
            path.rename(dest)
            print(dest, dest.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
