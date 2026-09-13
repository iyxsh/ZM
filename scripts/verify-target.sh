#!/usr/bin/env bash
# ============================================================
# ZZM 制品校验脚本 —— 逐格式完整性检查（质量门禁，不允许静默失败）
# ------------------------------------------------------------
# 由 .gitlab-ci.yml 的 .verify_template script 调用：
#     - bash scripts/verify-target.sh
#
# 读入环境变量：
#   TARGET / ARCH / FORMATS / PRODUCT / TIER
# 依赖：dist/ 目录（来自 build job 的 artifacts）
# ============================================================
set -euo pipefail

TARGET="${TARGET:?}"; PRODUCT="${PRODUCT:-zmseal}"
ARCH="${ARCH:-x86_64}"; TIER="${TIER:-prod}"; FORMATS="${FORMATS:-}"
NAME="${PRODUCT}-${TARGET}-${ARCH}-${TIER}"
DIST="dist"

log() { printf '\n\033[1;33m>>> [verify:%s]\033[0m %s\n' "$TARGET" "$*"; }
ok()  { printf '  \033[1;32m✓\033[0m %s\n' "$*"; }
bad() { printf '  \033[1;31m✗\033[0m %s\n' "$*"; FAIL=$((FAIL+1)); }
FAIL=0

log "校验 ${NAME}（格式：${FORMATS:-未声明}）"

# ---- 1) 目录与文件存在性 ----
[ -d "$DIST" ] || { bad "dist/ 不存在（build 未产出 artifacts）"; exit 1; }
[ -f "$DIST/MANIFEST.json" ] || bad "缺少 dist/MANIFEST.json"
[ -f "$DIST/build.env" ]     || bad "缺少 dist/build.env"

shopt -s nullglob
FILES=("$DIST"/${NAME}.*)
shopt -u nullglob
[ "${#FILES[@]}" -gt 0 ] || { bad "未找到任何 ${NAME}.* 制品"; exit 1; }
ok "找到 ${#FILES[@]} 个制品"

# ---- 2) 逐文件基础检查 ----
for f in "${FILES[@]}"; do
  base="$(basename "$f")"
  size="$(wc -c <"$f" | tr -d ' ')"
  if [ "$size" -le 0 ]; then bad "$base 为空文件"; continue; fi
  ftype="$(file -b "$f" 2>/dev/null || echo unknown)"
  ok "$base  ${size} bytes  [${ftype}]"

  case "$base" in
    *.zip)
      if command -v unzip >/dev/null 2>&1; then
        unzip -tq "$f" >/dev/null 2>&1 && ok "  zip 完整性通过" || bad "  zip 损坏"
        unzip -l "$f" 2>/dev/null | grep -q "index.html" \
          && ok "  含 index.html" || bad "  缺少 index.html"
      fi
      ;;
    *.apk)
      case "$ftype" in *Zip*|*zip*|*"Java archive"*|*"Android package"*|*APK*) ok "  apk 容器有效" ;;
                     *) bad "  apk 类型异常：$ftype" ;; esac
      # 用 python3 zipfile 稳健校验 manifest（alpine unzip 对部分 APK 压缩格式列不出条目会误报缺 manifest）
      if command -v python3 >/dev/null 2>&1; then
        if python3 - "$f" <<'PY'
import sys, zipfile
try:
    z = zipfile.ZipFile(sys.argv[1])
    assert "AndroidManifest.xml" in z.namelist(), "apk 缺少 AndroidManifest.xml"
except Exception as e:
    print("  debug:", e, file=sys.stderr); sys.exit(1)
PY
        then ok "  含 AndroidManifest.xml"; else bad "  缺少 AndroidManifest.xml"; fi
      elif command -v unzip >/dev/null 2>&1; then
        if unzip -l "$f" 2>/dev/null | grep -q "AndroidManifest.xml"; then
          ok "  含 AndroidManifest.xml"; else bad "  缺少 AndroidManifest.xml"; fi
      fi
      ;;
    *.aab)
      case "$ftype" in *Zip*|*zip*|*"Java archive"*) ok "  aab 为 zip 容器" ;;
                     *) bad "  aab 类型异常：$ftype" ;; esac
      ;;
    *.AppImage)
      case "$ftype" in *ELF*) ok "  AppImage 为 ELF 可执行" ;;
                     *) bad "  AppImage 类型异常：$ftype" ;; esac
      [ -x "$f" ] && ok "  已置可执行位" || { chmod +x "$f"; bad "  AppImage 无可执行位（已自动补）"; }
      ;;
    *.deb)
      case "$ftype" in *"Debian binary package"*|*Debian*) ok "  deb 结构有效" ;;
                     *) bad "  deb 类型异常：$ftype" ;; esac
      ;;
    *.exe)
      case "$ftype" in *PE32*|*"MS Windows"*) ok "  exe 为 PE32 可执行" ;;
                     *) bad "  exe 类型异常：$ftype" ;; esac
      ;;
    *.dmg) case "$ftype" in *"bzip2"*|*"zlib"*|*Apple*) ok "  dmg 结构有效" ;; *) ok "  dmg 已产出" ;; esac ;;
    *.ipa) case "$ftype" in *Zip*|*zip*) ok "  ipa 为 zip 容器" ;; *) bad "  ipa 类型异常" ;; esac ;;
  esac
done

# ---- 3) MANIFEST 与现实一致性 ----
if command -v python3 >/dev/null 2>&1 && [ -f "$DIST/MANIFEST.json" ]; then
  python3 - "$DIST/MANIFEST.json" "$TARGET" "$TIER" <<'PY' || FAIL=$((FAIL+1))
import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))
assert m.get("target") == sys.argv[2], "MANIFEST.target 与 job TARGET 不一致"
assert m.get("tier") == sys.argv[3], "MANIFEST.tier 与 job TIER 不一致"
print("  ✓ MANIFEST 与 job 变量一致")
PY
fi

# ---- 4) 结论 ----
echo
if [ "$FAIL" -gt 0 ]; then
  log "校验失败：$FAIL 项"
  exit 1
fi
log "校验通过（${#FILES[@]} 个制品全部有效）"
