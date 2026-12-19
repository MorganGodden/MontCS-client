<script setup lang="ts">
// Which kinds of clips MontCS captures: a checkbox each, and whether only with headshots. In the setup window, and over
// the library's clips. At least one has to be picked: what uses this does not keep less.
const capture = defineModel<Capture>({ required: true })
const set = (id: string, how: Capture[string]) => { capture.value = { ...capture.value, [id]: how } }
</script>

<template>
  <fieldset class="m-0 max-w-[600px] min-w-0 border-0 border-t border-default p-0">
    <legend class="sr-only">Clips to capture</legend>
    <div v-for="[id, label, desc] in CLIP_KINDS" :key="id" class="flex items-center gap-4 border-b border-default py-1.5">
      <label class="grid flex-1 cursor-pointer grid-cols-[15px_minmax(0,1fr)] gap-x-2.5 rounded-md px-2 py-1 transition-colors hover:bg-accented">
        <input type="checkbox" :checked="capture[id] !== 'off'" class="mt-0.75 size-[15px] shrink-0 accent-(--color-gold-400)" @change="set(id, capture[id] === 'off' ? 'all' : 'off')">
        <span :class="capture[id] !== 'off' ? 'font-medium text-highlighted' : ''">{{ label }}</span>
        <span class="col-start-2 text-[13px] leading-snug text-muted">{{ desc }}</span>
      </label>
      <USwitch
        :model-value="capture[id] === 'headshots'" :disabled="capture[id] === 'off'" label="Headshots only" :aria-label="`${label}: Headshots only`"
        @update:model-value="set(id, $event ? 'headshots' : 'all')"
      />
    </div>
  </fieldset>
  <p role="alert" class="mt-3 text-[13px] text-error empty:hidden">{{ kindsPicked(capture).length ? '' : 'Pick at least one kind of clip.' }}</p>
</template>
