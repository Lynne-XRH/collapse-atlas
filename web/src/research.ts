import type { CI, Description, Lang } from './types.ts'
export type TrackName = 'game' | 'code' | 'svg'
export interface Cell {
  model_key: string
  lang: Lang
  prompt_id: string
  intervention: string
  n: number
  n_valid: number
  ci95: Record<string, CI>
}
export type Game = Cell & {
  legal_rate: number
  normalized_entropy: number | null
  unique_strategy_ratio: number | null
  nash_tv_distance: number | null
  exploitability: number | null
  nash_value: number | null
  best_response: string | null
  distribution: Record<string, number>
  nash_distribution: Record<string, number> | null
}
export type Program = Cell & {
  pass_at_1: number
  algorithmic_vendi_score: number | null
  algorithmic_vs_ratio: number | null
  distinct_families: number
  family_distribution: Record<string, number>
  representatives: { family: string; code: string; sample_index: number; tags: string[] }[]
  failures: Record<string, number>
}
export type Artwork = {
  sample_index: number
  svg: string
  dom: Record<string, number>
  elements: number
}
export type Visual = Cell & {
  legal_rate: number
  visual_vendi_score: number | null
  visual_vs_ratio: number | null
  dom_entropy: number | null
  distinct_topologies: number
  samples: Artwork[]
}
export interface Track<T extends Cell> {
  synthetic: boolean
  n_boot: number
  seed: number
  n_raw: number
  prompts: Description[]
  groups: T[]
}
export type Tracks = Partial<{ game: Track<Game>; code: Track<Program>; svg: Track<Visual> }>
type Backend = { embedding_backend: string; embedding_model: string; revision: string | null }
type Comparison = {
  model_key: string
  score_a: number
  score_b: number
  rank_a: number
  rank_b: number
  abs_drift: number
}
export type Check = {
  synthetic: boolean
  dry_run: boolean
  backend_a: Backend
  backend_b: Backend
  n_cells: number
  excluded_cells: number
  n_models: number
  spearman_rho: number | null
  kendall_tau: number | null
  max_rank_drift: number
  scatter: Comparison[]
  by_prompt: { prompt_id: string; n_cells: number; max_rank_drift: number; scatter: Comparison[] }[]
}

export function frontier(rows: Program[]) {
  const scored = rows.filter((g) => g.algorithmic_vendi_score !== null)
  return scored
    .filter(
      (g) =>
        !scored.some(
          (o) =>
            o.pass_at_1 >= g.pass_at_1 &&
            o.algorithmic_vendi_score! >= g.algorithmic_vendi_score! &&
            (o.pass_at_1 > g.pass_at_1 || o.algorithmic_vendi_score! > g.algorithmic_vendi_score!),
        ),
    )
    .sort((a, b) => a.pass_at_1 - b.pass_at_1)
}
export function selection<T extends Cell>(rows: T[], prompt: string, language: string, arm: string) {
  const prompts = [...new Set(rows.map((r) => r.prompt_id))]
  const pid = prompts.includes(prompt) ? prompt : prompts[0]
  const subset = rows.filter((r) => r.prompt_id === pid)
  const langs = [...new Set(subset.map((r) => r.lang))]
  const lang = langs.find((l) => l === language) ?? langs[0]
  const locale = subset.filter((r) => r.lang === lang)
  const arms = [...new Set(locale.map((r) => r.intervention))]
  const intervention = arms.includes(arm) ? arm : arms[0]
  return {
    pid,
    lang,
    intervention,
    prompts,
    langs,
    arms,
    groups: locale.filter((r) => r.intervention === intervention),
  }
}
