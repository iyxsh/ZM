#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成 Tauri 应用图标源图 —— src-tauri/app-icon.png（1024×1024，带透明通道）

设计：与产品语义一致的「印章」母题 —— 印泥红圆面 + 白色外环 + 白色五角星（顶点朝上）。
CI 侧由 scripts/build-target.sh 调用 `tauri icon app-icon.png` 由此源图派生出
全平台图标集（png 各尺寸 / .ico / .icns / Android / iOS）。

用法：python scripts/gen-app-icon.py
"""
import math
import os

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "src-tauri", "app-icon.png")

SIZE = 1024
SS = 4                      # 超采样倍数（抗锯齿）
INK = (176, 31, 36, 255)    # #B01F24 与国标模板默认印泥色一致
WHITE = (255, 255, 255, 255)


def star_points(cx, cy, r_out, r_in, rot_deg=-90.0):
    pts = []
    for i in range(10):
        r = r_out if i % 2 == 0 else r_in
        a = math.radians(rot_deg + i * 36.0)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def main():
    N = SIZE * SS
    img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    pad = int(0.02 * N)
    cx = cy = N / 2.0
    r = N / 2.0 - pad

    # 印面：红圆
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=INK)

    # 白色外环（仿外框双线里的内白线）
    rw = max(2, int(0.022 * N))
    rb = r - int(0.045 * N)
    d.ellipse([cx - rb, cy - rb, cx + rb, cy + rb], outline=WHITE, width=rw)

    # 中央白色五角星（顶点朝上）
    r_out = 0.30 * N
    r_in = r_out * math.sin(math.radians(18)) / math.sin(math.radians(54))
    d.polygon(star_points(cx, cy, r_out, r_in), fill=WHITE)

    img = img.resize((SIZE, SIZE), Image.LANCZOS)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    img.save(OUT, "PNG")
    print("已生成 %s（%d×%d）" % (os.path.relpath(OUT, ROOT), SIZE, SIZE))


if __name__ == "__main__":
    main()
