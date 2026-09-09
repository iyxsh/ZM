// 审计脚本：从 manage_console.html 抽取内嵌引擎，遍历全部模板/预设做实证检测
const fs = require('fs');
const vm = require('vm');
const html = fs.readFileSync('manage_console.html', 'utf8');
const m = html.match(/<script>([\s\S]*?)<\/script>/);
if (!m) { console.error('NO SCRIPT FOUND'); process.exit(1); }
let code = m[1];
// 注入导出 + 测试逻辑到同一词法作用域
code += `
globalThis.__E = { buildSVG, geom, TEMPLATES, PRESETS, CONTEXT, ringCharsFull, ellipseRingFull, arcEven, starPts };
`;
const ctx = { globalThis: {}, console, Math, RegExp, String, Number, Array, Object, JSON, parseFloat, parseInt };
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(code, ctx, { filename: 'engine.js' });
const E = ctx.__E;

function coerce(schema, defaultsOnly) {
  const out = {};
  for (const ps of schema) {
    let v = ps.default;
    if (ps.kind === 'int') v = parseInt(v); else if (ps.kind === 'float') v = parseFloat(v);
    else if (ps.kind === 'bool') v = (v === true || v === 'true' || v === '1' || v === 1);
    out[ps.name] = v;
  }
  return out;
}

let problems = [];
const tplIds = Object.keys(E.TEMPLATES);
for (const id of tplIds) {
  const t = E.TEMPLATES[id];
  const vals = coerce(t.params);
  let spec;
  try { spec = t.build(vals); }
  catch (e) { problems.push(`[BUILD ERR] ${id}: ${e.message}`); continue; }
  let svg;
  try { svg = E.buildSVG(spec, t.title); }
  catch (e) { problems.push(`[SVG ERR] ${id}: ${e.message}`); continue; }
  const bad = [];
  if (/NaN/.test(svg)) bad.push('NaN');
  if (/undefined/.test(svg)) bad.push('undefined');
  if (/null/.test(svg)) bad.push('null');
  const textCount = (svg.match(/<text/g) || []).length;
  const widthAttr = (svg.match(/<svg[^>]*width="([^"]*)"/) || [])[1];
  const heightAttr = (svg.match(/<svg[^>]*height="([^"]*)"/) || [])[1];
  const dimNote = (widthAttr && widthAttr.endsWith('mm')) ? 'MM-UNIT' : 'px-ok';
  if (bad.length) problems.push(`[BAD CONTENT] ${id}: ${bad.join(',')}`);
  if (dimNote === 'MM-UNIT') problems.push(`[MM-UNIT] ${id}: width=${widthAttr} height=${heightAttr} -> PNG 导出将极小`);
  console.log(`${id.padEnd(20)} texts=${String(textCount).padStart(3)}  size=${widthAttr}x${heightAttr}  ${dimNote}  ${bad.join(',')||'OK'}`);
}

// 预设
for (const pid of Object.keys(E.PRESETS)) {
  const p = E.PRESETS[pid];
  let n = 0, errs = 0;
  for (const [tid, over] of p.items) {
    const t = E.TEMPLATES[tid];
    const vals = coerce(t.params);
    for (const k in over) vals[k] = over[k];
    try { const spec = t.build(vals); const svg = E.buildSVG(spec, t.title);
      if (/NaN|undefined|null/.test(svg)) { errs++; problems.push(`[PRESET BAD] ${pid}/${tid}`); }
      n++;
    } catch(e){ errs++; problems.push(`[PRESET ERR] ${pid}/${tid}: ${e.message}`); }
  }
  console.log(`preset ${pid.padEnd(18)} items=${n} errs=${errs}`);
}

console.log('\n=== PROBLEMS (' + problems.length + ') ===');
for (const p of problems) console.log(' - ' + p);
process.exit(problems.length ? 2 : 0);
