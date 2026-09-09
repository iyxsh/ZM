#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
v6：旋转校正 + 去纸张底色 + 清晰度增强（联网复核最佳实践后的全离线实现）

三项核心改进
────────────
1) 旋转校正（圆形章）——业界通用 minAreaRect / HoughCircles 对圆无效（圆旋转对称）
   本实现：中心五角星的径向剖面 r(θ) 周期为 72°，对其做 FFT，
   5 次谐波的"相位"直接给出星尖朝向 φ（不依赖峰值检测，抗噪）。
   再用 r = (φ-270) mod 72 归一化到 [-36,36] —— 5 个星尖相差 72°，
   故该区间内解唯一，无歧义。旋转后复测 φ 做自校验。
   无星章（发票/私章）走 minAreaRect / 外接轮廓兜底。

2) 去纸张底色 —— 业界 PS"通道法"的数学等价：颜色去卷积
   观测色 = α·印泥 + (1-α)·纸张  ⇒  α 与纯印泥色可解
   在绿通道（红章最暗、纸最亮）上解 α，再反解出无纸色的纯印泥 RGB。

3) 清晰度 —— USM 锐化（搜索结论：数量25/半径1.5px 为印章最佳参数）
   + 饱和度提升，还原印泥质感。

依赖 opencv-python-headless + Pillow + numpy，全离线。
"""

import cv2
import numpy as np
from PIL import Image
import os

SRC = "C:/Users/pc/Downloads/default.jpg"
OUT_DIR = "E:/data/gitCode/ZZM/seals"
SIZE = 900            # 输出正方形边长（提高清晰度）
SUPER = 2             # 超采样倍数（先放大再处理，细节更足）
MIN_AREA = 4000
ALPHA_LO   = 0.18      # S曲线下拐点：低于此值视为纸缝 → 压到全透明
ALPHA_HI   = 0.62      # S曲线上拐点：高于此值视为墨迹 → 拉到不透明


# ─────────────────────────── 基础：红色掩膜 ───────────────────────────
def detect_red_mask(img_bgr):
    blurred = cv2.GaussianBlur(img_bgr, (5, 5), 0)
    hsv = cv2.cvtColor(blurred, cv2.COLOR_BGR2HSV)
    m1 = cv2.inRange(hsv, (0, 30, 30), (30, 255, 255))
    m2 = cv2.inRange(hsv, (150, 30, 30), (180, 255, 255))
    mask = cv2.bitwise_or(m1, m2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8), iterations=2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8), iterations=1)
    return mask


def find_seal_blobs(mask):
    n, _, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
    blobs = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if area < MIN_AREA:
            continue
        blobs.append({
            "bbox": (int(x), int(y), int(w), int(h)),
            "area": int(area),
            "centroid": (float(centroids[i][0]), float(centroids[i][1])),
        })
    return blobs


def label_by_position(blobs):
    """按质心位置映射标签（v5 已验证的布局）"""
    blobs.sort(key=lambda b: -b["area"])
    top5 = blobs[:5]
    xs = np.array([b["centroid"][0] for b in top5])
    ys = np.array([b["centroid"][1] for b in top5])
    nx = (xs - xs.min()) / (xs.max() - xs.min() + 1e-6)
    ny = (ys - ys.min()) / (ys.max() - ys.min() + 1e-6)
    scored = []
    for i, b in enumerate(top5):
        scored.append((b, {
            "发票": abs(nx[i] - 1.0) + abs(ny[i] - 0.0),   # 右上
            "私章": abs(nx[i] - 1.0) + abs(ny[i] - 0.5),   # 右中
            "合同": abs(nx[i] - 0.5) + abs(ny[i] - 0.5),   # 中央
            "财务": abs(nx[i] - 0.0) + abs(ny[i] - 1.0),   # 左下
            "公章": abs(nx[i] - 1.0) + abs(ny[i] - 1.0),   # 右下
        }))
    used, assign = set(), {}
    cands = [(b, sorted(sc.items(), key=lambda x: x[1])) for b, sc in scored]
    cands.sort(key=lambda x: -(x[1][1][1] - x[1][0][1]))
    for b, ranking in cands:
        for lab, _ in ranking:
            if lab not in used:
                assign[lab] = b
                used.add(lab)
                break
    return assign


# ─────────────────────── 旋转：FFT 5 次谐波相位 ───────────────────────
def radial_profile(mask_sub, R, rmax_ratio=0.42):
    """核心区径向剖面：每个角度方向上墨迹像素计数（比"最远距离"抗文字干扰）"""
    h, w = mask_sub.shape
    angs = np.arange(0, 360, 1.0)
    rr = np.arange(1, rmax_ratio * R, 0.5)
    prof = np.empty(len(angs))
    for i, A in enumerate(angs):
        th = np.radians(A)
        xs = (w / 2 + rr * np.cos(th)).astype(int)
        ys = (h / 2 + rr * np.sin(th)).astype(int)
        ok = (xs >= 0) & (xs < w) & (ys >= 0) & (ys < h)
        prof[i] = sum(1 for j in range(len(rr)) if ok[j] and mask_sub[ys[j], xs[j]])
    return prof


def scan_harmonics(mask_sub, R):
    """扫描各核心半径，返回 [(ratio, m5, share, phi), ...]"""
    out = []
    for ratio in np.arange(0.20, 0.58, 0.02):
        prof = radial_profile(mask_sub, R, ratio)
        if prof.std() < 1e-6:
            continue
        p = prof - prof.mean()
        F = np.fft.rfft(p) / len(p)
        mags = [abs(F[k]) * 2 for k in range(1, 9)]
        m5 = mags[4]
        share = m5 / (sum(mags) + 1e-6)
        phi = (-np.degrees(np.angle(F[5])) / 5.0) % 360.0
        out.append((float(ratio), float(m5), float(share), float(phi)))
    return out


def circular_std(angles_deg):
    """圆统计量：角度的标准差（度）"""
    a = np.radians(np.asarray(angles_deg))
    C, S = np.cos(a).mean(), np.sin(a).mean()
    R = np.hypot(C, S)
    return np.degrees(np.sqrt(max(0.0, -2.0 * np.log(max(R, 1e-9))))), np.degrees(np.arctan2(S, C)) % 360.0


def detect_star_rotation(mask_sub, R):
    """判据 = 5次谐波占比够高 **且** phi 跨半径稳定（真星才稳定，文字噪声会漂移）"""
    sc = scan_harmonics(mask_sub, R)
    if not sc:
        return False, 0.0, "无数据", 0.0, 0.0
    cands = [s for s in sc if s[2] >= 0.12]           # 5 次谐波占比门槛
    if len(cands) < 4:
        best = max(sc, key=lambda s: s[2])
        return False, 0.0, f"无星(最大占比={best[2]:.2f})", best[1], best[2]
    std, cmean = circular_std([c[3] for c in cands])
    m5max = max(c[1] for c in cands)
    share_max = max(c[2] for c in cands)
    if std <= 3.0:
        rot = rotation_from_phi(cmean)
        return True, rot, f"五角星FFT(phi={cmean:.1f}±{std:.2f}°, 谐波={m5max:.1f}, 占比={share_max:.2f})", m5max, share_max
    return False, 0.0, f"无星(相位漂移±{std:.1f}°, 占比={share_max:.2f})", m5max, share_max


def star_harmonic_phase(mask_sub, R):
    """兼容旧接口"""
    ok, rot, how, m5, share = detect_star_rotation(mask_sub, R)
    return m5, 0.0


def rotation_from_phi(phi):
    """把 phi 处的星尖转正到正上方(270°)。
    OpenCV 正角度在 y-down 坐标系下为逆时针 ⇒ 点角 θ 变为 θ-r
    令 φ-r ≡ 270 (mod 360) ⇒ r = (φ-270) mod 72，归一到 [-36,36]"""
    r = (phi - 270.0) % 72.0
    return r - 72.0 if r > 36 else r


def compute_rotation(mask_sub, R, name):
    """优先五角星 FFT；无星则按外接椭圆兜底。"""
    ok, rot, how, m5, share = detect_star_rotation(mask_sub, R)
    if ok:
        return float(rot), how

    # 无星：外接椭圆 —— 仅当明显扁长时才校正，近圆则角度不可信
    m8 = (mask_sub > 0).astype(np.uint8) * 255
    cnts, _ = cv2.findContours(m8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return 0.0, f"{how}→无轮廓"
    c = max(cnts, key=cv2.contourArea)
    if len(c) < 5:
        return 0.0, f"{how}→点太少"
    (cx, cy), (MA, ma), ang = cv2.fitEllipse(c)   # MA/ma = 两条轴长
    aspect = max(MA, ma) / max(min(MA, ma), 1e-6)
    if aspect < 1.15:
        return 0.0, f"{how}→近圆(长短轴比{aspect:.2f})保持原角度"
    # 长轴方向：fitEllipse 的 ang 是"宽"轴方向，"高"轴在 ang+90
    theta_major = ang if MA >= ma else ang + 90.0
    # 旋转后 θ' = θ - r，要长轴水平(θ'=0) ⇒ r = θ_major，再归一到 [-90,90]
    rot = (theta_major + 90.0) % 180.0 - 90.0
    return float(rot), f"{how}→椭圆长轴校平(比{aspect:.2f}, 轴角{theta_major%180:.1f}°)"


def rotate_verify(mask_sub, rot, R):
    """自校验：按 rot 旋转后重新做星型检测，得到的"还需旋转量"应 ≈ 0"""
    h, w = mask_sub.shape
    M = cv2.getRotationMatrix2D((w / 2, h / 2), rot, 1.0)
    rot_mask = cv2.warpAffine(mask_sub.astype(np.uint8), M, (w, h),
                              flags=cv2.INTER_NEAREST, borderValue=0)
    ok, rot2, how2, m5, share = detect_star_rotation(rot_mask, R)
    if not ok:
        return None, how2
    return rot2, how2


# ─────────────────── 去纸张底色：颜色去卷积（α matting）───────────────
def estimate_paper_global(img_bgr, red_mask, fallback=(245.0, 245.0, 245.0)):
    """从全图估计纸张色：取"非红且亮"的像素（纸面远多于 ROI 内）"""
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    cand = (red_mask == 0) & (gray > 0)
    if cand.sum() < 100:
        return np.array(fallback, dtype=np.float32)
    thr = np.percentile(gray[cand], 80)
    px = cand & (gray >= thr)
    if px.sum() < 50:
        px = cand
    b, g, r = cv2.split(img_bgr.astype(np.float32))
    return np.array([np.median(b[px]), np.median(g[px]), np.median(r[px])], dtype=np.float32)


def levels_normalize(img_bgr, paper, black_pct=2.0):
    """色阶归一化：本图欠曝光（纸面仅 166，正常扫描应 ~240），
    印泥对比度被压扁，直接解 α 会整体发虚。先把纸拉回白、黑字拉回黑。
    黑场用"亮度"统一取（逐通道取会造成色偏），白场用逐通道纸色。"""
    img = img_bgr.astype(np.float32)
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    black = float(np.percentile(gray, black_pct))
    out = np.empty_like(img)
    for c in range(3):
        w = float(paper[c])
        d = max(w - black, 1.0)
        out[..., c] = np.clip((img[..., c] - black) / d * 255.0, 0, 255)
    return out.astype(np.uint8), black


def unmix_paper(roi_bgr, mask, paper_global=None):
    """观测 = α·印泥 + (1-α)·纸张。
    在绿通道解 α（红章最暗、纸最亮），再反解出纯印泥 RGB。"""
    roi = roi_bgr.astype(np.float32)
    b, g, r = cv2.split(roi)
    gray = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2GRAY)

    # 纸张色：优先用全图估计（ROI 内纸面常被黑字/表格线污染）
    if paper_global is not None:
        paper = np.asarray(paper_global, dtype=np.float32)
    else:
        outside = (~mask) & (gray > 0)
        if outside.sum() > 50:
            thr = np.percentile(gray[outside], 75)
            paper_px = outside & (gray >= thr)
            if paper_px.sum() < 20:
                paper_px = outside
            paper = np.array([np.median(b[paper_px]), np.median(g[paper_px]),
                              np.median(r[paper_px])], dtype=np.float32)
        else:
            paper = np.array([245.0, 245.0, 245.0], dtype=np.float32)
    # 纸张色下限只做"明显异常"保护（本图背景实测为中性灰 ~167，不能强拉到 200）
    paper = np.maximum(paper, 120.0)

    # 印泥色：取"最红"的像素（红-其它通道差最大处 α≈1，才是纯印泥）
    # ——按灰度取最暗会混入黑字与暗背景，必须按红度取
    if mask.sum() > 50:
        redness = r - np.maximum(b, g)
        thr = np.percentile(redness[mask], 98)
        ink_px = mask & (redness >= thr)
        if ink_px.sum() < 20:
            ink_px = mask
        ink = np.array([np.median(b[ink_px]), np.median(g[ink_px]),
                        np.median(r[ink_px])], dtype=np.float32)
    else:
        ink = np.array([60.0, 40.0, 200.0], dtype=np.float32)

    # 保证印泥明显比纸暗（绿通道对比是解算 α 的基准）
    if paper[1] - ink[1] < 25.0:
        ink[1] = paper[1] - 25.0

    # 第一遍：粗估 α
    denom = (paper[1] - ink[1])
    denom = denom if abs(denom) > 1e-3 else 1.0
    alpha = np.clip((paper[1] - g) / denom, 0.0, 1.0)
    alpha = np.where(mask, alpha, 0.0)

    # 第二遍：用 α 高（墨厚）的像素重估印泥色 —— 避免第一遍取到极端值变成纯红
    solid = mask & (alpha > 0.85)
    if solid.sum() > 50:
        ink = np.array([np.median(b[solid]), np.median(g[solid]),
                        np.median(r[solid])], dtype=np.float32)
        if paper[1] - ink[1] < 25.0:
            ink[1] = paper[1] - 25.0
        denom = (paper[1] - ink[1])
        alpha = np.clip((paper[1] - g) / denom, 0.0, 1.0)
        alpha = np.where(mask, alpha, 0.0)

    # ── α 色阶 + S 曲线 ──
    # 掩膜覆盖整个圆盘（含笔画间纸缝），纸缝只拿到低 α → 整体发虚。
    # 做法：先按分位拉伸，再用 smoothstep 把纸缝压到 0、墨迹拉满，
    # 只保留极窄的边缘过渡做抗锯齿。
    a01 = alpha.copy()
    if mask.sum() > 100:
        vals = a01[mask]
        lo, hi = np.percentile(vals, 2.0), np.percentile(vals, 98.0)
        if hi - lo > 1e-3:
            a01 = np.clip((a01 - lo) / (hi - lo), 0.0, 1.0)
        t = np.clip((a01 - ALPHA_LO) / max(ALPHA_HI - ALPHA_LO, 1e-3), 0.0, 1.0)
        a01 = t * t * (3.0 - 2.0 * t)          # smoothstep
    alpha = np.where(mask, a01, 0.0)

    # 反解纯印泥色：ink_rgb = (obs - (1-α)·paper)/α
    a = alpha[..., None]
    a_safe = np.where(a < 0.05, 0.05, a)
    pure = (roi - (1.0 - a) * paper) / a_safe
    pure = np.clip(pure, 0, 255).astype(np.uint8)

    # α 软化边缘（避免锯齿）
    alpha_u8 = (alpha * 255).astype(np.uint8)
    alpha_u8 = cv2.GaussianBlur(alpha_u8, (3, 3), 0)
    alpha_u8[~mask] = 0
    return pure, alpha_u8, paper, ink


# ─────────────────────────── 清晰度：USM 锐化 ───────────────────────────
def usm_sharpen(bgr, amount=1.4, radius=1.5):
    """USM 锐化（业界印章参数：数量≈25/半径1.5px，此处 amount 为归一化强度）"""
    blur = cv2.GaussianBlur(bgr, (0, 0), radius)
    return cv2.addWeighted(bgr, 1.0 + amount, blur, -amount, 0)


def boost_saturation(bgr, factor=1.25):
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
    hsv[:, :, 1] = np.clip(hsv[:, :, 1] * factor, 0, 255)
    hsv[:, :, 2] = np.clip(hsv[:, :, 2] * 1.05, 0, 255)
    return cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)


# ─────────────────────────────── 主流程 ───────────────────────────────
def process_one(img_bgr, blob, name, paper_global=None):
    x, y, w, h = blob["bbox"]
    R = max(w, h) / 2.0

    # 1) 在 ROI 内做精细掩膜
    pad = int(R * 0.30)
    H, W = img_bgr.shape[:2]
    x1, y1 = max(0, x - pad), max(0, y - pad)
    x2, y2 = min(W, x + w + pad), min(H, y + h + pad)
    roi = img_bgr[y1:y2, x1:x2].copy()

    # 超采样提升清晰度
    if SUPER > 1:
        roi = cv2.resize(roi, None, fx=SUPER, fy=SUPER, interpolation=cv2.INTER_CUBIC)

    mask = detect_red_mask(roi)
    # 只保留 ROI 内大块（去纸面红色线条噪点）
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    keep = np.zeros_like(mask)
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] >= 600 * (SUPER ** 2):
            keep[labels == i] = 255
    mask = keep > 0

    # 2) 旋转校正
    rot, how = compute_rotation(mask.astype(np.uint8), R * SUPER, name)
    rh, rw = mask.shape

    def _rot(arr, interp, border):
        M = cv2.getRotationMatrix2D((rw / 2, rh / 2), rot, 1.0)
        return cv2.warpAffine(arr, M, (rw, rh), flags=interp, borderValue=border)

    roi_rot = _rot(roi, cv2.INTER_CUBIC, (255, 255, 255))
    mask_rot = _rot(mask.astype(np.uint8), cv2.INTER_NEAREST, 0) > 0

    # 自校验
    rot2, how2 = rotate_verify(mask.astype(np.uint8), rot, R * SUPER)

    # 3) 去纸张底色（颜色去卷积）
    pure, alpha, paper, ink = unmix_paper(roi_rot, mask_rot, paper_global)

    # 4) 清晰度增强
    pure = usm_sharpen(pure, amount=1.4, radius=1.5)
    pure = boost_saturation(pure, factor=1.25)

    # 5) 合成 RGBA 并居中到正方形
    rgba = cv2.cvtColor(pure, cv2.COLOR_BGR2BGRA)
    rgba[:, :, 3] = alpha
    pil = Image.fromarray(cv2.cvtColor(rgba, cv2.COLOR_BGRA2RGBA))

    # 按有效内容裁剪（留 8% 边距）
    ys, xs = np.nonzero(alpha > 12)
    if len(ys):
        x_min, x_max, y_min, y_max = xs.min(), xs.max(), ys.min(), ys.max()
        mx = int((x_max - x_min) * 0.08)
        my = int((y_max - y_min) * 0.08)
        pil = pil.crop((max(0, x_min - mx), max(0, y_min - my),
                        min(pil.width, x_max + mx), min(pil.height, y_max + my)))

    cw, ch = pil.size
    side = max(cw, ch)
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.paste(pil, ((side - cw) // 2, (side - ch) // 2), pil)
    final = sq.resize((SIZE, SIZE), Image.LANCZOS)
    return final, rot, how, rot2, paper, ink


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    img = cv2.imread(SRC)
    if img is None:
        raise SystemExit(f"读图失败: {SRC}")
    print(f"源图: {img.shape[1]}x{img.shape[0]}")

    # 0) 色阶归一化：先算出纸色/黑场，把欠曝光的图拉回正常
    raw_mask = detect_red_mask(img)
    paper_raw = estimate_paper_global(img, raw_mask)
    img, black = levels_normalize(img, paper_raw)
    print(f"原始纸色 BGR={paper_raw.astype(int)}  黑场={black:.0f}  → 已做色阶归一化")

    mask = detect_red_mask(img)
    blobs = find_seal_blobs(mask)
    assign = label_by_position(blobs)
    paper_global = estimate_paper_global(img, mask)
    print(f"归一化后纸色 BGR = {paper_global.astype(int)}")
    print(f"检测到 {len(blobs)} 个红色区域，取前 5\n")

    order = ["公章", "财务", "合同", "发票", "私章"]
    rows = []
    for name in order:
        b = assign[name]
        final, rot, how, rot2, paper, ink = process_one(img, b, name, paper_global)
        p = os.path.join(OUT_DIR, f"{name}_seal.png")
        final.save(p, "PNG")
        final.save(os.path.join(OUT_DIR, f"{name}_seal_v6.png"), "PNG")
        if rot2 is None:
            ok, chk = "–", "无星(跳过校验)"
        else:
            ok = "✓" if abs(rot2) < 2.0 else "?"
            chk = f"复测残余={rot2:+.2f}°"
        rows.append((name, p, b["area"], rot, how, rot2, ok, paper, ink))
        print(f"[{name}] 面积={b['area']:6d}  旋转={rot:+6.1f}°  {how}")
        print(f"        {chk} {ok}   纸色={paper.astype(int)} 印泥={ink.astype(int)}")
        print(f"        → {p} ({SIZE}x{SIZE})")

    print("\n=== 汇总 ===")
    for name, p, a, rot, how, rot2, ok, _, _ in rows:
        extra = f"残余{rot2:+.2f}°" if rot2 is not None else "无星"
        print(f"  {name}: 旋转 {rot:+6.1f}°  校验{ok}({extra})  {p}")


if __name__ == "__main__":
    main()
