# ============================================
# 情报周报系统 - Makefile
# 常用命令快捷方式
# ============================================

# 变量定义
PROJECT_NAME := intel-weekly
VERSION := latest
DOCKER_IMAGE := $(PROJECT_NAME):$(VERSION)
DOCKER_REGISTRY ?=

# 颜色定义
BLUE := \033[36m
GREEN := \033[32m
YELLOW := \033[33m
RED := \033[31m
NC := \033[0m # No Color

# 默认目标
.DEFAULT_GOAL := help

# ============================================
# 帮助信息
# ============================================
.PHONY: help
help: ## 显示帮助信息
	@echo "$(BLUE)情报周报系统 - 可用命令$(NC)"
	@echo "================================"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  $(GREEN)%-20s$(NC) %s\n", $$1, $$2}'

# ============================================
# Docker 构建命令
# ============================================
.PHONY: build
build: ## 构建Docker镜像
	@echo "$(BLUE)Building Docker image...$(NC)"
	docker build -t $(DOCKER_IMAGE) .
	@echo "$(GREEN)Build complete: $(DOCKER_IMAGE)$(NC)"

.PHONY: build-no-cache
build-no-cache: ## 构建Docker镜像（不使用缓存）
	@echo "$(BLUE)Building Docker image (no cache)...$(NC)"
	docker build --no-cache -t $(DOCKER_IMAGE) .
	@echo "$(GREEN)Build complete: $(DOCKER_IMAGE)$(NC)"

.PHONY: build-multi
build-multi: ## 多平台构建Docker镜像
	@echo "$(BLUE)Building multi-platform Docker image...$(NC)"
	docker buildx build --platform linux/amd64,linux/arm64 -t $(DOCKER_IMAGE) .
	@echo "$(GREEN)Multi-platform build complete$(NC)"

.PHONY: build-dev
build-dev: ## 构建开发环境Docker镜像
	@echo "$(BLUE)Building development Docker image...$(NC)"
	docker build --target development -t $(PROJECT_NAME):dev .
	@echo "$(GREEN)Development build complete$(NC)"

# ============================================
# Docker Compose 命令 - 开发环境
# ============================================
.PHONY: up
up: ## 启动开发环境服务
	@echo "$(BLUE)Starting development services...$(NC)"
	docker-compose up -d
	@echo "$(GREEN)Services started!$(NC)"
	@echo "  - Web Dashboard: http://localhost:8000"
	@echo "  - API Docs: http://localhost:8000/api/docs"

.PHONY: up-build
up-build: ## 构建并启动开发环境服务
	@echo "$(BLUE)Building and starting development services...$(NC)"
	docker-compose up -d --build
	@echo "$(GREEN)Services started!$(NC)"

.PHONY: down
down: ## 停止开发环境服务
	@echo "$(BLUE)Stopping development services...$(NC)"
	docker-compose down
	@echo "$(GREEN)Services stopped$(NC)"

.PHONY: down-volumes
down-volumes: ## 停止开发环境服务并删除卷
	@echo "$(YELLOW)Stopping services and removing volumes...$(NC)"
	docker-compose down -v
	@echo "$(GREEN)Services and volumes removed$(NC)"

.PHONY: restart
restart: down up ## 重启开发环境服务

.PHONY: logs
logs: ## 查看开发环境日志
	docker-compose logs -f app

.PHONY: logs-all
logs-all: ## 查看所有服务日志
	docker-compose logs -f

# ============================================
# Docker Compose 命令 - 生产环境
# ============================================
.PHONY: up-prod
up-prod: ## 启动生产环境服务
	@echo "$(BLUE)Starting production services...$(NC)"
	docker-compose -f docker-compose.prod.yml up -d
	@echo "$(GREEN)Production services started!$(NC)"

.PHONY: up-prod-nginx
up-prod-nginx: ## 启动生产环境服务（带Nginx）
	@echo "$(BLUE)Starting production services with Nginx...$(NC)"
	docker-compose -f docker-compose.prod.yml --profile with-nginx up -d
	@echo "$(GREEN)Production services with Nginx started!$(NC)"

.PHONY: down-prod
down-prod: ## 停止生产环境服务
	@echo "$(BLUE)Stopping production services...$(NC)"
	docker-compose -f docker-compose.prod.yml down
	@echo "$(GREEN)Production services stopped$(NC)"

.PHONY: logs-prod
logs-prod: ## 查看生产环境日志
	docker-compose -f docker-compose.prod.yml logs -f app

.PHONY: deploy
deploy: ## 部署到生产环境（滚动更新）
	@echo "$(BLUE)Deploying to production...$(NC)"
	docker-compose -f docker-compose.prod.yml pull
	docker-compose -f docker-compose.prod.yml up -d --no-deps --build app
	@echo "$(GREEN)Deployment complete!$(NC)"

# ============================================
# 容器操作命令
# ============================================
.PHONY: shell
shell: ## 进入应用容器shell
	docker-compose exec app /bin/bash

.PHONY: shell-root
shell-root: ## 以root身份进入应用容器shell
	docker-compose exec -u root app /bin/bash

.PHONY: exec
exec: ## 在容器中执行命令（用法: make exec CMD="python main.py status"）
	docker-compose exec app $(CMD)

.PHONY: run
run: ## 运行一次性容器命令（用法: make run CMD="python main.py fetch"）
	docker-compose run --rm app $(CMD)

# ============================================
# 数据库操作
# ============================================
.PHONY: db-init
db-init: ## 初始化数据库
	@echo "$(BLUE)Initializing database...$(NC)"
	docker-compose exec app python main.py init
	@echo "$(GREEN)Database initialized$(NC)"

.PHONY: db-status
db-status: ## 查看数据库状态
	docker-compose exec app python main.py status

.PHONY: db-backup
db-backup: ## 备份数据库
	@echo "$(BLUE)Backing up database...$(NC)"
	@mkdir -p backups
	@timestamp=$$(date +%Y%m%d_%H%M%S); \
	docker-compose exec -T app tar czf - -C /app/data/db . > backups/db_backup_$$timestamp.tar.gz; \
	echo "$(GREEN)Backup created: backups/db_backup_$$timestamp.tar.gz$(NC)"

.PHONY: db-restore
db-restore: ## 恢复数据库（用法: make db-restore FILE=backups/db_backup_xxx.tar.gz）
	@if [ -z "$(FILE)" ]; then \
		echo "$(RED)Error: Please specify FILE parameter$(NC)"; \
		echo "Usage: make db-restore FILE=backups/db_backup_xxx.tar.gz"; \
		exit 1; \
	fi
	@echo "$(YELLOW)Restoring database from $(FILE)...$(NC)"
	docker-compose down
	tar xzf $(FILE) -C data/db
	docker-compose up -d
	@echo "$(GREEN)Database restored$(NC)"

# ============================================
# 应用命令
# ============================================
.PHONY: fetch
fetch: ## 运行数据采集
	@echo "$(BLUE)Running data fetch...$(NC)"
	docker-compose exec app python main.py fetch

.PHONY: process
process: ## 运行数据处理
	@echo "$(BLUE)Running data processing...$(NC)"
	docker-compose exec app python main.py process

.PHONY: cluster
cluster: ## 运行聚类分析
	@echo "$(BLUE)Running clustering...$(NC)"
	docker-compose exec app python main.py cluster

.PHONY: generate
generate: ## 生成周报
	@echo "$(BLUE)Generating weekly report...$(NC)"
	docker-compose exec app python main.py generate --type weekly

.PHONY: generate-daily
generate-daily: ## 生成日报
	@echo "$(BLUE)Generating daily report...$(NC)"
	docker-compose exec app python main.py generate --type daily

.PHONY: pipeline
pipeline: ## 运行完整数据处理流水线
	@echo "$(BLUE)Running full pipeline...$(NC)"
	docker-compose exec app python main.py fetch
	docker-compose exec app python main.py process
	docker-compose exec app python main.py cluster
	docker-compose exec app python main.py generate --type weekly
	@echo "$(GREEN)Pipeline complete!$(NC)"

# ============================================
# 监控和日志
# ============================================
.PHONY: stats
stats: ## 显示容器统计信息
	docker-compose stats

.PHONY: ps
ps: ## 显示运行中的容器
	docker-compose ps

.PHONY: top
top: ## 显示容器进程
	docker-compose top

.PHONY: health
health: ## 检查服务健康状态
	@echo "$(BLUE)Checking service health...$(NC)"
	@docker-compose ps | grep -q "healthy" && echo "$(GREEN)Service is healthy$(NC)" || echo "$(YELLOW)Service health check pending$(NC)"

# ============================================
# 清理命令
# ============================================
.PHONY: clean
clean: ## 清理Docker资源（容器、网络）
	@echo "$(YELLOW)Cleaning up Docker resources...$(NC)"
	docker-compose down --remove-orphans
	@echo "$(GREEN)Cleanup complete$(NC)"

.PHONY: clean-all
clean-all: ## 彻底清理（包括卷和镜像）
	@echo "$(RED)WARNING: This will remove all volumes and images!$(NC)"
	@read -p "Are you sure? [y/N] " -n 1 -r; \
	echo; \
	if [[ $$REPLY =~ ^[Yy]$$ ]]; then \
		docker-compose down -v --rmi all; \
		docker system prune -f; \
		echo "$(GREEN)All resources cleaned$(NC)"; \
	else \
		echo "$(YELLOW)Cleanup cancelled$(NC)"; \
	fi

.PHONY: prune
prune: ## 清理未使用的Docker资源
	@echo "$(YELLOW)Pruning unused Docker resources...$(NC)"
	docker system prune -f
	@echo "$(GREEN)Prune complete$(NC)"

# ============================================
# 镜像管理
# ============================================
.PHONY: push
push: ## 推送镜像到仓库（需要设置DOCKER_REGISTRY）
	@if [ -z "$(DOCKER_REGISTRY)" ]; then \
		echo "$(RED)Error: DOCKER_REGISTRY not set$(NC)"; \
		exit 1; \
	fi
	@echo "$(BLUE)Pushing image to $(DOCKER_REGISTRY)...$(NC)"
	docker tag $(DOCKER_IMAGE) $(DOCKER_REGISTRY)/$(DOCKER_IMAGE)
	docker push $(DOCKER_REGISTRY)/$(DOCKER_IMAGE)
	@echo "$(GREEN)Image pushed$(NC)"

.PHONY: pull
pull: ## 从仓库拉取镜像
	@if [ -z "$(DOCKER_REGISTRY)" ]; then \
		echo "$(RED)Error: DOCKER_REGISTRY not set$(NC)"; \
		exit 1; \
	fi
	@echo "$(BLUE)Pulling image from $(DOCKER_REGISTRY)...$(NC)"
	docker pull $(DOCKER_REGISTRY)/$(DOCKER_IMAGE)
	@echo "$(GREEN)Image pulled$(NC)"

.PHONY: save
save: ## 保存镜像到文件
	@echo "$(BLUE)Saving image to file...$(NC)"
	docker save $(DOCKER_IMAGE) | gzip > $(PROJECT_NAME)-$(VERSION).tar.gz
	@echo "$(GREEN)Image saved to $(PROJECT_NAME)-$(VERSION).tar.gz$(NC)"

.PHONY: load
load: ## 从文件加载镜像
	@if [ ! -f "$(PROJECT_NAME)-$(VERSION).tar.gz" ]; then \
		echo "$(RED)Error: Image file not found$(NC)"; \
		exit 1; \
	fi
	@echo "$(BLUE)Loading image from file...$(NC)"
	gunzip -c $(PROJECT_NAME)-$(VERSION).tar.gz | docker load
	@echo "$(GREEN)Image loaded$(NC)"

# ============================================
# 测试命令
# ============================================
.PHONY: test
test: ## 运行测试
	@echo "$(BLUE)Running tests...$(NC)"
	docker-compose exec app python -m pytest tests/ -v

.PHONY: test-cov
test-cov: ## 运行测试并生成覆盖率报告
	@echo "$(BLUE)Running tests with coverage...$(NC)"
	docker-compose exec app python -m pytest tests/ -v --cov=src --cov-report=html

.PHONY: lint
lint: ## 运行代码检查
	@echo "$(BLUE)Running linters...$(NC)"
	docker-compose exec app flake8 src/
	docker-compose exec app black --check src/
	docker-compose exec app isort --check-only src/
	@echo "$(GREEN)Linting complete$(NC)"

.PHONY: format
format: ## 格式化代码
	@echo "$(BLUE)Formatting code...$(NC)"
	docker-compose exec app black src/
	docker-compose exec app isort src/
	@echo "$(GREEN)Formatting complete$(NC)"

# ============================================
# 开发工具
# ============================================
.PHONY: dev-setup
dev-setup: ## 设置开发环境
	@echo "$(BLUE)Setting up development environment...$(NC)"
	@cp .env.example .env 2>/dev/null || echo "$(YELLOW).env.example not found, skipping$(NC)"
	@mkdir -p data/db data/logs data/cache output/reports
	@echo "$(GREEN)Development environment ready$(NC)"
	@echo "Next steps:"
	@echo "  1. Edit .env file with your API keys"
	@echo "  2. Run: make up"
	@echo "  3. Access: http://localhost:8000"

.PHONY: update-deps
update-deps: ## 更新依赖
	@echo "$(BLUE)Updating dependencies...$(NC)"
	docker-compose exec app pip install --upgrade -r requirements.txt
	@echo "$(GREEN)Dependencies updated$(NC)"

# ============================================
# 信息命令
# ============================================
.PHONY: version
version: ## 显示版本信息
	@echo "$(BLUE)Version Information:$(NC)"
	@echo "  Project: $(PROJECT_NAME)"
	@echo "  Version: $(VERSION)"
	@echo "  Image: $(DOCKER_IMAGE)"
	@docker-compose exec app python main.py --version 2>/dev/null || true

.PHONY: info
info: ## 显示系统信息
	@echo "$(BLUE)System Information:$(NC)"
	@echo "  Docker version: $(shell docker --version)"
	@echo "  Docker Compose version: $(shell docker-compose --version)"
	@echo "  Image: $(DOCKER_IMAGE)"
	@echo "  Container status:"
	@docker-compose ps
