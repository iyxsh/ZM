# -*- coding: utf-8 -*-
"""研究原图 5 个章的真实版式：编号沿内圈怎么排？私章真实布局？
渲染原图掩膜（旋转正立）为 ASCII，重点看底部内圈编号与私章。"""
import os, math, sys
import numpy as np
import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract_seals_v7 as v7
import extract_seals_v8 as v8

SRC = "C:/Users/pc/Downloads/default.jpg"
VIEW = 1000
C = VIEW // 2

# v8 已给的校正角
CORR = {"合同": -0.12, "公章": 9.21, "发票": 33.06, "财务": 16.38, "私章": 49.92}


def ascii_render(mask, cols=78, rows=40, dark_frac=0.10):
    g = (mask > 0).astype(np.float32)
    h, w = g.shape
    bw, bh = max(1, w // cols), max(1, h // rows)
    out = []
    for ry in range(rows):
        line = ""
        for rx in range(cols):
            block = g[ry * bh:(ry + 1) * bh, rx * bw:(rx + 1) * bw]
            frac = (block.mean() if block.size else 0)
            line += "#" if frac > dark_frac else " "
        out.append(line.rstrip())
    return "\n".join(out)


def get_blob_mask(name):
    img = cv2.imread(SRC)
    paper, black = v7.estimate_paper_black(img)
    img_n = v7.levels_normalize(img, paper, black)
    rmask = v7.detect_red_mask(img_n)
    blobs = v7.find_seal_blobs(rmask, min_area=8000)
    W, H = rmask.shape[1], rmask.shape[0]
    tgt = None
    for b in blobs:
        if v8.classify(b, W, H) == name:
            tgt = b
            break
    x, y, w, h = tgt["bbox"]
    pad = int(0.12 * max(w, h))
    x0, y0 = max(0, x - pad), max(0, y - pad)
    x1, y1 = min(W, x + w + pad), min(H, y + h + pad)
    crop = rmask[y0:y1, x0:x1]
    crop = v7.dominant_cluster_mask(crop)
    cnts, _ = cv2.findContours((crop > 0).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    main = max(cnts, key=cv2.contourArea)
    (xc, yc), rr = cv2.minEnclosingCircle(main)
    xc, yc, Rr = x0 + xc, y0 + yc, rr
    side = int(2 * Rr + 2 * pad)
    xs = max(0, int(xc - side / 2)); ys = max(0, int(yc - side / 2))
    sq = rmask[ys:ys + side, xs:xs + side]
    if sq.shape[0] < 2 or sq.shape[1] < 2:
        sq = rmask
    M = cv2.getRotationMatrix2D((sq.shape[1] / 2, sq.shape[0] / 2), CORR[name], 1.0)
    rot = cv2.warpAffine(sq, M, (sq.shape[1], sq.shape[0]))
    up = cv2.resize(rot, (VIEW, VIEW), interpolation=cv2.INTER_NEAREST)
    return up, Rr


def main():
    for name in ["公章", "合同", "财务", "私章"]:
        up, R = get_blob_mask(name)
        print("=" * 84)
        print(f"  【原图 {name}】  R(原始)≈{R:.0f}px   整章正立 ASCII（编号/私章布局在底部）")
        print("=" * 84)
        print(ascii_render(up, cols=84, rows=42, dark_frac=0.08))
        # 底部内圈放大：下半部、半径 0.30R~0.85R 区域
        yy, xx = np.ogrid[:VIEW, :VIEW]
        dist = np.sqrt((xx - C) ** 2 + (yy - C) ** 2)
        band = (up > 0)
        # 仅保留下半部 + 半径 > 0.30*VIEW/2 区域
        lower = yy > C
        inner = dist > 0.30 * (VIEW / 2)
        m2 = band & lower & inner
        print(f"  ---- {name} 底部内圈（下半、半径>0.30R）放大 ----")
        print(ascii_render(m2.astype(np.uint8) * 255, cols=84, rows=22, dark_frac=0.06))
        print()


if __name__ == "__main__":
    main()
