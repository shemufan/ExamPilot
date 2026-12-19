# ExamPilot 前后端与 Agent / 业务服务接口及交接规范

> Engineering Baseline v2.0 · 实施标准 · 2026-12-05  
> 配套：`team-ownership.md`、`project-structure.md`、`CONTRIBUTING.md`。  
> 依据：ExamPilot Idea Submission §5、§6.2；SRS §5.1–5.5、§7.3–7.9；ExamPilot Design(1) §2.1–2.4（ADR-01–07）、§3.1–3.4、§4、§7、§8（CR-01–05）。
> **实施效力：** 本版将旧版待定字段、补充路由、状态、内部端口、配置与算法收敛为一套默认实施标准；开发者按本文实施，无需各自重新设计。原 Design 未给出的具体字段与规则属于本版新增工程决策，并非原文规定。后续若需修改，通过 PR 同步更新文档、Schema 和测试。本文是完整的文字契约和示例，不代表已经实现/联调通过，也不代替可执行 OpenAPI/Pydantic 文件。

## 1. 架构、责任及不可变业务规则

| 基线 | 必须执行的约定 |
|---|---|
| CR-01 | 自动知识点通过结构及来源校验即允许使用；复核可选。人工无来源知识点可手动复习，不可自动出题。 |
| CR-02 | PDF、切片、检索及来源定位 P0；课程对话答疑 P1。 |
| CR-03 | 单学生、双课程、两周是验收场景而非系统容量上限；账号隔离、5 个用户并发、最多 3 个 AI Job 并行独立测试。 |
| CR-04 | 有效交卷在同一事务保存答卷、更新测验指标；不自动改变当前日历。自评优先，其次最近有效测验，缺失不是低分。 |
| CR-05 | 首次计划、改期和重规划都只产生草案，学生显式确认且服务端最新校验通过才事务发布；失败、拒绝或取消均保留旧版本。 |

- 佘沐繁：三个 Agent、Prompt、LangGraph 工作流、Agent DTO 和调用策略；不直接操作 ORM、数据库、正式日历。黄茂军：FastAPI、Worker、业务事务、认证、资料解析与 RAG、模型适配器、评分、掌握记录、排程、数据持久化、部署。王塬鑫：HTTP 调用、类型、轮询、状态与用户交互；张贯一：独立契约、集成、故障、安全、性能及 Agent 评估。各模块开发者负责自己的单元测试。
- 目录沿用 `project-structure.md`：`backend/app/application/{agents,workflows,ports,schemas/api,schemas/agent,tool_gateway,services}`、`backend/app/domain/scheduling/`、`backend/app/infrastructure/{pdf,retrieval,embeddings,llm,job_queue,db}`；`entrypoints/api` 与 `entrypoints/worker` 为两个入口。
- 浏览器只访问同源 `/api`；API 与 Worker 共用 Python 应用/领域层、PostgreSQL、pgvector 和私有 PDF 卷。Worker 由 PostgreSQL Job 表领取任务，不额外使用 Redis、Celery 或独立 Agent HTTP 服务。外部 LLM 仅经适配器调用。业务服务是唯一写入正式记录的入口。

```mermaid
flowchart LR
  UI[Vue Web] --> API[FastAPI]
  API --> S[Application services]
  S --> DB[(PostgreSQL + pgvector)]
  DB --> W[Worker]
  W --> G[LangGraph workflow]
  G --> A[Three Agents]
  A --> T[Restricted tool gateway]
  T --> S
  G --> S
  S --> D[Pure domain scoring / scheduler]
  T --> L[Authorized model adapter]
```

## 2. 通用 HTTP / 数据契约

### 2.1 格式与类型

- 所有相对路径加 `/api`（代理保留前缀、FastAPI router prefix=`/api`，不额外引入 `/v1`）。HTTP JSON camelCase，Python snake_case 使用 Pydantic alias；Agent/内部 DTO snake_case，`schema_version="1.0"`。请求/模型 DTO 禁止额外字段，响应客户端忽略未知字段以兼容新增可选字段。UTF-8、`application/json`；上传和 PDF 下载除外。成功直接返回对象，无 `data` 包装；列表为 `{ "items": [...], "total": N }`，无数据返回 `[]` 而非 null。默认不分页（受资源上限约束），Job、测验历史、版本、笔记列表用 `limit=50`（1–100）和 `offset=0`（非负），按 `createdAt DESC,id ASC` 返回，total 为过滤后的总数。
- ID 为 1–80 字符不透明字符串（ASCII 字母数字、`_`、`-`），服务端生产环境使用 UUID4，示例使用短 ID，禁止客户端自行指定新业务主键。`taskKey` 稳定跨计划版本。所有私有 ID 按会话用户校验；跨用户资源和不存在资源均 404，不泄露是否存在。不得接收客户端提供的 userId 作为身份。
- 日期时间 RFC3339 带时区偏移，服务端保存 UTC；时间字段精确到秒，排程输入与任务起止要求整分钟（秒为 00）；时区采用 IANA（默认 Asia/Shanghai，可由可用时间设置修改），每日自然日按当地时区，区间 `[start,end)`。考试截止时刻为开考，任务 `endAt <= examAt`。数值均严格类型（不接收字符串代替整数）；时长整数分钟，正常任务 1–1440，日上限 0–1440；成绩 0–100 可有两位小数，空值必须为 null；优先级 1–5，5 最高。所有 ID 列表去重且按确定顺序传输；除明确可空字段外禁止 null。空字符串不得代替 null。
- 示例中对象为完整形状；除下文明确默认值及可选项外，请求示例中的字段均必填，PATCH 业务可修改字段可省略，省略表示不变，显式 null 仅在可空字段表示清除。响应中所有示例字段均返回（可空字段用 null）。示例是可独立用于 Mock 的快照，涉及删除、拒绝、重试等分支不要求按文档顺序全部执行。`idempotencyKey` 为 1–128 字符；`revision`/`inputRevision`/`progressRevision` 为从 1 起递增整数；`attempt` 1–3，`generation` 从 1 起递增。时间范围默认最长 90 天，最多 10 门课程、50 份 PDF、每课最多 10 份；单 PDF ≤20 MiB（20×1024² 字节）且 ≤50 页；批量 1–5 份；题量 1–20，默认 10；列表和字符串另有专门限制时以专门定义为准。
- 服务端文本输入去除首尾空白；username 3–32 `[A-Za-z0-9_]+`（小写唯一），password 8–128 字符（原样不 trim）、nickname 1–50，课程名/知识点标题 1–120，chapter 1–120，描述/原因/反馈 1–2000，问题 1–1000，题干 1–1000，选项 1–500，解释 1–2000。响应中的文件名为清洗后的显示名，不是文件路径。

### 2.2 会话、授权和安全

同源会话：服务端产生 256-bit 随机不透明 token，仅存哈希于数据库；Cookie `ep_session`、HttpOnly、Secure（仅本地 HTTP 开发可关闭）、SameSite=Lax、Path=/api。闲置 30 分钟、绝对最长 24 小时；仅用户主动业务请求延长闲置时间，Job 自动轮询不延长。登录返回 `csrfToken`（绑定会话随机值）；刷新页面通过 GET /users/me 取得，前端放内存；所有已认证写请求带 `X-CSRF-Token` 并校验 Origin；登录/注册校验同源 Origin/JSON Content-Type。密码 Argon2id 哈希；修改密码验证旧密码并使全部旧会话失效，退出使当前会话失效。不得保存明文密码、token 或模型密钥至日志；外部请求必须 HTTPS。上传原始文件使用随机存储名、校验 PDF 魔数及实际解析，不支持扫描 OCR、加密或无文本 PDF；避免文件路径穿越。下载须重新验权，`Cache-Control: private, no-store`。

模型授权记录绑定本人、用途、courseIds、可外发的数据类别、有效期（默认 24 小时）、撤销状态；在任务登记、每次实际外部请求和发布事务前检查；拒绝/撤销不删除已发布数据。具体授权通过 API-授权小节完成。Worker 不依赖浏览器会话存活，但不得超越 Job 已绑定授权；浏览器退出不会自动取消后台任务。

### 2.3 幂等、修订与错误

- 生成、上传、确认、拒绝、交卷、重试、取消、删除等带幂等键的请求，以 `(user_id, method, normalized_path, key)` 唯一约束，保存规范化 payload hash（上传按顺序包含文件 SHA-256）、原状态码与响应；同键同载荷返回原结果（重新验身份及资源权限，已删除对象的原删除请求允许返回原成功；交卷原成功回放与当前结果查询区分）；同键异载荷 409 `IDEMPOTENCY_CONFLICT`。响应不确定时重发同键；新意图使用新键。保留至少 24 小时；交卷唯一约束、计划确认记录、Job 发布唯一约束永久保护业务幂等，不能只依赖缓存。对可恢复的 5xx 不缓存最终失败；已提交成功但响应丢失应回放。其他 PUT/PATCH 使用对象修订号或明确的幂等键，冲突 409。注册依赖用户名唯一、登录创建新会话。
- 每个用户保存单调递增 `inputRevision`，考试、范围、知识来源/内容、自评、有效测验、可用时间、任务进度、当前版本等规划输入变更均在同一事务递增；草案捕获它与 `basePlanVersionId`。Job 使用相关对象修订（资料、课程、范围、测验生成快照）及规划 inputRevision；发布时相关输入变动拒绝，重新生成使用新 Job。普通昵称/显示偏好不影响规划修订。为简化并发，所有影响规划的写事务先锁用户规划状态行，再锁具体业务对象；禁止外部 LLM 调用期间持锁。
- 前端不根据中文 message 分支。错误结构固定；details 按 code 可有不同字段，无详情 `{}`。requestId 由服务端生成并返回 `X-Request-Id`；日志仅记录请求标识和安全元数据。

```json
{
  "error": {
    "code": "STALE_DRAFT",
    "message": "规划输入已变化，请重新生成。",
    "details": {
      "draftId": "draft_01",
      "expectedInputRevision": 8,
      "currentInputRevision": 9
    },
    "retryable": false,
    "requestId": "req_01"
  }
}
```

| HTTP | code | 前端行为 / details |
|---|---|---|
| 400 | BAD_REQUEST, INVALID_PDF | 修改输入；field/reason |
| 401 | UNAUTHENTICATED, INVALID_CREDENTIALS | 重新登录；不区分账号不存在/密码错误 |
| 403 | FORBIDDEN, CSRF_INVALID, MODEL_CONSENT_REQUIRED, MODEL_CONSENT_REVOKED | 禁止操作或重新授权；purpose/courseIds |
| 404 | NOT_FOUND | 刷新列表；不暴露他人资源 |
| 409 | USERNAME_TAKEN, VERSION_CONFLICT, STALE_DRAFT, IDEMPOTENCY_CONFLICT, INVALID_STATE, DELETE_PREVIEW_STALE, SCHEDULE_CONFLICT, JOB_ALREADY_FINISHED | 刷新并重新执行；expectedRevision/currentRevision、reason 或 violations |
| 413 | FILE_TOO_LARGE | sizeBytes/maxBytes |
| 415 | UNSUPPORTED_MEDIA_TYPE | 文件格式不支持 |
| 422 | INVALID_INPUT, LIMIT_EXCEEDED, INVALID_SOURCE, INSUFFICIENT_EVIDENCE, INVALID_ANSWERS, DEPENDENCY_CYCLE | 修改参数；field/reason/limit/actual |
| 429 | RATE_LIMITED | 按 Retry-After 退避 |
| 500 | INTERNAL_ERROR | 安全错误提示；不暴露堆栈 |
| 503 | SERVICE_UNAVAILABLE | 可稍后重试（同幂等键） |

Job 执行错误独立于 HTTP：`MODEL_TIMEOUT`、`MODEL_UNAVAILABLE`、`MODEL_OUTPUT_INVALID`、`BUDGET_EXCEEDED`、`INSUFFICIENT_EVIDENCE`、`INVALID_SOURCE`、`PDF_PARSE_FAILED`、`EMBEDDING_FAILED`、`INPUT_CHANGED`、`MODEL_CONSENT_REQUIRED`、`MODEL_CONSENT_REVOKED`、`JOB_CANCELLED`、`INTERNAL_ERROR`；GET Job 对失败任务仍返回 200 + error 对象。业务排程不可行仍是成功生成的草案（Job succeeded），不是 HTTP 500。错误 `retryable=true` 仅表示同一任务可安全重试且仍有预算和次数；过期、撤销、结构语义不可修复、预算超限不得无限重试。

### 2.4 统一状态及枚举

| 字段 | 值与含义 |
|---|---|
| Job.status | pending / running / succeeded / failed / cancelled |
| Material.status | pending / processing / ready / failed / deleted（ready 可含 unparsedPages） |
| KnowledgePoint.origin | generated / manual；`included` 代表是否在复习范围 |
| Assessment.status | ready / submitted / deleted（生成中由 Job 表达） |
| Assessment.kind | diagnostic / retest |
| Question.validity | valid / pending_review / invalid |
| diagnosticDecision | undecided / deferred / skipped / participating / completed（交卷才 completed；deferred 不是 skipped） |
| Mastery.planningBasis | self_assessment / measurement / unknown |
| PlanDraft.mode | initial / replan / manual_adjustment |
| PlanDraft.status | draft / confirmed / rejected；另用 canConfirm、stale、feasibility 表达是否可确认 |
| feasibility | feasible / not_found / proven_insufficient |
| PlanVersion.status | active / superseded |
| StudyTask.status | not_started / in_progress / completed；overdue 为独立布尔值 |
| executionState | valid / needs_adjustment / unavailable（不等于完成状态） |
| Task.kind | review / practice / optional_diagnostic；仅用户明确可选的诊断不计必做完成率 |
| consent.purpose | material_processing / assessment_generation / plan_generation / course_question（重规划使用 plan_generation） |
| Job.kind | material_processing / assessment_generation / plan_generation / replan / course_question |
| Source validity | valid 布尔；无效来源不得新检索，历史引用仍显示 valid=false |

## 3. HTTP API 全量接口与完整 JSON 示例

以下保留 Design §3.4 的 17 个主要接口，补齐旧文档的支持接口，并为删除预览、授权管理、诊断决策、检索和结果读取增加实现路由。除登录注册外均须认证；GET 不传 body；路径参数为上述不透明 ID；写操作使用会话及 CSRF。P0 除标明 P1 者。列表例子中的 total 对应该示例集合。JSON 字段枚举、空值与默认按第 2 节及各接口说明。示例使用 2026-12-06 至 12-19 的双课程场景。

### API 索引（共 64 个方法/路径组合，含 P1 与 UI 扩展）

| 编号 | 方法 | 相对路径 | 需求 | 正常状态 |
|---|---|---|---|---|
| API-01 | POST | `/users` | UC-06 | 201 |
| API-02 | POST | `/sessions` | UC-07 | 200 |
| API-03 | DELETE | `/sessions/current` | UC-08 | 204 |
| API-04 | GET | `/users/me` | UC-09 | 200 |
| API-05 | PATCH | `/users/me` | UC-09 | 200 |
| API-06 | PUT | `/users/me/password` | UC-10 | 204 |
| API-07 | GET | `/overview` | UC-19 | 200 |
| API-08 | GET | `/courses` | UC-11 | 200 |
| API-09 | POST | `/courses` | UC-11/12 | 201 |
| API-10 | GET | `/courses/{courseId}` | UC-11/12 | 200 |
| API-11 | PATCH | `/courses/{courseId}` | UC-11/12 | 200 |
| API-12 | GET | `/availability` | UC-13 | 200 |
| API-13 | PUT | `/availability` | UC-13 | 200 |
| API-14 | POST | `/model-consents` | 公共授权 | 201 |
| API-15 | GET | `/model-consents` | 公共授权 | 200 |
| API-16 | DELETE | `/model-consents/{id}` | 公共授权 | 204 |
| API-17 | POST | `/courses/{courseId}/materials` | UC-01/SC-03/04 | 202 |
| API-18 | GET | `/courses/{courseId}/materials` | UC-01 | 200 |
| API-19 | GET | `/materials/{id}/content` | UC-01/02 | 200 |
| API-20 | GET | `/materials/{id}/pages` | UC-01/02；在线阅读 | 200 |
| API-21 | GET | `/courses/{courseId}/knowledge-points` | UC-02 | 200 |
| API-22 | POST | `/courses/{courseId}/knowledge-points` | UC-02 | 201 |
| API-23 | PATCH | `/knowledge-points/{id}` | UC-02 | 200 |
| API-24 | POST | `/courses/{courseId}/search` | P0 SC-01/04 来源定位 | 200 |
| API-25 | GET | `/sources/{chunkId}` | P0 来源定位 | 200 |
| API-26 | PUT | `/courses/{courseId}/diagnostic-decision` | Design §7.1/7.3.2；UC-03 支撑 | 200 |
| API-27 | POST | `/courses/{courseId}/assessments` | UC-03/18/SC-01 | 202 |
| API-28 | GET | `/courses/{courseId}/assessments` | UC-03/18；历史入口 | 200 |
| API-29 | GET | `/assessments/{assessmentId}` | UC-03/18 | 200 |
| API-30 | POST | `/assessments/{assessmentId}/submissions` | UC-03/18 | 200 |
| API-31 | GET | `/assessments/{assessmentId}/results` | UC-03/18 | 200 |
| API-32 | POST | `/assessments/{assessmentId}/questions/{questionId}/feedback` | UC-22 | 200 |
| API-33 | GET | `/courses/{courseId}/mastery` | UC-14 | 200 |
| API-34 | PUT | `/knowledge-points/{id}/self-assessment` | UC-14 | 200 |
| API-35 | GET | `/jobs` | 公共 Job | 200 |
| API-36 | GET | `/jobs/{jobId}` | 公共 Job | 200 |
| API-37 | POST | `/jobs/{jobId}/retry` | UC-01/03/04/05 支撑 | 202 |
| API-38 | POST | `/jobs/{jobId}/cancel` | UC-01/03/04/05 支撑 | 200 |
| API-39 | POST | `/materials/{id}/reprocess` | UC-01 支撑 | 202 |
| API-40 | POST | `/plan-drafts` | UC-04/05/16 | 202 |
| API-41 | GET | `/plan-drafts/{id}` | UC-04/05/16 | 200 |
| API-42 | GET | `/plan-drafts` | UC-04/05/16；恢复草案 | 200 |
| API-43 | PATCH | `/plan-drafts/{id}` | UC-04/05/16 | 200 |
| API-44 | POST | `/plan-drafts/{id}/confirm` | UC-04/05/16 | 200 |
| API-45 | POST | `/plan-drafts/{id}/reject` | UC-04/05 | 200 |
| API-46 | GET | `/plans/current` | UC-15 | 200 |
| API-47 | GET | `/plans/versions` | UC-15 | 200 |
| API-48 | GET | `/plans/versions/{id}` | UC-15 | 200 |
| API-49 | PATCH | `/plans/current/tasks/{taskKey}/progress` | UC-17 | 200 |
| API-50 | GET | `/progress` | UC-19 | 200 |
| API-51 | POST | `/courses/{courseId}/questions` | UC-20 · P1 | 202 |
| API-52 | GET | `/course-questions/{id}` | UC-20 · P1 | 200 |
| API-53 | GET | `/courses/{courseId}/delete-preview` | UC-11/21 | 200 |
| API-54 | DELETE | `/courses/{courseId}` | UC-11/21 | 200 |
| API-55 | GET | `/materials/{id}/delete-preview` | UC-11/21 | 200 |
| API-56 | DELETE | `/materials/{id}` | UC-11/21 | 200 |
| API-57 | GET | `/assessments/{assessmentId}/submissions/{id}/delete-preview` | UC-11/21 | 200 |
| API-58 | DELETE | `/assessments/{assessmentId}/submissions/{id}` | UC-11/21 | 200 |
| API-59 | GET | `/preferences` | Design §7.4 · 扩展 | 200 |
| API-60 | PUT | `/preferences` | Design §7.4 · 扩展 | 200 |
| API-61 | GET | `/materials/{id}/notes` | Design §7.3.5 · 扩展 | 200 |
| API-62 | POST | `/materials/{id}/notes` | Design §7.3.5 · 扩展 | 201 |
| API-63 | PATCH | `/notes/{id}` | Design §7.3.5 · 扩展 | 200 |
| API-64 | DELETE | `/notes/{id}` | Design §7.3.5 · 扩展 | 204 |

### 通用样例对象约定

本节重复完整对象，方便直接复制到 Mock。课程 revision 表示课程自身修改版本，inputRevision 表示用户全局规划输入版本，两者不可混用。来源中的 page 为 PDF 物理页号（从 1 开始），不是书上印刷页码。来源失效时保留历史文件名和页号但 valid=false。`planImpact` 为提示，不自动修改日历。

### API-01 `POST /users`

**需求：** UC-06。创建账号，不自动登录；用户名唯一。

**请求**

```json
{
  "username": "student01",
  "password": "ExamplePass123!",
  "confirmPassword": "ExamplePass123!",
  "nickname": "同学"
}
```

**响应 `201`**

```json
{
  "id": "user_01",
  "username": "student01",
  "nickname": "同学",
  "revision": 1
}
```

**特有失败：** USERNAME_TAKEN、INVALID_INPUT（两次密码不一致）。

### API-02 `POST /sessions`

**需求：** UC-07。创建会话；响应 Set-Cookie: ep_session=...，不得在 JSON 中返回 session token。

**请求**

```json
{
  "username": "student01",
  "password": "ExamplePass123!"
}
```

**响应 `200`**

```json
{
  "user": {
    "id": "user_01",
    "username": "student01",
    "nickname": "同学",
    "revision": 1
  },
  "csrfToken": "csrf_example",
  "idleTimeoutSeconds": 1800,
  "absoluteTimeoutSeconds": 86400
}
```

**特有失败：** INVALID_CREDENTIALS；登录失败按账号和 IP 每分钟最多 10 次。

### API-03 `DELETE /sessions/current`

**需求：** UC-08。使当前会话失效并清除 Cookie。

**请求**

无请求体。

**响应 `204`**

无响应体。

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-04 `GET /users/me`

**需求：** UC-09。读取账号及本会话 CSRF token。

**请求**

无请求体。

**响应 `200`**

```json
{
  "user": {
    "id": "user_01",
    "username": "student01",
    "nickname": "同学",
    "revision": 1
  },
  "csrfToken": "csrf_example"
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-05 `PATCH /users/me`

**需求：** UC-09。只允许修改 nickname；revision 为所见账号修订。

**请求**

```json
{
  "revision": 1,
  "nickname": "学习者"
}
```

**响应 `200`**

```json
{
  "id": "user_01",
  "username": "student01",
  "nickname": "学习者",
  "revision": 2
}
```

**特有失败：** VERSION_CONFLICT。

### API-06 `PUT /users/me/password`

**需求：** UC-10。验证当前密码、新密码确认；全部会话失效，前端清理内存并跳转登录。

**请求**

```json
{
  "currentPassword": "ExamplePass123!",
  "newPassword": "AnotherPass456!",
  "confirmPassword": "AnotherPass456!"
}
```

**响应 `204`**

无响应体。

**特有失败：** INVALID_CREDENTIALS、INVALID_INPUT。

### API-07 `GET /overview`

**需求：** UC-19。汇总本人课程、当前计划、今日任务、进度、未终止作业；today 按用户时区。

**请求**

无请求体。

**响应 `200`**

```json
{
  "today": "2026-12-06",
  "inputRevision": 9,
  "courses": [
    {
      "id": "course_01",
      "name": "操作系统",
      "description": "期末复习",
      "examAt": "2026-12-19T09:00:00+08:00",
      "priority": 5,
      "revision": 1,
      "diagnosticDecision": "undecided"
    },
    {
      "id": "course_02",
      "name": "计算机网络",
      "description": "期末复习",
      "examAt": "2026-12-20T09:00:00+08:00",
      "priority": 4,
      "revision": 1,
      "diagnosticDecision": "undecided"
    }
  ],
  "currentPlan": {
    "id": "version_01",
    "status": "active",
    "versionNumber": 1,
    "courseIds": [
      "course_01",
      "course_02"
    ],
    "basePlanVersionId": null,
    "confirmedAt": "2026-12-05T12:14:00+08:00"
  },
  "todayTasks": [
    {
      "taskKey": "task_01",
      "courseId": "course_01",
      "knowledgePointIds": [
        "kp_01"
      ],
      "title": "复习进程调度",
      "kind": "review",
      "required": true,
      "estimatedMinutes": 45,
      "priority": 4,
      "reason": "巩固进程调度概念",
      "dependencyTaskKeys": [],
      "sourceRefs": [
        {
          "chunkId": "chunk_01",
          "materialId": "mat_01",
          "fileName": "os.pdf",
          "page": 12,
          "valid": true
        }
      ],
      "startAt": "2026-12-06T19:00:00+08:00",
      "endAt": "2026-12-06T19:45:00+08:00",
      "status": "not_started",
      "remainingMinutes": 45,
      "progressRevision": 1,
      "overdue": false,
      "executionState": "valid",
      "executionReasons": [],
      "fixedStartAt": null
    },
    {
      "taskKey": "task_02",
      "courseId": "course_02",
      "knowledgePointIds": [
        "kp_02"
      ],
      "title": "复习 TCP",
      "kind": "review",
      "required": true,
      "estimatedMinutes": 30,
      "priority": 3,
      "reason": "复习传输层",
      "dependencyTaskKeys": [],
      "sourceRefs": [
        {
          "chunkId": "chunk_02",
          "materialId": "mat_02",
          "fileName": "network.pdf",
          "page": 8,
          "valid": true
        }
      ],
      "startAt": "2026-12-06T19:45:00+08:00",
      "endAt": "2026-12-06T20:15:00+08:00",
      "status": "not_started",
      "remainingMinutes": 30,
      "progressRevision": 1,
      "overdue": false,
      "executionState": "valid",
      "executionReasons": [],
      "fixedStartAt": null
    }
  ],
  "progress": [
    {
      "courseId": "course_01",
      "requiredTaskCount": 1,
      "completedRequiredTaskCount": 0,
      "completionPercent": 0,
      "scheduledMinutes": 45,
      "remainingMinutes": 45,
      "completedTaskMinutes": 0,
      "measuredKnowledgePointCount": 1,
      "totalKnowledgePointCount": 1,
      "meanMeasuredScore": 100,
      "selfAssessedKnowledgePointCount": 0,
      "meanSelfAssessment": null,
      "examAt": "2026-12-19T09:00:00+08:00"
    }
  ],
  "jobs": [
    {
      "jobId": "job_01",
      "kind": "material_processing",
      "status": "running",
      "stage": "extract_knowledge",
      "attempt": 1,
      "resourceId": "mat_01",
      "courseIds": [
        "course_01"
      ],
      "result": null,
      "error": null,
      "createdAt": "2026-12-05T12:00:00+08:00",
      "updatedAt": "2026-12-05T12:00:12+08:00",
      "cancelRequested": false,
      "canRetry": false
    }
  ]
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-08 `GET /courses`

**需求：** UC-11。返回本人未删除课程，按 examAt（null 最后）/id 排序。

**请求**

无请求体。

**响应 `200`**

```json
{
  "items": [
    {
      "id": "course_01",
      "name": "操作系统",
      "description": "期末复习",
      "examAt": "2026-12-19T09:00:00+08:00",
      "priority": 5,
      "revision": 1,
      "diagnosticDecision": "undecided"
    },
    {
      "id": "course_02",
      "name": "计算机网络",
      "description": "期末复习",
      "examAt": "2026-12-20T09:00:00+08:00",
      "priority": 4,
      "revision": 1,
      "diagnosticDecision": "undecided"
    }
  ],
  "total": 2
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-09 `POST /courses`

**需求：** UC-11/12。创建课程；examAt 可 null；priority 默认 3，description 默认空串；考试已过去可保留历史但不可用于未来规划。

**请求**

```json
{
  "name": "操作系统",
  "description": "期末复习",
  "examAt": "2026-12-19T09:00:00+08:00",
  "priority": 5,
  "idempotencyKey": "course_create_01"
}
```

**响应 `201`**

```json
{
  "id": "course_01",
  "name": "操作系统",
  "description": "期末复习",
  "examAt": "2026-12-19T09:00:00+08:00",
  "priority": 5,
  "revision": 1,
  "diagnosticDecision": "undecided"
}
```

**特有失败：** LIMIT_EXCEEDED（10 门）。

### API-10 `GET /courses/{courseId}`

**需求：** UC-11/12。课程详情。

**请求**

无请求体。

**响应 `200`**

```json
{
  "id": "course_01",
  "name": "操作系统",
  "description": "期末复习",
  "examAt": "2026-12-19T09:00:00+08:00",
  "priority": 5,
  "revision": 1,
  "diagnosticDecision": "undecided"
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-11 `PATCH /courses/{courseId}`

**需求：** UC-11/12。允许 name/description/examAt/priority、includedKnowledgePointIds；范围字段若传入则完整替换该课程的 included 集合，仅可引用本课程有效点；空数组允许明确清空，不能生成空范围计划。返回影响；不会移动任务。

**请求**

```json
{
  "revision": 1,
  "examAt": "2026-12-18T09:00:00+08:00",
  "priority": 5,
  "includedKnowledgePointIds": [
    "kp_01"
  ]
}
```

**响应 `200`**

```json
{
  "course": {
    "id": "course_01",
    "name": "操作系统",
    "description": "期末复习",
    "examAt": "2026-12-18T09:00:00+08:00",
    "priority": 5,
    "revision": 2,
    "diagnosticDecision": "undecided"
  },
  "inputRevision": 9,
  "planImpact": {
    "reviewSuggested": true,
    "affectedTaskKeys": [
      "task_01"
    ],
    "reasons": [
      "PLANNING_INPUT_CHANGED"
    ]
  }
}
```

**特有失败：** VERSION_CONFLICT、INVALID_INPUT（他课知识点）。

### API-12 `GET /availability`

**需求：** UC-13。读取全局学习时间。尚未设置时返回 revision=0、planningStartAt=null、dailyLimitMinutes=0、weeklySlots=[]、dateOverrides=[]、默认时区；不允许据此生成计划。

**请求**

无请求体。

**响应 `200`**

```json
{
  "revision": 1,
  "timezone": "Asia/Shanghai",
  "planningStartAt": "2026-12-06T19:00:00+08:00",
  "dailyLimitMinutes": 180,
  "weeklySlots": [
    {
      "weekday": 1,
      "start": "19:00",
      "end": "22:00"
    },
    {
      "weekday": 2,
      "start": "19:00",
      "end": "22:00"
    },
    {
      "weekday": 3,
      "start": "19:00",
      "end": "22:00"
    },
    {
      "weekday": 4,
      "start": "19:00",
      "end": "22:00"
    },
    {
      "weekday": 5,
      "start": "19:00",
      "end": "22:00"
    },
    {
      "weekday": 6,
      "start": "19:00",
      "end": "22:00"
    },
    {
      "weekday": 7,
      "start": "19:00",
      "end": "22:00"
    }
  ],
  "dateOverrides": []
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-13 `PUT /availability`

**需求：** UC-13。整量替换。weekday=1（周一）至7；HH:mm，end 可24:00；单段不得跨午夜（拆成两天）；同日时段不重叠；dateOverrides 指定日期的 slots 完整覆盖周模板，空 slots 为当天不可用，可选 dailyLimitMinutes=null（继承默认）；同日期仅一项。最多90个覆盖日，每日最多12段。revision=0 可首次设置。规划起点不得晚于所有所选考试；历史起点可保存，排程自动取当前时间之后。

**请求**

```json
{
  "revision": 1,
  "timezone": "Asia/Shanghai",
  "planningStartAt": "2026-12-06T19:00:00+08:00",
  "dailyLimitMinutes": 180,
  "weeklySlots": [
    {
      "weekday": 1,
      "start": "19:00",
      "end": "22:00"
    },
    {
      "weekday": 2,
      "start": "19:00",
      "end": "22:00"
    },
    {
      "weekday": 3,
      "start": "19:00",
      "end": "22:00"
    },
    {
      "weekday": 4,
      "start": "19:00",
      "end": "22:00"
    },
    {
      "weekday": 5,
      "start": "19:00",
      "end": "22:00"
    },
    {
      "weekday": 6,
      "start": "19:00",
      "end": "22:00"
    },
    {
      "weekday": 7,
      "start": "19:00",
      "end": "22:00"
    }
  ],
  "dateOverrides": [
    {
      "date": "2026-12-12",
      "slots": [
        {
          "start": "09:00",
          "end": "11:00"
        }
      ],
      "dailyLimitMinutes": 120
    }
  ]
}
```

**响应 `200`**

```json
{
  "availability": {
    "revision": 2,
    "timezone": "Asia/Shanghai",
    "planningStartAt": "2026-12-06T19:00:00+08:00",
    "dailyLimitMinutes": 180,
    "weeklySlots": [
      {
        "weekday": 1,
        "start": "19:00",
        "end": "22:00"
      },
      {
        "weekday": 2,
        "start": "19:00",
        "end": "22:00"
      },
      {
        "weekday": 3,
        "start": "19:00",
        "end": "22:00"
      },
      {
        "weekday": 4,
        "start": "19:00",
        "end": "22:00"
      },
      {
        "weekday": 5,
        "start": "19:00",
        "end": "22:00"
      },
      {
        "weekday": 6,
        "start": "19:00",
        "end": "22:00"
      },
      {
        "weekday": 7,
        "start": "19:00",
        "end": "22:00"
      }
    ],
    "dateOverrides": [
      {
        "date": "2026-12-12",
        "slots": [
          {
            "start": "09:00",
            "end": "11:00"
          }
        ],
        "dailyLimitMinutes": 120
      }
    ]
  },
  "inputRevision": 9,
  "planImpact": {
    "reviewSuggested": true,
    "affectedTaskKeys": [
      "task_01"
    ],
    "reasons": [
      "PLANNING_INPUT_CHANGED"
    ]
  }
}
```

**特有失败：** VERSION_CONFLICT、INVALID_INPUT（重叠/非法时区/日期）。

### API-14 `POST /model-consents`

**需求：** 公共授权。用户明确授权后创建。ai_learning_v1 需明确同意，courseIds 为空，expiresInSeconds 为 -1，覆盖本人现在和以后的课程，仅限资料处理、测评解析、排程与课程问答及这四项规定的八类数据，长期有效（expiresAt 为 9999-01-01T00:00:00Z）。撤销全局授权时同时撤销上述用途的有效旧授权。单功能长期授权使用对应用途、原表规定的数据类别、空 courseIds 和 -1，覆盖当前及未来课程。指定课程时仍为 1–10 门（非规划仅一门），60–86400 秒。撤销时可传 purpose，仅停用该功能（含旧授权），其余功能继续生效。相同范围复用生效记录。不得通过授权扩大用户本身权限。

**请求**

```json
{
  "purpose": "material_processing",
  "courseIds": [
    "course_01"
  ],
  "dataCategories": [
    "course_text",
    "source_metadata"
  ],
  "expiresInSeconds": 86400,
  "idempotencyKey": "consent_create_01"
}
```

**响应 `201`**

```json
{
  "id": "consent_01",
  "purpose": "material_processing",
  "courseIds": [
    "course_01"
  ],
  "dataCategories": [
    "course_text",
    "source_metadata"
  ],
  "status": "active",
  "createdAt": "2026-12-05T11:59:00+08:00",
  "expiresAt": "2026-12-06T11:59:00+08:00"
}
```

**特有失败：** INVALID_INPUT、FORBIDDEN。

### API-15 `GET /model-consents`

**需求：** 公共授权。查询本人授权，过期时 status=expired；不含密钥。

**请求**

查询参数：status 可选 active/revoked/expired；limit、offset。

无请求体。

**响应 `200`**

```json
{
  "items": [
    {
      "id": "consent_01",
      "purpose": "material_processing",
      "courseIds": [
        "course_01"
      ],
      "dataCategories": [
        "course_text",
        "source_metadata"
      ],
      "status": "active",
      "createdAt": "2026-12-05T11:59:00+08:00",
      "expiresAt": "2026-12-06T11:59:00+08:00"
    }
  ],
  "total": 1
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-16 `DELETE /model-consents/{id}`

**需求：** 公共授权。撤销授权；运行中的 Job 在下次检查点停止，已发出的外部调用无法追回，未发布结果不得入正式数据。重复撤销返回 204。

**请求**

无请求体。

**响应 `204`**

无响应体。

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

授权用途与类别固定映射（前端应按实际任务展示用途和数据类别，不允许默认勾选）：

| purpose | dataCategories |
|---|---|
| material_processing | course_text, source_metadata |
| assessment_generation | course_text, source_metadata, knowledge_summary |
| plan_generation | knowledge_summary, mastery_summary, exam_schedule, availability, task_progress |
| course_question（P1） | course_text, source_metadata, user_question |

### API-17 `POST /courses/{courseId}/materials`

**需求：** UC-01/SC-03/04。批量上传全部先验证，再为每份文件建一条资料和一个 Job；同一批次任一验证失败则整批拒绝；私有卷写入与 DB 登记采用临时文件+事务失败清理。解析失败是 Job 结果而非上传失败。

**请求**

`multipart/form-data`，文件为实际二进制；下列 JSON 仅为表单字段清单，不是实际 HTTP body。
```json
{
  "files": [
    "os.pdf"
  ],
  "consentId": "consent_01",
  "idempotencyKey": "upload_01"
}
```

**响应 `202`**

```json
{
  "jobs": [
    {
      "jobId": "job_01",
      "status": "pending",
      "resourceId": "mat_01"
    }
  ]
}
```

**特有失败：** FILE_TOO_LARGE、UNSUPPORTED_MEDIA_TYPE、INVALID_PDF、LIMIT_EXCEEDED、MODEL_CONSENT_REQUIRED。

### API-18 `GET /courses/{courseId}/materials`

**需求：** UC-01。资料列表，含 jobId、缺失页；已删除不返回。

**请求**

无请求体。

**响应 `200`**

```json
{
  "items": [
    {
      "id": "mat_01",
      "courseId": "course_01",
      "fileName": "os.pdf",
      "sizeBytes": 102400,
      "pageCount": 20,
      "status": "ready",
      "unparsedPages": [
        3
      ],
      "revision": 1,
      "jobId": "job_01",
      "createdAt": "2026-12-05T12:00:00+08:00"
    }
  ],
  "total": 1
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-19 `GET /materials/{id}/content`

**需求：** UC-01/02。授权 PDF 二进制预览；支持 Range（206）及 416；Content-Type: application/pdf，Content-Disposition: inline; filename*=UTF-8 编码文件名。无需 JSON 包装。

**请求**

请求头：可选 Range: bytes=0-1023

无请求体。

**响应 `200`**

二进制 PDF 文件（不是 JSON）；错误使用第 2 节 JSON。

**特有失败：** NOT_FOUND、INVALID_STATE（未保存/删除）。

### API-20 `GET /materials/{id}/pages`

**需求：** UC-01/02；在线阅读。返回发布后逐页文本，用于正文、来源定位；部分失败页 text=null，parsed=false；不返回私有路径。

**请求**

查询参数：fromPage 必填≥1；toPage 必填≥fromPage，每次最多10页，均不超过实际页数。示例 fromPage=12&toPage=12。

无请求体。

**响应 `200`**

```json
{
  "materialId": "mat_01",
  "pages": [
    {
      "page": 12,
      "text": "轮转调度使用时间片。",
      "parsed": true
    }
  ],
  "totalPages": 20
}
```

**特有失败：** INVALID_STATE（未 ready）。

### API-21 `GET /courses/{courseId}/knowledge-points`

**需求：** UC-02。返回课程全部知识点；不强制逐项人工确认。

**请求**

查询参数：included 可选 true/false，省略返回全部。

无请求体。

**响应 `200`**

按章节、标题和知识点 ID 升序返回。`total` 为筛选后的知识点数量。`included` 表示复习范围，`eligibleForAssessment` 由该知识点是否至少有一条有效来源决定。失效来源保留文件名和物理页码，`valid` 为 `false`。

```json
{
  "items": [
    {
      "id": "kp_01",
      "courseId": "course_01",
      "title": "进程调度",
      "chapter": "第三章",
      "description": "CPU 调度基础",
      "included": true,
      "origin": "generated",
      "sources": [
        {
          "chunkId": "chunk_01",
          "materialId": "mat_01",
          "fileName": "os.pdf",
          "page": 12,
          "valid": true
        }
      ],
      "eligibleForAssessment": true,
      "revision": 1
    }
  ],
  "total": 1
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-22 `POST /courses/{courseId}/knowledge-points`

**需求：** UC-02。人工新增，sourceChunkIds 默认 []；chapter 默认“未分类”，description 默认空；included 默认 true。无有效来源不参与自动出题；手动复习可用。

来源必须是本人该课程已发布的有效片段。纳入复习范围的新知识点提升 `inputRevision`。服务端按课程、规范化章节和标题判重。同幂等键和同一请求内容重放原 `201`，同幂等键使用不同内容返回 `409 IDEMPOTENCY_CONFLICT`。不同请求新增同章同名知识点返回 `409 INVALID_STATE`，用户可编辑已有知识点。

**请求**

```json
{
  "title": "调度公平性",
  "chapter": "第三章",
  "description": "自定义复习重点",
  "included": true,
  "sourceChunkIds": [],
  "idempotencyKey": "kp_create_01"
}
```

**响应 `201`**

```json
{
  "id": "kp_03",
  "courseId": "course_01",
  "title": "调度公平性",
  "chapter": "第三章",
  "description": "自定义复习重点",
  "included": true,
  "origin": "manual",
  "sources": [],
  "eligibleForAssessment": false,
  "revision": 1
}
```

**特有失败：** INVALID_SOURCE。

### API-23 `PATCH /knowledge-points/{id}`

**需求：** UC-02。可改 title/chapter/description/included/sourceChunkIds（整量替换引用）。保留来源历史及 origin；若人工修正自动提取点，origin 仍为 generated，变更审计另存；变更仅影响后续生成，不覆盖原测验/计划。

`sourceChunkIds` 省略时沿用当前来源，传空数组时移除全部当前引用。替换时每个片段必须属于本人该课程，已发布且有效。移除的引用保留历史，编辑审计保存变更前后的字段与来源 ID。重复提交相同字段和当前修订号时返回当前状态。实际变更提升知识点 `revision`，涉及复习范围内知识点的变更同时提升 `inputRevision` 并返回复核提示。章节或标题变更引发同章同名冲突时返回 `409 INVALID_STATE`。

**请求**

```json
{
  "revision": 1,
  "title": "时间片轮转调度",
  "sourceChunkIds": [
    "chunk_01"
  ],
  "included": true
}
```

**响应 `200`**

```json
{
  "knowledgePoint": {
    "id": "kp_01",
    "courseId": "course_01",
    "title": "时间片轮转调度",
    "chapter": "第三章",
    "description": "CPU 调度基础",
    "included": true,
    "origin": "generated",
    "sources": [
      {
        "chunkId": "chunk_01",
        "materialId": "mat_01",
        "fileName": "os.pdf",
        "page": 12,
        "valid": true
      }
    ],
    "eligibleForAssessment": true,
    "revision": 2
  },
  "inputRevision": 9,
  "planImpact": {
    "reviewSuggested": true,
    "affectedTaskKeys": [
      "task_01"
    ],
    "reasons": [
      "PLANNING_INPUT_CHANGED"
    ]
  }
}
```

**特有失败：** INVALID_SOURCE、VERSION_CONFLICT。

### API-24 `POST /courses/{courseId}/search`

P0 SC-01/04 来源定位。服务端验证会话、CSRF 和课程归属，仅检索本人课程中已发布、有效且资料状态为 `ready` 的片段。检索使用本地 BM25 和 E5 向量。

BM25 按课程计算词频和文档频率。连续中文按相邻双字切分，字母、数字和编号按词匹配。

**请求**

- `query` 必填，去除首尾空白后长 1–1000 字符。
- `limit` 可选，每页条数，默认 5，取值为 1–10 的整数。
- `offset` 可选，当前页在结果列表中的起始位置，默认 0，取值为非负整数。

```json
{
  "query": "时间片轮转",
  "limit": 5,
  "offset": 0
}
```

**响应 `200`**

- 两路各取最多 30 个候选，按 `chunkId` 去重，经等权 RRF（`k = 60`）融合后按 `score` 降序、`chunkId` 升序排列，再取最多 30 条作为可浏览范围。`score` 是 0–1 的归一化融合分数，两路均排第 1 的片段得 1 分。向量路候选使用 §5.1 的余弦相似度门槛。
- `total` 为应用 30 条上限后、分页前的命中数。`items` 从 `offset` 开始取最多 `limit` 条。结果不足时返回实际条数。无命中时 `items` 为 `[]`，`total` 为 `0`。`offset` 达到或超过 `total` 时返回空页。

```json
{
  "items": [
    {
      "chunkId": "chunk_01",
      "text": "轮转调度使用时间片。",
      "score": 1.0,
      "source": {
        "chunkId": "chunk_01",
        "materialId": "mat_01",
        "fileName": "os.pdf",
        "page": 12,
        "valid": true
      }
    }
  ],
  "total": 1
}
```

**资料页交互**

学生输入关键词后点击「检索来源」。页面代码发起首屏请求，并在下一页的 `offset` 小于 `total` 时显示「加载更多」。下一页的 `offset` 等于本页起始位置加本页返回条数。页面按片段 ID 去重后追加结果。更换关键词或课程后，从 `offset=0` 开始。资料在两次请求之间变更时，排序和 `total` 可能变化。

参数、权限和其他错误适用第 2 节。

### API-25 `GET /sources/{chunkId}`

**需求：** P0 来源定位。返回真实引用；已失效历史引用仍可查元数据（本人），不可读取删除内容；不存在/他人 404。

**请求**

无请求体。

**响应 `200`**

```json
{
  "chunkId": "chunk_01",
  "materialId": "mat_01",
  "fileName": "os.pdf",
  "page": 12,
  "valid": true
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-26 `PUT /courses/{courseId}/diagnostic-decision`

**需求：** Design §7.1/7.3.2；UC-03 支撑。仅用户主动选择 deferred、skipped 或 undecided（重开选择）可提交；participating 由测验发布设置，completed 由有效提交设置；跳过和暂缓不改变掌握或必做完成率、不阻塞计划。revision 为课程修订。

**请求**

```json
{
  "revision": 1,
  "decision": "skipped"
}
```

**响应 `200`**

```json
{
  "courseId": "course_01",
  "diagnosticDecision": "skipped",
  "revision": 2
}
```

**特有失败：** VERSION_CONFLICT、INVALID_INPUT。

### API-27 `POST /courses/{courseId}/assessments`

**需求：** UC-03/18/SC-01。kind diagnostic/retest；knowledgePointIds 省略或 [] 表示当前范围内全部可出题点；明确列表中的任何无有效证据/不在范围点都拒绝。questionCount 默认10，1–20；生成恰好请求数量，不足则 Job failed，不发布残缺试卷。

**请求**

```json
{
  "kind": "diagnostic",
  "knowledgePointIds": [
    "kp_01"
  ],
  "questionCount": 1,
  "consentId": "consent_02",
  "idempotencyKey": "assessment_gen_01"
}
```

**响应 `202`**

```json
{
  "jobId": "job_02",
  "status": "pending",
  "resourceId": null
}
```

**特有失败：** INSUFFICIENT_EVIDENCE、INVALID_INPUT、MODEL_CONSENT_REQUIRED。

### API-28 `GET /courses/{courseId}/assessments`

**需求：** UC-03/18；历史入口。列表只返回摘要，不含答案；含 ready/submitted，不含 deleted。

**请求**

查询参数：kind、status 可选；limit、offset。

无请求体。

**响应 `200`**

```json
{
  "items": [
    {
      "id": "as_01",
      "courseId": "course_01",
      "kind": "diagnostic",
      "status": "ready",
      "questionCount": 1,
      "createdAt": "2026-12-05T12:08:00+08:00",
      "submissionId": null
    }
  ],
  "total": 1
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-29 `GET /assessments/{assessmentId}`

**需求：** UC-03/18。交卷前仅题干、选项及主要知识点；任何未交卷响应、Job 或概览均不得泄漏参考答案和解释。已交卷状态也使用该 DTO，答案单独由 results 提供。

**请求**

无请求体。

**响应 `200`**

```json
{
  "id": "as_01",
  "courseId": "course_01",
  "kind": "diagnostic",
  "status": "ready",
  "questionCount": 1,
  "questions": [
    {
      "id": "q_01",
      "knowledgePointId": "kp_01",
      "stem": "轮转调度的基本时间单位是什么？",
      "options": [
        {
          "id": "A",
          "text": "时间片"
        },
        {
          "id": "B",
          "text": "页框"
        },
        {
          "id": "C",
          "text": "磁盘块"
        },
        {
          "id": "D",
          "text": "文件描述符"
        }
      ]
    }
  ],
  "createdAt": "2026-12-05T12:08:00+08:00",
  "submissionId": null
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-30 `POST /assessments/{assessmentId}/submissions`

**需求：** UC-03/18。必须对所有题目各提交一个合法选项，不重复、不遗漏；评分与掌握更新同一事务；每份测验仅一个有效提交。重复相同答卷返回原 submissionId 与当前重算结果（HTTP 200）；不同答卷拒绝。

**请求**

```json
{
  "answers": [
    {
      "questionId": "q_01",
      "optionId": "A"
    }
  ],
  "idempotencyKey": "submit_01"
}
```

**响应 `200`**

```json
{
  "assessmentId": "as_01",
  "submissionId": "sub_01",
  "score": 100,
  "validQuestionCount": 1,
  "correctCount": 1,
  "submittedAt": "2026-12-05T12:10:00+08:00",
  "masteryUpdates": [
    {
      "knowledgePointId": "kp_01",
      "measuredScore": 100,
      "sampleCount": 1,
      "measuredAt": "2026-12-05T12:10:00+08:00",
      "selfAssessment": null,
      "selfAssessedAt": null,
      "planningBasis": "measurement",
      "planningScore": 100,
      "revision": 1
    }
  ],
  "planImpact": {
    "reviewSuggested": true,
    "affectedTaskKeys": [
      "task_01"
    ],
    "reasons": [
      "PLANNING_INPUT_CHANGED"
    ]
  },
  "questionResults": [
    {
      "questionId": "q_01",
      "knowledgePointId": "kp_01",
      "selectedOptionId": "A",
      "correctOptionId": "A",
      "isCorrect": true,
      "validity": "valid",
      "explanation": "轮转调度使用时间片。",
      "sources": [
        {
          "chunkId": "chunk_01",
          "materialId": "mat_01",
          "fileName": "os.pdf",
          "page": 12,
          "valid": true
        }
      ]
    }
  ]
}
```

**特有失败：** INVALID_ANSWERS、INVALID_STATE（已提交不同答案/已删除）。

### API-31 `GET /assessments/{assessmentId}/results`

**需求：** UC-03/18。交卷后取得当前重算结果；未交卷不得访问参考答案。

**请求**

无请求体。

**响应 `200`**

```json
{
  "assessmentId": "as_01",
  "submissionId": "sub_01",
  "score": 100,
  "validQuestionCount": 1,
  "correctCount": 1,
  "submittedAt": "2026-12-05T12:10:00+08:00",
  "masteryUpdates": [
    {
      "knowledgePointId": "kp_01",
      "measuredScore": 100,
      "sampleCount": 1,
      "measuredAt": "2026-12-05T12:10:00+08:00",
      "selfAssessment": null,
      "selfAssessedAt": null,
      "planningBasis": "measurement",
      "planningScore": 100,
      "revision": 1
    }
  ],
  "planImpact": {
    "reviewSuggested": true,
    "affectedTaskKeys": [
      "task_01"
    ],
    "reasons": [
      "PLANNING_INPUT_CHANGED"
    ]
  },
  "questionResults": [
    {
      "questionId": "q_01",
      "knowledgePointId": "kp_01",
      "selectedOptionId": "A",
      "correctOptionId": "A",
      "isCorrect": true,
      "validity": "valid",
      "explanation": "轮转调度使用时间片。",
      "sources": [
        {
          "chunkId": "chunk_01",
          "materialId": "mat_01",
          "fileName": "os.pdf",
          "page": 12,
          "valid": true
        }
      ]
    }
  ]
}
```

**特有失败：** INVALID_STATE（未交卷）。

### API-32 `POST /assessments/{assessmentId}/questions/{questionId}/feedback`

**需求：** UC-22。已交卷学生报告问题题；一次反馈将题标 pending_review，排除评分并重算所有受影响指标；重复反馈不重复计算；原答案保留。

**请求**

```json
{
  "reason": "选项含义可能存在歧义",
  "idempotencyKey": "feedback_01"
}
```

**响应 `200`**

```json
{
  "feedbackId": "fb_01",
  "questionId": "q_01",
  "validity": "pending_review",
  "result": {
    "assessmentId": "as_01",
    "submissionId": "sub_01",
    "score": null,
    "validQuestionCount": 0,
    "correctCount": 0,
    "submittedAt": "2026-12-05T12:10:00+08:00",
    "masteryUpdates": [
      {
        "knowledgePointId": "kp_01",
        "measuredScore": null,
        "sampleCount": 0,
        "measuredAt": null,
        "selfAssessment": null,
        "selfAssessedAt": null,
        "planningBasis": "unknown",
        "planningScore": null,
        "revision": 2
      }
    ],
    "planImpact": {
      "reviewSuggested": true,
      "affectedTaskKeys": [
        "task_01"
      ],
      "reasons": [
        "PLANNING_INPUT_CHANGED"
      ]
    },
    "questionResults": [
      {
        "questionId": "q_01",
        "knowledgePointId": "kp_01",
        "selectedOptionId": "A",
        "correctOptionId": "A",
        "isCorrect": null,
        "validity": "pending_review",
        "explanation": "轮转调度使用时间片。",
        "sources": [
          {
            "chunkId": "chunk_01",
            "materialId": "mat_01",
            "fileName": "os.pdf",
            "page": 12,
            "valid": true
          }
        ]
      }
    ]
  }
}
```

**特有失败：** INVALID_STATE（未交卷/问题题已反馈且不同请求）。

### API-33 `GET /courses/{courseId}/mastery`

**需求：** UC-14。按知识点返回测验指标、自评及规划依据；无有效题时 measuredScore=null、sampleCount=0、measuredAt=null；如无自评则 planningBasis=unknown、planningScore=null。

**请求**

无请求体。

**响应 `200`**

```json
{
  "items": [
    {
      "knowledgePointId": "kp_01",
      "measuredScore": 100,
      "sampleCount": 1,
      "measuredAt": "2026-12-05T12:10:00+08:00",
      "selfAssessment": null,
      "selfAssessedAt": null,
      "planningBasis": "measurement",
      "planningScore": 100,
      "revision": 1
    }
  ],
  "total": 1
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-34 `PUT /knowledge-points/{id}/self-assessment`

**需求：** UC-14。revision 为掌握记录修订；首次无记录时=0。score 0–100，允许 null 清除自评；不改测验事实。

**请求**

```json
{
  "revision": 1,
  "score": 60
}
```

**响应 `200`**

```json
{
  "mastery": {
    "knowledgePointId": "kp_01",
    "measuredScore": 100,
    "sampleCount": 1,
    "measuredAt": "2026-12-05T12:10:00+08:00",
    "selfAssessment": 60,
    "selfAssessedAt": "2026-12-05T12:11:00+08:00",
    "planningBasis": "self_assessment",
    "planningScore": 60,
    "revision": 2
  },
  "inputRevision": 9,
  "planImpact": {
    "reviewSuggested": true,
    "affectedTaskKeys": [
      "task_01"
    ],
    "reasons": [
      "PLANNING_INPUT_CHANGED"
    ]
  }
}
```

**特有失败：** VERSION_CONFLICT。

### API-35 `GET /jobs`

**需求：** 公共 Job。查询本人 Job，便于页面恢复轮询；默认全部状态。

**请求**

查询参数：status、kind、courseId 可选；limit、offset。

无请求体。

**响应 `200`**

```json
{
  "items": [
    {
      "jobId": "job_01",
      "kind": "material_processing",
      "status": "running",
      "stage": "extract_knowledge",
      "attempt": 1,
      "resourceId": "mat_01",
      "courseIds": [
        "course_01"
      ],
      "result": null,
      "error": null,
      "createdAt": "2026-12-05T12:00:00+08:00",
      "updatedAt": "2026-12-05T12:00:12+08:00",
      "cancelRequested": false,
      "canRetry": false
    }
  ],
  "total": 1
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-36 `GET /jobs/{jobId}`

**需求：** 公共 Job。返回完整状态。非终态 result=null、error=null；failed/cancelled result=null 且 error 非 null；succeeded error=null 且 result 为类型化引用，见后文。

**请求**

无请求体。

**响应 `200`**

```json
{
  "jobId": "job_01",
  "kind": "material_processing",
  "status": "running",
  "stage": "extract_knowledge",
  "attempt": 1,
  "resourceId": "mat_01",
  "courseIds": [
    "course_01"
  ],
  "result": null,
  "error": null,
  "createdAt": "2026-12-05T12:00:00+08:00",
  "updatedAt": "2026-12-05T12:00:12+08:00",
  "cancelRequested": false,
  "canRetry": false
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-37 `POST /jobs/{jobId}/retry`

**需求：** UC-01/03/04/05 支撑。只允许 failed 且 canRetry=true；同一个 Job ID，attempt 已用次数不重置，保留安全检查点；若次数用尽、预算耗尽、授权或输入已变化，须修复原因后创建新意图（资料用 reprocess）。

**请求**

```json
{
  "idempotencyKey": "retry_01"
}
```

**响应 `202`**

```json
{
  "jobId": "job_01",
  "status": "pending",
  "resourceId": "mat_01"
}
```

**特有失败：** INVALID_STATE、MODEL_CONSENT_REQUIRED、VERSION_CONFLICT。

### API-38 `POST /jobs/{jobId}/cancel`

**需求：** UC-01/03/04/05 支撑。pending 在事务中直接 cancelled；running 设置 cancelRequested=true，等待安全检查点；已成功不得撤回正式结果。返回最新 Job，终态 cancelled 后停止轮询。

**请求**

```json
{
  "idempotencyKey": "cancel_01"
}
```

**响应 `200`**

```json
{
  "jobId": "job_01",
  "kind": "material_processing",
  "status": "running",
  "stage": "extract_knowledge",
  "attempt": 1,
  "resourceId": "mat_01",
  "courseIds": [
    "course_01"
  ],
  "result": null,
  "error": null,
  "createdAt": "2026-12-05T12:00:00+08:00",
  "updatedAt": "2026-12-05T12:00:12+08:00",
  "cancelRequested": true,
  "canRetry": false
}
```

**特有失败：** JOB_ALREADY_FINISHED（已成功/失败）。

### API-39 `POST /materials/{id}/reprocess`

**需求：** UC-01 支撑。资料已保存但 Job 失败或取消且不能继续时重新处理；仅 failed 状态或已取消的未发布资料；创建新 Job，保留文件 ID，递增资料 revision。成功的 ready 文件不使用此接口，先删后传是新意图。

**请求**

```json
{
  "revision": 1,
  "consentId": "consent_01",
  "idempotencyKey": "reprocess_01"
}
```

**响应 `202`**

```json
{
  "jobId": "job_04",
  "status": "pending",
  "resourceId": "mat_01"
}
```

**特有失败：** INVALID_STATE、VERSION_CONFLICT、MODEL_CONSENT_REQUIRED。

### API-40 `POST /plan-drafts`

**需求：** UC-04/05/16。initial/replan 异步 202；manual_adjustment 同步 201。initial 仅当前计划为空时使用；已有计划使用 replan，basePlanVersionId 必须为当前版本。courseIds 1–10、去重；replan 必须覆盖当前计划全部仍有效且未完成的必需工作，新增课程可加入，明确删除课程/缩小复习范围需先保存对应业务变更。manual_adjustment 仅复制当前安排并修改草案，不调用模型、不需授权。

**请求**

```json
{
  "mode": "initial",
  "courseIds": [
    "course_01",
    "course_02"
  ],
  "basePlanVersionId": null,
  "consentId": "consent_03",
  "idempotencyKey": "plan_01"
}
```

**响应 `202`**

```json
{
  "jobId": "job_03",
  "status": "pending",
  "resourceId": null
}
```

**特有失败：** VERSION_CONFLICT、INVALID_INPUT（空范围、过期考试、未配置时间）、MODEL_CONSENT_REQUIRED。

**同一路由：重规划请求与响应**
```json
{
  "mode": "replan",
  "courseIds": [
    "course_01",
    "course_02"
  ],
  "basePlanVersionId": "version_01",
  "consentId": "consent_03",
  "idempotencyKey": "replan_01"
}
```
```json
{
  "jobId": "job_05",
  "status": "pending",
  "resourceId": null
}
```
**同一路由：手动调整请求与响应（201）**
```json
{
  "mode": "manual_adjustment",
  "courseIds": [
    "course_01",
    "course_02"
  ],
  "basePlanVersionId": "version_01",
  "consentId": null,
  "idempotencyKey": "manual_01"
}
```
```json
{
  "draftId": "draft_02",
  "mode": "manual_adjustment",
  "revision": 1,
  "inputRevision": 9,
  "basePlanVersionId": "version_01",
  "status": "draft",
  "feasibility": "feasible",
  "canConfirm": true,
  "stale": false,
  "courseIds": [
    "course_01",
    "course_02"
  ],
  "tasks": [
    {
      "taskKey": "task_01",
      "courseId": "course_01",
      "knowledgePointIds": [
        "kp_01"
      ],
      "title": "复习进程调度",
      "kind": "review",
      "required": true,
      "estimatedMinutes": 45,
      "priority": 4,
      "reason": "巩固进程调度概念",
      "dependencyTaskKeys": [],
      "sourceRefs": [
        {
          "chunkId": "chunk_01",
          "materialId": "mat_01",
          "fileName": "os.pdf",
          "page": 12,
          "valid": true
        }
      ],
      "startAt": "2026-12-06T19:00:00+08:00",
      "endAt": "2026-12-06T19:45:00+08:00",
      "status": "not_started",
      "remainingMinutes": 45,
      "progressRevision": 1,
      "overdue": false,
      "executionState": "valid",
      "executionReasons": [],
      "fixedStartAt": null
    },
    {
      "taskKey": "task_02",
      "courseId": "course_02",
      "knowledgePointIds": [
        "kp_02"
      ],
      "title": "复习 TCP",
      "kind": "review",
      "required": true,
      "estimatedMinutes": 30,
      "priority": 3,
      "reason": "复习传输层",
      "dependencyTaskKeys": [],
      "sourceRefs": [
        {
          "chunkId": "chunk_02",
          "materialId": "mat_02",
          "fileName": "network.pdf",
          "page": 8,
          "valid": true
        }
      ],
      "startAt": "2026-12-06T19:45:00+08:00",
      "endAt": "2026-12-06T20:15:00+08:00",
      "status": "not_started",
      "remainingMinutes": 30,
      "progressRevision": 1,
      "overdue": false,
      "executionState": "valid",
      "executionReasons": [],
      "fixedStartAt": null
    }
  ],
  "unscheduledTasks": [],
  "conflicts": [],
  "gapMinutes": null,
  "diff": [],
  "createdAt": "2026-12-05T12:12:00+08:00"
}
```

### API-41 `GET /plan-drafts/{id}`

**需求：** UC-04/05/16。读取候选的完整快照。canConfirm 由 status=draft、stale=false、硬约束通过且无未覆盖必需任务共同决定；stale 在查询时依据最新输入和 base 计算。草案和历史不进入当前日历。

**请求**

无请求体。

**响应 `200`**

```json
{
  "draftId": "draft_01",
  "mode": "initial",
  "revision": 1,
  "inputRevision": 8,
  "basePlanVersionId": null,
  "status": "draft",
  "feasibility": "feasible",
  "canConfirm": true,
  "stale": false,
  "courseIds": [
    "course_01",
    "course_02"
  ],
  "tasks": [
    {
      "taskKey": "task_01",
      "courseId": "course_01",
      "knowledgePointIds": [
        "kp_01"
      ],
      "title": "复习进程调度",
      "kind": "review",
      "required": true,
      "estimatedMinutes": 45,
      "priority": 4,
      "reason": "巩固进程调度概念",
      "dependencyTaskKeys": [],
      "sourceRefs": [
        {
          "chunkId": "chunk_01",
          "materialId": "mat_01",
          "fileName": "os.pdf",
          "page": 12,
          "valid": true
        }
      ],
      "startAt": "2026-12-06T19:00:00+08:00",
      "endAt": "2026-12-06T19:45:00+08:00",
      "status": "not_started",
      "remainingMinutes": 45,
      "progressRevision": 1,
      "overdue": false,
      "executionState": "valid",
      "executionReasons": [],
      "fixedStartAt": null
    },
    {
      "taskKey": "task_02",
      "courseId": "course_02",
      "knowledgePointIds": [
        "kp_02"
      ],
      "title": "复习 TCP",
      "kind": "review",
      "required": true,
      "estimatedMinutes": 30,
      "priority": 3,
      "reason": "复习传输层",
      "dependencyTaskKeys": [],
      "sourceRefs": [
        {
          "chunkId": "chunk_02",
          "materialId": "mat_02",
          "fileName": "network.pdf",
          "page": 8,
          "valid": true
        }
      ],
      "startAt": "2026-12-06T19:45:00+08:00",
      "endAt": "2026-12-06T20:15:00+08:00",
      "status": "not_started",
      "remainingMinutes": 30,
      "progressRevision": 1,
      "overdue": false,
      "executionState": "valid",
      "executionReasons": [],
      "fixedStartAt": null
    }
  ],
  "unscheduledTasks": [],
  "conflicts": [],
  "gapMinutes": null,
  "diff": [
    {
      "taskKey": "task_01",
      "change": "added",
      "before": null,
      "after": {
        "startAt": "2026-12-06T19:00:00+08:00",
        "endAt": "2026-12-06T19:45:00+08:00",
        "estimatedMinutes": 45
      },
      "reason": "初次规划"
    },
    {
      "taskKey": "task_02",
      "change": "added",
      "before": null,
      "after": {
        "startAt": "2026-12-06T19:45:00+08:00",
        "endAt": "2026-12-06T20:15:00+08:00",
        "estimatedMinutes": 30
      },
      "reason": "初次规划"
    }
  ],
  "createdAt": "2026-12-05T12:12:00+08:00"
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

**不可行草案示例（HTTP 200）**：假设仅剩 60 分钟可用，两个独立必需任务分别 45/30 分钟；程序只能安排前者，全局有效容量上界 60，需求 75，证实缺口至少 15 分钟。以下为独立场景，输入修订=10。
```json
{
  "draftId": "draft_short",
  "mode": "initial",
  "revision": 1,
  "inputRevision": 10,
  "basePlanVersionId": null,
  "status": "draft",
  "feasibility": "proven_insufficient",
  "canConfirm": false,
  "stale": false,
  "courseIds": [
    "course_01",
    "course_02"
  ],
  "tasks": [
    {
      "taskKey": "task_01",
      "courseId": "course_01",
      "knowledgePointIds": [
        "kp_01"
      ],
      "title": "复习进程调度",
      "kind": "review",
      "required": true,
      "estimatedMinutes": 45,
      "priority": 4,
      "reason": "巩固进程调度概念",
      "dependencyTaskKeys": [],
      "sourceRefs": [
        {
          "chunkId": "chunk_01",
          "materialId": "mat_01",
          "fileName": "os.pdf",
          "page": 12,
          "valid": true
        }
      ],
      "startAt": "2026-12-06T19:00:00+08:00",
      "endAt": "2026-12-06T19:45:00+08:00",
      "status": "not_started",
      "remainingMinutes": 45,
      "progressRevision": 1,
      "overdue": false,
      "executionState": "valid",
      "executionReasons": [],
      "fixedStartAt": null
    }
  ],
  "unscheduledTasks": [
    {
      "taskKey": "task_02",
      "courseId": "course_02",
      "knowledgePointIds": [
        "kp_02"
      ],
      "title": "复习 TCP",
      "required": true,
      "estimatedMinutes": 30,
      "reasonCode": "NO_CONTIGUOUS_SLOT",
      "reason": "没有足够连续时段"
    }
  ],
  "conflicts": [],
  "gapMinutes": 15,
  "diff": [
    {
      "taskKey": "task_01",
      "change": "added",
      "before": null,
      "after": {
        "startAt": "2026-12-06T19:00:00+08:00",
        "endAt": "2026-12-06T19:45:00+08:00",
        "estimatedMinutes": 45
      },
      "reason": "初次规划"
    },
    {
      "taskKey": "task_02",
      "change": "unscheduled",
      "before": null,
      "after": null,
      "reason": "可用时间不足"
    }
  ],
  "createdAt": "2026-12-05T12:12:00+08:00"
}
```

### API-42 `GET /plan-drafts`

**需求：** UC-04/05/16；恢复草案。本人草案摘要列表，前端可在页面重开后恢复。

**请求**

查询参数：status 可选；limit、offset。

无请求体。

**响应 `200`**

```json
{
  "items": [
    {
      "draftId": "draft_01",
      "mode": "initial",
      "revision": 1,
      "inputRevision": 8,
      "basePlanVersionId": null,
      "status": "draft",
      "feasibility": "feasible",
      "canConfirm": true,
      "stale": false,
      "courseIds": [
        "course_01",
        "course_02"
      ],
      "createdAt": "2026-12-05T12:12:00+08:00"
    }
  ],
  "total": 1
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-43 `PATCH /plan-drafts/{id}`

**需求：** UC-04/05/16。同步重新排程，不调用模型。revision 必填；taskEdits 为非空数组，taskKey 唯一；每项可改 estimatedMinutes、priority、fixedStartAt（null 清除固定时间），未传字段不变。只允许未完成工作，预计时长为新的剩余工作量；固定时刻按硬约束校验，不合法时返回不可确认草案并列出冲突。依赖、范围、考试日期不得在该接口隐式修改；候选已过期需新生成。

**请求**

```json
{
  "revision": 1,
  "taskEdits": [
    {
      "taskKey": "task_01",
      "estimatedMinutes": 60,
      "priority": 5,
      "fixedStartAt": null
    }
  ],
  "idempotencyKey": "draft_edit_01"
}
```

**响应 `200`**

```json
{
  "draftId": "draft_01",
  "mode": "initial",
  "revision": 2,
  "inputRevision": 8,
  "basePlanVersionId": null,
  "status": "draft",
  "feasibility": "feasible",
  "canConfirm": true,
  "stale": false,
  "courseIds": [
    "course_01",
    "course_02"
  ],
  "tasks": [
    {
      "taskKey": "task_01",
      "courseId": "course_01",
      "knowledgePointIds": [
        "kp_01"
      ],
      "title": "复习进程调度",
      "kind": "review",
      "required": true,
      "estimatedMinutes": 60,
      "priority": 5,
      "reason": "巩固进程调度概念",
      "dependencyTaskKeys": [],
      "sourceRefs": [
        {
          "chunkId": "chunk_01",
          "materialId": "mat_01",
          "fileName": "os.pdf",
          "page": 12,
          "valid": true
        }
      ],
      "startAt": "2026-12-06T19:00:00+08:00",
      "endAt": "2026-12-06T20:00:00+08:00",
      "status": "not_started",
      "remainingMinutes": 60,
      "progressRevision": 1,
      "overdue": false,
      "executionState": "valid",
      "executionReasons": [],
      "fixedStartAt": null
    },
    {
      "taskKey": "task_02",
      "courseId": "course_02",
      "knowledgePointIds": [
        "kp_02"
      ],
      "title": "复习 TCP",
      "kind": "review",
      "required": true,
      "estimatedMinutes": 30,
      "priority": 3,
      "reason": "复习传输层",
      "dependencyTaskKeys": [],
      "sourceRefs": [
        {
          "chunkId": "chunk_02",
          "materialId": "mat_02",
          "fileName": "network.pdf",
          "page": 8,
          "valid": true
        }
      ],
      "startAt": "2026-12-06T20:00:00+08:00",
      "endAt": "2026-12-06T20:30:00+08:00",
      "status": "not_started",
      "remainingMinutes": 30,
      "progressRevision": 1,
      "overdue": false,
      "executionState": "valid",
      "executionReasons": [],
      "fixedStartAt": null
    }
  ],
  "unscheduledTasks": [],
  "conflicts": [],
  "gapMinutes": null,
  "diff": [
    {
      "taskKey": "task_01",
      "change": "added",
      "before": null,
      "after": {
        "startAt": "2026-12-06T19:00:00+08:00",
        "endAt": "2026-12-06T20:00:00+08:00",
        "estimatedMinutes": 60
      },
      "reason": "初次规划，用户调整时长"
    },
    {
      "taskKey": "task_02",
      "change": "added",
      "before": null,
      "after": {
        "startAt": "2026-12-06T20:00:00+08:00",
        "endAt": "2026-12-06T20:30:00+08:00",
        "estimatedMinutes": 30
      },
      "reason": "初次规划"
    }
  ],
  "createdAt": "2026-12-05T12:12:00+08:00"
}
```

**特有失败：** STALE_DRAFT、VERSION_CONFLICT、INVALID_INPUT。

### API-44 `POST /plan-drafts/{id}/confirm`

**需求：** UC-04/05/16。显式用户确认。服务端锁定规划状态，复核 revision/inputRevision/base、来源、进度与全部硬约束，确保无必需任务遗漏；版本、任务快照、确认记录、current 指针、输入修订原子提交。返回新版本。不能直接 POST 正式任务。

**请求**

```json
{
  "revision": 1,
  "idempotencyKey": "confirm_01"
}
```

**响应 `200`**

```json
{
  "plan": {
    "id": "version_01",
    "status": "active",
    "versionNumber": 1,
    "courseIds": [
      "course_01",
      "course_02"
    ],
    "basePlanVersionId": null,
    "confirmedAt": "2026-12-05T12:14:00+08:00",
    "tasks": [
      {
        "taskKey": "task_01",
        "courseId": "course_01",
        "knowledgePointIds": [
          "kp_01"
        ],
        "title": "复习进程调度",
        "kind": "review",
        "required": true,
        "estimatedMinutes": 45,
        "priority": 4,
        "reason": "巩固进程调度概念",
        "dependencyTaskKeys": [],
        "sourceRefs": [
          {
            "chunkId": "chunk_01",
            "materialId": "mat_01",
            "fileName": "os.pdf",
            "page": 12,
            "valid": true
          }
        ],
        "startAt": "2026-12-06T19:00:00+08:00",
        "endAt": "2026-12-06T19:45:00+08:00",
        "status": "not_started",
        "remainingMinutes": 45,
        "progressRevision": 1,
        "overdue": false,
        "executionState": "valid",
        "executionReasons": [],
        "fixedStartAt": null
      },
      {
        "taskKey": "task_02",
        "courseId": "course_02",
        "knowledgePointIds": [
          "kp_02"
        ],
        "title": "复习 TCP",
        "kind": "review",
        "required": true,
        "estimatedMinutes": 30,
        "priority": 3,
        "reason": "复习传输层",
        "dependencyTaskKeys": [],
        "sourceRefs": [
          {
            "chunkId": "chunk_02",
            "materialId": "mat_02",
            "fileName": "network.pdf",
            "page": 8,
            "valid": true
          }
        ],
        "startAt": "2026-12-06T19:45:00+08:00",
        "endAt": "2026-12-06T20:15:00+08:00",
        "status": "not_started",
        "remainingMinutes": 30,
        "progressRevision": 1,
        "overdue": false,
        "executionState": "valid",
        "executionReasons": [],
        "fixedStartAt": null
      }
    ]
  },
  "inputRevision": 9
}
```

**特有失败：** STALE_DRAFT、VERSION_CONFLICT、SCHEDULE_CONFLICT、INVALID_STATE；事务失败不覆盖旧版本。

### API-45 `POST /plan-drafts/{id}/reject`

**需求：** UC-04/05。只可拒绝 draft；不改变日历；已过期草案也可拒绝。

**请求**

```json
{
  "revision": 1,
  "idempotencyKey": "reject_01"
}
```

**响应 `200`**

```json
{
  "draftId": "draft_01",
  "revision": 2,
  "status": "rejected",
  "currentPlanVersionId": null
}
```

**特有失败：** VERSION_CONFLICT、INVALID_STATE。

### API-46 `GET /plans/current`

**需求：** UC-15。返回当前版本，无计划时返回 {"plan":null}，HTTP 200；以最新考试、来源和时段计算每项 executionState/Reasons；当前版本仍保留已失效和已完成记录。仅 valid 且未完成任务可执行。

**请求**

无请求体。

**响应 `200`**

```json
{
  "plan": {
    "id": "version_01",
    "status": "active",
    "versionNumber": 1,
    "courseIds": [
      "course_01",
      "course_02"
    ],
    "basePlanVersionId": null,
    "confirmedAt": "2026-12-05T12:14:00+08:00",
    "tasks": [
      {
        "taskKey": "task_01",
        "courseId": "course_01",
        "knowledgePointIds": [
          "kp_01"
        ],
        "title": "复习进程调度",
        "kind": "review",
        "required": true,
        "estimatedMinutes": 45,
        "priority": 4,
        "reason": "巩固进程调度概念",
        "dependencyTaskKeys": [],
        "sourceRefs": [
          {
            "chunkId": "chunk_01",
            "materialId": "mat_01",
            "fileName": "os.pdf",
            "page": 12,
            "valid": true
          }
        ],
        "startAt": "2026-12-06T19:00:00+08:00",
        "endAt": "2026-12-06T19:45:00+08:00",
        "status": "not_started",
        "remainingMinutes": 45,
        "progressRevision": 1,
        "overdue": false,
        "executionState": "valid",
        "executionReasons": [],
        "fixedStartAt": null
      },
      {
        "taskKey": "task_02",
        "courseId": "course_02",
        "knowledgePointIds": [
          "kp_02"
        ],
        "title": "复习 TCP",
        "kind": "review",
        "required": true,
        "estimatedMinutes": 30,
        "priority": 3,
        "reason": "复习传输层",
        "dependencyTaskKeys": [],
        "sourceRefs": [
          {
            "chunkId": "chunk_02",
            "materialId": "mat_02",
            "fileName": "network.pdf",
            "page": 8,
            "valid": true
          }
        ],
        "startAt": "2026-12-06T19:45:00+08:00",
        "endAt": "2026-12-06T20:15:00+08:00",
        "status": "not_started",
        "remainingMinutes": 30,
        "progressRevision": 1,
        "overdue": false,
        "executionState": "valid",
        "executionReasons": [],
        "fixedStartAt": null
      }
    ]
  }
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-47 `GET /plans/versions`

**需求：** UC-15。版本摘要列表；只读、不产生任务。

**请求**

查询参数：limit、offset。

无请求体。

**响应 `200`**

```json
{
  "items": [
    {
      "id": "version_01",
      "status": "active",
      "versionNumber": 1,
      "courseIds": [
        "course_01",
        "course_02"
      ],
      "basePlanVersionId": null,
      "confirmedAt": "2026-12-05T12:14:00+08:00"
    }
  ],
  "total": 1
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-48 `GET /plans/versions/{id}`

**需求：** UC-15。历史版本返回确认时安排及当时保存的进度快照，不与当前版本的实时进度混用；已删除课程的敏感正文不可回显，只保留必要历史元数据及失效标记。

**请求**

无请求体。

**响应 `200`**

```json
{
  "id": "version_01",
  "status": "superseded",
  "versionNumber": 1,
  "courseIds": [
    "course_01",
    "course_02"
  ],
  "basePlanVersionId": null,
  "confirmedAt": "2026-12-05T12:14:00+08:00",
  "tasks": [
    {
      "taskKey": "task_01",
      "courseId": "course_01",
      "knowledgePointIds": [
        "kp_01"
      ],
      "title": "复习进程调度",
      "kind": "review",
      "required": true,
      "estimatedMinutes": 45,
      "priority": 4,
      "reason": "巩固进程调度概念",
      "dependencyTaskKeys": [],
      "sourceRefs": [
        {
          "chunkId": "chunk_01",
          "materialId": "mat_01",
          "fileName": "os.pdf",
          "page": 12,
          "valid": true
        }
      ],
      "startAt": "2026-12-06T19:00:00+08:00",
      "endAt": "2026-12-06T19:45:00+08:00",
      "status": "not_started",
      "remainingMinutes": 45,
      "progressRevision": 1,
      "overdue": false,
      "executionState": "valid",
      "executionReasons": [],
      "fixedStartAt": null
    },
    {
      "taskKey": "task_02",
      "courseId": "course_02",
      "knowledgePointIds": [
        "kp_02"
      ],
      "title": "复习 TCP",
      "kind": "review",
      "required": true,
      "estimatedMinutes": 30,
      "priority": 3,
      "reason": "复习传输层",
      "dependencyTaskKeys": [],
      "sourceRefs": [
        {
          "chunkId": "chunk_02",
          "materialId": "mat_02",
          "fileName": "network.pdf",
          "page": 8,
          "valid": true
        }
      ],
      "startAt": "2026-12-06T19:45:00+08:00",
      "endAt": "2026-12-06T20:15:00+08:00",
      "status": "not_started",
      "remainingMinutes": 30,
      "progressRevision": 1,
      "overdue": false,
      "executionState": "valid",
      "executionReasons": [],
      "fixedStartAt": null
    }
  ]
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-49 `PATCH /plans/current/tasks/{taskKey}/progress`

**需求：** UC-17。planVersionId 为所见当前版本，progressRevision 为该任务修订。not_started 时 remainingMinutes=estimatedMinutes；in_progress 为正整数（允许用户修正剩余工作，不限于原预计时长，最大1440）；completed 时必须0。已完成任务不自动重开；非 valid 且未完成任务不能标为进行中或完成，需先处理来源/排程冲突。更新后仅提示重规划。

**请求**

```json
{
  "planVersionId": "version_01",
  "progressRevision": 1,
  "status": "in_progress",
  "remainingMinutes": 20,
  "idempotencyKey": "progress_01"
}
```

**响应 `200`**

```json
{
  "task": {
    "taskKey": "task_01",
    "courseId": "course_01",
    "knowledgePointIds": [
      "kp_01"
    ],
    "title": "复习进程调度",
    "kind": "review",
    "required": true,
    "estimatedMinutes": 45,
    "priority": 4,
    "reason": "巩固进程调度概念",
    "dependencyTaskKeys": [],
    "sourceRefs": [
      {
        "chunkId": "chunk_01",
        "materialId": "mat_01",
        "fileName": "os.pdf",
        "page": 12,
        "valid": true
      }
    ],
    "startAt": "2026-12-06T19:00:00+08:00",
    "endAt": "2026-12-06T19:45:00+08:00",
    "status": "in_progress",
    "remainingMinutes": 20,
    "progressRevision": 2,
    "overdue": false,
    "executionState": "valid",
    "executionReasons": [],
    "fixedStartAt": null
  },
  "inputRevision": 10,
  "planImpact": {
    "reviewSuggested": true,
    "affectedTaskKeys": [
      "task_01"
    ],
    "reasons": [
      "PLANNING_INPUT_CHANGED"
    ]
  }
}
```

**特有失败：** VERSION_CONFLICT、INVALID_STATE、INVALID_INPUT。

### API-50 `GET /progress`

**需求：** UC-19。每门课独立展示必做任务完成率、时间与测验/自评，不将未测评记0。completionPercent=completedRequiredTaskCount/requiredTaskCount×100，无必做任务为 null；scheduledMinutes 为当前版本预计分钟合计；completedTaskMinutes 为已完成任务的原计划时长（不是实测学习时长）；remainingMinutes 为未完成任务剩余时长合计，包括待调整项；meanMeasuredScore 与 meanSelfAssessment 分开按有记录知识点等权平均。

**请求**

查询参数：courseId 可选。

无请求体。

**响应 `200`**

```json
{
  "items": [
    {
      "courseId": "course_01",
      "requiredTaskCount": 1,
      "completedRequiredTaskCount": 0,
      "completionPercent": 0,
      "scheduledMinutes": 45,
      "remainingMinutes": 45,
      "completedTaskMinutes": 0,
      "measuredKnowledgePointCount": 1,
      "totalKnowledgePointCount": 1,
      "meanMeasuredScore": 100,
      "selfAssessedKnowledgePointCount": 0,
      "meanSelfAssessment": null,
      "examAt": "2026-12-19T09:00:00+08:00"
    }
  ],
  "total": 1
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-51 `POST /courses/{courseId}/questions`

**需求：** UC-20 · P1。每次独立问答；需 course_question 授权；无资料仍允许明确标注通用概念解释，不可猜测教师/考试范围等课程特定事实。

**请求**

```json
{
  "question": "时间片轮转是什么？",
  "consentId": "consent_04",
  "idempotencyKey": "qa_01"
}
```

**响应 `202`**

```json
{
  "jobId": "job_06",
  "status": "pending",
  "resourceId": null
}
```

**特有失败：** MODEL_CONSENT_REQUIRED、INVALID_INPUT。

### API-52 `GET /course-questions/{id}`

**需求：** UC-20 · P1。返回成功问答结果；课程依据与通用解释分块，课程特定事实无依据仅 limitations；通用解释 sources 必须 []。

**请求**

无请求体。

**响应 `200`**

```json
{
  "id": "qa_01",
  "courseId": "course_01",
  "question": "时间片轮转是什么？",
  "answerParts": [
    {
      "type": "course_evidence",
      "text": "轮转调度使用时间片。",
      "sources": [
        {
          "chunkId": "chunk_01",
          "materialId": "mat_01",
          "fileName": "os.pdf",
          "page": 12,
          "valid": true
        }
      ]
    },
    {
      "type": "general_explanation",
      "text": "通常通过周期性切换改善响应性。",
      "sources": []
    }
  ],
  "limitations": [],
  "createdAt": "2026-12-05T12:20:00+08:00"
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### 删除事务公共约定（UC-11 / UC-21）

所有课程、资料、答卷删除统一使用两阶段接口。预览为 GET、不产生持久业务修改，返回 10 分钟有效的签名 token（绑定本人、资源类型/ID、当前资源修订及影响集合 hash）。DELETE 必须带 `X-Delete-Token` 和 `Idempotency-Key` 请求头；服务器重算影响，任何影响变化返回 409 `DELETE_PREVIEW_STALE`，前端重新预览并再次确认。用户确认弹窗应显示 counts、affectedTaskKeys、warnings。DELETE 无请求体；执行成功返回结果计数、影响和新 inputRevision。删除逻辑按本人资源锁定，先逻辑删除及检索失效，事务后安全清理 PDF/向量正文；清理失败后台补偿，不能使已删除内容重新可检索。保留必要历史任务、时间、失效引用元数据与原答卷审计（被明确删除的答卷正文不得再提供给用户或模型；保留非敏感删除审计）。

### API-53 `GET /courses/{courseId}/delete-preview`

**需求：** UC-11/21。返回当前删除影响。knowledgePoints 统计受影响（可能失效）知识点；assessments/submissions 统计将被删除的记录，不将仅受来源影响的历史测验计作删除。

**请求**

无请求体。

**响应 `200`**

```json
{
  "resourceType": "course",
  "resourceId": "course_01",
  "deleteToken": "delete_token_course",
  "expiresAt": "2026-12-05T12:30:00+08:00",
  "counts": {
    "materials": 1,
    "knowledgePoints": 1,
    "assessments": 1,
    "submissions": 1,
    "affectedTasks": 1
  },
  "affectedTaskKeys": [
    "task_01"
  ],
  "warnings": [
    "该操作会影响关联学习记录，请确认。"
  ]
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-54 `DELETE /courses/{courseId}`

**需求：** UC-11/21。清理该课程资料、知识点、测验、掌握及检索；历史/当前关联任务保留必要快照并标 unavailable；不自动创建新版本。

**请求**

请求头：X-Delete-Token: delete_token_course；Idempotency-Key: delete_course_01

无请求体。

**响应 `200`**

```json
{
  "resourceType": "course",
  "resourceId": "course_01",
  "deleted": true,
  "counts": {
    "materials": 1,
    "knowledgePoints": 1,
    "assessments": 1,
    "submissions": 1,
    "affectedTasks": 1
  },
  "inputRevision": 11,
  "planImpact": {
    "reviewSuggested": true,
    "affectedTaskKeys": [
      "task_01"
    ],
    "reasons": [
      "PLANNING_INPUT_CHANGED"
    ]
  }
}
```

**特有失败：** DELETE_PREVIEW_STALE、VERSION_CONFLICT、INVALID_STATE。

### API-55 `GET /materials/{id}/delete-preview`

**需求：** UC-11/21。返回当前删除影响。knowledgePoints 统计受影响（可能失效）知识点；assessments/submissions 统计将被删除的记录，不将仅受来源影响的历史测验计作删除。

**请求**

无请求体。

**响应 `200`**

```json
{
  "resourceType": "material",
  "resourceId": "mat_01",
  "deleteToken": "delete_token_material",
  "expiresAt": "2026-12-05T12:30:00+08:00",
  "counts": {
    "materials": 1,
    "knowledgePoints": 1,
    "assessments": 0,
    "submissions": 0,
    "affectedTasks": 1
  },
  "affectedTaskKeys": [
    "task_01"
  ],
  "warnings": [
    "该操作会影响关联学习记录，请确认。"
  ]
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-56 `DELETE /materials/{id}`

**需求：** UC-11/21。仅删除资料及其可检索正文，知识点保留其他有效来源；全部失效的点不得新出题，依赖全部失效的任务 unavailable；已提交测验保留当时答卷与失效引用。

**请求**

请求头：X-Delete-Token: delete_token_material；Idempotency-Key: delete_material_01

无请求体。

**响应 `200`**

```json
{
  "resourceType": "material",
  "resourceId": "mat_01",
  "deleted": true,
  "counts": {
    "materials": 1,
    "knowledgePoints": 1,
    "assessments": 0,
    "submissions": 0,
    "affectedTasks": 1
  },
  "inputRevision": 11,
  "planImpact": {
    "reviewSuggested": true,
    "affectedTaskKeys": [
      "task_01"
    ],
    "reasons": [
      "PLANNING_INPUT_CHANGED"
    ]
  }
}
```

**特有失败：** DELETE_PREVIEW_STALE、VERSION_CONFLICT、INVALID_STATE。

### API-57 `GET /assessments/{assessmentId}/submissions/{id}/delete-preview`

**需求：** UC-11/21。返回当前删除影响。knowledgePoints 统计受影响（可能失效）知识点；assessments/submissions 统计将被删除的记录，不将仅受来源影响的历史测验计作删除。

**请求**

无请求体。

**响应 `200`**

```json
{
  "resourceType": "submission",
  "resourceId": "sub_01",
  "deleteToken": "delete_token_submission",
  "expiresAt": "2026-12-05T12:30:00+08:00",
  "counts": {
    "materials": 0,
    "knowledgePoints": 0,
    "assessments": 0,
    "submissions": 1,
    "affectedTasks": 0
  },
  "affectedTaskKeys": [],
  "warnings": [
    "该操作会影响关联学习记录，请确认。"
  ]
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-58 `DELETE /assessments/{assessmentId}/submissions/{id}`

**需求：** UC-11/21。删除指定已提交答卷及其关联结果，测验转 deleted（不可再交卷）；重算最近有效测验，保留自评，提示计划影响。

**请求**

请求头：X-Delete-Token: delete_token_submission；Idempotency-Key: delete_submission_01

无请求体。

**响应 `200`**

```json
{
  "resourceType": "submission",
  "resourceId": "sub_01",
  "deleted": true,
  "counts": {
    "materials": 0,
    "knowledgePoints": 0,
    "assessments": 0,
    "submissions": 1,
    "affectedTasks": 0
  },
  "inputRevision": 11,
  "planImpact": {
    "reviewSuggested": true,
    "affectedTaskKeys": [],
    "reasons": [
      "MASTERY_CHANGED"
    ]
  }
}
```

**特有失败：** DELETE_PREVIEW_STALE、VERSION_CONFLICT、INVALID_STATE。

### 原型扩展（不扩大 P0 验收）

Design §7 的显示主题、学习模式、字号、阅读重点与个人笔记属于界面设计，未在 SRS 核心 UC 中承诺独立服务端 CRUD。首版显示/模式偏好与阅读位置使用按账号隔离的浏览器本地存储，退出清理敏感缓存；原文阅读使用 `/materials/{id}/content` 和 `/pages`。如实现持久笔记及个性化同步，使用以下约定（扩展，不阻塞 P0）；自动知识关系图、阅读总结、第三方日历、OCR 不在本次接口范围内，不得以 Mock 冒充真实功能。

### API-59 `GET /preferences`

**需求：** Design §7.4 · 扩展。读取服务端偏好；未配置返回如下默认值 revision=0。

**请求**

无请求体。

**响应 `200`**

```json
{
  "revision": 0,
  "learningMode": "focus",
  "autoSprintDays": 3,
  "preferredTaskMinutes": 45,
  "theme": "light",
  "fontSize": 16
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-60 `PUT /preferences`

**需求：** Design §7.4 · 扩展。整量保存；learningMode focus/fragment/sprint；autoSprintDays 0–30（0=关闭自动切换），preferredTaskMinutes 15–120，theme light/dark/system，fontSize 12–24（px）。学习模式切换不覆盖主题；不直接影响当前计划。

**请求**

```json
{
  "revision": 0,
  "learningMode": "fragment",
  "autoSprintDays": 3,
  "preferredTaskMinutes": 30,
  "theme": "dark",
  "fontSize": 16
}
```

**响应 `200`**

```json
{
  "revision": 1,
  "learningMode": "fragment",
  "autoSprintDays": 3,
  "preferredTaskMinutes": 30,
  "theme": "dark",
  "fontSize": 16
}
```

**特有失败：** VERSION_CONFLICT。

### API-61 `GET /materials/{id}/notes`

**需求：** Design §7.3.5 · 扩展。本人笔记列表，资料删除时不再访问。

**请求**

查询参数：page 可选≥1；limit、offset。

无请求体。

**响应 `200`**

```json
{
  "items": [
    {
      "id": "note_01",
      "materialId": "mat_01",
      "page": 12,
      "quote": "时间片",
      "text": "复习重点",
      "revision": 1,
      "createdAt": "2026-12-05T12:00:00+08:00"
    }
  ],
  "total": 1
}
```

**特有失败：** 无额外业务错误；适用第 2 节通用错误。

### API-62 `POST /materials/{id}/notes`

**需求：** Design §7.3.5 · 扩展。page 必须是可读真实页，quote 1–500 字符且在页文本中存在，text 1–2000。

**请求**

```json
{
  "page": 12,
  "quote": "时间片",
  "text": "复习重点",
  "idempotencyKey": "note_create_01"
}
```

**响应 `201`**

```json
{
  "id": "note_01",
  "materialId": "mat_01",
  "page": 12,
  "quote": "时间片",
  "text": "复习重点",
  "revision": 1,
  "createdAt": "2026-12-05T12:00:00+08:00"
}
```

**特有失败：** INVALID_SOURCE。

### API-63 `PATCH /notes/{id}`

**需求：** Design §7.3.5 · 扩展。仅可修改 text。

**请求**

```json
{
  "revision": 1,
  "text": "易错点"
}
```

**响应 `200`**

```json
{
  "id": "note_01",
  "materialId": "mat_01",
  "page": 12,
  "quote": "时间片",
  "text": "易错点",
  "revision": 2,
  "createdAt": "2026-12-05T12:00:00+08:00"
}
```

**特有失败：** VERSION_CONFLICT。

### API-64 `DELETE /notes/{id}`

**需求：** Design §7.3.5 · 扩展。删除单条笔记，不涉及计划；前端确认后传修订号。

**请求**

请求头：If-Match: "1"

无请求体。

**响应 `204`**

无响应体。

**特有失败：** VERSION_CONFLICT。

## 4. Job 协议、状态转换及恢复

### 4.1 Job 结果与错误的完整类型

所有单任务受理统一 `JobReceipt={jobId,status:"pending",resourceId:null|string}`，上传使用 `{jobs: JobReceipt[]}`。`GET /jobs/{jobId}` 固定第 3 节 Job 字段，成功 result 为下列判别联合之一：

**material_processing**
```json
{
  "type": "material",
  "materialId": "mat_01",
  "unparsedPages": [
    3
  ]
}
```

**assessment_generation**
```json
{
  "type": "assessment",
  "assessmentId": "as_01"
}
```

**plan_generation**
```json
{
  "type": "plan_draft",
  "draftId": "draft_01",
  "revision": 1
}
```

**replan**
```json
{
  "type": "plan_draft",
  "draftId": "draft_03",
  "revision": 1
}
```

**course_question**
```json
{
  "type": "course_question",
  "questionId": "qa_01"
}
```

**成功 Job（完整对象）**
```json
{
  "jobId": "job_01",
  "kind": "material_processing",
  "status": "succeeded",
  "stage": "publish",
  "attempt": 1,
  "resourceId": "mat_01",
  "courseIds": [
    "course_01"
  ],
  "result": {
    "type": "material",
    "materialId": "mat_01",
    "unparsedPages": [
      3
    ]
  },
  "error": null,
  "createdAt": "2026-12-05T12:00:00+08:00",
  "updatedAt": "2026-12-05T12:01:00+08:00",
  "cancelRequested": false,
  "canRetry": false
}
```

**失败 Job（完整对象）**
```json
{
  "jobId": "job_01",
  "kind": "material_processing",
  "status": "failed",
  "stage": "extract_knowledge",
  "attempt": 1,
  "resourceId": "mat_01",
  "courseIds": [
    "course_01"
  ],
  "result": null,
  "error": {
    "code": "MODEL_TIMEOUT",
    "message": "模型请求超时。",
    "details": {
      "stage": "extract_knowledge"
    },
    "retryable": true,
    "requestId": "req_job_01"
  },
  "createdAt": "2026-12-05T12:00:00+08:00",
  "updatedAt": "2026-12-05T12:00:12+08:00",
  "cancelRequested": false,
  "canRetry": true
}
```

**取消 Job（完整对象）**
```json
{
  "jobId": "job_01",
  "kind": "material_processing",
  "status": "cancelled",
  "stage": "extract_knowledge",
  "attempt": 1,
  "resourceId": "mat_01",
  "courseIds": [
    "course_01"
  ],
  "result": null,
  "error": {
    "code": "JOB_CANCELLED",
    "message": "任务已取消。",
    "details": {},
    "retryable": false,
    "requestId": "req_job_01"
  },
  "createdAt": "2026-12-05T12:00:00+08:00",
  "updatedAt": "2026-12-05T12:00:12+08:00",
  "cancelRequested": true,
  "canRetry": false
}
```

### 4.2 阶段、事务与状态

| kind | LangGraph 节点顺序（持久化 stage 编码） | 完成业务结果 |
|---|---|---|
| material_processing | validate → parse_pages → chunk_embed → extract_knowledge → validate_sources → publish | ready 资料、发布片段与知识点 |
| assessment_generation | load_scope → retrieve → generate_questions → validate_questions → publish | ready 测验（答案仅服务端保存） |
| plan_generation / replan | load_snapshot → generate_tasks → validate_tasks → schedule → save_draft | draft，不等待用户确认 |
| course_question | load_scope → retrieve → generate_answer → validate_sources → publish | P1 问答记录 |

- Job 登记与业务对象登记同事务；pending 按 `created_at,id` 领取。Worker 用事务 `FOR UPDATE SKIP LOCKED` 竞争领取，另外用固定3行 `ai_slots` 作为全局并行上限，槽位与 Job 租约同事务领取/释放。单 Worker 并发最多3个任务，多 Worker 仍全局3个。轮询队列每1秒；租约60秒、每15秒心跳，心跳/检查点/发布须核对 job_id、generation、lease_owner 和未过期租约。过期接管在事务中递增 generation 并获取新租约；旧执行者不允许写入。不能保证外部调用恰好一次（进程崩溃时请求可能已发出），必须保证业务发布恰好一次并保守记账。运行超时不释放仍在使用的本地并发槽，先取消协程/结束外部请求；失去租约则停止工作，外部残留请求计入成本。
- attempt 首次实际执行=1；普通可恢复错误（网络超时/429/503、可修复无效模型 JSON）允许额外最多2次执行，自动退避 2s、5s（有 Retry-After 则至少该值，最多30s）；若错误可恢复但暂停自动执行，可置 failed+canRetry=true，用户 retry 仍使用剩余次数。Worker 重启接管也计一次执行尝试，最多3次。单次执行中的分批正常模型请求不算重试，但无效输出的修复归同一全局重试额度；禁止 SDK 隐式重试叠加。达到次数、预算、不可恢复失败即终态。显式重新生成是新任务、需新授权检查和新预算，不绕过账号限流。
- `checkpoint` 保存完成节点、输入快照 hash、结构化输出引用及代次；使用数据库唯一 `(job_id,stage,input_hash)`，恢复前校验对象版本和授权。PDF 的页文本/embedding 暂存按 material revision/job 隔离，不进入正式检索；模型失败后可复用已成功解析及嵌入。业务结果发布与 Job succeeded、槽释放同库事务（通过发布端口）；Job 失败/取消不删除已存在的有效数据。资料未发布且任务失败/取消时 Material.status=failed，保留原 PDF 和错误来源；重试时恢复 processing。取消先锁 Job；若发布已提交则返回 JOB_ALREADY_FINISHED，否则标取消并阻止任何发布。pending 直接 cancelled。
- 前端受理后保存 jobId 到对应业务状态；GET 每2秒轮询，只在 pending/running 时执行；网络错误退避至4/8/16秒，上限16秒，遵从 Retry-After。终态查询对应资源，关闭页面仅停止轮询。用户拒绝草案是业务操作，不是取消 Job。首次生成前后均允许阅读、诊断暂缓或跳过。Overview/jobs 与资源详情可恢复作业状态。

## 5. 核心业务确定性规则

### 5.1 PDF、来源、评分

- 解析以 PyMuPDF 逐页提取文本，按原 PDF 物理页号1起；空白或不可提取页记录 unparsedPages；至少一页有效文本才允许继续。不把扫描页 OCR 作为 P0。资料批量上传每份单独 Job；总容量在登记事务加锁验证。重复同一上传幂等键不重复写入；相同 SHA-256 的不同用户文件必须隔离，首版同一课程未删除的相同文件返回 409 INVALID_STATE（已有文件可查询）。
- E5 检索使用 `intfloat/multilingual-e5-small` 的 384 维归一化向量。文本空白规范化后，本地 tokenizer 在单个 PDF 页内切出最多 384 tokens 的片段，重叠 64 tokens，保留 PDF 物理页号和片段序号。查询使用 `query: ` 前缀，文档使用 `passage: ` 前缀，模型输入最多 512 tokens。服务端按用户、课程、资料 ready 和片段已发布且有效过滤，通过 `1 - cosine_distance` 计算相似度，按相似度降序、片段 ID 升序排序，初始相似度门槛为 0.65。用户资料页按 API-24 融合排序和分页，模型取证条数见 §7.2。知识点引用必须来自本次合法输入或工具返回的片段 ID，服务端据此回填真实文件名和页码。QA 以本节作为解析和向量检索的对照配置。
- 知识点生成按单资料归并，规范化标题+章节去重；同课程同规范化标题/章节自动合并来源，已人工修正的标题/范围不被后台覆盖（保留独立稳定 ID，归并仅追加有效来源）；结构及来源检查通过才发布。来源失效保留历史记录，仅有效来源可供新出题；已提交测验历史保留。未交卷试卷若引用资料已失效，交卷前复核题目，受影响题标 invalid，仍可提交所有答案、仅有效题计分，若无有效题返回无有效评分。原题快照保留，前端不得显示已删除资料正文。
- 所有测验为4选1，选项 A/B/C/D，恰好一个参考答案；每题一个主要知识点，题干去重（规范化 trim+空白折叠+casefold）。所有有效题等权，得分 = round(100×正确数/有效数,2)，十进制 HALF_UP；有效题数0时 score=null、correctCount=0。每知识点按该次有效题统计；最近有效测验按 submittedAt DESC,submissionId ASC 取第一条。反馈使题 pending_review 并重算所属测验；删除答卷时回退更早有效指标；原始答题事实不被改写，除用户明确删除。自评独立存储，清除自评自动回退 measurement 或 unknown；规划依据自评优先。任务完成不修改 mastery。重复交卷同键回放原成功，GET results 及不同键同答卷返回当前重算结果。
- 课程/范围/时间/测验变化仅提示影响；旧计划有效状态计算：已完成记录保留，不再参与新排程；课程被删或必要资料全部失效 → unavailable；未完成任务越界、冲突、依赖变化、时间过去且未完成 → needs_adjustment（overdue 独立），其余 valid；重规划由用户发起。手动无来源知识点的任务允许 sourceRefs=[]，不会仅因无引用被标 unavailable；自动任务依赖来源全部失效则必须提示补充或用户明确移除。

## 6. Agent DTO 与数据交接（内部 JSON snake_case）

### 6.1 类型与责任

DTO 放在 `backend/app/application/schemas/agent/`；Agent 主责佘沐繁，后端主责实现 port 和校验。Pydantic v2 `extra="forbid"`、严格类型，序列化 `mode="json"`。每种根 Agent 输入/输出带 `schema_version: Literal["1.0"]`；子 DTO 不重复版本。除明确 null/默认值之外全部必填。模型只能填写下述输出结构，不得填写状态、数据库主键、用户 ID、授权 ID、外部工具路径、日历起止或正式保存指令。输入是可信服务生成的限定快照，模型输出是不可信候选，服务端再次校验。ID 与 HTTP 规则相同，字符串长度遵循第2节。为降低上下文，模型实际只接收本批必要字段/片段，不发送内部 JobContext、账号标识、完整日历隐私或无关原文。

共享子类型（表内 `[]` 表示数组、`?` 表示可空但字段存在）：

| DTO | 字段及类型 | 约束 |
|---|---|---|
| EvidenceChunk | chunk_id:str, material_id:str, page:int, text:str | page≥1，text 非空，每段≤384 tokens；暂存片段仅本 Job 可见 |
| SourceRef | chunk_id:str, material_id:str, file_name:str, page:int, valid:bool | 由服务回填，不由模型生成 |
| KnowledgeRef | knowledge_point_id:str, course_id:str, title:str, chapter:str, description:str, source_chunk_ids:str[], origin:generated/manual, included:bool | 有效 source_chunk_ids，自动出题必须非空 |
| MasterySnapshot | knowledge_point_id:str, basis:self_assessment/measurement/unknown, score:float?, sample_count:int | score 范围0–100，unknown 时 null；sample_count≥0（最近有效测验题数，未测评0） |
| CourseSnapshot | course_id:str, exam_at:datetime, priority:int, knowledge_points:KnowledgeRef[] | exam_at 未来整分钟；1–5；只含本次选定范围 |
| TimeWindow | start_at:datetime, end_at:datetime | aware，整分钟，start<end |
| DayLimit | date:date, max_minutes:int | 本地自然日，0–1440 |
| Dependency | predecessor_key:str, successor_key:str | 不允许自身依赖；引用任务键，唯一边 |
| RemainingTask | task_key:str, course_id:str, knowledge_point_ids:str[], title:str, kind:review/practice/optional_diagnostic, required:bool, remaining_minutes:int, priority:int, reason:str, dependency_task_keys:str[], status:not_started/in_progress | 已完成另传；remaining_minutes>0；用户确认的 required/依赖不得由模型改写 |
| CompletedTask | task_key:str, completed_at:datetime | 已完成实际记录，不重排；完成时间用服务器记录，不用模型估计 |

### 6.2 Knowledge Agent

函数 `async generate_knowledge(input: KnowledgeInput, tools: ReadTools, model: ModelPort) -> KnowledgeOutput`。

- `KnowledgeInput`: schema_version, course_id, material_id, material_revision:int, batch_index:int（0起）, batch_count:int（≥1）, page_chunks:EvidenceChunk[]（1–8）；每批按 page/chunk 顺序，最多8段、总文本不超过3072 tokenizer tokens。PDF 全文可能分多批处理，批结果只暂存；所有批成功且来源校验后统一发布。
- `KnowledgeOutput`: schema_version, knowledge_points:KnowledgeCandidate[]（0–60/批）；每个候选 `local_key:str`（批内唯一）、`title:str`、`chapter:str`、`description:str`、`source_chunk_ids:str[]`（1–8 且无重复）。模型只输出与输入/工具证据直接关联的内容。无知识内容的合法批允许 []；整份资料无有效知识点则 Job failed `INSUFFICIENT_EVIDENCE`，不发布不完整结果。归并后保持来源并去重，不跨课程合并。

**KnowledgeInput**

```json
{
  "schema_version": "1.0",
  "course_id": "course_01",
  "material_id": "mat_01",
  "material_revision": 1,
  "batch_index": 0,
  "batch_count": 1,
  "page_chunks": [
    {
      "chunk_id": "chunk_01",
      "material_id": "mat_01",
      "page": 12,
      "text": "轮转调度使用时间片。"
    }
  ]
}
```

**KnowledgeOutput**
```json
{
  "schema_version": "1.0",
  "knowledge_points": [
    {
      "local_key": "k1",
      "title": "进程调度",
      "chapter": "第三章",
      "description": "时间片轮转调度",
      "source_chunk_ids": [
        "chunk_01"
      ]
    }
  ]
}
```

### 6.3 Assessment Agent

函数 `async generate_assessment(input: AssessmentInput, tools: ReadTools, model: ModelPort) -> AssessmentOutput`。

- `AssessmentInput`: schema_version, course_id, kind:diagnostic/retest, question_count:int（1–10，本批生成数量；HTTP 请求总量1–20）, knowledge_points:KnowledgeRef[]（1–20，仅本次实际分配题量的有效知识点）, evidence_chunks:EvidenceChunk[]（1–40）；`question_allocations` 每项 knowledge_point_id/ count:int（≥1），sum=count=question_count。业务服务/工作流按下述稳定顺序 round-robin 分配题量：每知识点一题，剩余再循环；知识点数多于题量时选前 question_count 个，并在生成前返回实际覆盖点（由生成出的题 DTO 得知，不能声称全覆盖）；按用户选定顺序优先，默认范围按章节/title/id 排序。每个分配点至少1个真实来源，使用来源片段与 top_k 检索；每点最多5个片段，总量超过40按分配分批（每次最多10题/40片段/总文本≤12k tokenizer tokens），`question_count` 为该批量时 allocations 与之对应，合并后必须达到原请求总量。输入只含实际分配的知识点。题量不足 Job failed，不用无依据题填数。
- `AssessmentOutput`: schema_version, questions:QuestionCandidate[]，恰好该批 question_count；每题 local_key（批内唯一）, knowledge_point_id, stem, options:[{option_id:A/B/C/D,text:str}]（恰好4，非重复文本）, correct_option_id:A/B/C/D, explanation, source_chunk_ids（1–5，无重复）。每题所属点必须按 allocations 计数；引用必须属于本次该课程合法片段，且至少一个来源与该点直接相关（服务端至少核对有交集或本次该点检索结果）；语义准确性由 QA 复核，不宣称结构校验可证明答案正确。Agent 不生成分数、不更新 mastery、不返回正式 assessment ID。

**AssessmentInput（1题可运行样例）**

```json
{
  "schema_version": "1.0",
  "course_id": "course_01",
  "kind": "diagnostic",
  "question_count": 1,
  "knowledge_points": [
    {
      "knowledge_point_id": "kp_01",
      "course_id": "course_01",
      "title": "进程调度",
      "chapter": "第三章",
      "description": "CPU 调度基础",
      "source_chunk_ids": [
        "chunk_01"
      ],
      "origin": "generated",
      "included": true
    }
  ],
  "evidence_chunks": [
    {
      "chunk_id": "chunk_01",
      "material_id": "mat_01",
      "page": 12,
      "text": "轮转调度使用时间片。"
    }
  ],
  "question_allocations": [
    {
      "knowledge_point_id": "kp_01",
      "count": 1
    }
  ]
}
```

**AssessmentOutput**
```json
{
  "schema_version": "1.0",
  "questions": [
    {
      "local_key": "q1",
      "knowledge_point_id": "kp_01",
      "stem": "轮转调度的基本时间单位是什么？",
      "options": [
        {
          "option_id": "A",
          "text": "时间片"
        },
        {
          "option_id": "B",
          "text": "页框"
        },
        {
          "option_id": "C",
          "text": "磁盘块"
        },
        {
          "option_id": "D",
          "text": "文件描述符"
        }
      ],
      "correct_option_id": "A",
      "explanation": "轮转调度使用时间片。",
      "source_chunk_ids": [
        "chunk_01"
      ]
    }
  ]
}
```

### 6.4 Planning Agent

函数 `async generate_plan(input: PlanningInput, tools: ReadTools, model: ModelPort) -> PlanningOutput`。

- `PlanningInput`: schema_version, mode:initial/replan, input_revision:int, base_plan_version_id:str?, now_at:datetime, planning_start_at:datetime, timezone:str, courses:CourseSnapshot[]（1–10）, mastery:MasterySnapshot[]（每范围点一条，缺失为 unknown/null）, availability:TimeWindow[]（服务端已展开成绝对区间）, daily_limits:DayLimit[], remaining_tasks:RemainingTask[], completed_tasks:CompletedTask[], confirmed_dependencies:Dependency[], required_knowledge_point_ids:str[], excluded_task_keys:str[]（用户已经明确取消或因已删除课程/来源全部失效而不可执行、并由用户确认移除的任务；来源全部失效但尚未明确处理的任务保留在 remaining_tasks 并阻止可确认）。初次 base_plan_version_id=null、remaining/completed/dependencies=[]。重规划从最新数据库快照取得稳定键和剩余工作量，而非旧计划全文。
- `PlanningOutput`: schema_version, tasks:TaskCandidate[]（1–200，只有全部范围工作确已完成时允许 []）, adjustment_reason:str?（initial null、replan 非空）。候选字段 local_key（批内唯一）、existing_task_key:str?、course_id、knowledge_point_ids（1–20）、title、kind（review/practice/optional_diagnostic）、estimated_minutes:int（1–1440）、priority:int（1–5）、reason、dependency_keys:str[]（仅本输出 local_key 或已完成稳定 task_key，禁止自环）、required:bool。新增任务不传稳定 key，已有任务只引用本次 remaining_tasks 的合法稳定键；同一 existing_task_key 最多一次。Agent 不输出 start_at/end_at。已有任务优先级可建议调整，但估计剩余分钟必须保留服务端已确认值，除非用户在草案编辑中明确修改。已确认任务的 course、知识点、required、kind 与依赖关系不能改；追加依赖须无环且仅作为候选建议，确认后才成为正式依赖。
- 服务端生成必需覆盖清单：initial 为当前所选范围内的有效来源知识点；人工新增无来源知识点如需自动规划必须由用户明确选择纳入手动复习（`included=true` 且 origin=manual 的用户新增/确认设置视为该选择），其复习任务不得请求不存在的来源。replan 包含未完成的原必需任务及新纳入且未被完成记录覆盖的点。每个必需点至少由一个 required review/practice 任务或已完成记录覆盖；每个未完成必需稳定任务键恰好一次，除用户显式移除者外，不能用新键替换或将 required 改 false。旧任务所关联范围被用户明确缩小后可标记 excluded，但保留历史和差异；不允许模型自主排除。若无来源且未获明确手动选择/原任务来源已全部失效，草案必须列出不可执行项，不得生成虚假来源。计划候选必须使用范围内点；optional_diagnostic 为非必做且仅有有效资料依据时可选，不能成为必做任务的未完成前置依赖。跨课程任务拆为单课程；任务来源由服务端从知识点回填。候选遗漏、重复、篡改依赖均拒绝进入排程，必要时按统一重试额度修复。规划时不得把 unknown 当低分；优先级理由须反映真实输入。

**PlanningInput**（独立双课程初次规划；示例只展开可用的一个日期，实际按期限展开整个范围）

```json
{
  "schema_version": "1.0",
  "mode": "initial",
  "input_revision": 8,
  "base_plan_version_id": null,
  "now_at": "2026-12-05T12:12:00+08:00",
  "planning_start_at": "2026-12-06T19:00:00+08:00",
  "timezone": "Asia/Shanghai",
  "courses": [
    {
      "course_id": "course_01",
      "exam_at": "2026-12-19T09:00:00+08:00",
      "priority": 5,
      "knowledge_points": [
        {
          "knowledge_point_id": "kp_01",
          "course_id": "course_01",
          "title": "进程调度",
          "chapter": "第三章",
          "description": "CPU 调度基础",
          "source_chunk_ids": [
            "chunk_01"
          ],
          "origin": "generated",
          "included": true
        }
      ]
    },
    {
      "course_id": "course_02",
      "exam_at": "2026-12-20T09:00:00+08:00",
      "priority": 4,
      "knowledge_points": [
        {
          "knowledge_point_id": "kp_02",
          "course_id": "course_02",
          "title": "TCP",
          "chapter": "传输层",
          "description": "可靠传输",
          "source_chunk_ids": [
            "chunk_02"
          ],
          "origin": "generated",
          "included": true
        }
      ]
    }
  ],
  "mastery": [
    {
      "knowledge_point_id": "kp_01",
      "basis": "measurement",
      "score": 100,
      "sample_count": 1
    },
    {
      "knowledge_point_id": "kp_02",
      "basis": "unknown",
      "score": null,
      "sample_count": 0
    }
  ],
  "availability": [
    {
      "start_at": "2026-12-06T19:00:00+08:00",
      "end_at": "2026-12-06T22:00:00+08:00"
    }
  ],
  "daily_limits": [
    {
      "date": "2026-12-06",
      "max_minutes": 180
    }
  ],
  "remaining_tasks": [],
  "completed_tasks": [],
  "confirmed_dependencies": [],
  "required_knowledge_point_ids": [
    "kp_01",
    "kp_02"
  ],
  "excluded_task_keys": []
}
```

**PlanningOutput**
```json
{
  "schema_version": "1.0",
  "tasks": [
    {
      "local_key": "c1",
      "existing_task_key": null,
      "course_id": "course_01",
      "knowledge_point_ids": [
        "kp_01"
      ],
      "title": "复习进程调度",
      "kind": "review",
      "required": true,
      "estimated_minutes": 45,
      "priority": 4,
      "reason": "巩固进程调度概念",
      "dependency_keys": []
    },
    {
      "local_key": "c2",
      "existing_task_key": null,
      "course_id": "course_02",
      "knowledge_point_ids": [
        "kp_02"
      ],
      "title": "复习 TCP",
      "kind": "review",
      "required": true,
      "estimated_minutes": 30,
      "priority": 3,
      "reason": "缺少评估依据，安排基础复习",
      "dependency_keys": []
    }
  ],
  "adjustment_reason": null
}
```

**重规划输入**（稳定键、剩余时间及完成记录）
```json
{
  "schema_version": "1.0",
  "mode": "replan",
  "input_revision": 10,
  "base_plan_version_id": "version_01",
  "now_at": "2026-12-07T12:00:00+08:00",
  "planning_start_at": "2026-12-07T19:00:00+08:00",
  "timezone": "Asia/Shanghai",
  "courses": [
    {
      "course_id": "course_01",
      "exam_at": "2026-12-19T09:00:00+08:00",
      "priority": 5,
      "knowledge_points": [
        {
          "knowledge_point_id": "kp_01",
          "course_id": "course_01",
          "title": "进程调度",
          "chapter": "第三章",
          "description": "CPU 调度基础",
          "source_chunk_ids": [
            "chunk_01"
          ],
          "origin": "generated",
          "included": true
        }
      ]
    },
    {
      "course_id": "course_02",
      "exam_at": "2026-12-20T09:00:00+08:00",
      "priority": 4,
      "knowledge_points": [
        {
          "knowledge_point_id": "kp_02",
          "course_id": "course_02",
          "title": "TCP",
          "chapter": "传输层",
          "description": "可靠传输",
          "source_chunk_ids": [
            "chunk_02"
          ],
          "origin": "generated",
          "included": true
        }
      ]
    }
  ],
  "mastery": [
    {
      "knowledge_point_id": "kp_01",
      "basis": "measurement",
      "score": 100,
      "sample_count": 1
    },
    {
      "knowledge_point_id": "kp_02",
      "basis": "unknown",
      "score": null,
      "sample_count": 0
    }
  ],
  "availability": [
    {
      "start_at": "2026-12-07T19:00:00+08:00",
      "end_at": "2026-12-07T22:00:00+08:00"
    }
  ],
  "daily_limits": [
    {
      "date": "2026-12-07",
      "max_minutes": 180
    }
  ],
  "remaining_tasks": [
    {
      "task_key": "task_01",
      "course_id": "course_01",
      "knowledge_point_ids": [
        "kp_01"
      ],
      "title": "复习进程调度",
      "kind": "review",
      "required": true,
      "remaining_minutes": 20,
      "priority": 4,
      "reason": "巩固进程调度概念",
      "dependency_task_keys": [],
      "status": "in_progress"
    }
  ],
  "completed_tasks": [
    {
      "task_key": "task_02",
      "completed_at": "2026-12-06T20:15:00+08:00"
    }
  ],
  "confirmed_dependencies": [],
  "required_knowledge_point_ids": [
    "kp_01"
  ],
  "excluded_task_keys": []
}
```

**重规划输出**
```json
{
  "schema_version": "1.0",
  "tasks": [
    {
      "local_key": "c1",
      "existing_task_key": "task_01",
      "course_id": "course_01",
      "knowledge_point_ids": [
        "kp_01"
      ],
      "title": "复习进程调度",
      "kind": "review",
      "required": true,
      "estimated_minutes": 20,
      "priority": 4,
      "reason": "保留原任务的剩余20分钟",
      "dependency_keys": []
    }
  ],
  "adjustment_reason": "任务尚未完成，保留剩余工作；已完成 TCP 不重新安排。"
}
```

### 6.5 Knowledge Q&A（P1）

函数 `async answer_question(input: QuestionInput, tools: ReadTools, model: ModelPort) -> QuestionOutput`。

`QuestionInput`: schema_version, course_id, question:str, evidence_chunks:EvidenceChunk[]（0–10）, material_available:bool。`QuestionOutput`: schema_version, answer_parts:[{type:course_evidence/general_explanation,text:str,source_chunk_ids:str[]}], limitations:str[]。course_evidence 来源1–5，general_explanation 来源必须[]。证据不足可 answer_parts=[]、limitations 非空；任何课程特定事实（教师、考试范围、评分标准）无资料支持不能作为 general_explanation 猜测。

```json
{
  "schema_version": "1.0",
  "course_id": "course_01",
  "question": "时间片轮转是什么？",
  "evidence_chunks": [
    {
      "chunk_id": "chunk_01",
      "material_id": "mat_01",
      "page": 12,
      "text": "轮转调度使用时间片。"
    }
  ],
  "material_available": true
}
```

```json
{
  "schema_version": "1.0",
  "answer_parts": [
    {
      "type": "course_evidence",
      "text": "轮转调度使用时间片。",
      "source_chunk_ids": [
        "chunk_01"
      ]
    },
    {
      "type": "general_explanation",
      "text": "通常通过周期性切换改善响应性。",
      "source_chunk_ids": []
    }
  ],
  "limitations": []
}
```

## 7. 工具、模型适配器及 Worker 交接

### 7.1 可信 JobContext 与权限

内部上下文由 Worker 领取后构建，绝不作为模型可填写参数。`allowed_course_ids` 来自已鉴权任务；`allowed_material_id` 仅资料处理可为具体 ID，其余 null；`input_revision` 对应规划或相关业务快照；`budget_micros` 使用人民币微元（1 元=1,000,000）；`spent_micros` 含已完成及无法确认的调用保守预留；lease_owner、generation 仅内部使用。

```json
{
  "job_id": "job_01",
  "user_id": "user_01",
  "kind": "material_processing",
  "allowed_course_ids": [
    "course_01"
  ],
  "allowed_material_id": "mat_01",
  "consent_id": "consent_01",
  "input_revision": 1,
  "generation": 1,
  "attempt": 1,
  "lease_owner": "worker_01",
  "schema_version": "1.0",
  "budget_micros": 1000000,
  "spent_micros": 0,
  "cancel_requested": false
}
```

### 7.2 LLM 可调用只读工具（唯一白名单）

工具由黄茂军实现，在工作流中注入绑定 ctx 的 gateway，模型参数不得出现 ctx/user_id/consent_id。Knowledge 与 Assessment、P1 Q&A 可使用 `searchCourseChunks`、`resolveSource`；Planning 使用已载入的权威摘要，默认无检索工具（仅结构化生成），避免访问无关资料。每个工具调用前验权限、Job 代次、取消及授权；只读且不允许任意 SQL/路径/URL。工具总调用每 Job 最多 30 次；超出返回 `LIMIT_EXCEEDED`，禁止无限循环。工具错误采用 `ToolError(code,message,retryable)` 抛出，工作流处理，禁止伪造成功。

**Tool 1: searchCourseChunks**

Python：`async search_course_chunks(ctx: JobContext, course_id: str, query: str, top_k: int = 5) -> SearchResult`。LLM tool name `searchCourseChunks`；参数严格 schema：course_id 合法 ID 且在 ctx 允许集合中，query 1–1000 字符，top_k 1–10 默认5。仅正式发布、有效、本人课程；资料处理新上传的未发布片段通过内部暂存读取，不通过此工具。检索不足返回 items=[]，不以错误替代；错误 `FORBIDDEN`/`INVALID_INPUT`/`MODEL_CONSENT_REVOKED` 等。

参数与返回（score=cosine similarity，范围[-1,1]；text 与实际 chunk 一致）：

```json
{
  "course_id": "course_01",
  "query": "时间片轮转",
  "top_k": 5
}
```

```json
{
  "items": [
    {
      "chunk_id": "chunk_01",
      "material_id": "mat_01",
      "page": 12,
      "text": "轮转调度使用时间片。",
      "score": 0.83
    }
  ],
  "total": 1
}
```

**Tool 2: resolveSource**

Python：`async resolve_source(ctx: JobContext, chunk_id: str) -> SourceRef`。LLM tool name `resolveSource`；仅本 Job 输入/已返回证据 ID、所属本人课程且有效；不存在/不授权返回 NOT_FOUND，已失效 INVALID_SOURCE；暂存来源由内部 port 校验，不暴露任意待发布片段。返回真实元数据，模型不可改写。

资料 Worker 提供绑定当前 Job 的只读端口。调用次数按 Job 持久化，返回的证据按执行代次登记。当前资料生成流程将本资料暂存片段作为结构化输入，模型主动调用工具由后续模型适配接入。

```json
{
  "chunk_id": "chunk_01"
}
```

```json
{
  "chunk_id": "chunk_01",
  "material_id": "mat_01",
  "file_name": "os.pdf",
  "page": 12,
  "valid": true
}
```

### 7.3 内部业务端口（不暴露给模型）

下列 Python 接口为明确交接签名。`ctx` 对每个 I/O 端口必填，由入口注入；领域纯函数无 ctx。DTO 类型按本文定义。除明确同步的纯函数外，所有 I/O 为 async。适配器不得返回 ORM 实例。错误抛出 `ContractError(code:str, message:str, retryable:bool, details:dict)`；工作流捕获并转换失败结果；不得返回随意格式 dict。接口提供者：黄茂军；工作流及三个 Agent 消费者：佘沐繁；测试：张贯一。

| 方法签名 | 返回及语义 |
|---|---|
| `parse_material(ctx, material_id: str, material_revision: int) -> ParsedMaterial` | 解析当前私有文件，页文本、失败页；写暂存检查点，不发布 |
| `embed_pages(ctx, parsed: ParsedMaterial) -> EmbeddedMaterial` | 切片及本地向量保存至暂存区，返回片段 DTO；向量不进入模型 |
| `load_material_pages(ctx, material_id: str) -> ParsedMaterial` | 加载与本 Job/修订匹配的暂存解析结果，找不到返回 INPUT_CHANGED 或未完成状态 |
| `load_assessment_input(ctx, course_id: str, knowledge_point_ids: list[str], question_count: int, kind: str) -> AssessmentInput` | 应用服务读取权威范围，按§6.3分配，批次由工作流切分；不含历史答案 |
| `load_planning_input(ctx, course_ids: list[str], base_plan_version_id: str | None, mode: str) -> PlanningInput` | 建立最新输入快照，生成 coverage 与用户已排除项，修订号必须与 Job 捕获一致 |
| `load_question_input(ctx, course_id: str, question: str) -> QuestionInput` | P1，获取合法证据或明确空证据 |
| `normalize_knowledge(ctx, inputs: list[KnowledgeInput], outputs: list[KnowledgeOutput]) -> NormalizedKnowledge` | 校验来源、去重归并，给服务端生成 ID，不直接发布 |
| `validate_assessment(ctx, inputs: list[AssessmentInput], outputs: list[AssessmentOutput]) -> ValidatedAssessment` | 对每批数量、题字段、来源、覆盖校验，合并整卷 |
| `normalize_plan(ctx, input: PlanningInput, output: PlanningOutput) -> ScheduleInput` | 分配新 taskKey/映射依赖、补齐来源、约束与已完成记录；覆盖检查；既有稳定键保持不变 |
| `schedule_tasks(input: ScheduleInput) -> ScheduleResult` | 纯函数；详见§8 |
| `validate_schedule(input: ScheduleInput, placements: list[Placement]) -> ValidationResult` | 纯函数；独立校验器，不能只信 schedule 返回值 |
| `publish_material_result(ctx, normalized: NormalizedKnowledge) -> MaterialResult` | 事务发布资料/片段/知识点，Job 成功；原子性及代次校验 |
| `publish_assessment(ctx, validated: ValidatedAssessment) -> AssessmentResult` | 事务保存题目及正确答案，返回 ID；不更新掌握 |
| `save_plan_draft(ctx, input: ScheduleInput, result: ScheduleResult, adjustment_reason: str | None) -> PlanDraftResult` | 事务保存候选、diff、修订号；不改变当前计划 |
| `publish_question_result(ctx, input: QuestionInput, output: QuestionOutput) -> CourseQuestionResult` | P1 来源校验、保存问答，返回引用 |
| `load_checkpoint(ctx, stage: str, input_hash: str) -> Checkpoint | None` | 安全恢复已完成节点 |
| `save_checkpoint(ctx, checkpoint: Checkpoint) -> None` | 核对租约/代次，写安全检查点 |
| `check_job(ctx) -> None` | 重新核对取消、授权、代次和相关业务修订；失败抛出错误 |

**内部中间 DTO 精确定义**（共享子类型见§6.1；所有字段必填，空集合用 []；正常返回无 error）：

| 类型 | 字段 |
|---|---|
| ParsedMaterial | material_id:str, material_revision:int, page_count:int, pages: list[ParsedPage], unparsed_pages:list[int]；ParsedPage={page:int,text:str}，只含成功页 |
| EmbeddedMaterial | material_id:str, material_revision:int, chunks:list[EvidenceChunk], unparsed_pages:list[int]；向量存于暂存仓储不返回 |
| NormalizedKnowledge | material_id:str, material_revision:int, knowledge_points:list[NormalizedPoint]；NormalizedPoint={knowledge_point_id:str,title:str,chapter:str,description:str,source_chunk_ids:list[str]}，ID 由后端确定或复用 |
| ValidatedAssessment | course_id:str, kind:str, question_count:int, questions:list[ValidatedQuestion]；ValidatedQuestion=QuestionCandidate 去 local_key、增加 question_id:str，其他字段不变 |
| Checkpoint | stage:str, input_hash:str（SHA-256 hex）, payload_ref:str（内部记录引用）, completed_at:datetime, generation:int；不得存明文密钥 |
| MaterialResult | type:"material", material_id:str, unparsed_pages:list[int] |
| AssessmentResult | type:"assessment", assessment_id:str |
| PlanDraftResult | type:"plan_draft", draft_id:str, revision:int |
| CourseQuestionResult | type:"course_question", question_id:str |

示例（中间 DTO 不经过 REST；每个对象独立）：

**ParsedMaterial**
```json
{
  "material_id": "mat_01",
  "material_revision": 1,
  "page_count": 2,
  "pages": [
    {
      "page": 1,
      "text": "进程调度。"
    }
  ],
  "unparsed_pages": [
    2
  ]
}
```

**EmbeddedMaterial**
```json
{
  "material_id": "mat_01",
  "material_revision": 1,
  "chunks": [
    {
      "chunk_id": "chunk_01",
      "material_id": "mat_01",
      "page": 12,
      "text": "轮转调度使用时间片。"
    }
  ],
  "unparsed_pages": [
    3
  ]
}
```

**NormalizedKnowledge**
```json
{
  "material_id": "mat_01",
  "material_revision": 1,
  "knowledge_points": [
    {
      "knowledge_point_id": "kp_01",
      "title": "进程调度",
      "chapter": "第三章",
      "description": "时间片轮转调度",
      "source_chunk_ids": [
        "chunk_01"
      ]
    }
  ]
}
```

**ValidatedAssessment**
```json
{
  "course_id": "course_01",
  "kind": "diagnostic",
  "question_count": 1,
  "questions": [
    {
      "knowledge_point_id": "kp_01",
      "stem": "轮转调度的基本时间单位是什么？",
      "options": [
        {
          "option_id": "A",
          "text": "时间片"
        },
        {
          "option_id": "B",
          "text": "页框"
        },
        {
          "option_id": "C",
          "text": "磁盘块"
        },
        {
          "option_id": "D",
          "text": "文件描述符"
        }
      ],
      "correct_option_id": "A",
      "explanation": "轮转调度使用时间片。",
      "source_chunk_ids": [
        "chunk_01"
      ],
      "question_id": "q_01"
    }
  ]
}
```

**Checkpoint**
```json
{
  "stage": "parse_pages",
  "input_hash": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "payload_ref": "staging_parse_01",
  "completed_at": "2026-12-05T12:00:06+08:00",
  "generation": 1
}
```

**MaterialResult**
```json
{
  "type": "material",
  "material_id": "mat_01",
  "unparsed_pages": [
    3
  ]
}
```

**AssessmentResult**
```json
{
  "type": "assessment",
  "assessment_id": "as_01"
}
```

**PlanDraftResult**
```json
{
  "type": "plan_draft",
  "draft_id": "draft_01",
  "revision": 1
}
```

**CourseQuestionResult**
```json
{
  "type": "course_question",
  "question_id": "qa_01"
}
```

### 7.4 ModelPort（模型适配器）

`async generate_structured(ctx: JobContext, request: ModelRequest) -> ModelResponse`。request 的 output_schema_name 固定 KnowledgeOutput / AssessmentOutput / PlanningOutput / QuestionOutput，由适配器按版本取得 JSON Schema，不让模型自定义 Schema。`messages` 角色只允许 system/user（工具结果由适配器内部受限追加）；system 内容由 Agent 负责人维护；模型工具调用仅使用§7.2白名单。`temperature=0.2`、`max_output_tokens` 默认为 2048（Knowledge/Assessment 可设4096，Planning 最多8192，Q&A 2048），模型请求超时30秒；模型 ID 通过服务端 `LLM_MODEL`、`LLM_BASE_URL`、`LLM_API_KEY` 配置，SDK 自动重试关闭；不把某个供应商写死。结构化输出解析后 Pydantic 严格校验；不允许在解析失败后从任意自然语言截取不安全命令执行。

每次调用记录 `model_id`、usage、latency_ms、估算人民币微元；模型费率由服务端配置每百万 token 输入/输出人民币微元，未配置费率时拒绝真实调用（本地 Fake 除外）。发送前以实际输入 token 上界和 max_output_tokens 预留预算（向上取整），在 Job 账本中原子扣留，收到 usage 后结算；无 usage 或超时保守按预留记账，不能因重试绕过预算。预算：资料每份1元、出题10题0.5元（题数 n 的单次预算为 0.05×n 元、最多1元）、生成/重规划每次0.5元、答疑0.1元；双课程完整验收累计≤5元。预算超限 `BUDGET_EXCEEDED`，保留安全阶段，不发布残缺内容。模型名称和实际单价需要部署配置真实值，本标准不杜撰费率。

**ModelRequest（内部）**

```json
{
  "output_schema_name": "KnowledgeOutput",
  "schema_version": "1.0",
  "messages": [
    {
      "role": "system",
      "content": "仅从给定课程证据提取知识点，返回指定结构。"
    },
    {
      "role": "user",
      "content": "片段 chunk_01：轮转调度使用时间片。"
    }
  ],
  "allowed_tools": [
    "searchCourseChunks",
    "resolveSource"
  ],
  "temperature": 0.2,
  "max_output_tokens": 2048,
  "timeout_seconds": 30
}
```

**ModelResponse（示例 usage/cost 为模拟值，不代表真实费率）**
```json
{
  "model_id": "mock-model",
  "output": {
    "schema_version": "1.0",
    "knowledge_points": [
      {
        "local_key": "k1",
        "title": "进程调度",
        "chapter": "第三章",
        "description": "时间片轮转调度",
        "source_chunk_ids": [
          "chunk_01"
        ]
      }
    ]
  },
  "usage": {
    "input_tokens": 120,
    "output_tokens": 80
  },
  "latency_ms": 150,
  "cost_micros": 1000
}
```

### 7.5 WorkflowRequest / WorkflowResult 与入口

```python
# app/application/workflows/dispatcher.py（佘沐繁维护入口）
async def run_workflow(
    ctx: JobContext,
    request: WorkflowRequest,
    ports: WorkflowPorts,
) -> WorkflowResult:
    ...
```

`WorkflowRequest` 为按 kind 判别的联合，字段固定见下方五个示例。`WorkflowPorts` 由 `bootstrap.py` 装配：`data: DataPort`（§7.3 的 parse/embed/load/normalize/validate），`tools: ReadTools`（绑定 ctx 后的两个模型工具），`model: ModelPort`，`scheduler: SchedulerPort`（两个纯函数），`publication: PublicationPort`（四个 publish/save），`checkpoints: CheckpointPort`（load/save/check_job）。各 port 方法严格遵循§7.2–7.4；对象只保存方法引用，不序列化到数据库。Worker 仅负责领取、租约、重试、取消、槽位及状态；LangGraph 仅负责节点顺序、错误传播和调用端口。发布端口在成功事务中同时设置 Job succeeded，Worker 不重复提交业务数据。运行结果失败由 Worker 按代次写终态或安排重试。

```json
{
  "kind": "material_processing",
  "material_id": "mat_01",
  "material_revision": 1
}
```

```json
{
  "kind": "assessment_generation",
  "course_id": "course_01",
  "knowledge_point_ids": [
    "kp_01"
  ],
  "question_count": 1,
  "assessment_kind": "diagnostic"
}
```

```json
{
  "kind": "plan_generation",
  "course_ids": [
    "course_01",
    "course_02"
  ],
  "base_plan_version_id": null,
  "mode": "initial"
}
```

```json
{
  "kind": "replan",
  "course_ids": [
    "course_01",
    "course_02"
  ],
  "base_plan_version_id": "version_01",
  "mode": "replan"
}
```

```json
{
  "kind": "course_question",
  "course_id": "course_01",
  "question": "时间片轮转是什么？"
}
```

**WorkflowResult 成功 / 失败**（`status` 为 succeeded/failed/cancelled；成功 result 为内部结果联合，error=null；失败/取消 result=null，error 含 code/stage/message/retryable/details）
```json
{
  "status": "succeeded",
  "result": {
    "type": "material",
    "material_id": "mat_01",
    "unparsed_pages": [
      3
    ]
  },
  "error": null
}
```
```json
{
  "status": "failed",
  "result": null,
  "error": {
    "code": "MODEL_TIMEOUT",
    "stage": "extract_knowledge",
    "message": "模型请求超时",
    "retryable": true,
    "details": {}
  }
}
```

## 8. 确定性排程器（Scheduler）完整实施规范

依据 Design §3.3.3、ADR-04，首版采用依赖拓扑约束下的确定性贪心排程，而非 LLM 直接生成日历。不引入求解器作为运行依赖；CP-SAT 仅作为 QA 对照。黄茂军负责实现，佘沐繁调用，张贯一独立验证。排程器与校验器均为纯函数：不访问数据库、不调用 LLM、不读取系统当前时间或随机数，时间由输入传入，输出按确定性规则排序。同一输入得到同一输出。

### 8.1 输入 DTO（ScheduleInput）

| 字段 | 类型与约束 |
|---|---|
| schema_version | Literal["1.0"] |
| timezone | IANA str |
| now_at / planning_start_at | aware datetime；now_at 可含秒，其他整分钟 |
| courses | list[ScheduleCourse]，1–10，id 唯一；ScheduleCourse={course_id:str,exam_at:datetime,priority:int} |
| availability | list[TimeWindow]，已根据周模板、日期覆盖和时区展开的绝对时间；排序后合并重叠或相邻区间，允许跨自然日 |
| daily_limits | list[DayLimit]，每个排程覆盖自然日一条，无配置日视为0；重复日期拒绝 |
| tasks | list[ScheduleTask]，0–200；未完成候选，task_key 唯一 |
| completed_tasks | list[CompletedTask]，完成记录只读，不再排程；与 tasks 键不交叉 |
| fixed_busy_windows | list[BusyWindow]；已承诺且不能重新安排的时间占用，例如正在执行且用户锁定的外部/历史时段；不包括本次会替换的旧计划未完成时段；BusyWindow={start_at:datetime,end_at:datetime,counts_toward_daily_limit:bool} |
| fixed_daily_used | list[UsedDay]；已经发生的、未包含在 fixed_busy_windows 中的学习分钟数（仅当天/未来有确定记录才计，禁止用预计任务完成冒充实测）；UsedDay={date:date,used_minutes:int}，非负；同一天只一条 |

ScheduleTask 字段：

| 字段 | 说明 |
|---|---|
| task_key, course_id | 不透明 ID，由应用服务映射 |
| knowledge_point_ids | 非空，1–20，唯一；关联本课程范围 |
| title, kind, reason | 同 TaskCandidate；不可由排程器改写 |
| required | bool；来自业务层覆盖校验，非 Agent 单方决定 |
| estimated_minutes | int 1–1440；重规划输入为剩余工作时长 |
| priority | int 1–5；只作排序，不覆盖硬约束 |
| mastery_score | float?；任务多个知识点时取有依据分数的最小值，全部 unknown 时 null；缺失不当0 |
| dependency_task_keys | list[str]；仅 tasks 或 completed_tasks 中的键，唯一；必须无环 |
| fixed_start_at | datetime?；用户明确固定开始时刻，其他任务不得占用其区间；不由模型填写 |
| blocked_reason | str?；null 或 `SOURCE_UNAVAILABLE`/`COURSE_UNAVAILABLE`，应用服务生成。被阻塞必需任务不允许发布 |

### 8.2 输出 DTO（ScheduleResult / ValidationResult）

| 类型 | 字段 |
|---|---|
| Placement | task_key:str,start_at:datetime,end_at:datetime；保持同一 task_key，时长由输入决定 |
| UnscheduledTask | task_key:str,reason_code:enum,reason:str,blocking_task_keys:list[str] |
| Violation | code:enum,task_keys:list[str],date:date?,details:dict；details 仅安全结构化字段 |
| ScheduleResult | schema_version:"1.0", scheduled_tasks:list[Placement], unscheduled_tasks:list[UnscheduledTask], violations:list[Violation], feasibility:feasible/not_found/proven_insufficient,gap_minutes:int? |
| ValidationResult | valid:bool,violations:list[Violation] |

UnscheduledTask.reason_code 固定：`SOURCE_UNAVAILABLE`、`COURSE_UNAVAILABLE`、`DEPENDENCY_UNSCHEDULED`、`FIXED_SLOT_CONFLICT`、`NO_CONTIGUOUS_SLOT`、`NO_TIME_BEFORE_EXAM`、`DAILY_LIMIT_REACHED`。多原因时按上述顺序取最具体的首个（固定时段无效优先固定冲突）。Violation.code 固定：`UNKNOWN_TASK`、`DUPLICATE_TASK`、`MISSING_REQUIRED_TASK`、`INVALID_DURATION`、`BEFORE_START`、`OUTSIDE_AVAILABILITY`、`TASK_OVERLAP`、`BUSY_OVERLAP`、`DAILY_LIMIT_EXCEEDED`、`EXAM_DEADLINE`、`DEPENDENCY_UNMET`、`FIXED_SLOT_CONFLICT`、`BLOCKED_TASK`。输入结构不合法（重复 task_key、依赖未知/环、非法时区、非法时段）直接抛出 `INVALID_INPUT` 或 `DEPENDENCY_CYCLE`，不是合法但不可行的草案。

### 8.3 时间、排序、依赖和容量计算

1. **输入规范化。** 校验所有任务、课程、时间和依赖；转换为 UTC 整分钟整数。下界 `lower=max(ceil_to_minute(now_at),planning_start_at)`；每个课程上界 `exam_at`，严格限制任务结束不晚于开考；裁剪 availability 至 `[lower,max(exam_at))`。将重叠/相邻窗口合并。每日分钟累计使用 timezone 对 UTC 时间区间按当地午夜切分（按实际经过分钟数计算），不假定每个自然日一定1440真实分钟；夏令时不存在的本地输入拒绝，歧义时段以带偏移量的绝对时间为准。周模板展开歧义时选择较早 UTC 偏移对应时刻、结束须晚于开始，后端返回明确实际区间。时间段 `[start,end)`；相接不冲突。任务不可拆分、不跨不可用间隙，不允许缩短任务以强行排入。单任务可以跨午夜，仅当连续可用且两天上限均满足。
2. **固定占用。** `fixed_busy_windows` 合并作为不可用区间（计入日上限的子区间先合并以避免重复计时），扣除 `fixed_daily_used` 及计入日上限的固定占用实际时长；可用容量最低0。每个 `fixed_start_at` 先计算确定的预约区间并校验起点、时长、考试、可用时段、日上限、相互冲突及与 busy 冲突。互相冲突的固定任务均标 `FIXED_SLOT_CONFLICT`，不悄悄移动；合法的固定区间预留不让普通任务占用，固定任务的依赖最终仍须满足。若固定任务的前置无法在其开始前完成，则该固定任务及后继标未排入，保留本轮预留直到本轮结束（启发式可能浪费时段，不声称全局无解）。已完成前置的完成时间必须 ≤ 后继开始。未完成前置必须已排程并结束 ≤ 后继开始。可传播后继固定起点作为前置最迟结束上界；若不能满足则不可行。固定任务的预留日负荷计一次，最终排入不得重复计。
3. **拓扑调度与优先级。** 先必需任务后可选任务，任何必需任务不得依赖未完成的可选诊断；在依赖已完成或已排程且合法的候选中，使用排序键 `(required_rank, exam_at_utc, -course.priority, mastery_known_rank, mastery_score_or_100, -task.priority, task_key)` 升序。required_rank 必需0/可选1；mastery_known_rank 有依据0/缺失1，有依据时低分优先，缺失排在有依据之后（不等于低分或高分）。task_key 字典序打破并列。必需工作处理完再尝试可选工作；已标未排入的前置导致后继 `DEPENDENCY_UNSCHEDULED`。有向无环图用 Kahn/拓扑遍历，若图中环在输入阶段拒绝。
4. **寻找最早连续时段。** 对候选，计算 earliest=max(lower, 所有前置完成/结束时刻)，latest=min(course.exam_at, 任一可达固定后继的开始时刻)。固定任务直接检查其预约时段与 earliest/latest；普通任务遍历排序后的有效可用区间，自 earliest 起按分钟寻找连续 `estimated_minutes` 区间，跳过固定占用及已排任务冲突，按自然日验证剩余额度，直到找到最早合法区间或没有候选。排入后更新占用和日负荷。参考实现可用逐分钟扫描作为可复现基线，优化跳跃扫描必须保证同样的最早合法解；不调用随机数。截止/依赖导致 earliest+时长>latest 时用 `NO_TIME_BEFORE_EXAM`（固定冲突优先）；若仅日上限排除可用连续时段则 `DAILY_LIMIT_REACHED`；否则 `NO_CONTIGUOUS_SLOT`。
5. **结果与验证。** placements 按 start_at/task_key 排序；unscheduled 按 task_key 排序。调用独立 `validate_schedule` 验证所有已安排任务，另检查全部必需覆盖。必需未排入或存在违反硬约束则不可确认。仅可选诊断未排入允许 feasible（展示未安排原因）。有效任务的最终记录不得存在任何违例。`violations` 包含实际 placements 的校验失败及必需覆盖缺失；已知部分排程的 MISSING_REQUIRED_TASK 是预期不可行结果，不代表其他已排任务存在时间错误。
6. **时间缺口证明。** 只使用保守容量上界证明：对全部未完成必需任务按各课程 deadline 组成的每个截止前缀 D，`demand(D)=sum(estimated_minutes of required tasks with exam_at<=D)`；`capacity(D)=sum_d min(可用窗口与[lower,D)交集减去固定 busy 的并集分钟数, max(0, day_limit - fixed_daily_used - 计入日上限的 busy 分钟数))`。只扣真正外部/历史占用，不扣本次候选固定任务（它们已在 demand 中），不扣可选工作；若有依赖、碎片和固定时刻，仍只是容量上界。`gap=max(0,max_D(demand-capacity))`。若 gap>0 且有必需未排入，feasibility=`proven_insufficient`、gap_minutes=gap（至少这么多，不保证补足即有解）；否则有未排入必需/冲突时 `not_found`、gap_minutes=null；必需全覆盖且校验通过 `feasible`、gap_minutes=null。任何仅因贪心选择、碎片、依赖或固定时段失败均不得宣称“已证明总时间不足”。

伪代码（规范行为；可在不改变排序、结果的情况下优化）：

```python
def schedule_tasks(data: ScheduleInput) -> ScheduleResult:
    assert_valid_input(data)
    windows, day_caps = normalize_windows_and_caps(data)
    reserved, rejected = reserve_fixed_intervals(data, windows, day_caps)
    placements = {}
    remaining = {t.task_key: t for t in data.tasks}
    while remaining:
        mark_blocked_or_failed_dependencies(remaining, rejected)
        ready = dependency_ready_tasks(remaining, placements, data.completed_tasks)
        if not ready:
            if remaining:
                mark_remaining_dependency_unscheduled(remaining, rejected)
            break
        task = min(ready, key=lambda t: deterministic_sort_key(t, data))
        placement, failure = find_earliest_slot(task, windows, day_caps,
                                                reserved, placements, data)
        if placement is not None:
            placements[task.task_key] = placement
            consume_once(placement, task, reserved, day_caps)
        else:
            rejected[task.task_key] = failure
        remaining.pop(task.task_key)
    result = build_sorted_result(data, placements, rejected)
    validation = validate_schedule(data, result.scheduled_tasks)
    return classify_feasibility(data, result, validation)
```

上述辅助函数名称为内部实现建议，算法及行为是标准。`validate_schedule` 不依赖排程器的临时 day_caps 或排序结果，必须重新用输入与 placements 检查：未知/重复/缺失必需键、正时长相等、规划下界、可用窗口覆盖、任务互斥、busy、日负荷、考试、依赖、固定开始、blocked_reason。结果 valid 仅在 violations=[] 时为 true。草案确认时，重新载入最新状态和 now_at，再调用该校验器；如果部分任务已过期、版本变化或来源失效，拒绝发布并提示重新生成。已经完成的任务作为历史保留，不被“当前时间已过”规则误删。当前旧计划可能待调整，但不允许未经确认用草案替换。

### 8.4 Scheduler 完整输入输出示例

**ScheduleInput（两个必需任务、180 分钟容量）**

```json
{
  "schema_version": "1.0",
  "timezone": "Asia/Shanghai",
  "now_at": "2026-12-05T12:12:00+08:00",
  "planning_start_at": "2026-12-06T19:00:00+08:00",
  "courses": [
    {
      "course_id": "course_01",
      "exam_at": "2026-12-19T09:00:00+08:00",
      "priority": 5
    },
    {
      "course_id": "course_02",
      "exam_at": "2026-12-20T09:00:00+08:00",
      "priority": 4
    }
  ],
  "availability": [
    {
      "start_at": "2026-12-06T19:00:00+08:00",
      "end_at": "2026-12-06T22:00:00+08:00"
    }
  ],
  "daily_limits": [
    {
      "date": "2026-12-06",
      "max_minutes": 180
    }
  ],
  "tasks": [
    {
      "task_key": "task_01",
      "course_id": "course_01",
      "knowledge_point_ids": [
        "kp_01"
      ],
      "title": "复习进程调度",
      "kind": "review",
      "reason": "巩固进程调度概念",
      "required": true,
      "estimated_minutes": 45,
      "priority": 4,
      "mastery_score": 100,
      "dependency_task_keys": [],
      "fixed_start_at": null,
      "blocked_reason": null
    },
    {
      "task_key": "task_02",
      "course_id": "course_02",
      "knowledge_point_ids": [
        "kp_02"
      ],
      "title": "复习 TCP",
      "kind": "review",
      "reason": "缺少评估依据，安排基础复习",
      "required": true,
      "estimated_minutes": 30,
      "priority": 3,
      "mastery_score": null,
      "dependency_task_keys": [],
      "fixed_start_at": null,
      "blocked_reason": null
    }
  ],
  "completed_tasks": [],
  "fixed_busy_windows": [],
  "fixed_daily_used": []
}
```

**ScheduleResult**
```json
{
  "schema_version": "1.0",
  "scheduled_tasks": [
    {
      "task_key": "task_01",
      "start_at": "2026-12-06T19:00:00+08:00",
      "end_at": "2026-12-06T19:45:00+08:00"
    },
    {
      "task_key": "task_02",
      "start_at": "2026-12-06T19:45:00+08:00",
      "end_at": "2026-12-06T20:15:00+08:00"
    }
  ],
  "unscheduled_tasks": [],
  "violations": [],
  "feasibility": "feasible",
  "gap_minutes": null
}
```

**ValidationResult**
```json
{
  "valid": true,
  "violations": []
}
```

**容量不足输入（其余字段与上述一致，以下为完整独立 JSON）**
```json
{
  "schema_version": "1.0",
  "timezone": "Asia/Shanghai",
  "now_at": "2026-12-05T12:12:00+08:00",
  "planning_start_at": "2026-12-06T19:00:00+08:00",
  "courses": [
    {
      "course_id": "course_01",
      "exam_at": "2026-12-19T09:00:00+08:00",
      "priority": 5
    },
    {
      "course_id": "course_02",
      "exam_at": "2026-12-20T09:00:00+08:00",
      "priority": 4
    }
  ],
  "availability": [
    {
      "start_at": "2026-12-06T19:00:00+08:00",
      "end_at": "2026-12-06T20:00:00+08:00"
    }
  ],
  "daily_limits": [
    {
      "date": "2026-12-06",
      "max_minutes": 60
    }
  ],
  "tasks": [
    {
      "task_key": "task_01",
      "course_id": "course_01",
      "knowledge_point_ids": [
        "kp_01"
      ],
      "title": "复习进程调度",
      "kind": "review",
      "reason": "巩固进程调度概念",
      "required": true,
      "estimated_minutes": 45,
      "priority": 4,
      "mastery_score": 100,
      "dependency_task_keys": [],
      "fixed_start_at": null,
      "blocked_reason": null
    },
    {
      "task_key": "task_02",
      "course_id": "course_02",
      "knowledge_point_ids": [
        "kp_02"
      ],
      "title": "复习 TCP",
      "kind": "review",
      "reason": "缺少评估依据，安排基础复习",
      "required": true,
      "estimated_minutes": 30,
      "priority": 3,
      "mastery_score": null,
      "dependency_task_keys": [],
      "fixed_start_at": null,
      "blocked_reason": null
    }
  ],
  "completed_tasks": [],
  "fixed_busy_windows": [],
  "fixed_daily_used": []
}
```

**容量不足输出（75-60=15 分钟）**
```json
{
  "schema_version": "1.0",
  "scheduled_tasks": [
    {
      "task_key": "task_01",
      "start_at": "2026-12-06T19:00:00+08:00",
      "end_at": "2026-12-06T19:45:00+08:00"
    }
  ],
  "unscheduled_tasks": [
    {
      "task_key": "task_02",
      "reason_code": "NO_CONTIGUOUS_SLOT",
      "reason": "剩余连续时段不足30分钟",
      "blocking_task_keys": []
    }
  ],
  "violations": [
    {
      "code": "MISSING_REQUIRED_TASK",
      "task_keys": [
        "task_02"
      ],
      "date": null,
      "details": {}
    }
  ],
  "feasibility": "proven_insufficient",
  "gap_minutes": 15
}
```

### 8.5 独立校验和边界测试基准

| Fixture | 输入变化（基于上例独立变体） | 预期 |
|---|---|---|
| SCH-01 正常 | 原输入 | task_01 19:00–19:45，task_02 19:45–20:15，feasible |
| SCH-02 总时间不足 | 可用 19:00–20:00、日上限60 | gap=15，proven_insufficient |
| SCH-03 碎片 | 两个时段 19:00–19:40、20:00–20:40，日上限80 | 45分钟任务不可排，容量80≥75；not_found、gap=null |
| SCH-04 依赖 | task_01 依赖 task_02 | task_02 19:00–19:30，task_01 19:30–20:15 |
| SCH-05 环 | task_01 与 task_02 相互依赖 | DEPENDENCY_CYCLE，不调用模型或发布 |
| SCH-06 固定时段 | task_02.fixed_start_at=19:15 | 预留19:15–19:45；task_01 19:45–20:30 |
| SCH-07 固定冲突 | 两任务均固定19:00 | 两任务 FIXED_SLOT_CONFLICT，not_found，不能确认 |
| SCH-08 跨日 | 独立30分钟任务固定23:45–次日00:15，可用覆盖，两日日上限各15 | valid；任一日上限改14则失败 |
| SCH-09 考试边界 | task_01 结束恰好开考 | 合法；超过1分钟违反 EXAM_DEADLINE |
| SCH-10 完成与剩余 | task_02 已完成，task_01 剩20 | 只重排 task_01 20分钟，保留 task_02 历史 |
| SCH-11 诊断可选 | 添加无法排入的 optional_diagnostic，原必需均排入 | feasible，展示未排可选项，不降低必做完成率 |
| SCH-12 旧草案 | 生成后修改考试/进度 | confirm HTTP409 STALE_DRAFT，原计划不变 |
| SCH-13 非法 placement | 伪造重叠/越界/遗漏必需任务 | 独立 validator 必须拒绝，不依赖 schedule 的结论 |
| SCH-14 失效来源 | 必需任务 blocked_reason=SOURCE_UNAVAILABLE | 未排入且不可确认；不能以新任务键替换 |
| SCH-15 缺失掌握 | 同截止、课程优先级下有依据40分 vs unknown | 40分优先；unknown 不被当作0 |

张贯一另用 CP-SAT 对照小规模紧时限/多依赖场景：以分钟整数变量、可选区间、日上限、考试和依赖建模；记录 FEASIBLE/OPTIMAL/INFEASIBLE/UNKNOWN，比较覆盖、求解时间和贪心漏解。对照求解超时或 UNKNOWN 不是不可行证明；不以对照替代发布硬约束校验。

## 9. 草案、确认与重规划交接细节

- 初次规划：业务服务读取权威快照 → Planning Agent 返回候选 → normalize_plan 校验覆盖/依赖、生成稳定键 → Scheduler → save_plan_draft。job 成功时仅草案入库。候选 taskKey 在草案各修订中保持稳定；尚未确认的草案键不会在其他无关草案中复用。业务服务将 Placement + ScheduleTask + 真实来源映射成 HTTP StudyTask；unscheduledTasks 为 ScheduleTask 的 taskKey、courseId、knowledgePointIds、title、required、estimatedMinutes 加 reasonCode/reason；conflicts 为 violation 的 camelCase 映射 `{code,taskKeys,date,details}`；缺失任务同时可出现在 conflicts 与 unscheduledTasks（前端合并展示）。`fixedStartAt` 为所有 StudyTask DTO 的必返可空字段；未固定时 null。
- 草案 PATCH：按 revision 读取原候选及原始输入快照，检查当前 inputRevision/base；对用户合法 taskEdits 更新（含未排任务），重新用相同纯函数排程并生成新修订；无外部调用。若指定固定时刻不合法，仍保留草案修改并给原因；固定编辑不会自动修改当前计划。手动调整创建时，把当前所有未完成且有效的任务作为原候选，默认保留其原有未过期排期为固定时刻；用户可清除固定约束或指定新时间；已过期未完成的任务不保留非法固定时刻，必须重排并提示差异。已完成任务保留历史记录与稳定键，不占新排程槽。
- diff 每项 `{taskKey,change,before,after,reason}`；change ∈ added/removed/rescheduled/updated/unchanged/unscheduled；before/after 为 null 或 `{startAt,endAt,estimatedMinutes}`。新增 before=null；移除 after=null，且只允许用户明确排除、删除课程或已授权范围调整；未排入 after=null；重规划对原未完成任务保持稳定键；已完成不产生删除 diff。任务 sourceRefs、依赖、完成记录仍在服务端存储。前端只显示有差异项，可隐藏 unchanged，但不能忽略未排入必需项。
- 确认：在同一事务锁用户规划状态，读取最新 current、inputRevision、draft.revision、任务进度与资料有效性；重新展开 availability（使用最新 now_at），调用独立 validator。失败 409，不变更任何 current 或任务安排。成功时生成不可变 PlanVersion 快照，旧 active→superseded、新 active，建立 current 指针（数据库唯一约束保证每用户最多一个 active），保存确认记录、递增 inputRevision；进度表按稳定 taskKey 保存，已完成记录和历史任务独立于当前排程，不重置；原草案状态 confirmed。对于重规划，未完成任务的新 estimatedMinutes=用户已确认的剩余工作量；保留原历史预计时长和完成事实。`remainingMinutes` 在生效时同步新剩余量，progressRevision 随实际进度/剩余变更递增。若已有当前版本，必须保留已完成任务记录在新版本展示（只读完成，不参与新排程），不能复制为待办。
- 确认返回结果后前端重新 GET /plans/current；旧 current 若因最新输入不合法，继续显示 needs_adjustment/unavailable 及原因。用户拒绝不隐藏冲突。历史快照的引用若之后失效可动态显示 valid=false，但不改变历史排期或原答题事实。

## 10. 联调、落地及验收

### 10.1 四人接口交付责任

| 负责人 | 必须实现的交付 | 依赖解除方式 |
|---|---|---|
| 佘沐繁 | `application/schemas/agent/`、三 Agent、`workflows/dispatcher.py` 和各节点；Fake ReadTools/DataPort/ModelPort；版本化 Agent JSON Schema | 使用本文完整输入输出、Scheduler fake 与发布端口 fake；不等待真实 DB |
| 黄茂军 | `schemas/api/`、FastAPI 路由、业务服务、ports、工具网关、领域 scheduler/validator、Worker、持久化、模型适配器 | 使用本文 Fake Agent 输出；先完成最小 API→Job→结果链路；不得重写 Agent 语义 |
| 王塬鑫 | `frontend/src/api/`、types、mocks、业务页面与 Job 轮询 | 从 OpenAPI 生成 TS 类型并采用本文 JSON；开发/真实环境切换 Mock，正式验收关闭 Mock |
| 张贯一 | `tests/contract/`、`tests/integration/`、`tests/e2e/`、`evaluation/`、CI | 提取本文 JSON 与 SCH fixture，编写错误/权限/并发/版本测试；真实模型评估与 deterministic 测试分离 |

对外 REST 以 `contracts/openapi.yaml`（OpenAPI 3.1）为机器契约；黄茂军从 Pydantic DTO 与 FastAPI 导出并提交，王塬鑫据此生成 TS 类型，QA 校验实际路由及样例。Agent DTO 源码在 `application/schemas/agent/`，佘沐繁导出至 `contracts/agent/`；接口签名共享于 `application/ports/`。Scheduler DTO 在 `domain/scheduling/`，可导出 JSON Schema 供 fixtures 使用。固定 JSON 样例存放 `contracts/examples/`；不允许三个成员分别维护互不一致的数据类。本文已定默认协议，工程初始化时直接落实，无须再开会逐字段决定；只有出现实测不适配或需求变更，才由接口所有者及受影响消费者通过 PR 修订。

### 10.2 必测接口与需求追踪

| SRS / Design | 最小测试 |
|---|---|
| UC-01/02、SC-03/04 | 批量成功/超页/超大小/部分缺失/失败重试；来源可定位；跳过复核仍可诊断；人工无来源点不可自动出题 |
| UC-03/14/18/22、SC-01 | 交卷前答案隔离；单选完整性；重复提交不重复评分；反馈题排除、回退与自评分离；跳过不改 mastery |
| UC-04/05/15/16/17、SC-02 | SCH-01–15；双课程两周闭环；候选修订冲突；用户拒绝、数据库提交失败、并发确认保留旧计划；完成记录跨版本不重复 |
| UC-06–10 | 注册、会话过期、退出、修改密码后所有旧会话失效、CSRF、密码不明文 |
| UC-11–13/21 | 账号/课程归属、资源配额、删除预览 token 过期、失效引用、回算掌握、时间修改不静默移动 |
| UC-19 | 空状态、进度与掌握分离、可选诊断不计必做完成率 |
| UC-20（P1） | 课程证据/通用解释区分、证据不足不编造课程事实、授权撤销 |
| ADR-02/06/07 | 3 AI Job 槽位、接管旧代次不得发布、重试上限、取消竞争、授权变更、预算、浏览器关闭后恢复轮询 |

SRS 验收目标沿用：一名学生/两门样例课程/两周，另测 5 用户、3 AI 任务并行；5 名测试者核心流程独立完成率≥80%；普通 API p95≤2秒；PDF 解析/索引≤120秒、10题生成≤60秒、计划/重规划≤60秒、P1 答疑 p95≤20秒；人工标注≥100知识点、Precision≥85%、Recall≥80%；复核≥40题、合格率≥90%；P1 抽检≥40课程事实、引用直接支持率≥90%；发布有效计划硬约束满足率100%；单次预算见§7.4，完整流程≤5元。所有时延按实际固定环境端到端测量（含排队），费用按实际费率计算；不能将模拟输出、设计目标写成已通过测试结果。外部模型 ID/费率、机器资源和依赖锁文件在部署时填入真实配置，不在契约中虚构。若模型成本/时延不达标，通过测量、减少无关上下文和批处理优化，不降低业务完整性及安全边界。

### 10.3 第一批联调顺序（实施清单）

1. 建立统一错误、认证和 Course/Availability/Source DTO、Mock 及契约测试。
2. 完成 PostgreSQL Job、API/Worker 和材料解析/检索最小链路，用固定 KnowledgeOutput 发布真实知识点。
3. 接入三个 Agent；以 Fake Agent 验证后端发布，以 Fake Tools 验证 LangGraph，随后替换为实际端口。
4. 完成测验交卷/掌握、Scheduler/Validator、草案保存与确认；执行双课程流程与冲突分支。
5. 接入完整前端真实 API，执行安全、恢复、性能与成本评估；最后处理 P1 和 UI 扩展。

**实施范围说明：** 本版基于已提供的 Idea Submission、SRS、最终 Design 和 v1.0 接口文档。新增字段、协议、路由及具体算法为用户要求补齐的工程决策，不是原 Design 的逐字内容。本文冻结的是默认可实施契约；未实际运行服务、生成机器契约或进行真实模型/排程性能测试。

