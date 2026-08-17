# 周进展报告：RSIBench-Data 复现与递归自我改进研究思考

**汇报人：** Estelle  
**日期：** 2026 年 8 月 17 日  
**主题：** RSIBench-Data 的方法理解、工程复现与开题方向探索

## 一、本周工作目标

本周围绕论文 *RSIBench-Data: Benchmarking Data-Centric Research for Recursive Self-Improvement* 展开，主要目标有三点：

1. 理解论文所定义的 data-centric recursive self-improvement 问题，以及它与一般模型微调、自动调参和端到端自我改进的区别；
2. 复现论文公开代码中的 Tinker 训练、Harbor 评测和 E2B 隔离执行链路；
3. 在有限预算下完成一个缩小版闭环，并据此识别可进一步研究的理论与方法问题。

## 二、论文方法的理解

论文研究的核心并不是“模型直接修改自己的权重”，而是让一个 LLM researcher agent 根据目标模型的失败证据，自主研究下一轮训练数据策略。其基本闭环为：

```text
研究假设 → 数据合成与验证 → 固定 SFT 训练 → checkpoint 评测
    ↑                                             ↓
    └────────────── 评测反馈与策略修订 ──────────────┘
```

从理论上看，该系统包含两个学习层次：

- 对象层学习：训练数据通过 SFT 改变 target model；
- 元层学习：researcher agent 根据 checkpoint 反馈改变下一轮数据研究策略。

论文真正考察的是第二层，即 agent 能否将模型失败证据转化为有效的数据干预。为隔离这一研究能力，论文固定了 base model、训练后端、serving path、评测环境、verifier、评分协议和资源预算，只允许 agent 在约束范围内改变数据来源、数据表示、验证过滤、curriculum、mixture 以及部分白名单训练配置。

论文的主实验包含 4 个 frontier researcher agents 与 6 个 benchmarks，共 24 个实验 setting。每个 setting 的名义预算为 16 小时和 500 美元 Tinker 费用。最终结果不仅关注 official score，还分析 first valid、best observed、final attempted 和 selected checkpoint，以衡量 agent 的发现能力、反馈利用能力和 checkpoint 保留能力。

## 三、本周复现进展

### 3.1 代码与环境

- 已从官方仓库 `https://github.com/evolvent-ai/RSIBench-Data` 获取代码；
- 本地工作目录为 `/Users/estelle/Documents/ChatGPT/self-evolving`；
- 当前基于官方提交 `4c807610243e7b481d382c5ed360c71c79a22f61`；
- 已建立独立复现分支 `codex/rsibench-replication`；
- 已配置 Tinker 与 E2B 访问凭据；
- 完成项目测试，当前 67 个单元测试全部通过。

### 3.2 Harbor + E2B + Tinker 推理链路

已完成 Harbor + E2B + Tinker 端到端推理线路，真实路径为 `Harbor → E2B task sandbox → Tinker proxy → Tinker model sampling → verifier`。当前 proxy 使用可正常工作的 Tinker SDK runtime，并在 Harbor job 生命周期内自动 keepalive；长任务期间 proxy 不会因初始 timeout 到期而提前销毁。

端到端 SWE-Bench smoke test 的最终结果为：

- Harbor trial 正常完成；
- E2B 无基础设施错误；
- Tinker 实际消耗 3,828 input tokens 和 12,288 output tokens；
- 估算采样费用约 0.0123 美元；
- verifier 正常返回结果。

这证明评测请求能够从 Harbor 进入 E2B task sandbox，经独立 proxy 调用 Tinker 模型，并将执行结果交给 official verifier。基础设施线路是否走通与模型最终得分是两个独立问题。

### 3.3 Tinker LoRA 训练链路

已完成两次真实训练验证。

第一次使用 1 条样本和 1 个 LoRA step，验证了：

- messages JSONL 能够被正确转换为 Tinker Datum；
- LoRA checkpoint 可以成功保存；
- `tinker://.../sampler_weights/...` checkpoint 可以在 E2B proxy 中重新加载和采样。

第二次围绕 AIME 的 Terminus-2 行为接口构造了 8 条原创、非 AIME 的数学训练记录，重点监督：

- 输出合法、简洁的 Terminus-2 JSON；
- 完成必要的数学推理；
- 通过单一命令将整数写入 `/app/answer.txt`；
- 设置 `task_complete=true` 并及时停止。

本次训练配置和结果为：

| 项目 | 结果 |
|---|---:|
| 训练样本 | 8 条 |
| LoRA steps | 24 |
| 处理训练 tokens | 3,006 |
| 训练时间 | 171 秒 |
| 估算训练费用 | 0.00322 美元 |
| `loss:sum` | 约 139.92 降至 0.74 |

### 3.4 缩小版闭环评测

为适配 E2B Hobby 的资源边界，本周进行了明确标记的缩小实验：

- AIME evaluation tasks：1；
- decoding attempts：1；
- agent turns：1；
- 输出上限：512 tokens；
- task sandbox 上限：600 秒。

训练后的 checkpoint 成功走完 `Tinker LoRA → saved checkpoint → E2B proxy → Harbor/Terminus-2 → E2B task sandbox → verifier` 全线路，并获得以下结果：

- 29 秒完成 Harbor 全流程；
- 0 个 Harbor infrastructure errors；
- 821 input tokens、229 output tokens；
- verifier 正常运行并返回有效结果；
- 估算采样费用约 0.00050 美元；
- 单题 reward 为 0。

因此，本轮实验已经完成训练、checkpoint 保存、模型服务、agent 执行和 verifier 评分的闭环。单题 reward 为 0，说明当前 checkpoint 在该题上未得到正确答案；单个任务不足以形成统计意义上的数学能力结论。

## 四、与论文正式实验的差距

当前工作完成的是基础设施验证和人工驱动的 miniature loop，还不是论文对 autonomous researcher agent 的完整复现。主要差距包括：

1. 当前数据假设和训练集由我人工设计，论文中应由 researcher agent 在 runner 中自主完成；
2. 当前只进行一个训练 attempt，论文允许 agent 在预算内进行多轮搜索和策略修订；
3. 当前 AIME 只评测 1 个任务、1 次 decoding，论文使用完整 30 题且每题进行 4 次 decoding；
4. 当前使用 512-token 缩小输出上限，论文正式配置为 4,096；
5. 当前没有配置论文所需的独立 researcher API endpoint 和固定 Claude Opus 4.8 rollout endpoint；
6. 当前 E2B Hobby 环境不能完全支持论文正式长时评测；
7. 尚未执行历史 checkpoint 比较、final selection 和独立 official rerun。

因此，本周结果不能与论文表格中的正式分数直接比较，也不能用于验证论文的 14/24 改进比例或 78.26% post-peak regression 结论。

## 五、本周思考

### 5.1 数据研究能力不等于数据生成能力

论文表面上研究 synthetic data，实质上研究的是一个序贯决策问题。高质量 researcher agent 不仅要生成样本，还需要完成：

```text
失败归因 → 可干预能力假设 → 数据设计 → 质量验证
→ 训练结果解释 → 下一轮策略修订 → checkpoint 选择
```

其中最困难的环节可能不是生成数据，而是判断“为什么上一次训练没有产生预期行为变化”。相同的 0 分可能来自：

- 知识或推理能力不足；
- 数据没有表达目标能力；
- 数据格式与评测 agent 不匹配；
- 训练没有充分吸收数据；
- checkpoint 具有目标能力但未遵守工具协议；
- 评测基础设施失败。

如果不能区分这些原因，增加数据量可能只会扩大错误干预。

### 5.2 需要分离能力提升与接口对齐

本周缩小实验显示，训练后模型能从长时间无法完成评测，变为 29 秒内产生可执行结果，但数学 reward 仍为 0。这说明至少需要分开测量：

1. protocol validity：能否产生合法动作；
2. completion reliability：能否在预算内完成任务；
3. task correctness：最终答案是否正确；
4. generalization：改善能否迁移到未见任务。

如果只观察单一 aggregate score，前两项的重要改进可能被 0 分完全遮蔽；反过来，格式改善也不能被误称为能力提升。

### 5.3 反馈不天然带来改进

论文发现 agent 能够偶尔发现强 checkpoint，却不能稳定地利用后续反馈继续提升。这里可能同时包含两个问题：

- search failure：下一轮没有产生更好的候选；
- selection failure：已经产生过更好的候选，却没有正确保留或选择。

因此，一个可靠的自我改进系统需要同时具备探索能力和单调部署机制。即使允许新实验退步，最终保留的 incumbent checkpoint 也不应无条件退步。

### 5.4 复现性与持续运行的基础设施存在张力

论文通过固定云端服务提高实验内部一致性，但也引入了 API 版本、付费权限、服务可用性和长时 sandbox 等外部依赖。本周遇到的 Tinker SDK 版本失配表明：即使代码和随机种子保持不变，外部服务变化仍可能破坏复现。

因此，未来此类 benchmark 可能需要同时记录：

- SDK 和服务端版本；
- 模型与 tokenizer 的实际解析版本；
- template/image digest；
- API 行为和 timeout policy；
- 基础设施错误与模型错误的独立统计。

## 六、拟议开题方向

基于论文和本周复现，我目前认为最值得深入的方向是：

### 面向递归自我改进的可诊断数据研究 Agent

可将核心问题表述为：

> 如何使 LLM researcher agent 从有限、带噪声且可能包含基础设施故障的 checkpoint 反馈中，正确识别可干预的能力缺口，并设计能够稳定提升目标行为的数据策略？

该方向不把重点放在生成更多 synthetic data，而放在建立一个可诊断、可验证、可回退的数据研究策略。

初步可以包含三个研究问题：

#### RQ1：分层失败归因能否提升数据干预的有效性？

将失败分解为：

- infrastructure failure；
- protocol/interface failure；
- planning/tool-use failure；
- task-knowledge/reasoning failure；
- verification/termination failure。

比较“直接根据总分生成下一批数据”和“先完成结构化归因再生成数据”两种 researcher policy。

#### RQ2：多信号反馈是否优于单一 benchmark score？

研究 agent 是否应同时利用：

- aggregate score；
- verifier outcome；
- trajectory structure；
- invalid action rate；
- completion time；
- token/cost；
- checkpoint 与 base 的行为差异。

目标是判断哪些反馈组合最能预测下一种数据干预是否有效。

#### RQ3：如何实现可靠的 checkpoint 搜索与保留？

设计带有 incumbent preservation、回退、停止规则和成本意识的搜索策略，使实验候选可以退步，但最终选择满足：

\[
S(\theta^*_{t+1}) \geq S(\theta^*_t)
\]

并进一步研究该单调性在小样本评测噪声下应如何定义，例如使用置信区间、重复评测或多指标约束。

### 预期贡献

如果沿这一方向推进，可能形成以下贡献：

1. 一个区分基础设施、接口和任务能力失败的结构化诊断体系；
2. 一个基于多信号反馈的数据策略选择方法；
3. 一个具有历史最佳保护和成本约束的 checkpoint 搜索机制；
4. 在 RSIBench-Data 缩小设置及至少一个完整 benchmark setting 上的实证评估；
5. 对“发现能力”和“可靠改进能力”之间差距的机制性解释。

## 七、下周计划

1. 建立论文协议与本地实现的逐项对照表，锁定一个可完成的正式 setting；
2. 配置 researcher agent 和独立 rollout model，使数据研究过程由 agent 自主执行，而不是人工代替；
3. 将训练、评测、错误分类、成本和 checkpoint 选择统一记录到实验 manifest；
4. 扩展非 AIME、可执行验证的数学训练数据，并引入 held-out validation；
5. 在 5--10 个固定任务上重复 base/checkpoint 对照，避免单题结论；
6. 实现第一版 failure taxonomy 和 incumbent checkpoint selection；
7. 根据初步实验结果收敛开题题目、研究问题和评价指标。

## 八、本周阶段性结论

本周已完成 RSIBench-Data 核心训练与评测基础设施的真实打通，并完成一次低成本的数据干预闭环。实验表明，少量行为对齐数据能够显著改善 agent 接口遵循和执行可靠性，但这不等同于 benchmark 能力提升。

更重要的认识是：递归自我改进的关键瓶颈可能不是模型能否生成训练数据，而是 researcher agent 能否正确解释失败、选择合适的干预、识别真实改善，并在带噪反馈和有限预算下保留历史最佳结果。这一问题可进一步发展为面向可诊断性、反馈利用和可靠搜索的数据研究 Agent 方向。

## 九、当前情况与历史问题说明

### 9.1 当前情况

目前核心线路已经完成并通过真实运行验证：

```text
messages JSONL
→ Tinker LoRA SFT
→ tinker:// saved checkpoint
→ E2B Tinker proxy
→ Harbor agent
→ E2B task sandbox
→ official verifier
→ result.json 与成本记录
```

最新真实 AIME 验证在 30 秒内完成，Harbor infrastructure errors 为 0，Tinker 实际处理 821 input tokens 和 265 output tokens，verifier 正常返回结果。代码侧 67 个单元测试全部通过。因此，当前状态是：**训练和评测工程链路已经走通，下一阶段问题是如何提升 researcher agent 的数据研究能力和 checkpoint 的任务正确率。**

### 9.2 曾出现的问题及原因

复现过程中曾出现两个基础设施问题，但目前均已修复：

1. **Tinker proxy 初始化无返回。**原因是原 E2B template 固定的 Tinker SDK `0.22.3` 与当前服务环境不兼容。将 proxy runtime 更新为已验证可用的 `0.25.0` 后，base model 和 LoRA checkpoint 均可正常加载与采样。
2. **长任务中出现 `sandbox was not found`。**原因是 proxy sandbox 使用一次性 timeout，可能在 Harbor 执行、验证或收集 artifacts 完成前到期。现已将周期性 keepalive 接入 Harbor job 生命周期；keepalive 失败时会立即报告基础设施错误并取消 job。该修复已通过自动化测试和真实 60 秒 proxy timeout 实验验证。

以上问题属于外部服务版本与 sandbox 生命周期管理问题，不是 Tinker 训练、Harbor 评测或 E2B task execution 的方法设计本身未实现。
