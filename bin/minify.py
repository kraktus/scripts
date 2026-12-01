#!/usr/bin/env -S uv run --script
#
# /// script
# requires-python = ">=3.8"
# dependencies = [
# ]
# ///
#
# coding: utf-8
# Licence: GNU AGPLv3

"""Minify videos, images and PDFs.

Images keep their transparency when the output format supports it. When it does
not (jpeg, bmp, ...), transparency is replaced by a solid color, white by
default, overridable with --bg.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys

from pathlib import Path
from typing import List, Optional

#############
# Constants #
#############

VIDEO_EXTS = {"mp4", "mov", "avi", "mkv", "webm", "m4v", "flv", "wmv", "mpg", "mpeg"}
IMAGE_EXTS = {"png", "jpg", "jpeg", "gif", "bmp", "tiff", "tif", "webp", "heic", "heif"}

# Raster formats able to store an alpha channel: transparency is preserved for those.
ALPHA_CAPABLE_EXTS = {"png", "gif", "webp", "tif", "tiff", "heic", "heif", "avif", "jxl", "ico"}

DEFAULT_BG = "white"

#############
# Functions #
#############

def require(tool: str) -> Optional[int]:
    """Return an error code if `tool` is missing, None otherwise."""
    if shutil.which(tool) is None:
        print(f"{tool} not found, please install it first.", file=sys.stderr)
        return 1
    return None


def run(command: List[str]) -> int:
    try:
        return subprocess.run(command).returncode
    except OSError as error:
        print(f"Failed to run {command[0]}: {error}", file=sys.stderr)
        return 1


def default_output(input_path: Path, suffix: str) -> Path:
    return Path(f"{input_path.with_suffix('')}_{suffix}")


def minify_video(input_path: Path, output: Path) -> int:
    if (code := require("ffmpeg")) is not None:
        return code
    return run([
        "ffmpeg", "-i", str(input_path),
        "-c:v", "libx264", "-crf", "34", "-preset", "veryfast",
        "-vf", "scale=1280:-2",
        "-c:a", "aac", "-b:a", "64k",
        "-movflags", "+faststart",
        str(output),
    ])


def minify_image(input_path: Path, output: Path, bg: str) -> int:
    if (code := require("magick")) is not None:
        return code
    command = ["magick", str(input_path)]
    if output.suffix.lower().lstrip(".") not in ALPHA_CAPABLE_EXTS:
        # The output cannot store transparency: composite it over a solid color.
        command += ["-background", bg, "-alpha", "remove", "-alpha", "off"]
    command += ["-sampling-factor", "4:4:4", "-quality", "10", str(output)]
    return run(command)


def minify_pdf(input_path: Path, output: Path) -> int:
    if (code := require("magick")) is not None:
        return code
    return run(["magick", "-density", "150", str(input_path), "-quality", "50", str(output)])


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="minify",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("input", type=Path, nargs="?", help="input file (movie, image or pdf)")
    parser.add_argument("output", type=Path, nargs="?", help="output file (default: <input>_minified.<ext>)")
    parser.add_argument(
        "--bg", metavar="COLOR", default=DEFAULT_BG,
        help=f"color replacing transparency when the output format has no alpha channel, e.g. white, black, '#ff0000' (default: {DEFAULT_BG})",
    )
    args = parser.parse_args()

    if args.input is None:
        print("Usage: minify input.(mov|mp4|...|png|jpg|...) [output] [--bg COLOR]", file=sys.stderr)
        return 1
    if not args.input.is_file():
        print(f"File not found: {args.input}", file=sys.stderr)
        return 1

    ext = args.input.suffix.lstrip(".").lower()

    if ext in VIDEO_EXTS:
        return minify_video(args.input, args.output or args.input.with_suffix(".mp4"))
    if ext in IMAGE_EXTS:
        return minify_image(args.input, args.output or default_output(args.input, "minified.jpeg"), args.bg)
    if ext == "pdf":
        return minify_pdf(args.input, args.output or default_output(args.input, "minified.pdf"))

    print(f"Unsupported file type: .{ext}", file=sys.stderr)
    return 1


########
# Main #
########

if __name__ == "__main__":
    sys.exit(main())
