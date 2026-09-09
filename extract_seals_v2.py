#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
重新精确提取图片中的5个印章
"""

from PIL import Image
import os

# 读取原图
img = Image.open("E:/data/gitCode/ZZM/.dumate/inbox/default.jpg").convert("RGBA")
width, height = img.size
print(f"原图尺寸: {width}x{height}")

# 先水平翻转（因为原图是镜像的）
img_flipped = img.transpose(Image.FLIP_LEFT_RIGHT)

# 重新精确定义5个印章的裁剪区域 (left, upper, right, lower)
# 基于翻转后的图像坐标
seal_regions = {
    "发票": (700, 30, 1050, 300),  # 发票专用章（椭圆形，翻转后偏左上）
    "合同": (360, 430, 640, 730),  # 合同专用章（圆形，翻转后居中）
    "私章": (80, 350, 350, 580),  # 私章（方形，翻转后偏左中）
    "财务": (40, 780, 380, 1100),  # 财务专用章（圆形，翻转后左下）
    "公章": (700, 880, 1050, 1200),  # 公章（圆形，翻转后右下）
}

output_dir = "E:/data/gitCode/ZZM/seals"
os.makedirs(output_dir, exist_ok=True)

for name, (left, upper, right, lower) in seal_regions.items():
    # 确保不超出边界
    left = max(0, left)
    upper = max(0, upper)
    right = min(width, right)
    lower = min(height, lower)

    # 裁剪区域
    crop = img_flipped.crop((left, upper, right, lower))

    # 去除背景（将非红色区域变为透明）
    pixels = crop.load()
    for y in range(crop.height):
        for x in range(crop.width):
            r, g, b, a = pixels[x, y]
            # 检测红色（印章颜色）：R显著高于G和B
            if r > 90 and (r - g) > 25 and (r - b) > 25:
                # 保留红色
                pixels[x, y] = (r, int(g * 0.4), int(b * 0.4), 255)
            else:
                # 背景设为透明
                pixels[x, y] = (255, 255, 255, 0)

    # 保存
    output_path = f"{output_dir}/{name}_seal.png"
    crop.save(output_path)
    print(f"已保存: {output_path} ({crop.width}x{crop.height})")

print("\n所有印章提取完成!")
