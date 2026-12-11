import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { api, ApiError, errorMessage } from './api.ts'
import { useI18n } from './i18n/context.ts'
import { Button } from './shared/ui/Button.tsx'
import { Input } from './shared/ui/Input.tsx'

type Status = { enabled: boolean; recovery_codes_left: number }
type Setup = { secret: string; qr_svg: string }

// "Two-step verification" box on the account page.
export function TwoFactorSettings({ hasPassword, onUnauthorized }: {
  hasPassword: boolean
  onUnauthorized: () => void
}) {
  const { t } = useI18n()
  const [status, setStatus] = useState<Status>()
  const [setup, setSetup] = useState<Setup | null>(null)
  const [recoveryCodes, setRecoveryCodes] = useState<string[] | null>(null)
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [reload, setReload] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    api<Status>('/auth/2fa/status/', undefined, controller.signal)
      .then(setStatus)
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return
        if (cause instanceof ApiError && cause.status === 401) onUnauthorized()
        else setError(cause)
      })
    return () => controller.abort()
  }, [onUnauthorized, reload])

  async function run(action: () => Promise<void>) {
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      await action()
      setCode('')
      setPassword('')
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 401) onUnauthorized()
      else setError(cause)
    } finally {
      setBusy(false)
    }
  }

  const startSetup = () => run(async () => {
    setSetup(await api<Setup>('/auth/2fa/setup/', {}))
  })

  const enable = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    void run(async () => {
      const result = await api<{ recovery_codes: string[] }>('/auth/2fa/enable/', { code })
      setSetup(null)
      setRecoveryCodes(result.recovery_codes)
      setStatus({ enabled: true, recovery_codes_left: result.recovery_codes.length })
    })
  }

  const disable = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    void run(async () => {
      await api('/auth/2fa/disable/', { code, password })
      setReload((current) => current + 1)
    })
  }

  const codeInput = (
    <Input
      label={t('twoFactor.code')}
      dir="ltr"
      autoComplete="one-time-code"
      required
      maxLength={32}
      value={code}
      onChange={(event) => setCode(event.target.value)}
    />
  )
  const errorLine = error != null && (
    <p role="alert" className="text-danger-hover">{errorMessage(error, t)}</p>
  )

  let body
  if (recoveryCodes) {
    body = (
      <>
        <h3 className="font-semibold">{t('twoFactor.recoveryTitle')}</h3>
        <p>{t('twoFactor.recoveryHelp')}</p>
        <ul dir="ltr" className="grid grid-cols-2 gap-2 rounded border border-border bg-surface2 p-4 font-mono">
          {recoveryCodes.map((item) => <li key={item}>{item}</li>)}
        </ul>
        <Button onClick={() => {
          setRecoveryCodes(null)
          setReload((current) => current + 1)
        }}>
          {t('twoFactor.recoveryDone')}
        </Button>
      </>
    )
  } else if (setup) {
    body = (
      <form onSubmit={enable} className="space-y-4">
        <p>{t('twoFactor.scan')}</p>
        <img src={setup.qr_svg} alt={t('twoFactor.qrAlt')} width={200} height={200} className="rounded bg-white" />
        <p>{t('twoFactor.manual')}</p>
        <code dir="ltr" className="block break-all rounded bg-surface2 p-2">{setup.secret}</code>
        <p>{t('twoFactor.enterCode')}</p>
        {codeInput}
        {errorLine}
        <div className="flex flex-wrap gap-3">
          <Button type="submit" disabled={busy || !code.trim()}>{t('twoFactor.confirm')}</Button>
          <Button tone="secondary" disabled={busy} onClick={() => {
            setSetup(null)
            setCode('')
            setError(null)
          }}>
            {t('common.cancel')}
          </Button>
        </div>
      </form>
    )
  } else if (!status) {
    body = errorLine || <p role="status">{t('account.loading')}</p>
  } else if (!status.enabled) {
    body = (
      <>
        <p>{t('twoFactor.off')}</p>
        {errorLine}
        <Button disabled={busy} onClick={() => void startSetup()}>{t('twoFactor.enable')}</Button>
      </>
    )
  } else {
    body = (
      <form onSubmit={disable} className="space-y-4">
        <p className="font-semibold">{t('twoFactor.on')}</p>
        <p>{t('twoFactor.codesLeft', { count: status.recovery_codes_left })}</p>
        <p>{hasPassword ? t('twoFactor.disableHelp') : t('twoFactor.disableHelpNoPassword')}</p>
        {hasPassword && (
          <Input
            label={t('auth.password')}
            type="password"
            dir="ltr"
            autoComplete="current-password"
            required
            maxLength={128}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        )}
        {codeInput}
        {errorLine}
        <Button tone="danger" type="submit" disabled={busy || !code.trim() || (hasPassword && !password)}>
          {t('twoFactor.disable')}
        </Button>
      </form>
    )
  }

  return (
    <div className="space-y-4 rounded-xl border border-border bg-surface p-6">
      <h2 className="text-lg font-semibold">{t('twoFactor.title')}</h2>
      <p>{t('twoFactor.help')}</p>
      {body}
    </div>
  )
}
