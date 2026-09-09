# -*- coding: utf-8 -*-
"""字体识别 v9.2 —— 从原图识别印章实际字体并采纳。
步骤：
 1) 取原图「公章」文字带（旋转校正到正立）做 ASCII 目检，定性判定书体。
 2) 量化：把原字掩膜与候选系统字体渲染的同名弧排做 IoU 比对，排名选最贴近者。
 3) 输出原图笔画宽度指标（宋体有衬线/粗细对比；黑体均匀粗；楷体带顿笔）。
"""
import os, math, sys
import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract_seals_v7 as v7
import extract_seals_v9 as v9

SRC = "C:/Users/pc/Downloads/default.jpg"
COMPANY = v9.COMPANY
C = 500
A, B, SPAN = 330, 330, 282
FS = 82
CORR = 9.21  # 公章 v8 校正角

CAND = {
    "SimSun(宋体)": "C:/Windows/Fonts/simsun.ttc",
    "STSong(华文宋体)": "C:/Windows/Fonts/STSONG.TTF",
    "STZhongsong(华文中宋)": "C:/Windows/Fonts/STZHONGS.TTF",
    "SimHei(黑体)": "C:/Windows/Fonts/simhei.ttf",
    "STXihei(华文细黑)": "C:/Windows/Fonts/STXIHEI.TTF",
    "SimFang(仿宋)": "C:/Windows/Fonts/simfang.ttf",
    "STFangsong(华文仿宋)": "C:/Windows/Fonts/STFANGSO.TTF",
    "KaiTi(楷体)": "C:/Windows/Fonts/simkai.ttf",
    "STKaiti(华文楷体)": "C:/Windows/Fonts/STKAITI.TTF",
    "Fangzheng(方正)": "C:/Windows/Fonts/Fangzheng1.ttf",
    "FZYTK(方正姚体)": "C:/Windows/Fonts/FZYTK.TTF",
}


def get_patch_band():
    import extract_seals_v8 as v8
    img_full = cv2.imread(SRC)
    paper, black = v7.estimate_paper_black(img_full)
    img_n = v7.levels_normalize(img_full, paper, black)
    cmask_full = v7.detect_red_mask(img_n)
    blobs = v7.find_seal_blobs(cmask_full)
    W, H = cmask_full.shape[1], cmask_full.shape[0]
    tgt = None
    for b in blobs:
        if v8.classify(b, W, H) == "公章":
            tgt = b
            break
    x, y, w, h = tgt["bbox"]
    pad = int(0.12 * max(w, h))
    x0, y0 = max(0, x - pad), max(0, y - pad)
    x1, y1 = min(W, x + w + pad), min(H, y + h + pad)
    cmask = v7.dominant_cluster_mask(cmask_full[y0:y1, x0:x1])
    p = v8.measure_params(cmask)
    cx, cy, R = p["cx"], p["cy"], p["R"]
    cnts, _ = cv2.findContours((cmask > 0).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    main = max(cnts, key=cv2.contourArea)
    corr = v8.corrected_angle("公章", cmask, R, main)
    M = cv2.getRotationMatrix2D((cx, cy), corr, 1.0)
    rot = cv2.warpAffine(cmask, M, (cmask.shape[1], cmask.shape[0]))
    half = int(R)
    x0b, y0b = max(0, int(cx - half)), max(0, int(cy - half))
    x1b, y1b = min(rot.shape[1], int(cx + half)), min(rot.shape[0], int(cy + half))
    patch = rot[y0b:y1b, x0b:x1b]
    if patch.shape[0] < 2 or patch.shape[1] < 2:
        patch = rot
    patch_up = cv2.resize(patch, (1000, 1000), interpolation=cv2.INTER_NEAREST)
    yy, xx = np.ogrid[:1000, :1000]
    dist = np.sqrt((xx - C) ** 2 + (yy - C) ** 2)
    band = (patch_up > 0) & (dist > 170) & (dist < 440)
    return band


def render_cand(path):
    cand = Image.new("L", (1000, 1000), 0)
    d = ImageDraw.Draw(cand)
    fnt = ImageFont.truetype(path, FS)
    for ch, x, y, rot in v9.arc_chars(COMPANY, A, B, SPAN):
        tmp = Image.new("L", (FS * 2, FS * 2), 0)
        td = ImageDraw.Draw(tmp)
        td.text((FS * 0.3, FS * 0.3), ch, font=fnt, fill=255)
        bb = tmp.getbbox()
        if bb:
            tmp = tmp.crop(bb)
        tmp = tmp.rotate(-rot, expand=True, resample=Image.BICUBIC)
        cx0, cy0 = tmp.size[0] // 2, tmp.size[1] // 2
        cand.paste(tmp, (int(round(x)) - cx0, int(round(y)) - cy0))
    return np.asarray(cand) > 0


def ascii_big(mask, cols=90, rows=44):
    g = mask.astype(np.float32)
    bw, bh = max(1, g.shape[1] // cols), max(1, g.shape[0] // rows)
    out = []
    for ry in range(rows):
        line = ""
        for rx in range(cols):
            blk = g[ry * bh:(ry + 1) * bh, rx * bw:(rx + 1) * bw]
            line += "#" if (blk.mean() if blk.size else 0) > 0.06 else " "
        out.append(line.rstrip())
    return "\n".join(out)


def stroke_width(mask):
    ink = mask.astype(np.uint8) * 255
    if ink.sum() == 0:
        return 0.0
    dt = cv2.distanceTransform(ink, cv2.DIST_L2, 5)
    return float(2 * np.median(dt[dt > 0]))


def main():
    band = get_patch_band()
    print("=" * 78)
    print(" 原图「公章」文字带（旋转正立后）ASCII 目检 —— 定性判定书体")
    print("=" * 78)
    print(ascii_big(band))
    print("\n原图笔画宽度指标(近似) : %.1f px" % stroke_width(band))
    print("原图墨迹占带比         : %.3f" % (band.mean()))

    print("\n" + "=" * 78)
    print(" 候选字体 IoU 排名（越高越贴近原图）")
    print("=" * 78)
    rows = []
    for name, path in CAND.items():
        try:
            cm = render_cand(path)
            yy, xx = np.ogrid[:1000, :1000]
            dist = np.sqrt((xx - C) ** 2 + (yy - C) ** 2)
            cb = cm & (dist > 170) & (dist < 440)
            inter = (band & cb).sum()
            union = (band | cb).sum()
            iou = inter / union if union else 0
            rows.append((iou, name, stroke_width(cm)))
        except Exception as e:
            rows.append((0.0, name + " [ERR %s]" % type(e).__name__, 0.0))
    rows.sort(reverse=True)
    for iou, name, sw in rows:
        print("  %.4f  %-26s  笔画≈%.1fpx" % (iou, name, sw))


if __name__ == "__main__":
    main()
