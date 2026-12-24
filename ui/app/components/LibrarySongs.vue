<script setup lang="ts">
// The library's songs: finding and adding them, and the ones there are.
const { state, choice, plan, api, act, refresh } = useMontage()
const remove = (song: any) => act(async () => {
  if (!await confirm(`Remove ${songTitle(song.name)} from your songs? Finished videos made with it are kept.`)) return
  await api('/music/' + song.id, { method: 'DELETE' })
  if (choice.song === song.id) { choice.song = null; choice.drop = null; plan() }
  await refresh()
})
// the engine gives them by when they were added, the last one first
const added = computed(() => new Map<string, number>(state.value.songs.map((s: any, i: number) => [s.id, i])))
const age = (s: any) => added.value.get(s.id) ?? 0
const name = (a: any, b: any) => songTitle(a.name).localeCompare(songTitle(b.name))
const { shown, tools } = useShelfList('songs', () => state.value.songs, s => [s.name],
  [{ id: 'use', label: 'Use', all: 'Used or not', of: s => s.uses ? 'Used' : 'Not used yet' }],
  [{ label: 'Last added first', by: (a, b) => age(a) - age(b) }, { label: 'First added first', by: (a, b) => age(b) - age(a) },
    { label: 'By name', by: name }, { label: 'Most used first', by: (a, b) => b.uses - a.uses }, { label: 'Least used first', by: (a, b) => a.uses - b.uses }])
</script>

<template>
  <section aria-label="Songs" tabindex="0" class="min-h-0 flex-1 overflow-y-auto px-8 py-7 -outline-offset-4 max-[860px]:px-6">
    <div class="max-w-160">
      <p class="mb-3 text-[13px] text-muted">MontCS picks one for each video, unless you pick one in the sentence.</p>
      <SongForm />
      <LibraryTools :tools="tools" class="mt-8 mb-2" />
      <ul aria-label="Your songs">
        <li v-for="s in shown" :key="s.id" class="flex items-center justify-between gap-3 border-t border-default py-2.5">
          <span class="min-w-0"><span class="font-serif text-lg text-highlighted">{{ songTitle(s.name) }}</span>
            <span class="ms-2 text-[13px] text-muted">{{ s.uses ? `used ${s.uses === 1 ? 'once' : `${s.uses} times`}` : 'not used yet' }}</span></span>
          <UButton :aria-label="`Remove ${songTitle(s.name)}`" class="hover:text-error" @click="remove(s)">Remove</UButton>
        </li>
      </ul>
    </div>
  </section>
</template>
