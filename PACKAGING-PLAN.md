# ZZM 多平台打包方案（PACKAGING-PLAN）

> 目标：把现在的「Python 源码 + 单文件 HTML（需装依赖才能跑）」改造为
> **最终用户零依赖**的**多平台可执行程序**（Windows / Linux / macOS）+ **手机 APP**（Android / iOS）。
> 构建**不在开发机上执行**，全部走**本地 GitLab CE + 本地 Runner**。
>
> 参考范式：姊妹项目 `AstrologAsStar`（`scripts/gen-gitlab-ci.py` + `docker/Dockerfile.builder-*` + 生成的 `.gitlab-ci.yml`）。
>
> 状态：**设计定稿，待执行**。撰写时间 2026-09-10。

---

## 0. TL;DR（一句话结论）

**技术选型 = Tauri 2**（系统 WebView 壳 + 现有 `manage_console.html`），
**构建范式 = 声明式 `targets.yml` 矩阵 → `scripts/gen-gitlab-ci.py` 生成 `.gitlab-ci.yml` → 本地 docker runner 拉 `builder-*` 镜像构建**。
在**现有 Linux docker runner** 上即可产出 **Linux 包 + Windows exe + Android apk/aab**；
只有 **MSI** 与 **macOS/iOS** 需要额外 runner（与 AstrologAsStar 对 macOS 的处理一致：文档化排除）。

---

## 1. 现状与目标

### 1.1 现状（改造前）

| 资产 | 形态 | 问题 |
|------|------|------|
| `manage_console.html` | 单文件、零依赖、完全离线的 Web UI，**内嵌完整 JS 渲染引擎** | 只能在浏览器打开；无安装包；无手机端 |
| `seal_core.py` / `templates.py` / `seal_lib.py` | Python 引擎（依赖 Pillow） | 最终用户需装 Python + Pillow |
| `manage.py` | Python CLI | 同上 |
| `test_engine.js` / `test_ui.js` | Node 对拍测试 | 依赖 Node |

**核心资产是 `manage_console.html`** —— 它已是一个自带完整运行时（JS 引擎）的零依赖 Web App，
这决定了打包技术必须能"包住 Web"，而不是"重写"。

### 1.2 目标

1. 最终用户**零依赖**：双击即用（桌面）/ 安装即用（手机）。
2. **多平台**：Windows、Linux、(macOS)。
3. **手机 APP**：Android、(iOS)。
4. 构建**在本地 GitLab CI 的 runner 上完成**（不在开发机 `tauri build`）。
5. 质量门禁保持：Python↔JS 双引擎一致性（golden 对拍）继续作为 CI verify 阶段。

---

## 2. 约束（本地基座 · 已实测）

| 项 | 实测结果 | 对方案的影响 |
|---|---|---|
| GitLab CE | `gitlab.local` (192.168.56.10)，**19.2.4**，在线 | 支持 `tags` 变量展开、`workflow:rules`、多阶段 |
| Runner | `docker-runner-n8n` id=2，**docker executor**，tags=`docker,shared`，**run_untagged=true**，**online/idle** | 所有 job 默认可被它接走；**只有 Linux 容器** |
| Runner 宿主 | n8n VM（Ubuntu 22.04），**内存 2GB**，`concurrent=1` | **内存是首要风险**；job 必须串行 |
| Container Registry | **`192.168.56.11:5000`**（n8n VM 外部 registry 节点），ZM 项目已启用 | builder 镜像的落地处 |
| 既有 builder 镜像 | `iyxsh/astrologasstar/builder-{ubuntu-22.04,ubuntu-24.04,debian-12,alpine-3.20,rockylinux-9,fedora-40,windows,android}:latest` **已入库** | 范式在本机**已验证可跑** |
| AstrologAsStar CI | 流水线 #62~#66 **全部 success**（最新 2026-09-10 12:05） | CI 链路**已跑通**，非纸面方案 |
| ZM 项目 | id=12，`iyxsh/ZM`，默认分支 `master`，Registry 已启用，**尚无 job/repo** | 全新起步，无历史包袱 |
| 开发机（仅备用） | Rust 1.98.0 / Node 22.22.2 / Java 21 / Docker 29 / Android SDK+NDK 29 | 仅用于本地验证与调试，**不作为发布构建机** |

---

## 3. 技术选型定论

### 3.1 结论：Tauri 2

| 维度 | Tauri 2 | Electron | Capacitor | 纯 PWA | PyInstaller | Flutter |
|---|---|---|---|---|---|---|
| 复用现有 HTML | ✅ 直接放入 | ✅ | ✅ | ✅ | ❌ 需重写 | ❌ 需重写 |
| 桌面 Win/Linux | ✅ | ✅ | 需套 Electron | ❌ | ✅ | Win 需 MSVC |
| **Android apk** | ✅ | ❌ | ✅ | ❌ | ❌ | ✅ |
| 可否 Linux 容器构建 | ✅ | ✅ | ✅ | ✅ | ⚠️ | ✅ Android |
| 产物体积 | **~5–15MB** | 80–150MB | 桌面随宿主 | — | ~10MB(无手机) | ~20MB |
| 运行时依赖 | 系统 WebView | 自带 Chromium | 系统 WebView | 浏览器 | 无 | 无 |
| 内存/CPU 占用 | **低** | 高 | 低 | 低 | 低 | 低 |

**选 Tauri 2 的决定性理由：**

1. **现有资产 100% 复用** —— `manage_console.html` 内嵌完整 JS 引擎，拷入 `src-tauri/static/` 即被 WebView 加载，**无需任何重构**。
2. **一套代码覆盖桌面 + 手机** —— 这是"多平台可执行程序 + 手机 APP"唯一能一次满足的框架。
3. **产物极小、零运行时依赖** —— 用系统 WebView，符合本项目（个人单用户、低资源）取向。
4. **Android 可在 Linux docker 内原生构建** —— 与现有 runner 完全契合（官方 CI 即这么干）。
5. **Windows 可交叉产出 NSIS exe** —— `cargo-xwin`，避免为 Windows 单独养一台 runner。

> 备选淘汰：Electron 体积/内存与项目取向冲突；PWA 产不出安装包；PyInstaller 无法产手机 APP；
> Flutter/Capacitor 需重写 UI 或另套桌面壳，浪费现有引擎。

### 3.2 版本钉扎（2026-09 调研）

| 组件 | 版本 |
|---|---|
| `tauri` (crate) | 2.11.5 |
| `@tauri-apps/cli` (npm) | 2.11.4 |
| `@tauri-apps/api` (npm) | 2.11.1 |
| `tauri-build` | 2.6.3 |
| Android JDK | **17**（Temurin） |
| Android SDK | `platforms;android-34` + `build-tools;34.0.0` |
| Android NDK | **r26d** = `26.1.10909125`（官方 CI 钉版） |
| Rust Android targets | `aarch64-linux-android`（主）+ `armv7-linux-androideabi`/`i686`/`x86_64`（可选） |
| Linux WebKitGTK | **4.1**（soup3）；基线 Ubuntu 22.04 / Debian 12 |

---

## 4. 架构：配置即代码

严格对齐 AstrologAsStar 的三段式：

```
① 声明式配置（唯一真源）         ② 生成器                    ③ 消费
   config/targets.yml        →    scripts/gen-gitlab-ci.py  →  .gitlab-ci.yml（生成物）
   scripts/build-builder-images.sh                          →  builder 镜像（registry）
                                                            →  docker runner 执行 → 产物
```

### 4.1 目标目录结构（ZZM 新增）

```
ZZM/
├── manage_console.html              # 【不变】app 运行时（零依赖，内嵌 JS 引擎）
├── seal_core.py / templates.py / seal_lib.py / manage.py   # 【不变】Python golden oracle
├── test_engine.js / test_ui.js      # 【不变】双引擎对拍测试
│
├── config/
│   └── targets.yml                  # 【新增】唯一配置源（对标 machines.yml / PLATFORMS）
├── scripts/
│   ├── gen-gitlab-ci.py             # 【新增】矩阵 → .gitlab-ci.yml（对标同名脚本）
│   └── build-builder-images.sh      # 【新增】构建并推送 builder 镜像
├── docker/
│   ├── Dockerfile.builder-tauri-linux    # 【新增】Linux 桌面包工具链
│   ├── Dockerfile.builder-tauri-android  # 【新增】Android 工具链（JDK17+SDK34+NDK r26d）
│   └── Dockerfile.builder-tauri-windows  # 【新增】Windows 交叉（cargo-xwin + nsis）
├── src-tauri/                       # 【新增】Tauri 2 工程（壳）
│   ├── Cargo.toml
│   ├── build.rs
│   ├── src/main.rs
│   ├── tauri.conf.json
│   ├── icons/                       # 必备图标集
│   └── static/                      # ← 构建时从根目录同步 manage_console.html 等
├── .gitlab-ci.yml                   # 【生成】不手工编辑
└── PACKAGING-PLAN.md                # 本文件
```

### 4.2 关键设计原则

1. **`manage_console.html` 仍是唯一 UI 真源** —— `src-tauri/static/` 只是构建期同步的产物副本，避免分叉。
2. **Python 引擎不随 app 发布** —— 仅用于 CI 的 golden 对拍（verify 阶段），彻底消除终端用户依赖。
3. **`.gitlab-ci.yml` 是生成物** —— 与 AstrologAsStar 一致，禁止手改；改矩阵请改 `targets.yml` + 重跑生成器。

---

## 5. 目标矩阵 `config/targets.yml`

```yaml
# ZZM 打包目标矩阵 —— 唯一配置源
# 新增平台/格式只需在此加一行，重跑 scripts/gen-gitlab-ci.py 即可
product: zmseal
identifier: com.iyxsh.zmseal
version: "1.0.0"

# ---- 构建目标 ----
targets:
  - id: linux
    os: Linux        arch: x86_64   kind: desktop
    formats: [appimage, deb]
    builder: tauri-linux
    runner: docker                 # 现有 linux docker runner 即可

  - id: android
    os: Android      arch: arm64    kind: mobile
    formats: [apk, aab]
    builder: tauri-android
    runner: docker                 # 现有 runner 即可
    build_args: "--target aarch64" # 省 4x 内存（手机 99% 为 arm64）

  - id: windows
    os: Windows      arch: x86_64   kind: desktop
    formats: [nsis]                # MSI 需 Windows runner（见 §7）
    builder: tauri-windows
    runner: docker                 # cargo-xwin 交叉

  - id: web
    os: Any          arch: any      kind: web
    formats: [zip]                 # PWA 兜底：任何设备浏览器直接用
    builder: none
    runner: docker

  # ---- 需额外 runner（本轮文档化排除，矩阵留位便于将来启用） ----
  - id: macos
    os: macOS        arch: arm64    kind: desktop
    formats: [dmg, app]
    builder: tauri-macos
    runner: macos                  # 需 Mac
    enabled: false

  - id: ios
    os: iOS          arch: arm64    kind: mobile
    formats: [ipa]
    builder: tauri-ios
    runner: macos                  # 需 Mac + Xcode
    enabled: false

# ---- 构建档位（分支 → 档位，对标 AstrologAsStar ENVS） ----
tiers:
  - key: dev
    branch: develop
    desc: 调试档 —— 前端不压缩、保留 devtools、Rust debug profile（快、体积大）
  - key: test
    branch: test
    desc: 测试档 —— 优化但保留符号，附测试钩子
  - key: prod
    branch: master          # ZZM 当前默认分支
    desc: 生产档 —— Rust release + LTO + strip，前端压缩，体积最小
    release: true           # 走 tag vX.Y.Z 发布

# ---- 产物命名（对标 {product}-{platform}-{arch}-{tier}.{ext}） ----
artifact:
  pattern: "{product}-{target}-{arch}-{tier}.{ext}"
  # 例：zmseal-linux-x86_64-prod.AppImage
  #     zmseal-android-arm64-prod.apk
  #     zmseal-windows-x86_64-prod-setup.exe
  #     zmseal-web-any-prod.zip
```

---

## 6. 产物命名规范

沿用 AstrologAsStar 的 `{product}-{platform}-{arch}-{tier}.{ext}`：

| 目标 | 产物示例 |
|---|---|
| Linux | `zmseal-linux-x86_64-prod.AppImage` / `..._amd64.deb` |
| Windows | `zmseal-windows-x86_64-prod-setup.exe` |
| Android | `zmseal-android-arm64-prod.apk` / `...-release.aab` |
| Web | `zmseal-web-any-prod.zip` |

Registry 包名 = `zmseal-{target}`；版本 = `{tier}友好名-{short_sha}`（prod 走 tag `vX.Y.Z`）。

---

## 7. 平台可行性矩阵（约束：现有 Linux docker runner）

| 平台 / 产物 | 现有 Linux docker runner | 需 Windows runner | 需 Mac runner |
|---|---|---|---|
| Linux AppImage / deb | ✅ **原生** | — | — |
| Windows `.exe`（NSIS） | ✅ **交叉**（`cargo-xwin`，实验性） | 更稳（可选加强） | — |
| Windows `.msi` | ❌（WiX 仅 Windows） | ✅ 必须 | — |
| Android `.apk` / `.aab` | ✅ **原生** | — | — |
| macOS `.dmg` / `.app` | ❌ | — | ✅ |
| iOS `.ipa` | ❌ | — | ✅（+Xcode） |
| Web `.zip`（PWA） | ✅ | — | — |

> **结论**：用户要的"桌面可执行程序 + 手机 APP"在**现有 runner 上即可全部达成**
> （桌面 exe = NSIS 交叉；手机 = Android）。
> 唯一缺口是 **MSI** 与 **macOS/iOS** —— 前者可加一台 Windows runner（`machines.yml` 里已有 `dev-win/test-win/prod-win`），
> 后者需 Mac（与 AstrologAsStar 明确排除 macOS 的处理一致）。

---

## 8. CI 阶段设计

对齐 AstrologAsStar 的 `prepare → build → verify → deploy → release`：

| 阶段 | 用途 | ZZM 具体作业 |
|---|---|---|
| **prepare** | 协作自动化 | （沿用 MR 描述/备注，可后置） |
| **build** | 产出制品 | `build_{tier}_{target}`：跑 `tauri build`（含 android/windows 分支） |
| **verify** | 质量门禁 | ①`test_engine.js` ②`test_ui.js` ③**Python↔JS golden 对拍**（双引擎一致性）④产物完整性（apk 可解析 / AppImage 可执行位 / zip 非空） |
| **deploy** | 分发 | 按分支投放（dev/test/prod 各自环境） |
| **release** | 发布 | prod 走 tag → GitLab Release + Package Registry 上传 + 资产链接 |

**触发规则（`workflow:rules`）**：MR / tag / 分支变更触发；纯文档变更（`*.md`、`LICENSE`）跳过整条流水线，避免白跑矩阵。

---

## 9. Builder 镜像设计

三个新增镜像，全部推送到 `192.168.56.11:5000/iyxsh/zm/builder-*`：

### 9.1 `Dockerfile.builder-tauri-linux`（基线 ubuntu:22.04）
```dockerfile
FROM ubuntu:22.04
RUN sed -i 's|archive.ubuntu.com|mirrors.ustc.edu.cn|g; s|security.ubuntu.com|mirrors.ustc.edu.cn|g' /etc/apt/sources.list \
 && apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
      curl wget file build-essential pkg-config \
      libwebkit2gtk-4.1-dev libxdo-dev libssl-dev libayatana-appindicator3-dev \
      librsvg2-dev libsoup-3.0-dev patchelf \
 && rm -rf /var/lib/apt/lists/*
RUN curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal
ENV PATH=/root/.cargo/bin:$PATH
```

### 9.2 `Dockerfile.builder-tauri-android`
```dockerfile
FROM ubuntu:22.04
# 复用 linux 的系统依赖（Tauri 构建链路相同）+ JDK17 + Android SDK/NDK
RUN apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
      curl wget unzip git openjdk-17-jdk \
      libwebkit2gtk-4.1-dev build-essential pkg-config \
 && rm -rf /var/lib/apt/lists/*
ENV JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64
ENV ANDROID_HOME=/opt/android-sdk ANDROID_SDK_ROOT=/opt/android-sdk
ENV NDK_HOME=/opt/android-sdk/ndk/26.1.10909125
RUN yes | sdkmanager "cmdline-tools;latest" "platform-tools" \
      "platforms;android-34" "build-tools;34.0.0" "ndk;26.1.10909125"
RUN curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal \
 && rustup target add aarch64-linux-android armv7-linux-androideabi i686-linux-android x86_64-linux-android
```

### 9.3 `Dockerfile.builder-tauri-windows`（交叉）
```dockerfile
FROM ubuntu:22.04
RUN apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
      curl wget build-essential pkg-config nsis lld llvm clang \
      libwebkit2gtk-4.1-dev \
 && rm -rf /var/lib/apt/lists/*
RUN curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal
RUN rustup target add x86_64-pc-windows-msvc \
 && cargo install --locked cargo-xwin
```

> 注：镜像里统一使用**国内镜像源**（与 AstrologAsStar 一致）；NDK 体积大，若宿主有缓存卷可 `config.toml` 挂载复用。

---

## 10. 实施阶段

| 阶段 | 内容 | 可验证产物 | 依赖 |
|---|---|---|---|
| **P0 骨架 ✅ 已落地** | `config/targets.yml` + `scripts/gen-gitlab-ci.py` + 三个 Dockerfile + `build-builder-images.sh`；Tauri 工程 + `tauri.conf.json`；**linux + web** 两个 target | `.gitlab-ci.yml`（22 job，结构校验通过）+ 本地实跑 `zmseal-web-any-prod.zip` | 现有 runner |
| **P1 移动端** | Tauri mobile 工程（`tauri android init`）+ 移动适配（响应式布局、Tauri fs 保存/分享文件替代浏览器 download、触摸友好） | `zmseal-android-arm64-prod.apk` | P0 + Android builder 镜像 |
| **P2 Windows** | `cargo-xwin` 交叉产出 NSIS exe；（可选）注册 Windows runner 出 MSI | `zmseal-windows-x86_64-prod-setup.exe` | P0 + windows builder 镜像 |
| **P3 macOS/iOS** | 需 Mac runner，文档化；矩阵已留位（`enabled:false`） | （暂不产出） | Mac 硬件 |

**建议先做 P0**（打通"矩阵 → CI → 产物"全链路），再 P1（手机 APP 是用户明确诉求），最后 P2/P3。

---

## 11. 风险与对策

| # | 风险 | 影响 | 对策 |
|---|---|---|---|
| R1 | **runner 仅 2GB RAM**，Rust 编译（尤其 Android 四架构）易 OOM | 构建失败 | `CARGO_BUILD_JOBS=1`；加 4G swap；`sccache` 缓存 `target/`；Android 仅 `--target aarch64`；release profile `codegen-units=1`/`lto="thin"`；`concurrent=1` 已天然串行 |
| R2 | 首次构建极慢（可能 30–60min+） | 迭代慢 | 缓存 `target/` + `~/.cargo` + sccache 卷跨 job 复用；P0 先只出 linux/web 缩短反馈环 |
| R3 | Windows 交叉（cargo-xwin）为**实验性** | exe 可能异常 | P0 不做；P2 先验证产物可运行再纳入发布；备选加 Windows runner |
| R4 | NDK/SDK 体积大，镜像膨胀 | registry 占盘 | 镜像只装必需组件；NDK 走宿主缓存卷 |
| R5 | WebView 版本差异导致渲染不一致 | 显示异常 | 保持 UI 纯静态（无新依赖）；CI verify 里对产物做冒烟检查 |
| R6 | 移动端保存文件语义不同（浏览器 `download` 在 app 内不可用） | 无法导出 | P1 用 Tauri `fs`/`dialog` API 重写保存路径（保留浏览器分支做 PWA 兜底） |
| R7 | 双引擎分叉 | 正确性退化 | 保留 golden 对拍为 verify 门禁；`manage_console.html` 仍是唯一 UI 真源 |

---

## 12. 验收标准

1. `git push gitlab` 后，流水线在本地 runner 上**自动产出** `zmseal-linux-*` 与 `zmseal-web-*` 制品并可在 GitLab 下载。
2. 终端用户**不安装任何运行时**，双击 AppImage / 安装 exe / 安装 apk 即可使用全部印章功能。
3. CI verify 阶段 **Python↔JS 双引擎一致性为 0 差异**（沿用现有 goldens）。
4. `.gitlab-ci.yml` 为生成物：改 `targets.yml` 重跑生成器即可扩展平台，无需手改 CI。
5. 产物命名严格遵守 `{product}-{target}-{arch}-{tier}.{ext}`。

---

## 附：与 AstrologAsStar 范式对照

| AstrologAsStar | ZZM（本方案） |
|---|---|
| `config/machines.yml`（机器） | `config/targets.yml`（打包目标） |
| `scripts/gen-gitlab-ci.py` | 同名（矩阵 → CI） |
| `PLATFORMS` = 6 distro + windows + android | `targets` = linux + android + windows + web (+macos/ios 留位) |
| `ENVS` = dev/test/prod | `tiers` = dev/test/prod |
| `docker/Dockerfile.builder-*` | 同名（tauri-linux / tauri-android / tauri-windows） |
| `scripts/build-builder-images.sh` | 同名 |
| 产物 `astroproject-{platform}-{arch}-{tier}.tar.gz` | `zmseal-{target}-{arch}-{tier}.{ext}` |
| 矩阵含 windows(MinGW 交叉)，不含 macOS | 矩阵含 windows(cargo-xwin 交叉)，不含 macOS/iOS |

---

## 13. P0 实施记录（2026-09-10）

### 13.1 交付清单

| 类别 | 文件 | 说明 |
|---|---|---|
| 配置 | `config/targets.yml` | 唯一真源：6 target（linux/web 启用）+ 3 tier（dev/test/prod） |
| 生成器 | `scripts/gen-gitlab-ci.py` | 矩阵 → `.gitlab-ci.yml`；内置 YAML 合法性 + job 数 + stage 合法性三重断言 |
| 生成物 | `.gitlab-ci.yml` | **22 job**：build/verify/deploy × 2 target × 3 tier + 3 dual_engine + 1 release |
| CI 脚本 | `scripts/ci-setup.sh` | 系统依赖 + Rust + Node（USTC / npmmirror 镜像，幂等，缓存落到 `.cache/`） |
| CI 脚本 | `scripts/build-target.sh` | 按 `$TARGET` 分派；静态同步 → 图标 → `tauri build` → 标准化命名 → `dist/` + `build.env` + `MANIFEST.json` |
| CI 脚本 | `scripts/verify-target.sh` | 逐格式完整性（AppImage=ELF+可执行位 / deb / apk 含 Manifest / zip / exe=PE32）+ MANIFEST 一致性 |
| CI 脚本 | `scripts/deploy-target.sh` | 上传 GitLab Generic Package Registry（3 次重试） |
| 门禁 | `scripts/dual_engine_check.py` + `scripts/_js_render.js` | Python↔JS 同 spec 渲染对拍 + 参数 schema 漂移检测 |
| 图标 | `scripts/gen-app-icon.py` → `src-tauri/app-icon.png` | 印泥红圆面 + 白环 + 白五角星（1024²，透明底） |
| 镜像 | `docker/Dockerfile.builder-tauri-{linux,android,windows}` + `scripts/build-builder-images.sh` | P1/P2 提速用（P0 走基础镜像） |
| Tauri | `src-tauri/{Cargo.toml,build.rs,src/main.rs,src/lib.rs,tauri.conf.json,static/.gitkeep}` | Tauri 2 标准布局；`frontendDist=./static`；release profile `lto="thin"`（2GB runner 取向） |

### 13.2 本地实测结果

| 验证项 | 结果 |
|---|---|
| `.gitlab-ci.yml` YAML 解析 | ✅ 通过（生成器自校验） |
| job 数 / stage 合法性 | ✅ 22 job，stage 全部 ∈ {prepare,build,verify,deploy,release} |
| `needs` / `extends` 引用完整性 | ✅ 无悬空引用 |
| 生成器幂等性 | ✅ 重跑仅「生成时间」一行变化 |
| 5 个 shell 脚本 `bash -n` | ✅ 全部通过 |
| 3 个 python 脚本 `py_compile` | ✅ 全部通过 |
| `node --check scripts/_js_render.js` | ✅ 通过 |
| `tauri.conf.json` / `Cargo.toml` 解析 + 与 `targets.yml` 交叉一致 | ✅ identifier / product / version 三处一致 |
| `test_engine.js` / `test_ui.js` | ✅ PROBLEMS 0 / 问题 0 |
| **实跑 `TARGET=web` 全链路**（build → verify） | ✅ 产出 `zmseal-web-any-prod.zip`（含 index.html，无嵌套自包含），verify 通过 |
| linux 目标 | ⏳ 未本地实跑（需 Tauri + WebKitGTK 工具链，交由 CI 首个流水线验证） |

### 13.3 过程中发现并修复的问题

1. **生成器 job 计数断言失效**：job 通过 `extends` 继承 `stage`，`v.get("stage")` 恒空 → 改为「非保留顶层键 + 非 `.` 前缀 + 值为 dict」判定。
2. **tag 流水线无 job**：所有 job 原本在 tag 上 `when: never`，导致打 tag 无法建流水线。→ 引入 `tier_rules()`：release 档（prod）接受 tag 触发，并新增 `release_prod` 作业创建 GitLab Release。
3. **web 目标空装 Rust/Node**：`NEED_RUST/NEED_NODE` 对所有目标恒为 yes。→ 按 `kind == "web"` 置 no（alpine 上省数分钟）。
4. **dotenv 报告缺失**：构建中途失败时 `dist/build.env` 不存在，GitLab 收集制品会报错。→ 脚本开头预置占位 `build.env`，结尾覆盖。
5. **zip 回退分支自包含**：无 `zip` 时用 `shutil.make_archive('.')` 会把刚生成的 `payload.zip` 打进自身。→ 归档输出改到被遍历目录之外。
6. **`.gitignore` 行尾注释**：`dist/   # 注释` 整行被当模式，导致 `dist/` 未忽略。→ 注释独占一行。

### 13.4 顺带发现的产品缺陷（不阻塞打包，建议独立处理）

双引擎门禁首次运行即捕获 **4 个模板的参数 schema 漂移**（Python CLI 与 HTML 控制台分叉）：

| 模板 | 差异 |
|---|---|
| `invoice_ellipse` | JS 缺少 `size_mm / size_mm_h / size_mm_custom / size_mm_h_custom`（控制台无法调长轴） |
| `generic_round` | JS 用 `size_mode/size_custom`，Python 用 `size_mm/size_mm_custom`；JS 缺 `fs_name/fs_code/fs_spec` |
| `generic_square` | 同上命名差异 |
| `generic_ellipse` | 命名差异 + JS 缺 `size_mm_h_custom/fs_name/fs_code/fs_spec` |

- **渲染本身完全一致**（同 spec 数值最大偏差 `0.000000`），故不影响已发布外观；
- 影响是**控制台缺少若干尺寸/字号微调控件**（CLI 有、网页端没有）；
- 当前 `dual_engine_check.py` 将其列为**告警**（硬门禁只卡渲染与注册表完整性），可加 `--strict-params` 升级为失败；
- 建议单开一轮「通用模板参数统一」修复，届时以 `--strict-params` 作为验收标准。

### 13.5 远程 runner 首跑（流水线 #68）失败 → 修复（2026-09-10）

push `006b91d` 自动触发流水线 #68（prod 档，7 job），**三个 build/verify 失败**，已定位并修复：

| job | 失败现象 | 根因 | 修复 |
|---|---|---|---|
| `build_prod_linux` | `cargo metadata: No such file or directory`（`tauri build` 找不到 cargo） | `ci-setup.sh` 在独立子进程内 `export PATH=$CARGO_HOME/bin:$PATH`，变更**不向**后续 `bash scripts/build-target.sh` 进程传播 | `build-target.sh` 开头重新挂 `CARGO_HOME/RUSTUP_HOME` 到 PATH（并兼容 `/opt/node/bin`） |
| `build_prod_web` | `bash: not found`（`alpine:3.20` 镜像无 bash） | `.build_template` 的 `before_script` 直接 `bash scripts/ci-setup.sh` | before_script 先用 POSIX `sh` 引导 `apk add bash`（或 apt 兜底），再跑 `bash scripts/ci-setup.sh` |
| `dual_engine_prod` | `No module named 'PIL'` | `node:22-alpine` 仅有 node，无 python3/Pillow；Python 引擎 `seal_core` 顶层 `import PIL` | dual_engine `before_script` 装 `python3`，并按需装 `Pillow`/`numpy`（apk `py3-pillow`/`py3-numpy` 优先，失败回退 `pip --break-system-packages`） |

**附带修正（`build-target.sh`）**：
- 补上 `PROFILE_DIR` 变量（`dev→debug` / 其他→`release`），`linux` 与 `windows` 的 `collect` 路径改为 `src-tauri/target/${PROFILE_DIR}/bundle` —— 否则 dev 档 `--debug` 产物落在 `target/debug/bundle` 却去 `target/release/bundle` 收集（原 diff 漏加此赋值，会静默收集失败）。
- `gen_icons` 硬化：不再静默吞错；生成后断言 `src-tauri/icons/icon.png` 必须存在（tauri build 的硬前置），缺失则明确 `exit 1`。

**缓存增强**：`cache_rust` 新增 `src-tauri/target/`（runner 为本地 cache，跨流水线免费落盘；`when=on_success` 保证失败不会写回半成品 target/）。首次成功构建后，后续流水线为增量编译，规避 2GB 单核 runner 的全量重编耗时。

> 风险：首次 linux 全量 `cargo build` 在 2GB / 单核 runner 上可能逼近 1h 默认 job 超时或触发 OOM；若 #69 仍失败于耗时/内存，下策为在 n8n VM（有 docker）预烘焙依赖的 builder 镜像（见 §9）。

### 13.5.1 流水线 #72 收口 = GREEN（2026-09-10，commit `5718e34`）

#68/#71 的修复里 `PROFILE_DIR` 赋值**实际未落盘**、dual_engine 仍缺 Pillow，故 #71 `build_prod_linux`(1723) / `dual_engine_prod`(1727) 仍失败。#72 在 commit `5718e34` 真修：

| job | 修复 | 结果 |
|---|---|---|
| `build_prod_linux` | `build-target.sh` `case "$TIER"` 补齐 `PROFILE_DIR="debug"(dev)/"release"`；line 100 `LB=target/${PROFILE_DIR}/bundle` 不再 unbound | ✅ 全量 `cargo build` **7m26s** 编译 `zmseal v1.0.0`，产出 `zmseal_1.0.0_amd64.AppImage` + `zmseal_1.0.0_amd64.deb`，collect 到 dist/ |
| `dual_engine_prod` | `.dual_engine_template` 镜像 `node:22-alpine`→`python:3.12-alpine`（自带 pip），`apk add bash nodejs npm` + `pip install --break-system-packages pillow numpy` | ✅ `DUAL-ENGINE CONSISTENCY PASSED`（含 4 项参数漂移告警，非阻断） |
| `build_prod_web` | 沿用 #71 bash 引导 | ✅ 产出 `zmseal-web-any-prod.zip` |
| `deploy_to_prod_linux/web` | 沿用 | ✅ Generic Package Registry `201 Created`：`zmseal-linux/prod-5718e345/` |

**结论：P0 骨架在真实 runner 全绿（pipeline #72 success）**，7 个 prod job 全 success，产物已入包仓库：
- linux：`zmseal-linux-x86_64-prod.AppImage`、`zmseal-linux-x86_64-prod.deb`
- web：`zmseal-web-any-prod.zip`
- 双引擎一致性门禁通过（Python `seal_core` ↔ HTML JS 同源）

**实测耗时基线**（2GB / 单核 runner，供 P1/P2 预估参考）：
- linux 全量 `cargo build` ≈ **7m26s** 编译 + ~6min apt 装依赖，总 ~20min；因 `cache_rust` 含 `src-tauri/target/`，**后续流水线为增量编译**，耗时应显著下降。
- web 纯静态打包 ≈ 数秒；dual_engine ≈ 数十秒（pip 装 pillow/numpy 为主）。

> 原 §13.5 末「风险：首次全量 build 逼近 1h 超时/OOM」已证伪：实测 7.5min 编译 + 6min 装依赖 << 1h，且 runner 未 OOM（2GB 够用，归功于 `CARGO_BUILD_JOBS=1` + `lto=thin` + 本地 `target/` 缓存）。
