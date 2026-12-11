import { isLanguage, languages, useI18n } from './context.ts'

export function LanguageSelect() {
  const { language, setLanguage, t } = useI18n()
  return (
    <label className="flex items-center gap-2 text-sm">
      <span className="sr-only">{t('language.label')}</span>
      <select
        name="language"
        value={language}
        onChange={(event) => {
          if (isLanguage(event.target.value)) setLanguage(event.target.value)
        }}
        className="rounded border border-border bg-surface2 px-2 py-1"
      >
        {Object.entries(languages).map(([code, { name }]) => (
          <option key={code} value={code} lang={code}>{name}</option>
        ))}
      </select>
    </label>
  )
}
