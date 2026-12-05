# ExamPilot 开发约束

开始修改前请先阅读 `CONTRIBUTING.md` 及 `docs/development/` 下的 `team-ownership.md`、`project-structure.md`、`interface-contracts.md`（v2.0）。

## 团队职责

| 主责人 | 目录与交付 |
|---|---|
| 佘沐繁 | `application/agents`、`workflows`、`schemas/agent`；三个 Agent 的 Prompt、生成策略、LangGraph 编排与集成统筹 |
| 王塬鑫 | `frontend/`；Vue 页面、交互、API 类型、Mock、轮询与前端单测 |
| 黄茂军 | `entrypoints`、`application/services`、`ports`、`tool_gateway`、`schemas/api`、`domain`、`infrastructure`、`migrations`、`deploy` |
| 张贯一 | `tests/`、`.github/workflows/`；契约/集成/E2E/安全/性能测试、评估、CI 与验收 |

禁止跨模块擅自修改；涉及依赖、数据库迁移或共享契约变更时，须经提供者、受影响消费者与 QA 确认。

## 架构与契约约定

- 分层依赖：`entrypoints` → `application` → `domain`；`infrastructure` 实现 `application/ports`，由 `app/bootstrap.py` 装配。
- `application` 与 Agent 不导入具体 ORM/基础设施；`domain` 保持纯函数，无数据库、HTTP、文件或模型 I/O。
- API 与 Worker 共用同一 Python 工程、独立进程运行；三个 Agent 与 LangGraph 位于 `application` 层。
- 技术栈固定为 PostgreSQL + pgvector、PostgreSQL 持久任务队列、PyMuPDF、本地 `multilingual-e5-small`。禁止引入 Redis、Celery、额外向量库或独立 Agent 微服务。
- 接口定义以 `docs/development/interface-contracts.md` v2.0 与 `contracts/openapi.yaml` 为准：HTTP 同源 `/api`、camelCase；内部/Agent DTO 为 snake_case，根 Agent `schema_version="1.0"`。修改 `contracts/openapi.yaml` 后在前端运行 `npm run contracts:generate` 同步 TS 类型。
- 规范歧义记录在 `docs/development/contract-review.md`，不静默更改业务规则。

## 核心业务规则（CR-01–05）

- **CR-01**：自动知识点通过结构与来源校验即可使用，人工复核可选；人工无来源知识点可手动复习，不可自动出题。
- **CR-02**：PDF 解析/切片/检索/来源定位为 P0，课程答疑为 P1；PDF ≤20 MiB、≤50 页，扫描 OCR 不属 P0。
- **CR-03**：单学生/双课程/两周为验收场景，需同时保证账号隔离、多用户并发及全局最多 3 个并发 AI Job。
- **CR-04**：交卷同一事务保存答卷并更新指标，不自动改写当前日历；自评优先、其次最近有效测验，`unknown` 不是 0 分；任务进度与掌握记录分离。
- **CR-05**：初次计划、手动改期、重规划均先生成草案，经用户显式确认且服务端复核版本/输入/来源/进度/硬约束后原子发布；失败、拒绝或取消保留旧版本。
- 诊断允许跳过或暂缓，不设强制关卡；可选诊断不计必做完成率。
- 排程器与校验器共用确定性硬约束规则；未找到排法不等于已证明不可行；`taskKey` 跨版本稳定，每学生至多一个 active 版本。
- 私有资源按会话用户验权，跨用户与不存在均返回 404；Agent 仅使用白名单只读工具，禁止确认计划、删除或直接写库。
- 本地 E5 保持 384 维、归一化、`query:`/`passage:` 前缀；切片 384 tokens、重叠 64、不跨页；真实模型调用前验授权、预算与费率，日志不输出密钥、Token 或私有原文。

## 工程与安全

- 不下载模型权重、不调用收费 API、不提交密钥/私有 PDF/用户数据/模型缓存。
- 未实现接口明确报错，不返回伪造业务成功或以内存队列冒充 PostgreSQL 队列。
- 不改写四份原始基线文档；禁止破坏性 Git/数据库操作及未经确认的自动 commit/push。
