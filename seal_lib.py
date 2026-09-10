# -*- coding: utf-8 -*-
"""印章公共能力库 —— 双引擎共享的「尺寸档位 / 形状 / 字体 / 旋转 / 提示」基础层。

数据来源：
  - DB11T 918-2012《印章制作技术规范》
  - GA 241.1-2000《印章治安管理信息系统标准》
  - 国发〔1999〕25号《国务院关于国家行政机关和企业事业单位社会团体印章管理的规定》
  - 国发〔1993〕21号《关于国家行政机关和企业事业单位社会团体印章管理的规定》
  - 国家税务总局公告2011年第7号《发票专用章式样》
  - 多地政府采购公告技术参数（横峰/万年/伊春/湾里/临川/庐江/嫩江/汤阴 等）

本模块被 templates.py / manage.py / seal_core.py 共同引用；
HTML 管理台内有同名 JS 镜像（SEAL_LIB_JS）共享语义。
"""


# ============================================================================
# 国标尺寸档位（直径/长轴-短轴/边长 mm → 派生参数表）
# ============================================================================
# circle: (直径, {border_mm, star_d_mm, code_fs_mm, name_fs_mm, code_font, star_shift_mm})
SIZES_STD = {
    "circle": [
        (45.0, {"border_mm": 1.5, "star_d_mm": 16.0, "code_fs_mm": 1.2,
                 "name_fs_mm": 8.0, "code_font": "arial", "name_font": "song",
                 "star_shift_mm": 0.5, "arc_span_deg": 270}),  # 国标 270° 顶部弧，左右各空 45°
        (42.0, {"border_mm": 1.2, "star_d_mm": 14.0, "code_fs_mm": 1.2,
                 "name_fs_mm": 7.0, "code_font": "arial", "name_font": "song",
                 "star_shift_mm": 0.5, "arc_span_deg": 270}),
        (40.0, {"border_mm": 1.1, "star_d_mm": 13.0, "code_fs_mm": 1.2,
                 "name_fs_mm": 6.5, "code_font": "arial", "name_font": "song",
                 "star_shift_mm": 0.5, "arc_span_deg": 270}),
    ],
    # ellipse: (长轴, 短轴, {border_mm, code_fs_mm, name_fs_mm, code_font, name_font, spec_name_fs_mm})
    "ellipse": [
        (40.0, 30.0, {"border_mm": 1.0, "code_fs_mm": 1.8,
                       "name_fs_mm": 4.2, "code_font": "arial",
                       "name_font": "fangsong", "spec_name_fs_mm": 4.6}),
    ],
    # square: (边长, {border_mm, cell_size_ratio, font})
    "square": [
        (20.0, {"border_mm": 1.0, "cell_size_ratio": 0.34, "font": "kai"}),     # 法人章国标
        (25.0, {"border_mm": 1.0, "cell_size_ratio": 0.34, "font": "song"}),     # 财务方章（部分地市）
    ],
}


# ============================================================================
# 自定义尺寸合法范围（mm），用于超出档位时校验
# ============================================================================
SIZE_RANGE = {
    "circle":  (30.0, 50.0),                   # 直径 min, max
    "ellipse": (30.0, 50.0, 22.0, 35.0),       # 长轴min, 长轴max, 短轴min, 短轴max
    "square":  (16.0, 35.0),                   # 边长 min, max
}


# ============================================================================
# 字体标签 → Windows 字体候选 + CSS 字体栈
# ============================================================================
FONT_TAGS = {
    "song":     ("宋体",  ["STZHONGS.TTF", "simsun.ttc", "msyh.ttc"], "'STZhongsong','SimSun',serif"),
    "fangsong": ("仿宋",  ["simfang.ttf", "STZHONGS.TTF", "simsun.ttc"], "'FangSong','STFangsong',serif"),
    "kai":      ("楷体",  ["simkai.ttf", "simsun.ttc"], "'KaiTi','STKaiti',serif"),
    "hei":      ("黑体",  ["simhei.ttf", "simsun.ttc"], "'SimHei','Heiti SC',sans-serif"),
    "arial":    ("Arial", ["arial.ttf", "ARIALUNI.TTF", "arialbd.ttf"], "Arial, sans-serif"),
}


# ============================================================================
# 默认印泥色（国标参考）
# ============================================================================
DEFAULT_INKS = [
    ("#B01F24", "标准红"),
    ("#A93233", "深红"),
    ("#BC0F11", "朱砂"),
    ("#C0392B", "玫瑰红"),
    ("#1F4E9B", "国标蓝（特殊用途）"),
    ("#0B6E4F", "国标绿（特殊用途）"),
    ("#000000", "黑色（特殊用途）"),
]


# ============================================================================
# 尺寸档位查询 + 自定义校验 + 派生参数插值
# ============================================================================
def _interp_circle(d):
    """圆：直径 d(30~50) → 按 (40,42,45) 三档线性插值"""
    table = SIZES_STD["circle"]
    sizes = [t[0] for t in table]
    base = dict(table[-1][1])  # 用最小档作基线拷贝
    if d in sizes:
        idx = sizes.index(d)
        return float(d), dict(table[idx][1]), None
    # 范围校验
    lo, hi = SIZE_RANGE["circle"]
    if d < lo or d > hi:
        return float(d), base, f"⚠ 直径 {d}mm 超出国标推荐区间 {lo}~{hi}mm，已按比例插值，但可能不符合备案规范"
    # 线性插值（在排序后的档位间）
    sorted_table = sorted(table, key=lambda t: t[0])
    sizes_s = [t[0] for t in sorted_table]
    if d <= sizes_s[0]:
        a, b = sorted_table[0], sorted_table[0]
        t = 0.0
    elif d >= sizes_s[-1]:
        a, b = sorted_table[-1], sorted_table[-1]
        t = 1.0
    else:
        for i in range(len(sorted_table) - 1):
            if sorted_table[i][0] <= d <= sorted_table[i + 1][0]:
                a, b = sorted_table[i], sorted_table[i + 1]
                t = (d - a[0]) / (b[0] - a[0])
                break
    for k in ("border_mm", "star_d_mm", "name_fs_mm"):
        base[k] = round(a[1][k] + (b[1][k] - a[1][k]) * t, 3)
    base["code_fs_mm"] = 1.2          # 编码字高国标固定 1.2mm
    base["code_font"] = "arial"
    base["name_font"] = "song"
    base["star_shift_mm"] = 0.5
    base["arc_span_deg"] = 270
    hint = (f"⚠ 自定义 ⌀{d}mm：边宽 {base['border_mm']}mm、星⌀{base['star_d_mm']}mm、"
            f"名称字高 {base['name_fs_mm']}mm 已按比例调整；备案请以当地公安要求为准")
    return float(d), base, hint


def _interp_ellipse(w, h):
    table = SIZES_STD["ellipse"]            # tuple = (长轴, 短轴, params)
    base = dict(table[0][2])
    if (abs(w - table[0][0]) < 0.01) and (abs(h - table[0][1]) < 0.01):
        return float(w), float(h), base, None
    lo_w, hi_w, lo_h, hi_h = SIZE_RANGE["ellipse"]
    if w < lo_w or w > hi_w or h < lo_h or h > hi_h:
        return float(w), float(h), base, f"⚠ 椭圆 {w}×{h}mm 超出推荐区间，可能不符合备案规范"
    # 自定义：等比缩放基础参数
    scale = w / table[0][0]
    base["code_fs_mm"] = round(base["code_fs_mm"] * scale, 2)
    base["name_fs_mm"] = round(base["name_fs_mm"] * scale, 2)
    base["spec_name_fs_mm"] = round(base["spec_name_fs_mm"] * scale, 2)
    hint = f"⚠ 自定义椭圆 {w}×{h}mm：字高已按比例调整"
    return float(w), float(h), base, hint


def _interp_square(s):
    table = SIZES_STD["square"]
    base = dict(table[0][1])
    matched = None
    for side, params in table:
        if abs(s - side) < 0.01:
            matched = (side, params)
            break
    if matched:
        return float(s), dict(matched[1]), None
    lo, hi = SIZE_RANGE["square"]
    if s < lo or s > hi:
        return float(s), base, f"⚠ 边长 {s}mm 超出推荐区间 {lo}~{hi}mm"
    scale = s / table[0][0]
    base["cell_size_ratio"] = round(table[0][1]["cell_size_ratio"] * scale, 3)
    hint = f"⚠ 自定义方章 {s}mm：字格比例 {base['cell_size_ratio']} 已按比例调整"
    return float(s), base, hint


def normalize_size(shape, size_mm, size_mm_h=None):
    """查档位 + 校验 + 派生参数。

    Returns:
        tuple: (size_mm, size_mm_h_or_None, derived_params_dict, hint_or_None)
        - circle:     (size_mm, None, derived, hint)
        - ellipse:    (size_mm, size_mm_h, derived, hint)
        - square:     (size_mm, None, derived, hint)
    """
    shape = shape.lower()
    if shape == "circle":
        d, deriv, hint = _interp_circle(float(size_mm))
        return d, None, deriv, hint
    if shape == "ellipse":
        h = float(size_mm_h) if size_mm_h else float(size_mm)
        w, hh, deriv, hint = _interp_ellipse(float(size_mm), h)
        return w, hh, deriv, hint
    if shape == "square":
        s, deriv, hint = _interp_square(float(size_mm))
        return s, None, deriv, hint
    return float(size_mm), (float(size_mm_h) if size_mm_h else None), {}, None


def list_size_choices(shape):
    """返回 UI 下拉选项：[(value, label, hint)]"""
    shape = shape.lower()
    out = []
    if shape == "circle":
        for d, params in SIZES_STD["circle"]:
            out.append((d, f"国标 ⌀{d}mm", f"边宽{params['border_mm']}/星⌀{params['star_d_mm']}"))
        out.append(("custom", "自定义...", "30~50mm 范围内自动插值"))
    elif shape == "ellipse":
        for w, h, params in SIZES_STD["ellipse"]:
            out.append(((w, h), f"国标 {w}×{h}mm 椭圆", f"税号{params['code_fs_mm']}mm/名称{params['name_fs_mm']}mm"))
        out.append(("custom", "自定义...", "长轴30~50/短轴22~35"))
    elif shape == "square":
        for s, params in SIZES_STD["square"]:
            out.append((s, f"国标 {s}mm 方章", f"字体 {params['font']}"))
        out.append(("custom", "自定义...", "16~35mm"))
    return out


def is_std_size(shape, size_mm, size_mm_h=None):
    """判断尺寸是否精确命中国标档"""
    shape = shape.lower()
    if shape == "circle":
        return any(abs(float(size_mm) - d) < 0.01 for d, _ in SIZES_STD["circle"])
    if shape == "ellipse":
        h = float(size_mm_h) if size_mm_h else float(size_mm)
        return any(abs(float(size_mm) - w) < 0.01 and abs(h - hh) < 0.01 for w, hh, _ in SIZES_STD["ellipse"])
    if shape == "square":
        return any(abs(float(size_mm) - s) < 0.01 for s, _ in SIZES_STD["square"])
    return False


# ============================================================================
# 旋转工具
# ============================================================================
def rotate_spec(spec, deg):
    """返回新 spec 加 rotation_deg（不修改原 spec）"""
    out = dict(spec)
    out["rotation_deg"] = float(deg) % 360.0
    return out


# ============================================================================
# 字体查询
# ============================================================================
def font_files(tag):
    return FONT_TAGS.get(tag, FONT_TAGS["song"])[1]


def font_css(tag):
    return FONT_TAGS.get(tag, FONT_TAGS["song"])[2]