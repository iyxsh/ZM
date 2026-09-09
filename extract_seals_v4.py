#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
使用颜色分析精确定位印章位置
"""

from PIL import Image
import os

# 读取原图
img = Image.open("E:/data/gitCode/ZZM/.dumate/inbox/default.jpg").convert("RGBA")
width, height = img.size
print(f"原图尺寸: {width}x{height}")

# 先水平翻转
img_flipped = img.transpose(Image.FLIP_LEFT_RIGHT)


# 分析红色像素分布来定位印章
def find_red_regions(image, red_threshold=90, diff_threshold=25):
    """找到图像中所有红色区域的大致位置"""
    pixels = image.load()
    red_points = []

    for y in range(image.height):
        for x in range(image.width):
            r, g, b, a = pixels[x, y]
            if (
                r > red_threshold
                and (r - g) > diff_threshold
                and (r - b) > diff_threshold
            ):
                red_points.append((x, y))

    return red_points


red_points = find_red_regions(img_flipped)
print(f"找到 {len(red_points)} 个红色像素")

# 简单聚类找到5个印章的大致中心
if red_points:
    # 按y坐标排序后分组
    red_points_sorted = sorted(red_points, key=lambda p: p[1])

    # 找到y方向的分组
    groups = []
    current_group = [red_points_sorted[0]]

    for i in range(1, len(red_points_sorted)):
        if red_points_sorted[i][1] - current_group[-1][1] < 200:
            current_group.append(red_points_sorted[i])
        else:
            groups.append(current_group)
            current_group = [red_points_sorted[i]]
    groups.append(current_group)

    print(f"初步分组数: {len(groups)}")

    # 对每个组按x分组（处理同一水平线上的多个印章）
    final_groups = []
    for group in groups:
        group_sorted_x = sorted(group, key=lambda p: p[0])
        sub_groups = []
        current_sub = [group_sorted_x[0]]

        for i in range(1, len(group_sorted_x)):
            if group_sorted_x[i][0] - current_sub[-1][0] < 200:
                current_sub.append(group_sorted_x[i])
            else:
                sub_groups.append(current_sub)
                current_sub = [group_sorted_x[i]]
        sub_groups.append(current_sub)
        final_groups.extend(sub_groups)

    print(f"最终分组数: {len(final_groups)}")

    # 计算每组的边界框和中心点
    regions = []
    for i, group in enumerate(final_groups):
        xs = [p[0] for p in group]
        ys = [p[1] for p in group]

        left, right = min(xs), max(xs)
        top, bottom = min(ys), max(ys)
        center_x = (left + right) // 2
        center_y = (top + bottom) // 2

        # 扩展边界框
        margin = 20
        left = max(0, left - margin)
        top = max(0, top - margin)
        right = min(width, right + margin)
        bottom = min(height, bottom + margin)

        regions.append(
            {
                "index": i,
                "left": left,
                "top": top,
                "right": right,
                "bottom": bottom,
                "center": (center_x, center_y),
                "pixels": len(group),
            }
        )

        print(
            f"区域 {i}: ({left}, {top}) - ({right}, {bottom}), 像素数: {len(group)}, 中心: ({center_x}, {center_y})"
        )

# 手动定义印章名称（根据位置从上到下）
# 基于分析结果手动调整
seal_names = ["发票", "私章", "合同", "财务", "公章"]

# 如果自动检测的区域不够，使用手动坐标
if len(regions) < 5:
    print("\n使用手动精确定义的区域:")
    # 基于图像观察，手动定义（翻转后的坐标）
    seal_regions = {
        "发票": (720, 20, 1000, 260),  # 发票专用章 - 翻转后右上
        "私章": (650, 340, 850, 520),  # 范印 - 翻转后右中
        "合同": (380, 420, 620, 700),  # 合同专用章 - 翻转后中
        "财务": (40, 750, 350, 1050),  # 财务专用章 - 翻转后左下
        "公章": (720, 850, 1020, 1180),  # 公章 - 翻转后右下
    }
else:
    # 使用检测到的区域，但需要映射到正确的名称
    # 按y坐标排序
    regions_sorted = sorted(regions, key=lambda r: r["top"])
    seal_regions = {}
    for i, region in enumerate(regions_sorted[:5]):
        if i < len(seal_names):
            name = seal_names[i]
            seal_regions[name] = (
                region["left"],
                region["top"],
                region["right"],
                region["bottom"],
            )

output_dir = "E:/data/gitCode/ZZM/seals"
os.makedirs(output_dir, exist_ok=True)

# 目标正方形尺寸
TARGET_SIZE = 600

for name, (left, upper, right, lower) in seal_regions.items():
    # 确保不超出边界
    left = max(0, left)
    upper = max(0, upper)
    right = min(width, right)
    lower = min(height, lower)

    # 裁剪区域
    crop = img_flipped.crop((left, upper, right, lower))
    print(f"\n处理 {name}: 原始裁剪尺寸 {crop.size}")

    # 去除背景
    pixels = crop.load()
    for y in range(crop.height):
        for x in range(crop.width):
            r, g, b, a = pixels[x, y]
            if r > 90 and (r - g) > 25 and (r - b) > 25:
                pixels[x, y] = (r, int(g * 0.4), int(b * 0.4), 255)
            else:
                pixels[x, y] = (255, 255, 255, 0)

    # 统一为正方形
    content_w, content_h = crop.size
    square_size = max(content_w, content_h, TARGET_SIZE)

    square_canvas = Image.new("RGBA", (square_size, square_size), (255, 255, 255, 0))

    paste_x = (square_size - content_w) // 2
    paste_y = (square_size - content_h) // 2

    square_canvas.paste(crop, (paste_x, paste_y), crop)

    final_img = square_canvas.resize((TARGET_SIZE, TARGET_SIZE), Image.LANCZOS)

    output_path = f"{output_dir}/{name}_seal.png"
    final_img.save(output_path)
    print(f"已保存: {output_path} ({final_img.width}x{final_img.height})")

print("\n所有印章提取完成! 均为正方形 600x600")
