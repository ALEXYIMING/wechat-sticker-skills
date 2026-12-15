"""Exercise real pixels and the label checks used by the MP4 workflow."""
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image, ImageDraw

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import prepare_transparent_gifs as video
import sticker_animation as animation


class GifEdges(unittest.TestCase):
    def test_binary_alpha_does_not_mix_in_a_light_background(self):
        image = Image.new("RGBA", (40, 40))
        pen = ImageDraw.Draw(image)
        pen.rectangle((3, 3, 22, 22), fill=(0, 0, 0, 134))
        pen.rectangle((9, 9, 12, 12), fill=(250, 16, 15, 127))
        animated = animation.encode([image, image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)],
                                    [200, 200], 64)
        with Image.open(io.BytesIO(animated)) as saved:
            self.assertLess(saved.info["transparency"], len(saved.getpalette()) // 3)
            frame = saved.convert("RGBA")
            self.assertEqual(frame.getpixel((8, 8)), (0, 0, 0, 255))
            self.assertEqual(frame.getpixel((10, 10))[3], 0)
            self.assertEqual(saved.n_frames, 2)

    def test_dark_cleanup_respects_the_whole_component(self):
        distance = np.full((240, 240), 250.0)
        distance[15:25, 40:50] = 0  # Exactly one eligible hole.
        distance[72:105, 45:55] = 0  # A larger moving detail crosses the ROI.
        distance[15:25, 175:185] = 0
        distance[0:10, 60:70] = 0
        mask = video.remove_enclosed_dark_blocks(distance, 36)
        self.assertEqual(mask.sum(), 100)
        self.assertTrue(mask[20, 45])

    def test_enclosed_detail_follows_the_current_frame(self):
        for x in (25, 100, 160):
            rgb = np.full((240, 240, 3), 245, dtype=np.uint8)
            rgb[50:140, x:x+50] = [20, 30, 40]
            rgb[70:90, x+5:x+40] = 245
            mask, _, _, _ = video.edge_background(rgb)
            self.assertTrue(mask[0, 0])
            self.assertFalse(mask[73, x+20])
            self.assertFalse(mask[50, x])

    def test_typo_in_cleanup_label_fails_before_conversion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "01.mp4").touch()
            for flag in ("--remove-enclosed", "--remove-enclosed-dark-blocks", "--remove-enclosed-for"):
                proc = subprocess.run([sys.executable, "-B", SCRIPTS / "prepare_transparent_gifs.py",
                                       "01.mp4", "--out-dir", "result", flag, "10"],
                                      capture_output=True, text=True, cwd=root)
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn("unknown", proc.stderr.lower())
                self.assertFalse((root / "result").exists())

    def test_enclosed_chroma_is_opt_in_and_rejects_nonkey_screens(self):
        for color in ([12, 194, 10], [229, 14, 224], [255, 255, 255], [10, 10, 10]):
            rgb = np.full((120, 120, 3), color, dtype=np.uint8)
            rgb[30:90, 30:90] = [255, 100, 40]
            rgb[40:60, 40:60] = color
            mask, _, _, _ = video.edge_background(rgb)
            self.assertFalse(mask[50, 50])
            if len(set(color)) == 1:
                with self.assertRaises(ValueError):
                    video.edge_background(rgb, remove_chroma=True)
            else:
                cleaned, _, _, _ = video.edge_background(rgb, remove_chroma=True)
                self.assertTrue(cleaned[50, 50])
                self.assertFalse(cleaned[32, 32])

    def test_report_identifies_only_visible_key_colored_pixels(self):
        frames = []
        for i in range(2):
            frame = Image.new("RGBA", (64, 64), (0, 255, 0, 0))
            pen = ImageDraw.Draw(frame)
            pen.rectangle((5, 5, 55, 55), fill="white")
            if i:
                pen.rectangle((15, 20, 19, 24), fill="#00ff00")
            frames.append(frame)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "output.gif"
            path.write_bytes(animation.encode(frames, [100, 100], 32))
            info = video.inspect_gif(path, np.array([0., 255., 0.]))
            self.assertEqual(info["possible_key_residue"], [{"index": 1, "pixels": 25}])

    def test_flood_fill_fallback_preserves_enclosed_shapes(self):
        from unittest.mock import patch

        rgb = np.full((60, 60, 3), 200, dtype=np.uint8)
        rgb[10:50, 10:50] = 0
        rgb[20:40, 20:40] = 200
        with patch.dict(sys.modules, {"cv2": None}):
            mask, _, _, _ = video.edge_background(rgb)
        self.assertTrue(mask[0, 0])
        self.assertFalse(mask[25, 25])

    def test_mp4_to_gif_checks_the_decoded_result_and_preserves_input(self):
        import json
        try:
            import cv2
        except ImportError:
            self.skipTest("Install OpenCV for MP4 integration tests")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            movie = root / "01-手势.mp4"
            writer = cv2.VideoWriter(str(movie), cv2.VideoWriter_fourcc(*"mp4v"), 10, (144, 144))
            if not writer.isOpened():
                self.skipTest("No MP4 encoder in this OpenCV build")
            try:
                for i in range(5):
                    frame = np.full((144, 144, 3), (10, 190, 10), dtype=np.uint8)
                    cv2.circle(frame, (65 + i * 4, 70), 38, (255, 255, 255), 10)
                    writer.write(frame)
            finally:
                writer.release()
            original = movie.read_bytes()
            for stem, extra in (("keep", []), ("clean", ["--remove-enclosed-for", movie.stem])):
                subprocess.run([sys.executable, "-B", SCRIPTS / "prepare_transparent_gifs.py",
                                movie, "--out-dir", stem, "--backend", "opencv", "--duration",
                                "0.5", "--padding", "6", *extra], check=True, capture_output=True, cwd=root)
                report = json.loads((root / stem / "转换汇总.json").read_text(encoding="utf-8"))[0]
                self.assertEqual(report["duration_ms"], 500)
                self.assertEqual(bool(report["possible_key_residue"]), stem == "keep")
                self.assertEqual(report["visual_review"], "pending")
                with Image.open(next((root / stem).glob("*.gif"))) as gif:
                    for index in range(gif.n_frames):
                        gif.seek(index)
                        rgba = gif.convert("RGBA")
                        self.assertEqual(rgba.getpixel((120, 120))[3], 255 if stem == "keep" else 0)
                        self.assertIsNotNone(rgba.getchannel("A").getbbox())
            self.assertEqual(movie.read_bytes(), original)
