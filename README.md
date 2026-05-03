# AI Code Review Agent

基于多智能体协作的自动化代码审查系统，利用大语言模型（LLM）对代码进行全面分析，涵盖安全漏洞检测、性能瓶颈识别、代码质量评估及自动重构建议。

## 目录

- [功能特性](#功能特性)
- [系统架构](#系统架构)
- [技术栈](#技术栈)
- [项目结构](#项目结构)
- [环境要求](#环境要求)
- [安装指南](#安装指南)
- [配置说明](#配置说明)
- [运行项目](#运行项目)
- [使用说明](#使用说明)
- [API 文档](#api-文档)
- [贡献指南](#贡献指南)
- [许可证](#许可证)

## 功能特性

### 多智能体协作审查

系统由 5 个专业化 AI Agent 协同工作，由 Coordinator Agent 统一调度：

| Agent | 职责 | 检测范围 |
|-------|------|----------|
| **AnalyzerAgent** | 代码意图分析 | 变更意图理解、架构影响评估、兼容性分析、依赖关系识别 |
| **SecurityAgent** | 安全漏洞扫描 | SQL 注入、XSS、CSRF、路径遍历、硬编码密钥、弱加密、命令注入 |
| **PerformanceAgent** | 性能问题检测 | 嵌套循环、内存泄漏、同步阻塞、N+1 查询、字符串拼接、缓存缺失 |
| **ReviewerAgent** | 代码质量审查 | 命名规范、代码异味、错误处理、文档缺失、可维护性评分 |
| **RefactorAgent** | 重构建议生成 | 自动生成修复代码、风险评估、破坏性变更检测、测试建议 |

### Git 集成

- **GitHub Webhook** — 监听 Pull Request 事件（opened / synchronize / reopened）
- **GitLab Webhook** — 监听 Merge Request 事件（opened / reopened / updated）
- **轮询模式** — 定时拉取仓库 PR/MR 列表，支持多仓库/多项目
- **Webhook 签名验证** — GitHub HMAC-SHA256 / GitLab Token 验证

### Web 管理界面

- 仪表盘：统计概览、问题严重程度分布、最近审查记录
- 代码审查：在线提交代码并查看审查结果
- 审查记录：浏览历史审查详情
- 代理状态：实时查看各 Agent 和 Git Listener 运行状态

### 其他特性

- 支持 8 种编程语言：Python、JavaScript、TypeScript、Java、Go、Rust、C++、C
- 问题按严重程度分级：CRITICAL / HIGH / MEDIUM / LOW / INFO
- 自动去重与优先级排序
- SQLAlchemy 持久化存储
- 异步并发执行，审查效率高
- 自动重试机制（指数退避策略）

## 系统架构

```
┌─────────────────────────────────────────────────┐
│                  Web Frontend                    │
│            (HTML / CSS / JavaScript)             │
└──────────────────────┬──────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────┐
│               FastAPI Server                      │
│         (REST API + 静态文件服务)                  │
└────────┬─────────────────────────┬──────────────┘
         │                         │
┌────────▼────────┐     ┌─────────▼──────────────┐
│  CoordinatorAgent│     │     GitListener         │
│  (任务编排中心)   │     │  (GitHub/GitLab 集成)    │
└──┬──┬──┬──┬──┬──┘     └────────────────────────┘
   │  │  │  │  │
   ▼  ▼  ▼  ▼  ▼
┌────┬────┬────┬────┬────┐
│分析 │安全 │性能 │审查 │重构 │  ← 并行执行
│Agent│Agent│Agent│Agent│Agent│
└────┴────┴────┴────┴────┘
         │
┌────────▼────────────────────────────────────────┐
│              SQLite Database                      │
│  (CodeReview / Finding / AgentSession / ...)      │
└─────────────────────────────────────────────────┘
```

**审查流程：**

1. CoordinatorAgent 接收审查请求
2. AnalyzerAgent 先行分析代码意图和架构影响
3. SecurityAgent、PerformanceAgent、ReviewerAgent 并行执行扫描
4. 汇总所有 Finding，按严重程度去重排序
5. RefactorAgent 对 CRITICAL/HIGH 级别问题生成重构建议
6. 输出结构化审查报告

## 技术栈

| 类别 | 技术 |
|------|------|
| **后端框架** | FastAPI + Uvicorn |
| **AI 模型** | Anthropic Claude (默认)、OpenAI GPT、DeepSeek |
| **数据库** | SQLAlchemy + SQLite |
| **数据验证** | Pydantic v2 |
| **Git 集成** | PyGithub、python-gitlab、httpx |
| **前端** | 原生 HTML / CSS / JavaScript（暗色主题） |
| **异步运行时** | asyncio |

## 项目结构

```
code-review-agent/
├── agents/                     # AI Agent 模块
│   ├── base_agent.py           # Agent 基类（LLM 调用、重试、注册中心）
│   ├── coordinator.py          # CoordinatorAgent（任务编排与聚合）
│   ├── analyzer_agent.py       # AnalyzerAgent（代码意图分析）
│   ├── security_agent.py       # SecurityAgent（安全漏洞扫描）
│   ├── performance_agent.py    # PerformanceAgent（性能问题检测）
│   ├── reviewer_agent.py       # ReviewerAgent（代码质量审查）
│   └── refactor_agent.py       # RefactorAgent（重构建议生成）
├── database/
│   └── models.py               # SQLAlchemy 数据模型与数据库管理
├── git_integration/
│   ├── git_listener.py         # Git 监听器（轮询 + Webhook 事件处理）
│   └── webhook_handler.py      # Webhook 签名验证与 Payload 解析
├── web/
│   └── api.py                  # FastAPI 路由定义与业务逻辑
├── static/                     # 前端静态资源
│   ├── index.html              # 主页面
│   ├── style.css               # 样式文件
│   └── app.js                  # 前端交互逻辑
├── main.py                     # 应用入口
├── config.yaml                 # 应用配置文件
├── requirements.txt            # Python 依赖清单
├── .env.example                # 环境变量模板
└── .env                        # 环境变量配置（需自行创建）
```

## 环境要求

- **Python** >= 3.10
- **pip**（Python 包管理器）
- 至少一个 AI API Key（Anthropic / OpenAI / DeepSeek）

## 安装指南

### 1. 克隆项目

```bash
git clone https://github.com/your-username/code-review-agent.git
cd code-review-agent
```

### 2. 创建虚拟环境（推荐）

```bash
python -m venv venv

# Windows
venv\Scripts\activate

# macOS / Linux
source venv/bin/activate
```

### 3. 安装依赖

```bash
pip install -r requirements.txt
```

### 4. 配置环境变量

```bash
cp .env.example .env
```

编辑 `.env` 文件，填入你的 API Key（详见 [配置说明](#配置说明)）。

## 配置说明

### 环境变量（.env）

```env
# ===== AI API 密钥（至少配置一个） =====

# Anthropic（推荐）
ANTHROPIC_API_KEY=sk-ant-xxxxxxxxxxxxxxxxxxxx

# OpenAI
OPENAI_API_KEY=sk-xxxxxxxxxxxxxxxxxxxx

# DeepSeek（国内可用，性价比高）
DEEPSEEK_API_KEY=sk-xxxxxxxxxxxxxxxxxxxx

# ===== Git 集成（可选） =====
GITHUB_TOKEN=ghp_xxxxxxxxxxxxxxxxxxxx
GITLAB_TOKEN=glpat-xxxxxxxxxxxxxxxxxxxx
WEBHOOK_SECRET=your_webhook_secret_here

# ===== 服务器配置 =====
DATABASE_URL=sqlite:///./code_review.db
HOST=0.0.0.0
PORT=8000
```

### 应用配置（config.yaml）

| 配置项 | 说明 | 默认值 |
|--------|------|--------|
| `anthropic.model` | Claude 模型名称 | `claude-3-5-sonnet-20241022` |
| `openai.model` | GPT 模型名称 | `gpt-4-turbo-preview` |
| `agents.max_concurrent` | 最大并发 Agent 数 | `5` |
| `agents.timeout_seconds` | Agent 超时时间（秒） | `300` |
| `agents.retry_attempts` | 失败重试次数 | `3` |
| `review.max_file_size_kb` | 单文件最大审查大小（KB） | `512` |
| `review.supported_languages` | 支持的编程语言列表 | Python, JS, TS, Java, Go, Rust, C++, C |
| `git.github.poll_interval_seconds` | GitHub 轮询间隔（秒） | `60` |
| `git.gitlab.poll_interval_seconds` | GitLab 轮询间隔（秒） | `60` |
| `web.host` | 监听地址 | `0.0.0.0` |
| `web.port` | 监听端口 | `8000` |

## 运行项目

```bash
python main.py
```

启动成功后访问 http://localhost:8000 即可打开 Web 管理界面。

## 使用说明

### Web 界面操作

1. **仪表盘** — 查看审查统计和最近记录
2. **代码审查** — 粘贴代码，选择语言，点击"开始审查"
3. **审查记录** — 浏览所有历史审查，点击查看详情
4. **代理状态** — 查看各 Agent 和 Git Listener 运行状态

### API 调用示例

**提交代码审查：**

```bash
curl -X POST http://localhost:8000/api/review \
  -H "Content-Type: application/json" \
  -d '{
    "code": "def login(username, password):\n    query = \"SELECT * FROM users WHERE name=\" + username\n    cursor.execute(query)\n    return cursor.fetchone()",
    "file_path": "auth.py",
    "language": "python"
  }'
```

**查询审查记录：**

```bash
curl http://localhost:8000/api/reviews?limit=10&status=completed
```

**查看统计信息：**

```bash
curl http://localhost:8000/api/stats
```

### GitHub Webhook 配置

1. 进入 GitHub 仓库 → Settings → Webhooks → Add webhook
2. Payload URL: `http://your-server:8000/api/webhook/github`
3. Content type: `application/json`
4. Secret: 填写 `.env` 中的 `WEBHOOK_SECRET`
5. 事件选择: `Pull requests`

### GitLab Webhook 配置

1. 进入 GitLab 项目 → Settings → Webhooks → Add webhook
2. URL: `http://your-server:8000/api/webhook/gitlab`
3. Secret token: 填写 `.env` 中的 `WEBHOOK_SECRET`
4. 事件选择: `Merge request events`

## API 文档

启动服务后访问 http://localhost:8000/docs 可查看 FastAPI 自动生成的交互式 API 文档（Swagger UI）。

### 端点一览

| 方法 | 路径 | 说明 |
|------|------|------|
| `GET` | `/` | 主页（Web 界面） |
| `GET` | `/health` | 健康检查 |
| `POST` | `/api/review` | 提交代码审查 |
| `GET` | `/api/reviews` | 查询审查记录（支持分页与状态过滤） |
| `GET` | `/api/reviews/{id}` | 查询审查详情 |
| `GET` | `/api/stats` | 获取统计数据 |
| `POST` | `/api/webhook/github` | GitHub Webhook 回调 |
| `POST` | `/api/webhook/gitlab` | GitLab Webhook 回调 |
| `GET` | `/api/agents/status` | Agent 运行状态 |
| `GET` | `/api/listener/status` | Git Listener 状态 |
| `POST` | `/api/listener/github/repo` | 添加 GitHub 仓库监听 |
| `POST` | `/api/listener/gitlab/project` | 添加 GitLab 项目监听 |

### 审查结果响应结构

```json
{
  "task_id": "uuid",
  "status": "completed",
  "total_findings": 5,
  "findings_by_severity": {
    "CRITICAL": 1,
    "HIGH": 2,
    "MEDIUM": 1,
    "LOW": 1
  },
  "findings_by_type": {
    "security": 2,
    "performance": 1,
    "code_quality": 2
  },
  "findings": [
    {
      "issue_type": "security",
      "severity": "CRITICAL",
      "title": "SQL Injection vulnerability",
      "description": "...",
      "file_path": "auth.py",
      "line_number": 2,
      "code_snippet": "query = \"SELECT * FROM users WHERE name=\" + username",
      "suggestion": "Use parameterized queries instead of string concatenation",
      "rule_id": "SEC_SQL_INJECTION_001",
      "confidence": 0.95
    }
  ],
  "summary": "Intent: ... | Issues: 1 CRITICAL, 2 HIGH, 1 MEDIUM, 1 LOW",
  "refactoring_suggestions": [...],
  "completed_at": "2024-01-01T00:00:00"
}
```

## 贡献指南

欢迎贡献代码、报告问题或提出改进建议。

### 开发流程

1. Fork 本仓库
2. 创建功能分支：`git checkout -b feature/your-feature`
3. 提交更改：`git commit -m "feat: add your feature"`
4. 推送分支：`git push origin feature/your-feature`
5. 创建 Pull Request

### 提交规范

遵循 [Conventional Commits](https://www.conventionalcommits.org/) 规范：

- `feat:` 新功能
- `fix:` Bug 修复
- `docs:` 文档更新
- `refactor:` 代码重构
- `test:` 测试相关
- `chore:` 构建/工具链变更

### 添加新 Agent

1. 在 `agents/` 目录下创建新文件，继承 `BaseAgent`
2. 实现 `_execute` 方法
3. 在 `agents/coordinator.py` 中注册新 Agent
4. 更新 Agent 工厂方法（`agents/base_agent.py` 中的 `AgentFactory`）

## 许可证

本项目采用 [MIT License](LICENSE) 开源许可证。

---

<p align="center">
  如有问题或建议，请提交 <a href="../../issues">Issue</a>
</p>
