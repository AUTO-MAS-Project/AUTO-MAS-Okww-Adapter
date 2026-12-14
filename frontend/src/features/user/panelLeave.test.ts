import assert from 'node:assert/strict'
import test, { type TestContext } from 'node:test'
import { effectScope, ref } from 'vue'
import type { PluginPanelChange, PluginPanelContext, PluginPanelFields, PluginPanelLeaveGuard } from '@auto-mas/host'
import { usePanelSaves } from '../../shared/panelLeave.ts'
import { useStartupArguments } from './useStartupArguments.ts'
import { useTaskConfigStore } from './useTaskConfigStore.ts'

// Header navigation starts outside the plugin, with no field left to blur.
Object.assign(globalThis, { document: { activeElement: null }, HTMLElement: class {} })

function setup(t: TestContext) {
  const locked = ref(false)
  const busy = ref(false)
  const notify = t.mock.fn()
  const confirm = t.mock.fn(async () => ({ confirmed: true }))
  let guard: PluginPanelLeaveGuard
  const scope = effectScope()
  t.after(() => scope.stop())
  const saves = scope.run(() => usePanelSaves({
    locked, busy, notify,
    values: ref({ Info: { Name: 'old' } }),
    configRevision: ref(0),
    t: (key: string) => key,
    registerBeforeLeave(fn: PluginPanelLeaveGuard) {
      guard = fn
      return () => {}
    },
  } as unknown as PluginPanelContext))!
  const leave = () => guard({ signal: new AbortController().signal, confirm })
  return { locked, busy, notify, confirm, saves, leave }
}

test('header leave preserves a checkbox rejected by the task lock until retry succeeds', async t => {
  const { locked, saves, leave, confirm, notify } = setup(t)
  const values = { items: ['A'] }
  const put = t.mock.fn(async (_kind, _name, items) => {
    if (locked.value) throw new Error('409 Conflict')
    values.items = items
  })
  const store = useTaskConfigStore(ref('daily'), saves, async () => ({ fields: [], labels: {}, values }), put)
  const saving = store.change('daily', 'items', ['A', 'B'], () => false)
  locked.value = true
  assert.equal(await saving, false)
  const key = 'task:daily:items'
  const failure = saves.failures.value.get(key)!
  assert.equal(failure.message, '409 Conflict')
  assert.equal(await leave(), false)
  assert.equal(confirm.mock.callCount(), 0)
  assert.deepEqual(notify.mock.calls[0].arguments, ['warning', 'panel.unsavedLocked'])
  assert.equal(saves.failures.value.get(key), failure)
  assert.deepEqual(store.drafts.daily?.items, ['A', 'B'])
  assert.deepEqual(values.items, ['A'])

  locked.value = false
  assert.equal(await failure.run(), true)
  assert.equal(put.mock.callCount(), 2)
  assert.deepEqual(values.items, ['A', 'B'])
  assert.deepEqual(store.drafts.daily, {})
  assert.equal(saves.failures.value.size, 0)
  assert.equal(await leave(), true)
  assert.equal(confirm.mock.callCount(), 0)
})

test('unsubmitted startup arguments survive lock and cancellation until confirmed discard', async t => {
  const { locked, saves, leave, confirm } = setup(t)
  const drafts = saves.draftsFor<{ custom: boolean; arguments: string }>('arguments')
  drafts.startup = { custom: true, arguments: '--custom' }
  locked.value = true
  assert.equal(await leave(), false)
  assert.equal(confirm.mock.callCount(), 0)
  locked.value = false
  confirm.mock.mockImplementationOnce(async () => ({ confirmed: false }))
  assert.equal(await leave(), false)
  assert.equal(drafts.startup.arguments, '--custom')
  assert.equal(await leave(), true)
  assert.deepEqual(drafts, {})
})

test('A -> B -> A supersedes B while its startup argument validation is pending', async t => {
  const task: PluginPanelFields = { IfCustomArguments: true, CustomArguments: 'A' }
  const panel = {
    locked: ref(false),
    busy: ref(false),
    configRevision: ref(0),
    values: ref({ Task: task }),
    saveConfig: t.mock.fn(async (changes: PluginPanelChange[]) => {
      for (const { field, value } of changes) task[field] = value
      return { ok: true }
    }),
  }
  const host = panel as unknown as PluginPanelContext
  const saves = usePanelSaves(host)
  const started = Promise.withResolvers<void>()
  const validation = Promise.withResolvers<void>()
  const { stageArguments, save, drafts } = useStartupArguments(host, saves, async snapshot => {
    if (snapshot.arguments === 'B') {
      started.resolve()
      await validation.promise
    }
  })

  stageArguments('B')
  const first = save()
  await started.promise
  stageArguments('A')
  const second = save()
  validation.resolve()
  await Promise.all([first, second])

  assert.equal(task.CustomArguments, 'A')
  assert.equal(panel.saveConfig.mock.callCount(), 1)
  assert.deepEqual(drafts, {})
  assert.equal(saves.failures.value.size, 0)
  assert.equal(usePanelSaves(host).value('Task', 'CustomArguments'), 'A')
})

test('a stale retry cannot overwrite a newer in-flight save', async t => {
  const { saves } = setup(t)
  const written: string[] = []
  const started = Promise.withResolvers<void>()
  const release = Promise.withResolvers<void>()
  const first = saves.submit('task:daily:items', async () => {
    written.push('B')
    throw new Error('409 Conflict')
  })
  assert.equal(await first, false)
  const retryB = saves.failures.value.get('task:daily:items')!
  const second = saves.submit('task:daily:items', async () => {
    written.push('C')
    started.resolve()
    await release.promise
  })
  await started.promise
  assert.equal(await retryB.run(), false)
  release.resolve()
  assert.equal(await second, true)
  assert.deepEqual(written, ['B', 'C'])
  assert.equal(saves.failures.value.size, 0)
})

test('busy blocks staged script input but permits a clean leave', async t => {
  const { busy, saves, leave, confirm } = setup(t)
  busy.value = true
  assert.equal(await leave(), true)
  saves.stage('Info', 'Name', 'temporary')
  saves.stage('Info', 'Name', 'old')
  assert.equal(await leave(), true)
  saves.stage('Info', 'Name', 'new')
  assert.equal(await leave(), false)
  assert.equal(confirm.mock.callCount(), 0)
  assert.equal(saves.value('Info', 'Name'), 'new')
  busy.value = false
  assert.equal(await leave(), true)
  assert.equal(saves.value('Info', 'Name'), 'old')
})

test('a lock arriving during confirmation prevents discard', async t => {
  const { locked, saves, leave, confirm } = setup(t)
  const drafts = saves.draftsFor('Monday:DailyTask.json')
  drafts.text = 'edited'
  confirm.mock.mockImplementationOnce(async () => {
    locked.value = true
    return { confirmed: true }
  })
  assert.equal(await leave(), false)
  assert.equal(drafts.text, 'edited')
})

for (const reason of ['read_only', 'busy']) {
  test('confirm racing with ' + reason + ' keeps the draft and vetoes leave', async t => {
    const { saves, leave, confirm } = setup(t)
    saves.draftsFor('daily').text = 'edited'
    confirm.mock.mockImplementationOnce(async () => { throw new Error(reason) })
    assert.equal(await leave(), false)
    assert.equal(confirm.mock.callCount(), 1)
    assert.equal(saves.draftsFor('daily').text, 'edited')
  })
}
