#!/bin/bash
#
# 情报周报系统 - 代码检查脚本
#
# 用法:
#   ./scripts/lint.sh              # 运行所有检查
#   ./scripts/lint.sh black        # 仅运行black
#   ./scripts/lint.sh ruff         # 仅运行ruff
#   ./scripts/lint.sh mypy         # 仅运行mypy
#   ./scripts/lint.sh fix          # 自动修复问题
#

set -e

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# 项目根目录
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

# 默认Python解释器
PYTHON=${PYTHON:-python3}

# 检查类型
CHECK_TYPE=${1:-all}

# 是否自动修复
AUTO_FIX=false
if [ "$CHECK_TYPE" == "fix" ]; then
    AUTO_FIX=true
    CHECK_TYPE="all"
fi

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}  情报周报系统 - 代码检查脚本${NC}"
echo -e "${BLUE}========================================${NC}"
echo ""

# 检查Python环境
echo -e "${BLUE}检查Python环境...${NC}"
if ! command -v $PYTHON &> /dev/null; then
    echo -e "${RED}错误: Python未找到${NC}"
    exit 1
fi
PYTHON_VERSION=$($PYTHON --version 2>&1)
echo -e "${GREEN}✓ Python版本: $PYTHON_VERSION${NC}"

# 检查工具是否安装
check_tool() {
    local tool=$1
    local package=$2
    if ! $PYTHON -m $tool --version &> /dev/null; then
        echo -e "${RED}错误: $tool 未安装${NC}"
        echo "请运行: pip install $package"
        return 1
    fi
    echo -e "${GREEN}✓ $tool 已安装${NC}"
    return 0
}

# 要检查的文件和目录
SRC_DIRS="src tests"

# 运行Black
run_black() {
    echo ""
    echo -e "${BLUE}----------------------------------------${NC}"
    echo -e "${BLUE}运行 Black 代码格式化检查...${NC}"
    echo -e "${BLUE}----------------------------------------${NC}"

    if ! check_tool black black; then
        return 1
    fi

    if [ "$AUTO_FIX" = true ]; then
        echo -e "${YELLOW}自动格式化代码...${NC}"
        $PYTHON -m black $SRC_DIRS --line-length 100
    else
        $PYTHON -m black $SRC_DIRS --line-length 100 --check --diff
    fi

    return $?
}

# 运行isort
run_isort() {
    echo ""
    echo -e "${BLUE}----------------------------------------${NC}"
    echo -e "${BLUE}运行 isort 导入排序检查...${NC}"
    echo -e "${BLUE}----------------------------------------${NC}"

    if ! check_tool isort isort; then
        return 1
    fi

    if [ "$AUTO_FIX" = true ]; then
        echo -e "${YELLOW}自动排序导入...${NC}"
        $PYTHON -m isort $SRC_DIRS --profile black
    else
        $PYTHON -m isort $SRC_DIRS --profile black --check-only --diff
    fi

    return $?
}

# 运行Ruff
run_ruff() {
    echo ""
    echo -e "${BLUE}----------------------------------------${NC}"
    echo -e "${BLUE}运行 Ruff 代码检查...${NC}"
    echo -e "${BLUE}----------------------------------------${NC}"

    if ! check_tool ruff ruff; then
        return 1
    fi

    if [ "$AUTO_FIX" = true ]; then
        echo -e "${YELLOW}自动修复问题...${NC}"
        $PYTHON -m ruff check $SRC_DIRS --fix
    else
        $PYTHON -m ruff check $SRC_DIRS
    fi

    return $?
}

# 运行mypy
run_mypy() {
    echo ""
    echo -e "${BLUE}----------------------------------------${NC}"
    echo -e "${BLUE}运行 mypy 类型检查...${NC}"
    echo -e "${BLUE}----------------------------------------${NC}"

    if ! check_tool mypy mypy; then
        return 1
    fi

    $PYTHON -m mypy src --ignore-missing-imports --show-error-codes

    return $?
}

# 运行Bandit安全扫描
run_bandit() {
    echo ""
    echo -e "${BLUE}----------------------------------------${NC}"
    echo -e "${BLUE}运行 Bandit 安全扫描...${NC}"
    echo -e "${BLUE}----------------------------------------${NC}"

    if ! check_tool bandit bandit; then
        return 1
    fi

    $PYTHON -m bandit -r src -f json -o "$PROJECT_ROOT/bandit-report.json" || true
    $PYTHON -m bandit -r src -ll

    return 0
}

# 运行所有检查
run_all_checks() {
    local EXIT_CODE=0

    run_black || EXIT_CODE=1
    run_isort || EXIT_CODE=1
    run_ruff || EXIT_CODE=1
    run_mypy || EXIT_CODE=1

    return $EXIT_CODE
}

# 根据参数执行相应的检查
case $CHECK_TYPE in
    black|b)
        run_black
        EXIT_CODE=$?
        ;;
    isort|i)
        run_isort
        EXIT_CODE=$?
        ;;
    ruff|r)
        run_ruff
        EXIT_CODE=$?
        ;;
    mypy|m)
        run_mypy
        EXIT_CODE=$?
        ;;
    bandit|s)
        run_bandit
        EXIT_CODE=$?
        ;;
    all|a|*)
        run_all_checks
        EXIT_CODE=$?
        ;;
esac

# 输出结果摘要
echo ""
echo -e "${BLUE}========================================${NC}"
if [ $EXIT_CODE -eq 0 ]; then
    echo -e "${GREEN}✓ 所有检查通过!${NC}"
else
    echo -e "${RED}✗ 部分检查失败${NC}"
    if [ "$AUTO_FIX" = false ]; then
        echo -e "${YELLOW}提示: 运行 './scripts/lint.sh fix' 自动修复部分问题${NC}"
    fi
fi
echo -e "${BLUE}========================================${NC}"

exit $EXIT_CODE
