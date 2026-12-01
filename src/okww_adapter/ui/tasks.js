var __AUTO_MAS_PLUGIN_MODULE__ = (function () {
  const { vue, antd, ui } = globalThis.__AUTO_MAS_HOST__
  const { defineComponent, h, ref, reactive, computed, watch, onMounted } = vue
  const TextArea = antd.Textarea || antd.Input.TextArea

  const PANEL_KINDS = ['daily', 'echo', 'nightmare', 'combat', 'character', 'monthly']
  const NATIVE_LABELS = new Set([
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

  function query(path, parameters) {
    return path + '?' + new URLSearchParams(parameters)
  }

  function activeField(field, values) {
    return !field.parent || (field.choices || []).includes(String(values[field.parent]))
  }

  return defineComponent({
    name: 'OkwwTasksPanel',
    props: {
      panel: { type: Object, required: true },
    },
    setup(props) {
      const panel = props.panel
      const kind = ref('daily')
      const data = ref(null)
      const previousDraft = ref(null)
      const argsEnabled = ref(false)
      const argsText = ref('')
      const inFlight = ref(0)
      const errorMsg = ref('')
      const loadFailed = ref(false)
      const localTextDrafts = reactive({})
      let loadVersion = 0

      const disabled = computed(
        () => inFlight.value > 0 || panel.locked.value || panel.busy.value
      )
      const taskValues = computed(() => panel.values.value.Task || {})

      function word(key) {
        return panel.t('panel.' + key)
      }

      function localeParam() {
        const locale = panel.locale.value || ''
        return locale.startsWith('zh') ? 'zh_CN' : locale.startsWith('ja') ? 'ja_JP' : 'en_US'
      }

      function rawLabel(panelData, value) {
        if (panelData?.labels?.[value]) return panelData.labels[value]
        if (NATIVE_LABELS.has(value)) {
          const translated = panel.t('panel.native.' + value)
          if (translated && translated !== 'panel.native.' + value) return translated
        }
        return value
      }

      async function request(method, path, body) {
        const reply = await panel.request(method, path, body)
        if (!reply.ok || reply.data?.code !== 200) {
          throw new Error(reply.data?.message || 'HTTP ' + reply.status)
        }
        return reply.data
      }

      async function commit(changes) {
        const reply = await panel.saveConfig(changes)
        if (!reply.ok) throw new Error(reply.message || reply.code)
      }

      async function perform(fn) {
        if (disabled.value) return
        inFlight.value++
        errorMsg.value = ''
        try {
          await fn()
        } catch (error) {
          errorMsg.value = error.message
        } finally {
          inFlight.value--
        }
      }

      async function showTasks() {
        const revision = ++loadVersion
        const key = kind.value
        const { scriptId, userId } = panel.target
        if (!userId) return
        inFlight.value++
        loadFailed.value = false
        errorMsg.value = ''
        try {
          if (key === 'arguments') {
            const task = taskValues.value
            const enabled = Boolean(task.IfCustomArguments)
            const reply = await request('POST', '/startup-arguments', {
              scriptId,
              custom: enabled,
              arguments: task.CustomArguments || '',
            })
            if (revision !== loadVersion) return
            const preview = reply.arguments
              .map(s => (/[\s'"]/.test(s) ? "'" + s.replaceAll("'", "'\"'\"'") + "'" : s))
              .join(' ')
            argsEnabled.value = enabled
            argsText.value = enabled ? task.CustomArguments || '' : preview
          } else {
            const reply = await request(
              'GET',
              query('/task-config', { scriptId, userId, kind: key, locale: localeParam() })
            )
            if (revision !== loadVersion) return
            data.value = reply
            for (const k of Object.keys(localTextDrafts)) delete localTextDrafts[k]
          }
        } catch (error) {
          if (revision === loadVersion) {
            errorMsg.value = error.message
            loadFailed.value = true
          }
        } finally {
          inFlight.value--
        }
      }

      function changeKind(selected) {
        kind.value = selected
        previousDraft.value = null
        void showTasks()
      }

      async function saveValues(next) {
        const { scriptId, userId } = panel.target
        const values = { ...next }
        for (const field of data.value.fields) {
          if (field.disabled) delete values[field.name]
        }
        previousDraft.value = { ...next }
        await request('POST', '/task-config', {
          scriptId,
          userId,
          kind: kind.value,
          values,
        })
        previousDraft.value = null
        await showTasks()
      }

      function renderFieldControl(panelData, field, value, isDisabled, onChange) {
        const title = rawLabel(panelData, field.name)
        const trigger = nextVal => void perform(() => onChange(nextVal))
        const draftKey = `${kind.value}.${field.name}`

        if (field.type === 'multi_selection') {
          const selected = Array.isArray(value) ? value : []
          const options = (field.options || []).map(opt => ({
            value: opt,
            label: rawLabel(panelData, opt),
          }))
          return h(
            antd.FormItem,
            { label: title },
            {
              default: () =>
                h(antd.CheckboxGroup, {
                  value: selected,
                  disabled: disabled.value || isDisabled,
                  options,
                  onChange: next => trigger(next),
                }),
            }
          )
        }

        if (field.type === 'select') {
          const opts = new Set(field.options || [])
          if (value != null) opts.add(String(value))
          const options = Array.from(opts).map(opt => ({
            value: opt,
            label: rawLabel(panelData, opt),
          }))
          return h(
            antd.FormItem,
            { label: title },
            {
              default: () =>
                h(antd.Select, {
                  size: 'large',
                  value: String(value ?? ''),
                  disabled: disabled.value || isDisabled,
                  options,
                  onChange: next => trigger(next),
                }),
            }
          )
        }

        if (field.type === 'bool') {
          return h(ui.SwitchTile, {
            title,
            checked: value === true,
            disabled: disabled.value || isDisabled,
            onChange: checked => trigger(checked),
          })
        }

        if (field.type === 'number') {
          return h(
            antd.FormItem,
            { label: title },
            {
              default: () =>
                h(antd.InputNumber, {
                  size: 'large',
                  class: 'okww-full-width',
                  min: field.minimum != null ? field.minimum : undefined,
                  max: field.maximum != null ? field.maximum : undefined,
                  step: field.integer ? 1 : 0.1,
                  precision: field.integer ? 0 : undefined,
                  value: value ?? null,
                  disabled: disabled.value || isDisabled,
                  onChange: next => {
                    if (typeof next === 'number' && Number.isFinite(next)) trigger(next)
                  },
                }),
            }
          )
        }

        if (field.type === 'json') {
          if (!(draftKey in localTextDrafts)) {
            localTextDrafts[draftKey] = JSON.stringify(value, null, 2) ?? ''
          }
          return h(
            antd.FormItem,
            { label: title },
            {
              default: () =>
                h(TextArea, {
                  rows: 3,
                  value: localTextDrafts[draftKey],
                  disabled: disabled.value || isDisabled,
                  'onUpdate:value': v => {
                    localTextDrafts[draftKey] = v
                  },
                  onBlur: () =>
                    void perform(async () => {
                      await onChange(JSON.parse(localTextDrafts[draftKey]))
                    }),
                }),
            }
          )
        }

        if (!(draftKey in localTextDrafts)) localTextDrafts[draftKey] = value ?? ''
        return h(
          antd.FormItem,
          { label: title },
          {
            default: () =>
              h(antd.Input, {
                size: 'large',
                value: localTextDrafts[draftKey],
                disabled: disabled.value || isDisabled,
                'onUpdate:value': v => {
                  localTextDrafts[draftKey] = v
                },
                onBlur: () => {
                  if (localTextDrafts[draftKey] !== (value ?? '')) {
                    trigger(localTextDrafts[draftKey])
                  }
                },
                onPressEnter: () => {
                  if (localTextDrafts[draftKey] !== (value ?? '')) {
                    trigger(localTextDrafts[draftKey])
                  }
                },
              }),
          }
        )
      }

      watch(
        () => [panel.configRevision.value, panel.locale.value],
        () => {
          void showTasks()
        }
      )

      onMounted(() => {
        void showTasks()
      })

      return () => {
        const tabKeys = [...PANEL_KINDS, 'arguments']
        const currentData = data.value
        const values = previousDraft.value || currentData?.values || {}
        const forcedExit = kind.value === 'daily' && !taskValues.value.IfCustomArguments

        return h('div', { class: 'okww-panel' }, [
          h(
            ui.SectionCard,
            { variant: 'plain', title: word(kind.value) },
            {
              default: () => [
                errorMsg.value
                  ? h(
                      antd.Alert,
                      {
                        type: 'error',
                        showIcon: true,
                        message: errorMsg.value,
                        class: 'okww-alert',
                        role: 'alert',
                      },
                      loadFailed.value
                        ? {
                            action: () =>
                              h(
                                antd.Button,
                                { size: 'small', onClick: () => void showTasks() },
                                { default: () => word('retry') }
                              ),
                          }
                        : undefined
                    )
                  : null,
                h(
                  antd.Tabs,
                  {
                    activeKey: kind.value,
                    onChange: activeKey => changeKind(String(activeKey)),
                  },
                  {
                    default: () =>
                      tabKeys.map(k =>
                        h(antd.TabPane, { key: k, tab: word(k) })
                      ),
                  }
                ),
                kind.value === 'arguments'
                  ? h(
                      antd.Form,
                      { layout: 'vertical', disabled: disabled.value },
                      {
                        default: () => [
                          h('div', { class: 'okww-switch-row' }, [
                            h(ui.SwitchTile, {
                              title: word('custom'),
                              checked: argsEnabled.value,
                              disabled: disabled.value,
                              onChange: nextChecked =>
                                void perform(async () => {
                                  if (
                                    nextChecked &&
                                    !(
                                      await panel.confirm({
                                        title: word('custom'),
                                        message: word('customWarning'),
                                      })
                                    ).confirmed
                                  ) {
                                    return
                                  }
                                  const value = nextChecked
                                    ? argsText.value
                                    : taskValues.value.CustomArguments ?? ''
                                  await commit([
                                    { group: 'Task', field: 'IfCustomArguments', value: nextChecked },
                                    { group: 'Task', field: 'CustomArguments', value },
                                  ])
                                  await showTasks()
                                }),
                            }),
                          ]),
                          h(
                            antd.FormItem,
                            { label: word('arguments') },
                            {
                              default: () =>
                                h(antd.Input, {
                                  size: 'large',
                                  value: argsText.value,
                                  readonly: !argsEnabled.value,
                                  disabled: disabled.value,
                                  'onUpdate:value': v => {
                                    argsText.value = v
                                  },
                                  onBlur: () => {
                                    if (!argsEnabled.value) return
                                    void perform(async () => {
                                      await request('POST', '/startup-arguments', {
                                        scriptId: panel.target.scriptId,
                                        custom: true,
                                        arguments: argsText.value,
                                      })
                                      await commit([
                                        {
                                          group: 'Task',
                                          field: 'CustomArguments',
                                          value: argsText.value,
                                        },
                                      ])
                                    })
                                  },
                                }),
                            }
                          ),
                        ],
                      }
                    )
                  : currentData
                    ? [
                        currentData.if_quick_config === false
                          ? h(antd.Alert, {
                              type: 'info',
                              showIcon: true,
                              message: word('overlayOff'),
                              class: 'okww-alert',
                            })
                          : null,
                        h(
                          antd.Form,
                          { layout: 'vertical', disabled: disabled.value },
                          {
                            default: () =>
                              h(
                                antd.Row,
                                { gutter: [24, 12] },
                                {
                                  default: () =>
                                    (currentData.fields || [])
                                      .filter(
                                        field =>
                                          activeField(field, values) &&
                                          !(
                                            kind.value === 'echo' &&
                                            field.name === 'Exit After Task'
                                          )
                                      )
                                      .map(field => {
                                        const forced =
                                          forcedExit && field.name === 'Exit After Task'
                                        return h(
                                          antd.Col,
                                          { key: field.name, xs: 24, md: 12 },
                                          {
                                            default: () =>
                                              renderFieldControl(
                                                currentData,
                                                field,
                                                forced ? true : values[field.name],
                                                forced || Boolean(field.disabled),
                                                val =>
                                                  saveValues({ ...values, [field.name]: val })
                                              ),
                                          }
                                        )
                                      }),
                                }
                              ),
                          }
                        ),
                        h('div', { class: 'okww-toolbar' }, [
                          previousDraft.value
                            ? h(
                                antd.Button,
                                {
                                  type: 'primary',
                                  size: 'large',
                                  disabled: disabled.value,
                                  onClick: () =>
                                    void perform(() => saveValues(previousDraft.value)),
                                },
                                { default: () => word('retry') }
                              )
                            : null,
                          currentData.base && currentData.base !== 'native'
                            ? h(
                                antd.Button,
                                {
                                  size: 'large',
                                  disabled: disabled.value,
                                  onClick: () =>
                                    void perform(async () => {
                                      const ok = await panel.confirm({
                                        message: word('confirmImport'),
                                      })
                                      if (!ok.confirmed) return
                                      const { scriptId, userId } = panel.target
                                      await request('POST', '/import-config', {
                                        scriptId,
                                        userId,
                                      })
                                      previousDraft.value = null
                                      await showTasks()
                                    }),
                                },
                                { default: () => word('import') }
                              )
                            : null,
                        ]),
                      ]
                    : null,
              ],
            }
          ),
        ])
      }
    },
  })
})()
