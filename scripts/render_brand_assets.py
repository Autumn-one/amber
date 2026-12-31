"""Render all Amber raster brand assets from the canonical SVG mark."""
from __future__ import annotations

import argparse
import io
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "assets" / "amber-mark.svg"
OUTPUTS = {
    ROOT / "assets" / "amber-mark.png": ("png", 1024),
    ROOT / "assets" / "amber.ico": ("ico", (16, 24, 32, 48, 64, 128, 256)),
    ROOT / "frontend" / "public" / "amber-mark.png": ("png", 256),
    ROOT / "frontend" / "public" / "favicon.ico": ("ico", (16, 32, 48)),
}


def _parse_points(value: str) -> list[tuple[float, float]]:
    numbers = [float(number) for number in re.findall(r"-?\d+(?:\.\d+)?", value)]
    if len(numbers) < 6 or len(numbers) % 2:
        raise ValueError(f"Invalid polygon point list: {value}")
    return list(zip(numbers[::2], numbers[1::2]))


def render_mark(size: int, supersample: int = 4) -> Image.Image:
    root = ET.parse(SOURCE).getroot()
    view_box = [float(value) for value in root.attrib["viewBox"].split()]
    if view_box != [0.0, 0.0, 1024.0, 1024.0]:
        raise ValueError(f"Unexpected SVG viewBox: {view_box}")

    canvas_size = size * supersample
    scale = canvas_size / view_box[2]
    image = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    namespace = {"svg": "http://www.w3.org/2000/svg"}
    polygons = root.findall("svg:polygon", namespace)
    if not polygons:
        raise ValueError("Brand SVG contains no polygons")

    for polygon in polygons:
        points = [(x * scale, y * scale) for x, y in _parse_points(polygon.attrib["points"])]
        color = ImageColor.getrgb(polygon.attrib["fill"]) + (255,)
        draw.polygon(points, fill=color)

    return image.resize((size, size), Image.Resampling.LANCZOS)


def generated_asset_bytes() -> dict[Path, bytes]:
    master = render_mark(1024)
    generated: dict[Path, bytes] = {}
    for path, (kind, value) in OUTPUTS.items():
        buffer = io.BytesIO()
        if kind == "png":
            size = int(value)
            image = master if size == 1024 else master.resize((size, size), Image.Resampling.LANCZOS)
            image.save(buffer, format="PNG", optimize=True)
        else:
            sizes = [(int(size), int(size)) for size in value]
            master.save(buffer, format="ICO", sizes=sizes)
        generated[path] = buffer.getvalue()
    return generated


def generate(check: bool = False) -> bool:
    stale = []
    for path, content in generated_asset_bytes().items():
        if not path.is_file() or path.read_bytes() != content:
            stale.append(path)
            if not check:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)

    if stale:
        action = "stale" if check else "updated"
        for path in stale:
            print(f"[brand] {action}: {path.relative_to(ROOT)}")
    else:
        print("[brand] assets are current")
    return not stale


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail when generated assets are stale")
    args = parser.parse_args()
    current = generate(check=args.check)
    return 0 if current or not args.check else 1


if __name__ == "__main__":
    raise SystemExit(main())
