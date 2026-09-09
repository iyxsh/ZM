#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
提取图片中的5个印章并生成透明背景图
"""

from PIL import Image
import os

# 读取原图
img = Image.open("E:/data/gitCode/ZZM/.dumate/inbox/default.jpg").convert("RGBA")
width, height = img.size
print(f"原图尺寸: {width}x{height}")

# 根据图像观察，5个印章的大致位置（左右镜像，需要翻转）
# 由于图像是镜像的，先水平翻转
img_flipped = img.transpose(Image.FLIP_LEFT_RIGHT)

# 定义5个印章的裁剪区域 (left, upper, right, lower)
# 基于镜像翻转后的坐标
seal_regions = {
    "公章": (180, 730, 460, 1000),  # 左下角圆形公章
    "合同": (280, 430, 540, 700),  # 中间圆形合同章
    "发票": (80, 40, 300, 270),  # 右上角椭圆形发票章
    "财务": (60, 660, 330, 930),  # 右下角圆形财务章
    "私章": (80, 360, 240, 510),  # 右侧方形私章
}

output_dir = "E:/data/gitCode/ZZM/seals"
os.makedirs(output_dir, exist_ok=True)

for name, (left, upper, right, lower) in seal_regions.items():
    # 裁剪区域
    crop = img_flipped.crop((left, upper, right, lower))

    # 去除背景（将非红色区域变为透明）
    pixels = crop.load()
    for y in range(crop.height):
        for x in range(crop.width):
            r, g, b, a = pixels[x, y]
            # 检测红色（印章颜色）：R高，G和B相对较低
            if r > 100 and g < 150 and b < 150 and (r - g) > 30:
                # 保留红色，但调整透明度使其更自然
                intensity = min(255, int(r * 1.2))
                pixels[x, y] = (intensity, int(g * 0.3), int(b * 0.3), 255)
            else:
                # 背景设为透明
                pixels[x, y] = (255, 255, 255, 0)

    # 保存
    output_path = f"{output_dir}/{name}_seal.png"
    crop.save(output_path)
    print(f"已保存: {output_path} ({crop.width}x{crop.height})")

print("\n所有印章提取完成!")
