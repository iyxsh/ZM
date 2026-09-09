# -*- coding: utf-8 -*-
"""原图圆章极坐标环带分析：半径带 × 扇区 的墨密度分布。

目标：回答用户分层规范所需的 ground truth：
  - 章有几圈文字/分隔环？各圈半径区间？
  - 公司名 / 编号 / 专用章名 各覆盖多少角度（360环绕 vs 底弧 vs 横排）？
  - 五角星半径比例？
不依赖 OCR；只统计红墨在 (r, theta) 上的分布形态。
"""
import sys, os, math
import numpy as np
import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract_seals_v7 as v7
import extract_seals_v8 as v8

SRC = v7.SRC  # C:/Users/pc/Downloads/default.jpg

img = cv2.imread(SRC)
paper, black = v7.estimate_paper_black(img)
img_n = v7.levels_normalize(img, paper, black)
rmask = v7.detect_red_mask(img_n)
blobs = v7.find_seal_blobs(rmask, min_area=8000)
W, H = rmask.shape[1], rmask.shape[0]

ROUND_NAMES = ["公章", "合同", "财务"]
targets = {}
for b in blobs:
    name = v8.classify(b, W, H)
    if name in ROUND_NAMES and name not in targets:
        targets[name] = b

NB = 24          # 半径桶（每桶 ~ R0/24）
NS = 12          # 扇区（30° 一个）
r_frac = np.linspace(0.10, 1.00, NB + 1)   # 从 0.1R 到 1.0R


def analyze(name, bl):
    x, y, w, h = bl["bbox"]          # (x, y, w, h)
    cx, cy = bl["centroid"]
    R0 = max(w, h) / 2.0
    x0, y0, x1, y1 = int(cx - R0), int(cy - R0), int(cx + R0), int(cy + R0)
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(W, x1), min(H, y1)
    sub = rmask[y0:y1, x0:x1].astype(np.uint8)
    sy, sx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    rr = np.sqrt((sx - cx) ** 2 + (sy - cy) ** 2)
    th = np.degrees(np.arctan2(sy - cy, sx - cx)) % 360.0   # 0=右, 90=下
    ink = (sub > 0).astype(np.float32)
    print(f"\n================ {name}  R0={R0:.0f}px (bbox {w}x{h}) ================")

    # 1) 整体径向剖面：每桶总墨占比（环带定位：边框峰 / 文字峰 / 星体）
    prof = []
    for i in range(NB):
        m = (rr >= r_frac[i] * R0) & (rr < r_frac[i + 1] * R0)
        prof.append(float(ink[m].mean()) if m.sum() else 0.0)
    # ASCII 剖面（横=半径 0.1R→1.0R，竖=密度档）
    levels = 12
    print("径向剖面 (每格=1/24 半径带; 行越高墨越多):")
    for li in range(levels, 0, -1):
        bar = "".join("#" if p >= li / levels * 0.85 else ("+" if p >= li / levels * 0.45 else " ")
                      for p in prof)
        print(f"{li:2d}|{bar}")
    # 标注峰值带
    for i, p in enumerate(prof):
        if p > 0.20:
            print(f"  带{r_frac[i]*R0:5.0f}-{r_frac[i+1]*R0:5.0f}px  r={r_frac[i]:.2f}-{r_frac[i+1]:.2f}R  ink={p:.2f}")

    # 2) 环带×扇区 密度表：找出每个半径带内哪些角度有字
    print(f"环带×扇区密度 (行=半径带 {r_frac[0]*R0:.0f}->{r_frac[-1]*R0:.0f}px, 列=30°扇区, . 空, + <15%, # >=15%):")
    seg = ["%2d:%.1f-%.1fR" % (i, r_frac[i], r_frac[i + 1]) for i in range(NB)]
    grid = []
    for i in range(NB):
        m = (rr >= r_frac[i] * R0) & (rr < r_frac[i + 1] * R0)
        row = []
        for s in range(NS):
            a0, a1 = s * 30, (s + 1) * 30
            mm = m & (th >= a0) & (th < a1)
            row.append(float(ink[mm].mean()) if mm.sum() else 0.0)
        grid.append(row)
    # 打印：0° 在右，30° 递进 → 顶部文字在 90°(下=270° 上?) 角度定义 θ=0 右，90 下。
    hdr = "".join(f"{a*30:>3}°" for a in range(NS))
    print("      " + hdr)
    for i in range(NB - 1, -1, -1):   # 从外圈（大 r）到内圈
        row = grid[i]
        line = "".join("." if p < 0.03 else ("+" if p < 0.15 else "#") for p in row)
        print(f"{seg[i]} |{line}|")


for nm in ROUND_NAMES:
    if nm in targets:
        analyze(nm, targets[nm])
    else:
        print(f"[{nm}] not found!")
