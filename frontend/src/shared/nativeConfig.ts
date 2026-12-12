import type { PluginPanelContext } from '@auto-mas/host'

export const panelLabels = {
  daily: 'core.edit.okwwDailyTab',
  echo: 'core.edit.okwwEchoConfigTitle',
  nightmare: 'core.edit.okwwPanelNightmare',
  combat: 'core.edit.okwwPanelCombat',
  character: 'core.edit.okwwPanelCharacter',
  monthly: 'core.edit.okwwPanelMonthly',
} as const

export type PanelKind = keyof typeof panelLabels
export type Values = Record<string, unknown>

export interface NativeConfigField {
  name: string
  disabled?: boolean
  type: 'bool' | 'number' | 'string' | 'select' | 'multi_selection' | 'json'
  minimum?: number | null
  maximum?: number | null
  integer?: boolean
  options?: string[]
  parent?: string | null
  choices?: string[]
}

export interface NativeConfig {
  values: Values
  fields: NativeConfigField[]
  labels: Record<string, string>
}

export interface PlanConfig extends NativeConfig {
  kind: PanelKind
  filename: string
}

export function localeQuery(panel: PluginPanelContext) {
  const language = panel.locale.value.split(/[-_]/)[0]
  return language === 'en' ? 'en_US' : language === 'ja' ? 'ja_JP' : 'zh_CN'
}

export function userPath(panel: PluginPanelContext) {
  return `/editor/user/${panel.target.scriptId}/${panel.target.userId}`
}

export async function request<T>(panel: PluginPanelContext, method: string, path: string, body?: unknown) {
  const result = await panel.request<T>(method, path, body)
  if (!result.ok) {
    const detail = result.data?.detail
    throw new Error((typeof detail === 'string' && detail) || result.data?.message || panel.t('panel.core.apiErrors.requestFailed'))
  }
  return result.data
}

export function translator(panel: PluginPanelContext) {
  return (key: string, params?: Record<string, unknown>, fallback?: string) => {
    const panelKey = key.startsWith('panel.') ? key : 'panel.' + key
    const value = panel.t(panelKey, params)
    return value === panelKey && fallback !== undefined ? fallback : value
  }
}

export function nativeLabel(t: ReturnType<typeof translator>, labels: Record<string, string>, name: string, option = false) {
  return labels[name] || t(`core.edit.${option ? 'okwwEchoOption' : 'okwwEcho'}.${name}`, undefined, name)
}
