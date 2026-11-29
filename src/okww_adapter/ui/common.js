'use strict'
const bridge = connectPanel()
const root = document.getElementById('panel')
const statusLine = document.getElementById('status')
const panelKinds = ['daily', 'echo', 'nightmare', 'combat', 'character', 'monthly']
const words = {}
let context
let locked = false
let hostBusy = false
let initialized = false
let inFlight = 0
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag)
  Object.assign(node, props)
  node.append(...children)
  return node
}
const word = key => words['panel.' + key] ?? key
function button(text, fn) {
  return el('button', { type: 'button', textContent: text, onclick: () => perform(fn) })
}
function label(text, control) {
  return el('label', { className: 'field' }, text, control)
}
function syncLock() {
  root.disabled = !initialized || inFlight > 0 || locked || hostBusy
}
async function perform(fn) {
  if (root.disabled) return
  ++inFlight
  syncLock()
  statusLine.replaceChildren()
  try {
    await fn()
  } catch (error) {
    statusLine.textContent = error.message
  } finally {
    --inFlight
    syncLock()
  }
}
async function request(method, path, body) {
  const reply = await bridge.request(method, path, body)
  if (!reply.ok || reply.data?.code !== 200)
    throw new Error(reply.data?.message || 'HTTP ' + reply.status)
  return reply.data
}
async function commit(changes) {
  const reply = await bridge.saveConfig(changes)
  if (!reply.ok) throw new Error(reply.message || reply.code)
}
function query(path, parameters) {
  return path + '?' + new URLSearchParams(parameters)
}
const localeParam = () =>
  context.locale.startsWith('zh') ? 'zh_CN' : context.locale.startsWith('ja') ? 'ja_JP' : 'en_US'
async function strings(keys) {
  const distinct = [...new Set(keys)].map(key => 'panel.' + key)
  for (let i = 0; i < distinct.length; i += 50) {
    Object.assign(words, (await bridge.translate(distinct.slice(i, i + 50))).messages)
  }
}
async function mount(keys, refresh) {
  context = await bridge.getContext()
  let revision = 0
  const reload = async () => {
    const turn = ++revision
    try {
      await strings(keys)
      if (turn === revision) await refresh()
    } catch (e) {
      if (turn === revision)
        statusLine.replaceChildren(e.message, ' ', button(word('retry'), reload))
    } finally {
      initialized = true
      syncLock()
    }
  }
  bridge.onStateChange(next => {
    const changed = context.locale !== next.locale || context.i18nRevision !== next.i18nRevision
    Object.assign(context, next)
    locked = next.locked
    hostBusy = next.busy
    syncLock()
    if (changed) void reload()
  })
  bridge.onConfigReloaded(next => {
    context.config = next.config
    void reload()
  })
  locked = context.locked
  hostBusy = context.busy
  await reload()
}
