import { useState } from 'react'
import { armLabels, clean, label } from './statistics'
import type { Group, Research } from './types'
import './tracks.css'

const pct = (v: number) => Number((v * 100).toFixed(1)) + '%'
function Measure({ amount, base, rate = false }: { amount?: number; base?: number; rate?: boolean }) {
  const diff = amount != null && base != null ? amount - base : null
  return (
    <div className="iv-measure">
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
  const { groups } = data.metrics
  const models = [...new Set(groups.map((r) => r.model_key))]
  const [model, choose] = useState(models[0]),
    [p, setP] = useState(''),
    [l, setL] = useState('zh')
  const prompts = data.bank.filter((d) =>
    groups.some((g) => g.prompt_id === d.id && g.model_key === model),
  )
  const pid = (prompts.find((d) => d.id === p) ?? prompts[0]).id
  const langs = [
    ...new Set(groups.filter((g) => g.model_key === model && g.prompt_id === pid).map((g) => g.lang)),
  ]
  const lang = langs.find((x) => x === l) ?? langs[0]
  const selected = armsFor(groups, model, pid, lang)
  const baseline = selected.find((r) => r.intervention === 'default')
  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">INTERVENTION / TEMPERATURE</div>
          <h1 className="page-title">干预对照</h1>
          <p className="subtitle">固定模型、题目和语种，比较四种采样方式下的解空间宽度与合规率。</p>
        </div>
      </div>
      <div className="tr-controls">
        <label>
          模型
          <select aria-label="模型" value={model} onChange={(e) => choose(e.target.value)}>
            {models.map((k) => (
              <option key={k} value={k}>
                {label(k)} · {k}
              </option>
            ))}
          </select>
        </label>
        <label>
          题目
          <select aria-label="题目" value={pid} onChange={(e) => setP(e.target.value)}>
            {prompts.map((t) => (
              <option key={t.id} value={t.id}>
                {t.id}　{t.title_zh}
              </option>
            ))}
          </select>
        </label>
        <label>
          语种
          <select aria-label="语种" value={lang} onChange={(e) => setL(e.target.value)}>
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
          <small>已采样 {selected.length} / 4 组</small>
        </div>
        <div className="iv-table">
          <div className="iv-col">
            <span>采样方式</span>
            <span>温度 T</span>
            <span>归一化 VS</span>
            <span>有效合规率</span>
            <span>有效 / 总数</span>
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
                    <span className="iv-temp">{g.temperature ?? '未记录'}</span>
                    <Measure amount={g.diversity?.vs_ratio} base={ref?.diversity?.vs_ratio} />
                    <Measure amount={clean(g)} base={ref && clean(ref)} rate />
                    <code>
                      {g.n_valid} / {g.n}
                    </code>
                  </>
                ) : (
                  <span className="iv-missing">未采样</span>
                )}
              </div>
            )
          })}
        </div>
        <p className="tr-note">
          竖线表示默认组，变化量相对默认组计算。合规率差以百分点（pp）表示。无有效回答的组不计算
          VS。温度只显示实际请求中记录的统一参数。
        </p>
      </section>
      <section className="panel tr-box iv-foot">
        <h2>怎样解读干预效果</h2>
        <p className="tr-note">
          高温采样改变生成温度，概率表达要求模型给出低概率回答及概率估计，随机锚点为每次生成提供联想线索。解空间变宽时要同时查看合规率与有效样本数。
          {selected.length < 4 ? '当前批次缺少部分干预，不能推断这些干预的效果。' : ''}
        </p>
      </section>
    </>
  )
}
