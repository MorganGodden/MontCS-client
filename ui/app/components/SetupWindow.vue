<script setup lang="ts">
// The setup window (DESIGN.md, The setup window): the whole page of the medium window the shell opens once this PC is
// signed in, until the person finishes or closes it, and again from Settings. One step after another, none skipped: the
// preset for every video (one of MontCS's, or their own), then its speed, effects, transitions made from clips and gun cam
// on the drop, then how CS2 looks while it records, which clips are recorded at all, and last the formats, on
// Finish. A step that changes one of MontCS's presets makes it one of their own. Effects and transitions show all their examples at once. An example only
// changes when something is picked, never from pointing or scrolling. Nothing is kept until "Open MontCS".
import { invoke } from '@tauri-apps/api/core'
import type { Preset } from '~/utils/presets'

const { state, api, formats: kept, setFormats } = useMontage()
const presets = usePresets()
useHead({ title: 'Set up MontCS' })

type Step = 'preset' | 'speed' | 'effects' | 'transitions' | 'guncam' | 'game' | 'clips' | 'done'
const NAMES: Record<Step, string> = { preset: 'Preset', speed: 'Speed', effects: 'Effects', transitions: 'Transitions', guncam: 'Gun cam', game: 'Game', clips: 'Clips', done: 'Finish' }
const NUM = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve']
const cap = (s: string) => s[0]!.toUpperCase() + s.slice(1)

const at = ref<Step>('preset')
const reached = ref(0)  // the furthest step seen: the header goes back to any, and on only as far as this
const pick = ref<string>('velocity')  // velocity, cinematic, or own
const own = ref<Preset | null>(null)  // the one of their own being made
let ownId: string | null = null  // when it is one they made before
const from = ref('')  // MontCS's preset that became it when a step changed it, by name
const capture = ref<Capture>({})  // by kind of clip; the engine keeps it
const game = ref<Game>({ graphics: 'mine', gun: 'mine', dof: 'off' })  // how CS2 looks; the engine keeps it
const shownGame = ref<[string, string] | null>(null)  // the example of the choice touched last, and what it shows
const focus = ref<string | null>(null)  // what the preset editor is on, for its example
const formats = ref<string[]>([])
const progress = ref<number | null>(null)
const failed = ref('')

onMounted(async () => {
  try {
    setEngine(await invoke('engine'))
    state.value = await api('/state')
    capture.value = { ...state.value.capture }
    game.value = { ...state.value.game }
    await loadPresets()
    formats.value = kept.value
  } catch (e: any) { failed.value = e.message ?? String(e) }
  // from the default as it is: a second time from Settings starts where the first left off
  const id = presets.defaultId.value
  if (presets.mine.value[id]) { pick.value = 'own'; own.value = copied(presets.mine.value[id]); ownId = id }
  else pick.value = presets.builtIn.value[id] ? id : 'velocity'
})

const copied = (p: Preset): Preset => JSON.parse(JSON.stringify(p))
const ready = computed(() => Boolean(state.value?.looks && state.value?.timings))
const isOwn = computed(() => pick.value === 'own')
const preset = computed<Preset | undefined>(() => isOwn.value ? own.value ?? undefined : presets.builtIn.value[pick.value])
const steps: Step[] = ['preset', 'speed', 'effects', 'transitions', 'guncam', 'game', 'clips', 'done']
const index = computed(() => steps.indexOf(at.value))
const go = (step: Step) => { at.value = step; focus.value = null; progress.value = null; reached.value = Math.max(reached.value, index.value) }
const next = computed(() => steps[index.value + 1])
const back = computed(() => steps[index.value - 1])
const still = ref(matchMedia('(prefers-reduced-motion: reduce)').matches)  // the examples of Effects and Transitions stopped, all together
const wide = computed(() => ['effects', 'transitions', 'clips'].includes(at.value))  // no example on the right: each option has its own, or there is none

// --- The preset
function pickPreset(id: string) {
  pick.value = id
  if (id === 'own' && !own.value) startFrom('velocity')
  focus.value = null
}
function startFrom(id: string) { own.value = { ...copied(presets.builtIn.value[id]!), name: own.value?.name || presets.freeName('My preset') }; from.value = ''; focus.value = null }
/** What a step changes. One of MontCS's presets stays as it is: it becomes one of their own, changed. */
function change(to: Partial<Preset>) {
  if (!isOwn.value) {
    const theirs = presets.builtIn.value[pick.value]!
    own.value = { ...copied(theirs), name: presets.freeName('My preset') }
    ownId = null; from.value = theirs.name; pick.value = 'own'
  }
  own.value = { ...own.value!, ...to }
}
const PRESETS: [string, string, string][] = [
  ['velocity', 'Velocity', 'Fast and punchy: bursts, zoom, shake, flashes.'],
  ['cinematic', 'Cinematic', 'Calm: soft speed, plain cuts, softer colour.'],
  ['own', 'Your own', 'Start from one of these and change anything.'],
]
// one of their own needs a name of its own: not MontCS's, and not another of theirs
const nameSays = computed(() => isOwn.value && own.value ? presets.nameSays(own.value.name, ownId) : '')
const unnamed = computed(() => Boolean(nameSays.value))

// --- Speed
const speedName = (id: string) => SPEEDS.find(s => s[0] === id)?.[1] ?? id
const timing = computed(() => preset.value?.speed ?? 'snap')
const SPEED_CHOICES: [string, string, string][] = [
  ['snap', 'Snap', 'Real time in fights, a burst between kills.'],
  ['glide', 'Glide', 'Long, soft changes. Never very fast.'],
  ['impact', 'Impact', 'A sudden hold in slow motion on every kill.'],
  ['rush', 'Rush', 'Faster overall, with the hardest bursts.'],
  ['none', 'No speed changes', 'Real time. Only the first kill is on a beat.'],
]
const speedLabel = computed(() => speedName(timing.value))

// --- Effects: all but the speed, transitions and gun cam, which have steps of their own
const EFFECT_GROUPS: [string, string[]][] = [['On the kill', ['zoom', 'shake', 'flash', 'scope', 'shots']], ['Colour', ['color']], ['Light', ['glow', 'shine', 'vignette']], ['Detail', ['clarity', 'sharpen', 'shutter']], ['Vertical videos', ['killfeed']]]
// What to look for in each example (scripts/examples.py, pairs()), and whether its after is right of its before, not below.
const SHOWS: Record<string, { says: string, side?: boolean }> = {
  zoom: { says: 'On each kill the picture jumps in, out past the gold frame, and settles. A still, 5 times slower.' },
  shake: { says: 'On each kill the picture jolts around the white cross. A still, close up, 5 times slower.' },
  flash: { says: 'Each kill lights the picture up for a moment. A still, 8 times slower.' },
  scope: { says: 'After a kill through a sniper’s scope, the picture comes out of the scope. 3 times slower.' },
  shots: { says: 'Each kill’s gunshot is heard over the song: the gold shapes. Play it with sound to hear them.' },
  shutter: { says: 'Fast turns smear, as a real camera films them. A quick turn, one frame at a time.' },
  color: { says: 'Stronger contrast and richer colour, right of the line.', side: true },
  sharpen: { says: 'Crisper edges, right of the line: darks darker, lights lighter. The sticker on the gun, pixel by pixel.', side: true },
  glow: { says: 'Muzzle flashes and bright lights spill into the picture around them, right of the line.', side: true },
  shine: { says: 'Glints and reflections light up, right of the line. Even walls and skies stay as they are.', side: true },
  clarity: { says: 'More texture and depth, right of the line.', side: true },
  vignette: { says: 'The corners darken, so the eye stays in the middle.' },
  killfeed: { says: 'The killfeed shows at the top, where a vertical crop would cut them off.' },
}
const groups = computed(() => EFFECT_GROUPS.map(([legend, ids]) => [legend, ids.filter(e => state.value?.effects[e])] as const).filter(g => g[1].length))
const isOn = (effect: string) => Boolean(preset.value && hasEffect(effect, preset.value))
const before = new Map<string, Preset>()  // an effect switched off comes back as it was
function flip(effect: string) {
  if (isOn(effect)) { before.set(effect, copied(preset.value!)); change(withoutEffect(effect)) }
  else change(withEffect(effect, before.get(effect), presets.builtIn.value.velocity))
}

// --- Transitions
const moves = computed<[string, string][]>(() => Object.entries(state.value?.moves ?? {}))
const transitionsOn = computed(() => isOn('transitions'))
const hasMove = (id: string) => Boolean(preset.value?.moves.includes(id))
const flipMove = (id: string) => change({ moves: moves.value.map(m => m[0]).filter(m => m === id ? !hasMove(m) : hasMove(m)) })

// The next step's examples are got ready while this one is looked at, one after another so the page stays smooth.
let soon: ReturnType<typeof setTimeout> | undefined
watch(at, step => {
  clearTimeout(soon)
  soon = setTimeout(async () => {
    const names = step === 'speed' ? groups.value.flatMap(g => g[1].map(e => `pair-${e}`)) : step === 'effects' ? moves.value.map(m => `move-${m[0]}`) : []
    for (const name of names) if (at.value === step) await exampleSheet(name).catch(() => {})  // its card says it is missing
  }, 800)  // after its own example and curve have started
})

// --- Gun cam
const dropCam = computed(() => camOn.value ? preset.value!.guncam : before.get('guncam')?.guncam ?? 'switch')
const camOn = computed(() => isOn('guncam'))
const setCam = (on: boolean) => { if (on !== camOn.value) flip('guncam') }
const CAM_SAYS: Record<string, string> = {
  switch: 'The clip on the song’s biggest moment switches to a camera behind your gun, from just before its last kill.',
  replay: 'The clip on the song’s biggest moment plays its last kill again from a camera behind your gun, after a white flash.',
  whole: 'The clip on the song’s biggest moment is filmed from a camera behind your gun.',
}

// --- Clips: which kinds are recorded
const captured = computed(() => kindsPicked(capture.value))
const captures = computed(() => {  // the word on Finish, and what follows it
  const n = captured.value.length, hs = captured.value.filter(id => capture.value[id] === 'headshots').length
  const [word, of] = n === CLIP_KINDS.length ? ['every kind', ' of clip'] : [`${NUM[n]} of ${NUM[CLIP_KINDS.length]} kinds`, ' of clips']
  return { word, rest: of + (!hs ? '' : hs === n ? ', headshots only' : `, ${NUM[hs]} of them headshots only`) }
})

// --- Game: how CS2 looks while it records
const gameSays = computed(() => {  // the word on Finish, and what follows it
  const g = game.value, gun = { mine: '', further: 'the gun further away', furthest: 'the gun furthest away', hidden: 'no gun' }[g.gun]
  const extras = [gun, g.dof !== 'off' && `${g.dof} depth of field`].filter(Boolean) as string[]
  return { word: g.graphics === 'max' ? 'max graphics' : 'your own graphics', rest: extras.length ? ` with ${extras.join(', ').replace(/, ([^,]*)$/, ' and $1')}` : '' }
})

// --- The example beside a step, and its one-line caption
const figure = computed(() => {
  const p = preset.value
  switch (at.value) {
    case 'preset': {
      if (!isOwn.value || !p) return { name: `look-${pick.value}`, caption: `${p?.name ?? ''}, on the sample clip.` }
      const called = unnamed.value ? 'your preset' : p.name, shown = exampleFor(focus.value, p)  // not under a name it cannot have
      return focus.value ? { name: shown.name, caption: `${shown.caption}, in ${called}.` } : { name: 'still', caption: `${cap(called)}, on the sample clip.` }
    }
    case 'speed': return { name: `speed-${timing.value}`, caption: `${speedLabel.value}, on three kills with the Dual Berettas.` }
    case 'effects': case 'transitions': case 'clips': return null
    case 'guncam': return camOn.value ? { name: 'guncam-whole', caption: 'The gun cam, behind your gun.' } : { name: 'guncam-pov', caption: 'First person, your own view.' }
    case 'game': return shownGame.value ? { name: shownGame.value[0], caption: shownGame.value[1] }
      : { name: gameExample(game.value.graphics), caption: game.value.graphics === 'max' ? 'Max graphics.' : 'Your own graphics.' }
    default: return isOwn.value && p ? { name: 'still', caption: `${p.name}, on the sample clip.` } : { name: `look-${pick.value}`, caption: 'The sample clip, cut your way.' }
  }
})

// --- Finish: the formats, and the choices as one sentence, each word a way back to its step
const effectsOn = computed(() => groups.value.flatMap(g => g[1]))
const sentence = computed(() => {
  const all = effectsOn.value, kept = all.filter(isOn), ms = moves.value.map(m => m[0]), keptMoves = ms.filter(hasMove)
  const count = (n: number, of: number, what: string) => n && of === 1 ? `one ${what.slice(0, -1)}` : n === of ? `all ${NUM[of]} ${what}` : n ? `${NUM[n]} of ${NUM[of]} ${what}` : `no ${what}`
  const way = !transitionsOn.value ? 'only hard cuts' : count(keptMoves.length, ms.length, 'transitions')
  return [
    { text: 'They use ' }, { word: preset.value?.name ?? '', step: 'preset' as Step, what: 'the preset' },
    { text: timing.value === 'none' ? ' in ' : ' at ' }, { word: timing.value === 'none' ? 'real time' : speedName(timing.value), step: 'speed' as Step, what: 'the speed' },
    { text: timing.value === 'none' ? ', with ' : ' speed, with ' }, { word: count(kept.length, all.length, 'effects'), step: 'effects' as Step, what: 'the effects' }, { text: ', ' },
    { word: way, step: 'transitions' as Step, what: 'the transitions' }, ...transitionsOn.value ? [{ text: ' made from your clips' }] : [],
    { text: ', and the gun cam ' }, { word: camOn.value ? 'on the drop' : 'off', step: 'guncam' as Step, what: 'the gun cam' },
    { text: '. MontCS records ' }, { word: captures.value.word, step: 'clips' as Step, what: 'the clips' }, { text: `${captures.value.rest}, in ` },
    { word: gameSays.value.word, step: 'game' as Step, what: 'how CS2 looks' }, { text: `${gameSays.value.rest}.` },
  ]
})

/** Keeps the choices as the defaults and hands over to the main window. */
async function finish() {
  if (unnamed.value) return go('preset')  // a name of its own first
  if (!captured.value.length) return go('clips')
  failed.value = ''
  try { await api('/capture', { json: capture.value }); await api('/game', { json: game.value }) } catch (e: any) { failed.value = e.message; return }
  if (preset.value) {
    let id = pick.value
    if (isOwn.value) {
      if (ownId && presets.mine.value[ownId]) presets.save(ownId, own.value!)
      else ownId = presets.add(own.value!)
      id = ownId!
    }
    presets.setDefault(id)
    if (!(await flushPresets())) return  // not kept: the toast says why, and the window stays
  }
  setFormats(formats.value)
  await invoke('setup_done').catch(() => {})
}
// why the step on the screen, or an earlier one, does not let the person go on
const blocked = computed(() => (at.value === 'preset' || !next.value) && unnamed.value ? 'Ready once your preset has a name of its own'
  : (at.value === 'clips' || !next.value) && !captured.value.length ? 'Ready once you pick at least one kind of clip'
    : !next.value && !formats.value.length ? 'Ready once you pick at least one format' : undefined)
// the example as large as the window allows, 16:9: the height left by the header, footer, padding, caption and lane
const exampleWidth = computed(() => `min(100%, calc((100dvh - ${at.value === 'speed' ? 332 : 196}px) * 16 / 9))`)

const kicker = 'font-mono text-[11px] tracking-[.14em] text-muted uppercase'
const radioRow = 'grid cursor-pointer grid-cols-[15px_minmax(0,1fr)] gap-x-2.5 rounded-md px-2 py-1 -mx-2 transition-colors hover:bg-accented'
const checkRow = 'flex h-8.5 cursor-pointer items-center gap-2.5 rounded-md px-2 -mx-1 transition-colors hover:bg-accented'
const cards = 'clear-left grid grid-cols-4 gap-x-4 gap-y-2.5 max-[860px]:grid-cols-3'
const box = 'size-[15px] shrink-0 accent-(--color-gold-400)'
</script>

<template>
  <div class="flex h-dvh flex-col">
    <header class="flex h-14 shrink-0 items-center gap-4.5 border-b border-default ps-3.5 pe-7">
      <h1 class="-mt-1.5 -mb-3.5 leading-none"><TheSignature :width="120" /></h1>
      <span :class="[kicker, 'max-[900px]:hidden']">Your defaults</span>
      <nav aria-label="Steps" class="ms-auto flex items-center gap-5 max-[860px]:gap-2.5">
        <button
          v-for="(s, i) in steps" :key="s" type="button" :aria-current="at === s ? 'step' : undefined" :disabled="i > reached"
          class="flex h-14 items-center gap-1.75 border-b-2 text-[13px] whitespace-nowrap transition-colors enabled:hover:text-highlighted disabled:opacity-55"
          :class="at === s ? 'border-primary text-primary' : 'border-transparent text-muted'" @click="go(s)"
        ><span class="font-mono text-[11px]">0{{ i + 1 }}</span>{{ NAMES[s] }}</button>
      </nav>
    </header>

    <main class="grid min-h-0 flex-1 grid-cols-[minmax(300px,392px)_minmax(0,1fr)]" :class="at === 'speed' ? 'grid-rows-[minmax(0,1fr)_auto]' : 'grid-rows-[minmax(0,1fr)]'">
      <!-- it scrolls in a small window, so it takes the focus for the arrow keys -->
      <section
        :aria-labelledby="`step-${at}`" tabindex="0"
        :class="wide ? 'col-span-2' : 'border-e border-default'"
        class="min-h-0 min-w-0 overflow-y-auto px-8 pt-5.5 pb-4 [scrollbar-color:var(--ui-border-accented)_transparent] [scrollbar-width:thin] max-[860px]:px-6"
      >
        <p v-if="failed" role="alert" class="mb-3 text-sm text-error">{{ failed }}</p>

        <template v-if="at === 'preset' && !isOwn">
          <h2 id="step-preset" class="font-serif text-[30px] leading-[1.1] text-highlighted">Pick a preset for your videos.</h2>
          <p class="mt-1.5 mb-3.5 text-muted">It sets the speed, the effects, the transitions, the gun cam, the colour, the light and the sound. Each plays its example beside it.</p>
          <fieldset class="m-0 min-w-0 border-0 p-0">
            <legend class="sr-only">Preset</legend>
            <label v-for="[id, label, desc] in PRESETS" :key="id" :class="radioRow">
              <input type="radio" name="preset" :checked="pick === id" :class="[box, 'mt-0.75']" @change="pickPreset(id)">
              <span :class="pick === id ? 'font-medium text-highlighted' : ''">{{ label }} <MontcsTag v-if="id !== 'own'" class="ms-1" /></span>
              <span class="col-start-2 text-[13px] leading-snug text-muted">{{ desc }}</span>
            </label>
          </fieldset>
          <p class="mt-4 text-[13px] text-dimmed">The next steps go through it. Change it, or make more of your own, any time under Presets at the top of the editor.</p>
        </template>

        <template v-else-if="at === 'preset' && own">
          <h2 id="step-preset" class="font-serif text-[30px] leading-[1.1] text-highlighted">Make your own preset.</h2>
          <BackButton class="mt-2.5" @click="pickPreset('velocity')">Back to MontCS's presets</BackButton>
          <div class="mt-2 mb-2 grid gap-0.5">
            <label for="setup-preset-name" class="text-[13px] text-muted">Name</label>
            <input
              id="setup-preset-name" v-model.trim="own.name" maxlength="40" autocomplete="off" spellcheck="false"
              :aria-invalid="unnamed" aria-describedby="setup-preset-name-says"
              class="h-9.5 border-0 border-b border-primary bg-transparent px-0.5 font-serif text-2xl text-highlighted outline-none"
            >
            <p id="setup-preset-name-says" role="alert" class="text-[13px] text-error empty:hidden">{{ nameSays }}</p>
          </div>
          <p class="mb-2.5 flex items-center gap-2 text-[13px] text-muted">
            Start from <UButton class="h-7 text-[13px]" @click="startFrom('velocity')">Velocity</UButton>
            or <UButton class="h-7 text-[13px]" @click="startFrom('cinematic')">Cinematic</UButton>
          </p>
          <PresetEditor :preset="own" :focus="focus" @change="own = $event" @focus="focus = $event" />
        </template>

        <template v-else-if="at === 'speed'">
          <h2 id="step-speed" class="font-serif text-[30px] leading-[1.1] text-highlighted">How time runs.</h2>
          <p class="mt-1.5 mb-2.5 text-muted">Every kill lands on a beat of the song.</p>
          <fieldset class="m-0 min-w-0 border-0 p-0">
            <legend class="sr-only">Speed</legend>
            <label v-for="[id, label, desc] in SPEED_CHOICES" :key="id" :class="radioRow">
              <input type="radio" name="speed" :checked="timing === id" :class="[box, 'mt-0.75']" @change="change({ speed: id })">
              <span :class="timing === id ? 'font-medium text-highlighted' : ''">{{ label }}</span>
              <span class="col-start-2 text-[13px] leading-snug text-muted">{{ desc }}</span>
            </label>
          </fieldset>
        </template>

        <template v-else-if="at === 'effects'">
          <div class="flex items-center justify-between gap-4">
            <h2 id="step-effects" class="font-serif text-[30px] leading-[1.1] text-highlighted">Pick your effects.</h2>
            <UButton :icon="still ? 'i-lucide-play' : 'i-lucide-pause'" class="shrink-0" @click="still = !still">{{ still ? 'Play examples' : 'Pause examples' }}</UButton>
          </div>
          <p class="mt-1.5 mb-3.5 text-muted">Each is shown by itself, as strong as in Velocity or, where Velocity has none, at half strength, and slowed down or close up where it is quick or small. Tick what you want.</p>
          <fieldset v-for="[legend, ids] in groups" :key="legend" class="m-0 mb-3.5 min-w-0 border-0 border-t border-default p-0 pt-3">
            <legend :class="[kicker, 'float-left w-full pb-2.5']">{{ legend }}</legend>
            <div class="clear-left grid grid-cols-[repeat(auto-fill,minmax(280px,1fr))] gap-x-4 gap-y-4">
              <div v-for="id in ids" :key="id">
                <ExampleLoop
                  :name="`pair-${id}`" :still="still" :tags="['BEFORE', 'AFTER']" :side="SHOWS[id]?.side" :sound="id === 'shots'" :dim="!isOn(id)"
                  :label="`Example: ${state?.effects[id]}, before and after.`"
                />
                <label :class="[checkRow, 'mt-1']">
                  <input type="checkbox" :checked="isOn(id)" :class="box" :aria-describedby="`shows-${id}`" @change="flip(id)">{{ state?.effects[id] }}
                </label>
                <p :id="`shows-${id}`" class="ps-8.25 text-[13px] leading-snug text-muted">{{ SHOWS[id]?.says }}</p>
              </div>
            </div>
          </fieldset>
        </template>

        <template v-else-if="at === 'transitions'">
          <div class="flex items-center justify-between gap-4">
            <h2 id="step-transitions" class="font-serif text-[30px] leading-[1.1] text-highlighted">Pick your transitions.</h2>
            <UButton :icon="still ? 'i-lucide-play' : 'i-lucide-pause'" class="shrink-0" @click="still = !still">{{ still ? 'Play examples' : 'Pause examples' }}</UButton>
          </div>
          <p class="mt-1.5 mb-3.5 text-muted">Made from what your clips show: a muzzle flash, a flick, the map. Used where two clips allow it.</p>
          <label :class="[radioRow, 'mb-3.5']">
            <input type="checkbox" :checked="transitionsOn" :class="[box, 'mt-0.75']" @change="flip('transitions')">
            <span class="font-medium text-highlighted">Transitions between clips</span>
            <span class="col-start-2 text-[13px] leading-snug text-muted">Off: every clip starts with a hard cut.</span>
          </label>
          <fieldset :disabled="!transitionsOn" class="m-0 min-w-0 border-0 border-t border-default p-0 pt-3" :class="!transitionsOn && 'opacity-45'">
            <legend :class="[kicker, 'float-left w-full pb-2.5']">Made from your clips</legend>
            <div :class="cards">
              <div v-for="[id, label] in moves" :key="id">
                <ExampleLoop :name="`move-${id}`" :still="still" :label="`Example: ${label}.`" :dim="transitionsOn && !hasMove(id)" />
                <label :class="[checkRow, 'mt-1']">
                  <input type="checkbox" :checked="hasMove(id)" :class="box" @change="flipMove(id)">{{ label }}
                </label>
              </div>
            </div>
          </fieldset>
          <p class="mt-3 text-[13px] text-dimmed">A video uses each at most {{ preset?.uses === 1 ? 'once' : 'twice' }}, with ordinary transitions between. {{ preset && movesSay(preset) }}</p>
        </template>

        <template v-else-if="at === 'guncam'">
          <h2 id="step-guncam" class="font-serif text-[30px] leading-[1.1] text-highlighted">Film the drop with the gun cam?</h2>
          <p class="mt-1.5 mb-3.5 text-muted">The drop is the clip on the song's biggest moment.</p>
          <fieldset class="m-0 min-w-0 border-0 p-0">
            <legend class="sr-only">Gun cam on the drop</legend>
            <label :class="radioRow">
              <input type="radio" name="guncam" :checked="camOn" :class="[box, 'mt-0.75']" @change="setCam(true)">
              <span :class="camOn ? 'font-medium text-highlighted' : ''">On the drop</span>
              <span class="col-start-2 text-[13px] leading-snug text-muted">{{ CAM_SAYS[dropCam] }}</span>
            </label>
            <label :class="radioRow">
              <input type="radio" name="guncam" :checked="!camOn" :class="[box, 'mt-0.75']" @change="setCam(false)">
              <span :class="!camOn ? 'font-medium text-highlighted' : ''">First person only</span>
              <span class="col-start-2 text-[13px] leading-snug text-muted">Every clip stays in your own view. Nothing more to record.</span>
            </label>
          </fieldset>
          <div class="mt-4 grid gap-2 border-t border-default pt-3.5 text-[13px] leading-snug text-muted">
            <p>The gun cam is filmed with your next recording, in a CS2 run of its own: about 25 seconds, then about 7 seconds for each second of the clip.</p>
            <p>Whatever you pick, you can film any clip with the gun cam from the timeline.</p>
          </div>
        </template>

        <template v-else-if="at === 'game'">
          <h2 id="step-game" class="font-serif text-[30px] leading-[1.1] text-highlighted">How CS2 looks on film.</h2>
          <p class="mt-1.5 mb-3.5 text-muted">Only while MontCS records. The game you play stays as it is.</p>
          <GameChoices v-model="game" @show="(name, label) => shownGame = [name, `${label}.`]" />
          <p class="border-t border-default pt-3 text-[13px] leading-snug text-muted">It is recorded into each clip. Those you already have stay as they are: the library marks them, and can record them again.</p>
        </template>

        <template v-else-if="at === 'clips'">
          <h2 id="step-clips" class="font-serif text-[30px] leading-[1.1] text-highlighted">Pick the clips to capture.</h2>
          <p class="mt-1.5 mb-3.5 text-muted">A clip is recorded when it fits any of these. Headshots only: just when every kill in it is a headshot.</p>
          <ClipKinds v-model="capture" />
          <p class="mt-3 text-[13px] text-dimmed">New videos only use these. Other clips you have already recorded stay in your library.</p>
        </template>

        <template v-else>
          <h2 id="step-done" class="font-serif text-[34px] leading-[1.1] text-highlighted">Your videos, from now on.</h2>
          <p class="mt-4 font-serif text-[25px] leading-[1.3]">
            <template v-for="(p, i) in sentence" :key="i">
              <button
                v-if="p.word" type="button" class="cursor-pointer underline decoration-(--color-underline) decoration-1 underline-offset-[.15em] transition-colors hover:decoration-primary"
                :aria-label="`${p.word}: ${p.what}. Change it`" @click="go(p.step!)"
              >{{ p.word }}</button><template v-else>{{ p.text }}</template>
            </template>
          </p>
          <p class="mt-4.5 text-[15px] leading-relaxed text-muted">Click a word to change it. After this, they are under Presets and Settings in the editor.</p>
          <p v-if="isOwn && from" class="mt-2 text-[15px] leading-relaxed text-muted">You changed {{ from }}, so this is a preset of your own. Click its name to give it another.</p>
          <fieldset class="m-0 mt-4.5 min-w-0 border-0 border-t border-default p-0 pt-3">
            <legend :class="[kicker, 'float-left w-full pb-1.5']">Formats</legend>
            <div class="clear-left grid grid-cols-2 gap-x-4">
              <label v-for="[id, label, size] in FORMATS" :key="id" :class="radioRow">
                <input type="checkbox" :checked="formats.includes(id)" :class="[box, 'mt-0.75']" @change="formats = formatsWith(formats, id)">
                <span>{{ label }}</span>
                <span class="col-start-2 font-mono text-xs text-dimmed">{{ size }}</span>
              </label>
            </div>
          </fieldset>
          <p class="mt-3.5 text-[15px] leading-relaxed text-muted">Next, add a song, and MontCS does the rest.</p>
        </template>
      </section>

      <figure v-if="figure" class="m-0 flex min-h-0 min-w-0 flex-col items-center justify-center px-7 py-5 max-[860px]:px-5">
        <div class="max-w-full" :style="{ width: exampleWidth }">
          <PresetExample v-if="ready && (at === 'preset' || figure.name === 'still')" :name="figure.name" :caption="figure.caption.slice(0, -1)" :preset="preset!" :close="at === 'preset' && isFeed(focus)" />
          <ExampleVideo v-else-if="ready" :name="figure.name" :label="`Example: ${figure.caption}`" @progress="progress = $event" />
        </div>
        <figcaption class="mt-3 flex max-w-full min-w-0 items-baseline gap-3" :style="{ width: exampleWidth }">
          <span :class="[kicker, 'shrink-0']">Fig. {{ index + 1 }}</span>
          <span class="font-serif text-lg italic text-default">{{ figure.caption }}</span>
        </figcaption>
      </figure>

      <div v-if="at === 'speed' && ready" class="col-span-2">
        <SpeedChart :timings="state.timings" :speed="timing" :name="speedLabel" :progress="progress" />
      </div>
    </main>

    <footer class="flex h-15 shrink-0 items-center gap-3 border-t border-default ps-8 pe-7 max-[860px]:ps-6">
      <BackButton v-if="back" class="h-10 px-4" @click="go(back)">Back</BackButton>
      <GoldButton
        class="ms-auto" :disabled="Boolean(blocked)" :title="blocked"
        @click="next ? go(next) : finish()"
      >{{ next ? `Next: ${NAMES[next]}` : 'Open MontCS' }}</GoldButton>
    </footer>
  </div>
</template>
