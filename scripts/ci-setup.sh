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

# ---- 0.5) 宿主 /cache 直挂（替代 GitLab cache 的 tar/gzip 往返，选项1）----
# 触发：CI 注入 USE_HOST_CACHE=1（gen-gitlab-ci.py 对 host_cache:true 的 target 生成）。
# 原理：runner 已把宿主 /cache 绑定挂载进每个 job 容器（config.toml volumes 含 /cache），
#   且 /cache 在 runner 宿主持久化（跨 job/跨流水线）。把重目录直接重定位到 /cache 下
#   的命名空间目录，即可跳过 GitLab 的 cache 归档/解档（android job 实测占 75% 时长）。
# 隔离：命名空间含 $TARGET + $CI_COMMIT_REF_SLUG，与原 cache:key 等价，避免跨 target/分支互踩。
# 安全：仅 ZM 使用 /cache/zzm-* 前缀，不触碰其它项目缓存，故无需改 runner config.toml。
relocate_to_host_cache() {
  # ZM_CACHE_ROOT lets non-GitLab CI (e.g. GitHub Actions) point the persistent
  # cache at a workspace-backed directory that actions/cache can save/restore.
  # Default stays /cache, so the GitLab host-cache behavior is unchanged.
  local cache_root="${ZM_CACHE_ROOT:-/cache}"
  if [ ! -d "$cache_root" ] || [ ! -w "$cache_root" ]; then
    log "持久缓存目录 $cache_root 不可用，退回默认（GitLab cache）行为"
    return 0
  fi
  local ns="${cache_root}/zzm-${TARGET:-unknown}-${CI_COMMIT_REF_SLUG:-na}"
  log "/cache 持久卷直用模式：命名空间 $ns"
  mkdir -p "$ns"

  # cargo 注册表/构建缓存（CARGO_HOME 重定位；工具链仍在镜像 /usr/local/rustup，不受影响）
  export CARGO_HOME="$ns/cargo"
  mkdir -p "$CARGO_HOME"
  # 镜像内已烘 USTC 镜像配置，复制到新 CARGO_HOME（否则走 crates.io 直连，慢/被墙）
  if [ -f /usr/local/cargo/config.toml ]; then
    cp -f /usr/local/cargo/config.toml "$CARGO_HOME/config.toml"
  fi

  # 已编译产物：CARGO_TARGET_DIR + 符号链接双保险
  # （linux 直接走 CARGO_TARGET_DIR；android 的 rust-android-gradle 插件也经 cargo 继承此变量；
  #   符号链接保证 src-tauri/target 落盘一致，且跨 job 持久化）
  export CARGO_TARGET_DIR="$ns/target"
  if [ -d "$CI_PROJECT_DIR/src-tauri" ]; then
    rm -rf "$CI_PROJECT_DIR/src-tauri/target" 2>/dev/null || true
    ln -sfn "$ns/target" "$CI_PROJECT_DIR/src-tauri/target"
  fi

  # Android SDK/NDK（>6GB）：重定位到 /cache，首跑下载后持久
  export ANDROID_HOME="$ns/android-sdk"
  export ANDROID_SDK_ROOT="$ANDROID_HOME"

  # Gradle 分发与依赖
  export GRADLE_USER_HOME="$ns/gradle"

  # npm 缓存
  export NPM_CONFIG_CACHE="$ns/npm"

  # gradle-dist zip 也重定位（ci-setup 用 $CI_PROJECT_DIR/.cache/gradle-dist）
  # ★ 必须先 mkdir -p "$CI_PROJECT_DIR/.cache"：relocate 在 ci-setup 开头跑，此刻该目录还不存在，
  #   若用 `if [ -d ... ]` 守卫则 symlink 被跳过，gradle zip 会落到容器临时 checkout 目录
  #   （不持久）⇒ 每轮重下（pipeline #17 job190 实测 301s 全耗在 gradle zip 下载）。
  #   先建好该目录再软链，gradle zip 才真正落进 /cache 卷并跨 job 复用。
  mkdir -p "$ns/gradle-dist" "$CI_PROJECT_DIR/.cache"
  rm -rf "$CI_PROJECT_DIR/.cache/gradle-dist" 2>/dev/null || true
  ln -sfn "$ns/gradle-dist" "$CI_PROJECT_DIR/.cache/gradle-dist"

  # ★ 把重定位结果落盘到 /cache 命名空间下的 dotenv，供 build-target.sh（独立子进程）source 继承。
  # 背景：before_script 的 ci-setup.sh 以「子进程」运行，其 export 不会向 script 步传播
  #   （build-target.sh 头注释已记录此限制；旧 GitLab-cache 路径靠「默认 .cache/android-sdk 恰好相等」蒙混过关）。
  #   用文件桥接，不依赖 before_script/script 同 shell 的假设，也不污染 $CI_PROJECT_DIR。
  cat > "$ns/.host_cache.env" <<EOF
# 由 ci-setup.sh relocate_to_host_cache() 生成；build-target.sh 会 source 本文件继承重定位后的环境
export CARGO_HOME="$CARGO_HOME"
export CARGO_TARGET_DIR="$CARGO_TARGET_DIR"
export ANDROID_HOME="$ANDROID_HOME"
export ANDROID_SDK_ROOT="$ANDROID_SDK_ROOT"
export GRADLE_USER_HOME="$GRADLE_USER_HOME"
export NPM_CONFIG_CACHE="$NPM_CONFIG_CACHE"
EOF
  log "已写出 host_cache env：$ns/.host_cache.env"

  log "已重定位：CARGO_HOME=$CARGO_HOME CARGO_TARGET_DIR=$CARGO_TARGET_DIR ANDROID_HOME=$ANDROID_HOME GRADLE_USER_HOME=$GRADLE_USER_HOME"
}

if [ "${USE_HOST_CACHE:-}" = "1" ]; then
  relocate_to_host_cache
fi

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
    # ca-certificates/xz-utils/curl/wget/unzip 是后续 rustup(curl)、node tar(xz-utils)、
    # Android SDK(cmdline-tools 用 wget 下载、unzip 解包) 的前置，始终装上（镜像无关，避免缺工具 exit 127）
    apt-get install -y -qq --no-install-recommends ca-certificates xz-utils curl wget unzip $APT_PKGS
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
  # ★ 判据必须是「cargo 真能跑」，而非仅 `command -v cargo`：
  #   镜像可能提供 rustup **shim**（/usr/local/cargo/bin/cargo），若 RUSTUP_HOME 被指向空目录，
  #   shim 会打印 "error: rustup could not choose a version of cargo to run ... no default is configured"
  #   却仍被 PATH 命中 ⇒ 被误判「Rust 已就绪」，构建阶段才炸（流水线 #10 job 104 实证）。
  #   加上 --version 校验后，坏 shim 会落到安装分支自愈。
  if command -v cargo >/dev/null 2>&1 && cargo --version >/dev/null 2>&1; then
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
    # ★ 健壮性（2026-09-19 事故）：npmmirror 会 302 到 cdn.npmmirror.com，该 CDN 偶发
    #   把连接吊死 —— job 134 实测这条 curl 在 0% CPU 下挂 **298s**（同版本 job 116 只 7.3s）。
    #   原先无重试、无超时，单点抖动即拖死整条流水线（concurrent=1 串行）。
    #   加：连接超时 + 慢速中断（<10KB/s 持续 45s 即判定吊死并重试）+ 3 次重试。
    #   注意 `--speed-limit/--speed-time` 才是「吊死」的解药（`--max-time` 只能整段限时）。
    curl -fsSL --retry 3 --retry-delay 2 --connect-timeout 15 \
         --speed-limit 10240 --speed-time 45 \
         -o "/tmp/${TARBALL}" \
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

# ---- 4) Android 工具链（仅 CROSS=android / TARGET=android）----
# 设计：SDK/NDK 体积巨大（>6GB），不预烘焙进镜像，而是在 runner 本地缓存卷
#   ($CI_PROJECT_DIR/.cache/android-sdk，纳入 GitLab cache) 首次下载、后续复用。
#   与 PACKAGING-PLAN §9.2 Dockerfile 注释块一致。
if [ "${CROSS:-}" = "android" ] || [ "${TARGET:-}" = "android" ]; then
  export ANDROID_HOME="${ANDROID_HOME:-$CI_PROJECT_DIR/.cache/android-sdk}"
  export ANDROID_SDK_ROOT="$ANDROID_HOME"
  export NDK_HOME="$ANDROID_HOME/ndk/26.1.10909125"
  export JAVA_HOME="${JAVA_HOME:-/usr/lib/jvm/java-17-openjdk-amd64}"
  export PATH="$ANDROID_HOME/cmdline-tools/latest/bin:$ANDROID_HOME/platform-tools:$JAVA_HOME/bin:$PATH"
  # 2GB runner：gradle 限内存 + 关 daemon；Rust 单并发
  export GRADLE_OPTS="${GRADLE_OPTS:--Xmx1024m -XX:MaxMetaspaceSize=256m -Dorg.gradle.daemon=false}"
  export CARGO_BUILD_JOBS=1

  if [ -d "$ANDROID_HOME/platforms/android-34" ] && [ -d "$NDK_HOME" ]; then
    log "Android SDK/NDK 已就绪（缓存命中，跳过下载）"
  else
    log "安装 Android 工具链（cmdline-tools + platform-34 + build-tools-34 + NDK r26d）"
    mkdir -p "$ANDROID_HOME/cmdline-tools"
    wget -q -O /tmp/cmdline.zip \
      "https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip"
    unzip -q /tmp/cmdline.zip -d "$ANDROID_HOME/cmdline-tools"
    mv "$ANDROID_HOME/cmdline-tools/cmdline-tools" "$ANDROID_HOME/cmdline-tools/latest"
    rm -f /tmp/cmdline.zip
    yes | sdkmanager --licenses >/dev/null 2>&1 || true
    sdkmanager --install "platform-tools" "platforms;android-34" \
      "build-tools;34.0.0" "ndk;26.1.10909125"
  fi
  # Rust android 目标：仅 aarch64（与 builder 镜像预装**一致**）。镜像已含 ⇒ 本行是 no-op，
  #   保留仅为兜底（镜像被换成不含 aarch64 的也能跑）。
  #   ★ 真正会触发"其余 3 个 std target 每次现下"的是 `tauri android init`，
  #     已由 build-target.sh 的 `--skip-targets-install` 关掉（那 3 个是死重：CI 只 --target aarch64）。
  #     实证（pipeline #19 vs #20）：armv7 rust-std 下载 7s → 411s，android job 163.4s → 1015s。
  #   若以后要支持 armv7/i686/x86_64，须**三处同步**：镜像 Dockerfile + 本行 + 去掉 skip 开关。
  command -v cargo >/dev/null 2>&1 && \
    rustup target add aarch64-linux-android >/dev/null 2>&1 || true
  log "ANDROID_HOME=$ANDROID_HOME NDK_HOME=$NDK_HOME"

  # ---- 4.1) Gradle 分发 + 依赖仓库 国内镜像（P1 #77 根因修复）----
  # 现象：tauri 生成的 gradle wrapper 从 services.gradle.org 下载 gradle 分发，
  #   其 CDN(downloads.gradle.org / fastly) 在 runner 出网被 RST(Connection refused)，
  #   而 dl.google.com / USTC 可达 —— 典型国内 CI 网络问题（流水线 #77 android 1811 实证）。
  # 修复：① 预置 gradle-8.14.3-bin.zip 到 cache（file:// 零出网）；
  #       ② 写 init.gradle 把 plugin/repository 解析指向 aliyun 镜像（官方源兜底）。
  export GRADLE_USER_HOME="${GRADLE_USER_HOME:-$CI_PROJECT_DIR/.cache/gradle}"
  mkdir -p "$GRADLE_USER_HOME" "$CI_PROJECT_DIR/.cache/gradle-dist"
  GRADLE_VER="8.14.3"
  GRADLE_ZIP="$CI_PROJECT_DIR/.cache/gradle-dist/gradle-${GRADLE_VER}-bin.zip"
  if [ -f "$GRADLE_ZIP" ]; then
    log "gradle 分发 zip 已缓存，跳过下载"
  else
    log "下载 gradle ${GRADLE_VER} 分发（国内镜像，按序回退）"
    for M in \
      "https://mirrors.cloud.tencent.com/gradle/gradle-${GRADLE_VER}-bin.zip" \
      "https://repo.huaweicloud.com/gradle/gradle-${GRADLE_VER}-bin.zip" \
      "https://mirrors.tuna.tsinghua.edu.cn/gradle/gradle-${GRADLE_VER}-bin.zip" ; do
      if curl -fsSL -o "$GRADLE_ZIP" "$M"; then
        log "gradle zip 下载成功：$M"
        break
      else
        log "镜像失败，尝试下一个：$M"
      fi
    done
    [ -f "$GRADLE_ZIP" ] || log "警告：gradle zip 下载失败，构建时回退到 wrapper 镜像 URL"
  fi
  # init.gradle：用 settingsEvaluated 把解析仓库整体切到国内镜像（PREFER_SETTINGS 覆盖项目内仓库，
  # 同时保留 google()/mavenCentral()/gradlePluginPortal() 作兜底，避免镜像缺件时整体失败）。
  cat >"$GRADLE_USER_HOME/init.gradle" <<'EOF'
settingsEvaluated { settings ->
    settings.pluginManagement {
        repositories {
            maven { url 'https://maven.aliyun.com/repository/gradle-plugin' }
            maven { url 'https://maven.aliyun.com/repository/public' }
            gradlePluginPortal()
        }
    }
    settings.dependencyResolutionManagement {
        repositoriesMode.set(RepositoriesMode.PREFER_SETTINGS)
        repositories {
            maven { url 'https://maven.aliyun.com/repository/google' }
            maven { url 'https://maven.aliyun.com/repository/public' }
            google()
            mavenCentral()
        }
    }
}
EOF
  log "gradle init.gradle（国内镜像）已写入 $GRADLE_USER_HOME/init.gradle"

  # ---- 4.2) src-tauri npm 依赖（P1 #78 新 blocker 修复）----
  # 现象：tauri android build 的 gradle `rustBuild*Release` 任务需在 src-tauri 下经 npm 安装
  #   @tauri-apps/cli（本地 node_modules/.bin/tauri）供 android gradle 插件调用；
  #   仓库原缺 src-tauri/package.json → `npm error Could not read package.json: ENOENT
  #   src-tauri/package.json`（#78 job 1821 实证）。桌面 linux/web 走 npx 故不受影响。
  #   修复：确保 package.json 存在并 npm install（npmmirror，落 NPM_CONFIG_CACHE）。
  if [ -f src-tauri/package.json ]; then
    log "安装 src-tauri npm 依赖（@tauri-apps/cli + api，npmmirror）"
    ( cd src-tauri && npm install --no-audit --no-fund ) \
      || log "警告：src-tauri npm install 失败，android gradle 构建可能仍报错"
  else
    log "警告：src-tauri/package.json 缺失（应已提交），android gradle 构建将失败"
  fi
fi

log "准备完成"
