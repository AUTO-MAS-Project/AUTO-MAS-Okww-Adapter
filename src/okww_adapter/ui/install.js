'use strict'
let candidates = []
function installField(key, title) {
  const previous = context.config.Info?.[key] || ''
  const input = el('input', { value: previous, type: 'text' })
  input.onchange = () =>
    perform(async () => {
      try {
        await commit([{ group: 'Info', field: key, value: input.value.trim() }])
      } catch (err) {
        input.value = previous
        throw err
      }
    })
  return label(word(title), input)
}
function renderInstall() {
  const saveRoot = async path => {
    await commit([{ group: 'Info', field: 'RootPath', value: path }])
    candidates = []
    renderInstall()
  }
  const discover = button(word('discover'), async () => {
    const reply = await request('GET', query('/discover', { scriptId: context.target.scriptId }))
    candidates = reply.data || []
    renderInstall()
    if (!candidates.length) throw new Error(word('noCandidates'))
  })
  const pick = button(word('folder'), async () => {
    const chosen = await bridge.pickPath({ mode: 'folder', title: word('root') })
    if (chosen.path) await saveRoot(chosen.path)
    else if (chosen.code === 'unavailable') throw new Error(word('typePath'))
  })
  root.replaceChildren(
    installField('Name', 'name'),
    installField('RootPath', 'root'),
    el('div', { className: 'toolbar' }, discover, pick)
  )
  if (candidates.length) {
    const list = el('div', { className: 'choices' })
    for (const item of candidates) list.append(button(item.path, () => saveRoot(item.path)))
    root.append(list)
  }
}
mount(['name', 'root', 'discover', 'folder', 'noCandidates', 'typePath', 'retry'], renderInstall)
