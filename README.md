# collapse-atlas

**开放题还有多少种解法？** 在同一题上独立采样多次，分别观察有效语义维度（Vendi Score）、最大簇份额、博弈纳什熵、代码算法流派与 SVG 构图多样性。保留不合格回答与筛查理由，方便回查样本。

- **在线交互图谱与盲测（16 模型 · 15,844 份真实样本）**：https://plain-dream-a9c1.xrhxrh23.workers.dev/
- **双向量复核（`gemini-embedding-2` vs `gemini-embedding-001`）**：Spearman `ρ = 0.9853` / Kendall `τ = 0.9333`
- **完整原始采样数据**：见本仓库 Releases（`v1.0`）附件

Phase 1–3 提供命令行采样、四赛道分析（语言 / 博弈 / 代码 AST / SVG 几何）和静态数据导出。题库包含 24 道中英双语开放题与 12 道非语言题。结果依赖题目、采样设置、向量空间与筛查规则，不代表单一维度的模型智商排名。

[静态图谱与盲测](web/README.md) · [三条非语言赛道与双向量交叉验证](docs/phase3.md) · [Phase 3 验收](docs/verification-phase3.md)

## 五分钟离线复现

在仓库根目录使用 Python 3.10 或更新版本。以下命令使用 POSIX shell。Windows PowerShell 将激活行换为 `.venv\Scripts\Activate.ps1`。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pytest -q
collapse-atlas synthetic --run-id demo
collapse-atlas analyze --run-id demo --backend tfidf-svd --bootstrap 1000 --seed 42
collapse-atlas export-web --run-id demo --projection auto
collapse-atlas synthetic-tracks --run-id demo
collapse-atlas cross-check --run-id demo --demo
```

也可先用 `python -m pip install -r requirements.txt`，再执行 `python -m pip install -e .` 安装命令行入口。离线演示不需要令牌。`synthetic` 只往空的运行目录写入数据，复用演示结果可从 `analyze` 开始。`tfidf-svd` 仅用于管线验证，它对字词重叠敏感，不能代替多语言语义模型。

| 本地文件 | 用途 |
|---|---|
| `data/raw/demo/*.jsonl` | 240 条中英文对照回复 |
| `data/analysis/demo/metrics.json` | 指标、置信区间、审计结果和中心样本 |
| `data/analysis/demo/vectors.npy` | 分析时的向量快照，导出时无需再次嵌入 |
| `data/web/demo/atlas.json` | 联合投影、模型身份及样本原文 |
| `data/web/demo/arena.json` | 独立部署的匿名候选池 |
| `data/analysis/demo/arena-key-*.json` | 每次导出的私有映射，封存至揭盲时 |

## 接入真实服务

复制 `config/models.example.yaml` 为 `config/models.yaml`，复制 `.env.example` 为 `.env`。使用示例协议时，填入服务地址、真实部署 ID、环境变量及按百万 token 计的输入输出美元单价。采样密钥和嵌入密钥可分别配置。先确认服务商的授权、数据处理和预算要求。以下命令可能产生费用。

```sh
collapse-atlas verify --models example_chat --report data/verify.json
collapse-atlas sample --run-id pilot --models example_chat --prompt-ids B2 --samples 3
collapse-atlas analyze --run-id pilot --bootstrap 1000
collapse-atlas export-web --run-id pilot
```

`verify` 向每个选定模型发出三个探针。`sample` 默认跑中英两种语言，指定 `--samples 3` 表示每个组合累计三条。去掉 `--prompt-ids` 即运行全题库。默认一模型、24 题、双语、每格 30 条为 1,440 次请求，额外干预会增加请求数。真实采样使用新的运行 ID，保留完整配置和版本信息。各子命令均支持 `--help`。

- 嵌入 API 使用 `embedding.backend: api`。会将去重后非空的回答发送至指定端点，包括需要在图谱上展示的异常回复。
- 本地或托管权重使用 `python -m pip install -e ".[local]"`，将后端改为 `sentence-transformers`，将 `model` 设为模型目录或模型仓库 ID。托管权重首次使用可能下载，建议固定 `revision`。本地模型变更时递增 `cache_version`。
- 可选 `python -m pip install -e ".[zh,umap]"`。`--tokenizer jieba` 启用中文词典，`--projection auto` 优先 UMAP，缺包则选择 PCA。固定演示方法可用 `--projection pca`。
- 盲测期间只交付 `arena.json`。图谱、原始回复、分析目录和答案表都能帮助识别来源。发布前还要检查回答中的自我署名或敏感信息。

## 研究与复核

[数据与公式规范](docs/spec-v1.md) · [采样与探针](docs/sampling.md) · [数学定义](docs/math.md) · [审计规则](docs/patterns.md) · [验证记录](docs/verification-phase1.md) · [双语题库](prompts/prompts_v1.yaml)
