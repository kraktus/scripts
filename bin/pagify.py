#!/usr/bin/env -S uv run --script
#
# /// script
# requires-python = ">=3.9"
# dependencies = [
#   "pillow",
#   "numpy",
#   "img2pdf",
# ]
# ///
#
# coding: utf-8
# Licence: GNU AGPLv3

"""Split a very tall image into A4 pages and save them as a PDF.

The image is cut from top to bottom. Because such images usually contain text,
a naive cut would slice a line in half. Two mechanisms avoid this:

* by default every cut is moved up (within --snap) to the nearest blank
  horizontal gap, so the line that would have been cut goes to the next page;
* --pad adds extra whitespace at the bottom of every page, which shifts all
  the following cuts. Use small increments (e.g. 0.5, 1, 1.5 mm) when the
  automatic snap is disabled or not sufficient.

JPEG inputs are stored as JPEG pages using the source quantization tables, so
a compressed photo does not balloon into a much larger PDF. PNG inputs stay
lossless by default. Use --quality to force JPEG pages (smaller) or --lossless
to force PNG pages (larger, but no generation loss).

Examples:
    pagify long-screenshot.png
    pagify long-screenshot.png -o doc.pdf --margin 10 --pad 1.5
    pagify long-screenshot.png --margin 10 --margin-top 20 --margin-bottom 15
    pagify long-screenshot.png --snap 8 --dpi 300
    pagify long-photo.jpg --quality 80
"""

from __future__ import annotations

import argparse
import math
import sys
import tempfile

from pathlib import Path
from typing import List, Optional, Tuple

import img2pdf
import numpy as np

from PIL import Image, ImageColor, ImageOps, JpegImagePlugin

#############
# Constants #
#############

MM_PER_INCH = 25.4
PT_PER_INCH = 72.0

# Page dimensions in millimetres (portrait).
PAGE_SIZES_MM = {
    "A3": (297.0, 420.0),
    "A4": (210.0, 297.0),
    "A5": (148.0, 210.0),
    "A6": (105.0, 148.0),
    "LETTER": (215.9, 279.4),
    "LEGAL": (215.9, 355.6),
    "TABLOID": (279.4, 431.8),
}

# A row is considered blank when fewer than this fraction of its pixels
# differ from the row's own median colour.
INK_FRACTION = 0.003

# Colour difference above which a pixel is considered "ink".
INK_THRESHOLD = 32

# Maximum number of columns sampled when scoring rows for blank gaps.
SAMPLE_COLUMNS = 600

# Inputs that are already lossy-compressed; their pages are kept as JPEG.
JPEG_SUFFIXES = {".jpg", ".jpeg", ".jpe", ".jfif"}

# Fallback JPEG quality when the source has no quantization tables to reuse.
DEFAULT_JPEG_QUALITY = 90


#############
# Functions #
#############

def mm_to_px(value: float, dpi: int) -> int:
    return max(1, int(round(value / MM_PER_INCH * dpi)))


def mm_to_pt(value: float) -> float:
    return value / MM_PER_INCH * PT_PER_INCH


def parse_page_size(value: str, landscape: bool) -> Tuple[float, float]:
    """Return (width_mm, height_mm) for a named size or WxH (in mm)."""
    key = value.strip().upper()
    if key in PAGE_SIZES_MM:
        width, height = PAGE_SIZES_MM[key]
    else:
        normalized = key.lower().replace("×", "x").replace("*", "x")
        parts = normalized.split("x")
        try:
            if len(parts) != 2:
                raise ValueError
            width, height = (float(part) for part in parts)
        except ValueError:
            sizes = ", ".join(sorted(PAGE_SIZES_MM))
            raise argparse.ArgumentTypeError(
                f"invalid page size {value!r}: use one of {sizes} or WxH in mm"
            )
        if width <= 0 or height <= 0:
            raise argparse.ArgumentTypeError("page dimensions must be positive")
    return (height, width) if landscape else (width, height)


def load_image(
    path: Path, bg: Tuple[int, int, int]
) -> Tuple[Image.Image, Optional[dict]]:
    """Return the RGB image and, for JPEG inputs, its encoding parameters.

    Reusing the source quantization tables keeps the generated pages close to
    the size and quality of the original instead of recompressing blindly.
    """
    # Tall screenshots easily exceed Pillow's decompression-bomb threshold.
    Image.MAX_IMAGE_PIXELS = None
    with Image.open(path) as opened:
        jpeg_options = None
        if opened.format == "JPEG" and opened.quantization:
            jpeg_options = {"qtables": opened.quantization}
            sampling = JpegImagePlugin.get_sampling(opened)
            if sampling >= 0:
                jpeg_options["subsampling"] = sampling

        image = ImageOps.exif_transpose(opened)
        has_alpha = image.mode in ("RGBA", "LA", "PA") or (
            image.mode == "P" and "transparency" in image.info
        )
        if has_alpha:
            rgba = image.convert("RGBA")
            canvas = Image.new("RGBA", rgba.size, bg + (255,))
            canvas.alpha_composite(rgba)
            image = canvas.convert("RGB")
        else:
            image = image.convert("RGB")
        image.load()
    return image, jpeg_options


def page_encoding(
    input_path: Path,
    jpeg_options: Optional[dict],
    quality: Optional[int],
    lossless: bool,
) -> Tuple[str, dict]:
    """Pick the on-disk format and Pillow options for a rendered page."""
    use_jpeg = not lossless and (
        quality is not None or input_path.suffix.lower() in JPEG_SUFFIXES
    )
    if not use_jpeg:
        return ".png", {"optimize": True}
    if quality is not None:
        return ".jpg", {"quality": quality, "optimize": True}
    if jpeg_options is not None:
        return ".jpg", dict(jpeg_options, optimize=True)
    return ".jpg", {"quality": DEFAULT_JPEG_QUALITY, "optimize": True}


def row_ink(image: Image.Image, top: int, bottom: int) -> Tuple[np.ndarray, int]:
    """Count, for each row in [top, bottom), the pixels that differ from the
    row's median colour. Blank rows (even on a dark or gradient background)
    score close to zero."""
    crop = image.crop((0, top, image.width, bottom))
    array = np.asarray(crop)
    step = max(1, array.shape[1] // SAMPLE_COLUMNS)
    sample = array[:, ::step, :].astype(np.int16)
    row_median = np.median(sample, axis=1, keepdims=True)
    difference = np.abs(sample - row_median).max(axis=2)
    return (difference > INK_THRESHOLD).sum(axis=1), sample.shape[1]


def find_cut(image: Image.Image, nominal: int, window: int) -> int:
    """Move a cut up, within `window` rows, to the last blank row found.

    Searching upwards (and never below `nominal`) guarantees that the page
    content never becomes taller than the space available for it.
    """
    top = max(0, nominal - window)
    bottom = min(image.height, nominal)
    if bottom - top < 2:
        return nominal

    scores, width = row_ink(image, top, bottom)
    blank_limit = max(1, int(round(width * INK_FRACTION)))
    blank = scores <= blank_limit

    if blank.any():
        # The blank row closest to the nominal cut. Returning index + 1 keeps
        # that whitespace at the bottom of the current page.
        last = int(np.flatnonzero(blank)[-1])
        return top + last + 1

    # No fully blank row: cut after the least inked row of the window.
    least = min(range(len(scores)), key=lambda i: (int(scores[i]), abs((top + i + 1) - nominal)))
    return top + least + 1


def paginate(image: Image.Image, slice_height: int, snap_px: int) -> List[Tuple[int, int]]:
    """Return (top, bottom) row ranges, one per page."""
    slices: List[Tuple[int, int]] = []
    top = 0
    while top < image.height:
        bottom = min(image.height, top + slice_height)
        if snap_px > 0 and bottom < image.height:
            cut = find_cut(image, bottom, snap_px)
            bottom = max(top + 1, min(bottom, cut))
        slices.append((top, bottom))
        top = bottom
    return slices


def default_output(input_path: Path) -> Path:
    return input_path.with_suffix(".pdf")


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="pagify",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("input", type=Path, help="tall image to split (png, jpg, ...)")
    parser.add_argument("-o", "--output", type=Path, help="output PDF (default: <input>.pdf)")
    parser.add_argument(
        "--size", default="A4", metavar="SIZE",
        help="page size: A3, A4, A5, A6, LETTER, LEGAL, TABLOID or WxH in mm (default: A4)",
    )
    parser.add_argument("--landscape", action="store_true", help="use landscape pages")
    parser.add_argument(
        "--dpi", type=int, default=200,
        help="resolution used to lay the image out on the page (default: 200)",
    )
    parser.add_argument(
        "--margin", type=float, default=0.0, metavar="MM",
        help="white margin on every side of the page; default for --margin-top "
             "and --margin-bottom (default: 0)",
    )
    parser.add_argument(
        "--margin-top", type=float, default=None, metavar="MM",
        help="white margin at the top of every page (default: --margin)",
    )
    parser.add_argument(
        "--margin-bottom", type=float, default=None, metavar="MM",
        help="white margin at the bottom of every page (default: --margin)",
    )
    parser.add_argument(
        "--pad", type=float, default=0.0, metavar="MM",
        help="extra whitespace at the bottom of every page; shifts the following "
             "cuts up, tune in small increments to avoid cutting a line (default: 0)",
    )
    parser.add_argument(
        "--snap", type=float, default=5.0, metavar="MM",
        help="looking up to this distance above a cut, place it after the last "
             "blank row so no text line is sliced (default: 5, 0 disables)",
    )
    parser.add_argument(
        "--no-snap", action="store_true",
        help="cut exactly at the computed page height (implies --snap 0)",
    )
    parser.add_argument(
        "--upscale", action="store_true",
        help="enlarge images narrower than the page content width (default: keep size)",
    )
    parser.add_argument(
        "--bg", default="white", metavar="COLOR",
        help="colour used for transparency and page background (default: white)",
    )
    parser.add_argument(
        "--quality", type=int, metavar="1-100",
        help="store pages as JPEG at this quality, even for PNG inputs "
             "(default: reuse the source JPEG quality; PNG inputs stay lossless)",
    )
    parser.add_argument(
        "--lossless", action="store_true",
        help="always store pages losslessly as PNG, even for JPEG inputs",
    )
    args = parser.parse_args()

    if not args.input.is_file():
        print(f"File not found: {args.input}", file=sys.stderr)
        return 1
    if args.dpi <= 0:
        print("--dpi must be positive", file=sys.stderr)
        return 1
    margin_top = args.margin if args.margin_top is None else args.margin_top
    margin_bottom = args.margin if args.margin_bottom is None else args.margin_bottom
    if min(args.margin, margin_top, margin_bottom, args.pad, args.snap) < 0:
        print(
            "--margin, --margin-top, --margin-bottom, --pad and --snap "
            "must not be negative",
            file=sys.stderr,
        )
        return 1
    if args.quality is not None and not 1 <= args.quality <= 100:
        print("--quality must be between 1 and 100", file=sys.stderr)
        return 1
    if args.quality is not None and args.lossless:
        print("--quality and --lossless cannot be used together", file=sys.stderr)
        return 1

    try:
        page_width_mm, page_height_mm = parse_page_size(args.size, args.landscape)
        bg = ImageColor.getrgb(args.bg)[:3]
    except (ValueError, argparse.ArgumentTypeError) as error:
        print(error, file=sys.stderr)
        return 1

    page_width_px = mm_to_px(page_width_mm, args.dpi)
    page_height_px = mm_to_px(page_height_mm, args.dpi)
    margin_px = mm_to_px(args.margin, args.dpi) if args.margin else 0
    margin_top_px = mm_to_px(margin_top, args.dpi) if margin_top else 0
    margin_bottom_px = mm_to_px(margin_bottom, args.dpi) if margin_bottom else 0
    pad_px = mm_to_px(args.pad, args.dpi) if args.pad else 0

    content_width = page_width_px - 2 * margin_px
    content_height = page_height_px - margin_top_px - margin_bottom_px - pad_px
    if content_width <= 0 or content_height <= 0:
        print("Margins and padding leave no room for content", file=sys.stderr)
        return 1

    try:
        image, jpeg_options = load_image(args.input, bg)
    except OSError as error:
        print(f"Could not read image {args.input}: {error}", file=sys.stderr)
        return 1

    page_suffix, save_options = page_encoding(
        args.input, jpeg_options, args.quality, args.lossless
    )

    scale = content_width / image.width
    if not args.upscale:
        scale = min(1.0, scale)
    dest_width = max(1, int(round(image.width * scale)))
    slice_height = max(1, int(math.floor(content_height / scale)))

    snap_px = 0 if args.no_snap else int(round(args.snap / MM_PER_INCH * args.dpi / scale))
    slices = paginate(image, slice_height, snap_px)

    output = args.output or default_output(args.input)

    try:
        with tempfile.TemporaryDirectory(prefix="pagify-") as tmp:
            paths = []
            for index, (top, bottom) in enumerate(slices, start=1):
                page = Image.new("RGB", (page_width_px, page_height_px), bg)
                chunk = image.crop((0, top, image.width, bottom))
                if scale != 1.0:
                    size = (dest_width, max(1, int(round(chunk.height * scale))))
                    chunk = chunk.resize(size, Image.LANCZOS)
                x = (page_width_px - chunk.width) // 2
                page.paste(chunk, (x, margin_top_px))
                path = Path(tmp) / f"page-{index:05d}{page_suffix}"
                page.save(path, dpi=(args.dpi, args.dpi), **save_options)
                paths.append(path)

            pagesize = (mm_to_pt(page_width_mm), mm_to_pt(page_height_mm))
            layout = img2pdf.get_layout_fun(pagesize=pagesize, fit=img2pdf.FitMode.into)
            with output.open("wb") as stream:
                img2pdf.convert(paths, outputstream=stream, layout_fun=layout)
    except OSError as error:
        print(f"Failed to write {output}: {error}", file=sys.stderr)
        return 1

    snapped = sum(1 for top, bottom in slices[:-1] if bottom - top != slice_height)
    print(
        f"{args.input} -> {output}: {len(slices)} page(s), "
        f"scale {scale:.2f}, {snapped} cut(s) moved to a blank gap"
    )
    return 0


########
# Main #
########

if __name__ == "__main__":
    sys.exit(main())
