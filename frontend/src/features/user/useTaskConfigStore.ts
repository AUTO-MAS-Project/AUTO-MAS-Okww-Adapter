import { reactive, ref, type Ref } from 'vue'
import type { NativeConfig, PanelKind, Values } from '../../shared/nativeConfig'
import type { PanelSaves } from '../../shared/panelLeave'

export function useTaskConfigStore(
  activeTab: Ref<PanelKind | 'arguments'>,
  saves: PanelSaves,
  fetchPanel: (kind: PanelKind) => Promise<NativeConfig>,
  savePut: (kind: PanelKind, name: string, value: unknown) => Promise<unknown>,
) {
  const panels = reactive<Partial<Record<PanelKind, NativeConfig>>>({})
  const drafts = reactive<Partial<Record<PanelKind, Values>>>({})
  const loading = ref(false)
  const loadError = ref('')
  const writeEpoch: Partial<Record<PanelKind, number>> = {}
  let generation = 0

  async function load(kind: PanelKind | 'arguments') {
    const current = ++generation
    loadError.value = ''
    loading.value = kind !== 'arguments'
    if (kind === 'arguments') return
    const epoch = writeEpoch[kind] ?? 0
    const isFresh = () => current === generation && epoch === (writeEpoch[kind] ?? 0)
    try {
      const data = await fetchPanel(kind)
      if (isFresh()) panels[kind] = data
    } catch (error) {
      if (isFresh()) loadError.value = String(error)
    } finally {
      if (current === generation) loading.value = false
    }
  }

  function change(kind: PanelKind, name: string, value: unknown, isForced: () => boolean) {
    drafts[kind] ??= {}
    const draft = drafts[kind]!
    draft[name] = value
    const refresh = () => {
      delete draft[name]
      if (activeTab.value === kind) void load(kind)
    }
    return saves.submit(`task:${kind}:${name}`, async () => {
      if (isForced()) return
      await savePut(kind, name, value)
      // Commit locally before removing the draft, even if another edit is queued.
      writeEpoch[kind] = (writeEpoch[kind] ?? 0) + 1
      const cached = panels[kind]
      if (cached) cached.values[name] = value
    }, refresh, refresh)
  }

  function clearNonFailedDrafts() {
    for (const kind of Object.keys(drafts) as PanelKind[]) {
      const draft = drafts[kind]!
      for (const name of Object.keys(draft)) {
        if (!saves.failures.value.has(`task:${kind}:${name}`)) delete draft[name]
      }
    }
  }

  return { panels, drafts, loading, loadError, load, change, clearNonFailedDrafts }
}
