<script setup lang="ts">
// The library's clips: every one of them, the one picked to watch, and how it was recorded.
const { state, shelf, showIn, api } = useMontage()
const use = (c: any) => c.used ? 'Published' : c.reused ? 'In an export' : 'Not in an export'
const newest = (a: any, b: any) => b.date.localeCompare(a.date) || a.demo.localeCompare(b.demo) || a.round - b.round
const { shown, tools } = useShelfList('clips', () => state.value.clips, c => [headline(c), kills(c), c.tags, shortDate(c.date)], [
  { id: 'map', label: 'Map', all: 'All maps', of: c => mapName(c.map) },
  { id: 'weapon', label: 'Weapon', all: 'All weapons', of: c => c.weapons },
  { id: 'kills', label: 'Kills', all: 'Any kills', of: c => plural(c.kills, 'kill') },
  // "2x headshot" and "1v3 clutch" are a headshot and a clutch
  { id: 'kind', label: 'Kind', all: 'All kinds', of: c => c.tags.map((t: string) => t.replace(/^\d+(x|v\d+) /, '').replace(/^./, x => x.toUpperCase())) },
  { id: 'recorded', label: 'Recording', all: 'Recorded or not', of: c => c.recorded ? 'Recorded' : none(c) },
  { id: 'use', label: 'Use', all: 'Used or not', of: use },
], [
  { label: 'Newest first', by: newest }, { label: 'Oldest first', by: (a, b) => a.date.localeCompare(b.date) || newest(a, b) },
  { label: 'Best rated first', by: (a, b) => b.score - a.score }, { label: 'Most kills first', by: (a, b) => b.kills - a.kills || newest(a, b) },
  { label: 'Longest first', by: (a, b) => b.seconds - a.seconds }, { label: 'Shortest first', by: (a, b) => a.seconds - b.seconds },
])
const picked = computed(() => shown.value.find((c: any) => c.id === shelf.clips) ?? shown.value[0])
const match = computed(() => state.value.matches.find((m: any) => m.id === picked.value?.demo))
const uses = computed(() => state.value.videos.filter((v: any) => v.clips.includes(picked.value?.id)))
const none = (c: any) => c.failed ? 'Cannot be shown' : 'Not recorded yet'

// asked for again when a recording is finished
const about = shallowRef<any>(null), problem = ref('')
const done = computed(() => state.value.jobs.findLast((j: any) => ['done', 'failed'].includes(j.state))?.id)
watch([() => picked.value?.id, () => picked.value?.recorded, done], async ([id], before) => {
  if (id !== before[0]) about.value = null
  problem.value = ''
  if (!id) return
  try {
    const got = await api(`/clips/${id}`)
    if (id === picked.value?.id) about.value = got
  } catch (e: any) { if (id === picked.value?.id) problem.value = e.message }
}, { immediate: true })

const camera = (r: any) => {
  const from = state.value.angles[r.angle]?.toLowerCase()
  return r.shape === 'pov' ? 'First person' : `${state.value.shapes[r.shape]}, ${from}`
}
// --- To watch: first person, unless another of its recordings is picked
const watching = ref(false), chosen = ref<string | null>(null)
watch(() => picked.value?.id, () => { watching.value = false; chosen.value = null })
const recordings = computed(() => (about.value?.recordings ?? []).map((r: any) => ({ label: camera(r), value: r.file })))
const file = computed(() => chosen.value ?? (picked.value?.recorded ? picked.value.file : recordings.value[0]?.value))

const facts = computed<[string, string][]>(() => {
  const c = picked.value, a = about.value
  return [
    ['Round', String(c.round)], ['Weapons', c.weapons.join(', ')],
    ...c.tags.length ? [['Kind', c.tags.join(', ')] as [string, string]] : [],
    ['Length', moment(c.seconds)],
    ...a ? [['Kills at', a.kills.map(moment).join(', ')], ['In the demo', `${clock(a.start / a.tick)} to ${clock(a.end / a.tick)}, ticks ${a.start} to ${a.end}`]] as [string, string][] : [],
    ['Rating', `${c.score}. The best clips go first.`],
    ...a?.demo ? [['Demo', a.demo] as [string, string]] : [],
  ]
})
</script>

<template>
  <LibraryShelf label="Clips" :title="picked && headline(picked)">
    <LibraryTools :tools="tools" />
    <p v-if="!state.clips.length" class="text-muted">No clips yet. They come from your matches.</p>
    <ul class="grid grid-cols-[repeat(auto-fill,minmax(170px,1fr))] gap-x-4 gap-y-6">
      <li v-for="c in shown" :key="c.id">
        <button type="button" :aria-current="c.id === picked.id || undefined" class="group block w-full cursor-pointer rounded-[4px] text-start" @click="shelf.clips = c.id">
          <LibraryThumb :src="c.recorded ? thumbUrl('clips', c.file) : undefined" :none="none(c)" class="group-aria-[current]:ring-2 group-aria-[current]:ring-primary" />
          <span class="mt-2 block text-sm text-highlighted">{{ kills(c) }}, {{ c.weapons.join(', ') }}</span>
          <span class="block text-[13px] text-muted">{{ mapName(c.map) }}, round {{ c.round }}</span>
          <span class="block font-mono text-xs text-dimmed">{{ shortDate(c.date) }} · {{ clock(c.seconds) }}</span>
        </button>
      </li>
    </ul>
    <template #top>
      <div class="mb-5">
        <LibraryPlayer v-model="watching" :src="file && fileUrl('clips', file)" :picture="file && thumbUrl('clips', file)" label="this clip" :none="none(picked)" />
        <div v-if="watching || recordings.length > 1" class="mt-2.5 flex items-center gap-2">
          <USelect v-if="recordings.length > 1" :model-value="file" :items="recordings" aria-label="Recording" class="h-8 min-w-0 flex-1" @update:model-value="chosen = $event" />
          <UButton v-if="watching" class="h-8" @click="watching = false">Close</UButton>
        </div>
      </div>
    </template>
    <template #about>
      <LibraryFacts :rows="facts">
        <dt>Match</dt>
        <dd><LibraryLink v-if="match" @click="showIn('matches', match.id)">{{ matchName(match) }}</LibraryLink></dd>
        <dt>Used in</dt>
        <dd>
          <span v-if="!uses.length">No export yet</span>
          <LibraryLink v-for="v in uses" :key="v.name" class="block" @click="showIn('exports', v.name)">{{ videoTitle(v) }}{{ v.published ? ', published' : '' }}</LibraryLink>
        </dd>
      </LibraryFacts>
      <section aria-labelledby="recordings" class="mt-7 border-t border-default pt-4">
        <h4 id="recordings" class="mb-3 font-serif text-[22px] leading-tight text-highlighted">How it was recorded</h4>
        <p v-if="problem" role="alert" class="text-[13px] text-error">{{ problem }}</p>
        <p v-for="f in about?.failed" :key="f.angle" class="mb-3 text-[13px] text-error">{{ f.angle ? `Gun cam, ${state.angles[f.angle].toLowerCase()}` : 'First person' }}: {{ f.why }}</p>
        <p v-if="about && !about.recordings.length" class="text-[13px] text-muted">CS2 has not recorded it yet.</p>
        <ul class="space-y-6">
          <li v-for="r in about?.recordings" :key="r.file">
            <p class="mb-1.5 text-sm text-highlighted">{{ camera(r) }}</p>
            <p v-if="r.shape === 'switch'" class="mb-1.5 text-[13px] text-muted">Put together from the first-person and gun cam recordings.</p>
            <LibraryFacts :rows="fileFacts(r)" />
          </li>
        </ul>
      </section>
    </template>
  </LibraryShelf>
</template>
