# -*- coding: utf-8 -*-
"""深入侦察原图：圆章底部数字带 + 私章真实排布。最小去噪，高分辨率 ASCII。"""
import os, sys, math
import numpy as np
import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract_seals_v7 as v7
import extract_seals_v8 as v8

SRC = "C:/Users/pc/Downloads/default.jpg"
VIEW = 1000
C = VIEW // 2

CORR = {"公章": 9.21, "合同": -0.12, "财务": 16.38, "发票": 33.06, "私章": 49.92}


def get_mask(name, pad_frac=0.06):
    img = cv2.imread(SRC)
    paper, black = v7.estimate_paper_black(img)
    img_n = v7.levels_normalize(img, paper, black)
    rmask = v7.detect_red_mask(img_n)
    blobs = v7.find_seal_blobs(rmask, min_area=8000)
    W, H = rmask.shape[1], rmask.shape[0]
    tgt = None
    for b in blobs:
        if v8.classify(b, W, H) == name:
            tgt = b; break
    x0, y0, x1, y1 = b["bbox"]
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    R = max(x1 - x0, y1 - y0) / 2
    half = int(R * (1 + pad_frac))
    # 旋转正立
    M = cv2.getRotationMatrix2D((cx, cy), -CORR[name], 1.0)
    rot = cv2.warpAffine(rmask, M, (rmask.shape[1], rmask.shape[0]))
    rx0, ry0 = max(0, int(cx - half)), max(0, int(cy - half))
    rx1, ry1 = min(rot.shape[1], int(cx + half)), min(rot.shape[0], int(cy + half))
    patch = rot[ry0:ry1, rx0:rx1]
    if patch.shape[0] < 5 or patch.shape[1] < 5:
        patch = rot
    up = cv2.resize(patch, (VIEW, VIEW), interpolation=cv2.INTER_NEAREST)
    return up


def ascii_render(mask, cols, rows, dark_frac=0.04):
    g = mask.astype(np.float32)
    h, w = g.shape
    bw, bh = max(1, w // cols), max(1, h // rows)
    out = []
    for ry in range(rows):
        line = ""
        for rx in range(cols):
            blk = g[ry * bh:(ry + 1) * bh, rx * bw:(rx + 1) * bw]
            frac = (blk > 0).mean() if blk.size else 0
            line += "#" if frac > dark_frac else " "
        out.append(line.rstrip())
    return "\n".join(out)


if __name__ == "__main__":
    for name in ["公章", "财务", "私章"]:
        m = get_mask(name)
        print("#" * 80)
        print(f"  原图 {name}（正立，最小去噪）  —— 全局预览")
        print("#" * 80)
        print(ascii_render(m, 64, 32))
        if name != "私章":
            # 底部数字带特写（下半部）
            band = m[500:1000, :]
            print(f"\n--- {name} 底部内圈数字带特写（下半 500px，120 列）---")
            print(ascii_render(band, 120, 22))
        print()
