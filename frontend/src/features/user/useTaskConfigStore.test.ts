import assert from 'node:assert/strict'
import test from 'node:test'
import { setImmediate as flush } from 'node:timers/promises'
import { ref } from 'vue'
import type { PluginPanelContext } from '@auto-mas/host'
import { usePanelSaves } from '../../shared/panelLeave.ts'
import { useTaskConfigStore } from './useTaskConfigStore.ts'

function panel(items: string[]) {
  return { fields: [], labels: {}, values: { items } }
}

function setup() {
  const saves = usePanelSaves({} as PluginPanelContext)
  const gets: PromiseWithResolvers<ReturnType<typeof panel>>[] = []
  const puts: (PromiseWithResolvers<void> & { value: unknown })[] = []
  const store = useTaskConfigStore(ref('daily' as const), saves, async () => {
    const get = Promise.withResolvers<ReturnType<typeof panel>>()
    gets.push(get)
    return get.promise
  }, async (_, name, value) => {
    assert.equal(name, 'items')
    const put = Promise.withResolvers<void>()
    puts.push({ ...put, value })
    await put.promise
  })
  store.panels.daily = panel(['A'])
  const displayed = () => (store.drafts.daily?.items ?? store.panels.daily!.values.items) as string[]
  const add = (item: string) => store.change('daily', 'items', [...displayed(), item], () => false)
  return { saves, store, gets, puts, displayed, add }
}

test('a click during a delayed refresh includes the last committed selection', async () => {
  const { add, puts, gets, displayed } = setup()
  const first = add('B')
  await flush()
  puts[0].resolve()
  await first
  assert.equal(gets.length, 1)
  const second = add('C')
  await flush()
  assert.deepEqual(puts[1].value, ['A', 'B', 'C'])
  gets[0].resolve(panel(['A', 'B']))
  await flush()
  puts[1].resolve()
  await second
  assert.deepEqual(displayed(), ['A', 'B', 'C'])
  gets[1].resolve(panel(['A', 'B', 'C']))
  await flush()
  assert.deepEqual(displayed(), ['A', 'B', 'C'])
})

test('a stale GET cannot overwrite a newer refresh', async () => {
  const { add, puts, gets, displayed } = setup()
  for (const item of ['B', 'C']) {
    const saved = add(item)
    await flush()
    puts.at(-1)!.resolve()
    await saved
  }
  gets[1].resolve(panel(['A', 'B', 'C']))
  await flush()
  gets[0].resolve(panel(['A', 'B']))
  await flush()
  assert.deepEqual(displayed(), ['A', 'B', 'C'])
})

test('the first PUT commits without clearing a newer pending draft', async () => {
  const { add, puts, gets, displayed, store } = setup()
  const first = add('B')
  await flush()
  const second = add('C')
  puts[0].resolve()
  await first
  await flush()
  assert.deepEqual(store.panels.daily!.values.items, ['A', 'B'])
  assert.deepEqual(displayed(), ['A', 'B', 'C'])
  puts[1].resolve()
  assert.equal(await second, true)
  assert.deepEqual(store.panels.daily!.values.items, ['A', 'B', 'C'])
  assert.equal(store.drafts.daily?.items, undefined)
  gets[0].resolve(panel(['A', 'B', 'C']))
})

test('discarding a failed PUT reveals the last successful PUT immediately', async () => {
  const { add, puts, gets, displayed, saves, store } = setup()
  const first = add('B')
  await flush()
  const second = add('C')
  puts[0].resolve()
  await first
  await flush()
  puts[1].reject(new Error('failed'))
  assert.equal(await second, false)
  store.clearNonFailedDrafts()
  assert.deepEqual(displayed(), ['A', 'B', 'C'])
  assert.equal(await saves.discard(), true)
  assert.deepEqual(displayed(), ['A', 'B'])
  gets[0].resolve(panel(['A', 'B']))
})

test('a committed write invalidates an in-flight read even without a newer GET', async () => {
  for (const fail of [false, true]) {
    const { add, puts, gets, store, saves } = setup()
    const read = store.load('daily')
    const first = add('B')
    await flush()
    const second = add('C')
    puts[0].resolve()
    await first
    if (fail) gets[0].reject(new Error('stale read'))
    else gets[0].resolve(panel(['A']))
    await read
    assert.equal(store.loading.value, false)
    assert.equal(store.loadError.value, '')
    assert.deepEqual(store.panels.daily!.values.items, ['A', 'B'])
    await flush()
    puts[1].resolve()
    await second
    gets[1].resolve(panel(['A', 'B', 'C']))
    await saves.idle()
  }
})

test('clearNonFailedDrafts preserves an in-flight draft', async () => {
  const { add, puts, gets, displayed, store } = setup()
  const first = add('B')
  await flush()
  store.clearNonFailedDrafts()
  assert.deepEqual(displayed(), ['A', 'B'])
  const second = add('C')
  puts[0].resolve()
  await first
  await flush()
  assert.deepEqual(puts[1].value, ['A', 'B', 'C'])
  puts[1].resolve()
  assert.equal(await second, true)
  assert.deepEqual(displayed(), ['A', 'B', 'C'])
  gets[0].resolve(panel(['A', 'B', 'C']))
})
