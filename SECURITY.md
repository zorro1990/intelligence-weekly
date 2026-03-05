# 安全政策

## 情报周报系统安全指南

本文档描述了情报周报系统的安全政策、支持的版本、漏洞报告流程以及安全最佳实践。

---

## 支持的版本

以下版本目前正在接受安全更新：

| 版本 | 支持状态 | 安全更新截止日期 |
|------|----------|------------------|
| 2.x  | 积极支持 | 2025-12-31       |
| 1.x  | 维护模式 | 2024-06-30       |
| <1.0 | 已停止支持 | -               |

### 版本支持说明

- **积极支持 (Active Support)**：接收所有安全更新和错误修复
- **维护模式 (Maintenance Mode)**：仅接收关键安全更新
- **已停止支持 (End of Life)**：不再接收任何更新

---

## 漏洞报告流程

### 负责任的披露

我们非常重视安全漏洞的报告和处理。如果您发现了安全漏洞，请遵循以下负责任的披露流程：

#### 1. 不要公开披露

- **请勿**在公共Issue、邮件列表或社交媒体上公开披露漏洞
- **请勿**在修复完成前向第三方透露漏洞详情
- **请勿**利用漏洞进行任何恶意活动

#### 2. 报告方式

请通过以下方式之一报告安全漏洞：

| 方式 | 联系方式 | 响应时间 |
|------|----------|----------|
| 电子邮件 | security@example.com | 24小时内 |
| GitHub Private Vulnerability Reporting | 通过仓库Security标签 | 48小时内 |
| PGP加密邮件 | 见下方PGP公钥 | 24小时内 |

#### 3. 报告内容

请尽可能提供以下信息：

- **漏洞描述**：清晰描述漏洞类型和影响
- **复现步骤**：详细的复现指南
- **影响范围**：受影响的版本和组件
- **概念验证**：如有，请提供PoC代码（可选）
- **建议修复**：如果您有修复建议（可选）

#### 4. 报告模板

```markdown
**漏洞标题**: [简短描述]

**漏洞类型**: [如: SQL注入、XSS、CSRF等]

**严重程度**: [Critical/High/Medium/Low]

**受影响版本**: [如: v2.1.0 - v2.1.5]

**描述**:
[详细描述漏洞]

**复现步骤**:
1. [步骤1]
2. [步骤2]
3. [步骤3]

**影响**:
[描述潜在影响]

**建议修复**:
[可选，提供修复建议]
```

### 响应流程

```
Day 0:  收到漏洞报告
Day 1:  确认收到报告，开始评估
Day 3:  完成初步评估，确定严重程度
Day 7:  完成修复开发和内部测试
Day 14: 发布安全更新
Day 21: 公开披露（经 reporter 同意）
```

### 严重等级定义

| 等级 | CVSS评分 | 定义 | 响应时间 |
|------|----------|------|----------|
| Critical | 9.0-10.0 | 远程代码执行、数据泄露、系统完全 compromised | 24小时 |
| High | 7.0-8.9 | 权限提升、敏感信息泄露 | 72小时 |
| Medium | 4.0-6.9 | 安全控制绕过、有限的资源耗尽 | 7天 |
| Low | 0.1-3.9 | 信息泄露、配置问题 | 14天 |

### 漏洞奖励计划

我们提供漏洞奖励以感谢安全研究人员的贡献：

| 严重程度 | 奖励 |
|----------|------|
| Critical | $500 - $1000 |
| High | $200 - $500 |
| Medium | $50 - $200 |
| Low | 感谢信 + 荣誉榜 |

*注：奖励金额取决于漏洞质量和报告质量*

---

## 安全更新政策

### 更新发布

- **紧急更新**：Critical级别漏洞，24-48小时内发布
- **常规更新**：High/Medium级别，按月度计划发布
- **安全公告**：所有安全更新都会发布安全公告

### 通知方式

安全更新将通过以下渠道通知：

1. GitHub Security Advisories
2. 项目邮件列表
3. 项目文档网站
4. 版本发布说明

### 订阅安全通知

订阅安全更新通知：

```bash
# 观看 GitHub 仓库
# 设置 -> Notifications -> Custom -> Security alerts

# 或加入邮件列表
curl -X POST https://example.com/subscribe-security \
  -d "email=your-email@example.com"
```

---

## 安全最佳实践

### 部署安全

#### 1. 环境变量保护

```bash
# 使用 .env 文件存储敏感配置
# 确保 .env 在 .gitignore 中

# 设置适当的文件权限
chmod 600 .env
chmod 700 data/
```

#### 2. 数据库安全

```bash
# 设置数据库文件权限
chmod 600 data/db/intelligence.db

# 定期备份
cp data/db/intelligence.db data/backup/intelligence-$(date +%Y%m%d).db
```

#### 3. API密钥管理

```bash
# 使用环境变量，不要硬编码
export OPENAI_API_KEY="your-key-here"
export ANTHROPIC_API_KEY="your-key-here"

# 定期轮换密钥
# 建议每90天更换一次
```

### 运行安全

#### 1. 输入验证

所有用户输入都经过Pydantic模型验证：

```python
from pydantic import BaseModel, validator

class UserInput(BaseModel):
    query: str

    @validator('query')
    def validate_query(cls, v):
        # 防止注入攻击
        if any(char in v for char in [';', '--', '/*']):
            raise ValueError('Invalid characters in query')
        return v
```

#### 2. SQL注入防护

使用SQLAlchemy ORM，避免原始SQL拼接：

```python
# 安全的查询方式
results = session.query(Item).filter(Item.title == user_input).all()

# 避免的方式
# results = session.execute(f"SELECT * FROM items WHERE title = '{user_input}'")
```

#### 3. XSS防护

Web层自动转义所有输出：

```python
from markupsafe import escape

# 自动转义
safe_output = escape(user_input)
```

### 网络安全

#### 1. CORS配置

```python
# 生产环境配置严格的CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://your-domain.com"],  # 明确指定域名
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
```

#### 2. 安全头部

```python
# 添加安全头部
@app.middleware("http")
async def add_security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response
```

---

## 安全扫描

### 自动化安全扫描

项目配置了GitHub Actions自动安全扫描：

- **Bandit**：Python代码安全扫描
- **Safety**：依赖漏洞扫描
- **pip-audit**：依赖审计
- **GitLeaks**：密钥泄露检测

### 本地安全扫描

运行本地安全扫描：

```bash
# 运行所有安全扫描
./scripts/security-check.sh

# 仅运行 Bandit
./scripts/security-check.sh bandit

# 仅运行 Safety
./scripts/security-check.sh safety

# 仅运行 pip-audit
./scripts/security-check.sh audit
```

### 扫描报告

扫描报告将保存在 `security-reports/` 目录：

```
security-reports/
├── bandit-report-YYYYMMDD_HHMMSS.json
├── safety-report-YYYYMMDD_HHMMSS.json
├── pip-audit-report-YYYYMMDD_HHMMSS.json
└── security-summary-YYYYMMDD_HHMMSS.md
```

---

## 安全合规

### 合规标准

本项目遵循以下安全标准：

- **OWASP Top 10**：防范最常见的Web安全威胁
- **CWE/SANS Top 25**：防范常见软件安全缺陷
- **Python Security Best Practices**：Python安全编码规范

### 依赖安全

- 所有依赖都经过安全扫描
- 定期更新依赖到最新安全版本
- 使用 `pip-audit` 监控已知漏洞

---

## 联系方式

### 安全团队

- **邮箱**: security@example.com
- **PGP公钥**: [下载公钥](https://example.com/pgp-key.asc)
- **响应时间**: 24小时内（Critical）/ 72小时内（High）

### 一般问题

对于非安全问题，请使用：

- **GitHub Issues**: https://github.com/your-org/intel-weekly/issues
- **邮件**: support@example.com
- **文档**: https://docs.example.com

---

## 安全公告历史

| 日期 | 公告ID | 严重程度 | 描述 | 修复版本 |
|------|--------|----------|------|----------|
| 2024-01-15 | GHSA-xxxx | Medium | 依赖库漏洞 | v2.1.1 |
| 2023-12-01 | GHSA-yyyy | Low | 配置问题 | v2.0.5 |

---

## 致谢

感谢以下安全研究人员对本项目安全做出的贡献：

- [研究人员姓名] - [发现的漏洞类型]

---

*最后更新: 2024年*

*本安全政策遵循 [Coordinated Vulnerability Disclosure](https://www.cisa.gov/coordinated-vulnerability-disclosure-process) 标准*
