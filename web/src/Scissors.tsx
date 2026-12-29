import { useState } from 'react'
import { ArrowRight, ChevronDown, Info } from 'lucide-react'
import type { Gap, Research } from './types'
import { useT, type Translate } from './i18n'
import { useLabels } from './labels'
import './pairs.css'

type Paired = Gap & { gap: number; vs_en: number; vs_zh: number }
const signed = (x: number, digits = 3) => (x > 0 ? '+' : '') + x.toFixed(digits)
const code = (i: number) => String(i + 1).padStart(2, '0')
const significant = (r: Gap, t: Translate) =>
  r.significant === null
    ? t('Untested', '未检验')
    : r.significant
      ? t('Significant', '显著')
      : t('Not significant', '不显著')
const paired = (r: Gap): r is Paired =>
  r.n_pairs > 0 && r.gap !== null && r.vs_en !== null && r.vs_zh !== null
const interval = (r: Paired, t: Translate) =>
  r.ci95.gap ? '[' + r.ci95.gap.map((x) => x.toFixed(3)).join(', ') + ']' : t('No CI available', '未计算区间')
const summary = (r: Paired, t: Translate) =>
  [
    r.model_key,
    `EN ${r.vs_en.toFixed(4)} → ZH ${r.vs_zh.toFixed(4)}`,
    `Δ ${signed(r.gap, 4)}`,
    interval(r, t),
    significant(r, t),
    `${r.n_pairs} ${t(r.n_pairs === 1 ? 'pair' : 'pairs', '对')}`,
  ].join(' · ')

function tickLimit(raw: number) {
  const base = 10 ** Math.floor(Math.log10(raw || 1))
  return (Math.ceil(((raw || 1) / base) * 2) * base) / 2
}

// Only the text moves to avoid collisions. Fine connector lines preserve the true y values.
function labelPositions(targets: number[], height: number) {
  const order = targets.map((_, i) => i).sort((i, j) => targets[i] - targets[j])
  const result = [...targets]
  let previous = -28
  for (const i of order) {
    result[i] = Math.max(result[i], previous + 28)
    previous = result[i]
  }
  let next = height + 28
  for (const i of order.reverse()) {
    result[i] = Math.min(result[i], next - 28)
    next = result[i]
  }
  return result
}

interface PlotProps {
  rows: Paired[]
  selected: string
  select: (s: string) => void
}

function Slope({ rows, selected, select }: PlotProps) {
  const t = useT()
  const height = Math.max(275, rows.length * 31)
  const max = tickLimit(Math.max(...rows.flatMap((r) => [r.vs_en, r.vs_zh])))
  const y = (x: number) => height * (1 - x / max)
  const en = labelPositions(
    rows.map((r) => y(r.vs_en)),
    height,
  )
  const zh = labelPositions(
    rows.map((r) => y(r.vs_zh)),
    height,
  )
  const active = rows.find((r) => r.model_key === selected) ?? rows[0]

  return (
    <section className="panel pair-slope">
      <div className="pair-title">
        <h2>{t('Scores by language', '语言斜率图')}</h2>
        <span className="pair-muted">Vendi Score</span>
      </div>
      <div className="pair-slope-frame">
        <div className="pair-slope-caption">
          <span>{t('English (EN)', '英文 EN')}</span>
          <ArrowRight size={15} />
          <span>{t('Chinese (ZH)', '中文 ZH')}</span>
        </div>
        <div className="pair-slope-plot" style={{ height }}>
          {[0, 1, 2, 3, 4].map((step) => (
            <div className="pair-guide" key={step} style={{ top: step * 25 + '%' }}>
              <span>{Number((max * (1 - step / 4)).toPrecision(3))}</span>
            </div>
          ))}
          {rows.map((r, i) => {
            const isActive = r.model_key === selected
            const detail = summary(r, t)
            const a = y(r.vs_en),
              b = y(r.vs_zh)
            return (
              <div
                className="pair-thread"
                key={r.model_key}
                data-selected={isActive}
                title={detail}
                onMouseEnter={() => select(r.model_key)}
                onClick={() => select(r.model_key)}
              >
                <svg width="100%" height={height} aria-hidden>
                  <line
                    x1="0"
                    y1={a}
                    x2="100%"
                    y2={b}
                    stroke="currentColor"
                    strokeWidth={isActive ? 2.5 : 1.5}
                  />
                  <line
                    x1="0"
                    y1={a}
                    x2="100%"
                    y2={b}
                    stroke="transparent"
                    strokeWidth={16}
                    className="pair-hover-line"
                  />
                  <line x1={-14} y1={en[i]} x2={0} y2={a} stroke="currentColor" strokeOpacity=".55" />
                  <svg x="100%" overflow="visible" width={14} height={height}>
                    <line x1={0} x2={14} y1={b} y2={zh[i]} stroke="currentColor" strokeOpacity=".55" />
                  </svg>
                  <circle cx={0} cy={a} r="4.3" fill="currentColor" />
                  <circle
                    cx="100%"
                    cy={b}
                    r="3.6"
                    strokeWidth={2}
                    stroke="currentColor"
                    fill="var(--paper)"
                  />
                </svg>
                <button
                  className="pair-end-en"
                  style={{ top: en[i] }}
                  aria-label={detail}
                  aria-pressed={isActive}
                  onFocus={() => select(r.model_key)}
                >
                  <span>{code(i)}</span>
                  {r.vs_en.toFixed(2)}
                </button>
                <button
                  className="pair-end-zh"
                  style={{ top: zh[i] }}
                  aria-label={detail}
                  aria-pressed={isActive}
                  onFocus={() => select(r.model_key)}
                >
                  {r.vs_zh.toFixed(2)}
                  <span>{code(i)}</span>
                </button>
              </div>
            )
          })}
        </div>
      </div>
      <div className="pair-slope-status" aria-live="polite">
        <strong>{active.model_key}</strong>
        <span>
          EN {active.vs_en.toFixed(3)} <ArrowRight size={14} /> ZH {active.vs_zh.toFixed(3)}
        </span>
      </div>
    </section>
  )
}

function Forest({ rows, selected, select }: PlotProps) {
  const t = useT()
  const max = tickLimit(Math.max(...rows.flatMap((r) => [r.gap, ...(r.ci95.gap ?? [])]).map(Math.abs)))
  const position = (v: number) => (v / max + 1) * 50 + '%'
  return (
    <section className="panel pair-forest">
      <div className="pair-title">
        <h2>{t('Paired differences', '配对差值')}</h2>
        <span className="pair-muted">Δ VS · ZH − EN</span>
      </div>
      <div className="pair-forest-head">
        <span>{t('Model / Valid pairs', '模型 / 有效配对')}</span>
        <div className="pair-forest-ticks">
          <span>−{max}</span>
          <span>0</span>
          <span>+{max}</span>
        </div>
        <span>Δ VS / 95% CI</span>
      </div>
      {rows.map((r, i) => {
        const ci = r.ci95.gap
        const detail = summary(r, t)
        return (
          <button
            key={r.model_key}
            className="pair-forest-row"
            aria-label={detail}
            title={detail}
            aria-pressed={selected === r.model_key}
            onMouseEnter={() => select(r.model_key)}
            onFocus={() => select(r.model_key)}
            onClick={() => select(r.model_key)}
          >
            <span className="pair-forest-name">
              <span className="pair-code">{code(i)}</span>
              <span>
                <b>{r.model_key}</b>
                <small>
                  n = {r.n_pairs}
                  <em data-significant={r.significant}>{significant(r, t)}</em>
                </small>
              </span>
            </span>
            <span className="pair-track" aria-hidden>
              {ci && (
                <i
                  className="pair-interval"
                  style={{ left: position(ci[0]), right: position(-ci[1]) }}
                />
              )}
              <i className="pair-dot" style={{ left: position(r.gap) }} />
            </span>
            <span className="pair-stats">
              <strong>{signed(r.gap)}</strong>
              <small>{interval(r, t)}</small>
            </span>
          </button>
        )
      })}
      <div className="pair-note">
        <Info size={15} aria-hidden />
        <div>
          {t(
            'Positive values indicate a higher Vendi Score in Chinese. Each dot shows the observed difference. The line shows the 95% paired bootstrap confidence interval. A difference is significant if the interval excludes zero. With limited samples, the interval can fall to one side of the dot.',
            '正值表示中文侧 VS 更高。圆点为实测差值，横线为配对 Bootstrap 95% 区间。区间严格排除 0 时标为显著。有限样本重采样可能使区间偏离圆点。',
          )}
        </div>
      </div>
    </section>
  )
}

function PairedCharts({ gaps }: { gaps: Gap[] }) {
  const t = useT()
  const rows = gaps.filter(paired).sort((a, b) => Math.abs(b.gap) - Math.abs(a.gap))
  const missing = gaps.filter((r) => !paired(r))
  const [selected, select] = useState(rows[0]?.model_key)
  if (!rows.length)
    return (
      <p className="panel pair-empty">
        {t(
          'No valid pairs. For the selected prompt and sampling method, a pair needs valid responses in both languages at the same sample index.',
          '暂无有效配对。所选题目和干预组需要中英两侧都有效的相同样本序号。',
        )}
      </p>
    )
  const props = { rows, selected, select }
  return (
    <>
      <div className="pair-charts">
        <Slope {...props} />
        <Forest {...props} />
      </div>
      {!!missing.length && (
        <p className="pair-excluded">
          {t('Omitted for lack of valid pairs', '缺少有效配对，未计入图表')} ·{' '}
          {missing.map((r) => r.model_key).join(t(', ', '、'))}
        </p>
      )}
    </>
  )
}

export default function Scissors({ data }: { data: Research }) {
  const t = useT()
  const { armLabels } = useLabels()
  const { gaps } = data.metrics
  const arms = [...new Set(gaps.map((g) => g.intervention))]
  const [arm, setArm] = useState(arms.includes('default') ? 'default' : arms[0])
  const [prompt, setPrompt] = useState(gaps.find((r) => r.intervention === arm && paired(r))?.prompt_id)
  const available = gaps.filter((r) => r.intervention === arm)
  const ids = new Set(available.map((r) => r.prompt_id))
  const current =
    prompt && ids.has(prompt) ? prompt : (available.find(paired)?.prompt_id ?? available[0]?.prompt_id)
  return (
    <div className="pair-page">
      <div className="page-head">
        <div>
          <div className="eyebrow">{t('04 / EN–ZH COMPARISON', '04 / EN–ZH SCISSORS')}</div>
          <h1 className="page-title">{t('Language gap', '中英剪刀差')}</h1>
          <p className="subtitle">
            {t(
              'How does response diversity change for each model when the prompt switches from English to Chinese?',
              '同一模型从英文切换到中文，解空间拓宽了还是收窄了？',
            )}
          </p>
        </div>
        <div className="pair-filters">
          <label>
            {t('Prompt', '题目')}
            <span>
              <select
                aria-label={t('Prompt', '题目')}
                value={current}
                onChange={(e) => setPrompt(e.target.value)}
              >
                {data.atlas.prompts
                  .filter((p) => ids.has(p.id))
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
      <PairedCharts
        key={JSON.stringify([current, arm])}
        gaps={available.filter((r) => r.prompt_id === current)}
      />
    </div>
  )
}
