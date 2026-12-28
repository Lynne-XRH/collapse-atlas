# 采样与探针

在项目根目录复制 `config/models.example.yaml` 为 `config/models.yaml`，复制 `.env.example` 为 `.env`。把令牌写在环境变量或本地 `.env` 内。CLI 默认保留已有环境变量，支持通过 `--env` 和 `--config` 切换文件。无须为未选中的模型配置令牌。

## 先验证小批量

以下命令会调用真实接口，可能产生费用。建议先核对服务方配额和价格。

```sh
collapse-atlas verify --models example_chat --report data/verify.json
collapse-atlas sample --run-id pilot --models example_chat --prompt-ids A1 B2 --samples 3
collapse-atlas sample --run-id pilot --models example_chat --prompt-ids A1 B2 --samples 30
```

第三条命令将每种语言、每道题补齐到 30 条。无失败时，三条命令的成功请求数依次是 3、12、108。完整实验的目标请求数为模型数 × 题数 × 语言数 × 干预数 × 每格样本数。全题、双语、单模型、四种干预、每格 30 次即 5,760 次，另计探针、重试及嵌入。

## 配置约定

| 字段 | 含义 |
| --- | --- |
| `providers.<name>.base_url` | OpenAI 兼容 API 根地址。裸域名自动补 `/v1`，已有路径按原样使用，如 `/api/v1` 或 `/api/v3`。不要包含终端路径、鉴权信息、查询参数或片段。使用 HTTPS，回环地址可用 HTTP。 |
| `api_key_env` | 令牌环境变量名。只对无鉴权的自管端点显式设为 `null`。发送 Bearer 头，不跟随重定向。 |
| `concurrency`、`qps` | 同一提供商的所有模型共用并发上限和启动间隔。默认 2 个在途请求、每秒 1 次。正数 QPS 允许小数。不同提供商各自调度。 |
| `timeout_s`、`retries`、`backoff_s` | HTTPX 各网络阶段超时、首次失败后的额外尝试次数、初始退避秒数，默认 60、3、0.5。HTTP 408、429、5xx 或网络传输错误触发带抖动的指数退避。重试遵守 Retry-After 和 QPS。 |
| `models.<model_key>` | 唯一的本地模型键，对应 JSONL 文件名。指定 `provider`、远端部署 ID `model`、`mode`。不同大小写不得用于区分模型。 |
| `input_usd_per_million`、`output_usd_per_million` | 每百万输入、输出 token 的美元单价。价格或用量未知时费用显示 N/A，明确免费可填 0。 |
| `sampling.mode` | `uniform` 显式发送统一的 `temperature`、`top_p`。选 `provider_default` 时省略两者，只有 `high_temp` 干预单独发送温度。 |
| `max_tokens` | 每次生成上限，默认 384。若模型只接受其他协议或参数，须在兼容网关完成映射。 |

每次 `chat` 仅传一条 user 消息。每次 `completions` 将题干附上两个换行后作为续写前缀。两者都不设置 system、历史消息或固定的生成随机种子。接口适用于提供上述 OpenAI 兼容路径的模型服务，不会自动转换各厂商原生协议。

## 干预比较

```sh
collapse-atlas sample --run-id arms --models example_chat --prompt-ids B2 --samples 30 \
  --interventions default high_temp verbalized_sampling random_anchor --seed 42
```

- `default` 直接发送题干。
- `high_temp` 仅改温度。统一模式下必须高于基准。服务商默认模式的基准值未知，应另行记录服务商设置。
- `verbalized_sampling` 每次独立请求一个低概率答案，要求模型把答案与自报概率封装为 JSON。概率须满足 0 ≤ p < 0.1。保存原文 `raw_text`，提取 `text`、`verbalized_probability`，解析失败或概率超出指定范围时标记 `intervention_parse_ok=false`。自报概率没有经过校准，勿将它当成真实采样概率。
- `random_anchor` 用种子、题号和样本序号从 12 对双语提示词中稳定选一对。不同模型、两种语言共享同一个联想起点。种子只控制提示词，不保证远端输出可复现。

## 断点续传

每收到一个成功响应就追加到 `data/raw/<run_id>/<model_key>.jsonl`，并立即刷新落盘。同一个运行目录在本地文件系统中只允许一个采样进程写入。并行响应可乱序，分析按标识对齐。重复文本是测量对象，须按样本身份而非答案内容去重。

重跑会跳过已写入的五元组，并检查相同身份的请求体与端点摘要是否变化。切换配置、题目版本、模型或实验设计时请更换运行 ID。中断写入的末尾 JSON 残片会在恢复时截去。完整坏行、重复键或冲突的模型标识会终止恢复，防止覆盖原始数据。建议定期归档原始文件和不含密钥的配置。

空白、拒答和截断都是已观测的响应，会保留给健康审计。传输失败、HTTP 错误、不可解析的回复结构不会生成样本，汇总显示失败数和最多 10 个错误示例。CLI 有失败时以非零状态退出，可用原命令重试。网络超时或进程在落盘前中断时，远端可能已计费，本地幂等无法保证远端只计费一次。

## 验真解释

每个模型独立发送三次完全相同的回形针用途开放题，固定 temperature=1、max_tokens=48，遵循相同的提供商限流和重试设置。表格展示请求与返回模型名、成功数、空白和疑似拒答占比、成功调用平均延迟、平均 token 用量及平均估算费用。

- 模型名缺失、名称不一致、三次原文逐字相同、空白、疑似拒答、缺少用量或价格、探针未完成均有独立标记。模型别名、快照后缀或任务本身低熵也会触发告警。探针无法证明真实模型身份、缓存策略或锁温原因。
- 比率的分母是成功返回数。全部失败时使用 N/A。延迟从最后一次请求发出到解析完成计算，排除本地排队、先前失败和退避。单次估价等于（输入 token × 输入单价 + 输出 token × 输出单价）÷ 1,000,000。均值覆盖所有成功回复，任一所需字段缺失就保留未知。缓存折扣、重试及供应商附加计费请以账单为准。
- `--report` 保存逐次回复和错误类别。告警留待人工复核，任何探针请求最终失败都会使 CLI 返回非零状态。
