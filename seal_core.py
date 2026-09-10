# -*- coding: utf-8 -*-
"""印章生成通用引擎 —— 模板驱动的纯几何渲染核心（与具体样式解耦）。

所有"样式"都由 templates.py 中的声明式 spec 描述；本模块只负责把 spec
渲染成 SVG / PNG。spec 支持三种形状：circle（圆）/ ellipse（椭圆）/ square（方）。

spec 结构（均由 templates.py 解析生成，引擎不做业务假设）：
{
  "shape": "circle" | "ellipse" | "square",
  "size_mm": float,            # 圆=直径; 椭圆=长轴; 方=边长
  "size_mm_h": float|None,     # 椭圆短轴（缺省=size_mm）
  "border_mm": float,          # 边框宽度
  "ink": "#RRGGBB",            # 印泥色
  "font": "song",              # 默认字体标签: song/fangsong/kai/arial
  "star": None | {"diameter_mm": float, "orientation": "up"|"down"},  # 统一基准=up（顶点朝上）
  "separators": [float,...],   # 分隔细环半径比(圆:×Rb; 椭圆:×Ry内)  # 国标实物图无内部细环
  "outer_extra_rings": [float,...],  # 外侧防伪细环（相对外画布边缘 R/Rx/Ry），形成"防伪双线"效果
  "arcs": [                    # 弧形文字环(自外向内排列)
     {"text": str, "r_ratio": float, "font_size_mm": float,
      "arc": "full"|"top"|"bottom", "head_space": int, "tail_space": int,
      "seam_deg": float, "font": str,
      "span_deg": float, "center_deg": float,
      "direction": 1|-1,        # 局部弧排布方向: 1=自左向右(默认), -1=反向(使 char[0] 落在左侧)
      "rot_offset": float},     # 字符额外旋转(度): 180 使下半弧字符"顶朝圆心"直立可读
  ],
  "straights": [               # 水平横排文字(以 cx 居中)
     {"text": str, "y_ratio": float, "font_size_mm": float, "font": str},
  ],
  "center_text": None | {"text": str, "font_size_mm": float, "font": str},
  "cells": [                   # 方章布局: 归一化[0..1]内框坐标
     {"text": str, "x": float, "y": float, "size": float, "rot": float, "font": str},
  ],
  "geo": {                     # 统一几何微调层（可选；所有模板族共用同一套可调基准）
     "text_dir": 1|-1|None,    # 文字弧环绕方向: 1=顺时针, -1=逆时针, None=沿用模板
     "num_dir":  1|-1|None,    # 数字弧环绕方向
     "text_flip": bool,        # 文字字符翻面（附加 180°）
     "num_flip":  bool,        # 数字字符翻面（附加 180°）
     "star_rot":  float,       # 五角星自转角（度，叠加在 orientation 之上）
  },
  "rotation_deg": float,       # 整章旋转（度）
  "face": "convex" | "concave",# 印面视角（缺省 convex）
                               #   convex  = 凸面/阳文：印出来的效果（白底红字，文字正向可读）
                               #   concave = 凹面/阴文：**实物印章正面**（红底白字 +
                               #             整章水平镜像"反字"）。印章本身是"印版"，
                               #             其正面文字必为镜像（反刻），盖印一次后才转正。
}

字体标签映射（自动回退到系统可用字体）:
  song      -> 华文宋体 STZHONGS (环排主用)
  fangsong  -> 仿宋 simfang   (发票名称/专用章名, 国标要求仿宋)
  kai       -> 楷体 simkai    (法人名章)
  arial     -> Arial          (税号数字)
"""

import math
import os
import re
import sys


def _ensure_pil():
    """尝试把已知 venv / site-packages 注入 sys.path，使 PIL 在任意 python 下可用。

    背景：在 Git Bash 里用 POSIX 风格路径（如 /c/Users/...）设置 PYTHONPATH 时，
    Windows 原生 python 会把前导 / 当作「当前盘根目录相对路径」导致找不到模块。
    这里直接用 Windows 风格路径兜底，让 `python manage.py` 开箱即用。
    """
    try:
        import PIL  # noqa: F401
        return
    except Exception:
        pass
    cands = [
        r"C:/Users/pc/.workbuddy/binaries/python/envs/default/Lib/site-packages",
        r"C:/Python313/Lib/site-packages",
    ]
    exe = sys.executable
    if exe:
        base = os.path.dirname(os.path.dirname(exe))
        cands.append(os.path.join(base, "Lib", "site-packages"))
        cands.append(os.path.join(base, "envs", "default", "Lib", "site-packages"))
    for c in cands:
        if os.path.isdir(c) and os.path.isfile(os.path.join(c, "PIL", "__init__.py")):
            sys.path.insert(0, c)
            return


_ensure_pil()
from PIL import Image, ImageDraw, ImageFont

PPM = 24.0          # 像素/毫米（渲染分辨率）
MARGIN_PX = 16      # 画布留白

_FONT_DIR = "C:/Windows/Fonts"
_FONT_MAP = {
    "song":     ["STZHONGS.TTF", "simsun.ttc", "msyh.ttc"],
    "fangsong": ["simfang.ttf", "STZHONGS.TTF", "simsun.ttc"],
    "kai":      ["simkai.ttf", "simsun.ttc"],
    "arial":    ["arial.ttf", "ARIALUNI.ttf"],
}
_FONT_CACHE = {}


def _font_path(tag):
    for fn in _FONT_MAP.get(tag, _FONT_MAP["song"]):
        p = os.path.join(_FONT_DIR, fn)
        if os.path.exists(p):
            return p
    return None


def font_(tag, size):
    key = (tag, int(round(size)))
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    p = _font_path(tag)
    try:
        f = ImageFont.truetype(p, int(round(size))) if p else ImageFont.load_default()
    except Exception:
        f = ImageFont.load_default()
    _FONT_CACHE[key] = f
    return f


def _font_family_css(tag):
    return {
        "song": "'STZhongsong','SimSun',serif",
        "fangsong": "'FangSong','STFangsong',serif",
        "kai": "'KaiTi','STKaiti',serif",
        "arial": "Arial, sans-serif",
    }.get(tag, "'SimSun',serif")


# ----------------------------------------------------------------------------
# 几何
# ----------------------------------------------------------------------------
def geom(spec):
    g = {}
    shape = spec["shape"]
    if shape == "circle":
        D = spec["size_mm"] * PPM
        g["W"] = g["H"] = int(round(D + 2 * MARGIN_PX))
        g["cx"] = g["cy"] = (g["W"] - 1) / 2
        g["R"] = D / 2.0
        bw = spec["border_mm"] * PPM
        g["Rb"] = g["R"] - bw / 2.0          # 外框中径
        g["Rx_in"] = g["Rb"] - bw / 2.0
        g["Ry_in"] = g["Rb"] - bw / 2.0
    elif shape == "ellipse":
        Wp = spec["size_mm"] * PPM
        Hp = (spec.get("size_mm_h") or spec["size_mm"]) * PPM
        g["W"] = int(round(Wp + 2 * MARGIN_PX))
        g["H"] = int(round(Hp + 2 * MARGIN_PX))
        g["cx"] = (g["W"] - 1) / 2
        g["cy"] = (g["H"] - 1) / 2
        g["Rx"] = Wp / 2.0
        g["Ry"] = Hp / 2.0
        bw = spec["border_mm"] * PPM
        g["Rx_in"] = g["Rx"] - bw / 2.0
        g["Ry_in"] = g["Ry"] - bw / 2.0
    else:  # square
        S = spec["size_mm"] * PPM
        g["W"] = g["H"] = int(round(S + 2 * MARGIN_PX))
        g["cx"] = g["cy"] = (g["W"] - 1) / 2
        g["S"] = S / 2.0
        bw = spec["border_mm"] * PPM
        g["S_in"] = g["S"] - bw / 2.0
    return g


# ----------------------------------------------------------------------------
# 文字布点（圆环 / 椭圆环 / 椭圆弧）
# ----------------------------------------------------------------------------
def ring_chars_full(text, r, cx, cy, head_space=1, tail_space=1, seam_deg=180.0,
                    direction=1, rot_offset=0.0):
    """完整 360° 圆环等角均布 text + 头尾空格（间隙居中于 seam_deg）。

    direction=+1 顺时针布字（默认）；direction=-1 逆时针（字序反转，char[0] 落到另一侧）。
    rot_offset>0 为字符附加旋转（度），如 180 使字符翻面。
    """
    n_text = len(text)
    n_gap = head_space + tail_space
    N = n_text + n_gap
    if N < 2:
        N = 2
        n_gap = max(0, 2 - n_text)
    pitch = 360.0 / N
    d = 1.0 if direction >= 0 else -1.0
    out = []
    for i in range(N):
        th_deg = seam_deg + d * (i + 0.5 - N / 2.0) * pitch
        th = math.radians(th_deg)
        x = cx + r * math.sin(th)
        y = cy - r * math.cos(th)
        rot = (math.degrees(th) + rot_offset) % 360.0
        if i < head_space or i >= N - tail_space:
            out.append((None, x, y, rot))
        else:
            out.append((text[i - head_space], x, y, rot))
    return out


def ellipse_ring_full(text, Rx, Ry, cx, cy, head_space=1, tail_space=1, seam_deg=180.0,
                      direction=1, rot_offset=0.0):
    """完整 360° 椭圆环按弧长均布 text + 头尾空格（与圆环同槽位约定）。

    direction/rot_offset 语义同 ring_chars_full。
    """
    import numpy as np
    n_text = len(text)
    n_gap = head_space + tail_space
    N = n_text + n_gap
    if N < 2:
        N = 2
        n_gap = max(0, 2 - n_text)
    pitch = 360.0 / N
    ns = 2400
    ths = np.linspace(0.0, 2.0 * math.pi, ns)
    pts_x = Rx * np.sin(ths)
    pts_y = -Ry * np.cos(ths)
    dx = np.diff(pts_x)
    dy = np.diff(pts_y)
    seg = np.sqrt(dx * dx + dy * dy)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    total = cum[-1]
    d = 1.0 if direction >= 0 else -1.0
    out = []
    for i in range(N):
        th_deg = seam_deg + d * (i + 0.5 - N / 2.0) * pitch
        t = (th_deg % 360.0) / 360.0
        target = t * total
        idx = int(np.searchsorted(cum, target))
        idx = min(max(idx, 0), ns - 1)
        x = cx + Rx * math.sin(ths[idx])
        y = cy - Ry * np.cos(ths[idx])
        rot = (th_deg + rot_offset) % 360.0
        if i < head_space or i >= N - tail_space:
            out.append((None, x, y, rot))
        else:
            out.append((text[i - head_space], x, y, rot))
    return out


def arc_even(text, rx, ry, cx, cy, span_deg=150.0, center_deg=0.0, direction=1, rot_offset=0.0):
    """椭圆/圆弧上按弧长均布 text（top/bottom 局部弧段用）。圆=rx==ry。

    direction=+1（默认）：沿弧从 center-span/2 到 center+span/2 依次布字（上半弧 → 自左向右）。
    direction=-1：反向布字，使 char[0] 落在左侧（下半弧编码"自左向右环刊"需要）。
    rot_offset：字符额外旋转；下半弧用 180 让字符"顶朝圆心"直立可读
    （对应 DB11/T 918 "字的下端与章面内边的距离为 1mm"）。
    """
    import numpy as np
    n = len(text)
    d = 1.0 if direction >= 0 else -1.0
    if n == 1:
        th = math.radians(center_deg)
        x = cx + rx * math.sin(th)
        y = cy - ry * math.cos(th)
        rot = (math.degrees(th) + rot_offset) % 360.0
        return [(text[0], x, y, rot)]
    start = math.radians(center_deg - d * span_deg / 2)
    end = math.radians(center_deg + d * span_deg / 2)
    ns = max(200, n * 20)
    ths = np.linspace(start, end, ns)
    ds = np.sqrt((rx * np.cos(ths)) ** 2 + (ry * np.sin(ths)) ** 2)
    cum = np.concatenate([[0], np.cumsum(ds)[:-1]])
    total = cum[-1] + ds[-1]
    out = []
    for i, ch in enumerate(text):
        target_s = (i + 0.5) / n * total
        idx = int(np.searchsorted(cum, target_s))
        idx = min(idx, ns - 1)
        th = ths[idx]
        x = cx + rx * math.sin(th)
        y = cy - ry * math.cos(th)
        rot = (math.degrees(th) + rot_offset) % 360.0
        out.append((ch, x, y, rot))
    return out


def star_pts(cx, cy, Rout, orientation="up", offset_y=0.0, rotation_deg=0.0):
    """标准五角星 10 顶点。

    **统一基准**：`orientation="up"` 顶点朝上（所有模板族默认）；`"down"` 仅作引擎兜底。
    offset_y>0 时星整体向上偏移 offset_y 像素（国标 ⌀42/45/40 星上移 0.5mm）。
    rotation_deg 为五角星自转角（叠加在 orientation 之上，默认 0）。
    整章旋转仍由 spec["rotation_deg"] 控制（模板默认 0°，故默认即朝上）。
    """
    base = math.pi / 2 + (0 if orientation == "up" else math.pi) + math.radians(rotation_deg or 0.0)
    pts = []
    cy_eff = cy - offset_y
    for i in range(10):
        ang = base - i * math.pi / 5
        rad = Rout if i % 2 == 0 else Rout * 0.382
        pts.append((cx + rad * math.cos(ang), cy_eff - rad * math.sin(ang)))
    return pts


# ----------------------------------------------------------------------------
# 统一几何微调层（geo）—— 所有模板族共用同一套可调基准
#   spec["geo"] = {
#     "text_dir": 1|-1|None,   # 文字弧（中文名称/章名等）环绕方向: 1=顺时针, -1=逆时针
#     "num_dir":  1|-1|None,   # 数字弧（备案编码/税号等）环绕方向
#     "text_flip": bool,       # 文字字符翻面（附加 180°）
#     "num_flip":  bool,       # 数字字符翻面（附加 180°）
#     "star_rot":  float,      # 五角星自转角（度）
#   }
# ----------------------------------------------------------------------------
def _arc_role(text):
    """弧排文字角色：'num'=纯 ASCII 字母数字（备案编码/税号等）；'text'=含中文（名称/章名等）。"""
    s = str(text or "")
    if s and all((c.isdigit() or (c.isascii() and c.isalpha())) for c in s):
        return "num"
    return "text"


def _geo_of(spec):
    return (spec or {}).get("geo") or {}


def _geo_arc(spec, text, direction, rot_offset):
    """按 geo 微调计算弧排的有效 direction 与 rot_offset（缺省沿用模板原值）。"""
    g = _geo_of(spec)
    role = _arc_role(text)
    d = g.get("num_dir" if role == "num" else "text_dir")
    if d in (1, -1):
        direction = d
    if g.get("num_flip" if role == "num" else "text_flip"):
        rot_offset = (rot_offset or 0.0) + 180.0
    return direction, rot_offset


def _geo_star_deg(spec):
    """五角星自转角（叠加在 orientation 基准之上）。"""
    try:
        return float(_geo_of(spec).get("star_rot") or 0.0)
    except (TypeError, ValueError):
        return 0.0


# ----------------------------------------------------------------------------
# 渲染辅助
# ----------------------------------------------------------------------------
def _paste(cv, ch, x, y, rot, fnt, ink):
    """单字符锚定到 (x,y) 后绘制，语义与 SVG 等价（视觉中心对齐+旋转取负）。"""
    pad = max(20, int(fnt.size * 0.5))
    box = int(fnt.size + pad * 2)
    tmp = Image.new("RGBA", (box, box), (0, 0, 0, 0))
    d = ImageDraw.Draw(tmp)
    d.text((pad, pad), ch, font=fnt, fill=ink + (255,))
    bbox = d.textbbox((pad, pad), ch, font=fnt)
    icx = (bbox[0] + bbox[2]) / 2.0
    icy = (bbox[1] + bbox[3]) / 2.0
    if abs(icx - box / 2.0) > 0.01 or abs(icy - box / 2.0) > 0.01:
        tmp2 = Image.new("RGBA", (box, box), (0, 0, 0, 0))
        tmp2.alpha_composite(tmp, (int(round(box / 2.0 - icx)), int(round(box / 2.0 - icy))))
        tmp = tmp2
    if rot:
        tmp = tmp.rotate(-rot, resample=Image.BICUBIC, expand=True)
    cv.alpha_composite(tmp, (int(round(x - tmp.width / 2)), int(round(y - tmp.height / 2))))


def _paste_line(cv, s, x, y, fnt, ink):
    tmp = Image.new("RGBA", (cv.width, cv.height), (0, 0, 0, 0))
    d = ImageDraw.Draw(tmp)
    d.text((x, y), s, font=fnt, fill=ink + (255,), anchor="mm")
    cv.alpha_composite(tmp, (0, 0))


def _ink_rgb(ink):
    return tuple(int(ink[i:i + 2], 16) for i in (1, 3, 5))


def trim_white(im):
    """按红色墨迹 bbox 裁掉画布白边（montage 用）。"""
    import numpy as np
    a = np.asarray(im.convert("RGB")).astype(int)
    R, G, B = a[..., 0], a[..., 1], a[..., 2]
    m = (R > 110) & (R > G + 28) & (R > B + 28)
    ys, xs = np.where(m)
    if len(xs) == 0:
        return im
    pad = 8
    x0, x1 = max(0, xs.min() - pad), min(a.shape[1], xs.max() + pad + 1)
    y0, y1 = max(0, ys.min() - pad), min(a.shape[0], ys.max() + pad + 1)
    return im.crop((x0, y0, x1, y1))


# ----------------------------------------------------------------------------
# 构建 SVG
# ----------------------------------------------------------------------------
def build_svg(spec, title="印章"):
    g = geom(spec)
    cx, cy = g["cx"], g["cy"]
    face_ink = spec["ink"]                       # 印泥真实色（凹面时用作印面底色）
    concave = (spec.get("face") == "concave")    # 凹面/阴文：实物章面（红底白字 + 整章水平镜像"反字"）
    ink = "#FFFFFF" if concave else face_ink     # 描边/文字用色
    fam = _font_family_css(spec.get("font", "song"))
    e = [f'<rect x="0" y="0" width="{g["W"]}" height="{g["H"]}" fill="white"/>']
    f = "{:.2f}"
    if concave:                                  # 凹面：先铺满印面底色，随后笔画以白色"镂空"成字
        if spec["shape"] == "circle":
            rr = g["Rb"] + spec["border_mm"] * PPM / 2
            e.append(f'<circle cx="{f.format(cx)}" cy="{f.format(cy)}" r="{f.format(rr)}" fill="{face_ink}"/>')
        elif spec["shape"] == "ellipse":
            e.append(f'<ellipse cx="{f.format(cx)}" cy="{f.format(cy)}" rx="{f.format(g["Rx"])}" ry="{f.format(g["Ry"])}" fill="{face_ink}"/>')
        else:
            S = g["S"]
            e.append(f'<rect x="{f.format(cx - S)}" y="{f.format(cy - S)}" width="{f.format(2 * S)}" height="{f.format(2 * S)}" fill="{face_ink}"/>')

    def txt(x, y, s, fs, rot, font_tag):
        return (f'<text x="{f.format(x)}" y="{f.format(y)}" font-family="{_font_family_css(font_tag)}" '
                f'font-size="{f.format(fs)}" fill="{ink}" text-anchor="middle" '
                f'dominant-baseline="central" '
                f'transform="rotate({f.format(rot)} {f.format(x)} {f.format(y)})">{s}</text>')

    if spec["shape"] == "circle":
        Rb = g["Rb"]
        bw = spec["border_mm"] * PPM
        e.append(f'<circle cx="{f.format(cx)}" cy="{f.format(cy)}" r="{f.format(Rb)}" '
                 f'fill="none" stroke="{ink}" stroke-width="{f.format(bw)}"/>')
        sep_w = max(1.2, 0.003 * Rb)
        for sr in spec.get("separators", []):
            rr = sr * Rb
            e.append(f'<circle cx="{f.format(cx)}" cy="{f.format(cy)}" r="{f.format(rr)}" '
                     f'fill="none" stroke="{ink}" stroke-width="{f.format(sep_w)}"/>')
        # 外侧防伪细环（防伪双线，独立于内部 separators）；半径比相对外画布边缘 R
        outer_w = max(1.0, 0.0025 * g["R"])
        for rr_ratio in spec.get("outer_extra_rings", []):
            rr_o = rr_ratio * g["R"]
            e.append(f'<circle cx="{f.format(cx)}" cy="{f.format(cy)}" r="{f.format(rr_o)}" '
                     f'fill="none" stroke="{ink}" stroke-width="{f.format(outer_w)}"/>')
        for a in spec.get("arcs", []):
            r = a["r_ratio"] * Rb
            fs = a["font_size_mm"] * PPM
            ft = a.get("font", spec.get("font", "song"))
            dir_e, rot_e = _geo_arc(spec, a["text"], a.get("direction", 1), a.get("rot_offset", 0.0))
            if a.get("arc", "full") == "full":
                placed = ring_chars_full(a["text"], r, cx, cy,
                                         a.get("head_space", 1), a.get("tail_space", 1),
                                         a.get("seam_deg", 180.0), dir_e, rot_e)
            else:
                span = a.get("span_deg", 150.0)
                cdeg = a.get("center_deg", 0.0 if a["arc"] == "top" else 180.0)
                placed = arc_even(a["text"], r, r, cx, cy, span, cdeg, dir_e, rot_e)
            for ch, x, y, rot in placed:
                if ch is None:
                    continue
                e.append(txt(x, y, ch, fs, rot, ft))
        for s in spec.get("straights", []):
            y = cy + s["y_ratio"] * Rb
            fs = s["font_size_mm"] * PPM
            ft = s.get("font", spec.get("font", "song"))
            e.append(f'<text x="{f.format(cx)}" y="{f.format(y)}" font-family="{_font_family_css(ft)}" '
                     f'font-size="{f.format(fs)}" fill="{ink}" text-anchor="middle" '
                     f'dominant-baseline="central">{s["text"]}</text>')
        if spec.get("center_text"):
            ct = spec["center_text"]
            e.append(f'<text x="{f.format(cx)}" y="{f.format(cy)}" font-family="{_font_family_css(ct.get("font", "arial"))}" '
                     f'font-size="{f.format(ct["font_size_mm"] * PPM)}" fill="{ink}" text-anchor="middle" '
                     f'dominant-baseline="central">{ct["text"]}</text>')
        if spec.get("star"):
            st = spec["star"]
            rp = st["diameter_mm"] * PPM / 2.0
            d = "M " + " L ".join(f"{x:.2f},{y:.2f}" for x, y in star_pts(cx, cy, rp, st.get("orientation", "up"), (spec.get("star_shift_mm") or 0) * PPM, _geo_star_deg(spec))) + " Z"
            e.append(f'<path d="{d}" fill="{ink}"/>')

    elif spec["shape"] == "ellipse":
        Rx_in, Ry_in = g["Rx_in"], g["Ry_in"]
        bw = spec["border_mm"] * PPM
        e.append(f'<ellipse cx="{f.format(cx)}" cy="{f.format(cy)}" rx="{f.format(Rx_in)}" ry="{f.format(Ry_in)}" '
                 f'fill="none" stroke="{ink}" stroke-width="{f.format(bw)}"/>')
        sep_w = max(1.2, 0.004 * Ry_in)
        for sr in spec.get("separators", []):
            ry = sr * Ry_in
            rx = ry * (g["Rx_in"] / g["Ry_in"])
            e.append(f'<ellipse cx="{f.format(cx)}" cy="{f.format(cy)}" rx="{f.format(rx)}" ry="{f.format(ry)}" '
                     f'fill="none" stroke="{ink}" stroke-width="{f.format(sep_w)}"/>')
        # 外侧防伪细环（防伪双线）；半径比相对外画布边缘 Rx/Ry
        outer_w = max(1.0, 0.003 * g["Ry"])
        for rr_ratio in spec.get("outer_extra_rings", []):
            rx_o = rr_ratio * g["Rx"]
            ry_o = rr_ratio * g["Ry"]
            e.append(f'<ellipse cx="{f.format(cx)}" cy="{f.format(cy)}" rx="{f.format(rx_o)}" ry="{f.format(ry_o)}" '
                     f'fill="none" stroke="{ink}" stroke-width="{f.format(outer_w)}"/>')
        for a in spec.get("arcs", []):
            ry = a["r_ratio"] * Ry_in
            rx = ry * (g["Rx_in"] / g["Ry_in"])
            fs = a["font_size_mm"] * PPM
            ft = a.get("font", spec.get("font", "song"))
            dir_e, rot_e = _geo_arc(spec, a["text"], a.get("direction", 1), a.get("rot_offset", 0.0))
            if a.get("arc", "full") == "full":
                placed = ellipse_ring_full(a["text"], rx, ry, cx, cy,
                                           a.get("head_space", 1), a.get("tail_space", 1),
                                           a.get("seam_deg", 180.0), dir_e, rot_e)
            else:
                span = a.get("span_deg", 150.0)
                cdeg = a.get("center_deg", 0.0 if a["arc"] == "top" else 180.0)
                placed = arc_even(a["text"], rx, ry, cx, cy, span, cdeg, dir_e, rot_e)
            for ch, x, y, rot in placed:
                if ch is None:
                    continue
                e.append(txt(x, y, ch, fs, rot, ft))
        for s in spec.get("straights", []):
            y = cy + s["y_ratio"] * Ry_in
            fs = s["font_size_mm"] * PPM
            ft = s.get("font", spec.get("font", "song"))
            e.append(f'<text x="{f.format(cx)}" y="{f.format(y)}" font-family="{_font_family_css(ft)}" '
                     f'font-size="{f.format(fs)}" fill="{ink}" text-anchor="middle" '
                     f'dominant-baseline="central">{s["text"]}</text>')
        if spec.get("center_text"):
            ct = spec["center_text"]
            e.append(f'<text x="{f.format(cx)}" y="{f.format(cy)}" font-family="{_font_family_css(ct.get("font", "arial"))}" '
                     f'font-size="{f.format(ct["font_size_mm"] * PPM)}" fill="{ink}" text-anchor="middle" '
                     f'dominant-baseline="central">{ct["text"]}</text>')
        if spec.get("star"):
            st = spec["star"]
            rp = st["diameter_mm"] * PPM / 2.0
            d = "M " + " L ".join(f"{x:.2f},{y:.2f}" for x, y in star_pts(cx, cy, rp, st.get("orientation", "up"), (spec.get("star_shift_mm") or 0) * PPM, _geo_star_deg(spec))) + " Z"
            e.append(f'<path d="{d}" fill="{ink}"/>')

    else:  # square
        S = g["S"]
        bw = spec["border_mm"] * PPM
        side = 2 * S
        e.append(f'<rect x="{f.format(cx - S + bw / 2)}" y="{f.format(cy - S + bw / 2)}" '
                 f'width="{f.format(2 * S - bw)}" height="{f.format(2 * S - bw)}" '
                 f'fill="none" stroke="{ink}" stroke-width="{f.format(bw)}"/>')
        for c in spec.get("cells", []):
            x = cx + (c["x"] - 0.5) * (2 * g["S_in"])
            y = cy + (c["y"] - 0.5) * (2 * g["S_in"])
            fs = c["size"] * (2 * g["S_in"])
            ft = c.get("font", spec.get("font", "song"))
            e.append(f'<text x="{f.format(x)}" y="{f.format(y)}" font-family="{_font_family_css(ft)}" '
                     f'font-size="{f.format(fs)}" fill="{ink}" text-anchor="middle" '
                     f'dominant-baseline="central" '
                     f'transform="rotate({f.format(c.get("rot", 0.0))} {f.format(x)} {f.format(y)})">{c["text"]}</text>')

    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{g["W"]}" height="{g["H"]}" '
           f'viewBox="0 0 {g["W"]} {g["H"]}">\n' + "\n".join(e) + "\n</svg>")
    if spec.get("face") == "concave":
        svg = _apply_svg_flip(svg, cx)      # 凹面=实物印章正面：整章水平镜像（文字/数字"反字"）
    return _apply_svg_rotation(svg, spec.get("rotation_deg", 0), cx, cy)


def _apply_svg_rotation(svg_str, deg, cx, cy):
    """把 SVG 内容整体包裹 <g transform="rotate(deg cx cy)">；deg=0 时原样返回。

    背景 <rect fill="white"> 留在 <g> 外保持静止，否则旋转会露黑底。
    """
    if not deg:
        return svg_str
    inner_open = f'<g transform="rotate({deg} {cx} {cy})">'
    import re as _re
    bg_match = _re.search(r'<rect x="0" y="0" width="[^"]*" height="[^"]*" fill="white"/>', svg_str)
    body = svg_str
    if bg_match:
        bg = bg_match.group(0)
        body = body.replace(bg, "", 1)            # 移除原背景
        body = _re.sub(r'(<svg[^>]*>)', r'\1\n' + bg + '\n' + inner_open, body, count=1)
    else:
        body = _re.sub(r'(<svg[^>]*>)', r'\1\n' + inner_open, body, count=1)
    body = body.replace('</svg>', '</g>\n</svg>', 1)
    return body


def _apply_svg_flip(svg_str, cx):
    """把 SVG 内容整体**水平镜像**（用于 face="concave"：实物印章正面的"反字"）。

    印章是一个"印版"：其正面文字必然是镜像（反刻），盖到纸上才转正。
    matrix(-1,0,0,1, 2*cx, 0) 即关于 x=cx 的左右翻转；数字/文字随之变反，
    而圆/椭圆/方边框与（顶点朝上的）五角星左右对称，镜像后外形不变。

    背景 <rect fill="white"> 留在 <g> 外保持静止。
    """
    import re as _re
    inner_open = ('<g transform="matrix(-1 0 0 1 {:.4f} 0)">'.format(2.0 * cx))
    bg_match = _re.search(r'<rect x="0" y="0" width="[^"]*" height="[^"]*" fill="white"/>', svg_str)
    body = svg_str
    if bg_match:
        bg = bg_match.group(0)
        body = body.replace(bg, "", 1)
        body = _re.sub(r'(<svg[^>]*>)', lambda m: m.group(1) + '\n' + bg + '\n' + inner_open,
                       body, count=1)
    else:
        body = _re.sub(r'(<svg[^>]*>)', lambda m: m.group(1) + '\n' + inner_open, body, count=1)
    return body.replace('</svg>', '</g>\n</svg>', 1)


def _apply_png_rotation(im, deg):
    """PIL 图整体旋转 deg°，保持原画布尺寸，背景填白。"""
    if not deg:
        return im
    W, H = im.size
    rotated = im.rotate(-deg, resample=Image.BICUBIC, expand=True)
    out = Image.new("RGBA", (W, H), (255, 255, 255, 255))
    out.alpha_composite(rotated, ((W - rotated.width) // 2, (H - rotated.height) // 2))
    return out


# ----------------------------------------------------------------------------
# 构建 PNG（与 SVG 同源）
# ----------------------------------------------------------------------------
def build_png(spec):
    g = geom(spec)
    W, H = g["W"], g["H"]
    cx, cy = g["cx"], g["cy"]
    face_ink = _ink_rgb(spec["ink"])             # 印泥真实色（凹面时用作印面底色）
    concave = (spec.get("face") == "concave")    # 凹面/阴文：实物章面（红底白字 + 整章水平镜像"反字"）
    ink = (255, 255, 255) if concave else face_ink
    cv = Image.new("RGBA", (W, H), (255, 255, 255, 255))
    d = ImageDraw.Draw(cv)
    if concave:                                  # 凹面：先铺满印面底色，随后笔画以白色"镂空"成字
        if spec["shape"] == "circle":
            rr = g["Rb"] + spec["border_mm"] * PPM / 2
            d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=face_ink)
        elif spec["shape"] == "ellipse":
            d.ellipse([cx - g["Rx"], cy - g["Ry"], cx + g["Rx"], cy + g["Ry"]], fill=face_ink)
        else:
            S = g["S"]
            d.rectangle([cx - S, cy - S, cx + S, cy + S], fill=face_ink)

    if spec["shape"] == "circle":
        Rb = g["Rb"]
        bw = spec["border_mm"] * PPM
        d.ellipse([cx - Rb - bw / 2, cy - Rb - bw / 2, cx + Rb + bw / 2, cy + Rb + bw / 2],
                  outline=ink, width=int(round(bw)))
        sep_w = max(1, int(round(max(1.2, 0.003 * Rb))))
        for sr in spec.get("separators", []):
            rr = sr * Rb
            d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=ink, width=sep_w)
        # 外侧防伪细环（防伪双线）；半径比相对外画布边缘 R
        outer_w = max(1, int(round(max(1.0, 0.0025 * g["R"]))))
        for rr_ratio in spec.get("outer_extra_rings", []):
            rr_o = rr_ratio * g["R"]
            d.ellipse([cx - rr_o, cy - rr_o, cx + rr_o, cy + rr_o], outline=ink, width=outer_w)
        for a in spec.get("arcs", []):
            r = a["r_ratio"] * Rb
            fs = a["font_size_mm"] * PPM
            ft = a.get("font", spec.get("font", "song"))
            dir_e, rot_e = _geo_arc(spec, a["text"], a.get("direction", 1), a.get("rot_offset", 0.0))
            if a.get("arc", "full") == "full":
                placed = ring_chars_full(a["text"], r, cx, cy,
                                         a.get("head_space", 1), a.get("tail_space", 1),
                                         a.get("seam_deg", 180.0), dir_e, rot_e)
            else:
                span = a.get("span_deg", 150.0)
                cdeg = a.get("center_deg", 0.0 if a["arc"] == "top" else 180.0)
                placed = arc_even(a["text"], r, r, cx, cy, span, cdeg, dir_e, rot_e)
            for ch, x, y, rot in placed:
                if ch is None:
                    continue
                _paste(cv, ch, x, y, rot, font_(ft, fs), ink)
        for s in spec.get("straights", []):
            y = cy + s["y_ratio"] * Rb
            fs = s["font_size_mm"] * PPM
            ft = s.get("font", spec.get("font", "song"))
            _paste_line(cv, s["text"], cx, y, font_(ft, fs), ink)
        if spec.get("center_text"):
            ct = spec["center_text"]
            _paste_line(cv, ct["text"], cx, cy, font_(ct.get("font", "arial"), ct["font_size_mm"] * PPM), ink)
        if spec.get("star"):
            st = spec["star"]
            rp = st["diameter_mm"] * PPM / 2.0
            d.polygon(star_pts(cx, cy, rp, st.get("orientation", "up"), (spec.get("star_shift_mm") or 0) * PPM, _geo_star_deg(spec)), fill=ink)

    elif spec["shape"] == "ellipse":
        Rx_in, Ry_in = g["Rx_in"], g["Ry_in"]
        bw = spec["border_mm"] * PPM
        d.ellipse([cx - Rx_in, cy - Ry_in, cx + Rx_in, cy + Ry_in], outline=ink, width=int(round(bw)))
        sep_w = max(1, int(round(max(1.2, 0.004 * Ry_in))))
        for sr in spec.get("separators", []):
            ry = sr * Ry_in
            rx = ry * (g["Rx_in"] / g["Ry_in"])
            d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], outline=ink, width=sep_w)
        # 外侧防伪细环（防伪双线）；半径比相对外画布边缘 Rx/Ry
        outer_w = max(1, int(round(max(1.0, 0.003 * g["Ry"]))))
        for rr_ratio in spec.get("outer_extra_rings", []):
            rx_o = rr_ratio * g["Rx"]
            ry_o = rr_ratio * g["Ry"]
            d.ellipse([cx - rx_o, cy - ry_o, cx + rx_o, cy + ry_o], outline=ink, width=outer_w)
        for a in spec.get("arcs", []):
            ry = a["r_ratio"] * Ry_in
            rx = ry * (g["Rx_in"] / g["Ry_in"])
            fs = a["font_size_mm"] * PPM
            ft = a.get("font", spec.get("font", "song"))
            dir_e, rot_e = _geo_arc(spec, a["text"], a.get("direction", 1), a.get("rot_offset", 0.0))
            if a.get("arc", "full") == "full":
                placed = ellipse_ring_full(a["text"], rx, ry, cx, cy,
                                           a.get("head_space", 1), a.get("tail_space", 1),
                                           a.get("seam_deg", 180.0), dir_e, rot_e)
            else:
                span = a.get("span_deg", 150.0)
                cdeg = a.get("center_deg", 0.0 if a["arc"] == "top" else 180.0)
                placed = arc_even(a["text"], rx, ry, cx, cy, span, cdeg, dir_e, rot_e)
            for ch, x, y, rot in placed:
                if ch is None:
                    continue
                _paste(cv, ch, x, y, rot, font_(ft, fs), ink)
        for s in spec.get("straights", []):
            y = cy + s["y_ratio"] * Ry_in
            fs = s["font_size_mm"] * PPM
            ft = s.get("font", spec.get("font", "song"))
            _paste_line(cv, s["text"], cx, y, font_(ft, fs), ink)
        if spec.get("center_text"):
            ct = spec["center_text"]
            _paste_line(cv, ct["text"], cx, cy, font_(ct.get("font", "arial"), ct["font_size_mm"] * PPM), ink)
        if spec.get("star"):
            st = spec["star"]
            rp = st["diameter_mm"] * PPM / 2.0
            d.polygon(star_pts(cx, cy, rp, st.get("orientation", "up"), (spec.get("star_shift_mm") or 0) * PPM, _geo_star_deg(spec)), fill=ink)

    else:  # square
        S = g["S"]
        bw = spec["border_mm"] * PPM
        d.rectangle([cx - S + bw / 2, cy - S + bw / 2, cx + S - bw / 2, cy + S - bw / 2],
                    outline=ink, width=int(round(bw)))
        for c in spec.get("cells", []):
            x = cx + (c["x"] - 0.5) * (2 * g["S_in"])
            y = cy + (c["y"] - 0.5) * (2 * g["S_in"])
            fs = c["size"] * (2 * g["S_in"])
            ft = c.get("font", spec.get("font", "song"))
            _paste(cv, c["text"], x, y, c.get("rot", 0.0), font_(ft, fs), ink)

    if concave:
        cv = cv.transpose(Image.FLIP_LEFT_RIGHT)   # 凹面=实物印章正面：水平镜像（文字/数字"反字"）
    return _apply_png_rotation(cv, spec.get("rotation_deg", 0))


# ----------------------------------------------------------------------------
# 汇总图 / 预览 HTML（纯离线、内嵌 SVG，无 web 服务）
# ----------------------------------------------------------------------------
def make_montage(items, px_per_mm=12.0):
    """items = [(name, spec)]；按物理 mm 等比缩放 + 中线对齐。"""
    from PIL import Image
    pngs = []
    for name, spec in items:
        im = build_png(spec).convert("RGB")
        im = trim_white(im)
        sp = spec
        w_mm = sp["size_mm"]
        h_mm = sp.get("size_mm_h") or sp["size_mm"]
        tw, th = max(24, round(w_mm * px_per_mm)), max(24, round(h_mm * px_per_mm))
        scale = min(tw / im.width, th / im.height)
        if abs(scale - 1.0) > 0.02:
            im = im.resize((max(24, round(im.width * scale)), max(24, round(im.height * scale))), Image.LANCZOS)
        pngs.append((name, im))
    W = sum(im.width for _, im in pngs) + 26 * (len(pngs) - 1) + 48
    H = max(im.height for _, im in pngs) + 96
    bg = Image.new("RGB", (W, H), (240, 241, 244, 255))
    x = 24
    for name, im in pngs:
        y = (H - im.height) // 2
        bg.paste((255, 255, 255), (x - 10, y - 10, x + im.width + 10, y + im.height + 10))
        bg.paste(im, (x, y))
        x += im.width + 26
    return bg


def make_preview_html(items, title="印章生成预览"):
    """items = [(name, spec, svg_str?)]；内嵌 SVG 字符串，零加载依赖必显示。"""
    cards = []
    for name, spec in items:
        body = build_svg(spec, name)
        body = re.sub(r"<svg([^>]*)>", lambda m: "<svg" + re.sub(r'\s+(width|height)="[^"]*"', "", m.group(1)) + ">", body, count=1)
        cards.append(f'<figure><div class="stage">{body}</div><figcaption><b>{name}</b></figcaption></figure>')
    return f"""<!doctype html><html lang="zh"><head><meta charset="utf-8">
<title>{title}</title>
<style>
body{{font:14px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif;background:#f4f5f7;padding:22px;color:#222;margin:0}}
h2{{font-size:17px;margin:0 0 18px;color:#333}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:16px;align-items:start}}
figure{{margin:0;background:#fff;border:1px solid #e2e4e8;border-radius:10px;padding:12px;text-align:center;box-shadow:0 1px 3px rgba(0,0,0,.05)}}
.stage{{height:280px;display:flex;align-items:center;justify-content:center}}
.stage svg{{max-width:100%;max-height:100%}}
figcaption{{margin-top:8px;font-size:13px;color:#444}}
</style></head><body>
<h2>{title}</h2>
<div class="grid">{"".join(cards)}</div>
</body></html>"""
