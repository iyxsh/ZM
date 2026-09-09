#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
最佳实践版印章提取（联网优化后）
技术栈: OpenCV + Pillow
流程: 高斯模糊 → HSV颜色分割 → 连通域去噪 → 形态学优化 → 透明背景 → 居中正方形
"""

import cv2
import numpy as np
from PIL import Image
import os


def extract_seal_best(img_bgr, x1, y1, x2, y2):
    """使用最佳实践提取印章"""
    roi = img_bgr[y1:y2, x1:x2]

    # Step 1: 高斯模糊，平滑边缘，减少噪点
    blurred = cv2.GaussianBlur(roi, (5, 5), 0)

    # Step 2: HSV颜色空间转换
    hsv = cv2.cvtColor(blurred, cv2.COLOR_BGR2HSV)

    # Step 3: 红色HSV掩膜（更宽泛的范围，覆盖各种红色）
    lower_red1 = np.array([0, 50, 50])
    upper_red1 = np.array([20, 255, 255])
    lower_red2 = np.array([150, 50, 50])
    upper_red2 = np.array([180, 255, 255])

    mask1 = cv2.inRange(hsv, lower_red1, upper_red1)
    mask2 = cv2.inRange(hsv, lower_red2, upper_red2)
    mask = cv2.bitwise_or(mask1, mask2)

    # Step 4: 形态学操作 - 闭运算填孔洞
    kernel = np.ones((5, 5), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)

    # Step 5: 形态学操作 - 开运算去噪点
    kernel_small = np.ones((3, 3), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel_small, iterations=1)

    # Step 6: 连通域分析，去除小噪点
    num_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(
        mask, connectivity=8
    )
    min_area = 200  # 最小面积阈值
    clean_mask = np.zeros_like(mask)

    for i in range(1, num_labels):  # 跳过背景(0)
        area = stats[i, cv2.CC_STAT_AREA]
        if area >= min_area:
            clean_mask[labels == i] = 255

    # Step 7: 保留原图颜色，应用掩膜
    roi_rgba = cv2.cvtColor(roi, cv2.COLOR_BGR2BGRA)
    roi_rgba[:, :, 3] = clean_mask

    return roi_rgba, clean_mask


def center_crop_square(rgba_img, mask, target_size=600):
    """以印章内容为中心裁剪正方形"""
    # 转为Pillow
    pil_img = Image.fromarray(cv2.cvtColor(rgba_img, cv2.COLOR_BGRA2RGBA))

    # 找到印章内容的边界
    h, w = mask.shape
    y_indices, x_indices = np.where(mask > 0)

    if len(y_indices) == 0 or len(x_indices) == 0:
        # 没有检测到印章，返回原图
        pil_img = pil_img.resize((target_size, target_size), Image.LANCZOS)
        return pil_img

    # 计算印章内容的边界框
    y_min, y_max = y_indices.min(), y_indices.max()
    x_min, x_max = x_indices.min(), x_indices.max()

    # 添加15%边距
    margin_x = int((x_max - x_min) * 0.15)
    margin_y = int((y_max - y_min) * 0.15)

    crop_x1 = max(0, x_min - margin_x)
    crop_y1 = max(0, y_min - margin_y)
    crop_x2 = min(w, x_max + margin_x)
    crop_y2 = min(h, y_max + margin_y)

    # 裁剪出印章区域
    seal_crop = pil_img.crop((crop_x1, crop_y1, crop_x2, crop_y2))

    # 创建正方形画布
    cw, ch = seal_crop.size
    side = max(cw, ch)

    # 如果印章太小，按原始比例居中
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

    # 读取原图
    img = cv2.imread(image_path)
    if img is None:
        print("错误: 无法读取图片")
        return

    # 水平翻转纠正镜像
    img = cv2.flip(img, 1)
    height, width = img.shape[:2]
    print(f"原图尺寸: {width}x{height}")

    # 精确定义的5个印章区域（翻转后的坐标）
    seal_regions = [
        ("发票", 690, 10, 1020, 280),  # 发票专用章
        ("私章", 650, 320, 880, 560),  # 范印
        ("合同", 340, 380, 640, 710),  # 合同专用章
        ("财务", 20, 730, 370, 1080),  # 财务专用章
        ("公章", 680, 780, 1050, 1220),  # 公章
    ]

    for name, left, upper, right, lower in seal_regions:
        left = max(0, left)
        upper = max(0, upper)
        right = min(width, right)
        lower = min(height, lower)

        print(f"\n处理 {name}: ({left},{upper})-({right},{lower})")

        # 提取印章
        rgba_img, mask = extract_seal_best(img, left, upper, right, lower)

        # 创建居中正方形
        final_img = center_crop_square(rgba_img, mask, target_size=600)

        # 保存（不覆盖旧版，用v2后缀）
        output_path = os.path.join(output_dir, f"{name}_seal_v2.png")
        final_img.save(output_path, "PNG")

        pixels = cv2.countNonZero(mask)
        print(f"  ✓ 已保存: {output_path} (600x600, 印章像素: {pixels})")

    print("\n✓ 所有印章提取完成!")


if __name__ == "__main__":
    main()
