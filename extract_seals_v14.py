# -*- coding: utf-8 -*-
"""印章 v14 —— 模板分层参数引擎（按 v12 财务章实测比例重排）。

依据：用户引用的 v12 财务章 SVG 实测径向比例 + 分层规范
  外框(粗) → 细环(0.853Rb) → 公司名 360°环(0.926Rb, 外环与细环之间)
  → 编号底弧(0.790Rb, 左→右) → 分隔环 c2(0.720Rb)
  → 专用章名 星下横排大字(0.552Rb, fs 最大, 若有)
  → 分隔环 c1(0.420Rb) → 五角星(0.3315Rb)
发票=椭圆: 名称上弧 + 税号中心 + 发票专用章下排
私章=方: 左「印」+ 右「李/范」竖排
所有半径 = 系数 × Rb(外环中径) → 任一直径自动适配。
"""
import os, math
import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont

OUT = "seals_v14"
os.makedirs(OUT, exist_ok=True)
PPM = 24.0
MARGIN_PX = 16
COMPANY = "信阳市羊山新区易雅熙世科技有限公司"
SONG = "C:/Windows/Fonts/STZHONGS.TTF"
KAI = "C:/Windows/Fonts/simkai.ttf"

SPECS = {
    "公章": dict(kind="circle", D_mm=42.0, border_mm=1.2, star=True,
                 bottom=None, bottom_number="4115090034121",
                 ink="#A93233"),
    "合同": dict(kind="circle", D_mm=42.0, border_mm=1.2, star=True,
                 bottom="合同专用章", bottom_number="4115090034123",
                 ink="#C03837"),
    "财务": dict(kind="circle", D_mm=38.0, border_mm=1.1, star=True,
                 bottom="财务专用章", bottom_number="4115090034122",
                 ink="#A93333"),
    "发票": dict(kind="ellipse", W_mm=40.0, H_mm=30.0, border_mm=1.0,
                 center="91411500MAEL6TU98U", bottom="发票专用章",
                 ink="#D23938"),
    "私章": dict(kind="square", S_mm=20.0, border_mm=1.0,
                 stamp="印", name="李范", ink="#BC0F11"),
}


def font(tag, size):
    try:
        return ImageFont.truetype(KAI if tag == "kai" else SONG, int(round(size)))
    except Exception:
        return ImageFont.load_default()


def geom(spec):
    g = {}
    if spec["kind"] == "circle":
        D = spec["D_mm"] * PPM
        g["W"] = g["H"] = int(round(D + 2 * MARGIN_PX))
        g["cx"] = g["cy"] = (g["W"] - 1) / 2
        g["R"] = D / 2
    elif spec["kind"] == "ellipse":
        Wp = spec["W_mm"] * PPM; Hp = spec["H_mm"] * PPM
        g["W"] = int(round(Wp + 2 * MARGIN_PX)); g["H"] = int(round(Hp + 2 * MARGIN_PX))
        g["cx"] = (g["W"] - 1) / 2; g["cy"] = (g["H"] - 1) / 2
        g["Rx"] = Wp / 2; g["Ry"] = Hp / 2
    else:
        S = spec["S_mm"] * PPM
        g["W"] = g["H"] = int(round(S + 2 * MARGIN_PX))
        g["cx"] = g["cy"] = (g["W"] - 1) / 2
        g["S"] = S / 2
    return g


def arc_chars(text, rmid, cx, cy, span_deg, center_deg=0.0, up_out=False):
    """center_deg=0顶/180底; up_out=True字形顶朝外(顶弧), False顶朝圆心(底弧正立读)。"""
    n = len(text)
    out = []
    if n == 1:
        th = math.radians(center_deg)
        return [(text, cx + rmid * math.sin(th), cy - rmid * math.cos(th), 0.0)]
    step = span_deg / (n - 1)
    for i, ch in enumerate(text):
        th = math.radians(center_deg - span_deg / 2 + step * i)
        x = cx + rmid * math.sin(th)
        y = cy - rmid * math.cos(th)
        if up_out:
            rot = math.degrees(math.atan2(math.sin(th), math.cos(th)))
        else:
            rot = math.degrees(math.atan2(-math.sin(th), math.cos(th)))
        out.append((ch, x, y, rot))
    return out


def star_pts(cx, cy, Rout):
    pts = []
    for i in range(10):
        ang = math.pi / 2 - i * math.pi / 5
        rad = Rout if i % 2 == 0 else Rout * 0.382
        pts.append((cx + rad * math.cos(ang), cy - rad * math.sin(ang)))
    return pts


def circle_layers(g, spec):
    """返回 dict: 各层半径/字号。均为像素。

    径向分带（自外向内），全部为 v12 财务章模板实测比例 × Rb(外环中径):
      公司名环    r = 0.926 Rb   fs = 0.118 Rb  (17 字 ~360° 环绕, 模板观感)
      细装饰环    r = 0.853 Rb   (模板 12px/440)
      编号底弧    r = 0.790 Rb   fs = 0.057 Rb  span 130°, 左→右阅读
      分隔环 c2   r = 0.720 Rb
      专用章名    r = 0.552 Rb   fs = 0.145 Rb  (横排大字, 若有)
      分隔环 c1   r = 0.420 Rb
      五角星      r = 0.3315 Rb
    字号策略(用户要求): 专用章名 > 公司名 > 编号。
    无专用章名(公章)时跳过该层文本; 分隔环保留形成层次观感。
    """
    R = g["R"]; cx, cy = g["cx"], g["cy"]
    bw = spec["border_mm"] * PPM
    Rb = R - bw * 0.5                          # 外环中径
    has_bot = bool(spec.get("bottom"))
    has_num = bool(spec.get("bottom_number"))
    L = dict(R=R, bw=bw, Rb=Rb, r_border=Rb)
    L["r_fine"] = 0.853 * Rb
    L["r_star"] = 0.3315 * Rb
    L["star_dy"] = 0.0
    L["c1"] = 0.420 * Rb
    L["c2"] = 0.720 * Rb
    L["fs_name"] = 0.1177 * Rb
    L["r_name"] = 0.926 * Rb
    L["name_span"] = 355.0                     # 模板 17 字 ~360° 环绕
    if has_num:
        L["fs_num"] = 0.0570 * Rb
        L["r_num"] = 0.790 * Rb
        L["num_span"] = 130.0
    else:
        L["fs_num"] = L["r_num"] = None
    if has_bot:
        L["fs_bot"] = 0.145 * Rb               # 最醒目
        L["r_bot"] = 0.552 * Rb                # 星下横排大字带
    else:
        L["fs_bot"] = L["r_bot"] = None
    return L


def build_svg(name):
    spec = SPECS[name]
    g = geom(spec)
    cx, cy = g["cx"], g["cy"]
    ink = spec["ink"]
    fam = "'KaiTi','STKaiti',serif" if name == "私章" else "'STZhongsong','SimSun',serif"
    e = [f'<rect x="0" y="0" width="{g["W"]}" height="{g["H"]}" fill="white"/>']
    f = "{:.2f}"

    if spec["kind"] == "circle":
        L = circle_layers(g, spec)
        R = L["R"]; Rb = L["Rb"]
        e.append(f'<circle cx="{f.format(cx)}" cy="{f.format(cy)}" r="{f.format(L["r_border"])}" '
                 f'fill="none" stroke="{ink}" stroke-width="{f.format(L["bw"])}"/>')
        e.append(f'<circle cx="{f.format(cx)}" cy="{f.format(cy)}" r="{f.format(L["r_fine"])}" '
                 f'fill="none" stroke="{ink}" stroke-width="{f.format(0.024*Rb)}"/>')
        # 分层分隔环 c1(星外)/c2(编号带外)
        for sr in (L["c1"], L["c2"]):
            e.append(f'<circle cx="{f.format(cx)}" cy="{f.format(cy)}" r="{f.format(sr)}" '
                     f'fill="none" stroke="{ink}" stroke-width="{f.format(max(1.4,0.0035*Rb))}"/>')
        # 公司名(360° 环绕, 位于外环与细环之间)
        for ch, x, y, rot in arc_chars(COMPANY, L["r_name"], cx, cy, L["name_span"], 0.0, True):
            e.append(f'<text x="{f.format(x)}" y="{f.format(y)}" font-family="{fam}" '
                     f'font-size="{f.format(L["fs_name"])}" fill="{ink}" '
                     f'text-anchor="middle" dominant-baseline="central" '
                     f'transform="rotate({f.format(rot)} {f.format(x)} {f.format(y)})">{ch}</text>')
        # 专用章名: 星下横排大字(若有) —— 用户要求最大、最醒目
        if spec.get("bottom"):
            yb = cy + L["r_bot"]
            e.append(f'<text x="{f.format(cx)}" y="{f.format(yb)}" font-family="{fam}" '
                     f'font-size="{f.format(L["fs_bot"])}" fill="{ink}" '
                     f'text-anchor="middle" dominant-baseline="central" '
                     f'letter-spacing="6">{spec["bottom"]}</text>')
        # 编码(底弧, 左→右阅读)
        if spec.get("bottom_number"):
            for ch, x, y, rot in arc_chars(spec["bottom_number"], L["r_num"], cx, cy, L["num_span"], 180.0, False):
                e.append(f'<text x="{f.format(x)}" y="{f.format(y)}" font-family="{fam}" '
                         f'font-size="{f.format(L["fs_num"])}" fill="{ink}" '
                         f'text-anchor="middle" dominant-baseline="central" '
                         f'transform="rotate({f.format(rot)} {f.format(x)} {f.format(y)})">{ch}</text>')
        # 五角星
        if spec.get("star"):
            d = "M " + " L ".join(f"{x:.2f},{y:.2f}" for x, y in star_pts(cx, cy + L["star_dy"], L["r_star"])) + " Z"
            e.append(f'<path d="{d}" fill="{ink}"/>')

    elif spec["kind"] == "ellipse":
        Rx, Ry = g["Rx"], g["Ry"]; bw = spec["border_mm"] * PPM
        e.append(f'<ellipse cx="{f.format(cx)}" cy="{f.format(cy)}" rx="{f.format(Rx-bw/2)}" ry="{f.format(Ry-bw/2)}" '
                 f'fill="none" stroke="{ink}" stroke-width="{f.format(bw)}"/>')
        rx_in = Rx - bw - 0.018 * Rx; ry_in = Ry - bw - 0.018 * Ry
        span_n = 165.0; n = len(COMPANY)
        fs_n = min((math.pi * ry_in) * (span_n / 180.0) / (n - 1) / 1.3, 0.16 * ry_in)
        for i, ch in enumerate(COMPANY):
            th = math.radians(-span_n / 2 + span_n * i / (n - 1))
            x = cx + rx_in * math.sin(th); y = cy - ry_in * math.cos(th)
            nx = math.sin(th) / rx_in; ny = -math.cos(th) / ry_in
            rot = math.degrees(math.atan2(nx, ny))
            e.append(f'<text x="{f.format(x)}" y="{f.format(y)}" font-family="{fam}" '
                     f'font-size="{f.format(fs_n)}" fill="{ink}" '
                     f'text-anchor="middle" dominant-baseline="central" '
                     f'transform="rotate({f.format(rot)} {f.format(x)} {f.format(y)})">{ch}</text>')
        fs_tax = min(0.09 * Ry, (rx_in * 2 * 0.94) / len(spec["center"]) * 0.80)
        e.append(f'<text x="{f.format(cx)}" y="{f.format(cy+0.04*Ry)}" font-family="{fam}" '
                 f'font-size="{f.format(fs_tax)}" fill="{ink}" '
                 f'text-anchor="middle" dominant-baseline="central" letter-spacing="1">{spec["center"]}</text>')
        fs_b = 0.115 * Ry
        e.append(f'<text x="{f.format(cx)}" y="{f.format(cy+Ry-bw-fs_b*0.5-0.01*Ry)}" font-family="{fam}" '
                 f'font-size="{f.format(fs_b)}" fill="{ink}" '
                 f'text-anchor="middle" dominant-baseline="central">{spec["bottom"]}</text>')

    elif spec["kind"] == "square":
        S = g["S"]; bw = spec["border_mm"] * PPM
        e.append(f'<rect x="{f.format(cx-S+bw/2)}" y="{f.format(cy-S+bw/2)}" '
                 f'width="{f.format(2*S-bw)}" height="{f.format(2*S-bw)}" '
                 f'fill="none" stroke="{ink}" stroke-width="{f.format(bw)}"/>')
        side = 2 * S
        if spec.get("stamp"):
            e.append(f'<text x="{f.format(cx-side*0.26)}" y="{f.format(cy)}" font-family="{fam}" '
                     f'font-size="{f.format(side*0.22)}" fill="{ink}" '
                     f'text-anchor="middle" dominant-baseline="central">{spec["stamp"]}</text>')
        nm = spec.get("name", ""); xn = cx + side * 0.26
        if len(nm) == 1:
            e.append(f'<text x="{f.format(xn)}" y="{f.format(cy)}" font-family="{fam}" '
                     f'font-size="{f.format(side*0.29*1.2)}" fill="{ink}" '
                     f'text-anchor="middle" dominant-baseline="central">{nm}</text>')
        else:
            step = side * 0.29 * 1.02
            for i, ch in enumerate(nm):
                e.append(f'<text x="{f.format(xn)}" y="{f.format(cy+(i-(len(nm)-1)/2)*step)}" '
                         f'font-family="{fam}" font-size="{f.format(side*0.29)}" fill="{ink}" '
                         f'text-anchor="middle" dominant-baseline="central">{ch}</text>')

    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{f.format(g["W"]/PPM)}mm" '
            f'height="{f.format(g["H"]/PPM)}mm" viewBox="0 0 {g["W"]} {g["H"]}">\n'
            + "\n".join(e) + "\n</svg>")


def _paste(cv, ch, x, y, rot, fnt, ink):
    pad = max(20, int(fnt.size * 0.4))
    box = int(fnt.size + pad * 2)
    tmp = Image.new("RGBA", (box, box), (0, 0, 0, 0))
    ImageDraw.Draw(tmp).text((pad, pad), ch, font=fnt, fill=ink + (255,))
    if rot:
        tmp = tmp.rotate(rot, resample=Image.BICUBIC, expand=True)
    cv.alpha_composite(tmp, (int(round(x - tmp.width / 2)), int(round(y - tmp.height / 2))))


def _paste_line(cv, s, x, y, fnt, ink):
    """整串文字居中合成（多字串：如 财务专用章 / 税号 / 发票专用章）。"""
    tmp = Image.new("RGBA", (cv.width, cv.height), (0, 0, 0, 0))
    d = ImageDraw.Draw(tmp)
    d.text((x, y), s, font=fnt, fill=ink + (255,), anchor="mm")
    cv.alpha_composite(tmp, (0, 0))


def build_png(name):
    spec = SPECS[name]
    g = geom(spec)
    W, H = g["W"], g["H"]
    cx, cy = g["cx"], g["cy"]
    ink = tuple(int(spec["ink"][i:i + 2], 16) for i in (1, 3, 5))
    cv = Image.new("RGBA", (W, H), (255, 255, 255, 255))
    d = ImageDraw.Draw(cv)

    if spec["kind"] == "circle":
        L = circle_layers(g, spec)
        Rb = L["Rb"]
        d.ellipse([cx - L["r_border"] - L["bw"]/2, cy - L["r_border"] - L["bw"]/2,
                   cx + L["r_border"] + L["bw"]/2, cy + L["r_border"] + L["bw"]/2],
                  outline=ink, width=int(round(L["bw"])))
        d.ellipse([cx - L["r_fine"], cy - L["r_fine"], cx + L["r_fine"], cy + L["r_fine"]],
                  outline=ink, width=max(1, int(round(0.024 * Rb))))
        for sr in (L["c1"], L["c2"]):
            d.ellipse([cx - sr, cy - sr, cx + sr, cy + sr], outline=ink,
                      width=max(1, int(round(max(1.4, 0.0035 * Rb)))))
        fnt = font("song", L["fs_name"])
        for ch, x, y, rot in arc_chars(COMPANY, L["r_name"], cx, cy, L["name_span"], 0.0, True):
            _paste(cv, ch, x, y, rot, fnt, ink)
        if spec.get("bottom"):
            _paste_line(cv, spec["bottom"], cx, cy + L["r_bot"], font("song", L["fs_bot"]), ink)
        if spec.get("bottom_number"):
            fnt = font("song", L["fs_num"])
            for ch, x, y, rot in arc_chars(spec["bottom_number"], L["r_num"], cx, cy, L["num_span"], 180.0, False):
                _paste(cv, ch, x, y, rot, fnt, ink)
        if spec.get("star"):
            d.polygon(star_pts(cx, cy + L["star_dy"], L["r_star"]), fill=ink)
    elif spec["kind"] == "ellipse":
        Rx, Ry = g["Rx"], g["Ry"]; bw = spec["border_mm"] * PPM
        d.ellipse([cx - Rx + bw/2, cy - Ry + bw/2, cx + Rx - bw/2, cy + Ry - bw/2],
                  outline=ink, width=int(round(bw)))
        rx_in = Rx - bw - 0.018 * Rx; ry_in = Ry - bw - 0.018 * Ry
        span_n = 165.0; n = len(COMPANY)
        fs_n = min((math.pi * ry_in) * (span_n / 180.0) / (n - 1) / 1.3, 0.16 * ry_in)
        fnt = font("song", fs_n)
        for i, ch in enumerate(COMPANY):
            th = math.radians(-span_n / 2 + span_n * i / (n - 1))
            x = cx + rx_in * math.sin(th); y = cy - ry_in * math.cos(th)
            nx = math.sin(th) / rx_in; ny = -math.cos(th) / ry_in
            _paste(cv, ch, x, y, math.degrees(math.atan2(nx, ny)), fnt, ink)
        fs_tax = min(0.09 * Ry, (rx_in * 2 * 0.94) / len(spec["center"]) * 0.80)
        _paste_line(cv, spec["center"], cx, cy + 0.04 * Ry, font("song", fs_tax), ink)
        fs_b = 0.115 * Ry
        _paste_line(cv, spec["bottom"], cx, cy + Ry - bw - fs_b * 0.5 - 0.01 * Ry,
                    font("song", fs_b), ink)
    elif spec["kind"] == "square":
        S = g["S"]; bw = spec["border_mm"] * PPM
        d.rectangle([cx - S + bw/2, cy - S + bw/2, cx + S - bw/2, cy + S - bw/2],
                    outline=ink, width=int(round(bw)))
        side = 2 * S
        if spec.get("stamp"):
            _paste(cv, spec["stamp"], cx - side * 0.26, cy, 0, font("kai", side * 0.22), ink)
        nm = spec.get("name", ""); xn = cx + side * 0.26
        if len(nm) == 1:
            _paste(cv, nm, xn, cy, 0, font("kai", side * 0.29 * 1.2), ink)
        else:
            step = side * 0.29 * 1.02
            fnt = font("kai", side * 0.29)
            for i, ch in enumerate(nm):
                _paste(cv, ch, xn, cy + (i - (len(nm) - 1) / 2) * step, 0, fnt, ink)
    return cv


def report():
    print(f"{'章':<5}{'D/mm':<6}{'Rb':<6}{'星R':<7}{'c1':<6}{'专名r/fs':<13}{'c2':<6}{'编码r/fs':<13}{'细环':<7}{'公司r/fs':<13}")
    for name, spec in SPECS.items():
        if spec["kind"] != "circle":
            continue
        g = geom(spec); L = circle_layers(g, spec); Rb = L["Rb"]
        nu = f'{L["r_num"]/Rb:.2f}/{L["fs_num"]:.0f}' if L.get("r_num") else "-"
        nm = f'{L["r_name"]/Rb:.2f}/{L["fs_name"]:.0f}'
        bt = f'{L["r_bot"]/Rb:.2f}/{L["fs_bot"]:.0f}' if L.get("r_bot") else "-"
        print(f"{name:<5}{spec['D_mm']:<6}{Rb:<6.0f}{L['r_star']/Rb:.2f}R  "
              f"{L['c1']/Rb:.2f}R  {bt:<13}{L['c2']/Rb:.2f}R  {nu:<13}"
              f"{L['r_fine']/Rb:.2f}R  {nm:<13}")


def main():
    report()
    for name in SPECS:
        open(f"{OUT}/{name}_seal.svg", "w", encoding="utf-8").write(build_svg(name))
        build_png(name).convert("RGB").save(f"{OUT}/{name}_seal.png", "PNG")
    items = [(n, f"{OUT}/{n}_seal.svg") for n in SPECS]
    cards = "\n".join(f'<figure><object data="{p}" type="image/svg+xml"></object>'
                      f'<figcaption><b>{n}</b></figcaption></figure>' for n, p in items)
    open(f"{OUT}/preview.html", "w", encoding="utf-8").write(
        f"""<!doctype html><html><head><meta charset="utf-8"><title>印章 v13</title>
<style>body{{font:14px/1.5 system-ui,sans-serif;background:#fafafa;padding:18px;color:#222}}
.grid{{display:grid;grid-template-columns:repeat(5,1fr);gap:18px}}
figure{{margin:0;background:#fff;border:1px solid #ddd;border-radius:8px;padding:14px;text-align:center}}
figure object{{width:100%;height:300px}}</style></head><body>
<h2>印章 v14 — 模板实测比例分层引擎</h2><div class="grid">{cards}</div></body></html>""")
    pngs = [build_png(n) for n in SPECS]
    W = sum(im.width for im in pngs) + 40 * (len(pngs) - 1)
    H = max(im.height for im in pngs)
    bg = Image.new("RGBA", (W, H), (245, 245, 245, 255))
    x = 0
    for im in pngs:
        bg.paste(im, (x, 0)); x += im.width + 40
    bg.convert("RGB").save(f"{OUT}/montage_v14.png", "PNG")
    print("Output:", OUT)


if __name__ == "__main__":
    main()
