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
import { armLabels, fixed, label, rank, short, avg } from './statistics'
import type { Ranked } from './statistics'
import type { Research, Group, Lang } from './types'
import './overview.css'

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
      // A twisted sheet of sample points, purely illustrative.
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
const digits = [0, 0.25, 0.5, 0.75, 1]
const pct = (v: number) => (v * 100).toFixed(0) + '%'
function RankChart({
  rows,
  active,
  choose,
  inspect,
}: {
  rows: Ranked[]
  active: string
  choose: (id: string) => void
  inspect: (m: Ranked) => void
}) {
  return (
    <section className="panel rank-panel">
      <div className="chart-head">
        <h2>
          模型多样性排名
          <Help title="排名计算方法">
            按归一化 Vendi Score 降序排列。横线表示 95% Bootstrap
            区间，可能不含点估计。选择一行查看原始分数、区间和样本数。
          </Help>
        </h2>
        <div className="whisker-label">
          <span className="whisker" />
          95% Bootstrap CI
        </div>
      </div>
      <div className="rank-grid rank-axis">
        <span>#</span>
        <span>模型</span>
        <span className="scale">
          {digits.map((v) => (
            <i key={v} style={{ left: pct(v) }}>
              {v}
            </i>
          ))}
        </span>
        <span>
          VS ratio <ArrowDown size={12} />
        </span>
      </div>
      <div className="rank-rows">
        {rows.map((m, i) => (
          <button
            key={m.id}
            className={'rank-grid rank-row ' + (active === m.id ? 'hot' : '')}
            onPointerEnter={() => choose(m.id)}
            onPointerLeave={() => choose('')}
            onFocus={() => choose(m.id)}
            onBlur={() => choose('')}
            onClick={() => inspect(m)}
            aria-label={'查看 ' + m.id + '，归一化 VS ' + fixed(m.ratio)}
          >
            <span className="rank-n">{String(i + 1).padStart(2, '0')}</span>
            <span className="rank-name">
              <b>{label(m.id)}</b>
              {label(m.id) !== m.id && (
                <code>
                  <span className="full-name">{m.id}</span>
                  <span className="short-name">{short(m.id)}</span>
                </code>
              )}
            </span>
            <span className="track">
              {digits.map((v) => (
                <i key={v} style={{ left: pct(v) }} />
              ))}
              <span className="bar" style={{ width: m.ratio * 100 + '%' }} />
              {m.ci && (
                <span
                  className={m.ci[1] <= m.ratio && m.ratio > 0 ? 'whisker within' : 'whisker'}
                  style={{ left: 100 * m.ci[0] + '%', width: (m.ci[1] - m.ci[0]) * 100 + '%' }}
                />
              )}
            </span>
            <span className="rank-score">{fixed(m.ratio)}</span>
          </button>
        ))}
      </div>
      {!rows.length && <p className="no-measure">暂无有效样本</p>}
      <div className="chart-foot">
        <span>归一化 Vendi Score · 越高越多样</span>
        <a href="#map">
          进入星图 <ArrowUpRight size={14} />
        </a>
      </div>
    </section>
  )
}

type Interactions = {
  rows: Ranked[]
  active: string
  choose: (id: string) => void
  inspect: (m: Ranked) => void
}
function Scatter({ rows, active, choose, inspect }: Interactions) {
  const min = rows.some((m) => m.quality < 0) ? -1 : 0
  const current = rows.find((m) => m.id === active)
  return (
    <section className="panel quality-panel">
      <div className="chart-head">
        <h2>
          质量与多样性
          <Help title="双轴说明">
            合规率按同时通过硬审计与软约束的回答占比计算。重叠标记仅扣一次，合规率仅是质量代理，不能替代正确性与人工评审。
          </Help>
        </h2>
        <span className="ov-muted">每点一个模型</span>
      </div>
      <div className="plot-wrap">
        <span className="y-name">归一化 VS</span>
        <div className="scatter" aria-label="质量和多样性散点图">
          {digits.map((v) => (
            <div key={'v' + v} className="gridline-v" style={{ left: pct(v) }}>
              <span>{pct(v * (1 - min) + min)}</span>
            </div>
          ))}
          {digits.map((v) => (
            <div key={'h' + v} className="gridline-h" style={{ bottom: pct(v) }}>
              <span>{v.toFixed(2)}</span>
            </div>
          ))}
          <div className="scatter-direction">
            高合规 · 高多样 <ArrowUpRight size={14} />
          </div>
          {rows.map((m, i) => {
            const x = (m.quality - min) / (1 - min)
            const equal = rows.filter((n) => n.quality === m.quality && n.ratio === m.ratio)
            return (
              <button
                key={m.id}
                className={'dot ' + (active === m.id ? 'is-active ' : '') + (x > 0.68 ? 'pin-left' : '')}
                aria-label={m.id + ' 合规率 ' + pct(m.quality) + ' 归一化 VS ' + fixed(m.ratio)}
                onClick={() => inspect(m)}
                style={{
                  left: x * 100 + '%',
                  bottom: m.ratio * 100 + '%',
                  zIndex: active === m.id ? 5 : rows.length - i,
                }}
                onFocus={() => choose(m.id)}
                onBlur={() => choose('')}
                onPointerEnter={() => choose(m.id)}
                onPointerLeave={() => choose('')}
              >
                <span className="dot-mark" />
                {rows.length <= 9 && equal[0] === m && (
                  <code>
                    {short(m.id)}
                    {equal.length > 1 ? ' +' + (equal.length - 1) : ''}
                  </code>
                )}
              </button>
            )
          })}
          {current && (
            <div className={'scatter-tip ' + (current.ratio < 0.5 ? 'above' : 'below')} role="tooltip">
              <strong>{current.id}</strong>
              <span>
                有效合规率 {pct(current.quality)} · VS {fixed(current.ratio)}
              </span>
            </div>
          )}
        </div>
        <span className="x-name">有效合规率</span>
      </div>
      <div className="chart-foot">
        <span>合规率仅反映输出约束的遵守情况</span>
        <a href="#methods">
          计算口径 <ArrowUpRight size={14} />
        </a>
      </div>
    </section>
  )
}
const zones = ['语言与审美表达', '现实策略与工程设计', '反事实与因果推演', '向量边缘与知识边界']
function Zones({ groups, rows, bank }: { groups: Group[]; rows: Ranked[]; bank: Research['bank'] }) {
  return (
    <section className="panel zone-panel">
      <div className="chart-head">
        <h2>
          四大认知区对比
          <Help title="分区统计">
            同一认知区内按有效题目的归一化 VS 做等权平均。空白表示未测量，不计为零。
          </Help>
        </h2>
        <span className="ov-muted">VS ratio · 按题等权平均</span>
      </div>
      <div className="zone-grid">
        {zones.map((name, i) => {
          const zone = 'ABCD'[i],
            ids = new Set(bank.filter((p) => p.zone === zone).map((p) => p.id))
          const gs = groups.filter((g) => ids.has(g.prompt_id) && g.diversity)
          const n = new Set(gs.map((g) => g.prompt_id)).size
          return (
            <article key={name} className={n ? '' : 'unobserved'}>
              <header>
                <code>{zone}</code>
                <h3>{name}</h3>
                <small>
                  {n} / {ids.size}
                </small>
              </header>
              {n ? (
                rows.map((m) => {
                  const values = gs.filter((g) => g.model_key === m.id).map((g) => g.diversity!.vs_ratio)
                  return (
                    <div key={m.id} className="zone-bar" title={m.id}>
                      <span>{short(m.id)}</span>
                      <span>
                        <i style={{ width: values.length ? pct(avg(values)) : '0' }} />
                      </span>
                      <b>{values.length ? fixed(avg(values)) : '—'}</b>
                    </div>
                  )
                })
              ) : (
                <div className="zone-missing">暂无采样</div>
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
  model: Ranked
  close: () => void
  lang: Lang
  arm: string
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return (
    <dialog
      className="detail"
      aria-label="模型详情"
      ref={ref}
      onCancel={close}
      onClick={(e) => {
        if (e.currentTarget === e.target) close()
      }}
    >
      <div>
        <button className="icon-btn" aria-label="关闭" onClick={close}>
          <X size={18} />
        </button>
        <div className="eyebrow">
          {lang.toUpperCase()} / {armLabels[arm] || arm}
        </div>
        <h2>{model.id}</h2>
        <dl>
          {[
            ['归一化 VS', fixed(model.ratio, 5)],
            ['95% Bootstrap CI', model.ci?.map((v) => fixed(v, 5)).join(' – ') ?? '未计算'],
            ['Vendi Score', fixed(model.vs)],
            ['有效合规率', pct(model.quality)],
            ['有效样本 / 样本数', model.valid + ' / ' + model.n],
            ['参与平均的题数', String(model.cells)],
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
            lang +
            '&arm=' +
            encodeURIComponent(arm)
          }
        >
          查看吸引子星图 <ArrowUpRight size={16} />
        </a>
      </div>
    </dialog>
  )
}
export default function Overview({ data }: { data: Research }) {
  const { metrics, bank } = data,
    { metadata: meta } = metrics
  const arms = Array.from(new Set(metrics.groups.map((g) => g.intervention)))
  const [arm, setArm] = useState(arms[0])
  const [lang, setLang] = useState<Lang>(metrics.groups.some((g) => g.lang === 'zh') ? 'zh' : 'en')
  const [active, choose] = useState('')
  const [detail, inspect] = useState<Ranked>()
  const groups = useMemo(
    () => metrics.groups.filter((g) => g.intervention === arm && g.lang === lang),
    [arm, lang, metrics],
  )
  const rows = useMemo(() => rank(groups, meta.seed, meta.n_boot), [groups, meta])
  const models = new Set(metrics.groups.map((g) => g.model_key))
  const ctx = { rows, active, choose, inspect }
  return (
    <div className="overview">
      <div className="ov-hero">
        <div>
          <div className="eyebrow">01 / OVERVIEW · LANGUAGE</div>
          <h1 className="page-title">开放解空间总览</h1>
          <p className="subtitle">传统跑分测量能力的上限。Collapse Atlas 测量开放解空间的宽度。</p>
          <div className="ov-scope">
            <span>
              <Layers3 />
              {models.size} 个模型
            </span>
            <span>
              <FileText />
              {data.atlas.prompts.length} / {bank.length} 道题
            </span>
            <span>
              <MessagesSquare />
              {meta.n_raw.toLocaleString()} 条样本
            </span>
          </div>
        </div>
        <Wave />
      </div>
      <div className="ov-tracks">
        {(
          [
            ['map', '语言语义', Orbit],
            ['game', '博弈策略', Swords],
            ['code', '代码路径', CodeXml],
            ['svg', '视觉几何', Shapes],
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
                {track
                  ? (track.synthetic ? '合成' : id === 'map' && meta.dry_run ? '离线' : '实测') +
                    ' · ' +
                    count +
                    ' 题 · ' +
                    track.n_raw.toLocaleString() +
                    ' 条'
                  : '未采样'}
              </span>
              <code>0{i + 1}</code>
            </a>
          )
        })}
      </div>
      <div className="ov-filters">
        <div className="ov-lang" role="group" aria-label="总览语种">
          {(['zh', 'en'] as const).map((l) => (
            <button
              key={l}
              aria-pressed={lang === l}
              onClick={() => {
                setLang(l)
                choose('')
              }}
            >
              {l === 'zh' ? '中文' : '英文'} <code>{l.toUpperCase()}</code>
            </button>
          ))}
        </div>
        <label className="ov-select">
          <SlidersHorizontal size={15} />
          <span>{armLabels[arm] || arm}</span>
          <ChevronDown size={14} />
          <select aria-label="总览干预组" value={arm} onChange={(e) => setArm(e.target.value)}>
            {Object.entries({
              ...armLabels,
              ...Object.fromEntries(arms.map((a) => [a, armLabels[a] || a])),
            }).map(([key, title]) => (
              <option key={key} disabled={!arms.includes(key)} value={key}>
                {title}
                {arms.includes(key) ? '' : ' · 暂无数据'}
              </option>
            ))}
          </select>
        </label>
        <a
          className="btn ov-download"
          href="./data/metrics.json"
          download="metrics.json"
          aria-label="下载指标 JSON"
        >
          <Download size={16} />
          <span>下载指标</span>
        </a>
      </div>
      <div className="ov-charts">
        <RankChart {...ctx} />
        <Scatter {...ctx} />
      </div>
      <Zones rows={rows} groups={groups} bank={bank} />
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
