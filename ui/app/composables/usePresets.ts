// The presets a video can have (DESIGN.md, Presets): MontCS's two, as the engine reports them (state.looks: in the engine
// a preset is a look), and the person's own with the default one, which the engine keeps with their library
// (data/looks.json: GET and PUT /looks), so they last as long as their clips and videos do. A change shows at once and is
// kept a moment later. The setup window keeps its choice on Finish; the main window then reads them again (takeDefaults).
import { BUILT_IN, RESERVED_SAYS, before, isReserved, plainName, readShared, type Preset } from '~/utils/presets'

/** The person's own presets, by id. */
const mine = ref<Record<string, Preset>>({})
/** The preset a video gets unless one is picked for it: one of MontCS's by name, or the id of one of the person's own. */
const defaultId = ref('velocity')

const copyOf = (preset: Preset): Preset => JSON.parse(JSON.stringify(preset))
const read = (key: string, fallback: any) => {
  try { return JSON.parse(localStorage.getItem(key) ?? 'null') ?? fallback } catch { return fallback }
}
const put = (kept: { looks: Record<string, Preset>, default: string }) =>
  useMontage().api('/looks', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(kept) })
function take(kept: { looks: Record<string, Preset>, default: string | null }) {
  mine.value = kept.looks
  defaultId.value = kept.default ?? 'velocity'
}

/** Reads them from the engine. Presets the page kept itself, before the engine kept them, move there the first time; so
 * does what the setup window kept beside them before they had everything. */
export async function loadPresets() {
  const got = await useMontage().api('/looks'), aside = read('look', null)
  if (got.kept) take(got)
  else {
    // Before: the page's own storage, where a name could be one of MontCS's, or another one's.
    const old: Record<string, Preset> = read('looks', {}), names = new Set<string>()
    for (const preset of Object.values(old)) {
      let name = isReserved(preset.name) ? `${preset.name} (yours)` : preset.name
      for (let n = 2; names.has(plainName(name)); n++) name = `${preset.name} ${n}`
      names.add(plainName(name))
      preset.name = name
    }
    const first = localStorage.getItem('defaultLook') ?? aside?.style ?? 'velocity'
    const kept = { looks: old, default: first in old || (BUILT_IN as readonly string[]).includes(first) ? first : 'velocity' }
    try {
      take(await put(kept))
      localStorage.removeItem('looks')
      localStorage.removeItem('defaultLook')
    } catch { return take(kept) }  // kept next time
  }
  // the formats are for every video: they were kept beside the presets, then in them
  const formats = aside?.formats ?? got.formats ?? got.looks[got.default]?.formats
  if (formats && !localStorage.getItem('formats')) useMontage().setFormats(formats)
  if (aside) await takeIn(aside)
}
/** The setup window's speed and switches were for every preset: each of the person's own takes them in, and
 * one of MontCS's that is the default becomes one of their own, if they change it. */
async function takeIn(aside: Parameters<typeof before>[0]) {
  const { state, api } = useMontage(), presets = { ...mine.value }
  const builtIn: Record<string, Preset> = (state.value ?? await api('/state')).looks  // the main window asks before its first state
  for (const [id, preset] of Object.entries(presets)) presets[id] = { ...preset, ...before(aside, preset) }
  let first = defaultId.value
  const theirs = builtIn[first]
  if (theirs) {
    const changed = { ...theirs, ...before(aside, theirs) }
    if (JSON.stringify(changed) !== JSON.stringify(theirs)) {
      first = `own-${Date.now().toString(36)}`
      const names = new Set(Object.values(presets).map(p => plainName(p.name)))
      let name = 'My preset'
      for (let n = 2; names.has(plainName(name)); n++) name = `My preset ${n}`
      presets[first] = { ...copyOf(changed), name }
    }
  }
  try { take(await put({ looks: presets, default: first })); localStorage.removeItem('look') } catch { /* next time */ }
}

let soon: ReturnType<typeof setTimeout> | undefined
let keeping: Promise<boolean> = Promise.resolve(true)
async function keep() {
  let kept = false
  await useMontage().act(async () => {  // a failure is said in a toast
    try {
      await put({ looks: mine.value, default: defaultId.value })
      kept = true
    } catch (e) {
      await loadPresets().catch(() => {})  // back to what is kept
      throw e
    }
  })
  return kept
}
/** Keeps them a moment after the last change: a slider sends many. */
function persist() {
  clearTimeout(soon)
  soon = setTimeout(() => { soon = undefined; keeping = keep() }, 300)
}
/** Keeps any change not kept yet, now; whether they are kept. */
export async function flushPresets() {
  if (soon) { clearTimeout(soon); soon = undefined; keeping = keep() }
  return keeping
}

/** What the engine is asked for: one of MontCS's presets by name (style), or one of the person's own, whole (look). */
export function presetRequest(id: string, builtIn: Record<string, Preset>) {
  if (mine.value[id] && !builtIn[id]) return { style: null, look: mine.value[id] }
  return { style: builtIn[id] ? id : 'velocity', look: null }
}

let made: ReturnType<typeof presetsOf> | null = null
/** The presets, made once: the main page asks for them on every plan. */
export function usePresets() {
  return made ??= effectScope(true).run(presetsOf)!  // detached: it outlives the component that first asked
}

function presetsOf() {
  const { state } = useMontage()
  const builtIn = computed<Record<string, Preset>>(() => state.value?.looks ?? {})
  const all = computed(() => [
    ...BUILT_IN.filter(id => builtIn.value[id]).map(id => ({ id: id as string, preset: builtIn.value[id]!, own: false })),
    ...Object.entries(mine.value).map(([id, preset]) => ({ id, preset, own: true })),
  ])
  const get = (id: string | null | undefined): Preset | undefined => id ? builtIn.value[id] ?? mine.value[id] : undefined
  /** The default preset, or Velocity if that one was deleted meanwhile. */
  const fallback = computed(() => get(defaultId.value) || !state.value ? defaultId.value : 'velocity')

  /** Why a preset of one's own cannot have a name, or ''. Names are its own: not MontCS's, and not another one's,
   * in any case or spacing. except: the one being renamed. */
  function nameSays(name: string, except?: string | null) {
    if (!plainName(name)) return 'Give your preset a name.'
    if (isReserved(name, builtIn.value)) return RESERVED_SAYS
    const twin = Object.entries(mine.value).find(([id, l]) => id !== except && plainName(l.name) === plainName(name))
    return twin ? `You have a preset called ${twin[1].name} already. Give this one another name.` : ''
  }
  /** A name no preset has yet: the one asked for, or it numbered ("My preset 2"). */
  function freeName(name: string) {
    const base = isReserved(name, builtIn.value) ? `${name} (yours)` : name
    let free = base
    for (let n = 2; nameSays(free); n++) free = `${base} ${n}`
    return free
  }

  /** Keeps a preset of the person's own. MontCS's own, and their names, are never theirs to keep. */
  function save(id: string, preset: Preset) {
    if (builtIn.value[id]) throw new Error('Velocity and Cinematic cannot be changed. Duplicate one to make it yours.')
    const says = nameSays(preset.name, id)
    if (says) throw new Error(says)
    mine.value = { ...mine.value, [id]: preset }
    persist()
  }
  /** A new preset of the person's own, under a name none has yet; its id. */
  function add(preset: Preset) {
    const id = `own-${Date.now().toString(36)}${Math.floor(Math.random() * 1296).toString(36)}`
    save(id, { ...copyOf(preset), name: freeName(preset.name) })
    return id
  }
  /** A copy of a preset, as one of the person's own; its id. MontCS's own are never changed, only copied. */
  const copy = (id: string) => {
    const from = get(id) ?? builtIn.value.velocity!
    return add({ ...from, name: builtIn.value[id] ? 'My preset' : `${from.name} copy` })
  }
  /** A preset someone shared, from its code, as one of the person's own; its id. Throws, saying why, if unreadable. */
  const addShared = (code: string) => add(readShared(code))
  /** Deleting a preset of the person's own: what used it goes back to Velocity. MontCS's own cannot be deleted. */
  function remove(id: string) {
    if (!mine.value[id]) return
    const { [id]: _, ...rest } = mine.value
    mine.value = rest
    if (defaultId.value === id) defaultId.value = 'velocity'
    persist()
  }
  function setDefault(id: string) {
    defaultId.value = id
    persist()
  }
  return { mine, builtIn, all, get, defaultId: fallback, nameSays, freeName, save, add, copy, addShared, remove, setDefault }
}
