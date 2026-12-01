var __AUTO_MAS_PLUGIN_MODULE__ = (function () {
  const { vue, antd, ui } = globalThis.__AUTO_MAS_HOST__
  const { defineComponent, h, ref, reactive, computed, watch } = vue

  function query(path, parameters) {
    return path + '?' + new URLSearchParams(parameters)
  }

  return defineComponent({
    name: 'OkwwInstallPanel',
    props: {
      panel: { type: Object, required: true },
    },
    setup(props) {
      const panel = props.panel
      const inFlight = ref(0)
      const errorMsg = ref('')
      const candidates = ref([])
      const draft = reactive({ Name: '', RootPath: '' })

      const infoValues = computed(() => panel.values.value.Info || {})
      const disabled = computed(
        () => inFlight.value > 0 || panel.locked.value || panel.busy.value
      )

      function word(key) {
        return panel.t('panel.' + key)
      }

      function syncDraft() {
        draft.Name = infoValues.value.Name || ''
        draft.RootPath = infoValues.value.RootPath || ''
      }

      watch([infoValues, () => panel.configRevision.value], syncDraft, {
        immediate: true,
        deep: true,
      })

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

      async function saveField(key) {
        const previous = infoValues.value[key] || ''
        const next = String(draft[key] ?? '').trim()
        if (next === previous) return
        await perform(async () => {
          try {
            await commit([{ group: 'Info', field: key, value: next }])
          } catch (error) {
            draft[key] = previous
            throw error
          }
        })
      }

      async function saveRoot(path) {
        await commit([{ group: 'Info', field: 'RootPath', value: path }])
        draft.RootPath = path
        candidates.value = []
      }

      return () =>
        h('div', { class: 'okww-panel' }, [
          h(
            ui.SectionCard,
            { variant: 'plain', title: word('root') },
            {
              default: () => [
                errorMsg.value
                  ? h(antd.Alert, {
                      type: 'error',
                      showIcon: true,
                      message: errorMsg.value,
                      class: 'okww-alert',
                      role: 'alert',
                    })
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
                          default: () => [
                            h(
                              antd.Col,
                              { xs: 24, md: 12 },
                              {
                                default: () =>
                                  h(
                                    antd.FormItem,
                                    { label: word('name') },
                                    {
                                      default: () =>
                                        h(antd.Input, {
                                          size: 'large',
                                          value: draft.Name,
                                          disabled: disabled.value,
                                          'onUpdate:value': v => {
                                            draft.Name = v
                                          },
                                          onBlur: () => void saveField('Name'),
                                          onPressEnter: () => void saveField('Name'),
                                        }),
                                    }
                                  ),
                              }
                            ),
                            h(
                              antd.Col,
                              { xs: 24, md: 12 },
                              {
                                default: () =>
                                  h(
                                    antd.FormItem,
                                    { label: word('root') },
                                    {
                                      default: () =>
                                        h(antd.Input, {
                                          size: 'large',
                                          value: draft.RootPath,
                                          disabled: disabled.value,
                                          'onUpdate:value': v => {
                                            draft.RootPath = v
                                          },
                                          onBlur: () => void saveField('RootPath'),
                                          onPressEnter: () => void saveField('RootPath'),
                                        }),
                                    }
                                  ),
                              }
                            ),
                          ],
                        }
                      ),
                      h('div', { class: 'okww-toolbar' }, [
                        h(
                          antd.Button,
                          {
                            size: 'large',
                            type: 'primary',
                            disabled: disabled.value,
                            onClick: () =>
                              void perform(async () => {
                                const reply = await request(
                                  'GET',
                                  query('/discover', { scriptId: panel.target.scriptId })
                                )
                                candidates.value = reply.data || []
                                if (!candidates.value.length) throw new Error(word('noCandidates'))
                              }),
                          },
                          { default: () => word('discover') }
                        ),
                        h(
                          antd.Button,
                          {
                            size: 'large',
                            disabled: disabled.value,
                            onClick: () =>
                              void perform(async () => {
                                const chosen = await panel.pickPath({
                                  mode: 'folder',
                                  title: word('root'),
                                })
                                if (chosen.path) await saveRoot(chosen.path)
                                else if (chosen.code === 'unavailable') {
                                  throw new Error(word('typePath'))
                                }
                              }),
                          },
                          { default: () => word('folder') }
                        ),
                      ]),
                      candidates.value.length > 0
                        ? h(
                            'div',
                            { class: 'okww-choices okww-candidates' },
                            candidates.value.map(item =>
                              h(
                                antd.Button,
                                {
                                  key: item.path,
                                  size: 'large',
                                  disabled: disabled.value,
                                  onClick: () => void perform(() => saveRoot(item.path)),
                                },
                                { default: () => item.path }
                              )
                            )
                          )
                        : null,
                    ],
                  }
                ),
              ],
            }
          ),
        ])
    },
  })
})()
