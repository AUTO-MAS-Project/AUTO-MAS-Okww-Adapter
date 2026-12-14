<template>
  <a-table
    class="okww-plan-table"
    size="small"
    table-layout="fixed"
    row-key="day"
    :columns="columns"
    :data-source="days.map(day => ({ day }))"
    :pagination="false"
    :row-class-name="({ day }: { day: string }) => day === currentSlot ? 'okww-current-row' : ''"
    :scroll="{ x: 944 }"
    bordered
  >
    <template #bodyCell="{ column, record }">
      <span v-if="column.key === 'day'" class="okww-day">{{ label(record.day) }}</span>
      <a-button
        v-else-if="column.key === 'detail'"
        type="link"
        size="small"
        @click="emit('open', record.day)"
        >{{
          incompleteFarmTarget(record.day)
            ? t('core.plan.okww.incompleteFarmTarget')
            : t('core.plan.oknte.detail')
        }}</a-button
      >
      <span v-else-if="notApplicable(record.day, column.key)" class="not-applicable">—</span>
      <a-input-number
        v-else-if="column.key === 'number'"
        :value="number(record.day)"
        class="plan-field"
        :bordered="false"
        :min="1"
        :max="99"
        :precision="0"
        :disabled="disabled"
        :placeholder="t('core.plan.oknte.inheritShort')"
        :aria-label="`${label(record.day)} ${column.title}`"
        @change="(value: number | null) => saveStageIndex(record.day, value)"
      />
      <a-popover
        v-else-if="column.key === 'AdditionalTasks'"
        trigger="click"
        placement="bottomRight"
        :get-popup-container="resolvePluginPopupContainer"
      >
        <template #content>
          <div class="additional-task-editor">
            <a-checkbox-group
              :value="key(record.day).AdditionalTasks ?? []"
              :disabled="disabled"
              class="additional-task-options"
              @change="(tasks: unknown) => save(record.day, 'AdditionalTasks', tasks)"
            >
              <a-checkbox
                v-for="task in additionalTaskOptions"
                :key="task.value"
                :value="task.value"
                >{{ task.label }}</a-checkbox
              >
            </a-checkbox-group>
            <div class="additional-task-footer">
              <a-button
                type="text"
                size="small"
                class="inherit-option"
                :disabled="disabled"
                @click="save(record.day, 'AdditionalTasks', null)"
                >{{ t('core.plan.oknte.inheritShort') }}</a-button
              >
            </div>
          </div>
        </template>
        <a-button
          type="text"
          :disabled="disabled"
          class="plan-field additional-task-trigger"
          :class="{ 'inherit-option': key(record.day).AdditionalTasks == null }"
        >
          <span class="additional-task-summary">{{ additionalTaskSummary(record.day) }}</span>
          <DownOutlined />
        </a-button>
      </a-popover>
      <a-select
        v-else
        :get-popup-container="resolvePluginPopupContainer"
        :value="value(record.day, column.key)"
        :options="options(column.key)"
        :disabled="disabled"
        :bordered="false"
        :allow-clear="column.key !== 'MaterialSelection'"
        :placeholder="t('core.plan.oknte.inheritShort')"
        class="plan-field"
        :class="{ 'plan-field--inherited': value(record.day, column.key) === '__inherit' }"
        :aria-label="`${label(record.day)} ${column.title}`"
        @change="(value: any) => save(record.day, column.key, value)"
      >
        <template #option="{ value: optionValue, label: optionLabel }">
          <span :class="{ 'inherit-option': optionValue === '__inherit' }">{{ optionLabel }}</span>
        </template>
      </a-select>
    </template>
  </a-table>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import { DownOutlined } from '@ant-design/icons-vue'
import { resolvePluginPopupContainer } from '@auto-mas/controls'
import type { PluginPanelContext } from '@auto-mas/host'
import { nativeLabel, translator, type Values } from '../../shared/nativeConfig'
import { dayLabel, type PlanKeyEditor } from '../../shared/planKey'

const props = defineProps<{ panel: PluginPanelContext; editor: PlanKeyEditor; currentSlot: string }>()
const emit = defineEmits<{ open: [day: string] }>()
const t = translator(props.panel)
const days = props.editor.days
const disabled = computed(() => props.panel.locked.value || props.panel.busy.value)
const additionalTasks = [
  ['Check Weekly Garden', 'garden'],
  ['Auto Farm all Nightmare Nest', 'nightmare'],
  ['Merge Echo If discarded > 1000', 'merge'],
  ['Teleport and Farm 4C Echo', 'echo'],
] as const
const option = (value: string) => ({ value, label: nativeLabel(t, {}, value, true) })
const additionalTaskOptions = computed(() => additionalTasks.map(([value, summary]) => ({
  ...option(value), shortLabelKey: 'core.plan.okww.taskSummary.' + summary,
})))
const columns = computed(() =>
  [
    { title: t('core.plan.oknte.date'), key: 'day', width: 64 },
    { title: t('core.plan.okww.farm'), key: 'WhichToFarm', width: 136 },
    { title: t('core.plan.okww.number'), key: 'number', width: 104 },
    { title: t('core.plan.okww.material'), key: 'MaterialSelection', width: 136 },
    {
      title: t('core.plan.okww.nightmare'),
      key: 'FarmNightmareNestForDailyEcho',
      width: 144,
    },
    { title: t('core.plan.okww.additional'), key: 'AdditionalTasks', width: 260 },
    { title: t('core.plan.oknte.detail'), key: 'detail', width: 100 },
  ].map(column => ({ ...column, align: 'center' as const }))
)
const label = (day: string) => dayLabel(day, t)
const key = props.editor.read
function value(day: string, field: string) {
  const result = key(day)[field]
  if (field === 'FarmNightmareNestForDailyEcho') {
    return result == null ? '__inherit' : String(result)
  }
  return result ?? undefined
}
const farmTargets = {
  'Tacet Suppression': { field: 'WhichTacetSuppressionToFarm', fallback: 1 },
  'Forgery Challenge': { field: 'WhichForgeryChallengeToFarm', fallback: 1 },
  'Simulation Challenge': { field: 'MaterialSelection', fallback: 'Shell Credit' },
}
function farmTarget(mode: unknown) {
  return typeof mode === 'string' ? farmTargets[mode as keyof typeof farmTargets] : undefined
}
function incompleteFarmTarget(day: string) {
  const fields = key(day)
  const target = farmTarget(fields.WhichToFarm)
  if (target) return fields[target.field] == null
  return (
    fields.WhichToFarm == null &&
    Object.values(farmTargets).some(({ field }) => fields[field] != null)
  )
}
function numberField(day: string) {
  const field = farmTarget(value(day, 'WhichToFarm'))?.field
  return field && field !== 'MaterialSelection' ? field : ''
}
function notApplicable(day: string, field: string) {
  return field === 'number'
    ? !numberField(day)
    : field === 'MaterialSelection' && value(day, 'WhichToFarm') !== 'Simulation Challenge'
}
function number(day: string) {
  return key(day)[numberField(day)] ?? undefined
}
function saveStageIndex(day: string, value: number | null) {
  if (value !== null && Number.isInteger(value) && value >= 1 && value <= 99)
    return save(day, numberField(day), value)
}
function additionalTaskSummary(day: string) {
  const tasks = key(day).AdditionalTasks as string[] | null
  if (tasks == null) return t('core.plan.oknte.inheritShort')
  if (!tasks.length) return t('core.plan.oknte.off')
  return additionalTaskOptions.value
    .filter(task => tasks.includes(task.value))
    .map(task => t(task.shortLabelKey))
    .join('、')
}
function options(field: string) {
  return field === 'WhichToFarm'
    ? Object.keys(farmTargets).map(option)
    : field === 'MaterialSelection'
      ? ['Resonator EXP', 'Weapon EXP', 'Shell Credit'].map(option)
      : [
          { label: t('core.plan.oknte.inheritShort'), value: '__inherit' },
          { label: t('core.plan.oknte.on'), value: 'true' },
          { label: t('core.plan.oknte.off'), value: 'false' },
        ]
}
function save(day: string, field: string, input: unknown) {
  if (!field || disabled.value) return
  const changes: Values = {
    [field]: field === 'FarmNightmareNestForDailyEcho'
      ? input == null || input === '__inherit' ? null : input === 'true'
      : input ?? null,
  }
  if (field === 'WhichToFarm') {
    const target = farmTarget(input)
    if (target) changes[target.field] = key(day)[target.field] ?? target.fallback
    else for (const item of Object.values(farmTargets)) changes[item.field] = null
  }
  return props.editor.patchFields(day, changes)
}
</script>
