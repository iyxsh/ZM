# -*- coding: utf-8 -*-
"""印章文字 OCR：顶部弧带按角度分字 -> 各自转正 -> OCR；同时输出 ASCII 供人工核对。
角度约定：β 从正上方顺时针，β=0 顶, 90 右, 180 底, 270 左。
"""
import cv2, numpy as np, os, sys, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract_seals_v7 as v7
from rapidocr_onnxruntime import RapidOCR

SRC = v7.SRC
PAD_RATIO = 0.12
os.makedirs("ocr_debug", exist_ok=True)

def geom(mask):
    nb, lab, st, ce = cv2.connectedComponentsWithStats((mask > 0).astype(np.uint8), 8)
    anchor = 1 + int(np.argmax(st[1:, 4]))
    cy, cx = ce[anchor]
    ys, xs = np.where(mask > 0)
    R = float(max(np.abs(xs - cx).max(), np.abs(ys - cy).max()))
    return float(cx), float(cy), R

def top_char_centers(mask, cx, cy, r_in, r_out, b_lo=-75, b_hi=75):
    ys, xs = np.where(mask > 0)
    dx, dy = xs - cx, ys - cy
    r = np.hypot(dx, dy)
    beta = np.degrees(np.arctan2(dx, -dy))
    sel = (r > r_in) & (r < r_out) & (beta > b_lo) & (beta < b_hi)
    if sel.sum() < 80:
        return []
    nbins = 150
    bins = np.zeros(nbins)
    idx = ((beta[sel] - b_lo) / (b_hi - b_lo) * (nbins - 1)).astype(int).clip(0, nbins - 1)
    np.add.at(bins, idx, 1)
    k = np.ones(3) / 3
    sb = np.convolve(bins, k, mode="same")
    thr = 0.22 * sb.max()
    # 连续段（字符）：段间需 >=3 bin 低于阈值才切分
    segs = []; cur = []; below = 0
    for i, v in enumerate(sb):
        if v > thr:
            cur.append(i); below = 0
        else:
            below += 1
            if below >= 3 and cur:
                segs.append((cur[0], cur[-1])); cur = []
    if cur:
        segs.append((cur[0], cur[-1]))
    centers = [((a + b) / 2.0) / (nbins - 1) * (b_hi - b_lo) + b_lo for a, b in segs]
    return centers

def ocr_img(engine, img):
    res, _ = engine(img)
    out = []
    for box, txt, sc in (res or []):
        try: s = float(sc)
        except Exception: s = 0.0
        out.append((txt, s))
    return out

def ascii_small(im, cols=24, rows=24):
    h, w = im.shape[:2]
    out = []
    for ry in range(rows):
        line = ""
        for rx in range(cols):
            x0 = int(rx * w / cols); x1 = max(x0 + 1, int((rx + 1) * w / cols))
            y0 = int(ry * h / rows); y1 = max(y0 + 1, int((ry + 1) * h / rows))
            b = im[y0:y1, x0:x1] < 128
            line += "#" if b.mean() > 0.3 else ("." if b.mean() > 0.08 else " ")
        out.append(line)
    return "\n".join(out)

def extract_char(ink_bgr, cx, cy, R, bc):
    """旋转 -bc 把该字转正到顶部，裁剪顶部窗口，取最大墨迹块作为单字。"""
    M = cv2.getRotationMatrix2D((cx, cy), -bc, 1.0)
    rot = cv2.warpAffine(ink_bgr, M, (ink_bgr.shape[1], ink_bgr.shape[0]),
                         flags=cv2.INTER_CUBIC, borderValue=(255, 255, 255))
    # 顶部窗口：避开外圈厚边（外圈约在 0.9R 处）
    yA = int(cy - 0.82 * R); yB = int(cy - 0.40 * R)
    xA = int(cx - 0.34 * R); xB = int(cx + 0.34 * R)
    yA, yB = max(0, yA), min(rot.shape[0], yB)
    xA, xB = max(0, xA), min(rot.shape[1], xB)
    win = rot[yA:yB, xA:xB]
    g = cv2.cvtColor(win, cv2.COLOR_BGR2GRAY)
    _, bw = cv2.threshold(g, 128, 255, cv2.THRESH_BINARY_INV)
    cnts, _ = cv2.findContours(bw, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return None
    c = max(cnts, key=cv2.contourArea)
    if cv2.contourArea(c) < 30:
        return None
    x, y, w, h = cv2.boundingRect(c)
    pad = int(0.05 * R)
    y += yA; x += xA
    y0, y1 = max(0, y - pad), min(ink_bgr.shape[0], y + h + pad)
    x0, x1 = max(0, x - pad), min(ink_bgr.shape[1], x + w + pad)
    patch = ink_bgr[y0:y1, x0:x1]
    if patch.size == 0:
        return None
    return cv2.resize(patch, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)

def main():
    engine = RapidOCR()
    img = cv2.imread(SRC); H, W = img.shape[:2]
    paper, black = v7.estimate_paper_black(img)
    img_n = v7.levels_normalize(img, paper, black)
    mask = v7.detect_red_mask(img_n)
    blobs = v7.find_seal_blobs(mask)
    print(f"检测到 {len(blobs)} 个印章\n")
    for k, b in enumerate(blobs):
        x, y, w, h = b["bbox"]
        pad = int(PAD_RATIO * max(w, h))
        x0, y0 = max(0, x - pad), max(0, y - pad)
        x1, y1 = min(W, x + w + pad), min(H, y + h + pad)
        cmask = v7.dominant_cluster_mask(mask[y0:y1, x0:x1])
        cx, cy, R = geom(cmask)
        r_in, r_out = 0.45 * R, 0.82 * R
        centers = top_char_centers(cmask, cx, cy, r_in, r_out)
        ink = np.where(cmask > 0, 0, 255).astype(np.uint8)
        ink_bgr = cv2.cvtColor(ink, cv2.COLOR_GRAY2BGR)
        collected = []
        print(f"=== 印章#{k} 质心=({b['centroid'][0]:.0f},{b['centroid'][1]:.0f}) R={R:.0f} 顶部候选字={len(centers)} ===")
        for ci, bc in enumerate(centers):
            patch = extract_char(ink_bgr, cx, cy, R, bc)
            if patch is None:
                print(f"  -- 字@{bc:+.0f}° 无墨迹 --"); continue
            res = ocr_img(engine, patch)
            for t, s in res:
                collected.append((t, round(s, 2)))
            print(f"  -- 字@{bc:+.0f}° OCR={[t for t,_ in res]} --")
            print(ascii_small(patch, 22, 22))
        if collected:
            print("  识别汇总:", [t for t, _ in collected])
        else:
            print("  (顶部无识别)")
        print()

if __name__ == "__main__":
    main()
