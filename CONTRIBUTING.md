# ExamPilot 开发协作规范（Contributing Guide）

> Engineering Baseline v1.0 · 团队评审稿  
> 依据：Idea Submission §6.1–6.3、SRS §4.1/4.4/7.4、Design §4.7/§8。本文将已约定的一周 Scrum、Issues、PR、持续测试转化为具体工程规则。分支、审查、格式工具等为拟定团队约定，评审通过后执行。

## 1. 仓库与权限

- 使用单一 `ExamPilot` 仓库，建议初期 Private；由项目负责人创建并邀请三位成员。是否公开及 License 由全组确定，课程资料、个人信息、密钥不得因仓库私有就随意上传。
- `main` 为唯一长期集成分支，保持可启动、可测试；不设置按成员划分的长期分支或额外 develop 分支。以 Issue 为单位建立短期分支。
- 建议在 GitHub Settings 中保护 `main`：必须经 PR、至少一位非作者审查、必需 CI 通过、解决审查意见、禁止 force push 与删除。对共享契约要求实际受影响的负责人同意；CODEOWNERS 的一个 approval 不代表所有接口消费者都同意。
- GitHub 私有仓库是否能强制执行相关功能取决于账号/仓库方案；若不能启用，用团队约定人工执行，由合并者检查审查和 CI，不为开启功能而公开敏感仓库。
- 开启 squash merge 与合并后删除分支（建议）；不得将临时实验或未验证的代码直接合入 main。

## 2. 角色与所有权

详见 [团队职责](docs/development/team-ownership.md)。跨模块修改需先沟通；目录主责不禁止其他成员协作，但必须审查。以下是建议的 `.github/CODEOWNERS` 模板（替换所有占位 GitHub 用户名且确保具备相应仓库权限后使用）：

```text
*                                         @LEAD
/frontend/                                @FRONTEND
/backend/                                 @BACKEND
/backend/app/application/agents/           @LEAD
/backend/app/application/workflows/        @LEAD
/backend/app/application/schemas/agent/    @LEAD @BACKEND
/contracts/                               @LEAD @BACKEND
/contracts/openapi.yaml                   @BACKEND @FRONTEND
/contracts/agent/                         @LEAD @BACKEND
/contracts/examples/                      @QA
/tests/                                   @QA
/evaluation/                              @QA
/docs/testing/                            @QA
/.github/workflows/                       @QA @LEAD
/.github/CODEOWNERS                       @LEAD
/deploy/                                  @BACKEND
/compose.yaml                             @BACKEND
/.env.example                             @BACKEND
```

`LEAD`=佘沐繁，`FRONTEND`=王塬鑫，`BACKEND`=黄茂军，`QA`=张贯一。CODEOWNERS 仅声明责任和审查请求，不提供目录访问隔离。具体规则以团队评审结果为准。

## 3. 开发前准备

项目负责人提交工程文档与最小骨架；前后端负责人确认依赖版本；测试负责人创建 CI 和 fixture。所有成员必须独立完成 clone、依赖安装、数据库迁移、启动与 smoke test，才能领取具体业务任务。

```bash
git clone <repository-url>
cd ExamPilot
git switch main
git pull --ff-only origin main
```

环境建议（非原 Design 强制版本）：统一 Python 3.12（先确认 LangGraph、PyMuPDF、嵌入模型等兼容性）、兼容项目依赖的 Node LTS、npm、一个 Python 包管理方式（uv 或 pip，评审后选定）、Docker Compose。明确实际版本并写入 README 与项目配置/锁文件；不混用包管理器。统一 PostgreSQL+pgvector，不把 SQLite 当作最终集成数据库。提交 `.env.example`，本地复制为 `.env` 并填写配置，不提交实际密钥。

建议工具：Ruff（Python 格式与 lint）、pytest、ESLint/Prettier、TypeScript typecheck、前端单测工具（如 Vitest）、Playwright（E2E）。具体工具命令以初始化后的 README、package.json、pyproject.toml 为准；未实现前不声称已经可以运行。正式部署目标为 `docker compose up -d --build`，需实际验证迁移、API/Worker 和私有卷。

## 4. Git 分支与提交规范

| 类型 | 命名示例 |
|---|---|
| 功能 | `feat/23-material-processing` |
| 修复 | `fix/41-stale-draft` |
| 测试 | `test/32-scheduler-constraints` |
| 重构 | `refactor/agent-tools` |
| 文档 | `docs/api-contracts` |
| 工程 | `chore/setup-ci` |

每次从最新 main 开始，以 Issue 为单位开发：

```bash
git switch main
git pull --ff-only origin main
git switch -c feat/23-material-processing
# 编写代码，运行对应模块检查
git status
git diff
git add <changed-paths>
git commit -m "feat(materials): implement page-aware parsing"
git push -u origin feat/23-material-processing
```

与 main 同步时先保存/提交自己的工作：

```bash
git fetch origin
git merge origin/main
# 解决冲突，运行测试，再 push
```

建议共享功能分支使用 merge 同步；个人短期分支可自行 rebase，但不得改写他人共享历史，不得 force push main。冲突涉及共享 Schema、迁移或其他模块时，必须与对应负责人确认，不能盲目选择 ours/theirs。

Commit 格式建议 Conventional Commits：`type(scope): summary`。例如 `feat(agent): add planning output validation`、`fix(plans): preserve active version on conflict`、`test(security): reject cross-account retrieval`、`docs(api): clarify job polling`。一个提交表达一项逻辑修改；避免 `update`、`final` 或大量无关格式化与业务修改混在一起。Commit/PR 不包含真实资料、密钥或无关构建产物。

## 5. Issue 与 Sprint 管理

使用 GitHub Issues + Project 看板。推荐状态 Backlog → Ready → In Progress → In Review → Done；阻塞通过 `blocked` 标签和明确依赖记录。每周一个 Sprint，周初确认目标与可完成工作，周中至少一次联调，周末演示、交叉测试与回顾。四周交付节奏见团队职责文档。

Issue 标签建议：`P0/P1`、`frontend/backend/agent/rag/scheduler/qa`、`feature/bug/test/docs`。每项有唯一主责人，说明预计交付、需求关联和验收证据；复杂任务拆到1–3天可审查的粒度。不要用单一 Issue 表示整个前端或后端。

### Issue 模板

```markdown
## 需求关联
UC-04 / UC-05 / SC-02；P0

## 任务目标
实现确定性排程与未覆盖任务返回。

## 开发范围 / 不包含
- 输入候选任务和时间约束，输出可行安排或失败原因。
- 不实现 LLM 规划建议，不直接写入正式计划。

## 负责人 / 依赖
- Owner: @BACKEND
- Depends on: #<contract-issue>

## 验收标准
- [ ] 两门课程，依赖满足，任务不重叠。
- [ ] 不超每日上限，在考试开始前完成。
- [ ] 区分未找到排法与已证明不足。
- [ ] 单元和契约测试通过，PR 完成审查。

## 交付路径与验证命令
backend/app/domain/scheduling/；<actual-test-command>
```

## 6. Pull Request 流程

1. 开发者创建 Draft PR 或正式 PR，关联 Issue（`Closes #23` 仅用于完成该 Issue 的 PR）。说明范围、变化、测试结果与风险。
2. 至少一位其他成员审查；跨模块必须请求相应 owner。接口变更由提供者、所有受影响消费者及 QA 审查；数据库迁移由后端主责审查；Agent 安全与计划发布变更由 Agent、后端及 QA 共同确认。
3. 作者修复意见，补充实际测试结果；重大新提交需要复审。CI 失败不得当作已完成；若检查是基础设施故障，记录原因并由 QA 验证替代检查，修复 CI 后再正常合并。
4. 检查 main 可集成、无未解决意见、无敏感信息，再 squash merge；删除分支并更新 Issue/Project。PR 合并不等于验收完成，需符合 Issue 验收条件。

### PR 模板（可复制到 `.github/PULL_REQUEST_TEMPLATE.md`）

```markdown
## Summary
说明修改的功能、业务影响和目录。

## Related issue / requirement
Closes #...
UC / SC / CR / ADR: ...

## Contract / database / dependency changes
- [ ] 无共享契约变化，或已列明变更和消费者确认
- [ ] 迁移/依赖已同步更新，或不涉及

## Tests and evidence
实际执行的命令、通过/失败结果、必要截图或日志。
明确 Mock、真实模型、未运行测试的区别。

## Review checklist
- [ ] 仅修改本次任务范围，跨模块已沟通
- [ ] 通过相关单元/契约/集成检查
- [ ] 未泄漏密钥、私有 PDF、认证信息或用户数据
- [ ] 状态、错误、幂等和权限符合现有契约
- [ ] 更新相关文档及 Mock

## Risks / limitations / follow-ups
列出未完成项、已知问题及关联 Issue；无则注明。
```

### Definition of Done

功能有明确需求和验收证据；代码、Schema、迁移、文档及 Mock 同步；作者执行模块测试；对应 reviewer 审查；必要 CI 通过；无已知阻断性权限/一致性错误；合并后可在共享环境验证。Mock 通过不等于真实模型质量通过；未达到验收目标须如实记录。

## 7. 代码规范

### 7.1 Python / FastAPI / Agent

- 采用明确的类型注解、snake_case 函数/变量、PascalCase 类型、UPPER_CASE 常量；Pydantic DTO 与 ORM 模型分离。HTTP JSON camelCase，内部 DTO 采用统一 alias；以正式 Schema 为准。
- 路由只处理接入；应用层处理授权、事务和用例；领域逻辑无 I/O；基础设施实现端口。禁止 Agent 直接导入具体 ORM 仓储或执行写库工具。
- 同一规则只实现一次：排程校验、评分、来源有效性、掌握依据选择由服务/领域层共用。禁止通过前端或 Prompt 代替服务端硬约束。
- 模型调用集中在适配器，通过版本化输出 Schema 检查，配置从环境读取，明确超时、重试和成本；日志含 request/job ID、阶段、错误类型、耗时，不记录完整敏感资料和 Token。
- 业务异常类型化，不裸吞异常；对异步执行和重试保留已完成阶段，验证输入修订、代次与授权。外部调用不持有长数据库事务。
- 数据库变更必须提交迁移；不修改已共享运行的历史迁移来掩盖问题。迁移在独立测试库验证，避免对其他成员或正式数据执行破坏性操作。

### 7.2 Vue / TypeScript

- 组件 PascalCase、变量与函数 camelCase，使用 TypeScript 明确 DTO 类型，避免随意使用 `any`。
- HTTP 调用统一放 `src/api/`，页面组织交互，公共逻辑抽为 composables/components。契约错误统一处理，不在页面分散硬编码 URL、密钥、错误字符串。
- API 类型、状态枚举与契约同步，Mock 必须与真实接口兼容；Mock 开关显式区分，正式部署不得以静态假结果替代真实功能。
- 实现 loading、empty、failed、冲突、禁用重复提交；任务轮询在组件离开时清理，并支持重新加载恢复。不得因页面关闭默认取消后端 Job。
- 用户预览、拒绝及确认显式区分；当前计划只来自服务端权威版本；不提前覆盖日历，不把未测评/已跳过当低分。
- 按现有 Design 原型复用样式与交互，P0 优先；P1 页面可保留入口但不能误导为已实现。

### 7.3 安全与数据管理

`.gitignore` 建议覆盖 `.env`、`.env.*`（保留 `!.env.example`）、`node_modules/`、`dist/`、`.venv/`、`__pycache__/`、`.pytest_cache/`、`.ruff_cache/`、`*.log`、本地上传/数据库卷、模型缓存和测试运行报告临时文件。不要忽略应提交的锁文件、迁移、固定测试样例或经过脱敏批准的验收证据。不要使用过宽的 PDF 通配符误排正式设计材料；公开与否按数据授权决定。

密钥泄漏时立即撤销/轮换并通知团队，不能只删当前文件；处理历史记录须统一协调。外部模型授权、私有资源隔离、工具白名单和用户确认在服务端执行。不要上传真实课程资料作为未经授权的测试数据；不要在 Issue/PR 中贴含密钥或个人数据的日志。

## 8. CI 与自动化测试

QA 主责配置 `.github/workflows/`。建议 PR 与 main push 触发：

| 检查 | 责任方 | 最低要求 |
|---|---|---|
| 前端 lint/typecheck/build/unit | 前端 + QA | 能构建，类型及关键测试通过 |
| 后端 lint/unit | 后端、Agent + QA | 评分、排程、状态流转、Schema 测试通过 |
| 契约一致性 | 接口提供方 + QA | OpenAPI/Pydantic 导出、Mock 示例同步 |
| 集成 smoke test | 后端、Agent + QA | 使用测试 PostgreSQL+pgvector；API/Worker 执行链路 |
| E2E 与安全回归 | QA | 核心闭环、确认冲突、跨账号访问等 |
| 模型效果/性能/成本 | QA + 模块 owner | 独立受控测试，真实模型与固定 Mock 结果明确区分 |

日常 PR 的模型调用用 Mock/Fake，避免泄露密钥及消耗预算；真实模型评估通过经授权的独立配置运行，记录模型、时间、样本、参数和费用，不将费用测试误作每次 PR 必须访问外部模型。保留 CI 与测试证据，报告失败和未测内容。所有正式计划校验必须通过，安全/一致性阻断问题不可带入正式验收。

## 9. 共享契约与需求变更

接口、领域模型和目录依据 [接口契约](docs/development/interface-contracts.md) 与 [工程结构](docs/development/project-structure.md)。最终需求以 SRS 和 Design §8 已记录的 CR 为准，不以早期 UI 文案推翻最终业务规定。任何未明示的字段、优先级、错误码、工具选择由团队在 Sprint 0 评审后冻结。

变更步骤：Issue 说明原因和 UC/CR/ADR、影响范围、兼容性及测试 → 相关成员评审 → 同一 PR 或明确依赖的配套 PR 更新 Schema、实现、Mock、测试、文档 → CI 和联调验证 → 记录决策。若涉及接口破坏、P0 范围变更、部署架构或核心业务规则，应由全组同意；不得由单个开发者或 AI 工具擅自修改。

## 10. 使用 Codex 等 AI 辅助开发

建议将以下约束同步到根 `AGENTS.md`（此处仅为内容规范，不是已经创建的该文件）：

- 阅读当前 Issue、SRS/Design 基线、三个工程文档和现有 Schema，再动手。
- 只修改任务相关目录；涉及共享契约、依赖、数据库迁移或其他 owner 的模块先说明并评审。
- 不新建重复服务、模型、排程器、Agent 独立微服务，不绕过权限、确认或业务校验。
- 不访问真实密钥或未经授权的用户资料；不运行破坏性数据库、Git 或部署命令。
- 新增或修改行为时同步更新测试，执行实际检查，明确未验证事项；不伪造测试通过、性能数据或模型评估结果。
- 完成人工阅读与 PR 审查后才合并 AI 生成代码。按照课程要求保留适量 AI 工具反思与人工改进证据。

## 11. Sprint 0 开工门槛

- [ ] 仓库及成员权限、分支/PR 策略确认。
- [ ] 模块 ownership、三个 Agent 由佘沐繁主责的已定分工同步、CODEOWNERS 用户名确认。
- [ ] 前端原型、API/Worker 最小骨架和数据库迁移已提交。
- [ ] REST API、Agent DTO、工具端口、排程/状态/幂等约定完成评审并生成 Schema。
- [ ] 同一组 Mock/fixtures 可被四方复用，CI 能执行最小检查。
- [ ] 四人各自在干净环境复现启动，完成至少一次真实 API→Worker→Job 查询 smoke test。
- [ ] 创建首周 Issues，明确 Owner、P0/P1、依赖、验收条件及周末演示目标。

上述是开工检查目标，不代表已经配置仓库或执行测试。剩余四周以 P0 的完整闭环、账号隔离、可靠性与可重复交付为优先，不用未经测试的新功能冲抵既有验收承诺。
