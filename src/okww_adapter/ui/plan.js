'use strict'
const weekdays = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
let detailed
let day
let kind = 'daily'
let panels = []
let schedule = []
let loadVersion = 0
let pending
function groupFor(kind) {
  if (kind === 'daily') return { root: 'Which to Farm', members: [], label: 'farmTarget' }
  if (kind === 'echo') return { root: 'Teleport to Boss', members: ['Boss'], label: 'bossTarget' }
}
function daysFor(mode, length) {
  if (mode === 'ALL') return ['ALL']
  if (mode === 'Rotate') return Array.from({ length }, (_, i) => 'Day' + (i + 1))
  return weekdays
}
const dayText = day =>
  weekdays.includes(day) || day === 'ALL' ? word(day) : word('dayN').replace('{n}', day.slice(3))
async function loadPlan() {
  const version = ++loadVersion
  detailed ??= Boolean(context.target.day)
  const fetchDay = day =>
    request(
      'GET',
      query('/plan/configs', { plan_id: context.target.planId, day, locale: localeParam() })
    )
  let selected = day || context.target.day || 'Monday'
  if (
    !/^(ALL|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|Day([1-9]|[12][0-9]|3[01]))$/.test(
      selected
    )
  )
    selected = 'Monday'
  let reply = await fetchDay(selected)
  const days = daysFor(reply.mode, reply.rotate_days)
  if (!days.includes(selected)) {
    selected = days[0]
    reply = await fetchDay(selected)
  }
  await loadLabels(reply.data)
  if (version !== loadVersion) return
  schedule = days
  day = selected
  panels = reply.data
  renderPlan()
}
// 宿主按单个日槽保存 Key，并持有失败的草稿直至重试或用户确认离开。
function planKey(configs) {
  const native = structuredClone(configs)
  const daily = native[names.daily] || {}
  const key = {}
  for (const [raw, alias] of Object.entries(quickFields)) {
    key[alias] = daily[raw] ?? null
    delete daily[raw]
  }
  for (const values of Object.values(native)) delete values['Exit After Task']
  key.Configs = Object.fromEntries(
    Object.entries(native).filter(([, values]) => Object.keys(values).length)
  )
  return key
}
async function savePlan(configs, targetDay = day) {
  const original = pending?.original ?? structuredClone(context.config[targetDay].Key)
  pending = { configs, day: targetDay, original }
  try {
    await commit([{ group: targetDay, field: 'Key', value: planKey(configs) }])
  } catch (error) {
    renderPlan()
    throw error
  }
  pending = undefined
  context.config = (await bridge.getContext()).config
  await loadPlan()
}
async function discardDraft() {
  if (!pending) return
  const reply = await bridge.saveConfig(
    [{ group: pending.day, field: 'Key', value: pending.original }],
    'draft'
  )
  if (!reply.ok) throw new Error(reply.message || reply.code)
  pending = undefined
}
function recoveryActions() {
  return el(
    'div',
    { className: 'toolbar' },
    button(word('retry'), () => savePlan(pending.configs, pending.day)),
    button(word('discard'), async () => {
      await discardDraft()
      await loadPlan()
    })
  )
}
function renderPlan() {
  const data = panels.find(p => p.kind === kind)
  if (!data) return
  if (!detailed) {
    root.replaceChildren(
      el(
        'fieldset',
        { disabled: Boolean(pending), className: 'quick-fields' },
        quickTable(
          schedule,
          panels.find(p => p.kind === 'daily'),
          async date => {
            if (pending) return
            day = date
            kind = 'daily'
            detailed = true
            await loadPlan()
          }
        )
      )
    )
    if (pending) root.append(recoveryActions())
    return
  }
  const select = el('select')
  for (const key of schedule) select.add(new Option(dayText(key), key))
  select.value = day
  select.onchange = () =>
    perform(async () => {
      if (pending && !(await bridge.confirm({ message: word('discard') })).confirmed) {
        select.value = day
        return
      }
      const nextDay = select.value
      await discardDraft()
      day = nextDay
      await loadPlan()
    })
  const bar = tabs(panelKinds, kind, k => {
    kind = k
    renderPlan()
  })
  root.replaceChildren(
    button(word('showTable'), async () => {
      if (pending && !(await bridge.confirm({ message: word('discard') })).confirmed) return
      await discardDraft()
      detailed = false
      await loadPlan()
    }),
    label(word('date'), select),
    bar
  )
  const config = pending?.configs || Object.fromEntries(panels.map(p => [p.filename, p.overrides]))
  const overrides = config[data.filename] || {}
  const group = groupFor(kind)
  const groupFields = group
    ? data.fields.filter(
        f => f.name === group.root || f.parent === group.root || group.members.includes(f.name)
      )
    : []
  const grouped = groupFields.some(f => Object.hasOwn(overrides, f.name))
  function fillGroup(next) {
    for (const field of groupFields) {
      if (activeField(field, { ...data.values, ...next }))
        next[field.name] ??= data.values[field.name]
    }
  }
  function write(next) {
    return savePlan({ ...config, [data.filename]: next })
  }
  const grid = el('div', { className: 'grid' })
  if (group) {
    const checkbox = el('input', { type: 'checkbox', checked: grouped })
    checkbox.onchange = () =>
      perform(async () => {
        const next = { ...overrides }
        if (checkbox.checked) fillGroup(next)
        else for (const field of groupFields) delete next[field.name]
        await write(next)
      })
    root.append(label(word(group.label) + ' · ' + word('override'), checkbox))
  }
  for (const f of data.fields) {
    const inGroup = groupFields.includes(f)
    if ((inGroup && !grouped) || !activeField(f, { ...data.values, ...overrides })) continue
    const changed = Object.hasOwn(overrides, f.name)
    const box = el('div', { className: 'field' })
    if (!inGroup) {
      const check = el('input', { type: 'checkbox', checked: changed })
      check.onchange = () =>
        perform(async () => {
          const next = { ...overrides }
          if (check.checked) next[f.name] = data.values[f.name]
          else delete next[f.name]
          await write(next)
        })
      box.append(label(word('override') + ' · ' + rawLabel(data, f.name), check))
    }
    box.append(
      fieldControl(
        data,
        f,
        overrides[f.name] ?? data.values[f.name],
        !inGroup && !changed,
        value => {
          const next = { ...overrides, [f.name]: value }
          if (inGroup) fillGroup(next)
          return write(next)
        }
      )
    )
    grid.append(box)
  }
  root.append(grid)
  if (pending) root.append(recoveryActions())
}
mount(
  [
    ...panelKinds,
    ...weekdays,
    'showTable',
    'detail',
    'on',
    'off',
    'number',
    'inherit',
    'nothing',
    'ALL',
    'dayN',
    'date',
    'override',
    'retry',
    'discard',
    'farmTarget',
    'bossTarget',
  ],
  loadPlan
)
