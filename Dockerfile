# ============================================
# 情报周报系统 - Dockerfile
# 多阶段构建，优化镜像大小和安全性
# ============================================

# --------------------------------------------
# 阶段1: 依赖构建阶段
# --------------------------------------------
FROM python:3.11-slim-bookworm AS builder

# 设置环境变量
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# 安装构建依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    gcc \
    g++ \
    && rm -rf /var/lib/apt/lists/*

# 创建工作目录
WORKDIR /build

# 复制依赖文件
COPY requirements.txt .

# 创建虚拟环境并安装依赖
RUN python -m venv /opt/venv && \
    /opt/venv/bin/pip install --upgrade pip setuptools wheel && \
    /opt/venv/bin/pip install -r requirements.txt

# 下载sentence-transformers模型（预下载避免运行时下载）
RUN /opt/venv/bin/python -c "
from sentence_transformers import SentenceTransformer
import os
# 预下载模型到缓存目录
model_name = os.getenv('EMBEDDING_MODEL', 'BAAI/bge-small-zh-v1.5')
model = SentenceTransformer(model_name)
print(f'Model {model_name} downloaded successfully')
" || echo "Model download skipped - will be downloaded at runtime"

# --------------------------------------------
# 阶段2: 运行阶段
# --------------------------------------------
FROM python:3.11-slim-bookworm AS runtime

# 设置环境变量
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONFAULTHANDLER=1 \
    PYTHONHASHSEED=random \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    # 应用配置
    APP_ENV=docker \
    APP_HOME=/app \
    INTEL_WEEKLY_CONFIG=/app/configs/app.docker.yaml \
    # Python路径
    PYTHONPATH=/app \
    # 虚拟环境路径
    PATH=/opt/venv/bin:$PATH \
    # 时区
    TZ=Asia/Shanghai

# 安装运行时依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    # 基础工具
    curl \
    ca-certificates \
    # 时区数据
    tzdata \
    # 文本处理（用于sentence-transformers）
    libgomp1 \
    # 网络工具（健康检查）
    netcat-traditional \
    # 清理
    && rm -rf /var/lib/apt/lists/* \
    && apt-get clean \
    # 设置时区
    && ln -snf /usr/share/zoneinfo/$TZ /etc/localtime \
    && echo $TZ > /etc/timezone

# 创建非root用户
RUN groupadd --gid 1000 appgroup && \
    useradd --uid 1000 --gid appgroup --shell /bin/bash --create-home appuser

# 从构建阶段复制虚拟环境
COPY --from=builder /opt/venv /opt/venv

# 创建工作目录
WORKDIR /app

# 创建必要的目录结构并设置权限
RUN mkdir -p \
    /app/data/db \
    /app/data/logs \
    /app/data/cache \
    /app/output/reports \
    /app/configs \
    /app/models/cache && \
    chown -R appuser:appgroup /app

# 复制应用代码
COPY --chown=appuser:appgroup . /app/

# 复制Docker专用配置
COPY --chown=appuser:appgroup configs/app.docker.yaml /app/configs/

# 确保脚本可执行
RUN chmod +x /app/scripts/docker-entrypoint.sh /app/scripts/healthcheck.sh

# 切换到非root用户
USER appuser

# 健康检查
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD /app/scripts/healthcheck.sh

# 暴露端口
EXPOSE 8000

# 入口脚本
ENTRYPOINT ["/app/scripts/docker-entrypoint.sh"]

# 默认命令
CMD ["serve"]

# --------------------------------------------
# 阶段3: 开发阶段（可选）
# --------------------------------------------
FROM runtime AS development

# 切换回root安装开发依赖
USER root

# 安装开发工具
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    vim \
    htop \
    && rm -rf /var/lib/apt/lists/*

# 安装开发依赖
RUN pip install --no-cache-dir \
    pytest \
    pytest-asyncio \
    pytest-cov \
    black \
    isort \
    flake8 \
    mypy \
    debugpy

# 切换回appuser
USER appuser

# 开发模式命令
CMD ["serve", "--reload"]

# ============================================
# 构建说明
# ============================================
# 生产构建:
#   docker build -t intel-weekly:latest .
#
# 开发构建:
#   docker build --target development -t intel-weekly:dev .
#
# 多平台构建:
#   docker buildx build --platform linux/amd64,linux/arm64 -t intel-weekly:latest .
#
# 镜像大小优化:
# - 使用多阶段构建，最终镜像只包含运行时必需的文件
# - 使用slim基础镜像
# - 清理apt缓存
# - 预编译依赖在builder阶段完成
# ============================================
