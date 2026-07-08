#!/usr/bin/env bash
# ============================================================
#  Linux/Mac 一键启动脚本
#  用法: ./start.sh  或  ./start.sh --mode llm
# ============================================================
set -e

echo ""
echo "============================================"
echo "  0110 客服回复幻觉检测 - Linux/Mac 启动器"
echo "============================================"
echo ""

# 查找 python3 或 python
if command -v python3 >/dev/null 2>&1; then
    PY=python3
elif command -v python >/dev/null 2>&1; then
    PY=python
else
    echo "[X] 未找到 python，请先安装 Python 3.6+"
    exit 1
fi

# 脚本所在目录
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# 转发给 run.py
$PY "$DIR/run.py" "$@"
