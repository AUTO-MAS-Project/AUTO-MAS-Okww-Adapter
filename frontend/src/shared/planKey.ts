import { computed, reactive } from 'vue'
import type { PluginPanelContext, PluginPanelValue } from '@auto-mas/host'
import type { PanelSaves } from './panelLeave'
import type { Values } from './nativeConfig'

const weekdays = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
const dailyFile = 'DailyTask.json'
const dailyFields: Record<string, string> = {
  WhichToFarm: 'Which to Farm',
  WhichTacetSuppressionToFarm: 'Which Tacet Suppression to Farm',
  WhichForgeryChallengeToFarm: 'Which Forgery Challenge to Farm',
  MaterialSelection: 'Material Selection',
  FarmNightmareNestForDailyEcho: 'Farm Nightmare Nest for Daily Echo',
  AdditionalTasks: 'Additional Tasks to Run After Daily Task',
}

type Key = Values & { Configs?: Record<string, Values> }
interface Patch { fields: Values; configs: Record<string, Values>; reset?: boolean }

export function planDays(mode: unknown, count: number) {
  if (mode === 'ALL') return ['ALL']
  if (mode === 'Rotate') return Array.from({ length: count }, (_, index) => 'Day' + (index + 1))
  return weekdays
}

export function dayLabel(day: string, t: (key: string, params?: Record<string, unknown>) => string) {
  if (day === 'ALL') return t('core.plan.modeAll')
  return day.startsWith('Day') ? t('core.plan.rotateDay', { n: Number(day.slice(3)) }) : t('core.plan.week.' + day)
}

export function usePlanKey(panel: PluginPanelContext, saves: PanelSaves) {
  const patches = reactive<Record<string, Patch>>({})
  const mode = computed(() => saves.value('Info', 'Mode'))
  const rotateDays = computed(() => Number(saves.value('Info', 'RotateDays')))
  const days = computed(() => planDays(mode.value, rotateDays.value))

  function read(day: string): Key {
    void panel.configRevision.value
    const raw: unknown = panel.values.value[day]?.Key
    let key = (typeof raw === 'string' ? JSON.parse(raw) : raw) as Key | undefined
    key ??= {}
    const patch = patches[day]
    if (!patch) return key
    const configs = patch.reset ? {} : { ...key.Configs }
    const fields = patch.reset
      ? { ...key, ...Object.fromEntries(Object.keys(dailyFields).map(name => [name, null])) }
      : key
    for (const [file, changes] of Object.entries(patch.configs)) {
      const next = { ...configs[file] }
      for (const [name, value] of Object.entries(changes)) {
        if (value === undefined) delete next[name]
        else next[name] = value
      }
      if (Object.keys(next).length) configs[file] = next
      else delete configs[file]
    }
    return { ...fields, ...patch.fields, Configs: configs }
  }

  function hasOverrides(day: string): boolean {
    const key = read(day)
    return Object.keys(dailyFields).some(name => key[name] != null)
      || Object.values(key.Configs ?? {}).some(fields =>
        Object.keys(fields).some(name => name !== 'Exit After Task')
      )
  }

  function overrides(day: string, file: string): Values {
    const key = read(day)
    const values = { ...key.Configs?.[file] }
    delete values['Exit After Task']
    if (file === dailyFile) {
      for (const [name, nativeName] of Object.entries(dailyFields)) {
        if (key[name] != null) values[nativeName] = key[name]
      }
    }
    return values
  }

  function submit(day: string) {
    const clearPatch = () => { delete patches[day] }
    return saves.submitConfig('plan:' + day, () => [{
      group: day, field: 'Key',
      // The host transports JSON objects for config groups. The published SDK still types values as scalars.
      value: read(day) as unknown as PluginPanelValue,
    }], clearPatch, clearPatch)
  }

  function clearDay(day: string) {
    patches[day] = {
      fields: Object.fromEntries(Object.keys(dailyFields).map(name => [name, null])),
      configs: {},
      reset: true,
    }
    return submit(day)
  }

  function patchFields(day: string, fields: Values) {
    const patch = patches[day] ??= { fields: {}, configs: {} }
    Object.assign(patch.fields, fields)
    for (const name of Object.keys(fields)) {
      if (dailyFields[name]) (patch.configs[dailyFile] ??= {})[dailyFields[name]] = undefined
    }
    return submit(day)
  }

  function patchOverrides(day: string, file: string, changes: Values) {
    const patch = patches[day] ??= { fields: {}, configs: {} }
    const config = patch.configs[file] ??= {}
    for (const [name, value] of Object.entries(changes)) {
      const field = file === dailyFile
        ? Object.keys(dailyFields).find(key => dailyFields[key] === name)
        : undefined
      if (field) {
        patch.fields[field] = value ?? null
        config[name] = undefined
      } else config[name] = value
    }
    return submit(day)
  }

  return { draftsFor: saves.draftsFor, days, read, overrides, hasOverrides, clearDay, patchFields, patchOverrides }
}

export type PlanKeyEditor = ReturnType<typeof usePlanKey>
