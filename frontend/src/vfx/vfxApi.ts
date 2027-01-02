import type { VfxCatalogItem, VfxPackage, VfxTag } from './types'
import { locale, t } from '../i18n'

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
  stateWarning?: string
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
      'X-NahidaGIAStudio-Lang': locale,
      'Content-Type': 'application/json',
      ...(init?.headers || {}),
    },
  })
  const data = await res.json().catch(() => null)
  if (!res.ok) throw new Error(data?.error || t(`请求失败 (${res.status})`, `Request failed (${res.status})`))
  if (!data || typeof data !== 'object' || Array.isArray(data))
    throw new Error(t('特效服务返回的数据无效，请重试', 'Invalid response from VFX service. Please retry.'))
  if (data.ok === false) throw new Error(data.error || t('特效服务处理失败，请重试', 'VFX service error. Please retry.'))
  return data as T
}

function matchesQueueItem(saved: VfxQueueItem, draft: VfxQueueItem) {
  return saved?.uid === draft.uid && saved.id === Number(draft.id) && saved.effectName === draft.effectName &&
    (['position', 'rotation', 'scale'] as const).every(key =>
      Array.isArray(saved[key]) && saved[key].length === 3 && saved[key].every((v, i) => v === draft[key][i]),
    )
}

export const vfxApi = {
  boot: () => req<VfxBootData>('/api/vfx/boot'),
  catalog: async (params: {
    q?: string
    tags?: number[]
    tagMode?: 'all' | 'any'
    group?: string
    loop?: 'all' | 'loop' | 'once'
    readyOnly?: boolean
    favOnly?: boolean
    recentOnly?: boolean
    maxLoadCost?: number | null
    sort?: string
    offset?: number
    limit?: number
  }, signal?: AbortSignal) => {
    const qs = new URLSearchParams()
    if (params.q) qs.set('q', params.q)
    if (params.tags?.length) qs.set('tags', params.tags.join(','))
    if (params.tagMode && params.tagMode !== 'all') qs.set('tagMode', params.tagMode)
    if (params.group) qs.set('group', params.group)
    if (params.loop && params.loop !== 'all') qs.set('loop', params.loop)
    if (params.readyOnly) qs.set('readyOnly', 'true')
    if (params.favOnly) qs.set('favOnly', 'true')
    if (params.recentOnly) qs.set('recentOnly', 'true')
    if (params.maxLoadCost != null && params.maxLoadCost > 0) qs.set('maxLoadCost', String(params.maxLoadCost))
    if (params.sort) qs.set('sort', params.sort)
    if (params.offset) qs.set('offset', String(params.offset))
    if (params.limit) qs.set('limit', String(params.limit))
    const page = await req<VfxCatalogPage>(`/api/vfx/catalog?${qs.toString()}`, { signal })
    if (!Array.isArray(page.items) || !Number.isSafeInteger(page.total) || page.total < 0 ||
        (page.offset ?? 0) !== (params.offset ?? 0) || page.items.some(item => !item?.effectName)) {
      throw new Error(t('特效列表数据不完整，请重试', 'Incomplete VFX catalog response. Please retry.'))
    }
    return page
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
  setFavorite: async (effectName: string, favorite: boolean) => {
    const res = await req<{ ok: boolean; favorites: string[] }>('/api/vfx/favorite', {
      method: 'POST',
      body: JSON.stringify({ effectName, favorite }),
    })
    if (res.ok !== true || !Array.isArray(res.favorites) || res.favorites.includes(effectName) !== favorite) {
      throw new Error(t('未能确认收藏状态，请重试', 'Failed to confirm favorite state. Please retry.'))
    }
    return res
  },
  pushRecent: (effectName: string) =>
    req<{ ok: boolean; recent: string[] }>('/api/vfx/recent', {
      method: 'POST',
      body: JSON.stringify({ effectName }),
    }),
  saveQueue: async (items: VfxQueueItem[]) => {
    const res = await req<{ ok: boolean; queue: VfxQueueItem[] }>('/api/vfx/queue', {
      method: 'POST',
      body: JSON.stringify({ items }),
    })
    if (res.ok !== true || !Array.isArray(res.queue) || res.queue.length !== items.length ||
        !res.queue.every((row, index) => matchesQueueItem(row, items[index]))) {
      throw new Error(t('未能确认队列已完整保存，请重试', 'Failed to confirm queue save. Please retry.'))
    }
    return res
  },
  exportGia: (payload: { items: VfxQueueItem[]; packageName: string; showMarker: boolean }) =>
    req<GiaExportResult>('/api/gia/export', { method: 'POST', body: JSON.stringify(payload) }),
  calibrateGia: (effectId: number, fileBase64: string) =>
    req<{ ok: boolean; giaStatus: GiaStatus }>('/api/gia/calibrate', {
      method: 'POST',
      body: JSON.stringify({ effectId, fileBase64 }),
    }),
  sendToScene: (payload: { items: VfxQueueItem[]; showMarker?: boolean; layer?: string; sceneId?: string }) =>
    req<{ ok: boolean; addedCount: number; sceneId: string; revision: number }>('/api/vfx/send-to-scene', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
}
