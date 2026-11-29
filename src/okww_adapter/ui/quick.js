'use strict'
// 日常快捷列与详细面板共享当天的覆写 API。每次只改选中的日期与字段。
const quickFields = {
  'Which to Farm': 'WhichToFarm',
  'Which Tacet Suppression to Farm': 'WhichTacetSuppressionToFarm',
  'Which Forgery Challenge to Farm': 'WhichForgeryChallengeToFarm',
  'Material Selection': 'MaterialSelection',
  'Farm Nightmare Nest for Daily Echo': 'FarmNightmareNestForDailyEcho',
  'Additional Tasks to Run After Daily Task': 'AdditionalTasks',
}
const farmChild = {
  'Tacet Suppression': 'Which Tacet Suppression to Farm',
  'Forgery Challenge': 'Which Forgery Challenge to Farm',
  'Simulation Challenge': 'Material Selection',
}
function quickTable(scheduled, template, detail) {
  const table = el('table', { className: 'okww-plan-table' })
  const columns = [
    'Which to Farm',
    'number',
    'Material Selection',
    'Farm Nightmare Nest for Daily Echo',
    'Additional Tasks to Run After Daily Task',
  ]
  table.append(
    el(
      'thead',
      {},
      el(
        'tr',
        {},
        ...['date', ...columns, 'detail'].map(key =>
          el('th', { textContent: quickFields[key] ? rawLabel(template, key) : word(key) })
        )
      )
    )
  )
  const body = el('tbody')
  const defs = Object.fromEntries(template.fields.map(f => [f.name, f]))
  for (const date of scheduled) {
    const key = context.config[date]?.Key || {}
    const overrides = { ...(key.Configs?.['DailyTask.json'] || {}) }
    for (const [field, alias] of Object.entries(quickFields))
      if (key[alias] != null) overrides[field] = key[alias]
    const child = farmChild[overrides['Which to Farm']]
    const save = async (field, value) => {
      const edit = await request(
        'GET',
        query('/plan/configs', { plan_id: context.target.planId, day: date, locale: localeParam() })
      )
      const daily = edit.data.find(p => p.kind === 'daily')
      const configs = Object.fromEntries(edit.data.map(p => [p.filename, p.overrides]))
      const values = { ...daily.overrides }
      if (value === null) delete values[field]
      else values[field] = value
      if (field === 'Which to Farm') {
        const next = farmChild[value]
        if (next)
          values[next] ??=
            daily.values[next] ?? (next === 'Material Selection' ? 'Shell Credit' : 1)
        else for (const sibling of Object.values(farmChild)) delete values[sibling]
      }
      configs[daily.filename] = values
      await savePlan(configs, date)
    }
    const row = el('tr', {}, el('th', { scope: 'row', textContent: dayText(date) }))
    for (const col of columns) {
      const name = col === 'number' ? child : col
      const cell = el('td')
      row.append(cell)
      if (
        !name ||
        !defs[name] ||
        (col === 'number' && name === 'Material Selection') ||
        (col === 'Material Selection' && child !== col)
      ) {
        cell.textContent = '—'
        continue
      }
      const f = defs[name]
      const value = overrides[name]
      if (f.type === 'multi_selection') {
        const details = el(
          'details',
          {},
          el('summary', {
            textContent:
              value == null
                ? word('inherit')
                : value.length
                  ? value.map(v => rawLabel(template, v)).join(', ')
                  : word('nothing'),
          })
        )
        details.append(
          fieldControl(template, f, value || [], false, next => save(name, next)),
          button(word('inherit'), () => save(name, null))
        )
        cell.append(details)
      } else if (f.type === 'number') {
        cell.append(fieldControl(template, f, value, false, next => save(name, next)))
      } else {
        const s = el('select')
        s.setAttribute('aria-label', dayText(date) + ' ' + rawLabel(template, name))
        s.add(new Option(word('inherit'), ''))
        for (const v of f.type === 'bool' ? [true, false] : f.options || [])
          s.add(
            new Option(
              typeof v === 'boolean' ? word(v ? 'on' : 'off') : rawLabel(template, v),
              String(v)
            )
          )
        s.value = value == null ? '' : String(value)
        s.onchange = () =>
          perform(async () => {
            try {
              await save(
                name,
                s.value === '' ? null : f.type === 'bool' ? s.value === 'true' : s.value
              )
            } catch (err) {
              s.value = value == null ? '' : String(value)
              throw err
            }
          })
        cell.append(s)
      }
    }
    row.append(
      el(
        'td',
        {},
        button(word('detail'), () => detail(date))
      )
    )
    body.append(row)
  }
  table.append(body)
  return el('div', { className: 'table-scroll' }, table)
}
