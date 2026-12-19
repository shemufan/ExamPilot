export interface paths {
  "/api/users": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * UC-06
     * @description UC-06。创建账号，不自动登录；用户名唯一。
     *     USERNAME_TAKEN、INVALID_INPUT（两次密码不一致）。
     */
    post: operations["api01"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/sessions": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * UC-07
     * @description UC-07。创建会话；响应 Set-Cookie: ep_session=...，不得在 JSON 中返回 session token。
     *     INVALID_CREDENTIALS；登录失败按账号和 IP 每分钟最多 10 次。
     */
    post: operations["api02"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/sessions/current": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    post?: never;
    /**
     * UC-08
     * @description UC-08。使当前会话失效并清除 Cookie。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    delete: operations["api03"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/users/me": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-09
     * @description UC-09。读取账号及本会话 CSRF token。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api04"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    /**
     * UC-09
     * @description UC-09。只允许修改 nickname；revision 为所见账号修订。
     *     VERSION_CONFLICT。
     */
    patch: operations["api05"];
    trace?: never;
  };
  "/api/users/me/password": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    /**
     * UC-10
     * @description UC-10。验证当前密码、新密码确认；全部会话失效，前端清理内存并跳转登录。
     *     INVALID_CREDENTIALS、INVALID_INPUT。
     */
    put: operations["api06"];
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/overview": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-19
     * @description UC-19。汇总本人课程、当前计划、今日任务、进度、未终止作业；today 按用户时区。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api07"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/courses": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-11
     * @description UC-11。返回本人未删除课程，按 examAt（null 最后）/id 排序。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api08"];
    put?: never;
    /**
     * UC-11/12
     * @description UC-11/12。创建课程；examAt 可 null；priority 默认 3，description 默认空串；考试已过去可保留历史但不可用于未来规划。
     *     LIMIT_EXCEEDED（10 门）、IDEMPOTENCY_CONFLICT。
     */
    post: operations["api09"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/courses/{courseId}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-11/12
     * @description UC-11/12。课程详情。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api10"];
    put?: never;
    post?: never;
    /**
     * UC-11/21
     * @description UC-11/21。清理该课程资料、知识点、测验、掌握及检索；历史/当前关联任务保留必要快照并标 unavailable；不自动创建新版本。
     *     DELETE_PREVIEW_STALE、VERSION_CONFLICT、INVALID_STATE。
     *     当前支持课程自身的确认删除与幂等重试；关联数据清理随各模块持久化接入。
     */
    delete: operations["api54"];
    options?: never;
    head?: never;
    /**
     * UC-11/12
     * @description UC-11/12。允许 name/description/examAt/priority、includedKnowledgePointIds；范围字段若传入则完整替换该课程的 included 集合，仅可引用本课程有效点；空数组允许明确清空，不能生成空范围计划。返回影响；不会移动任务。
     *     VERSION_CONFLICT、INVALID_INPUT（他课知识点）。
     */
    patch: operations["api11"];
    trace?: never;
  };
  "/api/availability": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-13
     * @description UC-13。读取全局学习时间。尚未设置时返回 revision=0、planningStartAt=null、dailyLimitMinutes=0、weeklySlots=[]、dateOverrides=[]、默认时区；不允许据此生成计划。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api12"];
    /**
     * UC-13
     * @description UC-13。整量替换。weekday=1（周一）至7；HH:mm，end 可24:00；单段不得跨午夜（拆成两天）；同日时段不重叠；dateOverrides 指定日期的 slots 完整覆盖周模板，空 slots 为当天不可用，可选 dailyLimitMinutes=null（继承默认）；同日期仅一项。最多90个覆盖日，每日最多12段。revision=0 可首次设置。历史起点可保存，排程自动取当前时间之后；规划起点与所选考试的比较在生成计划时执行（CRV-10）。
     *     VERSION_CONFLICT、INVALID_INPUT（重叠/非法时区/日期）。
     */
    put: operations["api13"];
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/model-consents": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * 公共授权
     * @description 公共授权。查询本人授权，过期时 status=expired；不含密钥。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api15"];
    put?: never;
    /**
     * 公共授权
     * @description 公共授权。用户明确授权后创建。ai_learning_v1 需明确同意，courseIds 为空，expiresInSeconds 为 -1，覆盖本人现在和以后的课程，仅限资料处理、测评解析、排程与课程问答及这四项规定的八类数据，长期有效（expiresAt 为 9999-01-01T00:00:00Z）。撤销全局授权时同时撤销上述用途的有效旧授权。单功能长期授权使用对应用途、原表规定的数据类别、空 courseIds 和 -1，覆盖当前及未来课程。指定课程时仍为 1–10 门（非规划仅一门），60–86400 秒。撤销时可传 purpose，仅停用该功能（含旧授权），其余功能继续生效。相同范围复用生效记录。不得通过授权扩大用户本身权限。
     *     INVALID_INPUT、FORBIDDEN。
     */
    post: operations["api14"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/model-consents/{id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    post?: never;
    /**
     * 公共授权
     * @description 公共授权。撤销授权；运行中的 Job 在下次检查点停止，已发出的外部调用无法追回，未发布结果不得入正式数据。重复撤销返回 204。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    delete: operations["api16"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/courses/{courseId}/materials": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-01
     * @description UC-01。资料列表，含 jobId、缺失页；已删除不返回。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api18"];
    put?: never;
    /**
     * UC-01/SC-03/04
     * @description UC-01/SC-03/04。批量上传全部先验证，再为每份文件建一条资料和一个 Job；同一批次任一验证失败则整批拒绝；私有卷写入与 DB 登记采用临时文件+事务失败清理。解析失败是 Job 结果而非上传失败。
     *     FILE_TOO_LARGE、UNSUPPORTED_MEDIA_TYPE、INVALID_PDF、LIMIT_EXCEEDED、MODEL_CONSENT_REQUIRED。
     */
    post: operations["api17"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/materials/{id}/content": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-01/02
     * @description UC-01/02。授权 PDF 二进制预览；支持 Range（206）及 416；Content-Type: application/pdf，Content-Disposition: inline; filename*=UTF-8 编码文件名。无需 JSON 包装。
     *     NOT_FOUND、INVALID_STATE（未保存/删除）。
     */
    get: operations["api19"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/materials/{id}/pages": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-01/02；在线阅读
     * @description UC-01/02；在线阅读。返回发布后逐页文本，用于正文、来源定位；部分失败页 text=null，parsed=false；不返回私有路径。
     *     INVALID_STATE（未 ready）。
     */
    get: operations["api20"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/courses/{courseId}/knowledge-points": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-02
     * @description UC-02。返回课程全部知识点；不强制逐项人工确认。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api21"];
    put?: never;
    /**
     * UC-02
     * @description UC-02。人工新增知识点。来源必须是本人该课程已发布的有效片段。允许无来源的手动复习点。重复的同章同名知识点返回 INVALID_STATE，同幂等键不同内容返回 IDEMPOTENCY_CONFLICT。
     */
    post: operations["api22"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/knowledge-points/{id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    post?: never;
    /**
     * 删除知识点
     * @description 按修订号删除本人知识点、引用关系和掌握度，保留原始资料、测验及已发布计划。版本不一致返回 VERSION_CONFLICT。
     */
    delete: operations["api65"];
    options?: never;
    head?: never;
    /**
     * UC-02
     * @description UC-02。可改 title/chapter/description/included/sourceChunkIds（整量替换引用）。保留来源历史及 origin；若人工修正自动提取点，origin 仍为 generated，变更审计另存；变更仅影响后续生成，不覆盖原测验/计划。
     *     INVALID_SOURCE、VERSION_CONFLICT。
     */
    patch: operations["api23"];
    trace?: never;
  };
  "/api/courses/{courseId}/search": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * P0 SC-01/04 来源定位
     * @description P0 SC-01/04 来源定位。对本人课程已发布且有效的片段进行本地 BM25 和 E5 向量混合检索。返回去重排序后的分页结果，最多可浏览 30 条。
     */
    post: operations["api24"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/sources/{chunkId}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * P0 来源定位
     * @description P0 来源定位。返回真实引用；已失效历史引用仍可查元数据（本人），不可读取删除内容；不存在/他人 404。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api25"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/courses/{courseId}/diagnostic-decision": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    /**
     * Design §7.1/7.3.2；UC-03 支撑
     * @description Design §7.1/7.3.2；UC-03 支撑。仅用户主动选择 deferred、skipped 或 undecided（重开选择）可提交；participating 由测验发布设置，completed 由有效提交设置；跳过和暂缓不改变掌握或必做完成率、不阻塞计划。revision 为课程修订。
     *     VERSION_CONFLICT、INVALID_INPUT。
     */
    put: operations["api26"];
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/courses/{courseId}/assessments": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-03/18；历史入口
     * @description UC-03/18；历史入口。列表只返回摘要，不含答案；含 ready/submitted，不含 deleted。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api28"];
    put?: never;
    /**
     * UC-03/18/SC-01
     * @description UC-03/18/SC-01。kind diagnostic/retest；knowledgePointIds 省略或 [] 表示当前范围内全部可出题点；明确列表中的任何无有效证据/不在范围点都拒绝。questionCount 默认10，1–20；生成恰好请求数量，不足则 Job failed，不发布残缺试卷。
     *     INSUFFICIENT_EVIDENCE、INVALID_INPUT、MODEL_CONSENT_REQUIRED。
     */
    post: operations["api27"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/assessments/{assessmentId}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-03/18
     * @description UC-03/18。交卷前仅题干、选项及主要知识点；任何未交卷响应、Job 或概览均不得泄漏参考答案和解释。已交卷状态也使用该 DTO，答案单独由 results 提供。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api29"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/assessments/{assessmentId}/submissions": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * UC-03/18
     * @description UC-03/18。必须对所有题目各提交一个合法选项，不重复、不遗漏；评分与掌握更新同一事务；每份测验仅一个有效提交。重复相同答卷返回原 submissionId 与当前重算结果（HTTP 200）；不同答卷拒绝。
     *     INVALID_ANSWERS、INVALID_STATE（已提交不同答案/已删除）。
     */
    post: operations["api30"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/assessments/{assessmentId}/results": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-03/18
     * @description UC-03/18。交卷后取得当前重算结果；未交卷不得访问参考答案。
     *     INVALID_STATE（未交卷）。
     */
    get: operations["api31"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/assessments/{assessmentId}/questions/{questionId}/feedback": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * UC-22
     * @description UC-22。已交卷学生报告问题题；一次反馈将题标 pending_review，排除评分并重算所有受影响指标；重复反馈不重复计算；原答案保留。
     *     INVALID_STATE（未交卷/问题题已反馈且不同请求）。
     */
    post: operations["api32"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/courses/{courseId}/mastery": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-14
     * @description UC-14。按知识点返回测验指标、自评及规划依据；无有效题时 measuredScore=null、sampleCount=0、measuredAt=null；如无自评则 planningBasis=unknown、planningScore=null。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api33"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/knowledge-points/{id}/self-assessment": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    /**
     * UC-14
     * @description UC-14。revision 为掌握记录修订；首次无记录时=0。score 0–100，允许 null 清除自评；不改测验事实。
     *     VERSION_CONFLICT。
     */
    put: operations["api34"];
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/jobs": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * 公共 Job
     * @description 公共 Job。查询本人 Job，便于页面恢复轮询；默认全部状态。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api35"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/jobs/{jobId}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * 公共 Job
     * @description 公共 Job。返回完整状态。非终态 result=null、error=null；failed/cancelled result=null 且 error 非 null；succeeded error=null 且 result 为类型化引用，见后文。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api36"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/jobs/{jobId}/retry": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * UC-01/03/04/05 支撑
     * @description UC-01/03/04/05 支撑。只允许 failed 且 canRetry=true；同一个 Job ID，attempt 已用次数不重置，保留安全检查点；若次数用尽、预算耗尽、授权或输入已变化，须修复原因后创建新意图（资料用 reprocess）。
     *     INVALID_STATE、MODEL_CONSENT_REQUIRED、VERSION_CONFLICT。
     */
    post: operations["api37"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/jobs/{jobId}/cancel": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * UC-01/03/04/05 支撑
     * @description UC-01/03/04/05 支撑。pending 在事务中直接 cancelled；running 设置 cancelRequested=true，等待安全检查点；已成功不得撤回正式结果。返回最新 Job，终态 cancelled 后停止轮询。
     *     JOB_ALREADY_FINISHED（已成功/失败）。
     */
    post: operations["api38"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/materials/{id}/reprocess": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * UC-01 支撑
     * @description UC-01 支撑。资料已保存但 Job 失败或取消且不能继续时重新处理；仅 failed 状态或已取消的未发布资料；创建新 Job，保留文件 ID，递增资料 revision。成功的 ready 文件不使用此接口，先删后传是新意图。
     *     INVALID_STATE、VERSION_CONFLICT、MODEL_CONSENT_REQUIRED。
     */
    post: operations["api39"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/plan-drafts": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-04/05/16；恢复草案
     * @description UC-04/05/16；恢复草案。本人草案摘要列表，前端可在页面重开后恢复。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api42"];
    put?: never;
    /**
     * UC-04/05/16
     * @description UC-04/05/16。initial/replan 异步 202；manual_adjustment 同步 201。initial 仅当前计划为空时使用；已有计划使用 replan，basePlanVersionId 必须为当前版本。courseIds 1–10、去重；replan 必须覆盖当前计划全部仍有效且未完成的必需工作，新增课程可加入，明确删除课程/缩小复习范围需先保存对应业务变更。manual_adjustment 仅复制当前安排并修改草案，不调用模型、不需授权。
     *     VERSION_CONFLICT、INVALID_INPUT（空范围、过期考试、未配置时间）、MODEL_CONSENT_REQUIRED。
     */
    post: operations["api40"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/plan-drafts/{id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-04/05/16
     * @description UC-04/05/16。读取候选的完整快照。canConfirm 由 status=draft、stale=false、硬约束通过且无未覆盖必需任务共同决定；stale 在查询时依据最新输入和 base 计算。草案和历史不进入当前日历。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api41"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    /**
     * UC-04/05/16
     * @description UC-04/05/16。同步重新排程，不调用模型。revision 必填；taskEdits 为非空数组，taskKey 唯一；每项可改 estimatedMinutes、priority、fixedStartAt（null 清除固定时间），未传字段不变。只允许未完成工作，预计时长为新的剩余工作量；固定时刻按硬约束校验，不合法时返回不可确认草案并列出冲突。依赖、范围、考试日期不得在该接口隐式修改；候选已过期需新生成。
     *     STALE_DRAFT、VERSION_CONFLICT、INVALID_INPUT。
     */
    patch: operations["api43"];
    trace?: never;
  };
  "/api/plan-drafts/{id}/confirm": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * UC-04/05/16
     * @description UC-04/05/16。显式用户确认。服务端锁定规划状态，复核 revision/inputRevision/base、来源、进度与全部硬约束，确保无必需任务遗漏；版本、任务快照、确认记录、current 指针、输入修订原子提交。返回新版本。不能直接 POST 正式任务。
     *     STALE_DRAFT、VERSION_CONFLICT、SCHEDULE_CONFLICT、INVALID_STATE；事务失败不覆盖旧版本。
     */
    post: operations["api44"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/plan-drafts/{id}/reject": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * UC-04/05
     * @description UC-04/05。只可拒绝 draft；不改变日历；已过期草案也可拒绝。
     *     VERSION_CONFLICT、INVALID_STATE。
     */
    post: operations["api45"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/plans/current": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-15
     * @description UC-15。返回当前版本，无计划时返回 {"plan":null}，HTTP 200；以最新考试、来源和时段计算每项 executionState/Reasons；当前版本仍保留已失效和已完成记录。仅 valid 且未完成任务可执行。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api46"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/plans/versions": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-15
     * @description UC-15。版本摘要列表；只读、不产生任务。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api47"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/plans/versions/{id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-15
     * @description UC-15。历史版本返回确认时安排及当时保存的进度快照，不与当前版本的实时进度混用；已删除课程的敏感正文不可回显，只保留必要历史元数据及失效标记。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api48"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    /**
     * 自定义命名计划版本
     * @description 修改本人已保存或当前执行计划版本的自定义名称，不影响排程与完成进度。
     */
    patch: operations["api67"];
    trace?: never;
  };
  "/api/plans/versions/{id}/activate": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * 切换已有命名计划为当前执行方案
     * @description 将本人已保存的指定计划版本直接切换为当前 active 方案（原 active 方案变为 superseded），不新建重复版本，完整保留原方案的任务完成状态与专属对话记录；即使该方案任务已全部完成也可直接切换。
     */
    post: operations["api68"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/plans/chat-route": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * 规划助手意图分流与课表数据问答
     * @description 使用轻量模型（失败或未授权时自动降级为确定性规则）判断用户在规划对话框中的意图：排程规划（plan）、查询当前计划与课件覆盖事实（plan_inspect）、课程知识问答（course_question）或普通寒暄（chitchat）。查询类意图直接返回基于真实数据库统计的答复。
     */
    post: operations["api69"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/plans/chat-messages": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * 读取方案专属对话历史
     * @description 按当前账号与计划版本（planVersionId 缺省时为未发布工作区）读取持久化保存的规划助手对话记录；跨用户或不存在的 planVersionId 返回 404。
     */
    get: operations["api70"];
    put?: never;
    /**
     * 保存单条方案对话消息
     * @description 将规划对话框中的用户或助手消息持久化到 PostgreSQL（按账号与 planVersionId 或未发布工作区隔离，同 clientTurnId 幂等更新）。
     */
    post: operations["api71"];
    /**
     * 清空当前方案或工作区对话历史
     * @description 仅删除当前账号下指定 planVersionId（缺省为未发布工作区）的规划对话记录，不影响其他方案。
     */
    delete: operations["api72"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/plans/current/tasks/{taskKey}/progress": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    /**
     * UC-17
     * @description UC-17。planVersionId 为所见当前版本，progressRevision 为该任务修订。not_started 时 remainingMinutes=estimatedMinutes；in_progress 为正整数（允许用户修正剩余工作，不限于原预计时长，最大1440）；completed 时必须0。当前版本内完成的任务可显式撤销，须按 undoCompletion 返回的状态和剩余时长恢复，历史版本结转的完成记录只读；仅逾期或时段冲突的任务可继续学习与补记，来源、考试和依赖等冲突需先处理。更新后仅提示重规划。
     *     VERSION_CONFLICT、INVALID_STATE、INVALID_INPUT。
     */
    patch: operations["api49"];
    trace?: never;
  };
  "/api/progress": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-19
     * @description UC-19。每门课独立展示必做任务完成率、时间与测验/自评，不将未测评记0。completionPercent=completedRequiredTaskCount/requiredTaskCount×100，无必做任务为 null；scheduledMinutes 为当前版本预计分钟合计；completedTaskMinutes 为已完成任务的原计划时长（不是实测学习时长）；remainingMinutes 为未完成任务剩余时长合计，包括待调整项；meanMeasuredScore 与 meanSelfAssessment 分开按有记录知识点等权平均。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api50"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/courses/{courseId}/questions": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * UC-20 · P1
     * @description UC-20 · P1。每次独立问答；需 course_question 授权；无资料仍允许明确标注通用概念解释，不可猜测教师/考试范围等课程特定事实。
     *     MODEL_CONSENT_REQUIRED、INVALID_INPUT。
     */
    post: operations["api51"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/course-questions/{id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-20 · P1
     * @description UC-20 · P1。返回成功问答结果；课程依据与通用解释分块，课程特定事实无依据仅 limitations；通用解释 sources 必须 []。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api52"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/courses/{courseId}/delete-preview": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-11/21
     * @description UC-11/21。返回当前删除影响。knowledgePoints 统计受影响（可能失效）知识点；assessments/submissions 统计将被删除的记录，不将仅受来源影响的历史测验计作删除。
     *     当前支持课程自身的预览和签名凭据；关联数据统计随各模块持久化接入。适用第 2 节通用错误。
     */
    get: operations["api53"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/materials/{id}/delete-preview": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-11/21
     * @description UC-11/21。返回当前删除影响。knowledgePoints 统计受影响（可能失效）知识点；assessments/submissions 统计将被删除的记录，不将仅受来源影响的历史测验计作删除。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api55"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/materials/{id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    post?: never;
    /**
     * UC-11/21
     * @description UC-11/21。删除资料、可检索正文及失去全部有效来源的关联自动知识点；共享和手动知识点保留并解除本资料引用，无有效来源的点不得新出题，依赖全部失效的任务 unavailable；已提交测验保留当时答卷与失效引用。
     *     DELETE_PREVIEW_STALE、VERSION_CONFLICT、INVALID_STATE。
     */
    delete: operations["api56"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/assessments/{assessmentId}/submissions/{id}/delete-preview": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * UC-11/21
     * @description UC-11/21。返回当前删除影响。knowledgePoints 统计受影响（可能失效）知识点；assessments/submissions 统计将被删除的记录，不将仅受来源影响的历史测验计作删除。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api57"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/assessments/{assessmentId}/submissions/{id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    post?: never;
    /**
     * UC-11/21
     * @description UC-11/21。删除指定已提交答卷及其关联结果，测验转 deleted（不可再交卷）；重算最近有效测验，保留自评，提示计划影响。
     *     DELETE_PREVIEW_STALE、VERSION_CONFLICT、INVALID_STATE。
     */
    delete: operations["api58"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/assessments/{assessmentId}/retakes": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * UC-03/18
     * @description 从已交卷的试卷复制有效题目，返回独立测验。无可用题目时返回 INVALID_STATE。
     */
    post: operations["api66"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/preferences": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Design §7.4 · 扩展
     * @description Design §7.4 · 扩展。读取服务端偏好；未配置返回如下默认值 revision=0。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api59"];
    /**
     * Design §7.4 · 扩展
     * @description Design §7.4 · 扩展。整量保存；learningMode focus/fragment/sprint；autoSprintDays 0–30（0=关闭自动切换），preferredTaskMinutes 15–120，theme light/dark/system，fontSize 12–24（px）。学习模式切换不覆盖主题；不直接影响当前计划。
     *     VERSION_CONFLICT。
     */
    put: operations["api60"];
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/materials/{id}/notes": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Design §7.3.5 · 扩展
     * @description Design §7.3.5 · 扩展。本人笔记列表，资料删除时不再访问。
     *     无额外业务错误；适用第 2 节通用错误。
     */
    get: operations["api61"];
    put?: never;
    /**
     * Design §7.3.5 · 扩展
     * @description Design §7.3.5 · 扩展。page 为真实页，quote 可为空，非空时须匹配页文本，标注为页面归一化坐标，text 1–2000。
     *     INVALID_SOURCE。
     */
    post: operations["api62"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/notes/{id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    post?: never;
    /**
     * Design §7.3.5 · 扩展
     * @description Design §7.3.5 · 扩展。删除单条笔记，不涉及计划；前端确认后传修订号。
     *     VERSION_CONFLICT。
     */
    delete: operations["api64"];
    options?: never;
    head?: never;
    /**
     * Design §7.3.5 · 扩展
     * @description Design §7.3.5 · 扩展。仅可修改 text。
     *     VERSION_CONFLICT。
     */
    patch: operations["api63"];
    trace?: never;
  };
}
export type webhooks = Record<string, never>;
export interface components {
  schemas: {
    Identifier: string;
    Revision: number;
    InitialRevision: number;
    IdempotencyKey: string;
    /** Format: date-time */
    Timestamp: string;
    /** Format: date-time */
    MinuteTimestamp: string;
    /** Format: date */
    LocalDate: string;
    /**
     * Format: iana-timezone
     * @default Asia/Shanghai
     */
    Timezone: string;
    Score: number;
    Priority: number;
    Minutes: number;
    DailyMinutes: number;
    ShortText: string;
    DescriptionText: string;
    ReasonText: string;
    QuestionText: string;
    Username: string;
    Password: string;
    Nickname: string;
    OptionText: string;
    /** @enum {string} */
    OptionId: "A" | "B" | "C" | "D";
    /** @enum {string} */
    DiagnosticDecision:
      | "undecided"
      | "deferred"
      | "skipped"
      | "participating"
      | "completed";
    /** @enum {string} */
    AssessmentKind: "diagnostic" | "retest";
    /** @enum {string} */
    AssessmentStatus: "ready" | "submitted" | "deleted";
    /** @enum {string} */
    MaterialStatus: "pending" | "processing" | "ready" | "failed" | "deleted";
    /** @enum {string} */
    KnowledgeOrigin: "generated" | "manual";
    /** @enum {string} */
    QuestionValidity: "valid" | "pending_review" | "invalid";
    /** @enum {string} */
    PlanningBasis: "self_assessment" | "measurement" | "unknown";
    /** @enum {string} */
    PlanMode: "initial" | "replan" | "manual_adjustment";
    /** @enum {string} */
    PlanDraftStatus: "draft" | "confirmed" | "rejected";
    /** @enum {string} */
    Feasibility: "feasible" | "not_found" | "proven_insufficient";
    /** @enum {string} */
    PlanVersionStatus: "active" | "superseded";
    /** @enum {string} */
    TaskStatus: "not_started" | "in_progress" | "completed";
    /** @enum {string} */
    ExecutionState: "valid" | "needs_adjustment" | "unavailable";
    /** @enum {string} */
    TaskKind: "review" | "practice" | "optional_diagnostic";
    /** @enum {string} */
    ConsentPurpose:
      | "material_processing"
      | "assessment_generation"
      | "plan_generation"
      | "course_question"
      | "ai_learning_v1";
    /** @enum {string} */
    ConsentStatus: "active" | "revoked" | "expired";
    /** @enum {string} */
    DataCategory:
      | "course_text"
      | "source_metadata"
      | "knowledge_summary"
      | "mastery_summary"
      | "exam_schedule"
      | "availability"
      | "task_progress"
      | "user_question";
    /** @enum {string} */
    JobKind:
      | "material_processing"
      | "assessment_generation"
      | "plan_generation"
      | "replan"
      | "course_question";
    /** @enum {string} */
    JobStatus: "pending" | "running" | "succeeded" | "failed" | "cancelled";
    /** @enum {string} */
    JobStage:
      | "validate"
      | "parse_pages"
      | "chunk_embed"
      | "extract_knowledge"
      | "validate_sources"
      | "publish"
      | "load_scope"
      | "retrieve"
      | "generate_questions"
      | "validate_questions"
      | "load_snapshot"
      | "generate_tasks"
      | "validate_tasks"
      | "schedule"
      | "save_draft"
      | "generate_answer";
    /** @enum {string} */
    HttpErrorCode:
      | "BAD_REQUEST"
      | "INVALID_PDF"
      | "UNAUTHENTICATED"
      | "INVALID_CREDENTIALS"
      | "FORBIDDEN"
      | "CSRF_INVALID"
      | "MODEL_CONSENT_REQUIRED"
      | "MODEL_CONSENT_REVOKED"
      | "NOT_FOUND"
      | "USERNAME_TAKEN"
      | "VERSION_CONFLICT"
      | "STALE_DRAFT"
      | "IDEMPOTENCY_CONFLICT"
      | "INVALID_STATE"
      | "DELETE_PREVIEW_STALE"
      | "SCHEDULE_CONFLICT"
      | "JOB_ALREADY_FINISHED"
      | "FILE_TOO_LARGE"
      | "UNSUPPORTED_MEDIA_TYPE"
      | "INVALID_INPUT"
      | "LIMIT_EXCEEDED"
      | "INVALID_SOURCE"
      | "INSUFFICIENT_EVIDENCE"
      | "INVALID_ANSWERS"
      | "DEPENDENCY_CYCLE"
      | "RATE_LIMITED"
      | "INTERNAL_ERROR"
      | "SERVICE_UNAVAILABLE";
    /** @enum {string} */
    JobErrorCode:
      | "MODEL_TIMEOUT"
      | "MODEL_UNAVAILABLE"
      | "MODEL_OUTPUT_INVALID"
      | "BUDGET_EXCEEDED"
      | "INSUFFICIENT_EVIDENCE"
      | "INVALID_SOURCE"
      | "PDF_PARSE_FAILED"
      | "EMBEDDING_FAILED"
      | "INPUT_CHANGED"
      | "MODEL_CONSENT_REQUIRED"
      | "MODEL_CONSENT_REVOKED"
      | "JOB_CANCELLED"
      | "INTERNAL_ERROR";
    /** @enum {string} */
    UnscheduledReason:
      | "SOURCE_UNAVAILABLE"
      | "COURSE_UNAVAILABLE"
      | "DEPENDENCY_UNSCHEDULED"
      | "FIXED_SLOT_CONFLICT"
      | "NO_CONTIGUOUS_SLOT"
      | "NO_TIME_BEFORE_EXAM"
      | "DAILY_LIMIT_REACHED";
    /** @enum {string} */
    ViolationCode:
      | "UNKNOWN_TASK"
      | "DUPLICATE_TASK"
      | "MISSING_REQUIRED_TASK"
      | "INVALID_DURATION"
      | "BEFORE_START"
      | "OUTSIDE_AVAILABILITY"
      | "TASK_OVERLAP"
      | "BUSY_OVERLAP"
      | "DAILY_LIMIT_EXCEEDED"
      | "EXAM_DEADLINE"
      | "DEPENDENCY_UNMET"
      | "FIXED_SLOT_CONFLICT"
      | "BLOCKED_TASK";
    JsonValue: JsonValue;
    JsonDetails: {
      [key: string]: components["schemas"]["JsonValue"];
    };
    ErrorDetail: {
      code: components["schemas"]["HttpErrorCode"];
      message: components["schemas"]["ReasonText"];
      details: components["schemas"]["JsonDetails"];
      retryable: boolean;
      requestId: components["schemas"]["Identifier"];
    } & {
      [key: string]: unknown;
    };
    ErrorResponse: {
      error: components["schemas"]["ErrorDetail"];
    } & {
      [key: string]: unknown;
    };
    JobExecutionError: {
      code: components["schemas"]["JobErrorCode"];
      message: components["schemas"]["ReasonText"];
      details: components["schemas"]["JsonDetails"];
      retryable: boolean;
      requestId: components["schemas"]["Identifier"];
    } & {
      [key: string]: unknown;
    };
    User: {
      id: components["schemas"]["Identifier"];
      username: components["schemas"]["Username"];
      nickname: components["schemas"]["Nickname"];
      revision: components["schemas"]["Revision"];
    } & {
      [key: string]: unknown;
    };
    RegisterRequest: {
      username: components["schemas"]["Username"];
      password: components["schemas"]["Password"];
      confirmPassword: components["schemas"]["Password"];
      nickname: components["schemas"]["Nickname"];
    };
    LoginRequest: {
      username: components["schemas"]["Username"];
      password: components["schemas"]["Password"];
    };
    LoginResponse: {
      user: components["schemas"]["User"];
      csrfToken: string;
      /** @constant */
      idleTimeoutSeconds: 1800;
      /** @constant */
      absoluteTimeoutSeconds: 86400;
    } & {
      [key: string]: unknown;
    };
    CurrentUserResponse: {
      user: components["schemas"]["User"];
      csrfToken: string;
    } & {
      [key: string]: unknown;
    };
    UserPatchRequest: {
      revision: components["schemas"]["Revision"];
      nickname?: components["schemas"]["Nickname"];
    };
    PasswordChangeRequest: {
      currentPassword: components["schemas"]["Password"];
      newPassword: components["schemas"]["Password"];
      confirmPassword: components["schemas"]["Password"];
    };
    Course: {
      id: components["schemas"]["Identifier"];
      name: components["schemas"]["ShortText"];
      description: components["schemas"]["DescriptionText"];
      examAt: components["schemas"]["MinuteTimestamp"] | null;
      priority: components["schemas"]["Priority"];
      revision: components["schemas"]["Revision"];
      diagnosticDecision: components["schemas"]["DiagnosticDecision"];
    } & {
      [key: string]: unknown;
    };
    CourseList: {
      items: components["schemas"]["Course"][];
      total: number;
    } & {
      [key: string]: unknown;
    };
    CourseCreateRequest: {
      name: components["schemas"]["ShortText"];
      /** @default  */
      description: components["schemas"]["DescriptionText"];
      examAt: components["schemas"]["MinuteTimestamp"] | null;
      /** @default 3 */
      priority: components["schemas"]["Priority"];
      idempotencyKey: components["schemas"]["IdempotencyKey"];
    };
    CoursePatchRequest: {
      revision: components["schemas"]["Revision"];
      name?: components["schemas"]["ShortText"];
      description?: components["schemas"]["DescriptionText"];
      examAt?: components["schemas"]["MinuteTimestamp"] | null;
      priority?: components["schemas"]["Priority"];
      includedKnowledgePointIds?: components["schemas"]["Identifier"][];
    };
    PlanImpact: {
      reviewSuggested: boolean;
      affectedTaskKeys: components["schemas"]["Identifier"][];
      reasons: components["schemas"]["ReasonText"][];
    } & {
      [key: string]: unknown;
    };
    CourseMutationResponse: {
      course: components["schemas"]["Course"];
      inputRevision: components["schemas"]["Revision"];
      planImpact: components["schemas"]["PlanImpact"];
    } & {
      [key: string]: unknown;
    };
    TimeSlot: {
      start: string;
      end: string;
    };
    WeeklySlot: {
      weekday: number;
      start: string;
      end: string;
    };
    DateOverride: {
      date: components["schemas"]["LocalDate"];
      slots: components["schemas"]["TimeSlot"][];
      dailyLimitMinutes?: components["schemas"]["DailyMinutes"] | null;
    };
    Availability: {
      revision: components["schemas"]["InitialRevision"];
      timezone: components["schemas"]["Timezone"];
      planningStartAt: components["schemas"]["MinuteTimestamp"] | null;
      dailyLimitMinutes: components["schemas"]["DailyMinutes"];
      weeklySlots: components["schemas"]["WeeklySlot"][];
      dateOverrides: components["schemas"]["DateOverride"][];
    } & {
      [key: string]: unknown;
    };
    AvailabilityPutRequest: {
      revision: components["schemas"]["InitialRevision"];
      timezone: components["schemas"]["Timezone"];
      planningStartAt: components["schemas"]["MinuteTimestamp"];
      dailyLimitMinutes: components["schemas"]["DailyMinutes"];
      weeklySlots: components["schemas"]["WeeklySlot"][];
      dateOverrides: components["schemas"]["DateOverride"][];
    };
    AvailabilityMutationResponse: {
      availability: components["schemas"]["Availability"];
      inputRevision: components["schemas"]["Revision"];
      planImpact: components["schemas"]["PlanImpact"];
    } & {
      [key: string]: unknown;
    };
    ConsentCreateRequest: {
      purpose: components["schemas"]["ConsentPurpose"];
      courseIds: components["schemas"]["Identifier"][];
      dataCategories: components["schemas"]["DataCategory"][];
      /** @default 86400 */
      expiresInSeconds: -1 | number;
      idempotencyKey: components["schemas"]["IdempotencyKey"];
    } & (unknown & unknown & unknown & unknown);
    ModelConsent: ({
      id: components["schemas"]["Identifier"];
      purpose: components["schemas"]["ConsentPurpose"];
      courseIds: components["schemas"]["Identifier"][];
      dataCategories: components["schemas"]["DataCategory"][];
      status: components["schemas"]["ConsentStatus"];
      createdAt: components["schemas"]["Timestamp"];
      expiresAt: components["schemas"]["Timestamp"];
    } & {
      [key: string]: unknown;
    }) &
      (unknown & unknown & unknown & unknown);
    ConsentList: {
      items: components["schemas"]["ModelConsent"][];
      total: number;
    } & {
      [key: string]: unknown;
    };
    SourceRef: {
      chunkId: components["schemas"]["Identifier"];
      materialId: components["schemas"]["Identifier"];
      fileName: string;
      page: number;
      valid: boolean;
    } & {
      [key: string]: unknown;
    };
    Material: {
      id: components["schemas"]["Identifier"];
      courseId: components["schemas"]["Identifier"];
      fileName: string;
      sizeBytes: number;
      pageCount: number;
      status: components["schemas"]["MaterialStatus"];
      unparsedPages: number[];
      revision: components["schemas"]["Revision"];
      jobId: components["schemas"]["Identifier"];
      createdAt: components["schemas"]["Timestamp"];
    } & {
      [key: string]: unknown;
    };
    MaterialList: {
      items: components["schemas"]["Material"][];
      total: number;
    } & {
      [key: string]: unknown;
    };
    MaterialUploadRequest: {
      files: string[];
      consentId: components["schemas"]["Identifier"];
      idempotencyKey: components["schemas"]["IdempotencyKey"];
    };
    JobReceipt: {
      jobId: components["schemas"]["Identifier"];
      /** @constant */
      status: "pending";
      resourceId: components["schemas"]["Identifier"] | null;
    } & {
      [key: string]: unknown;
    };
    UploadReceipt: {
      jobs: components["schemas"]["JobReceipt"][];
    } & {
      [key: string]: unknown;
    };
    MaterialPage: {
      page: number;
      text: string | null;
      parsed: boolean;
    } & {
      [key: string]: unknown;
    };
    MaterialPagesResponse: {
      materialId: components["schemas"]["Identifier"];
      pages: components["schemas"]["MaterialPage"][];
      totalPages: number;
    } & {
      [key: string]: unknown;
    };
    KnowledgePoint: {
      id: components["schemas"]["Identifier"];
      courseId: components["schemas"]["Identifier"];
      title: components["schemas"]["ShortText"];
      chapter: components["schemas"]["ShortText"];
      description: components["schemas"]["DescriptionText"];
      included: boolean;
      origin: components["schemas"]["KnowledgeOrigin"];
      sources: components["schemas"]["SourceRef"][];
      eligibleForAssessment: boolean;
      revision: components["schemas"]["Revision"];
    } & {
      [key: string]: unknown;
    };
    KnowledgePointList: {
      items: components["schemas"]["KnowledgePoint"][];
      total: number;
    } & {
      [key: string]: unknown;
    };
    KnowledgeCreateRequest: {
      title: components["schemas"]["ShortText"];
      /** @default 未分类 */
      chapter: components["schemas"]["ShortText"];
      /** @default  */
      description: components["schemas"]["DescriptionText"];
      /** @default true */
      included: boolean;
      /** @default [] */
      sourceChunkIds: components["schemas"]["Identifier"][];
      idempotencyKey: components["schemas"]["IdempotencyKey"];
    };
    KnowledgePatchRequest: {
      revision: components["schemas"]["Revision"];
      title?: components["schemas"]["ShortText"];
      chapter?: components["schemas"]["ShortText"];
      description?: components["schemas"]["DescriptionText"];
      included?: boolean;
      sourceChunkIds?: components["schemas"]["Identifier"][];
    };
    KnowledgeMutationResponse: {
      knowledgePoint: components["schemas"]["KnowledgePoint"];
      inputRevision: components["schemas"]["Revision"];
      planImpact: components["schemas"]["PlanImpact"];
    } & {
      [key: string]: unknown;
    };
    SearchRequest: {
      query: components["schemas"]["QuestionText"];
      /**
       * @description 每页最多返回的片段数。
       * @default 5
       */
      limit: number;
      /**
       * @description 当前页在排序后的结果中的起始位置。
       * @default 0
       */
      offset: number;
    };
    SearchHit: {
      chunkId: components["schemas"]["Identifier"];
      text: string;
      /** @description 归一化的 RRF 融合分数。 */
      score: number;
      source: components["schemas"]["SourceRef"];
    } & {
      [key: string]: unknown;
    };
    SearchResponse: {
      items: components["schemas"]["SearchHit"][];
      /** @description 应用可浏览上限后、分页前的命中数。 */
      total: number;
    } & {
      [key: string]: unknown;
    };
    DiagnosticDecisionRequest: {
      revision: components["schemas"]["Revision"];
      /** @enum {string} */
      decision: "deferred" | "skipped" | "undecided";
    };
    DiagnosticDecisionResponse: {
      courseId: components["schemas"]["Identifier"];
      diagnosticDecision: components["schemas"]["DiagnosticDecision"];
      revision: components["schemas"]["Revision"];
    } & {
      [key: string]: unknown;
    };
    AssessmentCreateRequest: {
      kind: components["schemas"]["AssessmentKind"];
      /** @default [] */
      knowledgePointIds: components["schemas"]["Identifier"][];
      /** @default 10 */
      questionCount: number;
      consentId: components["schemas"]["Identifier"];
      idempotencyKey: components["schemas"]["IdempotencyKey"];
    };
    AssessmentSummary: {
      id: components["schemas"]["Identifier"];
      courseId: components["schemas"]["Identifier"];
      kind: components["schemas"]["AssessmentKind"];
      status: components["schemas"]["AssessmentStatus"];
      questionCount: number;
      createdAt: components["schemas"]["Timestamp"];
      submissionId: components["schemas"]["Identifier"] | null;
    } & {
      [key: string]: unknown;
    };
    AssessmentList: {
      items: components["schemas"]["AssessmentSummary"][];
      total: number;
    } & {
      [key: string]: unknown;
    };
    PublicOption: {
      id: components["schemas"]["OptionId"];
      text: components["schemas"]["OptionText"];
    } & {
      [key: string]: unknown;
    };
    PublicQuestion: {
      id: components["schemas"]["Identifier"];
      knowledgePointId: components["schemas"]["Identifier"];
      stem: components["schemas"]["QuestionText"];
      options: components["schemas"]["PublicOption"][];
    } & {
      [key: string]: unknown;
    };
    Assessment: {
      id: components["schemas"]["Identifier"];
      courseId: components["schemas"]["Identifier"];
      kind: components["schemas"]["AssessmentKind"];
      status: components["schemas"]["AssessmentStatus"];
      questionCount: number;
      createdAt: components["schemas"]["Timestamp"];
      submissionId: components["schemas"]["Identifier"] | null;
      questions: components["schemas"]["PublicQuestion"][];
    } & {
      [key: string]: unknown;
    };
    Answer: {
      questionId: components["schemas"]["Identifier"];
      optionId: components["schemas"]["OptionId"];
    };
    SubmissionRequest: {
      answers: components["schemas"]["Answer"][];
      idempotencyKey: components["schemas"]["IdempotencyKey"];
    };
    Mastery: {
      knowledgePointId: components["schemas"]["Identifier"];
      measuredScore: components["schemas"]["Score"] | null;
      sampleCount: number;
      measuredAt: components["schemas"]["Timestamp"] | null;
      selfAssessment: components["schemas"]["Score"] | null;
      selfAssessedAt: components["schemas"]["Timestamp"] | null;
      planningBasis: components["schemas"]["PlanningBasis"];
      planningScore: components["schemas"]["Score"] | null;
      revision: components["schemas"]["Revision"];
    } & {
      [key: string]: unknown;
    };
    QuestionResult: ({
      questionId: components["schemas"]["Identifier"];
      knowledgePointId: components["schemas"]["Identifier"];
      selectedOptionId: components["schemas"]["OptionId"];
      correctOptionId: components["schemas"]["OptionId"];
      isCorrect: boolean | null;
      validity: components["schemas"]["QuestionValidity"];
      explanation: components["schemas"]["ReasonText"];
      sources: components["schemas"]["SourceRef"][];
    } & {
      [key: string]: unknown;
    }) &
      unknown;
    AssessmentResult: {
      assessmentId: components["schemas"]["Identifier"];
      submissionId: components["schemas"]["Identifier"];
      score: components["schemas"]["Score"] | null;
      validQuestionCount: number;
      correctCount: number;
      submittedAt: components["schemas"]["Timestamp"];
      masteryUpdates: components["schemas"]["Mastery"][];
      planImpact: components["schemas"]["PlanImpact"];
      questionResults: components["schemas"]["QuestionResult"][];
    } & {
      [key: string]: unknown;
    };
    QuestionFeedbackRequest: {
      reason: components["schemas"]["ReasonText"];
      idempotencyKey: components["schemas"]["IdempotencyKey"];
    };
    QuestionFeedbackResponse: {
      feedbackId: components["schemas"]["Identifier"];
      questionId: components["schemas"]["Identifier"];
      validity: components["schemas"]["QuestionValidity"];
      result: components["schemas"]["AssessmentResult"];
    } & {
      [key: string]: unknown;
    };
    MasteryList: {
      items: components["schemas"]["Mastery"][];
      total: number;
    } & {
      [key: string]: unknown;
    };
    SelfAssessmentRequest: {
      revision: components["schemas"]["InitialRevision"];
      score: components["schemas"]["Score"] | null;
    };
    MasteryMutationResponse: {
      mastery: components["schemas"]["Mastery"];
      inputRevision: components["schemas"]["Revision"];
      planImpact: components["schemas"]["PlanImpact"];
    } & {
      [key: string]: unknown;
    };
    MaterialJobResult: {
      /**
       * @description discriminator enum property added by openapi-typescript
       * @enum {string}
       */
      type: "material";
      materialId: components["schemas"]["Identifier"];
      unparsedPages: number[];
    } & {
      [key: string]: unknown;
    };
    AssessmentJobResult: {
      /**
       * @description discriminator enum property added by openapi-typescript
       * @enum {string}
       */
      type: "assessment";
      assessmentId: components["schemas"]["Identifier"];
    } & {
      [key: string]: unknown;
    };
    PlanDraftJobResult: {
      /**
       * @description discriminator enum property added by openapi-typescript
       * @enum {string}
       */
      type: "plan_draft";
      draftId: components["schemas"]["Identifier"];
      revision: components["schemas"]["Revision"];
    } & {
      [key: string]: unknown;
    };
    QuestionJobResult: {
      /**
       * @description discriminator enum property added by openapi-typescript
       * @enum {string}
       */
      type: "course_question";
      questionId: components["schemas"]["Identifier"];
    } & {
      [key: string]: unknown;
    };
    JobResult:
      | components["schemas"]["MaterialJobResult"]
      | components["schemas"]["AssessmentJobResult"]
      | components["schemas"]["PlanDraftJobResult"]
      | components["schemas"]["QuestionJobResult"];
    PendingJob: {
      jobId: components["schemas"]["Identifier"];
      kind: components["schemas"]["JobKind"];
      /** @enum {string} */
      status: "pending" | "running";
      stage: components["schemas"]["JobStage"];
      attempt: number;
      resourceId: components["schemas"]["Identifier"] | null;
      courseIds: components["schemas"]["Identifier"][];
      result: null;
      error: null;
      createdAt: components["schemas"]["Timestamp"];
      updatedAt: components["schemas"]["Timestamp"];
      cancelRequested: boolean;
      /** @constant */
      canRetry: false;
    } & {
      [key: string]: unknown;
    };
    FailedJob: {
      jobId: components["schemas"]["Identifier"];
      kind: components["schemas"]["JobKind"];
      /** @constant */
      status: "failed";
      stage: components["schemas"]["JobStage"];
      attempt: number;
      resourceId: components["schemas"]["Identifier"] | null;
      courseIds: components["schemas"]["Identifier"][];
      result: null;
      error: components["schemas"]["JobExecutionError"];
      createdAt: components["schemas"]["Timestamp"];
      updatedAt: components["schemas"]["Timestamp"];
      cancelRequested: boolean;
      canRetry: boolean;
    } & {
      [key: string]: unknown;
    };
    CancelledJob: {
      jobId: components["schemas"]["Identifier"];
      kind: components["schemas"]["JobKind"];
      /** @constant */
      status: "cancelled";
      stage: components["schemas"]["JobStage"];
      attempt: number;
      resourceId: components["schemas"]["Identifier"] | null;
      courseIds: components["schemas"]["Identifier"][];
      result: null;
      error: components["schemas"]["JobExecutionError"];
      createdAt: components["schemas"]["Timestamp"];
      updatedAt: components["schemas"]["Timestamp"];
      cancelRequested: boolean;
      /** @constant */
      canRetry: false;
    } & {
      [key: string]: unknown;
    };
    MaterialProcessingSucceededJob: {
      jobId: components["schemas"]["Identifier"];
      /** @constant */
      kind: "material_processing";
      /** @constant */
      status: "succeeded";
      stage: components["schemas"]["JobStage"];
      attempt: number;
      resourceId: components["schemas"]["Identifier"] | null;
      courseIds: components["schemas"]["Identifier"][];
      result: components["schemas"]["MaterialJobResult"];
      error: null;
      createdAt: components["schemas"]["Timestamp"];
      updatedAt: components["schemas"]["Timestamp"];
      cancelRequested: boolean;
      /** @constant */
      canRetry: false;
    } & {
      [key: string]: unknown;
    };
    AssessmentGenerationSucceededJob: {
      jobId: components["schemas"]["Identifier"];
      /** @constant */
      kind: "assessment_generation";
      /** @constant */
      status: "succeeded";
      stage: components["schemas"]["JobStage"];
      attempt: number;
      resourceId: components["schemas"]["Identifier"] | null;
      courseIds: components["schemas"]["Identifier"][];
      result: components["schemas"]["AssessmentJobResult"];
      error: null;
      createdAt: components["schemas"]["Timestamp"];
      updatedAt: components["schemas"]["Timestamp"];
      cancelRequested: boolean;
      /** @constant */
      canRetry: false;
    } & {
      [key: string]: unknown;
    };
    PlanGenerationSucceededJob: {
      jobId: components["schemas"]["Identifier"];
      /** @constant */
      kind: "plan_generation";
      /** @constant */
      status: "succeeded";
      stage: components["schemas"]["JobStage"];
      attempt: number;
      resourceId: components["schemas"]["Identifier"] | null;
      courseIds: components["schemas"]["Identifier"][];
      result: components["schemas"]["PlanDraftJobResult"];
      error: null;
      createdAt: components["schemas"]["Timestamp"];
      updatedAt: components["schemas"]["Timestamp"];
      cancelRequested: boolean;
      /** @constant */
      canRetry: false;
    } & {
      [key: string]: unknown;
    };
    ReplanSucceededJob: {
      jobId: components["schemas"]["Identifier"];
      /** @constant */
      kind: "replan";
      /** @constant */
      status: "succeeded";
      stage: components["schemas"]["JobStage"];
      attempt: number;
      resourceId: components["schemas"]["Identifier"] | null;
      courseIds: components["schemas"]["Identifier"][];
      result: components["schemas"]["PlanDraftJobResult"];
      error: null;
      createdAt: components["schemas"]["Timestamp"];
      updatedAt: components["schemas"]["Timestamp"];
      cancelRequested: boolean;
      /** @constant */
      canRetry: false;
    } & {
      [key: string]: unknown;
    };
    CourseQuestionSucceededJob: {
      jobId: components["schemas"]["Identifier"];
      /** @constant */
      kind: "course_question";
      /** @constant */
      status: "succeeded";
      stage: components["schemas"]["JobStage"];
      attempt: number;
      resourceId: components["schemas"]["Identifier"] | null;
      courseIds: components["schemas"]["Identifier"][];
      result: components["schemas"]["QuestionJobResult"];
      error: null;
      createdAt: components["schemas"]["Timestamp"];
      updatedAt: components["schemas"]["Timestamp"];
      cancelRequested: boolean;
      /** @constant */
      canRetry: false;
    } & {
      [key: string]: unknown;
    };
    Job:
      | components["schemas"]["PendingJob"]
      | components["schemas"]["FailedJob"]
      | components["schemas"]["CancelledJob"]
      | components["schemas"]["MaterialProcessingSucceededJob"]
      | components["schemas"]["AssessmentGenerationSucceededJob"]
      | components["schemas"]["PlanGenerationSucceededJob"]
      | components["schemas"]["ReplanSucceededJob"]
      | components["schemas"]["CourseQuestionSucceededJob"];
    JobList: {
      items: components["schemas"]["Job"][];
      total: number;
    } & {
      [key: string]: unknown;
    };
    IdempotentRequest: {
      idempotencyKey: components["schemas"]["IdempotencyKey"];
    };
    ReprocessRequest: {
      revision: components["schemas"]["Revision"];
      consentId: components["schemas"]["Identifier"];
      idempotencyKey: components["schemas"]["IdempotencyKey"];
    };
    InitialPlanRequest: {
      planName?: components["schemas"]["ShortText"];
      userInstruction?: components["schemas"]["QuestionText"];
      /**
       * @description discriminator enum property added by openapi-typescript
       * @enum {string}
       */
      mode: "initial";
      courseIds: components["schemas"]["Identifier"][];
      basePlanVersionId: null;
      consentId: components["schemas"]["Identifier"];
      idempotencyKey: components["schemas"]["IdempotencyKey"];
    };
    ReplanRequest: {
      planName?: components["schemas"]["ShortText"];
      userInstruction?: components["schemas"]["QuestionText"];
      /** @enum {string} */
      scopeMode?: "continue" | "fresh";
      /**
       * @description discriminator enum property added by openapi-typescript
       * @enum {string}
       */
      mode: "replan";
      courseIds: components["schemas"]["Identifier"][];
      basePlanVersionId: components["schemas"]["Identifier"];
      consentId: components["schemas"]["Identifier"];
      idempotencyKey: components["schemas"]["IdempotencyKey"];
    };
    ManualAdjustmentRequest: {
      planName?: components["schemas"]["ShortText"];
      /** @enum {string} */
      adjustmentScope?: "overdue" | "today" | "insert";
      minutesPerPoint?: number;
      /**
       * @description discriminator enum property added by openapi-typescript
       * @enum {string}
       */
      mode: "manual_adjustment";
      courseIds: components["schemas"]["Identifier"][];
      basePlanVersionId: components["schemas"]["Identifier"];
      consentId: null;
      idempotencyKey: components["schemas"]["IdempotencyKey"];
    };
    PlanCreateRequest:
      | components["schemas"]["InitialPlanRequest"]
      | components["schemas"]["ReplanRequest"]
      | components["schemas"]["ManualAdjustmentRequest"];
    CompletionUndo: {
      /** @enum {string} */
      status: "not_started" | "in_progress";
      remainingMinutes: components["schemas"]["Minutes"];
    };
    StudyTask: {
      taskKey: components["schemas"]["Identifier"];
      courseId: components["schemas"]["Identifier"];
      knowledgePointIds: components["schemas"]["Identifier"][];
      title: components["schemas"]["ShortText"];
      kind: components["schemas"]["TaskKind"];
      required: boolean;
      estimatedMinutes: components["schemas"]["Minutes"];
      priority: components["schemas"]["Priority"];
      reason: components["schemas"]["ReasonText"];
      dependencyTaskKeys: components["schemas"]["Identifier"][];
      sourceRefs: components["schemas"]["SourceRef"][];
      startAt: components["schemas"]["MinuteTimestamp"];
      endAt: components["schemas"]["MinuteTimestamp"];
      status: components["schemas"]["TaskStatus"];
      remainingMinutes: number;
      progressRevision: components["schemas"]["Revision"];
      overdue: boolean;
      undoCompletion?: components["schemas"]["CompletionUndo"];
      executionState: components["schemas"]["ExecutionState"];
      executionReasons: components["schemas"]["ReasonText"][];
      fixedStartAt: components["schemas"]["MinuteTimestamp"] | null;
    } & {
      [key: string]: unknown;
    };
    UnscheduledStudyTask: {
      taskKey: components["schemas"]["Identifier"];
      courseId: components["schemas"]["Identifier"];
      knowledgePointIds: components["schemas"]["Identifier"][];
      title: components["schemas"]["ShortText"];
      required: boolean;
      estimatedMinutes: components["schemas"]["Minutes"];
      reasonCode: components["schemas"]["UnscheduledReason"];
      reason: components["schemas"]["ReasonText"];
    } & {
      [key: string]: unknown;
    };
    ScheduleConflict: {
      code: components["schemas"]["ViolationCode"];
      taskKeys: components["schemas"]["Identifier"][];
      date: components["schemas"]["LocalDate"] | null;
      details: components["schemas"]["JsonDetails"];
    } & {
      [key: string]: unknown;
    };
    TaskTiming: {
      startAt: components["schemas"]["MinuteTimestamp"];
      endAt: components["schemas"]["MinuteTimestamp"];
      estimatedMinutes: components["schemas"]["Minutes"];
    } & {
      [key: string]: unknown;
    };
    TaskDiff: {
      taskKey: components["schemas"]["Identifier"];
      /** @enum {string} */
      change:
        | "added"
        | "removed"
        | "rescheduled"
        | "updated"
        | "unchanged"
        | "unscheduled";
      before: components["schemas"]["TaskTiming"] | null;
      after: components["schemas"]["TaskTiming"] | null;
      reason: components["schemas"]["ReasonText"];
    } & {
      [key: string]: unknown;
    };
    PlanDraftSummary: {
      name?: components["schemas"]["ShortText"] | null;
      userInstruction?: components["schemas"]["QuestionText"] | null;
      strategySummary?: components["schemas"]["ReasonText"] | null;
      thinkingSteps?: components["schemas"]["ShortText"][];
      draftId: components["schemas"]["Identifier"];
      mode: components["schemas"]["PlanMode"];
      revision: components["schemas"]["Revision"];
      inputRevision: components["schemas"]["Revision"];
      basePlanVersionId: components["schemas"]["Identifier"] | null;
      status: components["schemas"]["PlanDraftStatus"];
      feasibility: components["schemas"]["Feasibility"];
      canConfirm: boolean;
      stale: boolean;
      courseIds: components["schemas"]["Identifier"][];
      createdAt: components["schemas"]["Timestamp"];
    } & {
      [key: string]: unknown;
    };
    PlanDraft: ({
      name?: components["schemas"]["ShortText"] | null;
      userInstruction?: components["schemas"]["QuestionText"] | null;
      strategySummary?: components["schemas"]["ReasonText"] | null;
      thinkingSteps?: components["schemas"]["ShortText"][];
      draftId: components["schemas"]["Identifier"];
      mode: components["schemas"]["PlanMode"];
      revision: components["schemas"]["Revision"];
      inputRevision: components["schemas"]["Revision"];
      basePlanVersionId: components["schemas"]["Identifier"] | null;
      status: components["schemas"]["PlanDraftStatus"];
      feasibility: components["schemas"]["Feasibility"];
      canConfirm: boolean;
      stale: boolean;
      courseIds: components["schemas"]["Identifier"][];
      createdAt: components["schemas"]["Timestamp"];
      tasks: components["schemas"]["StudyTask"][];
      unscheduledTasks: components["schemas"]["UnscheduledStudyTask"][];
      conflicts: components["schemas"]["ScheduleConflict"][];
      gapMinutes: number | null;
      diff: components["schemas"]["TaskDiff"][];
    } & {
      [key: string]: unknown;
    }) &
      (unknown & unknown);
    PlanDraftList: {
      items: components["schemas"]["PlanDraftSummary"][];
      total: number;
    } & {
      [key: string]: unknown;
    };
    TaskEdit: {
      taskKey: components["schemas"]["Identifier"];
      estimatedMinutes?: components["schemas"]["Minutes"];
      priority?: components["schemas"]["Priority"];
      fixedStartAt?: components["schemas"]["MinuteTimestamp"] | null;
    };
    PlanDraftPatchRequest: {
      revision: components["schemas"]["Revision"];
      taskEdits: components["schemas"]["TaskEdit"][];
      idempotencyKey: components["schemas"]["IdempotencyKey"];
    };
    DraftDecisionRequest: {
      planName?: components["schemas"]["ShortText"];
      revision: components["schemas"]["Revision"];
      idempotencyKey: components["schemas"]["IdempotencyKey"];
    };
    PlanVersionPatchRequest: {
      name: components["schemas"]["ShortText"];
    };
    PlanVersionActivateRequest: {
      planName?: components["schemas"]["ShortText"];
      idempotencyKey: components["schemas"]["IdempotencyKey"];
    };
    PlanVersionSummary: {
      name?: components["schemas"]["ShortText"] | null;
      userInstruction?: components["schemas"]["QuestionText"] | null;
      strategySummary?: components["schemas"]["ReasonText"] | null;
      thinkingSteps?: components["schemas"]["ShortText"][];
      id: components["schemas"]["Identifier"];
      status: components["schemas"]["PlanVersionStatus"];
      versionNumber: number;
      courseIds: components["schemas"]["Identifier"][];
      basePlanVersionId: components["schemas"]["Identifier"] | null;
      confirmedAt: components["schemas"]["Timestamp"];
    } & {
      [key: string]: unknown;
    };
    PlanVersion: {
      name?: components["schemas"]["ShortText"] | null;
      userInstruction?: components["schemas"]["QuestionText"] | null;
      strategySummary?: components["schemas"]["ReasonText"] | null;
      thinkingSteps?: components["schemas"]["ShortText"][];
      id: components["schemas"]["Identifier"];
      status: components["schemas"]["PlanVersionStatus"];
      versionNumber: number;
      courseIds: components["schemas"]["Identifier"][];
      basePlanVersionId: components["schemas"]["Identifier"] | null;
      confirmedAt: components["schemas"]["Timestamp"];
      tasks: components["schemas"]["StudyTask"][];
    } & {
      [key: string]: unknown;
    };
    PlanConfirmationResponse: {
      plan: components["schemas"]["PlanVersion"];
      inputRevision: components["schemas"]["Revision"];
    } & {
      [key: string]: unknown;
    };
    DraftRejectionResponse: {
      draftId: components["schemas"]["Identifier"];
      revision: components["schemas"]["Revision"];
      /** @constant */
      status: "rejected";
      currentPlanVersionId: components["schemas"]["Identifier"] | null;
    } & {
      [key: string]: unknown;
    };
    CurrentPlanResponse: {
      plan: components["schemas"]["PlanVersion"] | null;
    } & {
      [key: string]: unknown;
    };
    PlanVersionList: {
      items: components["schemas"]["PlanVersionSummary"][];
      total: number;
    } & {
      [key: string]: unknown;
    };
    PlanChatRouteRequest: {
      courseIds: components["schemas"]["Identifier"][];
      message: components["schemas"]["QuestionText"];
      hasActivePlan: boolean;
    };
    PlanChatRouteResponse: {
      /** @enum {string} */
      intent: "plan" | "plan_inspect" | "course_question" | "chitchat";
      /** @enum {string} */
      confidence: "high" | "medium" | "low";
      reason: components["schemas"]["ShortText"];
      targetCourseId: components["schemas"]["Identifier"] | null;
      reply: components["schemas"]["ReasonText"] | null;
      /** @enum {string} */
      suggestedAction:
        | "none"
        | "generate_plan"
        | "open_materials"
        | "open_availability";
      /** @enum {string} */
      routedBy: "llm" | "fallback";
    } & {
      [key: string]: unknown;
    };
    PlanChatStageItem: {
      stage: string;
      title: string;
      detail: string;
      done: boolean;
    };
    PlanChatSourceItem: {
      materialId: components["schemas"]["Identifier"];
      fileName: string;
      page: number;
    };
    PlanChatMessageCreateRequest: {
      planVersionId?: components["schemas"]["Identifier"] | null;
      clientTurnId: string;
      /** @enum {string} */
      role: "user" | "assistant";
      content: string;
      /** @enum {string} */
      status?: "done" | "error";
      planName?: string | null;
      courseNames?: string[];
      scopeMode?: ("continue" | "fresh") | null;
      intent?:
        | ("plan" | "plan_inspect" | "course_question" | "chitchat")
        | null;
      routedBy?: ("llm" | "fallback") | null;
      originalPrompt?: string | null;
      suggestedAction?:
        | ("none" | "generate_plan" | "open_materials" | "open_availability")
        | null;
      sources?: components["schemas"]["PlanChatSourceItem"][];
      needsQaConsentCourseId?: components["schemas"]["Identifier"] | null;
      canRetryFresh?: boolean;
      elapsedSeconds?: number | null;
      stageHistory?: components["schemas"]["PlanChatStageItem"][];
      thinkingSteps?: string[];
      draftId?: components["schemas"]["Identifier"] | null;
      errorMessage?: string | null;
    };
    PlanChatMessage: {
      id: components["schemas"]["Identifier"];
      clientTurnId: string;
      planVersionId: components["schemas"]["Identifier"] | null;
      /** @enum {string} */
      role: "user" | "assistant";
      content: string;
      createdAt: components["schemas"]["Timestamp"];
      /** @enum {string} */
      status?: "done" | "error";
      planName?: string | null;
      courseNames?: string[];
      scopeMode?: ("continue" | "fresh") | null;
      intent?:
        | ("plan" | "plan_inspect" | "course_question" | "chitchat")
        | null;
      routedBy?: ("llm" | "fallback") | null;
      originalPrompt?: string | null;
      suggestedAction?:
        | ("none" | "generate_plan" | "open_materials" | "open_availability")
        | null;
      sources?: components["schemas"]["PlanChatSourceItem"][];
      needsQaConsentCourseId?: components["schemas"]["Identifier"] | null;
      canRetryFresh?: boolean;
      elapsedSeconds?: number | null;
      stageHistory?: components["schemas"]["PlanChatStageItem"][];
      thinkingSteps?: string[];
      draftId?: components["schemas"]["Identifier"] | null;
      errorMessage?: string | null;
    } & {
      [key: string]: unknown;
    };
    PlanChatHistoryResponse: {
      planVersionId: components["schemas"]["Identifier"] | null;
      items: components["schemas"]["PlanChatMessage"][];
      total: number;
    } & {
      [key: string]: unknown;
    };
    TaskProgressRequest: {
      planVersionId: components["schemas"]["Identifier"];
      progressRevision: components["schemas"]["Revision"];
      status: components["schemas"]["TaskStatus"];
      remainingMinutes: number;
      idempotencyKey: components["schemas"]["IdempotencyKey"];
    } & unknown;
    TaskProgressResponse: {
      task: components["schemas"]["StudyTask"];
      inputRevision: components["schemas"]["Revision"];
      planImpact: components["schemas"]["PlanImpact"];
    } & {
      [key: string]: unknown;
    };
    CourseProgress: {
      courseId: components["schemas"]["Identifier"];
      requiredTaskCount: number;
      completedRequiredTaskCount: number;
      completionPercent: components["schemas"]["Score"] | null;
      scheduledMinutes: number;
      remainingMinutes: number;
      completedTaskMinutes: number;
      measuredKnowledgePointCount: number;
      totalKnowledgePointCount: number;
      meanMeasuredScore: components["schemas"]["Score"] | null;
      selfAssessedKnowledgePointCount: number;
      meanSelfAssessment: components["schemas"]["Score"] | null;
      examAt: components["schemas"]["MinuteTimestamp"] | null;
    } & {
      [key: string]: unknown;
    };
    ProgressResponse: {
      items: components["schemas"]["CourseProgress"][];
      total: number;
    } & {
      [key: string]: unknown;
    };
    CourseQuestionRequest: {
      question: components["schemas"]["QuestionText"];
      consentId: components["schemas"]["Identifier"];
      idempotencyKey: components["schemas"]["IdempotencyKey"];
    };
    CourseEvidenceAnswer: {
      /**
       * @description discriminator enum property added by openapi-typescript
       * @enum {string}
       */
      type: "course_evidence";
      text: components["schemas"]["ReasonText"];
      sources: components["schemas"]["SourceRef"][];
      highlights?: components["schemas"]["ReasonText"][];
    } & {
      [key: string]: unknown;
    };
    GeneralExplanationAnswer: {
      /**
       * @description discriminator enum property added by openapi-typescript
       * @enum {string}
       */
      type: "general_explanation";
      text: components["schemas"]["ReasonText"];
      sources: components["schemas"]["SourceRef"][];
      highlights?: components["schemas"]["ReasonText"][];
    } & {
      [key: string]: unknown;
    };
    AnswerPart:
      | components["schemas"]["CourseEvidenceAnswer"]
      | components["schemas"]["GeneralExplanationAnswer"];
    CourseQuestion: {
      id: components["schemas"]["Identifier"];
      courseId: components["schemas"]["Identifier"];
      question: components["schemas"]["QuestionText"];
      answerParts: components["schemas"]["AnswerPart"][];
      limitations: components["schemas"]["ReasonText"][];
      createdAt: components["schemas"]["Timestamp"];
    } & {
      [key: string]: unknown;
    };
    DeleteCounts: {
      materials: number;
      knowledgePoints: number;
      assessments: number;
      submissions: number;
      affectedTasks: number;
    } & {
      [key: string]: unknown;
    };
    DeletePreview: {
      /** @enum {string} */
      resourceType: "course" | "material" | "submission";
      resourceId: components["schemas"]["Identifier"];
      deleteToken: string;
      expiresAt: components["schemas"]["Timestamp"];
      counts: components["schemas"]["DeleteCounts"];
      affectedTaskKeys: components["schemas"]["Identifier"][];
      warnings: components["schemas"]["ReasonText"][];
    } & {
      [key: string]: unknown;
    };
    DeleteResponse: {
      /** @enum {string} */
      resourceType: "course" | "material" | "submission";
      resourceId: components["schemas"]["Identifier"];
      /** @constant */
      deleted: true;
      counts: components["schemas"]["DeleteCounts"];
      inputRevision: components["schemas"]["Revision"];
      planImpact: components["schemas"]["PlanImpact"];
    } & {
      [key: string]: unknown;
    };
    Preferences: {
      revision: components["schemas"]["InitialRevision"];
      /** @enum {string} */
      learningMode: "focus" | "fragment" | "sprint";
      autoSprintDays: number;
      preferredTaskMinutes: number;
      /** @enum {string} */
      theme: "light" | "dark" | "system";
      fontSize: number;
    } & {
      [key: string]: unknown;
    };
    PreferencesPutRequest: {
      revision: components["schemas"]["InitialRevision"];
      /** @enum {string} */
      learningMode: "focus" | "fragment" | "sprint";
      autoSprintDays: number;
      preferredTaskMinutes: number;
      /** @enum {string} */
      theme: "light" | "dark" | "system";
      fontSize: number;
    };
    NoteRegion: {
      page: number;
      x: number;
      y: number;
      width: number;
      height: number;
    };
    Note: {
      regions?: components["schemas"]["NoteRegion"][];
      id: components["schemas"]["Identifier"];
      materialId: components["schemas"]["Identifier"];
      page: number;
      quote: string;
      text: components["schemas"]["ReasonText"];
      revision: components["schemas"]["Revision"];
      createdAt: components["schemas"]["Timestamp"];
    } & {
      [key: string]: unknown;
    };
    NoteList: {
      items: components["schemas"]["Note"][];
      total: number;
    } & {
      [key: string]: unknown;
    };
    NoteCreateRequest: {
      regions?: components["schemas"]["NoteRegion"][];
      page: number;
      quote: string;
      text: components["schemas"]["ReasonText"];
      idempotencyKey: components["schemas"]["IdempotencyKey"];
    };
    NotePatchRequest: {
      regions?: components["schemas"]["NoteRegion"][];
      revision: components["schemas"]["Revision"];
      text?: components["schemas"]["ReasonText"];
    };
    Overview: {
      today: components["schemas"]["LocalDate"];
      inputRevision: components["schemas"]["Revision"];
      courses: components["schemas"]["Course"][];
      currentPlan: components["schemas"]["PlanVersionSummary"] | null;
      todayTasks: components["schemas"]["StudyTask"][];
      progress: components["schemas"]["CourseProgress"][];
      jobs: components["schemas"]["Job"][];
    } & {
      [key: string]: unknown;
    };
  };
  responses: {
    /** @description BAD_REQUEST, INVALID_PDF */
    Error400: {
      headers: {
        "X-Request-Id": components["headers"]["RequestId"];
        [name: string]: unknown;
      };
      content: {
        "application/json": components["schemas"]["ErrorResponse"];
      };
    };
    /** @description UNAUTHENTICATED, INVALID_CREDENTIALS */
    Error401: {
      headers: {
        "X-Request-Id": components["headers"]["RequestId"];
        [name: string]: unknown;
      };
      content: {
        "application/json": components["schemas"]["ErrorResponse"];
      };
    };
    /** @description FORBIDDEN, CSRF_INVALID, MODEL_CONSENT_REQUIRED, MODEL_CONSENT_REVOKED */
    Error403: {
      headers: {
        "X-Request-Id": components["headers"]["RequestId"];
        [name: string]: unknown;
      };
      content: {
        "application/json": components["schemas"]["ErrorResponse"];
      };
    };
    /** @description NOT_FOUND */
    Error404: {
      headers: {
        "X-Request-Id": components["headers"]["RequestId"];
        [name: string]: unknown;
      };
      content: {
        "application/json": components["schemas"]["ErrorResponse"];
      };
    };
    /** @description USERNAME_TAKEN, VERSION_CONFLICT, STALE_DRAFT, IDEMPOTENCY_CONFLICT, INVALID_STATE, DELETE_PREVIEW_STALE, SCHEDULE_CONFLICT, JOB_ALREADY_FINISHED */
    Error409: {
      headers: {
        "X-Request-Id": components["headers"]["RequestId"];
        [name: string]: unknown;
      };
      content: {
        "application/json": components["schemas"]["ErrorResponse"];
      };
    };
    /** @description FILE_TOO_LARGE */
    Error413: {
      headers: {
        "X-Request-Id": components["headers"]["RequestId"];
        [name: string]: unknown;
      };
      content: {
        "application/json": components["schemas"]["ErrorResponse"];
      };
    };
    /** @description UNSUPPORTED_MEDIA_TYPE */
    Error415: {
      headers: {
        "X-Request-Id": components["headers"]["RequestId"];
        [name: string]: unknown;
      };
      content: {
        "application/json": components["schemas"]["ErrorResponse"];
      };
    };
    /** @description INVALID_INPUT, LIMIT_EXCEEDED, INVALID_SOURCE, INSUFFICIENT_EVIDENCE, INVALID_ANSWERS, DEPENDENCY_CYCLE */
    Error422: {
      headers: {
        "X-Request-Id": components["headers"]["RequestId"];
        [name: string]: unknown;
      };
      content: {
        "application/json": components["schemas"]["ErrorResponse"];
      };
    };
    /** @description RATE_LIMITED */
    Error429: {
      headers: {
        "X-Request-Id": components["headers"]["RequestId"];
        "Retry-After": components["headers"]["RetryAfter"];
        [name: string]: unknown;
      };
      content: {
        "application/json": components["schemas"]["ErrorResponse"];
      };
    };
    /** @description INTERNAL_ERROR */
    Error500: {
      headers: {
        "X-Request-Id": components["headers"]["RequestId"];
        [name: string]: unknown;
      };
      content: {
        "application/json": components["schemas"]["ErrorResponse"];
      };
    };
    /** @description SERVICE_UNAVAILABLE */
    Error503: {
      headers: {
        "X-Request-Id": components["headers"]["RequestId"];
        [name: string]: unknown;
      };
      content: {
        "application/json": components["schemas"]["ErrorResponse"];
      };
    };
  };
  parameters: {
    /** @description 必须与应用同源；由服务端校验。 */
    Origin: string;
    /** @description 绑定当前会话，存于前端内存。 */
    CsrfToken: string;
    /** @description 本人资源删除预览签名；600秒有效，删除时重算影响。 */
    DeleteToken: string;
    IdempotencyKey: components["schemas"]["IdempotencyKey"];
    /** @description 已看到的笔记revision，带双引号。 */
    IfMatch: string;
    /** @description 例如 bytes=0-1023；支持范围请求。 */
    Range: string;
    Limit: number;
    Offset: number;
  };
  requestBodies: never;
  headers: {
    /** @description 服务端生成的请求标识。 */
    RequestId: components["schemas"]["Identifier"];
    /** @description 退避秒数。 */
    RetryAfter: string;
    /** @description ep_session；HttpOnly; Secure（仅本地HTTP可关闭）; SameSite=Lax; Path=/api；闲置1800秒、绝对86400秒。 */
    SessionCookie: string;
  };
  pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
  api01: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
      };
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["RegisterRequest"];
      };
    };
    responses: {
      /** @description 账号创建成功。 */
      201: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["User"];
        };
      };
      400: components["responses"]["Error400"];
      403: components["responses"]["Error403"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api02: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
      };
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["LoginRequest"];
      };
    };
    responses: {
      /** @description 登录成功，会话 Cookie 已设置。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          "Set-Cookie": components["headers"]["SessionCookie"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["LoginResponse"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api03: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 退出成功，会话 Cookie 已清除。 */
      204: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          "Set-Cookie": components["headers"]["SessionCookie"];
          [name: string]: unknown;
        };
        content?: never;
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api04: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 返回当前登录账号及本会话的 CSRF token。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["CurrentUserResponse"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api05: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["UserPatchRequest"];
      };
    };
    responses: {
      /** @description 返回修改后的账号信息。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["User"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api06: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["PasswordChangeRequest"];
      };
    };
    responses: {
      /** @description 密码修改成功，全部旧会话已失效。 */
      204: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          "Set-Cookie": components["headers"]["SessionCookie"];
          [name: string]: unknown;
        };
        content?: never;
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api07: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 返回登录用户的工作台概览。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["Overview"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api08: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 返回当前用户的课程列表。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["CourseList"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api09: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["CourseCreateRequest"];
      };
    };
    responses: {
      /** @description 课程创建成功。 */
      201: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["Course"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api10: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        courseId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 返回当前用户的课程详情。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["Course"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api54: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
        /** @description 本人资源删除预览签名；600秒有效，删除时重算影响。 */
        "X-Delete-Token": components["parameters"]["DeleteToken"];
        "Idempotency-Key": components["parameters"]["IdempotencyKey"];
      };
      path: {
        courseId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 返回课程删除结果和更新后的规划输入版本。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["DeleteResponse"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api11: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        courseId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["CoursePatchRequest"];
      };
    };
    responses: {
      /** @description 返回更新后的课程、规划输入版本和计划影响。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["CourseMutationResponse"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api12: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 返回当前用户的可用学习时间，未配置时返回初始值。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["Availability"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api13: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["AvailabilityPutRequest"];
      };
    };
    responses: {
      /** @description 返回保存后的可用学习时间和规划输入版本。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AvailabilityMutationResponse"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api15: {
    parameters: {
      query?: {
        limit?: components["parameters"]["Limit"];
        offset?: components["parameters"]["Offset"];
        status?: components["schemas"]["ConsentStatus"];
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 返回本人授权的分页结果和筛选后的总数。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ConsentList"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api14: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["ConsentCreateRequest"];
      };
    };
    responses: {
      /** @description 创建模型授权并返回授权记录。相同幂等请求返回原结果。 */
      201: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ModelConsent"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api16: {
    parameters: {
      query?: {
        /** @description 仅撤销此功能，包括同一功能的旧课程授权。 */
        purpose?:
          | "material_processing"
          | "assessment_generation"
          | "plan_generation"
          | "course_question";
      };
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 授权已撤销或此前已撤销，无响应体。 */
      204: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content?: never;
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api18: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        courseId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 返回本人课程中未删除的资料及其当前任务。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["MaterialList"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api17: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        courseId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "multipart/form-data": components["schemas"]["MaterialUploadRequest"];
      };
    };
    responses: {
      /** @description 整批文件已保存，并为每份资料登记了持久化任务。 */
      202: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["UploadReceipt"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      413: components["responses"]["Error413"];
      415: components["responses"]["Error415"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api19: {
    parameters: {
      query?: never;
      header?: {
        /** @description 例如 bytes=0-1023；支持范围请求。 */
        Range?: components["parameters"]["Range"];
      };
      path: {
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 经资源归属校验的PDF二进制。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          /** @description inline; filename*=UTF-8编码文件名 */
          "Content-Disposition"?: string;
          "Cache-Control"?: "private, no-store";
          "Accept-Ranges"?: "bytes";
          [name: string]: unknown;
        };
        content: {
          "application/pdf": string;
        };
      };
      /** @description PDF部分字节。 */
      206: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          /** @description inline; filename*=UTF-8编码文件名 */
          "Content-Disposition"?: string;
          "Cache-Control"?: "private, no-store";
          "Accept-Ranges"?: "bytes";
          "Content-Range": string;
          [name: string]: unknown;
        };
        content: {
          "application/pdf": string;
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      /** @description 字节范围无法满足，error.code 为 INVALID_INPUT，Content-Range 为 bytes *\/文件长度。 */
      416: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          "Content-Range": string;
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ErrorResponse"];
        };
      };
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api20: {
    parameters: {
      query: {
        fromPage: number;
        toPage: number;
      };
      header?: never;
      path: {
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 返回指定范围内已发布的页文本与未解析页。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["MaterialPagesResponse"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api21: {
    parameters: {
      query?: {
        included?: boolean;
      };
      header?: never;
      path: {
        courseId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 返回本人课程筛选后的知识点、来源信息及总数。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["KnowledgePointList"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api22: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        courseId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["KnowledgeCreateRequest"];
      };
    };
    responses: {
      /** @description 返回新建的手动知识点，重复提交可重放该结果。 */
      201: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["KnowledgePoint"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api65: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
        /** @description 已看到的笔记revision，带双引号。 */
        "If-Match": components["parameters"]["IfMatch"];
      };
      path: {
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 成功，无响应体。 */
      204: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content?: never;
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api23: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["KnowledgePatchRequest"];
      };
    };
    responses: {
      /** @description 返回知识点、当前规划输入版本及复核提示。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["KnowledgeMutationResponse"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api24: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        courseId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["SearchRequest"];
      };
    };
    responses: {
      /** @description 返回当前页资料片段及可浏览的命中数。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["SearchResponse"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api25: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        chunkId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 返回本人资料片段的来源信息，包括已失效的历史引用。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["SourceRef"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api26: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        courseId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["DiagnosticDecisionRequest"];
      };
    };
    responses: {
      /** @description 契约响应；当前尚未实现该业务接口。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["DiagnosticDecisionResponse"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api28: {
    parameters: {
      query?: {
        limit?: components["parameters"]["Limit"];
        offset?: components["parameters"]["Offset"];
        kind?: components["schemas"]["AssessmentKind"];
        status?: components["schemas"]["AssessmentStatus"];
      };
      header?: never;
      path: {
        courseId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 契约响应；当前尚未实现该业务接口。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AssessmentList"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api27: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        courseId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["AssessmentCreateRequest"];
      };
    };
    responses: {
      /** @description 契约响应；当前尚未实现该业务接口。 */
      202: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["JobReceipt"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api29: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        assessmentId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 契约响应；当前尚未实现该业务接口。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["Assessment"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api30: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        assessmentId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["SubmissionRequest"];
      };
    };
    responses: {
      /** @description 契约响应；当前尚未实现该业务接口。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AssessmentResult"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api31: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        assessmentId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 契约响应；当前尚未实现该业务接口。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AssessmentResult"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api32: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        assessmentId: components["schemas"]["Identifier"];
        questionId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["QuestionFeedbackRequest"];
      };
    };
    responses: {
      /** @description 契约响应；当前尚未实现该业务接口。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["QuestionFeedbackResponse"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api33: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        courseId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 契约响应；当前尚未实现该业务接口。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["MasteryList"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api34: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["SelfAssessmentRequest"];
      };
    };
    responses: {
      /** @description 契约响应；当前尚未实现该业务接口。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["MasteryMutationResponse"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api35: {
    parameters: {
      query?: {
        limit?: components["parameters"]["Limit"];
        offset?: components["parameters"]["Offset"];
        status?: components["schemas"]["JobStatus"];
        kind?: components["schemas"]["JobKind"];
        courseId?: components["schemas"]["Identifier"];
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 返回本人任务的分页结果和筛选后的总数。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["JobList"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api36: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        jobId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 返回本人任务的当前状态及对应结果或执行错误。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["Job"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api37: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        jobId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["IdempotentRequest"];
      };
    };
    responses: {
      /** @description 同一任务已重新排队。 */
      202: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["JobReceipt"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api38: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        jobId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["IdempotentRequest"];
      };
    };
    responses: {
      /** @description 返回取消后的任务状态或带有取消标记的运行中任务。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["Job"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api39: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["ReprocessRequest"];
      };
    };
    responses: {
      /** @description 保留原资料 ID 并登记新的处理任务。 */
      202: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["JobReceipt"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api42: {
    parameters: {
      query?: {
        limit?: components["parameters"]["Limit"];
        offset?: components["parameters"]["Offset"];
        status?: components["schemas"]["PlanDraftStatus"];
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 契约响应；当前尚未实现该业务接口。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["PlanDraftList"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api40: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["PlanCreateRequest"];
      };
    };
    responses: {
      /** @description manual_adjustment 同步返回草案。 */
      201: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["PlanDraft"];
        };
      };
      /** @description 契约响应；当前尚未实现该业务接口。 */
      202: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["JobReceipt"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api41: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 契约响应；当前尚未实现该业务接口。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["PlanDraft"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api43: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["PlanDraftPatchRequest"];
      };
    };
    responses: {
      /** @description 契约响应；当前尚未实现该业务接口。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["PlanDraft"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api44: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["DraftDecisionRequest"];
      };
    };
    responses: {
      /** @description 契约响应；当前尚未实现该业务接口。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["PlanConfirmationResponse"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api45: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["DraftDecisionRequest"];
      };
    };
    responses: {
      /** @description 契约响应；当前尚未实现该业务接口。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["DraftRejectionResponse"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api46: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 契约响应；当前尚未实现该业务接口。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["CurrentPlanResponse"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api47: {
    parameters: {
      query?: {
        limit?: components["parameters"]["Limit"];
        offset?: components["parameters"]["Offset"];
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 契约响应；当前尚未实现该业务接口。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["PlanVersionList"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api48: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 契约响应；当前尚未实现该业务接口。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["PlanVersion"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api67: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["PlanVersionPatchRequest"];
      };
    };
    responses: {
      /** @description 返回更新名称后的计划版本摘要。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["PlanVersionSummary"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api68: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["PlanVersionActivateRequest"];
      };
    };
    responses: {
      /** @description 切换成功，返回该原方案作为当前执行计划的完整视图。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["PlanConfirmationResponse"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api69: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["PlanChatRouteRequest"];
      };
    };
    responses: {
      /** @description 返回意图识别结果及（如适用）基于真实课表与课件事实的即时回复。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["PlanChatRouteResponse"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api70: {
    parameters: {
      query?: {
        planVersionId?: components["schemas"]["Identifier"];
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 返回该方案或工作区下的按序对话消息列表。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["PlanChatHistoryResponse"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api71: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["PlanChatMessageCreateRequest"];
      };
    };
    responses: {
      /** @description 返回已持久化的对话消息。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["PlanChatMessage"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api72: {
    parameters: {
      query?: {
        planVersionId?: components["schemas"]["Identifier"];
      };
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 清空成功，无响应体。 */
      204: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content?: never;
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api49: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        taskKey: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["TaskProgressRequest"];
      };
    };
    responses: {
      /** @description 契约响应；当前尚未实现该业务接口。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["TaskProgressResponse"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api50: {
    parameters: {
      query?: {
        courseId?: components["schemas"]["Identifier"];
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 契约响应；当前尚未实现该业务接口。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ProgressResponse"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api51: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        courseId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["CourseQuestionRequest"];
      };
    };
    responses: {
      /** @description 答疑任务已受理，可通过返回的 jobId 查询进度。 */
      202: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["JobReceipt"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api52: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 返回已发布的课程答复及引用状态。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["CourseQuestion"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api53: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        courseId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 返回课程删除影响和 10 分钟有效的凭据。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["DeletePreview"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api55: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 返回资料删除影响及限时签名凭证。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["DeletePreview"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api56: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
        /** @description 本人资源删除预览签名；600秒有效，删除时重算影响。 */
        "X-Delete-Token": components["parameters"]["DeleteToken"];
        "Idempotency-Key": components["parameters"]["IdempotencyKey"];
      };
      path: {
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 确认并执行资料删除，返回实际影响和新输入修订号。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["DeleteResponse"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api57: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        assessmentId: components["schemas"]["Identifier"];
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 契约响应；当前尚未实现该业务接口。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["DeletePreview"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api58: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
        /** @description 本人资源删除预览签名；600秒有效，删除时重算影响。 */
        "X-Delete-Token": components["parameters"]["DeleteToken"];
        "Idempotency-Key": components["parameters"]["IdempotencyKey"];
      };
      path: {
        assessmentId: components["schemas"]["Identifier"];
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 契约响应；当前尚未实现该业务接口。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["DeleteResponse"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api66: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        assessmentId: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["IdempotentRequest"];
      };
    };
    responses: {
      /** @description 新建或继续尚未完成的原题重答，保留历史成绩。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AssessmentSummary"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api59: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 返回当前账号的偏好。首次读取返回默认值及 revision 0。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["Preferences"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api60: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["PreferencesPutRequest"];
      };
    };
    responses: {
      /** @description 返回保存后的完整偏好及当前修订号。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["Preferences"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api61: {
    parameters: {
      query?: {
        limit?: components["parameters"]["Limit"];
        offset?: components["parameters"]["Offset"];
        page?: number;
      };
      header?: never;
      path: {
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 分页返回当前账号在该资料下的笔记，以及符合筛选条件的总数。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["NoteList"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api62: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["NoteCreateRequest"];
      };
    };
    responses: {
      /** @description 返回新建笔记。同一幂等键和载荷重放原创建结果。 */
      201: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["Note"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api64: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
        /** @description 已看到的笔记revision，带双引号。 */
        "If-Match": components["parameters"]["IfMatch"];
      };
      path: {
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description 成功，无响应体。 */
      204: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content?: never;
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
  api63: {
    parameters: {
      query?: never;
      header: {
        /** @description 必须与应用同源；由服务端校验。 */
        Origin: components["parameters"]["Origin"];
        /** @description 绑定当前会话，存于前端内存。 */
        "X-CSRF-Token": components["parameters"]["CsrfToken"];
      };
      path: {
        id: components["schemas"]["Identifier"];
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["NotePatchRequest"];
      };
    };
    responses: {
      /** @description 返回更新后的笔记及当前修订号。 */
      200: {
        headers: {
          "X-Request-Id": components["headers"]["RequestId"];
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["Note"];
        };
      };
      400: components["responses"]["Error400"];
      401: components["responses"]["Error401"];
      403: components["responses"]["Error403"];
      404: components["responses"]["Error404"];
      409: components["responses"]["Error409"];
      422: components["responses"]["Error422"];
      429: components["responses"]["Error429"];
      500: components["responses"]["Error500"];
      503: components["responses"]["Error503"];
    };
  };
}
export type JsonValue =
  | null
  | boolean
  | number
  | string
  | JsonValue[]
  | {
      [key: string]: JsonValue;
    };
