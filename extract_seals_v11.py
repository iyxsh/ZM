"""印章重绘 v11 —— 参考原图版式（紧凑环绕）+ GA241.9 国标物理尺寸。

设计核心（与 v10 不同）：
  1. 原图阅读：圆章采用「公司名外圈环排 + 编号内圈沿底弧」环绕式 + 中心五角星
     —— 取消 v10 的"XX专用章"横排（占空间、不和谐；原图本身就是单弧+星布局）
  2. 发票：椭圆 + 上弧公司名 + 下弧税号 + 底部"发票专用章"横排（user 之前要求）
  3. 私章：方 + 左"印"(小) + 右"李范"上下等号（user 上次反馈印偏小已修）
  4. 径向分带紧凑化：所有比例基于 R 自动算，最小间隙 0.012R，字号上限 0.16R
  5. SVG width/height 用 mm（物理一致），viewBox 用 px（PX_PER_MM=24）

分带规则（圆章）：
  ── 边框 R - border_mm*PPM
  ── 名环外缘  = 边框内缘 - 0.024R    （间隙）
  ── 名环带宽  = 名环外缘 - 名环内缘   （字号自动）
  ── 间隙 0.024R
  ── 编号弧半径 = 名环内缘 - 0.5*编号字高 - 0.018R
  ── 间隙 0.024R
  ── 星半径   = 0.36R                 （占满中心，14mm/42mm GA）
"""
import os, math, sys
import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

OUT = "seals_v11"
os.makedirs(OUT, exist_ok=True)

PPM = 24                          # px / mm
MARGIN_PX = 16                    # 画布外留白（≈0.67mm，紧凑）

COMPANY = "信阳市羊山新区易雅熙世科技有限公司"
SONG = "C:/Windows/Fonts/STZHONGS.TTF"
KAI = "C:/Windows/Fonts/simkai.ttf"

# 五章规格
SPECS = {
    "公章": dict(
        kind="circle", D_mm=42.0, border_mm=1.2, star=True,
        # ★ 公司名顶弧 200° (避免 3/9点位置字形横翻)，编号底弧 130° (避开 3/9点)
        name_span=200, num_span=130,
        bottom=None,
        bottom_number="4115090034121", ink="#A93233"),
    "合同": dict(
        kind="circle", D_mm=42.0, border_mm=1.2, star=True,
        name_span=200, num_span=130,
        bottom=None,
        bottom_number="4115090034123", ink="#C03837"),
    "财务": dict(
        kind="circle", D_mm=38.0, border_mm=1.1, star=True,
        name_span=200, num_span=130,
        bottom=None,
        bottom_number="4115090034122", ink="#A93333"),
    "发票": dict(
        kind="ellipse", W_mm=40.0, H_mm=30.0, border_mm=1.0, star=False,
        name_span=200,                              # 公司名上弧
        num_span=200,                               # 税号下弧
        bottom="发票专用章",
        center="91411500MAEL6TU98U", ink="#D23938"),
    "私章": dict(
        kind="square", S_mm=20.0, border_mm=1.0,
        stamp="印", name="李范", ink="#BC0F11"),
}


# ---------- 工具：弧布字 ----------

def arc_chars_outer(text, Rx, Ry, Cx, Cy, span_deg):
    """沿外圈（顶弧）布字，字形上方朝外法线（正立可读）。i=0 在左侧外。"""
    n = len(text)
    if n == 1:
        return [(text[0], Cx, Cy - Ry, 0.0)]
    out = []
    step = span_deg / (n - 1)
    for i, ch in enumerate(text):
        th = math.radians(-span_deg / 2 + step * i)
        x = Cx + Rx * math.sin(th)
        y = Cy - Ry * math.cos(th)
        # 外法线方向：径向向外
        # 字形"上方"对准外法线 = 字轴线径向
        rot = math.degrees(math.atan2(math.sin(th) / Rx, math.cos(th) / Ry))
        out.append((ch, x, y, rot))
    return out


def arc_chars_inner_bottom(text, Rx, Ry, Cx, Cy, span_deg):
    """沿内圈（底弧）布字，字形上方朝圆心（沿弧正立可读）。
    i=0 在左侧 (th=180+span/2≈7 点位)，i=last 在右侧 (th=180-span/2≈5 点位) — 左→右阅读。
    """
    n = len(text)
    if n == 1:
        return [(text[0], Cx, Cy + Ry, 0.0)]
    out = []
    step = span_deg / (n - 1)
    for i, ch in enumerate(text):
        th = math.radians(180 + span_deg / 2 - step * i)        # ★ 反向：从左下到右下
        x = Cx + Rx * math.sin(th)
        y = Cy - Ry * math.cos(th)
        # 字形"上方"朝圆心
        nx = math.sin(th) / Rx; ny = -math.cos(th) / Ry
        rot = math.degrees(math.atan2(-nx, ny))
        out.append((ch, x, y, rot))
    return out


def font_for(name, size):
    return ImageFont.truetype(KAI if name == "kai" else SONG, size)


# ---------- 几何 ----------

def geom_px(spec):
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
    else:
        S = spec["S_mm"] * PPM
        g["W"] = g["H"] = int(round(S + 2 * MARGIN_PX))
        g["Cx"] = g["Cy"] = (g["W"] - 1) / 2
        g["S"] = S / 2
    return g


def star_path(Cx, Cy, Rout, fill="#A93233"):
    """标准 5 角星（顶点朝上）。"""
    R_in = Rout * 0.382
    pts = []
    for i in range(10):
        ang = math.pi / 2 - i * math.pi / 5
        rad = Rout if i % 2 == 0 else R_in
        pts.append((Cx + rad * math.cos(ang), Cy - rad * math.sin(ang)))
    d = "M " + " L ".join(f"{x:.2f},{y:.2f}" for x, y in pts) + " Z"
    return f'<path d="{d}" fill="{fill}"/>'


# ---------- 径向分带（圆章，紧凑） ----------

def _layout_circle(g, spec):
    Cx, Cy, R = g["Cx"], g["Cy"], g["Rx"]
    bw = spec["border_mm"] * PPM
    R_in = R - bw                                        # 边框内缘

    # 名环（外圈顶弧）
    gap1 = 0.014 * R
    r_name_outer = R_in - gap1
    span = spec["name_span"]
    n_name = len(COMPANY)
    arc_step = math.radians(span / (n_name - 1)) * (r_name_outer - 0.04 * R)
    fs_name = min(arc_step * 0.98, 0.155 * R)
    fs_name = max(fs_name, 0.075 * R)
    h_name = fs_name * 0.95
    r_name_mid = r_name_outer - h_name / 2
    r_name_inner = r_name_outer - h_name

    # 编号（内圈底弧），紧贴名环内缘（外侧）
    gap2 = 0.012 * R
    r_num_outer = r_name_inner - gap2
    h_num = 0.062 * R                                     # 编号字高（视觉显眼）
    r_num_mid = r_num_outer - h_num / 2
    r_num_inner = r_num_outer - h_num

    # 星——标准 GA 14/42 = 0.33R (紧凑 ~0.32R)，与编号留 1 字空隙
    r_star = min(0.32 * R, r_num_inner - h_num * 0.5)
    r_star = max(r_star, 0.22 * R)

    return dict(
        Cx=Cx, Cy=Cy, R=R, bw=bw, R_in=R_in,
        r_name_outer=r_name_outer, r_name_mid=r_name_mid, r_name_inner=r_name_inner,
        fs_name=fs_name, h_name=h_name,
        r_num_outer=r_num_outer, r_num_mid=r_num_mid, r_num_inner=r_num_inner,
        h_num=h_num, fs_num=h_num,
        r_star=r_star,
    )


# ---------- SVG 构建 ----------

def build_seal(name):
    spec = SPECS[name]
    g = geom_px(spec)
    Cx, Cy = g["Cx"], g["Cy"]
    ink = spec["ink"]
    fam = "'KaiTi','STKaiti','Kaiti SC',serif" if spec.get("font") == "kai" else \
          "'STZhongsong','SimSun','STSong','Songti SC',serif"
    elems = []
    elems.append(f'<rect x="0" y="0" width="{g["W"]}" height="{g["H"]}" fill="white"/>')

    if spec["kind"] == "square":
        S = g["S"]; bw = spec["border_mm"] * PPM
        # 边框
        elems.append(f'<rect x="{Cx - S + bw/2:.2f}" y="{Cy - S + bw/2:.2f}" '
                     f'width="{2*S - bw:.2f}" height="{2*S - bw:.2f}" '
                     f'fill="none" stroke="{ink}" stroke-width="{bw:.2f}"/>')
        # 印（小，左半区垂直居中）+ 李范上下（大，右半区）
        side = 2 * S
        fs_stamp = side * 0.30              # 印
        fs_name = side * 0.36               # 姓名（主体）
        stamp = spec.get("stamp"); nm = spec["name"]
        if stamp:
            xs = Cx - side * 0.25
            elems.append(f'<text x="{xs:.2f}" y="{Cy:.2f}" font-family="{fam}" '
                         f'font-size="{fs_stamp:.2f}" fill="{ink}" '
                         f'text-anchor="middle" dominant-baseline="central">{stamp}</text>')
        xn = Cx + side * 0.25
        step = fs_name * 1.05
        for i, ch in enumerate(nm):
            y = Cy + (i - (len(nm) - 1) / 2) * step
            elems.append(f'<text x="{xn:.2f}" y="{y:.2f}" font-family="{fam}" '
                         f'font-size="{fs_name:.2f}" fill="{ink}" '
                         f'text-anchor="middle" dominant-baseline="central">{ch}</text>')

    elif spec["kind"] == "circle":
        L = _layout_circle(g, spec)
        Cx, Cy, R = L["Cx"], L["Cy"], L["R"]; bw = L["bw"]
        # 边框
        elems.append(f'<circle cx="{Cx:.2f}" cy="{Cy:.2f}" r="{R - bw/2:.2f}" '
                     f'fill="none" stroke="{ink}" stroke-width="{bw:.2f}"/>')
        # 公司名（外圈顶弧）
        for ch, x, y, rot in arc_chars_outer(COMPANY, L["r_name_mid"], L["r_name_mid"],
                                             Cx, Cy, spec["name_span"]):
            elems.append(f'<text x="{x:.2f}" y="{y:.2f}" font-family="{fam}" '
                         f'font-size="{L["fs_name"]:.2f}" fill="{ink}" '
                         f'text-anchor="middle" dominant-baseline="central" '
                         f'transform="rotate({rot:.2f} {x:.2f} {y:.2f})">{ch}</text>')
        # 五角星
        if spec.get("star"):
            elems.append(star_path(Cx, Cy, L["r_star"], ink))
        # 编号（内圈底弧）
        if spec.get("bottom_number"):
            for ch, x, y, rot in arc_chars_inner_bottom(spec["bottom_number"],
                                                        L["r_num_mid"], L["r_num_mid"],
                                                        Cx, Cy, spec["num_span"]):
                elems.append(f'<text x="{x:.2f}" y="{y:.2f}" font-family="{fam}" '
                             f'font-size="{L["fs_num"]:.2f}" fill="{ink}" '
                             f'text-anchor="middle" dominant-baseline="central" '
                             f'transform="rotate({rot:.2f} {x:.2f} {y:.2f})">{ch}</text>')

    elif spec["kind"] == "ellipse":
        Rx, Ry = g["Rx"], g["Ry"]; bw = spec["border_mm"] * PPM
        # 椭圆边框
        elems.append(f'<ellipse cx="{Cx:.2f}" cy="{Cy:.2f}" rx="{Rx - bw/2:.2f}" ry="{Ry - bw/2:.2f}" '
                     f'fill="none" stroke="{ink}" stroke-width="{bw:.2f}"/>')
        # 上半公司名椭圆弧（顶弧）
        rx_name = Rx - bw - 0.038 * Rx
        ry_name = Ry - bw - 0.038 * Ry
        span_n = spec["name_span"]
        n_name = len(COMPANY)
        arc_step = math.radians(span_n / (n_name - 1)) * (ry_name)
        fs_n = min(arc_step * 0.95, 0.15 * Rx)
        fs_n = max(fs_n, 0.06 * Rx)
        for ch, x, y, rot in arc_chars_outer(COMPANY, rx_name, ry_name, Cx, Cy, span_n):
            elems.append(f'<text x="{x:.2f}" y="{y:.2f}" font-family="{fam}" '
                         f'font-size="{fs_n:.2f}" fill="{ink}" '
                         f'text-anchor="middle" dominant-baseline="central" '
                         f'transform="rotate({rot:.2f} {x:.2f} {y:.2f})">{ch}</text>')
        # 下半税号椭圆弧（底弧，与公司名对称）
        rx_t = rx_name
        ry_t = ry_name
        span_t = spec["num_span"]
        n_t = len(spec["center"])
        arc_step_t = math.radians(span_t / (n_t - 1)) * (ry_t)
        fs_t = min(arc_step_t * 0.95, fs_n * 0.85)
        fs_t = max(fs_t, 0.045 * Rx)
        for ch, x, y, rot in arc_chars_inner_bottom(spec["center"], rx_t, ry_t, Cx, Cy, span_t):
            elems.append(f'<text x="{x:.2f}" y="{y:.2f}" font-family="{fam}" '
                         f'font-size="{fs_t:.2f}" fill="{ink}" '
                         f'text-anchor="middle" dominant-baseline="central" '
                         f'transform="rotate({rot:.2f} {x:.2f} {y:.2f})">{ch}</text>')
        # 底部"发票专用章"横排
        if spec.get("bottom"):
            fb = 0.085 * Ry
            # y 在税号弧下方
            yb = Cy + Ry - bw - 0.035 * Ry
            elems.append(f'<text x="{Cx:.2f}" y="{yb:.2f}" font-family="{fam}" '
                         f'font-size="{fb:.2f}" fill="{ink}" '
                         f'text-anchor="middle" dominant-baseline="central">{spec["bottom"]}</text>')

    W_mm = g["W"] / PPM
    H_mm = g["H"] / PPM
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W_mm:.2f}mm" '
            f'height="{H_mm:.2f}mm" viewBox="0 0 {g["W"]} {g["H"]}">\n'
            + "\n".join(elems) + "\n</svg>")


def build_png(name):
    spec = SPECS[name]
    g = geom_px(spec)
    W, H = g["W"], g["H"]
    Cx, Cy = g["Cx"], g["Cy"]
    ink_rgb = tuple(int(spec["ink"][i:i + 2], 16) for i in (1, 3, 5))

    canvas = Image.new("RGBA", (W, H), (255, 255, 255, 255))
    d = ImageDraw.Draw(canvas)

    if spec["kind"] == "square":
        S = g["S"]; bw = spec["border_mm"] * PPM
        d.rectangle([Cx - S + bw / 2, Cy - S + bw / 2, Cx + S - bw / 2, Cy + S - bw / 2],
                    outline=ink_rgb, width=int(round(bw)))
        side = 2 * S
        fs_stamp = side * 0.30; fs_name = side * 0.36
        if spec.get("stamp"):
            _paste(canvas, spec["stamp"], Cx - side * 0.25, Cy, 0,
                   font_for("kai", fs_stamp), ink_rgb)
        xn = Cx + side * 0.25; step = fs_name * 1.05
        for i, ch in enumerate(spec["name"]):
            y = Cy + (i - (len(spec["name"]) - 1) / 2) * step
            _paste(canvas, ch, xn, y, 0, font_for("kai", fs_name), ink_rgb)

    elif spec["kind"] == "circle":
        L = _layout_circle(g, spec)
        Cx, Cy, R = L["Cx"], L["Cy"], L["R"]; bw = L["bw"]
        d.ellipse([Cx - (R - bw / 2), Cy - (R - bw / 2),
                   Cx + (R - bw / 2), Cy + (R - bw / 2)],
                  outline=ink_rgb, width=int(round(bw)))
        fnt = font_for("song", L["fs_name"])
        for ch, x, y, rot in arc_chars_outer(COMPANY, L["r_name_mid"], L["r_name_mid"],
                                             Cx, Cy, spec["name_span"]):
            _paste(canvas, ch, x, y, rot, fnt, ink_rgb)
        if spec.get("star"):
            r = L["r_star"]
            pts = []
            for i in range(10):
                ang = math.pi / 2 - i * math.pi / 5
                rad = r if i % 2 == 0 else r * 0.382
                pts.append((Cx + rad * math.cos(ang), Cy - rad * math.sin(ang)))
            d.polygon(pts, fill=ink_rgb)
        if spec.get("bottom_number"):
            for ch, x, y, rot in arc_chars_inner_bottom(spec["bottom_number"],
                                                        L["r_num_mid"], L["r_num_mid"],
                                                        Cx, Cy, spec["num_span"]):
                _paste(canvas, ch, x, y, rot,
                       font_for("song", L["fs_num"]), ink_rgb)

    elif spec["kind"] == "ellipse":
        Rx, Ry = g["Rx"], g["Ry"]; bw = spec["border_mm"] * PPM
        d.ellipse([Cx - (Rx - bw / 2), Cy - (Ry - bw / 2),
                   Cx + (Rx - bw / 2), Cy + (Ry - bw / 2)],
                  outline=ink_rgb, width=int(round(bw)))
        rx_name = Rx - bw - 0.038 * Rx
        ry_name = Ry - bw - 0.038 * Ry
        span_n = spec["name_span"]; n_name = len(COMPANY)
        arc_step = math.radians(span_n / (n_name - 1)) * ry_name
        fs_n = min(arc_step * 0.95, 0.15 * Rx)
        fs_n = max(fs_n, 0.06 * Rx)
        fnt_n = font_for("song", fs_n)
        for ch, x, y, rot in arc_chars_outer(COMPANY, rx_name, ry_name, Cx, Cy, span_n):
            _paste(canvas, ch, x, y, rot, fnt_n, ink_rgb)
        n_t = len(spec["center"]); span_t = spec["num_span"]
        arc_step_t = math.radians(span_t / (n_t - 1)) * ry_name
        fs_t = min(arc_step_t * 0.95, fs_n * 0.85)
        fs_t = max(fs_t, 0.045 * Rx)
        for ch, x, y, rot in arc_chars_inner_bottom(spec["center"], rx_name, ry_name, Cx, Cy, span_t):
            _paste(canvas, ch, x, y, rot, font_for("song", fs_t), ink_rgb)
        if spec.get("bottom"):
            fb = 0.085 * Ry
            yb = Cy + Ry - bw - 0.035 * Ry
            _paste(canvas, spec["bottom"], Cx, yb, 0, font_for("song", fb), ink_rgb)

    return canvas


def _paste(canvas, ch, x, y, rot_deg, fnt, ink):
    """把单字贴到 canvas 上，先旋转再粘贴。"""
    pad = max(20, int(fnt.size * 0.4))
    box = int(fnt.size + pad * 2)
    tmp = Image.new("RGBA", (box, box), (0, 0, 0, 0))
    ImageDraw.Draw(tmp).text((pad, pad), ch, font=fnt, fill=ink + (255,))
    if rot_deg:
        tmp = tmp.rotate(rot_deg, resample=Image.BICUBIC, expand=True)
    canvas.alpha_composite(tmp, dest=(int(round(x - tmp.width / 2)),
                                      int(round(y - tmp.height / 2))))


# ---------- 预览页 + 拼图 ----------

def preview_html():
    items = []
    W_set = set()
    for name in SPECS:
        svg = build_seal(name)
        svg_path = f"{OUT}/{name}_seal.svg"
        with open(svg_path, "w", encoding="utf-8") as f:
            f.write(svg)
        items.append((name, svg_path))
        W_set.add(items[-1][1])

    rows = []
    for name, _ in items:
        spec = SPECS[name]
        if spec["kind"] == "circle":
            ttl = f"{spec['D_mm']:.0f}mm 圆 / {spec.get('bottom_number') or '无编号'}"
        elif spec["kind"] == "ellipse":
            ttl = f"{spec['W_mm']:.0f}×{spec['H_mm']:.0f}mm 椭圆 / 税号底弧"
        else:
            ttl = f"{spec['S_mm']:.0f}mm 方 / 印+姓"
        rows.append((name, ttl))

    cards = "\n".join(
        f'<figure><object data="{p}" type="image/svg+xml"></object>'
        f'<figcaption><b>{n}</b><br><small>{t}</small></figcaption></figure>'
        for (n, t), (_, p) in zip(rows, items)
    )
    html = f"""<!doctype html><html><head><meta charset="utf-8"><title>印章 v11</title>
<style>
body{{font:14px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;background:#fafafa;
     padding:18px;color:#222}}
.grid{{display:grid;grid-template-columns:repeat(5,1fr);gap:18px}}
figure{{margin:0;background:#fff;border:1px solid #ddd;border-radius:8px;
        padding:14px;text-align:center;box-shadow:0 1px 3px #0001}}
figure object{{width:100%;height:280px}}
figcaption{{margin-top:10px;font-size:13px}}
small{{color:#666}}
</style></head><body><h2>印章 v11 — 紧凑环绕版式（参考原图）</h2>
<div class="grid">{cards}</div></body></html>"""
    with open(f"{OUT}/preview.html", "w", encoding="utf-8") as f:
        f.write(html)


def montage():
    pngs = [build_png(n) for n in SPECS]
    W = sum(im.width for im in pngs) + 40 * (len(pngs) - 1)
    H = max(im.height for im in pngs)
    bg = Image.new("RGBA", (W, H), (245, 245, 245, 255))
    x = 0
    for im in pngs:
        bg.paste(im, (x, 0))
        x += im.width + 40
    bg.convert("RGB").save(f"{OUT}/montage_v11.png", "PNG")


def main():
    preview_html()
    montage()
    # 顺带把 PNG 也存出来
    for n in SPECS:
        build_png(n).convert("RGB").save(f"{OUT}/{n}_seal.png", "PNG")
    print("Output:", OUT)
    print("Preview:", f"{OUT}/preview.html")


if __name__ == "__main__":
    main()
