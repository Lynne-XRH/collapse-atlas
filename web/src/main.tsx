import { Component, lazy, Suspense, useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import {
  BookOpen,
  Swords,
  CodeXml,
  Shapes,
  SlidersHorizontal,
  ChartNoAxesColumn,
  Orbit,
  Grid2X2,
  GitCompareArrows,
  Columns2,
  Moon,
  Sun,
  FlaskConical,
  ArrowUpRight,
} from 'lucide-react'
import type { ArenaData, PublicMeta, Research } from './types'
import './style.css'
import Arena from './Arena'

declare const __ARENA_ONLY__: boolean
const solo = __ARENA_ONLY__
const Home = solo ? () => null : lazy(() => import('./Overview'))
const MapView = solo ? () => null : lazy(() => import('./StarMap'))
const Matrix = solo ? () => null : lazy(() => import('./Hivemind'))
const GapView = solo ? () => null : lazy(() => import('./Scissors'))
const Methods = solo ? () => null : lazy(() => import('./Methods'))
const Tracks = solo ? () => null : lazy(() => import('./Tracks'))
const Intervention = solo ? () => null : lazy(() => import('./Intervention'))
const tabs = [
  ...(!solo
    ? ([
        ['overview', '总览', ChartNoAxesColumn],
        ['map', '吸引子星图', Orbit],
        ['hivemind', '撞脸矩阵', Grid2X2],
        ['scissors', '中英剪刀差', GitCompareArrows],
        ['intervention', '干预对照', SlidersHorizontal],
        ['game', '博弈策略', Swords],
        ['code', '代码路径', CodeXml],
        ['svg', 'SVG 图墙', Shapes],
      ] as const)
    : []),
  ['arena', '盲测竞技场', Columns2],
  ...(!solo ? ([['methods', '方法与局限', BookOpen]] as const) : []),
] as const
function locationTab() {
  const section = location.hash.slice(1).split('?')[0]
  return solo ? 'arena' : (tabs.find(([id]) => section === id)?.[0] ?? 'overview')
}
type Tab = ReturnType<typeof locationTab>
function Logo() {
  return (
    <a className="brand" href={solo ? '#arena' : '#overview'}>
      <svg viewBox="-20 -20 40 40" width="36" height="36" role="img" aria-label="Collapse Atlas 标志">
        <g transform="rotate(35)" fill="none" stroke="currentColor" strokeWidth="1.75">
          {[17, 14, 10, 5].map((r) => (
            <ellipse key={r} rx={r} ry="17" />
          ))}
        </g>
      </svg>
      Collapse Atlas
    </a>
  )
}
function Header({ tab }: { tab: Tab }) {
  const [dark, toggle] = useState(() => {
    try {
      return localStorage.getItem('atlas-theme') === 'dark'
    } catch {
      return false
    }
  })
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light'
    try {
      localStorage.setItem('atlas-theme', dark ? 'dark' : 'light')
    } catch {
      /* storage disabled */
    }
  }, [dark])
  const theme = dark ? '切换至浅色主题' : '切换至深色主题'
  return (
    <header className="topbar">
      <div className="wrap top-inner">
        <Logo />
        {!solo && (
          <nav className="nav" aria-label="主导航">
            {tabs.map(([id, title, Icon]) => (
              <a key={id} href={'#' + id} aria-current={tab === id ? 'page' : undefined}>
                <Icon size={17} />
                {title}
              </a>
            ))}
          </nav>
        )}
        <button
          className="icon-btn theme"
          aria-label={theme}
          title={theme}
          onClick={() => toggle(!dark)}
        >
          {dark ? <Sun size={18} /> : <Moon size={18} />}
        </button>
      </div>
    </header>
  )
}
function Warning({ meta }: { meta: PublicMeta }) {
  if (!meta.synthetic && !meta.dry_run) return null
  return (
    <div className="provenance">
      <div className="wrap">
        <FlaskConical size={15} aria-hidden="true" />
        <b>{meta.synthetic ? '合成数据演示' : '离线测试'}</b>
        <span>仅用于验证测量流程，不代表真实模型表现。</span>
        <code>
          {meta.dry_run ? 'DRY RUN' : 'SYNTHETIC'} &nbsp;/&nbsp; {meta.embedding_backend.toUpperCase()}
        </code>
      </div>
    </div>
  )
}
const read = async (name: string) => {
  const response = await fetch(import.meta.env.BASE_URL + 'data/' + name + '.json')
  if (!response.ok) throw Error('数据文件不可用（' + response.status + '）')
  return response.json()
}
class Guard extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() {
    return { failed: true }
  }
  render() {
    return this.state.failed ? <Failure /> : this.props.children
  }
}
function Failure() {
  return (
    <div role="alert" className="panel load">
      <h2>无法读取当前数据包</h2>
      <p>请检查数据文件是否完整，或重新加载页面。</p>
      <button className="btn" onClick={() => location.reload()}>
        重新加载
      </button>
    </div>
  )
}
const waiting = (
  <div className="load" role="status">
    正在读取实验数据…
  </div>
)
function App() {
  const [tab, setTab] = useState<Tab>(locationTab)
  const [arena, setArena] = useState<ArenaData>()
  const [study, setStudy] = useState<Research>()
  const [error, fail] = useState(false)
  const blind = solo || tab === 'arena'
  useEffect(() => {
    const change = () => {
      setTab(locationTab())
      window.scrollTo(0, 0)
    }
    addEventListener('hashchange', change)
    return () => removeEventListener('hashchange', change)
  }, [])
  useEffect(() => {
    document.title = tabs.find((x) => x[0] === tab)?.[1] + ' · Collapse Atlas'
    document
      .querySelector('.nav [aria-current]')
      ?.scrollIntoView({ inline: 'nearest', block: 'nearest' })
  }, [tab])
  useEffect(() => {
    let live = true
    fail(false)
    if (blind && !arena)
      read('arena')
        .then((value) => {
          if (live) setArena(value)
        })
        .catch(() => {
          if (live) fail(true)
        })
    else if (!blind && !solo && !study)
      Promise.all([read('atlas'), read('metrics'), read('bank')])
        .then(([atlas, metrics, bank]) => {
          if (live) setStudy({ atlas, metrics, bank })
        })
        .catch(() => {
          if (live) fail(true)
        })
    return () => {
      live = false
    }
  }, [blind, !!arena, !!study])
  const track = !solo && (tab === 'game' || tab === 'code' || tab === 'svg') ? tab : undefined
  const current = track && study?.metrics.tracks?.[track]
  const meta = blind
    ? arena?.metadata
    : current
      ? { synthetic: current.synthetic, dry_run: false, embedding_backend: 'NO EMBEDDING' }
      : study?.metrics.metadata
  const view = blind
    ? arena && <Arena arena={arena} />
    : study &&
      (track ? (
        <Tracks key={track} name={track} data={study} />
      ) : tab === 'intervention' ? (
        <Intervention data={study} />
      ) : tab === 'map' ? (
        <MapView
          data={study}
          initialModel={new URLSearchParams(location.hash.split('?')[1]).get('model') ?? undefined}
        />
      ) : tab === 'hivemind' ? (
        <Matrix data={study} />
      ) : tab === 'scissors' ? (
        <GapView data={study} />
      ) : tab === 'methods' ? (
        <Methods data={study} />
      ) : (
        <Home data={study} />
      ))
  return (
    <>
      <Header tab={tab} />
      {meta && <Warning meta={meta} />}
      <main className={'wrap main main-' + tab}>
        <Guard key={tab}>
          <Suspense fallback={waiting}>{error ? <Failure /> : (view ?? waiting)}</Suspense>
        </Guard>
      </main>
      <footer className="wrap footer">
        <span>
          Collapse Atlas <code> / v1.0</code>
        </span>
        {blind ? (
          <span>本地盲测 · 选票仅保存在当前页面</span>
        ) : (
          <a href="#methods">
            方法、局限与数据下载 <ArrowUpRight size={14} />
          </a>
        )}
      </footer>
    </>
  )
}
createRoot(document.getElementById('root')!).render(
  <Guard>
    <App />
  </Guard>,
)
