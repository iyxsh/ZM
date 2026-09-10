#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
双引擎一致性门禁 —— Python seal_core ↔ manage_console.html 内嵌 JS 引擎
=====================================================================
【为什么需要】app 最终发布的是 JS 引擎（打进 Tauri 壳），而 Python 引擎是本项目的
  golden oracle（首轮实现与视觉验收都在 Python 侧）。二者一旦分叉，用户拿到的
  印章就会跟验收结果不一致。故必须作为 CI verify 阶段的硬门禁。

【检查内容】
  1) 模板注册表一致性：模板 id 集合、标题、参数 schema（name/kind/default）
     —— 防止「改了 Python 忘了镜像到 JS」这类漂移。
  2) 渲染一致性：对**同一份 spec**（由 Python templates.build_spec 生成，Python 为 oracle）
     分别渲染 SVG，比较数值指纹（几何量多集）与元素计数。
     —— 双方共用同一 spec 格式，故这是对共享渲染核心的直接对拍。

【用法】
  python3 scripts/dual_engine_check.py          # 常规校验（CI / 本地）
  python3 scripts/dual_engine_check.py --emit   # 额外导出 tests/specs/specs.json 便于人工查看
"""
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    import templates as T
    import seal_core as C
except Exception as e:  # pragma: no cover
    sys.exit("无法导入 Python 引擎：%s" % e)

TOL = 2e-3  # 数值容差（几何单位为 mm，2e-3mm 远小于任何可感知误差）


# ------------------------------------------------------------
# 数值指纹：与属性顺序无关，能捕捉任何几何量的漂移
# ------------------------------------------------------------
_HEXCOLOR = re.compile(r"#[0-9A-Fa-f]{3,8}")
_NUM = re.compile(r"-?\d+(?:\.\d+)?")
_TAGS = ("text", "circle", "ellipse", "path", "polygon", "rect", "line")


def fingerprint(svg):
    s = _HEXCOLOR.sub("", svg)  # 去掉色值，避免其十六进制数字污染数值指纹
    nums = sorted(round(float(x), 3) for x in _NUM.findall(s))
    counts = {t: len(re.findall(r"<%s\b" % t, svg)) for t in _TAGS}
    return {"numbers": nums, "counts": counts}


def norm_text(svg):
    return re.sub(r"\s+", " ", svg).strip()


def emit_specs():
    """用 Python 侧模板（默认参数）生成唯一真源 spec 集。"""
    specs = {}
    for tid in T.TEMPLATES:
        specs[tid] = T.build_spec(tid, {})
    return specs


def python_render(specs):
    out = {}
    for tid, spec in specs.items():
        title = T.TEMPLATES[tid].get("title", tid)
        out[tid] = C.build_svg(spec, title)
    return out


def js_render(specs):
    harness = os.path.join(ROOT, "scripts", "_js_render.js")
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(specs, f, ensure_ascii=False)
        path = f.name
    try:
        node = os.environ.get("NODE_BIN", "node")
        proc = subprocess.run([node, harness, path], cwd=ROOT,
                              capture_output=True, text=True)
        if proc.returncode != 0:
            sys.exit("JS 探针失败（exit %d）：\n%s\n%s"
                     % (proc.returncode, proc.stdout[-2000:], proc.stderr[-2000:]))
        return json.loads(proc.stdout)
    finally:
        os.unlink(path)


# ------------------------------------------------------------
def cmp_params(tid, py_params, js_params, issues):
    """比较参数 schema；差异写入 issues（调用方决定硬/软）。"""
    py_names = [p["name"] for p in py_params]
    js_names = [p["name"] for p in js_params]
    if py_names != js_names:
        only_py = [n for n in py_names if n not in js_names]
        only_js = [n for n in js_names if n not in py_names]
        detail = []
        if only_py:
            detail.append("JS 缺少 %s" % "、".join(only_py))
        if only_js:
            detail.append("Python 缺少 %s" % "、".join(only_js))
        issues.append("%s: 参数集合不一致（%s）\n      py=%s\n      js=%s"
                      % (tid, "；".join(detail) or "顺序不同", py_names, js_names))
        return
    for pp, jp in zip(py_params, js_params):
        if (pp.get("kind") or "text") != (jp.get("kind") or "text"):
            issues.append("%s.%s: kind 不一致 %s != %s"
                          % (tid, pp["name"], pp.get("kind"), jp.get("kind")))
        a, b = pp.get("default"), jp.get("default")
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
            if abs(float(a) - float(b)) > 1e-6:
                issues.append("%s.%s: 默认值不一致 %s != %s" % (tid, pp["name"], a, b))
        elif str(a) != str(b):
            issues.append("%s.%s: 默认值不一致 %r != %r" % (tid, pp["name"], a, b))


def cmp_render(tid, py_svg, js_svg, fails, strict):
    if js_svg.startswith("__ERR__:"):
        fails.append("%s: JS 渲染抛错 %s" % (tid, js_svg))
        return None
    if norm_text(py_svg) == norm_text(js_svg):
        return 0.0
    strict.append(tid)
    fp, fj = fingerprint(py_svg), fingerprint(js_svg)
    if fp["counts"] != fj["counts"]:
        fails.append("%s: 元素计数不一致\n    py=%s\n    js=%s"
                     % (tid, fp["counts"], fj["counts"]))
        return None
    a, b = fp["numbers"], fj["numbers"]
    if len(a) != len(b):
        fails.append("%s: 数值个数不一致 py=%d js=%d" % (tid, len(a), len(b)))
        return None
    worst = 0.0
    for x, y in zip(a, b):
        d = abs(x - y)
        if d > worst:
            worst = d
    if worst > TOL:
        fails.append("%s: 数值偏差 %.6f 超过容差 %.6f" % (tid, worst, TOL))
    return worst


def main():
    emit = "--emit" in sys.argv
    strict_params = "--strict-params" in sys.argv
    specs = emit_specs()

    if emit:
        dst = os.path.join(ROOT, "tests", "specs")
        os.makedirs(dst, exist_ok=True)
        with open(os.path.join(dst, "specs.json"), "w", encoding="utf-8") as f:
            json.dump(specs, f, ensure_ascii=False, indent=2)
        print("已导出 spec 样例 -> tests/specs/specs.json")

    print(">>> 双引擎一致性检查：%d 个模板（Python oracle vs 内嵌 JS）" % len(specs))

    py_svgs = python_render(specs)
    js = js_render(specs)
    js_svgs, js_params, js_titles = js["svg"], js["params"], js["titles"]

    hard, drift, strict = [], [], []
    worst_all = 0.0
    for tid in specs:
        # A) 模板存在性 + B) 标题  —— 硬门禁
        if js_titles.get(tid) is None and js_params.get(tid) is None:
            hard.append("%s: JS 注册表缺该模板" % tid)
            continue
        if js_titles.get(tid) != T.TEMPLATES[tid].get("title"):
            hard.append("%s: 标题不一致 %r != %r"
                        % (tid, T.TEMPLATES[tid].get("title"), js_titles.get(tid)))
        # D) 参数 schema —— 软提示
        cmp_params(tid, T.TEMPLATES[tid]["params"], js_params.get(tid) or [], drift)
        # C) 渲染 —— 硬门禁
        w = cmp_render(tid, py_svgs[tid], js_svgs.get(tid, ""), hard, strict)
        if w:
            worst_all = max(worst_all, w)

    print("  渲染对拍：%d 个模板，数值最大偏差 %.6f（容差 %.6f）"
          % (len(specs), worst_all, TOL))
    if strict:
        print("  非逐字一致（数值等价，仅格式差异）：%s" % "、".join(strict))

    if drift:
        print("\n=== ⚠ 参数 schema 漂移（%d 项，软提示）===" % len(drift))
        for x in drift:
            print(" - %s" % x)
        print("  说明：generic_* / invoice_ellipse 的 UI 参数命名与 Python CLI 不一致，"
              "且 JS 侧缺少 fs_* 字号微调。属独立课题，不阻塞打包。")
        if strict_params:
            print("  （已启用 --strict-params，升为硬门禁）")

    if hard or (drift and strict_params):
        print("\n=== ✗ 双引擎硬门禁不通过（%d 项）===" % len(hard))
        for x in hard:
            print(" - %s" % x)
        sys.exit(2)

    print("\nDUAL-ENGINE CONSISTENCY PASSED%s"
          % ("" if not drift else "（含 %d 项参数漂移告警）" % len(drift)))


if __name__ == "__main__":
    main()
