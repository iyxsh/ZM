# -*- coding: utf-8 -*-
"""整理当前项目并按历史版本提交到 Git 本地仓库。"""

import os
import subprocess
import re

ROOT = os.getcwd()

def run(cmd):
    print(f"$ {cmd}")
    result = subprocess.run(cmd, shell=True, cwd=ROOT, text=True, capture_output=True)
    if result.returncode != 0:
        print("STDOUT:", result.stdout)
        print("STDERR:", result.stderr)
        raise RuntimeError(f"Command failed: {cmd}")
    return result.stdout.strip()

# 确保 git 已初始化
if not os.path.exists(os.path.join(ROOT, ".git")):
    run("git init")

# 收集文件
all_files = []
for dirpath, dirnames, filenames in os.walk(ROOT):
    # 跳过 .git 和 ignored 目录
    dirnames[:] = [d for d in dirnames if d != ".git"]
    for f in filenames:
        rel = os.path.relpath(os.path.join(dirpath, f), ROOT)
        # 忽略 .git 内容
        if rel.startswith(".git" + os.sep) or rel == ".git":
            continue
        all_files.append(rel)

# 分类
version_scripts = {}
version_folders = {}
other_files = []

for rel in all_files:
    # extract_seals_vN.py
    m = re.match(r"extract_seals_v(\d+)\.py$", os.path.basename(rel))
    if m:
        v = int(m.group(1))
        version_scripts.setdefault(v, []).append(rel)
        continue
    # seals_vN/ folder
    m = re.match(r"seals_v(\d+)", rel.split(os.sep)[0])
    if m:
        v = int(m.group(1))
        version_folders.setdefault(v, []).append(rel)
        continue
    other_files.append(rel)

print(f"Versions found: {sorted(set(version_scripts) | set(version_folders))}")
print(f"Other files: {len(other_files)}")

# 配置 git 用户（若未设置）
try:
    run("git config user.email")
except RuntimeError:
    run('git config user.email "seal-project@example.com"')
try:
    run("git config user.name")
except RuntimeError:
    run('git config user.name "Seal Project"')

# 初始提交：非版本特定文件
run("git add .gitignore README.md")
for f in other_files:
    # 跳过被 .gitignore 忽略的文件
    result = subprocess.run(f'git check-ignore -q "{f}"', shell=True, cwd=ROOT)
    if result.returncode == 0:
        continue
    run(f'git add "{f}"')

try:
    run('git commit -m "init: project setup with source image, early prototypes and analysis scripts"')
except RuntimeError:
    print("Initial commit may be empty or already exists, continuing...")

# 按版本顺序提交
for v in sorted(set(version_scripts) | set(version_folders)):
    files = version_scripts.get(v, []) + version_folders.get(v, [])
    if not files:
        continue
    for f in files:
        result = subprocess.run(f'git check-ignore -q "{f}"', shell=True, cwd=ROOT)
        if result.returncode == 0:
            continue
        run(f'git add "{f}"')
    msg = f"v{v}: seal generation version {v}"
    try:
        run(f'git commit -m "{msg}"')
    except RuntimeError:
        print(f"Commit v{v} skipped (no changes)")

print("\nGit history:")
print(run("git log --oneline"))
