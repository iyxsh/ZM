# -*- coding: utf-8 -*-
"""印章管理台（离线 CLI，无 web 服务）。

用法:
  python manage.py list                      列出所有模板与预设
  python manage.py show <模板id>             查看模板详情/参数/规范出处
  python manage.py standards                 打印联网调研的印章规范摘要
  python manage.py gen <模板id> [选项]       生成单枚印章
  python manage.py preset <预设名> [选项]    批量生成一套印章
  python manage.py interactive               交互式引导生成

gen / preset 通用选项:
  --out DIR            输出目录(默认 ./seals_out)
  --name NAME          单枚文件名前缀(默认用模板标题)
  --param k=v         覆盖参数(可重复)；如 --param company=某某公司
  --params FILE.json  从 JSON 文件载入参数字典(合并到默认参数)
  --company/--number/--tax/--name  常用参数快捷写法

示例:
  python manage.py gen invoice_ellipse --param company="信阳某公司" --param tax=91411500MAEL6TU98U
  python manage.py preset standard_company --out ./seals_out
"""

import argparse
import json
import os
import re
import sys

import seal_core as core
import templates as T


def _print_table(rows, headers):
    widths = [len(h) for h in headers]
    for r in rows:
        for i, c in enumerate(r):
            widths[i] = max(widths[i], len(str(c)))
    line = "  ".join(h.ljust(widths[i]) for i, h in enumerate(headers))
    print(line)
    print("-" * len(line))
    for r in rows:
        print("  ".join(str(c).ljust(widths[i]) for i, c in enumerate(r)))


def cmd_list(args):
    print("\n=== 模板库（样式模版）===")
    cats = {}
    for tid, t in T.TEMPLATES.items():
        cats.setdefault(t["category"], []).append((tid, t))
    for cat, items in cats.items():
        print(f"\n[{cat}]")
        rows = [(tid, t["title"], t["desc"]) for tid, t in items]
        _print_table(rows, ["id", "名称", "说明"])
    print("\n=== 预设（批量套章）===")
    rows = [(pid, p["title"], p["desc"]) for pid, p in T.PRESETS.items()]
    _print_table(rows, ["id", "名称", "说明"])
    print("\n提示: 用 `show <id>` 看参数与规范；`gen <id> --param ...` 生成。")


def cmd_show(args):
    t = T.TEMPLATES.get(args.id)
    if not t:
        print(f"未找到模板: {args.id}"); return 1
    print(f"\n模板: {args.id}")
    print(f"  名称: {t['title']}")
    print(f"  分类: {t['category']}")
    print(f"  说明: {t['desc']}")
    print(f"  规范: {t['standard']}")
    print("  参数:")
    for ps in t["params"]:
        opt = "（可选）" if ps.get("optional") else ""
        pat = f" 格式:{ps['pattern']}" if ps.get("pattern") else ""
        ch = f" 选项:{ps['choices']}" if ps.get("choices") else ""
        print(f"    - {ps['name']} ({ps['kind']}) 默认={ps.get('default')!r} {opt}{pat}{ch} —— {ps.get('label','')}")
    return 0


def cmd_standards(args):
    print("""
=== 印章规范调研摘要（本轮联网核验）===

[1] 国发〔1999〕25号《国务院关于国家行政机关和企业事业单位社会团体印章管理的规定》
    - 单位公章：圆形，直径按级别 4.2~6cm，中央刊五角星(省部级以上刊国徽)，名称自左而右环行。
    - 法定代表人名章：方形 20×20mm，楷体/隶书，2字姓名+之印 / 3字姓名+印 自右向左竖排。

[2] 国家税务总局公告2011年第7号《发票专用章式样》
    - 形状椭圆，长轴40mm、短轴30mm、边宽1mm，印色红。
    - 中央刊统一社会信用代码/税号(18位, Arial, 字高3.7mm)；外刊单位名称(仿宋, 字高4.2mm)；
      下刊"发票专用章"(字高4.6mm)；多枚时正下方刊顺序编码(1)(2)。

[3] 多地政府采购公告技术参数（玉山/伊春/达州/横峰/万年/崇仁/临川/湾里/潜山）
    - 企业公章：圆⌀42, 边框1~1.2mm, 五角星⌀14, 名称环排+13位备案编码下弧, 宋体。
    - 合同专用章：圆⌀42, 五角星, 名称环排+横排"合同专用章"。
    - 财务专用章：圆⌀38 或 方25²（地区差异），专用章名+名称/编码。
    - 发票专用章：椭圆40×30, 税号居中+名称环排+"发票专用章"。

注意: 各地公安机关备案细则存在差异；正式刻制须遵当地公安/市场监管备案要求。本工具仅作样式生成参考。
""")


def _load_params(args):
    params = {}
    if getattr(args, "params", None):
        with open(args.params, encoding="utf-8") as f:
            params.update(json.load(f))
    for key in ("company", "number", "tax", "name"):
        val = getattr(args, key, None)
        if val:
            params[key] = val
    for kv in (getattr(args, "param", None) or []):
        if "=" not in kv:
            print(f"忽略无效 --param (缺=): {kv}"); continue
        k, v = kv.split("=", 1)
        params[k.strip()] = v.strip()
    return params


def _validate(t, params):
    for ps in t["params"]:
        if ps.get("optional"):
            continue
        if params.get(ps["name"]) in (None, ""):
            print(f"缺少必填参数: {ps['name']} ({ps.get('label','')})")
            return False
        if ps.get("pattern"):
            import re as _re
            if not _re.match(ps["pattern"], str(params[ps["name"]])):
                print(f"参数 {ps['name']} 格式不符 {ps['pattern']}: {params[ps['name']]!r}")
                return False
    return True


def _write_outputs(out_dir, items, title):
    """items = [(name, spec)]；写出 SVG/PNG + montage + preview.html。"""
    os.makedirs(out_dir, exist_ok=True)
    for name, spec in items:
        svg = core.build_svg(spec, name)
        open(os.path.join(out_dir, f"{name}_seal.svg"), "w", encoding="utf-8").write(svg)
        core.build_png(spec).convert("RGB").save(os.path.join(out_dir, f"{name}_seal.png"), "PNG")
    montage = core.make_montage(items)
    montage.save(os.path.join(out_dir, "montage.png"), "PNG")
    html = core.make_preview_html(items, title)
    open(os.path.join(out_dir, "preview.html"), "w", encoding="utf-8").write(html)
    print(f"  已写出 {len(items)} 枚 -> {out_dir}/")
    print(f"    SVG/PNG: {', '.join(n+'_seal.svg' for n,_ in items)}")
    print(f"    汇总图: montage.png | 预览: preview.html")


def cmd_gen(args):
    t = T.TEMPLATES.get(args.id)
    if not t:
        print(f"未找到模板: {args.id}"); return 1
    params = _load_params(args)
    # 合并模板默认（build_spec 内部也会补默认，这里先补一遍用于校验）
    merged = {}
    for ps in t["params"]:
        merged[ps["name"]] = params.get(ps["name"], ps.get("default"))
    T._coerce_types(t["params"], merged)
    if not _validate(t, merged):
        return 1
    spec = T.build_spec(args.id, params)
    name = args.name or re.sub(r"[^\w一-鿿]+", "_", t["title"])
    _write_outputs(args.out, [(name, spec)], f"{t['title']} · 预览")
    return 0


def cmd_preset(args):
    p = T.PRESETS.get(args.id)
    if not p:
        print(f"未找到预设: {args.id}"); return 1
    base = _load_params(args)
    items = []
    for tid, over in p["items"]:
        params = dict(base)
        params.update(over)
        t = T.TEMPLATES[tid]
        merged = {ps["name"]: params.get(ps["name"], ps.get("default")) for ps in t["params"]}
        T._coerce_types(t["params"], merged)
        if not _validate(t, merged):
            return 1
        spec = T.build_spec(tid, params)
        items.append((tid, spec))
    _write_outputs(args.out, items, f"{p['title']} · 预览")
    return 0


def cmd_interactive(args):
    print("=== 印章管理台 · 交互模式 ===")
    tids = list(T.TEMPLATES.keys())
    print("\n可选模板:")
    for i, tid in enumerate(tids, 1):
        print(f"  {i:2d}. {tid}  —— {T.TEMPLATES[tid]['title']}")
    while True:
        try:
            sel = input("\n选择模板编号(或 q 退出): ").strip()
        except (EOFError, KeyboardInterrupt):
            print(); return 0
        if sel.lower() in ("q", "quit", "exit"):
            return 0
        if not sel.isdigit() or int(sel) not in range(1, len(tids) + 1):
            print("无效选择"); continue
        tid = tids[int(sel) - 1]
        t = T.TEMPLATES[tid]
        print(f"\n--- {t['title']} ---\n{t['desc']}\n规范: {t['standard']}")
        params = {}
        for ps in t["params"]:
            dv = ps.get("default", "")
            prompt = f"  {ps['label']}({ps['name']}, {ps['kind']})"
            if ps.get("optional"):
                prompt += " [可选]"
            prompt += f" [默认: {dv}] : "
            try:
                val = input(prompt).strip()
            except (EOFError, KeyboardInterrupt):
                print(); return 0
            params[ps["name"]] = val if val else dv
        if not _validate(t, params):
            print("参数校验失败，请重试"); continue
        spec = T.build_spec(tid, params)
        out = args.out
        os.makedirs(out, exist_ok=True)
        nm = re.sub(r"[^\w一-鿿]+", "_", t["title"])
        # 交互模式单枚也产出 montage+preview 便于查看
        _write_outputs(out, [(nm, spec)], f"{t['title']} · 预览")
        again = input("\n继续生成其他印章? (y/n) [y]: ").strip().lower()
        if again in ("n", "no", "否"):
            return 0


def main():
    ap = argparse.ArgumentParser(description="印章管理台（离线 CLI）")
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("list", help="列出模板与预设")
    sub.add_parser("standards", help="打印规范调研摘要")

    p_show = sub.add_parser("show", help="查看模板详情")
    p_show.add_argument("id")

    p_gen = sub.add_parser("gen", help="生成单枚印章")
    p_gen.add_argument("id")
    p_gen.add_argument("--out", default="./seals_out")
    p_gen.add_argument("--name", default=None, help="输出文件名前缀")
    p_gen.add_argument("--param", action="append", help="k=v 覆盖参数")
    p_gen.add_argument("--params", default=None, help="JSON 参数字典文件")
    p_gen.add_argument("--company", default=None)
    p_gen.add_argument("--number", default=None)
    p_gen.add_argument("--tax", default=None)

    p_pre = sub.add_parser("preset", help="批量生成预设套章")
    p_pre.add_argument("id")
    p_pre.add_argument("--out", default="./seals_out")
    p_pre.add_argument("--param", action="append", help="k=v 覆盖参数(合并到每枚)")
    p_pre.add_argument("--params", default=None, help="JSON 参数字典文件")

    p_i = sub.add_parser("interactive", help="交互式引导")
    p_i.add_argument("--out", default="./seals_out")

    args = ap.parse_args()
    if not args.cmd:
        ap.print_help()
        return 0
    dispatch = {
        "list": cmd_list,
        "standards": cmd_standards,
        "show": cmd_show,
        "gen": cmd_gen,
        "preset": cmd_preset,
        "interactive": cmd_interactive,
    }
    return dispatch[args.cmd](args) or 0


if __name__ == "__main__":
    sys.exit(main())
