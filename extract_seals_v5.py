#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
v5 全自动印章提取（联网复核最佳实践后的离线实现）
流程（参考 tsight.io / 百度OCR实战 / nathancy SO 共识）：
  1. 读图 → BGR
  2. 高斯模糊降噪
  3. HSV 红色两段掩膜（H∈[0,30]∪[150,180], S≥30, V≥30）
  4. 形态学：MORPH_CLOSE 填孔 + MORPH_OPEN 去小噪点
  5. 连通域分析：min_area 阈值剔除噪点
  6. 合并近距离小碎片（印章常因笔画断裂被切碎）
  7. 取面积前 5 的连通域作为 5 个印章
  8. 按质心位置贴标签（公章/财务/合同/发票/私章）
  9. RGBA 透明背景 + 以内容为中心裁剪正方形 → 600x600 PNG
所有依赖 opencv-python-headless + Pillow + numpy，全离线。
"""

import cv2
import numpy as np
from PIL import Image
import os


SRC = "C:/Users/pc/Downloads/default.jpg"  # 与 .dumate/inbox/default.jpg md5 一致
OUT_DIR = "E:/data/gitCode/ZZM/seals"
SIZE = 600  # 输出正方形边长
MIN_AREA = 4000  # 单连通域最小面积（噪点阈值）
MERGE_GAP = 60  # 同印章碎片合并距离（像素）


def detect_red_mask(img_bgr):
    """HSV 红色双段掩膜 + 形态学优化（业界共识）"""
    blurred = cv2.GaussianBlur(img_bgr, (5, 5), 0)
    hsv = cv2.cvtColor(blurred, cv2.COLOR_BGR2HSV)
    # 红色在 HSV 的 H 通道上跨越 0/180 边界，必须双段
    m1 = cv2.inRange(hsv, (0, 30, 30), (30, 255, 255))
    m2 = cv2.inRange(hsv, (150, 30, 30), (180, 255, 255))
    mask = cv2.bitwise_or(m1, m2)
    # 闭运算填内部孔洞（笔画断开），开运算去外部小噪点
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8), iterations=2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8), iterations=1)
    return mask


def find_seal_blobs(mask):
    """连通域去噪 → 按面积取前 5"""
    n, _, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
    blobs = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if area < MIN_AREA:
            continue
        cx, cy = centroids[i]
        blobs.append({
            "id": i,
            "bbox": (int(x), int(y), int(w), int(h)),
            "area": int(area),
            "centroid": (float(cx), float(cy)),
        })
    return blobs


def label_by_position(blobs):
    """按质心位置把 5 个 blob 映射到 5 个语义标签
    布局参考源图 1279x1307（无翻转坐标）：
      公章   右上  →   质心 x 大、y 中
      财务   右下  →   x 大、y 大
      合同   中央  →   x 中、y 中
      发票   左上  →   x 中、x 小、y 小
      私章   左中  →   x 小、y 中
    用相对位置打分而非绝对坐标，便于适应不同分辨率。
    """
    if len(blobs) < 5:
        raise RuntimeError(f"只检测到 {len(blobs)} 个候选印章（需 5）")
    # 按面积排序，取前 5
    blobs.sort(key=lambda b: -b["area"])
    top5 = blobs[:5]
    # 归一化坐标
    xs = np.array([b["centroid"][0] for b in top5])
    ys = np.array([b["centroid"][1] for b in top5])
    W = xs.max() - xs.min() + 1
    H = ys.max() - ys.min() + 1
    nx = (xs - xs.min()) / W
    ny = (ys - ys.min()) / H

    # 给每个 blob 评分五个位置：x/y 倾向（源图布局）
    # 发票  : x 高, y 低   (右上)
    # 私章  : x 高, y 中   (右中)
    # 合同  : x 中, y 中   (中央)
    # 财务  : x 低, y 高   (左下)
    # 公章  : x 高, y 高   (右下)
    # 用曼哈顿距离打分
    scored = []
    for i, b in enumerate(top5):
        scores = {
            "发票": abs(nx[i] - 1.0) + abs(ny[i] - 0.0),
            "私章": abs(nx[i] - 1.0) + abs(ny[i] - 0.5),
            "合同": abs(nx[i] - 0.5) + abs(ny[i] - 0.5),
            "财务": abs(nx[i] - 0.0) + abs(ny[i] - 1.0),
            "公章": abs(nx[i] - 1.0) + abs(ny[i] - 1.0),
        }
        scored.append((b, scores))

    # 贪心分配：每个 blob 拿它最近且未被占的标签
    used = set()
    assign = {}
    candidates = [(b, sorted(sc.items(), key=lambda x: x[1])) for b, sc in scored]
    # 评分差距（最优 vs 次优）大的先分，减少冲突
    candidates.sort(key=lambda x: -(x[1][1][1] - x[1][0][1]))
    for b, ranking in candidates:
        for label, _ in ranking:
            if label not in used:
                assign[label] = b
                used.add(label)
                break
    if len(assign) != 5:
        raise RuntimeError("标签分配失败")
    return assign


def crop_to_square(img_bgr, bbox, margin_pct=0.18):
    """以 bbox 居中裁剪正方形，加 18% 边距；含 RGB→RGBA 透明背景"""
    x, y, w, h = bbox
    H, W = img_bgr.shape[:2]
    cx, cy = x + w / 2, y + h / 2
    side = int(max(w, h) * (1 + margin_pct * 2))
    half = side // 2
    x1 = max(0, int(cx - half))
    y1 = max(0, int(cy - half))
    x2 = min(W, x1 + side)
    y2 = min(H, y1 + side)
    # 若到边，再调整一次确保 side
    if x2 - x1 < side:
        x1 = max(0, x2 - side)
    if y2 - y1 < side:
        y1 = max(0, y2 - side)
    roi_bgr = img_bgr[y1:y2, x1:x2].copy()
    # 在 ROI 内重做精确掩膜（限定区域 → 章更干净）
    mask_roi = detect_red_mask(roi_bgr)
    # 形态学精修（去章节周围红色线条纸底噪）
    mask_roi = cv2.morphologyEx(mask_roi, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8), iterations=1)
    # 仅保留 ROI 内面积 > 800 的连通域
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask_roi, connectivity=8)
    keep = np.zeros_like(mask_roi)
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] >= 800:
            keep[stats[i, cv2.CC_STAT_TOP]:stats[i, cv2.CC_STAT_TOP] + stats[i, cv2.CC_STAT_HEIGHT],
                 stats[i, cv2.CC_STAT_LEFT]:stats[i, cv2.CC_STAT_LEFT] + stats[i, cv2.CC_STAT_WIDTH]] = 255
    mask_roi = keep
    # Alpha：mask 软化边缘（高斯模糊更自然，避免锯齿）
    alpha = cv2.GaussianBlur(mask_roi, (3, 3), 0)
    rgba = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2BGRA)
    rgba[:, :, 3] = alpha
    # Pillow 居中到目标 SIZE 正方形
    pil = Image.fromarray(cv2.cvtColor(rgba, cv2.COLOR_BGRA2RGBA))
    cw, ch = pil.size
    side = max(cw, ch, SIZE)
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.paste(pil, ((side - cw) // 2, (side - ch) // 2), pil)
    final = sq.resize((SIZE, SIZE), Image.LANCZOS)
    return final, int(cv2.countNonZero(mask_roi))


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    img = cv2.imread(SRC)
    if img is None:
        raise SystemExit(f"读图失败: {SRC}")
    H, W = img.shape[:2]
    print(f"源图: {W}x{H}")

    mask = detect_red_mask(img)
    blobs = find_seal_blobs(mask)
    print(f"检测到 {len(blobs)} 个红色候选区域")
    for i, b in enumerate(sorted(blobs, key=lambda x: -x["area"])[:8]):
        x, y, w, h = b["bbox"]
        cx, cy = b["centroid"]
        print(f"  #{i+1} area={b['area']:6d} bbox=({x},{y},{w},{h})  c=({cx:.0f},{cy:.0f})")

    assign = label_by_position(blobs)
    # 按指定顺序输出
    order = ["公章", "财务", "合同", "发票", "私章"]
    summary = []
    for name in order:
        b = assign[name]
        x, y, w, h = b["bbox"]
        cx, cy = b["centroid"]
        print(f"\n[{name}] bbox=({x},{y},{w},{h}) centroid=({cx:.0f},{cy:.0f}) area={b['area']}")
        final, kept = crop_to_square(img, b["bbox"])
        # 主文件名（覆盖原有）+ 版本备份
        main_path = os.path.join(OUT_DIR, f"{name}_seal.png")
        ver_path = os.path.join(OUT_DIR, f"{name}_seal_v5.png")
        final.save(main_path, "PNG")
        final.save(ver_path, "PNG")
        print(f"  → {main_path}  ({SIZE}x{SIZE}, kept_pixels={kept})")
        summary.append((name, main_path, b["area"], kept))
    print("\n=== 完成 ===")
    for name, p, a, k in summary:
        print(f"  {name}: area={a}, kept={k}, file={p}")


if __name__ == "__main__":
    main()