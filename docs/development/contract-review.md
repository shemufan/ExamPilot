# v2.0 契约审查记录

范围：Task 2 / W1-02。原interface-contracts.md、project-structure.md、team-ownership.md及CONTRIBUTING.md保持不变。
逐一解析原文140个JSON代码块，语法均合法；导出的样例保留原值、原行号和源文件SHA-256，不静默修正样例。

## CRV-01：REST真源与生成方向

位置：interface-contracts.md §10.1（约4622行）描述从Pydantic/FastAPI导出REST；本次任务§五明确REST以OpenAPI为真源。
影响：若继续Task 1导出方式，会把完整64业务契约覆盖成只有健康接口的文档。
处理：按本次用户明确指令，OpenAPI→Python/TS；健康接口独立导出runtime-openapi.yaml。
最小文档修正建议：§10.1区分“REST定义真源”和“运行时已实现路由导出”，不把接口定义当作接口实现。
状态：本次指令已解决生成方向，不阻塞代码生成；需四方审阅文档表述。

## CRV-02：ReadTools显式ctx与绑定ctx两种表述

位置：§7.2（3901行附近）要求注入绑定ctx的gateway，但方法签名仍显式接收ctx；§7.5（4206行）称WorkflowPorts.tools为绑定ctx的ReadTools。
影响：若让模型直接填写内部方法签名，会把ctx/user_id/consent_id暴露成工具参数；若删去所有ctx又不符合内部I/O端口约定。
处理：ReadTools严格保留原文显式ctx签名；另列BoundReadTools描述服务器绑定后的调用视图。
工具参数JSON Schema只有course_id/query/top_k或chunk_id，不含上下文；测试Fake展示绑定方式，生产未注册gateway。
最小修正建议：明确ReadTools为内部端口，BoundReadTools为模型可见接口，并由服务端绑定二者。
状态：不阻塞DTO/Schema生成；真实gateway/工作流集成前需佘沐繁、黄茂军共同确认命名与注入方式。

## CRV-03：PDF 416缺少专属错误码

位置：API-19（992行）承诺Range 206与416；§2.3的HTTP错误表未给416映射。
影响：能定义416的状态、JSON错误结构和Content-Range，但不能推定一个新业务error.code。
处理：OpenAPI明确声明416及统一ErrorResponse，并用x-contract-review标记本条；未发明RANGE_NOT_SATISFIABLE等新枚举。
最小修正建议：后端、前端、QA确认416使用现有哪个code，或通过正式变更新增专用code并同步枚举/测试。
决议：API-19 的不可满足字节范围返回 HTTP 416，JSON 复用 `INVALID_INPUT`，并携带 `Content-Range: bytes */<文件长度>`。请求头格式无效时返回 HTTP 400 `BAD_REQUEST`。这项约定已同步到 OpenAPI 和接口测试。

## CRV-04：描述空串是专门定义的例外

位置：§2.1一般描述长度1–2000；API-09（526行）、API-22（1078行）明确description默认空串。
影响：若所有描述都用minLength=1，合法省略后得到的默认值会违反自身Schema，也无法表示手动知识点的空描述。
处理：Course/KnowledgePoint及其输入的DescriptionText使用0–2000，默认值严格按两个接口保留；理由、解释、反馈及Agent生成描述仍要求非空。
最小修正建议：§2.1注明“专门定义默认空串的description除外”。这是已有专门规则优先，不是新业务行为。
状态：不阻塞生成；由后端/Agent/前端/QA确认表述统一。

## CRV-05：需输入上下文或真实适配器才能验证的规则

位置：§6.2的page/chunk顺序和3072 tokens、§6.3的题量/分配与语义来源、§6.4空任务例外、§7授权/预算/租约、§8完整排程与发布校验。
影响：EvidenceChunk未带chunk序号，无法仅从DTO证明同页片段顺序；token上限依赖指定tokenizer；PlanningOutput本身不含“全部工作已完成”的权威状态。
处理：DTO校验已有字段的类型、边界、唯一性和可本地判断的关系；Schema记录相关上下文约束，不下载tokenizer/模型，不用字符数冒充token数。
题目恰好达到某次输入question_count、来源确属本课程、保留既有任务/依赖、实际排程硬约束及发布权限由DataPort/业务服务执行。
最小修正建议：在契约中明确结构校验、输入输出成对校验、授权校验及真实效果评估的层次；如需DTO验证同页顺序，应经评审补充可验证序号。
状态：不阻塞结构契约生成；真实业务和Agent效果验收不能据此宣称通过。

## CRV-06：整卷题量与单批AssessmentInput的交接容量

位置：API-27允许1–20题；§6.3规定AssessmentInput.question_count为单批1–10；§7.3的load_assessment_input返回单个AssessmentInput，同时称批次由工作流切分。
影响：如果直接把11–20题的整卷请求传给这个端口，返回类型不能表达分批前的完整分配快照；分别重算每批分配又可能改变整卷round-robin数量。
处理：保留HTTP与WorkflowRequest的1–20上限，保留Agent单批1–10，不静默把整卷限为10或放宽Agent上限；Protocol严格保留现有返回签名。
最小修正建议：双方确认是在调用端口前显式传入已确定的批次，还是让端口返回完整分配/批次集合；后者需要正式修订端口返回DTO及相应Schema。
状态：不阻塞当前类型/Schema生成；11–20题真实工作流的分配交接仍待佘沐繁、黄茂军、QA确认，不能据当前契约测试声称该业务链路可运行。

Phase 5 联调验收例：整卷请求 11 题，按完整范围只分配一次，得到考点 A=6、B=5。首批携带 A6+B4，次批携带 B1；每个已分配考点在所属批至少带一段自己的有效原始来源。合并校验应得到 11 道规范化题干互不重复的题，整卷配额仍为 A=6、B=5。批次仅消费已分配的配额，Agent 每批上限仍为 10 题。

Phase 5 的工作流内部原型为 `load_assessment_batches`，同一次调用提供独立的权威整卷配额与有序的合法单批 DTO。Fake 用于验证编排；生产能力缺失时，超过 10 题在模型调用前明确失败。

## CRV-07：重规划新增任务范围

位置：§6.4 重规划快照。课程范围包含可供解释的知识点，必需覆盖清单只列待覆盖必需点，完成记录也未携带知识点映射。这些字段无法区分仅因完成而退出待办的知识点与本次获准新增的非必需复习。

Phase 5 交接：后端从同一权威快照修订读取任务与知识点关联、完成进度和本次允许新增的学习范围。可信调用方用 `ReplanningModelPort(ctx=ctx, model=ports.model, allowed_new_knowledge_point_ids=frozenset(ids))` 将该集合传给 Planning Agent；无可新增点应显式传空集合。新任务的每个知识点均需在集合内，已保留旧任务按原有身份及约束验证。若上游尚不能提供该集合，重规划在模型调用前拒绝。现有 `PlanningInput`、`JobContext`、`DataPort` 和对外接口维持原定义，其他 Phase 5 工作流可独立推进。

Phase 5 的工作流内部原型为 `load_replanning_snapshot`，从同一权威读操作返回 `PlanningInput` 和新增范围。缺少原型能力或缺少范围时拒绝运行重规划；初次规划继续使用原有快照端口。

## CRV-08：检查点元数据与暂存载荷

现有 `CheckpointPort` 支持 Job 复核和元数据读写，`payload_ref` 的通用类型化暂存接口仍待后端确认。Phase 5 以工作流内部的 `StagePayloadStore` 原型验证保存和恢复，限定载荷为资料解析、嵌入或已校验的 Agent 输出。状态、连接、授权凭据和真实端口不入载荷。生产暂存须按用户、Job、输入哈希及当前代次验权；写入时由后端复核租约。仅有既有解析元数据时，资料图可用 `load_material_pages` 复核恢复。

发布节点依赖后端原子验权、写入和结果回放。发布成功但响应丢失的场景由 Phase 6 使用真实事务验证，工作流和 Fake 检查点均不承担发布幂等保证。

## CRV-09：排程容量证明的输入来源

工作流按同一规划快照复核候选任务、考试截止、时间基准、可用窗口并集和日上限。当前 `PlanningInput` 缺少独立的外部固定占用和历史日用量快照。只有计入这些扣减项前后按 §8.3 算出的正缺口相同、且与排程器声明一致时，才保留 `proven_insufficient`。合法部分排程缺少可核验的证明时按 `not_found` 保存。依赖外部扣减项的证明留待 Phase 6 确认同修订的权威数据来源。

## CRV-10 可用时间与所选考试的校验时机

API-13 保存全局可用时间。API-40 生成计划时才提供本次所选课程，因此由计划服务依据这些课程的考试时间校验规划起点。API-13 允许保存历史起点，排程按当前时间与配置起点的较晚值开始。

全局设置的保存与版本更新已接入。所选考试校验随计划服务接入验收。

## CRV-11 任务重试的等待时间与首次执行序号

资料任务按 §4 自动重试。模型服务要求的 `Retry-After` 超过 30 秒时暂停自动重试。任务仍有执行次数、预算且授权有效时，用户可以手动重新排队。Worker 在服务要求的时间到达后才领取任务。

新任务的数据库执行次数从 0 开始，等 Worker 首次领取后递增。API 在首次领取前用 `attempt=1` 表示即将执行的第 1 次，以符合现有 Job 响应模型。

## CRV-12 API-24 课程资料检索分页

[API-24](interface-contracts.md#api-24-post-coursescourseidsearch) 为资料页定义 `query`、`limit`、`offset`。`total` 表示可浏览的片段数，上限 30，`score` 为归一化融合分数。模型取证使用 §7.2 `searchCourseChunks` 的 `top_k`。

决议已评审确认。OpenAPI、Python/TypeScript API 类型和资料页请求按该分页契约同步。验收覆盖首屏、末页、空页、30 条上限、双路去重以及跨账号和失效来源隔离。

## CRV-13 知识点重复命名、来源历史和编辑影响

API-22 与 API-23 复用自动生成的章节和标题归一化规则。不同请求产生同课同章同名冲突时返回 `409 INVALID_STATE`，同一幂等请求按原 `201` 重放。编辑保留移除的引用和每个修订的审计快照。复习范围内的有效变更递增规划输入版本，并提示复核。受影响任务键由计划存储提供，当前返回空列表。

## CRV-14：测验单批输出长度与正文内部标识

位置：interface-contracts.md §7.4 规定 `max_output_tokens` 默认 2048、Assessment 可设 4096；§6.5 答疑正文未禁止内部 chunk_id。

影响：单批 10 道完整中文试题的 JSON 可能超过 4096 tokens 而截断，20 题整卷按两批执行时持续失败；部分答疑正文回显资料片段 UUID，影响阅读。

处理：单批题量仍为 1–10，Assessment 请求的输出上限提高到 16384 tokens、超时 60 秒，并在 DeepSeek Flash 结构化请求中禁用 thinking 以保留输出预算；截断仍明确报 `MODEL_OUTPUT_INVALID`。答疑提示词禁止在正文输出内部标识，服务端在生成、工作流恢复和读取历史回答时剥离已知证据 `chunk_id`，`source_chunk_ids` 与来源链接保持不变。已完成任务不参与重排的契约不变，前端日历只展示待执行任务，已完成记录默认作为历史在日程与任务详情中单独查看。

## 已从完整示例确认的字段澄清

- API-32第1557行明确isCorrect=null：QuestionResult保留必填boolean|null；valid题返回boolean，pending_review/invalid返回null。
- API-40初次/重规划异步202，manual_adjustment同步201；不能以API索引只列202而漏掉201。
- API-12/13、API-34、API-59/60的初始revision=0是§2.1一般revision≥1的明确例外，分别建InitialRevision。
- “新增任务不传稳定key”按完整PlanningOutput示例表示existing_task_key必填且为null；不省略该字段，不改成模型指定正式主键。
- 固定示例的考试“未来”相对于输入now_at校验，不依赖测试机器当前日期，避免样例随年月自动失效。

## 生成器实现说明

PATCH通过锁定版本Pydantic 2.12.4的实验性MISSING区分未提供与null，负例和序列化测试覆盖此差异；升级Pydantic须重跑契约测试。
TS的JsonValue递归别名由同一个OpenAPI JsonValue Schema生成；判别联合显式声明mapping，保留真实wire枚举值而不是组件名称。
REST生成DTO附带同源生成的Schema元数据，执行可表达的组合/条件约束；分数multipleOf=0.01使用十进制校验，避免合法0.29被二进制浮点误拒绝。
未发现需要删除、改写或排除的原始JSON样例。仍需四位负责人及非作者PR审查，不能用本记录代替批准。
