# -*- coding: utf-8 -*-
"""印章样式模板库 —— 声明式 spec 构建器。

两类来源：
  A) 当前样式（保留为可选模板，不丢）：current_official / current_contract /
     current_finance / current_invoice / current_private —— 完全复刻 extract_seals.py 外观。
  B) 国标准确模板（依据本轮联网调研的规范）：
     - official_round  单位公章          圆⌀42 五角星⌀14 朝下
     - contract_round  合同专用章        圆⌀42 五角星 + 横排"合同专用章"
     - finance_round   财务专用章(圆)    圆⌀38 五角星 + 专用章名环
     - finance_square  财务专用章(方)    方25² 四字网格
     - invoice_ellipse 发票专用章        椭圆40×30 税号居中+名称环+"发票专用章"底
     - legal_private   法定代表人名章    方20² 楷体 姓名+印 自右向左竖排
     - generic_round / generic_square 自由配置

每个模板 = {id,title,category,desc,standard,params:[schema],build(params)->spec}。
params schema 字段: name,label,kind(text|int|float|bool|choice),default,optional,pattern,help,choices。

规范出处（本轮联网核验）：
  [1] 国发〔1999〕25号《国务院关于国家行政机关和企业事业单位社会团体印章管理的规定》
  [2] 国家税务总局公告2011年第7号《发票专用章式样》
  [3] 多地政府采购公告（玉山/伊春/达州/横峰/万年/崇仁/临川/湾里/潜山）技术参数
"""

import math

# 默认企业上下文（用于"当前样式"预设与示例；用户可任意覆盖）
CONTEXT = {
    "company": "信阳市羊山新区易雅熙世科技有限公司",
    "number": "4115090034121",       # 13 位备案编码
    "tax": "91411500MAEL6TU98U",     # 18 位统一社会信用代码
    "name": "李范",
    "stamp": "印",
    "invoice_bottom": "发票专用章",
    "contract_bottom": "合同专用章",
    "finance_bottom": "财务专用章",
}


def _star_spec(diameter_mm):
    return {"diameter_mm": diameter_mm, "orientation": "down"}


# ---------------------------------------------------------------------------
# A) 当前样式（复刻 extract_seals.py 几何比例，作为可选模板保留）
# ---------------------------------------------------------------------------
def current_official(p):
    size, border = 42.0, 1.2
    ink = p.get("ink", "#A93233")
    Rb = size / 2 - border / 2
    return {
        "shape": "circle", "size_mm": size, "border_mm": border, "ink": ink, "font": "song",
        "star": _star_spec(2 * 0.295 * Rb),
        "separators": [0.355, 0.600],
        "arcs": [
            {"text": p["company"], "r_ratio": 0.750, "font_size_mm": 0.170 * Rb, "arc": "full",
             "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": "song"},
            {"text": p["number"], "r_ratio": 0.470, "font_size_mm": 0.100 * Rb, "arc": "full",
             "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": "song"},
        ],
    }


def current_with_spec(p, size, border, ink, spec_name):
    Rb = size / 2 - border / 2
    return {
        "shape": "circle", "size_mm": size, "border_mm": border, "ink": ink, "font": "song",
        "star": _star_spec(2 * 0.240 * Rb),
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
    return current_with_spec(p, 42.0, 1.2, p.get("ink", "#C03837"), p.get("contract_bottom", "合同专用章"))


def current_finance(p):
    return current_with_spec(p, 38.0, 1.1, p.get("ink", "#A93333"), p.get("finance_bottom", "财务专用章"))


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
    name = p.get("name", "李范")
    return {
        "shape": "square", "size_mm": 20.0, "border_mm": 1.0, "ink": p.get("ink", "#BC0F11"), "font": "kai",
        "cells": [
            {"text": p.get("stamp", "印"), "x": 0.32, "y": 0.50, "size": 0.54, "rot": 0, "font": "kai"},
            {"text": name[0] if name else "", "x": 0.72, "y": 0.34, "size": 0.30, "rot": 0, "font": "kai"},
            {"text": name[1] if len(name) > 1 else "", "x": 0.72, "y": 0.66, "size": 0.30, "rot": 0, "font": "kai"},
        ],
    }


# ---------------------------------------------------------------------------
# B) 国标准确模板
# ---------------------------------------------------------------------------
def official_round(p):
    """单位公章：圆⌀42，边框1.0，五角星⌀14朝下，单位名称环排+13位备案编码下弧。[1][3]"""
    size, border = 42.0, 1.0
    ink = p.get("ink", "#B01F24")
    Rb = size / 2 - border / 2
    return {
        "shape": "circle", "size_mm": size, "border_mm": border, "ink": ink, "font": "fangsong",
        "star": _star_spec(14.0),
        "separators": [0.34, 0.60],
        "arcs": [
            {"text": p["company"], "r_ratio": 0.74, "font_size_mm": 7.0, "arc": "full",
             "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": "fangsong"},
            {"text": p.get("number", ""), "r_ratio": 0.46, "font_size_mm": 5.0, "arc": "bottom",
             "span_deg": 150, "center_deg": 180, "font": "song"},
        ],
    }


def contract_round(p):
    """合同专用章：圆⌀42，五角星⌀14朝下，单位名称环排+横排"合同专用章"。[3-伊春]"""
    size, border = 42.0, 1.0
    ink = p.get("ink", "#B01F24")
    Rb = size / 2 - border / 2
    return {
        "shape": "circle", "size_mm": size, "border_mm": border, "ink": ink, "font": "fangsong",
        "star": _star_spec(14.0),
        "separators": [0.34],
        "arcs": [
            {"text": p["company"], "r_ratio": 0.72, "font_size_mm": 7.0, "arc": "full",
             "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": "fangsong"},
        ],
        "straights": [
            {"text": p.get("contract_bottom", "合同专用章"), "y_ratio": 0.60, "font_size_mm": 7.0, "font": "fangsong"},
        ],
    }


def finance_round(p):
    """财务专用章(圆)：圆⌀38，五角星⌀12朝下，专用章名外环+单位名称+13位编码。[3-横峰/万年]"""
    size, border = 38.0, 1.0
    ink = p.get("ink", "#B01F24")
    Rb = size / 2 - border / 2
    return {
        "shape": "circle", "size_mm": size, "border_mm": border, "ink": ink, "font": "fangsong",
        "star": _star_spec(12.0),
        "separators": [0.32, 0.50, 0.66],
        "arcs": [
            {"text": p.get("finance_bottom", "财务专用章"), "r_ratio": 0.78, "font_size_mm": 6.0, "arc": "full",
             "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": "fangsong"},
            {"text": p["company"], "r_ratio": 0.55, "font_size_mm": 6.0, "arc": "full",
             "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": "fangsong"},
            {"text": p.get("number", ""), "r_ratio": 0.36, "font_size_mm": 4.5, "arc": "full",
             "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": "song"},
        ],
    }


def finance_square(p):
    """财务专用章(方)：方25²，边框1.0，四字网格(财务专用章)。[3-伊春/湾里]"""
    chars = p.get("finance_bottom", "财务专用章")
    cells = []
    pos = [(0.30, 0.30), (0.70, 0.30), (0.30, 0.70), (0.70, 0.70)]
    for i, ch in enumerate(chars[:4]):
        x, y = pos[i]
        cells.append({"text": ch, "x": x, "y": y, "size": 0.34, "rot": 0, "font": "song"})
    return {
        "shape": "square", "size_mm": 25.0, "border_mm": 1.0, "ink": p.get("ink", "#B01F24"), "font": "song",
        "cells": cells,
    }


def invoice_ellipse(p):
    """发票专用章：椭圆40×30，边框1.0，税号居中(Arial 3.7mm)+单位名称环排(仿宋4.2mm)+横排"发票专用章"(4.6mm)。[2]"""
    W, H, border = 40.0, 30.0, 1.0
    ink = p.get("ink", "#C0392B")
    Ry_in = H / 2 - border - 0.018 * (H / 2)
    return {
        "shape": "ellipse", "size_mm": W, "size_mm_h": H, "border_mm": border, "ink": ink, "font": "fangsong",
        "separators": [0.42],
        "center_text": {"text": p.get("tax", ""), "font_size_mm": 3.7, "font": "arial"},
        "arcs": [
            {"text": p["company"], "r_ratio": 0.64, "font_size_mm": 4.2, "arc": "full",
             "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": "fangsong"},
        ],
        "straights": [
            {"text": p.get("invoice_bottom", "发票专用章"), "y_ratio": 0.80, "font_size_mm": 4.6, "font": "fangsong"},
        ],
    }


def legal_private(p):
    """法定代表人名章：方20²，楷体，姓名+印/之印，自右向左竖排。[1]"""
    name = p.get("name", "李范")
    if len(name) >= 3:
        full = name + "印"
    else:
        full = name + "之印"
    full = full[:4]
    # 自右向左、自上而下：右列上→下，左列上→下
    pos = [(0.72, 0.30), (0.72, 0.70), (0.30, 0.30), (0.30, 0.70)]
    cells = [{"text": ch, "x": x, "y": y, "size": 0.34, "rot": 0, "font": "kai"} for (x, y), ch in zip(pos, full)]
    return {
        "shape": "square", "size_mm": 20.0, "border_mm": 1.0, "ink": p.get("ink", "#B01F24"), "font": "kai",
        "cells": cells,
    }


def generic_round(p):
    """通用圆形章：自由配置直径/边框/五角星 + 专用章名(可选)/单位名/编码。"""
    size = float(p.get("size_mm", 42.0))
    border = float(p.get("border_mm", 1.0))
    ink = p.get("ink", "#B01F24")
    Rb = size / 2 - border / 2
    star = _star_spec(float(p.get("star_d_mm", 14.0))) if p.get("star", True) else None
    spec_name = p.get("spec_name", "")
    arcs = []
    if spec_name:
        arcs.append({"text": spec_name, "r_ratio": 0.78, "font_size_mm": float(p.get("fs_spec", 6.5)),
                     "arc": "full", "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": "fangsong"})
    arcs.append({"text": p["company"], "r_ratio": 0.55 if spec_name else 0.74,
                 "font_size_mm": float(p.get("fs_name", 7.0)), "arc": "full",
                 "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": "fangsong"})
    if p.get("number"):
        arcs.append({"text": p["number"], "r_ratio": 0.36 if spec_name else 0.46,
                     "font_size_mm": float(p.get("fs_num", 5.0)), "arc": "full",
                     "head_space": 1, "tail_space": 1, "seam_deg": 180, "font": "song"})
    seps = [0.32, 0.50, 0.66] if spec_name else [0.34, 0.60]
    return {"shape": "circle", "size_mm": size, "border_mm": border, "ink": ink, "font": "fangsong",
            "star": star, "separators": seps, "arcs": arcs}


def generic_square(p):
    """通用方章：自由配置边长/边框 + 1~4 字(布局: grid2x2/vertical/single)。"""
    size = float(p.get("size_mm", 20.0))
    border = float(p.get("border_mm", 1.0))
    ink = p.get("ink", "#B01F24")
    chars = [c for c in p.get("chars", "印").replace(",", "") if c.strip()]
    layout = p.get("layout", "single")
    cells = []
    if layout == "grid2x2":
        pos = [(0.30, 0.30), (0.70, 0.30), (0.30, 0.70), (0.70, 0.70)]
        for i, ch in enumerate(chars[:4]):
            x, y = pos[i]
            cells.append({"text": ch, "x": x, "y": y, "size": 0.34, "rot": 0, "font": "kai"})
    elif layout == "vertical":
        n = len(chars)
        for i, ch in enumerate(chars):
            y = 0.5 + (i - (n - 1) / 2) * 0.30
            cells.append({"text": ch, "x": 0.5, "y": y, "size": 0.30, "rot": 0, "font": "kai"})
    else:  # single
        cells.append({"text": chars[0] if chars else "印", "x": 0.5, "y": 0.5, "size": 0.66, "rot": 0, "font": "kai"})
    return {"shape": "square", "size_mm": size, "border_mm": border, "ink": ink, "font": "kai", "cells": cells}


# ---------------------------------------------------------------------------
# 注册表
# ---------------------------------------------------------------------------
TEMPLATES = {
    "current_official": dict(
        title="单位公章（当前样式）", category="当前样式", build=current_official,
        desc="复刻原项目公章外观：圆⌀42，名称+13位编码双环，五角星。",
        standard="保留模板：原 extract_seals.py 外观",
        params=[
            {"name": "company", "label": "单位名称", "kind": "text", "default": CONTEXT["company"]},
            {"name": "number", "label": "13位备案编码", "kind": "text", "default": CONTEXT["number"], "pattern": r"^\d{13}$"},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#A93233"},
        ]),
    "current_contract": dict(
        title="合同专用章（当前样式）", category="当前样式", build=current_contract,
        desc="复刻原项目合同章：圆⌀42，合同专用章外环+名称+编码。",
        standard="保留模板：原 extract_seals.py 外观",
        params=[
            {"name": "company", "label": "单位名称", "kind": "text", "default": CONTEXT["company"]},
            {"name": "number", "label": "13位备案编码", "kind": "text", "default": CONTEXT["number"], "pattern": r"^\d{13}$"},
            {"name": "contract_bottom", "label": "专用章名", "kind": "text", "default": "合同专用章"},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#C03837"},
        ]),
    "current_finance": dict(
        title="财务专用章（当前样式）", category="当前样式", build=current_finance,
        desc="复刻原项目财务章：圆⌀38，财务专用章外环+名称+编码。",
        standard="保留模板：原 extract_seals.py 外观",
        params=[
            {"name": "company", "label": "单位名称", "kind": "text", "default": CONTEXT["company"]},
            {"name": "number", "label": "13位备案编码", "kind": "text", "default": CONTEXT["number"], "pattern": r"^\d{13}$"},
            {"name": "finance_bottom", "label": "专用章名", "kind": "text", "default": "财务专用章"},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#A93333"},
        ]),
    "current_invoice": dict(
        title="发票专用章（当前样式）", category="当前样式", build=current_invoice,
        desc="复刻原项目发票章：椭圆40×30，发票专用章外环+名称+税号。",
        standard="保留模板：原 extract_seals.py 外观",
        params=[
            {"name": "company", "label": "单位名称", "kind": "text", "default": CONTEXT["company"]},
            {"name": "tax", "label": "18位税号", "kind": "text", "default": CONTEXT["tax"], "pattern": r"^[0-9A-Z]{18}$"},
            {"name": "invoice_bottom", "label": "专用章名", "kind": "text", "default": "发票专用章"},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#D23938"},
        ]),
    "current_private": dict(
        title="法定代表人名章（当前样式）", category="当前样式", build=current_private,
        desc="复刻原项目私章：方20²，印主字+姓名款识(L形)。",
        standard="保留模板：原 extract_seals.py 外观",
        params=[
            {"name": "name", "label": "姓名", "kind": "text", "default": CONTEXT["name"]},
            {"name": "stamp", "label": "主字", "kind": "text", "default": "印"},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#BC0F11"},
        ]),

    "official_round": dict(
        title="单位公章（国标）", category="国标模板", build=official_round,
        desc="圆⌀42，五角星⌀14朝下，单位名称环排+13位备案编码下弧。",
        standard="[1]国发〔1999〕25号；[3]多地采购公告：⌀42/边框1/星⌀14/名称环排/编码下弧",
        params=[
            {"name": "company", "label": "单位名称", "kind": "text", "default": CONTEXT["company"]},
            {"name": "number", "label": "13位备案编码", "kind": "text", "default": CONTEXT["number"], "pattern": r"^\d{13}$", "optional": True},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#B01F24"},
        ]),
    "contract_round": dict(
        title="合同专用章（国标）", category="国标模板", build=contract_round,
        desc="圆⌀42，五角星⌀14朝下，单位名称环排+横排'合同专用章'。",
        standard="[3]伊春公告：五角星下横排'合同专用章'，名称环排",
        params=[
            {"name": "company", "label": "单位名称", "kind": "text", "default": CONTEXT["company"]},
            {"name": "contract_bottom", "label": "专用章名", "kind": "text", "default": "合同专用章"},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#B01F24"},
        ]),
    "finance_round": dict(
        title="财务专用章（圆·国标）", category="国标模板", build=finance_round,
        desc="圆⌀38，五角星⌀12朝下，专用章名外环+单位名称+编码。",
        standard="[3]横峰/万年公告：圆形⌀38/⌀36，专用章名+名称",
        params=[
            {"name": "company", "label": "单位名称", "kind": "text", "default": CONTEXT["company"]},
            {"name": "number", "label": "13位备案编码", "kind": "text", "default": CONTEXT["number"], "pattern": r"^\d{13}$", "optional": True},
            {"name": "finance_bottom", "label": "专用章名", "kind": "text", "default": "财务专用章"},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#B01F24"},
        ]),
    "finance_square": dict(
        title="财务专用章（方·国标）", category="国标模板", build=finance_square,
        desc="方25²，四字网格(财务专用章)。",
        standard="[3]伊春/湾里公告：方形25×25，字体宋体",
        params=[
            {"name": "finance_bottom", "label": "专用章名(≤4字)", "kind": "text", "default": "财务专用章"},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#B01F24"},
        ]),
    "invoice_ellipse": dict(
        title="发票专用章（国标）", category="国标模板", build=invoice_ellipse,
        desc="椭圆40×30，税号居中(Arial)+单位名称环排+横排'发票专用章'。",
        standard="[2]国家税务总局公告2011年第7号：长轴40/短轴30/边宽1/税号居中/名称环排/发票专用章字样",
        params=[
            {"name": "company", "label": "单位名称", "kind": "text", "default": CONTEXT["company"]},
            {"name": "tax", "label": "18位税号", "kind": "text", "default": CONTEXT["tax"], "pattern": r"^[0-9A-Z]{18}$"},
            {"name": "invoice_bottom", "label": "专用章名", "kind": "text", "default": "发票专用章"},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#C0392B"},
        ]),
    "legal_private": dict(
        title="法定代表人名章（国标）", category="国标模板", build=legal_private,
        desc="方20²，楷体，姓名+印/之印，自右向左竖排。",
        standard="[1]国发〔1999〕25号：方形20×20，楷体/隶书，2字+之印/3字+印竖排",
        params=[
            {"name": "name", "label": "姓名(2~3字)", "kind": "text", "default": CONTEXT["name"]},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#B01F24"},
        ]),
    "generic_round": dict(
        title="通用圆形章（自由配置）", category="通用", build=generic_round,
        desc="自定义直径/边框/五角星 + 专用章名(可选)/单位名/编码。",
        standard="自由模板：所有参数可由用户输入",
        params=[
            {"name": "company", "label": "单位名称", "kind": "text", "default": CONTEXT["company"]},
            {"name": "size_mm", "label": "直径(mm)", "kind": "float", "default": 42.0},
            {"name": "border_mm", "label": "边框(mm)", "kind": "float", "default": 1.0},
            {"name": "star", "label": "是否五角星", "kind": "bool", "default": True},
            {"name": "star_d_mm", "label": "星直径(mm)", "kind": "float", "default": 14.0},
            {"name": "spec_name", "label": "专用章名(可选)", "kind": "text", "default": "", "optional": True},
            {"name": "number", "label": "13位编码(可选)", "kind": "text", "default": "", "optional": True},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#B01F24"},
        ]),
    "generic_square": dict(
        title="通用方章（自由配置）", category="通用", build=generic_square,
        desc="自定义边长/边框 + 1~4 字(布局: single/grid2x2/vertical)。",
        standard="自由模板：所有参数可由用户输入",
        params=[
            {"name": "chars", "label": "字(,分隔,≤4)", "kind": "text", "default": "印"},
            {"name": "layout", "label": "布局", "kind": "choice", "choices": ["single", "grid2x2", "vertical"], "default": "single"},
            {"name": "size_mm", "label": "边长(mm)", "kind": "float", "default": 20.0},
            {"name": "border_mm", "label": "边框(mm)", "kind": "float", "default": 1.0},
            {"name": "ink", "label": "印泥色", "kind": "text", "default": "#B01F24"},
        ]),
}

# 预设（批量套章）
PRESETS = {
    "current": dict(
        title="当前样式全套（5枚）",
        desc="复刻原项目：公章/合同/财务/发票/私章，使用默认企业上下文。",
        items=[
            ("current_official", {"company": CONTEXT["company"], "number": CONTEXT["number"]}),
            ("current_contract", {"company": CONTEXT["company"], "number": CONTEXT["number"], "contract_bottom": "合同专用章"}),
            ("current_finance", {"company": CONTEXT["company"], "number": CONTEXT["number"], "finance_bottom": "财务专用章"}),
            ("current_invoice", {"company": CONTEXT["company"], "tax": CONTEXT["tax"], "invoice_bottom": "发票专用章"}),
            ("current_private", {"name": CONTEXT["name"], "stamp": "印"}),
        ]),
    "standard_company": dict(
        title="国标准确全套（5枚）",
        desc="单位公章/合同/财务(圆)/发票/法人章，按调研规范尺寸。",
        items=[
            ("official_round", {"company": CONTEXT["company"], "number": CONTEXT["number"]}),
            ("contract_round", {"company": CONTEXT["company"]}),
            ("finance_round", {"company": CONTEXT["company"], "number": CONTEXT["number"]}),
            ("invoice_ellipse", {"company": CONTEXT["company"], "tax": CONTEXT["tax"]}),
            ("legal_private", {"name": CONTEXT["name"]}),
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
            params[k] = float(v)
        elif ps["kind"] == "bool":
            params[k] = str(v).lower() in ("1", "true", "yes", "y", "是")
        elif ps["kind"] == "text" and isinstance(v, str):
            params[k] = v.strip()
