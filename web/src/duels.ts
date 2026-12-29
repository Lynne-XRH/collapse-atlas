import type { ArenaData, ArenaPrompt, Candidate, Lang, Match } from './types.ts'

export const ROUNDS = 5
export type Side = 'left' | 'right'
export type Duel = {
  prompt: ArenaPrompt
  lang: Lang
  left: Candidate[]
  right: Candidate[]
}

export type Vote = Match & {
  prompt_id: string
  lang: Lang
  round: number
  choice: Side
  prior_reveal: boolean
}

type Source = { model: string; arm: string }
export type Reveal = ReadonlyMap<string, Source>

// Keep the message pair with the error so a language change can update an open alert.
export class ArenaError extends Error {
  readonly english: string

  constructor(english: string, chinese: string) {
    super(chinese)
    this.english = english
  }
}

function shuffle<T>(input: T[]): T[] {
  const items = input.slice()
  for (let i = items.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1))
    const temp = items[i]
    items[i] = items[j]
    items[j] = temp
  }
  return items
}

// No identity data participates in drawing a round. Never mix random pool entries
// on a side: an anonymous flat pool cannot establish a common source.
function readMatches(prompt: ArenaPrompt, lang: Lang): Duel[] {
  const pool = prompt.pools[lang]
  const byID = new Map(pool.map((item) => [item.id, item]))
  if (pool.length !== byID.size)
    throw new ArenaError('The anonymous sample IDs contain duplicates.', '匿名样本编号重复。')
  const used = new Set<string>()
  return (prompt.matches?.[lang] ?? []).map(({ left, right }) => {
    if (left.length !== 5 || right.length !== 5)
      throw new ArenaError(
        'Each group must have exactly five responses.',
        '每组必须恰好包含五条回答。',
      )
    const resolve = (id: string) => {
      const item = byID.get(id)
      if (!item || used.has(id))
        throw new ArenaError(
          'The pairings contain missing or repeated samples.',
          '配对清单中存在缺失或重复的样本。',
        )
      used.add(id)
      return item
    }
    return { prompt, lang, left: left.map(resolve), right: right.map(resolve) }
  })
}

// Draw questions uniformly without replacement, resetting the question list
// when all remaining questions have appeared. Each ID is consumed at most once.
export function draw(arena: ArenaData, lang: Lang): Duel[] {
  const buckets = arena.prompts.map((p) => shuffle(readMatches(p, lang)))
  const result: Duel[] = []
  while (result.length < ROUNDS) {
    const available = shuffle(buckets.filter((group) => group.length))
    if (!available.length) break
    for (const bucket of available) {
      const item = bucket.pop()!
      const swap = Math.random() < 0.5
      result.push({
        ...item,
        left: shuffle(swap ? item.right : item.left),
        right: shuffle(swap ? item.left : item.right),
      })
      if (result.length === ROUNDS) break
    }
  }
  return result
}

export function voteFor(item: Duel, choice: Side, round: number, priorReveal: boolean): Vote {
  return {
    round,
    prompt_id: item.prompt.id,
    lang: item.lang,
    choice,
    left: item.left.map((x) => x.id),
    right: item.right.map((x) => x.id),
    prior_reveal: priorReveal,
  }
}

// Only the fields needed for offline scoring are egress-eligible. In particular
// never spread a user-provided object or serialize the optional reveal lookup.
export function ballot(bundleID: string, votes: Vote[]) {
  return {
    schema_version: 1,
    bundle_id: bundleID,
    votes: votes.map(({ round, prompt_id, lang, left, right, choice, prior_reveal }) => ({
      round,
      prompt_id,
      lang,
      left,
      right,
      choice,
      prior_reveal,
    })),
  }
}

function record(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === 'object' && !Array.isArray(value)
}

function nonempty(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0
}

export function readReveal(arena: ArenaData, data: unknown): Reveal {
  if (!record(data) || data.schema_version !== 1 || data.bundle_id !== arena.bundle_id) {
    throw new ArenaError(
      'The reveal file belongs to a different bundle.',
      '揭盲表与当前批次不匹配。',
    )
  }
  const answers = data.answers
  if (!record(answers) || !nonempty(data.run_id))
    throw new ArenaError('The reveal file is incomplete.', '揭盲表格式不完整。')
  const sources = new Map<string, Source>()
  const identities = new Set<string>()
  for (const prompt of arena.prompts) {
    for (const lang of ['zh', 'en'] as const) {
      for (const candidate of prompt.pools[lang]) {
        const row = answers[candidate.id]
        if (
          !record(row) ||
          sources.has(candidate.id) ||
          row.prompt_id !== prompt.id ||
          row.lang !== lang ||
          !nonempty(row.model_key) ||
          !nonempty(row.intervention) ||
          typeof row.sample_idx !== 'number' ||
          !Number.isSafeInteger(row.sample_idx) ||
          row.sample_idx < 0
        ) {
          throw new ArenaError(
            'The reveal file does not match the anonymous sample pool.',
            '揭盲表与匿名样本池不一致。',
          )
        }
        const identity = JSON.stringify([
          prompt.id,
          lang,
          row.model_key,
          row.intervention,
          row.sample_idx,
        ])
        if (identities.has(identity))
          throw new ArenaError(
            'The reveal file identifies the same sample twice.',
            '揭盲表含重复的样本身份。',
          )
        identities.add(identity)
        sources.set(candidate.id, { model: row.model_key, arm: row.intervention })
      }
      for (const item of readMatches(prompt, lang)) {
        const a = sources.get(item.left[0].id)!
        const b = sources.get(item.right[0].id)!
        const homogeneous = (group: Candidate[], model: string) =>
          group.every((c) => sources.get(c.id)?.model === model && sources.get(c.id)?.arm === a.arm)
        if (
          a.model === b.model ||
          !homogeneous(item.left, a.model) ||
          !homogeneous(item.right, b.model)
        ) {
          throw new ArenaError(
            'The reveal file does not match these pairings.',
            '揭盲表与本批次的配对规则不一致。',
          )
        }
      }
    }
  }
  if (Object.keys(answers).length !== sources.size)
    throw new ArenaError(
      'The reveal file contains data from another bundle.',
      '揭盲表包含其他批次的数据。',
    )
  return sources
}
