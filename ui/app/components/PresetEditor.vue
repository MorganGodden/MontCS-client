<script setup lang="ts">
// Every setting of a preset (DESIGN.md, Presets), in groups: a slider, a list, toggles or a pair of choices per row. It
// changes nothing itself: it says what changed (change) and what the person is on (focus: a setting, or an option of one,
// "moves:portal"), for its example. Pointing at a row does not count: the example would start over with every row passed or
// scrolled by. locked: MontCS's own, to look at. pop: a setting whose example is a loop shows it in a popover beside its
// row, while the row is pointed at or has the focus (the Presets page, whose example is the still).
import type { Control, Preset } from '~/utils/presets'
const props = defineProps<{ preset: Preset, focus: string | null, locked?: boolean, pop?: boolean }>()
const emit = defineEmits<{ change: [preset: Preset], focus: [id: string] }>()

const set = (id: string, value: any, option?: string) => { emit('change', { ...props.preset, [id]: value }); emit('focus', option ? `${id}:${option}` : id) }
const shown = (c: Control) => Math.round((props.preset[c.id] as number) * c.scale! * 10) / 10
const slide = (c: Control, e: Event) => set(c.id, Number((e.target as HTMLInputElement).value) / c.scale!)
const on = (c: Control, value: string) => (props.preset[c.id] as string[]).includes(value)
const moving = (c: Control) => exampleFor(c.id, props.preset).name !== 'still'
const open = ref<string | null>(null), option = ref<string | null>(null)  // the row whose popover is open, and its option pointed at
const anchor = ref<HTMLElement>()  // what the popover is over: the control pointed at or with the focus
const over = (e: Event) => { anchor.value = e.currentTarget as HTMLElement }
function peek(c: Control, on: boolean) {
  if (on && props.pop && moving(c)) open.value = c.id
  else if (!on && open.value === c.id) { open.value = null; option.value = null }
}
const loop = (c: Control) => exampleFor(option.value ? `${c.id}:${option.value}` : c.id, props.preset)
const still = matchMedia('(prefers-reduced-motion: reduce)').matches
const row = 'grid min-h-8 grid-cols-[116px_minmax(0,1fr)_58px] items-center gap-x-2.5 rounded-md px-2 py-0.5 -mx-2'
</script>

<template>
  <fieldset v-for="[legend, controls] in GROUPS" :key="legend" :disabled="locked" class="m-0 mb-1 min-w-0 border-0 border-t border-default p-0 pt-2.5 pb-1">
    <legend class="float-left w-full pb-1 font-mono text-[11px] tracking-[.14em] text-muted uppercase">{{ legend }}</legend>
    <div class="clear-left">
      <UPopover
        v-for="c in controls" :key="c.id" mode="hover" :open="open === c.id" :open-delay="350" :close-delay="80" :reference="open === c.id ? anchor : undefined"
        :content="{ side: 'top', align: 'center', sideOffset: 6, collisionPadding: 8, role: 'region', 'aria-label': `Example of ${c.label}` } as any" @update:open="peek(c, $event)"
      >
      <!-- over the row until a control in it is pointed at -->
      <div :class="[row, [c.id, c.branch?.id].includes(focus?.split(':')[0] as any) && 'bg-accented']" @mouseenter="over" @focusin="peek(c, true)" @focusout="peek(c, false)">
        <template v-if="c.kind === 'range'">
          <label :for="`preset-${c.id}`">{{ c.label }}</label>
          <input
            :id="`preset-${c.id}`" type="range" :min="c.min" :max="c.max" :step="c.step" :value="shown(c)" :aria-valuetext="says(c, preset)"
            class="w-full accent-(--color-gold-400)" @input="slide(c, $event)" @focus="emit('focus', c.id); over($event)" @mouseenter="over"
          >
          <span aria-hidden="true" class="text-end font-mono text-xs text-highlighted tabular-nums">{{ says(c, preset) }}</span>
          <template v-if="c.branch">
            <span class="col-start-2 flex h-6 items-center gap-2">
              <span aria-hidden="true" class="ms-1 -mt-5 h-5 w-3 shrink-0 rounded-bl-[5px] border-b border-l border-primary" />
              <label :for="`preset-${c.branch.id}`" class="font-mono text-[11px] text-primary">HS</label>
              <input
                :id="`preset-${c.branch.id}`" type="range" :min="c.branch.min" :max="c.branch.max" :step="c.branch.step" :value="shown(c.branch)" :aria-label="`HS: ${c.branch.label}`"
                :aria-valuetext="says(c.branch, preset)" :disabled="!preset[c.id]" class="h-3 w-full min-w-0 accent-(--color-gold-400)" @input="slide(c.branch, $event)" @focus="emit('focus', c.branch.id); over($event)" @mouseenter="over"
              >
            </span>
            <span aria-hidden="true" class="text-end font-mono text-xs text-primary tabular-nums">{{ says(c.branch, preset) }}</span>
          </template>
        </template>
        <template v-else-if="c.kind === 'select'">
          <label :for="`preset-${c.id}`">{{ c.label }}</label>
          <select
            :id="`preset-${c.id}`" :value="preset[c.id]" class="col-span-2 h-7 rounded-[4px] border border-accented bg-default px-1.5 text-[13px] text-highlighted"
            @change="set(c.id, ($event.target as HTMLSelectElement).value)" @focus="emit('focus', c.id); over($event)" @mouseenter="over"
          >
            <option v-for="[value, label] in c.options" :key="value" :value="value">{{ label }}</option>
          </select>
        </template>
        <template v-else-if="c.kind === 'chips'">
          <span :id="`preset-${c.id}`" class="self-start pt-1">{{ c.label }}</span>
          <div role="group" :aria-labelledby="`preset-${c.id}`" class="col-span-2 flex flex-wrap gap-1.5 py-1">
            <button
              v-for="[value, label] in c.options" :key="value" type="button" :aria-pressed="on(c, value)"
              class="h-6.5 rounded-[4px] border px-2.5 text-xs transition-colors"
              :class="on(c, value) ? 'border-primary bg-primary/12 text-highlighted' : 'border-accented text-muted enabled:hover:text-highlighted'"
              @click="set(c.id, toggled(c, preset[c.id] as string[], value), value)" @focus="emit('focus', `${c.id}:${value}`); option = value; over($event)"
              @mouseenter="option = value; over($event)"
            >{{ label }}</button>
            <p v-if="c.id === 'moves' && movesSay(preset)" class="w-full text-[13px] leading-snug text-muted">{{ movesSay(preset) }}</p>
          </div>
        </template>
        <template v-else>
          <span :id="`preset-${c.id}`">{{ c.label }}</span>
          <div role="radiogroup" :aria-labelledby="`preset-${c.id}`" class="col-span-2 flex gap-4.5" @mouseenter="over" @focusin="over">
            <label v-for="[value, label] in c.options" :key="String(value)" class="inline-flex cursor-pointer items-center gap-1.5 text-[13px]">
              <input
                type="radio" :name="`preset-${c.id}`" :checked="preset[c.id] === value" class="size-3.5 accent-(--color-gold-400)"
                @change="set(c.id, value)" @focus="emit('focus', c.id)"
              >{{ label }}
            </label>
          </div>
        </template>
      </div>
        <template #content>
          <figure class="m-0 p-1.5" :class="loop(c).name.startsWith('pair-') ? 'w-[200px]' : 'w-[272px]'">
            <ExampleLoop v-if="loop(c).name.startsWith('pair-')" :name="loop(c).name" :still="still" :tags="['OFF', 'ON']" :label="`Example: ${loop(c).caption}.`" />
            <ExampleLoop v-else-if="loop(c).name.startsWith('move-')" :key="loop(c).name" :name="loop(c).name" :still="still" :label="`Example: ${loop(c).caption}.`" />
            <ExampleVideo v-else :name="loop(c).name" :label="`Example: ${loop(c).caption}.`" :sound="c.id === 'shots'" />
            <figcaption class="mt-1.5 px-0.5 font-serif text-[13px] leading-snug text-default italic">{{ loop(c).caption }}, in {{ preset.name }}.</figcaption>
          </figure>
        </template>
      </UPopover>
    </div>
  </fieldset>
</template>
