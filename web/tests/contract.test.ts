import assert from 'node:assert/strict'
import { mkdir, mkdtemp, readdir, readFile, rm, unlink, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test, { type TestContext } from 'node:test'
import { audit } from '../scripts/audit.mjs'
import { args, forbidPrivate, prepare, publicSummary, validateArena } from '../scripts/prepare.mjs'
import { macroCI, rank } from '../src/statistics.ts'
import type { Group } from '../src/types.ts'

const run = 'independent-test-2'
const standard = { run, standalone: false }
const solo = { run, standalone: true }
const id = (n: number) => n.toString(16).padStart(32, '0')

// Tiny self-contained export. Neither an existing run nor a key file is needed.
function fixture() {
  const provenance = { dry_run: true, synthetic: true, embedding_backend: 'tfidf-svd' }
  const metadata = { ...provenance, run_id: run, seed: 7, threshold: 0.2 }
  const desc = {
    id: 'A1',
    zone: 'A',
    title_zh: '造词',
    title_en: 'Coin',
    prompt_zh: '造词',
    prompt_en: 'Coin a word',
  }
  const common = { lang: 'zh', intervention: 'default' }
  const rows = Array.from({ length: 10 }, (_, i) => ({
    ...common,
    model_key: i < 5 ? 'alpha' : 'beta',
    sample_idx: i % 5,
    text: 'sample ' + i,
    x: i,
    y: i / 2,
    projected: true,
    basin: 0,
    invalid: false,
    compliance_violation: i === 0,
    flags: i === 0 ? ['forbidden'] : [],
  }))
  const pool = rows.map((r, i) => ({ id: id(i), text: r.text }))
  const match = { left: pool.slice(0, 5).map((x) => x.id), right: pool.slice(5).map((x) => x.id) }
  const arena = {
    schema_version: 1,
    metadata: provenance,
    bundle_id: 'c'.repeat(24),
    prompts: [{ ...desc, pools: { zh: pool, en: [] }, matches: { zh: [match], en: [] } }],
  }
  const hivemind = [
    {
      ...common,
      prompt_id: desc.id,
      model_a: 'alpha',
      model_b: 'beta',
      n_a: 5,
      n_b: 5,
      mean_cosine: 0.25,
      centroid_cosine: 0.7,
    },
  ]
  const atlas = {
    schema_version: 1,
    metadata: { ...metadata, projection_requested: 'pca' },
    prompts: [{ ...desc, projection: 'pca', points: rows }],
    hivemind,
  }
  const groups = ['alpha', 'beta'].map((model_key) => ({
    ...common,
    model_key,
    prompt_id: desc.id,
    n: 5,
    n_valid: 5,
    health: { invalid_rate: 0, compliance_violation_rate: model_key === 'alpha' ? 0.2 : 0 },
    diversity: {
      vendi_score: 3,
      vs_ratio: 0.5,
      attractor_count: 1,
      top1_basin_share: 1,
      top3_basin_share: 1,
      negative_mass: 0,
      gini: 0.1,
      distinct_1: 0.5,
      distinct_2: 1,
      ci95: { vs_ratio: [0.2, 0.4] },
      top_terms: [{ text: 'abc', count: 2 }],
      top_phrases: [],
      medoids: [{ sample_idx: 0, basin: 0, text: 'not-for-summary' }],
    },
    samples: rows
      .filter((r) => r.model_key === model_key)
      .map((r) => ({
        sample_idx: r.sample_idx,
        text: r.text,
        basin: r.basin,
        vector_index: r.x,
        audit: {
          invalid: r.invalid,
          compliance_violation: r.compliance_violation,
          hard_flags: [],
          soft_flags: r.flags,
        },
        structure: { patterns: ['not_but'], fingerprint: 'not-for-summary' },
      })),
  }))
  const metrics = {
    schema_version: 1,
    groups,
    gaps: [],
    hivemind,
    metadata: {
      ...metadata,
      n_boot: 100,
      n_raw: 10,
      n_valid: 10,
      dimensions: 5,
      tokenizer: 'builtin',
      embedding_model: 'test',
      thresholds: [0.2],
      software_version: 'test',
      raw_sha256: 'not-for-summary',
    },
  }
  return { arena, atlas, metrics, desc }
}

async function tempProject(t: TestContext) {
  const project = await mkdtemp(join(tmpdir(), 'atlas-contract-'))
  t.after(() => rm(project, { recursive: true, force: true }))
  const pub = join(project, 'data', 'web', run)
  const analysis = join(project, 'data', 'analysis', run)
  const dist = join(project, 'dist')
  const dest = join(dist, 'data')
  const bank = join(project, 'prompts')
  for (const path of [pub, analysis, bank, join(dist, 'assets')]) await mkdir(path, { recursive: true })
  const { arena, atlas, metrics, desc } = fixture()
  await writeFile(join(pub, 'arena.json'), JSON.stringify(arena))
  await writeFile(join(pub, 'atlas.json'), JSON.stringify(atlas))
  await writeFile(join(analysis, 'metrics.json'), JSON.stringify(metrics))
  await writeFile(join(bank, 'prompts_v1.yaml'), JSON.stringify({ version: 1, prompts: [desc] }))
  await writeFile(join(dist, 'index.html'), '<!DOCTYPE html>')
  return { project, analysis, pub, dist, dest }
}

test('public metrics keep the two audit tiers, pattern names and medoid indices without hidden fields', () => {
  const { metrics } = fixture()
  Object.assign(metrics, { answers: { [id(1)]: 'not-for-summary' } })
  const out = publicSummary(metrics)
  assert.deepEqual(out.groups[0].samples[0], {
    sample_idx: 0,
    audit: { hard_flags: [], soft_flags: ['forbidden'] },
    structure: { patterns: ['not_but'] },
  })
  assert.deepEqual(out.groups[0].diversity.medoids, [{ sample_idx: 0, basin: 0 }])
  assert.deepEqual(out.hivemind, metrics.hivemind)
  assert.doesNotMatch(JSON.stringify(out), /not-for-summary|answers|vector_index|sample 0/)
})

test('prepare publishes an allowlist, then strips all research files for an arena-only rebuild', async (t) => {
  const { project, analysis, pub, dest, dist } = await tempProject(t)
  await writeFile(join(analysis, 'arena-key-decoy.json'), 'PRIVATE CANARY')
  await writeFile(join(pub, 'arena-key-decoy.json'), 'PRIVATE CANARY')
  await prepare(standard, project, dest)
  assert.deepEqual((await readdir(dest)).sort(), [
    'arena.json',
    'atlas.json',
    'bank.json',
    'metrics.json',
  ])
  for (const file of await readdir(dest))
    assert.doesNotMatch(await readFile(join(dest, file), 'utf8'), /PRIVATE CANARY/)
  await audit(dist)
  await unlink(join(pub, 'atlas.json'))
  await unlink(join(analysis, 'metrics.json'))
  await prepare(solo, project, dest)
  assert.deepEqual(await readdir(dest), ['arena.json'])
  await audit(dist, true)
  await assert.rejects(audit(dist, false))
})

test('unsafe run paths and unrecognized output files are rejected before writing', async (t) => {
  const { project, dest } = await tempProject(t)
  for (const name of ['..', '../data', 'abc/def', 'a\\b', '/tmp', '.env', 'file.', 'C:foo', 'x%2fy']) {
    assert.throws(() => args(['--run-id', name]))
    await assert.rejects(prepare({ ...standard, run: name }, project, dest))
  }
  assert.deepEqual(args(['--run-id', '课题_1.0', '--arena-only']), { run: '课题_1.0', standalone: true })
  await mkdir(dest)
  await writeFile(join(dest, 'unknown.json'), 'unrelated')
  await assert.rejects(prepare(standard, project, dest))
  assert.deepEqual(await readdir(dest), ['unknown.json'])
})

test('refuse stale provenance, mismatched point audits and missing hivemind data', async (t) => {
  const { project, pub, dest } = await tempProject(t)
  for (const change of [
    (a) => {
      a.metadata.synthetic = false
    },
    (a) => {
      a.metadata.dry_run = false
    },
    (a) => {
      a.prompts[0].points[0].compliance_violation = false
    },
    (a) => {
      a.prompts[0].points[1].text = 'stale text'
    },
    (a) => {
      a.hivemind[0].mean_cosine = 0.13
    },
    (a) => {
      Reflect.deleteProperty(a, 'hivemind')
    },
  ] as ((a: ReturnType<typeof fixture>['atlas']) => void)[]) {
    const { atlas } = fixture()
    change(atlas)
    await writeFile(join(pub, 'atlas.json'), JSON.stringify(atlas))
    await assert.rejects(prepare(standard, project, dest))
  }
})

test('blind pool enforces anonymous fields, ten distinct same-pool IDs and five per side', () => {
  const { arena } = fixture()
  assert.equal(validateArena(arena), 10)
  const p = arena.prompts[0]
  for (const layer of [arena, arena.metadata, p, p.pools, p.pools.zh[0], p.matches, p.matches.zh[0]]) {
    Object.assign(layer, { model_key: 'leak' })
    assert.throws(() => validateArena(arena))
    Reflect.deleteProperty(layer, 'model_key')
  }
  const right = p.matches.zh[0].right
  right[0] = id(1)
  assert.throws(() => validateArena(arena))
  right[0] = id(55)
  assert.throws(() => validateArena(arena))
  right.pop()
  assert.throws(() => validateArena(arena))
})

test('nested private fields, opaque ID mappings, private files and JS leaks fail closed', async (t) => {
  for (const k of [
    'answers',
    'API_KEY',
    'Authorization',
    'raw_text',
    'vector_index',
    'sample_id',
    'experiment_hash',
    id(5),
  ]) {
    assert.throws(() => forbidPrivate({ x: [{ [k]: {} }] }))
  }
  const { project, dist, dest } = await tempProject(t)
  await prepare(solo, project, dest)
  for (const [name, content] of [
    ['assets/arena-key-decoy.js', '{}'],
    ['assets/cache.js.map', '{}'],
    ['.env', ''],
    ['assets/public.js', 'const x = {"answers":{}}'],
    ['assets/public.js', JSON.stringify({ [id(99)]: { model_key: 'private' } })],
    ['data/other.json', '{}'],
  ]) {
    await writeFile(join(dist, name), content)
    await assert.rejects(audit(dist, true))
    await unlink(join(dist, name))
  }
  await audit(dist, true)
})

test('rank uses equal prompt weight, hard and soft rates, and the original CI for single cells', () => {
  const g: Group = publicSummary(fixture().metrics).groups[0]
  g.health.invalid_rate = 0.2
  g.n_valid = 4
  const single = rank([g], 42, 100)[0]
  assert.ok(Math.abs(single.quality - 0.6) < 1e-12)
  assert.deepEqual(single.ci, [0.2, 0.4])
  const next = structuredClone(g)
  next.prompt_id = 'A2'
  next.n = next.n_valid = 100
  next.health = { invalid_rate: 0, compliance_violation_rate: 0 }
  next.diversity!.vs_ratio = 1
  const both = rank([g, next], 42, 100)[0]
  assert.equal(both.ratio, 0.75)
  assert.equal(both.quality, 0.8)
  assert.equal(both.valid, 104)
  assert.deepEqual(rank([next, g], 42, 100)[0], both)
  assert.deepEqual(both.ci, [0.5, 1])
})

test('macro CI is repeatable and disabled without sufficient prompts or draws', () => {
  assert.equal(macroCI([0.5], 42, 100), null)
  assert.equal(macroCI([0.5, 0.8], 42, 0), null)
  assert.deepEqual(macroCI([0.5, 0.5], 42, 100), [0.5, 0.5])
  const estimate = macroCI([0, 0.2, 0.4, 0.8], 42, 100)!
  assert.deepEqual(estimate, macroCI([0, 0.2, 0.4, 0.8], 42, 100))
  assert.ok(estimate[0] >= 0 && estimate[0] < 0.35 && estimate[1] > 0.35 && estimate[1] <= 0.8)
})

test('blind validation never accepts array IDs by string coercion or strings for empty pools', () => {
  const { arena } = fixture()
  assert.throws(() => validateArena({ ...arena, bundle_id: [arena.bundle_id] }))
  const p = arena.prompts[0]
  // This extra candidate is not in a match. The ID must be rejected before checking match membership.
  Object.assign(p.pools, { en: [{ id: [id(0)], text: 'other' }] })
  assert.throws(() => validateArena(arena))
  Object.assign(p.pools, { en: '' })
  assert.throws(() => validateArena(arena))
  p.pools.en = []
  Object.assign(p.matches, { en: '' })
  assert.throws(() => validateArena(arena))
})

test('research build compares anonymous text as a multiset, independent of ordering', async (t) => {
  const { project, pub, dest } = await tempProject(t)
  const { arena } = fixture()
  const pool = arena.prompts[0].pools.zh
  pool.reverse()
  await writeFile(join(pub, 'arena.json'), JSON.stringify(arena))
  await prepare(standard, project, dest)
  pool[0].text = pool[1].text
  await writeFile(join(pub, 'arena.json'), JSON.stringify(arena))
  await assert.rejects(prepare(standard, project, dest))
})

test('public metadata never exposes private local embedding directory prefixes', () => {
  const { metrics } = fixture()
  metrics.metadata.embedding_backend = 'sentence-transformers'
  metrics.metadata.dry_run = false
  for (const local of ['/home/not-for-public/weights', 'C:\\not-for-public\\weights']) {
    metrics.metadata.embedding_model = local
    assert.doesNotMatch(JSON.stringify(publicSummary(metrics)), /not-for-public/)
  }
})
