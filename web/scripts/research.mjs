import assert from 'node:assert/strict'

// Python emits only a rebuilt geometry tree. Reject unexpected markup again
// during publication. The page displays it only in image context.
export function checkImage(xml) {
  assert(typeof xml === 'string' && xml.length < 8192)
  assert(
    xml.startsWith('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120"') &&
      xml.endsWith('</svg>'),
  )
  const name = /^<\/?(?:svg|g|rect|circle|ellipse|line|polyline|polygon|path)\b/
  const attr =
    /^\s+(xmlns|viewBox|cx|cy|r|rx|ry|x|y|x1|x2|y1|y2|width|height|points|d|transform|opacity|fill|fill-rule|stroke|(?:stroke|fill)-opacity|stroke-width|stroke-linejoin|stroke-linecap)="([^"<>&]*)"/
  let geometry = 0
  let rest = xml
  const stack = []
  while (rest.length) {
    const match = name.exec(rest)
    assert(match, 'Unexpected SVG tag')
    const closing = rest.startsWith('</')
    const tag = match[0].slice(closing ? 2 : 1)
    rest = rest.slice(match[0].length)
    if (closing) {
      assert(stack.pop() === tag && rest.startsWith('>'))
      rest = rest.slice(1)
      continue
    }
    assert(tag === 'svg' ? rest.length === xml.length - 4 : stack.length > 0)
    if (!['svg', 'g'].includes(tag)) geometry++
    let item
    while ((item = attr.exec(rest))) {
      const [, key, value] = item
      assert(
        key === 'xmlns'
          ? tag === 'svg' && value === 'http://www.w3.org/2000/svg'
          : /^[a-zA-Z0-9#.,()+\s-]+$/.test(value) && !/url\s*\(/i.test(value),
        'Unexpected SVG value',
      )
      rest = rest.slice(item[0].length)
    }
    const close = /^\s*(\/?)>/.exec(rest)
    assert(close, 'Unexpected SVG attribute')
    if (!close[1]) stack.push(tag)
    rest = rest.slice(close[0].length)
  }
  assert(!stack.length && geometry > 0 && geometry <= 12)
}

const numbers = (o) => {
  assert(o && typeof o === 'object' && !Array.isArray(o) && Object.values(o).every(Number.isFinite))
  return o
}
const fields = {
  game: 'legal_rate normalized_entropy unique_strategy_ratio nash_tv_distance exploitability nash_value best_response',
  code: 'pass_at_1 algorithmic_vendi_score algorithmic_vs_ratio distinct_families',
  svg: 'legal_rate visual_vendi_score visual_vs_ratio dom_entropy distinct_topologies',
}
export function publicTracks(doc, run, pick, desc) {
  assert.equal(doc.run_id, run)
  const result = {}
  for (const [name, track] of Object.entries(doc.tracks)) {
    assert(Object.hasOwn(fields, name) && typeof track.synthetic === 'boolean')
    const prompts = track.prompts.map(desc)
    const groups = track.groups.map((g) => {
      assert(prompts.some((p) => p.id === g.prompt_id) && g.n > 0 && g.n_valid >= 0 && g.n_valid <= g.n)
      const stats = pick(g, fields[name])
      for (const [k, v] of Object.entries(stats))
        assert(v === null || (k === 'best_response' ? typeof v === 'string' : Number.isFinite(v)))
      const ci95 = Object.fromEntries(
        Object.entries(g.ci95).filter(
          ([key, ci]) =>
            Object.hasOwn(stats, key) &&
            Array.isArray(ci) &&
            ci.length === 2 &&
            ci.every(Number.isFinite),
        ),
      )
      const base = { ...pick(g, 'prompt_id lang intervention model_key n n_valid'), ...stats, ci95 }
      if (name === 'game')
        return {
          ...base,
          distribution: numbers(g.distribution),
          nash_distribution: g.nash_distribution && numbers(g.nash_distribution),
        }
      if (name === 'code')
        return {
          ...base,
          failures: numbers(g.failures),
          family_distribution: numbers(g.family_distribution),
          representatives: g.representatives.map((r) => pick(r, 'family code sample_index tags')),
        }
      return {
        ...base,
        failures: numbers(g.failures),
        samples: g.samples.map((s) => {
          checkImage(s.svg)
          return { ...pick(s, 'sample_index svg elements'), dom: numbers(s.dom) }
        }),
      }
    })
    result[name] = { ...pick(track, 'synthetic n_boot seed n_raw'), prompts, groups }
  }
  return result
}

export function publicCheck(doc, meta, pick, modelName) {
  for (const k of ['run_id', 'raw_sha256', 'prompts_sha256'])
    assert(doc[k] && doc[k] === meta[k], 'Stale cross-check')
  assert(typeof doc.synthetic === 'boolean' && typeof doc.dry_run === 'boolean')
  assert(!meta.synthetic || doc.synthetic)
  assert(
    doc.dry_run || ![doc.backend_a, doc.backend_b].some((b) => b.embedding_backend.startsWith('tfidf-')),
    'Unmarked offline check',
  )
  const backend = (b) => ({
    embedding_backend: b.embedding_backend,
    embedding_model: modelName(b.embedding_model),
    revision: b.revision ? modelName(b.revision) : null,
  })
  const point = (p) => pick(p, 'model_key score_a score_b rank_a rank_b abs_drift')
  return {
    ...pick(
      doc,
      'synthetic dry_run n_models n_cells excluded_cells spearman_rho kendall_tau max_rank_drift',
    ),
    backend_a: backend(doc.backend_a),
    backend_b: backend(doc.backend_b),
    scatter: doc.scatter.map(point),
    by_prompt: doc.by_prompt.map((p) => ({
      ...pick(p, 'prompt_id n_cells max_rank_drift'),
      scatter: p.scatter.map(point),
    })),
  }
}
