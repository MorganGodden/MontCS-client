<script setup lang="ts">
// The timeline (DESIGN.md, Layout): docked under the stage, edge to edge. Every lane is in the video's time: the
// ruler (drag to scrub), the clips (click one for its sentence in the column, drag to reorder, a seam for its way in)
// and the song (drag it, or use the arrow keys, to move the drop a bar at a time).
const { state, draft, choice, selected, openWord, songInfo, preview, time, span, clip, cut, act, move, nudge, addSpare, moveDrop, plan, openStep, recordAgain, recordingAgain } = useMontage()
const has = computed(() => Boolean(draft.value?.shots.length && songInfo.value))
const total = computed(() => span.value[1] - span.value[0])
/** A label that fits a thin box: 2×, WB (wallbang), SM (smoke). */
const short = (c: any) => c.kills === 1 ? (c.tags.includes('wallbang') ? 'WB' : 'SM') : `${c.kills}×`
const shots = computed(() => {
  if (!has.value) return []
  const all = draft.value.shots, lengths = all.map((s: any) => s.times.at(-1) - s.times[0])
  const sum = lengths.reduce((a: number, b: number) => a + b)
  const clips = all.filter((s: any) => !s.part)
  let before = 0
  return all.flatMap((s: any, n: number) => {
    // the montage before the video is one box, with its pictures side by side and its black end
    const montage = s.part && !s.camera, cuts = montage ? all.filter((x: any) => x.part && !x.camera) : [s]
    if (montage && s !== cuts[0]) return []
    const c = clip(s.id), length = cuts.at(-1).times.at(-1) - s.times[0], share = (from: number, to: number) => ({ left: `${(from - s.times[0]) / length * 100}%`, width: `${(to - from) / length * 100}%` }), at = before / sum * 100  // where its box starts in the strip, %
    before += length
    return [{
      s, c, length, at, montage,
      pictures: cuts.map((x: any) => ({ s: x, c: clip(x.id), at: share(x.times[0], x.black ?? x.times.at(-1)) })),
      marks: montage ? [] : s.times.slice(1, -1).map((k: number) => (k - s.times[0]) / length * 100),
      rest: montage ? `the intro: ${plural(cuts.length, 'kill')} in a rapid cut, then black.${cuts.some((x: any) => x.unrecorded || x.failed) ? ' Some cannot be shown yet.' : ''}` : `${s.part ? `the ${s.part}` : s.parent ? ', the replay' : ''}, ${c.weapons.join(', ')}, ${mapName(c.map)} round ${c.round}${s.part ? '' : `. Clip ${clips.indexOf(s) + 1} of ${clips.length}`}${s.drop ? ', the drop' : ''}.${s.failed ? ` Cannot be shown. ${s.failed}` : s.unrecorded ? ` ${c.recorded ? 'Its gun cam is not' : 'Not'} recorded yet.` : s.outdated ? ' Recorded with other game settings than yours now.' : ''}`,
      mine: n > 0 && cut(all[n - 1], s) in choice.cuts,
      seam: n > 0 && !(all[n - 1].part && !all[n - 1].camera),  // the montage ends in black
      into: s.part ? `the ${s.part}` : `clip ${clips.indexOf(s) + 1}`,
      way: n > 0 ? (state.value.moves[s.kind] ?? state.value.ordinary[s.kind] ?? s.kind) : '',
    }]
  }).map((x: any, i: number) => ({ ...x, i }))  // i: which box it is
})
/** The intro and the outro, as the stretch of the strip each takes, %. */
const parts = computed(() => ['intro', 'outro'].map(name => {
  const own = shots.value.filter((x: any) => x.s.part === name), length = own.reduce((sum: number, x: any) => sum + x.length, 0)
  return { name, at: own[0]?.at, width: length / total.value * 100 }
}).filter(p => p.width))

// the clips whose picture here was recorded with other game settings than the ones of now; a replay is its clip again
const old = computed(() => [...new Set(shots.value.filter((x: any) => x.s.outdated).map((x: any) => x.c))] as any[])

const strip = useTemplateRef<HTMLElement>('strip')
const boxes = () => [...strip.value!.querySelectorAll<HTMLElement>('[data-clip]')]
/** A clip's sentence opens in the column; from a seam, with its way in open. */
function pick(i: number, word: string | null = null) {
  const s = shots.value[i].s
  selected.value = s.id; preview.value!.seek(s.times[0] - preview.value!.start + 0.2)
  nextTick(() => { openWord.value = word })
}
function onKey(e: KeyboardEvent, i: number) {
  const step = ({ ArrowLeft: -1, ArrowRight: 1 } as any)[e.key]
  if (!step) return
  e.preventDefault()
  if (e.altKey) { if (!shots.value[i].s.parent) nudge(shots.value[i].s.id, step) }  // Alt+arrow moves the clip
  else boxes()[i + step]?.focus()
}

// --- Dragging a clip to reorder. Pointer events, because native drag and drop never starts on a button in Firefox.
const drag = ref<{ id: string, from: number, x0: number, dx: number, slot: number, line: number, on: boolean } | null>(null)
let dragged = false  // swallows the click that ends a drag
function grab(e: PointerEvent, i: number) {
  if (e.button !== 0 || e.pointerType === 'touch' || shots.value[i].s.parent) return  // on touch a swipe scrolls instead; the column moves clips there
  drag.value = { id: shots.value[i].s.id, from: i, x0: e.clientX, dx: 0, slot: i, line: 0, on: false }
  ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
}
function pull(e: PointerEvent) {
  const d = drag.value
  if (!d || (!d.on && Math.abs(e.clientX - d.x0) < 5)) return
  d.on = true; d.dx = e.clientX - d.x0
  // the new place is after every other clip whose middle is left of the pointer
  const box = strip.value!.getBoundingClientRect()
  const others = boxes().filter((_, j) => j !== d.from).map(c => c.getBoundingClientRect())
  d.slot = others.filter(r => r.left + r.width / 2 < e.clientX).length
  d.line = (d.slot ? others[d.slot - 1]!.right + 1 : others[0]!.left - 1) - box.left
}
function release() {
  const d = drag.value
  drag.value = null
  if (!d?.on) return
  dragged = true; setTimeout(() => { dragged = false })
  // the clips before its new place, without the intro, the outro and replays
  move(d.id, shots.value.filter((x: any) => x.s.id !== d.id).slice(0, d.slot).filter((x: any) => !x.s.parent).length)
}
const clickClip = (i: number) => { if (!dragged) pick(i) }

// --- Scrubbing: drag along the ruler, or use the arrow keys on it
const ruler = useTemplateRef<HTMLElement>('ruler')
let resume = false
const ticks = computed(() => Array.from({ length: Math.floor(total.value) + 1 }, (_, t) => t))
const seekTo = (t: number) => preview.value?.seek(t)
function scrubStart(e: PointerEvent) {
  if (e.button !== 0) return
  resume = Boolean(preview.value?.playing); preview.value?.pause()
  ruler.value!.setPointerCapture(e.pointerId); scrub(e)
}
function scrub(e: PointerEvent) {
  if (!ruler.value!.hasPointerCapture(e.pointerId)) return
  const r = ruler.value!.getBoundingClientRect()
  seekTo(Math.min(Math.max((e.clientX - r.left) / r.width, 0), 1) * total.value)
}
function scrubEnd() { if (resume) act(() => preview.value!.play()); resume = false }
function scrubKey(e: KeyboardEvent) {
  const to = ({ ArrowLeft: time.value - (e.shiftKey ? 5 : 1), ArrowRight: time.value + (e.shiftKey ? 5 : 1), Home: 0, End: total.value } as any)[e.key]
  if (to != null) { e.preventDefault(); seekTo(to) }
}

// --- Spare clips and the key
const spares = computed(() => (draft.value?.spare ?? []).map(clip).filter(Boolean)
  .sort((a: any, b: any) => a.reused - b.reused || b.score - a.score).map((c: any) => ({
    label: `${kills(c)}, ${c.weapons.join(', ')}, ${mapName(c.map)} round ${c.round}${c.recorded ? '' : ' (not recorded)'}${c.reused ? ' (in an unpublished video)' : ''}`,
    onSelect: () => addSpare(c.id, draft.value.shots.findIndex((s: any) => s.id === selected.value)),
  })))

// --- The song in the video's time, with the drop on the drop clip
const wave = useTemplateRef<HTMLCanvasElement>('wave')
const nearestBar = (t: number) => songInfo.value.bars.reduce((a: number, b: number) => Math.abs(songInfo.value.beats[b] - t) < Math.abs(songInfo.value.beats[a] - t) ? b : a)
const dropBeat = computed(() => has.value ? nearestBar(draft.value.shots.find((s: any) => s.drop).times[1]) : 0)
const dropAt = computed(() => songInfo.value?.beats[dropBeat.value] ?? 0)
let slide = 0  // px the song is dragged by
function drawWave() {
  const c = wave.value, info = songInfo.value
  if (!c || !info || !c.clientWidth || !total.value) return
  const w = c.clientWidth, h = c.clientHeight, [start] = span.value, per = info.peaks.length / info.duration
  c.width = w * devicePixelRatio; c.height = h * devicePixelRatio
  const g = c.getContext('2d')!
  g.scale(devicePixelRatio, devicePixelRatio)
  // one 2px bar every 3px, the loudest peak under it
  g.fillStyle = '#8c887f'
  const own = draft.value.shots
  for (let px = 0; px < w; px += 3) {
    const t0 = start + (px - slide) / w * total.value, t1 = start + (px + 3 - slide) / w * total.value
    const from = Math.max(Math.floor(t0 * per), 0), to = Math.min(Math.max(Math.floor(t1 * per), from + 1), info.peaks.length)
    if (from >= info.peaks.length || to <= 0) continue
    const p = Math.max(...info.peaks.slice(from, to)) * loudness(own, start + (px + 1.5) / w * total.value)  // as loud as it plays
    g.fillRect(px, h / 2 - p * h * 0.45, 2, Math.max(p * h * 0.9, 1))
  }
  const x = (dropAt.value - start) / total.value * w + slide
  g.fillStyle = '#dcb866'; g.fillRect(x - 1, 0, 2, h)
}
watch([songInfo, span, dropBeat, draft], drawWave, { flush: 'post' })
watch(openStep, () => nextTick(drawWave))  // back from the library, which hides it: nothing is drawn meanwhile
onMounted(() => { drawWave(); addEventListener('resize', drawWave) })
onUnmounted(() => removeEventListener('resize', drawWave))
let slideFrom: number | null = null
function slideStart(e: PointerEvent) {
  if (e.button !== 0) return
  slideFrom = e.clientX; (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
}
function sliding(e: PointerEvent) { if (slideFrom != null) { slide = e.clientX - slideFrom; drawWave() } }
function slideEnd() {
  if (slideFrom == null) return
  const seconds = slide / wave.value!.clientWidth * total.value
  slideFrom = null; slide = 0
  // dragged right, an earlier part of the song comes under the drop clip
  if (Math.abs(seconds) > 0.05) moveDrop(nearestBar(dropAt.value - seconds)); else drawWave()
}
function slideKey(e: KeyboardEvent) {
  const step = ({ ArrowRight: 1, ArrowLeft: -1 } as any)[e.key], bars = songInfo.value.bars
  const next = step && bars[bars.indexOf(choice.drop ?? dropBeat.value) + step]
  if (next != null) { e.preventDefault(); moveDrop(next) }
}
const lane = 'self-center font-serif text-[17px] text-muted italic'
</script>

<template>
  <section aria-labelledby="tl-h" class="flex h-48 shrink-0 flex-col border-t border-default px-8 pb-3.5">
    <div class="flex h-10.5 shrink-0 items-center gap-3.5">
      <h2 id="tl-h" class="font-mono text-[11px] font-medium tracking-[.14em] text-highlighted uppercase">Timeline</h2>
      <span class="shrink-0 text-[13px] text-muted">{{ has ? `${plural(draft.shots.filter((s: any) => !s.part).length, 'clip')}, ${clock(total)}` : 'No clips yet' }}</span>
      <template v-if="old.length">
        <span class="min-w-0 truncate text-[13px] text-warning">{{ old.length }} older {{ old.length === 1 ? 'recording' : 'recordings' }}</span>
        <UButton class="h-7 shrink-0 text-[13px]" :disabled="recordingAgain" @click="recordAgain(old)">{{ recordingAgain ? 'Recording again' : old.length === 1 ? 'Record it again' : 'Record them again' }}</UButton>
      </template>
      <div v-if="has" class="ms-auto flex shrink-0 items-center gap-2">
        <UDropdownMenu v-if="spares.length" :items="spares" :modal="false" :portal="false" :content="{ align: 'end' }">
          <UButton class="h-7 text-[13px]">Add a spare clip</UButton>
        </UDropdownMenu>
        <UButton v-if="Object.keys(choice.cuts).length" class="h-7 text-[13px]" @click="choice.cuts = {}; plan()">Reset transitions</UButton>
        <UPopover :content="{ align: 'end' }">
          <UButton class="h-7 text-[13px]">Key</UButton>
          <template #content>
            <ul aria-label="Key" class="grid gap-2 p-3.5 text-[13px] text-muted">
              <li class="flex items-center gap-2.5"><i class="h-3 w-[3px] rounded-full bg-primary" />Made from your clips</li>
              <li class="flex items-center gap-2.5"><i class="h-3 w-[3px] rounded-full bg-(--color-outline)" />Ordinary cut</li>
              <li class="flex items-center gap-2.5"><i class="size-2 rotate-45 bg-(--ui-text-highlighted)" />Picked by you</li>
              <li class="flex items-center gap-2.5"><i class="h-2 w-0.5 bg-kill" />Kill</li>
              <li class="flex items-center gap-2.5"><i class="h-3 w-4 border border-outline bg-[repeating-linear-gradient(135deg,var(--color-outline)_0_2px,transparent_2px_5px)]" />Not recorded yet</li>
              <li class="flex items-center gap-2.5"><i class="h-3 w-4 border border-dashed border-warning bg-(--color-outline)" />Other game settings</li>
              <li class="flex items-center gap-2.5"><i class="h-3 w-0.5 bg-primary" />The drop: drag the song to move it</li>
            </ul>
          </template>
        </UPopover>
      </div>
    </div>

    <div v-if="has" class="relative grid min-h-0 flex-1 grid-cols-[76px_minmax(0,1fr)] grid-rows-[22px_70px_40px] select-none">
      <span />
      <!-- the ruler: drag along it to scrub -->
      <div
        ref="ruler" role="slider" tabindex="0" aria-label="Playhead. Arrow keys move one second, with Shift five."
        aria-valuemin="0" :aria-valuemax="Math.round(total)" :aria-valuenow="Math.round(time)" :aria-valuetext="`${clock(time)} of ${clock(total)}`"
        class="relative cursor-ew-resize touch-none border-b border-default" @pointerdown="scrubStart" @pointermove="scrub" @pointerup="scrubEnd" @pointercancel="scrubEnd" @keydown="scrubKey"
      >
        <i v-for="tk in ticks" :key="tk" class="absolute bottom-0 w-px" :class="tk % 5 ? 'h-1 bg-(--ui-text-highlighted)/20' : 'h-2 bg-(--ui-text-highlighted)/40'" :style="{ left: `${tk / total * 100}%` }" />
        <span
          v-for="tk in ticks.filter(x => x % 10 === 0 && x < total - 3)" :key="'l' + tk"
          class="absolute top-0.5 ps-1 font-mono text-[10px] leading-none text-muted tabular-nums" :style="{ left: `${tk / total * 100}%` }"
        >{{ clock(tk) }}</span>
      </div>

      <span :class="lane">Clips</span>
      <div class="relative pt-1.5">
        <div ref="strip" role="listbox" aria-orientation="horizontal" aria-label="Clips in the video. Alt and an arrow key moves the focused clip." class="relative flex h-15.5 gap-0.5">
          <button
            v-for="x in shots" :key="x.s.id" :data-clip="x.s.id" type="button" role="option" :aria-selected="selected === x.s.id"
            class="@container relative min-w-0 cursor-grab overflow-hidden rounded-[3px] bg-accented p-0 text-start transition-[filter,opacity] hover:brightness-110"
            :class="[x.s.part && 'mt-4.5', x.montage && 'bg-black', drag?.on && drag.from === x.i ? 'z-30 cursor-grabbing opacity-90 shadow-2xl shadow-black' : '', drag?.on && drag.from !== x.i && 'opacity-60']"
            :style="{
              flex: `${x.length} 1 0`,
              transform: drag?.on && drag.from === x.i ? `translate(${drag.dx}px, -6px) scale(1.04)` : undefined,
            }"
            @click="clickClip(x.i)" @keydown="onKey($event, x.i)" @pointerdown="grab($event, x.i)" @pointermove="pull" @pointerup="release" @pointercancel="drag = null"
          >
            <!-- its picture, without its colours when it was recorded with other game settings -->
            <template v-for="p in x.pictures" :key="p.s.id">
              <i
                v-if="p.c.ready && p.s.video" class="absolute inset-y-0 bg-cover bg-center" :class="p.s.outdated && 'grayscale'"
                :style="{ ...p.at, backgroundImage: `url('${engineUrl(`/files/preview/${p.s.video}.jpg?made=${p.c.made}`)}')` }"
              />
            </template>
            <!-- not recorded yet, or it cannot be: striped, inside the selection ring -->
            <i v-if="x.s.unrecorded || x.s.failed" class="absolute inset-0.5 rounded-[2px] border border-outline bg-[repeating-linear-gradient(135deg,rgb(0_0_0/.6)_0_6px,transparent_6px_12px)]" />
            <!-- recorded with other game settings: a dashed edge, inside the selection ring -->
            <i v-else-if="x.s.outdated" class="absolute inset-0.5 rounded-[2px] border-2 border-dashed border-warning" />
            <i v-for="m in x.marks" :key="m" class="absolute top-0 h-2 w-0.5 -translate-x-1/2 bg-kill" :style="{ left: `${m}%` }" />
            <b v-if="x.s.drop" class="absolute top-2 left-1.5 rounded-[2px] bg-primary px-1.5 font-mono text-[10px] font-medium text-(--ui-bg)">DROP</b>
            <span v-if="!x.montage" class="absolute inset-x-0 bottom-0 hidden bg-linear-to-t from-black/80 to-transparent ps-1.5 pe-2 pt-3 pb-1.5 font-mono text-[11px] leading-none whitespace-nowrap text-(--ui-text-highlighted) @min-[2.25rem]:block">
              <span v-if="x.s.unrecorded || x.s.failed" aria-hidden="true" class="mb-1.5 hidden @min-[6.5rem]:block">{{ x.s.failed ? 'Failed' : 'Not recorded' }}</span>
              <span v-else-if="x.s.outdated" aria-hidden="true" class="mb-1.5 hidden @min-[6.5rem]:block">Older</span>
              <template v-if="!x.s.part"><span class="@min-[4.25rem]:hidden">{{ short(x.c) }}</span><span class="hidden @min-[4.25rem]:inline">{{ kills(x.c) }}</span></template>
            </span>
            <i v-if="selected === x.s.id && !drag?.on" class="absolute inset-0 rounded-[3px] inset-ring-2 inset-ring-primary" />
            <span class="sr-only">{{ x.rest }}</span>
          </button>
          <!-- the intro and the outro stand apart: lower, under their name, with a line to the video itself -->
          <span
            v-for="p in parts" :key="p.name" aria-hidden="true" :style="{ left: `${p.at}%`, width: `${p.width}%` }"
            class="pointer-events-none absolute top-0 z-20 h-15.5 border-primary font-mono text-[10px] leading-3.5 tracking-[.1em] text-primary uppercase"
            :class="p.name === 'intro' ? 'border-r-2 ps-0.5' : 'border-l-2 ps-1.5'"
          >{{ p.name }}</span>
          <!-- where a dragged clip lands -->
          <i v-if="drag?.on" class="pointer-events-none absolute -top-1 -bottom-1 z-40 w-[3px] -translate-x-1/2 rounded-full bg-primary" :style="{ left: `${drag.line}px` }" />
        </div>
        <!-- a seam on every cut, 24px wide to hit, to pick that clip's way in -->
        <template v-if="!drag?.on">
          <button
            v-for="x in shots.filter((x: any) => x.seam)" :key="'seam' + x.s.id" type="button"
            class="group absolute top-1.5 z-10 flex h-15.5 w-6 -translate-x-1/2 cursor-pointer justify-center p-0"
            :style="{ left: `${x.at}%` }" :aria-label="`Transition into ${x.into}: ${x.way}${x.mine ? ', picked by you' : ''}`" @click="pick(x.i, 'into')"
          >
            <i class="h-full w-[3px] rounded-full shadow-[0_0_0_1px_rgb(0_0_0/.5)] transition-[width] group-hover:w-[5px]" :class="x.s.steps ? 'bg-primary' : 'bg-(--color-outline)'" />
            <i v-if="x.mine" class="absolute -top-1 size-2 rotate-45 bg-(--ui-text-highlighted)" />
          </button>
        </template>
      </div>

      <span :class="lane">Song</span>
      <canvas
        ref="wave" tabindex="0" role="slider" :aria-label="`Song. The drop is at ${clock(dropAt)}; drag the song, or use the arrow keys, to move it a bar.`"
        aria-valuemin="0" :aria-valuemax="Math.round(songInfo.duration)" :aria-valuenow="Math.round(dropAt)" :aria-valuetext="`Drop at ${clock(dropAt)}`"
        class="mt-1.5 block h-[calc(100%-6px)] w-full cursor-grab touch-none active:cursor-grabbing"
        @pointerdown="slideStart" @pointermove="sliding" @pointerup="slideEnd" @pointercancel="slideEnd" @keydown="slideKey"
      />
      <!-- the playhead, with its handle under the ruler's labels -->
      <i
        class="pointer-events-none absolute top-3 bottom-0 z-20 w-0.5 -translate-x-1/2 bg-(--ui-text-highlighted) shadow-[0_0_0_1px_rgb(0_0_0/.5)] before:absolute before:top-0 before:-left-1 before:h-2.5 before:w-2.5 before:rounded-b-[5px] before:bg-(--ui-text-highlighted)"
        :style="{ left: `calc(76px + (100% - 76px) * ${total ? time / total : 0})` }"
      />
    </div>
    <div v-else class="grid min-h-0 flex-1 grid-cols-[76px_minmax(0,1fr)] grid-rows-[22px_70px_40px]">
      <span /><span class="border-b border-default" />
      <span :class="lane">Clips</span>
      <span class="mt-1.5 grid place-items-center rounded-[3px] border border-dashed border-(--ui-border-accented) font-serif text-[17px] text-muted italic">Your clips line up here, each kill on a beat.</span>
      <span :class="lane">Song</span>
      <span class="mt-1.5 grid place-items-center rounded-[3px] border border-dashed border-(--ui-border-accented) font-serif text-[17px] text-muted italic">The song you add plays here.</span>
    </div>
  </section>
</template>
