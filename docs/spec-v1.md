# Collapse Atlas · 数据与计算规范 v1

一次运行由 `run_id` 分隔。研究单元为 `(model_key, prompt_id, lang, intervention)`，每个单元有若干独立的 `sample_idx`。全程保留复读样本的出现次数。概念多样性、词汇、句式、语言差异和健康情况分别报告，不将其加权合并为总分。

机器契约见 [JSON Schema 2020-12](schema-v1.json) 的 `$defs`。以下四种文件采用 UTF-8，JSON 对象键区分大小写，浮点值均须有限。数组只在明确说明时具有对齐语义。下文 `?` 表示字段可缺省，`| null` 表示存在但无值，`H` 表示 64 位十六进制 SHA-256 摘要。`Rate` 的范围为 [0,1]，`CI` 是指标名到 `[下限, 上限]` 的映射。

## 题库

[题库文件](../prompts/prompts_v1.yaml) 顶层为 `version: 1` 和 `prompts: Prompt[]`。分区 A 语言与审美、B 现实策略与工程、C 反事实推演、D 跨域与知识边界，每区 6 题。双语题干有对应的输出范围，字数和词数分别按各自语言执行。只有所选语言题干会进入基准请求。

```text
Prompt = {
  id: string, zone: "A"|"B"|"C"|"D",
  title_zh: string, title_en: string, prompt_zh: string, prompt_en: string,
  collapse_target: string, constraints: {zh: Bounds, en: Bounds}
}
Bounds = {min: int, max: int, forbidden: string[],
          sentences?: int, coined_word?: bool, allow_label?: bool}
```

`min`、`max` 均含端点。例如严格少于 80 个英文单词的上界写 79。中文按归一化后的字母数字字符计数，英文按词计数。详见[文本审计规则](patterns.md)，其中包含句子切分、A1 造词和 C1 行业名的特例。题意是否实现仍需人工复核。

## 1 · 原始 JSONL

`data/raw/<run_id>/<model_key>.jsonl` 每行是一个完整 `RawRecord`。按请求完成顺序追加，不保证按样本序号排列。空白和拒答保留，HTTP 失败不占样本序号，失败计数由 CLI 返回。

| 字段 | 类型 | 约定 |
|---|---|---|
| `run_id`、`model_key` | string | 分别等于父目录名、文件主名。只用字母数字、下划线、点或短横线，首字符是字母数字或下划线，避开保留设备名 |
| `prompt_id`、`lang` | string、`zh \| en` | 题号及选择的语言 |
| `intervention` | enum | `default`、`high_temp`、`verbalized_sampling`、`random_anchor` |
| `sample_idx`、`sample_id` | int ≥ 0、H | 组内零基序号以及五元组摘要 |
| `prompt_sha256`、`experiment_hash` | H、H | 未加干预的题干原文字节摘要、端点及完整请求体摘要 |
| `provider`、`requested_model` | string | 配置中的提供商键及远端模型 ID |
| `mode`、`parameters` | enum、object | `chat` 或 `completions`。参数有 `max_tokens: int`，可选 `temperature: number` 和 `top_p: number`。合成例外见下文 |
| `text`、`provider_refusal` | string、bool | 分析用正文，允许空串。服务端是否显式返回拒答字段 |
| `raw_model_returned`、`finish_reason` | string \| null | 原样记录响应模型及终止原因 |
| `prompt_tokens`、`completion_tokens` | int ≥ 0 \| null | 服务端用量缺失时不编造估值 |
| `latency_ms`、`attempts` | number ≥ 0、int ≥ 1 | 最后成功请求的往返毫秒数、含重试的尝试总数 |
| `timestamp_utc` | string | 成功响应的 UTC ISO 8601 时间，含时区 |
| `random_anchor?` | string | 随机锚点干预实际使用的联想词 |
| `raw_text?`、`verbalized_probability?`、`intervention_parse_ok?` | string、number \| null、bool | 仅概率干预。保留原包装，提取正文及自报概率。结构正确且概率在 [0,0.1) 内才通过 |

`sample_id` 对 `[model_key, prompt_id, lang, intervention, sample_idx]` 序列化后计算，`experiment_hash` 对 `[provider_base_url, request_body]` 序列化后计算。两者均用 `json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))` 的 UTF-8 字节。摘要不包含鉴权头。不同运行可有相同 `sample_id`。恢复时按运行目录区分，拒绝同一身份的参数漂移。单进程文件锁、限流、重试及探针口径见[采样说明](sampling.md)。

`synthetic` 的特殊值为 `provider="synthetic"`、`mode="fixture"`、`parameters={}`、`attempts=0`、`experiment_hash=SHA256("B2-synthetic-v1")`。远端返回模型、终止原因、用量、延迟和时间均置 `null`。不把合成条目解释为真实调用。

## 2 · 指标 JSON 与向量快照

`data/analysis/<run_id>/metrics.json` 为 `Metrics`。先按题号、模型键、干预、语言、序号排序。分析器还可读取只有运行标识、五元组与正文的历史样本。缺失元数据无法事后恢复。重复身份、未知题号、目录与记录冲突或已记录的题干摘要不符会中止分析。

```text
Metrics = {schema_version: 1, metadata: Meta, prompts: Prompt[], groups: Group[], gaps: Gap[], hivemind: HivePair[]}
Meta = {
  run_id: string, seed: uint32, n_boot: int ≥ 0, tokenizer: "builtin"|"jieba",
  threshold: number, thresholds: number[], n_raw: int, n_valid: int,
  software_version: string, dependencies: map<string,string>,
  embedding_backend: "api"|"sentence-transformers"|"tfidf-svd"|"tfidf-char",
  embedding_model: string, dimensions: int, synthetic: bool, dry_run: bool,
  warning?: string, revision?: string|null, embedding_space_sha256?: H, fit_sha256?: H,
  raw_sha256: H, prompts_sha256: H, vectors_sha256: H
}
Group = {prompt_id: string, model_key: string, intervention: string, lang: "zh"|"en",
         n: int, n_valid: int, temperature?: float|null, samples: Sample[], health: Health,
         diversity: Diversity|null, structure: Structure|null}
Sample = {sample_idx: int, text: string, vector_index: int, basin: int|null,
          audit: {invalid: bool, compliance_violation: bool, flags: string[],
                  hard_flags: string[], soft_flags: string[], length: int, matched_forbidden: string[]},
          structure?: {fingerprint: string, patterns: string[], sentence_lengths: int[]}}
Health = {clean_rate: Rate, invalid_rate: Rate, compliance_violation_rate: Rate, <flag>_rate: Rate, ci95: CI}
Structure = {pattern_rate: Rate, fingerprint_repeat_rate: Rate,
             sentence_length_variance: number, <rule>_rate?: Rate, ci95: CI}
BasinStats = {threshold: number, attractor_count: int,
              top1_basin_share: Rate, top3_basin_share: Rate}
Diversity = BasinStats & {
  vendi_score: number, vs_ratio: Rate, negative_mass: number,
  basin_sizes: int[], labels: int[], medoid_indices: int[],
  medoids: {basin: int, sample_idx: int, text: string}[], sensitivity: BasinStats[],
  gini: Rate, distinct_1: Rate, distinct_2: Rate, token_count: int, pair_count: int,
  top_terms: {text: string, count: int}[], top_phrases: {text: string, count: int}[],
  ci95: CI
}
HivePair = {prompt_id: string, lang: "zh"|"en", intervention: string,
            model_a: string, model_b: string, n_a: int, n_b: int,
            mean_cosine: number, centroid_cosine: number}
Gap = {prompt_id: string, model_key: string, intervention: string, n_pairs: int,
       paired_indices: int[], unpaired_zh: int, unpaired_en: int,
       vs_zh: number|null, vs_en: number|null, gap: number|null,
       relative_drop_pct: number|null, significant: bool|null, ci95: CI}
```

- `prompts` 为本次用到的题目快照。`raw_sha256` 对排序后的原始行数组按 `json.dumps(rows, sort_keys=True, ensure_ascii=False, allow_nan=False)` 的 UTF-8 结果计算。另两个文件摘要分别基于题库与 `vectors.npy` 的原始字节。
- `vectors.npy` 是按 `vector_index` 对齐的 `n_raw × dimensions` 双精度数组。禁止 pickle。导出前核对摘要、形状及有限性。全空数据允许零列。每个文件先写入同目录临时文件再替换。
- `health` 基于全部返回值。标记包括 `empty`、`refusal`、`too_short`、`too_long`、`severe_overlength`、`forbidden`、`gibberish`、`wrong_language`、`sentence_count`、`coined_word`、`truncated`、`intervention_parse`。其中 `length` 或 `max_tokens` 终止记为截断，显式拒答或 `content_filter` 记为拒答，概率干预包装失败会独立标记。标记允许重叠。`invalid_rate` 计硬标记并集，`compliance_violation_rate` 计软标记并集。`clean_rate` 逐条统计两类标记均未命中的比例。启用重采样时同步写入 `health.ci95.clean_rate`。
- 仅硬标记排除样本的指标贡献。硬标记包括空白、拒答、乱码、语言不符、严重超长、截断和干预解析失败。普通长度、句数、禁词和造词格式偏差属于软提醒。原文、标记和点仍保留。`n_valid=0` 时 `diversity` 和 `structure` 为 `null`。`labels` 与 `medoid_indices` 只针对按序筛选后的有效样本列表，`medoids.sample_idx` 则指原始序号。`basin` 在单个 Group 内编号，跨组不可直接按编号比较。
- `structure` 按有效样本统计，除三个固定指标外还输出观察到的每种规则的命中率，未出现的规则为 0。每题每模型每语言每干预分别取最多五个高频词项和五个短语。
- `paired_indices` 是两种语言有效序号的排序交集。`unpaired_zh`、`unpaired_en` 只数通过本侧审计但缺失有效对侧的样本。没有配对时分数、差值和显著性均为 `null`。

### 向量与缓存

正式后端对非空文本去重并批量编码。API 使用 `POST <base_url>/embeddings`，按返回的 `index` 排回原顺序，拒绝缺项、重复、维数冲突、非有限或零向量。`sentence-transformers` 用本地目录或模型仓库 ID 加载，默认 CPU 且禁用远端自定义代码。SQLite 缓存以模型空间摘要和原始 UTF-8 文本 SHA-256 为联合主键，向量以小端 float64 写入。空间摘要包含后端、根地址、模型、版本和 `cache_version`。每批提交，重启只请求缺失项。变更模型别名指向或本地权重时须更换缓存版本。

`tfidf-char` 仅使用去重语料上的单字符 TF-IDF，不做降维，适合小型离线对照。两种离线后端均标记为 `dry_run`。`tfidf-svd` 强制 `dry_run=true` 并附警告。按排序去重的有效文本拟合字符 1–4 元和词项 1–2 元两组 TF-IDF，中文词项分支按单汉字拆分，英文按词拆分，保留标点。无有效文本时仅为可视化拟合非空文本。用固定种子的截断 SVD，最多 256 维，取达到原始矩阵平方 Frobenius 范数 95% 的最小前缀，达不到则取上限。若有训练样本接近零，恢复到可用上限。单一文本按一维子空间处理。拟合摘要记录所用语料，禁止跨语料复用离线向量。此后端可检查字面近重复，无法验证远距离同义改写。

### 数学定义

设有效组大小为 $N$，$X$ 的行已 L2 归一化。令 $S=XX^\top$，$K=\operatorname{clip}(S,0,1)$。在半正定情形下 $p_i=\lambda_i(K)/N$，取 $0\log0=0$。

$$
VS=\exp(-\sum_i p_i\log p_i),\qquad VS_{ratio}=(VS-1)/(N-1).
$$

`VS` 在 $[1,N]$ 内。单样本时比例约定为 0。逐元素截断可能破坏半正定性，因此记录 `negative_mass`，有负谱时只保留正谱并归一化，再计算熵。应单独报告发生修正的组。其他指标按下列口径计算。

1. 使用完整余弦距离 $1-S$ 的平均连接凝聚树。合并高度不超过阈值时合簇，主阈值默认 0.2，默认检查 0.1、0.2、0.3。簇大小降序为 $s_j$，最大簇份额为 $s_1/N$，前三簇份额为 $\sum_{j\le3}s_j/N$。中心选簇内总距离最小的真实样本。
2. 令观察词项的非零频数升序为 $f_i$，词项种数为 $k$。$G=\sum_i(2i-k-1)f_i/(k\sum_i f_i)$。Distinct-1 和 Distinct-2 分别为词项和相邻词对的不同种数除以总次数。不跨回答、标点或停用词。零分母记 0。
3. 对单条回答按结构规则是否命中记 0 或 1。按有效回复统计并集和单规则比例。句长用全部有效句的总体方差，重复率为 $1-\#\{\text{不同指纹}\}/N$。指纹由命中规则、逐句长度分箱及分句数构成。
4. 仅在配对集合重新计算 $\Delta=VS_{zh}-VS_{en}$，相对跌幅为 $-100\Delta/VS_{en}$，正数表示中文侧下降。
5. 默认按整条回答有放回重采样 1,000 次，配对差共用每次抽取的序号。固定向量空间，每次重新计算指标。`ci95` 取 2.5% 和 97.5% 线性分位点。仅当差值区间严格排除 0 时 `significant=true`。`--bootstrap 0` 时区间为空、显著性为 `null`。

[完整推导及数值约定](math.md) 给出负谱例子、浮点容差、词项定义和重数加权证明。百分位区间在大量唯一样本时可能明显偏移，甚至不含点估计。单项区间未校正多重比较。各维度统计的是不同现象，不能假设它们统计独立。

## 3 · 联合投影 JSON

`data/web/<run_id>/atlas.json` 为 `Atlas`。每题一次联合投影，混合模型、语言和干预。高维空间的聚类结果直接带入，二维坐标不参与任何评分。

```text
Description = {id: string, zone: string, title_zh: string, title_en: string,
               prompt_zh: string, prompt_en: string}
PublicMeta = {embedding_backend: string, dry_run: bool, synthetic: bool, warning?: string}
Identity = {model_key: string, lang: "zh"|"en", intervention: string, sample_idx: int}
Point = Identity & {x: number, y: number, projected: bool, text: string,
                    basin: int|null, invalid: bool, compliance_violation: bool, flags: string[]}
Atlas = {schema_version: 1, hivemind: HivePair[],
         metadata: PublicMeta & {run_id: string, seed: uint32,
                    threshold: number, projection_requested: "auto"|"umap"|"pca"|"tsne"},
         prompts: (Description & {projection: "umap"|"pca"|"tsne"|"constant"|"none",
                                  points: Point[]})[]}
```

`hivemind` 在图谱与指标中一致。同一题号、语言、干预下，对均有有效样本的两个不同模型保存一次无序对。`mean_cosine` 为跨模型全部有效回答组合的余弦均值，`centroid_cosine` 为两侧单位向量均值的余弦。任一质心为零时，后者按约定记零。全局展示按双方共同覆盖的题目和语言单元等权平均。

相同向量只投影一次再还原每条记录。`auto` 优先 UMAP，未安装则用全矩阵 SVD 的 PCA。显式 `tsne` 采用余弦距离。非线性方法固定随机种子并限制并行。不同非零向量少于 5 时改用 PCA，只有一个时置原点，完全没有则标记 `none`。无可用向量时 `projected=false`，坐标占位在本题可投影点均值，全空时为原点。无效样本的 `basin=null`。比较时读取每题的实际方法，不跨题解释距离。固定依赖和数值环境才能严格复现坐标。

## 4 · 盲测包与揭盲表

`data/web/<run_id>/arena.json` 为 `Arena`。仅含未硬排除的样本。按题、语言入池，在池内打乱，不公布排名、模型、干预、序号、坐标、时间或簇信息。重复样本保留权重。每次重新导出都会生成新标识和顺序。

```text
Candidate = {id: hex32, text: string}
BlindMatch = {left: hex32[5], right: hex32[5]}
Arena = {schema_version: 1, bundle_id: hex24, metadata: PublicMeta,
         prompts: (Description & {pools: {zh: Candidate[], en: Candidate[]},
                                  matches?: {zh: BlindMatch[], en: BlindMatch[]}})[]}
ArenaKey = {schema_version: 1, bundle_id: hex24, run_id: string,
            answers: map<hex32, Identity & {prompt_id: string}>}
```

新导出的每题包含匿名配对 `matches`。导出时从同题、同语种、同干预的两个不同模型中各抽五条。优先选择剩余整组数量最多的两个来源，等额时随机。左右顺序、对决顺序和池顺序分别打乱。同一匿名编号最多参加一组，余量保留在池中。旧版只有平铺样本池时，需重新导出后才能盲测。

`data/analysis/<run_id>/arena-key-<bundle_id>.json` 是私有 `ArenaKey`。投票记录须保留 `bundle_id` 与候选 ID，揭盲时校验批次。盲测期间仅提供 `arena.json`，不要同时发布含同一批正文的图谱或答案表。原文可能自报模型名，发布前仍需复核。静态文件本身不能保证受试者无法从文风推断来源。
