#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
完美版：精确坐标 + 智能颜色提取 + 以内容为中心的正方形
"""

import cv2
import numpy as np
from PIL import Image
import os


def smart_extract_red(img_bgr, x1, y1, x2, y2):
    """智能提取红色印章"""
    roi = img_bgr[y1:y2, x1:x2]
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)

    lower_red1 = np.array([0, 30, 30])
    upper_red1 = np.array([25, 255, 255])
    lower_red2 = np.array([140, 30, 30])
    upper_red2 = np.array([180, 255, 255])

    mask1 = cv2.inRange(hsv, lower_red1, upper_red1)
    mask2 = cv2.inRange(hsv, lower_red2, upper_red2)
    mask = cv2.bitwise_or(mask1, mask2)

    kernel = np.ones((5, 5), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)

    # 创建RGBA
    roi_rgba = cv2.cvtColor(roi, cv2.COLOR_BGR2BGRA)
    roi_rgba[:, :, 3] = mask

    return roi_rgba, mask


def create_square_seal(rgba_img, mask, target_size=600):
    """以印章内容为中心创建正方形"""
    # 转为Pillow
    pil_img = Image.fromarray(cv2.cvtColor(rgba_img, cv2.COLOR_BGRA2RGBA))
    content_w, content_h = pil_img.size

    # 找到印章的轮廓和中心
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    if contours:
        # 合并所有轮廓
        all_points = []
        for cnt in contours:
            for pt in cnt:
                all_points.append(pt[0])

        all_points = np.array(all_points)

        # 计算边界框
        x_min, y_min = all_points.min(axis=0)
        x_max, y_max = all_points.max(axis=0)

        # 计算中心点
        center_x = (x_min + x_max) // 2
        center_y = (y_min + y_max) // 2

        # 计算需要包含所有内容的正方形边长
        bbox_w = x_max - x_min
        bbox_h = y_max - y_min
        square_side = max(bbox_w, bbox_h)

        # 添加边距
        square_side = int(square_side * 1.15)  # 15%边距

        # 计算裁剪区域（以内容为中心）
        half_side = square_side // 2
        crop_x1 = max(0, center_x - half_side)
        crop_y1 = max(0, center_y - half_side)
        crop_x2 = min(content_w, center_x + half_side)
        crop_y2 = min(content_h, center_y + half_side)

        # 如果边界不够，调整另一边
        actual_w = crop_x2 - crop_x1
        actual_h = crop_y2 - crop_y1

        if actual_w < square_side:
            diff = square_side - actual_w
            if crop_x1 > 0:
                crop_x1 = max(0, crop_x1 - diff)
            else:
                crop_x2 = min(content_w, crop_x2 + diff)

        if actual_h < square_side:
            diff = square_side - actual_h
            if crop_y1 > 0:
                crop_y1 = max(0, crop_y1 - diff)
            else:
                crop_y2 = min(content_h, crop_y2 + diff)

        # 最终裁剪
        pil_img = pil_img.crop((crop_x1, crop_y1, crop_x2, crop_y2))

    # 缩放到目标尺寸
    final_img = pil_img.resize((target_size, target_size), Image.LANCZOS)

    return final_img


def main():
    image_path = "E:/data/gitCode/ZZM/.dumate/inbox/default.jpg"
    output_dir = "E:/data/gitCode/ZZM/seals"
    os.makedirs(output_dir, exist_ok=True)

    img = cv2.imread(image_path)
    img = cv2.flip(img, 1)
    height, width = img.shape[:2]

    print(f"图片尺寸: {width}x{height}")

    # 精确定义5个印章区域
    seal_regions = [
        ("发票", 20, 20, 340, 330),
        ("私章", 50, 360, 320, 600),
        ("合同", 350, 420, 680, 780),
        ("财务", 20, 800, 390, 1180),
        ("公章", 720, 780, 1050, 1180),
    ]

    for name, left, upper, right, lower in seal_regions:
        left = max(0, left)
        upper = max(0, upper)
        right = min(width, right)
        lower = min(height, lower)

        print(f"\n处理 {name}: ({left},{upper})-({right},{lower})")

        rgba_img, mask = smart_extract_red(img, left, upper, right, lower)

        final_img = create_square_seal(rgba_img, mask, target_size=600)

        output_path = os.path.join(output_dir, f"{name}_seal.png")
        final_img.save(output_path, "PNG")
        print(f"  ✓ 已保存: {output_path}")

    print("\n✓ 所有印章提取完成!")


if __name__ == "__main__":
    main()
