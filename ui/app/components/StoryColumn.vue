<script setup lang="ts">
// The column (DESIGN.md, Layout and The sentence): the state in words, the video as a sentence whose underlined
// words are settings (the open one in italics, its choices right under it), and a clip's own sentence once it is clicked
// in the timeline.
import type { Action, Choice } from '~/utils/choices'

const { state, draft, choice, selected, openWord, openStep, showIn, copying, clip, cut, plan, length, lengthName, setLength, setCut, setCam, setEmphasis, nudge, order, leaveOut, setNever, addSpare, start, presetId, setPreset } = useMontage()
const presets = usePresets()
const next = useNextStep()
const shell = '__TAURI_INTERNALS__' in window
const CLIP_WORDS = ['into', 'camera', 'angle', 'big']
// a word of the video's sentence closes when a clip is clicked; the timeline's seams open 'into' themselves
watch(selected, () => { if (openWord.value && !CLIP_WORDS.includes(openWord.value)) openWord.value = null })

const at = computed(() => draft.value?.shots.findIndex((s: any) => s.id === selected.value) ?? -1)
const shot = computed(() => at.value >= 0 ? draft.value.shots[at.value] : null)
// an intro and an outro are not clips of the video: they are not counted, and the preset says what they are
const clips = computed(() => draft.value?.shots.filter((s: any) => !s.part) ?? [])
const mode = computed(() => shot.value ? 'clip' : 'video')
const kicker = computed(() => mode.value === 'clip' ? [shot.value!.part ? cap(shot.value!.part) : `Clip ${clips.value.indexOf(shot.value) + 1} of ${clips.value.length}`, ...(shot.value!.part && !shot.value!.camera ? [] : clip(shot.value!.id)?.tags ?? [])].join(' · ') : next.value.kicker)

// --- Words, written for the sentence: each reads in it whatever is chosen
const cap = (s: string) => s[0]!.toUpperCase() + s.slice(1)
const INTO: Record<string, string> = {
  cut: 'with a hard cut', dissolve: 'with a dissolve', white: 'with a white flash', slide: 'with a slide', rise: 'with a slide up',
  blur: 'with a blur', portal: 'through a victim portal', dive: 'with a target dive', radar: 'with a map flight',
  flick: 'with a flick-through', gun: 'with the gun staying', burn: 'with a muzzle burn',
}
const CAMERA: Record<string, string> = { pov: 'in first person', whole: 'with the gun cam', switch: 'with the gun cam from the kill', replay: 'with a replay after' }
const ANGLE: Record<string, string> = { rifle: 'behind the gun', face: 'facing the player', orbit: 'circling' }
const into = (kind: string) => INTO[kind] ?? `with ${(state.value.moves[kind] ?? state.value.ordinary[kind] ?? kind).toLowerCase()}`
const filmed = (shape: string) => CAMERA[shape] ?? state.value.shapes[shape].toLowerCase()
// a choice under 'Comes in' leaves out the 'with a' the sentence needs: 'Hard cut', 'The gun staying', 'Through a victim portal'
const wayIn = (kind: string) => cap(into(kind).replace(/^with (an? )?/, ''))
const from = (angle: string) => ANGLE[angle] ?? state.value.angles[angle].toLowerCase()

type Part = { text?: string, id?: string, word?: string, what?: string, end?: string }
const t = (text: string): Part => ({ text })
// end: the punctuation after a word, kept in its button: after the button, it can wrap onto a line of its own
const w = (id: string, word: string, what: string, end = ''): Part => ({ id, word, what, end })
const song = computed(() => state.value?.songs.find((x: any) => x.id === draft.value?.song))
const videoParts = computed<Part[]>(() => {
  const d = draft.value
  if (!d?.shots.length) return []
  // the preset comes after the clips, so any name reads: "A 1:04 cut of 12 clips in Velocity, set to Night Drive."
  return [t('A '), w('length', clock(d.seconds), 'the length'), t(' cut of '), w('clips', plural(clips.value.length, 'clip'), 'the clips'),
    t(' in '), w('preset', presets.get(presetId())?.name ?? '', 'the preset', ','), t(' set to '), w('song', songTitle(song.value?.name ?? ''), 'the song', '.')]
})

// --- The clicked clip. A replay goes with its clip; the clip that has a replay is filmed in the replay.
const camera = computed(() => {
  const s = shot.value
  if (!s) return null
  const id = s.parent ?? s.id, film = draft.value.shots.find((x: any) => x.parent === id && !x.part) ?? draft.value.shots.find((x: any) => x.id === id)
  const shape = film?.camera?.shape ?? 'pov', angle = film?.camera?.angle ?? 'rifle'
  return { id, shape, angle, waiting: shape !== 'pov' && Boolean(film?.unrecorded), auto: !choice.cams[id] && shape !== 'pov' }
})
const way = computed(() => {
  const before = draft.value?.shots[at.value - 1]
  if (!before || before.part && !before.camera) return null  // the montage's cuts are its own
  const s = shot.value, key = cut(draft.value.shots[at.value - 1], s)
  return { key, kind: s.kind as string, fits: s.fits as string[], wanted: choice.cuts[key] as string | undefined }
})
const big = computed(() => Boolean(shot.value?.emphasis))
const clipParts = computed<Part[]>(() => {
  const c = camera.value
  if (!c) return []
  const enters = way.value ? [t('It comes in '), w('into', into(way.value.kind), 'the transition in')] : [t(at.value ? 'It comes in after the intro' : 'It opens the video')]
  if (shot.value.part) return [...enters, t(`. The preset has this ${shot.value.part}.`)]
  return [...enters,
    t(', filmed '), w('camera', filmed(c.shape), 'how it is filmed'), ...c.shape !== 'pov' ? [t(', '), w('angle', from(c.angle), 'where the camera is')] : [],
    t(', with big kill messages '), w('big', big.value ? 'on' : 'off', 'big kill messages'), t('.')]
})
const title = computed(() => {
  const s = shot.value, c = s && clip(s.id)
  if (s?.part && !s.camera) return `The intro: ${plural(draft.value.shots.filter((x: any) => x.part && !x.camera).length, 'kill')} in a rapid cut, then black.`
  return c ? `${s.part ? `The ${s.part}: ` : s.parent ? 'The replay: ' : ''}${headline(c)}` : ''
})
const aside = computed(() => {
  const s = shot.value, c = s && clip(s.id), cam = s?.part ? null : camera.value
  if (!c) return []
  return [c.reused && 'Also in a video you have not published.',
    s.failed && `This clip cannot be shown. ${s.failed}`,
    s.outdated && 'It was recorded with other game settings than the ones you have now, or with CS2\'s own killfeed in the picture. The timeline can record it again.',
    s.part && s.unrecorded && `The ${s.part} is recorded with your next recording.`,
    cam?.waiting && 'The gun cam is recorded with your next recording.',
    cam?.auto && 'The drop gets the gun cam by itself.',
    way.value?.wanted && way.value.wanted !== way.value.kind && `${cap(into(way.value.wanted))} does not fit here once the clips are on the beat, so it comes in ${into(way.value.kind)}.`,
  ].filter(Boolean) as string[]
})

// --- A word's choices
type Panel = { legend: string, name: string, items?: Choice[], value?: any, actions?: Action[], columns?: 1 | 2, pick?: (v: any) => void, footer?: { label: string, run: () => void } }
const spares = computed(() => (draft.value?.spare ?? []).map(clip).filter(Boolean).sort((a: any, b: any) => a.reused - b.reused || b.score - a.score))
const panel = computed<Panel | null>(() => {
  const s = state.value, d = draft.value, cam = camera.value
  if (!d?.shots.length) return null
  const standard = length.value ?? s.minimum
  switch (openWord.value) {
    case 'length': return {
      legend: 'At least this long', name: 'length', columns: 2, value: choice.seconds == null || choice.seconds === standard ? 'default' : choice.seconds,
      items: [{ value: 'default', label: `Your default: ${lengthName(standard).toLowerCase()}` },
        ...s.lengths.filter((x: number) => x !== standard).map((x: number) => ({ value: x, label: lengthName(x) }))],
      pick: v => setLength(v === 'default' ? null : v), footer: { label: 'Change your default in Settings', run: () => { openStep.value = 'settings' } },
    }
    case 'preset': return {
      legend: 'Preset, for this video', name: 'preset', value: presetId(),
      items: presets.all.value.map(({ id, preset, own }) => ({ value: id, label: preset.name, montcs: !own, desc: `${id === presets.defaultId.value ? 'Your default. ' : ''}${summary(preset)}.` })),
      pick: v => setPreset(v === presets.defaultId.value ? null : v), footer: { label: 'Your presets', run: () => { openStep.value = 'presets' } },
    }
    case 'clips': return {
      legend: `${plural(clips.value.length, 'clip')} in this video, ${spares.value.length} spare`, name: 'clips',
      actions: [...spares.value.slice(0, 4).map((c: any) => ({
        label: `Add ${c.kills === 1 ? kills(c).toLowerCase() : kills(c)}, ${c.weapons.join(', ')}, ${mapName(c.map)} round ${c.round}`,
        desc: !c.recorded ? 'Recorded with your next recording.' : c.reused ? 'Also in a video you have not published.' : undefined,
        run: () => { addSpare(c.id, -1); openWord.value = null },
      })), { label: 'Check for new matches', desc: 'Gets your latest games from Steam and records the new clips.', run: () => { start(true, 'new'); openWord.value = null } }],
      footer: { label: 'Open the library', run: () => showIn('clips') },
    }
    case 'song': return {
      legend: 'Song', name: 'song', value: choice.song ?? '',
      items: [{ value: '', label: 'Pick for me', desc: choice.song ? 'A song you have used least.' : `Now ${songTitle(song.value?.name ?? '')}.` },
        ...s.songs.map((x: any) => ({ value: x.id, label: songTitle(x.name), desc: x.uses ? `Used ${x.uses === 1 ? 'once' : `${x.uses} times`}` : 'Not used yet' }))],
      pick: v => { choice.song = v || null; choice.drop = null; plan() }, footer: { label: 'Add a song', run: () => showIn('songs') },
    }
    case 'into': return way.value && {
      legend: 'Comes in', name: 'into', columns: 2, value: way.value.fits.find(k => k === way.value!.wanted) ?? 'auto',  // one picked before may not fit any more
      items: [{ value: 'auto', label: 'Automatic', desc: way.value.wanted ? 'What fits the beat best.' : `Now ${into(way.value.kind).replace(/^with /, '')}.` },
        ...way.value.fits.map(k => ({ value: k, label: wayIn(k) }))],
      pick: v => setCut(way.value!.key, v === 'auto' ? '' : v),
    }
    case 'camera': return cam && {
      legend: 'Filmed', name: 'camera', value: cam.shape,
      items: Object.keys(s.shapes).map(k => ({ value: k, label: cap(filmed(k)) })), pick: v => setCam(cam.id, v, cam.angle),
    }
    case 'angle': return cam && {
      legend: 'Where the camera is', name: 'angle', value: cam.angle,
      items: Object.keys(ANGLE).filter(k => k in s.angles).map(k => ({ value: k, label: cap(from(k)) })), pick: v => setCam(cam.id, cam.shape, v),
    }
    case 'big': return cam && {
      legend: 'Big kill messages', name: 'big', value: big.value,
      items: [{ value: false, label: 'Off' }, { value: true, label: 'On', desc: 'Your kills show large after each kill: in 16:9 in place of the killfeed, on vertical below the crosshair. On by itself for smoke kills and wallbangs.' }],
      pick: v => setEmphasis(cam.id, v),
    }
  }
  return null
})
const toggle = (id: string) => { openWord.value = openWord.value === id ? null : id }
const pick = (v: any) => { panel.value?.pick?.(v); openWord.value = null }
// in a small window the choices can open below the fold: bring them up
watch(openWord, async (id) => {
  if (!id) return
  await nextTick()
  document.getElementById('choices')?.scrollIntoView({ block: 'nearest', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
})

const notes = computed(() => {
  const jobs = state.value?.jobs ?? [], last = jobs.filter((j: any) => ['done', 'failed'].includes(j.state)).at(-1)
  const items: [string, boolean][] = [...copying.values()].map(text => [text, false])
  for (const j of jobs) if (j.state === 'failed' && j.id > jobs.at(-1).id - 3) items.push([`${j.label} did not work. ${j.text}`, true])
  if (last?.state === 'done' && last.text) items.push([last.text, false])
  return items
})
useHead({ title: () => next.value.job?.fraction != null ? `${Math.round(next.value.job.fraction * 100)}% MontCS` : 'MontCS' })
const word = 'cursor-pointer underline decoration-1 underline-offset-[.15em] transition-colors hover:decoration-primary'
</script>

<template>
  <aside aria-label="Your video" class="min-w-0 overflow-y-auto border-s border-default px-11 pt-10 pb-8 max-[1100px]:px-8 max-[860px]:px-6 max-[860px]:pt-7 [scrollbar-color:var(--ui-border-accented)_transparent] [scrollbar-width:thin]" @keydown.esc="openWord = null">
    <BackButton v-if="mode === 'clip'" class="-mt-1 mb-4" @click="selected = null">Back to the whole video</BackButton>
    <p role="status" class="mb-3.5 font-mono text-[11px] tracking-[.14em] text-muted uppercase">{{ kicker }}</p>

    <template v-if="mode === 'clip'">
      <h2 class="mb-3.5 font-serif text-[38px] leading-[1.08] max-[1100px]:text-[32px] max-[860px]:text-[28px] tracking-[-.01em] text-highlighted">{{ title }}</h2>
      <p class="font-serif text-[25px] leading-[1.3] max-[860px]:text-[22px]">
        <template v-for="(p, i) in clipParts" :key="i">
          <button
            v-if="p.word" type="button" :class="[word, openWord === p.id ? 'italic decoration-primary' : 'decoration-(--color-underline)']"
            :aria-expanded="openWord === p.id" :aria-controls="openWord === p.id ? 'choices' : undefined" :aria-label="`${p.word}: ${p.what}. Change it`" @click="toggle(p.id!)"
          >{{ p.word }}</button><template v-else>{{ p.text }}</template>
        </template>
      </p>
      <WordChoices v-if="panel" id="choices" v-bind="panel" @pick="pick" />
      <ul v-if="aside.length" class="mt-4 space-y-1 text-[13px] text-muted">
        <li v-for="a in aside" :key="a">{{ a }}</li>
      </ul>
      <div v-if="!shot.parent" class="mt-6.5 flex flex-wrap gap-2 border-t border-default pt-4">
        <UButton icon="i-lucide-chevron-left" :disabled="order()[0] === selected" @click="nudge(selected!, -1)">Move earlier</UButton>
        <UButton trailing-icon="i-lucide-chevron-right" :disabled="order().at(-1) === selected" @click="nudge(selected!, 1)">Move later</UButton>
      </div>
      <div v-if="!shot.parent" class="mt-2 flex flex-wrap gap-2">
        <UButton @click="leaveOut(selected!)">Remove clip</UButton>
        <UButton @click="setNever(selected!, true)">Never use clip</UButton>
        <p class="w-full text-[13px] leading-snug text-muted">Remove clip: the next video can still use it. Never use clip: it stays out of every new video.</p>
      </div>
    </template>

    <template v-else>
      <h2 v-if="!next.sentence" class="font-serif text-[46px] leading-[1.1] tracking-[-.01em] text-balance max-[1100px]:text-[40px] max-[860px]:text-[34px] text-highlighted">{{ next.title }}</h2>
      <template v-else>
        <h2 class="sr-only">Your video</h2>
        <p class="font-serif text-[46px] leading-[1.1] tracking-[-.01em] text-highlighted max-[1100px]:text-[40px] max-[860px]:text-[34px]">
          <template v-for="(p, i) in videoParts" :key="i">
            <button
              v-if="p.word" type="button" class="cursor-pointer"
              :aria-expanded="openWord === p.id" :aria-controls="openWord === p.id ? 'choices' : undefined" :aria-label="`${p.word}: ${p.what}. Change it`" @click="toggle(p.id!)"
            ><span :class="[word, openWord === p.id ? 'italic decoration-primary' : 'decoration-(--color-underline)']">{{ p.word }}</span>{{ p.end }}</button><template v-else>{{ p.text }}</template>
          </template>
        </p>
        <WordChoices v-if="panel" id="choices" v-bind="panel" @pick="pick" />
      </template>
      <div
        v-if="next.part != null || next.busy" role="progressbar" :aria-label="next.kicker" aria-valuemin="0" aria-valuemax="100"
        :aria-valuenow="next.part == null ? undefined : Math.round(next.part * 100)" class="mt-5.5 h-0.5 overflow-hidden bg-(--ui-border)"
      >
        <div class="h-full" :class="[next.warn ? 'bg-warning' : 'bg-primary', next.busy && 'w-1/3 animate-pulse']" :style="next.busy ? undefined : { width: `${next.part! * 100}%` }" />
      </div>
      <p v-if="next.detail" aria-live="polite" class="mt-5 max-w-[36ch] text-base leading-relaxed text-pretty" :class="next.warn ? 'text-warning' : 'text-muted'">{{ next.detail }}</p>
      <div v-if="next.kind === 'song'" class="mt-6"><SongForm first /></div>
      <div v-if="next.kind === 'signin' && !shell" class="mt-6"><SignIn /></div>
      <GoldButton v-if="next.go" large class="mt-6" @click="next.go.run()">{{ next.go.label }}</GoldButton>
      <UButton v-if="next.more" class="mt-6 h-10 px-4" @click="next.more.run()">{{ next.more.label }}</UButton>
      <ul v-if="notes.length" class="mt-6 space-y-1 text-[13px]">
        <li v-for="([text, failed], i) in notes" :key="i" class="wrap-anywhere" :class="failed ? 'text-error' : 'text-muted'">{{ text }}</li>
      </ul>
    </template>
  </aside>
</template>
