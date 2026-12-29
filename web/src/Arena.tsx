import { useRef, useState } from 'react'
import { ArrowRight, Check, Download, FileKey2, LockKeyhole, RotateCcw, X } from 'lucide-react'
import type { ArenaData, Lang } from './types'
import { ArenaError, ballot, draw, readReveal, ROUNDS, voteFor } from './duels'
import type { Duel, Reveal, Side, Vote } from './duels'
import { useT } from './i18n'
import './arena.css'

const sides: Side[] = ['left', 'right']
const label = { left: 'A', right: 'B' }
const number = (n: number) => String(n).padStart(2, '0')

function saveVotes(arena: ArenaData, votes: Vote[]) {
  const json = JSON.stringify(ballot(arena.bundle_id, votes), null, 2)
  const url = URL.createObjectURL(new Blob([json], { type: 'application/json' }))
  const link = document.createElement('a')
  link.download = 'collapse-votes-' + arena.bundle_id.slice(0, 8) + '.json'
  link.href = url
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 5000)
}

function prepare(arena: ArenaData, lang: Lang) {
  try {
    const rounds = draw(arena, lang)
    if (rounds.length === ROUNDS) return { rounds, error: null }
    const error = rounds.length
      ? new ArenaError(
          `Only ${rounds.length} of five rounds are available in this language. Switch languages or add samples.`,
          `此语种仅有 ${rounds.length} 组对决，尚不足五轮。请切换语种或补齐样本。`,
        )
      : new ArenaError(
          'No pairs are available in this language. Switch languages or export the bundle again with anonymous pairs.',
          '此语种暂无可用对决。请切换语种或重新导出带匿名配对的样本包。',
        )
    return { rounds, error }
  } catch {
    return {
      rounds: [],
      error: new ArenaError(
        'Could not verify the anonymous pairs. Check the sample bundle.',
        '匿名配对数据无法验证，请检查当前样本包。',
      ),
    }
  }
}

function Summary({
  arena,
  rounds,
  votes,
  reveal,
  restart,
}: {
  arena: ArenaData
  rounds: Duel[]
  votes: Vote[]
  reveal: Reveal | null
  restart: () => void
}) {
  const t = useT()
  const prompts = new Set(votes.map((v) => v.prompt_id)).size
  const counts = rounds.map((round, i) => {
    const choice = votes[i].choice
    const unique = (side: Side) => new Set(round[side].map((item) => item.text)).size
    return { chosen: unique(choice), other: unique(choice === 'left' ? 'right' : 'left') }
  })
  const selected = counts.reduce((sum, c) => sum + c.chosen, 0)
  const other = counts.reduce((sum, c) => sum + c.other, 0)
  const synthetic = arena.metadata.synthetic || arena.metadata.dry_run
  return (
    <section className="arena-summary">
      <div className="arena-card panel">
        <div className="arena-stripe">
          <span>COLLAPSE ATLAS / BLIND ARENA</span>
          <span>{rounds[0].lang.toUpperCase()} · 05 / 05</span>
        </div>
        <div className="arena-card-title">
          <h2>{t('Blind arena results', '盲测战报')}</h2>
          {synthetic && <strong>{t('Demo data only', '合成数据 · 仅供演示')}</strong>}
        </div>
        <div className="arena-counts">
          <div>
            {t('Distinct responses in your picks', '入选组不重复文本')}
            <strong>
              {selected}
              <small> / 25</small>
            </strong>
          </div>
          <div>
            {t('Distinct responses in other groups', '另一组不重复文本')}
            <strong>
              {other}
              <small> / 25</small>
            </strong>
          </div>
        </div>
        <div className="arena-summary-row arena-row-header">
          <span>{t('Round', '轮次')}</span>
          <span>{t('Prompt', '题目')}</span>
          <span>{t('Your pick', '我的选择')}</span>
          <span>{t('Pick / Other', '入选 / 对侧')}</span>
        </div>
        {rounds.map((round, i) => {
          const choice = votes[i].choice
          const otherSide = choice === 'left' ? 'right' : 'left'
          return (
            <div className="arena-summary-row" key={i}>
              <span>{number(i + 1)}</span>
              <span>
                {round.prompt.id} · {t(round.prompt.title_en, round.prompt.title_zh)}
              </span>
              <span>
                <b>{t(`Group ${label[choice]}`, `${label[choice]} 组`)}</b>
                {reveal && (
                  <small>
                    {reveal.get(round[choice][0].id)?.model}
                    <br />
                    {t('Other group', '对侧')} {reveal.get(round[otherSide][0].id)?.model}
                  </small>
                )}
              </span>
              <span>
                {counts[i].chosen} / {counts[i].other}
              </span>
            </div>
          )
        })}
        <p className="arena-caption">
          {t(
            'Totals add up the distinct responses in each group. Identical texts count once per group. Paraphrases count separately.',
            '每组按完整原文去重后累加，语义相似的改写仍会分别计数。',
          )}
        </p>
        <div className="arena-stripe">
          <span>BUNDLE {arena.bundle_id.slice(0, 8).toUpperCase()}</span>
          <span>
            {reveal ? t('Local reveal', '本地揭盲') : t('Anonymous', '匿名投票')} · {prompts}{' '}
            {t(prompts === 1 ? 'prompt' : 'prompts', '道题')}
          </span>
        </div>
      </div>
      <div className="arena-actions">
        <button type="button" className="btn primary" onClick={() => saveVotes(arena, votes)}>
          <Download size={16} /> {t('Export votes as JSON', '导出选票 JSON')}
        </button>
        <button type="button" className="btn" onClick={restart}>
          <RotateCcw size={15} /> {t('Try again', '再测一次')}
        </button>
      </div>
      <p className="arena-caption">
        {t(
          'The file contains only anonymous IDs and votes. Save it for offline scoring before you leave or start again.',
          '选票只包含匿名编号和投票记录。请在离开或再测前保存，方便离线计分。',
        )}
      </p>
    </section>
  )
}

export default function Arena({ arena }: { arena: ArenaData }) {
  const t = useT()
  const [lang, setLang] = useState<Lang>(() =>
    prepare(arena, 'zh').error && !prepare(arena, 'en').error ? 'en' : 'zh',
  )
  const [{ rounds, error }, setDeck] = useState(() => prepare(arena, lang))
  const [votes, setVotes] = useState<Vote[]>([])
  const [reveal, setReveal] = useState<Reveal | null>(null)
  const [showResult, setShowResult] = useState(false)
  const [priorReveal, setPriorReveal] = useState(false)
  const [keyError, setKeyError] = useState<ArenaError>()
  const [busy, setBusy] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)
  const startRef = useRef<HTMLDivElement>(null)
  const index = votes.length - (showResult ? 1 : 0)
  const done = votes.length === ROUNDS
  const item = rounds[index]
  const prompts = new Set(rounds.map((round) => round.prompt.id)).size
  const revealRound = showResult && !!reveal

  function reset(next: Lang) {
    setDeck(prepare(arena, next))
    setLang(next)
    setVotes([])
    setShowResult(false)
    setKeyError(undefined)
    setPriorReveal(false)
  }

  async function importFile(file: File) {
    setBusy(true)
    try {
      const data: unknown = JSON.parse(await file.text())
      setReveal(readReveal(arena, data))
      setKeyError(undefined)
    } catch (err) {
      setKeyError(
        err instanceof ArenaError
          ? err
          : new ArenaError(
              'Could not read the file. Choose the JSON reveal file for this bundle.',
              '无法读取文件，请选择本批次的 JSON 揭盲表。',
            ),
      )
    } finally {
      setBusy(false)
    }
  }

  function scrollToStart() {
    if (startRef.current && startRef.current.getBoundingClientRect().top < 0) {
      startRef.current.scrollIntoView({ block: 'start' })
    }
  }

  function cast(side: Side) {
    if (done || showResult) return
    const atEnd = index + 1 === ROUNDS
    setVotes([...votes, voteFor(item, side, index + 1, priorReveal)])
    if (reveal && !atEnd) {
      setShowResult(true)
      setPriorReveal(true)
    }
    scrollToStart()
  }

  return (
    <div className="arena" ref={startRef}>
      <div className="page-head">
        <div>
          <div className="eyebrow">05 / BLIND ARENA</div>
          <h1 className="page-title">{t('Blind arena', '盲测竞技场')}</h1>
          <p className="subtitle">
            {t(
              'Which group repeats itself less? In each of five rounds, compare two sets of responses to the same prompt.',
              '哪一组更不像复读机？比较同一道题的两组回答，连续完成五轮盲选。',
            )}
          </p>
        </div>
        <div className="arena-tools">
          {!done && (
            <div
              className="arena-switch"
              role="group"
              aria-label={t('Sample language', '盲测语种')}
            >
              {(['zh', 'en'] as const).map((option) => (
                <button
                  key={option}
                  type="button"
                  disabled={votes.length > 0}
                  aria-pressed={lang === option}
                  title={
                    votes.length
                      ? t('Sample language is locked for this session.', '本次盲测语种已锁定')
                      : undefined
                  }
                  onClick={() => option !== lang && reset(option)}
                >
                  {option === 'zh' ? t('Chinese', '中文') : t('English', 'EN')}
                </button>
              ))}
            </div>
          )}
          <input
            ref={fileRef}
            type="file"
            accept=".json,application/json"
            hidden
            aria-label={t('Choose a local reveal file', '选择本地揭盲表')}
            onChange={(event) => {
              const file = event.currentTarget.files?.[0]
              event.currentTarget.value = ''
              if (file) void importFile(file)
            }}
          />
          {reveal ? (
            <button
              type="button"
              className="btn"
              onClick={() => {
                setReveal(null)
                setShowResult(false)
              }}
              title={t('Remove reveal file', '移除本地揭盲表')}
            >
              <Check size={15} /> {t('Local reveal enabled', '本地揭盲已启用')} <X size={15} />
            </button>
          ) : (
            <button
              type="button"
              className="btn"
              disabled={busy}
              onClick={() => fileRef.current?.click()}
            >
              <FileKey2 size={16} />{' '}
              {busy ? t('Checking…', '正在校验…') : t('Import reveal file', '导入揭盲表')}
            </button>
          )}
        </div>
      </div>
      {keyError && (
        <p role="alert" className="arena-error">
          {t(keyError.english, keyError.message)}
        </p>
      )}
      {error ? (
        <div className="panel arena-empty">
          <h2>{t('Not enough samples', '样本不足')}</h2>
          <p>{t(error.english, error.message)}</p>
        </div>
      ) : done ? (
        <Summary
          arena={arena}
          rounds={rounds}
          votes={votes}
          reveal={reveal}
          restart={() => reset(lang)}
        />
      ) : (
        <>
          <div className="panel arena-question">
            <div className="arena-round" aria-live="polite">
              <span>
                {t('Round', '第')} {number(index + 1)} / 05{t('', ' 轮')}
              </span>
              <span className="arena-meter" aria-hidden="true">
                {rounds.map((_, i) => (
                  <i key={i} data-active={i <= index} />
                ))}
              </span>
              <small>
                {prompts} {t(prompts === 1 ? 'prompt' : 'prompts', '道题')} ·{' '}
                {t('5 per group', '每组 5 条')}
              </small>
            </div>
            <div>
              <h2>
                <span>{item.prompt.id}</span> {t(item.prompt.title_en, item.prompt.title_zh)}
              </h2>
              <p lang={lang}>{item.prompt[lang === 'zh' ? 'prompt_zh' : 'prompt_en']}</p>
            </div>
          </div>
          <div className="arena-sides">
            {sides.map((side) => (
              <section
                key={side}
                className="panel arena-side"
                data-picked={revealRound && votes[index].choice === side}
              >
                <h3>
                  <b>{label[side]}</b>
                  {revealRound ? (
                    <span>{reveal.get(item[side][0].id)?.model}</span>
                  ) : (
                    <span>{t('Anonymous responses', '匿名样本组')}</span>
                  )}
                  {revealRound && votes[index].choice === side && (
                    <small>{t('Your pick', '已选择')}</small>
                  )}
                </h3>
                <ol lang={lang}>
                  {item[side].map((sample, i) => (
                    <li key={sample.id}>
                      <span>{number(i + 1)}</span>
                      <div>{sample.text}</div>
                    </li>
                  ))}
                </ol>
              </section>
            ))}
          </div>
          <div className="arena-decision">
            {revealRound ? (
              <button
                type="button"
                className="btn primary"
                onClick={() => {
                  setShowResult(false)
                  scrollToStart()
                }}
              >
                {t('Next round', '下一轮')} <ArrowRight size={16} />
              </button>
            ) : (
              sides.map((side) => (
                <button
                  key={side}
                  type="button"
                  className="btn arena-vote"
                  disabled={busy}
                  onClick={() => cast(side)}
                >
                  {t(`Choose group ${label[side]}`, `选择 ${label[side]} 组`)}
                </button>
              ))
            )}
          </div>
        </>
      )}
      <p className="arena-caption arena-privacy">
        <LockKeyhole size={13} />{' '}
        {reveal
          ? t(
              'The reveal file stays in memory on this page. Model names appear only after you vote.',
              '揭盲表仅在本页内存中使用，投票后才显示来源。',
            )
          : t(
              'Voting is anonymous by default. Optional reveal files are checked in your browser and never uploaded.',
              '默认匿名。可选导入本批次揭盲表，仅在本地校验，不会上传。',
            )}
      </p>
    </div>
  )
}
