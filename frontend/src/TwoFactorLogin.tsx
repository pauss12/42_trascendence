import { useState } from 'react'
import type { FormEvent } from 'react'
import { api, ApiError, errorMessage } from './api.ts'
import { useI18n } from './i18n/context.ts'
import { Button } from './shared/ui/Button.tsx'
import { Input } from './shared/ui/Input.tsx'

const RESTART_CODES = new Set(['TWO_FACTOR_EXPIRED', 'TOO_MANY_ATTEMPTS'])

// Second step of the sign-in, after the password or Google.
export function TwoFactorLogin<U>({ onLogin, onRestart }: {
  onLogin: (user: U) => void
  onRestart: (cause: unknown) => void
}) {
  const { t } = useI18n()
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      onLogin(await api<U>('/auth/2fa/verify/', { code }))
    } catch (cause) {
      // Expired or too many tries: back to the password.
      if (cause instanceof ApiError && cause.code && RESTART_CODES.has(cause.code)) onRestart(cause)
      else setError(cause)
      setBusy(false)
    }
  }

  return (
    <section className="mx-auto max-w-md space-y-5 rounded-xl border border-border bg-surface p-6">
      <h1 className="text-2xl font-bold">{t('twoFactor.title')}</h1>
      <p>{t('twoFactor.loginHelp')}</p>
      <form className="grid gap-4" onSubmit={submit}>
        <Input
          label={t('twoFactor.codeOrRecovery')}
          dir="ltr"
          autoComplete="one-time-code"
          autoFocus
          required
          maxLength={32}
          value={code}
          onChange={(event) => setCode(event.target.value)}
        />
        {error != null && <p role="alert" className="text-danger-hover">{errorMessage(error, t)}</p>}
        <Button type="submit" disabled={busy || !code.trim()}>{t('twoFactor.verify')}</Button>
      </form>
      <Button tone="secondary" disabled={busy} onClick={() => onRestart(null)}>
        {t('auth.backToSignIn')}
      </Button>
    </section>
  )
}
