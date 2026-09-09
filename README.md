# 印章生成项目

从原始图片中提取印章布局参数，批量生成标准尺寸公章、合同章、财务章、发票章及私章的 SVG/PNG。

## 目录说明

- `.dumate/inbox/default.jpg`：原始参考图片（印章提取源）。
- `extract_seals_v19.py`：当前最新稳定版生成脚本（运行即重建 `seals_v19/`）。
- `seals_v19/`：最终交付版本，含 5 枚印章的 SVG/PNG、`preview.html` 预览与 `montage_v17.png` 汇总图。
  - `private_alternatives/`：私章钻石旋转版（1:1 复刻原图）。
  - `私章布局优化说明.md`：私章布局迭代分析。
  - `私章对比_原图_v18_v19.png`：v18/v19 私章与原图对照。

## 使用方法

```bash
python extract_seals_v19.py
```

输出到 `seals_v19/`。

## 历史版本

v1~v18 的中间迭代产物已移出工作树，仅保留在 Git 提交历史中，可随时 `git checkout <commit>` 回溯；当前工作树为 `v19` 终版。
