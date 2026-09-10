# -*- coding: utf-8 -*-
"""印章样式模板库 —— 声明式 spec 构建器（基于 seal_lib 公共能力）。

模板分组：
  A) 当前样式（保留为可选模板，不丢）：current_official / current_contract /
     current_finance / current_invoice / current_private —— 复刻原 extract_seals.py 外观，
     内部细环（separators）保留；旋转统一基准 0°（与国标/通用/自定义一致）。
  B) 国标准确模板（依据联网调研的规范）：
     - official_round   单位公章       圆⌀45/42/40 三档 + 270°名称环 + 1.2mm Arial 编码下弧 + 星上移0.5mm
     - contract_round   合同专用章     圆⌀42 + 星 + 横排「合同专用章」
     - finance_round    财务专用章(圆) 圆⌀38 + 楷体 + 名称环 + 13位编码下弧（不带星）
     - finance_square   财务专用章(方) 方25²
     - invoice_ellipse  发票专用章     椭圆40×30 + 税号居中 + 名称环 + 横排「发票专用章」
     - legal_private    法定代表人名章 方20² 楷体 自右向左竖排
  C) 通用模板（free 配置 + 尺寸档位）：
     - generic_round    通用圆形章     ⌀45/42/40 + 自定义
     - generic_square   通用方章       20mm/25mm + 自定义
     - generic_ellipse  通用椭圆章     40×30 + 自定义

规范出处（本轮联网核验）：
  [1] 国发〔1999〕25号《国务院关于国家行政机关和企业事业单位社会团体印章管理的规定》
  [2] 国家税务总局公告2011年第7号《发票专用章式样》
  [3] GA 241.1-2000 / DB11T 918-2012《印章制作技术规范》
  [4] 多地政府采购公告技术参数（横峰/万年/伊春/湾里/临川/庐江/嫩江 等）
"""

import math

import seal_lib as L


def _perim_ellipse(rx, ry):
    """Ramanujan 近似椭圆周长（mm）。"""
    a, b = max(rx, ry), min(rx, ry)
    if b <= 0:
        return 0.0
    h = ((a - b) / (a + b)) ** 2
    return math.pi * (a + b) * (1 + 3 * h / (10 + math.sqrt(4 - 3 * h)))


def _fit_font(n, base_fs_mm, arc_mm):
    """按可用弧长/字符数收缩字高，避免长名沿弧重叠（保留 8% 安全余量）。"""
    n = max(1, n)
    per = arc_mm / n
    return round(min(base_fs_mm, per * 0.92), 2)


def _span_for(n):
    """按字符数选择弧段角度：名字越长，弧段越宽（国标实物 270° 上限）。"""
    if n <= 8:   return 180
    if n <= 12:  return 210
    if n <= 16:  return 240
    return 270


def _code_geom(size_mm, border_mm, code_fs_mm, n_code, spacing_mm=2.0, gap_mm=1.0):
    """按 DB11/T 918 §6.1.4 计算印章编码环的 (中心半径 mm, 弧段角度 deg)。

    规范：编码字高 1.2mm、字中心距离 2mm、**字的下端与章面内边距离 1mm**、自左向右环刊。
    → 字符中心半径 rc = (外半径 - 边宽) - gap - 字高/2（字"下端"朝外框，字顶朝圆心）。
    → 弧段角度 = 弧长(n×字距) / rc（弧度→度）。
    """
    inner_r = size_mm / 2 - border_mm          # 章面内边半径
    rc = max(1.0, inner_r - gap_mm - code_fs_mm / 2.0)
    span = math.degrees(n_code * spacing_mm / rc)
    return rc, span


def _ring_radius_mm(size_mm, border_mm, fs_mm, gap_mm=0.75):
    """文字"外沿"距章面内边 gap_mm 时的字符中心半径（DB11 §6.2.1：字边线内侧 0.5~1mm）。"""
    inner_r = size_mm / 2 - border_mm
    return max(1.0, inner_r - gap_mm - fs_mm / 2.0)


def _fit_ring_text(n, base_fs_mm, span_deg, size_mm, border_mm, gap_mm=1.0, margin=0.94):
    """求环排文字的**最大合规字高**与对应的字符中心半径比 r_ratio。

    约束（互相耦合，需迭代）：
      A. 字符外沿距章面内边 gap_mm（DB11/T 918 §6.2.1：字边线距内边 0.5~1mm）
         → r_c = (size/2 - border) - gap - fs/2
      B. 字高受 span_deg 弧长限制 → fs = min(base_fs, 弧长/n × margin)

    返回 (font_size_mm, r_ratio)。字符"尽可能大"即取满足 A 的最大 fs。
    """
    inner_r = size_mm / 2.0 - border_mm
    fs = float(base_fs_mm)
    r_c = max(0.5, inner_r - gap_mm - fs / 2.0)
    for _ in range(12):
        arc = span_deg / 360.0 * 2.0 * math.pi * r_c
        fs2 = min(float(base_fs_mm), arc / max(1, n) * margin)
        r_c2 = max(0.5, inner_r - gap_mm - fs2 / 2.0)
        if abs(fs2 - fs) < 0.004 and abs(r_c2 - r_c) < 0.004:
            fs, r_c = fs2, r_c2
            break
        fs, r_c = fs2, r_c2
    Rb = size_mm / 2.0 - border_mm / 2.0
    return round(fs, 2), r_c / Rb


def _square_cells(chars, deriv, font, ratio=None):
    """方章字格布局：1 字居中 / 2 字竖排 / 3 字 2-1 / 4 字 2×2 / ≥5 字 2-2-1（5 字）。

    返回 [{text,x,y,size,rot,font}]，坐标均为归一化 [0..1] 内框坐标。
    """
    chars = [c for c in (chars or "") if c.strip()]
    n = len(chars)
    if n == 0:
        return []
    r = float(ratio if ratio is not None else deriv.get("cell_size_ratio", 0.34))
    cells = []

    def add(i, x, y, size):
        cells.append({"text": chars[i], "x": x, "y": y, "size": size, "rot": 0, "font": font})

    if n == 1:
        add(0, 0.5, 0.5, r * 1.9)
    elif n == 2:
        add(0, 0.5, 0.30, r * 0.95)
        add(1, 0.5, 0.70, r * 0.95)
    elif n == 3:
        add(0, 0.32, 0.27, r * 0.92)
        add(1, 0.68, 0.27, r * 0.92)
        add(2, 0.50, 0.73, r * 0.92)
    elif n == 4:
        add(0, 0.30, 0.30, r)
        add(1, 0.70, 0.30, r)
        add(2, 0.30, 0.70, r)
        add(3, 0.70, 0.70, r)
    else:  # ≥5：2-2-1（财务专用章）
        add(0, 0.32, 0.24, r * 0.78)
        add(1, 0.68, 0.24, r * 0.78)
        add(2, 0.32, 0.50, r * 0.78)
        add(3, 0.68, 0.50, r * 0.78)
        add(4, 0.50, 0.76, r * 0.78)
    return cells


def _code_arc(number, size_mm, border_mm, code_fs_mm, code_font, Rb_mm):
    """生成印章备案编码弧（自左向右环刊 + 字顶朝圆心直立，贴外框内边 1mm）。"""
    if not number:
        return None
    rc, span = _code_geom(size_mm, border_mm, code_fs_mm, len(number))
    return {"text": number, "r_ratio": rc / Rb_mm, "font_size_mm": code_fs_mm,
            "arc": "bottom", "span_deg": span, "center_deg": 180,
            "direction": -1, "rot_offset": 180, "font": code_font}


def _label_arc(label, Rb_mm, ref_fs_mm, r_ratio=0.55, font="song"):
    """专用章名（合同专用章/财务专用章）底部内层弧排。

    位于名称(外)与编码(最外)之间的内层，径向错开避免叠字；
    自左向右、字直立（direction=-1 + rot_offset=180，与编码同约定）。
    """
    if not label:
        return None
    n = len(label)
    span = 110 if n <= 5 else (120 if n == 6 else 130)
    arc_mm = span / 360.0 * 2 * math.pi * (r_ratio * Rb_mm)
    fs = round(min(ref_fs_mm * 1.10, arc_mm / max(1, n) * 0.94), 2)
    return {"text": label, "r_ratio": r_ratio, "font_size_mm": fs, "arc": "bottom",
            "span_deg": span, "center_deg": 180, "direction": -1, "rot_offset": 180,
            "font": font}


# 默认企业上下文（用于"当前样式"预设与示例；用户可任意覆盖）
CONTEXT = {
    "company": "信阳市羊山新区易雅熙世科技有限公司",
    "number":  "4115090034121",          # 13 位备案编码
    "tax":     "91411500MAEL6TU98U",     # 18 位统一社会信用代码
    "name":    "李范",
    "stamp":   "印",
    "invoice_bottom":  "发票专用章",
    "contract_bottom": "合同专用章",
    "finance_bottom":  "财务专用章",
}


def _star(diameter_mm, orientation="up"):
    """五角星。

    **统一基准**：顶点朝上（`orientation="up"`）。所有模板族（当前样式/国标/通用/自定义）
    共用同一基准，默认（无旋转）时五角星一律朝上；`orientation="down"` 仅保留作引擎兜底，
    模板层不再使用。旋转由 spec 的 `rotation_deg` 统一控制（模板默认 0°）。
    """
    return {"diameter_mm": diameter_mm, "orientation": orientation}


def _resolve_size(p, shape, key="size_mm", key_h="size_mm_h"):
    """处理 choice + custom：返回 (size, size_h_or_None, derived, hint)"""
    raw = p.get(key, L.SIZES_STD[shape][0][0])
    if str(raw) == "custom":
        size = float(p.get(key + "_custom", L.SIZES_STD[shape][0][0]))
    else:
        try:
            size = float(raw)
        except (TypeError, ValueError):
            size = float(L.SIZES_STD[shape][0][0])
    if shape == "ellipse":
        raw_h = p.get(key_h, L.SIZES_STD[shape][0][1])
        if str(raw_h) == "custom":
            size_h = float(p.get(key_h + "_custom", L.SIZES_STD[shape][0][1]))
        else:
            try:
                size_h = float(raw_h)
            except (TypeError, ValueError):
                size_h = size
    else:
        size_h = None
    s, h, derived, hint = L.normalize_size(shape, size, size_h)
    return s, h, derived, hint


# ===========================================================================
# A) 当前样式（复刻 extract_seals.py 几何比例）
#    统一基准：内部细环（separators）保留；五角星顶点朝上；默认无旋转（0°）。
# ===========================================================================
def current_official(p):
    size, border = 42.0, 1.2
    ink = p.get("ink", "#A93233")
    Rb = size / 2 - border / 2
    return {
        "shape": "circle", "size_mm": size, "border_mm": border, "ink": ink, "font": "song",
        "star": _star(2 * 0.295 * Rb),
        "separators": [0.355, 0.600],
        "arcs": [
            {"text": p["company"], "r_ratio": 0.750, "font_size_mm": 0.170 * Rb, "arc": "full",
             "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": "song"},
            {"text": p["number"], "r_ratio": 0.470, "font_size_mm": 0.100 * Rb, "arc": "full",
             "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": "song"},
        ],
    }


def _current_with_spec(p, size, border, ink, spec_name):
    Rb = size / 2 - border / 2
    return {
        "shape": "circle", "size_mm": size, "border_mm": border, "ink": ink, "font": "song",
        "star": _star(2 * 0.240 * Rb),
        "separators": [0.300, 0.445, 0.650],
        "arcs": [
            {"text": spec_name, "r_ratio": 0.775, "font_size_mm": 0.165 * Rb, "arc": "full",
             "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": "song"},
            {"text": p["company"], "r_ratio": 0.545, "font_size_mm": 0.135 * Rb, "arc": "full",
             "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": "song"},
            {"text": p["number"], "r_ratio": 0.360, "font_size_mm": 0.095 * Rb, "arc": "full",
             "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": "song"},
        ],
    }


def current_contract(p):
    return _current_with_spec(p, 42.0, 1.2, p.get("ink", "#C03837"), p.get("contract_bottom", "合同专用章"))


def current_finance(p):
    return _current_with_spec(p, 38.0, 1.1, p.get("ink", "#A93333"), p.get("finance_bottom", "财务专用章"))


def current_invoice(p):
    W, H, border = 40.0, 30.0, 1.0
    ink = p.get("ink", "#D23938")
    Ry_in = H / 2 - border - 0.018 * (H / 2)
    return {
        "shape": "ellipse", "size_mm": W, "size_mm_h": H, "border_mm": border, "ink": ink, "font": "song",
        "separators": [((0.850 + 0.585) / 2), ((0.585 + 0.400) / 2)],
        "arcs": [
            {"text": p.get("invoice_bottom", "发票专用章"), "r_ratio": 0.850, "font_size_mm": 0.260 * Ry_in,
             "arc": "full", "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": "song"},
            {"text": p["company"], "r_ratio": 0.585, "font_size_mm": 0.190 * Ry_in, "arc": "full",
             "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": "song"},
            {"text": p["tax"], "r_ratio": 0.400, "font_size_mm": 0.132 * Ry_in, "arc": "full",
             "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": "arial"},
        ],
    }


def current_private(p):
    """法定代表人名章（当前样式）。

    布局参考 default.jpg + 用户要求：
      - 统一基准：默认无旋转（0°）
      - "印" 居中偏左（x=0.30），size=0.60（更大）
      - 姓名两字 size=0.42，y=0.25/0.75 贴近上下内边框
    """
    name = p.get("name", "李范")
    return {
        "shape": "square", "size_mm": 20.0, "border_mm": 1.0, "ink": p.get("ink", "#BC0F11"), "font": "kai",
        "cells": [
            {"text": p.get("stamp", "印"), "x": 0.30, "y": 0.50, "size": 0.60, "rot": 0, "font": "kai"},
            {"text": name[0] if name else "",  "x": 0.72, "y": 0.25, "size": 0.42, "rot": 0, "font": "kai"},
            {"text": name[1] if len(name) > 1 else "", "x": 0.72, "y": 0.75, "size": 0.42, "rot": 0, "font": "kai"},
        ],
    }


# ===========================================================================
# B) 国标准确模板（基于 seal_lib.normalize_size + 规范参数）
# ===========================================================================
def official_round(p):
    """单位公章：⌀45/42/40 三档，270°名称环 + 13位1.2mm Arial 编码下弧 + 星⌀16/14/13 上移0.5mm。
    [1]国发〔1999〕25号 §6.2.1；[3]GA 241 / DB11T 918。

    字符数自适应：公司名 > 12 字时按比例缩 name_fs_mm 并加大 span_deg。
    """
    size, _, deriv, _ = _resolve_size(p, "circle")
    border_mm = deriv["border_mm"]
    star_d_mm = deriv["star_d_mm"]
    code_fs_mm = deriv["code_fs_mm"]
    name_fs_mm = deriv["name_fs_mm"]
    code_font  = deriv["code_font"]
    name_font  = deriv["name_font"]
    star_shift = deriv["star_shift_mm"]
    ink = p.get("ink", "#B01F24")

    # 名称环排：迭代求「最大合规字高 + 半径比」——字尽可能大且外沿距内边 1mm
    n_name = len(p.get("company", ""))
    span_deg = _span_for(n_name)
    Rb_mm = size / 2 - border_mm / 2
    name_fs_mm, r_name = _fit_ring_text(n_name, name_fs_mm, span_deg, size, border_mm,
                                        gap_mm=1.0, margin=0.94)

    arcs = [
        {"text": p["company"], "r_ratio": r_name, "font_size_mm": name_fs_mm, "arc": "top",
         "span_deg": span_deg, "center_deg": 0, "font": name_font},
    ]
    ca = _code_arc(p.get("number"), size, border_mm, code_fs_mm, code_font, Rb_mm)
    if ca:
        arcs.append(ca)

    return {
        "shape": "circle", "size_mm": size, "border_mm": border_mm, "ink": ink, "font": name_font,
        "star": _star(star_d_mm), "star_shift_mm": star_shift,
        # 国标实物图：无内部细环（separators 为空），单层外框 + 五角星朝上
        "separators": [],
        "arcs": arcs,
    }


def contract_round(p):
    """合同专用章：⌀42，五角星（顶点朝上、上移0.5mm），单位名称上半弧 + 横排「合同专用章」+ 13位编码下弧。[3-伊春]

    名称按「最大合规字高」迭代拟合；编码自左向右环刊、字顶朝圆心、贴外框内边 1mm。
    """
    size = 42.0
    _, _, deriv, _ = L.normalize_size("circle", size)
    border_mm = deriv["border_mm"]
    star_d_mm = deriv["star_d_mm"]
    star_shift = deriv["star_shift_mm"]
    code_fs_mm = deriv["code_fs_mm"]
    name_fs_mm = deriv["name_fs_mm"]
    ink = p.get("ink", "#B01F24")
    n_name = len(p.get("company", ""))
    span_deg = _span_for(n_name)
    Rb_mm = size / 2 - border_mm / 2
    name_fs_mm, r_name = _fit_ring_text(n_name, name_fs_mm, span_deg, size, border_mm,
                                        gap_mm=1.0, margin=0.94)
    arcs = [
        {"text": p["company"], "r_ratio": r_name, "font_size_mm": name_fs_mm, "arc": "top",
         "span_deg": span_deg, "center_deg": 0, "font": "song"},
    ]
    # 专用章名：底部内层弧排（自左向右、字直立），与名称/编码径向错开
    lab = p.get("contract_bottom", "合同专用章")
    la = _label_arc(lab, Rb_mm, name_fs_mm)
    if la:
        arcs.append(la)
    ca = _code_arc(p.get("number"), size, border_mm, code_fs_mm, deriv["code_font"], Rb_mm)
    if ca:
        arcs.append(ca)
    return {
        "shape": "circle", "size_mm": size, "border_mm": border_mm, "ink": ink, "font": "song",
        "star": _star(star_d_mm), "star_shift_mm": star_shift,
        # 国标实物图：无内部细环
        "separators": [],
        "arcs": arcs,
    }


def finance_round(p):
    """财务专用章（圆·国标）：⌀38，**中央刊五角星**，楷体，名称环排 + 横排「财务专用章」+ 13位编码下弧。
    [3]横峰/万年/新邵公告：⌀38，边宽1mm，中间五角星，五角星上方环排企业名称，下方"财务专用章"，下弧排编码。
    """
    size = 38.0
    _, _, deriv, _ = L.normalize_size("circle", size)
    border_mm = deriv["border_mm"]
    star_d_mm = deriv["star_d_mm"]
    star_shift = deriv["star_shift_mm"]
    code_fs_mm = deriv["code_fs_mm"]
    name_fs_mm = deriv["name_fs_mm"]
    n_name = len(p.get("company", ""))
    span_deg = _span_for(n_name)
    Rb_mm = size / 2 - border_mm / 2
    name_fs_mm, r_name = _fit_ring_text(n_name, name_fs_mm, span_deg, size, border_mm,
                                        gap_mm=1.0, margin=0.94)
    ink = p.get("ink", "#B01F24")
    arcs = [
        {"text": p["company"], "r_ratio": r_name, "font_size_mm": name_fs_mm, "arc": "top",
         "span_deg": span_deg, "center_deg": 0, "font": "kai"},          # 楷体
    ]
    # 专用章名：底部内层弧排（楷体，自左向右、字直立）
    lab = p.get("finance_bottom", "财务专用章")
    la = _label_arc(lab, Rb_mm, name_fs_mm, font="kai")
    if la:
        arcs.append(la)
    ca = _code_arc(p.get("number"), size, border_mm, code_fs_mm, deriv["code_font"], Rb_mm)
    if ca:
        arcs.append(ca)
    return {
        "shape": "circle", "size_mm": size, "border_mm": border_mm, "ink": ink, "font": "kai",
        # 中央五角星（顶点朝上）+ 单层外框、无内部细环
        "star": _star(star_d_mm), "star_shift_mm": star_shift,
        "separators": [],
        "arcs": arcs,
    }


def finance_square(p):
    """财务专用章（方·国标）：方25²（可选20），字格随字数自适配——4 字 2×2、5 字 2-2-1（财务/专用/章）。[3-伊春/湾里]"""
    size, _, deriv, _ = _resolve_size(p, "square")
    chars = p.get("finance_bottom", "财务专用章")
    cells = _square_cells(chars, deriv, deriv["font"])
    return {
        "shape": "square", "size_mm": size, "border_mm": deriv["border_mm"],
        "ink": p.get("ink", "#B01F24"), "font": deriv["font"],
        "cells": cells,
    }


def invoice_ellipse(p):
    """发票专用章：椭圆40×30，单层外框（无内部圈线），18位税号居中(Arial) + 单位名称上半弧(仿宋) + 横排「发票专用章」。[2]"""
    size, size_h, deriv, _ = _resolve_size(p, "ellipse")
    border_mm = deriv["border_mm"]
    code_fs_mm = deriv["code_fs_mm"]
    name_fs_mm = deriv["name_fs_mm"]
    spec_name_fs_mm = deriv["spec_name_fs_mm"]
    ink = p.get("ink", "#C0392B")
    # 名称按椭圆弧长自适应：发票章底部留「发票专用章」横排，名称弧段封顶 ~235°
    n_name = len(p.get("company", ""))
    if n_name <= 8:    span_deg = 190
    elif n_name <= 12: span_deg = 205
    elif n_name <= 16: span_deg = 220
    else:              span_deg = 235
    rx_mm = 0.80 * (size / 2 - border_mm / 2)
    ry_mm = 0.80 * (size_h / 2 - border_mm / 2)
    arc_mm = span_deg / 360.0 * _perim_ellipse(rx_mm, ry_mm)
    name_fs_mm = _fit_font(n_name, name_fs_mm, arc_mm)
    return {
        "shape": "ellipse", "size_mm": size, "size_mm_h": size_h, "border_mm": border_mm, "ink": ink,
        "font": deriv["name_font"],
        # 实物图风格：单层外框，取消内部椭圆圈线
        "separators": [],
        # 18位税号居中（Arial）
        "center_text": {"text": p.get("tax", ""), "font_size_mm": code_fs_mm, "font": deriv["code_font"]},
        # 公司名仅上半弧（留底部放「发票专用章」横排）
        "arcs": [
            {"text": p["company"], "r_ratio": 0.80, "font_size_mm": name_fs_mm, "arc": "top",
             "span_deg": span_deg, "center_deg": 0, "font": deriv["name_font"]},
        ],
        "straights": [
            {"text": p.get("invoice_bottom", "发票专用章"), "y_ratio": 0.62,
             "font_size_mm": spec_name_fs_mm, "font": deriv["name_font"]},
        ],
    }


def legal_private(p):
    """法定代表人名章：方20²（可选25），**楷体**，「印」居左中 + 姓名右列（右上/右下）。

    与「当前样式」法人章同构（用户指定），但**不带"之"字**：[1]国发〔1999〕25号。
    2 字姓名 → 印(左中) + 姓(右上) + 名(右下)；3 字及以上 → 2×2 四格（自右向左竖排）。
    """
    size, _, deriv, _ = _resolve_size(p, "square")
    name = p.get("name", "李范")
    stamp = p.get("stamp", "印") or "印"
    font = deriv["font"]
    cells = []
    if len(name) <= 2:
        cells.append({"text": stamp, "x": 0.30, "y": 0.50, "size": 0.60, "rot": 0, "font": font})
        if len(name) >= 1:
            cells.append({"text": name[0], "x": 0.72, "y": 0.25, "size": 0.42, "rot": 0, "font": font})
        if len(name) >= 2:
            cells.append({"text": name[1], "x": 0.72, "y": 0.75, "size": 0.42, "rot": 0, "font": font})
    else:
        full = (name + stamp)[:4]
        pos = [(0.72, 0.30), (0.72, 0.70), (0.30, 0.30), (0.30, 0.70)]
        for (x, y), ch in zip(pos, full):
            cells.append({"text": ch, "x": x, "y": y, "size": deriv["cell_size_ratio"], "rot": 0, "font": font})
    return {
        "shape": "square", "size_mm": size, "border_mm": deriv["border_mm"],
        "ink": p.get("ink", "#B01F24"), "font": font,
        "cells": cells,
    }


# ===========================================================================
# C) 通用模板（尺寸 choice + 自定义）
# ===========================================================================
def generic_round(p):
    """通用圆形章：⌀45/42/40 + 自定义（30~50mm 自动插值）。"""
    size, _, deriv, _ = _resolve_size(p, "circle")
    border_mm = float(p.get("border_mm", deriv["border_mm"]))
    Rb = size / 2 - border_mm / 2
    star_d_mm = float(p.get("star_d_mm", deriv["star_d_mm"]))
    star = _star(star_d_mm) if p.get("star", True) else None
    name_fs_mm = float(p.get("fs_name", deriv["name_fs_mm"]))
    code_fs_mm = float(p.get("fs_code", deriv["code_fs_mm"]))
    spec_name = p.get("spec_name", "")
    spec_fs   = float(p.get("fs_spec", 6.5))

    arcs = []
    Rb_mm = size / 2 - border_mm / 2
    n_name = len(p.get("company", ""))
    if spec_name:
        arcs.append({"text": spec_name, "r_ratio": 0.78, "font_size_mm": spec_fs, "arc": "top",
                     "span_deg": 200, "center_deg": 0, "font": "song"})
        # 名称整环 360°，按弧长自适应（+2 头尾空格）
        name_fs_mm = _fit_font(n_name + 2, name_fs_mm, 2 * math.pi * (0.55 * Rb_mm))
        arcs.append({"text": p["company"], "r_ratio": 0.55, "font_size_mm": name_fs_mm, "arc": "full",
                     "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": "song"})
        if p.get("number"):
            arcs.append({"text": p["number"], "r_ratio": 0.36, "font_size_mm": code_fs_mm,
                         "arc": "bottom", "span_deg": 150, "center_deg": 180, "font": "arial"})
    else:
        span_deg = _span_for(n_name)
        name_fs_mm = _fit_font(n_name, name_fs_mm,
                               span_deg / 360.0 * 2 * math.pi * (0.74 * Rb_mm))
        arcs.append({"text": p["company"], "r_ratio": 0.74, "font_size_mm": name_fs_mm, "arc": "top",
                     "span_deg": span_deg, "center_deg": 0, "font": "song"})
        if p.get("number"):
            arcs.append({"text": p["number"], "r_ratio": 0.46, "font_size_mm": code_fs_mm,
                         "arc": "bottom", "span_deg": 150, "center_deg": 180, "font": "arial"})

    # 实物图风格：无内部细环，单层外框 + 五角星朝上（统一基准，默认无旋转）
    return {"shape": "circle", "size_mm": size, "border_mm": border_mm, "ink": p.get("ink", "#B01F24"),
            "font": "song", "star": star, "star_shift_mm": 0.5, "separators": [], "arcs": arcs}


def generic_square(p):
    """通用方章：20mm / 25mm / 自定义（16~35mm）。"""
    size, _, deriv, _ = _resolve_size(p, "square")
    border_mm = float(p.get("border_mm", deriv["border_mm"]))
    chars = [c for c in p.get("chars", "印").replace(",", "") if c.strip()]
    layout = p.get("layout", "single")
    base_ratio = float(deriv["cell_size_ratio"])
    cells = []
    if layout == "grid2x2":
        pos = [(0.30, 0.30), (0.70, 0.30), (0.30, 0.70), (0.70, 0.70)]
        for i, ch in enumerate(chars[:4]):
            x, y = pos[i]
            cells.append({"text": ch, "x": x, "y": y, "size": base_ratio, "rot": 0, "font": "kai"})
    elif layout == "vertical":
        n = len(chars)
        for i, ch in enumerate(chars):
            y = 0.5 + (i - (n - 1) / 2) * 0.30
            cells.append({"text": ch, "x": 0.5, "y": y, "size": base_ratio * 0.85, "rot": 0, "font": "kai"})
    else:
        cells.append({"text": chars[0] if chars else "印", "x": 0.5, "y": 0.5,
                      "size": base_ratio * 1.9, "rot": 0, "font": "kai"})
    return {"shape": "square", "size_mm": size, "border_mm": border_mm,
            "ink": p.get("ink", "#B01F24"), "font": "kai", "cells": cells}


def generic_ellipse(p):
    """通用椭圆章：40×30 国标 / 自定义（长轴30~50/短轴22~35）。统一基准：默认无旋转。"""
    size, size_h, deriv, hint = _resolve_size(p, "ellipse")
    border_mm = float(p.get("border_mm", deriv["border_mm"]))
    code_fs_mm = float(p.get("fs_code", deriv["code_fs_mm"]))
    name_fs_mm = float(p.get("fs_name", deriv["name_fs_mm"]))
    spec_fs    = float(p.get("fs_spec", deriv["spec_name_fs_mm"]))
    ink = p.get("ink", "#C0392B")
    tax = p.get("tax", "")
    spec_name = p.get("spec_name", "")
    out = {"shape": "ellipse", "size_mm": size, "size_mm_h": size_h, "border_mm": border_mm,
           "ink": ink, "font": deriv["name_font"],
           # 实物图风格：单层外框，无内部圈线
           "separators": []}
    arcs = []
    n_name = len(p.get("company", ""))
    rx_mm = size / 2 - border_mm / 2
    ry_mm = size_h / 2 - border_mm / 2
    if spec_name:
        spec_fs = _fit_font(len(spec_name) + 2, spec_fs, _perim_ellipse(0.85 * rx_mm, 0.85 * ry_mm))
        arcs.append({"text": spec_name, "r_ratio": 0.85, "font_size_mm": spec_fs, "arc": "full",
                     "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": deriv["name_font"]})
    # 名称整环 360°，按弧长自适应（+2 头尾空格）
    name_fs_mm = _fit_font(n_name + 2, name_fs_mm, _perim_ellipse(0.64 * rx_mm, 0.64 * ry_mm))
    arcs.append({"text": p["company"], "r_ratio": 0.64, "font_size_mm": name_fs_mm, "arc": "full",
                 "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": deriv["name_font"]})
    out["arcs"] = arcs
    if tax:
        out["center_text"] = {"text": tax, "font_size_mm": code_fs_mm, "font": deriv["code_font"]}
    out["note"] = hint
    return out


# ===========================================================================
# 注册表
# ===========================================================================
def _std_choices(shape):
    return [d for d, *_ in L.SIZES_STD[shape]] + ["custom"]


def _std_choices_ellipse():
    return [(w, h) for w, h, *_ in L.SIZES_STD["ellipse"]] + ["custom"]


TEMPLATES = {
    # ---- 当前样式 ----
    "current_official": dict(
        title="单位公章（当前样式）", category="当前样式", build=current_official,
        desc="复刻原项目公章外观：圆⌀42，名称+13位编码双环，五角星（顶点朝上）；保留内部细环；默认无旋转。",
        standard="保留模板：原 extract_seals.py 外观（内部细环保留）",
        params=[
            {"name": "company", "label": "单位名称", "kind": "text", "default": CONTEXT["company"]},
            {"name": "number",  "label": "13位备案编码", "kind": "text", "default": CONTEXT["number"],
             "pattern": r"^\d{13}$"},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#A93233"},
        ]),
    "current_contract": dict(
        title="合同专用章（当前样式）", category="当前样式", build=current_contract,
        desc="复刻原项目合同章：圆⌀42，合同专用章外环+名称+编码，五角星（顶点朝上）；保留内部细环；默认无旋转。",
        standard="保留模板：原 extract_seals.py 外观",
        params=[
            {"name": "company", "label": "单位名称", "kind": "text", "default": CONTEXT["company"]},
            {"name": "number",  "label": "13位备案编码", "kind": "text", "default": CONTEXT["number"],
             "pattern": r"^\d{13}$"},
            {"name": "contract_bottom", "label": "专用章名", "kind": "text", "default": "合同专用章"},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#C03837"},
        ]),
    "current_finance": dict(
        title="财务专用章（当前样式）", category="当前样式", build=current_finance,
        desc="复刻原项目财务章：圆⌀38，财务专用章外环+名称+编码，五角星（顶点朝上）；保留内部细环；默认无旋转。",
        standard="保留模板：原 extract_seals.py 外观",
        params=[
            {"name": "company", "label": "单位名称", "kind": "text", "default": CONTEXT["company"]},
            {"name": "number",  "label": "13位备案编码", "kind": "text", "default": CONTEXT["number"],
             "pattern": r"^\d{13}$"},
            {"name": "finance_bottom", "label": "专用章名", "kind": "text", "default": "财务专用章"},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#A93333"},
        ]),
    "current_invoice": dict(
        title="发票专用章（当前样式）", category="当前样式", build=current_invoice,
        desc="复刻原项目发票章：椭圆40×30，发票专用章外环+名称+税号；保留内部细环；默认无旋转。",
        standard="保留模板：原 extract_seals.py 外观",
        params=[
            {"name": "company", "label": "单位名称", "kind": "text", "default": CONTEXT["company"]},
            {"name": "tax", "label": "18位税号", "kind": "text", "default": CONTEXT["tax"],
             "pattern": r"^[0-9A-Z]{18}$"},
            {"name": "invoice_bottom", "label": "专用章名", "kind": "text", "default": "发票专用章"},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#D23938"},
        ]),
    "current_private": dict(
        title="法定代表人名章（当前样式）", category="当前样式", build=current_private,
        desc="复刻原项目私章：方20²，印主字+姓名款识(L形)；默认无旋转。",
        standard="保留模板：原 extract_seals.py 外观",
        params=[
            {"name": "name",  "label": "姓名", "kind": "text", "default": CONTEXT["name"]},
            {"name": "stamp", "label": "主字", "kind": "text", "default": "印"},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#BC0F11"},
        ]),

    # ---- 国标模板 ----
    "official_round": dict(
        title="单位公章（国标）", category="国标模板", build=official_round,
        desc="圆⌀45/42/40mm 3 档可选，名称上半弧（字高按弧长最大化）+ 13位1.2mm Arial 编码下弧（自左向右、直立）+ 五角星（顶点朝上、上移0.5mm）；单层外框、无内部细环。",
        standard="[1]国发〔1999〕25号 §6.2.1：[3]GA 241 / DB11T 918",
        params=[
            {"name": "size_mm", "label": "直径(mm)", "kind": "choice",
             "choices": _std_choices("circle"), "default": 42.0,
             "help": "国标三档：⌀45/42/40mm，custom 可自填 30~50mm 自动插值"},
            {"name": "size_mm_custom", "label": "自定义直径(mm)", "kind": "float", "default": 42.0,
             "optional": True, "help": "仅当「直径」选 custom 时生效"},
            {"name": "company", "label": "单位名称", "kind": "text", "default": CONTEXT["company"]},
            {"name": "number",  "label": "13位备案编码", "kind": "text", "default": CONTEXT["number"],
             "pattern": r"^\d{13}$", "optional": True},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#B01F24"},
        ]),
    "contract_round": dict(
        title="合同专用章（国标）", category="国标模板", build=contract_round,
        desc="圆⌀42，五角星顶点朝上（无内部细环），单位名称上半弧 + 底部内层弧排「合同专用章」+ 13位编码下弧。",
        standard="[3]伊春/横峰公告 + [1]国发〔1999〕25号",
        params=[
            {"name": "company", "label": "单位名称", "kind": "text", "default": CONTEXT["company"]},
            {"name": "number",  "label": "13位备案编码", "kind": "text", "default": CONTEXT["number"],
             "pattern": r"^\d{13}$", "optional": True},
            {"name": "contract_bottom", "label": "专用章名", "kind": "text", "default": "合同专用章"},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#B01F24"},
        ]),
    "finance_round": dict(
        title="财务专用章（圆·国标）", category="国标模板", build=finance_round,
        desc="圆⌀38，楷体，中央五角星（顶点朝上），单位名称上半弧 + 底部内层弧排「财务专用章」+ 13位编码下弧。",
        standard="[3]横峰/万年/新邵公告：⌀38/楷体/中央五角星/下弧编码",
        params=[
            {"name": "company", "label": "单位名称", "kind": "text", "default": CONTEXT["company"]},
            {"name": "number",  "label": "13位备案编码", "kind": "text", "default": CONTEXT["number"],
             "pattern": r"^\d{13}$", "optional": True},
            {"name": "finance_bottom", "label": "专用章名(可选)", "kind": "text", "default": "财务专用章",
             "optional": True},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#B01F24"},
        ]),
    "finance_square": dict(
        title="财务专用章（方·国标）", category="国标模板", build=finance_square,
        desc="方25²（也可选 20mm），字格自适应：4 字 2×2、5 字 2-2-1（财务/专用/章）。",
        standard="[3]伊春/湾里公告：方形25×25",
        params=[
            {"name": "size_mm", "label": "边长(mm)", "kind": "choice",
             "choices": _std_choices("square"), "default": 25.0,
             "help": "国标方章：25mm（财务）/ 20mm（法人），custom 可自填 16~35mm"},
            {"name": "size_mm_custom", "label": "自定义边长(mm)", "kind": "float", "default": 25.0, "optional": True},
            {"name": "finance_bottom", "label": "专用章名(≤5字)", "kind": "text", "default": "财务专用章"},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#B01F24"},
        ]),
    "invoice_ellipse": dict(
        title="发票专用章（国标）", category="国标模板", build=invoice_ellipse,
        desc="椭圆40×30，单层外框（无内部圈线），18位税号居中(Arial 1.8mm) + 单位名称上半弧(仿宋 4.2mm) + 横排「发票专用章」(4.6mm)。",
        standard="[2]国家税务总局公告2011年第7号",
        params=[
            {"name": "size_mm", "label": "长轴(mm)", "kind": "choice",
             "choices": [40.0, "custom"], "default": 40.0,
             "help": "国标长轴40mm；custom 自填 30~50mm"},
            {"name": "size_mm_h", "label": "短轴(mm)", "kind": "choice",
             "choices": [30.0, "custom"], "default": 30.0,
             "help": "国标短轴30mm；custom 自填 22~35mm"},
            {"name": "size_mm_custom", "label": "自定义长轴", "kind": "float", "default": 40.0, "optional": True},
            {"name": "size_mm_h_custom", "label": "自定义短轴", "kind": "float", "default": 30.0, "optional": True},
            {"name": "company", "label": "单位名称", "kind": "text", "default": CONTEXT["company"]},
            {"name": "tax", "label": "18位税号", "kind": "text", "default": CONTEXT["tax"],
             "pattern": r"^[0-9A-Z]{18}$"},
            {"name": "invoice_bottom", "label": "专用章名", "kind": "text", "default": "发票专用章"},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#C0392B"},
        ]),
    "legal_private": dict(
        title="法定代表人名章（国标）", category="国标模板", build=legal_private,
        desc="方20²（也可选 25mm），**楷体**，与当前样式同构：**「印」居左中 + 姓名右列**，不带「之」字。",
        standard="[1]国发〔1999〕25号",
        params=[
            {"name": "size_mm", "label": "边长(mm)", "kind": "choice",
             "choices": _std_choices("square"), "default": 20.0,
             "help": "国标方章：20mm（法人）/ 25mm（财务），custom 自填 16~35mm"},
            {"name": "size_mm_custom", "label": "自定义边长", "kind": "float", "default": 20.0, "optional": True},
            {"name": "name", "label": "姓名(2~3字)", "kind": "text", "default": CONTEXT["name"]},
            {"name": "stamp", "label": "主字", "kind": "text", "default": "印"},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#B01F24"},
        ]),

    # ---- 通用模板 ----
    "generic_round": dict(
        title="通用圆形章（自由配置）", category="通用", build=generic_round,
        desc="尺寸选 ⌀45/42/40 或自定义；单层外框（无内部细环）；可选五角星（顶点朝上）；可加专用章名；编码/名称/字高均可调。",
        standard="自由模板：所有参数可调",
        params=[
            {"name": "size_mm", "label": "直径(mm)", "kind": "choice",
             "choices": _std_choices("circle"), "default": 42.0,
             "help": "⌀45/42/40 国标档；custom 自填 30~50mm 自动插值"},
            {"name": "size_mm_custom", "label": "自定义直径", "kind": "float", "default": 42.0, "optional": True},
            {"name": "border_mm", "label": "边框(mm)", "kind": "float", "default": 1.0,
             "help": "国标档自动按比例设置，自定义时也按比例调整"},
            {"name": "star", "label": "是否五角星", "kind": "bool", "default": True},
            {"name": "star_d_mm", "label": "星直径(mm)", "kind": "float", "default": 14.0},
            {"name": "spec_name", "label": "专用章名(可选)", "kind": "text", "default": "", "optional": True},
            {"name": "company", "label": "单位名称", "kind": "text", "default": CONTEXT["company"]},
            {"name": "number",  "label": "13位编码(可选)", "kind": "text", "default": "", "optional": True,
             "pattern": r"^\d{13}$"},
            {"name": "fs_name", "label": "名称字高(mm)", "kind": "float", "default": 7.0},
            {"name": "fs_code", "label": "编码字高(mm)", "kind": "float", "default": 1.2},
            {"name": "fs_spec", "label": "专用章名字高(mm)", "kind": "float", "default": 6.5},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#B01F24"},
        ]),
    "generic_square": dict(
        title="通用方章（自由配置）", category="通用", build=generic_square,
        desc="尺寸选 20mm/25mm 或自定义；布局 single/grid2x2/vertical。",
        standard="自由模板：所有参数可调",
        params=[
            {"name": "size_mm", "label": "边长(mm)", "kind": "choice",
             "choices": _std_choices("square"), "default": 20.0,
             "help": "20mm/25mm 国标档；custom 自填 16~35mm"},
            {"name": "size_mm_custom", "label": "自定义边长", "kind": "float", "default": 20.0, "optional": True},
            {"name": "border_mm", "label": "边框(mm)", "kind": "float", "default": 1.0},
            {"name": "chars", "label": "字(,分隔,≤4)", "kind": "text", "default": "印"},
            {"name": "layout", "label": "布局", "kind": "choice",
             "choices": ["single", "grid2x2", "vertical"], "default": "single"},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#B01F24"},
        ]),
    "generic_ellipse": dict(
        title="通用椭圆章（自由配置）", category="通用", build=generic_ellipse,
        desc="椭圆 40×30 国标 / 自定义；单层外框（无内部圈线）；可加税号 + 专用章名。",
        standard="自由模板：所有参数可调",
        params=[
            {"name": "size_mm", "label": "长轴(mm)", "kind": "choice",
             "choices": [40.0, "custom"], "default": 40.0,
             "help": "国标40mm；custom 自填 30~50mm"},
            {"name": "size_mm_h", "label": "短轴(mm)", "kind": "choice",
             "choices": [30.0, "custom"], "default": 30.0,
             "help": "国标30mm；custom 自填 22~35mm"},
            {"name": "size_mm_custom", "label": "自定义长轴", "kind": "float", "default": 40.0, "optional": True},
            {"name": "size_mm_h_custom", "label": "自定义短轴", "kind": "float", "default": 30.0, "optional": True},
            {"name": "border_mm", "label": "边框(mm)", "kind": "float", "default": 1.0},
            {"name": "company", "label": "单位名称", "kind": "text", "default": CONTEXT["company"]},
            {"name": "tax", "label": "18位税号(可选)", "kind": "text", "default": "", "optional": True,
             "pattern": r"^[0-9A-Z]{18}$"},
            {"name": "spec_name", "label": "专用章名(可选)", "kind": "text", "default": "", "optional": True},
            {"name": "fs_name", "label": "名称字高(mm)", "kind": "float", "default": 4.2},
            {"name": "fs_code", "label": "税号字高(mm)", "kind": "float", "default": 3.7},
            {"name": "fs_spec", "label": "专用章名字高(mm)", "kind": "float", "default": 4.6},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#C0392B"},
        ]),
}


# 预设（批量套章）
PRESETS = {
    "current": dict(
        title="当前样式全套（5枚）",
        desc="复刻原项目：公章/合同/财务/发票/私章，使用默认企业上下文（统一基准：默认无旋转、五角星朝上）。",
        items=[
            ("current_official", {"company": CONTEXT["company"], "number": CONTEXT["number"]}),
            ("current_contract", {"company": CONTEXT["company"], "number": CONTEXT["number"], "contract_bottom": "合同专用章"}),
            ("current_finance",  {"company": CONTEXT["company"], "number": CONTEXT["number"], "finance_bottom": "财务专用章"}),
            ("current_invoice",  {"company": CONTEXT["company"], "tax": CONTEXT["tax"], "invoice_bottom": "发票专用章"}),
            ("current_private",  {"name": CONTEXT["name"], "stamp": "印"}),
        ]),
    "standard_company": dict(
        title="国标准确全套（5枚）",
        desc="单位公章/合同/财务(圆)/发票/法人章，按调研规范尺寸（统一基准：默认无旋转、五角星朝上）。",
        items=[
            ("official_round",   {"company": CONTEXT["company"], "number": CONTEXT["number"]}),
            ("contract_round",   {"company": CONTEXT["company"]}),
            ("finance_round",    {"company": CONTEXT["company"], "number": CONTEXT["number"]}),
            ("invoice_ellipse",  {"company": CONTEXT["company"], "tax": CONTEXT["tax"]}),
            ("legal_private",    {"name": CONTEXT["name"]}),
        ]),
}


def get_template(tid):
    return TEMPLATES.get(tid)


def build_spec(tid, params):
    """用 params 覆盖默认值后构建 spec。"""
    t = TEMPLATES[tid]
    merged = {}
    for ps in t["params"]:
        key = ps["name"]
        if key in params and params[key] not in (None, ""):
            merged[key] = params[key]
        else:
            merged[key] = ps.get("default")
    _coerce_types(t["params"], merged)
    return t["build"](merged)


def _coerce_types(schema, params):
    for ps in schema:
        k = ps["name"]
        v = params.get(k)
        if v is None:
            continue
        if ps["kind"] == "int":
            params[k] = int(float(v))
        elif ps["kind"] == "float":
            try:
                params[k] = float(v)
            except (TypeError, ValueError):
                pass
        elif ps["kind"] == "bool":
            params[k] = str(v).lower() in ("1", "true", "yes", "y", "是")
        elif ps["kind"] == "choice":
            # 保留原始（float 或 "custom"）
            if isinstance(v, str) and v != "custom":
                # 尝试转 float
                try:
                    params[k] = float(v)
                except ValueError:
                    pass
        elif ps["kind"] == "text" and isinstance(v, str):
            params[k] = v.strip()