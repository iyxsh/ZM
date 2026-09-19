#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成 .gitlab-ci.yml —— ZZM 多目标打包矩阵（配置即代码）
========================================================
范式对标：姊妹项目 AstrologAsStar 的 scripts/gen-gitlab-ci.py
  AstrologAsStar: PLATFORMS(6 distro + windows + android) × ENVS(dev/test/prod) → .gitlab-ci.yml
  ZZM          : config/targets.yml 的 targets × tiers                        → .gitlab-ci.yml

【唯一配置源】config/targets.yml —— 改矩阵请改它，然后重跑本脚本：
    python scripts/gen-gitlab-ci.py

【产物命名】{product}-{target}-{arch}-{tier}.{ext}
    例：zmseal-linux-x86_64-prod.AppImage / zmseal-web-any-prod.zip

【设计要点】
  1. 所有 job 只用现有 Linux docker runner（tags=$RUNNER_TAG），不在开发机构建。
  2. P0 用「基础镜像 + 运行时装依赖」：准备逻辑下沉到 scripts/ci-setup.sh，
     构建逻辑下沉到 scripts/build-target.sh（按 $TARGET 分派），校验下沉到 scripts/verify-target.sh。
     → CI 文件保持薄，逻辑可本地调试。
  3. 用 GitLab cache 复用 .cache/cargo 与 .cache/rustup（省去每次重装 Rust 工具链）。
  4. 双引擎一致性（Python seal_core ↔ HTML 内嵌 JS）作为独立质量门禁，不随目标消失。
  5. prod 档额外接受 tag 触发（版本号取 tag），并由 release job 创建 GitLab Release。
  6. 已知 GitLab 19.2 限制：deploy 阶段 job 不得使用 environment 关键字。
"""
import io
import os
import sys
import datetime

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.exit("需要 PyYAML：pip install pyyaml")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG_PATH = os.path.join(ROOT, "config", "targets.yml")
OUT_PATH = os.path.join(ROOT, ".gitlab-ci.yml")


def job_suffix(tid):
    """job 名后缀：windows-x64 -> windows_x64（GitLab job 名不含点号）"""
    return tid.replace(".", "_").replace("-", "_")


def tier_rules(tier):
    """档位 → job rules。
    release:true 的档位（prod）额外接受 tag 触发 —— 这样打 tag 会跑完整构建，
    产物版本号取 tag（见 scripts/deploy-target.sh），随后由 release job 建 Release。
    其余档位在 tag 上显式 never，避免同一 tag 触发多档重复构建。
    """
    lines = ["  rules:", "    - if: $CI_COMMIT_TAG"]
    if not tier.get("release"):
        lines.append("      when: never")
    lines.append('    - if: $CI_COMMIT_BRANCH == "%s"' % tier["branch"])
    return "\n".join(lines)


def load_cfg():
    with io.open(CFG_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


def header(cfg, ts):
    targets = [t for t in cfg["targets"] if t.get("enabled")]
    tiers = cfg["tiers"]
    lines = []
    A = lines.append
    A("# " + "=" * 74)
    A("# 本文件由 scripts/gen-gitlab-ci.py 自动生成 —— 【禁止手工编辑】")
    A("# 修改构建矩阵：改 config/targets.yml 后重跑 `python scripts/gen-gitlab-ci.py`")
    A("# 生成时间：%s" % ts)
    A("# " + "=" * 74)
    A("#")
    A("# 阶段设计（对齐 AstrologAsStar 与 GitLab CE 惯例）")
    A("#   prepare  准备与协作自动化")
    A("#   build    构建：按 {目标 × 档位} 产出可分发的安装包")
    A("#   verify   验证：制品完整性 + 双引擎一致性（质量门禁）")
    A("#   deploy   部署：产物入 GitLab Generic Package Registry")
    A("#   release  发布：tag → 创建 GitLab Release")
    A("#")
    A("# 构建矩阵（由 config/targets.yml 生成）")
    A("#   平台目标：%s" % "、".join("%s(%s/%s)" % (t["id"], t["os"], t["arch"]) for t in targets))
    A("#   构建档位：%s（分支 → 档位）" % "、".join(
        "%s←%s" % (t["key"], t["branch"]) for t in tiers))
    A("#   产物命名：%s-{target}-{arch}-{tier}.{ext}" % cfg["product"])
    A("#")
    A("# 已留位未启用（见 targets.yml 的 enabled:false）：%s" % (
        "、".join("%s(%s)" % (t["id"], t.get("note") or "待启用")
                  for t in cfg["targets"] if not t.get("enabled")) or "无"))
    A("# " + "=" * 74)
    return "\n".join(lines)


def stage_block():
    return """stages:
  - prepare
  - build
  - verify
  - deploy
  - release"""


def workflow_block():
    return """# 防止 push 与 merge_request 触发重复流水线（GitLab 官方推荐）
workflow:
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
    - if: $CI_COMMIT_TAG
    - if: $CI_COMMIT_BRANCH && $CI_OPEN_MERGE_REQUESTS
      when: never
    # 纯文档变更不触发整条矩阵（省掉无谓的构建）
    - if: $CI_COMMIT_BRANCH
      changes:
        - "src-tauri/**/*"
        - "manage_console.html"
        - "seal_core.py"
        - "templates.py"
        - "seal_lib.py"
        - "test_engine.js"
        - "test_ui.js"
        - "config/**/*"
        - "scripts/**/*"
        - "docker/**/*"
        - ".gitlab-ci.yml"
    - when: never"""


def variables_block(cfg):
    return """variables:
  # ---- 环境适配点（把本文件拿到其它 GitLab / runner 前必读）----
  # BUILDER_REGISTRY：builder 工具链镜像基址（P1 起用；P0 用基础镜像，不依赖它）
  BUILDER_REGISTRY: "$CI_REGISTRY_IMAGE"
  # RUNNER_TAG：job 统一选用的 runner tag（本平台 = docker）
  RUNNER_TAG: "docker"

  # ---- 工具链版本（钉版，保证可复现）----
  NODE_VER: "v22.14.0"
  TAURI_CLI_VER: "%(tauri_cli)s"
  RUSTUP_DIST_SERVER: "https://mirrors.ustc.edu.cn/rust-static"
  RUSTUP_UPDATE_ROOT: "https://mirrors.ustc.edu.cn/rust-static/rustup"
  CARGO_REGISTRIES_CRATES_IO_PROTOCOL: "sparse"
  NPM_REGISTRY: "https://registry.npmmirror.com"

  # ---- 2GB runner 降内存（见 PACKAGING-PLAN §11 R1）----
  CARGO_BUILD_JOBS: "1"
  CARGO_NET_GIT_FETCH_WITH_CLI: "true"

  # ---- 缓存目录（落盘于工程目录内，便于 GitLab cache 收集）----
  # ★ CARGO_HOME 可重定位（crate 下载到工程内，随 cache 复用）；RUSTUP_HOME 不可无条件重定位：
  #   若目标镜像是 builder 镜像（Rust 装于 /usr/local/rustup），而 RUSTUP_HOME 被指到空的
  #   .cache/rustup，镜像里的 rustup shim 会报 "no default toolchain"（流水线 #10 job 104 实证）。
  #   故 RUSTUP_HOME 改由 build_jobs() 按 targets.yml 的 rust_in_image 逐 job 决定是否注入。
  CARGO_HOME: "$CI_PROJECT_DIR/.cache/cargo"
  NPM_CONFIG_CACHE: "$CI_PROJECT_DIR/.cache/npm"
""" % {"tauri_cli": cfg.get("tauri_cli", "2.11.4")}


def default_block():
    return """default:
  # 统一 runner 选择：所有 job 的 tags 收敛于此单点（tags 支持变量展开）
  tags:
    - $RUNNER_TAG
  interruptible: true"""


def cache_block():
    return """# ---- 缓存：跨 job / 跨流水线复用 Rust 工具链与 cargo 依赖 ----
# 说明：AstrologAsStar 用预构建 builder 镜像省去安装；ZZM P0 无本地 Docker 环境，
#       故改用 GitLab cache 复用三件：Rust 工具链(~/.rustup)、crate 缓存(~/.cargo)、
#       已编译产物(src-tauri/target/)。runner 为本地 cache（不依赖共享缓存服务器），
#       故 target/ 跨流水线落盘是免费的——首次成功构建后，后续流水线为增量编译。
#       注：cache 默认 when=on_success，构建失败不会写回半成品 target/，不会污染缓存。
#
# ★★ key 必含 $TARGET（2026-09-19 修，job 86 实证）：
#   src-tauri/target/ 是**按构建目标三元组**分目录的（linux=x86_64-unknown-linux-gnu，
#   android=aarch64-linux-android）⇒ 不同 target 的产物**互不兼容**。
#   此前 key 只有 $CI_COMMIT_REF_SLUG ⇒ linux 与 android 共用一个 key 且 policy=pull-push，
#   每次运行都互相覆盖 ⇒ 二者永远命中不了对方的缓存 ⇒ **每轮全量重编译**
#   （android 实测 cargo 编译 ~20min；linux 侥幸命中过是因为上一次写者恰好是 linux）。
#   修法：key 加 $TARGET 前缀 ⇒ 每个 target 独占一份缓存，增量编译才真正生效。
#   （CI 变量可在 cache:key 中展开；$TARGET 由各 job 的 variables 注入。）
.cache_rust: &cache_rust
  key: "zzm-rust-$TARGET-$CI_COMMIT_REF_SLUG"
  paths:
    - .cache/cargo/
    - .cache/rustup/
    - src-tauri/target/
  policy: pull-push

# Android SDK/NDK 单独缓存（>6GB），仅 mobile job 挂载，避免拖累 linux/web 的 rust 缓存。
.cache_android: &cache_android
  key: "zzm-android-$TARGET-$CI_COMMIT_REF_SLUG"
  paths:
    - .cache/android-sdk/
  policy: pull-push

# Gradle 分发 + maven 依赖缓存（P1 #77 国内镜像修复后落盘，避免每次重下）。
# 仅 mobile job 挂载；与 android SDK 缓存同生命周期。
.cache_gradle: &cache_gradle
  key: "zzm-gradle-$TARGET-$CI_COMMIT_REF_SLUG"
  paths:
    - .cache/gradle/
    - .cache/gradle-dist/
    - .cache/npm/
  policy: pull-push"""


def build_jobs(cfg):
    tiers = cfg["tiers"]
    targets = [t for t in cfg["targets"] if t.get("enabled")]
    out = []
    A = out.append
    A("""# ============================================================
# 构建作业模板：按 {目标 × 档位} 实例化
# ------------------------------------------------------------
# 目标相关逻辑全部下沉到 scripts/build-target.sh（按 $TARGET 分派），
# 本模板只负责：选镜像 / 装环境 / 跑构建 / 收产物。
# ============================================================
.build_template:
  stage: build
  image: ${TARGET_IMAGE}
  cache: *cache_rust
  before_script:
    # 镜像可能没有 bash（如 alpine）：先用 POSIX sh 引导安装 bash，再跑 ci-setup.sh。
    # 否则 web 等 alpine 目标会在 `bash scripts/...` 处直接失败。
    - command -v bash >/dev/null 2>&1 || (command -v apk >/dev/null 2>&1 && apk add --no-cache bash >/dev/null 2>&1) || (command -v apt-get >/dev/null 2>&1 && (apt-get update -qq && apt-get install -y -qq bash) >/dev/null 2>&1)
    - bash scripts/ci-setup.sh
  script:
    - bash scripts/build-target.sh
  artifacts:
    name: "$TARGET-${TIER}-${CI_COMMIT_SHORT_SHA}"
    paths:
      - dist/
    reports:
      dotenv: dist/build.env
    expire_in: 1 week
    when: always
  allow_failure: false""")

    for tier in tiers:
        for t in targets:
            jid = "build_%s_%s" % (tier["key"], job_suffix(t["id"]))
            A("")
            A("# ---- %s / %s ----" % (t["id"], tier["key"]))
            A("%s:" % jid)
            A("  extends: .build_template")
            # host_cache 目标：用宿主 /cache 直挂替代 GitLab cache（见 ci-setup USE_HOST_CACHE）。
            #   cache:{} 覆盖模板继承的 cache:*cache_rust，使 GitLab 不再 tar/gzip 重目录（android 占 75%）。
            hc = t.get("host_cache")
            if hc:
                # host_cache：用宿主 /cache bind-mount 直挂替代 GitLab cache 的 tar/gzip 往返。
                # 关键：extends 对 cache 是「深合并」——子 job 写 `cache: {}` 不会清空模板继承的 paths
                #   （实测 pipeline #16 job180 仍 `Successfully extracted cache` 了 zzm-rust 缓存，约 47s）。
                # 必须显式写 paths: [] 把继承的 paths 覆盖为空，GitLab 才真正传输 0 文件（往返→0）。
                A("  cache:")
                A("    paths: []")
            # 移动端（Android）：SDK/NDK 首次下载 >6GB，给 3h 超时；并挂载独立的 android 缓存
            if t.get("kind") == "mobile":
                A("  timeout: 3h")
                if not hc:
                    A("  cache:")
                    A("    - *cache_rust")
                    A("    - *cache_android")
                    A("    - *cache_gradle")
            A("  variables:")
            A("    TARGET: \"%s\"" % t["id"])
            A("    ARCH: \"%s\"" % t["arch"])
            A("    OS_NAME: \"%s\"" % t["os"])
            A("    KIND: \"%s\"" % t["kind"])
            A("    FORMATS: \"%s\"" % ",".join(t.get("formats") or []))
            A("    CROSS: \"%s\"" % (t.get("cross") or ""))
            A("    TAURI_ARGS: \"%s\"" % (t.get("tauri_args") or ""))
            A("    TARGET_IMAGE: \"%s\"" % t.get("base", "ubuntu:22.04"))
            A("    PKG: \"%s\"" % t.get("pkg", "apt"))
            A("    APT_PKGS: \"%s\"" % " ".join(t.get("apt") or []))
            # web 是纯静态打包：不需要 Rust / Node（省掉无谓的
            # 工具链安装与缓存往返；alpine 上尤其明显）
            pure_static = t.get("kind") == "web"
            A("    NEED_RUST: \"%s\"" % ("no" if pure_static else "yes"))
            A("    NEED_NODE: \"%s\"" % ("no" if pure_static else "yes"))
            # RUSTUP_HOME 仅在「镜像不自带 Rust」时注入（见 variables_block 注释）：
            #   ① 自装目标（android/windows）：工具链落 .cache/rustup，随 cache 跨流水线复用；
            #   ② 镜像自带（linux, rust_in_image=true）：保持镜像 ENV /usr/local/rustup，
            #      否则镜像内 rustup shim 因找不到工具链而报 "no default toolchain"（job 104 实证）。
            #   ③ 纯静态目标（web）：不涉及 Rust，无需注入。
            if not pure_static and not t.get("rust_in_image"):
                A("    RUSTUP_HOME: \"$CI_PROJECT_DIR/.cache/rustup\"")
            A("    TIER: \"%s\"" % tier["key"])
            if hc:
                A("    USE_HOST_CACHE: \"1\"")
            A("    TIER_ENV: \"%s\"" % tier["env"])
            A("    PRODUCT: \"%s\"" % cfg["product"])
            A(tier_rules(tier))
    return "\n".join(out)


def verify_jobs(cfg):
    tiers = cfg["tiers"]
    targets = [t for t in cfg["targets"] if t.get("enabled")]
    out = []
    A = out.append
    A("""# ============================================================
# 验证阶段：制品完整性检查（质量门禁，不允许静默失败）
# ============================================================
.verify_template:
  stage: verify
  image: alpine:3.20
  before_script:
    - apk add --no-cache bash file unzip python3 >/dev/null 2>&1 || true
  script:
    - bash scripts/verify-target.sh
  allow_failure: false
  needs: []""")

    for tier in tiers:
        for t in targets:
            jid = "verify_%s_%s" % (tier["key"], job_suffix(t["id"]))
            A("")
            A("%s:" % jid)
            A("  extends: .verify_template")
            A("  variables:")
            A("    TARGET: \"%s\"" % t["id"])
            A("    ARCH: \"%s\"" % t["arch"])
            A("    OS_NAME: \"%s\"" % t["os"])
            A("    FORMATS: \"%s\"" % ",".join(t.get("formats") or []))
            A("    PRODUCT: \"%s\"" % cfg["product"])
            A("    TIER: \"%s\"" % tier["key"])
            A("  needs:")
            A("    - build_%s_%s" % (tier["key"], job_suffix(t["id"])))
            A(tier_rules(tier))
    return "\n".join(out)


def dual_engine_job(cfg):
    tiers = cfg["tiers"]
    out = []
    A = out.append
    A("""# ============================================================
# 双引擎一致性门禁：Python seal_core ↔ HTML 内嵌 JS
# ------------------------------------------------------------
# 这是本项目正确性的根本保障（app 发布的是 JS 引擎，Python 是 oracle）。
# 任何一侧改动导致分叉，这里必须红。
# ============================================================
.dual_engine_template:
  stage: verify
  image: python:3.12-alpine
  before_script:
    # Python 引擎 seal_core 顶层 import PIL + 渲染路径惰性 import numpy；JS 引擎自检需 node。
    # python:3.12-alpine 自带 python3 + pip（pip 随 python 镜像提供，免 apk 装 pip），
    # 只需补 nodejs（跑 test_engine.js / test_ui.js）与 Pillow/numpy（--break-system-packages 绕过外部托管限制）。
    - apk add --no-cache bash nodejs npm >/dev/null 2>&1 || true
    - python3 -m pip install --break-system-packages --quiet pillow numpy >/dev/null 2>&1 || true
  script:
    - |
      set -e
      echo ">>> 双引擎一致性检查 (tier=${TIER})"
      echo "--- 1) JS 引擎自检 ---"
      node test_engine.js
      echo "--- 2) 控制台 UI 链路 ---"
      node test_ui.js
      echo "--- 3) Python↔JS 同 spec 渲染对拍 ---"
      python3 scripts/dual_engine_check.py
      echo "DUAL-ENGINE CONSISTENCY PASSED"
  allow_failure: false
  needs: []""")
    for tier in tiers:
        A("")
        A("dual_engine_%s:" % tier["key"])
        A("  extends: .dual_engine_template")
        A("  variables:")
        A("    TIER: \"%s\"" % tier["key"])
        A(tier_rules(tier))
    return "\n".join(out)


def deploy_jobs(cfg):
    tiers = cfg["tiers"]
    targets = [t for t in cfg["targets"] if t.get("enabled")]
    out = []
    A = out.append
    A("""# ============================================================
# 部署阶段：产物入 GitLab Generic Package Registry（持久化）
# ------------------------------------------------------------
# 注：GitLab 19.2 已知问题 —— deploy 阶段 job 带 environment 会导致校验失败，
#     故本项目统一不在 deploy job 上使用 environment 关键字。
# ============================================================
.deploy_template:
  stage: deploy
  image: curlimages/curl:latest
  before_script: []
  script:
    - sh scripts/deploy-target.sh
  allow_failure: false""")
    for tier in tiers:
        for t in targets:
            jid = "deploy_to_%s_%s" % (tier["key"], job_suffix(t["id"]))
            A("")
            A("%s:" % jid)
            A("  extends: .deploy_template")
            A("  variables:")
            A("    TARGET: \"%s\"" % t["id"])
            A("    ARCH: \"%s\"" % t["arch"])
            A("    PRODUCT: \"%s\"" % cfg["product"])
            A("    TIER: \"%s\"" % tier["key"])
            A("    TIER_ENV: \"%s\"" % tier["env"])
            A("  needs:")
            A("    - build_%s_%s" % (tier["key"], job_suffix(t["id"])))
            A("    - verify_%s_%s" % (tier["key"], job_suffix(t["id"])))
            A(tier_rules(tier))
    return "\n".join(out)


def release_job(cfg):
    rel = [t for t in cfg["tiers"] if t.get("release")]
    if not rel:
        return ""
    t = rel[0]
    return """# ============================================================
# 发布阶段：tag 触发 → 创建 GitLab Release
# ------------------------------------------------------------
# 产物已由 prod 档的 build/verify/deploy 作业在 tag 流水线中产出并入库
# （见 tier_rules：release 档接受 $CI_COMMIT_TAG 触发）。
# 本作业只负责打 Release 标记，资产通过项目 Packages 页面获取。
# ============================================================
release_%(key)s:
  stage: release
  image: registry.gitlab.com/gitlab-org/release-cli:latest
  script:
    - echo "创建 Release $CI_COMMIT_TAG"
  release:
    tag_name: "$CI_COMMIT_TAG"
    name: "ZM 印章生成器 $CI_COMMIT_TAG"
    description: "ZM 印章生成器 $CI_COMMIT_TAG —— 制品见项目 Packages（%(product)s-linux / %(product)s-web）。"
  rules:
    - if: $CI_COMMIT_TAG""" % {"key": t["key"], "product": cfg["product"]}


def main():
    cfg = load_cfg()
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    parts = [
        header(cfg, ts),
        stage_block(),
        workflow_block(),
        variables_block(cfg),
        default_block(),
        cache_block(),
        build_jobs(cfg),
        verify_jobs(cfg),
        dual_engine_job(cfg),
        deploy_jobs(cfg),
        release_job(cfg),
        "",
    ]
    text = "\n\n".join(p for p in parts if p)
    text = text.rstrip("\n") + "\n"

    # 自校验：生成的必须是合法 YAML
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError as e:
        sys.exit("生成物 YAML 非法：%s" % e)

    enabled = [t for t in cfg["targets"] if t.get("enabled")]
    n_tiers = len(cfg["tiers"])
    n_release = len([t for t in cfg["tiers"] if t.get("release")])
    expect_jobs = n_tiers * len(enabled) * 3 + n_tiers + n_release

    # 注意：build/verify/deploy job 通过 extends 继承 stage，自身并不声明 stage，
    # 故不能用 v.get("stage") 判定；改为「非保留顶层键 + 非模板(. 开头) + 值为 dict」。
    RESERVED = {"stages", "variables", "workflow", "default", "include", "cache", "spec"}
    real_jobs = [k for k, v in doc.items()
                 if isinstance(v, dict) and not k.startswith(".") and k not in RESERVED]
    assert len(real_jobs) == expect_jobs, \
        "job 数不符：期望 %d，实得 %d（%s）" % (expect_jobs, len(real_jobs), real_jobs)

    # 额外校验：每个 job 解析出的 stage 必须合法
    valid_stages = set(doc["stages"])
    for k in real_jobs:
        st = doc[k].get("stage") or doc.get(doc[k].get("extends", ""), {}).get("stage")
        assert st in valid_stages, "job %s 的 stage 非法：%s" % (k, st)

    with io.open(OUT_PATH, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)

    print("已生成 %s" % os.path.relpath(OUT_PATH, ROOT))
    print("  启用目标：%s" % "、".join(t["id"] for t in enabled))
    print("  档位：%s" % "、".join(t["key"] for t in cfg["tiers"]))
    print("  作业数：%d（build/verify/deploy × %d 目标 × %d 档位 + %d dual_engine + %d release）"
          % (expect_jobs, len(enabled), n_tiers, n_tiers, n_release))


if __name__ == "__main__":
    main()
