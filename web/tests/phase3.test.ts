import { test } from 'node:test'
import { strict as assert } from 'node:assert'
import { rank, clean } from '../src/statistics.ts'
import { selection, frontier } from '../src/research.ts'
import type { Program } from '../src/research.ts'
import type { Group } from '../src/types.ts'
import { checkImage, publicCheck, publicTracks } from '../scripts/research.mjs'
import { prepare, forbidPrivate } from '../scripts/prepare.mjs'
import { mkdir, readFile, writeFile, mkdtemp, readdir, rm } from 'node:fs/promises'
import { join } from 'node:path'
import { tmpdir } from 'node:os'

test('Overview counts overlapping flags once, including v1 summaries with only flags', () => {
  const row = {
    prompt_id: 'A1',
    model_key: 'a',
    health: { clean_rate: 0.5, invalid_rate: 0.5, compliance_violation_rate: 0.5 },
    n: 2,
    n_valid: 1,
    samples: [
      { audit: { hard_flags: ['refusal'], soft_flags: ['short'] } },
      { audit: { hard_flags: [], soft_flags: [] } },
    ],
    diversity: { vendi_score: 1, vs_ratio: 0, ci95: {} },
  } as Group
  assert.equal(rank([row], 0, 10)[0].quality, 0.5)
  delete row.health.clean_rate
  assert.equal(clean(row), 0.5)
})

test('Missing, dominated and tied solutions on a Pareto frontier', () => {
  const rows = [
    [0.25, 12],
    [0.5, 1],
    [1, 2],
    [1, 2],
    [0.25, 3],
    [0, null],
  ].map(([pass_at_1, algorithmic_vendi_score]) => ({ pass_at_1, algorithmic_vendi_score })) as Program[]
  assert.deepEqual(frontier(rows), [rows[0], rows[2], rows[3]])
})

test('Track selection never blends interventions, languages or prompts', () => {
  const base = { prompt_id: 'V1', lang: 'zh', intervention: 'default' }
  const rows = [
    base,
    { ...base, intervention: 'high_temp' },
    { ...base, prompt_id: 'V2', lang: 'en', intervention: 'random_anchor' },
  ] as Program[]
  assert.deepEqual(selection(rows, 'V1', 'zh', 'high_temp').groups, [rows[1]])
  assert.deepEqual(selection(rows, 'V2', 'zh', 'default').groups, [rows[2]])
  assert.deepEqual(selection(rows, 'missing', 'de', 'missing').groups, [rows[0]])
})

const wrap = (s: string) =>
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">' + s + '</svg>'
const art = '<circle cx="60" cy="60" r="23" fill="#000" />'
test('SVG publishing accepts only the geometry subset and rejects foreign markup, links or excess elements', () => {
  checkImage(wrap('<g>' + art.repeat(12) + '</g>'))
  for (const node of [
    art.repeat(13),
    '<text>hi</text>',
    '<script />',
    '<foreignObject />',
    '<path href="#" />',
    '<g>',
    '<g onload="x"/>',
    '<line style="x"/>',
    '<path fill="URL(abc)" />',
    '<rect id="x"/>',
    '<path d="&#12;"/>',
  ]) {
    assert.throws(() => checkImage(wrap(art + node)))
  }
})
const pick = (o: Record<string, unknown>, fields: string) =>
  Object.fromEntries(fields.split(' ').map((k) => [k, o[k]]))
test('Public track records omit hidden fields, even when present on a valid representative', () => {
  const g = {
    prompt_id: 'V1',
    n: 1,
    n_valid: 1,
    legal_rate: 1,
    visual_vendi_score: 1,
    visual_vs_ratio: 0,
    dom_entropy: 0,
    distinct_topologies: 1,
    failures: {},
    ci95: {},
    samples: [{ sample_index: 0, svg: wrap(art), dom: { circle: 1 }, elements: 1, raw_text: 'SECRET' }],
  }
  const doc = {
    run_id: 'trial',
    tracks: { svg: { prompts: [{ id: 'V1' }], synthetic: true, groups: [g], answers: 'SECRET' } },
  }
  const out = publicTracks(doc, 'trial', pick, (d: unknown) => d)
  forbidPrivate(out)
  assert(!JSON.stringify(out).includes('SECRET'))
  assert.throws(() => publicTracks(doc, 'wrong', pick, (d: unknown) => d))
})
test('Unpaired reports and unmarked lexical controls cannot enter the real results tab', () => {
  const meta = { run_id: 'A', raw_sha256: 'x', prompts_sha256: 'y', synthetic: false }
  const report = {
    ...meta,
    backend_a: { embedding_backend: 'tfidf-char', embedding_model: 'x' },
    backend_b: { embedding_backend: 'api', embedding_model: 'y' },
    dry_run: false,
    scatter: [],
    by_prompt: [],
  }
  assert.throws(() => publicCheck(report, meta, pick, String), /offline/)
  report.dry_run = true
  assert.throws(() => publicCheck(report, { ...meta, raw_sha256: 'z' }, pick, String), /Stale/)
  assert.equal(publicCheck(report, meta, pick, String).dry_run, true)
})

test('Blind-only preparation does not even parse a broken research report', async (t) => {
  const root = await mkdtemp(join(tmpdir(), 'atlas-phase3-'))
  t.after(() => rm(root, { recursive: true, force: true }))
  const run = 'fixture',
    dir = join(root, 'data/web', run),
    privateDir = join(root, 'data/analysis', run)
  for (const d of [dir, privateDir]) await mkdir(d, { recursive: true })
  const arena = {
    schema_version: 1,
    bundle_id: 'b'.repeat(24),
    metadata: { dry_run: true, synthetic: true, embedding_backend: 'tfidf-char' },
    prompts: [
      {
        id: 'B2',
        zone: 'B',
        title_zh: '题',
        title_en: 'Q',
        prompt_zh: '问题',
        prompt_en: 'Question',
        pools: { en: [], zh: [] },
      },
    ],
  }
  await writeFile(join(dir, 'arena.json'), JSON.stringify(arena))
  for (const f of ['tracks.json', 'crosscheck.json', 'metrics.json'])
    await writeFile(join(privateDir, f), 'PRIVATE INVALID JSON')
  const dest = join(root, 'public')
  await prepare({ run, standalone: true }, root, dest)
  assert.deepEqual(await readdir(dest), ['arena.json'])
  assert.deepEqual(JSON.parse(await readFile(join(dest, 'arena.json'), 'utf8')), arena)
})
