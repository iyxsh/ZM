# -*- coding: utf-8 -*-
"""印章重绘 v8 —— 按标准版式「提取真字 + 矢量重建」。
方法：
1. 从原图掩膜提取「文字带」与「中心文字」的二值形状，矢量化(trace)为 path。
2. 边框/星按国标版式用干净几何图元重绘（圆/椭圆/方 + 五角星）。
3. 文字 path 经 仿射(缩放+校正旋转+居中) 贴合到干净边框内，保留原字、清晰矢量。
4. 校正方向：取 v7 的朝向校正角（星尖/椭圆/方边），使文字正立、星尖朝上。
全离线：opencv-python-headless / numpy / Pillow。
"""
import cv2, numpy as np, os, math, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract_seals_v7 as v7

SRC = v7.SRC
OUT = "seals_v8"
os.makedirs(OUT, exist_ok=True)
VIEW = 1000
ROUT = 410            # 画布中外边框半径（留 90px 边距）
BORDER_W = 26         # 边框粗细(px)
STD_RED = "#C8102E"   # 标准印泥红（兜底）

# ----------------------------------------------------------------------------
def _chaikin(cnt, iters=2):
    """Chaikin 角点切割平滑：把折线轮廓圆润化、去锯齿（保持闭合多边形的字形身份）。"""
    pts = [tuple(p) for p in cnt.reshape(-1, 2)]
    for _ in range(iters):
        if len(pts) < 3:
            break
        new = []
        n = len(pts)
        for i in range(n):
            p0, p1 = pts[i], pts[(i + 1) % n]
            new.append((0.75 * p0[0] + 0.25 * p1[0], 0.75 * p0[1] + 0.25 * p1[1]))
            new.append((0.25 * p0[0] + 0.75 * p1[0], 0.25 * p0[1] + 0.75 * p1[1]))
        pts = new
    return np.array(pts, np.float32).reshape(-1, 1, 2)


def trace_path(region, eps=0.0016, smooth_iters=2):
    """二值区域 -> 单 path(d)，RETR_CCOMP + evenodd 处理字内镂空。坐标即 region 像素坐标。
    smooth_iters>0 时对每条轮廓做 Chaikin 平滑（去锯齿，保真）。"""
    region = region.astype(np.uint8)
    # 轻量形态学开运算：剔除亚像素噪点，避免平滑后残毛刺
    k = np.ones((3, 3), np.uint8)
    region = cv2.morphologyEx(region, cv2.MORPH_OPEN, k, iterations=1)
    cnts, hier = cv2.findContours(region, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts or hier is None:
        return ""
    d = ""
    h0 = hier[0]
    for i, h in enumerate(h0):
        if h[3] != -1:
            continue
        d += _cnt_to_d(_chaikin(cnts[i], smooth_iters), eps)
        child = h[2]
        while child != -1:
            d += _cnt_to_d(_chaikin(cnts[child], smooth_iters), eps)
            child = h0[child][0]
    return d


def _cnt_to_d(cnt, eps):
    cnt = cnt.reshape(-1, 2).astype(np.float32)
    if len(cnt) < 3:
        return ""
    peri = cv2.arcLength(cnt.reshape(-1, 1, 2), True)
    cnt = cv2.approxPolyDP(cnt.reshape(-1, 1, 2), max(1.0, eps * peri), True).reshape(-1, 2)
    if len(cnt) < 3:
        return ""
    s = ""
    for i, (x, y) in enumerate(cnt):
        s += ("M" if i == 0 else "L") + f"{x:.1f} {y:.1f} "
    return s + "Z "

# ----------------------------------------------------------------------------
def measure_params(cmask):
    ys, xs = np.where(cmask > 0)
    cx, cy = xs.mean(), ys.mean()
    R = float(max(np.abs(xs - cx).max(), np.abs(ys - cy).max()))
    # 椭圆/方形判定
    cnts, _ = cv2.findContours((cmask > 0).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    main = max(cnts, key=cv2.contourArea)
    bx, by, bw, bh = cv2.boundingRect(main)
    e_aspect = 1.0
    if len(main) >= 5:
        (_, _), (MA, ma), _ = cv2.fitEllipse(main)
        e_aspect = max(MA, ma) / max(min(MA, ma), 1)
    is_ellipse = e_aspect > 1.22
    is_square = (abs(bw - bh) / max(bw, bh) < 0.12) and not is_ellipse
    # 星半径（中心紧凑域）
    yy, xx = np.mgrid[0:cmask.shape[0], 0:cmask.shape[1]]
    r = np.hypot(xx - cx, yy - cy)
    star_r = float(r[(cmask > 0) & (r < 0.34 * R)].max()) if ((cmask > 0) & (r < 0.34 * R)).any() else 0.16 * R
    return dict(cx=cx, cy=cy, R=R, e_aspect=e_aspect, is_ellipse=is_ellipse,
                is_square=is_square, star_r=star_r, bw=bw, bh=bh)

def star_polygon(cx, cy, Rout, raise_y=0.0, n=5):
    """标准五角星 path（顶点朝上）。"""
    Rin = Rout * 0.382
    pts = []
    for i in range(2 * n):
        ang = math.pi / 2 + i * math.pi / n   # 从正上方开始
        rad = Rout if i % 2 == 0 else Rin
        pts.append((cx + rad * math.cos(ang), cy - raise_y - rad * math.sin(ang)))
    d = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + " Z"
    return d

# ----------------------------------------------------------------------------
def classify(b, W, H):
    px, py = b["centroid"]
    nx, ny = px / W, py / H
    if ny < 0.35 and nx > 0.6:
        return "发票"
    elif nx > 0.75 and 0.35 <= ny < 0.62:
        return "私章"
    elif abs(nx - 0.5) < 0.12 and abs(ny - 0.5) < 0.12:
        return "合同"
    elif nx > 0.6 and ny > 0.6:
        return "公章"
    elif nx < 0.55 and ny > 0.6:
        return "财务"
    return "圆形"

def corrected_angle(name, cmask, R, main):
    if name == "发票":
        return float(v7.ellipse_rotation(main))
    elif name == "私章":
        return float(v7.rectangle_rotation(main))
    else:
        ang, _ = v7.star_seal_rotation(cmask, R)
        return float(ang)

# ----------------------------------------------------------------------------
def build_seal(b, W, H, name):
    x, y, w, h = b["bbox"]
    pad = int(0.12 * max(w, h))
    x0, y0 = max(0, x - pad), max(0, y - pad)
    x1, y1 = min(W, x + w + pad), min(H, y + h + pad)
    img_full = cv2.imread(SRC)
    paper, black = v7.estimate_paper_black(img_full)
    img_n = v7.levels_normalize(img_full, paper, black)
    cmask_full = v7.detect_red_mask(img_n)
    cmask = v7.dominant_cluster_mask(cmask_full[y0:y1, x0:x1])
    p = measure_params(cmask)
    cx, cy, R = p["cx"], p["cy"], p["R"]

    # 文字带（排除星与外层粗边框）
    yy, xx = np.mgrid[0:cmask.shape[0], 0:cmask.shape[1]]
    r = np.hypot(xx - cx, yy - cy)
    ring_mask = np.where((r > 0.34 * R) & (r < 0.88 * R), cmask, 0).astype(np.uint8)
    center_mask = np.where(r < 0.30 * R, cmask, 0).astype(np.uint8)
    ring_d = trace_path(ring_mask)
    center_d = trace_path(center_mask)

    # 校正角
    cnts, _ = cv2.findContours((cmask > 0).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    main = max(cnts, key=cv2.contourArea)
    corr = corrected_angle(name, cmask, R, main)
    if name in ("发票", "私章"):
        while corr > 90: corr -= 180
        while corr < -90: corr += 180

    # 缩放：原图外缘 R -> 画布 ROUT
    S = ROUT / max(R, 1e-3)
    ink = v7.measure_ink(img_n[y0:y1, x0:x1], cmask)

    C = VIEW / 2
    transform = f"translate({C},{C}) rotate({corr:.2f}) scale({S:.4f}) translate({-cx:.1f},{-cy:.1f})"

    elems = []
    # 外边框
    if name == "发票":
        # 长轴水平（校正后）：rx=ROUT，短轴=ROUT/椭圆比
        ea = max(p["e_aspect"], 1.0)
        rx, ryv = ROUT, ROUT / ea
        elems.append(f'<ellipse cx="{C}" cy="{C}" rx="{rx:.1f}" ry="{ryv:.1f}" '
                     f'fill="none" stroke="{ink}" stroke-width="{BORDER_W}"/>')
        scale_note = f"椭圆 rx={rx:.0f} ry={ryv:.0f}"
    elif name == "私章":
        side = ROUT * 2 * 0.90
        elems.append(f'<rect x="{C-side/2:.1f}" y="{C-side/2:.1f}" width="{side:.1f}" height="{side:.1f}" '
                     f'fill="none" stroke="{ink}" stroke-width="{BORDER_W}"/>')
        scale_note = f"方形 {side:.0f}x{side:.0f}"
    else:
        elems.append(f'<circle cx="{C}" cy="{C}" r="{ROUT-BORDER_W/2:.1f}" '
                     f'fill="none" stroke="{ink}" stroke-width="{BORDER_W}"/>')
        scale_note = "圆形"

    # 中心星（圆章带星）
    if name in ("公章", "合同", "财务"):
        Rout_star = p["star_r"] * S
        raise_y = 0.012 * ROUT
        elems.append(f'<path d="{star_polygon(C, C, Rout_star, raise_y)}" fill="{ink}" stroke="none"/>')
        scale_note += f" 星R={Rout_star:.0f}"

    # 文字（原字矢量化，贴合边框）
    if ring_d:
        elems.append(f'<g transform="{transform}"><path d="{ring_d}" fill="{ink}" '
                     f'fill-rule="evenodd" stroke="none"/></g>')
    if center_d and name in ("发票", "私章"):
        elems.append(f'<g transform="{transform}"><path d="{center_d}" fill="{ink}" '
                     f'fill-rule="evenodd" stroke="none"/></g>')

    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {VIEW} {VIEW}" '
           f'width="{VIEW}" height="{VIEW}">\n'
           f'  <rect width="{VIEW}" height="{VIEW}" fill="white"/>\n'
           + "\n".join(f"  {e}" for e in elems) + "\n</svg>\n")
    return svg, corr, ink, scale_note, name

# ----------------------------------------------------------------------------
def main():
    img = cv2.imread(SRC); H, W = img.shape[:2]
    paper, black = v7.estimate_paper_black(img)
    img_n = v7.levels_normalize(img, paper, black)
    mask = v7.detect_red_mask(img_n)
    blobs = v7.find_seal_blobs(mask)
    results = []
    for b in blobs:
        name = classify(b, W, H)
        svg, corr, ink, note, nm = build_seal(b, W, H, name)
        path = os.path.join(OUT, f"{name}_seal.svg")
        with open(path, "w", encoding="utf-8") as f:
            f.write(svg)
        results.append((name, corr, ink, note, svg))
        print(f"[{name}] 校正角={corr:+.2f}° 印泥={ink} {note} -> {path}")

    # 预览
    html = ['<!doctype html><html lang="zh"><head><meta charset="utf-8">',
            '<title>印章重绘预览 v8</title><style>',
            'body{font-family:system-ui,"Microsoft YaHei",sans-serif;background:#f5f5f5;margin:0;padding:20px}',
            'h1{font-size:18px}.grid{display:flex;flex-wrap:wrap;gap:20px}',
            '.card{background:#fff;border:1px solid #ddd;border-radius:8px;padding:12px;width:320px;text-align:center}',
            '.card h3{margin:0 0 8px;font-size:15px}.stage{background:#fff;border:1px solid #eee;height:300px;display:flex;align-items:center;justify-content:center}',
            '.stage img{max-width:100%;max-height:100%}.hint{font-size:12px;color:#888}</style></head><body>',
            '<h1>印章矢量重绘预览 v8（提取真字 + 标准版式重建）</h1>',
            '<p class="hint">文字为原图真字矢量化，边框/星为干净几何重建。拖动滑块微调朝向（含 72°/180°/90° 对称性歧义）。</p>',
            '<div class="grid">']
    for name, corr, ink, note, _ in results:
        fid = name
        html.append(
            f'<div class="card"><h3>{name}</h3>'
            f'<div class="stage"><img id="img_{fid}" src="{name}_seal.svg" style="transform:rotate(0deg)"></div>'
            f'<input type="range" min="-180" max="180" value="0" '
            f'oninput="document.getElementById(\'img_{fid}\').style.transform=\'rotate(\'+this.value+\'deg)\'">'
            f'<div class="hint">校正角={corr:+.1f}° · {note}</div></div>')
    html.append('</div></body></html>')
    with open(os.path.join(OUT, "preview.html"), "w", encoding="utf-8") as f:
        f.write("\n".join(html))
    print(f"\n预览: {os.path.join(OUT, 'preview.html')}")

if __name__ == "__main__":
    main()
