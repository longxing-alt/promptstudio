# Changelog · PromptStudio

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/)，格式参考
[Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)。

## [Unreleased]

大赛提交前的评审加固，本轮改动集中在**可验证性**与**兼容性**。

### 修复

- **Web UI 无法在 Python 3.8 / 3.9 启动**：pydantic 模型使用了 PEP 604 语法
  （`dict | None`），而 README 与 requirements 声明支持 3.8+、CI 矩阵也跑 3.8，
  **导致 CI 的 3.8 一格必然失败**。已改为 `typing.Optional[X]`。
- **requirements.txt 内容与项目不符**：实际写的是「DataForge 依赖清单 / dataforge.py」，已更正。
- **9 个冲突词永远不会触发（死规则）**：`parse_prompt` 的归类顺序是
  style → camera → lighting → quality，都不命中才落进 `subject`；
  而冲突检测只看 `sp.style` / `sp.lighting`。因此凡是**不在对应词表里**的
  冲突词，都会落进 `subject`，让对应规则**永远无法触发**——用户真写了也检不出冲突。
  已核实并补齐 9 个词：

  | 冲突对 | 原不可达词 | 归属 |
  |---|---|---|
  | 极简 vs 繁复/华丽 | `繁复` `baroque` `华丽` | 补入 `LEXICON['style']` |
  | 写实 vs 动漫 | `卡通` `cartoon` | 补入 `LEXICON['style']` |
  | 素描 vs 油画 | `oil painting` | 补入 `LEXICON['style']` |
  | 逆光 vs 顺光 | `front light` | 补入 `LEXICON['lighting']` |
  | 夜晚 vs 白天 | `白天` `daylight` `正午` | 补入 `LEXICON['lighting']` |

- **刻意移除 `intricate`**：原「极简 vs 繁复」冲突对里的 `intricate`
  语义是「细节精致」而非「繁复」，且已归入 `LEXICON['quality']`。
  「极简而精致」是完全自洽的搭配，判为风格冲突属误报。

### 新增

- **规则有效性对比实验 `benchmark.py`**（零依赖）
  - 20 条**人工标注**的提示词，期望规则集按创作经验标注，**与实现无关**，无循环论证
  - 逐条规则报 TP / FP / FN，**不只报总分**——用总分掩盖某条规则失效是常见手法
  - **单列误报率**：误报比漏检更致命（创作者会因此失去信任）
  - 「速查表基线」作为**构造对照**（代表多数创作者的默认检查习惯），
    报告中已明确标注为「本文件构造的对照，非真实产品」
  - 输出 `benchmark_report.md`：逐规则表现、语料级明细、能力矩阵、行为自证、**已知局限**
  - **结构性守卫 `unreachable_conflict_words()`**：扫描全部冲突词，
    任何一词无法进入 style/lighting 即在「行为自证」中标红。
    本次修复后该守卫从「直接删掉一条规则」升级为「一类 bug 的常态化防线」
  - 语料新增《风格冲突（极简 vs 繁复）》与《光照冲突（逆光 vs 顺光）》两条回归用例
- **CI 加固**：新增 `webui-smoke` 作业，在 Python 3.8/3.9/3.10/3.12 上**实际构造**
  全部 pydantic 模型，防止该类兼容性 bug 静默回归
- **CI 规则有效性实验**：主矩阵直接运行 `benchmark.py`

### 变更

- README 新增「对比实验」章节
- requirements.txt 补注 benchmark.py 为零依赖

### 修复（benchmark 自身）

- **硬编码语料下标**：原 `behavior_checks()` 用 `CORPUS[8]`、`CORPUS[13]`
  等固定下标取语料，往`CORPUS` 插入新条目会让下标整体错位，
  而**错位不报错**，只会静默地拿错语料去验证。
  已改为 `corpus_text("名称片段")` 按名查找。

### 文档

- 报告「已知局限」小节改为如实区分**已修复**与**仍存在**的能力边界：
  已修复——冲突规则可达性（9 个死词）；仍存在——R11 依赖固定词表、
  R03 只数词不看语义

---

## [0.1.0] - 2026-09-17

首个公开版本，用于 2026 上海开源软件应用创新大赛提交。

### 新增

- 核心引擎（提示词工作流工作台），**零第三方依赖**（仅使用 Python 标准库）
- Web UI（基于 FastAPI 的单文件应用）
- 自动化评测脚本，**76 项断言全部通过**
- MIT 开源协议
- README（含问题背景、技术方案、验证数据、提交接口、Roadmap）
- 作品介绍文档（含 PDF 导出）
- 贡献指南（CONTRIBUTING.md）
- 依赖清单（requirements.txt）



### PromptStudio 专项能力

- 结构化解析：六维拆解（主体/风格/镜头/光照/画质/负面），中英双语 100+ 词典，参数自动抽取
- 提示词诊断：12 条规则（完整度 7 + 一致性 4 + 可复现 1），三维评分模型
- 改进版生成：补齐维度 + 去重 + 剔除模糊词 + 消解冲突 + 写入参数 + 超长裁剪
- 工作流编排：4 个预设（文生图/图生图/ControlNet/批量变体），Kahn 拓扑排序 + 静态检查
- 确定性构图预览：提示词维度驱动构图参数，同 seed 逐字符一致
- 多模型适配：5 个模型档案，token 超限按优先级裁剪 + 负面提示词转译 + 采样器推荐

### 实测数据

- 完整提示词得分 100/100（零 error 级发现）
- 冲突提示词 47 分，正确检出 R08/R09/R11 并生成改进版
- 长提示词在 SD1.5 上从 283 token 裁剪至 76（不超 77 上限）



### 已知限制

- 核心引擎为纯规则实现，不含机器学习模型
- Web UI 需要 fastapi / uvicorn / pydantic（核心引擎不需要）
- 仅支持中文与英文输入

---

## 版本规划

详见 README 中的 Roadmap 章节。

| 版本 | 计划 |
|---|---|
| v0.2 | 生态对接与功能扩展 |
| v0.3 | 引入更强的能力（详见 README） |
| v0.4 | 高级特性 |
| v1.0 | 平台化 |
