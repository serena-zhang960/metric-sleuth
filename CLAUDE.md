# metric-sleuth 项目说明

## 项目是什么
MetricSleuth：电商经营归因分析 Agent。业务人员用中文提问，Agent 自动查库、多步下钻，
既回答"是多少"，也回答"为什么"（例："11 月 GMV 为什么下降？" → 按地区、品类、因子逐层拆解 → 找到原因）。
这是用来找"后端 + Agent"方向实习的简历项目，重点是技术深度和可量化的评测结果。

## 协作规矩（必须遵守）
- 全程用中文交流。
- 重要的设计决策（表结构、架构、技术选型取舍）由用户决定：列出方案和利弊，让用户选，不要擅自决定。
- 琐碎的、有惯例可循的事（命名、常规配置、git/uv/docker 等命令操作）直接处理，不要让用户一步步推导。
- 项目代码由用户自己写，不要替用户写业务代码。
  - 写代码之前，先讲清楚这一步需要的知识点（是什么、为什么、怎么用），用户学完再动手。
  - 用户卡住时给提示或思路，不直接给完整代码。
  - 用户写完后帮忙审查：指出 bug、隐患、不规范的地方，说明原因，让用户自己改。
  - 例外：迭代 0 数据生成脚本（`src/metric_sleuth/datagen/`）的剩余部分由 Claude 编写，
    用户不逐行学习；写完后说明它做了什么、怎么运行、怎么验证。
    从迭代 1 开始，恢复"用户自己写、Claude 讲解和审查"的方式。
- 执行会修改 git 历史、删除文件、推送到远程的操作前，先说明要做什么。

## 技术栈
- Python 3.12，用 uv 管理依赖：装包用 `uv add`，运行用 `uv run`，不要用 pip。
- FastAPI、SQLAlchemy 2.0（异步）+ Alembic、MySQL 8.4、Redis + arq
- 大模型：DeepSeek / 通义千问，通过 LangChain 调用（DeepSeek 用 langchain-deepseek 的 `ChatDeepSeek`，
  千问用 langchain-openai 的 `ChatOpenAI` 加 `base_url`）；用哪家由 `.env` 的 `LLM_PROVIDER` 决定
- sqlglot（SQL 校验）、Chroma（向量检索）、pandas、Streamlit
- 全部服务用 Docker Compose 运行
- Agent 用 LangGraph 实现。迭代 3 先花一两天手写一个最小的 Agent 循环作为学习练习，弄懂原理，
  再用 LangGraph 写正式版（原迭代 9 的"LangGraph 重构"已取消，提前到迭代 3）

## 目录约定
- `data/generated/`：脚本生成的模拟数据（不提交）
- `data/scenarios/`：异常场景配置，手写（提交）
- `evals/datasets/`：评测问题 + 标准 SQL，手写（提交）
- `evals/reports/`：评测报告（不提交）
- `logs/`：日志（不提交）

## 安全
- API Key、数据库密码只放在 `.env`，绝不写进代码，绝不提交。
- `.env.example` 只写变量名，需要提交。
- `.gitignore` 已配置好，新增文件时注意不要把密钥或大文件提交上去。

## 本机环境
- Windows 11 + PowerShell，项目在 `E:\yonghu\program\python_program\metric-sleuth`
- Docker Desktop（WSL 2）。本机的 MySQL80 服务已改为手动启动，WSL 里的 Redis 已关闭自启，
  3306 和 6379 端口留给 Docker 使用。

## 当前进度
完整迭代计划和进度见 `docs/ROADMAP.md`（全速推进，目标 2 月中旬完成迭代 0～8）。
当前：迭代 1（最小 Text-to-SQL）。迭代 0 已完成。
