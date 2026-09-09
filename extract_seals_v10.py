"""印章重绘 v10 —— GA241.9 国标物理尺寸 + 精确径向分带。

设计要点（"最佳方案"）：
  1. 物理尺寸：公章/合同 ⌀42mm，财务 ⌀38mm，发票 40×30mm，私章 20×20mm。
     SVG width/height 用 mm（跨平台无歧义），viewBox 用 px（PX_PER_MM=24）。
  2. 极简画布：印章外缘外留白 MARGIN_PX=20（≈0.83mm），无冗余空白。
  3. 径向同心分带（圆章）：
     边框内缘 → g1 → 公司名环（顶弧）→ 内间隙 → 星/专用章/编号，
     各带间留 ≥0.024R 间隙。
  4. 字号自适应：弧长/字数 → 字号；上限 0.18R 防溢出。
  5. 编号弧：底弧内圈，字高 0.06R（约 1.2mm 物理尺寸），span 90-128°。
  6. 私章：印/姓名左右半区等大（姓名为主，略放大 6%）。
  7. 保持实测印泥色不变。
"""
import os, math, sys
import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

OUT = "seals_v10"
os.makedirs(OUT, exist_ok=True)

PPM = 24                          # px / mm
MARGIN_PX = 20                    # 画布外留白（≈0.83mm）

COMPANY = "信阳市羊山新区易雅熙世科技有限公司"
SONG = "C:/Windows/Fonts/STZHONGS.TTF"
KAI = "C:/Windows/Fonts/simkai.ttf"

SPECS = {
    "公章": dict(kind="circle", D_mm=42.0, border_mm=1.2, star=True,
                 name_span=270, num_span=88, bottom=None,
                 bottom_number="4115090034121", ink="#A93233"),
    "合同": dict(kind="circle", D_mm=42.0, border_mm=1.2, star=True,
                 name_span=215, num_span=128, bottom="合同专用章",
                 bottom_number="4115090034123", ink="#C03837"),
    "财务": dict(kind="circle", D_mm=38.0, border_mm=1.1, star=True,
                 name_span=215, num_span=128, bottom="财务专用章",
                 bottom_number="4115090034122", ink="#A93333"),
    "发票": dict(kind="ellipse", W_mm=40.0, H_mm=30.0, border_mm=1.0, star=False,
                 name_span=200, bottom="发票专用章",
                 center="91411500MAEL6TU98U", ink="#D23938"),
    "私章": dict(kind="square", S_mm=20.0, border_mm=1.0,
                 stamp="印", name="李范", ink="#BC0F11"),
}


# ---------- 几何 ----------

def geom_px(spec):
    """返回每个章的画布像素几何。"""
    g = {}
    if spec["kind"] == "circle":
        D = spec["D_mm"] * PPM
        g["W"] = g["H"] = int(round(D + 2 * MARGIN_PX))
        g["Cx"] = g["Cy"] = (g["W"] - 1) / 2
        g["Rx"] = g["Ry"] = D / 2
    elif spec["kind"] == "ellipse":
        Wp = spec["W_mm"] * PPM; Hp = spec["H_mm"] * PPM
        g["W"] = int(round(Wp + 2 * MARGIN_PX)); g["H"] = int(round(Hp + 2 * MARGIN_PX))
        g["Cx"] = (g["W"] - 1) / 2; g["Cy"] = (g["H"] - 1) / 2
        g["Rx"] = Wp / 2; g["Ry"] = Hp / 2
    else:  # square
        S = spec["S_mm"] * PPM
        g["W"] = g["H"] = int(round(S + 2 * MARGIN_PX))
        g["Cx"] = g["Cy"] = (g["W"] - 1) / 2
        g["S"] = S / 2
    return g


def font_for(name, size):
    return ImageFont.truetype(KAI if name == "kai" else SONG, size)


def arc_chars_top(text, Rx, Ry, Cx, Cy, span_deg):
    """顶部弧布字，字形上方朝外法线（正立可读）。"""
    n = len(text)
    if n == 1:
        return [(text[0], Cx, Cy - Ry, 0.0)]
    out = []
    step = span_deg / (n - 1)
    for i, ch in enumerate(text):
        th = math.radians(-span_deg / 2 + step * i)
        x = Cx + Rx * math.sin(th)
        y = Cy - Ry * math.cos(th)
        rot = math.degrees(math.atan2(math.sin(th) / Rx, math.cos(th) / Ry))
        out.append((ch, x, y, rot))
    return out


def arc_chars_bottom(text, Rx, Ry, Cx, Cy, span_deg):
    """底弧布字，字形上方朝圆心（沿弧正立可读）。i=0 在左下 → i=last 在右下（左→右阅读）。"""
    n = len(text)
    if n == 1:
        return [(text[0], Cx, Cy + Ry, 0.0)]
    out = []
    step = span_deg / (n - 1)
    for i, ch in enumerate(text):
        # i=0 → θ=180+span/2（左下）；i=last → θ=180-span/2（右下）
        th = math.radians(180 + span_deg / 2 - step * i)
        x = Cx + Rx * math.sin(th)
        y = Cy - Ry * math.cos(th)
        # 字形上方朝圆心 = 字形上方与外法线相反
        nx = math.sin(th) / Rx; ny = -math.cos(th) / Ry
        rot = math.degrees(math.atan2(-nx, ny))
        out.append((ch, x, y, rot))
    return out


def star_path(cx, cy, Rout, Rin=None):
    if Rin is None: Rin = Rout * 0.382
    pts = []
    for i in range(10):
        ang = math.pi / 2 + i * math.pi / 5
        rad = Rout if i % 2 == 0 else Rin
        pts.append((cx + rad * math.cos(ang), cy - rad * math.sin(ang)))
    return "M " + " L ".join(f"{x:.2f} {y:.2f}" for x, y in pts) + " Z"


# ---------- 单章构建 ----------

def build(name, spec):
    g = geom_px(spec); ink = spec["ink"]
    W, H = int(g["W"]), int(g["H"])
    fam = "'KaiTi','STKaiti',serif" if spec.get("font") == "kai" else \
          "'STZhongsong','SimSun','STSong',serif"
    elems = [f'<rect width="{W}" height="{H}" fill="white"/>']

    if spec["kind"] == "circle":
        _build_circle(name, spec, g, elems, fam)
    elif spec["kind"] == "ellipse":
        _build_ellipse(name, spec, g, elems, fam)
    else:
        _build_square(name, spec, g, elems, fam)

    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" '
           f'viewBox="0 0 {W} {H}" '
           f'width="{W/PPM:.4f}mm" height="{H/PPM:.4f}mm">\n'
           + "\n".join("  " + e for e in elems) + "\n</svg>\n")

    # 同布局用 PIL 渲染 PNG（ASCII 校验 + 交付 PNG）
    canvas = Image.new("RGBA", (W, H), (255, 255, 255, 255))
    d = ImageDraw.Draw(canvas)
    ink_rgba = tuple(int(ink[i:i + 2], 16) for i in (1, 3, 5)) + (255,)
    if spec["kind"] == "circle":
        _render_circle(name, spec, g, canvas, d, ink_rgba)
    elif spec["kind"] == "ellipse":
        _render_ellipse(name, spec, g, canvas, d, ink_rgba)
    else:
        _render_square(name, spec, g, canvas, d, ink_rgba)
    canvas.convert("RGB").save(os.path.join(OUT, f"{name}_seal.png"))
    return svg, canvas


def _layout_circle(g, spec):
    """圆章径向分带。所有半径/字号相对 R（外半径）。"""
    Cx, Cy, R = g["Cx"], g["Cy"], g["Rx"]
    bw = spec["border_mm"] * PPM
    r_border_inner = R - bw
    # 名环：上弧带
    r_name_mid = 0.805 * R
    h_name = 0.155 * R
    r_name_outer = r_name_mid + h_name / 2
    r_name_inner = r_name_mid - h_name / 2
    # 名环字号（按弧步长自适应）
    span = spec["name_span"]
    n = len(COMPANY)
    arc_step = math.radians(span / (n - 1)) * r_name_mid
    fs_name = min(arc_step * 0.90, 0.18 * R)
    # 星
    r_star = 0.33 * R
    star_low = Cy + r_star * math.cos(math.radians(36))
    # 专用章（合同/财务）位于星下
    fb = 0.117 * R
    yb = star_low + 0.030 * R + fb / 2
    yb_bot = yb + fb / 2
    # 编号弧半径（在星/专用章下方与名环内缘之间取中点）
    fs_num = 0.083 * R
    h_num = 0.078 * R
    if spec.get("bottom"):
        arc_top_y = yb_bot + 0.024 * R
    else:
        arc_top_y = star_low + 0.064 * R
    r_num_ideal = arc_top_y - Cy + h_num / 2
    r_num_min = r_star * 1.45 + h_num / 2
    r_num_max = r_name_inner - 0.024 * R - h_num / 2
    r_num = min(max(r_num_ideal, r_num_min), r_num_max)
    # 编号 span：公章 110°，合同/财务 124°（给 13 位数留舒服间距）
    num_span = 110 if not spec.get("bottom") else 124
    # 校验编号字号是否超弧长
    arc_step_n = math.radians(num_span / 12) * r_num
    fs_num = min(fs_num, arc_step_n * 0.92)
    return dict(Cx=Cx, Cy=Cy, R=R, bw=bw,
                r_name_outer=r_name_outer, r_name_mid=r_name_mid,
                r_name_inner=r_name_inner, fs_name=fs_name, h_name=h_name,
                r_star=r_star, star_low=star_low,
                fb=fb, yb=yb, yb_bot=yb_bot,
                r_num=r_num, h_num=h_num, fs_num=fs_num, num_span=num_span)


def _build_circle(name, spec, g, elems, fam):
    L = _layout_circle(g, spec)
    ink = spec["ink"]; Cx, Cy, R = L["Cx"], L["Cy"], L["R"]
    # 边框
    elems.append(f'<circle cx="{Cx:.1f}" cy="{Cy:.1f}" r="{R - L["bw"]/2:.1f}" '
                 f'fill="none" stroke="{ink}" stroke-width="{L["bw"]:.1f}"/>')
    # 星
    if spec.get("star"):
        elems.append(f'<path d="{star_path(Cx, Cy, L["r_star"])}" fill="{ink}"/>')
    # 公司名环（顶弧）
    for ch, x, y, rot in arc_chars_top(COMPANY, L["r_name_mid"], L["r_name_mid"],
                                       Cx, Cy, spec["name_span"]):
        elems.append(f'<text x="{x:.2f}" y="{y:.2f}" font-family="{fam}" '
                     f'font-size="{L["fs_name"]:.1f}" fill="{ink}" '
                     f'text-anchor="middle" dominant-baseline="central" '
                     f'transform="rotate({rot:.2f} {x:.2f} {y:.2f})">{ch}</text>')
    # 专用章（合同/财务）：星下方居中横排
    if spec.get("bottom"):
        elems.append(f'<text x="{Cx:.1f}" y="{L["yb"]:.1f}" font-family="{fam}" '
                     f'font-size="{L["fb"]:.1f}" fill="{ink}" '
                     f'text-anchor="middle" dominant-baseline="central">{spec["bottom"]}</text>')
    # 编号底弧
    if spec.get("bottom_number"):
        for ch, x, y, rot in arc_chars_bottom(spec["bottom_number"],
                                              L["r_num"], L["r_num"],
                                              Cx, Cy, L["num_span"]):
            elems.append(f'<text x="{x:.2f}" y="{y:.2f}" font-family="{fam}" '
                         f'font-size="{L["fs_num"]:.1f}" fill="{ink}" '
                         f'text-anchor="middle" dominant-baseline="central" '
                         f'transform="rotate({rot:.2f} {x:.2f} {y:.2f})">{ch}</text>')


def _build_ellipse(name, spec, g, elems, fam):
    """发票专用章：椭圆，公司名上弧 + 发票专用章下横排 + 税号中心。"""
    Cx, Cy, Rx, Ry = g["Cx"], g["Cy"], g["Rx"], g["Ry"]
    bw = spec["border_mm"] * PPM
    # 边框
    elems.append(f'<ellipse cx="{Cx:.1f}" cy="{Cy:.1f}" rx="{Rx - bw/2:.1f}" '
                 f'ry="{Ry - bw/2:.1f}" fill="none" stroke="{spec["ink"]}" '
                 f'stroke-width="{bw:.1f}"/>')
    # 公司名上弧
    r_name_outer_y = Ry - bw - 0.040 * Ry
    span = spec["name_span"]
    n = len(COMPANY)
    arc_step = math.radians(span / (n - 1)) * (r_name_outer_y - 0.06 * Ry)
    fs_name = min(arc_step * 0.90, 0.20 * Ry)
    h_name = fs_name * 0.95
    r_name_mid_y = r_name_outer_y - h_name / 2
    for ch, x, y, rot in arc_chars_top(COMPANY, Rx - bw - 0.040 * Rx, r_name_mid_y,
                                       Cx, Cy, span):
        elems.append(f'<text x="{x:.2f}" y="{y:.2f}" font-family="{fam}" '
                     f'font-size="{fs_name:.1f}" fill="{spec["ink"]}" '
                     f'text-anchor="middle" dominant-baseline="central" '
                     f'transform="rotate({rot:.2f} {x:.2f} {y:.2f})">{ch}</text>')
    # 发票专用章（底部横排，紧贴椭圆下缘上方）
    fb = 0.115 * Ry
    yb = Cy + Ry * 0.62
    elems.append(f'<text x="{Cx:.1f}" y="{yb:.1f}" font-family="{fam}" '
                 f'font-size="{fb:.1f}" fill="{spec["ink"]}" '
                 f'text-anchor="middle" dominant-baseline="central">{spec["bottom"]}</text>')
    # 税号中心
    fc = 0.085 * Ry
    elems.append(f'<text x="{Cx:.1f}" y="{Cy:.1f}" font-family="{fam}" '
                 f'font-size="{fc:.1f}" fill="{spec["ink"]}" '
                 f'text-anchor="middle" dominant-baseline="central" '
                 f'letter-spacing="1.5">{spec["center"]}</text>')


def _build_square(name, spec, g, elems, fam):
    """私章：方形 + 左"印" + 右姓名竖排。印/姓名等大，左右各占半区。"""
    Cx, Cy, S = g["Cx"], g["Cy"], g["S"]
    bw = spec["border_mm"] * PPM
    side = 2 * S  # 全边长 px
    # 边框
    elems.append(f'<rect x="{Cx - S + bw/2:.1f}" y="{Cy - S + bw/2:.1f}" '
                 f'width="{2 * S - bw:.1f}" height="{2 * S - bw:.1f}" '
                 f'fill="none" stroke="{spec["ink"]}" stroke-width="{bw:.1f}"/>')
    # 印 + 姓名 — 字号按边长比例算，等大
    stamp = spec.get("stamp"); nm = spec["name"]
    fs = side * 0.30   # 印/姓名每字统一字号 ≈ 边长 30%
    if stamp:
        xs = Cx - side * 0.25
        elems.append(f'<text x="{xs:.1f}" y="{Cy:.1f}" font-family="{fam}" '
                     f'font-size="{fs:.1f}" fill="{spec["ink"]}" '
                     f'text-anchor="middle" dominant-baseline="central">{stamp}</text>')
    xn = Cx + side * 0.25
    step = fs * 1.15
    for i, ch in enumerate(nm):
        y = Cy + (i - (len(nm) - 1) / 2) * step
        elems.append(f'<text x="{xn:.1f}" y="{y:.1f}" font-family="{fam}" '
                     f'font-size="{fs:.1f}" fill="{spec["ink"]}" '
                     f'text-anchor="middle" dominant-baseline="central">{ch}</text>')


# ---------- PIL 渲染 ----------

def _paste(canvas, ch, x, y, rot, fnt, ink):
    fs = int(fnt.size)
    pad = int(fs * 0.4) + 8
    tmp = Image.new("RGBA", (fs + pad * 2, fs + pad * 2), (0, 0, 0, 0))
    ImageDraw.Draw(tmp).text((pad, pad), ch, font=fnt, fill=ink)
    bb = tmp.getbbox()
    if bb: tmp = tmp.crop(bb)
    tmp = tmp.rotate(-rot, expand=True, resample=Image.BICUBIC)
    canvas.alpha_composite(tmp, (int(round(x)) - tmp.size[0] // 2,
                                  int(round(y)) - tmp.size[1] // 2))


def _render_circle(name, spec, g, canvas, d, ink):
    L = _layout_circle(g, spec)
    Cx, Cy, R = L["Cx"], L["Cy"], L["R"]; bw = L["bw"]
    d.ellipse([Cx - (R - bw / 2), Cy - (R - bw / 2), Cx + (R - bw / 2), Cy + (R - bw / 2)],
              outline=ink, width=int(round(bw)))
    if spec.get("star"):
        r = L["r_star"]; pts = []
        for i in range(10):
            ang = math.pi / 2 + i * math.pi / 5
            rad = r if i % 2 == 0 else r * 0.382
            pts.append((Cx + rad * math.cos(ang), Cy - rad * math.sin(ang)))
        d.polygon(pts, fill=ink)
    fnt = font_for("song", L["fs_name"])
    for ch, x, y, rot in arc_chars_top(COMPANY, L["r_name_mid"], L["r_name_mid"],
                                       Cx, Cy, spec["name_span"]):
        _paste(canvas, ch, x, y, rot, fnt, ink)
    if spec.get("bottom"):
        _paste(canvas, spec["bottom"], Cx, L["yb"], 0, font_for("song", L["fb"]), ink)
    if spec.get("bottom_number"):
        for ch, x, y, rot in arc_chars_bottom(spec["bottom_number"],
                                              L["r_num"], L["r_num"],
                                              Cx, Cy, L["num_span"]):
            _paste(canvas, ch, x, y, rot, font_for("song", L["fs_num"]), ink)


def _render_ellipse(name, spec, g, canvas, d, ink):
    Cx, Cy, Rx, Ry = g["Cx"], g["Cy"], g["Rx"], g["Ry"]
    bw = spec["border_mm"] * PPM
    d.ellipse([Cx - (Rx - bw / 2), Cy - (Ry - bw / 2), Cx + (Rx - bw / 2), Cy + (Ry - bw / 2)],
              outline=ink, width=int(round(bw)))
    r_name_outer_y = Ry - bw - 0.040 * Ry
    span = spec["name_span"]
    arc_step = math.radians(span / (len(COMPANY) - 1)) * (r_name_outer_y - 0.06 * Ry)
    fs_name = min(arc_step * 0.90, 0.20 * Ry)
    h_name = fs_name * 0.95
    r_name_mid_y = r_name_outer_y - h_name / 2
    fnt = font_for("song", fs_name)
    for ch, x, y, rot in arc_chars_top(COMPANY, Rx - bw - 0.040 * Rx, r_name_mid_y,
                                       Cx, Cy, span):
        _paste(canvas, ch, x, y, rot, fnt, ink)
    fb = 0.115 * Ry; yb = Cy + Ry * 0.62
    _paste(canvas, spec["bottom"], Cx, yb, 0, font_for("song", fb), ink)
    fc = 0.085 * Ry
    _paste(canvas, spec["center"], Cx, Cy, 0, font_for("song", fc), ink)


def _render_square(name, spec, g, canvas, d, ink):
    Cx, Cy, S = g["Cx"], g["Cy"], g["S"]; bw = spec["border_mm"] * PPM
    d.rectangle([Cx - S + bw / 2, Cy - S + bw / 2, Cx + S - bw / 2, Cy + S - bw / 2],
                outline=ink, width=int(round(bw)))
    side = 2 * S
    fs = side * 0.30
    if spec.get("stamp"):
        _paste(canvas, spec["stamp"], Cx - side * 0.25, Cy, 0,
               font_for("kai", fs), ink)
    xn = Cx + side * 0.25; step = fs * 1.15
    for i, ch in enumerate(spec["name"]):
        y = Cy + (i - (len(spec["name"]) - 1) / 2) * step
        _paste(canvas, ch, xn, y, 0, font_for("kai", fs), ink)


# ---------- ASCII 校验 ----------

def ascii_render(canvas, cols=80, rows=36, dark_frac=0.05):
    g = np.asarray(canvas.convert("L"), dtype=np.float32)
    h, w = g.shape
    bw, bh = max(1, w // cols), max(1, h // rows)
    out = []
    for ry in range(rows):
        line = ""
        for rx in range(cols):
            blk = g[ry * bh:(ry + 1) * bh, rx * bw:(rx + 1) * bw]
            line += "#" if ((blk < 150).mean() if blk.size else 0) > dark_frac else " "
        out.append(line.rstrip())
    return "\n".join(out)


# ---------- 主程序 ----------

def main():
    rendered = []
    for name, spec in SPECS.items():
        svg, canvas = build(name, spec)
        with open(os.path.join(OUT, f"{name}_seal.svg"), "w", encoding="utf-8") as f:
            f.write(svg)
        rendered.append((name, spec, canvas))
        g = geom_px(spec)
        print("=" * 80)
        print(f"  {name}  画布 {g['W']:.0f}×{g['H']:.0f}px ({spec.get('D_mm', spec.get('S_mm', '?'))}mm) "
              f"印泥={spec['ink']}")
        print("=" * 80)
        # 自适应 ASCII 宽高
        ar = g["W"] / g["H"]
        cols = 80
        rows = max(20, int(cols / ar))
        print(ascii_render(canvas, cols=cols, rows=rows))

    # 拼图（按真实相对尺寸拼接，章与章之间留 16px 间隙）
    pad = 16
    total_w = sum(canvas.size[0] for _, _, canvas in rendered) + pad * (len(rendered) - 1)
    H = max(canvas.size[1] for _, _, canvas in rendered)
    mont = np.full((H, total_w, 3), 255, np.uint8)
    x = 0
    for _, _, c in rendered:
            arr = np.asarray(c.convert("RGB"))
            mont[:arr.shape[0], x:x + arr.shape[1]] = arr
            x += arr.shape[1] + pad
    cv2.imwrite(os.path.join(OUT, "montage_v10.png"), mont[:, :, ::-1])

    # preview.html
    html = ['<!doctype html><html lang="zh"><head><meta charset="utf-8"><title>印章 v10</title>',
            '<style>body{font-family:system-ui,"Microsoft YaHei",sans-serif;background:#f5f5f5;margin:0;padding:24px}',
            'h1{font-size:18px}.grid{display:flex;flex-wrap:wrap;gap:24px;align-items:flex-end}',
            '.card{background:#fff;border:1px solid #ddd;border-radius:8px;padding:14px;text-align:center}',
            '.card h3{margin:0 0 8px;font-size:15px}.stage{background:#fff;height:340px;display:flex;align-items:center;justify-content:center}',
            '.stage img{max-height:100%;max-width:100%}.hint{font-size:12px;color:#888;margin-top:6px}',
            '.size{font-size:11px;color:#666}</style></head><body>',
            '<h1>印章矢量重绘 v10 · GA241.9 国标物理尺寸 + 精确径向分带</h1>',
            '<p class="hint">SVG width/height 以 mm 为单位（跨平台物理尺寸一致）；内部坐标以 px (1mm=24px) 分带排布。</p>',
            '<div class="grid">']
    for name, spec, _ in rendered:
        g = geom_px(spec)
        if spec["kind"] == "circle":
            sz = f"⌀{spec['D_mm']}mm"
        elif spec["kind"] == "ellipse":
            sz = f"{spec['W_mm']}×{spec['H_mm']}mm 椭圆"
        else:
            sz = f"{spec['S_mm']}×{spec['S_mm']}mm 方"
        html.append(f'<div class="card"><h3>{name}</h3>'
                    f'<div class="stage"><img src="{name}_seal.svg"></div>'
                    f'<div class="size">{sz} · 画布 {g["W"]}×{g["H"]}px</div>'
                    f'<div class="hint">印泥={spec["ink"]}</div></div>')
    html.append('</div></body></html>')
    with open(os.path.join(OUT, "preview.html"), "w", encoding="utf-8") as f:
        f.write("\n".join(html))
    print("\n交付:", OUT, "  拼图: montage_v10.png  预览: preview.html")


if __name__ == "__main__":
    main()