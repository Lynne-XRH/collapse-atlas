import { Download, FileJson, FileText } from 'lucide-react'
import type { Research } from './types'
import CrossCheck from './CrossCheck'
import { useT } from './i18n'
import './tracks.css'
import './methods.css'

function samples({ atlas }: Research) {
  const rows = atlas.prompts.flatMap((p) =>
    p.points.map(
      (s) =>
        JSON.stringify({
          run_id: atlas.metadata.run_id,
          prompt_id: p.id,
          model_key: s.model_key,
          lang: s.lang,
          intervention: s.intervention,
          sample_idx: s.sample_idx,
          text: s.text,
          invalid: s.invalid,
          compliance_violation: s.compliance_violation,
          flags: s.flags,
        }) + '\n',
    ),
  )
  const url = URL.createObjectURL(new Blob(rows, { type: 'application/x-ndjson;charset=utf-8' }))
  const a = document.createElement('a')
  a.href = url
  a.download = 'responses-' + atlas.metadata.run_id + '.jsonl'
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 10000)
}
export default function Methods({ data }: { data: Research }) {
  const t = useT()
  const m = data.metrics.metadata
  const repaired = data.metrics.groups.filter((g) => g.diversity?.negative_mass).length
  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">06 / METHODOLOGY &amp; LIMITATIONS</div>
          <h1 className="page-title">{t('Methods and limitations', '方法与局限')}</h1>
          <p className="subtitle">
            {t(
              'We measure how responses vary across repeated attempts at the same prompt. Diversity, accuracy and task performance are separate questions.',
              '测量对象是同一问题的回答分布。多样性、内容正确性和任务能力需要分别评估。',
            )}
          </p>
        </div>
      </div>
      <div className="method-grid">
        <article className="panel appendix">
          <section>
            <h2>
              <code>01</code> {t('Sampling and two levels of screening', '样本与两级审计')}
            </h2>
            <p>
              {t(
                'Each response is sampled independently with the prompt, model, language and sampling method held fixed. Repeated responses count toward frequencies. Both screening rates use all responses received as the denominator. Network failures are excluded.',
                '固定题目、模型、语种和干预方式，独立采样。重复回答计入频数。硬排除和软提醒分别统计，分母都是已收到的回答数。网络失败不属于已收到的回答。',
              )}
            </p>
            <p>
              <strong>{t('Exclusions · invalid', '硬排除 · invalid')}</strong>
              {t(
                ' Blank, garbled or truncated responses, likely refusals, language mismatches, responses over 1.5 times the length limit and failures to parse the intervention format are kept for inspection but excluded from scoring and blind comparisons.',
                '　空白、疑似拒答、乱码、语言不符、超过上限 1.5 倍、生成截断及干预包装解析失败。保留原文供核查，排除出计分和盲测。',
              )}
            </p>
            <p>
              <strong>
                {t('Warnings · compliance_violation', '软提醒 · compliance_violation')}
              </strong>
              {t(
                ' Length, banned terms, sentence count and word-formation rules trigger warnings. A warning alone does not disqualify a response. Automated checks can flag a prohibited term used in a negation and miss a paraphrase.',
                '　长度超出约束、出现禁词、句数不符或造词格式不符。单独命中时仍计入得分。自动规则可能把否定复述视作违规，也会漏掉同义改写。',
              )}
            </p>
            <div className="math">
              {t(
                'clean_rate = unflagged responses / all responses',
                'clean_rate = 硬、软标记均为空的回答数 / 全部回答数',
              )}
            </div>
            <p>
              {t(
                'A response can carry both flags but counts against the clean rate only once. Bootstrap draws also use whole responses. The horizontal axis measures compliance with constraints, which says little about the quality of the reasoning.',
                '两类标记可能重叠。每条回答最多扣一次，重采样时也以整条回答为单位。横轴只反映约束遵守情况，无法判定论证质量。',
              )}
            </p>
          </section>
          <section>
            <h2>
              <code>02</code> {t('Effective semantic diversity', '有效语义维度')}
            </h2>
            <p>
              {t(
                'L2-normalize the embedding of each of the N valid responses to form the rows of X. The similarity kernel is K = clip(XXᵀ, 0, 1). If K is positive semidefinite, let pᵢ = λᵢ / N. We use natural logarithms and define 0 log 0 = 0.',
                '将 N 条有效回答的向量逐行做 L2 归一化，得到矩阵 X。相似核 K = clip(XXᵀ, 0, 1)。在半正定条件下，令 pᵢ = λᵢ / N，取自然对数，约定 0 log 0 = 0。',
              )}
            </p>
            <div className="math">
              VS = exp(−Σᵢ pᵢ log pᵢ)
              <br />
              VS ratio = (VS − 1) / (N − 1)
            </div>
            <p>
              {t(
                'The Vendi Score (VS) is 1 for identical directions and N for mutually orthogonal vectors. For N = 1, the ratio is 0 by convention. With no valid responses the score is missing. Sample size still affects comparisons after normalization.',
                '完全同向时 VS 为 1，两两正交时为 N。N = 1 时比例按约定为 0，无有效回答时缺测。即便归一化，样本量仍影响可比性。',
              )}
            </p>
            <p>
              <strong>{t('Negative eigenvalues.', '负谱修复。')}</strong>
              {t(
                ' Elementwise clipping can introduce negative eigenvalues. We ignore numerical noise within floating-point tolerance, record the sum of absolute negative eigenvalues divided by N as negative_mass and renormalize the positive eigenvalues. We applied this correction to',
                '逐元素裁剪可能产生负特征值。忽略浮点容差内的谱噪声，记录负谱绝对和除以 N 的 negative_mass，仅保留正特征值再归一化。当前有',
              )}{' '}
              {repaired}
              {t(repaired === 1 ? ' group.' : ' groups.', ' 组发生负谱修正。')}
            </p>
          </section>
          <section>
            <h2>
              <code>03</code> {t('Rankings and uncertainty', '排名和统计不确定性')}
            </h2>
            <p>
              {t(
                'For a given language and sampling method, the overview gives equal weight to each prompt with valid responses for that model. The same rule applies within each category. Coverage can differ by model. Select a ranking row to check coverage. Missing scores are omitted.',
                '总览在固定语种、干预下，按各模型有有效样本的题目等权平均。分区复用同一规则。题目覆盖不同会影响比较，点击排名行可核对覆盖数。缺测不补零。',
              )}
            </p>
            <p>
              {t(
                'For one prompt, the 95% percentile interval comes from resampling whole responses with replacement. Across prompts, the bootstrap resamples prompts with replacement using a fixed seed and draw count. It measures between-prompt variation without adding within-prompt uncertainty. The endpoints are the linearly interpolated 2.5th and 97.5th percentiles.',
                '单题使用 Phase 1 按整条回答有放回重采样的 95% 百分位区间。多题排名按题目有放回重采样，固定种子和轮次，估计跨题波动，未叠加题内不确定性。区间端点取 2.5% 与 97.5% 线性分位点。',
              )}
            </p>
            <p>
              <strong>{t('Small-sample bias.', '有限样本下偏。')}</strong>
              {t(
                ' Drawing 30 times with replacement from 30 responses yields about 19.15 distinct sample indices on average. At high diversity, the entire bootstrap interval can fall below the point estimate. We show the original endpoints. Increasing the number of draws does not remove this bias.',
                '从 30 条回答有放回抽取 30 次，平均只有约 19.15 个不同序号。高多样性时，Bootstrap 区间可能整体低于点估计。图中保留原始端点，增加重采样轮次也无法消除这一偏差。',
              )}
            </p>
          </section>
          <section>
            <h2>
              <code>04</code> {t('Attractors, terms and projections', '吸引子、词项与投影')}
            </h2>
            <p>
              {t(
                `We use average-linkage agglomerative clustering on the full cosine distance matrix at a threshold of ${m.threshold}. The medoid minimizes the sum of distances to other members of its cluster. Cluster IDs are local to each group. Models share a projection for each prompt. Two-dimensional distances and outlines are for visualization only. All scores use the original vectors.`,
                `以完整余弦距离做平均连接凝聚聚类，当前主阈值为 ${m.threshold}。中心样本使簇内距离总和最小。编号只在单组内有效。每题跨模型联合投影，二维距离与包络仅作展示，所有评分使用原始向量。`,
              )}
            </p>
            <p>
              {t(
                'Terms are ranked by frequency after removing stop words. Pattern rules detect surface features such as contrast, parallelism and stock phrases. They cannot establish authorship.',
                '高频词按过滤停用词后的出现次数排序。句法规则检测转折、排比和固定标记等表层形式，不能据此判断作者身份。',
              )}
            </p>
            {m.dry_run && (
              <p>
                <strong>{t('Offline embeddings.', '本次为离线向量。')}</strong>
                {m.embedding_backend === 'tfidf-char'
                  ? t(' Character TF-IDF without dimensionality reduction', '字符 TF-IDF 未降维')
                  : t(
                      ' Character and word TF-IDF with truncated SVD',
                      '字符和词项 TF-IDF 经过截断 SVD',
                    )}
                {t(
                  ' emphasizes lexical overlap. Tokenization alone can explain differences between languages. For formal experiments, keep the multilingual embedding model and its version fixed.',
                  '，强调字面重合。跨语言分数差可能仅仅源于分词。正式实验应固定多语言嵌入模型与版本。',
                )}
              </p>
            )}
          </section>
          <section>
            <h2>
              <code>05</code> {t('Comparing models and languages', '跨模型与跨语言比较')}
            </h2>
            <p>
              {t(
                'The similarity matrix compares two models on the same prompt, language and sampling method. It reports either the mean cosine similarity across all valid cross-model response pairs or the cosine similarity between the two mean vectors. Overall scores weight shared combinations equally. The diagonal is omitted.',
                '撞脸矩阵在同题、同语种、同干预下，对两个模型有效回答的全部跨组配对求平均余弦，或计算两个向量均值的余弦。全局按两者共同覆盖的单元等权平均。对角线不做比较。',
              )}
            </p>
            <div className="math">
              Δ = VS<sub>ZH</sub> − VS<sub>EN</sub>
              <br />
              {t('Relative drop = ', '相对跌幅 = ')}−100 × Δ / VS<sub>EN</sub> %
            </div>
            <p>
              {t(
                'We recompute VS using sample indices valid in both languages and draw the same indices for each side of the bootstrap. A gap is marked significant when its interval strictly excludes zero. Shared indices do not imply matched content. These comparisons have no correction for multiple testing.',
                '按两侧有效样本序号的交集重新计算 VS，两侧共用同一组重采样序号。区间严格排除零时标为显著。序号相同并不意味着回答内容对应。单次比较未校正多重检验。',
              )}
            </p>
          </section>
          <section>
            <h2>
              <code>06</code> {t('Limits of blind comparisons', '盲测边界')}
            </h2>
            <p>
              {t(
                'Each round compares two models. Each model supplies five responses for the same prompt, sampling method and language. The arena uses anonymized responses and predefined groups of IDs. You can load the identity key locally. Ballots contain no model identities. Public responses can reveal sources by text matching. For a formal blind study, deploy the arena separately and restrict access to the corpus and identity key.',
                '每轮两侧来自不同模型，每侧五条回答来自同一来源，且题目、干预和语种一致。对局仅使用匿名样本与预分组编号。映射由用户在本地选择，选票不包含模型身份。公开图谱原文可用于反查，正式盲测应单独部署竞技场，控制原文及身份信息的访问。',
              )}
            </p>
          </section>
          <CrossCheck metrics={data.metrics} />
          <section>
            <h2>
              <code>08</code> {t('Limits of the non-language tracks', '非语言赛道边界')}
            </h2>
            <p>
              {t(
                'Game distributions use legal strategies only. In G1 the score is the highest win rate an opponent can achieve with one fixed formation. A win requires taking at least three battlefields outright. G2 and G4 measure expected loss relative to equilibrium. G3 reports the distribution only. These quantities use different units, so there is no combined game score.',
                '博弈只对合法策略估计经验分布。G1 以严格赢下至少三个战场的最高反制胜率计分，G2 和 G4 使用相对均衡值的期望损失。G3 仅报告分布。量纲不同，不做跨游戏总分。',
              )}
            </p>
            <p>
              {t(
                'Code Pass@1 uses all responses as its denominator. Algorithmic VS uses only solutions that pass the hidden tests. Family labels and sequences of abstract syntax tree nodes approximate structural similarity. A finite test suite cannot prove general correctness.',
                '代码的 Pass@1 分母是全部返回，算法 VS 仅用通过隐藏测试的解法。家族标签与 AST 节点序列反映结构近似。通过有限测试无法证明普遍正确。',
              )}
            </p>
            <p>
              {t(
                'Visual VS uses a 64 × 64 luminance grid. DOM entropy measures the distribution of ordered element trees. Browser antialiasing can differ from the simplified rasterizer. Themes, metaphors and prohibited objects still require human review.',
                '视觉 VS 使用 64 × 64 亮度栅格，DOM 熵统计有序标签树的分布。浏览器抗锯齿与简化光栅器可能存在差异。主题、隐喻和禁画物件仍需人工复核。',
              )}
            </p>
          </section>
        </article>
        <aside className="method-aside">
          <section className="panel">
            <h2>{t('Run details', '实验快照')}</h2>
            <dl>
              {[
                [t('Run ID', '运行批次'), m.run_id],
                [t('Embedding model', '嵌入模型'), m.embedding_model],
                [t('Dimensions', '向量维数'), m.dimensions],
                [t('Tokenizer', '分词方式'), m.tokenizer],
                [t('Valid samples', '有效样本'), m.n_valid + ' / ' + m.n_raw],
                ['Bootstrap', m.n_boot + t(' draws', ' 次')],
                [t('Random seed', '随机种子'), m.seed],
                [t('Engine version', '引擎版本'), m.software_version],
              ].map(([key, val]) => (
                <div key={key}>
                  <dt>{key}</dt>
                  <dd>{val}</dd>
                </div>
              ))}
            </dl>
          </section>
          <section className="panel">
            <h2>{t('Download public data', '公开数据下载')}</h2>
            <button className="btn" onClick={() => samples(data)}>
              <FileText size={16} />
              {t('Responses · JSONL', '回答原文 · JSONL')}
              <Download size={15} />
            </button>
            {[
              ['atlas', t('Atlas coordinates', '图谱坐标')],
              ['metrics', t('Metrics', '指标摘要')],
              ['bank', t('Bilingual prompts', '双语题库')],
            ].map(([key, name]) => (
              <a
                key={key}
                className="btn"
                download={key + '.json'}
                href={'./data/' + key + '.json'}
              >
                <FileJson size={16} />
                {name} · JSON
                <Download size={15} />
              </a>
            ))}
            <p>
              {t(
                'Responses and screening flags come from the public atlas. Downloads exclude request logs, credentials and the identity key.',
                '回答原文从公开图谱重建，含审计标记。未发布请求日志、鉴权信息或揭盲映射。',
              )}
            </p>
          </section>
        </aside>
      </div>
    </>
  )
}
