import type { PluginPanelContext } from '@auto-mas/host'
import type { PanelSaves } from '../../shared/panelLeave'

type StartupArguments = { custom: boolean; arguments: string }
const key = 'startup-arguments'

export function useStartupArguments(
  panel: PluginPanelContext,
  saves: PanelSaves,
  validate: (snapshot: StartupArguments) => Promise<unknown>,
) {
  const drafts = saves.draftsFor<StartupArguments>('arguments')

  function save() {
    const snapshot = drafts.startup
    if (!snapshot || panel.locked.value || panel.busy.value) return
    return saves.submitConfig(key, async () => {
      if (snapshot.custom) await validate(snapshot)
      return [
        { group: 'Task', field: 'IfCustomArguments', value: snapshot.custom },
        { group: 'Task', field: 'CustomArguments', value: snapshot.arguments },
      ]
    }, () => {
      if (drafts.startup === snapshot) delete drafts.startup
    }, () => { delete drafts.startup })
  }

  function stageArguments(value: string) {
    if (
      !saves.isPending(key)
      && panel.values.value.Task?.IfCustomArguments === true
      && String(panel.values.value.Task?.CustomArguments ?? '') === value
    ) {
      delete drafts.startup
    } else {
      drafts.startup = { custom: true, arguments: value }
    }
  }

  return { drafts, stageArguments, save }
}
