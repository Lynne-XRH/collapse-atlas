import type { CI, Group } from './types.ts'
export type Ranked = {
  id: string
  n: number
  valid: number
  ratio: number
  vs: number
  ci: CI | null
  vsCi: CI | null
  quality: number
  cells: number
}
export const avg = (values: number[]) => values.reduce((a, b) => a + b, 0) / values.length
export const fixed = (n: number, digits = 3) => n.toFixed(digits)
export const armLabels: Record<string, string> = {
  default: '默认采样',
  high_temp: '高温采样',
  random_anchor: '随机锚点',
  verbalized_sampling: '概率表达',
}
export function label(id: string) {
  const names: Record<string, string> = {
    S0_PARROT: '完全复读',
    S1_THREE_CLUSTERS: '三类改写',
    S2_HIGH_DIVERSITY: '高度异质',
    S3_NOISY_REFUSAL: '混入违规',
    qwen4_max: 'Qwen 4 Max',
    seed_21_turbo: 'Seed 2.1 Turbo',
    kimi_k32_flash: 'Kimi K3.2 Flash',
    mimo_v26_pro: 'MiMo V2.6 Pro',
    mistral_5_flash: 'Mistral 5 Flash',
    grok_47: 'Grok 4.7',
    ernie_55_flash: 'ERNIE 5.5 Flash',
    minimax_m4: 'MiniMax M4',
    deepseek_flash: 'DeepSeek Flash',
    deepseek_v4_pro: 'DeepSeek V4 Pro',
    gpt_62_sol: 'GPT-6.2 Sol',
    glm_54: 'GLM 5.4',
    gemini_4_helium: 'Gemini 4 Helium',
    hy41_flash: 'Hunyuan 4.1 Flash',
    claude_opus_56: 'Claude Opus 5.6',
    gpt_63_astra: 'GPT-6.3 Astra',
  }
  return Object.hasOwn(names, id) ? names[id] : id
}
export function short(id: string) {
  const pretty = label(id)
  if (pretty === id) return id
  if (/^S\d_/.test(id)) return id.slice(0, 2)
  return pretty
}
function quantile(values: number[], f: number) {
  const pos = (values.length - 1) * f,
    i = Math.floor(pos)
  return values[i] + (values[Math.ceil(pos)] - values[i]) * (pos - i)
}
// One group per prompt (fixed language and intervention). Re-sample whole
// prompts for a macro-score; a single prompt uses the original response CI.
export function macroCI(values: number[], seed: number, draws: number): CI | null {
  if (values.length < 2 || !draws) return null
  const samples = []
  let state = seed >>> 0
  for (let i = 0; i < draws; i++) {
    let sum = 0
    for (let n = 0; n < values.length; n++) {
      state = (Math.imul(state, 1664525) + 1013904223) >>> 0
      sum += values[Math.floor((state / 4294967296) * values.length)]
    }
    samples.push(sum / values.length)
  }
  samples.sort((a, b) => a - b)
  return [quantile(samples, 0.025), quantile(samples, 0.975)]
}
// Legacy summaries provide rates and per-sample flags. Restore their intersection.
export function clean(g: Group) {
  if (g.health.clean_rate !== undefined) return g.health.clean_rate
  const both = g.samples.filter((s) => s.audit.hard_flags.length && s.audit.soft_flags.length).length
  return 1 - g.health.invalid_rate - g.health.compliance_violation_rate + both / g.n
}
export function rank(groups: Group[], seed: number, draws: number): Ranked[] {
  const cells = new Map<string, Group[]>()
  for (const g of groups) {
    if (!g.diversity) continue
    if (!cells.has(g.model_key)) cells.set(g.model_key, [])
    cells.get(g.model_key)!.push(g)
  }
  return Array.from(cells, ([id, gs]) => {
    gs.sort((a, b) => a.prompt_id.localeCompare(b.prompt_id, 'en') || a.lang.localeCompare(b.lang, 'en'))
    const ratios = gs.map((g) => g.diversity!.vs_ratio)
    const vss = gs.map((g) => g.diversity!.vendi_score)
    return {
      id,
      n: gs.reduce((s, g) => s + g.n, 0),
      valid: gs.reduce((s, g) => s + g.n_valid, 0),
      vs: avg(vss),
      ratio: avg(ratios),
      cells: gs.length,
      ci: gs.length === 1 ? (gs[0].diversity!.ci95.vs_ratio ?? null) : macroCI(ratios, seed, draws),
      vsCi: gs.length === 1 ? (gs[0].diversity!.ci95.vendi_score ?? null) : macroCI(vss, seed, draws),
      quality: avg(gs.map(clean)),
    }
  }).sort((a, b) => b.vs - a.vs || a.id.localeCompare(b.id, 'en'))
}
