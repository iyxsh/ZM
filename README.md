# 印章生成项目（模板化 · 管理台）

从原始图片提取布局参数，按**国标/行业规范**批量生成各类印章（公章、合同章、财务章、发票章、法定代表人名章）的 SVG / PNG。
项目已从「硬编码脚本」重构为**模板驱动 + 离线管理台**，支持任意文字/编号/尺寸/设计参数的自由生成。

## 两种方式使用

### 1) Web 管理台（推荐，图形界面，无需服务器）
双击打开 **`manage_console.html`**（纯前端单文件，离线可用，不启动任何 web 服务）：
- 左侧模板树选择样式（当前样式 / 国标模板 / 通用）
- 右侧参数表单即时修改 → **实时 SVG 预览**
- 一键下载 SVG / PNG / 两者
- 批量预设（套章）一键生成全套并预览
- 项目配置保存/加载 JSON（本地，无服务器）

模板涵盖：单位公章、合同专用章、财务专用章（圆/方）、发票专用章、法定代表人名章，以及「通用圆形章 / 通用方章」自由配置。

### 2) 命令行（无头批处理 / 自动化）
```bash
python manage.py list                       # 列出模板与预设
python manage.py show <模板id>              # 查看参数与规范出处
python manage.py standards                  # 打印规范调研摘要
python manage.py gen <模板id> [--param k=v ...] [--out DIR]
python manage.py preset <预设名> [--out DIR]
python manage.py interactive                # 交互式引导
```
示例：
```bash
python manage.py gen invoice_ellipse --param company="信阳某公司" --param tax=91411500MAEL6TU98U
python manage.py preset standard_company --out ./seals_out
```

## 目录结构
- `manage_console.html`：**离线 Web 管理台**（单文件，浏览器直接打开）
- `manage.py`：命令行管理台（list/show/gen/preset/interactive）
- `seal_core.py`：通用渲染引擎（模板无关，spec → SVG / PNG）
- `templates.py`：样式模板库 + 预设（当前样式保留为可选模板 + 国标准确模板 + 通用）
- `.dumate/inbox/default.jpg`：原始参考图片

## 设计要点
- **解耦**：所有样式由声明式 `spec`（shape / size / ink / star / separators / arcs / straights / center_text / cells）描述，引擎只负责渲染。
- **当前样式作为模板保留**：原项目外观归入 `current_*` 模板与 `current` 预设，不丢失。
- **规范依据**（联网核验）：国发〔1999〕25号、国家税务总局公告2011年第7号、多地政府采购公告技术参数（详见 `manage.py standards` 或管理台「规范依据」折叠区）。
- 注意：各地公安备案细则存在差异，正式刻制须遵当地备案要求；本工具仅作样式生成参考。

## 历史版本
早期中间迭代（v1–v18）已移出工作树，仅保留在 Git 提交历史中可回溯；当前工作树为模板化重构终版（无版本号命名）。
