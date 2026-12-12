import { nextTick, onScopeDispose, reactive, shallowRef } from 'vue'
import type { PluginPanelChange, PluginPanelContext, PluginPanelValue } from '@auto-mas/host'

export async function blurPanel() {
  const field = document.activeElement
  if (field instanceof HTMLElement && field.closest(".mas-plugin-root[data-plugin-id='okww_adapter']")) {
    field.blur()
    await nextTick()
  }
}

function cloneValue(value: PluginPanelValue): PluginPanelValue {
  return value !== null && typeof value === 'object'
    ? (JSON.parse(JSON.stringify(value)) as PluginPanelValue)
    : value
}

export function usePanelSaves(panel: PluginPanelContext) {
  const drafts = reactive<Record<string, PluginPanelValue>>({})
  const failures = shallowRef(new Map<string, {
    run: () => Promise<unknown>
    message: string
    discard?: () => void
  }>())
  const pending = new Set<Promise<unknown>>()
  const tails = new Map<string, Promise<unknown>>()
  const revisions = new Map<string, symbol>()
  const rollback = new Map<string, PluginPanelChange[]>()

  function track<T>(promise: Promise<T>): Promise<T> {
    pending.add(promise)
    const remove = () => pending.delete(promise)
    void promise.then(remove, remove)
    return promise
  }

  function submit(
    key: string,
    run: (isCurrent: () => boolean) => Promise<unknown>,
    onSaved?: () => void,
    onDiscard?: () => void,
  ) {
    const revision = Symbol()
    revisions.set(key, revision)
    const isCurrent = () => revisions.get(key) === revision
    const previous = (tails.get(key) ?? Promise.resolve()).catch(() => {})
    const save = previous.then(async () => {
      try {
        if (!isCurrent()) return false
        await run(isCurrent)
        if (isCurrent()) {
          rollback.delete(key)
          const next = new Map(failures.value)
          next.delete(key)
          failures.value = next
          onSaved?.()
        }
        return true
      } catch (error) {
        if (isCurrent()) {
          failures.value = new Map(failures.value).set(key, {
            run: () => submit(key, run, onSaved, onDiscard),
            message: error instanceof Error ? error.message : String(error),
            discard: onDiscard,
          })
        }
        return false
      } finally {
        if (tails.get(key) === save) tails.delete(key)
      }
    })
    tails.set(key, save)
    return track(save)
  }

  function submitConfig(
    key: string,
    changes: () => PluginPanelChange[] | Promise<PluginPanelChange[]>,
    onSaved?: () => void,
    onDiscard?: () => void,
  ) {
    return submit(key, async isCurrent => {
      const next = await changes()
      if (!isCurrent()) return
      if (!rollback.has(key)) {
        rollback.set(key, next.map(({ group, field }) => ({
          group, field, value: cloneValue(panel.values.value[group]?.[field] ?? null),
        })))
      }
      const result = await panel.saveConfig(next)
      if (!result.ok) throw new Error(result.message || panel.t('panel.saveFailed'))
      // A later save for this key may still fail. In that case restore this committed value.
      rollback.set(key, next.map(({ group, field }) => ({
        group, field, value: cloneValue(panel.values.value[group]?.[field] ?? null),
      })))
    }, onSaved, onDiscard)
  }

  async function idle(signal?: AbortSignal) {
    while (pending.size && !signal?.aborted) {
      const current = Promise.allSettled(pending)
      if (!signal) {
        await current
        continue
      }
      let abort!: () => void
      const aborted = new Promise<void>(resolve => { abort = resolve })
      signal.addEventListener('abort', abort, { once: true })
      try {
        await Promise.race([current, aborted])
      } finally {
        signal.removeEventListener('abort', abort)
      }
    }
  }

  const unregister = panel.registerBeforeLeave?.(async context => {
    await blurPanel()
    await idle(context.signal)
    if (context.signal.aborted) return false
    if (!failures.value.size) return true
    const { confirmed } = await context.confirm({
      message: panel.t('panel.discardConfirm'),
      danger: true,
    })
    if (!confirmed || context.signal.aborted) return false
    if (!panel.locked.value && !panel.busy.value && !await discard()) return false
    return !context.signal.aborted
  })
  if (unregister) onScopeDispose(unregister)

  async function discard(key?: string) {
    if (key !== undefined && tails.has(key)) return false
    const candidates = [...failures.value]
      .filter(([k]) => (key === undefined || key === k) && !tails.has(k))
      .map(([k, failure]) => ({ key: k, revision: revisions.get(k), failure }))
    const changes = candidates.flatMap(({ key }) => rollback.get(key) ?? [])
    if (changes.length) {
      // A failed host commit leaves its changes in the editor draft.
      const result = await panel.saveConfig(changes, 'draft')
      if (!result.ok) {
        panel.notify('error', result.message || panel.t('panel.saveFailed'))
        return false
      }
    }
    const next = new Map(failures.value)
    for (const { key: k, revision, failure } of candidates) {
      if (revisions.get(k) !== revision || next.get(k) !== failure) continue
      failure.discard?.()
      next.delete(k)
      delete drafts[k]
      rollback.delete(k)
    }
    failures.value = next
    return true
  }

  function value(group: string, field: string) {
    void panel.configRevision.value
    const key = group + '.' + field
    return key in drafts ? drafts[key] : panel.values.value[group]?.[field]
  }

  function stage(group: string, field: string, value: PluginPanelValue) {
    drafts[group + '.' + field] = value
  }

  async function save(group: string, field: string, ...input: [PluginPanelValue] | []) {
    const key = group + '.' + field
    if (input.length) stage(group, field, input[0])
    if (!(key in drafts)) return true
    const value = drafts[key]
    return submitConfig(key, () => [{ group, field, value }], () => {
      if (drafts[key] === value) delete drafts[key]
    })
  }

  return { value, stage, save, track, submit, submitConfig, idle, failures, discard }
}

export type PanelSaves = ReturnType<typeof usePanelSaves>

