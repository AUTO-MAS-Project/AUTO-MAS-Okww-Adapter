var __AUTO_MAS_PLUGIN_MODULE__ = (function () {
  const { vue, antd, ui } = globalThis.__AUTO_MAS_HOST__
  const { defineComponent, h, ref, reactive, computed, watch, onMounted } = vue
  const TextArea = antd.Textarea || antd.Input.TextArea

  const PANEL_KINDS = ['daily', 'echo', 'nightmare', 'combat', 'character', 'monthly']
  const WEEKDAYS = [
    'Monday',
    'Tuesday',
    'Wednesday',
    'Thursday',
    'Friday',
    'Saturday',
    'Sunday',
  ]
  const NAMES = {
    daily: 'DailyTask.json',
    echo: 'FarmEchoTask.json',
    nightmare: 'NightmareNestTask.json',
    combat: 'AutoCombatTask.json',
    character: 'Character Config.json',
    monthly: 'Monthly Card Config.json',
  }
  const QUICK_FIELDS = {
    'Which to Farm': 'WhichToFarm',
    'Which Tacet Suppression to Farm': 'WhichTacetSuppressionToFarm',
    'Which Forgery Challenge to Farm': 'WhichForgeryChallengeToFarm',
    'Material Selection': 'MaterialSelection',
    'Farm Nightmare Nest for Daily Echo': 'FarmNightmareNestForDailyEcho',
    'Additional Tasks to Run After Daily Task': 'AdditionalTasks',
  }
  const FARM_CHILD = {
    'Tacet Suppression': 'Which Tacet Suppression to Farm',
    'Forgery Challenge': 'Which Forgery Challenge to Farm',
    'Simulation Challenge': 'Material Selection',
  }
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

  function clonePlain(value) {
    return JSON.parse(JSON.stringify(value ?? {}))
  }

  function query(path, parameters) {
    return path + '?' + new URLSearchParams(parameters)
  }

  function activeField(field, values) {
    return !field.parent || (field.choices || []).includes(String(values[field.parent]))
  }

  function groupFor(kind) {
    if (kind === 'daily') return { root: 'Which to Farm', members: [], label: 'farmTarget' }
    if (kind === 'echo') return { root: 'Teleport to Boss', members: ['Boss'], label: 'bossTarget' }
    return null
  }

  function daysFor(mode, length) {
    if (mode === 'ALL') return ['ALL']
    if (mode === 'Rotate') return Array.from({ length }, (_, i) => 'Day' + (i + 1))
    return WEEKDAYS
  }

  function planKey(configs) {
    const native = clonePlain(configs)
    const daily = native[NAMES.daily] || {}
    const key = {}
    for (const [raw, alias] of Object.entries(QUICK_FIELDS)) {
      key[alias] = daily[raw] ?? null
      delete daily[raw]
    }
    for (const values of Object.values(native)) delete values['Exit After Task']
    key.Configs = Object.fromEntries(
      Object.entries(native).filter(([, values]) => Object.keys(values).length)
    )
    return key
  }

  return defineComponent({
    name: 'OkwwPlanPanel',
    props: {
      panel: { type: Object, required: true },
    },
    setup(props) {
      const panel = props.panel
      const detailed = ref(Boolean(panel.target.day))
      const day = ref(panel.target.day || 'Monday')
      const kind = ref('daily')
      const panels = ref([])
      const schedule = ref([])
      const pending = ref(null)
      const inFlight = ref(0)
      const errorMsg = ref('')
      const loadFailed = ref(false)
      const localTextDrafts = reactive({})
      let loadVersion = 0

      const disabled = computed(
        () => inFlight.value > 0 || panel.locked.value || panel.busy.value
      )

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

      function dayText(d) {
        return WEEKDAYS.includes(d) || d === 'ALL'
          ? word(d)
          : word('dayN').replace('{n}', d.slice(3))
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

      async function loadPlan() {
        const version = ++loadVersion
        inFlight.value++
        loadFailed.value = false
        errorMsg.value = ''
        try {
          const fetchDay = d =>
            request(
              'GET',
              query('/plan/configs', {
                plan_id: panel.target.planId,
                day: d,
                locale: localeParam(),
              })
            )
          let selected = day.value || panel.target.day || 'Monday'
          if (
            !/^(ALL|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|Day([1-9]|[12][0-9]|3[01]))$/.test(
              selected
            )
          ) {
            selected = 'Monday'
          }
          let reply = await fetchDay(selected)
          const days = daysFor(reply.mode, reply.rotate_days)
          if (!days.includes(selected)) {
            selected = days[0]
            reply = await fetchDay(selected)
          }
          if (version !== loadVersion) return
          schedule.value = days
          day.value = selected
          panels.value = reply.data
          for (const k of Object.keys(localTextDrafts)) delete localTextDrafts[k]
        } catch (error) {
          if (version === loadVersion) {
            errorMsg.value = error.message
            loadFailed.value = true
          }
        } finally {
          inFlight.value--
        }
      }

      async function savePlan(configs, targetDay = day.value) {
        const original =
          pending.value?.original ?? clonePlain(panel.values.value[targetDay]?.Key || {})
        pending.value = { configs, day: targetDay, original }
        await commit([{ group: targetDay, field: 'Key', value: planKey(configs) }])
        pending.value = null
        await loadPlan()
      }

      async function discardDraft() {
        if (!pending.value) return
        const reply = await panel.saveConfig(
          [{ group: pending.value.day, field: 'Key', value: pending.value.original }],
          'draft'
        )
        if (!reply.ok) throw new Error(reply.message || reply.code)
        pending.value = null
      }

      function renderRecoveryActions() {
        if (!pending.value) return null
        return h('div', { class: 'okww-toolbar' }, [
          h(
            antd.Button,
            {
              type: 'primary',
              size: 'large',
              disabled: disabled.value,
              onClick: () =>
                void perform(() => savePlan(pending.value.configs, pending.value.day)),
            },
            { default: () => word('retry') }
          ),
          h(
            antd.Button,
            {
              size: 'large',
              disabled: disabled.value,
              onClick: () =>
                void perform(async () => {
                  await discardDraft()
                  await loadPlan()
                }),
            },
            { default: () => word('discard') }
          ),
        ])
      }

      function renderFieldControl(panelData, field, value, isDisabled, onChange, compact) {
        const title = rawLabel(panelData, field.name)
        const trigger = nextVal => void perform(() => onChange(nextVal))
        const draftKey = `${day.value}.${kind.value}.${field.name}`

        if (field.type === 'multi_selection') {
          const selected = Array.isArray(value) ? value : []
          const options = (field.options || []).map(opt => ({
            value: opt,
            label: rawLabel(panelData, opt),
          }))
          const groupNode = h(antd.CheckboxGroup, {
            value: selected,
            disabled: disabled.value || isDisabled,
            options,
            onChange: next => trigger(next),
          })
          return compact
            ? groupNode
            : h(antd.FormItem, { label: title }, { default: () => groupNode })
        }

        if (field.type === 'select') {
          const opts = new Set(field.options || [])
          if (value != null) opts.add(String(value))
          const options = Array.from(opts).map(opt => ({
            value: opt,
            label: rawLabel(panelData, opt),
          }))
          const node = h(antd.Select, {
            size: compact ? 'middle' : 'large',
            value: String(value ?? ''),
            disabled: disabled.value || isDisabled,
            options,
            onChange: next => trigger(next),
          })
          return compact ? node : h(antd.FormItem, { label: title }, { default: () => node })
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
          const node = h(antd.InputNumber, {
            size: compact ? 'middle' : 'large',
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
          })
          return compact ? node : h(antd.FormItem, { label: title }, { default: () => node })
        }

        if (field.type === 'json') {
          if (!(draftKey in localTextDrafts)) {
            localTextDrafts[draftKey] = JSON.stringify(value, null, 2) ?? ''
          }
          const node = h(TextArea, {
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
          })
          return compact ? node : h(antd.FormItem, { label: title }, { default: () => node })
        }

        if (!(draftKey in localTextDrafts)) localTextDrafts[draftKey] = value ?? ''
        const node = h(antd.Input, {
          size: compact ? 'middle' : 'large',
          value: localTextDrafts[draftKey],
          disabled: disabled.value || isDisabled,
          'onUpdate:value': v => {
            localTextDrafts[draftKey] = v
          },
          onBlur: () => {
            if (localTextDrafts[draftKey] !== (value ?? '')) trigger(localTextDrafts[draftKey])
          },
        })
        return compact ? node : h(antd.FormItem, { label: title }, { default: () => node })
      }

      function renderQuickTable(template) {
        if (!template) return null
        const columns = [
          'Which to Farm',
          'number',
          'Material Selection',
          'Farm Nightmare Nest for Daily Echo',
          'Additional Tasks to Run After Daily Task',
        ]
        const defs = Object.fromEntries((template.fields || []).map(f => [f.name, f]))
        const isLocked = disabled.value || Boolean(pending.value)

        return h('div', { class: 'okww-table-scroll' }, [
          h('table', { class: 'okww-plan-table' }, [
            h('thead', null, [
              h(
                'tr',
                null,
                ['date', ...columns, 'detail'].map(key =>
                  h('th', { key }, QUICK_FIELDS[key] ? rawLabel(template, key) : word(key))
                )
              ),
            ]),
            h(
              'tbody',
              null,
              schedule.value.map(date => {
                const keyObj = panel.values.value[date]?.Key || {}
                const overrides = { ...(keyObj.Configs?.['DailyTask.json'] || {}) }
                for (const [field, alias] of Object.entries(QUICK_FIELDS)) {
                  if (keyObj[alias] != null) overrides[field] = keyObj[alias]
                }
                const child = FARM_CHILD[overrides['Which to Farm']]

                const saveQuick = async (field, value) => {
                  const edit = await request(
                    'GET',
                    query('/plan/configs', {
                      plan_id: panel.target.planId,
                      day: date,
                      locale: localeParam(),
                    })
                  )
                  const daily = edit.data.find(p => p.kind === 'daily')
                  const configs = Object.fromEntries(edit.data.map(p => [p.filename, p.overrides]))
                  const values = { ...daily.overrides }
                  if (value === null) delete values[field]
                  else values[field] = value
                  if (field === 'Which to Farm') {
                    const next = FARM_CHILD[value]
                    if (next) {
                      values[next] ??=
                        daily.values[next] ??
                        (next === 'Material Selection' ? 'Shell Credit' : 1)
                    } else {
                      for (const sibling of Object.values(FARM_CHILD)) delete values[sibling]
                    }
                  }
                  configs[daily.filename] = values
                  await savePlan(configs, date)
                }

                return h('tr', { key: date }, [
                  h('th', { scope: 'row' }, dayText(date)),
                  ...columns.map(col => {
                    const name = col === 'number' ? child : col
                    if (
                      !name ||
                      !defs[name] ||
                      (col === 'number' && name === 'Material Selection') ||
                      (col === 'Material Selection' && child !== col)
                    ) {
                      return h('td', { key: col }, '—')
                    }
                    const f = defs[name]
                    const value = overrides[name]

                    if (f.type === 'multi_selection') {
                      const summaryText =
                        value == null
                          ? word('inherit')
                          : value.length
                            ? value.map(v => rawLabel(template, v)).join(', ')
                            : word('nothing')
                      return h('td', { key: col }, [
                        h('details', { class: 'okww-quick-details' }, [
                          h('summary', null, summaryText),
                          h('div', { class: 'okww-quick-details-body' }, [
                            renderFieldControl(
                              template,
                              f,
                              value || [],
                              isLocked,
                              next => saveQuick(name, next),
                              true
                            ),
                            h(
                              antd.Button,
                              {
                                size: 'small',
                                disabled: isLocked,
                                onClick: () => void perform(() => saveQuick(name, null)),
                              },
                              { default: () => word('inherit') }
                            ),
                          ]),
                        ]),
                      ])
                    }

                    if (f.type === 'number') {
                      return h('td', { key: col }, [
                        renderFieldControl(
                          template,
                          f,
                          value,
                          isLocked,
                          next => saveQuick(name, next),
                          true
                        ),
                      ])
                    }

                    const selectOptions = [
                      { value: '', label: word('inherit') },
                      ...(f.type === 'bool' ? [true, false] : f.options || []).map(v => ({
                        value: String(v),
                        label:
                          typeof v === 'boolean' ? word(v ? 'on' : 'off') : rawLabel(template, v),
                      })),
                    ]
                    return h('td', { key: col }, [
                      h(antd.Select, {
                        size: 'middle',
                        class: 'okww-quick-select',
                        'aria-label': `${dayText(date)} ${rawLabel(template, name)}`,
                        value: value == null ? '' : String(value),
                        disabled: isLocked,
                        options: selectOptions,
                        onChange: next =>
                          void perform(() =>
                            saveQuick(
                              name,
                              next === '' ? null : f.type === 'bool' ? next === 'true' : next
                            )
                          ),
                      }),
                    ])
                  }),
                  h('td', { key: 'detail' }, [
                    h(
                      antd.Button,
                      {
                        size: 'middle',
                        disabled: isLocked,
                        onClick: () => {
                          if (pending.value) return
                          day.value = date
                          kind.value = 'daily'
                          detailed.value = true
                          void loadPlan()
                        },
                      },
                      { default: () => word('detail') }
                    ),
                  ]),
                ])
              })
            ),
          ]),
        ])
      }

      watch(
        () => [panel.configRevision.value, panel.locale.value],
        () => {
          void loadPlan()
        }
      )

      onMounted(() => {
        void loadPlan()
      })

      return () => {
        const currentData = panels.value.find(p => p.kind === kind.value)
        const dailyTemplate = panels.value.find(p => p.kind === 'daily')

        if (!detailed.value) {
          return h('div', { class: 'okww-panel' }, [
            h(
              ui.SectionCard,
              { variant: 'plain', title: word('showTable') },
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
                                  { size: 'small', onClick: () => void loadPlan() },
                                  { default: () => word('retry') }
                                ),
                            }
                          : undefined
                      )
                    : null,
                  renderQuickTable(dailyTemplate),
                  renderRecoveryActions(),
                ],
              }
            ),
          ])
        }

        const config =
          pending.value?.configs ||
          Object.fromEntries(panels.value.map(p => [p.filename, p.overrides]))
        const overrides = currentData ? config[currentData.filename] || {} : {}
        const group = groupFor(kind.value)
        const groupFields =
          group && currentData
            ? currentData.fields.filter(
                f =>
                  f.name === group.root ||
                  f.parent === group.root ||
                  group.members.includes(f.name)
              )
            : []
        const grouped = groupFields.some(f => Object.hasOwn(overrides, f.name))

        const fillGroup = next => {
          for (const field of groupFields) {
            if (activeField(field, { ...currentData.values, ...next })) {
              next[field.name] ??= currentData.values[field.name]
            }
          }
        }
        const write = next => savePlan({ ...config, [currentData.filename]: next })

        return h('div', { class: 'okww-panel' }, [
          h(
            ui.SectionCard,
            { variant: 'plain', title: word('detail') },
            {
              actions: () =>
                h(
                  antd.Button,
                  {
                    size: 'middle',
                    disabled: disabled.value,
                    onClick: () =>
                      void perform(async () => {
                        if (
                          pending.value &&
                          !(await panel.confirm({ message: word('discard') })).confirmed
                        ) {
                          return
                        }
                        await discardDraft()
                        detailed.value = false
                        await loadPlan()
                      }),
                  },
                  { default: () => word('showTable') }
                ),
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
                                { size: 'small', onClick: () => void loadPlan() },
                                { default: () => word('retry') }
                              ),
                          }
                        : undefined
                    )
                  : null,
                h(
                  antd.Form,
                  { layout: 'vertical', disabled: disabled.value },
                  {
                    default: () => [
                      h(
                        antd.Row,
                        { gutter: 24 },
                        {
                          default: () =>
                            h(
                              antd.Col,
                              { xs: 24, md: 12 },
                              {
                                default: () =>
                                  h(
                                    antd.FormItem,
                                    { label: word('date') },
                                    {
                                      default: () =>
                                        h(antd.Select, {
                                          size: 'large',
                                          value: day.value,
                                          disabled: disabled.value,
                                          options: schedule.value.map(k => ({
                                            value: k,
                                            label: dayText(k),
                                          })),
                                          onChange: nextDay =>
                                            void perform(async () => {
                                              if (
                                                pending.value &&
                                                !(
                                                  await panel.confirm({ message: word('discard') })
                                                ).confirmed
                                              ) {
                                                return
                                              }
                                              await discardDraft()
                                              day.value = nextDay
                                              await loadPlan()
                                            }),
                                        }),
                                    }
                                  ),
                              }
                            ),
                        }
                      ),
                      h(
                        antd.Tabs,
                        {
                          activeKey: kind.value,
                          onChange: activeKey => {
                            kind.value = String(activeKey)
                          },
                        },
                        {
                          default: () =>
                            PANEL_KINDS.map(k => h(antd.TabPane, { key: k, tab: word(k) })),
                        }
                      ),
                      currentData
                        ? [
                            group
                              ? h('div', { class: 'okww-switch-row' }, [
                                  h(ui.SwitchTile, {
                                    title: `${word(group.label)} · ${word('override')}`,
                                    checked: grouped,
                                    disabled: disabled.value,
                                    onChange: checked =>
                                      void perform(async () => {
                                        const next = { ...overrides }
                                        if (checked) fillGroup(next)
                                        else for (const field of groupFields) delete next[field.name]
                                        await write(next)
                                      }),
                                  }),
                                ])
                              : null,
                            h(
                              antd.Row,
                              { gutter: [24, 12] },
                              {
                                default: () =>
                                  (currentData.fields || [])
                                    .filter(f => {
                                      const inGroup = groupFields.includes(f)
                                      return (
                                        !(inGroup && !grouped) &&
                                        activeField(f, { ...currentData.values, ...overrides })
                                      )
                                    })
                                    .map(f => {
                                      const inGroup = groupFields.includes(f)
                                      const changed = Object.hasOwn(overrides, f.name)
                                      return h(
                                        antd.Col,
                                        { key: f.name, xs: 24, md: 12 },
                                        {
                                          default: () =>
                                            h('div', { class: 'okww-plan-field-card' }, [
                                              !inGroup
                                                ? h(
                                                    antd.Checkbox,
                                                    {
                                                      checked: changed,
                                                      disabled: disabled.value,
                                                      class: 'okww-override-check',
                                                      onChange: e =>
                                                        void perform(async () => {
                                                          const next = { ...overrides }
                                                          if (e.target.checked) {
                                                            next[f.name] =
                                                              currentData.values[f.name]
                                                          } else {
                                                            delete next[f.name]
                                                          }
                                                          await write(next)
                                                        }),
                                                    },
                                                    {
                                                      default: () =>
                                                        `${word('override')} · ${rawLabel(currentData, f.name)}`,
                                                    }
                                                  )
                                                : null,
                                              renderFieldControl(
                                                currentData,
                                                f,
                                                overrides[f.name] ?? currentData.values[f.name],
                                                !inGroup && !changed,
                                                val => {
                                                  const next = { ...overrides, [f.name]: val }
                                                  if (inGroup) fillGroup(next)
                                                  return write(next)
                                                },
                                                false
                                              ),
                                            ]),
                                        }
                                      )
                                    }),
                              }
                            ),
                          ]
                        : null,
                      renderRecoveryActions(),
                    ],
                  }
                ),
              ],
            }
          ),
        ])
      }
    },
  })
})()
