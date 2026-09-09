# 印章生成项目

从原始图片中提取印章布局参数，批量生成标准尺寸公章、合同章、财务章、发票章及私章的 SVG/PNG。

## 目录说明

- `.dumate/inbox/default.jpg`：原始参考图片。
- `seals/`：早期 v1~v6 输出。
- `seals_v8/` ~ `seals_v19/`：各迭代版本输出文件夹，含 `preview.html`、汇总图及单章 SVG/PNG。
- `extract_seals_v*.py`：对应版本的生成脚本。
- `extract_seals_v19.py`：当前最新稳定版，默认生成 L 形私章，可选钻石旋转版。
- `seals_v19/private_alternatives/`：私章钻石旋转版（1:1 复刻原图）。
- `seals_v19/私章布局优化说明.md`：私章布局迭代分析。

## 使用方法

```bash
python extract_seals_v19.py
```

输出到 `seals_v19/`。

## 历史版本

Git 提交历史按 `v8` ~ `v19` 顺序记录主要迭代节点。
