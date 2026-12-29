import type { VfxCatalogItem, VfxPackage, VfxTag } from './types'

export interface VfxQueueItem {
  uid: string
  effectName: string
  id: number
  name: string
  position: [number, number, number]
  rotation: [number, number, number]
  scale: [number, number, number]
}

export interface GiaStatus {
  calibrated: boolean
  mode?: string
  hint?: string
  componentField?: number
  componentKind?: number
  sampleEffectId?: number
  calibratedAt?: string
}

export interface VfxBootData {
  tool: string
  displayName: string
  version: string
  gameVersion: string
  stats: {
    totalEffects: number
    readyEffects: number
    thumbsCount: number
    texturesCount: number
    meshesCount: number
    libraryRoot: string
    available: boolean
  }
  tags: VfxTag[]
  sourceGroups: { name: string; count: number }[]
  favorites: string[]
  recent: string[]
  queue: VfxQueueItem[]
  giaStatus: GiaStatus
}

export interface VfxCatalogPage {
  total: number
  offset: number
  limit: number
  items: (VfxCatalogItem & { favorite?: boolean })[]
}

export interface GiaExportResult {
  ok: boolean
  giaFile: string
  zipFile: string
  giaUrl: string
  zipUrl: string
  fileSize: number
  sha256: string
  count: number
  nativeEffectComponentInjected: boolean
  entityCount: number
}

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    ...init,
    headers: {
      'X-NahidaGIAStudio': '1',
      'Content-Type': 'application/json',
      ...(init?.headers || {}),
    },
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(data.error || `请求失败 (${res.status})`)
  return data as T
}

export const vfxApi = {
  boot: () => req<VfxBootData>('/api/vfx/boot'),
  catalog: (params: {
    q?: string
    tags?: number[]
    group?: string
    loop?: 'all' | 'loop' | 'once'
    readyOnly?: boolean
    favOnly?: boolean
    sort?: string
    offset?: number
    limit?: number
  }, signal?: AbortSignal) => {
    const qs = new URLSearchParams()
    if (params.q) qs.set('q', params.q)
    if (params.tags?.length) qs.set('tags', params.tags.join(','))
    if (params.group) qs.set('group', params.group)
    if (params.loop && params.loop !== 'all') qs.set('loop', params.loop)
    if (params.readyOnly) qs.set('readyOnly', 'true')
    if (params.favOnly) qs.set('favOnly', 'true')
    if (params.sort) qs.set('sort', params.sort)
    if (params.offset) qs.set('offset', String(params.offset))
    if (params.limit) qs.set('limit', String(params.limit))
    return req<VfxCatalogPage>(`/api/vfx/catalog?${qs.toString()}`, { signal })
  },
  effect: (effectName: string, signal?: AbortSignal) =>
    req<{ meta: VfxCatalogItem; package: VfxPackage }>(`/api/vfx/effect/${encodeURIComponent(effectName)}`, { signal }),
  reload: (effectName?: string) =>
    req<Pick<VfxBootData, 'stats' | 'sourceGroups' | 'gameVersion' | 'tags'> & {
      ok: boolean; selected: VfxCatalogItem | null
    }>('/api/vfx/reload', {
      method: 'POST',
      body: JSON.stringify({ effectName }),
    }),
  setFavorite: (effectName: string, favorite: boolean) =>
    req<{ ok: boolean; favorites: string[] }>('/api/vfx/favorite', {
      method: 'POST',
      body: JSON.stringify({ effectName, favorite }),
    }),
  pushRecent: (effectName: string) =>
    req<{ ok: boolean; recent: string[] }>('/api/vfx/recent', {
      method: 'POST',
      body: JSON.stringify({ effectName }),
    }),
  saveQueue: (items: VfxQueueItem[]) =>
    req<{ ok: boolean; queue: VfxQueueItem[] }>('/api/vfx/queue', {
      method: 'POST',
      body: JSON.stringify({ items }),
    }),
  exportGia: (payload: { items: VfxQueueItem[]; packageName: string; showMarker: boolean }) =>
    req<GiaExportResult>('/api/gia/export', { method: 'POST', body: JSON.stringify(payload) }),
  calibrateGia: (effectId: number, fileBase64: string) =>
    req<{ ok: boolean; giaStatus: GiaStatus }>('/api/gia/calibrate', {
      method: 'POST',
      body: JSON.stringify({ effectId, fileBase64 }),
    }),
}
