"""印章 v12 —— 直接读 default.jpg 后的精确重建。

按原图实际版式（非猜测）：
  1. 圆章 (公章/合同/财务)：【双层圆环】 + 【公司名 360° 全周环绕】+ 【五角星居中】+ 【13 位备案号底弧】
  2. 椭圆章 (发票)：单层椭圆 + 上弧公司名 + 中部水平 18 位税号 + 底部"发票专用章"
  3. 私章：方 + 【印 + 李 + 范 三字横排】（原图实况，非上下）

设计要点：
  - 圆章边框 bw_outer=1.5mm, bw_inner=0.5mm, white_gap=2.0mm, 文字在 white_gap 环上
  - 公司名 360° 环绕，span=355° 留 5° 顶部小缝（公司名业内常见做法），字号按弧长算
  - 编号底弧 130° 13 位（左→右阅读，已修正）
  - 五角星 0.32R 标准
  - 椭圆章名 span=180°（仅上半椭圆弧）
  - 税号水平居中（非弧）
  - 私章横排三字等大
"""
import os, math, sys
import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

OUT = "seals_v12"
os.makedirs(OUT, exist_ok=True)

PPM = 24                          # px / mm
MARGIN_PX = 16                    # 画布外留白

COMPANY = "信阳市羊山新区易雅熙世科技有限公司"
SONG = "C:/Windows/Fonts/STZHONGS.TTF"
KAI = "C:/Windows/Fonts/simkai.ttf"

# 五章规格
SPECS = {
    "公章": dict(
        kind="circle", D_mm=42.0,
        outer_bw_mm=1.5, inner_bw_mm=0.5, gap_mm=2.0,  # 双层圈
        star=True, name_span=355, num_span=130,
        bottom_number="4115090034121", ink="#A93233"),
    "合同": dict(
        kind="circle", D_mm=42.0,
        outer_bw_mm=1.5, inner_bw_mm=0.5, gap_mm=2.0,
        star=True, name_span=355, num_span=130,
        bottom_number="4115090034123", ink="#C03837"),
    "财务": dict(
        kind="circle", D_mm=38.0,
        outer_bw_mm=1.3, inner_bw_mm=0.5, gap_mm=1.8,
        star=True, name_span=355, num_span=130,
        bottom_number="4115090034122", ink="#A93333"),
    "发票": dict(
        kind="ellipse", W_mm=40.0, H_mm=30.0, border_mm=1.0, star=False,
        name_span=180,                                  # 仅上半弧
        bottom="发票专用章",
        center="91411500MAEL6TU98U", ink="#D23938"),
    "私章": dict(
        kind="square", S_mm=20.0, border_mm=1.0,
        name_line="印李范",                              # ★ 横排三字
        ink="#BC0F11"),
}


# ---------- 工具函数 ----------

def font_for(name, size):
    return ImageFont.truetype(KAI if name == "kai" else SONG, size)


def arc_chars_360(text, Rx, Ry, Cx, Cy, span_deg, start_deg=0.0):
    """360°环绕布字。th 从 start 起顺时针覆盖 span_deg。
    字形上方朝外法线（径向向外）。"""
    n = len(text)
    if n == 1:
        return [(text[0], Cx + Rx * math.sin(math.radians(start_deg)),
                 Cy - Ry * math.cos(math.radians(start_deg)), start_deg)]
    out = []
    step = span_deg / (n - 1)
    for i, ch in enumerate(text):
        th = math.radians(start_deg - span_deg / 2 + step * i)
        x = Cx + Rx * math.sin(th)
        y = Cy - Ry * math.cos(th)
        # 字形上方 = 径向外法线方向
        rot = math.degrees(math.atan2(math.sin(th) / Rx, math.cos(th) / Ry))
        out.append((ch, x, y, rot))
    return out


def arc_chars_outer(text, Rx, Ry, Cx, Cy, span_deg):
    """顶外弧布字，字形上方朝外。start_deg=0（顶）。"""
    return arc_chars_360(text, Rx, Ry, Cx, Cy, span_deg, start_deg=0.0)


def arc_chars_inner_bottom(text, Rx, Ry, Cx, Cy, span_deg):
    """底弧布字，字形上方朝圆心。i=0 在 7 点位 → i=last 在 5 点位（左→右阅读）。"""
    n = len(text)
    if n == 1:
        return [(text[0], Cx, Cy + Ry, 0.0)]
    out = []
    step = span_deg / (n - 1)
    for i, ch in enumerate(text):
        th = math.radians(180 + span_deg / 2 - step * i)
        x = Cx + Rx * math.sin(th)
        y = Cy - Ry * math.cos(th)
        nx = math.sin(th) / Rx; ny = -math.cos(th) / Ry
        rot = math.degrees(math.atan2(-nx, ny))
        out.append((ch, x, y, rot))
    return out


def star_path(Cx, Cy, Rout, fill="#A93233"):
    """5 角星（顶点朝上）。"""
    R_in = Rout * 0.382
    pts = []
    for i in range(10):
        ang = math.pi / 2 - i * math.pi / 5
        rad = Rout if i % 2 == 0 else R_in
        pts.append((Cx + rad * math.cos(ang), Cy - rad * math.sin(ang)))
    d = "M " + " L ".join(f"{x:.2f},{y:.2f}" for x, y in pts) + " Z"
    return f'<path d="{d}" fill="{fill}"/>'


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


def _layout_circle(g, spec):
    """圆章布局：双层圈 + 360°公司名 + 星 + 底弧编号。"""
    Cx, Cy, R = g["Cx"], g["Cy"], g["Rx"]
    bw_out = spec["outer_bw_mm"] * PPM
    bw_in = spec["inner_bw_mm"] * PPM
    gap = spec["gap_mm"] * PPM

    R_outer = R - bw_out / 2                        # 外圈中线
    R_inner = R - bw_out - gap - bw_in / 2          # 内圈中线

    # 文字环 = 双圈之间的中线
    R_text_mid = (R_outer + R_inner) / 2
    # 名环带宽 = (R_outer - R_inner) / 2
    R_band = (R_outer - R_inner) / 2

    # 公司名 360°：字号按弧长算
    span = spec["name_span"]
    n_name = len(COMPANY)
    arc_step = math.radians(span / (n_name - 1)) * R_text_mid
    fs_name = min(arc_step * 0.92, R_band * 1.6)        # 不超环带太满
    fs_name = max(fs_name, R_band * 0.7)                 # 下限
    h_name = fs_name * 0.95
    R_name_mid = R_text_mid                              # 名环中线

    # 编号：内圈之内
    gap_n = 0.020 * R
    r_num_outer = R_inner - bw_in / 2 - gap_n
    h_num = 0.055 * R
    R_num_mid = r_num_outer - h_num / 2

    # 星：标准 0.32R（GA 14/42）
    r_star = 0.32 * R

    return dict(
        Cx=Cx, Cy=Cy, R=R,
        R_outer=R_outer, R_inner=R_inner, R_text_mid=R_text_mid,
        bw_out=bw_out, bw_in=bw_in,
        fs_name=fs_name, h_name=h_name, R_name_mid=R_name_mid,
        h_num=h_num, R_num_mid=R_num_mid,
        r_star=r_star,
    )


def _layout_ellipse(g, spec):
    Cx, Cy, Rx, Ry = g["Cx"], g["Cy"], g["Rx"], g["Ry"]
    bw = spec["border_mm"] * PPM
    # 椭圆内缘
    rx_in = Rx - bw / 2 - 0.035 * Rx
    ry_in = Ry - bw / 2 - 0.035 * Ry
    # 公司名 span=180°（仅上半）
    span_n = spec["name_span"]
    n_name = len(COMPANY)
    arc_step = math.radians(span_n / (n_name - 1)) * ry_in
    fs_n = min(arc_step * 0.95, 0.14 * Rx)
    fs_n = max(fs_n, 0.05 * Rx)
    # 税号水平行位置
    taxid_y = Cy + 0.05 * Ry
    fs_taxid = min(0.062 * Rx, 28)
    fs_taxid = max(fs_taxid, 0.045 * Rx)
    # 发票专用章横排位置
    fb = 0.085 * Ry
    yb = Cy + Ry - bw - 0.040 * Ry
    return dict(
        Cx=Cx, Cy=Cy, Rx=Rx, Ry=Ry, bw=bw,
        rx_in=rx_in, ry_in=ry_in, fs_n=fs_n,
        taxid_y=taxid_y, fs_taxid=fs_taxid,
        yb=yb, fb=fb,
    )


# ---------- SVG 构建 ----------

def build_svg(name):
    spec = SPECS[name]
    g = geom_px(spec)
    Cx, Cy = g["Cx"], g["Cy"]
    ink = spec["ink"]
    fam = "'KaiTi','STKaiti','Kaiti SC',serif" if name == "私章" else \
          "'STZhongsong','SimSun','STSong','Songti SC',serif"
    elems = []
    elems.append(f'<rect x="0" y="0" width="{g["W"]}" height="{g["H"]}" fill="white"/>')

    if spec["kind"] == "circle":
        L = _layout_circle(g, spec)
        R_outer, R_inner = L["R_outer"], L["R_inner"]
        bw_out, bw_in = L["bw_out"], L["bw_in"]
        # 双层圆环
        elems.append(f'<circle cx="{Cx:.2f}" cy="{Cy:.2f}" r="{R_outer:.2f}" '
                     f'fill="none" stroke="{ink}" stroke-width="{bw_out:.2f}"/>')
        elems.append(f'<circle cx="{Cx:.2f}" cy="{Cy:.2f}" r="{R_inner:.2f}" '
                     f'fill="none" stroke="{ink}" stroke-width="{bw_in:.2f}"/>')
        # 公司名 360° 环绕
        for ch, x, y, rot in arc_chars_360(COMPANY, L["R_name_mid"], L["R_name_mid"],
                                           Cx, Cy, spec["name_span"]):
            elems.append(f'<text x="{x:.2f}" y="{y:.2f}" font-family="{fam}" '
                         f'font-size="{L["fs_name"]:.2f}" fill="{ink}" '
                         f'text-anchor="middle" dominant-baseline="central" '
                         f'transform="rotate({rot:.2f} {x:.2f} {y:.2f})">{ch}</text>')
        # 五角星
        if spec.get("star"):
            elems.append(star_path(Cx, Cy, L["r_star"], ink))
        # 编号（底弧）
        if spec.get("bottom_number"):
            for ch, x, y, rot in arc_chars_inner_bottom(spec["bottom_number"],
                                                        L["R_num_mid"], L["R_num_mid"],
                                                        Cx, Cy, spec["num_span"]):
                elems.append(f'<text x="{x:.2f}" y="{y:.2f}" font-family="{fam}" '
                             f'font-size="{L["h_num"]:.2f}" fill="{ink}" '
                             f'text-anchor="middle" dominant-baseline="central" '
                             f'transform="rotate({rot:.2f} {x:.2f} {y:.2f})">{ch}</text>')

    elif spec["kind"] == "ellipse":
        L = _layout_ellipse(g, spec)
        Rx, Ry, bw = L["Rx"], L["Ry"], L["bw"]
        # 椭圆单层边框
        elems.append(f'<ellipse cx="{Cx:.2f}" cy="{Cy:.2f}" rx="{Rx - bw/2:.2f}" ry="{Ry - bw/2:.2f}" '
                     f'fill="none" stroke="{ink}" stroke-width="{bw:.2f}"/>')
        # 公司名 上半椭圆弧（180° 顶弧）
        for ch, x, y, rot in arc_chars_outer(COMPANY, L["rx_in"], L["ry_in"], Cx, Cy, spec["name_span"]):
            elems.append(f'<text x="{x:.2f}" y="{y:.2f}" font-family="{fam}" '
                         f'font-size="{L["fs_n"]:.2f}" fill="{ink}" '
                         f'text-anchor="middle" dominant-baseline="central" '
                         f'transform="rotate({rot:.2f} {x:.2f} {y:.2f})">{ch}</text>')
        # 税号（水平行，居中）
        elems.append(f'<text x="{Cx:.2f}" y="{L["taxid_y"]:.2f}" font-family="{fam}" '
                     f'font-size="{L["fs_taxid"]:.2f}" fill="{ink}" '
                     f'text-anchor="middle" dominant-baseline="central" '
                     f'letter-spacing="1">{spec["center"]}</text>')
        # 发票专用章（底部横排）
        if spec.get("bottom"):
            elems.append(f'<text x="{Cx:.2f}" y="{L["yb"]:.2f}" font-family="{fam}" '
                         f'font-size="{L["fb"]:.2f}" fill="{ink}" '
                         f'text-anchor="middle" dominant-baseline="central">{spec["bottom"]}</text>')

    elif spec["kind"] == "square":
        S = g["S"]; bw = spec["border_mm"] * PPM
        elems.append(f'<rect x="{Cx - S + bw/2:.2f}" y="{Cy - S + bw/2:.2f}" '
                     f'width="{2*S - bw:.2f}" height="{2*S - bw:.2f}" '
                     f'fill="none" stroke="{ink}" stroke-width="{bw:.2f}"/>')
        # ★ 私章：印 + 李 + 范 三字横排（按原图）
        nm = spec["name_line"]
        side = 2 * S
        fs = side * 0.30           # 三字统一字号
        # 测量三字总宽 → 居中
        fnt = font_for("kai", fs)
        total_w = sum(fnt.getbbox(c)[2] - fnt.getbbox(c)[0] + fs * 0.10 for c in nm)
        x0 = Cx - total_w / 2
        for ch in nm:
            w = fnt.getbbox(ch)[2] - fnt.getbbox(ch)[0]
            elems.append(f'<text x="{x0 + w/2:.2f}" y="{Cy:.2f}" font-family="{fam}" '
                         f'font-size="{fs:.2f}" fill="{ink}" '
                         f'text-anchor="middle" dominant-baseline="central">{ch}</text>')
            x0 += w + fs * 0.10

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

    if spec["kind"] == "circle":
        L = _layout_circle(g, spec)
        # 双层圆环
        d.ellipse([Cx - L["R_outer"] - L["bw_out"] / 2, Cy - L["R_outer"] - L["bw_out"] / 2,
                   Cx + L["R_outer"] + L["bw_out"] / 2, Cy + L["R_outer"] + L["bw_out"] / 2],
                  outline=ink_rgb, width=int(round(L["bw_out"])))
        d.ellipse([Cx - L["R_inner"] - L["bw_in"] / 2, Cy - L["R_inner"] - L["bw_in"] / 2,
                   Cx + L["R_inner"] + L["bw_in"] / 2, Cy + L["R_inner"] + L["bw_in"] / 2],
                  outline=ink_rgb, width=int(round(L["bw_in"])))
        # 公司名
        fnt = font_for("song", L["fs_name"])
        for ch, x, y, rot in arc_chars_360(COMPANY, L["R_name_mid"], L["R_name_mid"],
                                           Cx, Cy, spec["name_span"]):
            _paste(canvas, ch, x, y, rot, fnt, ink_rgb)
        # 星
        if spec.get("star"):
            r = L["r_star"]
            pts = []
            for i in range(10):
                ang = math.pi / 2 - i * math.pi / 5
                rad = r if i % 2 == 0 else r * 0.382
                pts.append((Cx + rad * math.cos(ang), Cy - rad * math.sin(ang)))
            d.polygon(pts, fill=ink_rgb)
        # 编号
        if spec.get("bottom_number"):
            for ch, x, y, rot in arc_chars_inner_bottom(spec["bottom_number"],
                                                        L["R_num_mid"], L["R_num_mid"],
                                                        Cx, Cy, spec["num_span"]):
                _paste(canvas, ch, x, y, rot, font_for("song", L["h_num"]), ink_rgb)

    elif spec["kind"] == "ellipse":
        L = _layout_ellipse(g, spec)
        Rx, Ry, bw = L["Rx"], L["Ry"], L["bw"]
        d.ellipse([Cx - Rx + bw / 2, Cy - Ry + bw / 2,
                   Cx + Rx - bw / 2, Cy + Ry - bw / 2],
                  outline=ink_rgb, width=int(round(bw)))
        fnt = font_for("song", L["fs_n"])
        for ch, x, y, rot in arc_chars_outer(COMPANY, L["rx_in"], L["ry_in"], Cx, Cy, spec["name_span"]):
            _paste(canvas, ch, x, y, rot, fnt, ink_rgb)
        # 税号（水平）
        _paste(canvas, spec["center"], Cx, L["taxid_y"], 0, font_for("song", L["fs_taxid"]), ink_rgb)
        # 发票专用章
        if spec.get("bottom"):
            _paste(canvas, spec["bottom"], Cx, L["yb"], 0, font_for("song", L["fb"]), ink_rgb)

    elif spec["kind"] == "square":
        S = g["S"]; bw = spec["border_mm"] * PPM
        d.rectangle([Cx - S + bw / 2, Cy - S + bw / 2, Cx + S - bw / 2, Cy + S - bw / 2],
                    outline=ink_rgb, width=int(round(bw)))
        nm = spec["name_line"]; side = 2 * S
        fs = side * 0.30
        fnt = font_for("kai", fs)
        total_w = sum(fnt.getbbox(c)[2] - fnt.getbbox(c)[0] + fs * 0.10 for c in nm)
        x0 = Cx - total_w / 2
        for ch in nm:
            w = fnt.getbbox(ch)[2] - fnt.getbbox(ch)[0]
            _paste(canvas, ch, x0 + w / 2, Cy, 0, fnt, ink_rgb)
            x0 += w + fs * 0.10

    return canvas


def _paste(canvas, ch, x, y, rot_deg, fnt, ink):
    pad = max(20, int(fnt.size * 0.4))
    box = int(fnt.size + pad * 2)
    tmp = Image.new("RGBA", (box, box), (0, 0, 0, 0))
    ImageDraw.Draw(tmp).text((pad, pad), ch, font=fnt, fill=ink + (255,))
    if rot_deg:
        tmp = tmp.rotate(rot_deg, resample=Image.BICUBIC, expand=True)
    canvas.alpha_composite(tmp, dest=(int(round(x - tmp.width / 2)),
                                      int(round(y - tmp.height / 2))))


# ---------- 预览 / 拼图 ----------

def preview_html():
    items = []
    for name in SPECS:
        svg = build_svg(name)
        with open(f"{OUT}/{name}_seal.svg", "w", encoding="utf-8") as f:
            f.write(svg)
        items.append((name, f"{OUT}/{name}_seal.svg"))

    cards = "\n".join(
        f'<figure><object data="{p}" type="image/svg+xml"></object>'
        f'<figcaption><b>{n}</b></figcaption></figure>'
        for n, p in items
    )
    html = f"""<!doctype html><html><head><meta charset="utf-8"><title>印章 v12</title>
<style>
body{{font:14px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;background:#fafafa;
     padding:18px;color:#222}}
.grid{{display:grid;grid-template-columns:repeat(5,1fr);gap:18px}}
figure{{margin:0;background:#fff;border:1px solid #ddd;border-radius:8px;
        padding:14px;text-align:center;box-shadow:0 1px 3px #0001}}
figure object{{width:100%;height:280px}}
</style></head><body><h2>印章 v12 — 直接读 default.jpg 后的精确版式</h2>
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
    bg.convert("RGB").save(f"{OUT}/montage_v12.png", "PNG")


def main():
    preview_html()
    montage()
    for n in SPECS:
        build_png(n).convert("RGB").save(f"{OUT}/{n}_seal.png", "PNG")
    print("Output:", OUT)


if __name__ == "__main__":
    main()
