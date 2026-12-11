import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { BrowserRouter, Link, Route, Routes, useLocation, useNavigate, useParams } from 'react-router'
import { api, ApiError, errorMessage } from './api.ts'
import { Account } from './Account.tsx'
import { Game } from './Game.tsx'
import { PrivacyPage, TermsPage } from './LegalPage.tsx'
import type { Difficulty, Match } from './Game.tsx'
import { Button } from './shared/ui/Button.tsx'
import { Input } from './shared/ui/Input.tsx'
import { useI18n } from './i18n/context.ts'
import type { MessageKey } from './i18n/en.ts'
import { LanguageSelect } from './i18n/LanguageSelect.tsx'
import { StatusPage } from './StatusPage.tsx'
import { TwoFactorLogin } from './TwoFactorLogin.tsx'
import { UserMenu } from './UserMenu.tsx'

type User = { username: string }
type PresetId = 'small' | 'classic' | 'big' | 'd-day'
type Preset = { id: PresetId; board_size: number; ship_count: number }
type OpenSoloMatch = {
  id: number
  difficulty: Difficulty
  board_size: number
  status: 'PLACING_SHIPS' | 'IN_PROGRESS'
}

function AccountForm({ onLogin }: { onLogin: (user: User) => void }) {
  const { t } = useI18n()
  const [register, setRegister] = useState(false)
  const [busy, setBusy] = useState(false)
  // Google sends the browser back to /?auth_error=<CODE> when sign-in fails.
  const [error, setError] = useState<unknown>(() => {
    const code = new URLSearchParams(window.location.search).get('auth_error')
    return code && /^[A-Z_]+$/.test(code) ? `error.${code}` : null
  })
  // Password (or Google, via /?two_factor=1) accepted: ask for the app code.
  const [twoFactor, setTwoFactor] = useState(
    () => new URLSearchParams(window.location.search).has('two_factor'),
  )

  useEffect(() => {
    const url = new URL(window.location.href)
    if (!url.searchParams.has('auth_error') && !url.searchParams.has('two_factor')) return
    url.searchParams.delete('auth_error')
    url.searchParams.delete('two_factor')
    window.history.replaceState(window.history.state, '', url)
  }, [])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const fields = Object.fromEntries(new FormData(event.currentTarget))
    setBusy(true)
    setError(null)
    try {
      const result = await api<User | { two_factor_required: true }>(
        register ? '/auth/register/' : '/auth/login/',
        fields,
      )
      if ('two_factor_required' in result) setTwoFactor(true)
      else onLogin(result)
    } catch (cause) {
      setError(cause)
    } finally {
      setBusy(false)
    }
  }

  if (twoFactor) {
    return (
      <TwoFactorLogin<User>
        onLogin={onLogin}
        onRestart={(cause) => {
          setTwoFactor(false)
          setError(cause)
        }}
      />
    )
  }

  return (
    <section className="mx-auto max-w-md space-y-5 rounded-xl border border-border bg-surface p-6">
      <h1 className="text-2xl font-bold">{register ? t('auth.createAccount') : t('auth.signIn')}</h1>
      <form className="grid gap-4" onSubmit={submit}>
        {register && (
          <Input
            label={t('auth.username')}
            name="username"
            dir="ltr"
            autoComplete="username"
            required
            pattern="[A-Za-z0-9]{3,12}"
            title={t('auth.usernameHint')}
          />
        )}
        <Input
          label={t('auth.email')}
          name="email"
          type="email"
          dir="ltr"
          autoComplete="email"
          required
          pattern="[^\s@]+@[^\s@]+\.[^\s@]{2,}"
          title={t('auth.emailHint')}
        />
        <Input
          label={t('auth.password')}
          name="password"
          dir="ltr"
          type="password"
          autoComplete={register ? 'new-password' : 'current-password'}
          required
          minLength={register ? 8 : 1}
          maxLength={128}
        />
        {error != null && <p role="alert" className="text-danger-hover">{errorMessage(error, t)}</p>}
        <Button type="submit" disabled={busy}>{register ? t('auth.createAccount') : t('auth.signIn')}</Button>
      </form>
      <div className="flex items-center gap-3 text-sm" aria-hidden="true">
        <span className="h-px flex-1 bg-border" />
        {t('auth.or')}
        <span className="h-px flex-1 bg-border" />
      </div>
      <a
        href="/api/auth/google/start/"
        className="flex items-center justify-center gap-3 rounded border border-border bg-surface px-4 py-2 font-bold text-text transition-colors duration-200 hover:border-accent hover:bg-surface2"
      >
        <svg aria-hidden="true" viewBox="0 0 48 48" className="h-5 w-5">
          <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5Z" />
          <path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7Z" />
          <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-7.9l-6.5 5C9.5 39.6 16.2 44 24 44Z" />
          <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5Z" />
        </svg>
        {t('auth.google')}
      </a>
      <Button
        tone="secondary"
        disabled={busy}
        onClick={() => {
          setRegister(!register)
          setError(null)
        }}
      >
        {register ? t('auth.backToSignIn') : t('auth.createAnAccount')}
      </Button>
    </section>
  )
}

function LiveMatches({ onUnauthorized }: { onUnauthorized: () => void }) {
  const { t } = useI18n()
  const [attempt, setAttempt] = useState(0)
  const [matches, setMatches] = useState<{ id: number }[]>()
  const [error, setError] = useState<unknown>(null)

  useEffect(() => {
    const controller = new AbortController()
    api<{ matches: { id: number }[] }>('/matches/live/', undefined, controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setMatches(result.matches)
      })
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return
        if (cause instanceof ApiError && cause.status === 401) onUnauthorized()
        else setError(cause)
      })
    return () => controller.abort()
  }, [attempt, onUnauthorized])

  return (
    <section className="mt-6 grid gap-3 border-t border-border pt-5">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">{t('lobby.watchLive')}</h2>
        <Button tone="secondary" onClick={() => {
          setError(null)
          setMatches(undefined)
          setAttempt((current) => current + 1)
        }}>
          {t('common.refresh')}
        </Button>
      </div>
      {error != null ? <p role="alert" className="text-danger-hover">{errorMessage(error, t)}</p>
        : !matches ? <p role="status">{t('lobby.loadingLive')}</p>
        : matches.length === 0 ? <p>{t('lobby.noLive')}</p>
        : (
          <ul className="grid gap-2">
            {matches.map(({ id }) => (
              <li key={id}>
                <Link className="text-accent underline" to={`/game/${id}`}>
                  {t('lobby.watchRoom', { id })}
                </Link>
              </li>
            ))}
          </ul>
        )}
    </section>
  )
}

function OpenSoloMatches({ onUnauthorized }: { onUnauthorized: () => void }) {
  const { t } = useI18n()
  const [matches, setMatches] = useState<OpenSoloMatch[]>()
  const [error, setError] = useState<unknown>(null)

  useEffect(() => {
    const controller = new AbortController()
    api<{ matches: OpenSoloMatch[] }>('/matches/solo/open/', undefined, controller.signal)
      .then(({ matches }) => {
        if (!controller.signal.aborted) setMatches(matches)
      })
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return
        if (cause instanceof ApiError && cause.status === 401) onUnauthorized()
        else setError(cause)
      })
    return () => controller.abort()
  }, [onUnauthorized])

  return (
    <details className="mt-6 border-t border-border pt-5">
      <summary className="cursor-pointer text-lg font-semibold">
        {t('lobby.resumeSolo')}{matches && ` (${matches.length})`}
      </summary>
      <div className="mt-3">
        {error != null ? <p role="alert" className="text-danger-hover">{errorMessage(error, t)}</p>
          : !matches ? <p role="status">{t('lobby.loadingSolo')}</p>
          : matches.length === 0 ? <p>{t('lobby.noOpenSolo')}</p>
          : (
            <ul className="grid gap-2">
              {matches.map(({ id, difficulty, board_size, status }) => (
                <li key={id}>
                  <Link to={`/game/${id}`}
                    className="block rounded border border-border px-3 py-2 hover:bg-surface2">
                    <span className="font-semibold text-accent">
                      {t('lobby.resumeSoloMatch', {
                        id, difficulty: t(`difficulty.${difficulty}`), size: board_size,
                      })}
                    </span>
                    <span className="block text-sm">
                      {t(status === 'PLACING_SHIPS' ? 'game.placeFleet' : 'lobby.soloInProgress')}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
      </div>
    </details>
  )
}

function PresetPicker({ name, value, onChange, presets, busy }: {
  name: string
  value: PresetId
  onChange: (preset: PresetId) => void
  presets: Preset[]
  busy: boolean
}) {
  const { t } = useI18n()
  return (
    <label className="grid gap-2 font-semibold">
      {t('lobby.preset')}
      <select
        name={name}
        value={value}
        disabled={busy || presets.length === 0}
        onChange={(event) => {
          const option = presets.find(({ id }) => id === event.target.value)
          if (option) onChange(option.id)
        }}
        className="rounded border border-border bg-surface2 px-3 py-2"
      >
        {presets.length === 0 && <option value="classic">{t('preset.classic')}</option>}
        {presets.map(({ id, board_size, ship_count }) => (
          <option key={id} value={id}>
            {t('preset.option', { name: t(`preset.${id}`), size: board_size, count: ship_count })}
          </option>
        ))}
      </select>
    </label>
  )
}

function Lobby({ onUnauthorized }: { onUnauthorized: () => void }) {
  const { t } = useI18n()
  const navigate = useNavigate()
  const [difficulty, setDifficulty] = useState<Difficulty>('easy')
  const [soloPreset, setSoloPreset] = useState<PresetId>('classic')
  const [remotePreset, setRemotePreset] = useState<PresetId>('classic')
  const [presets, setPresets] = useState<Preset[]>([])
  const [presetError, setPresetError] = useState<unknown>(null)
  const [roomId, setRoomId] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)

  useEffect(() => {
    const controller = new AbortController()
    api<{ presets: Preset[] }>('/matches/presets/', undefined, controller.signal)
      .then(({ presets }) => {
        if (!controller.signal.aborted) setPresets(presets)
      })
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return
        if (cause instanceof ApiError && cause.status === 401) onUnauthorized()
        else setPresetError(cause)
      })
    return () => controller.abort()
  }, [onUnauthorized])

  async function openMatch(path: string, body: object) {
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      const match = await api<Match>(path, body)
      void navigate(`/game/${match.id}`)
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 401) onUnauthorized()
      else setError(cause)
      setBusy(false)
    }
  }

  function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void openMatch('/matches/', { difficulty, preset: soloPreset })
  }

  function join(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (/^\d+$/.test(roomId)) void openMatch(`/matches/${roomId}/join/`, {})
  }

  return (
    <section className="mx-auto max-w-md rounded-xl border border-border bg-surface p-6">
      <h1 className="mb-5 text-2xl font-bold">{t('lobby.playAi')}</h1>
      {presetError != null && (
        <p role="alert" className="mb-4 text-danger-hover">{errorMessage(presetError, t)}</p>
      )}
      <form onSubmit={start} className="grid gap-4">
        <PresetPicker name="solo_preset" value={soloPreset} onChange={setSoloPreset} presets={presets} busy={busy} />
        <label className="grid gap-2 font-semibold">
          {t('lobby.difficulty')}
          <select
            name="difficulty"
            value={difficulty}
            onChange={(event) => setDifficulty(event.target.value as Difficulty)}
            className="rounded border border-border bg-surface2 px-3 py-2"
          >
            <option value="easy">{t('difficulty.easy')}</option>
            <option value="medium">{t('difficulty.medium')}</option>
            <option value="expert">{t('difficulty.expert')}</option>
          </select>
        </label>
        <Button type="submit" disabled={busy}>{t('lobby.startSolo')}</Button>
      </form>
      <OpenSoloMatches onUnauthorized={onUnauthorized} />
      <div className="mt-6 grid gap-4 border-t border-border pt-5">
        <h2 className="text-lg font-semibold">{t('lobby.playFriend')}</h2>
        <PresetPicker name="remote_preset" value={remotePreset} onChange={setRemotePreset} presets={presets} busy={busy} />
        <Button
          tone="secondary"
          disabled={busy}
          onClick={() => void openMatch('/matches/remote/', { preset: remotePreset })}
        >
          {t('lobby.createRoom')}
        </Button>
        <form onSubmit={join} className="grid gap-3">
          <Input
            label={t('lobby.roomId')}
            dir="ltr"
            inputMode="numeric"
            pattern="[0-9]+"
            required
            value={roomId}
            onChange={(event) => setRoomId(event.target.value)}
          />
          <Button tone="secondary" type="submit" disabled={busy}>{t('lobby.joinRoom')}</Button>
        </form>
      </div>
      {busy && <p role="status" className="mt-4">{t('lobby.opening')}</p>}
      {error != null && <p role="alert" className="mt-4 text-danger-hover">{errorMessage(error, t)}</p>}
      <LiveMatches onUnauthorized={onUnauthorized} />
    </section>
  )
}

function NotFound({ messageKey = 'error.pageNotFound' }: { messageKey?: MessageKey }) {
  const { t } = useI18n()
  return (
    <section className="mx-auto max-w-md space-y-4 rounded-xl border border-border bg-surface p-6 text-center">
      <h1 className="text-2xl font-bold">404</h1>
      <p>{t(messageKey)}</p>
      <div>
        <Link to="/" className="text-accent underline">{t('common.backToLobby')}</Link>
      </div>
    </section>
  )
}

function GameRoute({ onUnauthorized }: { onUnauthorized: () => void }) {
  const { matchId } = useParams()
  if (!matchId || !/^\d+$/.test(matchId)) return <NotFound messageKey="game.notFound" />
  return <Game key={matchId} matchId={matchId} onUnauthorized={onUnauthorized} />
}

function Session() {
  const { t } = useI18n()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const [user, setUser] = useState<User | null>()
  const [error, setError] = useState<{ cause: unknown; path?: string } | null>(null)
  const [signingOut, setSigningOut] = useState(false)
  const [sessionAttempt, setSessionAttempt] = useState(0)
  const onUnauthorized = useCallback(() => {
    setUser(null)
    void navigate('/', { replace: true })
  }, [navigate])

  function handleLogin(next: User) {
    setUser(next)
    const path = pathname.replace(/\/+$/, '') || '/'
    if (path !== '/' && path !== '/lobby' && path !== '/account' && !/^\/game\/\d+$/.test(path)) {
      void navigate('/', { replace: true })
    }
  }

  useEffect(() => {
    const controller = new AbortController()
    // null when nobody is signed in: the sign-in form is shown.
    api<User | null>('/auth/me/', undefined, controller.signal)
      .then(setUser)
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return
        if (cause instanceof ApiError && cause.status === 401) setUser(null)
        else setError({ cause })
      })
    return () => controller.abort()
  }, [sessionAttempt])

  async function signOut() {
    setSigningOut(true)
    setError(null)
    try {
      await api('/auth/logout/', {})
      setUser(null)
      void navigate('/')
    } catch (cause) {
      setError({ cause, path: pathname })
    } finally {
      setSigningOut(false)
    }
  }

  const visibleError = error && (!error.path || error.path === pathname) ? error.cause : null

  return (
    <main className="flex min-h-screen flex-col bg-bg text-text">
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-4">
          <Link to="/" className="text-xl font-bold uppercase tracking-widest text-accent rtl:tracking-normal">
            {t('app.name')}
          </Link>
          <div className="ms-auto flex flex-wrap items-center justify-end gap-3">
            <LanguageSelect />
            {user && (
              <UserMenu username={user.username} signingOut={signingOut} onSignOut={() => void signOut()} />
            )}
          </div>
        </div>
      </header>
      <div className="mx-auto w-full max-w-6xl flex-1 px-4 py-4">
        <Routes>
          {/* Legal pages are public: they must open with or without a session. */}
          <Route path="/privacy" element={<PrivacyPage signedOut={!user} />} />
          <Route path="/terms" element={<TermsPage signedOut={!user} />} />
          <Route path="/status" element={<StatusPage signedOut={!user} />} />
          <Route
            path="*"
            element={
              <>
                {visibleError != null && (
                  <div className="mb-4 space-y-3">
                    <p role="alert" className="text-danger-hover">{errorMessage(visibleError, t)}</p>
                    {user === undefined && (
                      <Button onClick={() => { setError(null); setSessionAttempt((n) => n + 1) }}>{t('common.retry')}</Button>
                    )}
                  </div>
                )}
                {user === undefined && visibleError == null && <p role="status">{t('common.loadingSession')}</p>}
                {user === null && <AccountForm onLogin={handleLogin} />}
                {user && (
                  <Routes>
                    <Route path="/" element={<Lobby onUnauthorized={onUnauthorized} />} />
                    <Route path="/lobby" element={<Lobby onUnauthorized={onUnauthorized} />} />
                    <Route path="/game/:matchId" element={<GameRoute onUnauthorized={onUnauthorized} />} />
                    <Route path="/account" element={<Account onDeleted={onUnauthorized} />} />
                    <Route path="*" element={<NotFound />} />
                  </Routes>
                )}
              </>
            }
          />
        </Routes>
      </div>
      <footer className="border-t border-border bg-surface px-4 py-4 text-sm">
        <nav className="flex flex-wrap justify-center gap-6">
          <Link to="/privacy" className="underline hover:text-accent">{t('privacy.title')}</Link>
          <Link to="/terms" className="underline hover:text-accent">{t('terms.title')}</Link>
          <Link to="/status" className="underline hover:text-accent">{t('status.title')}</Link>
        </nav>
      </footer>
    </main>
  )
}

export default function App() {
  return <BrowserRouter><Session /></BrowserRouter>
}
