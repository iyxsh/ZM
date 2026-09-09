#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
纠正坐标错误后的最终版印章提取
基于图像分析重新精确定位
"""

import cv2
import numpy as np
from PIL import Image
import os


def extract_seal(img_bgr, x1, y1, x2, y2, name):
    """提取印章：HSV + RGB双保险"""
    roi = img_bgr[y1:y2, x1:x2]

    # 高斯模糊
    blurred = cv2.GaussianBlur(roi, (5, 5), 0)
    hsv = cv2.cvtColor(blurred, cv2.COLOR_BGR2HSV)

    # HSV红色检测（宽泛范围）
    lower_red1 = np.array([0, 15, 20])
    upper_red1 = np.array([30, 255, 255])
    lower_red2 = np.array([150, 15, 20])
    upper_red2 = np.array([180, 255, 255])

    mask1 = cv2.inRange(hsv, lower_red1, upper_red1)
    mask2 = cv2.inRange(hsv, lower_red2, upper_red2)
    hsv_mask = cv2.bitwise_or(mask1, mask2)

    hsv_pixels = cv2.countNonZero(hsv_mask)

    # RGB红色检测（回退方案）
    b, g, r = cv2.split(roi)
    rgb_mask = (
        (r.astype(int) > 50)
        & ((r.astype(int) - g.astype(int)) > 8)
        & ((r.astype(int) - b.astype(int)) > 8)
    )
    rgb_mask = rgb_mask.astype(np.uint8) * 255

    rgb_pixels = cv2.countNonZero(rgb_mask)

    # 选择效果更好的掩膜
    if hsv_pixels > rgb_pixels and hsv_pixels > 500:
        mask = hsv_mask
        print(f"  {name} 使用HSV: {hsv_pixels}像素")
    elif rgb_pixels > 500:
        mask = rgb_mask
        print(f"  {name} 使用RGB: {rgb_pixels}像素")
    else:
        # 都很少，合并两者
        mask = cv2.bitwise_or(hsv_mask, rgb_mask)
        total = cv2.countNonZero(mask)
        print(f"  {name} 合并HSV({hsv_pixels})+RGB({rgb_pixels})={total}")

    # 形态学优化
    kernel = np.ones((5, 5), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    mask = cv2.morphologyEx(
        mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8), iterations=1
    )

    # 连通域去噪（保留大面积区域）
    num_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(
        mask, connectivity=8
    )
    min_area = 80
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
        # 无印章，原图居中
        pil_img = pil_img.resize((target_size, target_size), Image.LANCZOS)
        return pil_img

    # 内容边界
    y_min, y_max = y_indices.min(), y_indices.max()
    x_min, x_max = x_indices.min(), x_indices.max()

    # 25%边距
    margin_x = int((x_max - x_min) * 0.25)
    margin_y = int((y_max - y_min) * 0.25)

    crop_x1 = max(0, x_min - margin_x)
    crop_y1 = max(0, y_min - margin_y)
    crop_x2 = min(w, x_max + margin_x)
    crop_y2 = min(h, y_max + margin_y)

    # 裁剪印章区域
    seal_crop = pil_img.crop((crop_x1, crop_y1, crop_x2, crop_y2))

    # 创建正方形画布
    cw, ch = seal_crop.size
    side = max(cw, ch)

    square = Image.new("RGBA", (side, side), (255, 255, 255, 0))
    paste_x = (side - cw) // 2
    paste_y = (side - ch) // 2
    square.paste(seal_crop, (paste_x, paste_y), seal_crop)

    # 缩放到目标尺寸
    final = square.resize((target_size, target_size), Image.LANCZOS)
    return final


def main():
    image_path = "E:/data/gitCode/ZZM/.dumate/inbox/default.jpg"
    output_dir = "E:/data/gitCode/ZZM/seals"
    os.makedirs(output_dir, exist_ok=True)

    img = cv2.imread(image_path)
    img = cv2.flip(img, 1)  # 水平翻转纠正镜像
    height, width = img.shape[:2]
    print(f"原图尺寸: {width}x{height}")

    # 重新精确定位的坐标（基于翻转后图像的实际位置）
    # 原图是镜像的，翻转后：
    # - 原图右上(发票) -> 翻转后左上
    # - 原图右中(私章) -> 翻转后左中
    # - 原图中(合同) -> 翻转后中
    # - 原图右下(财务) -> 翻转后左下
    # - 原图左下(公章) -> 翻转后右下
    seal_regions = [
        ("发票", 0, 0, 340, 300),  # 发票专用章 - 翻转后左上
        ("私章", 0, 320, 260, 580),  # 范印 - 翻转后左中
        ("合同", 350, 390, 650, 740),  # 合同专用章 - 翻转后中
        ("财务", 0, 760, 360, 1180),  # 财务专用章 - 翻转后左下
        ("公章", 690, 770, 1060, 1220),  # 公章 - 翻转后右下
    ]

    for name, left, upper, right, lower in seal_regions:
        left = max(0, left)
        upper = max(0, upper)
        right = min(width, right)
        lower = min(height, lower)

        print(f"\n处理 {name}: ({left},{upper})-({right},{lower})")

        rgba_img, mask = extract_seal(img, left, upper, right, lower, name)

        final_img = create_centered_square(rgba_img, mask, target_size=600)

        output_path = os.path.join(output_dir, f"{name}_seal_v4.png")
        final_img.save(output_path, "PNG")

        pixels = cv2.countNonZero(mask)
        print(f"  ✓ 已保存: {output_path} (印章像素: {pixels})")

    print("\n✓ 所有印章提取完成!")


if __name__ == "__main__":
    main()
