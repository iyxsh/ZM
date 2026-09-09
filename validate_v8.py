# -*- coding: utf-8 -*-
"""v8 校验：把 5 张 SVG 光栅化 -> PNG，拼图 + ASCII 复核。"""
import os
from svglib.svglib import svg2rlg
from reportlab.graphics import renderPM
from PIL import Image
import numpy as np

OUT = "seals_v8"
NAMES = ["合同", "公章", "发票", "财务", "私章"]


def rasterize(svg, png):
    d = svg2rlg(svg)
    renderPM.drawToFile(d, png, fmt="PNG")
    return png


def ascii_render(png, cols=64, rows=32, ch="#"):
    im = Image.open(png).convert("L")
    w, h = im.size
    a = np.asarray(im, dtype=np.float32)
    # 降采样到 cols x rows，按块均值
    bw = max(1, w // cols)
    bh = max(1, h // rows)
    out = []
    for ry in range(rows):
        line = ""
        for rx in range(cols):
            block = a[ry * bh:(ry + 1) * bh, rx * bw:(rx + 1) * bw]
            v = block.mean() if block.size else 255
            # ink (dark) -> '#', paper (bright) -> ' '
            line += ch if v < 150 else " "
        out.append(line.rstrip())
    return "\n".join(out)


def main():
    pngs = []
    for n in NAMES:
        svg = os.path.join(OUT, f"{n}_seal.svg")
        png = os.path.join(OUT, f"{n}_seal.png")
        if os.path.exists(svg):
            rasterize(svg, png)
            pngs.append((n, png))
            print("="*70)
            print(f"  {n}  ({png})")
            print("="*70)
            print(ascii_render(png))
    # 拼图：等宽拼成一行
    if pngs:
        imgs = [Image.open(p).convert("RGBA") for _, p in pngs]
        tw, th = imgs[0].size
        pad = 20
        mont = Image.new("RGBA", ((tw + pad) * len(imgs) - pad, th), (255, 255, 255, 255))
        for i, im in enumerate(imgs):
            mont.paste(im, (i * (tw + pad), 0))
        mp = os.path.join(OUT, "montage_v8.png")
        mont.convert("RGB").save(mp)
        print("\n拼图已生成:", mp, mont.size)


if __name__ == "__main__":
    main()
