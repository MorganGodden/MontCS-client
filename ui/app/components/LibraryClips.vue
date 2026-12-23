<script setup lang="ts">
// The library's clips: the usable ones, the published ones or those excluded from new videos; the one picked to watch, and how it was recorded.
const { state, shelf, showIn, api, act, refresh, setNever, clip, recordAgain, recordingAgain } = useMontage()
// --- Which of them, among the filters: the first is always there, the others while there is something on them
const GROUPS: [string, string][] = [['usable', 'Usable clips'], ['published', 'Published'], ['you', 'Excluded by you'], ['settings', 'Excluded by settings']]
const groupOf = (c: any) => c.never ? 'you' : c.used ? 'published' : leftOut(c) ? 'settings' : 'usable'
const groups = computed(() => GROUPS.map(([value, label]) => ({ value, label, count: state.value.clips.filter((c: any) => groupOf(c) === value).length }))
  .filter(g => g.count || g.value === 'usable').map(g => ({ value: g.value, label: `${g.label} (${g.count})` })))
const opened = ref('usable')
const group = computed({ get: () => groups.value.some(g => g.value === opened.value) ? opened.value : 'usable', set: (g) => { opened.value = g } })
// a link to a clip opens its group; a clip that moves to another group leaves this one open
watch(() => shelf.clips, (id) => { const c = clip(id); if (c) opened.value = groupOf(c) }, { immediate: true })
const newest = (a: any, b: any) => b.date.localeCompare(a.date) || a.demo.localeCompare(b.demo) || a.round - b.round
const { shown, tools } = useShelfList('clips', () => state.value.clips.filter((c: any) => groupOf(c) === group.value), c => [headline(c), kills(c), c.tags, shortDate(c.date)], [
  { id: 'map', label: 'Map', all: 'All maps', of: c => mapName(c.map) },
  { id: 'weapon', label: 'Weapon', all: 'All weapons', of: c => c.weapons },
  { id: 'kills', label: 'Kills', all: 'Any kills', of: c => plural(c.kills, 'kill') },
  // "2x headshot" and "1v3 clutch" are a headshot and a clutch
  { id: 'kind', label: 'Kind', all: 'All kinds', of: c => c.tags.map((t: string) => t.replace(/^\d+(x|v\d+) /, '').replace(/^./, x => x.toUpperCase())) },
  { id: 'recorded', label: 'Recording', all: 'Recorded or not', of: c => c.outdated ? ['Recorded', 'Older recording'] : c.recorded ? 'Recorded' : none(c) },
], [
  { label: 'Newest first', by: newest }, { label: 'Oldest first', by: (a, b) => a.date.localeCompare(b.date) || newest(a, b) },
  { label: 'Best rated first', by: (a, b) => b.score - a.score }, { label: 'Most kills first', by: (a, b) => b.kills - a.kills || newest(a, b) },
  { label: 'Longest first', by: (a, b) => b.seconds - a.seconds }, { label: 'Shortest first', by: (a, b) => a.seconds - b.seconds },
])
const picked = computed(() => shown.value.find((c: any) => c.id === shelf.clips) ?? shown.value[0])
const match = computed(() => state.value.matches.find((m: any) => m.id === picked.value?.demo))
const uses = computed(() => state.value.videos.filter((v: any) => v.clips.includes(picked.value?.id)))
const none = (c: any) => c.failed ? 'Cannot be shown' : 'Not recorded yet'

const stale = computed(() => state.value.clips.filter((c: any) => c.outdated && groupOf(c) === 'usable'))

// asked for again when a recording is finished
const about = shallowRef<any>(null), problem = ref('')
const done = computed(() => state.value.jobs.findLast((j: any) => ['done', 'failed'].includes(j.state))?.id)
watch([() => picked.value?.id, () => picked.value?.recorded, done, () => JSON.stringify(state.value.game)], async ([id], before) => {
  if (id !== before[0]) about.value = null
  problem.value = ''
  if (!id) return
  try {
    const got = await api(`/clips/${id}`)
    if (id === picked.value?.id) about.value = got
  } catch (e: any) { if (id === picked.value?.id) problem.value = e.message }
}, { immediate: true })

// --- The kinds of clips to capture: kept at each change, as long as one is picked
const picking = ref(false), capture = ref<Capture>({})
watch(picking, (on) => { if (on) capture.value = state.value.capture })
function setCapture(wanted: Capture) {
  capture.value = wanted
  if (!kindsPicked(wanted).length) return
  act(async () => {
    try { await api('/capture', { json: wanted }) } catch (e) { capture.value = state.value.capture; throw e }
    await refresh()
  })
}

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
    <div class="mb-6 flex flex-wrap items-center gap-x-4 gap-y-2">
      <UButton class="h-10 px-4 text-highlighted" @click="picking = true">Clips to capture</UButton>
      <span class="text-[13px] text-muted">New videos only use the kinds you pick.</span>
      <div v-if="stale.length" class="flex w-full items-center gap-4">
        <UButton class="h-10 shrink-0 px-4 text-highlighted" :disabled="recordingAgain" @click="recordAgain(stale)">Record {{ plural(stale.length, 'clip') }} again</UButton>
        <span class="text-[13px] text-muted">{{ stale.length === 1 ? 'It was' : 'They were' }} recorded with other game settings than yours now.</span>
      </div>
    </div>
    <USlideover
      v-model:open="picking" title="Clips to capture" description="A clip is captured when it fits any of these. Headshots only: just when every kill in it is a headshot."
      :ui="{ content: 'sm:max-w-[560px] bg-elevated', title: 'font-serif text-[30px] font-normal text-highlighted', description: 'text-[13px] text-muted' }"
    >
      <template #body>
        <ClipKinds :model-value="capture" @update:model-value="setCapture" />
        <p class="mt-3 text-[13px] text-muted">New videos only use these. Other clips you have already recorded stay in your library.</p>
      </template>
    </USlideover>
    <p v-if="!state.clips.length" class="text-muted">No clips yet. They come from your matches.</p>
    <template v-else>
      <LibraryTools :tools="tools">
        <USelect
          v-if="groups.length > 1" v-model="group" :items="groups" :aria-label="`Which clips: ${groups.find(g => g.value === group)?.label}`"
          class="h-8 text-sm" :class="{ 'ring-primary': group !== 'usable' }" :ui="{ content: 'min-w-fit' }"
        />
      </LibraryTools>
      <p v-if="!tools.all" class="text-muted">You have no usable clips right now. Your other clips are in the first menu above.</p>
      <ul class="grid grid-cols-[repeat(auto-fill,minmax(170px,1fr))] gap-x-4 gap-y-6">
        <li v-for="c in shown" :key="c.id">
          <button type="button" :aria-current="c.id === picked.id || undefined" class="group block w-full cursor-pointer rounded-[4px] text-start" @click="shelf.clips = c.id">
            <LibraryThumb :src="c.recorded ? thumbUrl('clips', c.file, c.made) : undefined" :none="none(c)" class="group-aria-[current]:ring-2 group-aria-[current]:ring-primary" />
            <span class="mt-2 block text-sm text-highlighted">{{ kills(c) }}, {{ c.weapons.join(', ') }}</span>
            <span class="block text-[13px] text-muted">{{ mapName(c.map) }}, round {{ c.round }}</span>
            <span class="block font-mono text-xs text-dimmed">{{ shortDate(c.date) }} · {{ clock(c.seconds) }}</span>
            <span v-if="c.outdated" class="block text-[13px] text-warning">Older recording</span>
          </button>
        </li>
      </ul>
    </template>
    <template #top>
      <div class="mb-5">
        <LibraryPlayer v-model="watching" :src="file && `${fileUrl('clips', file)}&made=${picked.made}`" :picture="file && thumbUrl('clips', file, picked.made)" label="this clip" :none="none(picked)" />
        <div v-if="watching || recordings.length > 1" class="mt-2.5 flex items-center gap-2">
          <USelect v-if="recordings.length > 1" :model-value="file" :items="recordings" aria-label="Recording" class="h-8 min-w-0 flex-1" @update:model-value="chosen = $event" />
          <UButton v-if="watching" class="h-8" @click="watching = false">Close</UButton>
        </div>
      </div>
    </template>
    <template #about>
      <div v-if="leftOut(picked)" class="mb-5 grid justify-items-start gap-2.5 border-l-2 border-warning ps-3.5">
        <p class="text-sm text-highlighted">{{ picked.never ? 'You excluded this clip, so new videos won\'t use it.' : 'Your Clips to capture settings exclude this clip, so new videos won\'t use it.' }}</p>
        <UButton v-if="picked.never" @click="setNever(picked.id, false)">Use this clip again</UButton>
        <UButton v-else @click="picking = true">Change the clips to capture</UButton>
      </div>
      <div v-if="picked.outdated" class="mb-5 grid justify-items-start gap-2.5 border-l-2 border-warning ps-3.5">
        <p class="text-sm text-highlighted">This clip was recorded with other game settings than the ones you have now, or while CS2 still drew the killfeed into the picture. In 16:9 that killfeed stays as it is, whatever your preset says.</p>
        <UButton :disabled="recordingAgain" @click="recordAgain([picked])">Record it again</UButton>
      </div>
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
            <p v-if="r.outdated" class="mb-1.5 text-[13px] text-warning">Not your game settings of now, or with CS2's own killfeed in the picture.</p>
            <LibraryFacts :rows="[...gameFacts(r.game, Boolean(r.angle)), ...fileFacts(r)]" />
          </li>
        </ul>
      </section>
      <div v-if="!picked.never && !picked.used" class="mt-7 grid justify-items-start gap-2 border-t border-default pt-4">
        <UButton @click="setNever(picked.id, true)">Never use clip</UButton>
        <p class="text-[13px] text-muted">Keeps it out of every new video. It stays here.</p>
      </div>
    </template>
  </LibraryShelf>
</template>
