<template>
  <a-col :xs="24" :md="12">
    <a-form-item>
      <template #label>
        <FieldLabelWithHint
          :text="t('core.edit.okwwAccountSwitchMethod')"
          :hint="t('core.edit.okwwAccountSwitchHint')"
          variant="form"
        />
      </template>
      <a-select
        size="large"
        :value="modelValue"
        :disabled="disabled"
        :get-popup-container="resolvePluginPopupContainer"
        option-label-prop="label"
        @change="emit('save', $event)"
      >
        <a-select-option
          v-for="option in options"
          :key="option.value"
          :value="option.value"
          :label="t(option.label)"
          :disabled="option.value === 'MAS' && !gameEnabled"
          title=""
        >
          <a-tooltip
            :title="
              t(
                option.value === 'MAS' && !gameEnabled
                  ? 'core.edit.okwwMasSwitchRequiresGame'
                  : option.hint
              )
            "
            placement="left"
            :get-popup-container="resolvePluginPopupContainer"
            :mouse-enter-delay="0.3"
          >
            <span class="okww-switch-option">{{ t(option.label) }}</span>
          </a-tooltip>
        </a-select-option>
      </a-select>
      <span v-if="!gameEnabled && modelValue === 'MAS'" class="okww-control-hint">
        {{ t('core.edit.okwwMasSwitchRequiresGame') }}
      </span>
      <span v-else-if="modelValue === 'MAS'" class="okww-control-hint">
        {{ t('core.edit.accountSwitch16x9ArgHint', { p0: '-Res=1920x1080' }) }}
      </span>
    </a-form-item>
  </a-col>
</template>

<script setup lang="ts">
import { resolvePluginPopupContainer } from '@auto-mas/controls'
import type { PluginPanelContext } from '@auto-mas/host'
import { FieldLabelWithHint } from '@auto-mas/ui'
import { translator } from '../../shared/nativeConfig'

const props = defineProps<{ panel: PluginPanelContext; gameEnabled: boolean; modelValue?: string; disabled: boolean }>()
const emit = defineEmits<{ save: [value: string] }>()
const t = translator(props.panel)

const options = [
  { value: 'NONE', label: 'core.edit.okwwSwitchOff', hint: 'core.edit.okwwSwitchOffHint' },
  { value: 'MAS', label: 'core.edit.okwwMasRecommended', hint: 'core.edit.okwwMasSwitchHint' },
  {
    value: 'OKWW_SINGLE',
    label: 'core.edit.okwwSingleSwitch',
    hint: 'core.edit.okwwSingleSwitchHint',
  },
  { value: 'OKWW', label: 'core.edit.okwwNativeSwitch', hint: 'core.edit.okwwBatchSwitchHint' },
]
</script>
