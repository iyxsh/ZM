#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
使用OpenCV + Pillow 精确提取印章（最佳实践）
基于HSV颜色空间 + 轮廓检测 + 形态学优化
"""

import cv2
import numpy as np
from PIL import Image
import os


def extract_seals(image_path, output_dir):
    """提取图片中的所有红色印章"""

    # 读取原图
    img = cv2.imread(image_path)
    if img is None:
        raise ValueError(f"无法读取图片: {image_path}")

    height, width = img.shape[:2]
    print(f"原图尺寸: {width}x{height}")

    # 水平翻转（因为原图是镜像的）
    img = cv2.flip(img, 1)

    # 转换为HSV颜色空间
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)

    # 定义红色的HSV范围（覆盖不同深浅的红色）
    # 低红色范围
    lower_red1 = np.array([0, 60, 60])
    upper_red1 = np.array([15, 255, 255])
    # 高红色范围（接近品红/洋红）
    lower_red2 = np.array([155, 60, 60])
    upper_red2 = np.array([180, 255, 255])

    # 创建掩膜
    mask1 = cv2.inRange(hsv, lower_red1, upper_red1)
    mask2 = cv2.inRange(hsv, lower_red2, upper_red2)
    mask = cv2.bitwise_or(mask1, mask2)

    # 形态学操作：先腐蚀后膨胀（开运算）去除噪点
    kernel_small = np.ones((3, 3), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel_small, iterations=1)

    # 形态学操作：膨胀填充小空洞
    kernel_medium = np.ones((5, 5), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel_medium, iterations=2)

    # 查找轮廓
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    # 过滤和排序轮廓（按面积降序）
    contours = sorted(contours, key=cv2.contourArea, reverse=True)

    # 筛选出面积合适的印章轮廓
    seal_contours = []
    for cnt in contours:
        area = cv2.contourArea(cnt)
        # 印章面积通常在1000-100000之间
        if 500 < area < 100000:
            x, y, w, h = cv2.boundingRect(cnt)
            # 印章宽高比检查（不能太扁）
            aspect_ratio = float(w) / h if h > 0 else 0
            if 0.3 < aspect_ratio < 3.0:
                seal_contours.append((cnt, area, (x, y, w, h)))

    print(f"找到 {len(seal_contours)} 个可能的印章区域")

    # 手动映射名称（基于位置从上到下）
    seal_names = ["发票", "私章", "合同", "财务", "公章"]

    # 按y坐标排序（从上到下）
    seal_contours_sorted = sorted(seal_contours, key=lambda x: x[2][1])

    os.makedirs(output_dir, exist_ok=True)

    results = []

    for i, (cnt, area, (x, y, w, h)) in enumerate(seal_contours_sorted[:5]):
        # 扩展边界框，添加边距
        margin = 30
        x1 = max(0, x - margin)
        y1 = max(0, y - margin)
        x2 = min(width, x + w + margin)
        y2 = min(height, y + h + margin)

        # 裁剪区域
        roi = img[y1:y2, x1:x2]
        roi_mask = mask[y1:y2, x1:x2]

        # 创建透明背景图
        # 将BGR转为BGRA
        roi_rgba = cv2.cvtColor(roi, cv2.COLOR_BGR2BGRA)

        # 将掩膜外的区域设为透明
        roi_rgba[:, :, 3] = roi_mask

        # 转换为Pillow图像
        pil_img = Image.fromarray(cv2.cvtColor(roi_rgba, cv2.COLOR_BGRA2RGBA))

        # 统一为正方形（保持内容居中，不裁剪）
        TARGET_SIZE = 600
        content_w, content_h = pil_img.size

        # 创建正方形画布（取最大边长）
        square_size = max(content_w, content_h, TARGET_SIZE)

        # 创建透明背景
        square_canvas = Image.new(
            "RGBA", (square_size, square_size), (255, 255, 255, 0)
        )

        # 居中粘贴
        paste_x = (square_size - content_w) // 2
        paste_y = (square_size - content_h) // 2
        square_canvas.paste(pil_img, (paste_x, paste_y), pil_img)

        # 缩放到目标尺寸
        final_img = square_canvas.resize((TARGET_SIZE, TARGET_SIZE), Image.LANCZOS)

        # 保存
        name = seal_names[i] if i < len(seal_names) else f"印章_{i + 1}"
        output_path = os.path.join(output_dir, f"{name}_seal.png")
        final_img.save(output_path, "PNG")

        results.append(
            {
                "name": name,
                "path": output_path,
                "size": f"{TARGET_SIZE}x{TARGET_SIZE}",
                "original_size": f"{w}x{h}",
                "area": area,
            }
        )

        print(f"已保存: {name} ({w}x{h}) -> {output_path}")

    return results


if __name__ == "__main__":
    image_path = "E:/data/gitCode/ZZM/.dumate/inbox/default.jpg"
    output_dir = "E:/data/gitCode/ZZM/seals"

    results = extract_seals(image_path, output_dir)

    print(f"\n提取完成! 共生成 {len(results)} 张印章图")
    for r in results:
        print(
            f"  - {r['name']}: {r['size']} (原始: {r['original_size']}, 面积: {r['area']:.0f})"
        )
