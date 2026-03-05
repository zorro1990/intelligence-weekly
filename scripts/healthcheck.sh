#!/bin/bash
# ============================================
# 情报周报系统 - 健康检查脚本
# 用于Docker HEALTHCHECK指令
# ============================================

set -e

# 配置
HEALTH_CHECK_URL="${HEALTH_CHECK_URL:-http://localhost:8000/api/health}"
TIMEOUT="${HEALTH_CHECK_TIMEOUT:-5}"

# 执行健康检查
check_health() {
    # 使用curl检查HTTP端点
    if command -v curl &> /dev/null; then
        response=$(curl -sf -o /dev/null -w "%{http_code}" \
            --max-time "$TIMEOUT" \
            "$HEALTH_CHECK_URL" 2>/dev/null || echo "000")

        if [ "$response" = "200" ]; then
            exit 0
        else
            echo "Health check failed: HTTP $response"
            exit 1
        fi
    fi

    # 备选：使用Python检查
    if command -v python &> /dev/null; then
        python -c "
import urllib.request
import sys
import socket

try:
    socket.setdefaulttimeout($TIMEOUT)
    response = urllib.request.urlopen('$HEALTH_CHECK_URL', timeout=$TIMEOUT)
    if response.getcode() == 200:
        sys.exit(0)
    else:
        print(f'Health check failed: HTTP {response.getcode()}')
        sys.exit(1)
except Exception as e:
    print(f'Health check error: {e}')
    sys.exit(1)
" 2>/dev/null && exit 0
    fi

    # 最后备选：检查端口
    if nc -z localhost 8000 2>/dev/null; then
        exit 0
    fi

    echo "Health check failed: Service not responding"
    exit 1
}

# 运行检查
check_health
