import { useState } from 'react'
import { clean } from './statistics'
import { useT } from './i18n'
import { useLabels } from './labels'
import type { Group, Research } from './types'
import './tracks.css'

const pct = (v: number) => Number((v * 100).toFixed(1)) + '%'
function Measure({
  amount,
  base,
  rate = false,
  title,
}: {
  amount?: number
  base?: number
  rate?: boolean
  title: string
}) {
  const diff = amount != null && base != null ? amount - base : null
  return (
    <div className="iv-measure" data-label={title}>
      <div>
        <b>{amount == null ? '—' : rate ? pct(amount) : amount.toFixed(3)}</b>
        {diff !== null && (
          <small>
            {diff > 0 ? '+' : ''}
            {rate ? (diff * 100).toFixed(1) + ' pp' : diff.toFixed(3)}
          </small>
        )}
      </div>
      <div className="tr-meter">
        <i style={{ width: pct(amount ?? 0) }} />
        {base != null && <span style={{ left: pct(base) }} />}
      </div>
    </div>
  )
}
export function armsFor(groups: Group[], model: string, prompt: string, locale: string) {
  return groups.filter((g) => g.model_key === model && g.prompt_id === prompt && g.lang === locale)
}
export default function Intervention({ data }: { data: Research }) {
  const t = useT()
  const { label, armLabels } = useLabels()
  const diversity = t('Normalized VS', '归一化 VS')
  const quality = t('Clean rate', '有效合规率')
  const counts = t('Valid / total', '有效 / 总数')
  const { groups } = data.metrics
  const models = [...new Set(groups.map((r) => r.model_key))]
  const [model, choose] = useState(models[0]),
    [p, setP] = useState(''),
    [l, setL] = useState('zh')
  const prompts = data.bank.filter((d) =>
    groups.some((g) => g.prompt_id === d.id && g.model_key === model),
  )
  const header = (
    <div className="page-head">
      <div>
        <div className="eyebrow">INTERVENTION / TEMPERATURE</div>
        <h1 className="page-title">{t('Interventions', '干预对照')}</h1>
        <p className="subtitle">
          {t(
            'Compare diversity and clean rates across four sampling methods for the same model, prompt and language.',
            '固定模型、题目和语种，比较四种采样方式下的解空间宽度与合规率。',
          )}
        </p>
      </div>
    </div>
  )
  if (!prompts.length)
    return (
      <>
        {header}
        <div className="panel load">
          {t('No samples available for this comparison.', '本批次暂无可供对照的样本。')}
        </div>
      </>
    )
  const pid = (prompts.find((d) => d.id === p) ?? prompts[0]).id
  const langs = [
    ...new Set(
      groups.filter((g) => g.model_key === model && g.prompt_id === pid).map((g) => g.lang),
    ),
  ]
  const lang = langs.find((x) => x === l) ?? langs[0]
  const selected = armsFor(groups, model, pid, lang)
  const baseline = selected.find((r) => r.intervention === 'default')
  return (
    <>
      {header}
      <div className="tr-controls">
        <label>
          {t('Model', '模型')}
          <select
            aria-label={t('Model', '模型')}
            value={model}
            onChange={(e) => choose(e.target.value)}
          >
            {models.map((k) => (
              <option key={k} value={k}>
                {label(k)} · {k}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t('Prompt', '题目')}
          <select
            aria-label={t('Prompt', '题目')}
            value={pid}
            onChange={(e) => setP(e.target.value)}
          >
            {prompts.map((item) => (
              <option key={item.id} value={item.id}>
                {item.id}　{t(item.title_en, item.title_zh)}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t('Sample language', '语种')}
          <select
            aria-label={t('Sample language', '语种')}
            value={lang}
            onChange={(e) => setL(e.target.value)}
          >
            {langs.map((k) => (
              <option key={k} value={k}>
                {k.toUpperCase()}
              </option>
            ))}
          </select>
        </label>
      </div>
      <section className="panel tr-box iv-panel">
        <div className="tr-heading">
          <h2>{model}</h2>
          <small>
            {t(`${selected.length} of 4 methods sampled`, `已采样 ${selected.length} / 4 组`)}
          </small>
        </div>
        <div className="iv-table">
          <div className="iv-col">
            <span>{t('Sampling method', '采样方式')}</span>
            <span>{t('Temperature', '温度 T')}</span>
            <span>{diversity}</span>
            <span>{quality}</span>
            <span>{counts}</span>
          </div>
          {['default', 'high_temp', 'verbalized_sampling', 'random_anchor'].map((k) => {
            const g = selected.find((r) => r.intervention === k)
            const ref = k === 'default' ? undefined : baseline
            return (
              <div className="iv-row" key={k}>
                <div>
                  <strong>{armLabels[k]}</strong>
                  <code>{k}</code>
                </div>
                {g ? (
                  <>
                    <span className="iv-temp">{g.temperature ?? t('Unrecorded', '未记录')}</span>
                    <Measure
                      title={diversity}
                      amount={g.diversity?.vs_ratio}
                      base={ref?.diversity?.vs_ratio}
                    />
                    <Measure title={quality} amount={clean(g)} base={ref && clean(ref)} rate />
                    <code data-label={counts}>
                      {g.n_valid} / {g.n}
                    </code>
                  </>
                ) : (
                  <span className="iv-missing">{t('Not sampled', '未采样')}</span>
                )}
              </div>
            )
          })}
        </div>
        <p className="tr-note">
          {t(
            'Vertical lines mark the default values. Changes are relative to this baseline, with clean rate differences in percentage points (pp). VS requires at least one valid response. Temperature appears only when all requests in a group share a recorded value.',
            '竖线表示默认组，变化量相对默认组计算。合规率差以百分点（pp）表示。无有效回答的组不计算 VS。温度只显示实际请求中记录的统一参数。',
          )}
        </p>
      </section>
      <section className="panel tr-box iv-foot">
        <h2>{t('How to interpret the results', '怎样解读干预效果')}</h2>
        <p className="tr-note">
          {t(
            'Higher temperature changes the sampling distribution. Verbalized sampling asks for unlikely responses and their estimated probabilities. A random anchor gives each generation a fresh cue. Check the clean rate and valid count alongside any increase in diversity.',
            '高温采样改变生成温度，概率表达要求模型给出低概率回答及概率估计，随机锚点为每次生成提供联想线索。解空间变宽时要同时查看合规率与有效样本数。',
          )}
          {selected.length < 4 &&
            t(
              ' This run lacks some interventions, so their effects are unknown.',
              '当前批次缺少部分干预，不能推断这些干预的效果。',
            )}
        </p>
      </section>
    </>
  )
}
