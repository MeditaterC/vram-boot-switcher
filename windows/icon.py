"""Compile the shared scalable icon into a multi-resolution Windows icon."""
from io import BytesIO
from pathlib import Path
import struct
import subprocess
import sys

from PIL import Image


def ico(svg):
    sizes = (16, 20, 24, 32, 40, 48, 64, 80, 96, 128, 256)
    directory = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    payload = bytearray()
    for size in sizes:
        data = subprocess.check_output(["rsvg-convert", "-w", str(size), str(svg)])
        if size <= 64:
            # Small sizes are 32-bit DIBs with a transparency mask for shell views.
            rgba = Image.open(BytesIO(data)).convert("RGBA")
            pixels = rgba.tobytes("raw", "BGRA", 0, -1)
            mask = bytearray(((size+31)//32)*4*size)
            for i, alpha in enumerate(pixels[3::4]):
                if not alpha:
                    mask[(i//size)*((size+31)//32)*4 + (i%size)//8] |= 0x80 >> (i%8)
            data = (struct.pack("<IiiHHIIiiII", 40, size, size*2, 1, 32, 0, len(pixels), 0, 0, 0, 0)
                    + pixels + mask)
        directory += struct.pack("<BBBBHHII", size%256, size%256, 0, 0, 1, 32, len(data), offset+len(payload))
        payload.extend(data)
    return directory+payload


if __name__ == "__main__":
    Path(sys.argv[1]).write_bytes(ico(Path(__file__).resolve().parents[1]/"assets/uma-boot-switch.svg"))
