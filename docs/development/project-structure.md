# ExamPilot 工程目录与模块设计

> Engineering Baseline v1.0 · 团队评审稿  
> 依据：Idea Submission §5–6；Design §2.1–2.4（ADR-01–07）、§3、§8。架构与技术选型为已设计基线；以下目录、包名、文件名为建议实现映射，不是原 Design 的逐字目录。与 [team-ownership.md](team-ownership.md)、[interface-contracts.md](interface-contracts.md) 配套。

## 1. 架构与技术边界

采用 Monorepo + 分层模块化单体。前端构建为静态文件，API 与 Worker 使用同一 Python 代码库、不同进程入口，业务及领域规则共用。不为三个 Agent 各自部署服务，不引入 Redis/Celery 或独立向量数据库作为首版前置依赖。

| 层次 | Design 已确定技术或职责 | 工程位置 |
|---|---|---|
| 表示层 | Vue 3、TypeScript、Element Plus、FullCalendar | `frontend/` |
| 接入层 | FastAPI REST、会话识别、后台任务入口 | `backend/app/entrypoints/` |
| 应用层 | 四组业务用例、LangGraph、三个 Agent、工具网关、端口 | `backend/app/application/` |
| 领域层 | 来源有效性、评分、掌握依据选取、确定性排程/发布校验 | `backend/app/domain/` |
| 基础设施层 | SQLAlchemy、PostgreSQL/pgvector、PyMuPDF、私有 PDF 卷、本地 multilingual-e5-small、任务队列、外部 LLM API | `backend/app/infrastructure/` |
| 部署 | Docker Compose、HTTPS 反向代理、API、Worker、数据库 | `deploy/`、`compose.yaml` |

```mermaid
flowchart TD
  B[Browser] --> P[HTTPS reverse proxy]
  P -->|Static assets| F[Vue build]
  P -->|/api| A[FastAPI process]
  A --> S[Shared application services]
  A --> Q[(PostgreSQL jobs)]
  Q --> W[Worker process]
  W --> G[LangGraph workflows / Agents]
  G --> S
  G --> T[Authorized tool gateway]
  T --> S
  S --> D[Pure domain rules]
  S --> I[Infrastructure adapters]
  I --> DB[(PostgreSQL + pgvector)]
  I --> V[(Private PDF volume)]
  I --> L[Authorized external LLM API]
```

图表达运行依赖。应用层不直接依赖具体基础设施实现；实际装配通过入口完成。Agent 的授权读工具和建议输出均经过应用服务，不具有计划确认或资料删除工具权限。

## 2. 推荐目录树

```text
ExamPilot/
├── frontend/                       # 王塬鑫
│   ├── src/
│   │   ├── api/                    # HTTP client、接口适配
│   │   ├── types/                  # 从契约生成或同步的 TS 类型
│   │   ├── mocks/                  # 可切换的契约 Mock
│   │   ├── views/                  # 页面入口
│   │   │   ├── auth/
│   │   │   ├── overview/
│   │   │   ├── courses/
│   │   │   ├── materials/
│   │   │   ├── assessments/
│   │   │   ├── plans/
│   │   │   ├── progress/
│   │   │   └── questions/           # P1
│   │   ├── components/
│   │   ├── layouts/
│   │   ├── router/
│   │   ├── stores/
│   │   ├── composables/            # 任务轮询等可复用逻辑
│   │   ├── assets/
│   │   └── utils/
│   ├── tests/unit/
│   ├── package.json
│   └── package-lock.json
├── backend/
│   ├── app/
│   │   ├── entrypoints/            # 黄茂军
│   │   │   ├── api/
│   │   │   │   ├── main.py
│   │   │   │   ├── routes/
│   │   │   │   ├── dependencies.py
│   │   │   │   └── errors.py
│   │   │   └── worker/
│   │   │       ├── main.py
│   │   │       └── dispatcher.py
│   │   ├── application/
│   │   │   ├── services/           # 黄茂军：四组用例与事务协调
│   │   │   │   ├── accounts_courses/
│   │   │   │   ├── materials_knowledge/
│   │   │   │   ├── assessments_mastery/
│   │   │   │   ├── plans_execution/
│   │   │   │   └── jobs/
│   │   │   ├── ports/              # 黄茂军：仓储、工具、模型、队列抽象
│   │   │   ├── schemas/            # 黄茂军主责，Agent 模型由佘沐繁主责
│   │   │   │   ├── api/
│   │   │   │   └── agent/
│   │   │   ├── tool_gateway/       # 黄茂军：授权上下文与白名单
│   │   │   ├── agents/             # 佘沐繁：三个 Agent 全部实现
│   │   │   │   ├── knowledge/
│   │   │   │   ├── assessment/
│   │   │   │   ├── planning/
│   │   │   │   └── common/         # Prompt、生成策略与结构化结果处理
│   │   │   └── workflows/          # 佘沐繁
│   │   │       ├── material_processing.py
│   │   │       ├── assessment_generation.py
│   │   │       ├── plan_generation.py  # 初次规划与重规划共用
│   │   │       └── state.py
│   │   ├── domain/                 # 黄茂军：无 I/O 的业务规则
│   │   │   ├── entities/
│   │   │   ├── source_validity.py
│   │   │   ├── scoring.py
│   │   │   ├── mastery.py
│   │   │   ├── scheduling/
│   │   │   │   ├── scheduler.py
│   │   │   │   └── validator.py
│   │   │   └── publication.py
│   │   ├── infrastructure/         # 黄茂军：具体技术实现
│   │   │   ├── db/
│   │   │   │   ├── models/
│   │   │   │   ├── repositories/
│   │   │   │   └── session.py
│   │   │   ├── storage/
│   │   │   ├── pdf/
│   │   │   ├── retrieval/
│   │   │   ├── embeddings/
│   │   │   ├── job_queue/
│   │   │   └── llm/
│   │   ├── config.py
│   │   └── bootstrap.py             # 依赖装配，API / Worker 共用
│   ├── migrations/                 # SQLAlchemy 迁移（建议 Alembic）
│   ├── tests/unit/                 # 对应模块开发者负责
│   ├── pyproject.toml
│   └── Dockerfile                  # API / Worker 使用共同镜像
├── contracts/                      # 跨模块协作契约
│   ├── openapi.yaml
│   ├── agent/                      # 版本化 JSON Schema
│   └── examples/                   # 成功/失败/冲突固定样例
├── tests/                          # 张贯一
│   ├── contract/
│   ├── integration/
│   ├── e2e/
│   ├── security/
│   ├── performance/
│   └── fixtures/
├── evaluation/                     # 张贯一
│   ├── datasets/                   # 合法、脱敏样例或获取说明
│   ├── knowledge/
│   ├── assessment/
│   ├── planning/                   # 规划建议质量与重规划解释
│   ├── scheduling/                 # CP-SAT 对照与硬约束验证
│   └── retrieval/                  # P0 来源；P1 答疑另计
├── docs/
│   ├── requirements/               # 经批准的 SRS/需求变更记录
│   ├── design/                     # Design/ADR 引用或获准的副本
│   ├── development/
│   │   ├── team-ownership.md
│   │   ├── interface-contracts.md
│   │   └── project-structure.md
│   └── testing/                    # 追踪矩阵、验收与评估报告
├── deploy/                         # 黄茂军：反向代理等部署配置
├── .github/
│   ├── workflows/                  # 张贯一：CI
│   ├── ISSUE_TEMPLATE/
│   ├── PULL_REQUEST_TEMPLATE.md
│   └── CODEOWNERS
├── compose.yaml
├── .env.example
├── .gitignore
├── AGENTS.md
├── CONTRIBUTING.md
└── README.md
```

只初始化实际需要的目录；空目录无需为了形式批量生成。现有 UI 原型先评估复用，避免推倒重写。锁文件、迁移工具、具体入口方式需在 Sprint 0 统一。

## 3. 后端模块责任与依赖规范

| 模块 | 输入 | 输出/责任 | 禁止 |
|---|---|---|---|
| `entrypoints/api` | HTTP 请求、认证会话 | 调应用用例、HTTP 状态、DTO | 在路由中堆业务逻辑、直接访问 Agent Prompt |
| `entrypoints/worker` | 已持久化 Job 及租约/代次 | 分发任务、调用工作流、记录运行结果 | 使用无持久化线程代替任务队列 |
| `application/services` | 可信用户上下文、业务命令 | 权限、事务、任务登记、结果校验与正式保存 | 重复实现领域规则 |
| `application/ports` | 抽象协议 | 仓储、解析、检索、模型与队列接口 | 依赖具体 SQL/HTTP 实现 |
| `application/tool_gateway` | 任务上下文、白名单工具参数 | 受限只读结果与来源定位 | 暴露跨用户查询、正式计划写入工具 |
| `application/agents` | 合法摘要/片段、受限工具 | Pydantic 结构化建议 | 访问 ORM、决定最终分数、写入正式计划 |
| `application/workflows` | 业务任务输入及运行阶段 | LangGraph 阶段、草案、可恢复错误 | 将诊断设为规划强制关卡、另建权威业务状态 |
| `domain` | 纯业务对象 | 来源/评分/掌握/排程/发布判定 | 数据库、HTTP、LLM、文件 I/O |
| `infrastructure` | 应用端口 | SQL、文件、向量、任务与外部服务适配 | 自行决定业务授权及发布条件 |

导入方向：入口 → 应用 → 领域；基础设施实现应用定义的端口；`bootstrap.py` 负责装配。应用服务与工作流的双向调用通过端口、注入或上层编排避免循环依赖。API 和 Worker 使用同一份 Schema、服务和校验器。

### 3.1 数据模型与持久化

Design 图3-1/3-2 是领域关系依据。建议按资料/知识、测验/掌握、计划/任务/进度、账号/课程、Job/授权等聚合组织 ORM；不得由前端、Agent 自行创建第二套数据库模型。使用独立 DTO 隔离数据库字段，数据库迁移与代码在同一个 PR 中审查。

- 所有私有数据可追溯到学生账号与业务归属；资料片段与来源有效状态同库存储。未发布或已删除片段不可用于正式检索。资料处理工作流可以读取本 Job、本资料修订的暂存页片段生成知识点；该读取能力不开放给诊断、其他 Job 或通用检索。发布时复核归属、来源和代次。
- `taskKey` 是跨计划版本稳定的任务身份；计划快照与学习进度分离；一个学生最多一个当前计划版本。事务提交、唯一性约束和幂等性共同保障发布一致性。
- Job 是后台执行记录，不是计划版本。持久化阶段、输入修订号、租约和处理代次；旧执行者不允许发布结果。全局限制 3 个同时运行的 AI 作业。
- 正式领域对象的字段和约束以 Design 与评审后的迁移为准，目录树不等于数据库表定义。

### 3.2 领域算法

`domain/scheduling/` 由同一组确定性规则服务初次生成、重规划和手动改期。先处理依赖满足的任务；按考试截止、课程优先级、掌握情况排序，以任务 ID 打破并列，选择最早可用连续时段。按学生时区的自然日累计分钟数，校验可用时段、重叠、每日上限、考试截止与任务依赖。算法没找到方案不等同于证明不可行；CP-SAT 仅作为 Part III 对照评估的建议实现。

## 4. 运行与部署结构

| 运行单元 | 职责 | 暴露范围 |
|---|---|---|
| Reverse proxy | HTTPS、静态资源、`/api` 转发 | 浏览器访问入口 |
| API | 同步业务查询/命令、登记后台 Job、查询状态 | 由反向代理访问 |
| Worker | 从 PostgreSQL 领取任务，执行解析/嵌入/Agent 工作流 | 私有网络，不对浏览器开放 |
| PostgreSQL + pgvector | 业务记录、向量、任务队列、版本 | 私有网络 |
| PDF 私有卷 | 原始资料，仅授权接口读取 | API/Worker 按需挂载 |
| 外部 LLM | 经授权的模型生成 | Worker 通过 HTTPS 出站 |

开发阶段可采用 Vite 本地启动 + API/Worker 本地进程 + Docker PostgreSQL，或统一 Compose。建议端口：5173/8000/5432，仅限本地开发；正式部署 DB 与 Worker 不暴露公网。部署启动目标 `docker compose up -d --build`，须在实现后验证。首次启动需执行迁移、确认 pgvector 扩展与嵌入模型缓存；反向代理/证书方式待团队确定。

## 5. 配置与运行数据

建议根 `.env.example` 仅含变量名和非敏感示例：数据库连接、LLM 模型/端点/密钥占位、嵌入模型、私有存储路径、AI 任务并发/预算、日志级别。模型密钥不得进入 `frontend/` 或 `VITE_*`。真实 `.env`、日志、上传 PDF、数据库卷、模型缓存和本地生成结果不提交。可共享的脱敏测试 fixture 需确认授权，避免用真实课程 PDF 作为默认仓库资产。

## 6. 契约与测试位置

OpenAPI 记录对外接口；Agent DTO 在 `application/schemas/agent/` 维护，导出 JSON Schema 至 `contracts/agent/`；通过 CI 检查导出文件与定义一致，避免手工维护两套真源。业务单元测试与产品模块对应；系统测试、质量评估独立于产品代码。各模块 owner 负责更新对应测试，QA 负责独立验收。

## 7. 初始化顺序与验收

1. 建立仓库、文档和共享契约；确定 Python/Node/包管理工具、代码格式和迁移方式。
2. 复用已有前端原型，建立真实 API 请求入口与可切换 Mock；后端建立空壳 API/Worker、数据库迁移与最小 Job。
3. Agent 以 Fake 工具运行；后端以 Fake Agent 输出校验/保存；QA 以固定 fixture 测试。
4. 接入真实 pgvector/PDF/模型适配器，逐步替换 Mock；形成一次 API 登记 → Worker 领取 → 结果写入 → 页面轮询 smoke test。
5. 在干净环境验证 clone、依赖安装、迁移、启动和测试；正式开始各自 Issue。

本文件定义的是目标工程结构，不代表仓库、依赖或服务已经实际创建。具体技术版本以及尚未验证的运行配置记录在 README 和相应 Issue 中。
