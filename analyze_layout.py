"""深入分析原图布局（v2：用 v8.measure_params 拿干净质心 + 主连通区掩膜）。"""
import os, sys, math
import numpy as np
import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract_seals_v7 as v7
import extract_seals_v8 as v8

SRC = "C:/Users/pc/Downloads/default.jpg"
CORR = {"公章": 9.21, "合同": -0.12, "财务": 16.38, "发票": 33.06, "私章": 49.92}


def get_seal(name):
    """返回正立 1000×1000 二值掩膜 + 质心 + 主半径 R。"""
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
    if tgt is None:
        return None
    cx0, cy0 = tgt["centroid"]
    bx, by, bw_, bh_ = tgt["bbox"]
    R0 = max(bw_, bh_) / 2
    M = cv2.getRotationMatrix2D((cx0, cy0), -CORR[name], 1.0)
    rot = cv2.warpAffine(rmask, M, (W, H))
    # 在旋转后图里重新找 blob 拿干净掩膜
    sub = rot[max(0, int(cy0 - R0 - 20)):min(H, int(cy0 + R0 + 20)),
              max(0, int(cx0 - R0 - 20)):min(W, int(cx0 + R0 + 20))]
    cmask = (sub > 0).astype(np.uint8) * 255
    cnts, _ = cv2.findContours(cmask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cnts:
        return None
    big = max(cnts, key=cv2.contourArea)
    m2 = np.zeros_like(cmask); cv2.drawContours(m2, [big], -1, 255, cv2.FILLED)
    p = v8.measure_params(m2)
    cx_local, cy_local, R = p["cx"], p["cy"], p["R"]
    # 把 sub 重定中心裁 2R*1.1
    half = int(R * 1.10)
    rx0 = max(0, int(cx_local - half)); ry0 = max(0, int(cy_local - half))
    rx1 = min(sub.shape[1], int(cx_local + half)); ry1 = min(sub.shape[0], int(cy_local + half))
    crop = sub[ry0:ry1, rx0:rx1]
    if crop.size == 0:
        return None
    up = cv2.resize(crop, (1000, 1000), interpolation=cv2.INTER_NEAREST)
    up = (up > 0).astype(np.uint8) * 255
    # 缩放后质心
    scale = 1000.0 / crop.shape[1]
    cx_up = (cx_local - rx0) * scale; cy_up = (cy_local - ry0) * scale
    R_up = R * scale
    return up, cx_up, cy_up, R_up


def radial_profile(mask, cx=None, cy=None):
    h, w = mask.shape
    if cx is None: cx = w / 2
    if cy is None: cy = h / 2
    yy, xx = np.ogrid[:h, :w]
    rr = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    R_max = int(min(h - cy, w - cx, cy, cx))
    profile = np.zeros(R_max)
    counts = np.zeros(R_max, dtype=np.int64)
    for r in range(R_max):
        band = (rr >= r) & (rr < r + 1)
        n = int(band.sum())
        if n == 0: continue
        profile[r] = float(mask[band].sum()) / 255.0 / n
        counts[r] = n
    return np.arange(R_max), profile, counts


def find_bands(profile, min_frac=0.20):
    high = profile > min_frac
    bands = []
    s = None
    for r, hv in enumerate(high):
        if hv and s is None: s = r
        elif not hv and s is not None:
            bands.append((s, r - 1, float(profile[s:r].max())))
            s = None
    if s is not None: bands.append((s, len(high) - 1, float(profile[s:].max())))
    return bands


def border_arc_strip(mask, r_in, r_out, cx, cy, n=720):
    """圆周展成 1 行 ASCII 看纹理。"""
    h, w = mask.shape
    thick = max(1, r_out - r_in)
    mid = (r_in + r_out) / 2.0
    line = []
    for j in range(n):
        ang = 2 * math.pi * j / n - math.pi / 2  # 从 12 点钟顺时针
        px = int(round(cx + mid * math.cos(ang)))
        py = int(round(cy + mid * math.sin(ang)))
        if 0 <= px < w and 0 <= py < h:
            v = mask[py, px] / 255.0
            line.append("#" if v > 0.5 else (":" if v > 0.15 else " "))
        else:
            line.append(" ")
    # 压到 120 列
    cols = 120
    step = max(1, n // cols)
    out = []
    for i in range(0, n, step):
        chunk = line[i:i + step]
        # 取最浓值
        if any(c == "#" for c in chunk): out.append("#")
        elif any(c == ":" for c in chunk): out.append(":")
        else: out.append(" ")
    return "".join(out)


for name in ["公章", "合同", "财务", "发票", "私章"]:
    g = get_seal(name)
    if g is None:
        print(f"{name}: 无法定位"); continue
    m, cx, cy, R_real = g
    print("=" * 90)
    print(f"  {name}  质心=({cx:.0f},{cy:.0f})  R_real={R_real:.0f}px (crop→1000 缩放 ×{1000 / (2 * R_real * 1.10):.2f})")
    print("=" * 90)
    rr, prof, _ = radial_profile(m, cx, cy)
    # 找到外侧厚带 → 边框
    bands = find_bands(prof, min_frac=0.15)
    print("径向高密度带：")
    for s, e, p in bands:
        print(f"  [{s:4d},{e:4d}]  宽={e - s + 1:3d}  峰={p:.2f}  → r/R=({s / R_real:.2f},{e / R_real:.2f})")
    # 边框纹理（最外高密度带）
    if bands:
        s, e, p = bands[-1]
        print(f"\n边框圆周纹理展开（r/R=[{s / R_real:.2f},{e / R_real:.2f}]，'#'实墨 ':'淡 ' '背景）：")
        print(border_arc_strip(m, s, e, cx, cy, n=720))
    print()