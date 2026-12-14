<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { HistoryOutlined } from '@ant-design/icons-vue'
import type { PluginPanelContext } from '@auto-mas/host'
import { SectionCard } from '@auto-mas/ui'
import NativeConfigForm from '../../shared/NativeConfigForm.vue'
import { localeQuery, panelLabels, request, translator, userPath, type NativeConfig, type PanelKind } from '../../shared/nativeConfig'
import { blurPanel, type PanelSaves } from '../../shared/panelLeave'
import { useTaskConfigStore } from './useTaskConfigStore'
import ArgumentsConfig from './ArgumentsConfig.vue'

const props = defineProps<{ panel: PluginPanelContext; saves: PanelSaves; reload: number }>()
const panel = props.panel
const t = translator(panel)
const tab = ref<PanelKind | 'arguments'>('daily')
const { panels, drafts, loading, loadError, load, change: saveTask, clearNonFailedDrafts } = useTaskConfigStore(
  tab, props.saves,
  kind => request<NativeConfig>(panel, 'GET', userPath(panel) + `/task-config?kind=${kind}&locale=${localeQuery(panel)}`),
  (kind, name, value) => request(panel, 'PUT', userPath(panel) + '/task-config', { kind, values: { [name]: value } }),
)
const disabled = computed(() => panel.locked.value || panel.busy.value)

const panelFiles: Record<PanelKind, string> = {
  daily: 'DailyTask.json',
  echo: 'FarmEchoTask.json',
  nightmare: 'NightmareNestTask.json',
  combat: 'AutoCombatTask.json',
  character: 'Character Config.json',
  monthly: 'Monthly Card Config.json',
}
const navPanels = Object.keys(panelLabels) as PanelKind[]
const activeTitle = computed(() =>
  tab.value === 'arguments' ? t('core.edit.okwwArgumentsTab') : t(panelLabels[tab.value])
)
const activeFilename = computed(() =>
  tab.value === 'arguments' ? '' : panelFiles[tab.value]
)

const overlayEnabled = computed(() => {
  void panel.configRevision.value
  return panel.values.value.info?.if_quick_config !== false
})
const forcedExit = computed(() => {
  void panel.configRevision.value
  return tab.value === 'daily' && panel.values.value.Task?.IfCustomArguments !== true
})
const echoFieldOrder = [
  'Teleport to Boss', 'Boss Level', 'Which Weekly Boss to Teleport', 'Which Boss Challenge to Teleport',
  'Which Special Nightmare to Teleport', 'Repeat Farm Count', 'Boss', 'Combat Wait Time',
]
function echoPosition(name: string) {
  const index = echoFieldOrder.indexOf(name)
  return index < 0 ? echoFieldOrder.length : index
}
const active = computed(() => tab.value === 'arguments' ? undefined : panels[tab.value])
const fields = computed(() => (active.value?.fields ?? [])
  .filter(field => tab.value !== 'echo' || field.name !== 'Exit After Task')
  .sort((a, b) => tab.value === 'echo' ? echoPosition(a.name) - echoPosition(b.name) : 0)
  .map(field => forcedExit.value && field.name === 'Exit After Task' ? { ...field, disabled: true } : field))
const values = computed(() => ({
  ...active.value?.values,
  ...(tab.value !== 'arguments' && drafts[tab.value]),
  ...(forcedExit.value && { 'Exit After Task': true }),
}))
const hints = computed((): Record<string, string> => {
  if (tab.value === 'daily') return {
    'Exit After Task': t(forcedExit.value ? 'core.edit.okwwForcedExitHint' : 'core.edit.okwwDailyExitHint'),
  }
  if (tab.value === 'monthly') return {
    'Check Monthly Card': t('core.edit.okwwMonthlyCheckHint'),
    'Monthly Card Time': t('core.edit.okwwMonthlyTimeHint'),
  }
  return {}
})

watch(() => props.reload, clearNonFailedDrafts)
watch(() => [tab.value, panel.configRevision.value, panel.locale.value, props.reload], () => load(tab.value), { immediate: true })

async function switchTab(next: PanelKind | 'arguments') {
  if (next === tab.value) return
  await blurPanel()
  tab.value = next
}

function change(name: string, value: unknown) {
  const kind = tab.value
  if (kind === 'arguments' || disabled.value || !fields.value.some(field => field.name === name && !field.disabled)) return
  void saveTask(kind, name, value, () =>
    kind === 'daily' && name === 'Exit After Task' && panel.values.value.Task?.IfCustomArguments !== true)
}
</script>

<template>
  <SectionCard variant="plain" :title="t('core.edit.taskConfiguration')">
    <template v-if="panel.hasBackupTargets?.value" #actions>
      <a-button size="small" :disabled="disabled" @click="panel.openRestoreModal?.()">
        <template #icon><HistoryOutlined /></template>
        {{ t('restoreConfig') }}
      </a-button>
    </template>

    <div class="okww-editor-layout">
      <aside class="okww-editor-nav" role="navigation" :aria-label="t('core.edit.taskConfiguration')">
        <div class="okww-nav-group">
          <div class="okww-nav-group-title">{{ t('core.edit.taskConfiguration') }}</div>
          <button
            v-for="kind in navPanels"
            :key="kind"
            type="button"
            class="okww-nav-item"
            :class="{ 'okww-nav-item--active': tab === kind }"
            :aria-pressed="tab === kind"
            @click="switchTab(kind)"
          >
            <span class="okww-nav-item-name">{{ t(panelLabels[kind]) }}</span>
          </button>
          <button
            type="button"
            class="okww-nav-item"
            :class="{ 'okww-nav-item--active': tab === 'arguments' }"
            :aria-pressed="tab === 'arguments'"
            @click="switchTab('arguments')"
          >
            <span class="okww-nav-item-name">{{ t('core.edit.okwwArgumentsTab') }}</span>
          </button>
        </div>
      </aside>

      <div class="okww-editor-form">
        <header class="okww-form-header">
          <h4>{{ activeTitle }}</h4>
          <code v-if="activeFilename">{{ activeFilename }}</code>
        </header>

        <div class="okww-editor-content">
          <a-form layout="vertical">
            <KeepAlive>
              <ArgumentsConfig v-if="tab === 'arguments'" :panel="panel" :saves="saves" />
            </KeepAlive>
            <template v-if="tab !== 'arguments'">
              <a-alert v-if="loadError" type="error" show-icon :message="loadError">
                <template #action><a-button @click="load(tab)">{{ t('core.apiErrors.retry') }}</a-button></template>
              </a-alert>
              <a-spin :spinning="loading && !active" :delay="200">
                <a-typography-paragraph v-if="!overlayEnabled" type="secondary">{{ t('core.edit.okwwEchoOverlayOff') }}</a-typography-paragraph>
                <NativeConfigForm v-if="active" :key="tab" :drafts="saves.draftsFor(tab)" :panel="panel" :fields="fields" :labels="active.labels"
                  :hints="hints" :forced-fields="forcedExit ? ['Exit After Task'] : []"
                  :values="values" :disabled="disabled || Boolean(loadError)" @change="change" />
              </a-spin>
            </template>
          </a-form>
        </div>
      </div>
    </div>
  </SectionCard>
</template>
