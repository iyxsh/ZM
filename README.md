# 印章生成项目

从原始图片中提取印章布局参数，批量生成标准尺寸公章、合同章、财务章、发票章及私章的 SVG/PNG。

## 目录说明

- `.dumate/inbox/default.jpg`：原始参考图片（印章提取源）。
- `extract_seals.py`：生成脚本（运行即重建 `seals/`）。
- `seals/`：最终交付版本，含 5 枚印章的 SVG/PNG、`preview.html` 预览与 `montage.png` 汇总图。
  - `private_alternatives/`：私章钻石旋转版（1:1 复刻原图）。
  - `私章布局优化说明.md`：私章布局迭代分析。
  - `私章对比_原图.png`：私章与原图对照。

## 使用方法

```bash
python extract_seals.py
```

输出到 `seals/`。

## 历史版本

早期中间迭代产物已移出工作树，仅保留在 Git 提交历史中，可随时 `git checkout <commit>` 回溯；当前工作树为最终交付版（无版本号命名）。
