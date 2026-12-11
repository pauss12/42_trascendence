import { createContext, useContext } from 'react'
import { en } from './en.ts'
import type { MessageKey, Messages } from './en.ts'
import { es } from './es.ts'
import { fr } from './fr.ts'
import { pt } from './pt.ts'
import { ar } from './ar.ts'

// dir: text direction. 'rtl' mirrors the whole layout (see LanguageProvider).
export const languages = {
  en: { name: 'English', messages: en, dir: 'ltr' },
  es: { name: 'Español', messages: es, dir: 'ltr' },
  fr: { name: 'Français', messages: fr, dir: 'ltr' },
  pt: { name: 'Português', messages: pt, dir: 'ltr' },
  ar: { name: 'العربية', messages: ar, dir: 'rtl' },
} satisfies Record<string, { name: string; messages: Messages; dir: 'ltr' | 'rtl' }>

export type Language = keyof typeof languages
export type Translate = (key: MessageKey, vars?: Record<string, string | number>) => string

export const STORAGE_KEY = 'battleship.language'

export function isLanguage(value: unknown): value is Language {
  return typeof value === 'string' && Object.hasOwn(languages, value)
}

export function isMessageKey(value: string): value is MessageKey {
  return Object.hasOwn(en, value)
}

export function initialLanguage(): Language {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY)
    if (isLanguage(stored)) return stored
  } catch {
    // Storage can be unavailable (private mode); fall back to the browser language.
  }
  for (const tag of navigator.languages ?? [navigator.language]) {
    const base = tag.toLowerCase().split('-')[0]
    if (isLanguage(base)) return base
  }
  return 'en'
}

export function translator(language: Language): Translate {
  const messages: Messages = languages[language].messages
  return (key, vars) => {
    const template = messages[key] ?? en[key] ?? key
    if (!vars) return template
    return template.replace(/\{(\w+)\}/g, (match, name: string) =>
      Object.hasOwn(vars, name) ? String(vars[name]) : match)
  }
}

export const I18nContext = createContext<{
  language: Language
  setLanguage: (language: Language) => void
  t: Translate
}>({ language: 'en', setLanguage: () => {}, t: translator('en') })

export function useI18n() {
  return useContext(I18nContext)
}
