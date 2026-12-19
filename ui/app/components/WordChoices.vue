<script setup lang="ts">
// A word's choices, right under the sentence (DESIGN.md, The sentence): a gold rule, a kicker legend, two to six
// choices of one line each, and at most one link further in. Choices are native radios; actions are buttons.
import type { Action, Choice } from '~/utils/choices'
defineProps<{
  id: string
  legend: string
  name: string
  items?: Choice[]
  value?: any
  actions?: Action[]
  footer?: { label: string, run: () => void }
  columns?: 1 | 2
}>()
const emit = defineEmits<{ pick: [value: any] }>()
</script>

<template>
  <div :id="id" class="mt-4.5 border-t border-primary pt-3">
    <fieldset class="m-0 min-w-0 border-0 p-0">
      <legend class="pb-1.5 font-mono text-[11px] tracking-[.14em] text-muted uppercase">{{ legend }}</legend>
      <div class="grid gap-0.5" :class="columns === 2 && 'grid-cols-2'">
        <label
          v-for="c in items" :key="String(c.value)"
          class="grid cursor-pointer grid-cols-[18px_minmax(0,1fr)] gap-x-2.5 gap-y-0.5 rounded-md p-2 transition-colors hover:bg-accented"
        >
          <input type="radio" :name="name" :checked="c.value === value" class="mt-0.5 size-[15px] accent-(--color-gold-400)" @change="emit('pick', c.value)">
          <span class="text-highlighted">{{ c.label }} <MontcsTag v-if="c.montcs" class="ms-1" /></span>
          <span v-if="c.desc" class="col-start-2 text-[13px] leading-snug text-muted">{{ c.desc }}</span>
        </label>
        <button
          v-for="a in actions" :key="a.label" type="button"
          class="grid gap-0.5 rounded-md py-2 ps-9 pe-2 text-start transition-colors hover:bg-accented" @click="a.run"
        >
          <span class="text-highlighted">{{ a.label }} →</span>
          <span v-if="a.desc" class="text-[13px] leading-snug text-muted">{{ a.desc }}</span>
        </button>
      </div>
    </fieldset>
    <UButton v-if="footer" class="mx-2 mt-2.5 text-[13px]" @click="footer.run">{{ footer.label }}</UButton>
  </div>
</template>
