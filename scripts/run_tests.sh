#!/bin/bash
#
# 情报周报系统 - 测试运行脚本
#
# 用法:
#   ./scripts/run_tests.sh              # 运行所有测试
#   ./scripts/run_tests.sh unit         # 仅运行单元测试
#   ./scripts/run_tests.sh integration  # 仅运行集成测试
#   ./scripts/run_tests.sh e2e          # 仅运行端到端测试
#   ./scripts/run_tests.sh coverage     # 生成覆盖率报告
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

# 测试类型
TEST_TYPE=${1:-all}

# 并行进程数
PARALLEL=${PARALLEL:-auto}

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}  情报周报系统 - 测试运行脚本${NC}"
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

# 检查pytest
echo -e "${BLUE}检查pytest...${NC}"
if ! $PYTHON -m pytest --version &> /dev/null; then
    echo -e "${RED}错误: pytest未安装${NC}"
    echo "请运行: pip install pytest pytest-asyncio pytest-cov pytest-xdist"
    exit 1
fi
echo -e "${GREEN}✓ pytest已安装${NC}"

# 设置Python路径
export PYTHONPATH="$PROJECT_ROOT:$PYTHONPATH"

# 创建测试输出目录
mkdir -p "$PROJECT_ROOT/test-results"
mkdir -p "$PROJECT_ROOT/htmlcov"

# 运行测试的函数
run_unit_tests() {
    echo ""
    echo -e "${BLUE}----------------------------------------${NC}"
    echo -e "${BLUE}运行单元测试...${NC}"
    echo -e "${BLUE}----------------------------------------${NC}"

    $PYTHON -m pytest tests/unit \
        -v \
        --tb=short \
        --strict-markers \
        -m "unit" \
        --color=yes \
        -ra \
        --junitxml="$PROJECT_ROOT/test-results/unit.xml" \
        2>&1 | tee "$PROJECT_ROOT/test-results/unit.log"

    return ${PIPESTATUS[0]}
}

run_integration_tests() {
    echo ""
    echo -e "${BLUE}----------------------------------------${NC}"
    echo -e "${BLUE}运行集成测试...${NC}"
    echo -e "${BLUE}----------------------------------------${NC}"

    $PYTHON -m pytest tests/integration \
        -v \
        --tb=short \
        --strict-markers \
        -m "integration" \
        --color=yes \
        -ra \
        --junitxml="$PROJECT_ROOT/test-results/integration.xml" \
        2>&1 | tee "$PROJECT_ROOT/test-results/integration.log"

    return ${PIPESTATUS[0]}
}

run_e2e_tests() {
    echo ""
    echo -e "${BLUE}----------------------------------------${NC}"
    echo -e "${BLUE}运行端到端测试...${NC}"
    echo -e "${BLUE}----------------------------------------${NC}"

    $PYTHON -m pytest tests/e2e \
        -v \
        --tb=short \
        --strict-markers \
        -m "e2e" \
        --color=yes \
        -ra \
        --junitxml="$PROJECT_ROOT/test-results/e2e.xml" \
        2>&1 | tee "$PROJECT_ROOT/test-results/e2e.log"

    return ${PIPESTATUS[0]}
}

run_all_tests() {
    echo ""
    echo -e "${BLUE}----------------------------------------${NC}"
    echo -e "${BLUE}运行所有测试...${NC}"
    echo -e "${BLUE}----------------------------------------${NC}"

    local parallel_args=""
    if [ "$PARALLEL" != "1" ] && [ "$PARALLEL" != "no" ]; then
        parallel_args="-n auto"
        echo -e "${YELLOW}使用并行测试模式${NC}"
    fi

    $PYTHON -m pytest tests/ \
        -v \
        --tb=short \
        --strict-markers \
        $parallel_args \
        --color=yes \
        -ra \
        --junitxml="$PROJECT_ROOT/test-results/all.xml" \
        2>&1 | tee "$PROJECT_ROOT/test-results/all.log"

    return ${PIPESTATUS[0]}
}

run_coverage() {
    echo ""
    echo -e "${BLUE}----------------------------------------${NC}"
    echo -e "${BLUE}运行测试并生成覆盖率报告...${NC}"
    echo -e "${BLUE}----------------------------------------${NC}"

    $PYTHON -m pytest tests/ \
        -v \
        --tb=short \
        --strict-markers \
        --cov=src \
        --cov-branch \
        --cov-report=term-missing \
        --cov-report=html:"$PROJECT_ROOT/htmlcov" \
        --cov-report=xml:"$PROJECT_ROOT/coverage.xml" \
        --color=yes \
        -ra \
        2>&1 | tee "$PROJECT_ROOT/test-results/coverage.log"

    local exit_code=${PIPESTATUS[0]}

    echo ""
    echo -e "${BLUE}----------------------------------------${NC}"
    echo -e "${BLUE}覆盖率报告已生成:${NC}"
    echo -e "  HTML: file://$PROJECT_ROOT/htmlcov/index.html"
    echo -e "  XML:  $PROJECT_ROOT/coverage.xml"
    echo -e "${BLUE}----------------------------------------${NC}"

    return $exit_code
}

# 根据参数执行相应的测试
case $TEST_TYPE in
    unit|u)
        run_unit_tests
        EXIT_CODE=$?
        ;;
    integration|i)
        run_integration_tests
        EXIT_CODE=$?
        ;;
    e2e)
        run_e2e_tests
        EXIT_CODE=$?
        ;;
    coverage|c)
        run_coverage
        EXIT_CODE=$?
        ;;
    all|a|*)
        run_all_tests
        EXIT_CODE=$?
        ;;
esac

# 输出结果摘要
echo ""
echo -e "${BLUE}========================================${NC}"
if [ $EXIT_CODE -eq 0 ]; then
    echo -e "${GREEN}✓ 所有测试通过!${NC}"
else
    echo -e "${RED}✗ 部分测试失败 (退出码: $EXIT_CODE)${NC}"
fi
echo -e "${BLUE}========================================${NC}"

# 输出测试报告位置
echo ""
echo -e "${BLUE}测试报告位置:${NC}"
echo "  日志: $PROJECT_ROOT/test-results/"
if [ -f "$PROJECT_ROOT/htmlcov/index.html" ]; then
    echo "  覆盖率: file://$PROJECT_ROOT/htmlcov/index.html"
fi

exit $EXIT_CODE
