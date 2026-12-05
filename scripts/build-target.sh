#!/usr/bin/env bash
# ============================================================
# ZZM 构建脚本 —— 按 $TARGET 分派，产出标准化命名的安装包
# ------------------------------------------------------------
# 由 .gitlab-ci.yml 的 build job script 调用：
#     - bash scripts/build-target.sh
#
# 读入环境变量（job variables 注入）：
#   TARGET       linux | web | android | windows | macos | ios
#   ARCH         目标架构（进产物名）
#   FORMATS      逗号分隔的目标格式（appimage,deb / zip / apk,aab / nsis）
#   CROSS        "" | android | xwin
#   TAURI_ARGS   追加给 tauri build 的参数（如 "--target aarch64"）
#   TIER         dev | test | prod
#   PRODUCT      zmseal
#   TAURI_CLI_VER  @tauri-apps/cli 版本（钉版）
#
# 产物：dist/${PRODUCT}-${TARGET}-${ARCH}-${TIER}.${ext}
#      + dist/build.env（dotenv，供后续 stage 引用）
#      + dist/MANIFEST.json
# ============================================================
set -euo pipefail

# ---- host_cache 直挂模式的环境继承（选项1）----
# ci-setup.sh 在 before_script 以子进程运行，其 export 不向本 script 步传播；
# 它把重定位后的 CARGO_HOME/ANDROID_HOME/GRADLE_USER_HOME 等写进 /cache 命名空间下的 dotenv，
# 本步 source 继承（命名空间 = /cache/zzm-${TARGET}-${CI_COMMIT_REF_SLUG}，与 ci-setup 一致）。
HC_NS="${ZM_CACHE_ROOT:-/cache}/zzm-${TARGET:-unknown}-${CI_COMMIT_REF_SLUG:-na}"
if [ -f "$HC_NS/.host_cache.env" ]; then
  . "$HC_NS/.host_cache.env"
  echo ">>> [build-target] 已继承 host_cache 环境：ANDROID_HOME=$ANDROID_HOME CARGO_HOME=$CARGO_HOME GRADLE_USER_HOME=$GRADLE_USER_HOME"
fi

# ---- 工具链 PATH ----
# ci-setup.sh 在独立子进程内 export PATH=$CARGO_HOME/bin:$PATH，该变更不会向本进程传播；
# 故此处重新挂上 Rust/Node 工具链，否则 `tauri build` 调用 cargo 时找不到命令（流水线 #68 实证）。
export CARGO_HOME="${CARGO_HOME:-$HOME/.cargo}"
export RUSTUP_HOME="${RUSTUP_HOME:-$HOME/.rustup}"
export PATH="$CARGO_HOME/bin:$RUSTUP_HOME/bin:$PATH"
[ -x /opt/node/bin/node ] && export PATH="/opt/node/bin:$PATH"

# ---- Android 工具链 PATH（#68 教训：before_script 的 env 不向本 script 步传播）----
# ci-setup.sh 已把 SDK 装到 $CI_PROJECT_DIR/.cache/android-sdk（GitLab cache 复用）。
export ANDROID_HOME="${ANDROID_HOME:-$CI_PROJECT_DIR/.cache/android-sdk}"
export ANDROID_SDK_ROOT="$ANDROID_HOME"
export NDK_HOME="$ANDROID_HOME/ndk/26.1.10909125"
export JAVA_HOME="${JAVA_HOME:-/usr/lib/jvm/java-17-openjdk-amd64}"
export PATH="$ANDROID_HOME/cmdline-tools/latest/bin:$ANDROID_HOME/platform-tools:$JAVA_HOME/bin:$PATH"
# P1 #80/#81 修复：2GB runner 内存墙。
# 关键：org.gradle.daemon=false 时 gradle 在「客户端 JVM」（即本 GRADLE_OPTS 控制的进程）内构建，
#   故构建堆 = GRADLE_OPTS -Xmx（gradle.properties 里的 org.gradle.jvmargs 此时被忽略）。
# #80 用 1024m → OOM 被杀；#81 用 768m → GC 抖动卡死超时。故取 1280m 折中（峰值 < RAM+swap 4GB，不 OOM 且不抖死）。
# （Kotlin 编译守护进程封顶在 patch_android_gradle_memory 里落到 gradle.properties）
export GRADLE_OPTS="${GRADLE_OPTS:--Xmx1280m -XX:MaxMetaspaceSize=256m -Dorg.gradle.daemon=false}"
# gradle 国内镜像修复（P1 #77）：dist 与 maven 缓存落 cache，随 zzm-gradle 缓存复用
export GRADLE_USER_HOME="${GRADLE_USER_HOME:-$CI_PROJECT_DIR/.cache/gradle}"
GRADLE_DIST_LOCAL="${GRADLE_DIST_LOCAL:-$CI_PROJECT_DIR/.cache/gradle-dist/gradle-8.14.3-bin.zip}"

TARGET="${TARGET:?必须指定 TARGET}"
TIER="${TIER:-prod}"
PRODUCT="${PRODUCT:-zmseal}"
ARCH="${ARCH:-x86_64}"
FORMATS="${FORMATS:-}"
CROSS="${CROSS:-}"
TAURI_ARGS="${TAURI_ARGS:-}"
TAURI_CLI_VER="${TAURI_CLI_VER:-2.11.4}"

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
DIST="$ROOT/dist"
rm -rf "$DIST"
mkdir -p "$DIST"

NAME="${PRODUCT}-${TARGET}-${ARCH}-${TIER}"
log() { printf '\n\033[1;35m>>> [build:%s]\033[0m %s\n' "$TARGET" "$*"; }

# ---- tauri build 网络抖动重试 ----
# 现象：tauri bundling 阶段需从 github.com 下载辅助二进制（AppRun / gradle 包装 / NDK 工具等），
#   本地 runner 出网 github.com 偶发 `Connection reset by peer (os error 104)`
#   （流水线 #68/#71/#73/#74 多次实证，linux 与 android 均可能触发）。
# 由于 target/ 已缓存，重跑编译极快，重试整体 build 即可让下载重试成功，无需人工干预。
retry_build() {
  local n=1 max=3 rc
  while [ $n -le $max ]; do
    log "tauri build 尝试 $n/$max"
    if ( cd src-tauri && "$@" ); then
      log "tauri build 成功（第 $n 次尝试）"
      return 0
    fi
    rc=$?
    log "tauri build 失败(exit=$rc)；30s 后重试（$n/$max）"
    n=$((n+1))
    [ $n -le $max ] && sleep 30
  done
  return "${rc:-1}"
}

# ---- Gradle 分发国内镜像修复（P1 #77）----
# 现象：tauri 生成的 gradle wrapper 从 services.gradle.org 下载 gradle 分发，
#   其 CDN(downloads.gradle.org / fastly) 在 runner 出网被 RST(Connection refused)，
#   而 dl.google.com / USTC 可达 —— 典型国内 CI 网络问题。
# 修复：ci-setup 已从国内镜像把 gradle-8.14.3-bin.zip 预置到 $GRADLE_DIST_LOCAL（纳入 zzm-gradle cache）；
#   此处把 wrapper 的 distributionUrl 改指向本地 file://，彻底零出网依赖。
#   若本地 zip 意外缺失，回退到 tencent 镜像 URL（兜底）。
# 时机：必须在 `tauri android init`（生成 wrapper）之后、`tauri android build`（调用 gradlew）之前执行。
patch_gradle_distribution() {
  local wp="src-tauri/gen/android/gradle/wrapper/gradle-wrapper.properties"
  [ -f "$wp" ] || { log "gradle-wrapper.properties 未找到，跳过分发修复"; return 0; }
  if [ -f "$GRADLE_DIST_LOCAL" ]; then
    local url="file://$GRADLE_DIST_LOCAL"
    log "gradle distributionUrl -> 本地预置 zip ($url)"
    sed -i -E "s#^distributionUrl=.*#distributionUrl=${url}#" "$wp"
    sed -i -E "/^distributionSha256Sum=/d" "$wp"   # 本地 zip 校验和必然不符，删除该行避免 wrapper 拒绝
  else
    log "警告：本地 gradle zip 缺失($GRADLE_DIST_LOCAL)，回退 tencent 镜像"
    sed -i -E "s#^distributionUrl=.*#distributionUrl=https://mirrors.cloud.tencent.com/gradle/gradle-8.14.3-bin.zip#" "$wp"
  fi
  grep -n '^distributionUrl=' "$wp" || true
}

# ---- Android Gradle/Kotlin 内存封顶（P1 #80 根因修复）----
# 现象：android 构建 gradle 组装 APK 阶段报
#   "Gradle build daemon disappeared unexpectedly (it may have been killed or may have crashed)"
#   实为 2GB runner 内存墙：gradle JVM + Kotlin 编译守护进程 + aapt2/dex worker 并发挤爆物理内存，
#   被 OOM killer 干掉（Rust 交叉编译本身成功，libzmseal_lib.so 已产出并符号链接）。
# 修复：在 tauri 生成的 android 工程 gradle.properties 追加内存封顶，压低峰值避免 OOM kill。
#   —— gradle JVM 1280m、Kotlin 守护进程 768m、禁用并行/单 worker（并行会抬内存峰值致 OOM），整体峰值压到 ~1.3GB 以内。
#   构建缓存 org.gradle.caching=true（P1 #85 优化）：#83 时间线剖析显示 Kotlin 重编译+dex 占 android 构建 ~30min（占比 50%），是最大可优化点。
#     启用本地 build cache（落 GRADLE_USER_HOME=$CI_PROJECT_DIR/.cache/gradle，已纳入 zzm-gradle 缓存）跨流水线复用编译产物；
#     个人印章应用 Kotlin 源码稳定→近乎全命中。纯磁盘 I/O 不增 RAM，2GB 安全。
# 时机：必须在 `tauri android init`（生成 gradle.properties）之后、`tauri android build` 之前执行。
patch_android_gradle_memory() {
  local gp="src-tauri/gen/android/gradle.properties"
  [ -f "$gp" ] || { log "gradle.properties 未找到，跳过内存封顶"; return 0; }
  log "为 gradle.properties 追加内存封顶（2GB runner 友好）"
  {
    echo ""
    echo "# ZZM P1 #80 修复：2GB runner 内存墙，压低 gradle/Kotlin 守护进程峰值，避免 OOM kill"
    echo "org.gradle.daemon=false"
    echo "org.gradle.parallel=false"
    echo "org.gradle.caching=true"   # P1 #85 优化：落 GRADLE_USER_HOME(.cache/gradle, 已缓存) 跨流水线复用 Kotlin/dex 编译产物，削 #83 实测 ~30min 重编译
    echo "org.gradle.workers.max=1"
    echo "org.gradle.jvmargs=-Xmx1280m -XX:MaxMetaspaceSize=384m -XX:+UseG1GC"
    echo "kotlin.daemon.jvmargs=-Xmx768m -XX:MaxMetaspaceSize=256m"
  } >>"$gp"
  # P1 #81/#82 修复：禁用 R8/shrink —— Android 构建里 R8 是最大内存尖刺（#82 实测 R8 在 2GB runner 上
  #   `OutOfMemoryError: Metaspace` 卡死）。关掉 minify/shrink 仅产出未混淆 APK（个人印章应用无所谓体积），内存与耗时双降。
  #   ⚠️ 生成工程写法有二：Kotlin DSL `isMinifyEnabled = true`、Groovy `minifyEnabled true`；
  #      早期 sed 只匹配无 `=` 的 `true` 形式，漏掉 `= true` → R8 没关掉。两种都要覆盖，且兼容 .kts。
  local bg
  for bg in src-tauri/gen/android/app/build.gradle src-tauri/gen/android/app/build.gradle.kts; do
    [ -f "$bg" ] || continue
    sed -i -E 's/\b(minifyEnabled|isMinifyEnabled)\s*[=:]\s*true/\1 = false/' "$bg"
    sed -i -E 's/\b(minifyEnabled|isMinifyEnabled)\s+true\b/\1 = false/' "$bg"
    sed -i -E 's/\b(shrinkResources)\s*[=:]\s*true/\1 = false/' "$bg"
    sed -i -E 's/\b(shrinkResources)\s+true\b/\1 = false/' "$bg"
    log "已禁用 android minify/shrink（$bg）"
  done
  grep -nE 'org.gradle.jvmargs|kotlin.daemon.jvmargs|org.gradle.workers|org.gradle.parallel' "$gp" 2>/dev/null || true
}

# ---- 预置 dotenv ----
# CI 的 artifacts.reports.dotenv 指向 dist/build.env；若构建中途失败（set -e 退出），
# 该文件不存在会导致 GitLab 在收集制品时报错。故先落一个占位版本，结尾再覆盖为真实值。
{
  echo "BUILD_NAME=${NAME}"
  echo "BUILD_ARTIFACT_COUNT=0"
  echo "BUILD_FILES="
  echo "BUILD_TIER=${TIER}"
  echo "BUILD_TARGET=${TARGET}"
} >"$DIST/build.env"

# ---- 0) 同步静态资源：manage_console.html 是唯一 UI 真源 ----
log "同步 manage_console.html -> src-tauri/static/index.html"
mkdir -p src-tauri/static
cp -f manage_console.html src-tauri/static/index.html

# ---- 1) tauri CLI（钉版，npx 使用 npmmirror 缓存）----
TAURI_CLI="npx -y @tauri-apps/cli@${TAURI_CLI_VER}"
export APPIMAGE_EXTRACT_AND_RUN=1   # 规避容器内 FUSE 不可用
export CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-1}"  # 2GB runner：强制单并发

# tier -> 构建档
case "$TIER" in
  dev)  PROFILE_ARGS="--debug"; PROFILE_DIR="debug" ;;
  *)    PROFILE_ARGS="";        PROFILE_DIR="release" ;;
esac

gen_icons() {
  log "从 app-icon.png 生成全平台图标集"
  ( cd src-tauri && $TAURI_CLI icon app-icon.png ) \
    || log "图标生成跳过（沿用仓库内已提交图标）"
}

collect() { # $1=查找根 $2=文件名通配 $3=目标文件名
  local hit
  hit="$(find "$1" -type f -name "$2" -print 2>/dev/null | head -n1 || true)"
  if [ -n "$hit" ]; then
    cp -f "$hit" "$DIST/$3"
    log "收集产物 $3  <=  ${hit#$ROOT/}"
  else
    log "未找到匹配 $2 的产物（根：${1#$ROOT/}）"
  fi
}

log "目标=$TARGET 架构=$ARCH 档位=$TIER 格式=$FORMATS 交叉=$CROSS"

case "$TARGET" in
  # ----------------------------------------------------------
  linux)
    gen_icons
    LB="src-tauri/target/${PROFILE_DIR}/bundle"
    retry_build $TAURI_CLI build $PROFILE_ARGS --bundles appimage,deb $TAURI_ARGS
    collect "$LB/appimage" "*.AppImage"        "${NAME}.AppImage"
    collect "$LB/appimage" "*.AppImage.tar.gz" "${NAME}.AppImage.tar.gz"
    collect "$LB/deb"      "*.deb"             "${NAME}.deb"
    # Depending on the host umask the bundled AppImage may land without the
    # executable bit; normalize it so the artifact is directly runnable and
    # passes the verify stage on every runner.
    if [ -f "$DIST/${NAME}.AppImage" ]; then
      chmod +x "$DIST/${NAME}.AppImage"
      log "已置 AppImage 可执行位"
    fi
    ;;

  # ----------------------------------------------------------
  # web：PWA 兜底包 —— 纯静态，零构建，任何浏览器可用
  web)
    log "打包 Web 版（单文件 HTML + 启动说明）"
    STAGE="$ROOT/.web-stage"
    rm -rf "$STAGE"; mkdir -p "$STAGE"
    cp -f manage_console.html "$STAGE/index.html"
    cat >"$STAGE/README.txt" <<EOF
ZM 印章生成器 —— Web 版（免安装）
=================================
双击 index.html 即可在浏览器中使用（完全离线，无外部依赖）。
手机：把 index.html 传到手机，用浏览器打开即可。
版本：${PRODUCT} ${TIER}
EOF
    if command -v zip >/dev/null 2>&1; then
      ( cd "$STAGE" && zip -q -r "$DIST/${NAME}.zip" . )
    elif command -v python3 >/dev/null 2>&1; then
      # 无 zip 时的等价回退（便于本地/精简镜像内验证）。
      # 要点：① 全程用相对路径，避免把 Git-Bash 风格 /e/... 交给 Windows 原生 python；
      #      ② 归档输出写到 $STAGE 之外（../payload.zip），否则会被遍历进自身造成嵌套。
      ( cd "$STAGE" && python3 -c "import shutil; shutil.make_archive('../payload','zip','.')" ) \
        && mv -f "$ROOT/payload.zip" "$DIST/${NAME}.zip"
    else
      log "错误：既无 zip 也无 python3，无法打包 web"
      exit 1
    fi
    rm -rf "$STAGE"
    ;;

  # ----------------------------------------------------------
  android)
    if [ ! -d src-tauri/gen/android ]; then
      log "初始化 Android 工程（tauri android init --skip-targets-install）"
      # --skip-targets-install（tauri-cli 2.x 提供）：init 默认会 `rustup target add` 全部 4 个
      #   android std target（aarch64/armv7/i686/x86_64）。但本仓库只 `--target aarch64`
      #   （见 CI 的 TAURI_ARGS），其余 3 个纯死重；它们又不在 builder 镜像里 ⇒ 每次 job 现下。
      #   实证（pipeline #19 vs #20 同配置对照）：armv7 rust-std 下载 7s → 411s，
      #   android build job 163.4s → 1015s（6.2×），纯粹是镜像站抖动 + 无谓依赖。
      #   aarch64 由 builder 镜像预装 + ci-setup 兜底，故跳过安装是安全且零成本的。
      ( cd src-tauri && $TAURI_CLI android init --ci --skip-targets-install )
    fi
    patch_gradle_distribution
    patch_android_gradle_memory
    gen_icons
    retry_build $TAURI_CLI android build --apk $PROFILE_ARGS $TAURI_ARGS
    # gradle 输出目录随构建类型变化：.../apk/<abi>/<buildType>/*.apk
    collect "src-tauri/gen/android/app/build/outputs/apk" "*.apk" "${NAME}.apk"
    ;;

  # ----------------------------------------------------------
  windows)
    log "Rust 目标 x86_64-pc-windows-msvc + cargo-xwin 交叉"
    ( command -v rustup >/dev/null 2>&1 && rustup target add x86_64-pc-windows-msvc ) || true
    ( command -v cargo-xwin >/dev/null 2>&1 || cargo install --locked cargo-xwin ) || true
    gen_icons
    retry_build $TAURI_CLI build $PROFILE_ARGS \
        --runner cargo-xwin --target x86_64-pc-windows-msvc --bundles nsis $TAURI_ARGS
    collect "src-tauri/target/x86_64-pc-windows-msvc/${PROFILE_DIR}/bundle/nsis" "*.exe" "${NAME}-setup.exe"
    ;;

  # ----------------------------------------------------------
  *) log "未知 TARGET=$TARGET（macos/ios 需 Mac runner，本矩阵未启用）" ;;
esac

# ---- 2) 清单与 dotenv ----
FILES="$(cd "$DIST" && ls -1 2>/dev/null | grep -v '^build.env$' | grep -v '^MANIFEST.json$' | tr '\n' ' ' || true)"
COUNT="$(cd "$DIST" && ls -1 2>/dev/null | grep -v '^build.env$' | grep -v '^MANIFEST.json$' | wc -l | tr -d ' ' || true)"
COUNT="${COUNT:-0}"

printf '{\n  "product": "%s",\n  "target": "%s",\n  "arch": "%s",\n  "tier": "%s",\n  "formats": "%s",\n  "git_sha": "%s",\n  "files": [%s]\n}\n' \
  "$PRODUCT" "$TARGET" "$ARCH" "$TIER" "$FORMATS" "${CI_COMMIT_SHA:-local}" \
  "$(cd "$DIST" && ls -1 2>/dev/null | grep -v '^build.env$' | grep -v '^MANIFEST.json$' | sed 's/.*/"&"/' | paste -sd, -)" \
  >"$DIST/MANIFEST.json"

{
  echo "BUILD_NAME=${NAME}"
  echo "BUILD_ARTIFACT_COUNT=${COUNT}"
  echo "BUILD_FILES=${FILES}"
  echo "BUILD_TIER=${TIER}"
  echo "BUILD_TARGET=${TARGET}"
} >"$DIST/build.env"

log "完成：${COUNT} 个产物 -> dist/  （${FILES:-无}）"
[ "$COUNT" -gt 0 ] || { log "错误：未产出任何制品"; exit 1; }
