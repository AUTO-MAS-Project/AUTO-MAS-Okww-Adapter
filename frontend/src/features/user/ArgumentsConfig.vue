<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { PluginPanelContext } from '@auto-mas/host'
import { FieldLabelWithHint } from '@auto-mas/ui'
import { request, translator, userPath } from '../../shared/nativeConfig'
import type { PanelSaves } from '../../shared/panelLeave'

const props = defineProps<{ panel: PluginPanelContext; saves: PanelSaves }>()
const panel = props.panel
const t = translator(panel)
const drafts = props.saves.draftsFor<{ custom: boolean; arguments: string }>('arguments')
const preview = ref('')
const error = ref('')
const loading = ref(false)
const disabled = computed(() => panel.locked.value || panel.busy.value)
const custom = computed(() => {
  void panel.configRevision.value
  return drafts.startup?.custom ?? panel.values.value.Task?.IfCustomArguments === true
})
const argumentsText = computed(() => {
  void panel.configRevision.value
  return drafts.startup?.arguments ?? String(panel.values.value.Task?.CustomArguments ?? '')
})
watch(
  () => [custom.value, argumentsText.value, panel.configRevision.value] as const,
  ([custom, argumentsText], _, cleanup) => {
    let active = true
    loading.value = true
    error.value = ''
    const timer = setTimeout(async () => {
      try {
        const result = await request<{ arguments: string[] }>(panel, 'POST', userPath(panel) + '/startup-arguments', {
          custom, arguments: argumentsText,
        })
        if (active) preview.value = result.arguments.map(arg =>
          !arg || /[\s'"]/.test(arg) ? "'" + arg.replace(/'/g, "'\"'\"'") + "'" : arg
        ).join(' ')
      } catch (reason) {
        if (active) {
          preview.value = ''
          error.value = String(reason)
        }
      } finally {
        if (active) loading.value = false
      }
    }, 200)
    cleanup(() => { active = false; clearTimeout(timer) })
  },
  { immediate: true },
)

function save() {
  const snapshot = drafts.startup
  if (!snapshot || disabled.value) return
  return props.saves.submitConfig('startup-arguments', async () => {
    if (snapshot.custom) await request(panel, 'POST', userPath(panel) + '/startup-arguments', snapshot)
    return [
      { group: 'Task', field: 'IfCustomArguments', value: snapshot.custom },
      { group: 'Task', field: 'CustomArguments', value: snapshot.arguments },
    ]
  }, () => {
    if (drafts.startup === snapshot) delete drafts.startup
  }, () => { delete drafts.startup })
}

function stageArguments(value: string) {
  if (
    !props.saves.failures.value.has('startup-arguments')
    && panel.values.value.Task?.IfCustomArguments === true
    && String(panel.values.value.Task?.CustomArguments ?? '') === value
  ) {
    delete drafts.startup
  } else {
    drafts.startup = { custom: true, arguments: value }
  }
}

async function toggle(enabled: boolean) {
  if (enabled) {
    const { confirmed } = await panel.confirm({
      title: t('core.edit.okwwCustomArguments'),
      message: t('core.edit.okwwCustomArgumentsWarning'),
      danger: true,
    })
    if (!confirmed || disabled.value) return
  }
  drafts.startup = { custom: enabled, arguments: enabled ? preview.value : argumentsText.value }
  await save()
}
</script>

<template>
  <a-form-item :validate-status="error ? 'error' : undefined" :help="error || undefined">
    <template #label>
      <a-space wrap>
        <FieldLabelWithHint :text="t('core.edit.okwwDailyArgumentsExample')" :hint="t('core.edit.okwwArgumentsExampleHint')" variant="form" />
        <a-switch :checked="custom" :loading="loading" :disabled="disabled || (loading && !custom) || Boolean(error && !custom)"
          :aria-label="t('core.edit.okwwCustomArguments')" @change="(value: boolean) => toggle(value)" />
        <span>{{ t('core.edit.okwwCustomArguments') }}</span>
      </a-space>
    </template>
    <a-input v-if="custom" :value="argumentsText" :disabled="disabled" :placeholder="t('core.edit.okwwCustomArgumentsPlaceholder')"
      size="large" @update:value="stageArguments" @blur="save"
      @press-enter="($event.target as HTMLElement).blur()" />
    <a-input v-else :value="preview" size="large" readonly />
  </a-form-item>
</template>
