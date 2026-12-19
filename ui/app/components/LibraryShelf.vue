<script setup lang="ts">
// One shelf of the library: what is on it, and beside that, in the column, all there is to know about the one picked.
defineProps<{ label: string, title?: string }>()
const list = useTemplateRef<HTMLElement>('list')
// a frame later: as it is mounted the list has no height yet, and would scroll past its filters
onMounted(() => requestAnimationFrame(() => list.value?.querySelector('[aria-current]')?.scrollIntoView({ block: 'nearest' })))
</script>

<template>
  <div class="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_440px] grid-rows-[minmax(0,1fr)] max-[1100px]:grid-cols-[minmax(0,1fr)_360px] max-[860px]:grid-cols-[minmax(0,1fr)_312px]">
    <section ref="list" :aria-label="label" tabindex="0" class="overflow-y-auto px-8 py-7 [&_[aria-current]]:scroll-m-7 -outline-offset-4 max-[860px]:px-6"><slot /></section>
    <aside v-if="title" :aria-label="`About ${title}`" tabindex="0" class="min-w-0 overflow-y-auto border-s border-default px-11 pt-7 pb-8 -outline-offset-4 max-[1100px]:px-8 max-[860px]:px-6 [scrollbar-color:var(--ui-border-accented)_transparent] [scrollbar-width:thin]">
      <slot name="top" />
      <h3 id="picked" tabindex="-1" class="mb-4 font-serif text-[30px] leading-[1.12] text-highlighted outline-none max-[860px]:text-[26px]">{{ title }}</h3>
      <slot name="about" />
    </aside>
  </div>
</template>
