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
#   registry = gitlab.local:5050（WSL2 平台内置 registry；旧的 192.168.56.11:5000 已随 PVE 退役）。
#
# 【镜像链（2026-09-20 起）】三个 builder 均不再自装 Rust/Node，改 FROM 共享工具链层：
#     base-ubuntu-22.04 → tc-rust → tc-node → builder-tauri-<target>
#   ⇒ 跑本脚本前，共享层必须已在 registry 中。首次或层更新后先执行：
#       bash devops-infra/ci-images/build.sh tc-rust tc-node      # 顺序不能反
#   本脚本会做预检：缺 tc-node 就先尝试 pull，仍失败即中止（不静默降级）。
#
# 【P0 说明】当前开发机 Docker 守护进程不可用，且 runner 侧走「基础镜像 + ci-setup.sh」，
#   故本脚本在 P0 不必执行。P1 启用 android / P2 启用 windows 时建议先跑本脚本，
#   可把每次构建的依赖安装时间（数分钟）降为 0。
# ============================================================
set -euo pipefail

# ------------------------------------------------------------
# ① Windows 侧：自动转交 WSL 执行（与 devops-infra/ci-images/build.sh 同范式）
#    docker 守护进程在 WSL 发行版内，宿主 git-bash 里 `command -v docker` 是空的。
#    旧版脚本在此情形下会打印「P0 无需执行」并 **exit 0** —— 看起来像成功，实则什么都没做，
#    是个会误导人的陷阱。现在改为自动转交，宿主与 WSL 内调用同一份文件、行为一致。
# ------------------------------------------------------------
WSL_DISTRO="${WSL_DISTRO:-Ubuntu}"
if ! grep -qiE 'microsoft|wsl' /proc/version 2>/dev/null; then
  SELF_POSIX="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
  case "$SELF_POSIX" in
    /[a-zA-Z]/*)
      # ★★ 盘符必须**转小写**：git-bash 的 $PWD 可能是 /E/...，而 WSL 侧只有 /mnt/e/...
      #    （NTFS 大小写不敏感，但 WSL 的 drvfs 挂载点是小写）⇒ 原样保留大小写会
      #    `/usr/bin/bash: /mnt/E/...: No such file or directory`。2026-09-20 实测踩到。
      _drv="$(printf '%s' "$SELF_POSIX" | sed -E 's|^/([a-zA-Z])/.*$|\1|' | tr 'A-Z' 'a-z')"
      _rest="$(printf '%s' "$SELF_POSIX" | sed -E 's|^/[a-zA-Z]/||')"
      SELF_WSL="/mnt/$_drv/$_rest" ;;
    *) SELF_WSL="$SELF_POSIX" ;;
  esac
  echo ">>> [Windows] 转交 WSL 发行版 '${WSL_DISTRO}' 执行：$SELF_WSL"
  FWD=""
  for v in REGISTRY CI_TC_NODE GITLAB_PAT_FILE; do
    eval "val=\${$v-}"
    [ -n "$val" ] && FWD="$FWD $v='$val'"
  done
  exec wsl.exe -d "$WSL_DISTRO" -u root --exec /usr/bin/bash -lc "$FWD /usr/bin/bash '$SELF_WSL'${1:+ $*}"
fi

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

REGISTRY="${REGISTRY:-gitlab.local:5050/iyxsh/zm}"
CI_TC_NODE="${CI_TC_NODE:-gitlab.local:5050/iyxsh/ci-images/tc-node:latest}"

ALL_TARGETS=(linux android windows)
if [ "$#" -gt 0 ]; then TARGETS=("$@"); else TARGETS=("${ALL_TARGETS[@]}"); fi

log() { printf '\n\033[1;32m>>> [builder]\033[0m %s\n' "$*"; }

command -v docker >/dev/null 2>&1 || {
  echo "✗ 未找到 docker —— 本脚本需在有 Docker 守护进程的机器上执行。"
  echo "  当前 runner 侧策略（见 PACKAGING-PLAN §2）：P0 用基础镜像 + scripts/ci-setup.sh，"
  echo "  无需 builder 镜像；待 Docker 就绪后再执行本脚本即可切换到预构建镜像（提速）。"
  exit 0
}

# ---- 登录 registry ----
#   本 builder 的 Dockerfile 以 ARG CI_TC_NODE 引用**私有**共享工具链层
#   gitlab.local:5050/iyxsh/ci-images/tc-node（由 devops-infra/ci-images 维护，
#   链：base-ubuntu-22.04 → tc-rust → tc-node），故构建前须能拉取该私有仓；
#   推送本镜像同样需要登录。
REG_HOST="${REGISTRY%%/*}"
PAT_FILE="${GITLAB_PAT_FILE:-/mnt/e/data/gitCode/AIO/devops-infra/.secrets/gitlab_pat.txt}"
if [ -f "$PAT_FILE" ]; then
  if tr -d '\r\n' < "$PAT_FILE" | docker login "$REG_HOST" -u root --password-stdin >/dev/null 2>&1; then
    log "已登录 $REG_HOST"
  else
    log "⚠ $REG_HOST 登录失败（若相关镜像已在本地缓存，构建仍可继续）"
  fi
fi

# ---- 预检：共享工具链层 tc-node 必须到位（缺则 pull，失败即中止，不静默降级）----
if ! docker image inspect "$CI_TC_NODE" >/dev/null 2>&1; then
  log "本地缺 $CI_TC_NODE，尝试 pull…"
  if ! docker pull --platform linux/amd64 "$CI_TC_NODE"; then
    echo "✗ 拉取失败：$CI_TC_NODE" >&2
    echo "  请先在平台仓构建并推送共享工具链层（顺序不能反）：" >&2
    echo "      bash devops-infra/ci-images/build.sh tc-rust tc-node" >&2
    exit 1
  fi
fi
log "共享工具链层就位：$CI_TC_NODE"

# ---- 确保 Tauri AppImage 工具链就位（仅 linux 构建需要）----
#   这 5 个文件被固化进镜像、消除 CI 每轮从 github 重拉的 ~20min 耗时（流水线 #72 实证）。
#   默认从 github releases 下载到 docker/tauri-tools/（已 gitignore，不入库）；
#   若已存在则跳过，便于离线/复用。
ensure_tauri_tools() {
  local dir="docker/tauri-tools"
  mkdir -p "$dir"
  # 注意：左侧「落盘文件名」必须与 tauri-bundler 的缓存查找名完全一致，否则 exists() 不命中会重新下载。
  #   依据 tauri-bundler appimage/linuxdeploy.rs 的 prepare_tools()（tauri 2.11.5 实测）：
  #     AppRun-{arch} / linuxdeploy-{arch}.AppImage / linuxdeploy-plugin-gtk.sh /
  #     linuxdeploy-plugin-gstreamer.sh  → 与下方命名一致；
  #     appimage 插件特殊：下载 URL 含 -{arch}，但**保存名不含 arch** —— tools_path.join("linuxdeploy-plugin-appimage.AppImage")。
  #   第 6 个 runtime-x86_64 不进 /root/.cache/tauri/，而是装到 /opt/appimage/ 并由 ENV LDAI_RUNTIME_FILE 指向
  #   （见 docker/Dockerfile.builder-tauri-linux）：新版 appimagetool 不再内嵌 runtime，缺它仍会每次从 github 下载。
  local files=(
    "AppRun-x86_64|https://github.com/tauri-apps/binary-releases/releases/download/apprun-old/AppRun-x86_64"
    "linuxdeploy-x86_64.AppImage|https://github.com/tauri-apps/binary-releases/releases/download/linuxdeploy/linuxdeploy-x86_64.AppImage"
    "linuxdeploy-plugin-gtk.sh|https://raw.githubusercontent.com/tauri-apps/linuxdeploy-plugin-gtk/master/linuxdeploy-plugin-gtk.sh"
    "linuxdeploy-plugin-gstreamer.sh|https://raw.githubusercontent.com/tauri-apps/linuxdeploy-plugin-gstreamer/master/linuxdeploy-plugin-gstreamer.sh"
    "linuxdeploy-plugin-appimage.AppImage|https://github.com/linuxdeploy/linuxdeploy-plugin-appimage/releases/download/continuous/linuxdeploy-plugin-appimage-x86_64.AppImage"
    "runtime-x86_64|https://github.com/AppImage/type2-runtime/releases/download/continuous/runtime-x86_64"
  )
  # github 直连在本机网络下 DNS/吞吐不稳（WSL2 实测 github.com 解析失败、可达时也极慢），
  # 故每个 URL 依次尝试「直连 + 两个国内镜像前缀」，任一成功即用。
  local f url u
  for e in "${files[@]}"; do
    f="${e%%|*}"; url="${e##*|}"
    if [ -s "$dir/$f" ]; then
      log "tauri-tools 已存在，跳过：$f"
      continue
    fi
    log "下载 tauri-tools/$f"
    local ok=""
    for u in "$url" "https://ghfast.top/$url" "https://ghproxy.net/$url"; do
      if curl -fsSL --retry 2 --retry-delay 2 --connect-timeout 15 --max-time 180 -o "$dir/$f" "$u" && [ -s "$dir/$f" ]; then
        log "  ✓ $f  <- $u"; ok=1; break
      fi
    done
    [ -n "$ok" ] || { echo "✗ 下载失败：$url（请手动放置到 $dir/ 后重试）"; exit 1; }
  done
  log "tauri-tools 就位：$(ls -1 "$dir" | tr '\n' ' ')"
}

for t in "${TARGETS[@]}"; do
  DF="docker/Dockerfile.builder-tauri-${t}"
  [ -f "$DF" ] || { echo "✗ 缺少 $DF"; exit 1; }
  [ "$t" = "linux" ] && ensure_tauri_tools
  IMG="${REGISTRY}/builder-tauri-${t}:latest"
  log "构建 ${IMG}"
  # --platform linux/amd64：显式单平台。Docker 29 + containerd snapshotter 默认产物是
  #   OCI image index（含 provenance/attestation 子清单），GitLab Container Registry 会因
  #   「blob unknown to registry」拒绝整个 index 的推送（实测 sha256:049c22b4…）。锁定单平台
  #   清单即可绕开 attestation 子清单，push 一次成功。
  docker build \
    --platform linux/amd64 \
    --provenance=false --sbom=false \
    -f "$DF" \
    -t "$IMG" \
    docker/
  log "推送 ${IMG}"
  docker push --platform linux/amd64 "$IMG"
done

log "完成。CI 侧可用镜像："
for t in "${TARGETS[@]}"; do echo "   ${REGISTRY}/builder-tauri-${t}:latest"; done
echo
echo "提示：切换 CI 到预构建镜像，只需把 config/targets.yml 中对应 target 的 base 改为"
echo "      \${BUILDER_REGISTRY}/builder-tauri-<t>:latest 并重跑 scripts/gen-gitlab-ci.py。"
