import math
import struct
import zlib
from pathlib import Path

size = 64
pixels = []
for y in range(size):
    row = bytearray()
    for x in range(size):
        radius = math.hypot(x - 31.5, y - 31.5)
        ring = 24.5 <= radius <= 27.5
        core = radius < 19
        beam = abs(x - y) < 2 and radius < 22
        if ring or beam:
            rgba = (90, 224, 161, 255)
        elif core:
            rgba = (19, 43, 35, 255)
        else:
            rgba = (16, 23, 25, 0)
        row.extend(rgba)
    pixels.append(bytes([0]) + bytes(row))

def chunk(name, data):
    return struct.pack('!I', len(data)) + name + data + struct.pack('!I', zlib.crc32(name + data) & 0xffffffff)

png = b'\x89PNG\r\n\x1a\n'
png += chunk(b'IHDR', struct.pack('!2I5B', size, size, 8, 6, 0, 0, 0))
png += chunk(b'IDAT', zlib.compress(b''.join(pixels)))
png += chunk(b'IEND', b'')
Path(__file__).with_name('icon.png').write_bytes(png)

