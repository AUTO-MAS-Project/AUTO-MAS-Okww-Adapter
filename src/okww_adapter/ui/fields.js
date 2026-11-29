'use strict'
const nativeLabels = new Set([
  'Additional Tasks to Run After Daily Task',
  'Auto Farm all Nightmare Nest',
  'Auto Target',
  'Boss',
  'Boss Challenge',
  'Boss Level',
  'Check Levitator',
  'Check Monthly Card',
  'Check Weekly Garden',
  'Chisa DPS',
  'Combat Wait Time',
  'Echo Pickup Method',
  'Exit After Task',
  'Fallacy of No Return',
  'Farm Nightmare Nest for Daily Echo',
  'Fenrico',
  'Forgery Challenge',
  'Hyvatia',
  'Iuno C6',
  'Lioness of Glory',
  'Lorelei',
  'Material Selection',
  'Merge Echo If discarded > 1000',
  'Monthly Card Time',
  'Nameless Explorer',
  'Nightmare Purification',
  'Nightmare: Hecate',
  'No',
  'Other',
  'Repeat Farm Count',
  'Resonator EXP',
  'Roccia C6',
  'Run in Circle',
  'Sentry Construct',
  'Shell Credit',
  'Simulation Challenge',
  'Special Nightmare',
  'Suoming DPS',
  'Switch to Healer before and after Combat',
  'Tacet Discord Nest',
  'Tacet Suppression',
  'Teleport and Farm 4C Echo',
  'Teleport to Boss',
  'Use Liberation',
  'Walk',
  'Weapon EXP',
  'Weekly Challenge',
  'Which Boss Challenge to Teleport',
  'Which Forgery Challenge to Farm',
  'Which Special Nightmare to Teleport',
  'Which Tacet Suppression to Farm',
  'Which Weekly Boss to Teleport',
  'Which to Farm',
  'Yolo',
])
const names = {
  daily: 'DailyTask.json',
  echo: 'FarmEchoTask.json',
  nightmare: 'NightmareNestTask.json',
  combat: 'AutoCombatTask.json',
  character: 'Character Config.json',
  monthly: 'Monthly Card Config.json',
}
const activeField = (field, values) =>
  !field.parent || (field.choices || []).includes(String(values[field.parent]))
function rawLabel(data, value) {
  const fallback = words['panel.native.' + value]
  return (
    data.labels?.[value] || (fallback && fallback !== 'panel.native.' + value ? fallback : value)
  )
}
async function loadLabels(panels) {
  const labels = []
  for (const data of panels) {
    for (const field of data.fields) {
      for (const val of [field.name, ...(field.options || [])]) {
        // Upstream extensions may use arbitrary keys. Ask only for known catalog labels.
        if (!data.labels?.[val] && nativeLabels.has(val)) labels.push('native.' + val)
      }
    }
  }
  await strings(labels)
}
function fieldControl(data, field, value, disabled, onChange) {
  const title = rawLabel(data, field.name)
  const change = value => perform(() => onChange(value))
  let input
  if (field.type === 'multi_selection') {
    const choices = el('div', { className: 'choices' })
    const selected = new Set(value || [])
    for (const option of field.options || []) {
      const check = el('input', { type: 'checkbox', checked: selected.has(option), disabled })
      check.onchange = () => {
        const next = new Set(selected)
        if (check.checked) next.add(option)
        else next.delete(option)
        return change([...next])
      }
      choices.append(el('label', {}, check, rawLabel(data, option)))
    }
    return el('div', { className: 'field' }, el('span', { textContent: title }), choices)
  }
  if (field.type === 'select') {
    input = el('select')
    const options = new Set(field.options || [])
    if (value != null) options.add(String(value))
    for (const option of options) input.add(new Option(rawLabel(data, option), option))
    input.value = String(value ?? '')
    input.onchange = () => change(input.value)
  } else if (field.type === 'bool') {
    input = el('input', { type: 'checkbox', checked: value === true })
    input.onchange = () => change(input.checked)
  } else if (field.type === 'number') {
    input = el('input', { type: 'number', value: value ?? '', step: field.integer ? '1' : 'any' })
    if (field.minimum != null) input.min = field.minimum
    if (field.maximum != null) input.max = field.maximum
    input.onchange = () => {
      if (input.reportValidity() && Number.isFinite(input.valueAsNumber))
        change(input.valueAsNumber)
    }
  } else if (field.type === 'json') {
    input = el('textarea', { value: JSON.stringify(value, null, 2) ?? '' })
    input.onchange = () =>
      perform(async () => {
        await onChange(JSON.parse(input.value))
      })
  } else {
    input = el('input', { type: 'text', value: value ?? '' })
    input.onchange = () => change(input.value)
  }
  input.disabled = disabled
  return label(title, input)
}
function tabs(kinds, selected, activate) {
  const bar = el('div', { className: 'toolbar' })
  bar.setAttribute('role', 'tablist')
  for (const kind of kinds) {
    const tab = button(word(kind), () => activate(kind))
    tab.setAttribute('role', 'tab')
    tab.setAttribute('aria-selected', String(selected === kind))
    bar.append(tab)
  }
  return bar
}
