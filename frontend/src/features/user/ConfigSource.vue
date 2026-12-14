<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ImportOutlined } from '@ant-design/icons-vue'
import { ConfigSourceBlock } from '@auto-mas/blocks'
import { resolvePluginPopupContainer } from '@auto-mas/controls'
import type { PluginPanelContext } from '@auto-mas/host'
import { SectionCard } from '@auto-mas/ui'
import { request, translator, userPath } from '../../shared/nativeConfig'
import NativeSessionButton from '../../shared/NativeSessionButton.vue'
import { actionHint, canRunAction } from '../../shared/panelAction'
import type { PanelSaves } from '../../shared/panelLeave'

const props = defineProps<{ panel: PluginPanelContext; saves: PanelSaves }>()
const emit = defineEmits<{ imported: [] }>()
const panel = props.panel
const t = translator(panel)
const plans = ref<{ value: string; label: string }[]>([])
const planError = ref('')
const loading = ref(false)
const importing = ref(false)
const importHint = computed(() => actionHint(panel, 'import_native'))
const canEditNative = computed(() => Boolean(actionHint(panel, 'edit_native')))
const current = computed(() => String(props.saves.value('Info', 'PlanMode') ?? ''))
const base = computed(() => props.saves.value('Info', 'Base'))
const disabled = computed(() => panel.locked.value || panel.busy.value || importing.value)
const options = computed(() => {
  const result = [{ value: 'Fixed', label: t('core.plan.universal.fixed') }, ...plans.value]
  if (current.value && !result.some(item => item.value === current.value)) {
    result.push({ value: current.value, label: current.value })
  }
  return result
})
const sources = computed(() => [
  { value: 'shared', title: t('core.edit.script'), description: t('core.edit.useSharedScriptLevel'), icon: 'file' as const },
  { value: 'independent', title: t('core.edit.user'), description: t('core.edit.useThisUserS'), icon: 'database' as const },
  { value: 'native', title: t('core.edit.directControl'), description: t('core.edit.useExistingOkwwConfiguration'), icon: 'setting' as const },
])

async function loadPlans() {
  loading.value = true
  planError.value = ''
  try {
    plans.value = await request<typeof plans.value>(panel, 'GET', userPath(panel) + '/plans')
  } catch (error) {
    planError.value = String(error)
  } finally {
    loading.value = false
  }
}
watch(() => panel.target.userId, loadPlans, { immediate: true })

async function importNative() {
  if (importing.value) return
  const { confirmed } = await panel.confirm({
    title: t('importNative'),
    message: t('importConfirm'),
    danger: true,
  })
  if (!confirmed || disabled.value || !canRunAction(panel, 'import_native')) return
  importing.value = true
  try {
    const result = await props.saves.track(panel.runAction('action', 'import_native'))
    if (result === 'success') emit('imported')
  } catch (error) {
    panel.notify('error', error instanceof Error ? error.message : String(error))
  } finally {
    importing.value = false
  }
}
</script>

<template>
  <SectionCard variant="plain" :title="t('configSource')">
    <a-form layout="vertical">
      <a-form-item :label="t('core.plan.selectLabel')">
        <a-select size="large" :value="current || undefined" :options="options" :loading="loading" :disabled="disabled"
          :get-popup-container="resolvePluginPopupContainer" @change="(value: string) => saves.save('Info', 'PlanMode', value)" />
        <a-alert v-if="planError" class="okww-plan-error-alert" type="error" show-icon :message="planError">
          <template #action><a-button :loading="loading" @click="loadPlans">{{ t('core.apiErrors.retry') }}</a-button></template>
        </a-alert>
      </a-form-item>

      <ConfigSourceBlock :panel="panel" embedded :show-import="false"
        :base-binding="{ group: 'Info', field: 'Base' }" :quick-config-binding="{ group: 'Info', field: 'IfQuickConfig' }"
        :options="sources" :alert-message="t('core.edit.configSourceHintBase')" />

      <a-form-item v-if="(base === 'native' && canEditNative) || ((base === 'shared' || base === 'independent') && Boolean(importHint))" class="okww-import-row">
        <NativeSessionButton v-if="base === 'native'" :panel="panel" :extra-disabled="importing" />
        <a-button v-else :loading="importing || importHint?.state === 'busy'"
          :disabled="disabled || !canRunAction(panel, 'import_native')" @click="importNative">
          <template #icon><ImportOutlined /></template>
          {{ t('importNative') }}
        </a-button>
      </a-form-item>
    </a-form>
  </SectionCard>
</template>
