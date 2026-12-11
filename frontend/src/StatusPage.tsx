import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { useI18n } from './i18n/context.ts'
import type { MessageKey } from './i18n/en.ts'
import { Button } from './shared/ui/Button.tsx'

type HealthPayload = { status: 'ok' | 'error'; database: boolean; redis: boolean }

type HealthState =
  | { status: 'loading' }
  | { status: 'ready'; health: HealthPayload }
  | { status: 'unreachable'; httpStatus: number | null }

const HEALTH_TIMEOUT_MS = 4000

function isHealthPayload(value: unknown): value is HealthPayload {
  if (typeof value !== 'object' || value === null) return false
  const record = value as Record<string, unknown>
  return (
    (record.status === 'ok' || record.status === 'error') &&
    typeof record.database === 'boolean' &&
    typeof record.redis === 'boolean'
  )
}

async function fetchHealthStatus(signal: AbortSignal): Promise<HealthState> {
  const response = await fetch('/api/health/', {
    credentials: 'same-origin',
    headers: { Accept: 'application/json' },
    signal,
  })
  const data: unknown = await response.json().catch(() => null)
  if (isHealthPayload(data)) return { status: 'ready', health: data }
  return { status: 'unreachable', httpStatus: response.status }
}

function ServiceRow({ nameKey, up }: { nameKey: MessageKey; up: boolean }) {
  const { t } = useI18n()

  return (
    <li className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-surface2/60 px-4 py-3">
      <span className="font-semibold text-text">{t(nameKey)}</span>
      <span
        className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-bold ${
          up
            ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
            : 'border-danger/50 bg-danger/10 text-danger-hover'
        }`}
      >
        <span aria-hidden="true" className={`h-2 w-2 rounded-full ${up ? 'bg-emerald-400' : 'bg-danger'}`} />
        {up ? t('status.up') : t('status.down')}
      </span>
    </li>
  )
}

export function StatusPage({ signedOut }: { signedOut: boolean }) {
  const { t } = useI18n()
  const [attempt, setAttempt] = useState(0)
  const [state, setState] = useState<HealthState>({ status: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    let unmounted = false

    const timer = window.setTimeout(() => controller.abort(), HEALTH_TIMEOUT_MS)

    fetchHealthStatus(controller.signal)
      .then((nextState) => {
        if (!unmounted) setState(nextState)
      })
      .catch(() => {
        if (!unmounted) setState({ status: 'unreachable', httpStatus: null })
      })
      .finally(() => window.clearTimeout(timer))

    return () => {
      unmounted = true
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [attempt])

  function refresh() {
    setState({ status: 'loading' })
    setAttempt((current) => current + 1)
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
        {t(signedOut ? 'auth.backToSignIn' : 'common.backToLobby')}
      </Link>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <h1 className="text-2xl font-bold">{t('status.title')}</h1>
          <p className="text-sm text-text-dim">{t('status.subtitle')}</p>
        </div>
        <Button tone="secondary" disabled={state.status === 'loading'} onClick={refresh}>
          {t('common.refresh')}
        </Button>
      </div>

      {state.status === 'loading' && (
        <div className="rounded-xl border border-border bg-surface p-6">
          <p role="status" className="font-semibold">{t('status.checking')}</p>
        </div>
      )}

      {state.status === 'unreachable' && (
        <div role="alert" className="space-y-2 rounded-xl border border-danger bg-surface p-6">
          <h2 className="text-lg font-semibold text-danger-hover">{t('status.unreachable')}</h2>
          <p className="text-sm leading-relaxed text-text-dim">
            {state.httpStatus !== null ? `${t('status.unreachableCode', { code: state.httpStatus })} ` : ''}
            {t('status.unreachableHelp')}
          </p>
        </div>
      )}

      {state.status === 'ready' && (
        <ul className="space-y-3 rounded-xl border border-border bg-surface p-6">
          <ServiceRow nameKey="status.serviceApi" up={true} />
          <ServiceRow nameKey="status.serviceDatabase" up={state.health.database} />
          <ServiceRow nameKey="status.serviceRedis" up={state.health.redis} />
        </ul>
      )}
    </section>
  )
}
