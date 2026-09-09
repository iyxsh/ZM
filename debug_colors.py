#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
调试：分析每个印章区域的颜色分布
"""

import cv2
import numpy as np


def analyze_region(img, x1, y1, x2, y2, name):
    """分析区域内的颜色分布"""
    roi = img[y1:y2, x1:x2]
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)

    # 统计H, S, V的分布
    h_values = hsv[:, :, 0].flatten()
    s_values = hsv[:, :, 1].flatten()
    v_values = hsv[:, :, 2].flatten()

    # 过滤掉低饱和度的像素（可能是背景）
    mask = (s_values > 30) & (v_values > 50)
    h_filtered = h_values[mask]

    if len(h_filtered) > 0:
        print(f"\n{name} 区域 ({x1},{y1})-({x2},{y2}):")
        print(
            f"  H均值: {np.mean(h_filtered):.1f}, H范围: {np.min(h_filtered)}-{np.max(h_filtered)}"
        )
        print(
            f"  S均值: {np.mean(s_values[mask]):.1f}, S范围: {np.min(s_values[mask])}-{np.max(s_values[mask])}"
        )
        print(
            f"  V均值: {np.mean(v_values[mask]):.1f}, V范围: {np.min(v_values[mask])}-{np.max(v_values[mask])}"
        )
        print(f"  有效像素数: {len(h_filtered)}")

        # 检查红色区域（0-20 和 160-180）
        red1 = np.sum((h_filtered >= 0) & (h_filtered <= 20))
        red2 = np.sum((h_filtered >= 160) & (h_filtered <= 180))
        print(f"  红色像素(0-20): {red1}, (160-180): {red2}")
    else:
        print(f"\n{name}: 无有效颜色像素")


def main():
    image_path = "E:/data/gitCode/ZZM/.dumate/inbox/default.jpg"
    img = cv2.imread(image_path)
    img = cv2.flip(img, 1)  # 翻转
    height, width = img.shape[:2]

    seal_regions = [
        ("发票", 690, 10, 1020, 280),
        ("私章", 650, 320, 880, 560),
        ("合同", 340, 380, 640, 710),
        ("财务", 20, 730, 370, 1080),
        ("公章", 680, 780, 1050, 1220),
    ]

    for name, left, upper, right, lower in seal_regions:
        left = max(0, left)
        upper = max(0, upper)
        right = min(width, right)
        lower = min(height, lower)
        analyze_region(img, left, upper, right, lower, name)


if __name__ == "__main__":
    main()
