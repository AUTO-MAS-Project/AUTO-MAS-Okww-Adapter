<template>
  <section class="okww-stack">
    <header class="okww-detail-header">
      <div class="okww-detail-title">
        <h3>{{ editor.days.value.length > 1 ? t('core.plan.oknte.detail') : `${t('core.plan.oknte.detail')} — ${dayLabel(day, t)}` }}</h3>
        <a-select v-if="editor.days.value.length > 1" size="small" :value="day"
          :get-popup-container="resolvePluginPopupContainer"
          :options="editor.days.value.map(value => ({ value, label: dayLabel(value, t) }))"
          @change="(value: string) => emit('open', value)" />
        <a-tag v-if="day === currentSlot && editor.days.value.length > 1" color="blue">
          {{ t('plan.currentSlotBadge') }}
        </a-tag>
      </div>
      <a-space wrap>
        <a-button size="small" @click="emit('open', '')">
          <template #icon><ArrowLeftOutlined /></template>
          {{ t('plan.backToOverview') }}
        </a-button>
        <a-button size="small" danger :disabled="disabled || !hasOverrides" @click="resetDay">
          <template #icon><UndoOutlined /></template>
          {{ t('plan.clearDay') }}
        </a-button>
      </a-space>
    </header>

    <a-alert type="info" show-icon :message="t('core.plan.oknte.inheritanceHint')" />
    <a-alert v-if="error" type="error" show-icon :message="error">
      <template #action>
        <a-button :loading="loading" @click="load">
          {{ t('core.apiErrors.retry') }}
        </a-button>
      </template>
    </a-alert>

    <a-spin :spinning="loading">
      <div class="okww-editor-layout">
        <aside class="okww-editor-nav" role="navigation" :aria-label="t('core.edit.taskConfiguration')">
          <div class="okww-nav-group">
            <div class="okww-nav-group-title">{{ t('core.edit.taskConfiguration') }}</div>
            <button
              v-for="item in panels"
              :key="item.filename"
              type="button"
              class="okww-nav-item"
              :class="{ 'okww-nav-item--active': selected === item.filename }"
              :aria-pressed="selected === item.filename"
              @click="selected = item.filename"
            >
              <span class="okww-nav-item-name">{{ panelLabel(item.kind) }}</span>
            </button>
          </div>
        </aside>

        <div class="okww-editor-form">
          <header v-if="activePanel" class="okww-form-header">
            <h4>{{ panelLabel(activePanel.kind) }}</h4>
            <code>{{ activePanel.filename }}</code>
          </header>

          <a-form
            :key="day + ':' + selected"
            layout="vertical"
            class="okww-editor-content"
            tabindex="0"
            :aria-label="activePanel && panelLabel(activePanel.kind)"
          >
            <OverrideField
              v-if="targetGroup"
              :panel="panel"
              :drafts="textDrafts"
              :title="t(targetGroup.label)"
              :overridden="targetOverridden"
              :disabled="disabled"
              @toggle="toggleTarget"
            >
              <template v-if="targetIncomplete" #actions>
                <a-button size="small" type="link" :disabled="disabled" @click="completeTarget">
                  {{ t('core.plan.okww.completeTarget') }}
                </a-button>
              </template>
            </OverrideField>
            <OverrideField
              v-for="field in visibleFields"
              :key="field.name"
              :panel="panel"
              :field="field"
              :drafts="textDrafts"
              :grouped="isTargetField(field.name)"
              :labels="activePanel?.labels ?? {}"
              :default-value="activePanel?.values[field.name]"
              :value="
                overrides[field.name] ??
                (isTargetField(field.name) ? targetDefaults[field.name] : undefined)
              "
              :overridden="isTargetField(field.name) || field.name in overrides"
              :disabled="disabled"
              @set="change(field.name, $event)"
              @inherit="change(field.name, undefined)"
            />
          </a-form>
        </div>
      </div>
    </a-spin>
  </section>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowLeftOutlined, UndoOutlined } from '@ant-design/icons-vue'
import { resolvePluginPopupContainer } from '@auto-mas/controls'
import type { PluginPanelContext } from '@auto-mas/host'
import { localeQuery, panelLabels, request, translator, type PlanConfig, type NativeConfigField, type Values } from '../../shared/nativeConfig'
import { dayLabel, type PlanKeyEditor } from '../../shared/planKey'
import OverrideField from './OverrideField.vue'

const props = defineProps<{
  panel: PluginPanelContext
  editor: PlanKeyEditor
  day: string
  currentSlot: string
}>()
const emit = defineEmits<{ open: [day: string] }>()
const t = translator(props.panel)
const panels = ref<PlanConfig[]>([])
const selected = ref('')
const loading = ref(false)
const error = ref('')
const disabled = computed(() => loading.value || Boolean(error.value) || props.panel.locked.value || props.panel.busy.value)
const hasOverrides = computed(() => props.editor.hasOverrides(props.day))
const activePanel = computed(() => panels.value.find(panel => panel.filename === selected.value))
const textDrafts = computed(() => props.editor.draftsFor(props.day + ':' + selected.value))
const overrides = computed(() => props.editor.overrides(props.day, selected.value))
const targetGroup = computed(() => {
  if (activePanel.value?.kind === 'echo') {
    return { root: 'Teleport to Boss', label: 'core.plan.okww.bossTarget', always: ['Boss'] }
  }
  if (activePanel.value?.kind === 'daily') {
    return { root: 'Which to Farm', label: 'core.plan.okww.farm', always: [] }
  }
  return null
})
const targetDefaults = computed(() => activePanel.value?.values ?? {})
const targetFields = computed(() => {
  const group = targetGroup.value
  if (!group || !activePanel.value) return []
  const fields = activePanel.value.fields
  return [
    ...fields.filter(field => field.name === group.root),
    ...fields.filter(field => field.parent === group.root && field.name !== 'Boss Level'),
    ...fields.filter(field => field.parent === group.root && field.name === 'Boss Level'),
    ...fields.filter(field => group.always.includes(field.name)),
  ]
})
const targetOverridden = computed(() =>
  targetFields.value.some(field => field.name in overrides.value)
)
const targetIncomplete = computed(
  () =>
    targetOverridden.value &&
    targetFields.value.some(
      field => targetFieldActive(field, overrides.value) && overrides.value[field.name] == null
    )
)
function isTargetField(name: string) {
  return targetFields.value.some(field => field.name === name)
}
const visibleFields = computed(() => {
  const independent = activePanel.value?.fields.filter(field => !isTargetField(field.name)) ?? []
  const fields = targetOverridden.value ? [...targetFields.value, ...independent] : independent
  return fields.filter(field => targetFieldActive(field, overrides.value))
})
function panelLabel(kind: keyof typeof panelLabels) {
  return t(panelLabels[kind])
}
async function resetDay() {
  if (disabled.value || !hasOverrides.value) return
  const { confirmed } = await props.panel.confirm({ message: t('plan.confirmClearDay'), danger: true })
  if (confirmed && !disabled.value && await props.editor.clearDay(props.day)) {
    for (const item of panels.value) {
      const group = props.editor.draftsFor(props.day + ':' + item.filename)
      for (const key of Object.keys(group)) delete group[key]
    }
  }
}
function change(name: string, value: unknown) {
  const next = { ...overrides.value }
  if (value === undefined) {
    delete next[name]
    delete textDrafts.value[name]
  } else next[name] = value
  if (isTargetField(name)) fillTarget(next)
  savePanel(next)
}
function targetFieldActive(field: NativeConfigField, values: Record<string, unknown>) {
  return (
    !field.parent ||
    field.choices?.includes(String(values[field.parent] ?? targetDefaults.value[field.parent]))
  )
}
function fillTarget(next: Record<string, unknown>) {
  for (const field of targetFields.value) {
    if (targetFieldActive(field, next)) next[field.name] ??= targetDefaults.value[field.name]
  }
}
function completeTarget() {
  const next = { ...overrides.value }
  fillTarget(next)
  savePanel(next)
}
function toggleTarget() {
  const next = { ...overrides.value }
  if (targetOverridden.value) {
    for (const field of targetFields.value) delete next[field.name]
  } else {
    fillTarget(next)
  }
  savePanel(next)
}
function savePanel(next: Values) {
  if (disabled.value) return
  const changes: Values = {}
  for (const field of new Set([...Object.keys(next), ...Object.keys(overrides.value)])) {
    if (JSON.stringify(next[field]) !== JSON.stringify(overrides.value[field])) {
      changes[field] = next[field]
    }
  }
  if (Object.keys(changes).length) void props.editor.patchOverrides(props.day, selected.value, changes)
}

let generation = 0
async function load() {
  const current = ++generation
  loading.value = true
  error.value = ''
  const panel = props.panel
  try {
    const result = await request<{ data: PlanConfig[] }>(panel, 'GET',
      `/editor/plan/${panel.target.planId}/configs?day=${encodeURIComponent(props.day)}&locale=${localeQuery(panel)}`)
    if (current !== generation) return
    panels.value = result.data
    if (!panels.value.some(panel => panel.filename === selected.value)) selected.value = panels.value[0]?.filename ?? ''
  } catch (reason) {
    if (current === generation) error.value = String(reason)
  } finally {
    if (current === generation) loading.value = false
  }
}
watch(() => [props.day, props.panel.locale.value], load, { immediate: true })
</script>
