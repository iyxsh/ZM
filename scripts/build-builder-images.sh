#!/usr/bin/env bash
# ============================================================
# ZZM builder 镜像构建 & 推送脚本
# ------------------------------------------------------------
# 用途：把 Tauri 各平台工具链固化成镜像，推送到本地 Container Registry，
#       供 CI 直接 `image: ${BUILDER_REGISTRY}/builder-tauri-<x>:latest` 使用。
#
# 用法（在有 Docker 的机器上执行；开发机 Docker 未就绪时跳过本步，P0 不受影响）：
#     bash scripts/build-builder-images.sh                  # 构建全部
#     bash scripts/build-builder-images.sh linux android    # 只构建指定目标
#     REGISTRY=192.168.56.11:5000/iyxsh/zm bash scripts/build-builder-images.sh
#
# 【与 AstrologAsStar 的差异】
#   AstrologAsStar 的 builder-* 已在 registry 中；本脚本产出 ZM 自己的 builder-*。
#   registry 节点：192.168.56.11:5000（n8n VM 旁的 registry 主机）。
#
# 【P0 说明】当前开发机 Docker 守护进程不可用，且 runner 侧走「基础镜像 + ci-setup.sh」，
#   故本脚本在 P0 不必执行。P1 启用 android / P2 启用 windows 时建议先跑本脚本，
#   可把每次构建的依赖安装时间（数分钟）降为 0。
# ============================================================
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

REGISTRY="${REGISTRY:-192.168.56.11:5000/iyxsh/zm}"
NODE_VER="${NODE_VER:-v22.14.0}"

ALL_TARGETS=(linux android windows)
if [ "$#" -gt 0 ]; then TARGETS=("$@"); else TARGETS=("${ALL_TARGETS[@]}"); fi

log() { printf '\n\033[1;32m>>> [builder]\033[0m %s\n' "$*"; }

command -v docker >/dev/null 2>&1 || {
  echo "✗ 未找到 docker —— 本脚本需在有 Docker 守护进程的机器上执行。"
  echo "  当前 runner 侧策略（见 PACKAGING-PLAN §2）：P0 用基础镜像 + scripts/ci-setup.sh，"
  echo "  无需 builder 镜像；待 Docker 就绪后再执行本脚本即可切换到预构建镜像（提速）。"
  exit 0
}

for t in "${TARGETS[@]}"; do
  DF="docker/Dockerfile.builder-tauri-${t}"
  [ -f "$DF" ] || { echo "✗ 缺少 $DF"; exit 1; }
  IMG="${REGISTRY}/builder-tauri-${t}:latest"
  log "构建 ${IMG}"
  docker build \
    --build-arg "NODE_VER=${NODE_VER}" \
    -f "$DF" \
    -t "$IMG" \
    docker/
  log "推送 ${IMG}"
  docker push "$IMG"
done

log "完成。CI 侧可用镜像："
for t in "${TARGETS[@]}"; do echo "   ${REGISTRY}/builder-tauri-${t}:latest"; done
echo
echo "提示：切换 CI 到预构建镜像，只需把 config/targets.yml 中对应 target 的 base 改为"
echo "      \${BUILDER_REGISTRY}/builder-tauri-<t>:latest 并重跑 scripts/gen-gitlab-ci.py。"
