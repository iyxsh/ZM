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

console.log('\n=== 统一几何微调 / 印面效果审计 ===');
for (const id of tplIds) {
  const t = E.TEMPLATES[id];
  const vals = coerce(t.params);
  let spec;
  try { spec = t.build(vals); } catch (e) { problems.push(`[BUILD ERR] ${id}`); continue; }
  const convex = E.buildSVG(spec, t.title);
  const concave = E.buildSVG({ ...spec, face: 'concave' }, t.title);
  const geoAdv = E.buildSVG({ ...spec, geo: { text_dir: -1, num_dir: -1, text_flip: true, num_flip: true, star_rot: 36 } }, t.title);
  const bad = [];
  if (/NaN|undefined|null/.test(concave)) bad.push('concave-NaN');
  if (/NaN|undefined|null/.test(geoAdv)) bad.push('geo-NaN');
  if (convex === concave) bad.push('concave无差异');
  if (convex.indexOf('#FFFFFF') >= 0) bad.push('convex含白描边');
  if (concave.indexOf('#FFFFFF') < 0) bad.push('concave无白描边');
  // 凹面 = 实物印章正面：必须①整章水平镜像（反字）②所有文字为白（白文）
  if (concave.indexOf('matrix(-1 0 0 1') < 0) bad.push('concave无水平镜像');
  if (convex.indexOf('matrix(-1 0 0 1') >= 0) bad.push('convex误带镜像');
  const tfs = [...concave.matchAll(/<text[^>]*fill="(#[0-9A-Fa-f]{6})"[^>]*>/g)].map(m => m[1].toUpperCase());
  if (!tfs.length) bad.push('concave无文字');
  else if (tfs.some(c => c !== '#FFFFFF')) bad.push('concave存在非白文字');
  if (bad.length) problems.push(`[GEO/FACE BAD] ${id}: ${bad.join(',')}`);
  console.log(`${id.padEnd(20)} convex≠concave=${convex !== concave}  concave-white=${concave.indexOf('#FFFFFF') >= 0}  concave-mirror=${concave.indexOf('matrix(-1 0 0 1') >= 0}  geo-ok=${!/NaN|undefined|null/.test(geoAdv)}`);
}
// 逐模板验证：环绕方向翻转确实改变字符坐标；五角星自转确实改变顶点
for (const tid of ['official_round', 'current_official', 'invoice_ellipse', 'generic_round']) {
  const t = E.TEMPLATES[tid]; const vals = coerce(t.params); const spec = t.build(vals);
  const base = E.buildSVG(spec, tid);
  const flip = E.buildSVG({ ...spec, geo: { text_dir: -1, num_dir: -1 } }, tid);
  if (base === flip) problems.push(`[GEO NOEFFECT] ${tid}: 环绕方向翻转未生效`);
  if (spec.star) {
    const s0 = E.buildSVG(spec, tid);
    const sr = E.buildSVG({ ...spec, geo: { star_rot: 36 } }, tid);
    if (s0 === sr) problems.push(`[GEO NOEFFECT] ${tid}: 星自转未生效`);
  }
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
