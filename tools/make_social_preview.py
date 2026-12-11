# -*- coding: utf-8 -*-
"""生成 GitHub 社交预览图 1280x640（assets/social-preview.png）。

用法：.venv\\Scripts\\python.exe -X utf8 tools\\make_social_preview.py
纯 Pillow 绘制，不依赖 Qt/窗口，重复运行像素一致。
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
W, H = 1280, 640
BG = (18, 21, 26)
FG = (232, 234, 237)
MUTED = (150, 156, 166)
ACCENT = (122, 162, 255)
GREEN = (111, 207, 151)
PANEL = (30, 33, 38)
PANEL_BORDER = (52, 57, 64)

FONT_DIR = Path("C:/Windows/Fonts")
F_BOLD = FONT_DIR / "msyhbd.ttc"
F_REG = FONT_DIR / "msyh.ttc"
F_MONO = FONT_DIR / "consola.ttf"


def font(path, size):
    try:
        return ImageFont.truetype(str(path), size)
    except OSError:
        return ImageFont.load_default()


def rounded(draw, box, radius, fill, outline=None, width=1):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def main():
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    # 背景光晕
    glow = Image.new("RGB", (W, H), BG)
    gd = ImageDraw.Draw(glow)
    for i in range(220, 0, -1):
        a = int(26 * (1 - i / 220))
        gd.ellipse([W - 520 - i * 2, -160 - i, W - 520 + i * 2, 380 + i],
                   fill=(BG[0] + a // 2, BG[1] + a // 2, BG[2] + a))
    img = Image.blend(img, glow, 0.55)
    d = ImageDraw.Draw(img)

    # 细网格
    for x in range(0, W, 64):
        d.line([(x, 0), (x, H)], fill=(24, 28, 34), width=1)
    for y in range(0, H, 64):
        d.line([(0, y), (W, y)], fill=(24, 28, 34), width=1)

    # 右侧窗口阴影（先铺底，避免把左侧文字一起压暗）
    px, py, pw, ph = 690, 120, 520, 400
    shadow = Image.new("RGB", (W, H), BG)
    sd = ImageDraw.Draw(shadow)
    rounded(sd, (px + 8, py + 14, px + pw + 8, py + ph + 14), 24, (9, 11, 14))
    rounded(sd, (px + 4, py + 7, px + pw + 4, py + ph + 7), 24, (13, 15, 19))
    img = Image.blend(img, shadow, 0.45)
    d = ImageDraw.Draw(img)

    # 左侧品牌
    d.text((72, 96), "QUICKTRANSLATE", font=font(F_MONO, 22), fill=ACCENT)
    d.text((70, 140), "PeekRead", font=font(F_BOLD, 128), fill=FG)
    d.text((78, 300), "中英互查 · 一个热键 · 两秒拿到答案",
           font=font(F_REG, 30), fill=MUTED)

    # 键帽 Alt + Q
    kx, ky, kw, kh = 78, 384, 96, 78
    rounded(d, (kx, ky, kx + kw, ky + kh), 14, (38, 43, 51), (72, 79, 90), 2)
    d.text((kx + 16, ky + 18), "Alt", font=font(F_MONO, 30), fill=FG)
    d.text((kx + kw + 18, ky + 20), "+", font=font(F_MONO, 30), fill=MUTED)
    qx = kx + kw + 60
    rounded(d, (qx, ky, qx + 70, ky + kh), 14, (38, 43, 51), (72, 79, 90), 2)
    d.text((qx + 20, ky + 18), "Q", font=font(F_MONO, 30), fill=ACCENT)
    d.text((qx + 96, ky + 26), "呼出小窗", font=font(F_REG, 24), fill=MUTED)

    # 右侧窗口示意
    rounded(d, (px, py, px + pw, py + ph), 20, PANEL, PANEL_BORDER, 1)
    d.text((px + 30, py + 26), "防抖", font=font(F_BOLD, 34), fill=FG)
    d.text((px + pw - 190, py + 32), "qwen3.8-flash ▾", font=font(F_MONO, 15), fill=MUTED)
    d.line([(px + 24, py + 84), (px + pw - 24, py + 84)], fill=(45, 50, 58), width=1)

    cands = [("debounce", "常用 · 前端"), ("anti-shake", "相机 / 硬件"), ("jitter", "信号 / 抖动")]
    y = py + 100
    for i, (word, note) in enumerate(cands):
        if i == 0:
            rounded(d, (px + 20, y, px + pw - 20, y + 62), 10, (43, 61, 94))
        d.text((px + 40, y + 14), word, font=font(F_BOLD, 28), fill=FG if i else (235, 242, 255))
        d.text((px + pw - 250, y + 22), note, font=font(F_REG, 18), fill=MUTED)
        y += 74

    d.text((px + 30, py + ph - 52), "Enter 复制   ·   1/2/3 选行   ·   Esc 关闭",
           font=font(F_REG, 18), fill=MUTED)
    rounded(d, (px + pw - 96, py + ph - 58, px + pw - 30, py + ph - 24), 7,
            (36, 41, 48), (60, 66, 76), 1)
    d.text((px + pw - 82, py + ph - 54), "详情", font=font(F_REG, 17), fill=ACCENT)

    # 底部信息
    d.text((78, H - 72), "Windows 10/11  ·  PyQt5  ·  仅把查询发给你自己的接口",
           font=font(F_REG, 20), fill=(110, 116, 126))

    out = ROOT / "assets" / "social-preview.png"
    img.save(out, optimize=True)
    print("saved %s (%.1f KB)" % (out, out.stat().st_size / 1024))


if __name__ == "__main__":
    main()
