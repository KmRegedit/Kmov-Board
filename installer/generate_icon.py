"""Generate a multi-resolution Windows icon from the KM group in the logo."""
from pathlib import Path
import struct

import resvg_py

ROOT = Path(__file__).resolve().parents[1]
LOGO = ROOT / "assets/svg/logo-kmov.svg"
OUT = ROOT / "assets/icons"


def main():
    # The logo's KM square occupies x=10..110, y=10..110.
    import xml.etree.ElementTree as ET
    root = ET.parse(LOGO).getroot()
    group = root.find("{http://www.w3.org/2000/svg}g")
    if group is None:
        raise ValueError("Không tìm thấy biểu tượng KM trong logo.")
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" '
           'viewBox="10 10 100 100">' + ET.tostring(group, encoding="unicode") + '</svg>')
    OUT.mkdir(parents=True, exist_ok=True)
    sizes = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
    frames = [resvg_py.svg_to_bytes(svg_string=svg, width=s, height=s) for s in sizes]
    offset = 6 + 16 * len(sizes)
    entries = []
    for size, frame in zip(sizes, frames):
        entries.append(struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0,
                                   1, 32, len(frame), offset))
        offset += len(frame)
    (OUT / "app.ico").write_bytes(struct.pack("<HHH", 0, 1, len(sizes))
                                  + b"".join(entries) + b"".join(frames))
    (OUT / "app.png").write_bytes(frames[-1])


if __name__ == "__main__":
    main()
