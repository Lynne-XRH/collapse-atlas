export type Lang = 'zh' | 'en'
export type Intervention = string
export type CI = [number, number]
export interface Description {
  id: string
  zone: string
  title_zh: string
  title_en: string
  prompt_zh: string
  prompt_en: string
}
export type Prompt = Description
export interface PublicMeta {
  dry_run: boolean
  synthetic: boolean
  embedding_backend: string
  warning?: string
}
export interface Metadata extends PublicMeta {
  run_id: string
  seed: number
  threshold: number
}
export interface Point {
  lang: Lang
  model_key: string
  intervention: string
  sample_idx: number
  text: string
  x: number
  y: number
  projected: boolean
  basin: number | null
  invalid: boolean
  compliance_violation: boolean
  flags: string[]
}
export interface AtlasPrompt extends Description {
  projection: string
  points: Point[]
}
export interface HivePair {
  prompt_id: string
  lang: Lang
  intervention: string
  model_a: string
  model_b: string
  n_a: number
  n_b: number
  mean_cosine: number
  centroid_cosine: number
}
export type Hivemind = HivePair
export interface Gap {
  prompt_id: string
  model_key: string
  intervention: string
  n_pairs: number
  unpaired_zh: number
  unpaired_en: number
  vs_zh: number | null
  vs_en: number | null
  gap: number | null
  relative_drop_pct: number | null
  significant: boolean | null
  ci95: Record<string, CI>
}
export interface Diversity {
  vendi_score: number
  vs_ratio: number
  attractor_count: number
  top1_basin_share: number
  top3_basin_share: number
  top_terms: { text: string; count: number }[]
  top_phrases: { text: string; count: number }[]
  medoids: { sample_idx: number; basin: number }[]
  ci95: Record<string, CI>
  negative_mass: number
  gini: number
  distinct_1: number
  distinct_2: number
}
export interface Sample {
  sample_idx: number
  structure?: { patterns: string[] }
  audit: { hard_flags: string[]; soft_flags: string[] }
}
export interface Group {
  prompt_id: string
  model_key: string
  intervention: string
  lang: Lang
  n: number
  n_valid: number
  diversity: Diversity | null
  temperature?: number | null
  health: {
    clean_rate?: number
    ci95?: Record<string, CI>
    invalid_rate: number
    compliance_violation_rate: number
  }
  samples: Sample[]
}
export interface Atlas {
  metadata: Metadata
  prompts: AtlasPrompt[]
  hivemind: HivePair[]
}
export interface Metrics {
  tracks?: import('./research').Tracks
  demo_check?: import('./research').Check
  crosscheck?: import('./research').Check
  metadata: Metadata & {
    n_boot: number
    n_raw: number
    n_valid: number
    dimensions: number
    tokenizer: string
    embedding_model: string
    thresholds: number[]
    software_version: string
  }
  groups: Group[]
  gaps: Gap[]
  hivemind: HivePair[]
}
export interface Research {
  bank: Description[]
  atlas: Atlas
  metrics: Metrics
}
export interface Candidate {
  id: string
  text: string
}
export interface Match {
  left: string[]
  right: string[]
}
export interface ArenaPrompt extends Description {
  pools: Record<Lang, Candidate[]>
  matches?: Record<Lang, Match[]>
}
export interface ArenaData {
  schema_version: 1
  bundle_id: string
  metadata: PublicMeta
  prompts: ArenaPrompt[]
}
