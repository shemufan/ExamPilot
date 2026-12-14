# ExamPilot 接口与 CI 检查报告

2026-12-14 · [Issue #10](https://github.com/shemufan/ExamPilot/issues/10) · [检查基线 00aad303](https://github.com/shemufan/ExamPilot/commit/00aad3036ee80f544035c1a28846451f6226a24d)

**结论**　CI、pytest 和前端生产构建已经可用。原流程没有全面核对后端导出的接口和前端测试样例。本次在 QA 范围补入接口结构检查、7 组固定样例和前端请求验证。待处理项包括前端原有 Mock 与契约不符、接口状态标签及错误响应声明差异、浏览器全流程联调和实际模型质量评估。

## 运行证据

| 检查 | 结果 | 覆盖边界 |
| --- | --- | --- |
| 远端原基线 [CI #74 前端](https://github.com/shemufan/ExamPilot/actions/runs/49073399416/job/150951877026) | 17 个文件，49 项通过。安装、类型同步、lint、格式、vue-tsc 和 Vite 构建成功 | PR 和 main 推送触发，Node 22。构建阶段包含类型检查 |
| 远端原基线 [CI #74 后端](https://github.com/shemufan/ExamPilot/actions/runs/49073399416/job/150951877250) | 471 项通过，5 条警告。Ruff、迁移、Worker 检查、Compose 配置通过 | Python 3.12、PostgreSQL 17 + pgvector，含 54 项集成测试。模型结果使用受控替身 |
| 加入 QA 后在 Windows 本地执行 pytest | 500 项通过，54 项跳过，2 条依赖警告。新增 83 项全部通过，Ruff 检查与格式通过 | Python 3.12.7。未配置独立 TEST_DATABASE_URL，未在本地重跑数据库集成 |
| 加入 QA 后在 Windows 本地执行前端检查 | 49 项原测试和 3 项新增测试通过，契约类型同步、lint、格式、类型检查、生产构建通过 | Node 24.16.0。新增测试调用真实前端函数，模拟 HTTP 和授权查询。尚未连接浏览器与真实后端 |

两组结果对应不同代码状态。远端运行早于本次 QA 改动。本地未执行真实模型、付费 API、性能或可用性验收。

## 发现与分工

### 前端负责人 · 高优先级

[测评与计划测试中的登录及删除样例](https://github.com/shemufan/ExamPilot/blob/00aad3036ee80f544035c1a28846451f6226a24d/frontend/tests/unit/assessment-plan-api.test.ts#L205-L249) 替换了 fetch，原用例可以通过，但把其中的响应按后端模型解析时可复现三类错误。

| 位置 | 已复现的问题 | 建议修正 |
| --- | --- | --- |
| API-02，第 63、167、208、249 行 | 用户名 s1 仅两字符，契约要求 3–32 个字符。登录请求和响应均无法通过 Pydantic，FastAPI 进程内请求返回 422 INVALID_INPUT | 成功样例改用 student01 等合法用户名，保留短用户名失败用例 |
| API-57，第 217–230 行 | 删除预览缺失 counts.submissions 和 affectedTaskKeys | 补充删除数量及受影响任务列表 |
| API-58，第 234–245 行 | 删除结果缺失 counts.submissions、inputRevision 和 planImpact | 与新建 [共享样例](../../tests/fixtures/http.json) 对齐，并验证删除对计划的影响 |

这些结论针对测试数据。实际业务响应是否有相同问题须通过联调判断。前端原文件未修改。新增测试校验共享样例，不自动改写或扫描前端全部局部 Mock。

### 后端及契约负责人 · 联调前核对

- 对照 [OpenAPI v2.0](../../contracts/openapi.yaml) 和 FastAPI 导出，64 个业务操作全部注册，另外有 2 个健康检查。路径、方法、operationId、成功码、参数位置与必填性初筛一致。静态检查在前端找到了全部 64 个操作的调用或 URL 构造位置，其中 PDF 原文通过独立 URL 打开。以上数据不代表逐项发起真实 HTTP 请求。
- 状态标签为 40 个已实现、22 个未实现、2 个部分实现。API-26–34、40–50、57–58 仍标为未实现。以 [交卷](../../tests/integration/test_assessments.py) 和 [计划确认](../../tests/integration/test_plan_lifecycle.py) 为例，已有实现与集成断言。建议负责人按实际完成度核对标签，另复核部分实现的 API-53/54。
- 57 个操作的 FastAPI 导出少声明了部分契约错误状态，涉及 429 共 57 个、400 共 28 个、404 共 12 个和 422 共 6 个。同一操作可能缺多项。这是声明差异，不能据此认定运行时均无法返回相应错误。请逐项决定哪些属于统一网关错误，哪些应由路由补充声明。
- 两条课程答疑序列化警告与可选 highlights 缺省有关。以省略、空数组和有内容三种输入复核，两类回答的 answerParts 均与输入一致，只有省略时出现警告。建议补正式响应回归。其余三条为 Starlette、LangGraph 和 Alembic 兼容性提示。Actions 也提示部分 action 的运行环境已过时。
- 按 [工程结构 §6](../development/project-structure.md)，Agent 的 JSON Schema 还需单独导出与同步检查。基线未见 contracts/agent/ 或对应 CI 步骤。本次范围为浏览器与服务端之间的 HTTP 契约。

### QA · 已补内容与后续联调

1. [pytest](../../tests/contract/test_http_contract.py) 比对 FastAPI 实际导出和共享 OpenAPI，包括路由、方法、操作编号、参数位置及必填性、请求体、响应状态、媒体类型、字段、枚举与部分边界。核对 7 组 JSON、删除字段缺失、登录失败及题数上下限。结构比较未穷尽条件约束、响应头及 oneOf 排他性。
2. [差异清单](../../tests/fixtures/missing-error-statuses.json) 只允许当前已知的逐接口错误码缺口。新增缺口、遗漏成功码及额外响应码会失败。补齐声明时应同步删除相应条目。现有差异保持开放，不作为已解决记录。
3. [前端契约测试](../../tests/contract/http.test.mjs) 和 pytest 共用同一份固定 JSON。检查登录、诊断、初次计划异步 202、手动调整同步 201、过期确认 409、删除预览与确认的请求路径、方法、正文、请求头和错误处理。新步骤已接入 [CI](../../.github/workflows/ci.yml)。未修改生产模块、原有前端测试、共享契约或依赖。
4. 下一步按 [双课程、两周清单](week1.md) 关闭前端 Mock，使用隔离的真实 API、数据库及 Worker 操作浏览器。已有后端双课程测试使用固定规划器和距起点 5 天、7 天的两次考试，不能替代 14 天验收。模型若继续使用替身，按 Mock 记录该部分。待授权后独立评估真实模型。CI 尚无浏览器端到端步骤。

## 复现命令

在仓库根目录使用 PowerShell，后端采用 Python 3.12 和 uv，前端沿用 CI 的 Node 22。

```powershell
Set-Location backend
uv sync --locked
uv run ruff check app tests migrations ../tests
uv run ruff format --check app tests migrations ../tests
uv run pytest -q ../tests/contract
uv run pytest -q -rs
Set-Location ../frontend
npm.cmd ci
npm.cmd run contracts:check
npm.cmd run lint
npm.cmd run format:check
npm.cmd test
npm.cmd test -- --config ../tests/contract/vitest.config.mjs
npm.cmd run build
Set-Location ..
```

运行集成测试时，先将 DATABASE_URL 和 TEST_DATABASE_URL 指向同一独立测试库，在 backend 下执行 `uv run alembic upgrade head`。CI 通过临时 PostgreSQL 服务完成这一步。无测试库时检查 pytest 的跳过统计。
