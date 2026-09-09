# -*- coding: utf-8 -*-
"""印章 v16 —— 三环分层统一版（圆章 + 椭圆发票章同一分层规范）。

用户最新规范(本轮确认):
  - 发票章按与圆章相同的三层规则: 专用章名最外圈 -> 公司名中圈 -> 税号内圈,
    椭圆环全周按弧长均等排列, 头尾各 1 空格, 层间分隔细椭圆。
  - 四个章(公章/合同/财务/发票)文字整体放大一号, 更美观。
  - 圆章沿用 v15: 专用章名(若有)最外圈, 公司名中圈, 编号内圈, 头尾空格+全圈径向均匀
  - 字号策略: 专用章名 > 公司名 > 编号/税号
  - 私章 = 左印(小) + 右李范(大, 竖排)

层间 c1/c2/c3(圆章) / 分隔椭圆(发票) —— 用户原话"分层使用圆来区分"。
圆章半径为 Rb(外框中径) 的比例系数; 发票章半径为 ry_in(内缘短半轴) 的比例系数。
"""
import os, math
import numpy as np
from PIL import Image, ImageDraw, ImageFont

OUT = "seals_v16"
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


def ellipse_ring_full(text, Rx, Ry, cx, cy, head_space=1, tail_space=1, seam_deg=180.0):
    """发票专用章专用: 在完整 360° 椭圆环上按「弧长」均等分布 text + 头尾空格。
    槽位角度公式与 ring_chars_full 完全一致(seam 间隙位置一致), 仅把圆上的等角
    位置换成椭圆上的等弧长位置(累积弧长插值), 保证字间距弧长一致而非角度一致。
    返回 [(ch_or_None, x, y, rot_deg)]; rot 与圆环同约定(字形上方沿角向旋转)。
    """
    n_text = len(text)
    n_gap = head_space + tail_space
    N = n_text + n_gap
    if N < 2:
        N = 2; n_gap = max(0, 2 - n_text)
    pitch = 360.0 / N
    # 椭圆周 0..2π 采样(顺时针, θ=0 为顶) -> 累积弧长
    ns = 2400
    ths = np.linspace(0.0, 2.0 * math.pi, ns)
    pts_x = Rx * np.sin(ths); pts_y = -Ry * np.cos(ths)
    dx = np.diff(pts_x); dy = np.diff(pts_y)
    seg = np.sqrt(dx * dx + dy * dy)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    total = cum[-1]
    out = []
    for i in range(N):
        th_deg = seam_deg + (i + 0.5 - N / 2.0) * pitch   # 与圆环相同槽位
        t = (th_deg % 360.0) / 360.0                       # 沿周长的分数(自顶顺时针)
        target = t * total
        idx = int(np.searchsorted(cum, target))
        idx = min(max(idx, 0), ns - 1)
        x = cx + Rx * math.sin(ths[idx])
        y = cy - Ry * math.cos(ths[idx])
        rot = th_deg
        if i < head_space or i >= N - tail_space:
            out.append((None, x, y, rot))
        else:
            out.append((text[i - head_space], x, y, rot))
    return out


def star_pts(cx, cy, Rout):
    pts = []
    for i in range(10):
        ang = math.pi / 2 - i * math.pi / 5
        rad = Rout if i % 2 == 0 else Rout * 0.382
        pts.append((cx + rad * math.cos(ang), cy - rad * math.sin(ang)))
    return pts


def circle_layers(g, spec):
    """v16 三环分层布局参数。半径均为像素。
    由中心向外:
      star r_star -> c1 -> 编号环 r_num -> c2 -> 公司名环 r_name
      -> c3(若有 spec_name) -> 专用章名环 r_spec -> 边框 r_border = Rb
    字号: 专用章名 > 公司名 > 编号(用户明示)；v16 整体放大 1 档并重排间隙。
    """
    R = g["R"]; bw = spec["border_mm"] * PPM
    Rb = R - bw * 0.5  # 外框中径
    has_spec = bool(spec.get("spec_name"))

    if has_spec:
        # 三文字环(财务/合同) —— 放大字号 + 重排径向分带
        r_star = 0.240 * Rb
        c1 = 0.300 * Rb
        r_num = 0.360 * Rb          # 编号环中径
        c2 = 0.445 * Rb
        r_name = 0.545 * Rb         # 公司名环中径
        c3 = 0.650 * Rb
        r_spec = 0.775 * Rb         # 专用章名环中径(最外)
        fs_num = 0.095 * Rb
        fs_name = 0.135 * Rb
        fs_spec = 0.165 * Rb        # 最大
    else:
        # 两文字环(公章), 星略大, 公司名环占用更宽径向
        r_star = 0.295 * Rb
        c1 = 0.355 * Rb
        r_num = 0.470 * Rb
        c2 = 0.600 * Rb
        r_name = 0.750 * Rb
        c3 = None
        r_spec = None
        fs_num = 0.100 * Rb
        fs_name = 0.170 * Rb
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
        # 发票 = 椭圆 + 三层椭圆环(与圆章同规范):
        #   最外环: 发票专用章(大字) -> 中环: 公司名 -> 内环: 税号
        #   每环按弧长均等全周排列 + 头尾各 1 空格; 环间分隔细椭圆。
        Rx, Ry = g["Rx"], g["Ry"]; bw = spec["border_mm"] * PPM
        e.append(f'<ellipse cx="{f.format(cx)}" cy="{f.format(cy)}" rx="{f.format(Rx-bw/2)}" ry="{f.format(Ry-bw/2)}" '
                 f'fill="none" stroke="{ink}" stroke-width="{f.format(bw)}"/>')
        rx_in = Rx - bw - 0.018 * Rx
        ry_in = Ry - bw - 0.018 * Ry
        asp = rx_in / ry_in
        # 分带系数 (× ry_in)
        fs_spec = 0.260 * ry_in; ry_spec = 0.850 * ry_in
        fs_name = 0.190 * ry_in; ry_name = 0.585 * ry_in
        fs_tax  = 0.132 * ry_in; ry_tax  = 0.400 * ry_in
        sep_w = max(1.2, 0.004 * ry_in)
        # 分隔细椭圆(层间)
        for ry_d in ((ry_spec + ry_name) / 2, (ry_name + ry_tax) / 2):
            e.append(f'<ellipse cx="{f.format(cx)}" cy="{f.format(cy)}" rx="{f.format(ry_d*asp)}" '
                     f'ry="{f.format(ry_d)}" fill="none" stroke="{ink}" stroke-width="{f.format(sep_w)}"/>')
        # 最外环: 发票专用章
        for ch, x, y, rot in ellipse_ring_full(spec["bottom"], ry_spec * asp, ry_spec, cx, cy,
                                               head_space=1, tail_space=1, seam_deg=180.0):
            if ch is None:
                continue
            e.append(f'<text x="{f.format(x)}" y="{f.format(y)}" font-family="{fam}" '
                     f'font-size="{f.format(fs_spec)}" fill="{ink}" '
                     f'text-anchor="middle" dominant-baseline="central" '
                     f'transform="rotate({f.format(rot)} {f.format(x)} {f.format(y)})">{ch}</text>')
        # 中环: 公司名
        for ch, x, y, rot in ellipse_ring_full(spec["name"], ry_name * asp, ry_name, cx, cy,
                                               head_space=1, tail_space=1, seam_deg=180.0):
            if ch is None:
                continue
            e.append(f'<text x="{f.format(x)}" y="{f.format(y)}" font-family="{fam}" '
                     f'font-size="{f.format(fs_name)}" fill="{ink}" '
                     f'text-anchor="middle" dominant-baseline="central" '
                     f'transform="rotate({f.format(rot)} {f.format(x)} {f.format(y)})">{ch}</text>')
        # 内环: 税号
        for ch, x, y, rot in ellipse_ring_full(spec["tax"], ry_tax * asp, ry_tax, cx, cy,
                                               head_space=1, tail_space=1, seam_deg=180.0):
            if ch is None:
                continue
            e.append(f'<text x="{f.format(x)}" y="{f.format(y)}" font-family="{fam}" '
                     f'font-size="{f.format(fs_tax)}" fill="{ink}" '
                     f'text-anchor="middle" dominant-baseline="central" '
                     f'transform="rotate({f.format(rot)} {f.format(x)} {f.format(y)})">{ch}</text>')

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
        asp = rx_in / ry_in
        fs_spec = 0.260 * ry_in; ry_spec = 0.850 * ry_in
        fs_name = 0.190 * ry_in; ry_name = 0.585 * ry_in
        fs_tax  = 0.132 * ry_in; ry_tax  = 0.400 * ry_in
        sep_w = max(1, int(round(max(1.2, 0.004 * ry_in))))
        for ry_d in ((ry_spec + ry_name) / 2, (ry_name + ry_tax) / 2):
            d.ellipse([cx - ry_d*asp, cy - ry_d, cx + ry_d*asp, cy + ry_d],
                      outline=ink, width=sep_w)
        for ch, x, y, rot in ellipse_ring_full(spec["bottom"], ry_spec * asp, ry_spec, cx, cy,
                                               head_space=1, tail_space=1, seam_deg=180.0):
            if ch is None:
                continue
            _paste(cv, ch, x, y, rot, font_("song", fs_spec), ink)
        for ch, x, y, rot in ellipse_ring_full(spec["name"], ry_name * asp, ry_name, cx, cy,
                                               head_space=1, tail_space=1, seam_deg=180.0):
            if ch is None:
                continue
            _paste(cv, ch, x, y, rot, font_("song", fs_name), ink)
        for ch, x, y, rot in ellipse_ring_full(spec["tax"], ry_tax * asp, ry_tax, cx, cy,
                                               head_space=1, tail_space=1, seam_deg=180.0):
            if ch is None:
                continue
            _paste(cv, ch, x, y, rot, font_("song", fs_tax), ink)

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
        f"""<!doctype html><html><head><meta charset="utf-8"><title>印章 v16</title>
<style>body{{font:14px/1.5 system-ui,sans-serif;background:#fafafa;padding:18px;color:#222}}
.grid{{display:grid;grid-template-columns:repeat(5,1fr);gap:18px}}
figure{{margin:0;background:#fff;border:1px solid #ddd;border-radius:8px;padding:14px;text-align:center}}
figure object{{width:100%;height:300px}}</style></head><body>
<h2>印章 v16 — 圆章/椭圆章三环分层统一（专用章名最外 + 公司名中 + 编号/税号内，文字放大）</h2><div class="grid">{cards}</div></body></html>""")
    pngs = [build_png(n) for n in SPECS]
    W = sum(im.width for im in pngs) + 40 * (len(pngs) - 1)
    H = max(im.height for im in pngs)
    bg = Image.new("RGBA", (W, H), (245, 245, 245, 255))
    x = 0
    for im in pngs:
        bg.paste(im, (x, 0)); x += im.width + 40
    bg.convert("RGB").save(f"{OUT}/montage_v16.png", "PNG")
    print("Output:", OUT)


if __name__ == "__main__":
    main()