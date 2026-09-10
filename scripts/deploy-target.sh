#!/usr/bin/env sh
# ============================================================
# ZZM 部署脚本 —— 产物入 GitLab Generic Package Registry
# ------------------------------------------------------------
# 由 .gitlab-ci.yml 的 .deploy_template script 调用（镜像 curlimages/curl）：
#     - bash scripts/deploy-target.sh
#
# 读入环境变量：
#   TARGET / ARCH / TIER / PRODUCT
#   CI_API_V4_URL / CI_PROJECT_ID / CI_JOB_TOKEN（GitLab 预置）
#   CI_COMMIT_TAG / CI_COMMIT_SHORT_SHA（版本号来源）
#
# 上传地址：${CI_API_V4_URL}/projects/:id/packages/generic/<pkg>/<ver>/<file>
#   pkg = ${PRODUCT}-${TARGET}    例：zmseal-linux
#   ver = tag（去 v 前缀）或 ${TIER}-${CI_COMMIT_SHORT_SHA}
#
# 注：本项目 deploy job 不使用 environment 关键字（GitLab 19.2 已知限制）。
# ============================================================
set -eu

TARGET="${TARGET:?}"; PRODUCT="${PRODUCT:-zmseal}"
ARCH="${ARCH:-x86_64}"; TIER="${TIER:-prod}"
DIST="dist"
PKG="${PRODUCT}-${TARGET}"

if [ -n "${CI_COMMIT_TAG:-}" ]; then
  VER="${CI_COMMIT_TAG#v}"
else
  VER="${TIER}-${CI_COMMIT_SHORT_SHA:-$(date +%Y%m%d%H%M%S)}"
fi

API="${CI_API_V4_URL:?}/projects/${CI_PROJECT_ID:?}/packages/generic/${PKG}/${VER}"

printf '\n\033[1;34m>>> [deploy:%s]\033[0m 包=%s 版本=%s\n' "$TARGET" "$PKG" "$VER"

[ -d "$DIST" ] || { echo "dist/ 不存在 —— 无产物可部署"; exit 0; }

COUNT=0
for f in "$DIST"/*; do
  [ -f "$f" ] || continue
  base="$(basename "$f")"
  case "$base" in
    build.env|MANIFEST.json) continue ;;
  esac
  echo "  -> 上传 ${base}"
  # 重试 3 次（本地 registry 偶发抖动）
  i=1
  while [ "$i" -le 3 ]; do
    if curl --fail --silent --show-error --retry 2 \
        --header "JOB-TOKEN: ${CI_JOB_TOKEN:?}" \
        --upload-file "$f" "${API}/${base}"; then
      echo "     ✓ ${API}/${base}"
      COUNT=$((COUNT+1)); break
    fi
    echo "     第 ${i} 次上传失败，重试…"; i=$((i+1)); sleep 2
  done
  [ "$i" -le 3 ] || { echo "     ✗ ${base} 上传失败"; exit 1; }
done

echo "\033[1;32m>>> 部署完成：${COUNT} 个产物\033[0m"
echo "    包地址：${CI_PROJECT_URL:--}/-/packages"
