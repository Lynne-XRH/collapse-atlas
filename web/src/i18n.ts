import { createContext, useContext } from 'react'

// This preference controls the interface only. Research filters and sample text
// always follow the language selected in the current view.
export type UI = 'en' | 'zh'
export const UIContext = createContext<UI>('en')
export type Translate = <E, Z>(english: E, chinese: Z) => E | Z
const translations: Record<UI, Translate> = {
  en: (english) => english,
  zh: (_, chinese) => chinese,
}
export function useT() {
  return translations[useContext(UIContext)]
}

const storageKey = 'atlas-ui'
export function initialUI(): UI {
  const override = new URLSearchParams(location.search).get('ui')
  if (override === 'en' || override === 'zh') return override
  try {
    const saved = localStorage.getItem(storageKey)
    if (saved === 'en' || saved === 'zh') return saved
  } catch {
    // Storage can be disabled, including in embedded browsers.
  }
  return navigator.language.toLowerCase().startsWith('zh') ? 'zh' : 'en'
}

export function rememberUI(ui: UI) {
  try {
    localStorage.setItem(storageKey, ui)
  } catch {
    // The current tab can still switch languages.
  }
  // Keep shared overrides in sync without reloading or resetting the hash route.
  const url = new URL(location.href)
  if (url.searchParams.has('ui')) {
    url.searchParams.set('ui', ui)
    history.replaceState(history.state, '', url)
  }
}
