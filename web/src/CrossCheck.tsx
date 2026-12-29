import { useEffect, useState } from 'react'
import type { Metrics } from './types'
import { useLabels } from './labels'
import { useT } from './i18n'

export default function CrossCheck({ metrics: m }: { metrics: Metrics }) {
  const t = useT()
  const { label } = useLabels()
  const f = (v: number | null, digits = 3) =>
    v === null ? t('Undefined', '未定义') : v.toFixed(digits)
  useEffect(() => {
    if (location.hash.split('?')[0] === '#crosscheck')
      document.getElementById('crosscheck')?.scrollIntoView()
  }, [])
  const [live, switchLive] = useState(!!m.crosscheck),
    [pid, select] = useState('')
  const c = live ? m.crosscheck : m.demo_check
  const sub = c?.by_prompt.find((p) => p.prompt_id === pid)
  const points = sub?.scatter ?? c?.scatter ?? []
  return (
    <section className="cross" id="crosscheck">
      <h2>
        <code>07</code> {t('Embedding cross-check', '双 Embedding 交叉验证')}
      </h2>
      <div className="tr-switch">
        <button
          aria-pressed={!live}
          onClick={() => {
            switchLive(false)
            select('')
          }}
        >
          {t('Offline demo', '合成 / 离线演示')}
        </button>
        <button
          aria-pressed={live}
          onClick={() => {
            switchLive(true)
            select('')
          }}
        >
          {t('Two embedding models', '真实双后端')}
        </button>
      </div>
      {!c ? (
        <p className="cross-empty">
          {live
            ? t('This run has no dual-embedding results.', '本批次尚无真实双后端结果。')
            : t('This run has no offline demo.', '本批次未附离线演示。')}
          {t(
            ' Generate a cross-check report from the same raw samples and rebuild the site.',
            '请用同一份原始样本生成交叉验证报告后重新构建。',
          )}
        </p>
      ) : (
        <>
          {!live && (
            <p className="cross-warning">
              {t(
                'Offline or synthetic comparisons test the pipeline. They cannot establish agreement between semantic embedding models.',
                '离线或合成对照仅供验证流程，不能据此推断语义嵌入模型之间的一致性。',
              )}
            </p>
          )}
          <div className="cross-kpi">
            {[
              ['Spearman ρ', f(c.spearman_rho, 4)],
              ['Kendall τ-b', f(c.kendall_tau, 4)],
              [t('Largest single-prompt rank shift', '单题最大名次漂移'), c.max_rank_drift],
            ].map(([k, v]) => (
              <div key={k}>
                {k}
                <strong>{v}</strong>
              </div>
            ))}
          </div>
          {[c.backend_a, c.backend_b].map((b, i) => (
            <div key={i} className="cross-backend">
              <b>{i ? 'B' : 'A'}</b>　{b.embedding_backend}　/　{b.embedding_model}
              {b.revision ? ' @ ' + b.revision : ''}
            </div>
          ))}
          <div className="cross-heading">
            <h3>{t('Normalized VS comparison', '归一化 VS 对照')}</h3>
            <select
              aria-label={t('Cross-check prompt', '交叉验证题目')}
              value={pid}
              onChange={(e) => select(e.target.value)}
            >
              <option value="">{t('All shared prompts', '全部共同题目')}</option>
              {c.by_prompt.map((p) => (
                <option key={p.prompt_id} value={p.prompt_id}>
                  {p.prompt_id} · {t('Max shift ', '最大漂移 ')}
                  {p.max_rank_drift}
                </option>
              ))}
            </select>
          </div>
          <div className="cross-compare" data-dense={points.length > 6}>
            <svg
              role="img"
              aria-label={t(
                'Scores in embedding space A vs. embedding space B',
                '双向量空间分数散点图',
              )}
              viewBox="-32 -12 260 252"
            >
              {[0, 0.5, 1].map((v) => (
                <g key={v}>
                  <path d={'M0 ' + 200 * v + 'h200 M' + 200 * v + ' 0v200'} stroke="var(--line)" />
                  <text x={200 * v} y="218" textAnchor="middle">
                    {v}
                  </text>
                  <text x="-11" y={204 - 200 * v} textAnchor="end">
                    {v}
                  </text>
                </g>
              ))}
              <path d="M0 200L200 0" stroke="var(--muted)" strokeDasharray="4 4" />
              <text x="211" y="204">
                A
              </text>
              <text x="-4" y="-4">
                B
              </text>
              {points.map((p, i) => (
                <g key={p.model_key}>
                  <circle
                    className="cross-point"
                    cx={p.score_a * 200}
                    cy={200 - p.score_b * 200}
                    r={4}
                    fill="var(--blue)"
                  >
                    <title>{`${i + 1} · ${label(p.model_key)} · A ${f(p.score_a)} / B ${f(p.score_b)}`}</title>
                  </circle>
                  <text
                    x={p.score_a * 200 + (p.score_a > 0.8 ? -20 : 8)}
                    y={200 - p.score_b * 200 + (p.score_b > 0.9 ? 11 : p.score_a === 0 ? -14 : -5)}
                  >
                    {i + 1}
                  </text>
                </g>
              ))}
            </svg>
            <div className="cross-table">
              <div>
                <span>{t('Model', '模型')}</span>
                <span>{t('Rank A → B', '名次 A → B')}</span>
                <span>|Δ|</span>
              </div>
              {points.map((p, i) => (
                <div key={p.model_key}>
                  <span>
                    {i + 1}　{label(p.model_key)}
                    <code>
                      {f(p.score_a)} / {f(p.score_b)}
                    </code>
                  </span>
                  <b>
                    {p.rank_a} → {p.rank_b}
                  </b>
                  <b>{p.abs_drift}</b>
                </div>
              ))}
            </div>
          </div>
          <p>
            {t(
              `The overall ranking gives equal weight to the ${c.n_cells} combinations of prompt, language and sampling method shared by all ${c.n_models} models. The analysis excludes ${c.excluded_cells} incomplete ${c.excluded_cells === 1 ? 'combination' : 'combinations'}. Ties receive the average rank. Correlations are undefined if either embedding model gives all models the same score. The coefficients above describe the overall ranking. Per-prompt shifts compare ranks within one prompt. Even a high correlation can reflect bias shared by both embedding models.`,
              `总榜按 ${c.n_models} 个模型共同覆盖的 ${c.n_cells} 个题目、语种与干预组合等权计算，排除 ${c.excluded_cells} 个不完整组合。并列取平均名次，任一侧全同分时相关系数未定义。上方系数反映总榜，单题漂移比较同题内的排名。高相关无法排除两个后端共有的偏差。`,
            )}
          </p>
        </>
      )}
    </section>
  )
}
