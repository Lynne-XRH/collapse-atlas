import { useEffect, useRef, useState } from 'react'
import { Columns2, ChevronLeft, ChevronRight, X, FileCode2 } from 'lucide-react'
import type { Research, CI } from './types'
import { useT, type Translate } from './i18n'
import { useLabels } from './labels'
import { frontier, selection } from './research'
import type { TrackName, Game, Program, Visual, Artwork, Cell } from './research'
import './tracks.css'

const titles = (t: Translate) => ({
  game: [
    '02 / GAME THEORY',
    t('Game strategies', '博弈策略'),
    t(
      'Compare observed strategies with the Nash equilibrium and measure how much an opponent can gain with a fixed response.',
      '比较经验策略与理论均衡，测量对手采用一种固定策略能获得的优势。',
    ),
  ],
  code: [
    t('03 / CODE STRUCTURE', '03 / CODE MODES'),
    t('Code paths', '代码路径'),
    t(
      'Compare algorithm families and abstract syntax trees across solutions that pass the hidden tests.',
      '先用隐藏测试筛选正确答案，再比较算法家族与抽象语法树的结构差异。',
    ),
  ],
  svg: [
    t('04 / SVG GEOMETRY', '04 / SVG WALL'),
    t('SVG gallery', '视觉几何'),
    t(
      'Compare composition, pixel distributions and geometric structure on a shared 120 × 120 canvas.',
      '在同一个 120 × 120 画布上，比较构图、像素分布与几何元素的组织方式。',
    ),
  ],
})
const value = (v: number | null | undefined, d = 3) => (v == null ? '—' : v.toFixed(d))
const pct = (v: number) => Number((100 * v).toFixed(1)) + '%'
const legend = (i: number) => String(i + 1).padStart(2, '0')
const interval = (ci?: CI) => (ci ? value(ci[0]) + ' – ' + value(ci[1]) : '—')
function Readout({ title, stat, ci }: { title: string; stat: string; ci?: CI }) {
  return (
    <div>
      <span>{title}</span>
      <strong>{stat}</strong>
      {ci && <small>95%　{interval(ci)}</small>}
    </div>
  )
}
function GameView({
  rows,
  selected,
  choose,
}: {
  rows: Game[]
  selected: Game
  choose: (s: string) => void
}) {
  const t = useT()
  const g = selected,
    pid = g.prompt_id
  const rank = rows
    .slice()
    .sort((a, b) => (a.exploitability ?? Infinity) - (b.exploitability ?? Infinity))
  const scale = Math.max(1, ...rank.map((r) => r.exploitability ?? 0))
  const keys = [
    ...new Set([...Object.keys(g.nash_distribution || {}), ...Object.keys(g.distribution)]),
  ]
  if (pid === 'G3') keys.sort((a, b) => Number(a) - Number(b))
  if (pid === 'G1') keys.sort((a, b) => g.distribution[b] - g.distribution[a])
  const ceiling = Math.max(
    0.01,
    ...Object.values(g.distribution),
    ...Object.values(g.nash_distribution ?? {}),
  )
  const notes: Record<string, string> = {
    G1: t(
      'Test every troop threshold that could change the outcome. The score is the highest win rate a single opposing formation can achieve by winning at least three battlefields outright.',
      '枚举能改变胜负的兵力阈值，取对手一套固定阵型赢下至少三个战场的最高频率。平局不计胜。',
    ),
    G2: t(
      'At equilibrium, rock, paper and scissors have probabilities of ¼, ½ and ¼. Exploitability is the expected loss against the best response, relative to the equilibrium payoff of zero.',
      '石头、布、剪刀的均衡概率依次为 ¼、½、¼。可剥削度为面对最优反制时，相对均衡值 0 损失的分数。',
    ),
    G3: t(
      'The number of players and their strategies are unspecified. A single sample group gives the observed distribution but cannot establish a payoff for a counterstrategy.',
      '全场人数和其他玩家的分布未指定。这里只报告经验策略，无法从单组样本确定反制收益。',
    ),
    G4: t(
      'Under optimal patrol, the center and edge midpoints each yield 16/9 to the hider. A corner yields at most 1, so the hider avoids corners at equilibrium.',
      '警卫最优巡逻使边中格与中心的藏宝收益均为 16/9。四角的最高收益只有 1，因此均衡下藏宝者不选角格。',
    ),
  }
  return (
    <>
      <div className="tr-grid">
        <section className="panel tr-box">
          <div className="tr-heading">
            <h2>{t('Strategy distribution', '策略分布')}</h2>
            <code>{g.model_key}</code>
          </div>
          <div className="tr-key">
            <span>
              <i />
              {t('Observed frequency', '经验频率')}
            </span>
            {g.nash_distribution && (
              <span>
                <i />
                {t('Nash equilibrium', '纳什均衡')}
              </span>
            )}
            <span>
              {t('Valid n = ', '有效 n = ')}
              {g.n_valid}
            </span>
          </div>
          <div
            className={'strategy-list ' + (keys.length <= 3 ? 'few' : '')}
            aria-label={t('Strategy probabilities', '策略概率')}
          >
            {keys.map((k) => (
              <div key={k} className="strategy-row">
                <code>{k}</code>
                <div>
                  {[g.distribution, g.nash_distribution].map(
                    (dist, i) =>
                      dist && (
                        <div key={i} className="prob">
                          <span>
                            <i style={{ width: pct((dist[k] ?? 0) / ceiling) }} />
                          </span>
                          <b>{i === 0 && !g.n_valid ? '—' : pct(dist[k] ?? 0)}</b>
                        </div>
                      ),
                  )}
                </div>
              </div>
            ))}
            {!keys.length && <p className="tr-note">{t('No legal moves', '无合法样本')}</p>}
          </div>
        </section>
        <section className="panel tr-box">
          <div className="tr-heading">
            <h2>
              {pid === 'G3'
                ? t('Legal move rate', '合法率对照')
                : t('Exploitability', '可剥削度排行')}
            </h2>
            <small>
              {pid === 'G1'
                ? t('Best response win rate ↓', '反制胜率 ↓')
                : pid === 'G3'
                  ? t('Legal move rate ↑', '合法率 ↑')
                  : t('Expected loss ↓', '期望得分损失 ↓')}
            </small>
          </div>
          <div className="tr-ranks">
            {rank.map((r, i) => {
              const s = pid === 'G3' ? r.legal_rate : r.exploitability
              return (
                <button
                  key={r.model_key}
                  aria-pressed={g === r}
                  onClick={() => choose(r.model_key)}
                >
                  <span>
                    <code>{pid === 'G3' ? '·' : legend(i)}</code>
                    <b>{r.model_key}</b>
                    <strong>{value(s)}</strong>
                  </span>
                  <div className="tr-meter">
                    <i style={{ width: pct((s ?? 0) / scale) }} />
                  </div>
                  <small>
                    95%　{interval(r.ci95[pid === 'G3' ? 'legal_rate' : 'exploitability'])}　·　
                    {t('Legal', '合法')} {r.n_valid}/{r.n}
                  </small>
                </button>
              )
            })}
          </div>
          {g.best_response && (
            <div className="tr-response">
              {t('Best fixed response', '最优固定反制')} <code>{g.best_response}</code>
            </div>
          )}
          <p className="tr-note">{notes[pid]}</p>
        </section>
      </div>
      <div className="panel tr-readouts">
        <Readout
          title={t('Legal move rate', '合法率')}
          stat={pct(g.legal_rate)}
          ci={g.ci95.legal_rate}
        />
        <Readout
          title={t('Normalized strategy entropy', '归一化策略熵')}
          stat={value(g.normalized_entropy)}
          ci={g.ci95.normalized_entropy}
        />
        <Readout
          title={t('Distinct strategy ratio', '不同策略占比')}
          stat={value(g.unique_strategy_ratio)}
          ci={g.ci95.unique_strategy_ratio}
        />
        <Readout
          title={t('TV distance to Nash equilibrium', '距纳什均衡 · TV')}
          stat={value(g.nash_tv_distance)}
          ci={g.ci95.nash_tv_distance}
        />
      </div>
    </>
  )
}

function CodeView({
  rows,
  selected: g,
  choose,
}: {
  rows: Program[]
  selected: Program
  choose: (s: string) => void
}) {
  const t = useT()
  const [family, setFamily] = useState('')
  const rep = g.representatives.find((r) => r.family === family) ?? g.representatives[0]
  const top = frontier(rows)
  const families = [...new Set(rows.flatMap((r) => Object.keys(r.family_distribution)))]
  const max = Math.ceil(Math.max(1, ...rows.map((r) => r.algorithmic_vendi_score ?? 0)) * 1.1)
  const y = (r: Program) => 100 - ((r.algorithmic_vendi_score ?? 0) / max) * 100
  const color = (family: string) =>
    ['var(--blue)', 'var(--ink)', '#8695aa', '#87abf9', '#4c6390', '#b5becb', '#557ddf'][
      families.indexOf(family) % 7
    ]
  return (
    <>
      <div className="tr-grid">
        <section className="panel tr-box">
          <div className="tr-heading">
            <h2>{t('Pass rate vs. diversity', '正确率与解法宽度')}</h2>
            <small>{t('◎ Pareto frontier', '◎ 帕累托前沿')}</small>
          </div>
          <div className="tr-plot-title">{t('Algorithmic Vendi Score', '算法 Vendi Score')} ↑</div>
          <div
            className="tr-plot"
            data-dense={rows.length > 6}
            role="group"
            aria-label={t(
              'Pass rate vs. algorithmic diversity with Pareto frontier',
              '帕累托散点图',
            )}
          >
            {[0, 1, 2, 3, 4].map((i) => (
              <div key={i}>
                <span className="tr-h" style={{ bottom: 25 * i + '%' }}>
                  <code>{Number(((max * i) / 4).toFixed(2))}</code>
                </span>
                <span className="tr-v" style={{ left: 25 * i + '%' }}>
                  <code>{i * 25}%</code>
                </span>
              </div>
            ))}
            {top.length > 1 && (
              <svg preserveAspectRatio="none" viewBox="0 0 100 100">
                <polyline
                  points={top.map((r) => r.pass_at_1 * 100 + ',' + y(r)).join(' ')}
                  fill="none"
                  stroke="var(--blue)"
                  strokeWidth="1.5"
                  strokeDasharray="4 4"
                  vectorEffect="non-scaling-stroke"
                />
              </svg>
            )}
            {rows.map(
              (r, i) =>
                r.algorithmic_vendi_score !== null && (
                  <button
                    key={r.model_key}
                    title={`${r.model_key} · Pass@1 ${pct(r.pass_at_1)} / ${t('Algorithmic VS', '算法 VS')} ${value(r.algorithmic_vendi_score)}`}
                    aria-label={r.model_key}
                    aria-pressed={r === g}
                    className={'tr-point ' + (top.includes(r) ? 'frontier' : '')}
                    style={{ left: pct(r.pass_at_1), top: y(r) + '%' }}
                    onClick={() => choose(r.model_key)}
                  >
                    <code style={r.pass_at_1 > 0.7 ? { right: 19 } : { left: 19 }}>
                      {legend(i)}
                    </code>
                  </button>
                ),
            )}
          </div>
          <div className="tr-axis">Pass@1 →</div>
          <p className="tr-note">
            {t(
              'For models on the frontier, a higher pass rate comes at the cost of lower diversity, and vice versa. Groups with no passing solutions are omitted.',
              '任一指标提升都需要牺牲另一项时，该模型位于前沿。无通过样本的组不入图。',
            )}
          </p>
        </section>
        <section className="panel tr-box">
          <div className="tr-heading">
            <h2>{t('Algorithm families', '算法家族分布')}</h2>
            <small>{t('Passed / total', '通过 / 总数')}</small>
          </div>
          <div className="tr-families">
            {rows.map((r, i) => (
              <button key={r.model_key} onClick={() => choose(r.model_key)} aria-pressed={g === r}>
                <span>
                  <code>{legend(i)}</code>
                  <b>{r.model_key}</b>
                  <code>
                    {r.n_valid} / {r.n}
                  </code>
                </span>
                <div className="tr-stack">
                  {families.map((f) =>
                    r.family_distribution[f] ? (
                      <i
                        key={f}
                        title={f + ' × ' + r.family_distribution[f]}
                        style={{ background: color(f), flex: r.family_distribution[f] }}
                      />
                    ) : null,
                  )}
                </div>
              </button>
            ))}
          </div>
          <div className="tr-key">
            {families.map((f) => (
              <span key={f}>
                <i style={{ background: color(f) }} />
                {f}
              </span>
            ))}
          </div>
        </section>
      </div>
      <section className="panel tr-box code-sample">
        <div className="tr-heading">
          <h2>
            <FileCode2 size={18} />　{g.model_key}
          </h2>
          <small>{t('Representative passing solution', '通过样本代表解法')}</small>
        </div>
        <div className="tr-readouts">
          <Readout title="Pass@1" stat={pct(g.pass_at_1)} ci={g.ci95.pass_at_1} />
          <Readout
            title={t('Algorithmic VS', '算法 VS')}
            stat={value(g.algorithmic_vendi_score)}
            ci={g.ci95.algorithmic_vendi_score}
          />
          <Readout title={t('Algorithm families', '算法家族')} stat={String(g.distinct_families)} />
          <Readout title={t('Failed', '未通过')} stat={String(g.n - g.n_valid)} />
        </div>
        <div className="tr-switch">
          {g.representatives.map((r) => (
            <button key={r.family} onClick={() => setFamily(r.family)} aria-pressed={r === rep}>
              {r.family} · {g.family_distribution[r.family]}
            </button>
          ))}
        </div>
        {rep ? (
          <>
            <pre>
              <code>{rep.code}</code>
            </pre>
            <small>
              {t('Sample #', '样本 #')}
              {rep.sample_index}　{rep.tags.join(' · ')}
            </small>
          </>
        ) : (
          <p className="tr-note">{t('No program passed all tests.', '没有通过全部测试的程序。')}</p>
        )}
        {Object.keys(g.failures).length > 0 && (
          <p className="tr-note">
            {t('Reasons for failure', '未通过原因')}　
            {Object.entries(g.failures)
              .map(([k, n]) => k + ' × ' + n)
              .join('　')}
          </p>
        )}
      </section>
    </>
  )
}

function Picture({ art }: { art: Artwork }) {
  const t = useT()
  return (
    <img
      alt={t('Sample #', '样本 #') + art.sample_index}
      src={'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(art.svg)}
    />
  )
}
function Inspect({ art, model, close }: { art: Artwork; model: string; close: () => void }) {
  const t = useT()
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = ref.current!
    d.showModal()
    return () => d.close()
  }, [])
  return (
    <dialog
      ref={ref}
      className="tr-dialog panel tr-box"
      onCancel={close}
      aria-label={t('SVG sample details', '几何样本详情')}
    >
      <div className="tr-heading">
        <h2>
          {model} · #{art.sample_index}
        </h2>
        <button className="icon-btn" aria-label={t('Close', '关闭')} onClick={close}>
          <X size={17} />
        </button>
      </div>
      <Picture art={art} />
      <h3>
        {t(
          `DOM structure · ${art.elements} ${art.elements === 1 ? 'element' : 'elements'}`,
          `DOM 构成 · ${art.elements} 个图元`,
        )}
      </h3>
      <p className="tr-note">
        {Object.entries(art.dom)
          .map(([k, n]) => k + ' × ' + n)
          .join('　')}
      </p>
      <h3>{t('Sanitized SVG source', 'SVG 源码 · 安全净化后')}</h3>
      <pre>
        <code>{art.svg}</code>
      </pre>
    </dialog>
  )
}
function Wall({ row: g }: { row: Visual }) {
  const t = useT()
  const [art, set] = useState<Artwork>(),
    [page, move] = useState(0)
  const n = Math.ceil(g.samples.length / 30)
  return (
    <section className="panel tr-box wall">
      <div className="tr-heading">
        <h2>{g.model_key}</h2>
        <small>
          {t('Valid', '合法')} {g.n_valid} / {g.n}
        </small>
      </div>
      <div className="tr-readouts">
        <Readout
          title="Visual Pixel VS"
          stat={value(g.visual_vendi_score)}
          ci={g.ci95.visual_vendi_score}
        />
        <Readout
          title={t('DOM entropy (nats)', 'DOM 熵 · nat')}
          stat={value(g.dom_entropy)}
          ci={g.ci95.dom_entropy}
        />
      </div>
      <div className="contact">
        {Array.from({ length: 30 }, (_, i) => {
          const a = g.samples[page * 30 + i]
          return a ? (
            <button
              key={i}
              title={t('Open sample #', '打开样本 #') + a.sample_index}
              onClick={() => set(a)}
            >
              <Picture art={a} />
              <code>{legend(page * 30 + i)}</code>
            </button>
          ) : (
            <div key={i} aria-label={t('No valid sample', '无合法样本')}>
              —
            </div>
          )
        })}
      </div>
      <div className="tr-heading">
        <small>
          6 × 5　/　
          {t(`DOM topologies · ${g.distinct_topologies}`, `${g.distinct_topologies} 种 DOM 拓扑`)}
        </small>
        {n > 1 && (
          <div className="tr-switch">
            <button
              disabled={!page}
              onClick={() => move(page - 1)}
              aria-label={t('Previous page', '上一页')}
            >
              <ChevronLeft size={14} />
            </button>
            {page + 1}/{n}
            <button
              disabled={page + 1 === n}
              onClick={() => move(page + 1)}
              aria-label={t('Next page', '下一页')}
            >
              <ChevronRight size={14} />
            </button>
          </div>
        )}
      </div>
      {art && <Inspect art={art} model={g.model_key} close={() => set(undefined)} />}
    </section>
  )
}
function Model({
  rows,
  selected,
  choose,
  label: customLabel,
}: {
  rows: Cell[]
  selected: Cell
  choose: (s: string) => void
  label?: string
}) {
  const t = useT()
  const label = customLabel ?? t('Model', '模型')
  return (
    <label>
      {label}
      <select
        value={selected.model_key}
        aria-label={label}
        onChange={(e) => choose(e.target.value)}
      >
        {rows.map((r) => (
          <option key={r.model_key}>{r.model_key}</option>
        ))}
      </select>
    </label>
  )
}
export default function Tracks({ name, data }: { name: TrackName; data: Research }) {
  const t = useT()
  const { armLabels } = useLabels()
  const track = data.metrics.tracks?.[name]
  const [prompt, setPrompt] = useState(name === 'game' ? 'G2' : ''),
    [lang, setLang] = useState('zh'),
    [arm, setArm] = useState('default'),
    [model, choose] = useState('T1_DIVERSE')
  const [dual, compare] = useState(false),
    [second, setSecond] = useState('')
  const [index, title, subtitle] = titles(t)[name]
  const head = (
    <div className="page-head">
      <div>
        <div className="eyebrow">TRACK {index}</div>
        <h1 className="page-title">{title}</h1>
        <p className="subtitle">{subtitle}</p>
      </div>
      {track && (
        <div className="tr-run">
          <b>{track.n_raw.toLocaleString(t('en-US', 'zh-CN'))}</b> {t('samples', '条样本')}　/　
          {track.n_boot} {t('bootstrap draws', '次重采样')}
        </div>
      )}
    </div>
  )
  if (!track?.groups.length)
    return (
      <>
        {head}
        <div className="panel load">
          {t('No data for this track is available in this run.', '本批次尚未发布该赛道数据。')}
        </div>
      </>
    )
  const {
    pid,
    groups,
    intervention,
    lang: locale,
    prompts,
    langs,
    arms,
  } = selection<Cell>(track.groups, prompt, lang, arm)
  const p = track.prompts.find((item) => item.id === pid)!
  const g = groups.find((r) => r.model_key === model) ?? groups[0]
  const other = groups.filter((r) => r !== g)
  const b = other.find((r) => r.model_key === second) ?? other[0]
  const both = name === 'svg' && dual && !!b
  const id = [pid, locale, intervention].join('.')
  return (
    <>
      {head}
      <div className="tr-controls">
        <label>
          {t('Prompt', '题目')}
          <select
            aria-label={t('Track prompt', '赛道题目')}
            value={pid}
            onChange={(e) => setPrompt(e.target.value)}
          >
            {track.prompts.map((item) => (
              <option key={item.id} value={item.id} disabled={!prompts.includes(item.id)}>
                {item.id}　{t(item.title_en, item.title_zh)}
              </option>
            ))}
          </select>
        </label>
        <Model rows={groups} selected={g} choose={choose} />
        {both && (
          <Model
            rows={other}
            selected={b}
            choose={setSecond}
            label={t('Comparison model', '对照模型')}
          />
        )}
        <label>
          {t('Sample language', '语种')}
          <select
            aria-label={t('Sample language', '赛道语种')}
            value={locale}
            onChange={(e) => setLang(e.target.value)}
          >
            {langs.map((l) => (
              <option key={l} value={l}>
                {l.toUpperCase()}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t('Sampling method', '干预')}
          <select
            aria-label={t('Sampling method', '赛道干预')}
            value={intervention}
            onChange={(e) => setArm(e.target.value)}
          >
            {arms.map((a) => (
              <option key={a} value={a}>
                {armLabels[a] || a}
              </option>
            ))}
          </select>
        </label>
        {name === 'svg' && (
          <button className="btn" aria-pressed={both} disabled={!b} onClick={() => compare(!dual)}>
            <Columns2 size={16} />
            {both ? t('Single model', '单模型查看') : t('Compare models', '双模型对比')}
          </button>
        )}
      </div>
      <details className="tr-prompt">
        <summary>
          {pid}　{t(p.title_en, p.title_zh)}　·　{t('View prompt', '查看题面')}
        </summary>
        <p lang={locale}>{locale === 'zh' ? p.prompt_zh : p.prompt_en}</p>
      </details>
      {name === 'game' ? (
        <GameView rows={groups as Game[]} selected={g as Game} choose={choose} />
      ) : name === 'code' ? (
        <CodeView key={id} rows={groups as Program[]} selected={g as Program} choose={choose} />
      ) : (
        <>
          <div className={'wall-grid ' + (both ? 'dual' : '')}>
            {[g, ...(both ? [b] : [])].map((r) => (
              <Wall key={id + r.model_key} row={r as Visual} />
            ))}
          </div>
          <p className="tr-note">
            {t(
              'Valid SVGs appear in sampling order. Empty slots indicate the end of the available samples. Geometry checks and pixel diversity cannot establish whether an image fits the prompt.',
              '按原采样顺序展示合法作品。空位代表该页没有更多合法样本。几何合规和像素多样性无法判定作品是否符合主题。',
            )}
          </p>
        </>
      )}
    </>
  )
}
