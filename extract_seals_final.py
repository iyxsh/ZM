#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
最终版本：手动精确定位 + OpenCV HSV提取印章
"""

import cv2
import numpy as np
from PIL import Image
import os


def extract_red_region(img_bgr, x1, y1, x2, y2):
    """提取指定区域内的红色印章"""
    roi = img_bgr[y1:y2, x1:x2]

    # 转为HSV
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)

    # 红色HSV范围（更宽泛）
    lower_red1 = np.array([0, 40, 40])
    upper_red1 = np.array([20, 255, 255])
    lower_red2 = np.array([150, 40, 40])
    upper_red2 = np.array([180, 255, 255])

    mask1 = cv2.inRange(hsv, lower_red1, upper_red1)
    mask2 = cv2.inRange(hsv, lower_red2, upper_red2)
    mask = cv2.bitwise_or(mask1, mask2)

    # 形态学优化
    kernel = np.ones((5, 5), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    mask = cv2.morphologyEx(
        mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8), iterations=1
    )

    # 创建透明背景
    roi_rgba = cv2.cvtColor(roi, cv2.COLOR_BGR2BGRA)
    roi_rgba[:, :, 3] = mask

    return roi_rgba, mask


def create_square_seal(rgba_img, target_size=600):
    """将印章转为居中正方形"""
    # 转为Pillow
    pil_img = Image.fromarray(cv2.cvtColor(rgba_img, cv2.COLOR_BGRA2RGBA))

    # 裁剪掉透明边缘
    bbox = pil_img.getbbox()
    if bbox:
        pil_img = pil_img.crop(bbox)

    content_w, content_h = pil_img.size

    # 创建正方形画布
    square_size = max(content_w, content_h, target_size)
    square_canvas = Image.new("RGBA", (square_size, square_size), (255, 255, 255, 0))

    # 居中粘贴
    paste_x = (square_size - content_w) // 2
    paste_y = (square_size - content_h) // 2
    square_canvas.paste(pil_img, (paste_x, paste_y), pil_img)

    # 缩放到目标尺寸
    final_img = square_canvas.resize((target_size, target_size), Image.LANCZOS)

    return final_img


def main():
    image_path = "E:/data/gitCode/ZZM/.dumate/inbox/default.jpg"
    output_dir = "E:/data/gitCode/ZZM/seals"
    os.makedirs(output_dir, exist_ok=True)

    # 读取原图并翻转（纠正镜像）
    img = cv2.imread(image_path)
    img = cv2.flip(img, 1)
    height, width = img.shape[:2]

    print(f"图片尺寸: {width}x{height}")

    # 手动精确定义的5个印章区域（翻转后的坐标）
    # 格式: (name, left, upper, right, lower)
    seal_regions = [
        ("发票", 690, 10, 1020, 280),  # 发票专用章 - 翻转后右上
        ("私章", 650, 320, 880, 560),  # 范印 - 翻转后右中
        ("合同", 340, 380, 640, 710),  # 合同专用章 - 翻转后中
        ("财务", 20, 730, 370, 1080),  # 财务专用章 - 翻转后左下
        ("公章", 680, 840, 1040, 1220),  # 公章 - 翻转后右下
    ]

    for name, left, upper, right, lower in seal_regions:
        # 边界检查
        left = max(0, left)
        upper = max(0, upper)
        right = min(width, right)
        lower = min(height, lower)

        print(f"\n处理 {name}: ({left},{upper})-({right},{lower})")

        # 提取红色印章
        rgba_img, mask = extract_red_region(img, left, upper, right, lower)

        # 创建正方形印章
        final_img = create_square_seal(rgba_img, target_size=600)

        # 保存
        output_path = os.path.join(output_dir, f"{name}_seal.png")
        final_img.save(output_path, "PNG")

        # 统计
        mask_pixels = cv2.countNonZero(mask)
        print(f"  保存: {output_path} ({final_img.size}), 印章像素: {mask_pixels}")

    print("\n✓ 所有印章提取完成!")


if __name__ == "__main__":
    main()
