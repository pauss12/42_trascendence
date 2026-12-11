import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router'
import { api, ApiError, errorMessage } from './api.ts'
import { Button } from './shared/ui/Button.tsx'
import { isMessageKey, useI18n } from './i18n/context.ts'
import type { MessageKey } from './i18n/en.ts'

export type Difficulty = 'easy' | 'medium' | 'expert'
type FleetEntry = { ship_type: string; length: number }
type Orientation = 'H' | 'V'
type ShotMode = Orientation | 'cross' | 'big_boom' | null
type Placement = FleetEntry & { start_row: number; start_col: number; orientation: Orientation }
type Ship = Placement & { is_sunk?: boolean }
type Shot = { row: number; col: number; result: 'MISS' | 'HIT' | 'SUNK' }
type Cell = { row: number; col: number }
type BoardData = { ships: Ship[]; shots: Shot[]; ships_remaining?: number }

type MatchMetadata = {
  id: number
  is_vs_ai: boolean
  version: number
  status: 'WAITING_FOR_OPPONENT' | 'PLACING_SHIPS' | 'IN_PROGRESS' | 'FINISHED' | 'CANCELLED'
  winner: 'PLAYER_1' | 'PLAYER_2' | 'AI' | null
  finish_reason: string | null
  board_size: number
  turn_number: number
  current_turn: 'PLAYER_1' | 'PLAYER_2' | null
}

type PlayerMatch = MatchMetadata & {
  role: 'PLAYER_1' | 'PLAYER_2'
  difficulty: Difficulty | null
  line_shot_available: boolean
  cross_shot_available: boolean
  big_boom_available: boolean
  fleet_spec: FleetEntry[]
  fleet_confirmed: boolean
  opponent_id: number | null
  opponent_grace_seconds: number | null
  my_board: BoardData
  opponent_board: BoardData
}

type SpectatorMatch = MatchMetadata & {
  role: 'SPECTATOR'
  disconnected_players: ('PLAYER_1' | 'PLAYER_2')[]
  player1_board: BoardData
  player2_board: BoardData
}

export type Match = PlayerMatch | SpectatorMatch

const markers = {
  water: { label: 'cell.water', symbol: '', style: 'bg-bg' },
  ship: { label: 'cell.ship', symbol: '', style: 'bg-ship' },
  MISS: { label: 'cell.MISS', symbol: '•', style: 'bg-miss' },
  HIT: { label: 'cell.HIT', symbol: '×', style: 'bg-hit text-bg' },
  SUNK: { label: 'cell.SUNK', symbol: '×', style: 'bg-sunk text-sunk-text' },
} satisfies Record<string, { label: MessageKey; symbol: string; style: string }>

function shipCells(ship: Placement, size: number) {
  return Array.from({ length: ship.length }, (_, index) => {
    const row = ship.start_row + (ship.orientation === 'V' ? index : 0)
    const col = ship.start_col + (ship.orientation === 'H' ? index : 0)
    return { row, col, key: row * size + col }
  })
}

function Board({
  title, size, data, onCell, locked, hideFired, showRemaining, preview, hoverPreview, onHover,
}: {
  title: string
  size: number
  data: BoardData
  onCell?: (row: number, col: number) => void
  locked?: boolean
  hideFired?: boolean
  showRemaining?: boolean
  preview?: Set<number>
  hoverPreview?: Set<number>
  onHover?: (cell: Cell | undefined) => void
}) {
  const { t } = useI18n()
  const occupied = new Map<number, Ship>()
  for (const ship of data.ships) {
    for (const { key } of shipCells(ship, size)) occupied.set(key, ship)
  }
  const shots = new Map(data.shots.map((shot) => [shot.row * size + shot.col, shot.result]))
  const boardWidth = size >= 15
    ? 'max-w-[max(22rem,calc(100dvh-20rem))]'
    : size > 10
      ? 'max-w-[max(20rem,calc(100dvh-21.5rem))]'
      : 'max-w-[max(18rem,calc(100dvh-23rem))]'
  const cellText = size >= 15
    ? 'text-[0.65rem] sm:text-xs'
    : size > 10
      ? 'text-xs sm:text-sm'
      : 'text-sm sm:text-base'
  return (
    <section aria-label={title} className={`mx-auto w-full min-w-0 ${boardWidth} rounded-xl border border-border bg-surface p-3`}>
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-semibold">{title}</h2>
        {showRemaining && data.ships_remaining !== undefined && (
          <p className="text-sm">{t('board.shipsRemaining', { count: data.ships_remaining })}</p>
        )}
      </div>
      {/* The board keeps left-to-right columns in every language, so column 1
          is on the left and ships extend right or down, as the help says. */}
      <div
        dir="ltr"
        className="grid gap-px overflow-hidden rounded border border-border bg-border"
        style={{ gridTemplateColumns: `repeat(${size}, minmax(0, 1fr))` }}
        onPointerLeave={onHover ? () => onHover(undefined) : undefined}
      >
        {Array.from({ length: size * size }, (_, key) => {
          const row = Math.floor(key / size)
          const col = key % size
          const shot = shots.get(key)
          const ship = occupied.get(key)
          const marker = markers[ship?.is_sunk ? 'SUNK' : shot ?? (ship ? 'ship' : 'water')]
          const label = t('cell.label', { row: row + 1, col: col + 1, state: t(marker.label) })
          const highlight = preview?.has(key) ? ' ring-2 ring-inset ring-accent' : ''
          const outline = hoverPreview?.has(key)
            ? ' outline-2 -outline-offset-4 outline-dashed outline-text' : ''
          const style = `flex aspect-square items-center justify-center leading-none font-bold ${cellText} ${marker.style}${highlight}${outline}`
          if (!onCell || (hideFired && shot)) {
            return <span key={key} aria-label={label} title={label} className={style}>{marker.symbol}</span>
          }
          return (
            <button
              key={key}
              type="button"
              disabled={locked}
              aria-label={label}
              title={label}
              onClick={() => onCell(row, col)}
              onPointerEnter={onHover ? (event) => {
                if (event.pointerType !== 'touch') onHover({ row, col })
              } : undefined}
              className={`${style} cursor-pointer hover:bg-surface2 focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent disabled:cursor-default`}
            >
              {marker.symbol}
            </button>
          )
        })}
      </div>
    </section>
  )
}

// What each cell color and symbol means, drawn like the cells of the board.
function Legend() {
  const { t } = useI18n()
  return (
    <div className="flex flex-wrap items-center gap-x-6 gap-y-2 rounded-lg border border-border bg-surface px-3 py-1.5 text-sm">
      <h2 className="font-bold">{t('board.legendTitle')}</h2>
      <ul className="flex flex-wrap gap-x-6 gap-y-2">
        {(['MISS', 'HIT', 'SUNK'] as const).map((key) => (
          <li key={key} className="flex items-center gap-2">
            <span
              aria-hidden="true"
              className={`flex h-5 w-5 items-center justify-center rounded border border-text/40 font-bold ${markers[key].style}`}
            >
              {markers[key].symbol}
            </span>
            {t(markers[key].label)}
          </li>
        ))}
      </ul>
    </div>
  )
}

function useShipName() {
  const { t } = useI18n()
  return (name: string) => {
    const [base, number] = name.split('_')
    const key = `ship.${base}`
    if (!isMessageKey(key)) return name.replaceAll('_', ' ')
    return number ? `${t(key)} ${number}` : t(key)
  }
}

function boardColumns(size: number) {
  return size > 10 ? 'lg:grid-cols-2' : 'md:grid-cols-2'
}

function TimeoutControls({ deadline, disabled, claim }: {
  deadline: number | null
  disabled: boolean
  claim: () => void
}) {
  const { t } = useI18n()
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    if (deadline === null) return
    const timer = window.setInterval(() => setNow(Date.now()), 250)
    return () => window.clearInterval(timer)
  }, [deadline])
  const seconds = deadline === null ? 0 : Math.max(0, Math.ceil((deadline - now) / 1000))

  if (seconds > 0) {
    return <p>{t('game.graceRemaining', { seconds })}</p>
  }
  return (
    <Button tone="secondary" disabled={disabled} onClick={claim}>
      {deadline === null ? t('game.checkTimeout') : t('game.claimTimeout')}
    </Button>
  )
}

export function Game({ matchId, onUnauthorized }: { matchId: string; onUnauthorized: () => void }) {
  const { t } = useI18n()
  const shipName = useShipName()
  const path = `/matches/${matchId}/`
  const [match, setMatch] = useState<Match & { timeoutDeadline: number | null }>()
  const [draft, setDraft] = useState<Placement[]>([])
  const [selected, setSelected] = useState('')
  const [orientation, setOrientation] = useState<Orientation>('H')
  const [selectedShot, setSelectedShot] = useState<ShotMode>(null)
  const [shotTarget, setShotTarget] = useState<Cell & { turn: number }>()
  const [hoveredCell, setHoveredCell] = useState<Cell>()
  const [ownFleetFirst, setOwnFleetFirst] = useState(false)
  const [busy, setBusy] = useState(false)
  const [confirmingForfeit, setConfirmingForfeit] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [loadAttempt, setLoadAttempt] = useState(0)
  const [socketStatus, setSocketStatus] = useState<MessageKey | ''>('game.connecting')
  const [presence, setPresence] = useState<Record<number, boolean>>({})
  const remote = match?.is_vs_ai === false
  const spectator = match?.role === 'SPECTATOR'
  const watchSocket =
    remote && match?.status !== 'FINISHED' && match?.status !== 'CANCELLED'
  const opponentId = match && match.role !== 'SPECTATOR' ? match.opponent_id : null
  const acceptSnapshot = useCallback((next: Match) => {
    const grace = next.role === 'SPECTATOR' ? null : next.opponent_grace_seconds
    const timeoutDeadline = grace === null ? null : Date.now() + grace * 1000
    setMatch((current) => current && current.version > next.version
      ? current : { ...next, timeoutDeadline })
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    api<Match>(path, undefined, controller.signal)
      .then((state) => {
        if (!controller.signal.aborted) acceptSnapshot(state)
      })
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return
        if (cause instanceof ApiError && cause.status === 401) onUnauthorized()
        else setError(cause)
      })
    return () => controller.abort()
  }, [acceptSnapshot, loadAttempt, onUnauthorized, path])

  useEffect(() => {
    if (!watchSocket) return
    let stopped = false
    let socket: WebSocket | undefined
    let heartbeat: number | undefined
    let retry: number | undefined
    let request: AbortController | undefined
    let delay = 500
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'

    function refresh() {
      request?.abort()
      const controller = new AbortController()
      request = controller
      api<Match>(path, undefined, controller.signal)
        .then((next) => {
          if (!controller.signal.aborted) {
            acceptSnapshot(next)
            setError(null)
          }
        })
        .catch((cause: unknown) => {
          if (controller.signal.aborted) return
          if (cause instanceof ApiError && cause.status === 401) onUnauthorized()
          else setError(cause)
        })
    }

    function connect() {
      const connection = new WebSocket(
        `${protocol}//${window.location.host}/ws/matches/${matchId}/`,
      )
      socket = connection
      connection.onmessage = ({ data }) => {
        if (stopped || typeof data !== 'string') return
        let message: { event?: string; user_id?: number; online?: boolean } | null
        try {
          message = JSON.parse(data) as typeof message
        } catch {
          return
        }
        if (message?.event === 'ready') {
          delay = 500
          setSocketStatus('')
          if (!spectator) {
            window.clearInterval(heartbeat)
            heartbeat = window.setInterval(() => {
              if (connection.readyState === WebSocket.OPEN) {
                connection.send(JSON.stringify({ type: 'ping' }))
              }
            }, 10_000)
          }
          refresh()
        } else if (message?.event === 'match_updated') {
          refresh()
        } else if (!spectator && message?.event === 'presence'
          && typeof message.user_id === 'number' && typeof message.online === 'boolean') {
          const { user_id, online } = message
          setPresence((current) => ({ ...current, [user_id]: online }))
          refresh()
        }
      }
      connection.onclose = ({ code }) => {
        window.clearInterval(heartbeat)
        if (stopped) return
        setPresence({})
        if (code === 4401) {
          onUnauthorized()
          return
        }
        if (code === 4400 || code === 4403 || code === 4404) {
          if (code === 4403) refresh()
          setSocketStatus('game.rejected')
          return
        }
        setSocketStatus('game.reconnecting')
        retry = window.setTimeout(connect, delay + Math.random() * 250)
        delay = Math.min(delay * 2, 10_000)
      }
    }

    connect()
    return () => {
      stopped = true
      window.clearInterval(heartbeat)
      window.clearTimeout(retry)
      request?.abort()
      if (socket) {
        socket.onmessage = null
        socket.onclose = null
        socket.close()
      }
    }
  }, [acceptSnapshot, matchId, onUnauthorized, path, spectator, watchSocket])

  useEffect(() => {
    if (!remote || socketStatus || opponentId === null) return
    const controller = new AbortController()
    api<{ is_online: boolean }>(
      `/realtime/matches/${matchId}/presence/${opponentId}/`, undefined, controller.signal,
    ).then(({ is_online }) => {
      if (controller.signal.aborted) return
      setPresence((current) => current[opponentId] === undefined
        ? { ...current, [opponentId]: is_online } : current)
    }).catch(() => {
      // The socket and timeout endpoint can still report the next state.
    })
    return () => controller.abort()
  }, [matchId, opponentId, remote, socketStatus])

  async function perform(action: () => Promise<void>) {
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      await action()
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 401) onUnauthorized()
      else if (!(cause instanceof ApiError) || cause.status === 409) {
        try {
          acceptSnapshot(await api<Match>(path))
          setError(cause instanceof ApiError && cause.code && isMessageKey(`error.${cause.code}`)
            ? cause : 'game.refreshed')
        } catch (refreshError) {
          if (refreshError instanceof ApiError && refreshError.status === 401) onUnauthorized()
          else setError(refreshError)
        }
      } else {
        setError(cause)
      }
    } finally {
      setBusy(false)
    }
  }

  if (!match) {
    return error != null ? (
      <section className="space-y-4">
        <p role="alert">{errorMessage(error, t)}</p>
        <div className="flex flex-wrap items-center gap-4">
          <Button onClick={() => { setError(null); setLoadAttempt(loadAttempt + 1) }}>{t('common.retry')}</Button>
          <Link to="/" className="text-accent underline">{t('common.backToLobby')}</Link>
        </div>
      </section>
    ) : <p role="status">{t('game.loading')}</p>
  }

  if (match.status === 'CANCELLED') {
    const expired = match.finish_reason === 'EXPIRED'
    return (
      <section className="space-y-4 rounded-xl border border-border bg-surface p-6 text-center">
        <h1 className="text-2xl font-bold">{t(expired ? 'game.expiredTitle' : 'game.cancelledTitle')}</h1>
        <p>{t(expired ? 'game.expiredBody' : 'game.cancelledBody')}</p>
        <div>
          <Link to="/" className="text-accent underline">{t('common.backToLobby')}</Link>
        </div>
      </section>
    )
  }

  if (match.role === 'SPECTATOR') {
    const playerName = (side: string | null) =>
      side === 'PLAYER_1' ? t('game.player1') : t('game.player2')
    const disconnected = match.disconnected_players
    const pauseMessage = disconnected.length === 2
      ? t('game.bothDisconnected')
      : disconnected.length === 1
        ? t('game.playerDisconnected', { player: playerName(disconnected[0]) })
        : null
    return (
      <section className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="text-2xl font-bold">{t('game.watching', { id: match.id })}</h1>
          <Link to="/" className="text-accent underline">{t('common.backToLobby')}</Link>
        </div>
        {error != null && <p role="alert" className="text-danger-hover">{errorMessage(error, t)}</p>}
        {watchSocket && socketStatus && <p role="status">{t(socketStatus)}</p>}
        <p role="status">
          {match.status === 'FINISHED'
            ? (match.winner
              ? (
                <>
                  <span className="block text-4xl font-extrabold text-green-500">
                    {t('game.playerWon', { player: playerName(match.winner) })}
                  </span>
                  <span className="block text-4xl font-extrabold text-red-500">
                    {t('game.playerLost', {
                      player: playerName(match.winner === 'PLAYER_1' ? 'PLAYER_2' : 'PLAYER_1'),
                    })}
                  </span>
                </>
              )
              : t('game.finished'))
            : pauseMessage ?? t('game.playerToFire', { player: playerName(match.current_turn) })}
          {match.finish_reason === 'TIMEOUT' && ` ${t('game.endedByTimeout')}`}
          {match.finish_reason === 'FORFEIT' && ` ${t('game.endedByForfeit')}`}
        </p>
        <Legend />
        <div className={`grid gap-5 ${boardColumns(match.board_size)}`}>
          <Board title={t('game.player1Fleet')} size={match.board_size} data={match.player1_board}
            showRemaining />
          <Board title={t('game.player2Fleet')} size={match.board_size} data={match.player2_board}
            showRemaining />
        </div>
      </section>
    )
  }

  const state = match
  const size = state.board_size
  const narrowBoardSwitcher = size >= 15
  const showTimeout = remote && state.opponent_id !== null
    && (state.status === 'PLACING_SHIPS' || state.status === 'IN_PROGRESS')
  const opponentOnline = state.opponent_id === null ? undefined : presence[state.opponent_id]
  const paused = showTimeout && state.timeoutDeadline !== null
  const canFire = state.status === 'IN_PROGRESS' && state.current_turn === state.role && !paused
  const availableModes = {
    H: state.line_shot_available,
    V: state.line_shot_available,
    cross: state.cross_shot_available,
    big_boom: state.big_boom_available,
  }
  const shotMode = selectedShot && availableModes[selectedShot] ? selectedShot : null
  function previewShot(center: Cell | undefined) {
    if (!canFire || !shotMode || !center) return undefined
    const offsets = shotMode === 'big_boom'
      ? [-1, 0, 1].flatMap((dr) => [-1, 0, 1].map((dc) => [dr, dc]))
      : shotMode === 'cross'
        ? [[-1, 0], [0, -1], [0, 0], [0, 1], [1, 0]]
        : [-1, 0, 1, 2].map((offset) => [shotMode === 'V' ? offset : 0, shotMode === 'H' ? offset : 0])
    const footprint = offsets.map(([dr, dc]) => ({ row: center.row + dr, col: center.col + dc }))
    if (footprint.every(({ row, col }) => row >= 0 && row < size && col >= 0 && col < size)) {
      const fired = new Set(state.opponent_board.shots.map(({ row, col }) => row * size + col))
      return new Set(footprint.map(({ row, col }) => row * size + col)
        .filter((cell) => !fired.has(cell)))
    }
  }
  const shotPreview = previewShot(shotTarget?.turn === state.turn_number ? shotTarget : undefined)
  const hoverPreview = busy ? undefined : previewShot(hoveredCell)

  function fireAt(row: number, col: number, mode: ShotMode = null) {
    void perform(async () => {
      const next = await api<Match>(path + 'fire/', {
        row, col, turn_number: state.turn_number,
        line_orientation: mode === 'H' || mode === 'V' ? mode : undefined,
        cross_shot: mode === 'cross',
        big_boom: mode === 'big_boom',
      })
      acceptSnapshot(next)
      setShotTarget(undefined)
      setHoveredCell(undefined)
      setSelectedShot(null)
    })
  }
  const won = state.winner === state.role
  const turnText = state.status === 'FINISHED'
    ? (
      <span className={`block text-4xl font-extrabold ${won ? 'text-green-500' : 'text-red-500'}`}>
        {t(won ? 'game.youWon' : 'game.youLost')}
      </span>
    )
    : paused
      ? t('game.paused')
      : busy
      ? t('game.resolving')
      : canFire
        ? t('game.yourTurn')
        : t('game.waitingFire')
  const activeShip = state.fleet_spec.find((ship) => ship.ship_type === selected)
    ?? state.fleet_spec.find((ship) => !draft.some((placed) => placed.ship_type === ship.ship_type))

  const otherShips = draft.filter((ship) => ship.ship_type !== activeShip?.ship_type)

  function placementAt(row: number, col: number) {
    if (!activeShip) return undefined
    const next: Placement = { ...activeShip, start_row: row, start_col: col, orientation }
    const occupied = new Set(otherShips.flatMap((ship) => shipCells(ship, size).map(({ key }) => key)))
    if (shipCells(next, size).some((cell) =>
      cell.row >= size || cell.col >= size || occupied.has(cell.key))) return undefined
    return next
  }

  const selectedPlacement = draft.find((ship) => ship.ship_type === activeShip?.ship_type)
  const hoveredPlacement = state.status === 'PLACING_SHIPS' && !busy && hoveredCell
    ? placementAt(hoveredCell.row, hoveredCell.col) : undefined

  function place(row: number, col: number) {
    if (busy) return
    const next = placementAt(row, col)
    if (!next) {
      setError('game.invalidPlacement')
      return
    }
    setDraft([...otherShips, next])
    setSelected(next.ship_type)
    setError(null)
  }

  async function checkTimeout() {
    try {
      const result = await api<{ code?: 'OPPONENT_ONLINE' | 'GRACE_PERIOD_RUNNING' }>(
        `/realtime/matches/${matchId}/claim-timeout/`, {},
      )
      if (state.opponent_id !== null && result.code === 'OPPONENT_ONLINE') {
        const opponentId = state.opponent_id
        setPresence((current) => ({ ...current, [opponentId]: true }))
      }
    } catch (cause) {
      if (!(cause instanceof ApiError) || cause.code !== 'MATCH_NOT_ACTIVE') throw cause
    }
    acceptSnapshot(await api<Match>(path))
  }

  async function handleForfeit() {
    setConfirmingForfeit(false)
    await perform(async () => {
      acceptSnapshot(await api<Match>(path + 'forfeit/', {}))
    })
  }

  const forfeitControls = confirmingForfeit ? (
    <div className="flex flex-wrap gap-2">
      <Button tone="danger" disabled={busy} onClick={() => void handleForfeit()}>
        {t('game.forfeitConfirm')}
      </Button>
      <Button tone="secondary" disabled={busy} onClick={() => setConfirmingForfeit(false)}>
        {t('common.cancel')}
      </Button>
    </div>
  ) : (
    <Button tone="danger" disabled={busy} onClick={() => setConfirmingForfeit(true)}>
      {t('game.forfeit')}
    </Button>
  )

  return (
    <section className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold">{remote ? t('game.remoteMatch') : t('game.soloMatch')}</h1>
          <p>
            {remote
              ? t('game.room', { id: state.id })
              : t('game.aiLabel', { difficulty: t(`difficulty.${state.difficulty ?? 'easy'}`) })}
          </p>
        </div>
        <Link to="/" className="text-accent underline">{t('common.backToLobby')}</Link>
      </div>

      {error != null && (
        <p role="alert" className="rounded border border-danger p-3 text-danger-hover">
          {errorMessage(error, t)}
        </p>
      )}
      {watchSocket && socketStatus && <p role="status">{t(socketStatus)}</p>}
      {showTimeout && (
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-border bg-surface p-3">
          {state.timeoutDeadline === null && !socketStatus && opponentOnline !== undefined && (
            <p role="status">{opponentOnline ? t('game.opponentConnected') : t('game.opponentDisconnected')}</p>
          )}
          <TimeoutControls
            key={state.timeoutDeadline}
            deadline={state.timeoutDeadline}
            disabled={busy || Boolean(socketStatus)}
            claim={() => void perform(checkTimeout)}
          />
        </div>
      )}
      {state.status === 'WAITING_FOR_OPPONENT' ? (
        <div className="space-y-4 rounded-xl border border-border bg-surface p-4">
          <div className="space-y-2">
            <h2 className="text-lg font-semibold">{t('game.waitingPlayer')}</h2>
            <p>{t('game.shareRoom')} <strong dir="ltr">{state.id}</strong></p>
          </div>
          {state.role === 'PLAYER_1' && (
            <div>
              <Button
                tone="danger"
                disabled={busy}
                onClick={() => void perform(async () => {
                  acceptSnapshot(await api<Match>(path + 'cancel/', {}))
                })}
              >
                {t('game.cancelRoom')}
              </Button>
            </div>
          )}
        </div>
      ) : state.status === 'PLACING_SHIPS' && state.fleet_confirmed ? (
        <div className={`grid items-start gap-5 ${boardColumns(size)}`}>
          <div className="space-y-4">
            <p role="status">{t('game.fleetConfirmed')}</p>
            {forfeitControls}
          </div>
          <Board title={t('game.yourFleet')} size={size} data={state.my_board} />
        </div>
      ) : state.status === 'PLACING_SHIPS' ? (
        <div className={`grid items-start gap-5 ${boardColumns(size)}`}>
          <div className="space-y-4 rounded-xl border border-border bg-surface p-4">
            <h2 className="text-lg font-semibold">{t('game.placeFleet')}</h2>
            <p>{t('game.placeHelp')}</p>
            <div className="flex flex-wrap gap-2">
              {state.fleet_spec.map((ship) => (
                <Button
                  key={ship.ship_type}
                  tone={activeShip?.ship_type === ship.ship_type ? 'primary' : 'secondary'}
                  disabled={busy}
                  aria-pressed={activeShip?.ship_type === ship.ship_type}
                  onClick={() => {
                    setSelected(ship.ship_type)
                    const placed = draft.find((item) => item.ship_type === ship.ship_type)
                    if (placed) setOrientation(placed.orientation)
                  }}
                >
                  {shipName(ship.ship_type)} ({ship.length})
                  {draft.some((placed) => placed.ship_type === ship.ship_type) && ` · ${t('game.placed')}`}
                </Button>
              ))}
            </div>
            <label className="flex items-center gap-3">
              {t('game.orientation')}
              <select
                name="orientation"
                className="rounded border border-border bg-surface2 p-2"
                value={orientation}
                disabled={busy}
                onChange={(event) => setOrientation(event.target.value as Orientation)}
              >
                <option value="H">{t('game.horizontal')}</option>
                <option value="V">{t('game.vertical')}</option>
              </select>
            </label>
            <div className="flex flex-wrap gap-2">
              <Button tone="secondary" disabled={busy} onClick={() => void perform(async () => {
                const { placements } = await api<{ placements: Placement[] }>(path + 'auto-place/', {})
                setDraft(placements)
                setSelected('')
              })}>
                {t('game.autoPlace')}
              </Button>
              <Button
                disabled={busy || paused || draft.length !== state.fleet_spec.length}
                onClick={() => void perform(async () => {
                  acceptSnapshot(await api<Match>(path + 'place-ships/', { placements: draft }))
                })}
              >
                {t('game.confirmFleet')}
              </Button>
              {forfeitControls}
            </div>
            {busy && <p role="status">{t('game.updatingFleet')}</p>}
          </div>
          <Board title={t('game.yourFleet')} size={size} data={{ ships: draft, shots: [] }}
            onCell={activeShip ? place : undefined}
            locked={busy}
            onHover={activeShip && !busy ? setHoveredCell : undefined}
            preview={selectedPlacement && new Set(shipCells(selectedPlacement, size).map(({ key }) => key))}
            hoverPreview={hoveredPlacement && new Set(shipCells(hoveredPlacement, size).map(({ key }) => key))}
          />
        </div>
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p role="status" className="font-semibold">
              {turnText}
              {state.finish_reason === 'TIMEOUT' && ` ${t('game.endedByTimeout')}`}
              {state.finish_reason === 'FORFEIT' && ` ${t('game.endedByForfeit')}`}
            </p>
            {state.status === 'IN_PROGRESS' && forfeitControls}
          </div>
          <Legend />
          {state.status === 'IN_PROGRESS' && Object.values(availableModes).some(Boolean) && (
            <div className="space-y-2">
              <label className="grid w-full max-w-sm gap-2 font-semibold">
                {t('game.shotType')}
                <select
                  name="shot_type"
                  className="rounded border border-border bg-surface2 px-3 py-2"
                  value={shotMode ?? ''}
                  disabled={!canFire || busy}
                  onChange={(event) => {
                    const mode = event.target.value
                    setSelectedShot(
                      mode === 'H' || mode === 'V' || mode === 'cross' || mode === 'big_boom'
                        ? mode : null,
                    )
                    setShotTarget(undefined)
                    setHoveredCell(undefined)
                  }}
                >
                  <option value="">{t('game.singleShot')}</option>
                  {state.line_shot_available && (
                    <optgroup label={t('game.lineShot')}>
                      <option value="H">{t('game.lineHorizontal')}</option>
                      <option value="V">{t('game.lineVertical')}</option>
                    </optgroup>
                  )}
                  {state.cross_shot_available && (
                    <option value="cross">{t('game.crossShotAvailable')}</option>
                  )}
                  {state.big_boom_available && (
                    <option value="big_boom">{t('game.bigBoomAvailable')}</option>
                  )}
                </select>
              </label>
              {shotMode && canFire && (
                <div className="flex flex-wrap items-center gap-2">
                  <p>{t(shotTarget?.turn === state.turn_number && !shotPreview?.size
                    ? 'game.specialShotInvalid' : 'game.specialShotAim')}</p>
                  <Button disabled={busy || !shotPreview?.size} onClick={() => {
                    if (shotTarget && shotPreview?.size) {
                      fireAt(shotTarget.row, shotTarget.col, shotMode)
                    }
                  }}>
                    {t(shotMode === 'big_boom' ? 'game.fireBigBoom'
                      : shotMode === 'cross' ? 'game.fireCross' : 'game.fireLine')}
                  </Button>
                </div>
              )}
            </div>
          )}
          {narrowBoardSwitcher && (
            <Button tone="secondary" className="lg:hidden"
              onClick={() => setOwnFleetFirst((current) => !current)}>
              {t(ownFleetFirst ? 'game.showOpponentFleet' : 'game.showOwnFleet')}
            </Button>
          )}
          <div className={`grid gap-5 ${boardColumns(size)}`}>
            <div>
              <Board title={t('game.yourFleet')} size={size} data={state.my_board} showRemaining />
            </div>
            <div className={narrowBoardSwitcher && ownFleetFirst
              ? undefined
              : (size > 10 ? 'order-first lg:order-none' : 'order-first md:order-none')}>
              <Board
                title={t('game.opponentFleet')}
                size={size}
                data={state.opponent_board}
                locked={busy}
                hideFired={!shotMode}
                showRemaining
                preview={shotPreview}
                hoverPreview={hoverPreview}
                onHover={canFire && shotMode && !busy ? setHoveredCell : undefined}
                onCell={canFire ? (row, col) => {
                  if (shotMode) setShotTarget({ row, col, turn: state.turn_number })
                  else fireAt(row, col)
                } : undefined}
              />
            </div>
          </div>
        </>
      )}
    </section>
  )
}
