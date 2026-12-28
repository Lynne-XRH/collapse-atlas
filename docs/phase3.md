# 四赛道复现与发布

语言、博弈、代码和视觉分别回答不同问题。总览卡片给出各赛道的题数、样本量与来源，不合成跨赛道总分。三个新增赛道各有四道双语题，无需向量服务、浏览器渲染器或视觉模型来计分。运行环境沿用 Python 3.10+ 与项目现有依赖。命令从项目根目录执行。

## 离线复现

首次运行先安装 `python -m pip install -e ".[dev]"`。以下命令针对新批次 `demo3`。已有同名语言批次且已完成分析与导出时，跳过前三行，避免替换盲测编号。

```sh
collapse-atlas synthetic --run-id demo3
collapse-atlas analyze --run-id demo3 --backend tfidf-svd --bootstrap 200 --seed 42
collapse-atlas export-web --run-id demo3 --projection pca
collapse-atlas synthetic-tracks --run-id demo3 --bootstrap 200 --seed 42
collapse-atlas analyze --run-id demo3 --backend tfidf-char --snapshot char --bootstrap 200 --seed 42
collapse-atlas cross-check --run-id demo3 --metrics-a data/analysis/demo3/metrics.json --metrics-b data/analysis/demo3/snapshots/char/metrics.json
cd web
npm ci
npm run build:arena -- --run-id demo3
npm run build -- --run-id demo3
npm run preview
```

`synthetic-tracks` 自动生成并分析中文题面、默认干预下的重复、多样和含非法输出三种控制组。每题每组 30 条，合计 1,080 条。重复执行时仅复用字节一致的夹具，遇到不同数据会停止。`phase1` 的 240 条语言样本与上述三轨各自独立。四类样本都用于离线流程检查，不能据此评价任何真实模型。

| 赛道 | 题库 | 测量口径 |
| --- | --- | --- |
| 语言 | [A1–D6](../prompts/prompts_v1.yaml) | [语义多样性与审计](math.md) |
| 博弈 | [G1–G4](../prompts/games_v1.yaml) | [经验混合策略与最优反制](math.md) |
| 代码 | [K1–K4](../prompts/code_v1.yaml) | [隐藏用例、运行边界、AST 条件多样性](code-track.md) |
| 视觉 | [V1–V4](../prompts/svg_v1.yaml) | [安全 XML、64 × 64 栅格与拓扑熵](svg-track.md) |

## 从真实采样接入

使用全新批次，先按 [采样说明](sampling.md) 配置服务、授权凭据和预算。`sample` 与真实后端的 `analyze` 可能收费。以下命令是独立示例，`example_chat` 应替换成自己的模型键。默认同时发出中英文请求，`--samples` 表示每个组合累计所需的回复数。`--max-tokens` 可覆盖配置的单条输出上限。`--prompt-ids` 可选取子集。

```sh
collapse-atlas sample --run-id pilot3 --track language --models example_chat --samples 30 --prompt-ids B2 --interventions default high_temp verbalized_sampling random_anchor
collapse-atlas sample --run-id pilot3 --track game --models example_chat --samples 30
collapse-atlas sample --run-id pilot3 --track code --models example_chat --samples 30 --max-tokens 2048
collapse-atlas sample --run-id pilot3 --track svg --models example_chat --samples 30 --max-tokens 2048
collapse-atlas analyze-tracks --run-id pilot3 --bootstrap 1000 --seed 42
```

- 省略 `--track` 的 `sample` 仍用原语言题库与 `data/raw/<run_id>/`。其他赛道按 `data/raw-tracks/<track>/<run_id>/<model_key>.jsonl` 独立断点续采，不共用语言审计规则。网络失败不进入分母。拒答、截断和概率包装解析失败保留在分母，按非法或未通过处理。
- `analyze-tracks` 读取有数据的非语言赛道，输出 `data/analysis/<run_id>/tracks.json`。指定 `--track code` 等参数时只替换该赛道的结果。自定义题库时，采样与分析都传入相同的 `--prompts` 路径。预先设置的题号对应固定评分器。不同语种、题目、模型及干预分开计算，同一赛道禁止合成与真实记录混用。
- **代码判题会执行受限的 Python 样本。** 独立进程、AST 白名单和两秒超时属于应用层限制。外部不可信样本应在无密钥、断网、非特权、资源受限的容器或虚拟机内分析。参见[隔离边界](code-track.md)。网页只展示转义后的代表解法。视觉样本经过 XML 重建和构建期复检，仅以图像方式加载，详情提供净化后的源码。可视语义和 V4 禁画对象仍需人工判断。
- 语言干预面板按同模型、同题、同语种对齐。温度仅在请求显式记录且组内一致时显示。未采样组不补零。归一化 VS 用有效样本计算，`clean_rate` 使用全部回复，差值相对默认组计算。没有默认组时不显示差值。

## 两个向量后端

真实对照至少需要两个模型共同覆盖同一语言题目与干预。首先以 `config/models.yaml` 生成主分析和图谱，再用第二份配置的 `embedding` 段指定另一套后端、模型或版本。配置文件和 API 密钥只留在本地。

```sh
collapse-atlas analyze --run-id pilot3 --config config/models.yaml
collapse-atlas export-web --run-id pilot3
collapse-atlas analyze --run-id pilot3 --config config/second.yaml --snapshot secondary
collapse-atlas cross-check --run-id pilot3 --metrics-b data/analysis/pilot3/snapshots/secondary/metrics.json
```

未指定 `--metrics-a` 时读取主 `metrics.json`。`--snapshot` 把第二份指标和向量放在独立目录，主图谱与盲测编号保持不变。命令核对原始数据摘要、题库摘要、分组及有效回复序号，输出 `data/analysis/<run_id>/crosscheck.json`。结果含模型分数、平均名次、绝对漂移、Spearman ρ、Kendall τ-b、逐题对照和单题最大排名漂移，具体计算见[数学附录](math.md)。

`cross-check --run-id pilot3 --demo` 可以单独生成字面字符对照 `crosscheck.demo.json`，不覆盖真实报告。任一后端是离线控制、任一输入含合成数据时，报告只进入方法页的演示栏。真实栏无数据时显示缺测。两种本地 TF-IDF 只能检验字面表征及实现，不能据此判断真实语义向量偏差。

## 静态包

完整研究站需要同批次的语言 `metrics.json`、`atlas.json` 和 `arena.json`。三轨与交叉验证可按需附加，缺少数据时展示相应空态。构建脚本只按固定文件名读取分析结果，白名单筛选公开字段，附入 `dist/data/metrics.json`。其中 `tracks` 按赛道提供 `synthetic`、`n_boot`、`seed`、`n_raw`、题面与各组统计，`demo_check` 和 `crosscheck` 分开保存。只向主站提供公开信息。发布前应人工复核原文及代码是否含个人信息或自报身份。

直接进入 `#arena` 仅请求匿名候选池。正式盲测只发布 `web/dist-arena/`，在收票期内隔离研究站。独立构建不读取任何分析数据，不附带主站模块、向量、原始日志或答案表。不要把项目根目录或 `data/analysis/` 部署为静态资源。详见[构建与验收说明](../web/README.md)。
