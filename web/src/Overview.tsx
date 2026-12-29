import { useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import {
  ArrowUpRight,
  Swords,
  CodeXml,
  Shapes,
  Orbit,
  ArrowDown,
  ChevronDown,
  CircleHelp,
  Download,
  Layers3,
  FileText,
  MessagesSquare,
  SlidersHorizontal,
  X,
} from 'lucide-react'
import { fixed, rank, avg } from './statistics'
import { useT } from './i18n'
import { short, useLabels } from './labels'
import type { Ranked } from './statistics'
import type { Research, Group, Lang } from './types'
import './overview.css'

type LangFilter = 'all' | Lang
type SortKey = 'vs' | 'quality' | 'gameG2' | 'codeVs' | 'codePass' | 'svgVs'

interface TrackSummary {
  gameG2: number | null
  codeVs: number | null
  codePass: number | null
  codeFams: string | null
  svgVs: number | null
  svgLegal: number | null
}

type BoardRow = Ranked & TrackSummary

function Wave() {
  const canvas = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const el = canvas.current!
    const render = () => {
      const dpi = Math.min(3, window.devicePixelRatio || 1),
        w = el.clientWidth,
        h = el.clientHeight
      el.width = w * dpi
      el.height = h * dpi
      if (!w || !h) return
      const ctx = el.getContext('2d')!,
        styles = getComputedStyle(el)
      const blue = styles.getPropertyValue('--blue')
      ctx.scale((dpi * w) / 560, (dpi * h) / 164)
      ctx.lineWidth = 0.7
      ctx.strokeStyle = blue
      const line = (x: number, y: number, x1: number, y1: number) => {
        ctx.beginPath()
        ctx.moveTo(x, y)
        ctx.lineTo(x1, y1)
        ctx.stroke()
      }
      ctx.globalAlpha = 0.22
      for (let i = 0; i < 7; i++) {
        const x = 40 + i * 80
        for (let j = 0; j < 4; j++) {
          const y = 19 + j * 42
          line(x - 3, y, x + 3, y)
          line(x, y - 3, x, y + 3)
        }
      }
      ctx.globalAlpha = 0.1
      ctx.setLineDash([2, 5])
      line(17, 82, 555, 82)
      ctx.setLineDash([])
      ctx.fillStyle = blue
      for (let i = 0; i < 149; i++) {
        const u = i / 148
        for (let j = 0; j < 39; j++) {
          const v = (j / 38) * 2 - 1,
            z = (v + 1) * 0.5
          const strength = Math.sin(Math.PI * u) ** 0.66
          const x = 8 + 544 * u + strength * 22 * Math.sin(u * 7 + v * 1.5)
          const y =
            86 +
            strength *
              (39 * Math.sin(u * 9 + v * 1.9 - 0.56) + v * 29 + 18 * Math.cos(u * 15 + v * 2.6 + 2))
          ctx.globalAlpha = (0.04 + 0.84 * strength) * (0.34 + 0.66 * z)
          ctx.beginPath()
          ctx.arc(x, y, 0.6 + strength * (0.37 + 0.35 * z), 0, Math.PI * 2)
          ctx.fill()
        }
      }
    }
    const obs = new ResizeObserver(render),
      theme = new MutationObserver(render)
    obs.observe(el)
    theme.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
    render()
    return () => {
      obs.disconnect()
      theme.disconnect()
    }
  }, [])
  return <canvas className="hero-wave" aria-hidden="true" ref={canvas} />
}

function Help({ children, title }: { children: ReactNode; title: string }) {
  const [open, setOpen] = useState(false)
  return (
    <span className="help-wrap" onMouseLeave={() => setOpen(false)}>
      <button
        aria-label={title}
        aria-expanded={open}
        onClick={(e) => setOpen(e.detail === 0 ? !open : true)}
        onPointerEnter={(e) => {
          if (e.pointerType === 'mouse') setOpen(true)
        }}
        onBlur={() => setOpen(false)}
        onKeyDown={(e) => {
          if (e.key === 'Escape') setOpen(false)
        }}
      >
        <CircleHelp size={15} />
      </button>
      {open && <span role="tooltip">{children}</span>}
    </span>
  )
}

const pct = (v: number) => (v * 100).toFixed(1) + '%'
const pct0 = (v: number) => (v * 100).toFixed(0) + '%'

function clampPct(v: number, min: number, max: number) {
  if (max <= min) return 100
  return Math.max(4, Math.min(100, ((v - min) / (max - min)) * 100))
}

function buildTrackMap(tracks: Research['metrics']['tracks']): Map<string, TrackSummary> {
  const map = new Map<string, TrackSummary>()
  const ensure = (id: string) => {
    if (!map.has(id)) {
      map.set(id, {
        gameG2: null,
        codeVs: null,
        codePass: null,
        codeFams: null,
        svgVs: null,
        svgLegal: null,
      })
    }
    return map.get(id)!
  }
  if (tracks?.game) {
    for (const g of tracks.game.groups) {
      if (g.prompt_id === 'G2' && g.normalized_entropy !== null) {
        ensure(g.model_key).gameG2 = g.normalized_entropy
      }
    }
  }
  if (tracks?.code) {
    const byModel = new Map<string, typeof tracks.code.groups>()
    for (const g of tracks.code.groups) {
      if (!byModel.has(g.model_key)) byModel.set(g.model_key, [])
      byModel.get(g.model_key)!.push(g)
    }
    for (const [id, gs] of byModel) {
      const sorted = [...gs].sort((a, b) => a.prompt_id.localeCompare(b.prompt_id, 'en'))
      const avs = sorted
        .map((g) => g.algorithmic_vendi_score)
        .filter((v): v is number => v !== null)
      const entry = ensure(id)
      entry.codeVs = avs.length ? avg(avs) : null
      entry.codePass = avg(sorted.map((g) => g.pass_at_1))
      entry.codeFams = sorted.map((g) => g.distinct_families).join('/')
    }
  }
  if (tracks?.svg) {
    const byModel = new Map<string, typeof tracks.svg.groups>()
    for (const g of tracks.svg.groups) {
      if (!byModel.has(g.model_key)) byModel.set(g.model_key, [])
      byModel.get(g.model_key)!.push(g)
    }
    for (const [id, gs] of byModel) {
      const vvs = gs.map((g) => g.visual_vendi_score).filter((v): v is number => v !== null)
      const entry = ensure(id)
      entry.svgVs = vvs.length ? avg(vvs) : null
      entry.svgLegal = avg(gs.map((g) => g.legal_rate))
    }
  }
  return map
}

function AALeaderboard({
  rows,
  sortBy,
  setSortBy,
  active,
  choose,
  inspect,
  hasTracks,
}: {
  rows: BoardRow[]
  sortBy: SortKey
  setSortBy: (k: SortKey) => void
  active: string
  choose: (id: string) => void
  inspect: (m: BoardRow) => void
  hasTracks: boolean
}) {
  const t = useT()
  const { label } = useLabels()
  const sorted = useMemo(() => {
    const val = (r: BoardRow, k: SortKey) => r[k] ?? -1
    return [...rows].sort(
      (a, b) => val(b, sortBy) - val(a, sortBy) || a.id.localeCompare(b.id, 'en'),
    )
  }, [rows, sortBy])

  const maxVs = Math.max(...rows.map((r) => r.vs), 2.1)
  const minVs = Math.min(...rows.map((r) => r.vs), 1.5)
  const maxCode = Math.max(...rows.map((r) => r.codeVs ?? 0), 2.1)
  const maxSvg = Math.max(...rows.map((r) => r.svgVs ?? 0), 16)

  const colBtn = (key: SortKey, text: string, sub: string, hint: string) => (
    <button
      type="button"
      title={hint}
      className={'aa-sort ' + (sortBy === key ? 'is-sorted' : '')}
      onClick={() => setSortBy(key)}
    >
      <span>{text}</span>
      <small>{sub}</small>
      {sortBy === key && <ArrowDown size={12} />}
    </button>
  )

  return (
    <section className="panel aa-panel">
      <div className="chart-head">
        <h2>
          {t('Diversity leaderboard', '四赛道多样性总榜')}
          <Help title={t('How models are ranked', '总榜口径')}>
            {t(
              'By default, models rank by mean raw Vendi Score on the language track. Each prompt and language combination has equal weight. Normalizing by sample size can favor models with fewer valid responses.',
              '默认按语言赛道原始 Vendi Score 等权均值降序排列（避免有效样本偏少时归一化分母放大名次）。点击任意列头可按对应维度重排，点击模型行查看详情。',
            )}
          </Help>
        </h2>
        <span className="ov-muted">
          {t(
            'Select a column to sort or a model for details.',
            '点击列头切换排序 · 点击行查看详情',
          )}
        </span>
      </div>

      <div className="aa-scroll">
        <table className="aa-table">
          <thead>
            <tr>
              <th className="aa-col-rank">#</th>
              <th className="aa-col-model">{t('Model', '模型')}</th>
              <th className="aa-col-bar">
                {colBtn(
                  'vs',
                  t('Language', '语言 Vendi'),
                  t('Mean Vendi Score', '原始均值'),
                  t(
                    'Mean raw Vendi Score for valid language responses',
                    '有效语言回答的原始 Vendi Score 均值',
                  ),
                )}
              </th>
              <th className="aa-col-bar">
                {colBtn(
                  'quality',
                  t('Clean rate', '格式合规'),
                  t('Language', 'Clean%'),
                  t(
                    'Share of responses with no hard or soft flags',
                    '未触发硬性或软性标记的回答占比',
                  ),
                )}
              </th>
              {hasTracks && (
                <th className="aa-col-bar">
                  {colBtn(
                    'gameG2',
                    t('Game entropy', '博弈熵 G2'),
                    t('G2 · RPS', '石头剪刀布'),
                    t(
                      'Normalized strategy entropy in weighted rock, paper, scissors',
                      '加权石头剪刀布的归一化策略熵',
                    ),
                  )}
                </th>
              )}
              {hasTracks && (
                <th className="aa-col-bar">
                  {colBtn(
                    'codeVs',
                    t('Code diversity', '代码 AlgVS'),
                    t('AlgVS · Pass@1', '含 Pass@1'),
                    t(
                      'Mean algorithmic Vendi Score and pass rate',
                      '算法 Vendi Score 均值与通过率',
                    ),
                  )}
                </th>
              )}
              {hasTracks && (
                <th className="aa-col-bar">
                  {colBtn(
                    'svgVs',
                    t('SVG diversity', 'SVG VisVS'),
                    t('VisVS · Valid %', '含合法率'),
                    t(
                      'Mean visual Vendi Score and share of valid SVGs',
                      '视觉 Vendi Score 均值与合法率',
                    ),
                  )}
                </th>
              )}
            </tr>
          </thead>
          <tbody>
            {sorted.map((m, i) => (
              <tr
                key={m.id}
                className={active === m.id ? 'is-hot' : ''}
                onPointerEnter={() => choose(m.id)}
                onPointerLeave={() => choose('')}
                onClick={() => inspect(m)}
              >
                <td className="aa-rank">
                  <span className={i < 3 ? 'aa-medal top-' + (i + 1) : ''}>{i + 1}</span>
                </td>
                <td className="aa-model">
                  <b>{label(m.id)}</b>
                  {label(m.id) !== m.id && <code>{m.id}</code>}
                </td>
                <td>
                  <div className="aa-metric">
                    <div className="aa-bar-bg">
                      <span
                        className="aa-bar aa-bar-blue"
                        style={{
                          width: clampPct(m.vs, Math.max(1.0, minVs - 0.15), maxVs + 0.05) + '%',
                        }}
                      />
                    </div>
                    <strong className="aa-num">{fixed(m.vs, 2)}</strong>
                  </div>
                </td>
                <td>
                  <div className="aa-metric">
                    <div className="aa-bar-bg">
                      <span
                        className="aa-bar aa-bar-teal"
                        style={{ width: clampPct(m.quality, 0, 1) + '%' }}
                      />
                    </div>
                    <span className="aa-num">{pct(m.quality)}</span>
                  </div>
                </td>
                {hasTracks && (
                  <td>
                    {m.gameG2 !== null ? (
                      <div className="aa-metric">
                        <div className="aa-bar-bg">
                          <span
                            className="aa-bar aa-bar-amber"
                            style={{ width: Math.max(m.gameG2 > 0 ? 4 : 0, m.gameG2 * 100) + '%' }}
                          />
                        </div>
                        <span className="aa-num">{fixed(m.gameG2, 2)}</span>
                      </div>
                    ) : (
                      <span className="aa-na">—</span>
                    )}
                  </td>
                )}
                {hasTracks && (
                  <td>
                    {m.codeVs !== null ? (
                      <div className="aa-metric">
                        <div className="aa-bar-bg">
                          <span
                            className="aa-bar aa-bar-purple"
                            style={{ width: clampPct(m.codeVs, 1.0, maxCode + 0.05) + '%' }}
                          />
                        </div>
                        <span className="aa-num">
                          {fixed(m.codeVs, 2)}
                          {m.codePass !== null && <small>{pct0(m.codePass)}</small>}
                        </span>
                      </div>
                    ) : (
                      <span className="aa-na">—</span>
                    )}
                  </td>
                )}
                {hasTracks && (
                  <td>
                    {m.svgVs !== null ? (
                      <div className="aa-metric">
                        <div className="aa-bar-bg">
                          <span
                            className="aa-bar aa-bar-rose"
                            style={{ width: clampPct(m.svgVs, 0, maxSvg + 0.5) + '%' }}
                          />
                        </div>
                        <span className="aa-num">
                          {fixed(m.svgVs, 2)}
                          {m.svgLegal !== null && <small>{pct0(m.svgLegal)}</small>}
                        </span>
                      </div>
                    ) : (
                      <span className="aa-na">—</span>
                    )}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!rows.length && (
        <p className="no-measure">{t('No valid samples for these filters.', '暂无有效样本')}</p>
      )}
      <div className="chart-foot">
        <span>
          {t(
            'The default ranking uses raw Vendi Scores. Each column has its own scale.',
            '主榜采用原始 Vendi Score · 柱长按当前赛道区间动态缩放',
          )}
        </span>
        <a href="#map">
          {t('Attractor map', '进入星图')} <ArrowUpRight size={14} />
        </a>
      </div>
    </section>
  )
}

function Scatter({
  rows,
  active,
  choose,
  inspect,
}: {
  rows: BoardRow[]
  active: string
  choose: (id: string) => void
  inspect: (m: BoardRow) => void
}) {
  const t = useT()
  const { label } = useLabels()
  const current = rows.find((m) => m.id === active)
  const yMin = rows.length
    ? Math.max(1.0, Math.floor((Math.min(...rows.map((r) => r.vs)) - 0.08) * 10) / 10)
    : 1.0
  const yMax = rows.length ? Math.ceil((Math.max(...rows.map((r) => r.vs)) + 0.08) * 10) / 10 : 2.2
  const xMin = rows.length
    ? Math.max(0, Math.floor((Math.min(...rows.map((r) => r.quality)) - 0.05) * 10) / 10)
    : 0
  const xMax = 1.0
  const ticks = [0, 0.25, 0.5, 0.75, 1]

  return (
    <section className="panel quality-panel">
      <div className="chart-head">
        <h2>
          {t('Quality and diversity', '质量与多样性分布')}
          <Help title={t('How to read the axes', '双轴说明')}>
            {t(
              'The horizontal axis shows the clean rate, a proxy for quality. The vertical axis shows the raw language Vendi Score. Models in the upper right follow the constraints and produce varied responses.',
              '横轴为有效合规率（质量代理），纵轴为原始语言 Vendi Score。右上角代表“既守规矩又给得出多种解法”，右下角代表“高分单行道”。',
            )}
          </Help>
        </h2>
        <span className="ov-muted">
          {t('One point per model · Axes scale to fit', '每点一个模型 · 坐标自适应缩放')}
        </span>
      </div>
      <div className="plot-wrap">
        <span className="y-name">{t('Language Vendi Score', '语言 Vendi')}</span>
        <div
          className="scatter"
          data-dense={rows.length > 6}
          aria-label={t('Scatter plot of quality and diversity', '质量和多样性散点图')}
        >
          {ticks.map((t) => {
            const val = xMin + t * (xMax - xMin)
            return (
              <div key={'v' + t} className="gridline-v" style={{ left: t * 100 + '%' }}>
                <span>{pct0(val)}</span>
              </div>
            )
          })}
          {ticks.map((t) => {
            const val = yMin + t * (yMax - yMin)
            return (
              <div key={'h' + t} className="gridline-h" style={{ bottom: t * 100 + '%' }}>
                <span>{val.toFixed(2)}</span>
              </div>
            )
          })}
          <div className="scatter-direction">
            {t('High compliance and diversity', '高合规 · 高多样')} <ArrowUpRight size={14} />
          </div>
          {rows.map((m, i) => {
            const x = Math.max(0, Math.min(1, (m.quality - xMin) / Math.max(0.01, xMax - xMin)))
            const y = Math.max(0, Math.min(1, (m.vs - yMin) / Math.max(0.01, yMax - yMin)))
            return (
              <button
                key={m.id}
                className={
                  'dot ' + (active === m.id ? 'is-active ' : '') + (x > 0.5 ? 'pin-left' : '')
                }
                aria-label={
                  label(m.id) +
                  t(' clean rate ', ' 合规率 ') +
                  pct(m.quality) +
                  t(' language VS ', ' 语言 VS ') +
                  fixed(m.vs, 2)
                }
                onClick={() => inspect(m)}
                style={{
                  left: x * 100 + '%',
                  bottom: y * 100 + '%',
                  zIndex: active === m.id ? rows.length + 1 : rows.length - i,
                }}
                onFocus={() => choose(m.id)}
                onBlur={() => choose('')}
                onPointerEnter={() => choose(m.id)}
                onPointerLeave={() => choose('')}
              >
                <span className="dot-mark" />
                <code>{short(m.id)}</code>
              </button>
            )
          })}
          {current && (
            <div
              className={'scatter-tip ' + (current.vs < (yMin + yMax) / 2 ? 'above' : 'below')}
              role="tooltip"
            >
              <strong>{label(current.id)}</strong>
              <span>
                {t('Clean rate', '合规率')} {pct(current.quality)} · {t('Language VS', '语言 VS')}{' '}
                {fixed(current.vs, 3)}
              </span>
            </div>
          )}
        </div>
        <span className="x-name">{t('Clean rate', '有效合规率')}</span>
      </div>
      <div className="chart-foot">
        <span>
          {t(
            'Clean rate measures format and constraint compliance only.',
            '合规率仅反映格式与约束遵守情况',
          )}
        </span>
        <a href="#methods">
          {t('Methods', '计算口径')} <ArrowUpRight size={14} />
        </a>
      </div>
    </section>
  )
}

function Zones({
  groups,
  rows,
  bank,
}: {
  groups: Group[]
  rows: BoardRow[]
  bank: Research['bank']
}) {
  const t = useT()
  const { label, zones } = useLabels()
  return (
    <section className="panel zone-panel">
      <div className="chart-head">
        <h2>
          {t('Diversity by prompt category', '四大认知区对比')}
          <Help title={t('How category scores are calculated', '分区统计')}>
            {t(
              'Each measured prompt in a category contributes equally to the mean raw Vendi Score. We exclude missing scores from the mean.',
              '同一认知区内按有效题目的原始 Vendi Score 做等权平均。空白表示未测量，不计为零。',
            )}
          </Help>
        </h2>
        <span className="ov-muted">
          {t('Mean raw Vendi Score · Equal prompt weights', '原始 Vendi Score · 按题等权平均')}
        </span>
      </div>
      <div className="zone-grid">
        {Object.entries(zones).map(([zone, name]) => {
          const ids = new Set(bank.filter((p) => p.zone === zone).map((p) => p.id))
          const gs = groups.filter((g) => ids.has(g.prompt_id) && g.diversity)
          const n = new Set(gs.map((g) => g.prompt_id)).size
          const scores = rows.map((m) => {
            const values = gs
              .filter((g) => g.model_key === m.id)
              .map((g) => g.diversity!.vendi_score)
            return { m, val: values.length ? avg(values) : null }
          })
          const validVals = scores.map((s) => s.val).filter((v): v is number => v !== null)
          const lo = validVals.length ? Math.max(1.0, Math.min(...validVals) - 0.15) : 1.0
          const hi = validVals.length ? Math.max(...validVals) + 0.05 : 2.2
          return (
            <article key={zone} className={n ? '' : 'unobserved'}>
              <header>
                <code>{zone}</code>
                <h3>{name}</h3>
                <small>
                  {n} / {ids.size}
                </small>
              </header>
              {n ? (
                scores.map(({ m, val }) => (
                  <div key={m.id} className="zone-bar" title={label(m.id)}>
                    <span>{short(m.id)}</span>
                    <span>
                      <i style={{ width: val !== null ? clampPct(val, lo, hi) + '%' : '0' }} />
                    </span>
                    <b>{val !== null ? fixed(val, 2) : '—'}</b>
                  </div>
                ))
              ) : (
                <div className="zone-missing">{t('No samples yet', '暂无采样')}</div>
              )}
            </article>
          )
        })}
      </div>
    </section>
  )
}

function Detail({
  model,
  close,
  lang,
  arm,
}: {
  model: BoardRow
  close: () => void
  lang: LangFilter
  arm: string
}) {
  const t = useT()
  const { armLabels, label } = useLabels()
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  const targetLang = lang === 'all' ? 'zh' : lang
  return (
    <dialog
      className="detail"
      aria-label={t('Model details', '模型详情')}
      ref={ref}
      onCancel={close}
      onClick={(e) => {
        if (e.currentTarget === e.target) close()
      }}
    >
      <div>
        <button className="icon-btn" aria-label={t('Close', '关闭')} onClick={close}>
          <X size={18} />
        </button>
        <div className="eyebrow">
          {lang === 'all' ? 'ZH + EN' : lang.toUpperCase()} / {armLabels[arm] || arm}
        </div>
        <h2>{label(model.id)}</h2>
        <dl>
          {[
            [t('Model ID', '模型 ID'), model.id],
            [t('Raw language Vendi Score', '语言原始 Vendi Score'), fixed(model.vs, 3)],
            [
              '95% Bootstrap CI',
              model.vsCi?.map((v) => fixed(v, 3)).join(' – ') ?? t('Unavailable', '未计算'),
            ],
            [t('Clean rate', '格式合规率 (Clean)'), pct(model.quality)],
            [
              t('Strategy entropy (G2)', '博弈出拳熵 (G2)'),
              model.gameG2 !== null ? fixed(model.gameG2, 3) : '—',
            ],
            [
              t('Code AlgVS / Pass@1', '代码算法 Vendi / Pass@1'),
              model.codeVs !== null
                ? `${fixed(model.codeVs, 2)} · ${model.codePass !== null ? pct(model.codePass) : '—'}${model.codeFams ? ` (${model.codeFams})` : ''}`
                : '—',
            ],
            [
              t('SVG VisVS / Valid %', 'SVG 视觉 Vendi / 合法率'),
              model.svgVs !== null
                ? `${fixed(model.svgVs, 2)} · ${model.svgLegal !== null ? pct(model.svgLegal) : '—'}`
                : '—',
            ],
            [
              t('Valid / total language samples', '有效语言样本 / 总样本'),
              model.valid + ' / ' + model.n,
            ],
          ].map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>
        <a
          className="btn primary"
          href={
            '#map?model=' +
            encodeURIComponent(model.id) +
            '&lang=' +
            targetLang +
            '&arm=' +
            encodeURIComponent(arm)
          }
        >
          {t('Open attractor map', '查看吸引子星图')} <ArrowUpRight size={16} />
        </a>
      </div>
    </dialog>
  )
}

export default function Overview({ data }: { data: Research }) {
  const t = useT()
  const { armLabels } = useLabels()
  const formatCount = (n: number) => n.toLocaleString(t('en-US', 'zh-CN'))
  const { metrics, bank } = data,
    { metadata: meta } = metrics
  const arms = Array.from(new Set(metrics.groups.map((g) => g.intervention)))
  const [arm, setArm] = useState(arms[0])
  const hasBoth =
    metrics.groups.some((g) => g.lang === 'zh') && metrics.groups.some((g) => g.lang === 'en')
  const [lang, setLang] = useState<LangFilter>(
    hasBoth ? 'all' : metrics.groups.some((g) => g.lang === 'zh') ? 'zh' : 'en',
  )
  const [sortBy, setSortBy] = useState<SortKey>('vs')
  const [active, choose] = useState('')
  const [detail, inspect] = useState<BoardRow>()

  const groups = useMemo(
    () =>
      metrics.groups.filter((g) => g.intervention === arm && (lang === 'all' || g.lang === lang)),
    [arm, lang, metrics],
  )
  const trackMap = useMemo(() => buildTrackMap(metrics.tracks), [metrics.tracks])
  const rows: BoardRow[] = useMemo(() => {
    const base = rank(groups, meta.seed, meta.n_boot)
    return base.map((r) => ({
      ...r,
      ...(trackMap.get(r.id) ?? {
        gameG2: null,
        codeVs: null,
        codePass: null,
        codeFams: null,
        svgVs: null,
        svgLegal: null,
      }),
    }))
  }, [groups, meta, trackMap])

  const models = new Set(metrics.groups.map((g) => g.model_key))
  const hasTracks = Boolean(metrics.tracks?.game || metrics.tracks?.code || metrics.tracks?.svg)
  const totalSamples =
    meta.n_raw +
    (metrics.tracks?.game?.n_raw ?? 0) +
    (metrics.tracks?.code?.n_raw ?? 0) +
    (metrics.tracks?.svg?.n_raw ?? 0)

  return (
    <div className="overview">
      <div className="ov-hero">
        <div>
          <div className="eyebrow">01 / OVERVIEW · LEADERBOARD</div>
          <h1 className="page-title">{t('Solution diversity', '开放解空间总览')}</h1>
          <p className="subtitle">
            {t(
              'How much do a model’s answers vary across repeated attempts at the same prompt?',
              '传统跑分测量能力的上限。Collapse Atlas 测量开放解空间的宽度。',
            )}
          </p>
          <div className="ov-scope">
            <span>
              <Layers3 />
              {models.size} {t(models.size === 1 ? 'model' : 'models', '个模型')}
            </span>
            <span>
              <FileText />
              {data.atlas.prompts.length} / {bank.length} {t('language prompts', '道语言题')}
            </span>
            <span>
              <MessagesSquare />
              {formatCount(totalSamples)} {t('samples', '条总样本')}
            </span>
          </div>
        </div>
        <Wave />
      </div>
      <div className="ov-tracks">
        {(
          [
            ['map', t('Language', '语言语义'), Orbit],
            ['game', t('Games', '博弈策略'), Swords],
            ['code', t('Code paths', '代码路径'), CodeXml],
            ['svg', t('SVG gallery', '视觉几何'), Shapes],
          ] as const
        ).map(([id, title, Icon], i) => {
          const track =
            id === 'map'
              ? { groups: data.metrics.groups, n_raw: meta.n_raw, synthetic: meta.synthetic }
              : data.metrics.tracks?.[id]
          const count = new Set(track?.groups.map((g) => g.prompt_id)).size
          return (
            <a key={id} className="panel" href={'#' + id}>
              <div>
                <Icon size={17} />
                <strong>{title}</strong>
                <ArrowUpRight size={14} />
              </div>
              <span>
                {track ? (
                  <>
                    {track.synthetic
                      ? t('Synthetic', '合成')
                      : id === 'map' && meta.dry_run
                        ? t('Offline', '离线')
                        : t('Observed', '实测')}
                    {' · '}
                    {count} {t(count === 1 ? 'prompt' : 'prompts', '题')}
                    {' · '}
                    {formatCount(track.n_raw)} {t('samples', '条')}
                  </>
                ) : (
                  t('No samples yet', '未采样')
                )}
              </span>
              <code>0{i + 1}</code>
            </a>
          )
        })}
      </div>
      <div className="ov-filters">
        <div className="ov-lang" role="group" aria-label={t('Sample language', '总览语种')}>
          {(hasBoth ? (['all', 'zh', 'en'] as const) : (['zh', 'en'] as const)).map((l) => (
            <button
              key={l}
              aria-pressed={lang === l}
              onClick={() => {
                setLang(l)
                choose('')
              }}
            >
              {l === 'all'
                ? t('Both', '双语均值')
                : l === 'zh'
                  ? t('Chinese', '中文')
                  : t('English', '英文')}{' '}
              <code>{l === 'all' ? 'ALL' : l.toUpperCase()}</code>
            </button>
          ))}
        </div>
        <label className="ov-select">
          <SlidersHorizontal size={15} />
          <span>{armLabels[arm] || arm}</span>
          <ChevronDown size={14} />
          <select
            aria-label={t('Sampling method', '总览干预组')}
            value={arm}
            onChange={(e) => setArm(e.target.value)}
          >
            {Object.entries({
              ...armLabels,
              ...Object.fromEntries(arms.map((a) => [a, armLabels[a] || a])),
            }).map(([key, title]) => (
              <option key={key} disabled={!arms.includes(key)} value={key}>
                {title}
                {arms.includes(key) ? '' : t(' · No data', ' · 暂无数据')}
              </option>
            ))}
          </select>
        </label>
        <a
          className="btn ov-download"
          href="./data/metrics.json"
          download="metrics.json"
          aria-label={t('Download metrics as JSON', '下载指标 JSON')}
        >
          <Download size={16} />
          <span>{t('Download metrics', '下载指标')}</span>
        </a>
      </div>

      <AALeaderboard
        rows={rows}
        sortBy={sortBy}
        setSortBy={setSortBy}
        active={active}
        choose={choose}
        inspect={inspect}
        hasTracks={hasTracks}
      />

      <div className="ov-secondary">
        <Scatter rows={rows} active={active} choose={choose} inspect={inspect} />
        <Zones rows={rows} groups={groups} bank={bank} />
      </div>

      {detail && (
        <Detail
          model={detail}
          close={() => {
            inspect(undefined)
            choose('')
          }}
          lang={lang}
          arm={arm}
        />
      )}
    </div>
  )
}
