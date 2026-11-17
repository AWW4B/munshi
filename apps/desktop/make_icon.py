"""Draws the 1024x1024 source icon (a white M on Munshi green) with no dependencies; `npx tauri icon icon-source.png` makes every size from it."""
import struct, zlib
N = 1024
GREEN, WHITE = (47, 125, 91, 255), (255, 255, 255, 255)
px = [[GREEN] * N for _ in range(N)]
def rect(x0, y0, x1, y1):
    for y in range(y0, y1):
        for x in range(x0, x1):
            px[y][x] = WHITE
def line(x0, y0, x1, y1, w):
    steps = max(abs(x1 - x0), abs(y1 - y0))
    for i in range(steps + 1):
        cx, cy = x0 + (x1 - x0) * i // steps, y0 + (y1 - y0) * i // steps
        for dy in range(-w, w + 1):
            for dx in range(-w, w + 1):
                if 0 <= cx + dx < N and 0 <= cy + dy < N:
                    px[cy + dy][cx + dx] = WHITE
rect(250, 250, 330, 780); rect(694, 250, 774, 780)
line(290, 270, 512, 560, 40); line(734, 270, 512, 560, 40)
raw = b"".join(b"\x00" + b"".join(bytes(p) for p in row) for row in px)
def chunk(tag, data):
    c = struct.pack(">I", len(data)) + tag + data
    return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
open("icon-source.png", "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", N, N, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
