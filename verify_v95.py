# -*- coding: utf-8 -*-
"""验证 v9.5：底部内圈防伪码位序（左→右阅读）+ 位置 + 私章字号比例。"""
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
    print("=" * 66)
    print("  底部内圈防伪码位序（应 i=0 在左 → i=last 在右，左到右阅读）")
    print("=" * 66)
    for name in ["公章", "合同", "财务"]:
        spec = v9.SPECS[name]
        num = spec["bottom_number"]
        rn = spec["a"] - 65
        chars = v9.arc_chars_bottom(num, rn, rn * (spec["b"] / spec["a"]), 110)
        xs = [c[1] for c in chars]
        order_ok = "✓ 左→右" if xs[0] < xs[-1] else "✗ 右→左(倒)"
        print(f"\n  [{name}] 数字={num}  首个x={xs[0]:.1f} 末个x={xs[-1]:.1f}  {order_ok}")
        print(f"    首位'{num[0]}' x={chars[0][1]:.1f} y={chars[0][2]:.1f} rot={chars[0][3]:+.1f}")
        mid = chars[len(chars) // 2]
        print(f"    中位'{mid[0]}' x={mid[1]:.1f} y={mid[2]:.1f} rot={mid[3]:+.1f} (底点应 rot≈0)")
        print(f"    末位'{num[-1]}' x={chars[-1][1]:.1f} y={chars[-1][2]:.1f} rot={chars[-1][3]:+.1f}")
        # 重叠检查
        yb = v9.C + 155
        print(f"    'XX专用章' y={yb}  号弧底点 y={max(c[2] for c in chars):.1f}")

    print("\n" + "=" * 66)
    print("  公章 底部内圈号弧 zoom（应可读 4115090034121，左→右）")
    print("=" * 66)
    canvas = v9.build_png("公章", v9.SPECS["公章"])
    crop = canvas.crop((150, 600, 850, 900))
    print(ascii_render(crop, 110, 26))

    print("\n" + "=" * 66)
    print("  私章（印 240 / 姓名 200）")
    print("=" * 66)
    canvas_p = v9.build_png("私章", v9.SPECS["私章"])
    print(ascii_render(canvas_p, 66, 40))
