#!/bin/bash
# ============================================
# 情报周报系统 - Docker 入口脚本
# 处理容器启动时的初始化和应用启动
# ============================================

set -e

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# 日志函数
log_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

log_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

log_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

# 显示Banner
cat << 'EOF'
╔══════════════════════════════════════════════════════════════╗
║                                                              ║
║              情报周报系统 - Intelligence Weekly              ║
║                                                              ║
╚══════════════════════════════════════════════════════════════╝
EOF

log_info "Starting Intelligence Weekly Report System..."
log_info "Environment: ${APP_ENV:-production}"
log_info "Version: ${VERSION:-latest}"

# ============================================
# 目录权限检查
# ============================================
check_directories() {
    log_info "Checking directory permissions..."

    local dirs=(
        "/app/data"
        "/app/data/db"
        "/app/data/logs"
        "/app/data/cache"
        "/app/output"
        "/app/output/reports"
    )

    for dir in "${dirs[@]}"; do
        if [ ! -d "$dir" ]; then
            log_info "Creating directory: $dir"
            mkdir -p "$dir"
        fi

        # 检查是否可写
        if [ ! -w "$dir" ]; then
            log_error "Directory not writable: $dir"
            exit 1
        fi
    done

    log_success "Directory check passed"
}

# ============================================
# 等待依赖服务
# ============================================
wait_for_services() {
    log_info "Checking service dependencies..."

    # 如果有外部依赖（如数据库、Redis），在这里等待
    # 示例：等待PostgreSQL
    # if [ -n "$DATABASE_URL" ]; then
    #     wait_for_postgres
    # fi

    # 示例：等待Redis
    # if [ -n "$REDIS_URL" ]; then
    #     wait_for_redis
    # fi

    log_success "All dependencies are ready"
}

# 等待PostgreSQL
wait_for_postgres() {
    log_info "Waiting for PostgreSQL..."
    local host=$(echo $DATABASE_URL | sed -n 's/.*@\([^:]*\).*/\1/p')
    local port=$(echo $DATABASE_URL | sed -n 's/.*:\([0-9]*\)\/.*/\1/p')
    port=${port:-5432}

    local retries=30
    while [ $retries -gt 0 ]; do
        if nc -z "$host" "$port" 2>/dev/null; then
            log_success "PostgreSQL is ready"
            return 0
        fi
        retries=$((retries - 1))
        log_warn "PostgreSQL not ready, retrying... ($retries left)"
        sleep 2
    done

    log_error "PostgreSQL connection failed"
    exit 1
}

# 等待Redis
wait_for_redis() {
    log_info "Waiting for Redis..."
    local host=$(echo $REDIS_URL | sed -n 's/.*@\([^:]*\).*/\1/p')
    local port=$(echo $REDIS_URL | sed -n 's/.*:\([0-9]*\).*/\1/p')
    port=${port:-6379}

    local retries=30
    while [ $retries -gt 0 ]; do
        if nc -z "$host" "$port" 2>/dev/null; then
            log_success "Redis is ready"
            return 0
        fi
        retries=$((retries - 1))
        log_warn "Redis not ready, retrying... ($retries left)"
        sleep 2
    done

    log_error "Redis connection failed"
    exit 1
}

# ============================================
# 数据库初始化
# ============================================
init_database() {
    log_info "Initializing database..."

    # 检查数据库文件是否存在
    local db_path="/app/data/db/intelligence.db"

    if [ -f "$db_path" ]; then
        log_info "Database already exists: $db_path"
        local db_size=$(du -h "$db_path" | cut -f1)
        log_info "Database size: $db_size"
    else
        log_info "Creating new database..."
    fi

    # 运行数据库初始化命令
    if python main.py init 2>/dev/null; then
        log_success "Database initialized successfully"
    else
        log_warn "Database initialization may have been skipped or failed"
        log_info "Application will attempt to initialize on first run"
    fi
}

# ============================================
# 缓存模型检查
# ============================================
check_models() {
    log_info "Checking ML models..."

    # 检查sentence-transformers模型
    local model_cache="/app/models/cache"
    if [ -d "$model_cache" ] && [ "$(ls -A $model_cache)" ]; then
        log_info "Found cached models"
        du -sh "$model_cache" 2>/dev/null || true
    else
        log_warn "No cached models found. Models will be downloaded on first use."
        log_warn "This may take several minutes depending on network speed."
    fi
}

# ============================================
# 健康检查
# ============================================
health_check() {
    log_info "Running health check..."

    # 检查Python环境
    if ! python --version > /dev/null 2>&1; then
        log_error "Python not found"
        exit 1
    fi

    # 检查关键依赖
    local required_packages=("fastapi" "uvicorn" "typer" "sqlalchemy")
    for pkg in "${required_packages[@]}"; do
        if ! python -c "import $pkg" 2>/dev/null; then
            log_error "Required package not found: $pkg"
            exit 1
        fi
    done

    log_success "Health check passed"
}

# ============================================
# 显示配置信息
# ============================================
show_config() {
    log_info "Configuration:"
    log_info "  Config file: ${INTEL_WEEKLY_CONFIG:-/app/configs/app.docker.yaml}"
    log_info "  Log level: ${LOG_LEVEL:-INFO}"
    log_info "  Database: /app/data/db/intelligence.db"
    log_info "  Output: /app/output/reports"

    # 检查API Keys配置
    if [ -n "$OPENAI_API_KEY" ]; then
        log_info "  OpenAI API: Configured"
    else
        log_warn "  OpenAI API: Not configured"
    fi

    if [ -n "$ANTHROPIC_API_KEY" ]; then
        log_info "  Anthropic API: Configured"
    else
        log_warn "  Anthropic API: Not configured"
    fi
}

# ============================================
# 信号处理（优雅关闭）
# ============================================
shutdown() {
    log_warn "Received shutdown signal, stopping gracefully..."
    # 如果有后台进程，在这里停止
    exit 0
}

trap shutdown SIGTERM SIGINT

# ============================================
# 主函数
# ============================================
main() {
    # 检查目录
    check_directories

    # 健康检查
    health_check

    # 等待依赖服务
    wait_for_services

    # 初始化数据库
    init_database

    # 检查模型
    check_models

    # 显示配置
    show_config

    log_success "Initialization complete!"
    echo ""

    # ============================================
    # 执行命令
    # ============================================
    if [ $# -eq 0 ]; then
        # 默认启动Web服务
        log_info "Starting web server on 0.0.0.0:8000..."
        exec python main.py serve --host 0.0.0.0 --port 8000
    else
        # 执行传入的命令
        case "$1" in
            serve)
                shift
                log_info "Starting web server..."
                exec python main.py serve "$@"
                ;;
            fetch)
                shift
                log_info "Running data fetch..."
                exec python main.py fetch "$@"
                ;;
            process)
                shift
                log_info "Running data processing..."
                exec python main.py process "$@"
                ;;
            cluster)
                shift
                log_info "Running clustering..."
                exec python main.py cluster "$@"
                ;;
            generate)
                shift
                log_info "Generating report..."
                exec python main.py generate "$@"
                ;;
            init)
                log_info "Running initialization..."
                exec python main.py init
                ;;
            status)
                exec python main.py status
                ;;
            shell)
                log_info "Starting shell..."
                exec /bin/bash
                ;;
            python)
                shift
                exec python "$@"
                ;;
            *)
                # 执行任意命令
                exec "$@"
                ;;
        esac
    fi
}

# 运行主函数
main "$@"
