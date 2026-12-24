<script setup lang="ts">
// The library's exports: every finished video, and how the one picked was made.
const { state, shelf, showIn, api, act, refresh, download, clip, named, lengthName } = useMontage()
const kinds = (v: any) => ['landscape', 'vertical'].filter(kind => `${v.name}-${kind}.mp4` in v.files)
const preset = (v: any) => v.look ?? state.value.looks[v.style]?.name ?? v.style ?? videoStyle(v)
const songOf = (v: any) => { const s = state.value.songs.find((x: any) => x.id === v.song); return s ? songTitle(s.name) : [] }
const mapsOf = (v: any) => v.clips.flatMap((id: string) => { const c = clip(id); return c ? mapName(c.map) : [] })
const newest = (a: any, b: any) => b.name.localeCompare(a.name)
const { shown, tools } = useShelfList('exports', () => state.value.videos, v => [videoTitle(v), preset(v), kinds(v), songOf(v), mapsOf(v)], [
  { id: 'preset', label: 'Preset', all: 'All presets', of: preset },
  { id: 'format', label: 'Format', all: 'All formats', of: v => kinds(v).map(k => k.replace(/^./, x => x.toUpperCase())) },
  { id: 'song', label: 'Song', all: 'All songs', of: songOf },
  { id: 'map', label: 'Map', all: 'All maps', of: mapsOf },
  { id: 'published', label: 'Published', all: 'Published or not', of: v => v.published ? 'Published' : 'Not published' },
], [
  { label: 'Newest first', by: newest }, { label: 'Oldest first', by: (a, b) => newest(b, a) },
  { label: 'Longest first', by: (a, b) => (b.seconds ?? 0) - (a.seconds ?? 0) || newest(a, b) }, { label: 'Most clips first', by: (a, b) => b.clips.length - a.clips.length || newest(a, b) },
])
const picked = computed(() => shown.value.find((v: any) => v.name === shelf.exports) ?? shown.value[0])

// --- Its files: to watch and to download
const chosen = reactive<Record<string, string>>({})  // the file size picked for each
const formats = computed(() => kinds(picked.value).map(kind => {
  const v = picked.value, file = `${v.name}-${kind}.mp4`, megabytes = v.files[file] / 1e6
  const sizes = [{ value: file, label: `Original (${Math.round(megabytes)} MB)`, size: null },
    ...state.value.sizes.filter((s: number) => s < megabytes).map((s: number) => ({ value: file.replace('.mp4', `-${s}MB.mp4`), label: `Up to ${s} MB`, size: s }))]
  // 50 MB unless the person picked another size; small files only have the original
  const pick = sizes.find(s => s.value === chosen[file]) ?? sizes.find(s => s.size === 50) ?? sizes[0]!
  // the button follows what the app reports, so it can't get stuck
  const job = state.value.jobs.findLast((j: any) => j.file === pick.value), working = job && ['waiting', 'running'].includes(job.state)
  return { kind, file, sizes, pick, working, button: !working ? 'Download' : job.state === 'waiting' ? 'Waiting' : `Making it, ${Math.round((job.fraction ?? 0) * 100)}%` }
}))

const watching = ref<string | null>(null)  // one at a time

const about = shallowRef<any>(null), problem = ref('')
watch([() => picked.value?.name, () => Object.keys(picked.value?.files ?? {}).join()], async ([name], before) => {
  if (name !== before[0]) { about.value = null; watching.value = null }
  problem.value = ''
  if (!name) return
  try {
    const got = await api(`/videos/${encodeURIComponent(name)}`)
    if (name === picked.value?.name) about.value = got
  } catch (e: any) { if (name === picked.value?.name) problem.value = e.message }
}, { immediate: true })

const setPublished = (name: string, published: boolean) => act(async () => {
  try { await api(`/videos/${encodeURIComponent(name)}/published`, { json: { published } }) } finally { await refresh() }
})
const remove = (v: any) => act(async () => {
  if (!await confirm(`Delete this video for good?${kinds(v).length > 1 ? ' This removes both the vertical and the landscape version.' : ''}${v.published ? ' Its clips can then be used again.' : ''}`)) return
  watching.value = null
  await api('/videos/' + encodeURIComponent(v.name), { method: 'DELETE' }); await refresh()
})

// --- How it was made. Older videos kept only their clips, song, preset and length; the oldest nothing.
const made = computed(() => about.value?.made)
const song = computed(() => {
  const v = picked.value, name = made.value?.song.name ?? state.value.songs.find((s: any) => s.id === v.song)?.name
  return name ? songTitle(name) : v.song ? 'A song you have removed' : 'Not kept'
})
const facts = computed<[string, string][]>(() => {
  const v = picked.value, m = made.value
  const rows: [string, string][] = [['Preset', preset(v)], ['Song', song.value]]
  if (v.seconds) rows.push(['Length', moment(v.seconds)])
  if (!m) return rows
  if (m.minimum) rows.push(['Asked for', `At least ${lengthName(m.minimum).toLowerCase().replace(/^over /, '')}`])
  rows.push(['Song part', `${moment(m.song.start)} to ${moment(m.song.end)}, ${m.song.bpm} beats a minute`])
  if (m.song.drop != null) rows.push(['Drop', `${moment(m.song.drop)} in the song, ${moment(m.song.drop - m.song.start)} in the video`])
  if (m.off?.length) rows.push(['Turned off', m.off.map((e: string) => state.value.effects[e] ?? state.value.moves[e] ?? e).join(', ')])  // from before presets had everything
  return rows
})
/** The preset as it was then: each setting, with the speed picked for this video. */
const settings = computed<[string, string][]>(() => {
  const m = made.value
  return m ? CONTROLS.map(c => [c.label, says(c, { base: 0, headshot: 1, ...m.look, speed: m.look.speed === 'none' ? 'none' : m.timing ?? m.look.speed })]) : []
})
/** Its clips in order. A clip says what it was when the video was made, else what it is now. */
const shots = computed(() => (made.value?.shots ?? picked.value.clips.map((id: string) => ({ id }))).map((s: any) => {
  const now = clip(s.id), c = now ?? (s.map ? s : null), cam = s.camera
  return {
    now, title: c ? `${s.part ? `${s.part === 'intro' ? 'Intro' : 'Outro'}: ` : s.replay ? 'Replay: ' : ''}${kills(c)}, ${c.weapons.join(', ')}` : 'A clip from a match you have removed',
    from: c && `${mapName(c.map)}, ${shortDate(c.date)}, round ${c.round}`,
    lines: s.at == null ? [] : [
      `At ${moment(s.at)} for ${s.seconds.toFixed(1)} seconds, ${moment(s.source[0])} to ${moment(s.source[1])} of the clip`,
      [s.transition && `Comes in: ${named(s.transition)?.toLowerCase() ?? s.transition}`, cam ? `${state.value.shapes[cam.shape]}, ${state.value.angles[cam.angle]?.toLowerCase()}` : 'First person',
        s.emphasis && 'big kill messages', s.drop && 'on the drop'].filter(Boolean).join(' · ')],
  }
}))
const matches = computed(() => {
  const ids = new Set<string>(picked.value.clips.map((id: string) => id.split('_')[0]))
  return [...ids].map(id => ({ id, match: state.value.matches.find((m: any) => m.id === id), was: made.value?.shots.find((s: any) => s.demo === id) }))
})
const heading = 'mb-3 font-serif text-[22px] leading-tight text-highlighted'
</script>

<template>
  <LibraryShelf label="Exports" :title="picked && videoTitle(picked)">
    <LibraryTools :tools="tools" />
    <p v-if="!state.videos.length" class="text-muted">No exports yet. Export your video and it shows here.</p>
    <ul class="grid grid-cols-[repeat(auto-fill,minmax(220px,1fr))] gap-x-5 gap-y-7 max-[860px]:grid-cols-[repeat(auto-fill,minmax(170px,1fr))]">
      <li v-for="v in shown" :key="v.name">
        <button type="button" :aria-current="v.name === picked.name || undefined" class="group block w-full cursor-pointer rounded-[4px] text-start" @click="shelf.exports = v.name">
          <LibraryThumb :src="thumbUrl('out', `${v.name}-${kinds(v)[0]}.mp4`)" class="group-aria-[current]:ring-2 group-aria-[current]:ring-primary" />
          <span class="mt-2 block text-sm text-highlighted">{{ videoTitle(v) }}</span>
          <span class="block text-[13px] text-muted">{{ [preset(v), kinds(v).join(' and '), v.published && 'published'].filter(Boolean).join(', ') }}</span>
          <span class="block font-mono text-xs text-dimmed">{{ [v.seconds && clock(v.seconds), v.clips.length && plural(v.clips.length, 'clip')].filter(Boolean).join(' · ') }}</span>
        </button>
      </li>
    </ul>
    <template #about>
      <ul class="space-y-5">
        <li v-for="f in formats" :key="f.file">
          <LibraryPlayer
            :model-value="watching === f.file" :src="fileUrl('out', f.file)" :picture="thumbUrl('out', f.file)" :label="`the ${f.kind} video`"
            @update:model-value="watching = $event ? f.file : null"
          />
          <div class="mt-2.5 flex flex-wrap items-center gap-2">
            <span class="w-full text-sm text-highlighted capitalize">{{ f.kind }}</span>
            <UButton v-if="watching === f.file" class="h-8" :aria-label="`Close the ${f.kind} video`" @click="watching = null">Close</UButton>
            <USelect :model-value="f.pick.value" :items="f.sizes" :aria-label="`File size, ${f.kind}`" class="h-8 w-38" @update:model-value="chosen[f.file] = $event" />
            <UButton class="h-8" :disabled="f.working" :loading="f.working" :aria-label="`${f.button} the ${f.kind} video`" @click="download(f.pick.value, f.pick.size)">{{ f.button }}</UButton>
          </div>
        </li>
      </ul>
      <div class="mt-5 flex items-center justify-between gap-3">
        <USwitch
          v-if="picked.clips.length" :model-value="picked.published" size="sm" label="Published" description="Its clips are not used again"
          :ui="{ label: 'font-normal' }" @update:model-value="setPublished(picked.name, $event === true)"
        />
        <UButton class="ms-auto text-error" @click="remove(picked)">Delete</UButton>
      </div>

      <section aria-labelledby="export-made" class="mt-7 border-t border-default pt-4">
        <h4 id="export-made" :class="heading">How it was made</h4>
        <p v-if="problem" role="alert" class="mb-3 text-[13px] text-error">{{ problem }}</p>
        <LibraryFacts :rows="facts" />
        <p v-if="about && !made" class="mt-3 text-[13px] text-muted">MontCS did not keep {{ picked.clips.length ? 'the rest' : 'its clips, its matches or the rest' }} yet when it made this one.</p>
      </section>
      <section v-if="made" aria-labelledby="export-preset" class="mt-7 border-t border-default pt-4">
        <h4 id="export-preset" :class="heading">The preset, {{ made.look.name }}</h4>
        <LibraryFacts :rows="settings" />
      </section>
      <section v-if="matches.length" aria-labelledby="export-matches" class="mt-7 border-t border-default pt-4">
        <h4 id="export-matches" :class="heading">From {{ plural(matches.length, 'match', 'matches') }}</h4>
        <ul class="space-y-1 text-[13px]">
          <li v-for="m in matches" :key="m.id">
            <LibraryLink v-if="m.match" @click="showIn('matches', m.id)">{{ matchName(m.match) }}</LibraryLink>
            <span v-else class="text-muted">{{ m.was ? `${mapName(m.was.map)}, ${shortDate(m.was.date)}: you have removed it` : 'A match you have removed' }}</span>
          </li>
        </ul>
      </section>
      <section v-if="shots.length" aria-labelledby="export-clips" class="mt-7 border-t border-default pt-4">
        <h4 id="export-clips" :class="heading">Its clips, in order</h4>
        <ol class="space-y-3">
          <li v-for="(s, i) in shots" :key="i" class="grid grid-cols-[96px_minmax(0,1fr)] gap-3 text-[13px] leading-snug">
            <LibraryThumb :src="s.now?.recorded ? thumbUrl('clips', s.now.file, s.now.made) : undefined" none="No picture" class="self-start" />
            <div>
              <LibraryLink v-if="s.now" @click="showIn('clips', s.now.id)">{{ s.title }}</LibraryLink>
              <span v-else>{{ s.title }}</span>
              <span class="block text-muted">{{ s.from }}</span>
              <span v-for="line in s.lines" :key="line" class="block text-muted">{{ line }}</span>
            </div>
          </li>
        </ol>
      </section>
      <section v-if="about" aria-labelledby="export-files" class="mt-7 border-t border-default pt-4">
        <h4 id="export-files" :class="heading">Its files</h4>
        <ul class="space-y-5"><li v-for="f in about.files" :key="f.file"><LibraryFacts :rows="fileFacts(f)" /></li></ul>
      </section>
    </template>
  </LibraryShelf>
</template>
