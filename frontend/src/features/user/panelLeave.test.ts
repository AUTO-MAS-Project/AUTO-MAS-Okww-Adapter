import assert from 'node:assert/strict'
import test, { type TestContext } from 'node:test'
import { effectScope, ref } from 'vue'
import type { PluginPanelContext, PluginPanelLeaveGuard } from '@auto-mas/host'
import { usePanelSaves } from '../../shared/panelLeave.ts'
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
