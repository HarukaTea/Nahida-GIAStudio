import type { ExportBlockedItem } from '../types'
import { locale, t } from '../i18n'
interface ApiErrorData {
  error?: string
  conflict?: boolean
  blocked?: ExportBlockedItem[]
}
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly data: ApiErrorData,
  ) {
    super(data.error || t('请求失败', 'Request failed'))
    this.name = 'ApiError'
  }
}
let keepaliveBytes = 0
export async function api<T>(path: string, data?: unknown, leaving = false): Promise<T> {
  const headers: Record<string, string> = { 'X-NahidaGIAStudio': '1', 'X-NahidaGIAStudio-Lang': locale }
  const options: RequestInit = { headers }
  let reserved = 0
  if (data !== undefined) {
    headers['Content-Type'] = 'application/json'
    options.method = 'POST'
    options.body = JSON.stringify(data)
    if (leaving) {
      const size = new Blob([options.body]).size
      if (keepaliveBytes + size <= 64 * 1024) {
        reserved = size
        keepaliveBytes += size
        options.keepalive = true
      }
    }
  }
  try {
    const response = await fetch(path, options)
    const value: unknown = await response.json()
    if (!response.ok) throw new ApiError(response.status, value as ApiErrorData)
    return value as T
  } finally {
    keepaliveBytes -= reserved
  }
}
export const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error))
export function download(data: BlobPart, name: string, type = 'application/json') {
  const url = URL.createObjectURL(new Blob([data], { type })),
    a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 5000)
}
export const safeName = (name: string) => name.replace(/[<>:"/\\|?*]/g, '_').slice(0, 80) || 'NahidaGIAStudio'
