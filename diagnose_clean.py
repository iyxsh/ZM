# -*- coding: utf-8 -*-
"""原型验证：dominant_cluster 清洗 + 打印各章 e_aspect，确认 财务 杂讯可剔除。"""
import cv2
import numpy as np
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract_seals_v7 as v7

SRC = v7.SRC
PAD_RATIO = 0.20  # 适度收紧：既留边距又不吞噬远处杂讯

def dominant_cluster_mask(cmask, area_frac=0.06, dist_frac=0.50):
    """保留主连通域 + 与之相近(within dist_frac*anchor对角) 或 足够大(>=area_frac*max) 的域。
    剔除远处小杂讯（如财务右上角 770px 游离红迹）。"""
    nb, lab, st, ce = cv2.connectedComponentsWithStats((cmask > 0).astype(np.uint8), 8)
    if nb <= 1:
        return cmask
    areas = st[1:, 4]
    anchor = int(1 + int(np.argmax(areas)))
    ax, ay = ce[anchor]
    abx, aby, abw, abh = st[anchor][:4]
    anchor_diag = math.hypot(abw, abh)
    max_area = areas.max()
    keep = np.zeros_like(lab, dtype=bool)
    for i in range(1, nb):
        if st[i, 4] < 300:
            continue
        cx, cy = ce[i]
        d = math.hypot(cx - ax, cy - ay)
        if st[i, 4] >= area_frac * max_area or d <= dist_frac * anchor_diag:
            keep |= (lab == i)
    out = np.zeros_like(cmask)
    out[keep] = cmask[keep]
    return out

def ascii_render(mask, cols=60, rows=30):
    h, w = mask.shape
    out = []
    for ry in range(rows):
        line = ""
        for rx in range(cols):
            x0 = int(rx * w / cols); x1 = max(x0 + 1, int((rx + 1) * w / cols))
            y0 = int(ry * h / rows); y1 = max(y0 + 1, int((ry + 1) * h / rows))
            blk = mask[y0:y1, x0:x1] > 0
            line += "#" if blk.mean() > 0.35 else ("." if blk.mean() > 0.08 else " ")
        out.append(line)
    return "\n".join(out)

def main():
    img = cv2.imread(SRC); H, W = img.shape[:2]
    paper, black = v7.estimate_paper_black(img)
    img_n = v7.levels_normalize(img, paper, black)
    mask = v7.detect_red_mask(img_n)
    blobs = v7.find_seal_blobs(mask)
    for k, b in enumerate(blobs):
        x, y, w, h = b["bbox"]
        pad = int(PAD_RATIO * max(w, h))
        x0, y0 = max(0, x - pad), max(0, y - pad)
        x1, y1 = min(W, x + w + pad), min(H, y + h + pad)
        cmask = mask[y0:y1, x0:x1]
        cleaned = dominant_cluster_mask(cmask)
        # 几何量
        cnts, _ = cv2.findContours((cleaned > 0).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        main = max(cnts, key=cv2.contourArea)
        area = cv2.contourArea(main); peri = cv2.arcLength(main, True)
        circ = 4 * math.pi * area / (peri * peri) if peri > 0 else 0
        bx, by, bw, bh = cv2.boundingRect(main)
        e_aspect = 1.0
        if len(main) >= 5:
            (_, _), (MA, ma), _ = cv2.fitEllipse(main)
            e_aspect = max(MA, ma) / max(min(MA, ma), 1)
        px, py = b["centroid"]
        print(f"[{k}] 质心=({px:.0f},{py:.0f}) 圆度={circ:.2f} 椭圆比={e_aspect:.2f}")
        # 清洗前后组件数
        nb0, _, st0, _ = cv2.connectedComponentsWithStats((cmask > 0).astype(np.uint8), 8)
        nb1, _, st1, _ = cv2.connectedComponentsWithStats((cleaned > 0).astype(np.uint8), 8)
        a0 = sorted(st0[1:, 4].tolist(), reverse=True)[:5]
        a1 = sorted(st1[1:, 4].tolist(), reverse=True)[:5]
        print(f"    清洗前组件面积>300: {a0}")
        print(f"    清洗后组件面积>300: {a1}")
        print(ascii_render(cleaned))
        print()

if __name__ == "__main__":
    main()
