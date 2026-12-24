<script setup lang="ts">
// The library's matches: where the clips come from, and the clips and exports made from the one picked.
const { state, shelf, showIn, api, act, refresh, start, take } = useMontage()
const busy = computed(() => state.value.jobs.some((j: any) => j.state === 'running') || !state.value.songs.length)
const matches = computed(() => state.value.matches.map((m: any) => {
  const mine = state.value.clips.filter((c: any) => c.demo === m.id), left = mine.filter((c: any) => c.captured && !c.used && !c.failed).length
  return { ...m, mine, left, text: mine.length ? `${plural(left, 'clip')} left of ${mine.length}` : 'no clips' }
}))
const result = (m: any) => !m.score ? [] : m.score[0] > m.score[1] ? 'Won' : m.score[0] < m.score[1] ? 'Lost' : 'Tied'
const mode = (m: any) => m.mode.replace(/^./, (x: string) => x.toUpperCase())
const newest = (a: any, b: any) => b.date.localeCompare(a.date)
const { shown, tools } = useShelfList('matches', () => matches.value, m => [matchName(m), mode(m), result(m), m.code], [
  { id: 'map', label: 'Map', all: 'All maps', of: m => mapName(m.map) },
  { id: 'mode', label: 'Mode', all: 'All modes', of: mode },
  { id: 'result', label: 'Result', all: 'All results', of: result },
  { id: 'clips', label: 'Clips', all: 'With or without clips', of: m => m.left ? 'Clips left' : m.mine.length ? 'No clips left' : 'No clips' },
], [
  { label: 'Newest first', by: newest }, { label: 'Oldest first', by: (a, b) => newest(b, a) },
  { label: 'Most clips first', by: (a, b) => b.mine.length - a.mine.length || newest(a, b) }, { label: 'Longest first', by: (a, b) => b.seconds - a.seconds },
])
const picked = computed(() => shown.value.find((m: any) => m.id === shelf.matches) ?? shown.value[0])
const videos = computed(() => state.value.videos.filter((v: any) => v.clips.some((id: string) => id.startsWith(`${picked.value?.id}_`))))
const facts = computed<[string, string][]>(() => {
  const m = picked.value
  return [
    ['Played', fullDate(m.date)], ['Mode', mode(m)],
    ...m.score ? [['Result', `${result(m)} ${m.score.join('–')}`] as [string, string]] : [],
    ['Length', plural(Math.round(m.seconds / 60), 'minute')], ...m.code ? [['Share code', m.code] as [string, string]] : [],
  ]
})
const remove = (m: any) => act(async () => {
  if (!await confirm(`Remove this ${mapName(m.map)} match and its ${plural(m.mine.filter((c: any) => !c.used && !c.failed).length, 'clip')}?`)) return
  await api('/demos/' + m.id, { method: 'DELETE' }); await refresh()
})
const heading = 'mb-3 font-serif text-[22px] leading-tight text-highlighted'
</script>

<template>
  <LibraryShelf label="Matches" :title="picked && matchName(picked)">
    <p class="mb-4 max-w-[60ch] text-[13px] leading-relaxed text-muted">Only the kinds of clips you pick are captured: 2 or more kills close together, smoke kills and wallbangs. Change them on the Clips tab, under Clips to capture. Once you tick a finished video as published, its clips are not used again.</p>
    <div class="flex flex-wrap items-center gap-3">
      <UButton variant="outline" :disabled="busy" class="h-10 px-4 text-highlighted ring-(--color-outline)" @click="start(true, 'new')">Check for new matches</UButton>
      <FilePick label="Add demo files" accept=".dem" multiple @pick="take" />
    </div>
    <LibraryTools :tools="tools" class="mt-7 mb-3" />
    <ul v-if="shown.length" class="border-b border-default">
      <li v-for="m in shown" :key="m.id" class="border-t border-default">
        <button
          type="button" :aria-current="m.id === picked.id || undefined" @click="shelf.matches = m.id"
          class="flex w-full cursor-pointer flex-wrap items-baseline gap-x-4 gap-y-0.5 px-2 py-2.5 text-start hover:bg-accented aria-[current]:bg-elevated aria-[current]:shadow-[inset_2px_0_var(--ui-primary)]"
        >
          <strong class="w-20 font-medium text-highlighted">{{ mapName(m.map) }}</strong>
          <span class="w-14 font-mono text-xs text-muted">{{ shortDate(m.date) }}</span>
          <span class="w-14 font-mono text-xs text-muted tabular-nums">{{ m.score?.join('–') }}</span>
          <span class="font-mono text-xs text-muted tabular-nums">{{ m.text }}</span>
        </button>
      </li>
    </ul>
    <template #about>
      <LibraryFacts :rows="facts" />
      <section aria-labelledby="match-clips" class="mt-7 border-t border-default pt-4">
        <h4 id="match-clips" :class="heading">Its clips</h4>
        <p v-if="!picked.mine.length" class="text-[13px] text-muted">Nothing in it counts as a clip.</p>
        <ul class="space-y-2.5">
          <li v-for="c in picked.mine" :key="c.id" class="grid grid-cols-[96px_minmax(0,1fr)] items-center gap-3 text-[13px]">
            <LibraryThumb :src="c.recorded ? thumbUrl('clips', c.file, c.made) : undefined" none="None yet" />
            <span><LibraryLink @click="showIn('clips', c.id)">{{ kills(c) }}, {{ c.weapons.join(', ') }}</LibraryLink>
              <span class="block text-muted">Round {{ c.round }}{{ c.used ? ', published' : '' }}{{ leftOut(c) && `, ${leftOut(c).toLowerCase()}` }}</span></span>
          </li>
        </ul>
      </section>
      <section aria-labelledby="match-videos" class="mt-7 border-t border-default pt-4">
        <h4 id="match-videos" :class="heading">Exports with its clips</h4>
        <p v-if="!videos.length" class="text-[13px] text-muted">None yet.</p>
        <LibraryLink v-for="v in videos" :key="v.name" class="block text-[13px]" @click="showIn('exports', v.name)">{{ videoTitle(v) }}</LibraryLink>
      </section>
      <div class="mt-7 border-t border-default pt-4"><UButton class="text-error" @click="remove(picked)">Remove this match</UButton></div>
    </template>
  </LibraryShelf>
</template>
