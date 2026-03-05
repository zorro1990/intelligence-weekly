#!/bin/bash
#
# 安全扫描脚本 - 情报周报系统
# 运行 Bandit, Safety, pip-audit 等安全扫描工具
#
# 使用方法:
#   ./scripts/security-check.sh          # 运行所有扫描
#   ./scripts/security-check.sh bandit   # 仅运行 Bandit
#   ./scripts/security-check.sh safety   # 仅运行 Safety
#   ./scripts/security-check.sh audit    # 仅运行 pip-audit
#

set -e

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# 配置
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
REPORTS_DIR="$PROJECT_ROOT/security-reports"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
EXIT_CODE=0

# 创建报告目录
mkdir -p "$REPORTS_DIR"

# 日志函数
log_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

log_success() {
    echo -e "${GREEN}[PASS]${NC} $1"
}

log_warning() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

log_error() {
    echo -e "${RED}[FAIL]${NC} $1"
}

# 检查命令是否存在
check_command() {
    if ! command -v "$1" &> /dev/null; then
        return 1
    fi
    return 0
}

# 安装依赖工具
install_tools() {
    log_info "Installing security scanning tools..."

    # 检测可用的 pip 命令
    if command -v pip3 &> /dev/null; then
        PIP_CMD="pip3"
    elif command -v python3 &> /dev/null; then
        PIP_CMD="python3 -m pip"
    elif command -v python &> /dev/null; then
        PIP_CMD="python -m pip"
    else
        log_error "Cannot find pip or python. Please install Python 3."
        exit 1
    fi

    $PIP_CMD install --quiet --upgrade pip

    if ! check_command bandit; then
        log_info "Installing bandit..."
        $PIP_CMD install --quiet 'bandit>=1.7.0'
    fi

    if ! check_command safety; then
        log_info "Installing safety..."
        $PIP_CMD install --quiet 'safety>=2.3.0'
    fi

    if ! check_command pip-audit; then
        log_info "Installing pip-audit..."
        $PIP_CMD install --quiet 'pip-audit>=2.4.0'
    fi

    log_success "Security tools installed"
}

# 运行 Bandit 扫描
run_bandit() {
    log_info "Running Bandit security scan..."

    local report_file="$REPORTS_DIR/bandit-report-${TIMESTAMP}.json"
    local txt_report="$REPORTS_DIR/bandit-report-${TIMESTAMP}.txt"

    # 检查源代码目录
    if [ ! -d "$PROJECT_ROOT/src" ]; then
        log_warning "Source directory 'src' not found, scanning current directory..."
        SRC_DIR="$PROJECT_ROOT"
    else
        SRC_DIR="$PROJECT_ROOT/src"
    fi

    # 运行 Bandit
    if bandit -r "$SRC_DIR" \
        -ll \
        -ii \
        -f json \
        -o "$report_file" \
        --exit-zero 2>/dev/null; then
        log_success "Bandit scan completed"
    else
        log_error "Bandit scan failed"
        return 1
    fi

    # 生成文本报告
    bandit -r "$SRC_DIR" -ll -ii -f txt -o "$txt_report" --exit-zero 2>/dev/null || true

    # 分析结果
    if [ -f "$report_file" ]; then
        local high_severity=$(cat "$report_file" | python3 -c "import json,sys; data=json.load(sys.stdin); print(len([r for r in data.get('results',[]) if r.get('issue_severity') in ['HIGH','CRITICAL']]))" 2>/dev/null || echo "0")
        local medium_severity=$(cat "$report_file" | python3 -c "import json,sys; data=json.load(sys.stdin); print(len([r for r in data.get('results',[]) if r.get('issue_severity') == 'MEDIUM']))" 2>/dev/null || echo "0")
        local low_severity=$(cat "$report_file" | python3 -c "import json,sys; data=json.load(sys.stdin); print(len([r for r in data.get('results',[]) if r.get('issue_severity') == 'LOW']))" 2>/dev/null || echo "0")

        echo "  - High/Critical: $high_severity"
        echo "  - Medium: $medium_severity"
        echo "  - Low: $low_severity"
        echo "  - Report: $report_file"

        if [ "$high_severity" -gt 0 ]; then
            log_error "Found $high_severity high/critical severity issues!"
            return 1
        elif [ "$medium_severity" -gt 0 ]; then
            log_warning "Found $medium_severity medium severity issues"
        else
            log_success "No high severity issues found"
        fi
    fi

    return 0
}

# 运行 Safety 扫描
run_safety() {
    log_info "Running Safety dependency check..."

    local report_file="$REPORTS_DIR/safety-report-${TIMESTAMP}.json"
    local txt_report="$REPORTS_DIR/safety-report-${TIMESTAMP}.txt"

    # 检查 requirements.txt
    if [ ! -f "$PROJECT_ROOT/requirements.txt" ]; then
        log_warning "requirements.txt not found, skipping Safety scan"
        return 0
    fi

    # 运行 Safety
    if safety check \
        --full-report \
        --file "$PROJECT_ROOT/requirements.txt" \
        --json \
        --output "$report_file" \
        --continue-on-error 2>/dev/null; then
        log_success "Safety scan completed"
    else
        log_warning "Safety scan found issues or encountered errors"
    fi

    # 生成文本报告
    safety check \
        --full-report \
        --file "$PROJECT_ROOT/requirements.txt" \
        --output "$txt_report" \
        --continue-on-error 2>/dev/null || true

    echo "  - Report: $report_file"

    return 0
}

# 运行 pip-audit 扫描
run_pip_audit() {
    log_info "Running pip-audit dependency audit..."

    local report_file="$REPORTS_DIR/pip-audit-report-${TIMESTAMP}.json"

    # 检查 requirements 文件
    local req_args=""
    if [ -f "$PROJECT_ROOT/requirements.txt" ]; then
        req_args="--requirement $PROJECT_ROOT/requirements.txt"
    fi
    if [ -f "$PROJECT_ROOT/requirements-dev.txt" ]; then
        req_args="$req_args --requirement $PROJECT_ROOT/requirements-dev.txt"
    fi

    if [ -z "$req_args" ]; then
        log_warning "No requirements files found, skipping pip-audit"
        return 0
    fi

    # 运行 pip-audit
    if pip-audit $req_args \
        --format=json \
        --output="$report_file" \
        --desc 2>/dev/null; then
        log_success "pip-audit completed"
    else
        log_warning "pip-audit found vulnerabilities or encountered errors"
    fi

    # 分析结果
    if [ -f "$report_file" ]; then
        local vuln_count=$(cat "$report_file" | python3 -c "import json,sys; data=json.load(sys.stdin); print(len(data.get('vulnerabilities',[])))" 2>/dev/null || echo "0")

        echo "  - Vulnerabilities found: $vuln_count"
        echo "  - Report: $report_file"

        if [ "$vuln_count" -gt 0 ]; then
            log_warning "Found $vuln_count vulnerabilities in dependencies"
            cat "$report_file" | python3 -c "import json,sys; data=json.load(sys.stdin); [print(f\"    - {v['name']} {v['version']}: {v['vulns'][0]['id']}\") for v in data.get('vulnerabilities',[])]" 2>/dev/null || true
        else
            log_success "No known vulnerabilities found"
        fi
    fi

    return 0
}

# 生成综合报告
generate_summary() {
    log_info "Generating security summary report..."

    local summary_file="$REPORTS_DIR/security-summary-${TIMESTAMP}.md"

    cat > "$summary_file" << EOF
# Security Scan Summary

**Project**: 情报周报系统
**Scan Date**: $(date '+%Y-%m-%d %H:%M:%S')
**Reports Directory**: $REPORTS_DIR

## Scan Results

| Tool | Status | Report |
|------|--------|--------|
| Bandit | Completed | bandit-report-${TIMESTAMP}.json |
| Safety | Completed | safety-report-${TIMESTAMP}.json |
| pip-audit | Completed | pip-audit-report-${TIMESTAMP}.json |

## Reports Location

All detailed reports are available in: \`$REPORTS_DIR\`

## Next Steps

1. Review any high/critical severity issues in Bandit report
2. Update vulnerable dependencies identified by Safety/pip-audit
3. Run \`pip-audit --fix\` to automatically fix fixable vulnerabilities

---
*Generated by security-check.sh*
EOF

    log_success "Summary report generated: $summary_file"
}

# 显示帮助信息
show_help() {
    cat << EOF
安全扫描脚本 - 情报周报系统

使用方法:
  ./scripts/security-check.sh [command]

Commands:
  all       运行所有安全扫描 (默认)
  bandit    仅运行 Bandit Python代码安全扫描
  safety    仅运行 Safety 依赖漏洞扫描
  audit     仅运行 pip-audit 依赖审计
  install   仅安装安全扫描工具
  help      显示此帮助信息

Examples:
  ./scripts/security-check.sh           # 运行所有扫描
  ./scripts/security-check.sh bandit    # 仅运行 Bandit
  ./scripts/security-check.sh safety    # 仅运行 Safety

Reports:
  扫描报告将保存在: ./security-reports/

Exit Codes:
  0  扫描通过，未发现高危漏洞
  1  发现高危漏洞或扫描失败

EOF
}

# 主函数
main() {
    local command="${1:-all}"

    echo "========================================"
    echo "  Security Scan - 情报周报系统"
    echo "========================================"
    echo ""

    case "$command" in
        help|-h|--help)
            show_help
            exit 0
            ;;
        install)
            install_tools
            exit 0
            ;;
        all)
            install_tools
            run_bandit || EXIT_CODE=1
            echo ""
            run_safety || true
            echo ""
            run_pip_audit || true
            echo ""
            generate_summary
            ;;
        bandit)
            check_command bandit || install_tools
            run_bandit || EXIT_CODE=1
            ;;
        safety)
            check_command safety || install_tools
            run_safety || true
            ;;
        audit)
            check_command pip-audit || install_tools
            run_pip_audit || true
            ;;
        *)
            log_error "Unknown command: $command"
            show_help
            exit 1
            ;;
    esac

    echo ""
    echo "========================================"
    if [ $EXIT_CODE -eq 0 ]; then
        log_success "Security scan completed successfully"
    else
        log_error "Security scan found issues. Please review the reports."
    fi
    echo "Reports location: $REPORTS_DIR"
    echo "========================================"

    exit $EXIT_CODE
}

# 运行主函数
main "$@"
