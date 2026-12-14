import type { PluginPanelContext } from '@auto-mas/host'

export function actionHint(panel: PluginPanelContext, field: string) {
  return panel.groups.value.find(group => group.name === 'action')?.hints.find(hint => hint.field === field)
}

export function canRunAction(panel: PluginPanelContext, field: string) {
  const hint = actionHint(panel, field)
  return Boolean(hint && hint.editable === true && (hint.state === undefined || hint.state === 'idle'))
}
