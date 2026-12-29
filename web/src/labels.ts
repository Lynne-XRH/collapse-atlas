import { useT } from './i18n'

const models: Record<string, string> = {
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

export function short(id: string) {
  if (/^S[0-3]_/.test(id)) return id.slice(0, 2)
  return Object.hasOwn(models, id) ? models[id] : id
}

export function useLabels() {
  const t = useT()
  const controls: Record<string, string> = {
    S0_PARROT: t('Exact repeats', '完全复读'),
    S1_THREE_CLUSTERS: t('Three clusters', '三类改写'),
    S2_HIGH_DIVERSITY: t('High diversity', '高度异质'),
    S3_NOISY_REFUSAL: t('Mixed violations', '混入违规'),
  }
  const armLabels: Record<string, string> = {
    default: t('Default sampling', '默认采样'),
    high_temp: t('High temperature', '高温采样'),
    random_anchor: t('Random anchor', '随机锚点'),
    verbalized_sampling: t('Verbalized sampling', '概率表达'),
  }
  const zones: Record<string, string> = {
    A: t('Language and style', '语言与审美表达'),
    B: t('Strategy and engineering', '现实策略与工程设计'),
    C: t('Counterfactual and causal reasoning', '反事实与因果推演'),
    D: t('Embedding and knowledge limits', '向量边缘与知识边界'),
  }
  function label(id: string) {
    if (Object.hasOwn(controls, id)) return controls[id]
    return Object.hasOwn(models, id) ? models[id] : id
  }
  return { label, armLabels, zones }
}
