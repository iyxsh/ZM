// ============================================================
// scripts/_js_render.js —— 双引擎对拍的「JS 侧探针」
// ------------------------------------------------------------
// 从 manage_console.html 抽取内嵌 JS 引擎，读入一份 {tid: spec} JSON，
// 输出三样东西（供 scripts/dual_engine_check.py 与 Python 侧对比）：
//   svg    : 各模板对同一 spec 渲染出的 SVG 字符串
//   params : 各模板的参数 schema（name/kind/default）—— 防参数漂移
//   titles : 各模板标题
//
// 用法：node scripts/_js_render.js <specs.json>
// 说明：spec 由 Python 侧的 templates.build_spec() 生成（Python 是 oracle），
//       因此本探针只验证「同一 spec，两侧渲染结果是否一致」。
// ============================================================
'use strict';
const fs = require('fs');
const vm = require('vm');

const html = fs.readFileSync('manage_console.html', 'utf8');
// 只取纯 <script>（无属性）—— 与 test_engine.js 保持同一抽取方式
const m = html.match(/<script>([\s\S]*?)<\/script>/);
if (!m) { console.error('NO SCRIPT FOUND in manage_console.html'); process.exit(1); }

let code = m[1];
code += `
globalThis.__E = { buildSVG, TEMPLATES };
`;

const ctx = {
  globalThis: {}, console, Math, RegExp, String, Number, Array, Object, JSON,
  parseFloat, parseInt, Date, isNaN, isFinite, Set, Map, Boolean,
};
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(code, ctx, { filename: 'engine.js' });
const E = ctx.__E;

const specsPath = process.argv[2];
if (!specsPath) { console.error('usage: node scripts/_js_render.js <specs.json>'); process.exit(1); }
const specs = JSON.parse(fs.readFileSync(specsPath, 'utf8'));

const out = { svg: {}, params: {}, titles: {} };

for (const tid of Object.keys(specs)) {
  // 1) 渲染
  try { out.svg[tid] = E.buildSVG(specs[tid], tid); }
  catch (e) { out.svg[tid] = '__ERR__:' + e.message; }
  // 2) 参数 schema
  const t = E.TEMPLATES[tid];
  if (!t) { out.params[tid] = null; out.titles[tid] = null; continue; }
  out.titles[tid] = t.title;
  out.params[tid] = (t.params || []).map(p => {
    let d = p.default;
    if (p.kind === 'int') d = parseInt(d);
    else if (p.kind === 'float') d = parseFloat(d);
    else if (p.kind === 'bool') d = (d === true || d === 'true' || d === '1' || d === 1);
    return { name: p.name, kind: p.kind, default: d };
  });
}

process.stdout.write(JSON.stringify(out));
