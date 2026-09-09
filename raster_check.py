# -*- coding: utf-8 -*-
"""v8 校验（不依赖 SVG 渲染器）：用 v8 的 几何+真字 数据，在 OpenCV 画布上重绘，
光栅化 PNG + ASCII 复核边框干净度 / 星位置 / 文字带 / 朝向。"""
import cv2, numpy as np, os, math, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract_seals_v8 as v8
import extract_seals_v7 as v7

SRC = v7.SRC
OUT = "seals_v8"
VIEW = 1000
ROUT = 410
BORDER_W = 26
C = VIEW // 2
NAMES = ["合同", "公章", "发票", "财务", "私章"]


def hex2bgr(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (4, 2, 0))  # BGR


def raster_one(b, W, H, name):
    x, y, w, h = b["bbox"]
    pad = int(0.12 * max(w, h))
    x0, y0 = max(0, x - pad), max(0, y - pad)
    x1, y1 = min(W, x + w + pad), min(H, y + h + pad)
    img_full = cv2.imread(SRC)
    paper, black = v7.estimate_paper_black(img_full)
    img_n = v7.levels_normalize(img_full, paper, black)
    cmask_full = v7.detect_red_mask(img_n)
    cmask = v7.dominant_cluster_mask(cmask_full[y0:y1, x0:x1])
    p = v8.measure_params(cmask)
    cx, cy, R = p["cx"], p["cy"], p["R"]

    yy, xx = np.mgrid[0:cmask.shape[0], 0:cmask.shape[1]]
    r = np.hypot(xx - cx, yy - cy)
    ring_mask = np.where((r > 0.34 * R) & (r < 0.88 * R), cmask, 0).astype(np.uint8)
    center_mask = np.where(r < 0.30 * R, cmask, 0).astype(np.uint8)

    cnts, _ = cv2.findContours((cmask > 0).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    main = max(cnts, key=cv2.contourArea)
    corr = v8.corrected_angle(name, cmask, R, main)
    if name in ("发票", "私章"):
        while corr > 90: corr -= 180
        while corr < -90: corr += 180
    S = ROUT / max(R, 1e-3)
    ink = v7.measure_ink(img_n[y0:y1, x0:x1], cmask)
    bgr = hex2bgr(ink)

    canvas = np.full((VIEW, VIEW, 3), 255, np.uint8)
    # 边框
    if name == "发票":
        ea = max(p["e_aspect"], 1.0)
        rx, ryv = ROUT, ROUT / ea
        cv2.ellipse(canvas, (C, C), (int(rx), int(ryv)), 0, 0, 360, bgr, BORDER_W)
    elif name == "私章":
        side = ROUT * 2 * 0.90
        cv2.rectangle(canvas, (int(C - side / 2), int(C - side / 2)),
                      (int(C + side / 2), int(C + side / 2)), bgr, BORDER_W)
    else:
        cv2.circle(canvas, (C, C), int(ROUT - BORDER_W / 2), bgr, BORDER_W)
    # 星
    if name in ("公章", "合同", "财务"):
        Rout_star = p["star_r"] * S
        Rin = Rout_star * 0.382
        pts = []
        for i in range(10):
            ang = math.pi / 2 + i * math.pi / 5
            rad = Rout_star if i % 2 == 0 else Rin
            pts.append((C + rad * math.cos(ang), C - rad * math.sin(ang)))
        pts = np.array(pts, np.int32).reshape(-1, 1, 2)
        cv2.fillPoly(canvas, [pts], bgr)
    # 真字（与 v8 同构仿射）
    th = math.radians(corr)
    M = np.array([[S * math.cos(th), -S * math.sin(th), C - S * (cx * math.cos(th) - cy * math.sin(th))],
                  [S * math.sin(th), S * math.cos(th), C - S * (cx * math.sin(th) + cy * math.cos(th))]], np.float32)
    wr = cv2.warpAffine(ring_mask, M, (VIEW, VIEW), flags=cv2.INTER_NEAREST)
    canvas[wr > 0] = bgr
    if center_mask.any() and name in ("发票", "私章"):
        wc = cv2.warpAffine(center_mask, M, (VIEW, VIEW), flags=cv2.INTER_NEAREST)
        canvas[wc > 0] = bgr
    return canvas, corr, ink


def ascii_render(canvas, cols=70, rows=34):
    g = cv2.cvtColor(canvas, cv2.COLOR_BGR2GRAY)
    h, w = g.shape
    bw, bh = max(1, w // cols), max(1, h // rows)
    out = []
    for ry in range(rows):
        line = ""
        for rx in range(cols):
            block = g[ry * bh:(ry + 1) * bh, rx * bw:(rx + 1) * bw]
            v = block.mean() if block.size else 255
            line += "#" if v < 150 else " "
        out.append(line.rstrip())
    return "\n".join(out)


def main():
    img = cv2.imread(SRC); H, W = img.shape[:2]
    paper, black = v7.estimate_paper_black(img)
    img_n = v7.levels_normalize(img, paper, black)
    mask = v7.detect_red_mask(img_n)
    blobs = v7.find_seal_blobs(mask)
    pngs = []
    for b in blobs:
        name = v8.classify(b, W, H)
        if name not in NAMES:
            continue
        cvs, corr, ink = raster_one(b, W, H, name)
        png = os.path.join(OUT, f"{name}_seal.png")
        cv2.imwrite(png, cvs)
        pngs.append((name, png))
        print("=" * 74)
        print(f"  {name}    校正角={corr:+.2f}°    印泥={ink}")
        print("=" * 74)
        print(ascii_render(cvs))
    if pngs:
        imgs = [cv2.imread(p, cv2.IMREAD_UNCHANGED) for _, p in pngs]
        th, tw = imgs[0].shape[:2]
        pad = 24
        mont = np.full((th, (tw + pad) * len(imgs) - pad, 3), 255, np.uint8)
        for i, im in enumerate(imgs):
            mont[:, i * (tw + pad):i * (tw + pad) + tw] = im[:, :, :3]
        mp = os.path.join(OUT, "montage_v8.png")
        cv2.imwrite(mp, mont)
        print("\n拼图:", mp, mont.shape[1], "x", mont.shape[0])

        # 环带文字可读性：把环带单独放大做高分辨率 ASCII（仅圆章）
        print("\n--- 环带文字高分辨率复核（圆章）---")
        for name, p in pngs:
            if name in ("发票", "私章"):
                continue
            im = cv2.imread(p)
            g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
            # 取中圈环带 0.45R~0.82R 反投影
            Hh, Ww = g.shape
            cyy, cxx = Hh // 2, Ww // 2
            yy, xx = np.mgrid[0:Hh, 0:Ww]
            rr = np.hypot(xx - cxx, yy - cyy)
            band = np.where((rr > 0.45 * (Ww / 2)) & (rr < 0.82 * (Ww / 2)), (g < 150).astype(np.uint8) * 255, 0).astype(np.uint8)
            # 仅上半个环带
            band[yy > cyy] = 0
            # 居中裁剪
            ys, xs = np.where(band > 0)
            if len(xs) == 0:
                continue
            x0b, x1b, y0b, y1b = xs.min(), xs.max(), ys.min(), ys.max()
            crop = band[y0b:y1b + 1, x0b:x1b + 1]
            # 放大 2x
            crop = cv2.resize(crop, (0, 0), fx=2, fy=2, interpolation=cv2.INTER_NEAREST)
            print(f"\n[{name}] 上环带文字（已放大）:")
            # ASCII 70 列
            hc, wc = crop.shape
            bw, bh = max(1, wc // 70), max(1, hc // 22)
            for ry in range(22):
                line = ""
                for rx in range(70):
                    block = crop[ry * bh:(ry + 1) * bh, rx * bw:(rx + 1) * bw]
                    line += "#" if (block.mean() if block.size else 0) > 120 else " "
                print(line.rstrip())


if __name__ == "__main__":
    main()
