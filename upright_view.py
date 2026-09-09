# -*- coding: utf-8 -*-
"""将 5 枚原章旋转到正立后 ASCII 目检：确认文字弧真实分布（顶弧/底弧/全周/横排）。

角度来源：v8 corrected_angle 输出的校正角（星尖朝上约定）。
"""
import sys, os, math
import numpy as np
import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract_seals_v7 as v7
import extract_seals_v8 as v8

img = cv2.imread(v7.SRC)
paper, black = v7.estimate_paper_black(img)
img_n = v7.levels_normalize(img, paper, black)
rmask = v7.detect_red_mask(img_n)
blobs = v7.find_seal_blobs(rmask, min_area=8000)
W, H = rmask.shape[1], rmask.shape[0]

# v8 corrected_angle 已输出过的校正角（星尖朝上）
CORR = {"公章": 9.21, "合同": -0.12, "财务": 16.38, "发票": 33.06, "私章": 49.92}

def render(name, cols=96, rows=44):
    tgt = None
    for b in blobs:
        if v8.classify(b, W, H) == name:
            tgt = b
            break
    if tgt is None:
        print(f"[{name}] not found")
        return
    x, y, w, h = tgt["bbox"]
    cx, cy = tgt["centroid"]
    R0 = max(w, h) / 2.0 + 6
    x0, y0, x1, y1 = int(cx - R0), int(cy - R0), int(cx + R0), int(cy + R0)
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(W, x1), min(H, y1)
    # 旋转正立（星尖朝上 / 椭圆长轴水平方向按校正角）
    ang = -CORR[name]  # warpAffine 逆时针为正? 用 - 让其按此前修正方向
    M = cv2.getRotationMatrix2D((cx, cy), ang, 1.0)
    rot = cv2.warpAffine(rmask, M, (W, H))
    sub = rot[y0:y1, x0:x1]
    up = cv2.resize(sub, (cols * 2, rows * 2), interpolation=cv2.INTER_AREA)
    g = up.astype(np.float32)
    print(f"\n======== {name}  校正角={CORR[name]}° ========")
    bw, bh = max(1, g.shape[1] // cols), max(1, g.shape[0] // rows)
    for ry in range(rows):
        line = ""
        for rx in range(cols):
            blk = g[ry * bh:(ry + 1) * bh, rx * bw:(rx + 1) * bw]
            frac = (blk > 0).mean() if blk.size else 0.0
            line += "#" if frac > 0.5 else ("+" if frac > 0.18 else ("." if frac > 0.05 else " "))
        print(line.rstrip())

for n in ["公章", "合同", "财务"]:
    render(n)
