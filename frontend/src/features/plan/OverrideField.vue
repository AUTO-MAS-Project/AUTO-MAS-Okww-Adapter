<template>
  <a-form-item
    class="override-item"
    :class="{ 'override-item--label-only': !field || !overridden }"
  >
    <template #label>
      <a-space wrap>
        <span>{{ field ? label(field.name) : title }}</span>
        <a-button
          v-if="!grouped"
          :type="overridden ? 'primary' : 'default'"
          size="small"
          :aria-pressed="overridden"
          :disabled="disabled"
          @click="field ? (overridden ? emit('inherit') : emit('set', defaultValue)) : emit('toggle')"
          >{{ t(overridden ? 'core.plan.oknte.overridden' : 'core.plan.oknte.inherit') }}</a-button
        >
        <slot name="actions" />
      </a-space>
    </template>
    <template v-if="field && overridden">
      <a-switch
        v-if="field.type === 'bool'"
        :checked="value === true"
        :disabled="disabled"
        @change="(value: unknown) => emit('set', value)"
      />
      <a-input-number
        v-else-if="field.type === 'number'"
        :value="Number(value)"
        :min="field.minimum ?? undefined"
        :max="field.maximum ?? undefined"
        :precision="field.integer ? 0 : undefined"
        :disabled="disabled"
        class="override-input"
        @change="(value: number | string | null) => value !== null && emit('set', Number(value))"
      />
      <a-checkbox-group
        class="native-checkboxes"
        v-else-if="field.type === 'multi_selection'"
        :value="value as string[]"
        :options="(field.options ?? []).map(value => ({ value, label: optionLabel(value) }))"
        :disabled="disabled"
        @change="emit('set', $event)"
      />
      <a-select
        v-else-if="field.type === 'select'"
        :get-popup-container="resolvePluginPopupContainer"
        :value="value as string"
        :options="field.options?.map(value => ({ value, label: optionLabel(value) }))"
        :disabled="disabled"
        class="override-input"
        @change="(value: unknown) => emit('set', value)"
      />
      <a-input
        v-else-if="field.type === 'string'"
        v-model:value="stringDraft"
        :disabled="disabled"
        @blur="saveString"
        @press-enter="($event.target as HTMLElement).blur()"
      />
      <template v-else>
        <a-textarea
          v-model:value="jsonDraft"
          :disabled="disabled"
          :auto-size="{ minRows: 2, maxRows: 8 }"
          @blur="saveJson"
        />
        <span v-if="jsonError" role="alert">{{ t('core.plan.oknte.invalidJson') }}</span>
      </template>
    </template>
  </a-form-item>
</template>
<script setup lang="ts">
import { ref, watch } from 'vue'
import { resolvePluginPopupContainer } from '@auto-mas/controls'
import type { PluginPanelContext } from '@auto-mas/host'
import { nativeLabel, translator, type NativeConfigField } from '../../shared/nativeConfig'
const props = defineProps<{
  panel: PluginPanelContext
  title?: string
  field?: NativeConfigField
  grouped?: boolean
  labels?: Record<string, string>
  defaultValue?: unknown
  value?: unknown
  overridden: boolean
  disabled: boolean
}>()
const emit = defineEmits<{ set: [value: unknown]; inherit: []; toggle: [] }>()
const t = translator(props.panel)
const stringDraft = ref('')
const jsonDraft = ref('')
const jsonError = ref(false)
watch(
  () => props.value,
  value => {
    stringDraft.value = String(value ?? '')
    jsonDraft.value = JSON.stringify(value, null, 2) ?? ''
    jsonError.value = false
  },
  { immediate: true }
)
function label(name: string) {
  return nativeLabel(t, props.labels ?? {}, name)
}
function optionLabel(value: string) {
  return nativeLabel(t, props.labels ?? {}, value, true)
}
function saveString() {
  if (stringDraft.value !== String(props.value ?? '')) emit('set', stringDraft.value)
}
function saveJson() {
  try {
    const value: unknown = JSON.parse(jsonDraft.value)
    jsonError.value = false
    if (JSON.stringify(value) !== JSON.stringify(props.value)) emit('set', value)
  } catch {
    jsonError.value = true
  }
}
</script>

