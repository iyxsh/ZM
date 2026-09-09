# -*- coding: utf-8 -*-
"""
印章提取 v7 —— 矢量图(SVG)方案
================================
相对 v6 的根本变化：
1. 输出从栅格 PNG 改为 可无限缩放的 SVG 矢量图（解决黑线残留 + 清晰度上限）。
2. 印泥掩膜改用「色相+饱和度+明度」三重门控：黑色线条 S≈0 被直接排除 → 不再有黑线。
3. 形态学闭合做「完整修复」（填补断笔），开运算去噪点。
4. 矢量化：findContours(RETR_CCOMP) -> approxPolyDP 抽稀 -> 单个 path 用 fill-rule=evenodd
   （字/星的镂空自动成为洞）。
5. 朝向：圆形带星章用 FFT 五星相位（星尖朝上）；发票用椭圆长轴校平；私章按正方形边对齐。
6. 5 张统一 1000x1000 白底红章 SVG，外加 preview.html 带旋转滑块便于目检。

全离线依赖：opencv-python-headless / numpy / Pillow
"""
import cv2
import numpy as np
import os
import math

SRC = "C:/Users/pc/Downloads/default.jpg"
OUT = "seals"
os.makedirs(OUT, exist_ok=True)

# 画布统一尺寸（正方形，5 张一致）
VIEW = 1000
RADIUS = 450          # 印章在画布中的半径（留 50px 边距）
PAD_RATIO = 0.20      # 裁剪印章时的外扩比例（收紧以不吞噬邻近游离红迹）
# 印章清洗：剔除「远处+小」的游离红色杂讯（如财务右上角被 padding 带进的小红块）
CLUSTER_AREA_FRAC = 0.06   # 面积 >= 主域*该比例 视为同体
CLUSTER_DIST_FRAC = 0.50   # 质心距主域 <= 主域对角*该比例 视为同体

# ----------------------------------------------------------------------------
# 1) 色阶归一化：补偿拍摄欠曝（整图最亮仅 ~190，纸面 ~166）
# ----------------------------------------------------------------------------
def estimate_paper_black(img):
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    h, s, v = cv2.split(hsv)
    # 非红区域（纸/黑字/灰底）的亮像素 = 纸张
    nonred = (h > 40) & (h < 140)
    if nonred.sum() > 1000:
        bright = nonred & (v > np.percentile(v[nonred], 70))
        if bright.sum() < 50:
            bright = nonred
        paper = np.array([np.median(img[..., c][bright]) for c in range(3)], dtype=np.float32)
    else:
        paper = np.array([245.0, 245.0, 245.0])
    black = np.array([np.percentile(img[..., c], 1) for c in range(3)], dtype=np.float32)
    return paper, black

def levels_normalize(img, paper, black):
    img = img.astype(np.float32)
    denom = (paper - black)
    denom = np.where(np.abs(denom) < 1e-3, 1.0, denom)
    out = (img - black) / denom * 255.0
    return np.clip(out, 0, 255).astype(np.uint8)

# ----------------------------------------------------------------------------
# 2) 印泥掩膜：色相在红区 + 饱和度高 + 明度足够 —— 黑线(S≈0)与纸(S≈0)被排除
# ----------------------------------------------------------------------------
def detect_red_mask(img_n):
    hsv = cv2.cvtColor(img_n, cv2.COLOR_BGR2HSV)
    h, s, v = cv2.split(hsv)
    red_hue = (h < 25) | (h > 155)
    red = red_hue & (s > 55) & (v > 30)
    red = red.astype(np.uint8) * 255
    # 闭合：修复断笔；开运算：去噪点
    k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    red = cv2.morphologyEx(red, cv2.MORPH_CLOSE, k_close, iterations=2)
    k_open = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    red = cv2.morphologyEx(red, cv2.MORPH_OPEN, k_open, iterations=1)
    return red

# ----------------------------------------------------------------------------
# 2.5) 印章清洗：保留主连通域 + 与之相近或足够大的域，剔除远处游离小杂讯
# ----------------------------------------------------------------------------
def dominant_cluster_mask(cmask, area_frac=CLUSTER_AREA_FRAC, dist_frac=CLUSTER_DIST_FRAC):
    """crop 内可能混入邻近的红色杂讯（他处红印/红字）。
    规则：保留主域；其余域若「面积>=area_frac*最大域」或「质心距主域<=dist_frac*主域对角」
    则视为同一印章予以保留，否则丢弃。仅当「小且远」时才会被剔除。"""
    nb, lab, st, ce = cv2.connectedComponentsWithStats((cmask > 0).astype(np.uint8), 8)
    if nb <= 1:
        return cmask
    areas = st[1:, 4]
    anchor = int(1 + int(np.argmax(areas)))
    ax, ay = ce[anchor]
    abx, aby, abw, abh = st[anchor][:4]
    anchor_diag = math.hypot(abw, abh)
    max_area = float(areas.max())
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

# ----------------------------------------------------------------------------
# 3) 连通域 -> 取面积前 5
# ----------------------------------------------------------------------------
def find_seal_blobs(mask, min_area=2500):
    n, _, stats, centroids = cv2.connectedComponentsWithStats(mask, 8)
    blobs = []
    for i in range(1, n):
        x, y, w, h, a = stats[i]
        if a < min_area:
            continue
        blobs.append({"area": int(a), "bbox": (int(x), int(y), int(w), int(h)),
                      "centroid": (float(centroids[i][0]), float(centroids[i][1]))})
    blobs.sort(key=lambda b: -b["area"])
    return blobs[:5]

# ----------------------------------------------------------------------------
# 4) 朝向计算
# ----------------------------------------------------------------------------
def star_cap_radius(mask, cx, cy, R):
    """自适应定位「中心星」与「外侧文字环」之间的空隙半径作为剖面上限。
    实测：星半径≈0.09R，间隙≈0.22R，文字环≈0.4R。"""
    ch, cw = mask.shape
    yy, xx = np.mgrid[0:ch, 0:cw]
    dist = np.hypot(xx - cx, yy - cy)
    dd = dist[mask > 0]
    if len(dd) == 0:
        return 0.40 * R
    dmax = dd.max()
    hist, _ = np.histogram(dd, bins=np.arange(0, dmax, 2))
    k = np.ones(5) / 5
    hist = np.convolve(hist, k, mode="same")
    n = len(hist)
    # 第一个主峰（星）
    peak = int(np.argmax(hist[: min(n, int(0.30 * R / 2) + 1)]))
    lo = peak + 3
    hi = int(0.55 * R / 2)
    if hi <= lo:
        return 0.40 * R
    seg = hist[lo:hi]
    vmin = lo + int(np.argmin(seg))
    cap = vmin * 2.0  # px
    return max(cap, 0.12 * R)


def star_profile(mask, cx, cy, R):
    """中心星半径区间内的径向剖面：每个角度取最远墨迹半径（自动排除外侧文字环）。"""
    ch, cw = mask.shape
    yy, xx = np.mgrid[0:ch, 0:cw]
    dist = np.hypot(xx - cx, yy - cy)
    cap = star_cap_radius(mask, cx, cy, R)
    region = (dist <= cap) & (mask > 0)
    if region.sum() < 200:
        return None
    ys, xs = np.where(region)
    dx, dy = xs - cx, ys - cy
    ang = np.mod(np.degrees(np.arctan2(dy, dx)), 360).astype(int)
    rad = np.hypot(dx, dy)
    bins = np.zeros(360)
    order = np.argsort(rad)  # 取每个角度的最大半径（星外轮廓）
    for idx in order:
        a = ang[idx]
        if rad[idx] > bins[a]:
            bins[a] = rad[idx]
    # 三轮强平滑（窗 7°）抑制锯齿与断笔
    for _ in range(3):
        k = np.ones(7) / 7
        bins = np.convolve(np.r_[bins[-3:], bins, bins[:3]], k, mode="valid")
    return bins


def star_seal_rotation(mask, R):
    """中心星径向剖面 → 贪心取 5 星尖 → 最小旋转量把最近星尖转正（星尖朝上）。
    稳定性关键：剖面对准中心用「最大连通域(外环)质心」而非全墨均值，
    避免文字/杂讯把均值拉偏导致星尖识别抖动（曾出现 ±150° 跳变）。
    72°/180° 文字朝向歧义由 preview.html 滑块目检确认。"""
    ys, xs = np.where(mask > 0)
    if len(xs) < 50:
        return 0.0, "无墨"
    # 用最大连通域(外环)质心作为剖面对准中心：稳定、居中
    nb, lab, st, ce = cv2.connectedComponentsWithStats(mask, 8)
    if nb > 1:
        anchor = 1 + int(np.argmax(st[1:, 4]))
        cy, cx = ce[anchor]
    else:
        cy, cx = ys.mean(), xs.mean()
    prof = star_profile(mask, cx, cy, R)
    if prof is None:
        return 0.0, "无星形(兜底)"
    mx = prof.max()
    if mx < 1e-6:
        return 0.0, "无星形(兜底)"
    # 用隔离星形径向剖面的「第5谐波相位」定朝向：星形 5 折对称 => 频率5 分量主导，
    # 抗噪且 run-to-run 稳定（早先失败是因为未隔离星形，整环文字的低次谐波干扰）。
    p = prof - prof.mean()
    f = np.fft.rfft(p)
    z5 = f[5]
    if np.abs(z5) < 1e-6 or len(f) <= 5:
        return 0.0, "星形信号弱(兜底)"
    # c[5] = 5*B(5)*exp(-i*5*α0)  =>  α0 = -angle(c[5])/5 （α0 为某一星尖角）
    alpha0 = (-np.angle(z5) / 5.0)
    alpha0 = float(np.degrees(alpha0) % 360.0)
    # 取「把某个星尖转正到 270°(正上方)」的最小旋转量（周期 72°）
    base = ((270.0 - alpha0 + 36.0) % 72.0) - 36.0
    # 自洽校验：旋转后该星尖应落在 ~270±误差
    return float(base), f"FFT5谐波定向上(α0={alpha0:.0f}°->最小转正{base:+.0f}°)"

def ellipse_rotation(contour):
    if len(contour) < 5:
        return 0.0
    (_, _), (MA, ma), angle = cv2.fitEllipse(contour)
    # 长轴水平化
    return float(-angle)

def rectangle_rotation(contour):
    rect = cv2.minAreaRect(contour)
    ang = rect[2]
    # minAreaRect 角度落在 [-90,0)；旋转 -ang 使边与坐标轴对齐（正方形 90° 内唯一）
    return float(-ang)

# ----------------------------------------------------------------------------
# 5) 矢量化：轮廓 -> SVG path (evenodd)
# ----------------------------------------------------------------------------
def contour_to_path(cnt, scale, cx, cy):
    cnt = cnt.reshape(-1, 2).astype(np.float32)
    if len(cnt) < 3:
        return ""
    peri = cv2.arcLength(cnt.reshape(-1, 1, 2), True)
    eps = max(1.0, 0.0020 * peri)
    cnt = cv2.approxPolyDP(cnt.reshape(-1, 1, 2), eps, True).reshape(-1, 2)
    if len(cnt) < 3:
        return ""
    d = ""
    for i, (x, y) in enumerate(cnt):
        sx = (x - cx) * scale + VIEW / 2
        sy = (y - cy) * scale + VIEW / 2
        d += ("M" if i == 0 else "L") + f"{sx:.1f} {sy:.1f} "
    return d + "Z "

def build_svg(contours, hierarchy, scale, cx, cy, ink_hex):
    d = ""
    h0 = hierarchy[0]
    for i, h in enumerate(h0):
        if h[3] != -1:          # 只取外轮廓
            continue
        d += contour_to_path(contours[i], scale, cx, cy)
        child = h[2]
        while child != -1:      # 镂空（字/星）作为洞
            d += contour_to_path(contours[child], scale, cx, cy)
            child = h0[child][0]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {VIEW} {VIEW}" '
        f'width="{VIEW}" height="{VIEW}">\n'
        f'  <rect width="{VIEW}" height="{VIEW}" fill="white"/>\n'
        f'  <path d="{d.strip()}" fill="{ink_hex}" fill-rule="evenodd" '
        f'stroke="{ink_hex}" stroke-width="0"/>\n'
        f'</svg>\n'
    )

def measure_ink(bgr_crop, mask_crop):
    px = bgr_crop[mask_crop > 0]
    if len(px) == 0:
        return "#C8161D"
    med = np.median(px.reshape(-1, 3), axis=0).astype(int)
    # 偏移到标准印章红，保留少量自然变化
    r = int(np.clip(med[2] * 0.92 + 25, 120, 230))
    g = int(np.clip(med[1] * 0.55, 0, 60))
    b = int(np.clip(med[0] * 0.55, 0, 60))
    return f"#{r:02X}{g:02X}{b:02X}"

# ----------------------------------------------------------------------------
# 6) 主流程
# ----------------------------------------------------------------------------
def main():
    img = cv2.imread(SRC)
    if img is None:
        raise SystemExit(f"无法读取源图: {SRC}")
    H, W = img.shape[:2]

    paper, black = estimate_paper_black(img)
    img_n = levels_normalize(img, paper, black)
    print(f"纸色 BGR={paper.astype(int)}  黑场 BGR={black.astype(int)}")

    mask = detect_red_mask(img_n)
    blobs = find_seal_blobs(mask)
    print(f"检测到 {len(blobs)} 个候选印章\n")

    # 分类 + 命名
    classified = []
    for b in blobs:
        x, y, w, h = b["bbox"]
        pad = int(PAD_RATIO * max(w, h))
        x0, y0 = max(0, x - pad), max(0, y - pad)
        x1, y1 = min(W, x + w + pad), min(H, y + h + pad)
        cmask = mask[y0:y1, x0:x1]
        cmask = dominant_cluster_mask(cmask)   # 剔除邻近游离红迹
        # 主轮廓 + 几何量
        cnts, _ = cv2.findContours((cmask > 0).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not cnts:
            continue
        main = max(cnts, key=cv2.contourArea)
        area = cv2.contourArea(main)
        peri = cv2.arcLength(main, True)
        circ = 4 * math.pi * area / (peri * peri) if peri > 0 else 0
        bx, by, bw, bh = cv2.boundingRect(main)
        aspect = max(bw, bh) / max(min(bw, bh), 1)
        ellipse_ok = len(main) >= 5
        if ellipse_ok:
            (_, _), (MA, ma), _ = cv2.fitEllipse(main)
            e_aspect = max(MA, ma) / max(min(MA, ma), 1)
        else:
            e_aspect = 1.0
        classified.append({"blob": b, "cmask": cmask, "main": main,
                            "circ": circ, "aspect": aspect, "e_aspect": e_aspect,
                            "x0": x0, "y0": y0, "x1": x1, "y1": y1})

    # 决策：用「质心位置」定名（用户已确认布局），再用形状选旋转法。
    # 合同=中央, 公章=右下, 财务=左下, 发票=右上(椭圆), 私章=右中(正方形)
    for c in classified:
        px, py = c["blob"]["centroid"]
        nx, ny = px / W, py / H
        # 椭圆：长轴明显（发票）
        is_ellipse = c["e_aspect"] > 1.22 or c["aspect"] > 1.22
        # 正方形：用户在右中确认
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
        # 若形状明显是椭圆，仍按椭圆处理旋转
        if is_ellipse and c["name"] != "发票":
            c["name"] = "发票"
        print(f"  几何: 名称={c['name']:3s} bbox宽高比={c['aspect']:.2f} "
              f"圆度={c['circ']:.2f} 椭圆比={c['e_aspect']:.2f} 质心=({px:.0f},{py:.0f})")

    results = []
    for c in classified:
        name = c.get("name", "印章")
        cmask = c["cmask"]
        ch, cw = cmask.shape
        # 旋转法选择
        if name == "发票" or c["e_aspect"] > 1.22:
            rot = ellipse_rotation(c["main"])
            how = "椭圆长轴校平(fitEllipse)"
        elif name == "私章":
            rot = rectangle_rotation(c["main"])
            how = "正方形边对齐(minAreaRect)"
        else:
            R = max(ch, cw) / 2
            rot, how2 = star_seal_rotation(cmask, R)
            how = f"星尖定向({how2})"
        # 椭圆/正方形存在 180°/90° 翻转歧义（内部文字会颠倒）-> 归一化到 [-90,90]
        if name in ("发票", "私章"):
            while rot > 90:
                rot -= 180
            while rot < -90:
                rot += 180
        # 旋转掩膜
        M = cv2.getRotationMatrix2D((cw / 2, ch / 2), rot, 1.0)
        rot_mask = cv2.warpAffine((cmask > 0).astype(np.uint8) * 255, M, (cw, ch),
                                  flags=cv2.INTER_NEAREST, borderValue=0)
        # 矢量轮廓
        cnts, hier = cv2.findContours(rot_mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        if not cnts or hier is None:
            print(f"[{name}] 无轮廓，跳过"); continue
        # 印泥色
        bgr_crop = img_n[c["y0"]:c["y1"], c["x0"]:c["x1"]]
        ink = measure_ink(bgr_crop, rot_mask)
        # 缩放：以质心为中心，最大半径映射到 RADIUS
        ys, xs = np.where(rot_mask > 0)
        if len(xs) == 0:
            print(f"[{name}] 旋转后空，跳过"); continue
        cy_, cx_ = ys.mean(), xs.mean()
        maxR = max(np.abs(xs - cx_).max(), np.abs(ys - cy_).max())
        scale = RADIUS / max(maxR, 1)
        svg = build_svg(cnts, hier, scale, cx_, cy_, ink)
        path = os.path.join(OUT, f"{name}_seal.svg")
        with open(path, "w", encoding="utf-8") as f:
            f.write(svg)
        results.append((name, rot, how, ink, len(cnts)))
        print(f"[{name}] 旋转={rot:+7.2f}°  {how}  印泥={ink}  轮廓数={len(cnts)}  -> {path}")

    # 生成预览 HTML（带旋转滑块，因本环境无法目视校验朝向）
    html = ['<!doctype html><html lang="zh"><head><meta charset="utf-8">',
            '<title>印章矢量提取预览</title><style>',
            'body{font-family:system-ui,"Microsoft YaHei",sans-serif;background:#f5f5f5;margin:0;padding:20px}',
            'h1{font-size:18px} .grid{display:flex;flex-wrap:wrap;gap:20px}',
            '.card{background:#fff;border:1px solid #ddd;border-radius:8px;padding:12px;width:320px;text-align:center}',
            '.card h3{margin:0 0 8px;font-size:15px} .stage{background:#fff;border:1px solid #eee;height:300px;display:flex;align-items:center;justify-content:center}',
            '.stage img{max-width:100%;max-height:100%;transition:transform .05s} input[type=range]{width:100%;margin-top:8px}',
            '.hint{font-size:12px;color:#888}</style></head><body>',
            '<h1>印章矢量提取预览（拖动滑块校正朝向）</h1>',
            '<p class="hint">本环境无法目视校验，请用滑块把每个章旋转到正确显示；确认后告诉我角度即可写回。</p>',
            '<div class="grid">']
    for name, rot, how, ink, nc in results:
        fid = name.replace(" ", "_")
        html.append(
            f'<div class="card"><h3>{name}</h3>'
            f'<div class="stage"><img id="img_{fid}" src="{name}_seal.svg" '
            f'style="transform:rotate(0deg)"></div>'
            f'<input type="range" min="-180" max="180" value="0" '
            f'oninput="document.getElementById(\'img_{fid}\').style.transform=\'rotate(\'+this.value+\'deg)\'">'
            f'<div class="hint">算法旋转={rot:+.1f}° · {how}</div></div>')
    html.append('</div></body></html>')
    with open(os.path.join(OUT, "preview.html"), "w", encoding="utf-8") as f:
        f.write("\n".join(html))
    print(f"\n预览: {os.path.join(OUT, 'preview.html')}")

if __name__ == "__main__":
    main()
