#!/usr/bin/env bash
# ============================================================
# ZZM CI 准备脚本 —— 在 runner 容器内安装构建依赖
# ------------------------------------------------------------
# 由 .gitlab-ci.yml 的 build job before_script 调用：
#     - bash scripts/ci-setup.sh
#
# 读入环境变量（全部由 CI 的 job variables 注入，本地也可手动指定）：
#   PKG        apt | apk          —— 包管理器（默认 apt）
#   APT_PKGS   空格分隔的包名      —— 系统依赖
#   NEED_RUST  yes | no           —— 是否安装 Rust 工具链
#   NEED_NODE  yes | no           —— 是否安装 Node.js
#   NODE_VER   v22.14.0           —— Node 版本（npmmirror 二进制）
#
# 设计要点（对齐 AstrologAsStar builder 镜像内的安装方式，但下沉到脚本）：
#   1. 全部使用国内镜像（USTC / npmmirror），避免 runner 拉取超时。
#   2. Rust/Node 安装到 $CARGO_HOME / $RUSTUP_HOME（= $CI_PROJECT_DIR/.cache/*），
#      从而被 GitLab cache 跨 job、跨流水线复用（P0 无预构建 builder 镜像时的关键提速）。
#   3. 幂等：已安装则跳过，便于本地反复执行。
# ============================================================
set -euo pipefail

PKG="${PKG:-apt}"
APT_PKGS="${APT_PKGS:-}"
NEED_RUST="${NEED_RUST:-yes}"
NEED_NODE="${NEED_NODE:-yes}"
NODE_VER="${NODE_VER:-v22.14.0}"

log() { printf '\n\033[1;36m>>> [ci-setup]\033[0m %s\n' "$*"; }

# ---- 0) 基础工具：cache 目录 ----
mkdir -p "${CARGO_HOME:-$HOME/.cargo}" "${RUSTUP_HOME:-$HOME/.rustup}"

# ---- 1) 系统依赖（国内镜像）----
if [ -n "$APT_PKGS" ]; then
  log "安装系统依赖（$PKG）：$APT_PKGS"
  if [ "$PKG" = "apk" ]; then
    sed -i 's#dl-cdn.alpinelinux.org#mirrors.ustc.edu.cn#g' /etc/apk/repositories 2>/dev/null || true
    apk add --no-cache $APT_PKGS
  else
    # Ubuntu/Debian 传统 sources.list
    if [ -f /etc/apt/sources.list ]; then
      sed -i 's|archive.ubuntu.com|mirrors.ustc.edu.cn|g;
              s|security.ubuntu.com|mirrors.ustc.edu.cn|g;
              s|deb.debian.org|mirrors.ustc.edu.cn|g' /etc/apt/sources.list
    fi
    # Ubuntu 24.04+ 的 deb822 格式
    for f in /etc/apt/sources.list.d/*.sources; do
      [ -f "$f" ] || continue
      sed -i 's|archive.ubuntu.com|mirrors.ustc.edu.cn|g; s|security.ubuntu.com|mirrors.ustc.edu.cn|g' "$f"
    done
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    # ca-certificates/xz-utils 是后续 curl 与 node tar 解包的前置，始终装上
    apt-get install -y -qq --no-install-recommends ca-certificates xz-utils $APT_PKGS
    rm -rf /var/lib/apt/lists/*
  fi
else
  log "未指定系统依赖（APT_PKGS 为空），跳过"
fi

# ---- 2) Rust 工具链（USTC 镜像，最小 profile）----
export CARGO_HOME="${CARGO_HOME:-$HOME/.cargo}"
export RUSTUP_HOME="${RUSTUP_HOME:-$HOME/.rustup}"
export PATH="$CARGO_HOME/bin:$PATH"

if [ "$NEED_RUST" = "yes" ]; then
  if command -v cargo >/dev/null 2>&1; then
    log "Rust 已就绪：$(cargo --version)"
  else
    log "安装 Rust 工具链（USTC 镜像，minimal profile）"
    export RUSTUP_DIST_SERVER="${RUSTUP_DIST_SERVER:-https://mirrors.ustc.edu.cn/rust-static}"
    export RUSTUP_UPDATE_ROOT="${RUSTUP_UPDATE_ROOT:-https://mirrors.ustc.edu.cn/rust-static/rustup}"
    curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs \
      | sh -s -- -y --profile minimal --default-toolchain stable --no-modify-path
  fi
  # crates.io 走 USTC 镜像加速（写进项目内 cargo 配置，随 cache 复用）
  if [ ! -f "$CARGO_HOME/config.toml" ]; then
    log "写入 cargo 镜像配置（USTC + sparse 协议）"
    mkdir -p "$CARGO_HOME"
    cat >"$CARGO_HOME/config.toml" <<'EOF'
[source.crates-io]
replace-with = "ustc"

[source.ustc]
registry = "sparse+https://mirrors.ustc.edu.cn/crates.io-index/"

[net]
git-fetch-with-cli = true
EOF
  fi
  log "rustc=$(rustc --version 2>/dev/null || echo '?') cargo=$(cargo --version 2>/dev/null || echo '?')"
fi

# ---- 3) Node.js（npmmirror 二进制，供 tauri CLI / 前端测试）----
if [ "$NEED_NODE" = "yes" ]; then
  if command -v node >/dev/null 2>&1; then
    log "Node 已就绪：$(node --version)"
  else
    log "安装 Node.js $NODE_VER（npmmirror 二进制）"
    case "$(uname -m)" in
      x86_64|amd64) NARCH=x64 ;;
      aarch64|arm64) NARCH=arm64 ;;
      *) NARCH=x64 ;;
    esac
    TARBALL="node-${NODE_VER}-linux-${NARCH}.tar.xz"
    curl -fsSL -o "/tmp/${TARBALL}" \
      "https://npmmirror.com/mirrors/node/${NODE_VER}/${TARBALL}"
    mkdir -p /opt/node
    tar -xJf "/tmp/${TARBALL}" -C /opt/node --strip-components=1
    ln -sf /opt/node/bin/node /usr/local/bin/node
    ln -sf /opt/node/bin/npm  /usr/local/bin/npm
    ln -sf /opt/node/bin/npx  /usr/local/bin/npx
    rm -f "/tmp/${TARBALL}"
  fi
  export NPM_CONFIG_REGISTRY="${NPM_REGISTRY:-https://registry.npmmirror.com}"
  export NPM_CONFIG_CACHE="${NPM_CONFIG_CACHE:-$PWD/.cache/npm}"
  log "node=$(node --version 2>/dev/null || echo '?') npm=$(npm --version 2>/dev/null || echo '?')"
fi

log "准备完成"
