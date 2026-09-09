# -*- coding: utf-8 -*-
"""还原原图私章的真实布局（左'印' + 右姓名? 还是别的？）。"""
import os, sys
import numpy as np
import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract_seals_v7 as v7
import extract_seals_v8 as v8

SRC = "C:/Users/pc/Downloads/default.jpg"
VIEW = 1000
C = VIEW // 2
CORR = {"私章": 49.92}


def get_upright(name):
    img = cv2.imread(SRC)
    paper, black = v7.estimate_paper_black(img)
    img_n = v7.levels_normalize(img, paper, black)
    rmask = v7.detect_red_mask(img_n)
    blobs = v7.find_seal_blobs(rmask, min_area=8000)
    W, H = rmask.shape[1], rmask.shape[0]
    tgt = next(b for b in blobs if v8.classify(b, W, H) == name)
    x, y, w, h = tgt["bbox"]
    pad = int(0.12 * max(w, h))
    x0, y0 = max(0, x - pad), max(0, y - pad)
    x1, y1 = min(W, x + w + pad), min(H, y + h + pad)
    crop = rmask[y0:y1, x0:x1]
    crop = v7.dominant_cluster_mask(crop)
    cnts, _ = cv2.findContours((crop > 0).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    main = max(cnts, key=cv2.contourArea)
    (xc, yc), rr = cv2.minEnclosingCircle(main)
    xc, yc = x0 + xc, y0 + yc
    side = int(2 * rr + 2 * pad)
    xs = max(0, int(xc - side / 2)); ys = max(0, int(yc - side / 2))
    sq = rmask[ys:ys + side, xs:xs + side]
    M = cv2.getRotationMatrix2D((sq.shape[1] / 2, sq.shape[0] / 2), CORR[name], 1.0)
    rot = cv2.warpAffine(sq, M, (sq.shape[1], sq.shape[0]))
    up = cv2.resize(rot, (VIEW, VIEW), interpolation=cv2.INTER_NEAREST)
    return up


def ascii_render(mask, cols, rows, dark_frac):
    g = (mask > 0).astype(np.float32)
    h, w = g.shape
    bw, bh = max(1, w // cols), max(1, h // rows)
    out = []
    for ry in range(rows):
        line = ""
        for rx in range(cols):
            block = g[ry * bh:(ry + 1) * bh, rx * bw:(rx * bw + bw if rx * bw + bw <= w else w)]
            frac = (block.mean() if block.size else 0)
            line += "#" if frac > dark_frac else " "
        out.append(line.rstrip())
    return "\n".join(out)


up = get_upright("私章")
print("=" * 80)
print("  【原图 私章】 正立 ASCII（看 印/姓 名 真实布局）")
print("=" * 80)
print(ascii_render(up, cols=70, rows=70, dark_frac=0.06))
# 四分格：左上/右上/左下/右下 各字符分布
print()
for label, (y0f, y1f, x0f, x1f) in {
    "左上": (0.0, 0.5, 0.0, 0.5), "右上": (0.0, 0.5, 0.5, 1.0),
    "左下": (0.5, 1.0, 0.0, 0.5), "右下": (0.5, 1.0, 0.5, 1.0)}.items():
    sub = up[int(y0f * VIEW):int(y1f * VIEW), int(x0f * VIEW):int(x1f * VIEW)]
    ink = int((sub > 0).sum())
    print(f"  {label}: 墨像素={ink}")
