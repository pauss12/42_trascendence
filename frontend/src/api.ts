import { isMessageKey } from './i18n/context.ts'
import type { Translate } from './i18n/context.ts'

export class ApiError extends Error {
  readonly status: number
  readonly code?: string

  constructor(status: number, message: string, code?: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

const ERROR_CODE = /^[A-Z][A-Z0-9_]*$/
let cachedCsrfToken: string | null = null
let csrfInFlight: Promise<string> | null = null

function readCsrfCookie(): string | null {
  if (typeof document === 'undefined') return null
  const entry = document.cookie.split('; ').find((item) => item.startsWith('csrftoken='))
  if (!entry) return null
  const value = entry.slice('csrftoken='.length)
  return value ? decodeURIComponent(value) : null
}

async function fetchCsrfToken(): Promise<string> {
  if (csrfInFlight) return csrfInFlight
  csrfInFlight = (async () => {
    const { token } = await api<{ token: string }>('/auth/csrf/')
    const resolved = readCsrfCookie() ?? token
    cachedCsrfToken = resolved || null
    return resolved
  })()
  try {
    return await csrfInFlight
  } finally {
    csrfInFlight = null
  }
}

async function getCsrfToken(forceRefresh = false): Promise<string> {
  if (!forceRefresh) {
    const cookieToken = readCsrfCookie()
    if (cookieToken) {
      cachedCsrfToken = cookieToken
      return cookieToken
    }
    if (cachedCsrfToken) return cachedCsrfToken
  } else {
    cachedCsrfToken = null
  }
  return fetchCsrfToken()
}

async function sendRequest(
  path: string,
  body?: unknown,
  signal?: AbortSignal,
  csrfToken?: string,
): Promise<Response> {
  const headers = new Headers({ 'X-Quiet-Errors': '1' })
  if (body !== undefined) {
    if (csrfToken) headers.set('X-CSRFToken', csrfToken)
    headers.set('Content-Type', 'application/json')
  }
  return fetch('/api' + path, {
    method: body === undefined ? 'GET' : 'POST',
    body: body === undefined ? undefined : JSON.stringify(body),
    credentials: 'same-origin',
    headers,
    signal,
  })
}

export async function api<T>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const needsCsrf = body !== undefined
  const csrfToken = needsCsrf ? await getCsrfToken() : undefined
  let response = await sendRequest(path, body, signal, csrfToken)
  let status = Number(response.headers.get('X-Error-Status') || response.status)
  if (status === 403 && needsCsrf) {
    const refreshed = await getCsrfToken(true)
    response = await sendRequest(path, body, signal, refreshed)
    status = Number(response.headers.get('X-Error-Status') || response.status)
  }
  if (status >= 400) {
    const data = await response.json().catch(() => null)
    const detail = data?.message ?? data?.detail
    const code = typeof data?.code === 'string' ? data.code
      : typeof data?.detail === 'string' && ERROR_CODE.test(data.detail) ? data.detail
        : undefined
    throw new ApiError(
      status,
      typeof detail === 'string' ? detail : `Request failed (${status}).`,
      code,
    )
  }
  return status === 204 ? (undefined as T) : (response.json() as Promise<T>)
}

const statusFallback: Record<number, string> = {
  401: 'UNAUTHORIZED',
  403: 'FORBIDDEN',
  404: 'NOT_FOUND',
  422: 'INVALID_INPUT',
  429: 'TOO_MANY_REQUESTS',
  503: 'SERVICE_UNAVAILABLE',
}

// Server text is never shown directly so every message follows the selected language.
// A message key string can also be passed to show a client-side message.
export function errorMessage(cause: unknown, t: Translate) {
  if (typeof cause === 'string' && isMessageKey(cause)) return t(cause)
  if (cause instanceof ApiError) {
    for (const code of [cause.code, statusFallback[cause.status]]) {
      const key = `error.${code}`
      if (code && isMessageKey(key)) return t(key)
    }
    return t('error.status', { status: cause.status })
  }
  if (cause instanceof TypeError) return t('error.network')
  return t('error.generic')
}
