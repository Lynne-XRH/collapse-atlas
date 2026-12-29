import { useMemo, useState } from 'react'
import { ChevronDown, Crosshair, Info, Pin, PinOff } from 'lucide-react'
import type { HivePair, Lang, Research } from './types'
import { useT, type Translate } from './i18n'
import { useLabels } from './labels'
import './pairs.css'

type Metric = 'mean_cosine' | 'centroid_cosine'
type Scope = { prompt: string; lang: Lang | 'all'; arm: string }
type Comparison = Pick<HivePair, Metric> & {
  a: string
  b: string
  key: string
  cells: HivePair[]
}
const metricLabels = (t: Translate): Record<Metric, string> => ({
  mean_cosine: t('Mean cosine', '平均余弦'),
  centroid_cosine: t('Centroid cosine', '质心余弦'),
})
const pairKey = (a: string, b: string) => JSON.stringify([a, b].sort())
const indexLabel = (index: number) => String(index + 1).padStart(2, '0')

function computePairs(data: Research, { prompt, lang, arm }: Scope, metric: Metric) {
  const includes = (r: Pick<HivePair, 'prompt_id' | 'lang' | 'intervention'>) =>
    (prompt === 'all' || r.prompt_id === prompt) &&
    (lang === 'all' || r.lang === lang) &&
    r.intervention === arm
  const models = new Set(data.metrics.groups.filter(includes).map((g) => g.model_key))
  const pairs = new Map<string, Comparison>()
  const records = data.atlas.hivemind ?? data.metrics.hivemind
  for (const r of records.filter(includes)) {
    const { model_a: a, model_b: b } = r
    models.add(a)
    models.add(b)
    const key = pairKey(a, b)
    let cell = pairs.get(key)
    if (!cell) {
      cell = { a, b, key, mean_cosine: 0, centroid_cosine: 0, cells: [] }
      pairs.set(key, cell)
    }
    cell.cells.push(r)
    cell.mean_cosine += r.mean_cosine
    cell.centroid_cosine += r.centroid_cosine
  }
  // Every shared prompt and language combination gets one vote after fixing intervention.
  for (const row of pairs.values()) {
    row.mean_cosine /= row.cells.length
    row.centroid_cosine /= row.cells.length
  }
  const ranked = [...pairs.values()].sort((a, b) => b[metric] - a[metric])
  return { models: [...models].sort(), pairs, ranked }
}

// Fixed signed scale across filters. Square root increases resolution near zero.
function tint(value: number) {
  const saturation = Math.sqrt(Math.min(1, Math.abs(value)))
  const ink = value < 0 ? 'var(--ink)' : 'var(--blue)'
  return {
    background: 'color-mix(in srgb, ' + ink + ' ' + saturation * 100 + '%, var(--paper))',
    color: saturation > 0.58 ? 'var(--paper)' : 'var(--ink)',
  }
}

function Inspect({
  value,
  metric,
  pinned,
  onClear,
}: {
  value: Comparison
  metric: Metric
  pinned: boolean
  onClear: () => void
}) {
  const t = useT()
  const metrics = metricLabels(t)
  const alternate: Metric = metric === 'mean_cosine' ? 'centroid_cosine' : 'mean_cosine'
  return (
    <section className="panel pair-inspect">
      <div className="pair-title">
        <h2>
          <Crosshair size={17} aria-hidden />
          {t('Pair details', '模型对读数')}
        </h2>
        {pinned ? (
          <button className="pair-unpin" onClick={onClear}>
            <PinOff size={14} aria-hidden />
            {t('Unpin', '取消固定')}
          </button>
        ) : (
          <span className="pair-muted">
            <Pin size={13} aria-hidden />
            {t('Click to pin', '点击固定')}
          </span>
        )}
      </div>
      <div className="pair-inspect-body">
        <div className="pair-read-names">
          <span>{value.a}</span>
          <span>{value.b}</span>
        </div>
        <div className="pair-read-grid">
          <div>
            <span>{metrics[metric]}</span>
            <strong title={String(value[metric])}>{value[metric].toFixed(4)}</strong>
          </div>
          <div>
            <span>{metrics[alternate]}</span>
            <strong title={String(value[alternate])}>{value[alternate].toFixed(4)}</strong>
          </div>
        </div>
        <div className="pair-conditions">
          <table>
            <thead>
              <tr>
                <th>{t('Prompt · Language', '题目 · 语种')}</th>
                <th>{t('Valid A / B', '有效数 A / B')}</th>
                <th>{metrics[metric]}</th>
              </tr>
            </thead>
            <tbody>
              {value.cells.map((r) => (
                <tr key={r.prompt_id + r.lang}>
                  <td>
                    {r.prompt_id} · {r.lang.toUpperCase()}
                  </td>
                  <td>{r.model_a === value.a ? r.n_a + ' / ' + r.n_b : r.n_b + ' / ' + r.n_a}</td>
                  <td title={String(r[metric])}>{r[metric].toFixed(4)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  )
}

function Matrix({
  data,
  scope,
  metric,
  setMetric,
}: {
  data: Research
  scope: Scope
  metric: Metric
  setMetric: (m: Metric) => void
}) {
  const t = useT()
  const metrics = metricLabels(t)
  const { label } = useLabels()
  const [pinned, setPinned] = useState('')
  const [hover, setHover] = useState('')
  const { models, pairs, ranked } = useMemo(
    () => computePairs(data, scope, metric),
    [data, scope, metric],
  )
  const active = pairs.get(pinned || hover) ?? ranked[0]
  function interaction(key: string) {
    return {
      onMouseEnter: () => setHover(key),
      onFocus: () => setHover(key),
      onClick: () => {
        setHover(key)
        setPinned(pinned === key ? '' : key)
      },
      'aria-pressed': pinned === key,
    }
  }
  return (
    <div
      className="pair-layout"
      onKeyDown={(e) => {
        if (e.key === 'Escape') {
          setPinned('')
          setHover('')
        }
      }}
    >
      <section className="panel pair-matrix">
        <div className="pair-title">
          <h2>{t('Cosine similarity matrix', '余弦相似度矩阵')}</h2>
          <div className="pair-tabs" role="group" aria-label={t('Similarity metric', '相似度指标')}>
            {(Object.keys(metrics) as Metric[]).map((m) => (
              <button key={m} aria-pressed={metric === m} onClick={() => setMetric(m)}>
                {metrics[m]}
              </button>
            ))}
          </div>
        </div>
        {!models.length ? (
          <p className="pair-empty">{t('No samples match these filters.', '当前范围没有采样记录。')}</p>
        ) : (
          <div className="pair-matrix-area">
            <div className="pair-matrix-scroll">
              <table
                className="pair-grid"
                aria-label={t(
                  `${metrics[metric]} matrix for ${models.length} ${models.length === 1 ? 'model' : 'models'}`,
                  `${models.length} 个模型的${metrics[metric]}矩阵`,
                )}
              >
                <thead>
                  <tr>
                    <th scope="col">{t('Model', '模型')}</th>
                    {models.map((m, i) => (
                      <th
                        key={m}
                        scope="col"
                        aria-label={m}
                        title={m}
                        data-axis={m === active?.a || m === active?.b}
                      >
                        {indexLabel(i)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {models.map((m, i) => (
                    <tr key={m}>
                      <th scope="row" data-axis={m === active?.a || m === active?.b}>
                        <span>{indexLabel(i)}</span>
                        <b title={m}>
                          <i className="wide-model">{m}</i>
                          <i className="mobile-model">{label(m)}</i>
                        </b>
                      </th>
                      {models.map((n) => {
                        const row = pairs.get(pairKey(m, n))
                        if (!row)
                          return (
                            <td
                              key={n}
                              className="pair-missing"
                              title={
                                m === n
                                  ? t('Self-comparison omitted', '同一模型不作比较')
                                  : t('No shared groups with valid responses', '无共同有效样本组')
                              }
                            >
                              {m === n ? (
                                <span aria-label={t('Self-comparison omitted', '同模型不比较')}>·</span>
                              ) : '—'}
                            </td>
                          )
                        const count = row.cells.length
                        const unit = t(count === 1 ? 'group' : 'groups', '组')
                        const detail = `${m} × ${n} · ${metrics[metric]} ${row[metric].toFixed(5)} · ${count} ${unit}`
                        return (
                          <td key={n}>
                            <button
                              className="pair-heat"
                              style={tint(row[metric])}
                              title={detail}
                              aria-label={detail}
                              data-selected={active?.key === row.key}
                              {...interaction(row.key)}
                            >
                              {row[metric].toFixed(3)}
                            </button>
                          </td>
                        )
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="pair-matrix-footer">
              <span>
                {models.length} {t(models.length === 1 ? 'model' : 'models', '个模型')} ·{' '}
                {pairs.size} {t(pairs.size === 1 ? 'comparable pair' : 'comparable pairs', '对可比较')}
              </span>
              <div
                className="pair-legend"
                title={t(
                  'Gray indicates negative values and blue indicates positive values. Intensity scales with the square root of the absolute value.',
                  '负值为灰色，正值为蓝色。颜色深度按绝对值的平方根映射',
                )}
              >
                <span>−1</span>
                {Array.from({ length: 11 }, (_, i) => (
                  <i key={i} style={tint(i / 5 - 1)} />
                ))}
                <span>+1</span>
              </div>
            </div>
          </div>
        )}
        <div className="pair-note">
          <Info size={15} aria-hidden />
          <div>
            <b>{metrics[metric]}</b>
            {metric === 'mean_cosine'
              ? t(
                  ' averages the cosine similarities of all response pairs, one response from each model.',
                  '衡量两组回答逐条交叉配对后的平均相似度。',
                )
              : t(
                  ' compares the directions of the two models’ mean vectors after normalizing each response embedding to unit length.',
                  '衡量两组单位向量各自均值的方向相似度。',
                )}
            {t(
              ' Each prompt and language combination with valid responses from both models has equal weight. The diagonal omits self-comparisons. A dash marks missing data.',
              '仅对双方都有有效样本的题目与语种组合等权平均。对角线不作自比，横线表示缺测。',
            )}
          </div>
        </div>
      </section>
      <div className="pair-aside">
        {active && (
          <Inspect value={active} metric={metric} pinned={!!pinned} onClear={() => setPinned('')} />
        )}
        <section className="panel pair-top">
          <div className="pair-title">
            <h2>{t('Most similar pairs', '最相似的模型对')}</h2>
            <span className="pair-muted">{metrics[metric]}</span>
          </div>
          {ranked.length > 0 ? (
            ranked.slice(0, 3).map((r, i) => (
              <button key={r.key} data-selected={r.key === active?.key} {...interaction(r.key)}>
                <span>{indexLabel(i)}</span>
                <span className="pair-rank-label">
                  {r.a}
                  <br />
                  {r.b}
                </span>
                <strong>{r[metric].toFixed(3)}</strong>
              </button>
            ))
          ) : (
            <p className="pair-empty">
              {t(
                'At least two models need valid responses to the same prompt in the same language.',
                '至少需要两个模型在同题、同语种下均有有效回答。',
              )}
            </p>
          )}
        </section>
      </div>
    </div>
  )
}

export default function Hivemind({ data }: { data: Research }) {
  const t = useT()
  const { armLabels } = useLabels()
  const arms = [...new Set(data.metrics.groups.map((g) => g.intervention))]
  const [arm, setArm] = useState(arms.includes('default') ? 'default' : arms[0])
  const [prompt, setPrompt] = useState('all')
  const [lang, setLang] = useState<Scope['lang']>('all')
  const [metric, setMetric] = useState<Metric>('mean_cosine')
  const prompts = new Set(
    data.metrics.groups.filter((g) => g.intervention === arm).map((g) => g.prompt_id),
  )
  const selectedPrompt = prompts.has(prompt) ? prompt : 'all'
  return (
    <div className="pair-page">
      <div className="page-head">
        <div>
          <div className="eyebrow">03 / ARTIFICIAL HIVEMIND</div>
          <h1 className="page-title">{t('Model similarity', '跨模型相似度')}</h1>
          <p className="subtitle">
            {t('Which models give similar answers under the same conditions?', '在相同条件下，哪些模型给出了相似的答案？')}
          </p>
        </div>
        <div className="pair-filters">
          <label>
            {t('Prompt', '题目范围')}
            <span>
              <select
                aria-label={t('Prompt', '题目范围')}
                value={selectedPrompt}
                onChange={(e) => setPrompt(e.target.value)}
              >
                <option value="all">{t('All prompts', '全局均值')}</option>
                {data.atlas.prompts
                  .filter((p) => prompts.has(p.id))
                  .map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.id} · {t(p.title_en, p.title_zh)}
                    </option>
                  ))}
              </select>
              <ChevronDown size={15} />
            </span>
          </label>
          <label>
            {t('Sample language', '语种')}
            <span>
              <select
                aria-label={t('Sample language', '语种')}
                value={lang}
                onChange={(e) => setLang(e.target.value as Scope['lang'])}
              >
                <option value="all">{t('Both languages', '中英合并')}</option>
                <option value="zh">{t('Chinese (ZH)', '中文 ZH')}</option>
                <option value="en">{t('English (EN)', '英文 EN')}</option>
              </select>
              <ChevronDown size={15} />
            </span>
          </label>
          <label>
            {t('Sampling method', '干预组')}
            <span>
              <select
                aria-label={t('Sampling method', '干预组')}
                value={arm}
                onChange={(e) => setArm(e.target.value)}
              >
                {arms.map((a) => (
                  <option key={a} value={a}>
                    {armLabels[a] ?? a}
                  </option>
                ))}
              </select>
              <ChevronDown size={15} />
            </span>
          </label>
        </div>
      </div>
      <Matrix
        data={data}
        metric={metric}
        setMetric={setMetric}
        key={JSON.stringify([selectedPrompt, lang, arm])}
        scope={{ prompt: selectedPrompt, lang, arm }}
      />
    </div>
  )
}
