#!/usr/bin/env python3
"""Export one or several transparent PNG sizes from each original, without re-keying."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unicodedata

from PIL import Image, ImageChops

from sticker_matte import check_alpha, contrast_warnings, fit_canvas, load_static, remove_key


def verify(path, size):
    with Image.open(path) as image:
        if image.format != "PNG" or image.mode != "RGBA" or image.size != (size, size):
            raise ValueError(f"{path}: expected {size}×{size} RGBA PNG")
        return check_alpha(image).copy()


def prepare(source, output, size, edge_contract):
    """Backward-compatible single-file API."""
    final = fit_canvas(remove_key(load_static(source), contract=edge_contract), size)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as stream:
        final.save(stream, "PNG", optimize=True)
    verify(output, size)


def record(image, path, source, size, seen):
    alpha = image.getchannel("A")
    box = alpha.getbbox()
    digest = hashlib.sha256(image.tobytes()).hexdigest()
    warnings = contrast_warnings(image)
    if digest in seen:
        warnings.append(f"与 {seen[digest]} 的像素一致")
    seen[digest] = path.name
    if min(box[0], box[1], size - box[2], size - box[3]) <= 1:
        warnings.append("主体触边或接近边缘")
    if max(box[2] - box[0], box[3] - box[1]) < .50 * size:
        warnings.append("主体偏小，请检查留白")
    return dict(file=str(path), source=str(source), size=size, alpha_bbox=box,
                rgba_sha256=digest, warnings=warnings)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--sizes", nargs="+", type=int, default=[240])
    parser.add_argument("--edge-contract", type=int, choices=range(5), default=0)
    cleanup = parser.add_mutually_exclusive_group()
    cleanup.add_argument("--remove-enclosed-key", action="store_true",
                         help="Remove enclosed key color in every keyed input")
    cleanup.add_argument("--remove-enclosed-for", action="append", metavar="STEM", default=[],
                         help="Remove enclosed key color only for this input stem. Repeat as needed")
    parser.add_argument("--pixel-art", action="store_true")
    parser.add_argument("--pack", action="store_true",
                        help="New folder with transparent-N/, native previews and audit.json")
    args = parser.parse_args()
    sizes = list(dict.fromkeys(args.sizes))
    if min(sizes) <= 0:
        parser.error("sizes must be positive")
    target = args.out_dir
    if args.pack and target.exists():
        parser.error("use a new pack directory")
    stems = [source.stem for source in args.inputs]
    selected = set(args.remove_enclosed_for)
    unknown = selected.difference(stems)
    if unknown:
        parser.error(f"unknown source stem(s): {', '.join(sorted(unknown))}")
    if not args.pack:
        stems = [stem[:-4] if stem.endswith(("-240", "-500")) else stem for stem in stems]
    if len({unicodedata.normalize("NFC", stem).casefold() for stem in stems}) != len(stems):
        parser.error("duplicate output names")
    preview_size = 240 if 240 in sizes else min(sizes)
    cols = min(4, len(stems))
    step = min(preview_size, 500) + 12
    dims = (cols * step + 12, math.ceil(len(stems) / cols) * step + 12)
    sheets = {}
    if args.pack:
        sheets = {name: Image.new("RGB", dims, color)
                  for name, color in (("浅色", "#f5f5f5"), ("深色", "#191919"))}
    target.parent.mkdir(parents=True, exist_ok=True)
    rows, seen, files = [], {}, []
    with TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp) / "output"
        for i, (source, stem) in enumerate(zip(args.inputs, stems)):
            try:
                original = load_static(source)
                enclosed = args.remove_enclosed_key or source.stem in selected
                transparent = remove_key(original, enclosed=enclosed, contract=args.edge_contract)
            except (ValueError, OSError) as exc:
                parser.error(f"{source}: {exc}")
            for size in sizes:
                rel = Path(f"transparent-{size}/{stem}.png" if args.pack else f"{stem}-{size}.png")
                if (target / rel).exists():
                    parser.error(f"refusing to replace {target / rel}")
                path = stage / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                final = fit_canvas(transparent, size, args.pixel_art)
                final.save(path, "PNG", optimize=True)
                decoded = verify(path, size)
                row = record(decoded, rel, source, size, seen)
                row.update(bytes=path.stat().st_size, source_size=original.size,
                           alpha_source="native" if original.getchannel("A").getextrema()[0] < 255 else "key")
                if row["alpha_source"] == "key":
                    row["enclosed_key_removal"] = enclosed
                    key = original.getpixel((0, 0))[:3]
                    diff = ImageChops.difference(decoded.convert("RGB"), Image.new("RGB", decoded.size, key))
                    r, green, blue = diff.split()
                    near = ImageChops.lighter(ImageChops.lighter(r, green), blue)
                    residual = ImageChops.multiply(near.point(lambda x: 255 if x <= 42 else 0),
                                                   decoded.getchannel("A").point(lambda x: 255 if x >= 64 else 0))
                    row["key_like_pixels"] = residual.histogram()[255]
                    if row["key_like_pixels"]:
                        row["warnings"].append(f"疑似封闭键色 {row['key_like_pixels']} 像素，请对照原图")
                if max(original.size) < size:
                    row["warnings"].append("源图小于输出尺寸，存在放大")
                rows.append(row)
                files.append(rel)
                if size == preview_size and sheets:
                    decoded.thumbnail((step - 12, step - 12))
                    for sheet in sheets.values():
                        sheet.paste(decoded, (12 + i % cols * step, 12 + i // cols * step), decoded)
        if args.pack:
            (stage / "previews").mkdir()
            for name, sheet in sheets.items():
                sheet.save(stage / "previews" / f"{name}底总览.png")
            report = dict(files=rows, technical_status="passed", visual_review="pending",
                          user_acceptance="pending", platform_acceptance="not_checked")
            (stage / "audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            stage.rename(target)
        else:
            target.mkdir(parents=True, exist_ok=True)
            for rel in files:
                (stage / rel).rename(target / rel)
    for row in rows:
        print(target / row["file"], row["alpha_bbox"], *row["warnings"])


if __name__ == "__main__":
    main()
