#!/usr/bin/env python3
"""Layer captions, encode fixed-size GIFs, and review the exact delivered revision.

Pillow + numpy only. Never calls a model or changes source files.
"""
from __future__ import annotations
import argparse
import hashlib
import io
import json
import math
import re
from pathlib import Path
from statistics import median
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageSequence


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def visible_digest(frame):
    return hashlib.sha256(frame.convert("RGBa").tobytes()).digest()


def read_frames(path, grid=None, frame_ms=250, normalize_grid=False):
    path = Path(path)
    if path.is_dir():
        if grid:
            raise ValueError("Use a single atlas with --grid")
        sources = sorted(path.glob('*.png'), key=lambda p: [
            (0, int(t)) if t.isdecimal() else (1, t.casefold()) for t in re.split(r"(\d+)", p.name)
        ])
        frames = []
        for source in sources:
            with Image.open(source) as im:
                if getattr(im, "n_frames", 1) != 1:
                    raise ValueError(f"Expected a static PNG frame: {source}")
                frames.append(im.convert('RGBA').copy())
        durations = [frame_ms] * len(frames)
    else:
        with Image.open(path) as im:
            if grid:
                cols, rows = grid
                if cols < 1 or rows < 1:
                    raise ValueError('Grid dimensions must be positive')
                if im.width % cols or im.height % rows:
                    if not normalize_grid:
                        raise ValueError('Atlas dimensions must be divisible by its grid; inspect the actual layout before --normalize-grid')
                    # One whole-sheet transform preserves relative coordinates; never fit each pose.
                    im = im.resize((math.ceil(im.width/cols)*cols, math.ceil(im.height/rows)*rows), Image.Resampling.LANCZOS)
                w, h = im.width // cols, im.height // rows
                atlas = im.convert("RGBA")
                frames = [atlas.crop((c*w, r*h, (c+1)*w, (r+1)*h))
                          for r in range(rows) for c in range(cols)]
                durations = [frame_ms] * len(frames)
            else:
                frames, durations = [], []
                for frame in ImageSequence.Iterator(im):
                    frames.append(frame.convert('RGBA').copy())
                    durations.append(int(frame.info.get('duration', frame_ms)))
    if len(frames) < 2 or any(f.size != frames[0].size for f in frames):
        raise ValueError('Need at least two frames on one shared canvas')
    if any(ms <= 0 or ms % 10 for ms in durations):
        raise ValueError('GIF frame durations must be positive multiples of 10ms')
    return frames, durations


def remove_edge_key(frame, color, tolerance=48):
    """Remove only edge-connected chroma pixels. Never global white/black deletion."""
    rgb = np.asarray(frame.convert('RGBA')).copy()
    key = np.array(tuple(int(color.lstrip('#')[i:i+2], 16) for i in (0, 2, 4)))
    candidate = np.max(np.abs(rgb[:, :, :3].astype(int) - key), axis=2) <= tolerance
    h, w = candidate.shape
    marked = np.zeros((h, w), bool)
    stack = [(x, y) for x in range(w) for y in (0, h-1)]
    stack += [(x, y) for y in range(h) for x in (0, w-1)]
    while stack:
        x, y = stack.pop()
        if not (0 <= x < w and 0 <= y < h) or marked[y, x] or not candidate[y, x]:
            continue
        marked[y, x] = True
        stack.extend(((x-1, y), (x+1, y), (x, y-1), (x, y+1)))
    rgb[marked, 3] = 0
    return Image.fromarray(rgb)


def caption_layer(size, text, font_path, style='classic'):
    layer = Image.new('RGBA', (size, size))
    if not text:
        return layer, 0
    if any(c in text for c in "\r\n\t"):
        raise ValueError("Caption must be a single line")
    if not font_path:
        raise ValueError('A local CJK font is required for captions')
    colors = {'classic': ('#171717', '#FFF9EF'), 'cute': ('#9A3557', '#FFF9EF'),
              'heritage': ('#4B3525', '#FFF2D6'), 'brush': ('#27231F', '#FFF9EF')}
    fill, outline = colors[style]
    point = round(size * .14)
    stroke = 0 if style == 'brush' else max(1, round(size * .007))
    draw = ImageDraw.Draw(layer)
    while point >= 10:
        font = ImageFont.truetype(str(font_path), point)
        box = draw.textbbox((0, 0), text, font=font, stroke_width=stroke)
        if box[2]-box[0] <= size*.88:
            break
        point -= 1
    else:
        raise ValueError('Caption is too long for this canvas')
    height = box[3]-box[1]
    y = size - max(8, round(size*.045)) - height - box[1]
    x = (size-(box[2]-box[0]))/2 - box[0]
    draw.text((round(x), round(y)), text, font=font, fill=fill,
              stroke_width=stroke, stroke_fill=outline)
    return layer, height + max(16, round(size*.09))


def encode(frames, durations, colors):
    """Keep visible RGB at the binary GIF alpha cutoff, including dark outlines."""
    if not 1 <= colors <= 255:
        raise ValueError("Use 1 to 255 colors and reserve one entry for transparency")
    w, h = frames[0].size
    sample = Image.new("RGB", (w * len(frames), h))
    masks = []
    for i, frame in enumerate(frames):
        transparent = frame.getchannel("A").point(lambda a: 255 if a < 128 else 0)
        # Exclude hidden RGB noise from the shared palette without blending
        # partially transparent pixels against a light (or dark) matte.
        rgb = frame.convert("RGB")
        rgb.paste((0, 0, 0), mask=transparent)
        sample.paste(rgb, (i * w, 0))
        masks.append(transparent)
    palette = sample.quantize(colors=colors, method=Image.Quantize.MEDIANCUT)
    clear_index = palette.getextrema()[1] + 1
    entries = palette.getpalette()[:3 * clear_index]
    # The transparency index must exist even in small local color tables.
    palette.putpalette(entries + [0, 0, 0])
    indexed = []
    for i, transparent in enumerate(masks):
        p = palette.crop((i * w, 0, (i + 1) * w, h))
        p.paste(clear_index, mask=transparent)
        indexed.append(p)
    out = io.BytesIO()
    indexed[0].save(out, format='GIF', save_all=True, append_images=indexed[1:],
                    duration=durations, loop=0, disposal=2, transparency=clear_index,
                    background=clear_index, optimize=False)
    return out.getvalue()


def caption_still(args):
    """Create a reusable text layer and captioned master on the same canvas."""
    from sticker_matte import load_static, remove_key
    from tempfile import TemporaryDirectory

    source = remove_key(load_static(args.input))
    if args.out_dir.exists() or args.size < 64 or not args.caption.strip():
        raise ValueError("Use a new directory, a nonempty caption and a size of at least 64")
    layer, reserved = caption_layer(args.size, args.caption, args.font, args.caption_style)
    room = args.size - reserved
    if room <= 0:
        raise ValueError("Caption leaves no room for the artwork")
    if args.layout == "overlay":
        room = args.size
    scale = min(args.size / source.width, room / source.height)
    dims = (max(1, round(source.width*scale)), max(1, round(source.height*scale)))
    drawing = Image.new("RGBA", layer.size)
    sampling = Image.Resampling.NEAREST if args.pixel else Image.Resampling.LANCZOS
    drawing.alpha_composite(source.resize(dims, sampling),
                            ((args.size-dims[0])//2, (room-dims[1])//2))
    overlap = (np.asarray(drawing.getchannel("A")) > 64) & (np.asarray(layer.getchannel("A")) > 64)
    if overlap.any():
        raise ValueError("Caption overlaps visible artwork. Use --layout reserve or adjust the source")
    args.out_dir.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.out_dir.parent) as tmp:
        target = Path(tmp) / "layers"
        target.mkdir()
        drawing.save(target / "art.png")
        layer.save(target / "caption.png")
        Image.alpha_composite(drawing, layer).save(target / "composite.png")
        write_json(target / "layers.json", dict(caption=args.caption, font=str(args.font),
                   style=args.caption_style, layout=args.layout, size=args.size, pixel=args.pixel,
                   source_sha256=sha(args.input), visual_review="pending"))
        target.rename(args.out_dir)
    print(args.out_dir / "composite.png")


def compose(args):
    if args.input.resolve() == args.output.resolve() or args.output.exists():
        raise ValueError('Output must be a new file, separate from the source')
    if args.output.is_symlink() or args.output.with_suffix(".json").is_symlink():
        raise ValueError("Use new regular files for output")
    if args.output.suffix.lower() != ".gif" or args.output.with_suffix(".json").exists():
        raise ValueError("Use a new .gif filename and a free metadata path")
    frames, durations = read_frames(args.input, args.grid, args.frame_ms, getattr(args, "normalize_grid", False))
    if args.key_color:
        frames = [remove_edge_key(frame, args.key_color) for frame in frames]
    caption, reserved = caption_layer(args.size, args.caption, args.font, args.caption_style)
    margin = max(8, round(args.size*.04))
    available = (args.size-2*margin, args.size-reserved-2*margin)
    w, h = frames[0].size
    scale = min(available[0]/w, available[1]/h)
    target = (max(1, round(w*scale)), max(1, round(h*scale)))
    resampling = Image.Resampling.NEAREST if args.pixel else Image.Resampling.LANCZOS
    rendered = []
    for frame in frames:
        alpha = frame.getchannel("A")
        if not alpha.getbbox():
            raise ValueError('Empty source frame')
        if alpha.getextrema()[0] != 0:
            raise ValueError("Opaque source frame. Supply true alpha or an explicit --key-color")
        output = Image.new('RGBA', (args.size, args.size))
        output.alpha_composite(frame.resize(target, resampling),
                               ((args.size-target[0])//2, margin+(available[1]-target[1])//2))
        output.alpha_composite(caption)
        rendered.append(output)
    for colors in (255, 192, 128, 96, 64, 48, 32):
        data = encode(rendered, durations, colors)
        if len(data) < args.max_bytes:
            break
    else:
        raise ValueError('Cannot fit size limit without dropping frames or reducing dimensions')
    with Image.open(io.BytesIO(data)) as decoded:
        actual = [f.convert('RGBA').copy() for f in ImageSequence.Iterator(decoded)]
        actual_ms = sum(int(f.info.get('duration', 0)) for f in ImageSequence.Iterator(decoded))
    if actual_ms != sum(durations) or len({visible_digest(f) for f in actual}) < 2 or any(not f.getchannel("A").getbbox() for f in actual):
        raise ValueError('Encoded timing or visible motion failed verification')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("xb") as stream:
        stream.write(data)
    metadata = {'source': str(args.input), 'source_sha256': sha(args.input) if args.input.is_file() else None,
                'output_sha256': sha(args.output), 'source_frames': len(frames),
                'decoded_frames': len(actual), 'duration_ms': actual_ms, 'size': [args.size]*2,
                'bytes': len(data), 'palette_colors': colors, 'caption': args.caption,
                'caption_style': args.caption_style, 'font_path': str(args.font) if args.font else None,
                'normalized_atlas_grid': bool(getattr(args, 'normalize_grid', False)), 'caption_layer_fixed': True,
                'render_style': 'pixel' if args.pixel else 'illustration',
                'technical_status': 'encoded', 'assistant_visual_review': 'pending',
                'user_acceptance': 'pending', 'platform_acceptance': 'not_checked'}
    write_json(args.output.with_suffix('.json'), metadata)
    print(json.dumps(metadata, ensure_ascii=False))


def review(args):
    output = args.out_dir
    if not args.gif.is_file():
        raise ValueError("Review requires an actual GIF file")
    with Image.open(args.gif) as original:
        if original.format != "GIF":
            raise ValueError("Expected GIF format")
        if any("duration" not in frame.info for frame in ImageSequence.Iterator(original)):
            raise ValueError("Missing frame duration")
    if (output / "animation.gif").resolve() == args.gif.resolve():
        raise ValueError("Review in a separate folder")
    output.mkdir(parents=True, exist_ok=True)
    frames, delays = read_frames(args.gif)
    with Image.open(args.gif) as gif:
        loop, size = gif.info.get('loop'), gif.size
    errors = []
    if size != (args.size, args.size): errors.append('wrong_dimensions')
    if loop != 0: errors.append('not_infinite_loop')
    if args.gif.stat().st_size >= args.max_bytes: errors.append('too_large')
    if args.duration_ms is not None and abs(sum(delays)-args.duration_ms) > 20:
        errors.append('wrong_duration')
    distinct = len({visible_digest(f) for f in frames})
    if distinct < 2: errors.append('no_motion')
    light_frames, dark_frames, per_frame = [], [], []
    for index, (frame, ms) in enumerate(zip(frames, delays)):
        alpha = frame.getchannel('A')
        bounds = alpha.getbbox()
        if alpha.getextrema()[0] != 0: errors.append(f'{index}:no_transparency')
        if not bounds: errors.append(f'{index}:empty')
        elif bounds[0] <= 0 or bounds[1] <= 0 or bounds[2] >= size[0] or bounds[3] >= size[1]:
            errors.append(f'{index}:touches_edge')
        frame.save(output/f'frame-{index:03d}.png')
        per_frame.append({'index': index, 'duration_ms': ms, 'alpha_bbox': bounds})
        for background, dest in [('#F4F1E9', light_frames), ('#171A20', dark_frames)]:
            matte = Image.new('RGB', size, background)
            matte.paste(frame, (0, 0), alpha)
            dest.append(matte)
    changes = []
    for i, current in enumerate(light_frames):
        a = np.asarray(current).astype(float)
        b = np.asarray(light_frames[i-1]).astype(float)
        changes.append(float(np.mean(np.abs(a-b))/255))
    typical = median(changes)
    hints = [i for i, value in enumerate(changes) if value > max(.04, typical*2.5)]
    for name, pictures in [('light', light_frames), ('dark', dark_frames)]:
        cols = min(4, len(pictures)); rows = math.ceil(len(pictures)/cols)
        sheet = Image.new('RGB', (cols*size[0], rows*(size[1]+24)), '#737782')
        pen = ImageDraw.Draw(sheet)
        for i, picture in enumerate(pictures):
            x, y = i%cols*size[0], i//cols*(size[1]+24)
            sheet.paste(picture, (x, y+24))
            pen.text((x+6, y+5), f'{i:02d}  {delays[i]} ms', fill='white')
        sheet.save(output/f'frames-{name}.png')
    digest = sha(args.gif)
    report = {'gif': str(args.gif.resolve()), 'sha256': digest, 'size': size, 'bytes': args.gif.stat().st_size,
              'frames': per_frame, 'distinct_frames': distinct, 'duration_ms': sum(delays),
              'loop': loop, 'technical_status': 'failed' if errors else 'passed', 'errors': errors,
              'transition_scores': changes, 'transition_candidates': hints,
              'warning': 'Scores nominate transitions; they do not judge faces, hands or animation quality.'}
    write_json(output/'audit.json', report)
    review_path = output/'review.json'
    previous = json.loads(review_path.read_text()) if review_path.exists() else {}
    if previous.get('sha256') != digest:
        write_json(review_path, {'sha256': digest, 'reviewer': None,
                   'frames': [{'index': i, 'decision': 'pending', 'issues': []} for i in range(len(frames))],
                   'light_dark': 'pending', 'playback': 'pending', 'loop_seam': 'pending',
                   'user_acceptance': 'pending', 'platform_acceptance': 'not_checked'})
    (output/'animation.gif').write_bytes(args.gif.read_bytes())
    player = '''<!doctype html><meta charset="utf-8"><title>GIF review</title>
<style>body{font:16px system-ui;background:#eee;color:#222}img{width:240px;image-rendering:auto}.dark{background:#171a20}.light{background:#f4f1e9}</style>
<p>Final GIF: light / dark; decoded frame with original timing</p>
<img class="light" src="animation.gif"><img class="dark" src="animation.gif"><hr>
<button id="play">Pause/play</button><button id="prev">Previous</button><button id="next">Next</button>
<p id="label"></p><img class="light" id="frame"><script>
const delays=DELAYS;let i=0,playing=true,timer;function draw(){document.getElementById('frame').src='frame-'+String(i).padStart(3,'0')+'.png';document.getElementById('label').textContent=i+' / '+(delays.length-1)+'; '+delays[i]+' ms';}function schedule(){clearTimeout(timer);if(playing)timer=setTimeout(()=>{i=(i+1)%delays.length;draw();schedule()},delays[i])}function step(d){playing=false;i=(i+d+delays.length)%delays.length;draw();schedule()}document.getElementById('play').onclick=()=>{playing=!playing;schedule()};document.getElementById('prev').onclick=()=>step(-1);document.getElementById('next').onclick=()=>step(1);draw();schedule();</script>'''
    (output/'index.html').write_text(player.replace('DELAYS', json.dumps(delays)), encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k not in ('frames', 'transition_scores')}, ensure_ascii=False))
    return not errors


def check(args):
    report = json.loads((args.review_dir/'audit.json').read_text())
    review_data = json.loads((args.review_dir/'review.json').read_text())
    if report['technical_status'] != 'passed': raise ValueError('Technical checks failed')
    if sha(args.gif) != report['sha256'] or review_data['sha256'] != report['sha256']:
        raise ValueError('GIF revision changed; extract and review again')
    rows = review_data.get('frames', [])
    expected = list(range(len(report['frames'])))
    if sorted(row['index'] for row in rows) != expected:
        raise ValueError('Review must cover every frame exactly once')
    if not str(review_data.get('reviewer') or "").strip() or any(row['decision'] != 'pass' for row in rows):
        raise ValueError('Per-frame visual review is incomplete')
    if any(review_data.get(key) != 'pass' for key in ('light_dark', 'playback', 'loop_seam')):
        raise ValueError('Light/dark, playback and loop-seam checks must be completed')
    print(json.dumps({'technical_status': 'passed', 'assistant_visual_review': 'reviewed',
                      'user_acceptance': review_data.get('user_acceptance', 'pending')}, ensure_ascii=False))


def plan(args):
    if args.output.exists() or args.output.is_symlink():
        raise ValueError("Plan already exists, preserve its progress")
    items = [{'id': f'{i:02d}', 'name': name, 'caption': '' if args.no_captions else name, 'source': None,
              'static_240': None, 'static_500': None, 'animation_source': None, 'gif': None,
              'batch': (i-1)//args.batch_size+1, 'mode': None,
              'generation_attempts': [], 'technical_status': 'pending',
              'assistant_visual_review': 'pending', 'user_acceptance': 'pending'}
             for i, name in enumerate(args.names, 1)]
    write_json(args.output, {'schema_version': 1, 'character': {'name': args.character,
               'reference': args.reference, 'invariants': [], 'allowed_changes': [], 'forbidden_changes': []},
               'batch_size': args.batch_size, 'items': items, 'platform_acceptance': 'not_checked'})
    print(str(args.output))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser("caption", help="Layer a fixed caption on a static master")
    p.add_argument("input", type=Path)
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--font", type=Path, required=True)
    p.add_argument("--caption", required=True)
    p.add_argument("--size", type=int, default=500)
    p.add_argument("--pixel", action="store_true")
    p.add_argument("--caption-style", choices=["classic", "cute", "heritage", "brush"], default="classic")
    p.add_argument("--layout", choices=["reserve", "overlay"], default="reserve")
    p.set_defaults(func=caption_still)
    p = sub.add_parser('compose', help='GIF/PNG frames/atlas to fixed-size GIF with optional caption')
    p.add_argument('input', type=Path); p.add_argument('output', type=Path)
    p.add_argument('--grid', nargs=2, type=int); p.add_argument('--frame-ms', type=int, default=250)
    p.add_argument('--normalize-grid', action='store_true', help='After layout inspection, normalize the WHOLE atlas to divisible dimensions')
    p.add_argument('--size', type=int, default=240); p.add_argument('--max-bytes', type=int, default=500000)
    p.add_argument('--caption', default=''); p.add_argument('--font', type=Path)
    p.add_argument('--caption-style', choices=['classic', 'cute', 'heritage', 'brush'], default='classic')
    p.add_argument('--pixel', action='store_true'); p.add_argument('--key-color')
    p.set_defaults(func=compose)
    p = sub.add_parser('review', help='Extract every delivered frame, light/dark sheets and review player')
    p.add_argument('gif', type=Path); p.add_argument('--out-dir', type=Path, required=True)
    p.add_argument('--size', type=int, default=240); p.add_argument('--max-bytes', type=int, default=500000)
    p.add_argument('--duration-ms', type=int); p.set_defaults(func=review)
    p = sub.add_parser('check', help='Verify review completeness and bind it to the final GIF hash')
    p.add_argument('gif', type=Path); p.add_argument('--review-dir', type=Path, required=True); p.set_defaults(func=check)
    p = sub.add_parser('plan', help='Create a non-overwriting production and character manifest')
    p.add_argument('--character', required=True); p.add_argument('--reference', required=True)
    p.add_argument('--no-captions', action='store_true')
    p.add_argument('--names', nargs='+', required=True); p.add_argument('--batch-size', type=int, default=4)
    p.add_argument('--output', type=Path, required=True); p.set_defaults(func=plan)
    args = parser.parse_args()
    if getattr(args, 'batch_size', 1) < 1: parser.error('batch-size must be positive')
    if args.func(args) is False:
        parser.exit(1, "Technical checks failed, see audit.json\n")


if __name__ == '__main__':
    main()
