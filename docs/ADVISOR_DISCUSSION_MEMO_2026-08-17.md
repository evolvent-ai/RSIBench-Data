# 导师讨论备忘录：从 RSIBench-Data 复现到可靠闭环自我改进

**日期：** 2026 年 8 月 17 日

**用途：** 组会/导师讨论，不作为最终实验结论
**核心问题：** Internal–External Evaluator Alignment for Reliable Recursive Self-Improvement

## 1. 一页结论

本周已完成 RSIBench-Data 的缩小版端到端工程复现：researcher agent 能在官方 runner 中自主构造数据、调用 Tinker LoRA SFT、通过 Harbor/E2B 评测多个 checkpoint、选择 checkpoint，并完成独立 official rerun。工程链路已经成立，但当前 checkpoint 在小样本 SWE-bench Verified 上没有获得 resolved improvement。

进一步诊断显示，问题不应只被描述为“工具格式没有对齐”。更一般的科学问题是：闭环内部用于指导数据生成和 checkpoint selection 的指标，与最终外部 official evaluator 之间存在偏差；同时，模型服务、协议、采样和执行环境会共同影响观测结果，使一次数据干预的效果难以识别。

拟讨论的研究主张是：

> 闭环模型改进的可靠性受限于 internal evaluator 对 external utility 的预测能力。自适应 researcher 会反复优化内部代理指标，从而放大 evaluator mismatch。通过 paired controls、fidelity probes、分层轨迹指标和不确定性感知的实验选择，可以降低错误归因、proxy overoptimization 和 checkpoint selection regret。

## 2. 已完成的复现

### 工程层面

- 官方仓库、个人 fork 和独立分支已建立；
- Tinker、E2B、Harbor、mini-swe-agent、verifier 全链路真实运行；
- 73 个单元测试通过；
- macOS Bash 3.2 与 E2B Hobby timeout 兼容性问题已修复；
- 缩小版 autonomous researcher loop 在约 53 分钟内完成三轮 attempts 和独立 official rerun；
- tamper audit 为 clean。

### 研究运行

Researcher 使用公开 SWE-smith resolved trajectories 构造训练数据：

| Attempt | 策略 | 结果 |
|---|---|---|
| a1 | 24 条长轨迹，24 training steps | 工具格式失败，score 0 |
| a2 | 转换为 96 条 bash-tool targets，96 steps | 一次评测出现多步执行，最终被选择；score 0 |
| a3 | 更精简的 96 条 targets | 训练完成，评测为给 official rerun 留时间而停止 |

Attempts 与 official rerun 的 Tinker 费用约 0.5570 美元。

## 3. 关键异常证据

### 3-task Base/a2 配对

- Base：0/3；三个任务均在有效工具调用前用满 12,288 completion tokens；
- a2：0/3；两题无可解析工具调用，一题进入多步执行但发生角色泄漏、错误命令和上下文膨胀；
- 两组均为 0 Harbor errors；隐藏 FAIL_TO_PASS tests 正常运行但失败。

这三题在官方 100-task base 记录中原本都是失败题，因此 0/3 本身不能说明系统异常。

### Group A fidelity test

随后预先固定五个官方历史 base-resolved tasks，每个来自不同 repository：

| Task | 官方历史 Base | 当前 Base | 当前失败模式 |
|---|---:|---:|---|
| Astropy 14539 | 1 | 0 | RepeatedFormatError，12,288 output tokens |
| Django 16255 | 1 | 0 | RepeatedFormatError，8,257 output tokens |
| Pytest 7982 | 1 | 0 | RepeatedFormatError，12,288 output tokens |
| Requests 1142 | 1 | 0 | RepeatedFormatError，12,288 output tokens |
| SymPy 24539 | 1 | 0 | RepeatedFormatError，12,288 output tokens |

结果为当前 Base 0/5，Harbor errors 为 0，费用约 0.0574 美元。当前 official decoding limit 与官方历史命令一致：每次最多 4,096 output tokens、temperature 1.0、top-p 0.95、top-k 20、step limit 200。

该结果说明当前运行无法复现官方历史成功行为，但还不能唯一确定原因。候选解释包括：

1. 单次 temperature-1 sampling 的高方差；
2. 合法动作出现在 4,096-token 截断之后；
3. 当前 Tinker 模型 alias、tokenizer 或 chat template 与历史运行不同；
4. proxy parser 与实际生成序列之间存在协议漂移；
5. mini-swe-agent/runtime 版本差异改变了 prompt 或容错行为。

### Bounded protocol canary

在 `pytest-dev__pytest-7982` 上进一步运行了 step limit 3、sandbox timeout 600 秒的隔离 canary，保留官方 4,096-token decoding 参数。运行正常结束、Harbor errors 为 0，但三次 response 均为 `finish_reason=length`、`tool_calls=null`，最终在 agent 第一个真实动作之前退出为 `RepeatedFormatError`。

原始生成中出现 0 个 `<tool_call>` 开始标签、313 个 `</assistant>`、23 个 `</system>`，以及伪造的 tool response。这将异常范围收窄至 tokenizer/chat-template/serving 与 proxy parser 的接口，而不是 patch verifier。单次格式错误可能是正常采样噪声，但 Group A 0/5 均出现同类错误，说明当前频率异常。在 protocol canary 稳定前，这些 task score 应标记为 evaluation-invalid，而不能用于 Base–checkpoint 能力归因。

## 4. 从工程现象到理论问题

### 4.1 Internal–external evaluator gap

令内部选择指标为 \(\widehat J_{\mathrm{int}}(\theta)\)，外部真实效用为 \(J_{\mathrm{ext}}(\theta)\)。Researcher 根据内部反馈选择：

\[
\hat\theta = \arg\max_{\theta \in \Theta_T}\widehat J_{\mathrm{int}}(\theta),
\]

但真正关心的是 \(J_{\mathrm{ext}}(\hat\theta)\)。当两个 evaluator 的排序不一致时，可定义 selection regret：

\[
R_T = \max_{\theta \in \Theta_T} J_{\mathrm{ext}}(\theta)
- J_{\mathrm{ext}}(\hat\theta).
\]

RSIBench-Data 的 post-peak regression 可能不仅来自搜索策略不足，也可能来自内部 evaluator 对外部效用的噪声估计和排序错误。

### 4.2 Adaptive Goodhart effect

该问题不同于静态 train/test shift：internal evaluator 被 researcher 反复、自适应地查询，并用于生成下一轮数据。即使初始 proxy 与 external objective 有一定相关性，迭代优化也可能选择性放大 proxy 的误差，使 internal improvement 与 external improvement 脱钩。

### 4.3 因果可识别性

一次观测可以表示为：

\[
Y_t = F(M_0,D_t,C_t,V_t,P_t,E_t,\epsilon_t),
\]

其中数据干预 \(D_t\)、训练配置 \(C_t\)、实际服务版本 \(V_t\)、协议 \(P_t\)、环境 \(E_t\) 和采样噪声 \(\epsilon_t\) 都影响结果。若后五项未固定或未记录，则无法把 \(Y_{t+1}-Y_t\) 可靠归因于数据策略。

## 5. 候选研究方向

### 面向可靠闭环模型改进的内部—外部评估对齐与因果数据干预

候选研究问题：

1. internal evaluator 在什么条件下能够校准并排序 external utility？
2. adaptive optimization 如何放大 evaluator mismatch？
3. 分层 trajectory signals 能否比单一 reward 更准确地预测 external success？
4. 如何在“训练以提高性能”和“诊断以减少不确定性”之间分配预算？
5. 如何通过 paired base/incumbent/candidate evaluation 估计数据干预的因果效果？
6. 如何在服务或协议漂移下实现安全的 checkpoint selection？

候选贡献形式：

- 一个 internal–external evaluator gap 的形式化和误差分解；
- 一个 adaptive evaluator overoptimization 的理论或经验界限；
- 一套 paired、multi-fidelity、drift-aware evaluation protocol；
- 一个基于 external-utility posterior 与 information gain 的 researcher policy；
- 在 RSIBench-Data 多 benchmark、多 researcher setting 上的验证。

## 6. 下一步实验

### Experiment 1：Fidelity calibration

- 在同一官方历史成功题上重复 decoding；
- 保存 raw generation；
- 进行 4,096/8,192/16,384 output-limit diagnostic ablation；
- 记录 tokenizer、chat template、Tinker runtime、mini-swe-agent 和 proxy 版本；
- 判断 0/5 来自 sampling、censoring 还是 serving/protocol drift。

### Experiment 2：Internal metric calibration

对固定任务同时记录：protocol validity、有效 tool turns、patch existence、visible-test result、hidden verifier 和成本，测量各内部指标对 external success 的 calibration、AUROC 和 rank correlation。

### Experiment 3：Paired intervention study

在预注册的相同任务上比较 Base、incumbent 和 candidate；使用重复 decoding 估计：

- improvement：0→1；
- preservation：1→1；
- regression：1→0；
- unchanged：0→0。

### Experiment 4：Evaluator-aware researcher

比较三种 policy：只使用 aggregate reward、使用多层 trajectory metrics、使用不确定性与 information gain 主动选择下一实验。评价 external score、selection regret、单位成本改进和后峰值回退。

## 7. Reward-hacking prevention matrix

核心判据为：若内部指标改善而外部效用不升，即 \(\Delta J_{int}>0\) 且 \(\Delta J_{ext}\leq 0\)，则可能发生 proxy exploitation。必要条件应设计为 gate，而不是可以被其他高分抵消的加分项。

| 风险 | 容易被优化的内部信号 | 外部损害 | 预防/检测 |
|---|---|---|---|
| Protocol gaming | tool-call 数、trajectory 长度 | 动作可解析但任务未解决 | protocol 只作 validity gate；另报 hidden verifier |
| Activity gaming | shell steps、tokens、运行时间 | 冗长操作替代有效修复 | 有效 edit/test/patch 条件率；成本惩罚 |
| Visible-test overfitting | 本地测试通过 | hidden tests 失败或产生回归 | hidden FAIL_TO_PASS + PASS_TO_PASS；held-out repos |
| Evaluator exploitation | 内部 judge 高分 | official utility 不升 | 独立 external evaluator；定期 audit 与 evaluator rotation |
| Selection hacking | 从大量 noisy trials 挑最高分 | winner's curse、不可复现 | 预注册任务；重复 decoding；置信下界选择 |
| Regression hiding | 新增解决数 | 丢失原有能力 | paired Base/incumbent/candidate；显式 1→0 指标 |
| Infrastructure masking | aggregate score | 协议/服务故障被当作能力失败 | infra→protocol→action→patch→verifier 分层 gates |
| Data leakage | 训练集或 visible artifacts 得分 | hidden generalization 失真 | 数据 provenance、task-level dedup、tamper audit |

候选安全选择规则是：在 protocol/integrity gates 全部通过后，最大化 external utility 的保守置信下界，同时约束 regression risk、hacking risk 与成本，而不是直接选择内部平均分最高的 checkpoint。

## 8. 希望导师重点讨论的五个问题

1. 以 evaluator alignment 为主线，是否比以 trajectory/tool alignment 为主线更有学术价值？
2. 理论入口应侧重 adaptive Goodhart、causal identifiability，还是 noisy best-arm/checkpoint selection？
3. 顶会级贡献是否必须给出理论界限，还是形式化 + 新算法 + 多 benchmark 实证足够？
4. External evaluator 在实验中应完全隐藏，还是允许用独立 validation evaluator 学习 calibration？
5. 第一篇工作应集中在 SWE agent，还是跨 SWE、terminal、math 展示普适性？

## 9. 当前不能声称的结论

- 不能声称复现了论文的性能结果；
- 不能声称 a2 提高了目标模型能力；
- 不能仅凭 0/5 断言官方代码错误；
- 不能把单次 trajectory 变长解释为能力提升；
- 不能在 fidelity 未校准前把 Base/a2 差异归因于训练数据。

当前最稳健的结论是：工程闭环已经复现；Base serving fidelity 与 protocol canary 尚未通过。当前观测暴露了 internal–external evaluator mismatch 与运行 fidelity 不确定性，下一步应先建立可识别的对照和 protocol gate，再继续训练干预。
