export type Locale = 'zh' | 'en'

function normalizeTag(tag: string | null | undefined): Locale | null {
  const clean = (tag || '').trim()
  if (!clean) return null
  return /^zh(?:[-_]|$)/i.test(clean) ? 'zh' : 'en'
}

export function detectLocale(): Locale {
  if (typeof window !== 'undefined') {
    try {
      const param = new URLSearchParams(window.location.search).get('lang')
      const fromParam = normalizeTag(param)
      if (fromParam) return fromParam
    } catch {
      // Ignore malformed URL search strings.
    }
  }
  if (typeof navigator !== 'undefined') {
    const primary = navigator.languages?.find((l) => Boolean(l?.trim())) || navigator.language
    const fromNav = normalizeTag(primary)
    if (fromNav) return fromNav
  }
  return 'en'
}

export const locale: Locale = detectLocale()
export const isZh = locale === 'zh'
export const isEn = locale === 'en'
export const htmlLang = isZh ? 'zh-CN' : 'en'
export const dateLocale = isZh ? 'zh-CN' : 'en-US'

export function t(zh: string, en: string): string {
  return isZh ? zh : en
}

export function initDocumentLocale(zhTitle: string, enTitle: string) {
  if (typeof document === 'undefined') return
  document.documentElement.lang = htmlLang
  document.title = t(zhTitle, enTitle)
}

const LAYER_EN: Record<string, string> = {
  建筑: 'Buildings',
  自然: 'Nature',
  场景: 'Scene',
  生成资产: 'Generated',
  基元: 'Primitives',
  特效: 'VFX',
}

const CATEGORY_EN: Record<string, string> = {
  建筑装饰: 'Architectural Decor',
  建筑构件: 'Building Parts',
  自然景观: 'Nature & Terrain',
  交互机关: 'Interactive Gadgets',
  几何体: 'Primitives',
  生物模型: 'Creatures',
  地块: 'Terrain Tiles',
  原始补充: 'Supplemental',
  挑战装置: 'Challenge Devices',
  我的组合: 'My Groups',
}

const STYLE_EN: Record<string, string> = {
  蒙德: 'Mondstadt',
  璃月: 'Liyue',
  稻妻: 'Inazuma',
  须弥: 'Sumeru',
  枫丹: 'Fontaine',
  纳塔: 'Natlan',
  挪德卡莱: 'Nod-Krai',
  至冬: 'Snezhnaya',
  工业: 'Industrial',
  垃圾场工业: 'Scrapyard Industrial',
  宠物乐园: 'Pet Park',
  边海灯塔: 'Coastal Lighthouse',
  那夏镇: 'Nasha Town',
}

const TAG_EN: Record<string, string> = {
  ...STYLE_EN,
  建筑: 'Buildings',
  植被: 'Foliage',
  岩石: 'Rocks',
  道路: 'Roads',
  机关: 'Gadgets',
  地块: 'Terrain',
  生物: 'Creatures',
  基元: 'Primitives',
  组合: 'Group',
}

const PRIMITIVE_EN: Record<string, string> = {
  长方体: 'Box',
  球体: 'Sphere',
  平面: 'Plane',
  三棱柱: 'Triangular Prism',
  五棱柱: 'Pentagonal Prism',
  三棱锥: 'Triangular Pyramid',
  五棱锥: 'Pentagonal Pyramid',
  圆柱: 'Cylinder',
  圆锥: 'Cone',
  线框长方体: 'Wireframe Box',
  线框圆柱: 'Wireframe Cylinder',
}

const VFX_GROUP_EN: Record<string, string> = {
  其他特效: 'Other Effects',
  奇域通用: 'Miliastra General',
  元素反应: 'Elemental Reactions',
  角色技能: 'Character Skills',
  怪物技能: 'Enemy Skills',
  场景环境: 'Environment',
  机关交互: 'Gadgets & Triggers',
  界面提示: 'UI & Indicators',
}

const LAYER_ZH_FROM_EN: Record<string, string> = Object.fromEntries(
  Object.entries(LAYER_EN).map(([zh, en]) => [en.toLowerCase(), zh]),
)

export function displayLayer(layer: string): string {
  return isZh ? layer : LAYER_EN[layer] || layer
}

export function canonicalLayer(layer: string): string {
  const clean = layer.trim()
  if (!clean) return '场景'
  return isZh ? clean : LAYER_ZH_FROM_EN[clean.toLowerCase()] || clean
}

export function displayCategory(category: string): string {
  return isZh ? category : CATEGORY_EN[category] || category
}

export function displayStyle(style: string): string {
  return isZh ? style : STYLE_EN[style] || style
}

export function displayTag(tag: string): string {
  return isZh ? tag : TAG_EN[tag] || CATEGORY_EN[tag] || tag
}

export function displayPrimitiveName(name: string): string {
  return isZh ? name : PRIMITIVE_EN[name] || name
}

export function displayVfxGroup(group: string): string {
  return isZh ? group : VFX_GROUP_EN[group] || group
}

export function englishSearchKeywords(category: string, tags: string[], name: string): string {
  const parts: string[] = []
  if (CATEGORY_EN[category]) parts.push(CATEGORY_EN[category])
  if (PRIMITIVE_EN[name]) parts.push(PRIMITIVE_EN[name])
  for (const tag of tags) {
    if (TAG_EN[tag]) parts.push(TAG_EN[tag])
  }
  return parts.join(' ').toLowerCase()
}
