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
- 当前 67 个单元测试全部通过；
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

## 四、目前达到的复现层级

| 复现层级 | 当前状态 | 说明 |
|---|---|---|
| 代码与环境复现 | 已完成 | 官方代码、依赖、测试和云端服务已接通 |
| 单次训练—评测链路 | 已完成 | Tinker、Harbor、E2B、agent、verifier 均真实运行 |
| Autonomous research loop | 已完成（缩小规模） | 三轮数据/训练策略尝试、反馈修订和最终选择已发生 |
| 独立 official rerun | 已完成（1 task） | runner 对 selected checkpoint 独立复评 |
| 论文规模结果复现 | 未完成 | 尚未运行 100-task/完整 benchmark、4 小时评测及论文级预算 |
| 论文统计结论复现 | 未完成 | 单个任务无法验证总体提升率或 post-peak regression 等结论 |

因此，准确结论是：**论文框架的缩小版端到端复现已经跑通；论文规模的性能结果尚未复现。** 下一阶段不再是补齐基本链路，而是扩大评测规模并开展受控研究实验。

## 五、本周思考

### 5.1 最明显的瓶颈是训练轨迹与执行接口的稳定对齐

a1 到 a2 的主要变化不是增加任务数量，而是把训练监督转换为 proxy 可解析的 bash-tool 文本格式。在最初的单题评测中，模型由 473 output tokens、立即格式失败，变为 6,671 output tokens 和多步工具执行。这说明数据表示能够改变执行行为，但后续 3-task 复评显示该行为并不稳定：a2 在两题上完全没有产生工具调用，只在一题上进入多步执行，并再次因格式与命令控制问题失败。

这说明数据质量不只包括知识正确性，还包括训练轨迹与部署时 observation/action protocol 的一致性、格式纯度和行为稳定性。a2 的 96 条监督样本虽然包含 `<tool_call>` 包装，但仍保留较长 reasoning、角色标记和脆弱的 base64 编辑模式；有限 SFT 数据尚不足以稳定覆盖 base model 原有的长文本或错误动作习惯。若表示层不匹配或监督混入不良模式，模型即使接触到问题求解内容，也无法可靠地通过 agent harness 将能力转化为有效行动。

### 5.2 必须把接口能力与任务正确率分开测量

建议将评测拆为至少四层：

1. **protocol validity：** 是否输出可解析、可执行的动作；
2. **execution competence：** 是否能读取仓库、定位文件并完成多步工具操作；
3. **task correctness：** patch 是否真正解决问题并通过 verifier；
4. **generalization：** 改善能否迁移到未参与数据构造的任务。

本次 a1→a2 的单条 trajectory 曾显示前两层改善，但 3-task 复评没有证明这种改善具有稳定性，且 official score 仍为 0，不能据此宣称软件工程能力提升。反过来，只看二元 score 也会丢失“无工具调用”“工具调用后命令失控”和“patch 未通过测试”三种不同失败机制。

### 5.3 反馈利用应被建模为带噪声的序贯决策

Researcher 每轮需要从少量且昂贵的反馈中判断：失败来自数据内容、表示协议、训练超参数、agent 策略还是基础设施。单题二元结果方差很高，容易促使 agent 对噪声过拟合。因此，下一轮数据选择应结合 score、轨迹结构、invalid action、工具调用深度、verifier 信息、成本与历史 checkpoint，而不是只依据总分。

### 5.4 “发现最佳 checkpoint”与“可靠地保留它”是两个问题

允许研究过程探索并退步是合理的，但最终部署不应无条件使用最后一次尝试。RSIBench-Data 同时记录 best observed、final attempted 和 selected checkpoint，正是在区分搜索能力与选择能力。本轮 researcher 选择 a2 而非最后训练的 a3，也验证了 checkpoint selection 是框架中的独立决策环节。

## 六、拟议开题方向

目前建议将开题方向收敛为：

### 面向代码智能体后训练的轨迹—执行接口对齐与闭环数据优化

核心问题可以表述为：

> 如何从代码智能体的执行轨迹中自动诊断失败层级，并生成与实际 agent protocol 对齐的训练数据，使有限预算下的后训练改进更稳定、可解释且可保留？

初步研究问题包括：

- **RQ1：轨迹—接口对齐如何影响可执行性与最终任务正确率？** 比较原始对话轨迹、格式转换轨迹和严格原生 tool-call 轨迹；
- **RQ2：结构化失败归因能否提高下一轮数据干预的命中率？** 将失败区分为 infrastructure、protocol、planning/tool-use、reasoning 和 verification/termination；
- **RQ3：多信号反馈是否优于单一 benchmark score？** 联合使用 verifier、trajectory、invalid-action rate、completion time、token/cost 和 checkpoint 行为差异；
- **RQ4：如何在小样本噪声下进行可靠 checkpoint selection？** 研究 incumbent preservation、重复评测、置信区间、回退和成本约束。

潜在贡献包括：结构化 agent failure taxonomy、自动轨迹规范化方法、反馈驱动的数据修复策略，以及具有历史最佳保护的低成本 checkpoint 搜索机制。

## 七、下一阶段计划

1. 将评测从 1 个任务扩展到固定的 5–10 个任务，先建立可重复的 base/a1/a2 对照；
2. 重建严格、短小且无角色标记泄漏的工具监督数据，去除 base64 编辑和冗长 reasoning，再对原始轨迹、工具轨迹和精简轨迹做控制变量实验；
3. 完善每轮 experiment manifest，统一记录数据来源、转换规则、训练参数、轨迹指标、verifier、成本和 checkpoint 选择原因；
4. 在预算允许时升级 E2B 资源，按官方配置扩大至 100 tasks、并发执行和更长评测时限；
5. 在一个完整 benchmark setting 上复现实验，再讨论与论文报告分数的可比性；
6. 根据扩展实验结果确定开题中的核心自变量、评价指标和统计检验方案。

## 八、本周结论

本周已完成 RSIBench-Data 的缩小规模端到端复现：autonomous researcher agent 在官方 runner 框架内完成三轮数据与训练策略尝试，选择 a2 checkpoint，并通过 Harbor、E2B、Tinker 和 official verifier 完成独立最终评测。全流程正常退出、无最终评测基础设施错误，Tinker 总费用约 0.5570 美元。

当前结果证明的是**研究框架与实验协议可以完整运行**，而不是目标模型已经获得 benchmark 性能提升。最重要的实验观察是：训练数据与 agent execution protocol 的表示对齐会影响模型是否产生工具调用，但少量格式转换数据带来的改善并不稳定，也不会自动转化为任务正确率提升。3-task debug 进一步将 0 分定位到工具协议不稳定、轨迹序列化污染和命令控制失败，而非基础设施或 verifier 故障。这一差距为“轨迹—执行接口对齐与闭环数据优化”提供了明确的研究切入点。

## 九、曾出现的问题及原因

以下问题均已定位，并且不改变“缩小版完整 pipeline 已跑通”的最终状态：

1. **官方 raw smoke 在创建 E2B sandbox 时返回 400。** 官方默认 task timeout 为 6 小时，而 E2B Hobby 单次上限为 1 小时。当前兼容层将 timeout 作为显式环境配置贯穿 attempt 和 official eval；论文规模长时运行仍需要 E2B Pro。
2. **macOS 首次执行 setup 后提示 `uv: command not found`。** 安装脚本把 `uv` 放入用户 bin，但当前 shell 没有立即刷新 PATH。补充 PATH 并激活项目 `.venv` 后，官方环境检查通过。
3. **Codex researcher harness 启动失败。** 官方 shell 脚本使用 Bash 4 的 `mapfile`，macOS 默认 Bash 3.2 不支持。已替换为兼容 Bash 3.2 的 null-delimited array loader，相关测试通过。
4. **a1 工具格式失败。** 训练样本的轨迹表示与 mini-swe-agent 的原生 bash-tool protocol 不一致。a2 将 24 条已解决轨迹转换为 96 条原生工具监督样本后，模型能够执行实质性多步操作。
5. **a3 未形成有效评测结果。** a3 训练已完成，但其评测在剩余时间不足时被主动停止，以确保 selected checkpoint 的独立 official rerun 能在总预算内完成；最终 a2 official eval 正常完成。
6. **Researcher 末尾出现一次 TPM rate limit。** 限流发生在 `final_selection.json` 已写入之后，没有阻断 runner 的最终 checkpoint 选择和 official evaluation。

本地兼容性修复已提交至个人 fork 的 `codex/rsibench-replication` 分支，提交 `66cd234`（`Support macOS Codex research runs on E2B Hobby`），未影响官方仓库。
