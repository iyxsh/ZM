#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
最终优化版：扩展HSV范围 + 精确定位 + 居中裁剪
"""

import cv2
import numpy as np
from PIL import Image
import os


def extract_seal_advanced(img_bgr, x1, y1, x2, y2, name):
    """高级印章提取：自动适应不同红色/橙色调"""
    roi = img_bgr[y1:y2, x1:x2]

    # 高斯模糊
    blurred = cv2.GaussianBlur(roi, (5, 5), 0)
    hsv = cv2.cvtColor(blurred, cv2.COLOR_BGR2HSV)

    # 扩展HSV范围：覆盖红色到橙棕色
    # 红色范围1 (0-30度)
    lower_red1 = np.array([0, 20, 30])
    upper_red1 = np.array([30, 255, 255])
    # 红色范围2 (150-180度，偏品红)
    lower_red2 = np.array([150, 20, 30])
    upper_red2 = np.array([180, 255, 255])

    mask1 = cv2.inRange(hsv, lower_red1, upper_red1)
    mask2 = cv2.inRange(hsv, lower_red2, upper_red2)
    mask = cv2.bitwise_or(mask1, mask2)

    # 如果HSV提取太少，回退到RGB颜色检测
    hsv_pixels = cv2.countNonZero(mask)
    print(f"  {name} HSV像素: {hsv_pixels}")

    if hsv_pixels < 1000:
        print(f"  {name} HSV不足，使用RGB回退...")
        # RGB检测：红色通道明显高于其他通道
        b, g, r = cv2.split(roi)
        rgb_mask = (
            (r.astype(int) > 60)
            & ((r.astype(int) - g.astype(int)) > 10)
            & ((r.astype(int) - b.astype(int)) > 10)
        )
        mask = rgb_mask.astype(np.uint8) * 255
        print(f"  {name} RGB像素: {cv2.countNonZero(mask)}")

    # 形态学操作
    kernel = np.ones((5, 5), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    mask = cv2.morphologyEx(
        mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8), iterations=1
    )

    # 连通域去噪
    num_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(
        mask, connectivity=8
    )
    min_area = 100
    clean_mask = np.zeros_like(mask)

    for i in range(1, num_labels):
        area = stats[i, cv2.CC_STAT_AREA]
        if area >= min_area:
            clean_mask[labels == i] = 255

    # 保留原图颜色
    roi_rgba = cv2.cvtColor(roi, cv2.COLOR_BGR2BGRA)
    roi_rgba[:, :, 3] = clean_mask

    return roi_rgba, clean_mask


def create_centered_square(rgba_img, mask, target_size=600):
    """以印章内容为中心创建正方形"""
    pil_img = Image.fromarray(cv2.cvtColor(rgba_img, cv2.COLOR_BGRA2RGBA))

    h, w = mask.shape
    y_indices, x_indices = np.where(mask > 0)

    if len(y_indices) == 0:
        # 无印章，返回原图居中缩放
        pil_img = pil_img.resize((target_size, target_size), Image.LANCZOS)
        return pil_img

    # 内容边界
    y_min, y_max = y_indices.min(), y_indices.max()
    x_min, x_max = x_indices.min(), x_indices.max()

    # 20%边距
    margin_x = int((x_max - x_min) * 0.20)
    margin_y = int((y_max - y_min) * 0.20)

    crop_x1 = max(0, x_min - margin_x)
    crop_y1 = max(0, y_min - margin_y)
    crop_x2 = min(w, x_max + margin_x)
    crop_y2 = min(h, y_max + margin_y)

    # 裁剪
    seal_crop = pil_img.crop((crop_x1, crop_y1, crop_x2, crop_y2))

    # 正方形画布
    cw, ch = seal_crop.size
    side = max(cw, ch)

    square = Image.new("RGBA", (side, side), (255, 255, 255, 0))
    paste_x = (side - cw) // 2
    paste_y = (side - ch) // 2
    square.paste(seal_crop, (paste_x, paste_y), seal_crop)

    # 缩放
    final = square.resize((target_size, target_size), Image.LANCZOS)
    return final


def main():
    image_path = "E:/data/gitCode/ZZM/.dumate/inbox/default.jpg"
    output_dir = "E:/data/gitCode/ZZM/seals"
    os.makedirs(output_dir, exist_ok=True)

    img = cv2.imread(image_path)
    img = cv2.flip(img, 1)
    height, width = img.shape[:2]
    print(f"原图: {width}x{height}")

    # 重新精确定位的坐标（扩大边距确保完整）
    seal_regions = [
        ("发票", 670, 0, 1050, 310),  # 发票专用章 - 扩大区域
        ("私章", 630, 300, 900, 580),  # 私章
        ("合同", 320, 370, 660, 740),  # 合同专用章
        ("财务", 0, 720, 400, 1120),  # 财务专用章
        ("公章", 660, 760, 1080, 1260),  # 公章
    ]

    for name, left, upper, right, lower in seal_regions:
        left = max(0, left)
        upper = max(0, upper)
        right = min(width, right)
        lower = min(height, lower)

        print(f"\n处理 {name}: ({left},{upper})-({right},{lower})")

        rgba_img, mask = extract_seal_advanced(img, left, upper, right, lower, name)

        final_img = create_centered_square(rgba_img, mask, target_size=600)

        output_path = os.path.join(output_dir, f"{name}_seal_v3.png")
        final_img.save(output_path, "PNG")

        pixels = cv2.countNonZero(mask)
        print(f"  ✓ 已保存: {output_path} (印章像素: {pixels})")

    print("\n✓ 提取完成!")


if __name__ == "__main__":
    main()
