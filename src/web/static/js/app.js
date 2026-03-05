/**
 * 情报周报系统 - 前端 JavaScript
 *
 * 提供交互功能：搜索、筛选、分页、SSE 连接等
 */

// ==================== 全局状态管理 ====================

const AppState = {
    currentPage: 1,
    isLoading: false,
    sseConnected: false,
    notifications: [],

    setLoading(value) {
        this.isLoading = value;
        const overlay = document.getElementById('loading-overlay');
        if (overlay) {
            if (value) {
                overlay.classList.remove('hidden');
                overlay.classList.add('flex');
            } else {
                overlay.classList.add('hidden');
                overlay.classList.remove('flex');
            }
        }
    }
};

// ==================== API 请求封装 ====================

const API = {
    async request(url, options = {}) {
        const defaultOptions = {
            headers: {
                'Content-Type': 'application/json',
                ...options.headers
            }
        };

        try {
            const response = await fetch(url, { ...defaultOptions, ...options });
            const data = await response.json();

            if (!response.ok) {
                throw new Error(data.message || `HTTP ${response.status}`);
            }

            return data;
        } catch (error) {
            console.error('API Error:', error);
            throw error;
        }
    },

    // 健康检查
    health() {
        return this.request('/api/health');
    },

    // 获取统计数据
    stats(period = 'today') {
        return this.request(`/api/stats?period=${period}`);
    },

    // 获取数据项列表
    items(params = {}) {
        const query = new URLSearchParams(params).toString();
        return this.request(`/api/items?${query}`);
    },

    // 获取聚类列表
    clusters(params = {}) {
        const query = new URLSearchParams(params).toString();
        return this.request(`/api/clusters?${query}`);
    },

    // 获取报告列表
    reports(params = {}) {
        const query = new URLSearchParams(params).toString();
        return this.request(`/api/reports?${query}`);
    },

    // 生成报告
    generate(data) {
        return this.request('/api/generate', {
            method: 'POST',
            body: JSON.stringify(data)
        });
    },

    // 搜索
    search(query, limit = 20) {
        return this.request(`/api/search?q=${encodeURIComponent(query)}&limit=${limit}`);
    }
};

// ==================== SSE 连接管理 ====================

class SSEConnection {
    constructor() {
        this.eventSource = null;
        this.reconnectAttempts = 0;
        this.maxReconnectAttempts = 5;
        this.reconnectDelay = 3000;
        this.listeners = new Map();
    }

    connect() {
        if (this.eventSource) {
            return;
        }

        try {
            this.eventSource = new EventSource('/api/stream');

            this.eventSource.onopen = () => {
                console.log('SSE connected');
                this.reconnectAttempts = 0;
                AppState.sseConnected = true;
                this.emit('connected', {});
            };

            this.eventSource.onmessage = (event) => {
                try {
                    const data = JSON.parse(event.data);
                    this.handleMessage(data);
                } catch (e) {
                    console.warn('Invalid SSE message:', event.data);
                }
            };

            this.eventSource.onerror = (error) => {
                console.error('SSE error:', error);
                this.handleError();
            };

            // 注册标准事件
            this.on('heartbeat', (data) => {
                console.debug('Heartbeat:', data);
            });

        } catch (error) {
            console.error('Failed to connect SSE:', error);
        }
    }

    handleMessage(data) {
        const eventType = data.event || 'message';
        this.emit(eventType, data);
    }

    handleError() {
        AppState.sseConnected = false;
        this.eventSource.close();
        this.eventSource = null;

        if (this.reconnectAttempts < this.maxReconnectAttempts) {
            this.reconnectAttempts++;
            console.log(`Reconnecting SSE... (${this.reconnectAttempts}/${this.maxReconnectAttempts})`);
            setTimeout(() => this.connect(), this.reconnectDelay);
        } else {
            console.error('Max SSE reconnect attempts reached');
            this.emit('disconnected', {});
        }
    }

    on(event, callback) {
        if (!this.listeners.has(event)) {
            this.listeners.set(event, []);
        }
        this.listeners.get(event).push(callback);
    }

    off(event, callback) {
        if (this.listeners.has(event)) {
            const callbacks = this.listeners.get(event);
            const index = callbacks.indexOf(callback);
            if (index > -1) {
                callbacks.splice(index, 1);
            }
        }
    }

    emit(event, data) {
        if (this.listeners.has(event)) {
            this.listeners.get(event).forEach(callback => {
                try {
                    callback(data);
                } catch (e) {
                    console.error('SSE callback error:', e);
                }
            });
        }
    }

    disconnect() {
        if (this.eventSource) {
            this.eventSource.close();
            this.eventSource = null;
            AppState.sseConnected = false;
        }
    }
}

// 全局 SSE 实例
const sse = new SSEConnection();

// ==================== 搜索功能 ====================

class SearchManager {
    constructor() {
        this.debounceTimer = null;
        this.searchInput = document.getElementById('search-input');
        this.init();
    }

    init() {
        if (this.searchInput) {
            this.searchInput.addEventListener('input', (e) => {
                clearTimeout(this.debounceTimer);
                this.debounceTimer = setTimeout(() => {
                    this.handleSearch(e.target.value);
                }, 500);
            });

            this.searchInput.addEventListener('keydown', (e) => {
                if (e.key === 'Enter') {
                    clearTimeout(this.debounceTimer);
                    this.handleSearch(e.target.value);
                }
            });
        }
    }

    async handleSearch(query) {
        if (!query.trim()) return;

        AppState.setLoading(true);
        try {
            const results = await API.search(query);
            this.displayResults(results);
        } catch (error) {
            showToast('搜索失败: ' + error.message, 'error');
        } finally {
            AppState.setLoading(false);
        }
    }

    displayResults(results) {
        // 如果当前在 items 页面，刷新列表
        if (window.location.pathname === '/items') {
            window.location.search = `?search=${encodeURIComponent(results.query)}`;
        } else {
            // 跳转到 items 页面并携带搜索参数
            window.location.href = `/items?search=${encodeURIComponent(results.query)}`;
        }
    }
}

// ==================== 通知/Toast 系统 ====================

function showToast(message, type = 'info', duration = 5000) {
    // 触发 Alpine.js 的 toast 事件
    window.dispatchEvent(new CustomEvent('toast', {
        detail: { type, message }
    }));
}

// ==================== 报告生成 ====================

async function generateReport(type = 'weekly', options = {}) {
    AppState.setLoading(true);

    try {
        const result = await API.generate({
            report_type: type,
            ...options
        });

        if (result.success) {
            showToast('报告生成任务已启动', 'success');

            // 监听生成进度
            sse.on('progress_update', (data) => {
                console.log('Progress:', data.percentage, data.message);
            });

            sse.on('task_completed', (data) => {
                showToast('报告生成完成！', 'success');
                setTimeout(() => {
                    window.location.href = `/reports/${data.result.report_id}`;
                }, 1000);
            });

            sse.on('task_failed', (data) => {
                showToast('报告生成失败: ' + data.error, 'error');
            });

            return result.data.task_id;
        } else {
            throw new Error(result.message);
        }
    } catch (error) {
        showToast('生成失败: ' + error.message, 'error');
        throw error;
    } finally {
        AppState.setLoading(false);
    }
}

// ==================== 数据刷新 ====================

async function refreshStats() {
    try {
        const data = await API.stats('today');
        updateStatsDisplay(data.data);
    } catch (error) {
        console.error('Failed to refresh stats:', error);
    }
}

function updateStatsDisplay(stats) {
    // 更新仪表盘统计数据
    const elements = {
        todayItems: document.querySelector('[data-stat="today_items"]'),
        totalSources: document.querySelector('[data-stat="total_sources"]'),
        activeClusters: document.querySelector('[data-stat="active_clusters"]'),
        pendingReports: document.querySelector('[data-stat="pending_reports"]')
    };

    if (stats.items && elements.todayItems) {
        elements.todayItems.textContent = stats.items.total_items || 0;
    }
    if (stats.clusters && elements.activeClusters) {
        elements.activeClusters.textContent = stats.clusters.total_clusters || 0;
    }
}

// ==================== 实时更新 ====================

function initRealtimeUpdates() {
    // 连接 SSE
    sse.connect();

    // 监听各种事件
    sse.on('connected', () => {
        console.log('Realtime updates connected');
    });

    sse.on('task_completed', (data) => {
        showToast(`任务完成: ${data.result?.title || '报告'}`, 'success');
        // 如果当前在报告列表页，刷新列表
        if (window.location.pathname === '/reports') {
            setTimeout(() => window.location.reload(), 1000);
        }
    });

    sse.on('task_failed', (data) => {
        showToast(`任务失败: ${data.error}`, 'error');
    });
}

// ==================== 初始化 ====================

document.addEventListener('DOMContentLoaded', () => {
    // 初始化 Lucide 图标
    if (typeof lucide !== 'undefined') {
        lucide.createIcons();
    }

    // 初始化搜索
    new SearchManager();

    // 初始化实时更新
    initRealtimeUpdates();

    // 定期刷新统计数据（每 60 秒）
    if (window.location.pathname === '/') {
        setInterval(refreshStats, 60000);
    }
});

// ==================== 导出全局函数 ====================

window.AppState = AppState;
window.API = API;
window.sse = sse;
window.showToast = showToast;
window.generateReport = generateReport;
window.refreshStats = refreshStats;
