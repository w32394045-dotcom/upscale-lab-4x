#!/usr/bin/env python3
"""Re-save PNG pages as uncompressed PNGs (zlib level 0), pixel-identical.

The upscaled pages are PNGs, which are losslessly compressed.  This script
keeps the exact same pixels but writes the PNG image data without zlib
compression, so the resulting files are truly raw at the pixel level.
"""
import argparse
import os
import sys

from PIL import Image


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--src", required=True, help="folder with compressed PNG pages")
    parser.add_argument("--dst", required=True, help="folder for uncompressed PNG pages")
    args = parser.parse_args()
    os.makedirs(args.dst, exist_ok=True)
    names = sorted(name for name in os.listdir(args.src)
                   if name.lower().endswith(".png"))
    if not names:
        raise SystemExit("no PNG files in " + args.src)
    for index, name in enumerate(names, 1):
        source = os.path.join(args.src, name)
        target = os.path.join(args.dst, name)
        with Image.open(source) as image:
            image.load()
            mode = image.mode
            width, height = image.size
            pixels = image.tobytes()
            image.save(target, format="PNG", compress_level=0, optimize=False)
        with Image.open(target) as check:
            check.load()
            if check.mode != mode or check.tobytes() != pixels:
                raise SystemExit("pixel mismatch after re-saving " + name)
        print("[%d/%d] %s %s %dx%d %.1f MB" % (
            index, len(names), name, mode, width, height,
            os.path.getsize(target) / 1024.0 / 1024.0), flush=True)
    print("done %d uncompressed PNGs" % len(names), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
