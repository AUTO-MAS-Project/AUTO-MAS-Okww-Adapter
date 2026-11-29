'use strict'
let kind = 'daily'
let data
let loadVersion = 0
let previousDraft
async function showTasks() {
  const revision = ++loadVersion
  const key = kind
  const { scriptId, userId } = context.target
  if (!userId) return
  if (key === 'arguments') {
    const task = context.config.Task || {}
    const enabled = !!task.IfCustomArguments
    const reply = await request('POST', '/startup-arguments', {
      scriptId,
      custom: enabled,
      arguments: task.CustomArguments || '',
    })
    if (revision !== loadVersion) return
    const preview = reply.arguments
      .map(s => (/[\s'"]/.test(s) ? "'" + s.replaceAll("'", "'\"'\"'") + "'" : s))
      .join(' ')
    renderArgs(enabled, enabled ? task.CustomArguments || '' : preview)
  } else {
    const reply = await request(
      'GET',
      query('/task-config', { scriptId, userId, kind: key, locale: localeParam() })
    )
    await loadLabels([reply])
    if (revision !== loadVersion) return
    data = reply
    renderTasks()
  }
}
function changeKind(selected) {
  kind = selected
  previousDraft = undefined
  return showTasks()
}
function taskTabs() {
  return tabs([...panelKinds, 'arguments'], kind, changeKind)
}
function renderArgs(enabled, text) {
  const toggle = el('input', { type: 'checkbox', checked: enabled })
  const input = el('input', { type: 'text', value: text, readOnly: !enabled })
  toggle.onchange = () =>
    perform(async () => {
      toggle.checked = enabled
      if (
        !enabled &&
        !(await bridge.confirm({ title: word('custom'), message: word('customWarning') })).confirmed
      )
        return
      const value = enabled ? (context.config.Task?.CustomArguments ?? '') : text
      await commit([
        { group: 'Task', field: 'IfCustomArguments', value: !enabled },
        { group: 'Task', field: 'CustomArguments', value },
      ])
      await showTasks()
    })
  input.onchange = () =>
    perform(async () => {
      const { scriptId } = context.target
      await request('POST', '/startup-arguments', {
        scriptId,
        custom: true,
        arguments: input.value,
      })
      await commit([{ group: 'Task', field: 'CustomArguments', value: input.value }])
    })
  root.replaceChildren(taskTabs(), label(word('custom'), toggle), label(word('arguments'), input))
}
async function saveValues(next) {
  const { scriptId, userId } = context.target
  const values = { ...next }
  for (const field of data.fields) if (field.disabled) delete values[field.name]
  previousDraft = { ...next }
  try {
    await request('POST', '/task-config', { scriptId, userId, kind, values })
  } catch (error) {
    renderTasks()
    throw error
  }
  previousDraft = undefined
  await showTasks()
}
function renderTasks() {
  const values = previousDraft || data.values
  const forcedExit = kind === 'daily' && !context.config.Task?.IfCustomArguments
  root.replaceChildren(taskTabs())
  if (data.if_quick_config === false)
    root.append(el('p', { className: 'hint', textContent: word('overlayOff') }))
  const grid = el('div', { className: 'grid' })
  for (const field of data.fields) {
    if (!activeField(field, values) || (kind === 'echo' && field.name === 'Exit After Task'))
      continue
    const forced = forcedExit && field.name === 'Exit After Task'
    grid.append(
      fieldControl(
        data,
        field,
        forced ? true : values[field.name],
        forced || field.disabled,
        value => saveValues({ ...values, [field.name]: value })
      )
    )
  }
  root.append(grid)
  if (previousDraft) root.append(button(word('retry'), () => saveValues(previousDraft)))
  if (data.base && data.base !== 'native')
    root.append(
      button(word('import'), async () => {
        if (!(await bridge.confirm({ message: word('confirmImport') })).confirmed) return
        const { scriptId, userId } = context.target
        await request('POST', '/import-config', { scriptId, userId })
        previousDraft = undefined
        await showTasks()
      })
    )
}
mount(
  [
    ...panelKinds,
    'arguments',
    'custom',
    'customWarning',
    'overlayOff',
    'retry',
    'import',
    'confirmImport',
  ],
  showTasks
)
