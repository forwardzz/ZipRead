# -*- coding: utf-8 -*-
"""生成应用图标 assets/icon.ico 与 assets/icon.png。

用法：.venv\\Scripts\\python.exe -X utf8 tools\\make_icon.py

双气泡：墨色泡是源文本、品牌蓝泡是译文，两泡各带白色描边分层。16–48 px
用去掉文字条的简化构图，64 px 以上才画气泡内文字条；9 档尺寸都由 1024
源图单独降采样，而不是拿一张图统一缩放。纯 Pillow 绘制，重复运行像素一致。
"""

import io
import math
import struct
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

S = 1024
BLUE = (47, 107, 255, 255)
INK = (17, 24, 39, 255)
WHITE = (255, 255, 255, 255)
BG = (235, 240, 252, 255)

INK_BOX = (92, 92, 624, 624)
INK_R = 152
INK_TAIL = ((270, 595), (170, 790), (430, 645))
BLUE_BOX = (446, 446, 930, 930)
BLUE_R = 152
SEAM = 20
RADIUS_BG = 232

SIZES_SMALL = (16, 20, 24, 32, 40, 48)
SIZES_LARGE = (64, 128, 256)


def centroid(pts):
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


def inset_polygon(pts, dist):
    """把凸多边形每条边朝质心平移 dist，返回相邻边求交后的新顶点。"""
    g = centroid(pts)
    n = len(pts)
    lines = []
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy)
        d = (dx / length, dy / length)
        nx, ny = -d[1], d[0]
        mx, my = (a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0
        if (g[0] - mx) * nx + (g[1] - my) * ny < 0:
            nx, ny = -nx, -ny
        lines.append(((a[0] + nx * dist, a[1] + ny * dist), d))
    out = []
    for i in range(n):
        p1, d1 = lines[i - 1]
        p2, d2 = lines[i]
        den = d1[0] * d2[1] - d1[1] * d2[0]
        if abs(den) < 1e-9:
            out.append(p2)
            continue
        t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / den
        out.append((p1[0] + t * d1[0], p1[1] + t * d1[1]))
    return out


def bubble(img, box, radius, color, seam, tail=None, text=None):
    """画一个带白描边的气泡；尾三角由外层坐标内缩 seam 得到实色层。"""
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(
        [box[0] - seam, box[1] - seam, box[2] + seam, box[3] + seam],
        radius=radius + seam,
        fill=WHITE,
    )
    if tail:
        d.polygon(tail, fill=WHITE)
    d.rounded_rectangle(box, radius=radius, fill=color)
    if tail:
        d.polygon(inset_polygon(tail, seam), fill=color)
    if text:
        text(d)


def render(with_text=True):
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle(
        [0, 0, S - 1, S - 1], radius=RADIUS_BG, fill=BG
    )

    def ink_text(d):
        d.rounded_rectangle([176, 246, 476, 292], radius=23, fill=WHITE)
        d.rounded_rectangle([176, 352, 386, 398], radius=23, fill=(255, 255, 255, 150))

    def blue_text(d):
        d.rounded_rectangle([516, 610, 840, 656], radius=23, fill=WHITE)
        d.rounded_rectangle([516, 716, 740, 762], radius=23, fill=(255, 255, 255, 150))

    bubble(img, INK_BOX, INK_R, INK, SEAM, INK_TAIL, ink_text if with_text else None)
    bubble(img, BLUE_BOX, BLUE_R, BLUE, SEAM, None, blue_text if with_text else None)
    return img


def bmp_frame(im):
    """ICO 内嵌 32bit BMP 帧（bottom-up BGRA + 1bpp AND 掩码），小尺寸兼容性更好。"""
    size = im.width
    px = im.load()
    xor = bytearray()
    for y in range(size - 1, -1, -1):
        for x in range(size):
            r, g, b, a = px[x, y]
            xor += bytes((b, g, r, a))
    row_bytes = ((size + 31) // 32) * 4
    and_mask = bytearray()
    for y in range(size - 1, -1, -1):
        row = bytearray(row_bytes)
        for x in range(size):
            if px[x, y][3] == 0:
                row[x >> 3] |= 0x80 >> (x & 7)
        and_mask += row
    header = struct.pack(
        "<IiiHHIIiiII",
        40,
        size,
        size * 2,
        1,
        32,
        0,
        len(xor) + len(and_mask),
        0,
        0,
        0,
        0,
    )
    return header + bytes(xor) + bytes(and_mask)


def png_frame(im):
    buf = io.BytesIO()
    im.convert("RGBA").save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def build_ico(frames, path):
    frames = sorted(frames, key=lambda item: item[0])
    count = len(frames)
    header = struct.pack("<HHH", 0, 1, count)
    entries, blobs = b"", []
    offset = 6 + 16 * count
    for size, data in frames:
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
        blobs.append(data)
    path.write_bytes(header + entries + b"".join(blobs))


def main():
    big = render(with_text=True)
    small = render(with_text=False)

    frames = []
    for size in SIZES_SMALL:
        frames.append((size, bmp_frame(small.resize((size, size), Image.LANCZOS))))
    for size in SIZES_LARGE:
        frames.append((size, png_frame(big.resize((size, size), Image.LANCZOS))))

    build_ico(frames, ASSETS / "icon.ico")
    big.resize((512, 512), Image.LANCZOS).save(ASSETS / "icon.png")
    print(f"wrote {ASSETS / 'icon.ico'} ({len(frames)} frames) and icon.png (512x512)")


if __name__ == "__main__":
    main()
