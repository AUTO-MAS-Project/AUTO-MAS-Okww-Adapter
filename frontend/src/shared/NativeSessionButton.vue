<script setup lang="ts">
import { computed } from 'vue'
import { SettingOutlined } from '@ant-design/icons-vue'
import type { PluginPanelContext } from '@auto-mas/host'
import { translator } from './nativeConfig'
import { actionHint, canRunAction } from './panelAction'

const props = defineProps<{ panel: PluginPanelContext; extraDisabled?: boolean }>()
const hint = computed(() => actionHint(props.panel, 'edit_native'))
const t = translator(props.panel)
</script>

<template>
  <a-button v-if="hint" type="primary" ghost
    :loading="panel.nativeSessionLoading?.value || hint.state === 'busy'"
    :disabled="extraDisabled || panel.locked.value || panel.busy.value || panel.nativeSessionActive?.value || panel.nativeSessionLoading?.value || !canRunAction(panel, 'edit_native')"
    @click="panel.startNativeSession?.()">
    <template #icon><SettingOutlined /></template>
    {{ panel.nativeSessionActive?.value ? t('configuring') : t('openConfigWindow', { script: panel.scriptType?.value || 'OK-WW' }) }}
  </a-button>
</template>
