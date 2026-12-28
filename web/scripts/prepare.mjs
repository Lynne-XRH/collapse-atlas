import { readFile, writeFile, readdir, lstat, mkdir, unlink } from 'node:fs/promises'
import { resolve, join, dirname } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { publicCheck, publicTracks } from './research.mjs'
import { parse } from 'yaml'
import assert from 'node:assert/strict'

export const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
export const args = (argv = process.argv.slice(2)) => {
  const i = argv.indexOf('--run-id')
  const run = i < 0 ? process.env.RUN_ID || 'phase1' : argv[i + 1]
  assert(
    run && /^[\p{L}\p{N}_][\p{L}\p{N}_.-]{0,127}$/u.test(run) && !run.endsWith('.'),
    'Invalid --run-id',
  )
  return { run, standalone: argv.includes('--arena-only') }
}
export const names = ['arena.json', 'atlas.json', 'metrics.json', 'bank.json']
const fromJSON = async (path) => {
  assert((await lstat(path)).isFile(), 'Expected a regular JSON file')
  const doc = JSON.parse(await readFile(path, 'utf8'))
  assert.equal(doc.schema_version, 1, 'Expected Phase 1 schema version 1')
  return doc
}
function pick(o, keys) {
  return Object.fromEntries(
    keys.split(' ').map((k) => {
      assert(Object.hasOwn(o, k), 'Missing ' + k + ' — re-run Phase 1 analyze and export-web')
      return [k, o[k]]
    }),
  )
}
const desc = (p) => pick(p, 'id zone title_zh title_en prompt_zh prompt_en')
const baseMeta = (m) => pick(m, 'dry_run synthetic embedding_backend')
const researchMeta = (m) => ({ ...baseMeta(m), ...pick(m, 'run_id seed threshold') })
function checkMeta(m) {
  assert(typeof m.dry_run === 'boolean' && typeof m.synthetic === 'boolean')
  assert(
    !['tfidf-svd', 'tfidf-char'].includes(m.embedding_backend) || m.dry_run,
    'Unmarked offline embedding',
  )
}
const strictKeys = (o, keys) => {
  assert(
    o && typeof o === 'object' && Object.keys(o).every((k) => keys.includes(k)),
    'Unexpected field in blind bundle',
  )
}
const hex32 = /^[a-f0-9]{32}$/
export function validateArena(doc) {
  strictKeys(doc, ['schema_version', 'bundle_id', 'metadata', 'prompts'])
  assert(
    doc.schema_version === 1 &&
      typeof doc.bundle_id === 'string' &&
      /^[0-9a-f]{24}$/.test(doc.bundle_id),
  )
  strictKeys(doc.metadata, ['dry_run', 'synthetic', 'embedding_backend', 'warning'])
  checkMeta(doc.metadata)
  assert(Array.isArray(doc.prompts) && doc.prompts.length)
  const all = new Set()
  for (const p of doc.prompts) {
    const description = desc(p)
    assert(Object.values(description).every((x) => typeof x === 'string'))
    strictKeys(p, [...Object.keys(description), 'matches', 'pools'])
    strictKeys(p.pools, ['zh', 'en'])
    if (p.matches) strictKeys(p.matches, ['zh', 'en'])
    for (const lang of ['zh', 'en']) {
      assert(Array.isArray(p.pools[lang]) && (!p.matches || Array.isArray(p.matches[lang])))
      const pool = new Set()
      for (const item of p.pools[lang]) {
        strictKeys(item, ['id', 'text'])
        assert(
          typeof item.id === 'string' &&
            hex32.test(item.id) &&
            !all.has(item.id) &&
            typeof item.text === 'string',
        )
        all.add(item.id)
        pool.add(item.id)
      }
      for (const pair of p.matches?.[lang] ?? []) {
        strictKeys(pair, ['left', 'right'])
        for (const side of [pair.left, pair.right]) {
          assert(Array.isArray(side) && side.length === 5)
          for (const id of side) assert(pool.delete(id), 'Unknown, reused or cross-pool candidate ID')
        }
      }
    }
  }
  // Permit only scalar leaves for metadata, including provider warning text.
  assert(Object.values(doc.metadata).every((x) => ['boolean', 'string'].includes(typeof x)))
  return all.size
}

const hive = (h) =>
  pick(h, 'prompt_id lang intervention model_a model_b n_a n_b mean_cosine centroid_cosine')
const subsetCI = (ci, keys) => Object.fromEntries(keys.filter((k) => ci[k]).map((k) => [k, ci[k]]))
const counts = (items) => items.map((x) => pick(x, 'text count'))
function modelName(name) {
  if (/^(?:[A-Za-z]:|[\\/~.]|file:)/.test(name))
    return name.split(/[\\/]/).filter(Boolean).at(-1) || 'local'
  return name
}
export function publicSummary(m) {
  const groups = m.groups.map((g) => {
    const d = g.diversity
    return {
      ...pick(g, 'prompt_id model_key intervention lang n n_valid'),
      temperature: typeof g.temperature === 'number' ? g.temperature : null,
      health: {
        ...pick(g.health, 'invalid_rate compliance_violation_rate'),
        ...(g.health.clean_rate === undefined
          ? {}
          : { clean_rate: g.health.clean_rate, ci95: subsetCI(g.health.ci95 ?? {}, ['clean_rate']) }),
      },
      diversity: d && {
        ...pick(
          d,
          'vendi_score vs_ratio attractor_count top1_basin_share top3_basin_share negative_mass gini distinct_1 distinct_2',
        ),
        ci95: subsetCI(d.ci95, [
          'vendi_score',
          'vs_ratio',
          'top1_basin_share',
          'attractor_count',
          'top3_basin_share',
          'gini',
          'distinct_1',
          'distinct_2',
        ]),
        top_terms: counts(d.top_terms),
        top_phrases: counts(d.top_phrases),
        medoids: d.medoids.map((c) => pick(c, 'sample_idx basin')),
      },
      samples: g.samples.map((s) => ({
        sample_idx: s.sample_idx,
        audit: pick(s.audit, 'hard_flags soft_flags'),
        ...(s.structure ? { structure: pick(s.structure, 'patterns') } : {}),
      })),
    }
  })
  return {
    schema_version: 1,
    metadata: {
      ...researchMeta(m.metadata),
      ...pick(
        m.metadata,
        'n_boot n_raw n_valid dimensions tokenizer embedding_model thresholds software_version',
      ),
      embedding_model: modelName(m.metadata.embedding_model),
    },
    groups,
    gaps: m.gaps.map((g) => ({
      ...pick(
        g,
        'prompt_id model_key intervention n_pairs unpaired_zh unpaired_en vs_zh vs_en gap relative_drop_pct significant',
      ),
      ci95: subsetCI(g.ci95, ['vs_zh', 'vs_en', 'gap', 'relative_drop_pct']),
    })),
    hivemind: m.hivemind.map(hive),
  }
}
export function forbidPrivate(value) {
  if (!value || typeof value !== 'object') return
  for (const [key, field] of Object.entries(value)) {
    assert(
      !/^(answers|api_key|authorization|vector_index|raw_text|sample_id|experiment_hash)$/i.test(key) &&
        !hex32.test(key),
      'Non-public field in artifact',
    )
    forbidPrivate(field)
  }
}
export async function prepare(
  { run, standalone },
  project = resolve(root, '..'),
  dest = join(root, 'public', 'data'),
) {
  assert(args(['--run-id', run]).run === run)
  const pub = join(project, 'data', 'web', run)
  const arena = await fromJSON(join(pub, 'arena.json'))
  const count = validateArena(arena)
  const files = { 'arena.json': arena }
  if (!standalone) {
    const a = await fromJSON(join(pub, 'atlas.json'))
    const m = await fromJSON(join(project, 'data', 'analysis', run, 'metrics.json'))
    for (const o of [m, a]) {
      checkMeta(o.metadata)
      assert.equal(o.metadata.run_id, run)
      assert.deepEqual(baseMeta(o.metadata), baseMeta(arena.metadata), 'Inconsistent run provenance')
      assert(Array.isArray(o.hivemind), 'Missing hivemind. Re-run analyze and export-web.')
    }
    assert.deepEqual(a.hivemind, m.hivemind)
    assert.deepEqual(a.prompts.map(desc), arena.prompts.map(desc))
    assert.equal(count, m.metadata.n_valid, 'Stale arena export')
    for (const [i, p] of a.prompts.entries())
      for (const lang of ['zh', 'en']) {
        const texts = p.points
          .filter((s) => s.lang === lang && !s.invalid)
          .map((s) => s.text)
          .sort()
        const answers = arena.prompts[i].pools[lang].map((s) => s.text).sort()
        assert(
          texts.length === answers.length && texts.every((t, j) => t === answers[j]),
          'Stale anonymous pool',
        )
      }
    const key = (pid, p) => JSON.stringify([pid, p.model_key, p.intervention, p.lang, p.sample_idx])
    const lookup = new Map()
    for (const g of m.groups) {
      assert.equal(g.n, g.samples.length)
      const clean =
        g.samples.filter((s) => !s.audit.invalid && !s.audit.compliance_violation).length / g.n
      if (g.health.clean_rate === undefined) g.health.clean_rate = clean
      assert.equal(g.health.clean_rate, clean, 'Stale clean_rate')
      for (const s of g.samples) lookup.set(key(g.prompt_id, { ...g, ...s }), s)
    }
    const atlas = {
      schema_version: 1,
      metadata: { ...researchMeta(a.metadata), ...pick(a.metadata, 'projection_requested') },
      hivemind: a.hivemind.map(hive),
      prompts: a.prompts.map((p) => ({
        ...desc(p),
        projection: p.projection,
        points: p.points.map((pt) => {
          const k = key(p.id, pt),
            sample = lookup.get(k)
          assert(
            sample &&
              sample.text === pt.text &&
              sample.basin === pt.basin &&
              sample.audit.invalid === pt.invalid &&
              sample.audit.compliance_violation === pt.compliance_violation &&
              [pt.x, pt.y].every(Number.isFinite),
            'Stale or inconsistent atlas point',
          )
          lookup.delete(k)
          return pick(
            pt,
            'model_key lang intervention sample_idx x y text projected basin invalid compliance_violation flags',
          )
        }),
      })),
    }
    assert(!lookup.size, 'Incomplete atlas')
    const catalog = parse(
      await readFile(join(project, 'prompts', 'prompts_v1.yaml'), 'utf8'),
    ).prompts.map(desc)
    const bank = new Map(catalog.map((p) => [p.id, p]))
    for (const p of a.prompts) bank.set(p.id, desc(p))
    const summary = publicSummary(m)
    const analysis = join(project, 'data', 'analysis', run)
    const optional = async (name) => {
      try {
        return await fromJSON(join(analysis, name))
      } catch (error) {
        if (error.code !== 'ENOENT') throw error
      }
    }
    const tracks = await optional('tracks.json')
    if (tracks) summary.tracks = publicTracks(tracks, run, pick, desc)
    for (const filename of ['crosscheck.demo.json', 'crosscheck.json']) {
      const source = await optional(filename)
      if (!source) continue
      const check = publicCheck(source, m.metadata, pick, modelName)
      if (filename === 'crosscheck.demo.json') assert(check.dry_run)
      summary[check.dry_run || check.synthetic ? 'demo_check' : 'crosscheck'] = check
    }
    Object.assign(files, {
      'metrics.json': summary,
      'atlas.json': atlas,
      'bank.json': [...bank.values()],
    })
  }
  for (const doc of Object.values(files)) forbidPrivate(doc)
  await mkdir(dest, { recursive: true })
  assert((await lstat(dest)).isDirectory())
  for (const f of await readdir(dest)) {
    assert(
      names.includes(f) && (await lstat(join(dest, f))).isFile(),
      'Unexpected file in generated public/data. Move it outside web/.',
    )
  }
  for (const f of names) {
    if (files[f]) await writeFile(join(dest, f), JSON.stringify(files[f]) + '\n')
    else
      await unlink(join(dest, f)).catch((e) => {
        if (e.code !== 'ENOENT') throw e
      })
  }
  console.log(run + ' · ' + count + ' anonymous samples · ' + Object.keys(files).join(', '))
  return files
}
if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) await prepare(args())
