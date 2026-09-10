/* 轻量 DOM 桩：在 node 中真实执行 manage_console.html 的 UI 逻辑，
   验证颜色管理、模板切换、预设套色、项目 JSON 加载、旋转控件、
   条件字段显示、自定义模板（localStorage）等链路不报错。 */
const fs = require('fs'), vm = require('vm');
const html = fs.readFileSync('manage_console.html', 'utf8');
const code = html.match(/<script>([\s\S]*?)<\/script>/)[1];

// HTML 中静态存在的 id
const staticIds = new Set();
for (const mt of html.matchAll(/\bid="([^"]+)"/g)) staticIds.add(mt[1]);

const allEls = [];
const idReg = new Map();
const missingIds = new Set();
const DYNAMIC_OK = new Set(['pg']);   // 由 innerHTML 动态生成

class El {
  constructor(tag) {
    this.tagName = String(tag).toUpperCase();
    this.children = []; this.style = {}; this.dataset = {};
    this._cls = new Set(); this._html = ''; this.id = '';
    this.textContent = ''; this.value = ''; this.title = '';
    this.parentEl = null;
    allEls.push(this);
  }
  set className(v) { this._cls = new Set(String(v).split(/\s+/).filter(Boolean)); }
  get className() { return [...this._cls].join(' '); }
  set innerHTML(v) {
    const s = String(v);
    this._html = s;
    if (s === '') this.children = [];
    for (const mt of s.matchAll(/\bid="([^"]+)"/g)) {
      const old = idReg.get(mt[1]);
      if (old) { const i = allEls.indexOf(old); if (i >= 0) allEls.splice(i, 1); }
      const e = new El('div'); e.id = mt[1]; idReg.set(mt[1], e);
    }
  }
  get innerHTML() { return this._html; }
  appendChild(c) { if (c) c.parentEl = this; this.children.push(c); return c; }
  addEventListener() {}
  click() {}
  get classList() {
    const s = this._cls;
    return {
      add: c => s.add(c), remove: c => s.delete(c), contains: c => s.has(c),
      toggle: (c, on) => { if (on === undefined) { s.has(c) ? s.delete(c) : s.add(c); } else { on ? s.add(c) : s.delete(c); } }
    };
  }
}

const store = new Map();
const localStorage = {
  getItem: k => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: k => store.delete(k)
};

// 预建 rotCtl 旋转按钮（静态 HTML 未被桩解析，手动构造以便测试旋转控件）
const rotCtl = new El('div'); rotCtl.id = 'rotCtl'; idReg.set('rotCtl', rotCtl);
const rotBtns = [];
for (const m of html.matchAll(/<button[^>]*data-rot="(-?\d+)"[^>]*>/g)) {
  const b = new El('button'); b.dataset.rot = m[1]; b._cls.add('ghost'); rotCtl.appendChild(b); rotBtns.push(b);
}
// 预建 faceCtl（凸面/凹面）与 geoStarCtl（星角快捷键）按钮
const faceCtl = new El('div'); faceCtl.id = 'faceCtl'; idReg.set('faceCtl', faceCtl);
const faceBtns = [];
for (const m of html.matchAll(/<button[^>]*data-face="(convex|concave)"[^>]*>/g)) {
  const b = new El('button'); b.dataset.face = m[1]; b._cls.add('ghost'); faceCtl.appendChild(b); faceBtns.push(b);
}
const geoStarCtl = new El('div'); geoStarCtl.id = 'geoStarCtl'; idReg.set('geoStarCtl', geoStarCtl);
const geoStarBtns = [];
for (const m of html.matchAll(/<button[^>]*data-star="(\d+)"[^>]*>/g)) {
  const b = new El('button'); b.dataset.star = m[1]; b._cls.add('ghost'); geoStarCtl.appendChild(b); geoStarBtns.push(b);
}

const document = {
  addEventListener: (ev, cb) => { if (ev === 'DOMContentLoaded') pending.push(cb); },
  getElementById(id) {
    if (!idReg.has(id)) {
      const e = new El('div'); e.id = id; idReg.set(id, e);
      if (!staticIds.has(id) && !DYNAMIC_OK.has(id)) missingIds.add(id);
    }
    return idReg.get(id);
  },
  createElement: t => new El(t),
  querySelectorAll: sel => {
    if (sel === '.tpl') return allEls.filter(e => e._cls.has('tpl'));
    if (sel === '#form .field') {
      const form = idReg.get('form'); const out = [];
      const walk = el => { for (const c of el.children) { if (c._cls && c._cls.has('field')) out.push(c); walk(c); } };
      if (form) walk(form);
      return out;
    }
    if (sel.indexOf('rotCtl') >= 0) return rotBtns;
    if (sel.indexOf('faceCtl') >= 0) return faceBtns;
    if (sel.indexOf('geoStarCtl') >= 0) return geoStarBtns;
    return [];
  },
  querySelector: sel => {
    const mm = sel.match(/data-name="([^"]+)"/);
    if (mm) {
      const form = idReg.get('form');
      if (form) {
        const walk = el => {
          for (const c of el.children) {
            if (c.dataset && c.dataset.name === mm[1]) return c;
            const r = walk(c); if (r) return r;
          }
          return null;
        };
        return walk(form);
      }
      return null;
    }
    return null;
  }
};

const pending = [];
const sandbox = {
  document, localStorage, console, setTimeout, clearTimeout, prompt: () => '验收模板', confirm: () => true,
  Blob: class { constructor(p) { this.parts = p; } },
  URL: { createObjectURL: () => 'blob:x', revokeObjectURL: () => {} },
  Image: class { set src(v) { this._src = v; } },
  FileReader: class { readAsText(f) { this.result = f._content; setTimeout(() => this.onload && this.onload(), 0); } }
};
sandbox.window = sandbox;

vm.createContext(sandbox);
try { vm.runInContext(code, sandbox, { filename: 'console.js' }); }
catch (e) { console.log('❌ 脚本解析/初始化失败：' + e.message); process.exit(1); }

try { pending.forEach(cb => cb()); }
catch (e) { console.log('❌ DOMContentLoaded 回调抛错：' + e.message + '\n' + e.stack.split('\n').slice(0, 4).join('\n')); process.exit(1); }

const $ = id => document.getElementById(id);
const problems = [];
function chk(name, fn) {
  try { const r = fn(); if (r) problems.push(name + ' → ' + r); else console.log('  ✓ ' + name); }
  catch (e) { problems.push(name + ' → 抛错：' + e.message); }
}

console.log('\n=== UI 链路实测 ===');

// 1. 初始渲染
chk('初始渲染 current_official', () => {
  const svg = $('preview').dataset.svg;
  if (!svg || !svg.startsWith('<svg')) return '预览未生成（toast: ' + $('toast').textContent + '）';
  if (!/width="\d+"\s+height="\d+"/.test(svg)) return 'SVG 尺寸非像素单位';
  return null;
});

// 2. 统一基准：默认无旋转（0°）+ 不套整体旋转；五角星默认顶点朝上（引擎层校验）
chk('统一基准：默认 0°（无整体旋转，星朝上）', () => {
  if ($('rotVal').textContent !== '0°') return '读数应为0°，实为 ' + $('rotVal').textContent;
  if ($('preview').dataset.svg.includes('<g transform="rotate(')) return '默认不应套整体旋转变换';
  return null;
});
chk('点击旋转按钮生效（下载与预览一致）', () => {
  const b = rotBtns.find(x => x.dataset.rot === '90');
  if (!b || !b.onclick) return '旋转按钮未接线';
  b.onclick();
  if ($('rotVal').textContent !== '90°') return '读数未更新：' + $('rotVal').textContent;
  if (!$('preview').dataset.svg.includes('rotate(90')) return 'SVG 未应用 90° 旋转';
  return null;
});
chk('负角度 -90 映射为 270°', () => {
  const b = rotBtns.find(x => x.dataset.rot === '-90'); b.onclick();
  if ($('rotVal').textContent !== '270°') return '读数应为270°，实为 ' + $('rotVal').textContent;
  if (!$('preview').dataset.svg.includes('rotate(270')) return 'SVG 未应用 270° 旋转';
  return null;
});

// 3. 颜色管理
chk('点击预设色板改色', () => {
  const sw = $('palette').children[0]; if (!sw) return '色板未构建';
  sw.onclick();
  if (!$('preview').dataset.svg.includes('#B01F24')) return '改色未生效到 SVG';
  if ($('inkHex').value !== '#B01F24') return 'HEX 输入框未同步';
  return null;
});
chk('HEX 文本框输入改色', () => {
  $('inkHex').value = '#123456'; $('inkHex').oninput();
  if (!$('preview').dataset.svg.includes('#123456')) return 'HEX 输入未生效';
  if ($('inkColor').value !== '#123456') return '取色器未同步';
  return null;
});
chk('非法 HEX 被忽略', () => {
  const before = $('preview').dataset.svg;
  $('inkHex').value = '#12'; $('inkHex').oninput();
  if ($('preview').dataset.svg !== before) return '非法值污染了渲染';
  return null;
});
chk('收藏当前色并持久化', () => {
  $('addFav').onclick();
  const raw = store.get('zm_seal_fav_inks');
  if (!raw || !raw.includes('#123456')) return '未写入 localStorage：' + raw;
  if ($('favPalette').children.length !== 1) return '收藏色板未渲染';
  $('addFav').onclick();
  if (JSON.parse(store.get('zm_seal_fav_inks')).length !== 1) return '重复收藏未去重';
  return null;
});
chk('清空收藏色', () => {
  $('clearFav').onclick();
  if (JSON.parse(store.get('zm_seal_fav_inks') || '[]').length !== 0) return '未清空';
  $('clearFav').onclick();
  return null;
});

// 4. 模板切换时颜色同步
chk('切换模板同步默认印泥色', () => {
  const tpl = allEls.filter(e => e._cls.has('tpl')).find(e => e.dataset.id === 'invoice_ellipse');
  if (!tpl) return '模板树未构建';
  tpl.onclick();
  if ($('inkColor').value !== '#C0392B') return 'invoice_ellipse 默认色应为 #C0392B，实为 ' + $('inkColor').value;
  if (!$('preview').dataset.svg.includes('#C0392B')) return '预览未用默认色';
  return null;
});

// 5. 条件字段：通用圆章，尺寸档切到自定义后 size_custom 显示 + 提示出现
chk('通用模板尺寸条件字段+自定义提示', () => {
  const tpl = allEls.filter(e => e._cls.has('tpl')).find(e => e.dataset.id === 'generic_round');
  if (!tpl) return '模板树未构建';
  tpl.onclick();
  const sc = document.querySelector('#form [data-name="size_custom"]');
  if (!sc) return 'size_custom 字段不存在';
  const field = allEls.find(f => f._cls && f._cls.has('field') && f.children.includes(sc));
  if (!field) return '未找到字段容器';
  if (field.style.display !== 'none') return '非自定义时 size_custom 应隐藏';
  const sm = document.querySelector('#form [data-name="size_mode"]');
  sm.value = '自定义(mm)'; sm.oninput();
  if (field.style.display === 'none') return '切到自定义后 size_custom 应显示';
  // 自定义尺寸取非标值（38，非国标档）→ 触发比例调整提示
  const sc2 = document.querySelector('#form [data-name="size_custom"]');
  sc2.value = '38'; sc2.oninput();
  if ($('tplNote').style.display !== 'block') return '自定义尺寸提示未显示';
  if (!$('tplNote').textContent.includes('自定义')) return '提示内容缺失';
  // 自定义尺寸取国标值（42）→ 不应再提示
  sc2.value = '42'; sc2.oninput();
  if ($('tplNote').style.display !== 'none') return '国标尺寸不应提示';
  return null;
});

// 6. 表单不重复出现 ink 字段
chk('表单不重复出现 ink 字段', () => {
  if (document.querySelector('#form [data-name="ink"]')) return '表单中仍存在 ink 输入框';
  if (!document.querySelector('#form [data-name="company"]')) return '表单未构建 company 字段';
  return null;
});

// 7. 预设套章 + 整套改色
chk('预设套章生成', () => {
  const p = allEls.filter(e => e._cls.has('p'))[0];
  if (!p) return '预设列表未构建';
  p.onclick();
  if (!$('pg').children.length) return '套章网格为空';
  return null;
});
chk('套用颜色到本套', () => {
  $('presetInk').value = '#0000AA';
  $('presetApply').onclick();
  const grid = $('pg');
  if (!grid.children.length) return '套色后网格为空';
  if (!grid.children.every(f => String(f.innerHTML).includes('#0000AA'))) return '套色未应用到全部印章';
  return null;
});

// 8. 自定义模板：另存 + 加载回环（含旋转恢复）
chk('另存为自定义模板', () => {
  const tpl = allEls.filter(e => e._cls.has('tpl')).find(e => e.dataset.id === 'current_official');
  tpl.onclick();
  const b = rotBtns.find(x => x.dataset.rot === '90'); b.onclick(); // 旋转 90 后保存
  $('saveTpl').onclick();
  const raw = store.get('zm_custom_templates');
  if (!raw || !raw.includes('验收模板')) return '未写入 localStorage：' + raw;
  if ($('customList').children.length < 1) return '列表未渲染';
  return null;
});
chk('加载自定义模板回环（参数+旋转恢复）', () => {
  const item = $('customList').children[0];
  if (!item || !item.onclick) return '自定义模板项无点击';
  item.onclick();
  const svg = $('preview').dataset.svg;
  if (!svg) return '加载后预览为空';
  if ($('rotVal').textContent !== '90°') return '加载后旋转未恢复：' + $('rotVal').textContent;
  if (!svg.includes('rotate(90')) return '加载后 SVG 未应用旋转';
  return null;
});
chk('删除自定义模板', () => {
  const before = $('customList').children.length;
  const item = $('customList').children[0];
  // 触发删除（✕ 是 item 的最后一个子 span）
  const del = item.children[item.children.length - 1];
  if (!del || !del.onclick) return '删除按钮未接线';
  del.onclick({ stopPropagation(){} });
  if ($('customList').children.length !== before - 1) return '删除后数量未减';
  return null;
});

// 9. 统一几何微调（geo）
chk('文字/数字环绕方向翻转生效', () => {
  const tpl = allEls.filter(e => e._cls.has('tpl')).find(e => e.dataset.id === 'official_round');
  if (!tpl) return '模板树未构建';
  tpl.onclick();
  const before = $('preview').dataset.svg;
  const gd = $('geoNumDir'); gd.value = '1'; gd.oninput();
  if (before === $('preview').dataset.svg) return '数字环绕方向切换未改变渲染';
  const gtd = $('geoTextDir'); gtd.value = '-1'; gtd.oninput();
  if (/NaN|undefined/.test($('preview').dataset.svg)) return '翻转后 SVG 异常';
  return null;
});
chk('五角星旋转角滑杆 + 快捷键生效', () => {
  const tpl = allEls.filter(e => e._cls.has('tpl')).find(e => e.dataset.id === 'official_round');
  tpl.onclick();
  const before = $('preview').dataset.svg;
  const sr = $('geoStarRot'); sr.value = '36'; sr.oninput();
  if ($('geoStarVal').textContent !== '36°') return '星角读数未更新：' + $('geoStarVal').textContent;
  if (before === $('preview').dataset.svg) return '星自转未改变渲染';
  const b = geoStarBtns.find(x => x.dataset.star === '180'); if (!b) return '星角快捷键缺失';
  b.onclick();
  if (String($('geoStarRot').value) !== '180') return '快捷键未写入滑杆';
  return null;
});
chk('几何微调重置全部', () => {
  $('geoReset').onclick();
  if (String($('geoTextDir').value || '') !== '') return 'text_dir 未重置';
  if (String($('geoNumDir').value || '') !== '') return 'num_dir 未重置';
  if (String($('geoStarRot').value || '0') !== '0') return 'star_rot 未重置';
  return null;
});

// 10. 印面效果（凸面/凹面）
chk('切换凹面(白文)生效并持久化', () => {
  const tpl = allEls.filter(e => e._cls.has('tpl')).find(e => e.dataset.id === 'official_round');
  tpl.onclick();
  const convex = $('preview').dataset.svg;
  const kb = faceBtns.find(x => x.dataset.face === 'concave'); if (!kb) return '凹面按钮缺失';
  kb.onclick();
  const concave = $('preview').dataset.svg;
  if (convex === concave) return '凹面切换未改变渲染';
  if (concave.indexOf('#FFFFFF') < 0) return '凹面未产生白描边';
  // 关键断言：凹面下「每一个」文字元素都必须是白色（用户反馈"凹面文字仍与凸面一致"的回归护栏）
  const tfs = [...concave.matchAll(/<text[^>]*fill="(#[0-9A-Fa-f]{6})"[^>]*>/g)].map(m => m[1].toUpperCase());
  if (!tfs.length) return '凹面 SVG 中未找到文字元素';
  const nonWhite = tfs.filter(c => c !== '#FFFFFF');
  if (nonWhite.length) return `凹面下仍有 ${nonWhite.length}/${tfs.length} 个文字元素非白色：${[...new Set(nonWhite)].join(',')}`;
  // 关键断言：凹面必须"整章水平镜像"——实物印章正面是反字（印版），盖印后才转正
  if (concave.indexOf('matrix(-1 0 0 1') < 0) return '凹面未应用水平镜像（反字）';
  // 凸面下必须没有白色文字、且不得带镜像（反向验证）
  const kts = [...convex.matchAll(/<text[^>]*fill="(#[0-9A-Fa-f]{6})"[^>]*>/g)].map(m => m[1].toUpperCase());
  if (kts.some(c => c === '#FFFFFF')) return '凸面下出现白色文字';
  if (convex.indexOf('matrix(-1 0 0 1') >= 0) return '凸面不应带镜像变换';
  if (store.get('zm_seal_face') !== 'concave') return '未持久化印面偏好';
  if ($('faceVal').textContent !== '凹面') return '印面读数未更新';
  const cb = faceBtns.find(x => x.dataset.face === 'convex'); cb.onclick();
  if ($('preview').dataset.svg.indexOf('#FFFFFF') >= 0) return '切回凸面后仍含白描边';
  if ($('faceVal').textContent !== '凸面') return '切回凸面读数未更新';
  return null;
});

// 11. 项目 JSON 加载回显
async function testLoad() {
  return new Promise(res => {
    const proj = { template: 'official_round', params: { company: '蓝章测试有限公司', ink: '#1F4E9B' } };
    $('fileProj').onchange({ target: { files: [{ _content: JSON.stringify(proj) }], value: '' } });
    setTimeout(() => {
      const svg = $('preview').dataset.svg;
      const companyEl = document.querySelector('#form [data-name="company"]');
      const charsOk = [...'蓝章测试有限公司'].every(c => svg.includes(c));
      const ok = svg.includes('#1F4E9B') && charsOk
        && companyEl && companyEl.value === '蓝章测试有限公司'
        && $('inkColor').value === '#1F4E9B';
      console.log(ok ? '  ✓ 项目 JSON 加载并回显表单' : '  ✗ 项目 JSON 加载失败（svg含色=' + svg.includes('#1F4E9B') + ' 公司回显=' + (companyEl && companyEl.value) + ' inkColor=' + $('inkColor').value + '）');
      if (!ok) problems.push('项目 JSON 加载回显失败');
      res();
    }, 30);
  });
}

// 10. 保存/下载不报错
chk('保存项目 JSON', () => { $('saveProj').onclick(); return null; });
chk('下载 SVG/PNG 不报错', () => { $('dlSvg').onclick(); $('dlPng').onclick(); return null; });

testLoad().then(() => {
  console.log('\n=== 缺失的 id（JS 引用但 HTML 中不存在）===');
  console.log(missingIds.size ? '  ' + [...missingIds].join(', ') : '  （无）');
  if (missingIds.size) problems.push('缺失 id：' + [...missingIds].join(','));
  console.log('\n=== 问题 (' + problems.length + ') ===');
  problems.forEach(p => console.log('  ✗ ' + p));
  console.log(problems.length ? '\n结果：仍有 ' + problems.length + ' 项需修复' : '\n结果：管理台 UI 全部链路通过 ✓');
  process.exit(problems.length ? 1 : 0);
});
