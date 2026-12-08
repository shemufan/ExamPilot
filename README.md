# ExamPilot

ExamPilot Monorepo 基础工程骨架（Vue 3 + FastAPI + Worker + PostgreSQL/pgvector）。

开发基线文档：
- [协作规范](CONTRIBUTING.md)
- [团队职责](docs/development/team-ownership.md)
- [工程结构](docs/development/project-structure.md)
- [接口契约 v2.0](docs/development/interface-contracts.md)
- [契约审查备忘](docs/development/contract-review.md)

## 目录概览

```text
ExamPilot/
├── frontend/      # Vue 3 + TypeScript + Vite + Element Plus + FullCalendar
├── backend/       # FastAPI API + 独立 Worker + Alembic 迁移 + Pydantic DTO/Ports
├── contracts/     # openapi.yaml（64 个业务接口契约）
├── deploy/        # Nginx 反向代理配置
├── tests/         # 架构边界与数据库集成测试
├── docs/          # 工程基线文档
└── compose.yaml   # PostgreSQL(pgvector) + migrate + api + worker + frontend
```

## 快速启动

### 方式一：Docker Compose（推荐）

```powershell
Copy-Item .env.example .env
docker compose up -d --build
```

- 前端入口：`http://localhost:5173`
- 后端 API 文档：`http://localhost:8000/api/docs`
- 健康检查：`GET /api/health`、`GET /api/health/db`

停止并保留数据：`docker compose down`

### 方式二：本地开发（数据库用 Docker，前后端本机运行）

环境要求：Python `3.12` + `uv`、Node.js `>=22` + `npm`。

1. 启动 PostgreSQL + pgvector：
```powershell
Copy-Item .env.example .env
docker compose up -d db
```

2. 启动后端 API 与迁移（`backend/` 目录）：
```powershell
cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn app.entrypoints.api.main:app --host 127.0.0.1 --port 8000 --loop app.infrastructure.db.session:create_event_loop --no-access-log
```
> Windows 下需保留 `--loop` 参数，以确保 `psycopg` 异步驱动使用 Selector 事件循环。

3. 启动独立 Worker（新终端，`backend/` 目录）：
```powershell
cd backend
uv run python -m app.entrypoints.worker.main
```

4. 启动前端开发服务器（新终端，`frontend/` 目录）：
```powershell
cd frontend
npm ci
npm run dev
```
如需在前端开启 Mock，可在根 `.env` 设置 `VITE_USE_MOCK=true` 后重启 Vite。

资料 Worker 从 PostgreSQL 领取待处理的 PDF。实际发布逐页文本和知识点需要在 `EMBEDDING_MODEL_PATH` 下挂载本地 `multilingual-e5-small` 的 `tokenizer.json` 以及 `onnx/model.onnx`（也支持根目录的 `model.onnx`），并在后端配置支持 Chat Completions JSON 模式的 HTTPS 端点、模型和密钥。费率使用 `LLM_INPUT_MICROS_PER_MILLION` 和 `LLM_OUTPUT_MICROS_PER_MILLION`，单位为每百万 token 对应的人民币微元。Worker 只读取本地模型文件，且每次外部请求前复核授权并预留费用。

## 常用检查与契约命令

前端（`frontend/`）：
```powershell
npm run lint
npm run typecheck
npm test
npm run build
npm run format:check
npm run contracts:generate   # 按 contracts/openapi.yaml 重新生成 src/types/api.generated.ts
npm run contracts:check      # 检查前端 TS 类型是否与 openapi.yaml 同步
```

后端（`backend/`）：
```powershell
uv run ruff check app tests migrations ../tests
uv run ruff format --check app tests migrations ../tests
uv run pytest
uv run python -m app.entrypoints.worker.main --check
```

## 团队分工

- **佘沐繁**：`backend/app/application/agents`、`workflows`、`schemas/agent`（三个 Agent、Prompt、LangGraph 编排与集成）
- **王塬鑫**：`frontend/`（页面、交互、API 类型接入、Mock、轮询与前端单测）
- **黄茂军**：`entrypoints`、`services`、`ports`、`tool_gateway`、`schemas/api`、`domain`、`infrastructure`、`migrations`、`deploy`
- **张贯一**：`tests/`、`.github/workflows/`（契约/集成/E2E/安全测试、模型评估与 CI）
