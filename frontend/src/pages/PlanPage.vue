<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ReloadOutlined } from '@ant-design/icons-vue'
import { usePanel, type PluginPanelContext } from '@auto-mas/host'
import PlanTable from '../features/plan/PlanTable.vue'
import PlanDetail from '../features/plan/PlanDetail.vue'
import { request, translator } from '../shared/nativeConfig'
import { blurPanel, usePanelSaves } from '../shared/panelLeave'
import { dayLabel, usePlanKey } from '../shared/planKey'

const props = defineProps<{ panel: PluginPanelContext }>()
const panel = usePanel(props.panel)
const t = translator(panel)
const saves = usePanelSaves(panel)
const editor = usePlanKey(panel, saves)
const { days } = editor
const { failures } = saves
const day = ref('')
const slot = ref('')
const slotError = ref('')
const slotLoading = ref(false)
const disabled = computed(() => panel.locked.value || panel.busy.value)
watch(() => panel.target.day, target => {
  day.value = target && days.value.includes(target) ? target : ''
}, { immediate: true })
watch(days, valid => {
  if (!valid.includes(day.value)) day.value = ''
})
let slotRequest = 0
async function loadSlot() {
  const current = ++slotRequest
  slotError.value = ''
  slotLoading.value = true
  try {
    const result = await request<{ currentSlot: string }>(panel, 'GET', `/editor/plan/${panel.target.planId}/current-slot`)
    if (current === slotRequest) slot.value = result.currentSlot
  } catch (error) {
    if (current === slotRequest) {
      slot.value = ''
      slotError.value = String(error)
    }
  } finally {
    if (current === slotRequest) slotLoading.value = false
  }
}
let slotScope = ''
watch([() => panel.target.planId, panel.configRevision], () => {
  const info = panel.values.value.Info
  const scope = [panel.target.planId, info?.Mode, info?.RotateDays].join(':')
  if (scope === slotScope) return
  slotScope = scope
  void loadSlot()
}, { immediate: true })

async function open(next: string) {
  await blurPanel()
  await saves.idle()
  if (failures.value.size) return
  day.value = next
}

async function discard(key: string) {
  if (await saves.discard(key) && day.value) await open('')
}
</script>

<template>
  <div class="okww-page">
    <a-alert v-for="[key, failure] in failures" :key="key" type="error" show-icon :message="failure.message">
      <template #action>
        <a-space>
          <a-button :disabled="disabled" @click="failure.run">{{ t('retrySave') }}</a-button>
          <a-button :disabled="disabled" @click="discard(key)">
            {{ t(day ? 'core.plan.discardAndBack' : 'discardReload') }}
          </a-button>
        </a-space>
      </template>
    </a-alert>
    <a-alert v-if="slotError" type="error" show-icon :message="slotError">
      <template #action><a-button @click="loadSlot">{{ t('core.apiErrors.retry') }}</a-button></template>
    </a-alert>
    <PlanDetail v-if="day" :panel="panel" :editor="editor" :day="day" :current-slot="slot" @open="open" />
    <section v-else class="okww-stack">
      <div class="okww-plan-toolbar">
        <a-tag v-if="slot && days.length > 1" color="blue">
          {{ t('plan.currentSlot', { day: dayLabel(slot, t) }) }}
        </a-tag>
        <a-button size="small" :loading="slotLoading" :disabled="disabled" @click="loadSlot">
          <template #icon><ReloadOutlined /></template>
          {{ t('plan.reload') }}
        </a-button>
      </div>
      <PlanTable :panel="panel" :editor="editor" :current-slot="slot" @open="open" />
    </section>
  </div>
</template>
