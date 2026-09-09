# -*- coding: utf-8 -*-
"""最终校验：渲染各章旋转后掩膜 ASCII，确认星尖朝上 / 无游离杂讯 / 无黑线。"""
import cv2, numpy as np, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract_seals_v7 as v7

def ascii_render(mask, cols=58, rows=29):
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
    img = cv2.imread(v7.SRC); H, W = img.shape[:2]
    paper, black = v7.estimate_paper_black(img)
    img_n = v7.levels_normalize(img, paper, black)
    mask = v7.detect_red_mask(img_n)
    blobs = v7.find_seal_blobs(mask)
    for b in blobs:
        x, y, w, h = b["bbox"]
        pad = int(v7.PAD_RATIO * max(w, h))
        x0, y0 = max(0, x - pad), max(0, y - pad)
        x1, y1 = min(W, x + w + pad), min(H, y + h + pad)
        cmask = mask[y0:y1, x0:x1]
        nb0, _, st0, _ = cv2.connectedComponentsWithStats((cmask > 0).astype(np.uint8), 8)
        cmask = v7.dominant_cluster_mask(cmask)
        nb1, _, st1, _ = cv2.connectedComponentsWithStats((cmask > 0).astype(np.uint8), 8)
        cnts, _ = cv2.findContours((cmask > 0).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        main = max(cnts, key=cv2.contourArea)
        ch, cw = cmask.shape
        if len(main) >= 5:
            (_, _), (MA, ma), _ = cv2.fitEllipse(main); e_aspect = max(MA, ma) / max(min(MA, ma), 1)
        else:
            e_aspect = 1.0
        if e_aspect > 1.22:
            rot = v7.ellipse_rotation(main); how = "椭圆"
        elif w < 0.9 * max(w, h) and abs(w - h) > 0.25 * max(w, h):
            rot = v7.rectangle_rotation(main); how = "矩形"
        else:
            R = max(ch, cw) / 2; rot, _ = v7.star_seal_rotation(cmask, R); how = "星"
        if how in ("椭圆", "矩形"):
            while rot > 90: rot -= 180
            while rot < -90: rot += 180
        M = cv2.getRotationMatrix2D((cw / 2, ch / 2), rot, 1.0)
        rot_mask = cv2.warpAffine((cmask > 0).astype(np.uint8) * 255, M, (cw, ch),
                                 flags=cv2.INTER_NEAREST, borderValue=0)
        # 校验：旋转后 FFT5 谐波应让某星尖接近顶部(270°)，残差即验证
        print(f"=== {how} 旋转={rot:+.2f}°  清洗前组件={nb0-1} 清洗后={nb1-1} ===")
        if nb1 - 1 > 1:
            areas = sorted(st1[1:, 4].tolist(), reverse=True)[:4]
            print(f"    [注意] 仍存在多组件, 面积: {areas}")
        print(ascii_render(rot_mask))
        print()

if __name__ == "__main__":
    main()
