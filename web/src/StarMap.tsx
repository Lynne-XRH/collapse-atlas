import { memo, useId, useMemo, useRef, useState, useLayoutEffect } from 'react'
import type { KeyboardEvent, MouseEvent, ReactNode } from 'react'
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleDot,
  Crosshair,
  Pin,
  PinOff,
  X,
} from 'lucide-react'
import type { AtlasPrompt, Group, Lang, Point, Research } from './types'
import './star.css'

const ZONES: Record<string, string> = {
  A: '语言与审美表达',
  B: '现实策略与工程设计',
  C: '反事实与因果推演',
  D: '向量边缘与知识边界',
}
const ARMS: Record<string, string> = {
  default: '默认采样',
  high_temp: '高温采样',
  verbalized_sampling: '概率表述采样',
  random_anchor: '随机锚点',
}
const RULES: Record<string, string> = {
  not_but: '否定转折',
  not_only: '递进转折',
  more_than_just: 'More than just',
  moral_ending: '哲理尾句',
  parallel_triad: '三段排比',
  marker_cluster: '标记词集群',
  too_short: '篇幅过短',
  too_long: '篇幅过长',
  forbidden: '出现禁词',
  sentence_count: '句数不符',
  coined_word: '造词格式',
  gibberish: '疑似乱码',
  wrong_language: '语种不符',
  severe_overlength: '严重超长',
  empty: '空回复',
  refusal: '疑似拒答',
  truncated: '回复截断',
  intervention_parse: '干预解析失败',
}
const label = (id: number | null) => (id == null ? '未归簇' : 'B' + String(id).padStart(2, '0'))
const unique = <T,>(items: T[]) => [...new Set(items)]
type Cell = { group: Group; points: Point[] }
type Spotlight = 'soft' | 'hard' | 'missing' | null
type Bounds = { x0: number; y0: number; dx: number; dy: number }
type Dot = { x: number; y: number; point: Point }

// Both comparison panels use the same coordinate transform. Omit placeholder
// coordinates from all geometry while keeping their records in the inspector.
function boundsFor(cells: Cell[]): Bounds {
  let left = Infinity,
    right = -Infinity,
    bottom = Infinity,
    top = -Infinity
  for (const { points } of cells)
    for (const p of points) {
      if (!p.projected) continue
      left = Math.min(left, p.x)
      right = Math.max(right, p.x)
      bottom = Math.min(bottom, p.y)
      top = Math.max(top, p.y)
    }
  if (left === Infinity) return { x0: 0, y0: 0, dx: 1, dy: 1 }
  const dx = right - left || top - bottom || 1
  const dy = top - bottom || right - left || 1
  return { x0: (left + right - dx) / 2, y0: (bottom + top - dy) / 2, dx, dy }
}

function buildPlot(points: Point[], bounds: Bounds, width: number, height: number) {
  const { x0, y0, dx, dy } = bounds
  const w = width - 56,
    h = height - 42
  const px = (t: number) => 44 + w * (0.09 + 0.82 * t)
  const py = (t: number) => 13 + h * (0.89 - 0.78 * t)
  function axis(start: number, range: number, n: number, project: (t: number) => number) {
    const precision = Math.max(0, Math.min(7, 1 - Math.floor(Math.log10(range / n))))
    return Array.from({ length: n + 1 }, (_, i) => {
      const val = start + (range * i) / n
      const tick = (Math.abs(val) < 1e-10 ? 0 : val).toFixed(precision)
      return { pos: project(i / n), value: tick.length > 7 ? val.toPrecision(3) : tick }
    })
  }
  const xTicks = axis(x0, dx, width < 420 ? 2 : width < 620 ? 4 : 6, px)
  const yTicks = axis(y0, dy, 4, py)
  const dots: Dot[] = []
  // Keep hit testing local, even for runs with thousands of overlapping samples.
  const buckets = new Map<number, Dot[]>()
  const stride = Math.ceil(width / 24) + 2
  const members = new Map<number, Dot[]>()
  for (const point of points) {
    if (!point.projected) continue
    const dot = { point, x: px((point.x - x0) / dx), y: py((point.y - y0) / dy) }
    dots.push(dot)
    const key = Math.floor(dot.x / 24) + stride * Math.floor(dot.y / 24)
    const bucket = buckets.get(key) ?? []
    bucket.push(dot)
    buckets.set(key, bucket)
    if (point.basin !== null) {
      const group = members.get(point.basin) || []
      group.push(dot)
      members.set(point.basin, group)
    }
  }
  const basins = Array.from(members, ([id, group]) => {
    const x = group.reduce((v, d) => v + d.x, 0) / group.length
    const y = group.reduce((v, d) => v + d.y, 0) / group.length
    const span = group.reduce((r, d) => Math.max(r, Math.hypot(x - d.x, y - d.y)), 0)
    const radius = span + (group.length > 1 ? 13 : 8)
    return { x, y, radius, id, n: group.length }
  })
  function neighbours(x: number, y: number) {
    const key = Math.floor(x / 24) + stride * Math.floor(y / 24)
    const hits: Dot[] = []
    for (let row = -1; row <= 1; row++)
      for (let col = -1; col <= 1; col++) {
        const bucket = buckets.get(key + stride * row + col)
        if (bucket) for (const dot of bucket) hits.push(dot)
      }
    return hits
  }
  return { dots, basins, w, h, xTicks, yTicks, neighbours }
}

function matches(p: Point, spot: Spotlight) {
  if (spot === 'missing') return !p.projected
  return spot === 'hard' ? p.invalid : spot === 'soft' ? p.compliance_violation : true
}

type Plot = ReturnType<typeof buildPlot>
const Background = memo(function Background({
  plot,
  ranges,
  spot,
}: {
  plot: Plot
  ranges: boolean
  spot: Spotlight
}) {
  const { w, h, xTicks, yTicks, dots, basins } = plot
  const clip = useId()
  return (
    <>
      <clipPath id={clip}>
        <rect x={44} y={13} width={w} height={h} />
      </clipPath>
      <rect x={44} y={13} width={w} height={h} fill="var(--paper)" stroke="var(--line)" />
      {xTicks.map(({ pos, value }) => (
        <g key={pos}>
          <line x1={pos} y1={13} x2={pos} y2={13 + h} stroke="var(--line)" strokeDasharray="2 3" />
          <text x={pos} y={h + 32} textAnchor="middle">
            {value}
          </text>
        </g>
      ))}
      {yTicks.map(({ pos, value }) => (
        <g key={pos}>
          <line x1={44} y1={pos} x2={44 + w} y2={pos} stroke="var(--line)" strokeDasharray="2 3" />
          <text x={39} y={pos + 3} textAnchor="end">
            {value}
          </text>
        </g>
      ))}
      <g clipPath={`url(#${clip})`}>
        {ranges &&
          basins.map(({ id, x, y, radius, n }) => (
            <circle
              key={id}
              cx={x}
              cy={y}
              r={radius}
              stroke="var(--blue)"
              fill="var(--blue)"
              strokeDasharray={n > 1 ? '4 3' : undefined}
              strokeOpacity={n > 1 ? 0.54 : 0.18}
              fillOpacity={n > 1 ? 0.055 : 0.03}
            />
          ))}
      </g>
      {dots.map(({ point: p, x, y }) => (
        <g
          key={p.sample_idx}
          opacity={matches(p, spot) ? 1 : 0.17}
          transform={`translate(${x} ${y})`}
          data-sample={p.sample_idx}
        >
          {p.invalid ? (
            <path d="M-4 -4L4 4M-4 4L4 -4" stroke="var(--red)" strokeWidth="2.25" />
          ) : (
            <circle r={4.6} fill="var(--blue)" stroke="var(--paper)" strokeWidth="1.3" />
          )}
          {p.compliance_violation && (
            <path d="M0 -8L8 0L0 8L-8 0Z" stroke="var(--red)" strokeWidth="1.45" fill="none" />
          )}
        </g>
      ))}
    </>
  )
})

function Diagram({
  plot,
  active,
  width,
  height,
  ranges,
  spot,
}: {
  plot: Plot
  active: Point
  width: number
  height: number
  ranges: boolean
  spot: Spotlight
}) {
  const dot = plot.dots.find((d) => d.point === active)
  const basin = plot.basins.find((b) => b.id === active.basin)
  if (!dot) return null
  const { x, y } = dot
  const side = x > width - 145 ? -1 : 1
  const offset = y < 65 ? 28 : -28
  const badge = active.basin === null ? '排除' : label(active.basin)
  const caption = badge + ' · #' + active.sample_idx
  const badgeWidth = Math.max(80, caption.length * 7 + 12)
  const color = active.invalid ? 'var(--red)' : 'var(--blue)'
  return (
    <g pointerEvents="none" style={{ color }}>
      {ranges && basin && basin.n === 1 && (
        <circle
          cx={basin.x}
          cy={basin.y}
          r={basin.radius}
          stroke="currentColor"
          strokeDasharray="3 3"
          fill="none"
        />
      )}
      <path
        d={`M44 ${y} H${x} V${height - 29}`}
        fill="none"
        stroke="currentColor"
        opacity=".58"
        strokeDasharray="3 3"
      />
      <circle cx={x} cy={y} r={11} fill="none" stroke="currentColor" strokeWidth="1.5" />
      <path
        d={`M${x + side * 8} ${y + Math.sign(offset) * 8} L${x + side * 28} ${y + offset} h${side * 10}`}
        fill="none"
        stroke="currentColor"
      />
      <g transform={`translate(${x + side * 38 - (side < 0 ? badgeWidth : 0)} ${y + offset})`}>
        <rect y={-11} width={badgeWidth} height={22} rx={3} fill="currentColor" />
        <text className="sm-callout" textAnchor="middle" x={badgeWidth / 2} y={3.5}>
          {caption}
        </text>
      </g>
      {spot && <circle cx={x} cy={y} r={14} stroke="var(--red)" fill="none" />}
    </g>
  )
}

function Field({
  title,
  value,
  onChange,
  children,
}: {
  title: string
  value: string
  onChange: (s: string) => void
  children: ReactNode
}) {
  return (
    <label className="sm-field">
      <span>{title}</span>
      <select aria-label={title} value={value} onChange={(e) => onChange(e.target.value)}>
        {children}
      </select>
      <ChevronDown size={15} aria-hidden="true" />
    </label>
  )
}

function Reply({ active, group, medoid }: { active: Point; group: Group; medoid?: Point }) {
  const sample = group.samples.find((s) => s.sample_idx === active.sample_idx)
  const hard = sample?.audit.hard_flags ?? []
  const soft = sample?.audit.soft_flags ?? []
  const rules = sample?.structure?.patterns
  return (
    <div className="sm-answer">
      <div className="sm-badges">
        <span className="sm-basin">{label(active.basin)}</span>
        {!active.projected && <span>未投影</span>}
        {medoid === active && <span className="sm-basin">簇中心</span>}
        {!active.invalid && !active.compliance_violation && <span>通过审计</span>}
        {active.invalid && (
          <span className="sm-flag">
            硬排除 · {hard.map((id) => RULES[id] || id).join(' / ') || '不计分'}
          </span>
        )}
        {active.compliance_violation && (
          <span className="sm-flag">
            软提醒 · {soft.map((id) => RULES[id] || id).join(' / ') || '约束偏差'}
          </span>
        )}
      </div>
      <p className="sm-text" lang={active.lang}>
        {active.text.trim() ? active.text : '（空回复）'}
      </p>
      <div className="sm-diagnostic">
        <span>AI 腔规则</span>
        <b>
          {!rules ? '未统计' : rules.length ? rules.map((id) => RULES[id] || id).join('、') : '未命中'}
        </b>
      </div>
      {medoid && (
        <div className="sm-medoid">
          <div>
            <Crosshair size={13} /> 中心样本 <strong>#{medoid.sample_idx}</strong>
          </div>
          <p lang={medoid.lang}>{medoid === active ? '当前回复即该簇中心。' : medoid.text}</p>
        </div>
      )}
    </div>
  )
}

function Frequent({ group }: { group: Group }) {
  const terms = group.diversity?.top_terms.slice(0, 5) || []
  return (
    <section className="sm-terms">
      <div className="sm-section-title">
        <h3>高频词项</h3>
        <span>TOP 5 · 次数</span>
      </div>
      {terms.length ? (
        terms.map(({ text, count }) => (
          <div className="sm-term" key={text}>
            <span title={text}>{text}</span>
            <div>
              <i style={{ width: `${(100 * count) / terms[0].count}%` }} />
            </div>
            <b>{count}</b>
          </div>
        ))
      ) : (
        <p>无可统计词项</p>
      )}
    </section>
  )
}

function View({ cell, bounds, projection }: { cell: Cell; bounds: Bounds; projection: string }) {
  const { group, points } = cell
  const d = group.diversity
  const target = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState({ width: 620, height: 358 })
  const [ranges, setRanges] = useState(true)
  const [spot, setSpot] = useState<Spotlight>(null)
  const [active, setActive] = useState<Point>(points.find((p) => p.projected) ?? points[0])
  const [pinned, setPinned] = useState(false)
  useLayoutEffect(() => {
    const element = target.current
    if (!element) return
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect
      if (width > 0 && height > 0) setSize({ width: Math.round(width), height: Math.round(height) })
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  const { width, height } = size
  const plot = useMemo(() => buildPlot(points, bounds, width, height), [points, bounds, width, height])
  const medoidId = d?.medoids.find((m) => m.basin === active?.basin)?.sample_idx
  const medoid = points.find((p) => p.sample_idx === medoidId)
  const count = points.filter((p) => p.basin === active?.basin).length
  const hard = points.filter((p) => p.invalid).length
  const soft = points.filter((p) => p.compliance_violation).length
  const missing = points.length - plot.dots.length
  const available = points.filter((p) => matches(p, spot))
  if (!active) return <article className="panel sm-empty">{group.model_key} 暂无样本。</article>

  function move(step: number) {
    const index = available.indexOf(active)
    setActive(available[(index + step + available.length) % available.length])
    setPinned(true)
  }
  function highlight(mode: Spotlight) {
    const next = mode === spot ? null : mode
    setSpot(next)
    if (!matches(active, next)) setActive(points.find((p) => matches(p, next)) ?? active)
    setPinned(false)
  }
  function inspect(event: MouseEvent<SVGSVGElement>, click: boolean) {
    if (pinned && !click) return
    const rect = event.currentTarget.getBoundingClientRect()
    const x = ((event.clientX - rect.left) * width) / rect.width
    const y = ((event.clientY - rect.top) * height) / rect.height
    // Cycle through coincident and sub-pixel neighbours instead of jittering data.
    const nearby = plot
      .neighbours(x, y)
      .filter((d) => matches(d.point, spot))
      .map((d) => ({ p: d.point, distance: Math.hypot(d.x - x, d.y - y) }))
      .filter((item) => item.distance <= (click ? 17 : 10))
      .sort((a, b) => a.distance - b.distance)
    if (!nearby.length) {
      if (click) setPinned(false)
      return
    }
    const stack = nearby.filter((d) => d.distance - nearby[0].distance < 2.5)
    const index = stack.findIndex((d) => d.p === active)
    const next = click && pinned && index >= 0 ? (index + 1) % stack.length : 0
    setActive(stack[next].p)
    if (click) setPinned(true)
  }
  function keys(e: KeyboardEvent<SVGSVGElement>) {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') move(e.key === 'ArrowRight' ? 1 : -1)
    else if (e.key === 'Escape') setPinned(false)
    else if (e.key === 'Enter' || e.key === ' ') setPinned((s) => !s)
    else return
    e.preventDefault()
  }
  return (
    <article className="panel sm-card" aria-label={group.model_key}>
      <div className="sm-card-top">
        <h2>{group.model_key}</h2>
        <div className="sm-stats">
          <span>
            有效样本{' '}
            <b>
              {group.n_valid}/{group.n}
            </b>
          </span>
          <span>
            Vendi <b>{d?.vendi_score.toFixed(2) ?? '—'}</b>
          </span>
          <span>
            吸引子 <b>{d?.attractor_count ?? '—'}</b>
          </span>
          <span>
            最大簇 <b>{d ? (d.top1_basin_share * 100).toFixed(1) + '%' : '—'}</b>
          </span>
        </div>
      </div>
      <div className="sm-workspace">
        <div className="sm-chart">
          <div className="sm-legend">
            <span>
              {projection.toUpperCase()} · {plot.dots.length} 个投影点
            </span>
            <div>
              {missing > 0 && (
                <button
                  type="button"
                  onClick={() => highlight('missing')}
                  aria-pressed={spot === 'missing'}
                >
                  未投影 {missing}
                </button>
              )}
              <button type="button" onClick={() => setRanges((v) => !v)} aria-pressed={ranges}>
                <CircleDot size={14} />
                簇范围
              </button>
              <button
                type="button"
                disabled={!soft}
                onClick={() => highlight('soft')}
                aria-pressed={spot === 'soft'}
              >
                <i className="sm-diamond" />
                软提醒 {soft}
              </button>
              <button
                type="button"
                disabled={!hard}
                onClick={() => highlight('hard')}
                aria-pressed={spot === 'hard'}
              >
                <X size={14} />
                硬排除 {hard}
              </button>
            </div>
          </div>
          <div className="sm-plot" ref={target}>
            {plot.dots.length ? (
              <svg
                width="100%"
                height="100%"
                viewBox={`0 0 ${width} ${height}`}
                tabIndex={0}
                role="group"
                aria-label="联合投影，左右键切换样本，回车固定，Esc 解除"
                onMouseMove={(e) => inspect(e, false)}
                onClick={(e) => inspect(e, true)}
                onKeyDown={keys}
              >
                <Background plot={plot} ranges={ranges} spot={spot} />
                <Diagram {...{ plot, active, width, height, ranges, spot }} />
              </svg>
            ) : (
              <p className="sm-empty">本组没有可投影的向量。仍可在样本栏查阅原文。</p>
            )}
          </div>
          <div className="sm-foot">
            <span>
              {active.projected ? `X ${active.x.toFixed(5)}   Y ${active.y.toFixed(5)}` : '无坐标'}
            </span>
            {active.basin !== null && (
              <span>
                {label(active.basin)} · {count} 条回答
              </span>
            )}
            <span>{spot ? '再次点按标签可清除高亮' : '点击固定，重复点击可轮换重叠样本'}</span>
          </div>
        </div>
        <aside className="sm-inspector">
          <section className="sm-record">
            <div className="sm-head">
              <h3>
                样本原文 <b>#{active.sample_idx}</b>
              </h3>
              <div>
                <button
                  type="button"
                  aria-pressed={pinned}
                  aria-label={pinned ? '取消固定' : '固定样本'}
                  title={pinned ? '取消固定' : '固定样本'}
                  onClick={() => setPinned(!pinned)}
                >
                  {pinned ? <PinOff size={15} /> : <Pin size={15} />}
                </button>
                <button
                  type="button"
                  disabled={available.length < 2}
                  aria-label="上一条样本"
                  onClick={() => move(-1)}
                >
                  <ChevronLeft size={15} />
                </button>
                <button
                  type="button"
                  disabled={available.length < 2}
                  aria-label="下一条样本"
                  onClick={() => move(1)}
                >
                  <ChevronRight size={15} />
                </button>
              </div>
            </div>
            <Reply {...{ active, group, medoid }} />
          </section>
          <Frequent group={group} />
        </aside>
      </div>
    </article>
  )
}

export default function StarMap({ data, initialModel }: { data: Research; initialModel?: string }) {
  const prompts = data.atlas.prompts
  // Follow leaderboard links even if that model was sampled in just one language or arm.
  const [first] = useState(() => {
    const available = data.metrics.groups.filter((g) => g.model_key === initialModel)
    const query = new URLSearchParams(location.hash.split('?')[1])
    const rank = (g: Group) =>
      (g.intervention === (query.get('arm') || 'default') ? 2 : 0) +
      (g.lang === (query.get('lang') || 'zh') ? 1 : 0)
    return available.sort((a, b) => rank(b) - rank(a))[0]
  })
  const [pid, setPrompt] = useState(first?.prompt_id ?? prompts[0]?.id)
  const [language, setLanguage] = useState<Lang>(first?.lang ?? 'zh')
  const [armPick, setArm] = useState(first?.intervention ?? 'default')
  const [modelA, setA] = useState(initialModel)
  const [modelB, setB] = useState('')
  const [compare, setCompare] = useState(false)
  const [open, setOpen] = useState(false)
  const question: AtlasPrompt = prompts.find((p) => p.id === pid) ?? prompts[0]
  const groups = data.metrics.groups.filter((g) => g.prompt_id === pid)
  const languages = unique(groups.map((g) => g.lang))
  const lang = languages.includes(language) ? language : languages[0]
  const arms = unique(groups.filter((g) => g.lang === lang).map((g) => g.intervention))
  const arm = arms.includes(armPick) ? armPick : arms[0]
  const models = groups.filter((g) => g.lang === lang && g.intervention === arm)
  const diverse = [...models].sort(
    (a, b) => (b.diversity?.vs_ratio ?? -1) - (a.diversity?.vs_ratio ?? -1),
  )
  const a = models.find((g) => g.model_key === modelA) ?? diverse[0]
  const b = models.find((g) => g !== a && g.model_key === modelB) ?? diverse.find((g) => g !== a)
  const both = compare && !!b
  const cells = useMemo<Cell[]>(
    () =>
      (both ? [a, b] : [a])
        .filter((g): g is Group => !!g)
        .map((group) => ({
          group,
          points: question.points.filter(
            (p) => p.lang === lang && p.intervention === arm && p.model_key === group.model_key,
          ),
        })),
    [a, b, both, question, lang, arm],
  )
  const bounds = useMemo(() => boundsFor(cells), [cells])
  if (!question || !a) return <div className="panel sm-empty">本次运行尚无可用的星图数据。</div>
  const measured = new Set(prompts.map((p) => p.id))
  return (
    <section className="star-map">
      <div className="page-head">
        <div>
          <div className="eyebrow">02 / ATTRACTOR MAP</div>
          <h1 className="page-title">吸引子星图</h1>
          <p className="subtitle">每个点是一条回答。簇范围按原始向量分组，二维距离仅供观察。</p>
        </div>
        <div className="sm-switch">
          <button type="button" aria-pressed={!both} onClick={() => setCompare(false)}>
            单模型
          </button>
          <button type="button" aria-pressed={both} disabled={!b} onClick={() => setCompare(true)}>
            双模型对比
          </button>
        </div>
      </div>
      <section className="panel sm-filter" aria-label="星图筛选">
        <div className="sm-filter-row">
          <Field title="基准题目" value={pid} onChange={setPrompt}>
            {Object.entries(ZONES).map(([zone, name]) => (
              <optgroup label={`Zone ${zone} · ${name}`} key={zone}>
                {data.bank
                  .filter((q) => q.zone === zone)
                  .map((q) => (
                    <option key={q.id} value={q.id} disabled={!measured.has(q.id)}>
                      {q.id} · {q.title_zh}
                      {measured.has(q.id) ? '' : '（未采样）'}
                    </option>
                  ))}
              </optgroup>
            ))}
          </Field>
          <div className="sm-field sm-lang">
            <span>语种</span>
            <div className="sm-switch">
              {(['zh', 'en'] as const).map((l) => (
                <button
                  key={l}
                  type="button"
                  disabled={!languages.includes(l)}
                  aria-pressed={l === lang}
                  onClick={() => setLanguage(l)}
                >
                  {l.toUpperCase()}
                </button>
              ))}
            </div>
          </div>
          <Field title="干预组" value={arm} onChange={setArm}>
            {arms.map((v) => (
              <option key={v} value={v}>
                {ARMS[v] ?? v}
              </option>
            ))}
          </Field>
          <Field
            title={both ? '模型 A' : '模型'}
            value={a.model_key}
            onChange={(v) => {
              if (v === b?.model_key) setB(a.model_key)
              setA(v)
            }}
          >
            {models.map((m) => (
              <option key={m.model_key} value={m.model_key}>
                {m.model_key}
              </option>
            ))}
          </Field>
          {both && (
            <Field title="模型 B" value={b.model_key} onChange={setB}>
              {models
                .filter((m) => m !== a)
                .map((m) => (
                  <option key={m.model_key} value={m.model_key}>
                    {m.model_key}
                  </option>
                ))}
            </Field>
          )}
          <button
            type="button"
            aria-expanded={open}
            onClick={() => setOpen(!open)}
            className="sm-prompt-toggle"
          >
            {open ? '收起题干' : '查看题干'}
            <ChevronDown size={14} />
          </button>
        </div>
        {open && (
          <p className="sm-prompt" lang={lang}>
            {lang === 'zh' ? question.prompt_zh : question.prompt_en}
          </p>
        )}
      </section>
      <div className={both ? 'sm-pair' : 'sm-solo'}>
        {cells.map((cell) => (
          <View
            key={JSON.stringify([pid, lang, arm, cell.group.model_key])}
            {...{ cell, bounds }}
            projection={question.projection}
          />
        ))}
      </div>
    </section>
  )
}
