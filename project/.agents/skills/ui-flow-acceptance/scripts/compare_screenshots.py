"""Measure exact RGB differences and local SSIM for the same browser region."""

import argparse
import json
from pathlib import Path

try:
    from PIL import Image, ImageChops, ImageOps
except ModuleNotFoundError as error:
    raise SystemExit("Use a Python environment with Pillow installed.") from error


def load_png(path: Path) -> Image.Image:
    """Read a browser capture and composite transparent pixels on white."""
    with Image.open(path, formats=["PNG"]) as source:
        layer = source.convert("RGBA")
    canvas = Image.new("RGBA", layer.size, "white")
    return Image.alpha_composite(canvas, layer).convert("RGB")


def compute_ssim(first: Image.Image, second: Image.Image) -> float:
    """Average luminance SSIM over 8×8 blocks, weighted by their actual pixel counts."""
    width, height = first.size
    first_luma = first.convert("L").tobytes()
    second_luma = second.convert("L").tobytes()
    mean_stabilizer = (0.01 * 255) ** 2
    variance_stabilizer = (0.03 * 255) ** 2
    weighted_total = 0.0
    for top in range(0, height, 8):
        block_height = min(8, height - top)
        for left in range(0, width, 8):
            block_width = min(8, width - left)
            count = block_height * block_width
            sum_a = sum_b = squares_a = squares_b = products = 0
            for row in range(top, top + block_height):
                start = row * width + left
                stop = start + block_width
                for a, b in zip(first_luma[start:stop], second_luma[start:stop], strict=True):
                    sum_a += a
                    sum_b += b
                    squares_a += a * a
                    squares_b += b * b
                    products += a * b
            mean_a = sum_a / count
            mean_b = sum_b / count
            variance_a = squares_a / count - mean_a ** 2
            variance_b = squares_b / count - mean_b ** 2
            covariance = products / count - mean_a * mean_b
            luminance = (2 * mean_a * mean_b + mean_stabilizer) / (
                mean_a ** 2 + mean_b ** 2 + mean_stabilizer
            )
            structure = (2 * covariance + variance_stabilizer) / (
                variance_a + variance_b + variance_stabilizer
            )
            weighted_total += count * luminance * structure
    return weighted_total / (width * height)


def main() -> None:
    """Save a highlighted PNG and write measurements as JSON to stdout."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("actual", type=Path)
    parser.add_argument("--diff", type=Path, required=True, help="Output PNG path.")
    parser.add_argument("--pad", action="store_true", help="Align upper-left edges and pad with white.")
    args = parser.parse_args()

    if args.diff.resolve() in {args.baseline.resolve(), args.actual.resolve()}:
        parser.error("The diff path must be distinct from both source images.")

    baseline = load_png(args.baseline)
    actual = load_png(args.actual)
    baseline_size, actual_size = baseline.size, actual.size
    size_changed = baseline_size != actual_size
    if size_changed:
        if not args.pad:
            parser.error(f"Capture sizes differ ({baseline_size} and {actual_size}). Re-crop or use --pad.")
        width = max(baseline.width, actual.width)
        height = max(baseline.height, actual.height)
        baseline = ImageOps.expand(
            baseline, (0, 0, width - baseline.width, height - baseline.height), fill="white"
        )
        actual = ImageOps.expand(actual, (0, 0, width - actual.width, height - actual.height), fill="white")

    red, green, blue = ImageChops.difference(baseline, actual).split()
    max_channel = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    mask = max_channel.point([0] + [255] * 255)
    differences = mask.histogram()[255]
    highlight = Image.new("RGB", baseline.size, "#dc2626")
    Image.composite(highlight, baseline, mask).save(args.diff, format="PNG")

    print(json.dumps({
        "baseline_size": baseline_size,
        "actual_size": actual_size,
        "padded": size_changed,
        "different_pixels": differences,
        "different_percent": 100 * differences / (baseline.width * baseline.height),
        "ssim": round(compute_ssim(baseline, actual), 6),
    }, indent=2))


if __name__ == "__main__":
    main()
