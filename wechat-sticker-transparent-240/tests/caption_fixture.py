"""Use local fonts in offline tests without bundling proprietary font files."""
import os
from pathlib import Path
import unittest


def caption_fixture():
    override = os.environ.get("STICKER_TEST_FONT")
    if override:
        if not Path(override).is_file():
            raise FileNotFoundError(override)
        return "收到", Path(override)
    for candidate in ("/System/Library/Fonts/STHeiti Medium.ttc",
                      "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                      "C:/Windows/Fonts/msyh.ttc"):
        if Path(candidate).is_file():
            return "收到", Path(candidate)
    latin = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if latin.is_file():
        return "OK", latin
    raise unittest.SkipTest("Set STICKER_TEST_FONT to a local CJK font for the caption test")
