# -*- coding: utf-8 -*-
"""放大校验：圆章底部内圈数字弧是否就位、是否沿弧、有无重叠。"""
import os, numpy as np
import extract_seals_v9 as v9


def zoom(canvas, y0f, y1f, x0f, x1f, cols=110, rows=26, df=0.03):
    g = np.asarray(canvas.convert("L"), dtype=np.float32)
    h, w = g.shape
    sub = g[int(y0f * h):int(y1f * h), int(x0f * w):int(x1f * w)]
    bh, bw = max(1, sub.shape[0] // rows), max(1, sub.shape[1] // cols)
    out = []
    for ry in range(rows):
        line = ""
        for rx in range(cols):
            blk = sub[ry * bh:(ry + 1) * bh, rx * bw:(rx + 1) * bw]
            frac = ((blk < 150).mean() if blk.size else 0)
            line += "#" if frac > df else " "
        out.append(line.rstrip())
    return "\n".join(out)


for name in ["公章", "合同", "财务"]:
    spec = v9.SPECS[name]
    cv = v9.build_png(name, spec)
    print("=" * 110)
    print(f"  【{name}】 底部内圈数字弧 放大 (y 0.55-0.98)")
    print("=" * 110)
    print(zoom(cv, 0.55, 0.98, 0.02, 0.98, cols=110, rows=24, df=0.03))
    print()
