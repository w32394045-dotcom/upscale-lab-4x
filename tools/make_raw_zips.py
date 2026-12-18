#!/usr/bin/env python3
"""Split a folder of uncompressed PNGs into stored (zip -0) zip parts.

GitHub release assets must each be smaller than 2 GiB.  The uncompressed
4x PNG pages are larger than that, so this writes several valid zip files,
each below --max-bytes, in page order.  Every part also carries order.txt.
"""
import argparse
import os
import sys
import zipfile


def ordered_names(folder, order_path):
    names = []
    if order_path and os.path.isfile(order_path):
        with open(order_path, "r", encoding="utf-8") as handle:
            stems = [os.path.splitext(line.strip())[0] for line in handle if line.strip()]
        for stem in stems:
            for extension in (".png", ".jpg", ".jpeg"):
                candidate = stem + extension
                if os.path.isfile(os.path.join(folder, candidate)):
                    names.append(candidate)
                    break
    for name in sorted(os.listdir(folder)):
        if name.lower().endswith(".png") and name not in names:
            names.append(name)
    return names


def write_part(out_dir, prefix, index, names, folder, order_path, total_bytes):
    filename = os.path.join(out_dir, "%s-part%d.zip" % (prefix, index))
    with zipfile.ZipFile(filename, "w", zipfile.ZIP_STORED) as archive:
        if order_path and os.path.isfile(order_path):
            archive.write(order_path, arcname="order.txt")
        for name in names:
            archive.write(os.path.join(folder, name), arcname="pages-raw/" + name)
    print("%s: %d pages, %.1f MB" % (
        filename, len(names), os.path.getsize(filename) / 1024.0 / 1024.0), flush=True)
    return filename, total_bytes


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", required=True, help="folder with uncompressed PNG pages")
    parser.add_argument("--order", default="", help="order.txt with the page names")
    parser.add_argument("--out-dir", default=".", help="folder for the output zips")
    parser.add_argument("--prefix", default="pages-raw")
    parser.add_argument("--max-bytes", type=int, default=1800000000)
    args = parser.parse_args()
    names = ordered_names(args.dir, args.order)
    if not names:
        raise SystemExit("no PNG files in " + args.dir)
    os.makedirs(args.out_dir, exist_ok=True)
    part = 1
    current = []
    current_bytes = 0
    written = []
    for name in names:
        size = os.path.getsize(os.path.join(args.dir, name))
        if current and current_bytes + size > args.max_bytes:
            filename, current_bytes = write_part(
                args.out_dir, args.prefix, part, current, args.dir, args.order, current_bytes)
            written.append(filename)
            part += 1
            current = []
            current_bytes = 0
        current.append(name)
        current_bytes += size
    if current:
        filename, current_bytes = write_part(
            args.out_dir, args.prefix, part, current, args.dir, args.order, current_bytes)
        written.append(filename)
    print("wrote %d parts, %d pages total" % (len(written), len(names)), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
