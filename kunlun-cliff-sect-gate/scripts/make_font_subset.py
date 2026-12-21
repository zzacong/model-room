"""Extract the Songti SC Black face from the macOS Songti collection and subset it
to the two plaque glyphs (U+6606 U+4ED1) so the font packed into scene.blend stays tiny.

Run with uv (fontTools is fetched on demand, nothing is installed globally):
  uv run --no-project --with fonttools python scripts/make_font_subset.py
Output: assets/SongtiSC-Black-Kunlun.ttf (derived from /System/Library/Fonts/Supplemental/Songti.ttc)
"""
import os
import sys

from fontTools import subset
from fontTools.ttLib import TTCollection

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENDOR = os.environ.get("SONGTI_TTC", "/System/Library/Fonts/Supplemental/Songti.ttc")
OUT = os.path.join(ROOT, "assets", "SongtiSC-Black-Kunlun.ttf")
CHARS = "\u6606\u4ed1"  # 昆仑


def main():
    if not os.path.exists(VENDOR):
        sys.exit(f"Songti.ttc not found at {VENDOR}; set SONGTI_TTC or restore the subset in assets/")
    ttc = TTCollection(VENDOR)
    font = next(f for f in ttc.fonts if f["name"].getDebugName(4) == "Songti SC Black")
    opts = subset.Options()
    opts.name_IDs = ["*"]
    opts.name_legacy = True
    opts.name_languages = ["*"]
    opts.notdef_outline = True
    opts.glyph_names = False
    opts.layout_features = []
    opts.hinting = False
    sub = subset.Subsetter(opts)
    sub.populate(unicodes=[ord(c) for c in CHARS])
    sub.subset(font)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    font.save(OUT)
    print(f"WROTE {OUT} ({os.path.getsize(OUT)} bytes) family={font['name'].getDebugName(1)!r} style={font['name'].getDebugName(2)!r} full={font['name'].getDebugName(4)!r}")


if __name__ == "__main__":
    main()
