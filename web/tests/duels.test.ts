import assert from 'node:assert/strict'
import test from 'node:test'
import type { ArenaData, ArenaPrompt, Lang } from '../src/types.ts'
import { ballot, draw, readReveal, voteFor } from '../src/duels.ts'

function fixture(questionCount = 1, matchCount = 5) {
  const answers: Record<
    string,
    {
      prompt_id: string
      model_key: string
      intervention: string
      lang: Lang
      sample_idx: number
    }
  > = {}
  const prompts: ArenaPrompt[] = []
  let i = 0
  for (let q = 0; q < questionCount; q++) {
    const id = 'A' + q
    const prompt: ArenaPrompt = {
      id,
      zone: 'A',
      title_zh: '题',
      title_en: 'question',
      prompt_zh: '请回答',
      prompt_en: 'Answer',
      pools: { zh: [], en: [] },
      matches: { zh: [], en: [] },
    }
    for (const lang of ['zh', 'en'] as const) {
      for (let m = 0; m < matchCount; m++) {
        const ids = Array.from({ length: 10 }, (_, k) => {
          const opaque = (++i).toString(16).padStart(32, '0')
          answers[opaque] = {
            prompt_id: id,
            model_key: k < 5 ? 'hidden-one' : 'hidden-two',
            intervention: 'default',
            lang,
            sample_idx: 5 * m + (k % 5),
          }
          prompt.pools[lang].push({ id: opaque, text: 'Anonymous sample' })
          return opaque
        })
        prompt.matches![lang].push({ left: ids.slice(0, 5), right: ids.slice(5) })
      }
    }
    prompts.push(prompt)
  }
  const arena: ArenaData = {
    schema_version: 1,
    bundle_id: 'a'.repeat(24),
    metadata: { dry_run: true, synthetic: true, embedding_backend: 'tfidf-svd' },
    prompts,
  }
  return { arena, key: { schema_version: 1, bundle_id: arena.bundle_id, run_id: 'mock', answers } }
}

test('five anonymous duels use distinct IDs, one source per side, one language, no text deduplication', () => {
  const { arena, key } = fixture()
  const original = structuredClone(arena)
  const reveal = readReveal(arena, key)
  const rounds = draw(arena, 'en')
  assert.equal(rounds.length, 5)
  assert.equal(new Set(rounds.flatMap((r) => [...r.left, ...r.right].map((a) => a.id))).size, 50)
  for (const round of rounds) {
    for (const group of [round.left, round.right]) {
      assert.equal(group.length, 5)
      assert.equal(new Set(group.map((a) => reveal.get(a.id)?.model)).size, 1)
      assert.ok(group.every((a) => key.answers[a.id].lang === 'en'))
    }
    assert.notEqual(reveal.get(round.left[0].id)?.model, reveal.get(round.right[0].id)?.model)
  }
  assert.deepEqual(arena, original)
})

test('choose available prompts without replacement and handle short or legacy pools safely', () => {
  const { arena } = fixture(7, 2)
  assert.equal(new Set(draw(arena, 'zh').map((r) => r.prompt.id)).size, 5)
  const short = fixture(1, 2).arena
  assert.equal(draw(short, 'zh').length, 2)
  delete short.prompts[0].matches
  assert.deepEqual(draw(short, 'zh'), [])
})

test('reject duplicate or missing draws and check full reveal identity, batch, group and arm', () => {
  const { arena, key } = fixture()
  const left = arena.prompts[0].matches!.zh[0].left
  assert.throws(() => readReveal(arena, { ...key, bundle_id: 'other' }))
  const missing = structuredClone(key)
  delete missing.answers[left[0]]
  assert.throws(() => readReveal(arena, missing))
  for (const override of [
    { lang: 'en' },
    { model_key: 'other' },
    { intervention: 'other' },
    { sample_idx: -1 },
  ]) {
    const wrong = structuredClone(key)
    Object.assign(wrong.answers[left[0]], override)
    assert.throws(() => readReveal(arena, wrong))
  }
  left[0] = left[1]
  assert.throws(() => draw(arena, 'zh'))
  left[0] = 'not-in-pool'
  assert.throws(() => draw(arena, 'zh'))
})

test('exported ballot contains only anonymous offline-scoring fields after reveal', () => {
  const { arena, key } = fixture()
  const votes = draw(arena, 'zh').map((round, i) => ({
    ...voteFor(round, 'left', i + 1, i > 0),
    accidental: key,
  }))
  const saved = ballot(arena.bundle_id, votes)
  assert.equal(saved.bundle_id, arena.bundle_id)
  assert.equal(saved.votes.length, 5)
  assert.equal(saved.votes[0].prior_reveal, false)
  assert.equal(saved.votes[4].prior_reveal, true)
  assert.ok(saved.votes.every((v) => v.left.length === 5 && v.right.length === 5 && v.choice === 'left'))
  assert.doesNotMatch(
    JSON.stringify(saved),
    /hidden-|model_key|answers|Anonymous sample|run_id|intervention/,
  )
})
