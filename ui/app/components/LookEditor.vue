<script setup lang="ts">
// Every setting of a look (DESIGN.md, Looks), in groups: a slider, a list, toggles or a pair of choices per row. It
// changes nothing itself: it says what changed (change) and which setting the person is on (focus), for its example.
// Pointing at a row does not count: the example would start over with every row passed or scrolled by.
import type { Control, Look } from '~/utils/looks'
const props = defineProps<{ look: Look, focus: string | null }>()
const emit = defineEmits<{ change: [look: Look], focus: [id: string] }>()

const set = (id: string, value: any) => { emit('change', { ...props.look, [id]: value }); emit('focus', id) }
const shown = (c: Control) => Math.round((props.look[c.id] as number) * c.scale! * 10) / 10
const slide = (c: Control, e: Event) => set(c.id, Number((e.target as HTMLInputElement).value) / c.scale!)
/** A look needs at least one way between clips. */
function toggleCut(value: string) {
  const now = props.look.cuts, next = now.includes(value) ? now.filter(x => x !== value) : [...now, value]
  if (next.length) set('cuts', next)
  emit('focus', 'cuts')
}
const row = 'grid min-h-8 grid-cols-[116px_minmax(0,1fr)_58px] items-center gap-x-2.5 rounded-md px-2 py-0.5 -mx-2'
</script>

<template>
  <fieldset v-for="[legend, controls] in GROUPS" :key="legend" class="m-0 mb-1 min-w-0 border-0 border-t border-default p-0 pt-2.5 pb-1">
    <legend class="float-left w-full pb-1 font-mono text-[11px] tracking-[.14em] text-muted uppercase">{{ legend }}</legend>
    <div class="clear-left">
      <div v-for="c in controls" :key="c.id" :class="[row, focus === c.id && 'bg-accented']">
        <template v-if="c.kind === 'range'">
          <label :for="`look-${c.id}`">{{ c.label }}</label>
          <input
            :id="`look-${c.id}`" type="range" :min="c.min" :max="c.max" :step="c.step" :value="shown(c)" :aria-valuetext="says(c, look)"
            class="w-full accent-(--color-gold-400)" @input="slide(c, $event)" @focus="emit('focus', c.id)"
          >
          <span aria-hidden="true" class="text-end font-mono text-xs text-highlighted tabular-nums">{{ says(c, look) }}</span>
        </template>
        <template v-else-if="c.kind === 'select'">
          <label :for="`look-${c.id}`">{{ c.label }}</label>
          <select
            :id="`look-${c.id}`" :value="look[c.id]" class="col-span-2 h-7 rounded-[4px] border border-accented bg-default px-1.5 text-[13px] text-highlighted"
            @change="set(c.id, ($event.target as HTMLSelectElement).value)" @focus="emit('focus', c.id)"
          >
            <option v-for="[value, label] in c.options" :key="value" :value="value">{{ label }}</option>
          </select>
        </template>
        <template v-else-if="c.kind === 'chips'">
          <span :id="`look-${c.id}`" class="self-start pt-1">{{ c.label }}</span>
          <div role="group" :aria-labelledby="`look-${c.id}`" class="col-span-2 flex flex-wrap gap-1.5 py-1">
            <button
              v-for="[value, label] in c.options" :key="value" type="button" :aria-pressed="look.cuts.includes(value)"
              class="h-6.5 rounded-[4px] border px-2.5 text-xs transition-colors"
              :class="look.cuts.includes(value) ? 'border-primary bg-primary/12 text-highlighted' : 'border-accented text-muted hover:text-highlighted'"
              @click="toggleCut(value)" @focus="emit('focus', c.id)"
            >{{ label }}</button>
          </div>
        </template>
        <template v-else>
          <span :id="`look-${c.id}`">{{ c.label }}</span>
          <div role="radiogroup" :aria-labelledby="`look-${c.id}`" class="col-span-2 flex gap-4.5">
            <label v-for="[value, label] in c.options" :key="value" class="inline-flex cursor-pointer items-center gap-1.5 text-[13px]">
              <input
                type="radio" :name="`look-${c.id}`" :checked="look[c.id] === value" class="size-3.5 accent-(--color-gold-400)"
                @change="set(c.id, value)" @focus="emit('focus', c.id)"
              >{{ label }}
            </label>
          </div>
        </template>
      </div>
    </div>
  </fieldset>
</template>
