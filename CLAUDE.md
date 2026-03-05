# CLAUDE.md - 开发上下文文档

本文档记录情报周报系统的架构决策、关键设计和常见问题，供开发团队参考。

## 架构决策

### 1. 为什么选择SQLite而不是PostgreSQL/MySQL?

**决策**: 使用SQLite作为默认数据库

**原因**:
- 项目规模适中，单机部署即可满足需求
- 零配置，降低部署复杂度
- SQLite 3.35+ 支持FTS5全文搜索
- 数据文件易于备份和迁移
- 开发环境无需额外服务

**权衡**:
- 不适合高并发写入场景
- 单文件大小限制(约281TB，实际足够)
- 不支持多机部署

**未来扩展**:
如需切换到PostgreSQL，只需修改`src/storage/manager.py`中的连接字符串，SQLAlchemy ORM层无需改动。

### 2. 为什么使用Keyword聚类作为默认算法?

**决策**: 默认使用关键词聚类，可选KMeans

**原因**:
- 关键词聚类无需额外依赖(sentence-transformers较大)
- 中文场景下关键词聚类效果可接受
- 计算速度快，资源占用低
- 结果可解释性强

**KMeans适用场景**:
- 数据量较大(>1000条)
- 有GPU资源可用
- 需要更细粒度的语义聚类

### 3. 为什么使用LiteLLM而不是直接调用OpenAI SDK?

**决策**: 使用LiteLLM作为LLM统一接口

**原因**:
- 支持多厂商API(OpenAI/Anthropic/Azure等)
- 统一的接口和错误处理
- 内置重试和降级机制
- Token使用统计
- 易于切换模型

### 4. 为什么使用Typer而不是Click/Argparse?

**决策**: CLI框架使用Typer

**原因**:
- 基于类型注解，代码更简洁
- 自动生成帮助信息
- 支持Rich终端美化
- 子命令组织清晰

## 关键设计

### 数据流设计

```
RawItem -> CleanItem -> Cluster -> Summary -> Report
   |           |          |          |          |
Reader    Processor   Clustering   LLM     Renderer
   |           |          |          |          |
  RSS       Cleaner    Keyword   Analyzer  Markdown
  API      Scorer      KMeans            HTML
          Deduplicator
```

**设计原则**:
1. 每个阶段的数据模型独立，避免循环依赖
2. 阶段间通过明确的数据结构传递
3. 支持跳过某些阶段(如已有清洗数据直接聚类)

### 存储设计

**ORM模型** (`src/storage/models.py`):
- `Item`: 原始和处理后的数据
- `Cluster`: 聚类结果
- `Summary`: LLM生成的摘要
- `Report`: 最终报告

**数据保留策略**:
- Items: 保留90天
- Clusters: 保留1年
- Summaries: 永久保留
- Reports: 永久保留

**FTS5全文搜索**:
- 使用虚拟表`items_fts`
- 支持中文搜索
- 自动索引维护

### 错误处理策略

**分级处理**:
1. **Fatal**: 数据库连接失败，程序退出
2. **Error**: 单个数据处理失败，记录日志继续
3. **Warning**: 非关键问题，记录日志
4. **Info**: 正常信息输出

**重试机制**:
- LLM API调用: 3次重试，指数退避
- 网络请求: 3次重试
- 数据库操作: 由SQLAlchemy连接池处理

### 并发设计

**异步策略**:
- Web层: 全异步(FastAPI)
- LLM调用: 异步+并发控制(Semaphore)
- 数据库: 同步操作(简化设计)

**并发限制**:
- LLM并发: 默认5个
- 数据库连接池: 默认5个

## 常见问题

### Q: 如何处理中文编码问题?

**A**: 系统统一使用UTF-8编码:
- 数据库: `encoding='utf-8'`
- 文件读写: 显式指定`encoding='utf-8'`
- HTTP响应: `Content-Type: application/json; charset=utf-8`

### Q: 如何添加新的数据源?

**A**: 实现`BaseSourceReader`接口:

```python
from src.readers.base import BaseSourceReader
from src.models.raw_item import RawItem

class MyReader(BaseSourceReader):
    def connect(self) -> bool:
        # 验证连接
        pass

    def fetch_since(self, since: datetime, until: datetime):
        # 获取数据
        yield RawItem(...)
```

然后在`src/readers/factory.py`中注册。

### Q: 如何自定义报告模板?

**A**: 修改`src/reports/renderers/`下的模板:
- Markdown: `markdown.py`
- HTML: `html.py`

模板使用Jinja2语法，数据通过`ReportBuilder`传递。

### Q: 如何调试LLM Prompt?

**A**: 开启DEBUG日志:

```bash
python main.py generate --verbose
```

或在代码中:
```python
import logging
logging.getLogger('src.llm').setLevel(logging.DEBUG)
```

Prompt和响应会输出到日志。

### Q: 数据库性能如何优化?

**A**: 建议措施:
1. 定期执行`VACUUM`: `python -c "from src.storage.manager import create_storage_manager; create_storage_manager().vacuum()"`
2. 重建FTS索引: `storage.rebuild_fts_index()`
3. 添加适当索引(已在模型中定义)
4. 批量操作代替单条操作

### Q: 如何扩展聚类算法?

**A**: 实现`BaseClusterAlgorithm`接口:

```python
from src.clustering.base import BaseClusterAlgorithm, ClusterResult

class MyClustering(BaseClusterAlgorithm):
    def fit(self, embeddings: np.ndarray) -> ClusterResult:
        # 实现聚类逻辑
        return ClusterResult(...)
```

然后在配置中指定`algorithm: my_algorithm`。

## 性能基准

在标准配置下的性能参考:

| 操作 | 数据量 | 耗时 | 内存 |
|------|--------|------|------|
| 数据采集 | 100条 | 10s | 50MB |
| 数据处理 | 1000条 | 30s | 200MB |
| 关键词聚类 | 1000条 | 5s | 100MB |
| KMeans聚类 | 1000条 | 60s | 500MB |
| LLM摘要(单条) | 1个聚类 | 3s | - |
| 报告生成 | 10个聚类 | 1s | 50MB |

*测试环境: MacBook Pro M1, 16GB RAM*

## 安全注意事项

1. **API密钥**: 使用环境变量存储，不要提交到代码仓库
2. **数据库**: 设置适当的文件权限(600)
3. **Web服务**: 生产环境使用HTTPS，配置CORS白名单
4. **输入验证**: 所有用户输入都经过Pydantic模型验证
5. **SQL注入**: 使用SQLAlchemy ORM，避免原始SQL拼接

## 版本兼容性

- Python: 3.10, 3.11, 3.12
- SQLite: 3.35+ (FTS5支持)
- 操作系统: Linux, macOS, Windows (WSL推荐)

## 迁移指南

### v1.x -> v2.0

1. 备份数据库: `cp data/db/intelligence.db data/db/intelligence.db.bak`
2. 更新配置文件格式(参考configs/report_builder.yaml)
3. 运行迁移: `python main.py init --force`
4. 验证数据完整性

## 联系与支持

- 问题反馈: GitHub Issues
- 文档: [docs/](docs/)
- 邮件: intel@example.com

---

*最后更新: 2024年*
