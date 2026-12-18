<template>
  <div class="native-config-shell">
    <div class="native-config-fields">
      <div
        v-for="field in visibleFields"
        :key="field.name"
        class="native-config-field"
        :class="{ 'native-config-field--multiple': field.type === 'multi_selection' }"
      >
        <a-form-item
          :label="label(field.name)"
          :validate-status="errors[field.name] ? 'error' : undefined"
          :help="errors[field.name]"
        >
          <template v-if="hints[field.name] || field.disabled" #extra>
            <div v-if="hints[field.name]">{{ hints[field.name] }}</div>
            <div v-if="field.disabled && !forcedFields.includes(field.name)">{{ t('core.edit.okwwPlanManaged') }}</div>
          </template>
          <a-switch
            v-if="field.type === 'bool'"
            :aria-label="label(field.name)"
            :checked="values[field.name] === true"
            :disabled="disabled || field.disabled"
            @update:checked="(checked: boolean | string | number) => emit('change', field.name, checked === true)"
          />
          <DeclarativeControl
            v-else-if="field.type === 'select'"
            compact
            component="select"
            :label="label(field.name)"
            :model-value="values[field.name]"
            :disabled="disabled || field.disabled"
            :options="optionsFor(field)"
            :get-popup-container="resolvePluginPopupContainer"
            @update:model-value="emit('change', field.name, $event)"
          />
          <a-checkbox-group
            class="native-checkboxes"
            v-else-if="field.type === 'multi_selection'"
            :value="values[field.name] as string[]"
            :disabled="disabled || field.disabled"
            :options="optionsFor(field)"
            @change="(value: unknown) => emit('change', field.name, value)"
          />
          <DeclarativeControl
            v-else-if="field.type === 'number'"
            component="number"
            compact
            :model-value="Number(values[field.name])"
            :min="field.minimum"
            :max="field.maximum"
            :precision="field.integer ? 0 : undefined"
            :disabled="disabled || field.disabled"
            @update:model-value="$event !== null && emit('change', field.name, Number($event))"
          />
          <a-input
            v-else-if="field.type === 'string'"
            :value="drafts[field.name] ?? String(values[field.name] ?? '')"
            :disabled="disabled || field.disabled"
            @update:value="drafts[field.name] = $event"
            @blur="saveText(field)"
          />
          <a-textarea
            v-else
            :value="drafts[field.name] ?? JSON.stringify(values[field.name], null, 2)"
            :disabled="disabled || field.disabled"
            :auto-size="{ minRows: 2, maxRows: 8 }"
            @update:value="drafts[field.name] = $event"
            @blur="saveText(field)"
          />
        </a-form-item>
      </div>
    </div>
  </div>
</template>
<script setup lang="ts">
import { computed, reactive } from 'vue'
import type { PluginPanelContext } from '@auto-mas/host'
import { DeclarativeControl, resolvePluginPopupContainer } from '@auto-mas/controls'
import { nativeLabel, translator, type NativeConfigField } from './nativeConfig'
const props = withDefaults(
  defineProps<{
    drafts: Record<string, string>
    hints?: Record<string, string>
    forcedFields?: string[]
    labels: Record<string, string>
    fields: NativeConfigField[]
    values: Record<string, unknown>
    disabled: boolean
    panel: PluginPanelContext
  }>(),
  { hints: () => ({}), forcedFields: () => [] }
)
const emit = defineEmits<{ change: [name: string, value: unknown] }>()
const t = translator(props.panel)
const drafts = props.drafts
const errors = reactive<Record<string, string>>({})
const visibleFields = computed(() =>
  props.fields.filter(
    field => !field.parent || field.choices?.includes(String(props.values[field.parent]))
  )
)
function label(name: string) {
  return nativeLabel(t, props.labels, name)
}
function optionsFor(field: NativeConfigField) {
  return (field.options ?? []).map(value => ({
    value,
    label: nativeLabel(t, props.labels, value, true),
  }))
}
function saveText({ name, type, disabled }: NativeConfigField) {
  const text = drafts[name]
  if (text === undefined || disabled || props.disabled || props.panel.locked.value || props.panel.busy.value) return
  let value: unknown = text
  if (type === 'json') {
    try {
      value = JSON.parse(text)
      errors[name] = ''
    } catch {
      errors[name] = t('core.plan.oknte.invalidJson')
      return
    }
  }
  delete drafts[name]
  emit('change', name, value)
}
</script>
