# -*- coding: utf-8 -*-
"""印章 v19 —— 私章布局再优化（回归原图 L 形 / 品字形排布，协调三字比例）。

本轮核心：用户反馈私章设计有问题。直接读 default.jpg 后确认：
  - 实际原图私章 = 单字「印」满铺 20mm 方章（古典篆刻「一字印」款）
  - 联网规范（黑龙江/伊春/五常/玉山采购公告 + 国务院25号令）：
      20mm 方章、楷体/隶书，2字姓名+「之印」自右向左竖排 / 3字姓名+「印」竖排
  - v16 的「左印小 + 右李范竖排」与原图均不符

用户最新要求：「保持当前方式（印 + 李 + 范 三字存在），但印字要像原图那样
紧凑并大小覆盖，请协调三个字重新布局调整」。经典解决方案：
  篆刻「主印 + 款识」—— 印为主字做大满铺核心区；李/范为副款小字
  分置印字下方左右两侧（典出西泠/吴昌硕款识样式）。

其他四章：与 v16 完全相同。
"""

import os, math, re
import numpy as np
from PIL import Image, ImageDraw, ImageFont

OUT = "seals_v19"
os.makedirs(OUT, exist_ok=True)
PPM = 24.0
MARGIN_PX = 16
COMPANY = "信阳市羊山新区易雅熙世科技有限公司"
SONG = "C:/Windows/Fonts/STZHONGS.TTF"
KAI = "C:/Windows/Fonts/simkai.ttf"

SPECS = {
    "公章": dict(
        kind="circle",
        D_mm=42.0,
        border_mm=1.2,
        star=True,
        spec_name=None,
        company=COMPANY,
        number="4115090034121",
        ink="#A93233",
    ),
    "合同": dict(
        kind="circle",
        D_mm=42.0,
        border_mm=1.2,
        star=True,
        spec_name="合同专用章",
        company=COMPANY,
        number="4115090034123",
        ink="#C03837",
    ),
    "财务": dict(
        kind="circle",
        D_mm=38.0,
        border_mm=1.1,
        star=True,
        spec_name="财务专用章",
        company=COMPANY,
        number="4115090034122",
        ink="#A93333",
    ),
    "发票": dict(
        kind="ellipse",
        W_mm=40.0,
        H_mm=30.0,
        border_mm=1.0,
        name=COMPANY,
        tax="91411500MAEL6TU98U",
        bottom="发票专用章",
        ink="#D23938",
    ),
    "私章": dict(
        kind="square", S_mm=20.0, border_mm=1.0, stamp="印", name="李范", ink="#BC0F11",
        layout="L",  # "L" = upright 方章 L 形（v19 默认）; "diamond" = 旋转 45° 复刻原图
    ),
}


def font_(tag, size):
    try:
        return ImageFont.truetype(KAI if tag == "kai" else SONG, int(round(size)))
    except Exception:
        return ImageFont.load_default()


def trim_white(im):
    """按红色墨迹 bbox 裁掉画布白边（montage 用，消除各章留白差异）。"""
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


def geom(spec):
    g = {}
    if spec["kind"] == "circle":
        D = spec["D_mm"] * PPM
        g["W"] = g["H"] = int(round(D + 2 * MARGIN_PX))
        g["cx"] = g["cy"] = (g["W"] - 1) / 2
        g["R"] = D / 2
    elif spec["kind"] == "ellipse":
        Wp = spec["W_mm"] * PPM
        Hp = spec["H_mm"] * PPM
        g["W"] = int(round(Wp + 2 * MARGIN_PX))
        g["H"] = int(round(Hp + 2 * MARGIN_PX))
        g["cx"] = (g["W"] - 1) / 2
        g["cy"] = (g["H"] - 1) / 2
        g["Rx"] = Wp / 2
        g["Ry"] = Hp / 2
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
        N = 2
        n_gap = max(0, 2 - n_text)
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
        N = 2
        n_gap = max(0, 2 - n_text)
    pitch = 360.0 / N
    # 椭圆周 0..2π 采样(顺时针, θ=0 为顶) -> 累积弧长
    ns = 2400
    ths = np.linspace(0.0, 2.0 * math.pi, ns)
    pts_x = Rx * np.sin(ths)
    pts_y = -Ry * np.cos(ths)
    dx = np.diff(pts_x)
    dy = np.diff(pts_y)
    seg = np.sqrt(dx * dx + dy * dy)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    total = cum[-1]
    out = []
    for i in range(N):
        th_deg = seam_deg + (i + 0.5 - N / 2.0) * pitch  # 与圆环相同槽位
        t = (th_deg % 360.0) / 360.0  # 沿周长的分数(自顶顺时针)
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
    """标准五角星 10 顶点。顶点朝下（旋转 180°）——用户 2026-09-09 指示。
    原 π/2 起点(尖朝上) 改为 3π/2 起点(尖朝下)。"""
    pts = []
    for i in range(10):
        ang = math.pi / 2 + math.pi - i * math.pi / 5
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
    R = g["R"]
    bw = spec["border_mm"] * PPM
    Rb = R - bw * 0.5  # 外框中径
    has_spec = bool(spec.get("spec_name"))

    if has_spec:
        # 三文字环(财务/合同) —— 放大字号 + 重排径向分带
        r_star = 0.240 * Rb
        c1 = 0.300 * Rb
        r_num = 0.360 * Rb  # 编号环中径
        c2 = 0.445 * Rb
        r_name = 0.545 * Rb  # 公司名环中径
        c3 = 0.650 * Rb
        r_spec = 0.775 * Rb  # 专用章名环中径(最外)
        fs_num = 0.095 * Rb
        fs_name = 0.135 * Rb
        fs_spec = 0.165 * Rb  # 最大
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
        R=R,
        Rb=Rb,
        bw=bw,
        r_border=Rb,
        r_star=r_star,
        star_dy=0.0,
        r_num=r_num,
        fs_num=fs_num,
        r_name=r_name,
        fs_name=fs_name,
        r_spec=r_spec,
        fs_spec=fs_spec,
        c1=c1,
        c2=c2,
        c3=c3,
    )


def ellipse_arc_even(text, Rx, Ry, cx, cy, span_deg=165.0, center_deg=0.0):
    """椭圆弧上按弧长均等分布 text(发票专用章公司名专用)。
    按累积弧长采样插值, 保证字间距弧长一致(而非角度一致)。"""
    n = len(text)
    if n == 1:
        th = math.radians(center_deg)
        x = cx + Rx * math.sin(th)
        y = cy - Ry * math.cos(th)
        nx = math.sin(th) / Rx
        ny = -math.cos(th) / Ry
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
        x = cx + Rx * math.sin(th)
        y = cy - Ry * math.cos(th)
        nx = math.sin(th) / Rx
        ny = -math.cos(th) / Ry
        rot = math.degrees(math.atan2(nx, ny))
        out.append((ch, x, y, rot))
    return out


def build_svg(name):
    spec = SPECS[name]
    g = geom(spec)
    cx, cy = g["cx"], g["cy"]
    ink = spec["ink"]
    fam = (
        "'KaiTi','STKaiti',serif" if name == "私章" else "'STZhongsong','SimSun',serif"
    )
    e = [f'<rect x="0" y="0" width="{g["W"]}" height="{g["H"]}" fill="white"/>']
    f = "{:.2f}"

    if spec["kind"] == "circle":
        L = circle_layers(g, spec)
        Rb = L["Rb"]
        # 外框
        e.append(
            f'<circle cx="{f.format(cx)}" cy="{f.format(cy)}" r="{f.format(L["r_border"])}" '
            f'fill="none" stroke="{ink}" stroke-width="{f.format(L["bw"])}"/>'
        )
        # 分隔细圆 c1/c2/c3
        sep_w = max(1.2, 0.003 * Rb)
        for sr_key in ("c1", "c2", "c3"):
            sr = L.get(sr_key)
            if sr:
                e.append(
                    f'<circle cx="{f.format(cx)}" cy="{f.format(cy)}" r="{f.format(sr)}" '
                    f'fill="none" stroke="{ink}" stroke-width="{f.format(sep_w)}"/>'
                )
        # 专用章名(最外文字环, 全圈径向均匀 + 头尾空格)
        if spec.get("spec_name"):
            for ch, x, y, rot in ring_chars_full(
                spec["spec_name"],
                L["r_spec"],
                cx,
                cy,
                head_space=1,
                tail_space=1,
                seam_deg=180.0,
            ):
                if ch is None:
                    continue
                e.append(
                    f'<text x="{f.format(x)}" y="{f.format(y)}" font-family="{fam}" '
                    f'font-size="{f.format(L["fs_spec"])}" fill="{ink}" '
                    f'text-anchor="middle" dominant-baseline="central" '
                    f'transform="rotate({f.format(rot)} {f.format(x)} {f.format(y)})">{ch}</text>'
                )
        # 公司名(中文字环, 全圈径向均匀 + 头尾空格)
        for ch, x, y, rot in ring_chars_full(
            spec["company"],
            L["r_name"],
            cx,
            cy,
            head_space=1,
            tail_space=1,
            seam_deg=180.0,
        ):
            if ch is None:
                continue
            e.append(
                f'<text x="{f.format(x)}" y="{f.format(y)}" font-family="{fam}" '
                f'font-size="{f.format(L["fs_name"])}" fill="{ink}" '
                f'text-anchor="middle" dominant-baseline="central" '
                f'transform="rotate({f.format(rot)} {f.format(x)} {f.format(y)})">{ch}</text>'
            )
        # 编号环(最内文字环, 全圈径向均匀 + 头尾空格)
        for ch, x, y, rot in ring_chars_full(
            spec["number"],
            L["r_num"],
            cx,
            cy,
            head_space=1,
            tail_space=1,
            seam_deg=180.0,
        ):
            if ch is None:
                continue
            e.append(
                f'<text x="{f.format(x)}" y="{f.format(y)}" font-family="{fam}" '
                f'font-size="{f.format(L["fs_num"])}" fill="{ink}" '
                f'text-anchor="middle" dominant-baseline="central" '
                f'transform="rotate({f.format(rot)} {f.format(x)} {f.format(y)})">{ch}</text>'
            )
        # 五角星
        if spec.get("star"):
            d = (
                "M "
                + " L ".join(
                    f"{x:.2f},{y:.2f}"
                    for x, y in star_pts(cx, cy + L["star_dy"], L["r_star"])
                )
                + " Z"
            )
            e.append(f'<path d="{d}" fill="{ink}"/>')

    elif spec["kind"] == "ellipse":
        # 发票 = 椭圆 + 三层椭圆环(与圆章同规范):
        #   最外环: 发票专用章(大字) -> 中环: 公司名 -> 内环: 税号
        #   每环按弧长均等全周排列 + 头尾各 1 空格; 环间分隔细椭圆。
        Rx, Ry = g["Rx"], g["Ry"]
        bw = spec["border_mm"] * PPM
        e.append(
            f'<ellipse cx="{f.format(cx)}" cy="{f.format(cy)}" rx="{f.format(Rx - bw / 2)}" ry="{f.format(Ry - bw / 2)}" '
            f'fill="none" stroke="{ink}" stroke-width="{f.format(bw)}"/>'
        )
        rx_in = Rx - bw - 0.018 * Rx
        ry_in = Ry - bw - 0.018 * Ry
        asp = rx_in / ry_in
        # 分带系数 (× ry_in)
        fs_spec = 0.260 * ry_in
        ry_spec = 0.850 * ry_in
        fs_name = 0.190 * ry_in
        ry_name = 0.585 * ry_in
        fs_tax = 0.132 * ry_in
        ry_tax = 0.400 * ry_in
        sep_w = max(1.2, 0.004 * ry_in)
        # 分隔细椭圆(层间)
        for ry_d in ((ry_spec + ry_name) / 2, (ry_name + ry_tax) / 2):
            e.append(
                f'<ellipse cx="{f.format(cx)}" cy="{f.format(cy)}" rx="{f.format(ry_d * asp)}" '
                f'ry="{f.format(ry_d)}" fill="none" stroke="{ink}" stroke-width="{f.format(sep_w)}"/>'
            )
        # 最外环: 发票专用章
        for ch, x, y, rot in ellipse_ring_full(
            spec["bottom"],
            ry_spec * asp,
            ry_spec,
            cx,
            cy,
            head_space=1,
            tail_space=1,
            seam_deg=180.0,
        ):
            if ch is None:
                continue
            e.append(
                f'<text x="{f.format(x)}" y="{f.format(y)}" font-family="{fam}" '
                f'font-size="{f.format(fs_spec)}" fill="{ink}" '
                f'text-anchor="middle" dominant-baseline="central" '
                f'transform="rotate({f.format(rot)} {f.format(x)} {f.format(y)})">{ch}</text>'
            )
        # 中环: 公司名
        for ch, x, y, rot in ellipse_ring_full(
            spec["name"],
            ry_name * asp,
            ry_name,
            cx,
            cy,
            head_space=1,
            tail_space=1,
            seam_deg=180.0,
        ):
            if ch is None:
                continue
            e.append(
                f'<text x="{f.format(x)}" y="{f.format(y)}" font-family="{fam}" '
                f'font-size="{f.format(fs_name)}" fill="{ink}" '
                f'text-anchor="middle" dominant-baseline="central" '
                f'transform="rotate({f.format(rot)} {f.format(x)} {f.format(y)})">{ch}</text>'
            )
        # 内环: 税号
        for ch, x, y, rot in ellipse_ring_full(
            spec["tax"],
            ry_tax * asp,
            ry_tax,
            cx,
            cy,
            head_space=1,
            tail_space=1,
            seam_deg=180.0,
        ):
            if ch is None:
                continue
            e.append(
                f'<text x="{f.format(x)}" y="{f.format(y)}" font-family="{fam}" '
                f'font-size="{f.format(fs_tax)}" fill="{ink}" '
                f'text-anchor="middle" dominant-baseline="central" '
                f'transform="rotate({f.format(rot)} {f.format(x)} {f.format(y)})">{ch}</text>'
            )

    elif spec["kind"] == "square":
        # 私章 v19: 在 upright 方章内复刻原图钻石形的 L 形/品字形排布
        # 核心思路：原图私章为 20mm 正方形旋转 45° 的钻石形，三字分布在
        # 钻石的三个顶点（顶=李，右=范，左=印）。将其映射回 upright 方章后，
        # 得到「李-左上、范-右上、印-左下」的 L 形；但为让「印」更醒目，
        # 我们把它提到左上，款识「李/范」纵列于右侧，形成紧凑的 L 形。
        S = g["S"]
        bw = spec["border_mm"] * PPM
        side = 2 * S
        layout = spec.get("layout", "L")

        if layout == "diamond":
            # 钻石旋转版：直接复刻原图形态（方章旋转 45°，三字按顶点分布）
            # 外框用旋转正方形呈现
            half = side / 2 - bw / 2
            pts = []
            for i in range(4):
                ang = math.radians(45 + i * 90)
                pts.append((cx + half * math.cos(ang), cy + half * math.sin(ang)))
            pts_s = " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)
            e.append(
                f'<polygon points="{pts_s}" fill="none" stroke="{ink}" '
                f'stroke-width="{f.format(bw)}" stroke-linejoin="miter"/>'
            )
            # 顶点分布：顶=李，右=范，左=印；字相对钻石坐标系正立（整体旋转 45°）
            fs_main = side * 0.40
            fs_kuan = side * 0.28
            char_data = [
                (spec["stamp"], cx - side * 0.22, cy, fs_main, 45),   # 左：印
                (nm[0] if (nm := spec.get("name", "")) else "", cx, cy - side * 0.22, fs_kuan, 45),  # 顶：李
                (nm[1] if len(nm) > 1 else "", cx + side * 0.22, cy, fs_kuan, 45),  # 右：范
            ]
            for ch, x, y, fs, rot in char_data:
                if not ch:
                    continue
                e.append(
                    f'<text x="{f.format(x)}" y="{f.format(y)}" font-family="{fam}" '
                    f'font-size="{f.format(fs)}" fill="{ink}" text-anchor="middle" '
                    f'dominant-baseline="central" '
                    f'transform="rotate({f.format(rot)} {f.format(x)} {f.format(y)})">{ch}</text>'
                )
        else:
            # 默认 L 形 upright 方章
            e.append(
                f'<rect x="{f.format(cx - S + bw / 2)}" y="{f.format(cy - S + bw / 2)}" '
                f'width="{f.format(2 * S - bw)}" height="{f.format(2 * S - bw)}" '
                f'fill="none" stroke="{ink}" stroke-width="{f.format(bw)}"/>'
            )
            nm = spec.get("name", "")
            # L 形：印居左上，李/范在右侧上下纵排；整体紧凑、主次分明
            # v19.3 调整：右侧两字继续放大、右移并上下顶格，与印字协调铺满
            fs_main = side * 0.54
            main_pos = (cx - side * 0.18, cy)
            fs_kuan = side * 0.30
            positions = [
                (cx + side * 0.22, cy - side * 0.19),  # 李 - 右上顶格
                (cx + side * 0.22, cy + side * 0.19),  # 范 - 右下顶格
            ]
            e.append(
                f'<text x="{f.format(main_pos[0])}" y="{f.format(main_pos[1])}" '
                f'font-family="{fam}" font-size="{f.format(fs_main)}" fill="{ink}" '
                f'text-anchor="middle" dominant-baseline="central">{spec["stamp"]}</text>'
            )
            for (x, y), ch in zip(positions, nm):
                e.append(
                    f'<text x="{f.format(x)}" y="{f.format(y)}" font-family="{fam}" '
                    f'font-size="{f.format(fs_kuan)}" fill="{ink}" '
                    f'text-anchor="middle" dominant-baseline="central">{ch}</text>'
                )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{f.format(g["W"] / PPM)}mm" '
        f'height="{f.format(g["H"] / PPM)}mm" viewBox="0 0 {g["W"]} {g["H"]}">\n'
        + "\n".join(e)
        + "\n</svg>"
    )


def _paste(cv, ch, x, y, rot, fnt, ink):
    """将单字符锚定到目标点 (x, y) 后绘制，语义与 SVG 等价：
    - 先测 ink bbox，把视觉中心平移到画布中心（SVG dominant-baseline=central 居中）；
    - 旋转角取负：PIL rotate(+θ) 为屏幕逆时针，SVG rotate(+θ) 为屏幕顺时针，方向相反需取负对齐；
    - 旋转围绕画布中心（=字符视觉中心），粘贴时画布中心对准 (x, y)。
    """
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
        tmp2.alpha_composite(
            tmp, (int(round(box / 2.0 - icx)), int(round(box / 2.0 - icy)))
        )
        tmp = tmp2
    if rot:
        tmp = tmp.rotate(-rot, resample=Image.BICUBIC, expand=True)
    cv.alpha_composite(
        tmp, (int(round(x - tmp.width / 2)), int(round(y - tmp.height / 2)))
    )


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
    ink = tuple(int(spec["ink"][i : i + 2], 16) for i in (1, 3, 5))
    cv = Image.new("RGBA", (W, H), (255, 255, 255, 255))
    d = ImageDraw.Draw(cv)

    if spec["kind"] == "circle":
        L = circle_layers(g, spec)
        Rb = L["Rb"]
        d.ellipse(
            [
                cx - L["r_border"] - L["bw"] / 2,
                cy - L["r_border"] - L["bw"] / 2,
                cx + L["r_border"] + L["bw"] / 2,
                cy + L["r_border"] + L["bw"] / 2,
            ],
            outline=ink,
            width=int(round(L["bw"])),
        )
        sep_w = max(1, int(round(max(1.2, 0.003 * Rb))))
        for sr_key in ("c1", "c2", "c3"):
            sr = L.get(sr_key)
            if sr:
                d.ellipse(
                    [cx - sr, cy - sr, cx + sr, cy + sr], outline=ink, width=sep_w
                )
        if spec.get("spec_name"):
            fnt = font_("song", L["fs_spec"])
            for ch, x, y, rot in ring_chars_full(
                spec["spec_name"],
                L["r_spec"],
                cx,
                cy,
                head_space=1,
                tail_space=1,
                seam_deg=180.0,
            ):
                if ch is None:
                    continue
                _paste(cv, ch, x, y, rot, fnt, ink)
        fnt = font_("song", L["fs_name"])
        for ch, x, y, rot in ring_chars_full(
            spec["company"],
            L["r_name"],
            cx,
            cy,
            head_space=1,
            tail_space=1,
            seam_deg=180.0,
        ):
            if ch is None:
                continue
            _paste(cv, ch, x, y, rot, fnt, ink)
        fnt = font_("song", L["fs_num"])
        for ch, x, y, rot in ring_chars_full(
            spec["number"],
            L["r_num"],
            cx,
            cy,
            head_space=1,
            tail_space=1,
            seam_deg=180.0,
        ):
            if ch is None:
                continue
            _paste(cv, ch, x, y, rot, fnt, ink)
        if spec.get("star"):
            d.polygon(star_pts(cx, cy + L["star_dy"], L["r_star"]), fill=ink)

    elif spec["kind"] == "ellipse":
        Rx, Ry = g["Rx"], g["Ry"]
        bw = spec["border_mm"] * PPM
        d.ellipse(
            [cx - Rx + bw / 2, cy - Ry + bw / 2, cx + Rx - bw / 2, cy + Ry - bw / 2],
            outline=ink,
            width=int(round(bw)),
        )
        rx_in = Rx - bw - 0.018 * Rx
        ry_in = Ry - bw - 0.018 * Ry
        asp = rx_in / ry_in
        fs_spec = 0.260 * ry_in
        ry_spec = 0.850 * ry_in
        fs_name = 0.190 * ry_in
        ry_name = 0.585 * ry_in
        fs_tax = 0.132 * ry_in
        ry_tax = 0.400 * ry_in
        sep_w = max(1, int(round(max(1.2, 0.004 * ry_in))))
        for ry_d in ((ry_spec + ry_name) / 2, (ry_name + ry_tax) / 2):
            d.ellipse(
                [cx - ry_d * asp, cy - ry_d, cx + ry_d * asp, cy + ry_d],
                outline=ink,
                width=sep_w,
            )
        for ch, x, y, rot in ellipse_ring_full(
            spec["bottom"],
            ry_spec * asp,
            ry_spec,
            cx,
            cy,
            head_space=1,
            tail_space=1,
            seam_deg=180.0,
        ):
            if ch is None:
                continue
            _paste(cv, ch, x, y, rot, font_("song", fs_spec), ink)
        for ch, x, y, rot in ellipse_ring_full(
            spec["name"],
            ry_name * asp,
            ry_name,
            cx,
            cy,
            head_space=1,
            tail_space=1,
            seam_deg=180.0,
        ):
            if ch is None:
                continue
            _paste(cv, ch, x, y, rot, font_("song", fs_name), ink)
        for ch, x, y, rot in ellipse_ring_full(
            spec["tax"],
            ry_tax * asp,
            ry_tax,
            cx,
            cy,
            head_space=1,
            tail_space=1,
            seam_deg=180.0,
        ):
            if ch is None:
                continue
            _paste(cv, ch, x, y, rot, font_("song", fs_tax), ink)

    elif spec["kind"] == "square":
        # 私章 v19: 在 upright 方章内复刻原图钻石形的 L 形/品字形排布
        S = g["S"]
        bw = spec["border_mm"] * PPM
        side = 2 * S
        layout = spec.get("layout", "L")
        nm = spec.get("name", "")

        if layout == "diamond":
            # 钻石旋转版：直接复刻原图形态
            half = side / 2 - bw / 2
            pts = []
            for i in range(4):
                ang = math.radians(45 + i * 90)
                pts.append((cx + half * math.cos(ang), cy + half * math.sin(ang)))
            d.polygon(pts, outline=ink, width=int(round(bw)))
            fs_main = side * 0.40
            fs_kuan = side * 0.28
            char_data = [
                (spec["stamp"], cx - side * 0.22, cy, fs_main, -45),   # 左：印（PIL 旋转方向与 SVG 相反）
                (nm[0] if nm else "", cx, cy - side * 0.22, fs_kuan, -45),  # 顶：李
                (nm[1] if len(nm) > 1 else "", cx + side * 0.22, cy, fs_kuan, -45),  # 右：范
            ]
            for ch, x, y, fs, rot in char_data:
                if not ch:
                    continue
                _paste(cv, ch, x, y, rot, font_("kai", fs), ink)
        else:
            # 默认 L 形 upright 方章
            d.rectangle(
                [cx - S + bw / 2, cy - S + bw / 2, cx + S - bw / 2, cy + S - bw / 2],
                outline=ink,
                width=int(round(bw)),
            )
            # v19.3 调整：右侧两字继续放大、右移并上下顶格，与印字协调铺满
            fs_main = side * 0.54
            main_pos = (cx - side * 0.18, cy)
            _paste(cv, spec["stamp"], main_pos[0], main_pos[1], 0, font_("kai", fs_main), ink)
            if nm and len(nm) >= 2:
                fs_kuan = side * 0.30
                positions = [
                    (cx + side * 0.22, cy - side * 0.19),  # 李 - 右上顶格
                    (cx + side * 0.22, cy + side * 0.19),  # 范 - 右下顶格
                ]
                for (x, y), ch in zip(positions, nm):
                    _paste(cv, ch, x, y, 0, font_("kai", fs_kuan), ink)
    return cv


def report():
    print(
        f"{'章':<5}{'D/mm':<7}{'Rb':<6}{'星R':<7}{'c1':<6}{'编号r/fs':<13}{'c2':<6}{'公司r/fs':<14}{'c3':<6}{'专名r/fs':<13}"
    )
    for name, spec in SPECS.items():
        if spec["kind"] != "circle":
            continue
        g = geom(spec)
        L = circle_layers(g, spec)
        Rb = L["Rb"]
        nu = f"{L['r_num'] / Rb:.2f}/{L['fs_num']:.0f}"
        nm = f"{L['r_name'] / Rb:.2f}/{L['fs_name']:.0f}"
        bt = f"{L['r_spec'] / Rb:.2f}/{L['fs_spec']:.0f}" if L.get("r_spec") else "-"
        c3s = f"{L['c3'] / Rb:.2f}" if L.get("c3") else "-"
        print(
            f"{name:<5}{spec['D_mm']:<7}{Rb:<6.0f}{L['r_star'] / Rb:.2f}R  "
            f"{L['c1'] / Rb:.2f}R  {nu:<13}{L['c2'] / Rb:.2f}R  {nm:<14}"
            f"{c3s:<6}{bt:<13}"
        )


def main():
    report()
    for name in SPECS:
        open(f"{OUT}/{name}_seal.svg", "w", encoding="utf-8").write(build_svg(name))
        build_png(name).convert("RGB").save(f"{OUT}/{name}_seal.png", "PNG")
    # preview.html: 直接内嵌 5 张 SVG（object/img 加载本地 SVG 易失败 -> 内嵌零依赖必显示）
    cards = []
    for n in SPECS:
        body = open(f"{OUT}/{n}_seal.svg", encoding="utf-8").read()
        # 去掉 svg 根上 mm 单位的 width/height（交给 CSS 控制显示大小），
        # 但必须保留 xmlns 与 viewBox —— 丢 viewBox 会导致缩放/定位异常。
        body = re.sub(
            r"<svg([^>]*)>",
            lambda m: (
                "<svg" + re.sub(r'\s+(width|height)="[^"]*"', "", m.group(1)) + ">"
            ),
            body,
            count=1,
        )
        cards.append(
            f'<figure><div class="stage">{body}</div>'
            f"<figcaption><b>{n}</b></figcaption></figure>"
        )
    open(f"{OUT}/preview.html", "w", encoding="utf-8").write(
        f"""<!doctype html><html lang="zh"><head><meta charset="utf-8">
<title>印章 v19</title>
<style>
body{{font:14px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif;background:#f4f5f7;padding:22px;color:#222;margin:0}}
h2{{font-size:17px;margin:0 0 18px;color:#333}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:16px;align-items:start}}
figure{{margin:0;background:#fff;border:1px solid #e2e4e8;border-radius:10px;padding:12px;text-align:center;box-shadow:0 1px 3px rgba(0,0,0,.05)}}
.stage{{height:280px;display:flex;align-items:center;justify-content:center}}
.stage svg{{max-width:100%;max-height:100%}}
figcaption{{margin-top:8px;font-size:13px;color:#444}}
</style></head><body>
<h2>印章 v19 — 私章 L 形布局优化 · 五角星顶点朝下(旋转180°) · 圆章/发票三环分层</h2>
<div class="grid">{"".join(cards)}</div>
</body></html>"""
    )
    # montage: 先按墨迹 bbox 裁掉画布白边，再按物理 mm 等比缩放 + 中线对齐
    PX_MM = 12.0
    pngs = []
    for n in SPECS:
        im = build_png(n).convert("RGB")
        im = trim_white(im)
        sp = SPECS[n]
        w_mm = (
            sp["D_mm"]
            if sp["kind"] == "circle"
            else (sp["W_mm"] if sp["kind"] == "ellipse" else sp["S_mm"])
        )
        h_mm = (
            sp["D_mm"]
            if sp["kind"] == "circle"
            else (sp["H_mm"] if sp["kind"] == "ellipse" else sp["S_mm"])
        )
        tw, th = max(24, round(w_mm * PX_MM)), max(24, round(h_mm * PX_MM))
        scale = min(tw / im.width, th / im.height)
        if abs(scale - 1.0) > 0.02:
            im = im.resize(
                (max(24, round(im.width * scale)), max(24, round(im.height * scale))),
                Image.LANCZOS,
            )
        pngs.append((n, im))
    W = sum(im.width for _, im in pngs) + 26 * (len(pngs) - 1) + 48
    H = max(im.height for _, im in pngs) + 96
    bg = Image.new("RGB", (W, H), (240, 241, 244, 255))
    x = 24
    for n, im in pngs:
        y = (H - im.height) // 2
        # 白卡底 + 阴影感边框
        bg.paste(
            (255, 255, 255), (x - 10, y - 10, x + im.width + 10, y + im.height + 10)
        )
        bg.paste(im, (x, y))
        x += im.width + 26
    bg.save(f"{OUT}/montage_v17.png", "PNG")
    print("Output:", OUT)


if __name__ == "__main__":
    main()
