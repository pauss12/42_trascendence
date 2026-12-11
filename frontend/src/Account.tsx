import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { api, ApiError, errorMessage } from './api.ts'
import { downloadFile } from './download.ts'
import { useI18n } from './i18n/context.ts'
import { Button } from './shared/ui/Button.tsx'
import { Input } from './shared/ui/Input.tsx'
import { TwoFactorSettings } from './TwoFactorSettings.tsx'

// GDPR page: see and download your data, delete your account.
type MyData = {
  account: { username: string; email: string; date_joined: string; has_password: boolean }
  matches: unknown[]
}

export function Account({ onDeleted }: { onDeleted: () => void }) {
  const { t, language } = useI18n()
  const navigate = useNavigate()
  const [data, setData] = useState<MyData>()
  const [loadError, setLoadError] = useState<unknown>(null)
  const [downloading, setDownloading] = useState(false)
  const [downloadError, setDownloadError] = useState<unknown>(null)
  const [password, setPassword] = useState('')
  const [confirmed, setConfirmed] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)

  useEffect(() => {
    const controller = new AbortController()
    api<MyData>('/account/data/', undefined, controller.signal)
      .then(setData)
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return
        if (cause instanceof ApiError && cause.status === 401) onDeleted()
        else setLoadError(cause)
      })
    return () => controller.abort()
  }, [onDeleted])

  async function downloadData() {
    if (downloading) return
    setDownloading(true)
    try {
      await downloadFile('/account/data/?download=1', 'battleship-my-data.json')
      setDownloadError(null)
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 401) onDeleted()
      else setDownloadError(cause)
    } finally {
      setDownloading(false)
    }
  }

  async function deleteAccount(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy || !confirmed) return
    setBusy(true)
    setError(null)
    try {
      await api('/account/delete/', { password, confirm: confirmed })
      onDeleted()
      void navigate('/')
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 401) onDeleted()
      else setError(cause)
      setBusy(false)
    }
  }

  return (
    <section className="mx-auto max-w-2xl space-y-6">
      <Link
        to="/"
        className="inline-flex items-center gap-2 rounded border border-border bg-surface px-4 py-2 font-bold text-text transition-colors duration-200 hover:border-accent hover:bg-surface2"
      >
        <svg aria-hidden="true" viewBox="0 0 20 20" fill="currentColor" className="h-4 w-4 rtl:rotate-180">
          <path d="M12.7 4.3a1 1 0 0 1 0 1.4L8.4 10l4.3 4.3a1 1 0 0 1-1.4 1.4l-5-5a1 1 0 0 1 0-1.4l5-5a1 1 0 0 1 1.4 0Z" />
        </svg>
        {t('common.backToLobby')}
      </Link>
      <h1 className="text-2xl font-bold">{t('account.title')}</h1>

      <div className="space-y-4 rounded-xl border border-border bg-surface p-6">
        <h2 className="text-lg font-semibold">{t('account.dataTitle')}</h2>
        <p>{t('account.dataHelp')}</p>
        {loadError != null ? (
          <p role="alert" className="text-danger-hover">{errorMessage(loadError, t)}</p>
        ) : !data ? (
          <p role="status">{t('account.loading')}</p>
        ) : (
          <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2">
            <dt className="font-semibold">{t('auth.username')}</dt>
            <dd className="min-w-0 break-all"><span dir="ltr">{data.account.username}</span></dd>
            <dt className="font-semibold">{t('auth.email')}</dt>
            <dd className="min-w-0 break-all"><span dir="ltr">{data.account.email}</span></dd>
            <dt className="font-semibold">{t('account.memberSince')}</dt>
            <dd>{new Date(data.account.date_joined).toLocaleDateString(language)}</dd>
            <dt className="font-semibold">{t('account.matches')}</dt>
            <dd>{data.matches.length}</dd>
          </dl>
        )}
        {downloadError != null && <p role="alert" className="text-danger-hover">{errorMessage(downloadError, t)}</p>}
        <Button disabled={downloading || !data} onClick={() => void downloadData()}>
          {t('account.download')}
        </Button>
      </div>

      {data && <TwoFactorSettings hasPassword={data.account.has_password} onUnauthorized={onDeleted} />}

      <form
        onSubmit={deleteAccount}
        className="space-y-4 rounded-xl border border-danger bg-surface p-6"
      >
        <h2 className="text-lg font-semibold text-danger-hover">{t('account.deleteTitle')}</h2>
        <p>{t('account.deleteHelp')}</p>
        {data?.account.has_password === false ? (
          <p>{t('account.deleteNoPassword')}</p>
        ) : (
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
        <label className="flex items-start gap-3">
          <input
            type="checkbox"
            name="confirm"
            required
            className="mt-1"
            checked={confirmed}
            onChange={(event) => setConfirmed(event.target.checked)}
          />
          <span>{t('account.deleteConfirm')}</span>
        </label>
        {error != null && <p role="alert" className="text-danger-hover">{errorMessage(error, t)}</p>}
        <Button tone="danger" type="submit" disabled={busy || !confirmed || !data || (data.account.has_password && !password)}>
          {busy ? t('account.deleting') : t('account.deleteButton')}
        </Button>
      </form>
    </section>
  )
}
