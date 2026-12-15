import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

from caption_fixture import caption_fixture

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


class StaticExports(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)

    def cli(self, *args, fail=False, program="prepare_transparent_stickers.py"):
        proc = subprocess.run([sys.executable, "-B", SCRIPTS / program, *args],
                              capture_output=True, cwd=self.cwd, text=True)
        self.assertEqual(proc.returncode != 0, fail, proc.stderr)

    def test_palette_alpha_and_duplicate_audit(self):
        pic = Image.new("P", (240, 240))
        pic.putpalette([0, 255, 0, 20, 30, 40])
        ImageDraw.Draw(pic).rectangle((30, 10, 180, 200), fill=1)
        pic.save(self.cwd / "01.png", transparency=bytes([0, 137]))
        pic.save(self.cwd / "02.png", transparency=bytes([0, 137]))
        self.cli("01.png", "02.png", "--out-dir", "export", "--pack", "--sizes", "240", "500")
        root = self.cwd / "export"
        with Image.open(root / "transparent-240/01.png") as im:
            self.assertEqual(im.getpixel((100, 100))[3], 137)
        self.assertEqual(len(list((root / "previews").glob("*.png"))), 2)
        rows = json.loads((root / "audit.json").read_text(encoding="utf-8"))["files"]
        self.assertEqual(len(rows), 4)
        self.assertIn("像素一致", str(rows[2]["warnings"]))

    def test_enclosed_key_requires_opt_in(self):
        pic = Image.new("RGB", (240, 240), "#00ff00")
        draw = ImageDraw.Draw(pic)
        draw.ellipse((20, 20, 220, 220), fill="white")
        draw.ellipse((95, 95, 145, 145), fill="#00ff00")
        pic.save(self.cwd / "test.png")
        for name, expected, flags in [("keep", 255, []), ("cut", 0, ["--remove-enclosed-key"])]:
            self.cli("test.png", "--out-dir", name, "--pack", *flags)
            with Image.open(self.cwd / name / "transparent-240/test.png") as im:
                self.assertEqual(im.getpixel((120, 120))[3], expected)
                self.assertEqual(im.getpixel((80, 120)), (255, 255, 255, 255))
            item = json.loads((self.cwd / name / "audit.json").read_text())["files"][0]
            self.assertEqual(item["key_like_pixels"] > 0, bool(expected))

    def test_reject_flat_opaque_or_empty_or_mixed_batch(self):
        for i, color in enumerate(["white", "#00ff00", (1, 2, 3, 0)]):
            filename = f"{i}.png"
            Image.new("RGBA", (100, 100), color).save(self.cwd / filename)
            self.cli(filename, "--out-dir", "bad", "--pack", fail=True)
            self.assertFalse((self.cwd / "bad").exists())

    def test_source_cannot_be_overwritten(self):
        path = self.cwd / "src-240.png"
        pic = Image.new("RGBA", (120, 120))
        ImageDraw.Draw(pic).ellipse((10, 10, 100, 100), fill="white")
        pic.save(path)
        original = path.read_bytes()
        self.cli(path.name, "--out-dir", ".", fail=True)
        self.assertEqual(original, path.read_bytes())

    def test_caption_is_a_separate_layer(self):
        pic = Image.new("RGBA", (120, 120))
        ImageDraw.Draw(pic).ellipse((10, 10, 110, 110), fill="red")
        pic.save(self.cwd / "pic.png")
        text, font = caption_fixture()
        self.cli("caption", "pic.png", "--out-dir", "layers", "--caption", text,
                 "--font", font, program="sticker_animation.py")
        root = self.cwd / "layers"
        with Image.open(root / "art.png") as art, Image.open(root / "caption.png") as caption:
            with Image.open(root / "composite.png") as composite:
                self.assertTrue(caption.getbbox())
                self.assertEqual(Image.alpha_composite(art, caption).tobytes(), composite.tobytes())

    def test_opaque_pose_frames_cannot_pass_as_transparent(self):
        for i, color in enumerate(["red", "blue"]):
            Image.new("RGB", (80, 80), color).save(self.cwd / f"{i}.png")
        self.cli("compose", ".", "opaque.gif", program="sticker_animation.py", fail=True)
        self.assertFalse((self.cwd / "opaque.gif").exists())

    def test_enclosed_key_scoped_to_one_stem_in_both_sizes(self):
        pic = Image.new("RGB", (240, 240), "#ff00ff")
        draw = ImageDraw.Draw(pic)
        draw.rectangle((25, 25, 215, 215), fill="white")
        draw.rectangle((100, 100, 150, 150), fill="#ff00ff")
        for name in ("01-空隙", "02-配件"):
            pic.save(self.cwd / f"{name}.png")
        args = ["01-空隙.png", "02-配件.png", "--out-dir", "pack", "--pack",
                "--sizes", "240", "500", "--remove-enclosed-for"]
        self.cli(*args, "01-空隙.png", fail=True)
        self.assertFalse((self.cwd / "pack").exists())
        self.cli(*args, "01-空隙")
        for size in (240, 500):
            folder = self.cwd / "pack" / f"transparent-{size}"
            for name, alpha in (("01-空隙", 0), ("02-配件", 255)):
                with Image.open(folder / f"{name}.png") as result:
                    self.assertEqual(result.getpixel((size//2, size//2))[3], alpha)

    def test_invisible_linework_warns_on_the_affected_backdrop_only(self):
        for color in ("#191919", "#f5f5f5"):
            pic = Image.new("RGBA", (240, 240))
            ImageDraw.Draw(pic).ellipse((20, 20, 220, 220), outline=color, width=3)
            pic.save(self.cwd / f"{color}.png")
        self.cli("#191919.png", "#f5f5f5.png", "--pack", "--out-dir", "pack")
        report = json.loads((self.cwd / "pack/audit.json").read_text(encoding="utf-8"))
        dark, light = report["files"]
        self.assertIn("深色底", str(dark["warnings"]))
        self.assertNotIn("浅色底", str(dark["warnings"]))
        self.assertIn("浅色底", str(light["warnings"]))
        self.assertEqual(report["visual_review"], "pending")
