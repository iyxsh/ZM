# -*- coding: utf-8 -*-
"""验证 v9.4：右侧数字弧位序+阅读方向 + 私章版式。"""
import os, sys
import numpy as np
import cv2
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract_seals_v9 as v9


def ascii_render(canvas, cols, rows, dark_frac=0.04):
    g = np.asarray(canvas.convert("L"), dtype=np.float32)
    h, w = g.shape
    bw, bh = max(1, w // cols), max(1, h // rows)
    out = []
    for ry in range(rows):
        line = ""
        for rx in range(cols):
            blk = g[ry * bh:(ry + 1) * bh, rx * bw:(rx + 1) * bw]
            frac = ((blk < 150).mean() if blk.size else 0)
            line += "#" if frac > dark_frac else " "
        out.append(line.rstrip())
    return "\n".join(out)


if __name__ == "__main__":
    print("=" * 60)
    print("  数字弧位序验证（应在右侧 1-5 点钟方向，顶到底）")
    print("=" * 60)
    for name in ["公章", "合同", "财务"]:
        spec = v9.SPECS[name]
        num = spec["bottom_number"]
        rn = spec["a"] - 30
        chars = v9.arc_chars_right(num, rn, rn * (spec["b"] / spec["a"]), 140)
        print(f"\n  [{name}] 数字={num}  弧位：")
        for ch, x, y, rot in chars:
            print(f"    {ch}  x={x:6.1f} y={y:6.1f}  rot={rot:+6.1f}")

    print("\n" + "=" * 60)
    print("  公章 右侧数字带高分辨率 zoom")
    print("=" * 60)
    canvas = v9.build_png("公章", v9.SPECS["公章"])
    crop = canvas.crop((500, 50, 950, 950))
    print(ascii_render(crop, 80, 70))

    print("\n" + "=" * 60)
    print("  私章 高分辨率")
    print("=" * 60)
    canvas_p = v9.build_png("私章", v9.SPECS["私章"])
    print(ascii_render(canvas_p, 70, 50))
