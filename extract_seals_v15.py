# -*- coding: utf-8 -*-
"""印章 v15 —— 三环分层（按用户最新规范 + 原图参考）。

用户最新规范(本轮已确认):
  - 圆章专用章名称 = 最外圈, 5字+头尾各1空格 = 7槽全圈径向均匀
  - 编号环 = 13位+头尾各1空格 = 15槽全圈径向均匀
  - 公司名环 = 按圆环均匀排列(也按 头尾空格 + 全圈径向均匀, 17+2=19槽)
  - 公章无专用章名 -> 仅2文字环, 星略大
  - 字号: 专用章名 > 公司名 > 编号(用户明示)
  - 私章 = 左印(小) + 右李范(大, 竖排)
  - 发票 = 椭圆环均等排列(公司名上弧 + 税号中心 + 发票专用章下横排)

层间 c1/c2/c3 分隔细圆(用户原话:"分层使用圆来区分")。
所有半径为 Rb(外框中径) 的比例系数 -> 自动适配不同直径。
"""
import os, math
import numpy as np
from PIL import Image, ImageDraw, ImageFont

OUT = "seals_v15"
os.makedirs(OUT, exist_ok=True)
PPM = 24.0
MARGIN_PX = 16
COMPANY = "信阳市羊山新区易雅熙世科技有限公司"
SONG = "C:/Windows/Fonts/STZHONGS.TTF"
KAI = "C:/Windows/Fonts/simkai.ttf"

SPECS = {
    "公章": dict(kind="circle", D_mm=42.0, border_mm=1.2, star=True,
                 spec_name=None,
                 company=COMPANY, number="4115090034121",
                 ink="#A93233"),
    "合同": dict(kind="circle", D_mm=42.0, border_mm=1.2, star=True,
                 spec_name="合同专用章",
                 company=COMPANY, number="4115090034123",
                 ink="#C03837"),
    "财务": dict(kind="circle", D_mm=38.0, border_mm=1.1, star=True,
                 spec_name="财务专用章",
                 company=COMPANY, number="4115090034122",
                 ink="#A93333"),
    "发票": dict(kind="ellipse", W_mm=40.0, H_mm=30.0, border_mm=1.0,
                 name=COMPANY, tax="91411500MAEL6TU98U", bottom="发票专用章",
                 ink="#D23938"),
    "私章": dict(kind="square", S_mm=20.0, border_mm=1.0,
                 stamp="印", name="李范",
                 ink="#BC0F11"),
}


def font_(tag, size):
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


def ring_chars_full(text, r, cx, cy, head_space=1, tail_space=1, seam_deg=180.0):
    """在完整 360° 圆环上均匀分布 text + 头尾空格(头尾共 N_gap 个槽在 seam_deg 附近形成间隙)。
    N = len(text) + head_space + tail_space.  间隙居中于 seam_deg。
    返回 [(ch_or_None, x, y, rot_deg)] —— ch_or_None 表示该槽为空格(不渲染)。
    rot_deg 使字形"上方"指向圆外径向(顶位 th=0 时正立)。
    """
    n_text = len(text)
    n_gap = head_space + tail_space
    N = n_text + n_gap
    if N < 2:
        N = 2; n_gap = max(0, 2 - n_text)
    pitch = 360.0 / N
    out = []
    for i in range(N):
        th_deg = seam_deg + (i + 0.5 - N / 2.0) * pitch
        th = math.radians(th_deg)
        x = cx + r * math.sin(th)
        y = cy - r * math.cos(th)
        rot = math.degrees(th)  # 径向外法线
        if i < head_space or i >= N - tail_space:
            out.append((None, x, y, rot))  # 空格
        else:
            ch = text[i - head_space]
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
    """v15 三环分层布局参数。半径均为像素。
    由中心向外:
      star r_star -> c1 -> 编号环 r_num -> c2 -> 公司名环 r_name
      -> c3(若有 spec_name) -> 专用章名环 r_spec -> 边框 r_border = Rb
    字号: 专用章名 > 公司名 > 编号(用户明示)
    """
    R = g["R"]; bw = spec["border_mm"] * PPM
    Rb = R - bw * 0.5  # 外框中径
    has_spec = bool(spec.get("spec_name"))

    if has_spec:
        # 三文字环(财务/合同) —— 按比例分配径向带宽
        r_star = 0.235 * Rb
        c1 = 0.300 * Rb
        r_num = 0.345 * Rb          # 编号环中径
        c2 = 0.430 * Rb
        r_name = 0.530 * Rb         # 公司名环中径
        c3 = 0.660 * Rb
        r_spec = 0.755 * Rb         # 专用章名环中径(最外)
        fs_num = 0.078 * Rb
        fs_name = 0.118 * Rb
        fs_spec = 0.145 * Rb        # 最大
    else:
        # 两文字环(公章), 星略大, 公司名环占用更宽径向
        r_star = 0.280 * Rb
        c1 = 0.340 * Rb
        r_num = 0.420 * Rb
        c2 = 0.510 * Rb
        r_name = 0.670 * Rb
        c3 = None
        r_spec = None
        fs_num = 0.090 * Rb
        fs_name = 0.155 * Rb
        fs_spec = 0.0  # 占位, 不渲染

    return dict(
        R=R, Rb=Rb, bw=bw, r_border=Rb,
        r_star=r_star, star_dy=0.0,
        r_num=r_num, fs_num=fs_num,
        r_name=r_name, fs_name=fs_name,
        r_spec=r_spec, fs_spec=fs_spec,
        c1=c1, c2=c2, c3=c3,
    )


def ellipse_arc_even(text, Rx, Ry, cx, cy, span_deg=165.0, center_deg=0.0):
    """椭圆弧上按弧长均等分布 text(发票专用章公司名专用)。
    按累积弧长采样插值, 保证字间距弧长一致(而非角度一致)。"""
    n = len(text)
    if n == 1:
        th = math.radians(center_deg)
        x = cx + Rx * math.sin(th); y = cy - Ry * math.cos(th)
        nx = math.sin(th) / Rx; ny = -math.cos(th) / Ry
        rot = math.degrees(math.atan2(nx, ny))
        return [(text[0], x, y, rot)]
    start_th = math.radians(center_deg - span_deg / 2)
    end_th = math.radians(center_deg + span_deg / 2)
    ns = 1000
    ths = np.linspace(start_th, end_th, ns)
    ds = np.sqrt((Rx * np.cos(ths)) ** 2 + (Ry * np.sin(ths)) ** 2)
    cum = np.concatenate([[0], np.cumsum(ds)[:-1]])
    total = cum[-1] + ds[-1]
    out = []
    for i, ch in enumerate(text):
        target_s = (i + 0.5) / n * total
        idx = int(np.searchsorted(cum, target_s))
        idx = min(idx, ns - 1)
        th = ths[idx]
        x = cx + Rx * math.sin(th); y = cy - Ry * math.cos(th)
        nx = math.sin(th) / Rx; ny = -math.cos(th) / Ry
        rot = math.degrees(math.atan2(nx, ny))
        out.append((ch, x, y, rot))
    return out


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
        Rb = L["Rb"]
        # 外框
        e.append(f'<circle cx="{f.format(cx)}" cy="{f.format(cy)}" r="{f.format(L["r_border"])}" '
                 f'fill="none" stroke="{ink}" stroke-width="{f.format(L["bw"])}"/>')
        # 分隔细圆 c1/c2/c3
        sep_w = max(1.2, 0.003 * Rb)
        for sr_key in ("c1", "c2", "c3"):
            sr = L.get(sr_key)
            if sr:
                e.append(f'<circle cx="{f.format(cx)}" cy="{f.format(cy)}" r="{f.format(sr)}" '
                         f'fill="none" stroke="{ink}" stroke-width="{f.format(sep_w)}"/>')
        # 专用章名(最外文字环, 全圈径向均匀 + 头尾空格)
        if spec.get("spec_name"):
            for ch, x, y, rot in ring_chars_full(spec["spec_name"], L["r_spec"], cx, cy,
                                                 head_space=1, tail_space=1, seam_deg=180.0):
                if ch is None:
                    continue
                e.append(f'<text x="{f.format(x)}" y="{f.format(y)}" font-family="{fam}" '
                         f'font-size="{f.format(L["fs_spec"])}" fill="{ink}" '
                         f'text-anchor="middle" dominant-baseline="central" '
                         f'transform="rotate({f.format(rot)} {f.format(x)} {f.format(y)})">{ch}</text>')
        # 公司名(中文字环, 全圈径向均匀 + 头尾空格)
        for ch, x, y, rot in ring_chars_full(spec["company"], L["r_name"], cx, cy,
                                             head_space=1, tail_space=1, seam_deg=180.0):
            if ch is None:
                continue
            e.append(f'<text x="{f.format(x)}" y="{f.format(y)}" font-family="{fam}" '
                     f'font-size="{f.format(L["fs_name"])}" fill="{ink}" '
                     f'text-anchor="middle" dominant-baseline="central" '
                     f'transform="rotate({f.format(rot)} {f.format(x)} {f.format(y)})">{ch}</text>')
        # 编号环(最内文字环, 全圈径向均匀 + 头尾空格)
        for ch, x, y, rot in ring_chars_full(spec["number"], L["r_num"], cx, cy,
                                             head_space=1, tail_space=1, seam_deg=180.0):
            if ch is None:
                continue
            e.append(f'<text x="{f.format(x)}" y="{f.format(y)}" font-family="{fam}" '
                     f'font-size="{f.format(L["fs_num"])}" fill="{ink}" '
                     f'text-anchor="middle" dominant-baseline="central" '
                     f'transform="rotate({f.format(rot)} {f.format(x)} {f.format(y)})">{ch}</text>')
        # 五角星
        if spec.get("star"):
            d = "M " + " L ".join(f"{x:.2f},{y:.2f}" for x, y in star_pts(cx, cy + L["star_dy"], L["r_star"])) + " Z"
            e.append(f'<path d="{d}" fill="{ink}"/>')

    elif spec["kind"] == "ellipse":
        # 发票 = 椭圆 + 上弧公司名(按弧长均等) + 中部水平税号 + 下横排发票专用章
        Rx, Ry = g["Rx"], g["Ry"]; bw = spec["border_mm"] * PPM
        e.append(f'<ellipse cx="{f.format(cx)}" cy="{f.format(cy)}" rx="{f.format(Rx-bw/2)}" ry="{f.format(Ry-bw/2)}" '
                 f'fill="none" stroke="{ink}" stroke-width="{f.format(bw)}"/>')
        rx_in = Rx - bw - 0.018 * Rx; ry_in = Ry - bw - 0.018 * Ry
        for ch, x, y, rot in ellipse_arc_even(spec["name"], rx_in, ry_in, cx, cy,
                                              span_deg=165.0, center_deg=0.0):
            e.append(f'<text x="{f.format(x)}" y="{f.format(y)}" font-family="{fam}" '
                     f'font-size="{f.format(min(0.16*ry_in, 0.13*Rx))}" fill="{ink}" '
                     f'text-anchor="middle" dominant-baseline="central" '
                     f'transform="rotate({f.format(rot)} {f.format(x)} {f.format(y)})">{ch}</text>')
        # 税号(水平居中)
        fs_tax = min(0.10 * Ry, (rx_in * 2 * 0.93) / len(spec["tax"]) * 0.80)
        e.append(f'<text x="{f.format(cx)}" y="{f.format(cy+0.04*Ry)}" font-family="{fam}" '
                 f'font-size="{f.format(fs_tax)}" fill="{ink}" '
                 f'text-anchor="middle" dominant-baseline="central" letter-spacing="1">{spec["tax"]}</text>')
        # 发票专用章(下横排)
        fs_b = 0.13 * Ry
        e.append(f'<text x="{f.format(cx)}" y="{f.format(cy+Ry-bw-fs_b*0.5-0.01*Ry)}" font-family="{fam}" '
                 f'font-size="{f.format(fs_b)}" fill="{ink}" '
                 f'text-anchor="middle" dominant-baseline="central">{spec["bottom"]}</text>')

    elif spec["kind"] == "square":
        # 私章 = 方 + 左印(小, 楷体) + 右李范(大, 楷体, 上下竖排)
        S = g["S"]; bw = spec["border_mm"] * PPM
        e.append(f'<rect x="{f.format(cx-S+bw/2)}" y="{f.format(cy-S+bw/2)}" '
                 f'width="{f.format(2*S-bw)}" height="{f.format(2*S-bw)}" '
                 f'fill="none" stroke="{ink}" stroke-width="{f.format(bw)}"/>')
        side = 2 * S
        # 左印(小, 居左上)
        if spec.get("stamp"):
            xs = cx - side * 0.26
            ys = cy - side * 0.06
            e.append(f'<text x="{f.format(xs)}" y="{f.format(ys)}" font-family="{fam}" '
                     f'font-size="{f.format(side*0.22)}" fill="{ink}" '
                     f'text-anchor="middle" dominant-baseline="central">{spec["stamp"]}</text>')
        # 右李范(大, 上下竖排居中)
        nm = spec.get("name", "")
        if nm:
            xn = cx + side * 0.22
            fs_n = side * 0.30
            step = fs_n * 1.15
            for i, ch in enumerate(nm):
                yn = cy + (i - (len(nm) - 1) / 2) * step
                e.append(f'<text x="{f.format(xn)}" y="{f.format(yn)}" font-family="{fam}" '
                         f'font-size="{f.format(fs_n)}" fill="{ink}" '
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
        sep_w = max(1, int(round(max(1.2, 0.003 * Rb))))
        for sr_key in ("c1", "c2", "c3"):
            sr = L.get(sr_key)
            if sr:
                d.ellipse([cx - sr, cy - sr, cx + sr, cy + sr], outline=ink, width=sep_w)
        if spec.get("spec_name"):
            fnt = font_("song", L["fs_spec"])
            for ch, x, y, rot in ring_chars_full(spec["spec_name"], L["r_spec"], cx, cy,
                                                 head_space=1, tail_space=1, seam_deg=180.0):
                if ch is None:
                    continue
                _paste(cv, ch, x, y, rot, fnt, ink)
        fnt = font_("song", L["fs_name"])
        for ch, x, y, rot in ring_chars_full(spec["company"], L["r_name"], cx, cy,
                                             head_space=1, tail_space=1, seam_deg=180.0):
            if ch is None:
                continue
            _paste(cv, ch, x, y, rot, fnt, ink)
        fnt = font_("song", L["fs_num"])
        for ch, x, y, rot in ring_chars_full(spec["number"], L["r_num"], cx, cy,
                                             head_space=1, tail_space=1, seam_deg=180.0):
            if ch is None:
                continue
            _paste(cv, ch, x, y, rot, fnt, ink)
        if spec.get("star"):
            d.polygon(star_pts(cx, cy + L["star_dy"], L["r_star"]), fill=ink)

    elif spec["kind"] == "ellipse":
        Rx, Ry = g["Rx"], g["Ry"]; bw = spec["border_mm"] * PPM
        d.ellipse([cx - Rx + bw/2, cy - Ry + bw/2, cx + Rx - bw/2, cy + Ry - bw/2],
                  outline=ink, width=int(round(bw)))
        rx_in = Rx - bw - 0.018 * Rx; ry_in = Ry - bw - 0.018 * Ry
        for ch, x, y, rot in ellipse_arc_even(spec["name"], rx_in, ry_in, cx, cy,
                                              span_deg=165.0, center_deg=0.0):
            _paste(cv, ch, x, y, rot, font_("song", min(0.16*ry_in, 0.13*Rx)), ink)
        fs_tax = min(0.10 * Ry, (rx_in * 2 * 0.93) / len(spec["tax"]) * 0.80)
        _paste_line(cv, spec["tax"], cx, cy + 0.04 * Ry, font_("song", fs_tax), ink)
        fs_b = 0.13 * Ry
        _paste_line(cv, spec["bottom"], cx, cy + Ry - bw - fs_b * 0.5 - 0.01 * Ry,
                    font_("song", fs_b), ink)

    elif spec["kind"] == "square":
        S = g["S"]; bw = spec["border_mm"] * PPM
        d.rectangle([cx - S + bw/2, cy - S + bw/2, cx + S - bw/2, cy + S - bw/2],
                    outline=ink, width=int(round(bw)))
        side = 2 * S
        if spec.get("stamp"):
            _paste(cv, spec["stamp"], cx - side * 0.26, cy - side * 0.06, 0,
                   font_("kai", side * 0.22), ink)
        nm = spec.get("name", "")
        if nm:
            xn = cx + side * 0.22
            fs_n = side * 0.30
            step = fs_n * 1.15
            fnt = font_("kai", fs_n)
            for i, ch in enumerate(nm):
                yn = cy + (i - (len(nm) - 1) / 2) * step
                _paste(cv, ch, xn, yn, 0, fnt, ink)
    return cv


def report():
    print(f"{'章':<5}{'D/mm':<7}{'Rb':<6}{'星R':<7}{'c1':<6}{'编号r/fs':<13}{'c2':<6}{'公司r/fs':<14}{'c3':<6}{'专名r/fs':<13}")
    for name, spec in SPECS.items():
        if spec["kind"] != "circle":
            continue
        g = geom(spec); L = circle_layers(g, spec); Rb = L["Rb"]
        nu = f'{L["r_num"]/Rb:.2f}/{L["fs_num"]:.0f}'
        nm = f'{L["r_name"]/Rb:.2f}/{L["fs_name"]:.0f}'
        bt = f'{L["r_spec"]/Rb:.2f}/{L["fs_spec"]:.0f}' if L.get("r_spec") else "-"
        c3s = f'{L["c3"]/Rb:.2f}' if L.get("c3") else "-"
        print(f"{name:<5}{spec['D_mm']:<7}{Rb:<6.0f}{L['r_star']/Rb:.2f}R  "
              f"{L['c1']/Rb:.2f}R  {nu:<13}{L['c2']/Rb:.2f}R  {nm:<14}"
              f"{c3s:<6}{bt:<13}")


def main():
    report()
    for name in SPECS:
        open(f"{OUT}/{name}_seal.svg", "w", encoding="utf-8").write(build_svg(name))
        build_png(name).convert("RGB").save(f"{OUT}/{name}_seal.png", "PNG")
    items = [(n, f"{OUT}/{n}_seal.svg") for n in SPECS]
    cards = "\n".join(f'<figure><object data="{p}" type="image/svg+xml"></object>'
                      f'<figcaption><b>{n}</b></figcaption></figure>' for n, p in items)
    open(f"{OUT}/preview.html", "w", encoding="utf-8").write(
        f"""<!doctype html><html><head><meta charset="utf-8"><title>印章 v15</title>
<style>body{{font:14px/1.5 system-ui,sans-serif;background:#fafafa;padding:18px;color:#222}}
.grid{{display:grid;grid-template-columns:repeat(5,1fr);gap:18px}}
figure{{margin:0;background:#fff;border:1px solid #ddd;border-radius:8px;padding:14px;text-align:center}}
figure object{{width:100%;height:300px}}</style></head><body>
<h2>印章 v15 — 三环分层（专用章名最外+编号/公司名按圆环均匀+头尾空格）</h2><div class="grid">{cards}</div></body></html>""")
    pngs = [build_png(n) for n in SPECS]
    W = sum(im.width for im in pngs) + 40 * (len(pngs) - 1)
    H = max(im.height for im in pngs)
    bg = Image.new("RGBA", (W, H), (245, 245, 245, 255))
    x = 0
    for im in pngs:
        bg.paste(im, (x, 0)); x += im.width + 40
    bg.convert("RGB").save(f"{OUT}/montage_v15.png", "PNG")
    print("Output:", OUT)


if __name__ == "__main__":
    main()