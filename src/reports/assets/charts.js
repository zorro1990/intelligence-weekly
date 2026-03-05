/**
 * Chart.js 图表配置
 * 深色主题图表样式
 */

// 默认图表配置
Chart.defaults.color = '#94a3b8';
Chart.defaults.borderColor = '#334155';
Chart.defaults.font.family = '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif';

/**
 * 初始化所有图表
 * @param {Object} stats - 统计数据对象
 */
function initCharts(stats) {
    initDimensionChart(stats.dimensions || {});
    initSentimentChart(stats.sentiments || {});
    initSourceChart(stats.sources || {});
}

/**
 * 初始化维度分布图表
 * @param {Object} dimensions - 维度分布数据
 */
function initDimensionChart(dimensions) {
    const ctx = document.getElementById('dimensionChart');
    if (!ctx) return;

    const labels = [];
    const data = [];
    const colors = [];
    const bgColors = [];

    const dimensionConfig = {
        competitor: { name: '竞品', color: '#ef4444', bgColor: 'rgba(239, 68, 68, 0.15)' },
        technology: { name: '技术', color: '#3b82f6', bgColor: 'rgba(59, 130, 246, 0.15)' },
        policy: { name: '政策', color: '#eab308', bgColor: 'rgba(234, 179, 8, 0.15)' },
        market: { name: '市场', color: '#22c55e', bgColor: 'rgba(34, 197, 94, 0.15)' },
        sentiment: { name: '舆情', color: '#a855f7', bgColor: 'rgba(168, 85, 247, 0.15)' }
    };

    for (const [key, value] of Object.entries(dimensions)) {
        if (value > 0 && dimensionConfig[key]) {
            labels.push(dimensionConfig[key].name);
            data.push(value);
            colors.push(dimensionConfig[key].color);
            bgColors.push(dimensionConfig[key].bgColor);
        }
    }

    new Chart(ctx, {
        type: 'doughnut',
        data: {
            labels: labels,
            datasets: [{
                data: data,
                backgroundColor: colors,
                borderWidth: 0,
                hoverOffset: 4
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            cutout: '65%',
            plugins: {
                legend: {
                    position: 'right',
                    labels: {
                        color: '#e5e7eb',
                        padding: 15,
                        font: {
                            size: 12
                        },
                        usePointStyle: true,
                        pointStyle: 'circle'
                    }
                },
                tooltip: {
                    backgroundColor: '#1e293b',
                    titleColor: '#f1f5f9',
                    bodyColor: '#94a3b8',
                    borderColor: '#334155',
                    borderWidth: 1,
                    padding: 12,
                    callbacks: {
                        label: function(context) {
                            const total = context.dataset.data.reduce((a, b) => a + b, 0);
                            const percentage = ((context.parsed / total) * 100).toFixed(1);
                            return `${context.label}: ${context.parsed} (${percentage}%)`;
                        }
                    }
                }
            }
        }
    });
}

/**
 * 初始化情感分析图表
 * @param {Object} sentiments - 情感分布数据
 */
function initSentimentChart(sentiments) {
    const ctx = document.getElementById('sentimentChart');
    if (!ctx) return;

    const labels = ['正面', '负面', '中性', '混合'];
    const data = [
        sentiments.positive || 0,
        sentiments.negative || 0,
        sentiments.neutral || 0,
        sentiments.mixed || 0
    ];
    const colors = ['#22c55e', '#ef4444', '#6b7280', '#a855f7'];

    new Chart(ctx, {
        type: 'bar',
        data: {
            labels: labels,
            datasets: [{
                label: '数量',
                data: data,
                backgroundColor: colors,
                borderRadius: 4,
                borderSkipped: false
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    display: false
                },
                tooltip: {
                    backgroundColor: '#1e293b',
                    titleColor: '#f1f5f9',
                    bodyColor: '#94a3b8',
                    borderColor: '#334155',
                    borderWidth: 1,
                    padding: 12
                }
            },
            scales: {
                y: {
                    beginAtZero: true,
                    ticks: {
                        color: '#9ca3af',
                        font: {
                            size: 11
                        }
                    },
                    grid: {
                        color: '#374151',
                        drawBorder: false
                    }
                },
                x: {
                    ticks: {
                        color: '#9ca3af',
                        font: {
                            size: 11
                        }
                    },
                    grid: {
                        display: false
                    }
                }
            }
        }
    });
}

/**
 * 初始化来源分布图表
 * @param {Object} sources - 来源分布数据
 */
function initSourceChart(sources) {
    const ctx = document.getElementById('sourceChart');
    if (!ctx) return;

    const sortedSources = Object.entries(sources)
        .sort((a, b) => b[1] - a[1])
        .slice(0, 8); // 只显示前8个来源

    const labels = sortedSources.map(([name]) => name);
    const data = sortedSources.map(([, value]) => value);

    // 生成渐变色
    const colors = labels.map((_, i) => {
        const opacity = 1 - (i * 0.1);
        return `rgba(96, 165, 250, ${Math.max(opacity, 0.3)})`;
    });

    new Chart(ctx, {
        type: 'bar',
        data: {
            labels: labels,
            datasets: [{
                label: '条目数',
                data: data,
                backgroundColor: colors,
                borderRadius: 4,
                borderSkipped: false
            }]
        },
        options: {
            indexAxis: 'y',
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    display: false
                },
                tooltip: {
                    backgroundColor: '#1e293b',
                    titleColor: '#f1f5f9',
                    bodyColor: '#94a3b8',
                    borderColor: '#334155',
                    borderWidth: 1,
                    padding: 12
                }
            },
            scales: {
                x: {
                    beginAtZero: true,
                    ticks: {
                        color: '#9ca3af',
                        font: {
                            size: 11
                        }
                    },
                    grid: {
                        color: '#374151',
                        drawBorder: false
                    }
                },
                y: {
                    ticks: {
                        color: '#e5e7eb',
                        font: {
                            size: 11
                        }
                    },
                    grid: {
                        display: false
                    }
                }
            }
        }
    });
}

/**
 * 初始化热度趋势图表（周报用）
 * @param {Array} chartData - 热度数据
 */
function initHeatTrendChart(chartData) {
    const ctx = document.getElementById('heatTrendChart');
    if (!ctx || !chartData || chartData.length === 0) return;

    const labels = chartData.map(d => d.label);
    const data = chartData.map(d => d.value);

    // 根据变化标记设置颜色
    const colors = chartData.map(d => {
        switch (d.change_marker) {
            case 'NEW': return '#22c55e';
            case 'UP': return '#3b82f6';
            case 'DOWN': return '#ef4444';
            default: return '#60a5fa';
        }
    });

    new Chart(ctx, {
        type: 'line',
        data: {
            labels: labels,
            datasets: [{
                label: '热度',
                data: data,
                borderColor: '#60a5fa',
                backgroundColor: 'rgba(96, 165, 250, 0.1)',
                fill: true,
                tension: 0.4,
                pointBackgroundColor: colors,
                pointBorderColor: '#1e293b',
                pointBorderWidth: 2,
                pointRadius: 6,
                pointHoverRadius: 8
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    display: false
                },
                tooltip: {
                    backgroundColor: '#1e293b',
                    titleColor: '#f1f5f9',
                    bodyColor: '#94a3b8',
                    borderColor: '#334155',
                    borderWidth: 1,
                    padding: 12,
                    callbacks: {
                        afterLabel: function(context) {
                            const marker = chartData[context.dataIndex].change_marker;
                            return marker && marker !== '-' ? `变化: ${marker}` : '';
                        }
                    }
                }
            },
            scales: {
                y: {
                    beginAtZero: true,
                    ticks: {
                        color: '#9ca3af'
                    },
                    grid: {
                        color: '#374151',
                        drawBorder: false
                    }
                },
                x: {
                    ticks: {
                        color: '#9ca3af',
                        maxRotation: 45
                    },
                    grid: {
                        display: false
                    }
                }
            }
        }
    });
}

/**
 * 初始化时间趋势图表
 * @param {Array} timeData - 时间序列数据
 */
function initTimeTrendChart(timeData) {
    const ctx = document.getElementById('timeTrendChart');
    if (!ctx || !timeData || timeData.length === 0) return;

    new Chart(ctx, {
        type: 'line',
        data: {
            labels: timeData.map(d => d.date),
            datasets: [{
                label: '情报数量',
                data: timeData.map(d => d.count),
                borderColor: '#a855f7',
                backgroundColor: 'rgba(168, 85, 247, 0.1)',
                fill: true,
                tension: 0.4,
                pointBackgroundColor: '#a855f7',
                pointBorderColor: '#1e293b',
                pointBorderWidth: 2,
                pointRadius: 4
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    display: false
                },
                tooltip: {
                    backgroundColor: '#1e293b',
                    titleColor: '#f1f5f9',
                    bodyColor: '#94a3b8',
                    borderColor: '#334155',
                    borderWidth: 1,
                    padding: 12
                }
            },
            scales: {
                y: {
                    beginAtZero: true,
                    ticks: {
                        color: '#9ca3af'
                    },
                    grid: {
                        color: '#374151',
                        drawBorder: false
                    }
                },
                x: {
                    ticks: {
                        color: '#9ca3af'
                    },
                    grid: {
                        display: false
                    }
                }
            }
        }
    });
}

/**
 * 证据链折叠/展开
 * @param {HTMLElement} btn - 切换按钮
 */
function toggleEvidence(btn) {
    const list = btn.nextElementSibling;
    const icon = btn.querySelector('.toggle-icon');
    const text = btn.querySelector('.toggle-text');

    if (list.style.display === 'none' || list.style.display === '') {
        list.style.display = 'block';
        if (icon) icon.textContent = '📂';
        if (text) text.textContent = text.textContent.replace('查看', '收起').replace('📁', '📂');
    } else {
        list.style.display = 'none';
        if (icon) icon.textContent = '📁';
        if (text) text.textContent = text.textContent.replace('收起', '查看').replace('📂', '📁');
    }
}

// 导出函数供外部使用
if (typeof module !== 'undefined' && module.exports) {
    module.exports = {
        initCharts,
        initDimensionChart,
        initSentimentChart,
        initSourceChart,
        initHeatTrendChart,
        initTimeTrendChart,
        toggleEvidence
    };
}
