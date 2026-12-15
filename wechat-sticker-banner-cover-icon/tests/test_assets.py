from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/prepare_wechat_assets.py"


class ListingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def cli(self, *args, fail=False):
        proc = subprocess.run([sys.executable, "-B", SCRIPT, "--out-dir", "output", *args],
                              cwd=self.root, capture_output=True, text=True)
        self.assertEqual(proc.returncode != 0, fail, proc.stderr)

    def test_reject_opaque_rgba_and_invalid_copy(self):
        Image.new("RGBA", (120, 120), "white").save(self.root / "white.png")
        self.cli("--banner", "white.png", "--icon", "white.png", fail=True)
        self.cli("--description", "图" * 81, fail=True)
        self.cli("--appreciation", "支持", fail=True)
        self.assertFalse((self.root / "output").exists())

    def test_icon_only_and_no_overwrite(self):
        pic = Image.new("RGBA", (120, 120))
        ImageDraw.Draw(pic).ellipse((10, 10, 100, 100), fill="white")
        pic.save(self.root / "icon.png")
        self.cli("--icon", "icon.png", "--previews")
        files = list((self.root / "output").rglob("*.png"))
        self.assertEqual(len(files), 2)
        with Image.open(next(p for p in files if "50x50" in p.name)) as image:
            self.assertEqual(image.size, (50, 50))
            self.assertEqual(image.getpixel((0, 0))[3], 0)
        self.cli("--icon", "icon.png", fail=True)

    def test_full_export_warns_about_reused_scenes_and_dark_icon(self):
        import json
        pic = Image.new("RGBA", (240, 240))
        ImageDraw.Draw(pic).ellipse((20, 20, 220, 220), fill="#191919")
        pic.save(self.root / "art.png")
        scene = Image.new("RGB", (450, 450), "yellow")
        scene.save(self.root / "guide.png")
        scene.save(self.root / "thanks.png", compress_level=0)
        self.cli("--previews", "--banner", "guide.png", "--icon", "art.png",
                 "--cover", "art.png", "--appreciation-guide", "guide.png",
                 "--appreciation-thanks", "thanks.png", "--appreciation", "谢谢你喜欢",
                 "--description", "收到一份心意")
        target = self.root / "output"
        self.assertEqual(len(list(target.glob("wechat-sticker-*"))), 5)
        self.assertTrue((target / "文案.txt").exists())
        self.assertTrue((target / "预览/赞赏引导与致谢.jpg").exists())
        report = json.loads((target / "预览/检查.json").read_text(encoding="utf-8"))
        self.assertEqual(len(report["files"]), 5)
        self.assertIn("深色底", str(report["files"]["icon"]["warnings"]))
        self.assertIn("相同", str(report["warnings"]))
        self.assertEqual(report["visual_review"], "pending")

    def test_copy_only_does_not_create_artwork_or_an_empty_preview(self):
        self.cli("--description", "图" * 80, "--appreciation", "好" * 15, "--previews")
        self.assertEqual([p.name for p in (self.root / "output").iterdir()], ["文案.txt"])
