# -*- coding: utf-8 -*-
"""印章重绘 v9.2 —— 识别原图字体后采纳（Branch A + 字体识别）。
用户提供文字：
  公司全称 = 信阳市羊山新区易雅熙世科技有限公司
  合同专用章 / 财务专用章 / 发票专用章 / 私章姓名=李范
  印章编号：公章4115090034121 / 合同4115090034123 / 财务4115090034122
  发票纳税人识别号：91411500MAEL6TU98U
字体识别结论（recognize_font.py）：
  原图公司名笔画约 24px（加盖印章特征），标准屏字约 3-4px；IoU 排名中加粗宋体最优。
  官方公章 mandated 宋体 → 采纳【华文中宋 STZhongsong（加粗宋体）】匹配印章笔宽。
  私章法人名章标准楷体 → 维持【楷体 KaiTi】。
方法：
  - 圆章：外环单圈 + 中心五角星(顶点朝上) + 星上环排公司名(华文中宋) + 星下横排"XX专用章" + 底部印章编号。
  - 发票章：椭圆(长轴水平) + 环排公司名 + 中心纳税人识别号 + 下方"发票专用章"。
  - 私章：方形 + 左侧"印" + 右侧姓名上下排列(楷体)。
  - 朝向：typographic 天然正立（星尖朝上、文字可读），即"当前校正方向"。
  - 保留各章实测印泥色。
全离线：opencv / numpy / PIL（STZhongsong + KaiTi 系统字体）。
"""
import os, math, sys
import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract_seals_v8 as v8

OUT = "seals_v9"
os.makedirs(OUT, exist_ok=True)
VIEW = 1000
C = VIEW // 2
ROUT = 410
BORDER_W = 26

COMPANY = "信阳市羊山新区易雅熙世科技有限公司"
SONG = "C:/Windows/Fonts/STZHONGS.TTF"   # 华文中宋（加粗宋体，匹配印章笔宽）
KAI = "C:/Windows/Fonts/simkai.ttf"      # 楷体（私章）

# 各章规格（ink 取自 v8 实测印泥色）
#  bottom_number = 印章防伪编号（13位，圆章底部横排）
#  center        = 发票章中心纳税人识别号
#  stamp         = 私章左侧"印"字，name 右侧上下排列
SPECS = {
    "公章": dict(kind="circle", bottom=None,        bottom_number="4115090034121", ink="#A93233", span=282, star=True,  a=330, b=330),
    "合同": dict(kind="circle", bottom="合同专用章", bottom_number="4115090034123", ink="#C03837", span=205, star=True,  a=330, b=330),
    "财务": dict(kind="circle", bottom="财务专用章", bottom_number="4115090034122", ink="#A93333", span=205, star=True,  a=330, b=330),
    "发票": dict(kind="ellipse",bottom="发票专用章", ink="#D23938", span=205, star=False, a=325, b=232,
                 center="91411500MAEL6TU98U"),
    "私章": dict(kind="square", name="李范", stamp="印", ink="#BC0F11", font="kai"),
}


def arc_chars(text, a, b, span_deg, n_over=None):
    """沿顶部圆弧布字。theta 自正上方顺时针。返回 [(ch,x,y,rot)]。
    rot 使字形"上方"指向椭圆外法线（正立可读）。"""
    n = len(text)
    if n == 1:
        thetas = [0.0]
    else:
        thetas = [-span_deg / 2 + span_deg * i / (n - 1) for i in range(n)]
    out = []
    for ch, th in zip(text, thetas):
        tr = math.radians(th)
        x = C + a * math.sin(tr)
        y = C - b * math.cos(tr)
        nx = math.sin(tr) / a
        ny = -math.cos(tr) / b
        rot = math.degrees(math.atan2(nx, -ny))
        out.append((ch, x, y, rot))
    return out


def arc_chars_right(text, a, b, span_deg, center_theta=90.0):
    """沿右侧内圈弧布字（防伪编号）。center_theta=90 即正右侧（3点钟）。
    第一个字在弧顶端（靠近 1 点钟），最后一个在弧底端（靠近 5 点钟）——从顶到底阅读。
    rot 使字形"上方"指向圆心（沿弧正立可读，逐字切线方向）。"""
    n = len(text)
    if n == 1:
        thetas = [center_theta]
    else:
        # i=0 在上端（theta 较小），i=last 在下端（theta 较大）→ 从顶到底
        thetas = [center_theta - span_deg / 2 + span_deg * i / (n - 1) for i in range(n)]
    out = []
    for ch, th in zip(text, thetas):
        tr = math.radians(th)
        x = C + a * math.sin(tr)
        y = C - b * math.cos(tr)
        nx = math.sin(tr) / a         # 外法线 x
        ny = -math.cos(tr) / b        # 外法线 y
        rot = math.degrees(math.atan2(-nx, ny))   # 字形上方朝圆心
        out.append((ch, x, y, rot))
    return out


def arc_chars_bottom(text, a, b, span_deg, center_deg=180.0):
    """沿底部内圈圆弧布字（保留备用：发票税号等场景）。
    i=0 在左下，i=last 在右下——从左到右阅读（已修正阅读顺序）。"""
    n = len(text)
    if n == 1:
        thetas = [center_deg]
    else:
        # 修正：i=0 在左侧 (theta 较大)，i=last 在右侧 (theta 较小)
        thetas = [center_deg + span_deg / 2 - span_deg * i / (n - 1) for i in range(n)]
    out = []
    for ch, th in zip(text, thetas):
        tr = math.radians(th)
        x = C + a * math.sin(tr)
        y = C - b * math.cos(tr)
        nx = math.sin(tr) / a
        ny = -math.cos(tr) / b
        rot = math.degrees(math.atan2(-nx, ny))
        out.append((ch, x, y, rot))
    return out


def font_for(name, size):
    path = KAI if name == "kai" else SONG
    return ImageFont.truetype(path, size)


def build_svg(name, spec):
    ink = spec["ink"]
    fam = "'KaiTi','STKaiti','Kaiti SC',serif" if spec.get("font") == "kai" else \
          "'STZhongsong','SimSun','STSong','Songti SC',serif"
    elems = [f'<rect width="{VIEW}" height="{VIEW}" fill="white"/>']

    # 边框
    if spec["kind"] == "square":
        side = ROUT * 2 * 0.90
        elems.append(f'<rect x="{C-side/2:.1f}" y="{C-side/2:.1f}" width="{side:.1f}" height="{side:.1f}" '
                     f'fill="none" stroke="{ink}" stroke-width="{BORDER_W}"/>')
    elif spec["kind"] == "ellipse":
        rx, ry = ROUT, ROUT * (spec["b"] / spec["a"])
        elems.append(f'<ellipse cx="{C}" cy="{C}" rx="{rx:.1f}" ry="{ry:.1f}" '
                     f'fill="none" stroke="{ink}" stroke-width="{BORDER_W}"/>')
    else:
        elems.append(f'<circle cx="{C}" cy="{C}" r="{ROUT-BORDER_W/2:.1f}" '
                     f'fill="none" stroke="{ink}" stroke-width="{BORDER_W}"/>')

    # 星
    if spec.get("star"):
        rs = 139
        elems.append(f'<path d="{v8.star_polygon(C, C, rs)}" fill="{ink}" stroke="none"/>')

    # 文字（typographic）
    if spec["kind"] == "square":
        # 私章：左侧"印" + 右侧姓名上下排列（楷体）
        # 比例按用户反馈调整：印偏小→加大到 240；姓名偏大→收到 200
        stamp = spec.get("stamp")
        nm = spec["name"]
        side = ROUT * 2 * 0.90
        fs_stamp = 240
        fs_name = 200
        if stamp:
            xs = C - side * 0.25
            elems.append(f'<text x="{xs:.1f}" y="{C}" font-family="{fam}" font-size="{fs_stamp}" '
                         f'fill="{ink}" text-anchor="middle" dominant-baseline="central">{stamp}</text>')
        xn = C + side * 0.25
        step = fs_name * 1.15
        for i, ch in enumerate(nm):
            y = C + (i - (len(nm) - 1) / 2) * step
            elems.append(f'<text x="{xn:.1f}" y="{y:.1f}" font-family="{fam}" font-size="{fs_name}" '
                         f'fill="{ink}" text-anchor="middle" dominant-baseline="central">{ch}</text>')
    else:
        a, b = spec["a"], spec["b"]
        span = spec["span"]
        # 顶部公司名
        fs_top = max(40, min(82, int(2 * math.pi * a * span / 360 / len(COMPANY) * 0.95)))
        for ch, x, y, rot in arc_chars(COMPANY, a, b, span):
            elems.append(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{fam}" font-size="{fs_top}" '
                         f'fill="{ink}" text-anchor="middle" dominant-baseline="central" '
                         f'transform="rotate({rot:.2f} {x:.1f} {y:.1f})">{ch}</text>')
        # 底部"XX专用章"（横排，紧贴星下方，给底部内圈防伪码让位）
        if spec.get("bottom"):
            fb = max(48, min(70, fs_top))
            yb = C + (b * 0.62 if spec["kind"] == "ellipse" else 155)
            elems.append(f'<text x="{C}" y="{yb:.1f}" font-family="{fam}" font-size="{fb}" '
                         f'fill="{ink}" text-anchor="middle" dominant-baseline="central">{spec["bottom"]}</text>')
        # 发票中心纳税人识别号
        if spec.get("center"):
            fc = 32
            elems.append(f'<text x="{C}" y="{C}" font-family="{fam}" font-size="{fc}" fill="{ink}" '
                         f'text-anchor="middle" dominant-baseline="central" letter-spacing="1">{spec["center"]}</text>')
        # 印章防伪编号：沿「底部内圈」弧排（GA241.9-2000：均匀排列在章面正下方）
        # 顺序 i=0 在左 → i=last 在右，左到右阅读；字形上方朝圆心（正立可读）
        if spec.get("bottom_number"):
            rn = a - 65                             # 内圈半径（公司名环 r=330 内侧，明确内圈）
            fn_ = 34
            span_n = spec.get("num_span", 110)
            for ch, x, y, rot in arc_chars_bottom(spec["bottom_number"], rn, rn * (b / a), span_n):
                elems.append(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{fam}" font-size="{fn_}" '
                             f'fill="{ink}" text-anchor="middle" dominant-baseline="central" '
                             f'transform="rotate({rot:.2f} {x:.1f} {y:.1f})">{ch}</text>')

    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {V} {V}" width="{V}" height="{V}">\n'
           .replace("{V}", str(VIEW)) + "\n".join(f"  {e}" for e in elems) + "\n</svg>\n")
    return svg, fs_top if spec["kind"] != "square" else 250


def build_png(name, spec):
    """用 PIL 渲染同一布局，供 ASCII 校验 + 交付 PNG。"""
    ink = tuple(int(spec["ink"][i:i + 2], 16) for i in (1, 3, 5)) + (255,)
    canvas = Image.new("RGBA", (VIEW, VIEW), (255, 255, 255, 255))
    d = ImageDraw.Draw(canvas)
    k = BORDER_W
    if spec["kind"] == "square":
        side = ROUT * 2 * 0.90
        d.rectangle([C - side / 2, C - side / 2, C + side / 2, C + side / 2], outline=ink, width=k)
    elif spec["kind"] == "ellipse":
        rx, ry = ROUT, int(ROUT * (spec["b"] / spec["a"]))
        d.ellipse([C - rx, C - ry, C + rx, C + ry], outline=ink, width=k)
    else:
        d.ellipse([C - (ROUT - k / 2), C - (ROUT - k / 2), C + (ROUT - k / 2), C + (ROUT - k / 2)],
                  outline=ink, width=k)
    if spec.get("star"):
        rs = 139
        pts = []
        for i in range(10):
            ang = math.pi / 2 + i * math.pi / 5
            rad = rs if i % 2 == 0 else rs * 0.382
            pts.append((C + rad * math.cos(ang), C - rad * math.sin(ang)))
        d.polygon(pts, fill=ink)

    if spec["kind"] == "square":
        stamp = spec.get("stamp"); nm = spec["name"]
        side = ROUT * 2 * 0.90
        fs_stamp, fs_name = 240, 200
        if stamp:
            _paste_char(d, canvas, stamp, C - side * 0.25, C, 0, font_for("kai", fs_stamp), ink)
        xn = C + side * 0.25
        step = fs_name * 1.15
        for i, ch in enumerate(nm):
            y = C + (i - (len(nm) - 1) / 2) * step
            _paste_char(d, canvas, ch, xn, y, 0, font_for("kai", fs_name), ink)
    else:
        a, b, span = spec["a"], spec["b"], spec["span"]
        fs_top = max(40, min(82, int(2 * math.pi * a * span / 360 / len(COMPANY) * 0.95)))
        fnt = font_for("song", fs_top)
        for ch, x, y, rot in arc_chars(COMPANY, a, b, span):
            _paste_char(d, canvas, ch, x, y, rot, fnt, ink)
        if spec.get("bottom"):
            fb = max(48, min(70, fs_top))
            yb = C + (b * 0.62 if spec["kind"] == "ellipse" else 155)
            _paste_char(d, canvas, spec["bottom"], C, yb, 0, font_for("song", fb), ink)
        if spec.get("center"):
            fc = 32
            _paste_char(d, canvas, spec["center"], C, C, 0, font_for("song", fc), ink)
        if spec.get("bottom_number"):
            rn = a - 65
            fn_ = 34
            span_n = spec.get("num_span", 110)
            for ch, x, y, rot in arc_chars_bottom(spec["bottom_number"], rn, rn * (b / a), span_n):
                _paste_char(d, canvas, ch, x, y, rot, font_for("song", fn_), ink)
    return canvas


def _paste_char(d, canvas, ch, x, y, rot, fnt, ink):
    pad = int(fnt.size * 0.4) + 8
    tmp = Image.new("RGBA", (fnt.size + pad * 2, fnt.size + pad * 2), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    td.text((pad, pad), ch, font=fnt, fill=ink)
    bb = tmp.getbbox()
    if bb:
        tmp = tmp.crop(bb)
    tmp = tmp.rotate(-rot, expand=True, resample=Image.BICUBIC)
    cx, cy = tmp.size[0] // 2, tmp.size[1] // 2
    canvas.alpha_composite(tmp, (int(round(x)) - cx, int(round(y)) - cy))


def ascii_render(canvas, cols=72, rows=34, dark_frac=0.05):
    g = np.asarray(canvas.convert("L"), dtype=np.float32)
    h, w = g.shape
    bw, bh = max(1, w // cols), max(1, h // rows)
    out = []
    for ry in range(rows):
        line = ""
        for rx in range(cols):
            block = g[ry * bh:(ry + 1) * bh, rx * bw:(rx + 1) * bw]
            frac = ((block < 150).mean() if block.size else 0)
            line += "#" if frac > dark_frac else " "
        out.append(line.rstrip())
    return "\n".join(out)


def main():
    pngs = []
    for name, spec in SPECS.items():
        svg, fs = build_svg(name, spec)
        with open(os.path.join(OUT, f"{name}_seal.svg"), "w", encoding="utf-8") as f:
            f.write(svg)
        canvas = build_png(name, spec)
        png = os.path.join(OUT, f"{name}_seal.png")
        canvas.convert("RGB").save(png)
        pngs.append((name, png))
        print("=" * 74)
        print(f"  {name}   印泥={spec['ink']}   top字号≈{fs}px  底部={spec.get('bottom')}  中心={spec.get('center')}")
        print("=" * 74)
        print(ascii_render(canvas))
    # 拼图
    imgs = [np.asarray(Image.open(p).convert("RGB")) for _, p in pngs]
    th, tw = imgs[0].shape[:2]
    pad = 24
    mont = np.full((th, (tw + pad) * len(imgs) - pad, 3), 255, np.uint8)
    for i, im in enumerate(imgs):
        mont[:, i * (tw + pad):i * (tw + pad) + tw] = im
    cv2.imwrite(os.path.join(OUT, "montage_v9.png"), mont[:, :, ::-1])
    # preview.html
    html = ['<!doctype html><html lang="zh"><head><meta charset="utf-8"><title>印章重绘预览 v9</title>',
            '<style>body{font-family:system-ui,"Microsoft YaHei",sans-serif;background:#f5f5f5;margin:0;padding:20px}',
            'h1{font-size:18px}.grid{display:flex;flex-wrap:wrap;gap:20px}',
            '.card{background:#fff;border:1px solid #ddd;border-radius:8px;padding:12px;width:320px;text-align:center}',
            '.card h3{margin:0 0 8px;font-size:15px}.stage{background:#fff;height:320px;display:flex;align-items:center;justify-content:center}',
            '.stage img{max-width:100%;max-height:100%}.hint{font-size:12px;color:#888}</style></head><body>',
            '<h1>印章矢量重绘预览 v9（国标宋体/楷体 typographic 重建）</h1>',
            '<p class="hint">文字为系统宋体/楷体按标准版式排布；拖动滑块微调整体朝向。</p><div class="grid">']
    for name, _ in pngs:
        fid = name
        html.append(f'<div class="card"><h3>{name}</h3>'
                    f'<div class="stage"><img id="img_{fid}" src="{name}_seal.svg"></div>'
                    f'<input type="range" min="-180" max="180" value="0" '
                    f'oninput="document.getElementById(\'img_{fid}\').style.transform=\'rotate(\'+this.value+\'deg)\'">'
                    f'<div class="hint">印泥={SPECS[name]["ink"]}</div></div>')
    html.append('</div></body></html>')
    with open(os.path.join(OUT, "preview.html"), "w", encoding="utf-8") as f:
        f.write("\n".join(html))
    print("\n交付目录:", OUT, "  拼图: montage_v9.png  预览: preview.html")


if __name__ == "__main__":
    main()
