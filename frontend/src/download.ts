import { ApiError } from './api.ts'

const ERROR_CODE = /^[A-Z][A-Z0-9_]*$/
const DOWNLOAD_TIMEOUT_MS = 10_000

export async function downloadFile(path: string, filename: string): Promise<void> {
  const controller = new AbortController()
  const timeout = window.setTimeout(() => controller.abort(), DOWNLOAD_TIMEOUT_MS)
  let response: Response
  try {
    response = await fetch('/api' + path, {
      credentials: 'same-origin',
      headers: { 'X-Quiet-Errors': '1' },
      signal: controller.signal,
    })
  } catch (cause) {
    if (controller.signal.aborted) {
      throw new ApiError(503, 'Service unavailable.', 'SERVICE_UNAVAILABLE')
    }
    throw cause
  } finally {
    window.clearTimeout(timeout)
  }
  const status = Number(response.headers.get('X-Error-Status') || response.status)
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
  const url = URL.createObjectURL(await response.blob())
  try {
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    document.body.appendChild(link)
    link.click()
    link.remove()
  } finally {
    URL.revokeObjectURL(url)
  }
}
