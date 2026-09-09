/* 轻量 DOM 桩：在 node 中真实执行 manage_console.html 的 UI 逻辑，
   验证颜色管理、模板切换、预设套色、项目 JSON 加载等链路不报错。 */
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
    allEls.push(this);
  }
  set className(v) { this._cls = new Set(String(v).split(/\s+/).filter(Boolean)); }
  get className() { return [...this._cls].join(' '); }
  set innerHTML(v) {
    const s = String(v);
    this._html = s;
    if (s === '') this.children = [];
    // 模拟真实 DOM：innerHTML 覆盖会销毁并重建其中的具名子节点
    for (const mt of s.matchAll(/\bid="([^"]+)"/g)) {
      const old = idReg.get(mt[1]);
      if (old) { const i = allEls.indexOf(old); if (i >= 0) allEls.splice(i, 1); }
      const e = new El('div'); e.id = mt[1]; idReg.set(mt[1], e);
    }
  }
  get innerHTML() { return this._html; }
  appendChild(c) { this.children.push(c); return c; }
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
    return [];
  },
  querySelector: sel => {
    const mm = sel.match(/data-name="([^"]+)"/);
    if (mm) {
      // 真实 DOM 中该选择器限定在 #form 后代内，这里同样只搜当前 form 的后代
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
  document, localStorage, console, setTimeout, clearTimeout,
  Blob: class { constructor(p) { this.parts = p; } },
  URL: { createObjectURL: () => 'blob:x', revokeObjectURL: () => {} },
  Image: class { set src(v) { this._src = v; } },
  FileReader: class {
    readAsText(f) { this.result = f._content; setTimeout(() => this.onload && this.onload(), 0); }
  }
};
sandbox.window = sandbox;

vm.createContext(sandbox);
try { vm.runInContext(code, sandbox, { filename: 'console.js' }); }
catch (e) { console.log('❌ 脚本解析/初始化失败：' + e.message); process.exit(1); }

// 触发 DOMContentLoaded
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

// 2. 颜色管理：点击预设色板第一格
chk('点击预设色板改色', () => {
  const sw = $('palette').children[0];
  if (!sw) return '色板未构建';
  sw.onclick();
  const svg = $('preview').dataset.svg;
  if (!svg.includes('#B01F24')) return '改色未生效到 SVG';
  if ($('inkHex').value !== '#B01F24') return 'HEX 输入框未同步';
  return null;
});

// 3. HEX 文本输入
chk('HEX 文本框输入改色', () => {
  $('inkHex').value = '#123456'; $('inkHex').oninput();
  if (!$('preview').dataset.svg.includes('#123456')) return 'HEX 输入未生效';
  if ($('inkColor').value !== '#123456') return '取色器未同步';
  return null;
});

// 4. 非法 HEX 应被忽略
chk('非法 HEX 被忽略', () => {
  const before = $('preview').dataset.svg;
  $('inkHex').value = '#12'; $('inkHex').oninput();
  if ($('preview').dataset.svg !== before) return '非法值污染了渲染';
  return null;
});

// 5. 收藏色 + localStorage 持久化
chk('收藏当前色并持久化', () => {
  $('addFav').onclick();
  const raw = store.get('zm_seal_fav_inks');
  if (!raw || !raw.includes('#123456')) return '未写入 localStorage：' + raw;
  if ($('favPalette').children.length !== 1) return '收藏色板未渲染';
  $('addFav').onclick();  // 重复收藏应去重
  if (JSON.parse(store.get('zm_seal_fav_inks')).length !== 1) return '重复收藏未去重';
  return null;
});

// 6. 清空收藏
chk('清空收藏色', () => {
  $('clearFav').onclick();
  if (JSON.parse(store.get('zm_seal_fav_inks') || '[]').length !== 0) return '未清空';
  $('clearFav').onclick();  // 空表再清一次不应崩
  return null;
});

// 7. 模板切换时颜色同步到该模板默认色
chk('切换模板同步默认印泥色', () => {
  const tpl = allEls.filter(e => e._cls.has('tpl')).find(e => e.dataset.id === 'invoice_ellipse');
  if (!tpl) return '模板树未构建';
  tpl.onclick();
  if ($('inkColor').value !== '#C0392B') return 'invoice_ellipse 默认色应为 #C0392B，实为 ' + $('inkColor').value;
  if (!$('preview').dataset.svg.includes('#C0392B')) return '预览未用默认色';
  return null;
});

// 8. 表单不再重复出现 ink 字段（由颜色面板统一控制）
chk('表单不重复出现 ink 字段', () => {
  const has = allEls.some(e => e.dataset.name === 'ink' && $('form').children.includes(e));
  if (has) return '表单中仍存在 ink 输入框';
  const hasCompany = allEls.some(e => e.dataset.name === 'company' && $('form').children.includes(e));
  if (!hasCompany) return '表单未构建 company 字段';
  return null;
});

// 9. 预设套章 + 整套改色
chk('预设套章生成', () => {
  const p = allEls.filter(e => e._cls.has('p'))[0];
  if (!p) return '预设列表未构建';
  p.onclick();
  const grid = $('pg');
  if (!grid.children.length) return '套章网格为空';
  return null;
});
chk('套用颜色到本套', () => {
  $('presetInk').value = '#0000AA';
  $('presetApply').onclick();
  const grid = $('pg');
  if (!grid.children.length) return '套色后网格为空';
  const allBlue = grid.children.every(f => String(f.innerHTML).includes('#0000AA'));
  if (!allBlue) return '套色未应用到全部印章';
  return null;
});

// 10. 项目 JSON 加载回显
async function testLoad() {
  return new Promise(res => {
    const proj = { template: 'official_round', params: { company: '蓝章测试有限公司', ink: '#1F4E9B' } };
    let done = false;
    const origToast = $('toast');
    $('fileProj').onchange({ target: { files: [{ _content: JSON.stringify(proj) }], value: '' } });
    setTimeout(() => {
      const svg = $('preview').dataset.svg;
      const companyEl = allEls.find(e => e.dataset.name === 'company' && $('form').children.includes(e));
      // 注意：环排文字是逐字输出的，SVG 中不存在连续的公司名字符串
      const charsOk = [...'蓝章测试有限公司'].every(c => svg.includes(c));
      const ok = svg.includes('#1F4E9B') && charsOk
        && companyEl && companyEl.value === '蓝章测试有限公司'
        && $('inkColor').value === '#1F4E9B';
      console.log(ok ? '  ✓ 项目 JSON 加载并回显表单' : '  ✗ 项目 JSON 加载失败（svg含色=' + svg.includes('#1F4E9B') + ' 公司回显=' + (companyEl && companyEl.value) + ' inkColor=' + $('inkColor').value + ' inkHex=' + $('inkHex').value + '）');
      if (!ok) problems.push('项目 JSON 加载回显失败');
      res();
    }, 30);
  });
}

// 11. 保存项目 JSON 不报错
chk('保存项目 JSON', () => { $('saveProj').onclick(); return null; });

// 12. 下载按钮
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
