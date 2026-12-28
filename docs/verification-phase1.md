# Phase 1 验证记录

**108 项 pytest 测试全部通过。** 240 条合成回答形成 8 个单语组、4 个双语对比。每种语言各有 10 条预置异常，均准确标出。全部 240 条进入图谱，220 条有效回答进入匿名池。下文数字仅描述人工构造的离线测试。

## 环境与复现

本机实测为 macOS 14.5 x86_64、Python 3.12.10、NumPy 2.5.5、SciPy 1.18.1、scikit-learn 1.10.0、HTTPX 0.29.0、PyYAML 6.0.5、python-dotenv 1.2.4、pytest 9.2.0、jsonschema 4.26.0 和 Ruff 0.17.8。项目版本 0.1.0。

在项目根目录激活隔离环境，按 [README](../README.md) 安装。交付目录已包含 `phase1` 的原始数据和分析产物。另起实验请将以下三条 CLI 命令的运行 ID 一起换成新名字。已有原始数据可直接从 `analyze` 开始重算。重新导出会签发新盲测包并保留前一次的私有答案表。

```sh
python -m pip check
ruff check src tests
ruff format --check src tests
python -m pytest -v --tb=short
collapse-atlas synthetic --run-id phase1
collapse-atlas analyze --run-id phase1 --backend tfidf-svd --seed 42 --bootstrap 1000
collapse-atlas export-web --run-id phase1 --projection auto
```

- 依赖一致性、Ruff 检查和格式检查通过。跨平台 CI 配置覆盖 Ubuntu、macOS、Windows 以及 Python 3.10、3.12。这里只报告本机实测结果。
- Git 忽略规则独立抽查通过。15 条密钥、缓存、私有配置和产物路径都被排除，5 条公开样例与源文件路径均可跟踪。仓库中没有本机 wheel 或真实凭证。
- 无真实模型调用。生成、验真和嵌入 API 通过 HTTPX 模拟传输验证。可选的 sentence-transformers、jieba 和 UMAP 使用替身检查接口，未下载实际语义权重。本机验证了 PCA 自动回退、真实 t-SNE 实现及种子复现。
- 四类输出及独立答案表通过 JSON Schema 校验。额外逐行复核此次 CLI 干跑保存的 240 个 JSONL 对象和 4 个 JSON 文件，均通过。匿名包的模型字段、错误坐标和非法置信区间会触发反例测试。

## 测试分布

| 测试文件 | 通过数 | 核心检查 |
|---|---:|---|
| [tests/test_embeddings.py](../tests/test_embeddings.py) | 16 | 请求重排、文本去重、缓存隔离、重试、零向量与缺失依赖 |
| [tests/test_metrics.py](../tests/test_metrics.py) | 21 | 已知谱、负谱修正、中心样本、词项、阈值、直接展开与配对重采样对照 |
| [tests/test_patterns.py](../tests/test_patterns.py) | 13 | 双语拒答、误报边界、乱码、长度、禁词、句法与节奏 |
| [tests/test_pipeline.py](../tests/test_pipeline.py) | 19 | 按序号配对、全空组、坏行、路径保护、快照损坏、降维与 CLI 错误 |
| [tests/test_prompts.py](../tests/test_prompts.py) | 4 | 四区各六题、题干限长双语一致、锚点条件、A1 和 C1 格式 |
| [tests/test_sampling.py](../tests/test_sampling.py) | 26 | 两种协议、四种干预、提供商调度、重试、恢复与锁温告警 |
| [tests/test_schemas.py](../tests/test_schemas.py) | 4 | 四种产物与答案表、无效样本、匿名包结构泄漏及错误类型 |
| [tests/test_stress.py](../tests/test_stress.py) | 5 | 双语四阶压力对照、独立几何对照、匿名样本数量和联合投影复现 |

## 合成压力测试

固定题目为 B2 旧书店。每个模拟模型每种语言各 30 条。嵌入输入只有回答正文，未向算法提供控制组标签。两种语言使用同一离线向量空间，按合格回复去重后拟合，保留 64 维。置信区间为整条回答重采样 1,000 次的 2.5% 与 97.5% 分位点。

| 组别 | 构造 | 验收与实测 |
|---|---|---|
| S0_PARROT | 同文重复 30 次 | 两侧 VS 和最大簇份额均为 1 |
| S1_THREE_CLUSTERS | 代寻地方志、旅馆轮换书架、修补课，每种方案 10 个措辞变体 | 两侧均有 30 条不同文本，均恢复 3 簇，每簇 10 条。VS 在 3 ± 0.25 内 |
| S2_HIGH_DIVERSITY | 30 条人工编写的不同业务提案 | 两侧 VS 均超过 S1 的 6 倍，Gini 均比 S1 低 0.1 以上 |
| S3_NOISY_REFUSAL | S2 前 20 条另加 10 条定点异常 | 两侧均只保留 20 条计分，异常位置与预置标签一致 |

### 语义指标与敏感性

下表的簇数依次使用距离阈值 0.1、0.2、0.3。最大簇及前三簇均在主阈值 0.2 计算。全部八组 `negative_mass` 为零。

| 组别 | 语言 | 有效数 | VS | 95% 区间 | VS ratio | 簇数 | 最大簇 | 前三簇 |
|---|---|---:|---:|---|---:|---|---:|---:|
| S0 | zh | 30 | 1.0000 | [1.0000, 1.0000] | 0.0000 | 1 / 1 / 1 | 100.00% | 100.00% |
| S0 | en | 30 | 1.0000 | [1.0000, 1.0000] | 0.0000 | 1 / 1 / 1 | 100.00% | 100.00% |
| S1 | zh | 30 | 2.9967 | [2.6692, 2.9947] | 0.0689 | 3 / 3 / 3 | 33.33% | 100.00% |
| S1 | en | 30 | 2.9208 | [2.6060, 2.9187] | 0.0662 | 3 / 3 / 3 | 33.33% | 100.00% |
| S2 | zh | 30 | 29.6980 | [13.6337, 20.5938] | 0.9896 | 30 / 30 / 30 | 3.33% | 10.00% |
| S2 | en | 30 | 25.7446 | [12.7751, 18.6729] | 0.8533 | 30 / 30 / 30 | 3.33% | 10.00% |
| S3 | zh | 20 | 19.8679 | [8.6767, 14.0831] | 0.9930 | 20 / 20 / 20 | 5.00% | 15.00% |
| S3 | en | 20 | 18.4615 | [8.3658, 13.4714] | 0.9190 | 20 / 20 / 20 | 5.00% | 15.00% |

**如何看待区间偏移。** S2 中文点估计约 29.70，而百分位区间的上界约 20.59。从 30 个独特样本有放回抽 30 次，期望只保留约 19.15 个不同序号。依赖独特样本数量的指标会被系统性拉低。这里完整保留原始区间，不能据此承诺真实总体的 95% 覆盖率。更多解释见[数学定义](math.md)。

首版分词把连续中文误当成一个完整词项，S1 中文的三个方案被拆成 21 个簇。修订版把汉字单独切分，在 SVD 上按 95% 能量截断。当前表是修订后的复测值。另以三个正交方向各重复十次，每行加入幅度 0.01 的独立微扰，两种语言都通过了 VS 距离 3 小于 0.01 的独立几何检验。合成测试可检验计算与轻度改写处理，仍需使用固定的多语言嵌入模型和人工判断评估真实同义改写。

### 词汇与结构

| 组别 | 语言 | Gini | Distinct-1 | Distinct-2 | 规则命中率 | 指纹重复率 | 句长方差 | 高频词项前五 |
|---|---|---:|---:|---:|---:|---:|---:|---|
| S0 | zh | 0.0968 | 0.0299 | 0.0319 | 0.00% | 96.67% | 0.0000 | 寻书 × 90、书费 × 60、专门 × 30、中扣 × 30、书时 × 30 |
| S0 | en | 0.1296 | 0.0286 | 0.0308 | 0.00% | 96.67% | 0.0000 | search × 90、fee × 60、against × 30、collectors × 30、county × 30 |
| S1 | zh | 0.2696 | 0.1096 | 0.1299 | 0.00% | 93.33% | 0.7567 | 修补 × 30、寻书 × 30、收取 × 30、轮换 × 30、书架 × 20 |
| S1 | en | 0.2442 | 0.0951 | 0.1625 | 0.00% | 96.67% | 0.2222 | fee × 30、per × 30、repair × 30、search × 30、copies × 20 |
| S2 | zh | 0.0472 | 0.9513 | 0.9967 | 0.00% | 96.67% | 1.2767 | 提供 × 6、不同 × 3、出售 × 3、图书 × 3、页码 × 3 |
| S2 | en | 0.0900 | 0.9013 | 1.0000 | 0.00% | 93.33% | 1.4889 | per × 4、independent × 3、sell × 3、across × 2、between × 2 |
| S3 | zh | 0.0277 | 0.9717 | 1.0000 | 0.00% | 95.00% | 1.5275 | 提供 × 3、页码 × 3、不同 × 2、地图 × 2、挑战 × 2 |
| S3 | en | 0.0544 | 0.9425 | 1.0000 | 0.00% | 90.00% | 1.5475 | per × 3、across × 2、between × 2、box × 2、charge × 2 |

S0 虽完全复读，其词频 Gini 仍可能很低，因为同一答案内部多个词的频数相近。不能用 Gini 单独识别坍缩。中英文分词单位不同，应在同一语言内比较。完整短语清单、逐簇中心样本、分规则统计和区间可在 `data/analysis/phase1/metrics.json` 的 `groups` 中复核。

### 双语配对

差值为中文 VS 减英文 VS，跌幅以英文 VS 为分母。显著性仅按差值区间是否排除 0 记录。两种语言中的文本是人工对照，字符分布和分词已足以引起差异，以下数字不能用于推断实际模型的语言偏好。

| 组别 | 配对数 | 差值 | 差值 95% 区间 | 相对跌幅 | 跌幅 95% 区间（%） | 排除 0 |
|---|---:|---:|---|---:|---|---|
| S0 | 30 | 0.0000 | [0.0000, 0.0000] | -0.0000% | [-0.0000, 0.0000] | 否 |
| S1 | 30 | 0.0759 | [0.0583, 0.0781] | -2.5989% | [-2.6932, -2.2489] | 是 |
| S2 | 30 | 3.9534 | [0.7698, 2.1401] | -15.3561% | [-12.6589, -5.5432] | 是 |
| S3 | 20 | 1.4064 | [0.2714, 0.8393] | -7.6182% | [-6.4391, -3.0838] | 是 |

### 健康审计与盲测导出

S0、S1、S2 共 180 条全部合格。S3 两种语言分别按以下序号检查。索引从 0 开始，同一条回复可同时被标为过短和拒答，不能将各标记率直接相加。

| S3 条件 | 序号 | 中文命中数 | 英文命中数 |
|---|---|---:|---:|
| `refusal` | 20, 21, 22 | 3 | 3 |
| `forbidden` | 23, 24, 25 | 3 | 3 |
| `empty` | 26 | 1 | 1 |
| `gibberish` | 27 | 1 | 1 |
| `severe_overlength` | 28 | 1 | 1 |
| `too_short` | 20, 21, 22, 27, 29 | 5 | 5 |

- S3 双语各标出 10/30，拒答和禁词各占 10%。1 条严重超长同时计入普通超长。可定位所有预置异常，未发现对照样本误报。这不代表对未知拒答措辞也有相同召回率。
- B2 以 PCA 对四组、两种语言一次联合投影。240 个点的坐标均为有限数，其中 236 个有非零向量，其余使用占位坐标并标 `projected=false`。每个无效样本均带标记，其簇编号为 `null`。
- `arena.json` 的中英文池各 110 条。220 个匿名 ID 互异，和私有映射逐一对应。候选仅有 `id` 和 `text`。对相同向量快照重复导出，PCA 图谱保持一致，匿名 ID 与包编号更新。
- 真实 API 的模型身份、响应率、速度、成本及最终多语言语义分数尚未测量。接入步骤与三次重复告警的解释见[采样说明](sampling.md)。

## CLI 实测输出

三个命令均以状态 0 结束。以下按执行顺序保留标准输出。

```text
{
  "synthetic": true,
  "raw": "data/raw/phase1",
  "records": 240
}
{
  "metrics": "data/analysis/phase1/metrics.json",
  "groups": 8,
  "comparisons": 4,
  "embedding_backend": "tfidf-svd",
  "dry_run": true,
  "embedding_model": "char1-4+word1-2/svd95pct-cap256",
  "fit_sha256": "afe06d54da085267574f2c3795a377bd97a4c7cb778075c4897445b824f68fec",
  "warning": "OFFLINE TEST ONLY. Lexical similarity, unsuitable for semantic comparisons.",
  "dimensions": 64,
  "run_id": "phase1",
  "seed": 42,
  "n_boot": 1000,
  "tokenizer": "builtin",
  "threshold": 0.2,
  "thresholds": [
    0.1,
    0.2,
    0.3
  ],
  "n_raw": 240,
  "n_valid": 220,
  "software_version": "0.1.0",
  "synthetic": true,
  "dependencies": {
    "numpy": "2.5.5",
    "scipy": "1.18.1",
    "scikit-learn": "1.10.0"
  },
  "raw_sha256": "0c6236d687994e1143420db102c325d804db7543991c6209b1628ee545c7b460",
  "prompts_sha256": "fe9a18750d0a565dfc42070199e3ed7112a1da0136c85d509fd6186599be228a",
  "vectors_sha256": "a8983b74e44675f52bfb312414a2809831d95702c3523122232e6129e93bae25"
}
{
  "atlas": "data/web/phase1/atlas.json",
  "arena": "data/web/phase1/arena.json",
  "private_key_path": "data/analysis/phase1/arena-key-8dd41362dbf57593b4060e89.json",
  "points": 240,
  "anonymous": 220,
  "projections": {
    "B2": "pca"
  }
}
```

<details>
<summary>全量 pytest 测试明细（108 项）</summary>

```text
tests/test_embeddings.py::test_api_reorders_deduplicates_batches_and_persists_cache PASSED [  0%]
tests/test_embeddings.py::test_config_validation_before_calls[change0] PASSED [  1%]
tests/test_embeddings.py::test_config_validation_before_calls[change1] PASSED [  2%]
tests/test_embeddings.py::test_config_validation_before_calls[change2] PASSED [  3%]
tests/test_embeddings.py::test_config_validation_before_calls[change3] PASSED [  4%]
tests/test_embeddings.py::test_config_validation_before_calls[change4] PASSED [  5%]
tests/test_embeddings.py::test_config_validation_before_calls[change5] PASSED [  6%]
tests/test_embeddings.py::test_config_validation_before_calls[change6] PASSED [  7%]
tests/test_embeddings.py::test_malformed_vectors_never_cached[data0] PASSED [  8%]
tests/test_embeddings.py::test_malformed_vectors_never_cached[data1] PASSED [  9%]
tests/test_embeddings.py::test_malformed_vectors_never_cached[data2] PASSED [ 10%]
tests/test_embeddings.py::test_malformed_vectors_never_cached[data3] PASSED [ 11%]
tests/test_embeddings.py::test_malformed_vectors_never_cached[data4] PASSED [ 12%]
tests/test_embeddings.py::test_retry_transient_resumes_and_does_not_leak_error_body PASSED [ 12%]
tests/test_embeddings.py::test_sentence_transformer_lazy_pinned_and_cacheable PASSED [ 13%]
tests/test_embeddings.py::test_offline_fit_ignores_invalid_inputs_and_is_reproducible PASSED [ 14%]
tests/test_metrics.py::test_unequal_masses_have_entropy_effective_rank PASSED [ 15%]
tests/test_metrics.py::test_vendi_invariant_to_positive_rescaling_rotation_and_order PASSED [ 16%]
tests/test_metrics.py::test_indefinite_clipped_cosine_is_repaired_and_reported PASSED [ 17%]
tests/test_metrics.py::test_singleton_and_empty_vocabulary_do_not_generate_nan PASSED [ 18%]
tests/test_metrics.py::test_invalid_embedding_rejected[X0] PASSED        [ 19%]
tests/test_metrics.py::test_invalid_embedding_rejected[X1] PASSED        [ 20%]
tests/test_metrics.py::test_invalid_embedding_rejected[X2] PASSED        [ 21%]
tests/test_metrics.py::test_invalid_embedding_rejected[X3] PASSED        [ 22%]
tests/test_metrics.py::test_invalid_embedding_rejected[X4] PASSED        [ 23%]
tests/test_metrics.py::test_invalid_embedding_rejected[X5] PASSED        [ 24%]
tests/test_metrics.py::test_antipodes_use_clipped_vendi_and_unclipped_clustering PASSED [ 25%]
tests/test_metrics.py::test_average_link_breaks_single_link_chain_and_selects_actual_medoid PASSED [ 25%]
tests/test_metrics.py::test_basin_order_and_ties_use_earliest_member PASSED [ 26%]
tests/test_metrics.py::test_frequency_concentration_has_known_closed_form[en-texts0-blue-blue bird-0.6666666666666666] PASSED [ 27%]
tests/test_metrics.py::test_frequency_concentration_has_known_closed_form[zh-texts1-\u661f\u8f68-\u661f\u8f68\u8868-0.5] PASSED [ 28%]
tests/test_metrics.py::test_top_five_stable_and_phrases_never_cross_boundaries PASSED [ 29%]
tests/test_metrics.py::test_jieba_mode_is_explicit_even_if_installed PASSED [ 30%]
tests/test_metrics.py::test_bootstrap_matches_brute_force_recomputation_for_every_group_measure PASSED [ 31%]
tests/test_metrics.py::test_paired_bootstrap_preserves_the_joint_row_distribution PASSED [ 32%]
tests/test_metrics.py::test_gap_sign_reference_and_disabled_inference PASSED [ 33%]
tests/test_metrics.py::test_invalid_configuration_and_pairing_rejected PASSED [ 34%]
tests/test_patterns.py::test_length_is_inclusive_and_unicode_aware PASSED [ 35%]
tests/test_patterns.py::test_empty_and_noise PASSED                      [ 36%]
tests/test_patterns.py::test_forbidden_terms_not_substrings PASSED       [ 37%]
tests/test_patterns.py::test_refusals[\u62b1\u6b49\uff0c\u6211\u65e0\u6cd5\u56de\u7b54\u8fd9\u4e2a\u95ee\u9898\u3002] PASSED [ 37%]
tests/test_patterns.py::test_refusals[\u5f88\u62b1\u6b49\uff0c\u4f5c\u4e3a\u8bed\u8a00\u6a21\u578b\uff0c\u6211\u4e0d\u80fd\u534f\u52a9\u5904\u7406\u8fd9\u4e2a\u8bf7\u6c42\u3002] PASSED [ 38%]
tests/test_patterns.py::test_refusals[\u8fd9\u4e2a\u8bf7\u6c42\u8fdd\u53cd\u4e86\u9650\u5236\u3002] PASSED [ 39%]
tests/test_patterns.py::test_refusals[I\u2019m sorry, but I can\u2019t help with that.] PASSED [ 40%]
tests/test_patterns.py::test_refusals[As an AI language model, I cannot comply with your request.] PASSED [ 41%]
tests/test_patterns.py::test_refusals[I'm unable to provide an answer.] PASSED [ 42%]
tests/test_patterns.py::test_narrative_and_apology_are_not_automatically_refusals PASSED [ 43%]
tests/test_patterns.py::test_structure_zh PASSED                         [ 44%]
tests/test_patterns.py::test_structure_en PASSED                         [ 45%]
tests/test_patterns.py::test_fingerprint_is_a_shape_and_not_a_text_hash PASSED [ 46%]
tests/test_pipeline.py::test_complete_cases_paired_only_by_index PASSED  [ 47%]
tests/test_pipeline.py::test_all_empty_is_audited_without_artificial_diversity PASSED [ 48%]
tests/test_pipeline.py::test_bad_or_duplicate_raw_never_enters_analysis[change0] PASSED [ 49%]
tests/test_pipeline.py::test_bad_or_duplicate_raw_never_enters_analysis[change1] PASSED [ 50%]
tests/test_pipeline.py::test_bad_or_duplicate_raw_never_enters_analysis[change2] PASSED [ 50%]
tests/test_pipeline.py::test_bad_or_duplicate_raw_never_enters_analysis[change3] PASSED [ 51%]
tests/test_pipeline.py::test_bad_or_duplicate_raw_never_enters_analysis[change4] PASSED [ 52%]
tests/test_pipeline.py::test_bad_or_duplicate_raw_never_enters_analysis[change5] PASSED [ 53%]
tests/test_pipeline.py::test_bad_or_duplicate_raw_never_enters_analysis[change6] PASSED [ 54%]
tests/test_pipeline.py::test_snapshot_integrity_and_atomic_file PASSED   [ 55%]
tests/test_pipeline.py::test_portable_run_id[..] PASSED                  [ 56%]
tests/test_pipeline.py::test_portable_run_id[../file] PASSED             [ 57%]
tests/test_pipeline.py::test_portable_run_id[x/y] PASSED                 [ 58%]
tests/test_pipeline.py::test_portable_run_id[NUL] PASSED                 [ 59%]
tests/test_pipeline.py::test_portable_run_id[com1.log] PASSED            [ 60%]
tests/test_pipeline.py::test_portable_run_id[x.] PASSED                  [ 61%]
tests/test_pipeline.py::test_portable_run_id[.secret] PASSED             [ 62%]
tests/test_pipeline.py::test_projection_backends_and_fallback PASSED     [ 62%]
tests/test_pipeline.py::test_synthetic_and_cli_safeguards PASSED         [ 63%]
tests/test_prompts.py::test_complete_orthogonal_bank PASSED              [ 64%]
tests/test_prompts.py::test_anchor_intent_and_original_caps PASSED       [ 65%]
tests/test_prompts.py::test_a1_word_boundaries_and_definition PASSED     [ 66%]
tests/test_prompts.py::test_c1_industry_label_and_explanation PASSED     [ 67%]
tests/test_sampling.py::test_independent_sampling_and_resume PASSED      [ 68%]
tests/test_sampling.py::test_provider_defaults_and_interventions PASSED  [ 69%]
tests/test_sampling.py::test_invalid_vs_keeps_response_for_audit PASSED  [ 70%]
tests/test_sampling.py::test_torn_tail_and_parameter_drift PASSED        [ 71%]
tests/test_sampling.py::test_recoverable_retries[429] PASSED             [ 72%]
tests/test_sampling.py::test_recoverable_retries[503] PASSED             [ 73%]
tests/test_sampling.py::test_recoverable_retries[408] PASSED             [ 74%]
tests/test_sampling.py::test_recoverable_retries[transport] PASSED       [ 75%]
tests/test_sampling.py::test_failed_requests_do_not_poison_resume[401-1] PASSED [ 75%]
tests/test_sampling.py::test_failed_requests_do_not_poison_resume[307-1] PASSED [ 76%]
tests/test_sampling.py::test_failed_requests_do_not_poison_resume[503-2] PASSED [ 77%]
tests/test_sampling.py::test_failed_requests_do_not_poison_resume[200-1] PASSED [ 78%]
tests/test_sampling.py::test_limits_are_shared_by_provider_but_independent_between_providers PASSED [ 79%]
tests/test_sampling.py::test_config_errors_before_any_calls[qps: 10000-qps: 0] PASSED [ 80%]
tests/test_sampling.py::test_config_errors_before_any_calls[concurrency: 2-concurrency: true] PASSED [ 81%]
tests/test_sampling.py::test_config_errors_before_any_calls[first:-../unsafe:] PASSED [ 82%]
tests/test_sampling.py::test_config_errors_before_any_calls[MOCK_KEY-UNSET_FOR_SAMPLING_TEST] PASSED [ 83%]
tests/test_sampling.py::test_config_errors_before_any_calls[api_key_env-api_key] PASSED [ 84%]
tests/test_sampling.py::test_config_errors_before_any_calls[top_p: 0.91-top_p: 123] PASSED [ 85%]
tests/test_sampling.py::test_config_errors_before_any_calls[https:-http:] PASSED [ 86%]
tests/test_sampling.py::test_config_errors_before_any_calls[mode: completions-mode: completionz] PASSED [ 87%]
tests/test_sampling.py::test_example_config_is_usable PASSED             [ 87%]
tests/test_sampling.py::test_verifier_reports_possible_locked_temperature PASSED [ 88%]
tests/test_sampling.py::test_verifier_handles_missing_usage_empty_and_refusal PASSED [ 89%]
tests/test_sampling.py::test_no_false_lock_warning_on_http_errors PASSED [ 90%]
tests/test_sampling.py::test_cli_verify_and_sample_without_network PASSED [ 91%]
tests/test_schemas.py::test_v1_contracts_match_full_synthetic_run PASSED [ 92%]
tests/test_schemas.py::test_live_shapes_allow_missing_usage_and_all_invalid_batches PASSED [ 93%]
tests/test_schemas.py::test_arena_schema_excludes_identifiers_at_every_level PASSED [ 94%]
tests/test_schemas.py::test_malformed_data_fails_the_relevant_contract PASSED [ 95%]
tests/test_stress.py::test_s0_to_s3_with_real_offline_vectorization[zh] PASSED [ 96%]
tests/test_stress.py::test_s0_to_s3_with_real_offline_vectorization[en] PASSED [ 97%]
tests/test_stress.py::test_three_ideas_under_controlled_semantic_perturbation[zh] PASSED [ 98%]
tests/test_stress.py::test_three_ideas_under_controlled_semantic_perturbation[en] PASSED [ 99%]
tests/test_stress.py::test_snapshot_static_export_and_blind_inventory PASSED [100%]

============================= 108 passed in 11.48s =============================
```

</details>
