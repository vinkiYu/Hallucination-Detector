# AGENT.md — 0110 客服回复幻觉检测 工程决策记录

> 本文件记录开发过程中的**用户要求、关键架构决策与变更**，作为开发的"宪法"。
> 任何重要变更都需追加到本文件。开发原则：**先问后做、文档先行、结果可验证**。

---

## 1. 用户要求（开发宪法，不可违反）

| # | 要求 | 落实方式 |
|---|------|---------|
| R1 | **正式开发前撰写 AGENT.md**，记录要求与工程架构 | 即本文件，开发第一个产物 |
| R2 | **正式动工前先提问**，后续任何不清楚处/策略选择必须先问用户 | 已通过 AskUserQuestion 完成 4 轮确认；遇到新分歧点继续提问 |
| R3 | **读完所有文档后给出两选题分析 + 选择理由** | 已完成（见对话记录），选定 **0110 幻觉检测** |

---

## 2. 选型决策（用户已确认）

| 决策项 | 选择 | 理由 |
|--------|------|------|
| **任务** | 0110 客服回复幻觉检测 | 有 ground_truth 可算硬核指标（P/R/F1）；技术路径稳；叙事冲击力强 |
| **LLM 提供商** | DeepSeek（国内） | 用户选择，OpenAI 兼容接口 |
| **检测模式** | 真实 API（用户提供 Key） | 用户选择，检出率真实可信 |
| **检测策略** | 多轮 + 交叉验证 | 用户选择，提升检出率与准确率 |
| **交付目标** | 本地 + 提交 GitHub | 用户选择，不部署线上 |
| **技术栈** | Python（纯标准库） | 见下方 §4 架构变更说明 |

---

## 3. DeepSeek 接入约定

- **Base URL**: `https://api.deepseek.com`
- **Chat 端点**: `/v1/chat/completions`（OpenAI 兼容）
- **模型名**: `deepseek-chat`（服务端实际路由到 `deepseek-v4-flash`）
- **Key 管理**: 写入 `.env` 的 `DEEPSEEK_API_KEY`，`.env` 已加入 `.gitignore`，**永不提交 GitHub**
- **调用验证**: 2026-07-09 已实测联通，返回结构为标准 OpenAI chat.completion

---

## 4. 架构决策与变更记录（核心）

### 变更 #1（2026-07-09）: 放弃 openai SDK，改用纯 Python 标准库

**背景**：环境存在代理异常（`URL can't contain control characters`），`pip install openai python-dotenv` 在官方源、清华源、清空代理后均失败。

**决策**：**整个项目零第三方依赖**，仅用标准库 `urllib.request` + `json` + `os` + `re` + `statistics`。

**验证依据**：已用 `urllib.request` 成功调通 DeepSeek API 并拿到完整 JSON 响应。

**影响 / 收益**：
- ✅ 任何 Python 3.6+ 环境可直接 `python main.py` 运行，无需 `pip install`
- ✅ 评审者 clone 后无需配环境即可复现，交付更友好
- ✅ `.env` 解析改为标准库手动读取（约 10 行代码）
- ⚠️ 需自行处理 HTTP 错误码、重试、超时、JSON 解析（已在 LLM 客户端封装）

**风险**：标准库写法不如 SDK 简洁，但本项目规模小（20 条样本），完全可控。

---

## 5. 幻觉分类体系（taxonomy）— 见 taxonomy.py

8 类（按"行为本质"而非"内容领域"分类），每类附严重度。详见 `src/taxonomy.py` 与 README。

---

## 6. 工程架构

```
0110_solution/
├── AGENT.md                 # 本文件：决策记录
├── README.md                # 交付说明（指标/方法/检出率/AI工具使用）
├── .gitignore               # 屏蔽 .env / __pycache__ 等
├── .env                     # DeepSeek Key（不提交）
├── requirements.txt         # 空（无第三方依赖）或注明"零依赖"
├── data/
│   ├── replies.json         # 原始 20 条（从 0110 复制）
│   └── ground_truth.json    # 人工标注（从 0110 复制）
├── src/
│   ├── llm_client.py        # DeepSeek 调用封装（urllib，含重试）
│   ├── taxonomy.py          # 幻觉分类体系定义
│   ├── detector.py          # 多轮 + 交叉验证检测流水线
│   ├── evaluator.py         # P/R/F1 vs ground_truth
│   └── report.py            # 报告生成（控制台 + JSON + Markdown）
├── main.py                  # 入口：跑检测 → 评估 → 生成报告
└── results/
    ├── detections.json      # 逐条检测结果
    ├── evaluation.json      # 整体 P/R/F1 + 漏检/误报清单
    └── report.md            # 可读报告（最差 case 分析）
```

**数据流**：
```
replies.json ──► detector（LLM 多轮）──► detections.json
                                              │
ground_truth.json ─────────────────────► evaluator ──► evaluation.json + report.md
```

---

## 7. 检测流水线策略（多轮 + 交叉验证）

1. **第 1 轮（精筛）**：对每条 reply，让 LLM 判断"回复是否与知识库一致 / 是否含知识库不支持的事实声明"，输出 `{is_hallucination, conflict_points}`。
2. **第 2 轮（分类）**：仅对第 1 轮判为幻觉的，让 LLM 从 taxonomy 中归类 + 给出冲突证据 + 严重度。
3. **交叉验证**：对第 1 轮结果做 N=3 次独立采样（不同 temperature / seed 思路），多数投票定最终标签，降低单次抖动。
4. **对负样本（判为非幻觉）额外加固**：因为只有 2 条真负样本，误报代价高，对"判为无幻觉"的结果增加一次确认调用。

> 成本：约 20×3 + 悬疑若干 ≈ 80-100 次 API 调用，DeepSeek 费用可忽略。

---

## 8. 评估口径

- **二分类指标**（is_hallucination）：Precision / Recall / F1 / Accuracy
- **漏检（FN）清单** + **误报（FP）清单**：逐条列 id 与原因
- **多分类一致性**（仅对真幻觉样本）：预测类型 vs 标注类型的一致率（h20 信息遗漏这类边界 case 重点分析）

---

## 9. 待办 / 风险

- [x] h20「信息遗漏」、h04/h08「政策偏差(部分对)」是检测灰色地带，重点观察是否漏检/误判
- [x] 只有 2 条负样本 → 精确率数字需在 README 诚实说明样本不平衡
- [x] 报告需含"最易误判 case 分析"章节

---

# 🔁 第二轮迭代（2026-07-09）：性能优化 + 多模式 + 开箱即用

## 10. 第二轮用户需求

| # | 需求 | 落实方案 |
|---|------|---------|
| N1 | **耗时太长**（20条≈10分钟），需大幅优化 | 并发 + 规则预筛（见 §11/§12）|
| N2 | 支持**纯规则 / 规则+LLM** 多模式，用户自主选择 | 三种检测模式 `--mode rule\|llm\|hybrid`（见 §12）|
| N3 | **开箱即用**：clone 后用脚本即可运行 | `.env.example` + 首次交互引导 + `run.py`/`start.bat`/`start.sh`（见 §13）|

## 11. 变更 #2：性能优化（根因分析 → 并发改造）

**根因测量**（`test_concurrency.py` 实测，DeepSeek 并发无限流）：
| 并发度 | 12次调用耗时 | 加速 |
|--------|------------|------|
| 串行 | 69.1s | 1× |
| 并发4 | 17.6s | 3.9× |
| 并发8 | 11.4s | 6.1× |

**两大串行瓶颈**：
1. case 之间串行（20条接力）
2. 单条内多次 LLM 调用串行（投票3次+分类+确认）

**优化措施**：
- **case 间并发**：`ThreadPoolExecutor` 并发度=8 跑 20 条
- **投票并发**：Stage A 的 3 次投票改并发（3串行→1次）
- **目标**：LLM 模式 500s → ~70-90s；hybrid 模式 → ~30-40s

## 12. 变更 #3：三种检测模式

```
--mode rule    : 纯规则（零API费用、秒级，精度受限）
--mode llm     : 纯LLM（精度最高，优化版并发）
--mode hybrid  : 规则+LLM（默认，推荐）
```

**规则引擎**（`src/rule_engine.py`）可秒判：
- 能力越界：知识库"无/未接入接口" + 回复声称已查询/操作
- 参数冲突：回复数字/版本与知识库直接冲突
- 政策冲突：知识库"不支持X" vs 回复"支持X"

**hybrid 策略**：规则先判 → 高置信命中直接采纳 → 不确定的走 LLM 复核分类。
默认模式 = **hybrid**（用户已确认）。

## 13. 变更 #4：开箱即用（用户确认方案）

- **`.env.example`**：Key 模板，用户复制成 `.env`
- **首次运行交互引导**：无 `.env`/Key 为空时，提示输入并写入 `.env`
- **一键脚本**：`run.py`（跨平台）+ `start.bat`（Win）+ `start.sh`（Linux/Mac）
- **`--demo` 模式**：无需 Key，直接展示已跑好的 `results/` 结果

---

## 14. 项目结构（更新）

```
0110_solution/
├── AGENT.md / README.md
├── .env.example            # 【新】Key 配置模板
├── .env                    # 不入库
├── requirements.txt        # 空
├── run.py                  # 【新】一键入口（建venv+引导Key+跑）
├── start.bat / start.sh    # 【新】平台启动脚本
├── main.py                 # 改造：--mode/--demo 参数
├── data/  results/
└── src/
    ├── llm_client.py       # 改造：增加并发批量调用
    ├── rule_engine.py      # 【新】规则引擎
    ├── taxonomy.py / evaluator.py / report.py
    └── detector.py         # 改造：三模式 + case并发 + 投票并发
```

---

# 🔁 第三轮迭代（2026-07-09）：交互流程重构

## 15. 变更 #5：交互流程重构（用户痛点）

**痛点**：原 run.py 输入 Key 后立即开始检测，但用户此时还没提供要检测的数据文件，流程不完整。

**新交互流程**（用户已确认顺序）：
```
1. 检查 Python 版本
2. 数字菜单选择检测模式（rule/hybrid/llm）    ← 选模式在前
3. 提供 JSON 文件
   - replies.json  ：必需（用户选本地文件，或用自带默认）
   - ground_truth.json：可选（有则算检出率，无则只检测）
4. 输入 API Key（仅 llm/hybrid 需要；rule/demo 可跳过）
5. 开始检测
```

**关键决策**（用户已确认）：
| 决策点 | 选择 |
|--------|------|
| JSON 文件来源 | 用户选本地文件（支持用自己的数据），自带数据作默认 |
| 文件需求 | replies 必需 + ground_truth 可选 |
| 流程顺序 | Python → 选模式 → 选JSON → 输入Key → 检测 |
| 模式选择 | 交互式数字菜单 |

## 16. 变更 #6：支持自定义数据文件

- `main.py` 新增 `--replies <path>` 和 `--ground-truth <path>` 参数
- `run.py` 把用户选的文件路径透传给 main.py
- ground_truth 缺失时：跳过 P/R/F1 计算，只输出检测结果（不报错）

## 17. 项目结构（v3）

```
0110_solution/
├── ...
├── run.py                  # 重构：5步交互流程
├── main.py                 # 改造：--replies/--ground-truth 参数 + gt可选
└── ...
```

---

# 🔁 第四轮迭代（2026-07-09）：输出目录整理 + 提示强化

## 18. 变更 #7：输出结果目录重构（用户已确认方案）

**旧结构**（扁平，多次运行会覆盖）：
```
results/
├── detections.json
├── detections_hybrid.json
├── evaluation.json
└── ...
```

**新结构**（按运行时间分文件夹 + 文件类型子目录，保留历史不覆盖）：
```
results/
└── 20260709_153012_hybrid/      # {时间戳}_{模式}
    ├── detections/
    │   └── detections.json
    ├── evaluation/
    │   └── evaluation.json      # 无gt时此目录不存在
    └── report/
        └── report.md            # 无gt时为 summary.txt
```

**规则**：
- 时间戳格式 `YYYYMMDD_HHMMSS`
- 文件夹名 = `{时间戳}_{mode}`
- 文件类型分三个子目录：detections / evaluation / report
- 无 ground_truth 时：不创建 evaluation/ 目录，report/ 下放 summary.txt

## 19. 变更 #8：强化 replies 必需 / ground_truth 可选 的提示

- 第3步交互文案明确标注「必需」「可选」
- run.py 和 main.py 的帮助文本同步强化

---

# 🔁 第五轮迭代（2026-07-09）：文件校验与异常处理

## 20. 变更 #9：文件校验强化（新增 src/validator.py）

**原有缺口**：run.py 只校验"文件存在 + .json 后缀 + JSON 可解析"，但缺：
- 两个文件传反（replies↔ground_truth 填错）→ 字段缺失崩溃
- 字段缺失（replies 缺 knowledge_base / gt 缺 is_hallucination）
- 数据为空 / 非数组结构

**新增三层校验**（`src/validator.py`，run.py 和 main.py 共用）：
| 层级 | 检查项 |
|------|--------|
| L1 结构 | 是否为非空 list 数组 |
| L2 字段 | replies 必含 `id/user_question/system_reply/knowledge_base`；gt 必含 `id/is_hallucination` |
| L3 传反检测 | 用字段特征判断：含 system_reply→疑似replies；含 is_hallucination→疑似gt。填错时给明确提示 |

**行为**（用户已确认）：
- 不自动纠正，检测到不匹配给明确报错（如"该文件缺少 system_reply 字段，请检查是否把两个文件填反"）
- 交互模式(run.py)：报错后要求重输
- 命令行模式(main.py)：报错后退出
- 两者都给清晰错误信息
