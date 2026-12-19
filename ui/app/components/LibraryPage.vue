<script setup lang="ts">
// The library (DESIGN.md, The library): everything MontCS keeps, on four shelves. It takes the place of the editor,
// under the masthead. Exports, clips and matches link to each other.
const { state, shelf, openStep, copying } = useMontage()
const next = useNextStep()
const shelves = computed(() => [
  { label: 'Exports', value: 'exports', slot: 'exports' as const, count: state.value.videos.length },
  { label: 'Clips', value: 'clips', slot: 'clips' as const, count: state.value.clips.length },
  { label: 'Songs', value: 'songs', slot: 'songs' as const, count: state.value.songs.length },
  { label: 'Matches', value: 'matches', slot: 'matches' as const, count: state.value.matches.length },
])
// the editor, which says what is being done, is out of sight
const now = computed(() => [...copying.values()][0] ?? (next.value.kind === 'job' ? next.value.kicker : ''))
</script>

<template>
  <main class="flex min-h-0 flex-1 flex-col">
    <div class="flex shrink-0 flex-wrap items-center gap-x-5 gap-y-2 px-8 pt-6 max-[860px]:px-6">
      <h2 class="font-serif text-[38px] leading-none text-highlighted max-[860px]:text-[28px]">Library</h2>
      <p role="status" class="font-mono text-[11px] tracking-[.14em] text-muted uppercase">{{ now }}</p>
      <BackButton class="ms-auto" @click="openStep = undefined">Back to your video</BackButton>
    </div>
    <UTabs
      v-model="shelf.open" :items="shelves" variant="link" class="mt-3 min-h-0 flex-1 gap-0"
      :ui="{ root: 'items-stretch', list: 'shrink-0 px-8 max-[860px]:px-6', trigger: 'grow-0', content: 'flex min-h-0 flex-1 flex-col' }"
    >
      <template #trailing="{ item }"><span class="font-mono text-xs tabular-nums">{{ item.count }}</span></template>
      <template #exports><LibraryExports /></template>
      <template #clips><LibraryClips /></template>
      <template #songs><LibrarySongs /></template>
      <template #matches><LibraryMatches /></template>
    </UTabs>
  </main>
</template>
