import { useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { I18nContext, initialLanguage, languages, STORAGE_KEY, translator } from './context.ts'
import type { Language } from './context.ts'

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [language, setLanguage] = useState<Language>(initialLanguage)

  useEffect(() => {
    document.documentElement.lang = language
    // rtl flips the page: flex rows, grids, text alignment and form fields.
    document.documentElement.dir = languages[language].dir
    document.title = translator(language)('app.name')
    try {
      window.localStorage.setItem(STORAGE_KEY, language)
    } catch {
      // The choice still applies for this session.
    }
  }, [language])

  const value = useMemo(() => ({ language, setLanguage, t: translator(language) }), [language])
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>
}
