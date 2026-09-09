# -*- coding: utf-8 -*-
"""用原图彩色旋转 + 红色通道渲染 ASCII：可读细笔画，直接目检原章布局。

对每枚章: 找 blob -> 校正旋转 -> 裁正方形 -> 提取红色通道强度
-> 高分辨率 ASCII（~110 cols），观察：
   - 公司名环排角度(全周 vs 上弧)
   - 星下是否有 "XX专用章" 大字横排
   - 编码弧位置(紧贴内圈? 底部? 数字朝向)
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

CORR = {"公章": 9.21, "合同": -0.12, "财务": 16.38, "发票": 33.06, "私章": 49.92}

def red_strength(bgr):
    """红色通道强度: 红高绿蓝低 -> 大; 反之为小。"""
    b = bgr[:, :, 0].astype(np.float32)
    g = bgr[:, :, 1].astype(np.float32)
    r = bgr[:, :, 2].astype(np.float32)
    return np.clip(r - np.maximum(b, g) - 20, 0, 255)

def render(name, cols=110, rows=50, thr=0.0):
    tgt = None
    for b in blobs:
        if v8.classify(b, W, H) == name:
            tgt = b; break
    if tgt is None:
        print(f"[{name}] not found"); return
    x, y, w, h = tgt["bbox"]
    cx, cy = tgt["centroid"]
    R0 = max(w, h) / 2.0 + 8
    x0, y0 = max(0, int(cx - R0)), max(0, int(cy - R0))
    x1, y1 = min(W, int(cx + R0)), min(H, int(cy + R0))
    M = cv2.getRotationMatrix2D((cx, cy), CORR[name], 1.0)   # 逆时针为正? 用负值试验
    rot = cv2.warpAffine(img_n, M, (W, H))
    sub = rot[y0:y1, x0:x1]
    rs = red_strength(sub)
    # 归一化 0-1
    mx = rs.max()
    if mx > 1:
        rs = rs / mx
    up = cv2.resize(rs, (cols * 2, rows * 2), interpolation=cv2.INTER_AREA)
    print(f"\n======== {name}  旋转{CORR[name]}° ========")
    bw_, bh_ = max(1, up.shape[1] // cols), max(1, up.shape[0] // rows)
    for ry in range(rows):
        line = ""
        for rx in range(cols):
            blk = up[ry * bh_:(ry + 1) * bh_, rx * bw_:(rx + 1) * bw_]
            v = blk.mean() if blk.size else 0.0
            line += "#" if v > 0.42 else ("+" if v > 0.20 else ("." if v > 0.08 else " "))
        print(line.rstrip())

if __name__ == "__main__":
    for n in ["财务", "合同", "公章"]:
        render(n)
