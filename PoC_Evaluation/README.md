# ExamPilot PoC Evaluation

本目录收录项目报告第 4 章及第 7 章引用的五组概念验证数据。实验在本地 Windows 完成，基线为提交 ce4cc909728803005c0cddcd0658be2accb1a592。生成任务使用 deepseek-flash，检索使用本地 multilingual-e5-small。

| 实验 | 数据和图表 | 主要结果 |
| --- | --- | --- |
| A 输出上限 | [逐任务记录](data/A_output_limit.csv) · [图 4-1](figures/图4-1.png) | 24 次资料处理全部完成。50 页样本耗时 134.42–168.51 秒。36 次出题中有 6 次在较高输出上限下因预算拒绝。 |
| B 响应与槽位 | [接口耗时](data/B_api_latency.csv) · [后台任务](data/B_background_jobs.csv) · [槽位采样](data/B_slot_samples.jsonl) · [图 4-2](figures/图4-2.png) · [图 4-3](figures/图4-3.png) | 4,320 次前台请求成功。5 会话下，四类接口最高 p95 由 0.086 秒增至 0.332 秒。后台同时执行峰值为 3。 |
| C 模型费用与重排 | [调用记录](data/C_cost.csv) · [重排确认](results/C_replan_confirmation.json) · [图 4-4](figures/图4-4.png) · [图 4-5](figures/图4-5.png) | 双课程流程完成 5 轮，每轮估算模型费用 0.0801–0.0903 元。增量重排用时 1.04–1.52 秒，已完成任务均保留。 |
| D 排程可行性 | [排程数据](data/D_scheduling.csv) · [碎片日历样例](data/D_example_fragmented_calendar.json) · [边界结果](results/D_boundary_cases.json) · [图 4-6](figures/图4-6.png) | 120 组日历中有 90 组已知可行。现有算法漏解 55 组，CP-SAT 找到全部 90 组的可行排法。 |
| E 检索与引用 | [逐问记录](data/E_retrieval.csv) · [图 4-7](figures/图4-7.png) | 同一批 40 题按两档切片比较，Top-5 参考页命中从 23/40 升至 28/40。两档自动引用核验均为 28/40。 |

[汇总结果](results/summary.json)包含各组的样本数量、统计值和与图表相对应的分组。已有 pytest 报告记录了[资料及出题流程 29 项](results/c_pytest.xml)和[排程及规划流程 19 项](results/d_pytest.xml)回归测试，共 48 项通过。pytest 回归结果与真实模型调用结果分别统计。

CSV 采用 UTF-8。课程编号 0 为操作系统，1 为计算机网络。[资料元数据](data/inputs.json)记录样本范围。seconds 为秒，带 ms 后缀的列为毫秒，cost 为根据模型用量及配置费率估算的人民币金额。p95 取各组响应耗时排序后第 ⌈0.95 × n⌉ 位。引用核验要求能在片段中找到引文，并核对预设事实词。

逐条记录保留测量值、结果状态和实验编号。记录已移除讲义正文、回答原文、账号及请求标识。图 4-5 使用报告修订版中的两阶段对照图。
