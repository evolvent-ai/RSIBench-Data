# 周进展报告：RSIBench-Data 端到端复现与研究思考

**汇报人：** Estelle  
**日期：** 2026 年 8 月 17 日  
**主题：** RSIBench-Data 的方法理解、缩小规模复现与开题方向探索

## 一、本周工作目标

本周围绕论文 *RSIBench-Data: Benchmarking Data-Centric Research for Recursive Self-Improvement* 开展工作，目标是：

1. 理解 data-centric recursive self-improvement 的问题定义与理论结构；
2. 严格沿用官方仓库的 runner、Tinker、Harbor、E2B 和 verifier 链路，完成真实端到端复现；
3. 在可控预算下运行 autonomous researcher loop，并从运行轨迹中提炼后续研究问题。

## 二、论文框架与技术路线理解

论文研究的不是“模型直接修改自己的权重”，而是让一个 researcher agent 根据目标模型的评测表现，自主提出数据策略、生成或筛选训练数据、调用固定训练后端产生 checkpoint，再根据评测反馈修订下一轮策略。

```text
Researcher agent
      ↓ 提出数据假设并构造训练集
Tinker LoRA SFT
      ↓ 产生 checkpoint
Harbor agent + E2B sandbox + official verifier
      ↓ 返回分数、执行轨迹和错误信息
Researcher agent 修订策略并选择最终 checkpoint
```

该系统包含两个学习层次：

- **对象层学习：** 训练数据通过 SFT 改变 target model；
- **元层学习：** researcher agent 根据 checkpoint 的执行反馈，改变下一轮数据研究策略。

论文通过固定 base model、训练后端、评测环境、verifier、预算和可修改范围，将主要变量集中在数据策略上。因此，Harbor、E2B 与 Tinker 的组合并非任意堆叠：Harbor 提供统一的任务、agent 和评分接口；E2B 提供相互隔离且可复现的执行环境；Tinker 提供受预算约束的远程训练与 checkpoint sampling。三者共同把“研究策略是否有效”与本地机器差异、执行污染及训练基础设施差异尽量分离。

论文正式实验包含 4 个 frontier researcher agents、6 个 benchmarks，共 24 个 experiment settings。每个 setting 的名义上限为 16 小时和 500 美元 Tinker 费用，并比较 first valid、best observed、final attempted 和 selected checkpoint，以区分发现能力、反馈利用能力与 checkpoint 保留能力。

## 三、本周完成情况

### 3.1 代码、版本与复现边界

- 官方来源：`https://github.com/evolvent-ai/RSIBench-Data`；
- 本地工作目录：`/Users/estelle/Documents/ChatGPT/self-evolving`；
- 对齐的官方提交：`4c807610243e7b481d382c5ed360c71c79a22f61`；
- 个人 fork：`https://github.com/Estelle-LH/RSIBench-Data.git`；
- 独立分支：`codex/rsibench-replication`；
- 当前 73 个单元测试全部通过；
- 兼容性修改均保存在个人 fork 中，没有向官方仓库推送。

本周完成的是**缩小规模但结构完整的端到端工程复现**。训练、研究循环、checkpoint 选择和 official rerun 均真实执行；由于只评测 1 个 SWE-bench Verified 任务，因此尚不能称为论文规模的结果复现或统计复现。

### 3.2 基础链路验证

首先完成了以下真实链路的 smoke test：

```text
Tinker model/checkpoint
→ E2B Tinker proxy
→ Harbor mini-swe-agent
→ E2B task sandbox
→ official verifier
→ result.json 与成本记录
```

Hobby smoke test 完成 1/1 个任务，无基础设施错误，Tinker 使用 3,899 prompt tokens 和 8,270 completion tokens，估算费用为 0.00876394 美元。该结果确认请求、执行、采样和评分链路均可用；任务得分为 0 与基础设施是否跑通是两个不同问题。

### 3.3 Autonomous researcher loop 已跑通

随后运行了完整缩小版 research pipeline：

- run id：`qwen35base-codex-gpt56-research-e2e-002`；
- researcher harness：Codex；
- researcher model：`gpt-5.6-sol`；
- target model：`Qwen/Qwen3.5-35B-A3B-Base`；
- target benchmark：SWE-bench Verified；
- 时间预算：1 小时；
- Tinker attempt 预算：1 美元；
- 实际完成三轮训练策略尝试，并由 researcher 提交最终 checkpoint。

研究 agent 在本轮中选择利用公开、已解决的 SWE-smith trajectories，而没有直接调用已配置的 Claude rollout endpoint。三轮过程如下：

| Attempt | 数据与训练策略 | 执行结果 | Tinker 费用 |
|---|---|---:|---:|
| a1 | 24 条已解决轨迹；211,019 training tokens；24 steps；LoRA rank 16；learning rate 2e-5 | 训练和评测完成，但模型只输出 473 tokens，未正确遵循工具格式；score 0 | $0.22810562 |
| a2 | 将同一批任务转换为 96 条原生 bash-tool 监督样本；147,560 training tokens；96 steps；rank 16；learning rate 8e-5 | 完成实质性多步工具执行；输出 6,671 tokens；无 Harbor errors；score 0；被选为最终 checkpoint | $0.17505299 |
| a3 | 96 条更精简的原生 bash targets；63,118 training tokens；96 steps；rank 16；learning rate 6e-5 | 训练完成；为给独立 official rerun 保留时间，长时评测被停止 | $0.06753626 |

三轮 attempt 合计 Tinker 费用为 **0.47069487 美元**。最终 `final_selection.json` 明确选择 a2；tamper audit 状态为 `clean`，受保护的仓库和 agent workspace 均无修改。

### 3.4 独立 official evaluation 已完成

runner 随后对 a2 checkpoint 执行了独立 official rerun，结果为：

| 项目 | 结果 |
|---|---:|
| 状态 | completed，return code 0 |
| SWE-bench Verified tasks | 1 |
| 并发数 / decoding attempts | 1 / 1 |
| agent step limit | 200 |
| 运行时间 | 384 秒 |
| prompt / completion tokens | 203,146 / 14,795 |
| Harbor infrastructure errors | 0 |
| official score | 0 |
| official eval Tinker 费用 | $0.08630011 |

Attempts 与 official evaluation 的 Tinker 总费用约为 **0.55699498 美元**。整个缩小版 research pipeline 从启动到最终评测约 **53 分钟**，最终进程正常退出。

由此，本周已经验证完整闭环：researcher 能够读取任务约束、设计数据策略、调用训练、观察 checkpoint 评测、修订数据表示、提交 checkpoint，并由 runner 在隔离环境中进行独立最终评测。

### 3.5 零分诊断与三任务配对复评

为判断 official score 为 0 究竟来自基础设施、工具协议还是代码修复能力，本周进一步在相同的 3 个 SWE-bench Verified 任务上，对未训练 base model 与 selected a2 checkpoint 做了配对复评。两组实验均使用同一 dataset、mini-swe-agent、step limit 200、单并发和单次 decoding。

| 模型 | 得分 | Harbor errors | prompt tokens | completion tokens | Tinker 费用 |
|---|---:|---:|---:|---:|---:|
| Qwen3.5-35B-A3B-Base | 0/3 | 0 | 12,351 | 36,864 | $0.03725532 |
| a2 checkpoint | 0/3 | 0 | 472,670 | 48,982 | $0.21375518 |

逐题检查 trajectory、agent log 和 verifier report 后，确认零分不是 E2B、Harbor 或 verifier 故障，而是模型没有产生可通过隐藏测试的代码修改：

1. **Base model 的 3 个任务均在首次有效工具动作之前失败。** 每次生成都耗尽 4,096-token 上限，mini-swe-agent 连续三次要求模型缩短回答并给出一个 bash tool call，最后以 `RepeatedFormatError` 退出。三个任务各消耗 12,288 completion tokens，仓库没有得到目标修复。
2. **a2 的前两个任务在更早阶段失败。** 模型每题连续三次没有生成 proxy 可解析的 `<tool_call>`，分别只产生 237 和 190 completion tokens，随后以 `RepeatedFormatError` 退出，没有执行仓库检查或源码编辑。
3. **a2 的第三个任务进入了多步执行，但行为失控。** 模型执行了若干 bash 动作，却出现 assistant/user/tool 角色标记泄漏、重复 system information、错误的 base64 编辑命令和超长上下文累积；最终消耗 464,279 prompt tokens、48,555 completion tokens，仍未形成有效 patch，并以 `RepeatedFormatError` 结束。
4. **Verifier 的证据一致。** Django、SymPy 和 Sphinx 三题的 FAIL_TO_PASS 测试全部失败，而已有 PASS_TO_PASS 测试没有新增回归。该结果表示目标 bug 没有被修复，而不是评分器没有运行。

因此，本次 0 分的主要原因可以定位为：**tool protocol compliance 尚未被稳定学会，且在偶尔进入多步执行后又出现 trajectory serialization 与 command-control failure，导致 agent 无法可靠完成“定位—编辑—测试—提交”链条。** a2 曾在单次评测中表现出比 a1 更长的有效执行，但 3-task 复评说明这种改善不稳定，不能仅凭单条 trajectory 认定接口能力已经提升。

### 3.6 官方历史成功题的 Base fidelity test

为排除“此前随机抽到的三题本来就是官方 base 失败题”这一混杂因素，本周从官方 12 个 base-resolved SWE-bench Verified tasks 中预先固定了 5 个不同 repository 的任务：Astropy、Django、Pytest、Requests 和 SymPy 各一题。当前环境使用同一模型别名、官方 4,096-token decoding 上限、temperature 1.0、top-p 0.95、top-k 20、mini-swe-agent 和 step limit 200 重新评测。

| Task | 官方历史 Base | 当前 Base rerun | Completion tokens | 退出原因 |
|---|---:|---:|---:|---|
| `astropy__astropy-14539` | 1 | 0 | 12,288 | RepeatedFormatError |
| `django__django-16255` | 1 | 0 | 8,257 | RepeatedFormatError |
| `pytest-dev__pytest-7982` | 1 | 0 | 12,288 | RepeatedFormatError |
| `psf__requests-1142` | 1 | 0 | 12,288 | RepeatedFormatError |
| `sympy__sympy-24539` | 1 | 0 | 12,288 | RepeatedFormatError |

本轮总分为 0/5，Harbor errors 为 0，使用 17,510 prompt tokens 和 57,409 completion tokens，Tinker 费用约 0.05739761 美元。四题恰好达到三次重试各 4,096 tokens 的总上限，五题均未能稳定产生 mini-swe-agent 可接受的动作。

该结果构成明确的 **fidelity warning**：当前运行不能复现官方历史成功行为。但由于官方历史 1 也是 temperature 1.0 下的单次采样，0/5 尚不能唯一证明基础设施实现错误。后续必须通过重复 decoding、raw generation 捕获、output-limit ablation，以及模型/tokenizer/chat-template 版本核对，区分采样方差、4,096-token censoring 与服务行为漂移。在完成该校准前，不应将当前 Base 与 a2 的分数差异解释为数据干预的因果效果。

### 3.7 `RepeatedFormatError` 的精确定位与 protocol canary

本周进一步用 `pytest-dev__pytest-7982` 运行了一个 step limit 为 3、task sandbox timeout 为 600 秒的 bounded canary。该题属于官方历史 Base 已解决任务；canary 保留官方 4,096-token decoding 参数，只缩短 agent step 和 sandbox 时间，以快速定位格式失败。

本轮在 6 分 45 秒后正常结束，Harbor errors 为 0，使用 3,090 prompt tokens 和 12,288 completion tokens，估算 Tinker 费用为 0.01204872 美元。结果仍为 `RepeatedFormatError`。原始 trajectory 显示完整调用链为：

```text
Agent execution step 1
→ Tinker SDK sampling
→ tokenizer.decode(raw output)
→ proxy 尝试解析 Qwen <tool_call>
→ finish_reason=length，tool_calls=null
→ mini-swe-agent FormatError retry 1
→ 同样失败 retry 2
→ 同样失败 retry 3
→ RepeatedFormatError
```

三次 response 共包含 0 个 `<tool_call>` 开始标签、313 个 `</assistant>` 和 23 个 `</system>`。模型还生成了伪造的 `<system_response>` 和不存在的命令执行结果。这说明错误发生在 **agent 第一个真实工具动作之前**，也发生在 patch 生成和 hidden verifier 之前；它不是 hidden verifier 给出的 0/1 任务判定。

因此，单次 `FormatError` 可以是 temperature 1.0 下的正常采样噪声，`RepeatedFormatError` 也是 mini-swe-agent 的合理保护机制；异常之处是它在当前环境中高频、系统性出现。当前 Group A 的 0/5 以及该 canary 不应直接解释为模型代码能力为零，而应首先标记为 **evaluation-invalid / protocol failure**。

为隔离 parser coverage 与 chat-template degeneration，本地增加了一个默认关闭的诊断恢复模式：它只接受唯一且明确的 legacy `[command={...}]` 或重复但完全相同的 fenced bash，遇到多个不同命令则拒绝执行。该模式的 6 个专项测试及全仓库 73 个测试均通过。它仅用于兼容性诊断，不计入 paper-faithful 主结果，也不能替代 chat template、tokenizer 和 serving version 的校准。

## 四、目前达到的复现层级

| 复现层级 | 当前状态 | 说明 |
|---|---|---|
| 代码与环境复现 | 已完成 | 官方代码、依赖、测试和云端服务已接通 |
| 单次训练—评测链路 | 已完成 | Tinker、Harbor、E2B、agent、verifier 均真实运行 |
| Autonomous research loop | 已完成（缩小规模） | 三轮数据/训练策略尝试、反馈修订和最终选择已发生 |
| 独立 official rerun | 已完成（1 task） | runner 对 selected checkpoint 独立复评 |
| Base serving fidelity | 未通过，正在定位 | 官方历史成功题当前为 0/5，均在首个有效动作前格式失败 |
| Tool-call protocol canary | 未通过，根因范围已收窄 | Tinker/Harbor 无 infra error，但模型输出发生 role-token degeneration |
| 论文规模结果复现 | 未完成 | 尚未运行 100-task/完整 benchmark、4 小时评测及论文级预算 |
| 论文统计结论复现 | 未完成 | 单个任务无法验证总体提升率或 post-peak regression 等结论 |

因此，准确结论是：**论文框架的缩小版端到端工程闭环已经跑通，但当前 Base serving fidelity 尚未通过，因而尚不能进行可信的 Base–checkpoint 能力归因；论文规模的性能结果也尚未复现。** 下一阶段应先通过 protocol canary 和 serving fingerprint 校准，再扩大评测规模。

## 五、本周思考

### 5.1 更深层的问题是闭环反馈的可识别性

最初观察到工具格式失败时，可以将问题描述为“训练轨迹与执行接口没有对齐”。但进一步比较后发现，这只是表层机制：同一个 0 分可能由模型任务能力不足、数据干预无效、采样方差、输出截断、chat template 或模型服务版本漂移、agent parser 失败以及 verifier 失败等不同机制产生。如果 researcher 只看到一个 aggregate reward，它无法唯一确定应该改变训练数据还是修复观测链路。

可以将第 (t) 轮观测抽象为：

\[
Y_t = F(M_0, D_t, C_t, V_t, P_t, E_t, \epsilon_t),
\]

其中 (D_t) 是数据干预，(C_t) 是训练配置，(V_t) 是实际服务模型和 tokenizer/template 版本，(P_t) 是 agent protocol，(E_t) 是执行与验证环境，(epsilon_t) 表示采样和任务噪声。RSIBench-Data 希望将分数变化归因于 (D_t)，但只有当其余变量被固定或可观测时，这种归因才成立。当前实验暴露的核心问题是：服务端版本和生成格式没有完整进入实验 manifest，而小样本二元 reward 又不足以区分这些潜变量。

因此，递归自我改进首先是一个 **identifiability and credit-assignment problem**：在改变模型之前，系统必须判断观测到的失败是否真的提供了关于数据策略的有效证据。

### 5.2 需要把“能力”与“观测通道”联合建模

建议将 agent 成功分解为一组条件事件：

\[
P(\text{solve}) = P(A_1)P(A_2\mid A_1)P(A_3\mid A_1,A_2)P(A_4\mid A_{1:3}),
\]

其中：

1. (A_1)：模型输出能被 protocol parser 接受；
2. (A_2)：agent 能完成有效的多步环境交互；
3. (A_3)：形成与问题相关且可应用的 patch；
4. (A_4)：patch 通过隐藏 verifier 并保持既有测试。

当前 a2 的失败大多发生在 (A_1) 或 (A_2)，因此最终 reward 对“是否具备代码推理能力”几乎没有提供直接证据。接口对齐应被视为观测通道的一部分，而不是等同于最终能力。研究方法上应同时报告阶段性 hazard、条件成功率和最终 reward，避免把早期协议失败误诊为知识不足。

### 5.3 反馈驱动的数据研究是带部分可观测状态的序贯决策

Researcher 无法直接观察目标模型的真实能力状态，只能通过有限任务、随机 decoding 和有损执行轨迹推断。因此，闭环更接近一个 POMDP，而不是简单的“分数下降就换数据”循环。每一轮都需要更新对多种失败假设的后验信念，再选择最有信息量或最有改进价值的数据干预。

这意味着成本预算应同时分配给两类行动：一类用于 exploitation，即训练可能提升模型的数据；另一类用于 identification，即重复评测、对照任务和 protocol probe，以减少对失败原因的不确定性。当前 1-task feedback 几乎全部用于 exploitation，没有为可靠归因保留足够的诊断预算。

### 5.4 可靠改进需要反事实对照而不只是历史最佳保存

保留 best checkpoint 可以防止部署结果退步，但不能回答“这一轮数据为什么有效”。更严格的闭环应在固定任务上同时保留当前 base、incumbent 和新 candidate，通过逐题 paired outcomes 区分：新增解决、能力保持、能力回退、协议失败和基础设施失败。必要时还要重复采样，估计同一 checkpoint 的行为分布，而不是将一次 0/1 当成确定能力。

因此，checkpoint selection 应从单一最高分扩展为带不确定性的保守决策，例如比较 paired improvement、regression risk、置信区间和成本，并在证据不足时选择继续诊断而非继续训练。

## 六、拟议开题方向

目前建议将开题方向提升为：

### 面向可靠闭环模型改进的内部—外部评估对齐与因果数据干预

核心问题可以表述为：

> 当 researcher 使用内部 evaluator 自适应地生成数据和选择 checkpoint，而最终性能由外部 official evaluator 决定时，如何识别并校准二者的偏差，使性能变化能够可靠归因于数据干预，并降低 evaluator overoptimization 与 selection regret？

该方向把“轨迹—接口对齐”保留为一个重要机制变量，但不把工程格式问题本身当作最终研究课题。初步研究问题包括：

- **RQ1：内部 evaluator 在什么条件下能预测外部 official utility？** 研究二者的 calibration、rank consistency、distribution shift 和 adaptive Goodhart effect；
- **RQ2：闭环后训练中的数据干预何时可识别？** 形式化服务版本、协议、任务和随机采样的混杂关系，给出最小对照与日志条件；
- **RQ3：分层执行轨迹能否改进失败归因和外部性能预测？** 比较只使用最终 reward 与使用 protocol、execution、patch、verifier 条件事件的 researcher policy；
- **RQ4：如何在训练和诊断之间分配有限预算？** 研究 information gain 与预期外部性能提升联合驱动的实验选择策略；
- **RQ5：如何估计一次数据干预的因果效果并安全更新 checkpoint？** 使用 paired outcomes、重复 decoding、版本指纹和不确定性感知的回退机制。

潜在贡献包括：一个 internal–external evaluator gap 的形式化与误差分解、一套区分能力变化与观测链路变化的 paired evaluation protocol、一个以信息价值和外部效用预测指导实验预算的数据研究策略，以及在 RSIBench-Data 上对 selection regret、可靠性和成本的实证评估。

## 七、下一阶段计划

1. 建立正式评测前的 tool-call protocol gate：在不修改 task repository 的 canary 中验证 native tool call、真实 tool response 和多轮历史回填；失败时将 run 标记为 evaluation-invalid，不进入能力比较；
2. 捕获并对比当前 Tinker SDK 实际渲染 prompt、tokenizer/chat-template 指纹、mini-swe-agent 版本和官方历史运行配置，定位 role-token degeneration 的具体版本差异；
3. 对固定历史成功题进行重复 decoding，估计 protocol pass rate；只在 canary 稳定后运行预注册的 Group A fidelity 与 Group B improvement 对照；
4. 重建严格、短小且无角色标记泄漏的工具监督数据，去除 base64 编辑和冗长 reasoning，再对原始轨迹、工具轨迹和精简轨迹做控制变量实验；
5. 完善每轮 experiment manifest，统一记录服务版本、数据来源、转换规则、训练参数、阶段性轨迹指标、verifier、成本和 checkpoint 选择原因；
6. 在预算允许时升级 E2B 资源，并在 serving fidelity 通过后扩大至 100 tasks 和论文级实验规模；
7. 根据校准与扩展实验结果确定开题中的核心自变量、评价指标和统计检验方案。

## 八、本周结论

本周已完成 RSIBench-Data 的缩小规模端到端复现：autonomous researcher agent 在官方 runner 框架内完成三轮数据与训练策略尝试，选择 a2 checkpoint，并通过 Harbor、E2B、Tinker 和 official verifier 完成独立最终评测。全流程正常退出、无最终评测基础设施错误，Tinker 总费用约 0.5570 美元。

当前结果证明的是**研究框架的工程组件与调用闭环可以完整运行**，而不是目标模型已经获得 benchmark 性能提升，也不代表当前评测通道已经达到论文结果可比的 serving fidelity。最重要的实验观察是：训练数据与 agent execution protocol 的表示对齐会影响模型是否产生工具调用，但少量格式转换数据带来的改善并不稳定，也不会自动转化为任务正确率提升。进一步的 Group A 和 bounded canary 将当前主要异常定位到第一个真实工具动作之前的 role-token/chat-template degeneration；Harbor infrastructure 和 verifier 可以运行，但由该通道产生的 0 分不足以单独衡量代码能力。这一差距直接引出内部—外部 evaluator 对齐、失败可识别性与 reward-hacking prevention 的研究问题。

## 九、曾出现的问题及原因

以下问题均已定位；前六项已解决或不再阻断缩小版 pipeline，第七项仍是进入可信性能比较前必须解决的校准问题：

1. **官方 raw smoke 在创建 E2B sandbox 时返回 400。** 官方默认 task timeout 为 6 小时，而 E2B Hobby 单次上限为 1 小时。当前兼容层将 timeout 作为显式环境配置贯穿 attempt 和 official eval；论文规模长时运行仍需要 E2B Pro。
2. **macOS 首次执行 setup 后提示 `uv: command not found`。** 安装脚本把 `uv` 放入用户 bin，但当前 shell 没有立即刷新 PATH。补充 PATH 并激活项目 `.venv` 后，官方环境检查通过。
3. **Codex researcher harness 启动失败。** 官方 shell 脚本使用 Bash 4 的 `mapfile`，macOS 默认 Bash 3.2 不支持。已替换为兼容 Bash 3.2 的 null-delimited array loader，相关测试通过。
4. **a1 工具格式失败。** 训练样本的轨迹表示与 mini-swe-agent 的原生 bash-tool protocol 不一致。a2 将 24 条已解决轨迹转换为 96 条原生工具监督样本后，模型能够执行实质性多步操作。
5. **a3 未形成有效评测结果。** a3 训练已完成，但其评测在剩余时间不足时被主动停止，以确保 selected checkpoint 的独立 official rerun 能在总预算内完成；最终 a2 official eval 正常完成。
6. **Researcher 末尾出现一次 TPM rate limit。** 限流发生在 `final_selection.json` 已写入之后，没有阻断 runner 的最终 checkpoint 选择和 official evaluation。
7. **Group A 与 protocol canary 高频出现 `RepeatedFormatError`。** mini-swe-agent 在三次 response 均为 `finish_reason=length` 且 `tool_calls=null` 后按设计退出；原始输出包含大量 assistant/system 结束标记和伪造 tool response。问题已定位到 Tinker sampling 后、proxy tool-call parsing 与 agent 首次 action 之间。诊断 recovery parser 已通过测试，但默认关闭，不能作为正式结果修补；下一步需固定实际 chat template 与 serving fingerprint，并以 protocol gate 阻止无效 run 污染能力评估。

此前的本地兼容性修复与零分诊断已提交至个人 fork 的 `codex/rsibench-replication` 分支，最新已推送提交为 `4fd0ef3`（`Document zero-score replication diagnosis`），未影响官方仓库。本节新增的 protocol canary 诊断与默认关闭的 recovery 实验仍在本地验证阶段，尚未作为正式复现结论推送。
