# 印章项目重构规划（SEALS-REDESIGN-PLAN）

> 状态：设计稿 v1（2026-09-09）
> 触发：用户反馈「当前样式需要旋转小功能（默认 180°）+ 国标与通用模板问题很大 + 提取公共能力支持自定义模版」
> 决策原则：①设计先行（先写规划再动手）②公共能力下沉、双引擎共享 ③国标严格对齐规范 ④当前样式保留 + 加旋转 ⑤自定义模版走 localStorage/CLI 参数

---

## 0. 现状盘点（侦察结论）

| 维度 | 现状 | 问题 |
|---|---|---|
| **当前样式 current_*** | 5 个模板复刻原项目外观，但导出与原图方向不同（原图盖章是任意旋转角度的，当前固定 0°） | 缺少 `rotation_deg`，UI 无法控制旋转 |
| **国标 official_round** | 仅支持 ⌀42 一档 | 国标 ⌀45/42/40 三档 |
| **国标编码** | 字高写死 5mm（generic 用 7mm），字体 song（应用 Arial） | 国标编码 1.2mm / Arial / 字中心距 2mm |
| **国标五角星** | orientation="down" 但没上移 | 国标星上移 0.5mm |
| **国标财务章** | finance_round 带星（错） | 国标财务章不带星（中间空），楷体 |
| **国标合同章** | contract_round 缺横排字 | 国标合同章 = ⌀42 + 星 + 横排"合同专用章" |
| **通用 generic_round** | size_mm = free float，缺提示 | 应为 choice 列表 + 自定义提示 |
| **公共能力** | 每个模板硬编码尺寸/边宽/字高 | 缺少尺寸档位库/形状库/字体库 |
| **自定义模版** | 仅项目 JSON 存/载，无模版复用 | 缺「另存为模板」机制 |
| **公共尺寸规范** | 用户输入任意尺寸不校验 | 缺范围校验 + 国标自动档位 |

---

## 1. 架构目标

```
seal_core.py ──┐
               ├─►  共享语义（spec schema / 渲染原子操作）
templates.py ──┤
               ├─►  13 模板 + 扩展（当前样式旋转 + 国标重做 + 通用规范化）
seal_lib.py ───┘   ← NEW 公共能力：尺寸档位 / 形状 / 字体 / 旋转 / 提示
                                       ↓
                            双引擎镜像（Python ↔ JS in manage_console.html）
                                       ↓
                            CLI (manage.py) + 管理台 UI
```

**关键设计**：
- `seal_lib.py` 是**新基础设施层**，被 `templates.py`、`manage.py`、`seal_core.py` 共同引用。
- `templates.py` 不再硬编码尺寸/边宽/字高，改为调 `seal_lib` 的 `normalize_size()` 自动查档。
- 管理台 HTML 内嵌一段 `SEAL_LIB_JS`（与 Python 语义镜像），前端也能用同一套档位逻辑。

---

## 2. `seal_lib.py` 接口设计

```python
# 国标尺寸档位（来源：DB11T 918-2012 / GA 241.1-2000 / 国发〔1999〕25号 / 国发〔1993〕21号）
SIZES_STD = {
    "circle": [
        # (直径mm, {边宽mm, 星径mm, 编码字高mm, 名称字高mm, 编码字体, 星上移mm})
        (45.0, {"border_mm": 1.5, "star_d_mm": 16.0, "code_fs_mm": 1.2, "name_fs_mm": 8.0, "code_font": "arial", "star_shift_mm": 0.5}),
        (42.0, {"border_mm": 1.2, "star_d_mm": 14.0, "code_fs_mm": 1.2, "name_fs_mm": 7.0, "code_font": "arial", "star_shift_mm": 0.5}),
        (40.0, {"border_mm": 1.1, "star_d_mm": 13.0, "code_fs_mm": 1.2, "name_fs_mm": 6.5, "code_font": "arial", "star_shift_mm": 0.5}),
    ],
    "ellipse": [
        (40.0, 30.0, {"border_mm": 1.0, "code_fs_mm": 3.7, "name_fs_mm": 4.2, "code_font": "arial", "name_font": "fangsong", "spec_name_fs_mm": 4.6}),
    ],
    "square": [
        (20.0, {"border_mm": 1.0, "name_fs_mm_ratio": 0.34}),  # 法人章
        (25.0, {"border_mm": 1.0, "name_fs_mm_ratio": 0.34}),  # 财务方章（部分地市）
    ],
}

# 自定义尺寸校验范围（mm）
SIZE_RANGE = {
    "circle":  (30.0, 50.0),
    "ellipse": (30.0, 50.0, 22.0, 35.0),  # 长轴min, 长轴max, 短轴min, 短轴max
    "square":  (16.0, 35.0),
}

# 字体标签（中文名 → Windows 字体文件名 → CSS 字体栈）
FONT_TAGS = {
    "song":     ("宋体",  ["STZHONGS.TTF", "simsun.ttc"],  "'STZhongsong','SimSun',serif"),
    "fangsong": ("仿宋",  ["simfang.ttf", "STZHONGS.TTF"],  "'FangSong','STFangsong',serif"),
    "kai":      ("楷体",  ["simkai.ttf", "simsun.ttc"],    "'KaiTi','STKaiti',serif"),
    "hei":      ("黑体",  ["simhei.ttf"],                   "'SimHei','Heiti SC',sans-serif"),
    "arial":    ("Arial", ["arial.ttf", "ARIALUNI.TTF"],    "Arial, sans-serif"),
}


def normalize_size(shape, size_mm, size_mm_h=None):
    """查 SIZES_STD 档位 + 校验范围 + 返回 (size, derived_params, hint_or_None)
    hint: 自定义尺寸时返回 "⚠ 自定义尺寸：边宽 Xmm、星⌀Xmm、字高 Xmm 已按比例调整"
    """

def rotate_spec(spec, deg):
    """返回新 spec 加 rotation_deg 字段，不修改原 spec"""

def list_sizes_for(shape):
    """返回 UI 下拉用：[{"value": 45, "label": "国标 ⌀45mm (边宽1.5/星16)"}, {"value": "custom", "label": "自定义..."}]"""
```

---

## 3. spec 扩展

新增字段（兼容老 spec）：

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `rotation_deg` | float | 0 | 整体旋转角度；当前样式 current_* 默认 180 |
| `star_shift_mm` | float | 0 | 五角星相对中心上移（国标 0.5） |

`build_svg` / `build_png` 在最后整体包裹：

```python
rot = spec.get("rotation_deg", 0)
inner = "\n".join(e)
content = f'<g transform="rotate({rot} {cx} {cy})">{inner}</g>' if rot else inner
return f'<svg ...>{content}</svg>'
```

旋转在 PNG 端用 `cv.rotate(-rot, expand=True, resample=Image.BICUBIC)` 一次性整图旋转后裁回中心，保证视觉与 SVG 一致。

---

## 4. 模板重做方案

### 4.1 当前样式 `current_*`（5 个模板，加旋转 + 微调）

| 模板 | 调整 | rotation_deg 默认 |
|---|---|---|
| current_official | 保持原几何比例；增加 ink 选择项；保持名称+13位编码双环 | 180 |
| current_contract | 同上 + 横排"合同专用章"占位 | 180 |
| current_finance | 同上 | 180 |
| current_invoice | 椭圆 + 税号 + 名称 + 发票专用章 | 180 |
| current_private | 方章 + 印主字 + 姓名款识 | 180 |

UI 旋转控件可覆盖默认 180°。

### 4.2 国标模板重做（基于真实规范）

| 模板 | 几何 | 字体 | 编码 | 星 |
|---|---|---|---|---|
| **official_round** | ⌀45/42/40 三档（choice） | 宋体（环排） | 1.2mm Arial 13位下弧 span_deg=150 center_deg=180 | 16/14/13mm 上移0.5mm 朝下 |
| **contract_round** | ⌀42 | 宋体（环排） | — | ⌀14 上移0.5mm 朝下 |
| **finance_round** | ⌀38 | **楷体**（不带星） | 1.2mm Arial 13位下弧 | **无星** |
| **finance_square** | 方25² | 宋体（4字网格） | — | — |
| **invoice_ellipse** | 椭圆40×30 | 仿宋（名称环） + Arial（税号） + 仿宋（专用章字样横排） | 18位税号居中 | — |
| **legal_private** | 方20² | **楷体**（自右向左竖排） | — | — |

### 4.3 通用模板规范化

- `generic_round.size_mm`：choice 列表「⌀45 国标 / ⌀42 国标 / ⌀40 国标 / 自定义...」，选「自定义」时弹 number input + 校验 30-50 范围 + 自动档位外插值 + 提示
- `generic_square.size_mm`：choice「20mm 法人 / 25mm 财务方章 / 自定义...」
- `generic_ellipse` 新增：choice「40×30 国标 / 自定义...」

---

## 5. 管理台 UI 改造

新增卡片 / 改造卡片：

```
┌─ 形状 ─────────┐  ┌─ 尺寸 ─────────┐  ┌─ 旋转 ─────────┐
│ ◉圆 ◯椭圆 ◯方 │  │ [⌀42 国标 ▾]    │  │ ◀ -90° -15°   │
│ ◯自定义        │  │ 提示: 边宽1.2  │  │ 0° +15° +90°  │
└────────────────┘  │      星径14     │  │     180°      │
                    └─────────────────┘  └────────────────┘

┌─ 颜色（已有）─┐  ┌─ 参数（模板专属）─┐  ┌─ 规范依据 ─────┐
│ ...            │  │ ...                │  │ 国发〔1999〕25号│
└────────────────┘  └────────────────────┘  │ §6.2.1: ⌀42mm  │
                                            │ 边宽1.2mm...   │
                                            └────────────────┘
```

旋转按钮双向同步预览 + 下载。SVG / PNG 导出文件名自动加 `_r{deg}` 后缀（如 `公章_r180_seal.svg`）。

---

## 6. 自定义模版机制

**存储**：
- 浏览器端：`localStorage["zm_custom_templates"] = [{name, base_template, params, saved_at},...]`
- CLI：`~/.seals/templates/`（每模板一个 JSON，由 `manage.py template save/list/load` 管理）

**UI 流程**：
1. 用户在管理台编辑完一个模板 → 点「另存为模板」→ 弹窗输入名称 → 存 localStorage
2. 模板树出现「自定义」分类，列出所有保存的模板
3. 点击加载 → `selectTpl()` 复用机制

**CLI**：
```
python manage.py template save myseal official_round --param company="某公司" --param ink=#1F4E9B
python manage.py template list
python manage.py template load myseal --out ./_sample
```

---

## 7. 实施顺序（建议）

| # | 任务 | 风险 | 价值 | 估时 |
|---|---|---|---|---|
| 1 | 抽公共能力 seal_lib.py + JS 镜像 | 低（不破坏现有 spec） | 后续所有改动的基础 | 中 |
| 2 | 旋转功能 + current_* 默认 180° | 低（纯加字段） | 用户立刻能用 | 小 |
| 3 | 国标模板重做 | 中（视觉回归） | 解决"问题很大"的核心 | 大 |
| 4 | 通用模板规范化 | 低 | 体验提升 | 中 |
| 5 | 自定义模版 | 中（localStorage 边界） | 长期复用 | 中 |
| 6 | 回归 + 推送 | — | — | 小 |

**最小可交付（#1+#2）**：1-2 个提交，立即可用旋转，公共 lib 为后续铺垫。
**完整交付（#1~#5）**：4-5 个提交，工作量大但每步独立可回滚。

---

## 8. 关键设计决策（D-Rationale）

| 决策 | 理由 |
|---|---|
| seal_lib.py 与 seal_core.py 分文件 | 公共能力（数据/规范）与渲染逻辑（算法）解耦；前者更新频繁、后者稳定 |
| spec 加 rotation_deg 而非 transform | 与现有 ink/font 同层处理；模板可独立设置默认旋转 |
| 旋转在 SVG 整体 `<g>` 包裹而非单字旋转 | 简单可靠；PNG 端 `cv.rotate` 同样一次完成 |
| 尺寸 choice 用单选 + 「自定义」特殊项 | 90% 用户用国标档（点一下），10% 用户自定义（额外一行输入） |
| 自定义模版走 localStorage + JSON 文件双轨 | 浏览器内立即用、跨设备靠文件 |
| 财务章国标楷体 + 无星 | 严格对齐规范文档；之前带星是误读 |
| 通用模板加范围校验 | 防用户输入 5mm 章面 / 500mm 章面这种离谱值 |

---

## 9. 挂账清单（已知未覆盖项）

- [ ] 国际印章（如英文 / 阿拉伯文）→ 暂不处理
- [ ] 印模备案系统对接 → 离线工具不需要
- [ ] 多色章（双色章 / 三色章）→ 留 spec.color2 扩展位
- [ ] 防伪纹（外边框加防伪纹）→ 国标提到但规格多变，留 shape.deco 扩展位
- [ ] chip 印章（带 RFID）→ 物理章工艺，本工具不涉及

---

## 10. 验收标准

每阶段需满足：
1. `node test_engine.js` 输出 0 问题（覆盖新加模板的所有尺寸档位组合）
2. `node test_ui.js` 输出 0 问题（覆盖旋转按钮、尺寸 choice、自定义模版流程）
3. `python manage.py gen official_round --param size_mm=45 --param number=1101010000001 --out ./_x` 产出 SVG width/height 像素单位、含 13位 Arial 编码、五角星上移 0.5mm
4. 与原图 default.jpg 的 current_* 风格肉眼一致（按旋转钮调到 0° 即可对比）
5. README 同步更新