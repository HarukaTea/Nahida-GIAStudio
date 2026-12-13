export type ShadingMode = 'wireframe' | 'solid' | 'material' | 'rendered' | 'toon'
export type AtmosphereMode = 'studio' | 'daylight' | 'sunset' | 'night'
export type LookDevPreset = 'studio' | 'bright' | 'contrast'
export interface ShadingOptions {
  mode: ShadingMode
  previous: ShadingMode
  xray: boolean
  color: 'studio' | 'object'
  cavity: boolean
  lookdev: LookDevPreset
  shadows: boolean
  outline: boolean
}
