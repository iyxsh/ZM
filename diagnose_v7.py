# -*- coding: utf-8 -*-
"""v7 诊断：检查每个 crop 内的连通域结构 + 旋转后形态（ASCII 渲染目检）。"""
import cv2
import numpy as np
import math
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract_seals_v7 as v7

SRC = v7.SRC
OUT = v7.OUT
PAD_RATIO = v7.PAD_RATIO

def ascii_render(mask, cols=64, rows=32):
    """把二值掩膜渲染成字符网格（. 背景 / # 墨迹）。"""
    h, w = mask.shape
    out = []
    for ry in range(rows):
        line = ""
        for rx in range(cols):
            x0 = int(rx * w / cols); x1 = max(x0 + 1, int((rx + 1) * w / cols))
            y0 = int(ry * h / rows); y1 = max(y0 + 1, int((ry + 1) * h / rows))
            blk = mask[y0:y1, x0:x1] > 0
            if blk.size == 0:
                line += " "
            elif blk.mean() > 0.35:
                line += "#"
            elif blk.mean() > 0.08:
                line += "."
            else:
                line += " "
        out.append(line)
    return "\n".join(out)

def main():
    img = cv2.imread(SRC)
    H, W = img.shape[:2]
    paper, black = v7.estimate_paper_black(img)
    img_n = v7.levels_normalize(img, paper, black)
    mask = v7.detect_red_mask(img_n)
    blobs = v7.find_seal_blobs(mask)
    print(f"源图 {W}x{H}，候选印章 {len(blobs)} 个\n")

    classified = []
    for b in blobs:
        x, y, w, h = b["bbox"]
        pad = int(PAD_RATIO * max(w, h))
        x0, y0 = max(0, x - pad), max(0, y - pad)
        x1, y1 = min(W, x + w + pad), min(H, y + h + pad)
        cmask = mask[y0:y1, x0:x1]
        # 统计 crop 内独立连通域（>500px）
        nb, _, st, ce = cv2.connectedComponentsWithStats((cmask > 0).astype(np.uint8), 8)
        comps = []
        for i in range(1, nb):
            if st[i, 4] < 500:
                continue
            comps.append((int(st[i, 4]), float(ce[i][0]), float(ce[i][1])))
        comps.sort(reverse=True)
        cnts, _ = cv2.findContours((cmask > 0).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        main = max(cnts, key=cv2.contourArea)
        area = cv2.contourArea(main); peri = cv2.arcLength(main, True)
        circ = 4 * math.pi * area / (peri * peri) if peri > 0 else 0
        bx, by, bw, bh = cv2.boundingRect(main)
        aspect = max(bw, bh) / max(min(bw, bh), 1)
        e_aspect = 1.0
        if len(main) >= 5:
            (_, _), (MA, ma), _ = cv2.fitEllipse(main)
            e_aspect = max(MA, ma) / max(min(MA, ma), 1)
        classified.append({"blob": b, "cmask": cmask, "main": main,
                            "circ": circ, "aspect": aspect, "e_aspect": e_aspect,
                            "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                            "comps": comps})

    for c in classified:
        px, py = c["blob"]["centroid"]
        nx, ny = px / W, py / H
        if ny < 0.35 and nx > 0.6:
            c["name"] = "发票"
        elif nx > 0.75 and 0.35 <= ny < 0.62:
            c["name"] = "私章"
        elif abs(nx - 0.5) < 0.12 and abs(ny - 0.5) < 0.12:
            c["name"] = "合同"
        elif nx > 0.6 and ny > 0.6:
            c["name"] = "公章"
        elif nx < 0.55 and ny > 0.6:
            c["name"] = "财务"
        else:
            c["name"] = "圆形"
        if c["e_aspect"] > 1.22 or c["aspect"] > 1.22:
            c["name"] = "发票"

    for c in classified:
        name = c["name"]
        cmask = c["cmask"]
        ch, cw = cmask.shape
        if name in ("发票",) or c["e_aspect"] > 1.22:
            rot = v7.ellipse_rotation(c["main"]); how = "椭圆"
        elif name == "私章":
            rot = v7.rectangle_rotation(c["main"]); how = "矩形"
        else:
            R = max(ch, cw) / 2
            rot, how2 = v7.star_seal_rotation(cmask, R); how = f"星尖({how2})"
        if name in ("发票", "私章"):
            while rot > 90: rot -= 180
            while rot < -90: rot += 180
        M = cv2.getRotationMatrix2D((cw / 2, ch / 2), rot, 1.0)
        rot_mask = cv2.warpAffine((cmask > 0).astype(np.uint8) * 255, M, (cw, ch),
                                  flags=cv2.INTER_NEAREST, borderValue=0)
        ys, xs = np.where(rot_mask > 0)
        cy_, cx_ = ys.mean(), xs.mean()
        comps = c["comps"]
        print(f"=== {name} ===  旋转={rot:+.2f}° [{how}]")
        print(f"  质心=({px:.0f},{py:.0f}) crop={cw}x{ch} 独立连通域>500px: {len(comps)} 个")
        for k, (a, cxi, cyi) in enumerate(comps[:4]):
            rxc, ryc = cxi - cw / 2, cyi - ch / 2
            print(f"    #{k}: 面积={a}, 相对crop中心=({rxc:+.0f},{ryc:+.0f})")
        print("  旋转后形态（ASCII，#=红墨 . = 稀疏空腔 空格=白底）:")
        print(ascii_render(rot_mask))
        print()

if __name__ == "__main__":
    main()
