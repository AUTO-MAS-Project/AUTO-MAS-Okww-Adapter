<script setup lang="ts">
import { computed, ref } from 'vue'
import { BasicInfoBlock, GameBindingBlock, NotifyBlock, ScriptHooksBlock, type BasicInfoExtraField } from '@auto-mas/blocks'
import { usePanel, type PluginPanelContext } from '@auto-mas/host'
import ConfigSource from '../features/user/ConfigSource.vue'
import TaskConfig from '../features/user/TaskConfig.vue'
import { translator } from '../shared/nativeConfig'
import { usePanelSaves } from '../shared/panelLeave'

const props = defineProps<{ panel: PluginPanelContext }>()
const panel = usePanel(props.panel)
const t = translator(panel)
const saves = usePanelSaves(panel)
const { failures } = saves
const imported = ref(0)
async function discard(key: string) {
  if (await saves.discard(key)) imported.value++
}
const extraFields = computed<BasicInfoExtraField[]>(() => [
  { field: 'id', type: 'text', label: t('core.edit.okwwLoginAccount'), hint: t('core.edit.okwwLoginAccountHint'), placeholder: t('core.edit.okwwLoginAccountPlaceholder'), grid: { xs: 24, md: 12, startRow: true } },
  { field: 'server', type: 'select', label: t('core.edit.gameResource'), placeholder: t('core.edit.pickResource'), grid: { xs: 24, md: 12 }, options: [
    { value: '官服', label: t('chinaServer') },
    { value: '国际服', label: t('globalServer') },
  ] },
])
</script>

<template>
  <div class="okww-page">
    <a-alert v-for="[key, failure] in failures" :key="key" type="error" show-icon :message="failure.message">
      <template #action>
        <a-space>
          <a-button :disabled="panel.locked.value || panel.busy.value" @click="failure.run">{{ t('retrySave') }}</a-button>
          <a-button :disabled="panel.locked.value || panel.busy.value" @click="discard(key)">{{ t('discardReload') }}</a-button>
        </a-space>
      </template>
    </a-alert>
    <BasicInfoBlock :panel="panel" :extra-fields="extraFields" />
    <GameBindingBlock :panel="panel" />
    <ConfigSource :panel="panel" :saves="saves" @imported="imported++" />
    <TaskConfig :panel="panel" :saves="saves" :reload="imported" />
    <ScriptHooksBlock :panel="panel" />
    <NotifyBlock :panel="panel" />
  </div>
</template>
