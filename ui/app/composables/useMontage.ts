// Everything the page knows: what the engine (app.py) reports, the planned video, and what the person decided.
import { invoke } from '@tauri-apps/api/core'
import { listen } from '@tauri-apps/api/event'
import { exit } from '@tauri-apps/plugin-process'
import { check, type Update } from '@tauri-apps/plugin-updater'
import type { Preview } from '~/utils/preview'

const state = shallowRef<any>(null)
const draft = shallowRef<any>(null)
const problem = ref('')
const stopped = ref('')  // why the engine is gone, once it is
const selected = ref<string | null>(null)
const openStep = ref<string | undefined>()  // what the masthead opened: the library or the presets page, or the settings slideover
// The library page: the shelf that is open, and what is picked on each (an id; a video by its name)
export type Shelf = 'exports' | 'clips' | 'songs' | 'matches'
const shelf = reactive<{ open: Shelf, exports: string | null, clips: string | null, matches: string | null }>({ open: 'exports', exports: null, clips: null, matches: null })
const paged = computed(() => ['library', 'presets'].includes(openStep.value ?? ''))  // a page is in the editor's place
watch(paged, on => { if (on) preview.value?.pause() })
// The word of the column's sentence whose choices are open (DESIGN.md, The sentence); the timeline opens 'into' too.
const openWord = ref<string | null>(null)
// The platform whose safe zones show over the vertical picture (utils/zones.ts), kept for the next time
const safeZones = ref<string | null>(import.meta.client ? localStorage.getItem('zones') : null)
watch(safeZones, z => { if (z) localStorage.setItem('zones', z); else localStorage.removeItem('zones') })
const songInfo = shallowRef<any>(null)
const preview = shallowRef<Preview | null>(null)
const time = ref(0)  // seconds into the video
const span = ref<[number, number]>([0, 0])  // where the video starts and ends in the song
const playState = ref<'loading' | 'playing' | 'paused'>('paused')
// What this page does itself, for the progress bar (useDoing): what it is, what it is at, and how far
type Own = { label: string, text: string, fraction: number | null, blocks?: boolean, cancel: (() => void) | null }
const own = reactive(new Map<symbol, Own>())
/** Shows something this page does in the progress bar for as long as it takes. */
async function showing<T>(label: string, text: string, fn: () => Promise<T>, blocks = false) {
  const id = Symbol()
  own.set(id, { label, text, fraction: null, blocks, cancel: null })
  try { return await fn() } finally { own.delete(id) }
}
// How loud the preview plays, 0 to 1, as the person left it. Quiet at first: a song with gunshots at full level is loud.
const saved = import.meta.client ? localStorage.getItem('volume') : null
const volume = ref(saved == null ? 0.1 : Math.min(Math.max(Number(saved) || 0, 0), 1))
watch(volume, v => { localStorage.setItem('volume', String(v)); preview.value?.setVolume(v) })
const wanted = new Set<string>()
// How long videos should be at least, as set in Settings. null: MontCS's own, a little over a minute (state.minimum).
const length = ref<number | null>((import.meta.client && Number(localStorage.getItem('length'))) || null)
// The formats every video is made in, as set in Settings or the setup window.
const keptFormats = (): string[] => JSON.parse((import.meta.client && localStorage.getItem('formats')) || '["vertical"]')
const formats = ref(keptFormats())
function setFormats(next: string[]) { formats.value = next; localStorage.setItem('formats', JSON.stringify(next)) }
// What the person decided for this video. null means: decide for me. preset: by id (usePresets); null: the default one.
const choice = reactive<any>({
  song: null, drop: null, order: null, without: [], cuts: {}, cams: {}, emphasis: {}, seconds: null, preset: null,
})
let toast: ReturnType<typeof useToast> | null = null
let songId: string | null = null

/** The preset this video has: the one picked for it, else the default. */
const presetId = () => {
  const id = choice.preset ?? usePresets().defaultId.value
  return usePresets().get(id) ? id : 'velocity'
}
/** Defaults changed in the setup window: the next video and this one, unless picked by hand, take them. */
async function takeDefaults() {
  await loadPresets().catch(() => {})
  formats.value = keptFormats()
  plan()
}
// a replay (id~replay) is its clip again
const clip = (id: string | null) => state.value?.clips.find((c: any) => c.id === id?.split('~')[0])
const cut = (a: any, b: any) => `${a.id}>${b.id}`
const named = (kind: string) => state.value.moves[kind] ?? state.value.ordinary[kind]
const changed = computed(() => Boolean(choice.song || choice.drop != null || choice.order || choice.without.length || Object.keys(choice.cuts).length || Object.keys(choice.cams).length || Object.keys(choice.emphasis).length || choice.seconds != null || choice.preset != null))
/** What the engine is asked for: the choices, with this video's preset and length, or else the default ones. */
const asked = () => {
  const { preset, ...chosen } = choice
  return { ...chosen, ...presetRequest(presetId(), state.value?.looks ?? {}), formats: formats.value, seconds: choice.seconds ?? length.value }
}
/** A length as the page names it: Over a minute, 45 seconds, 1½ minutes. */
const lengthName = (s: number) => s === state.value?.minimum ? 'Over a minute' : s === 90 ? '1½ minutes' : s % 60 ? `${s} seconds` : plural(s / 60, 'minute')

async function api(path: string, options: any = {}) {
  if (options.json) options = { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(options.json) }
  let r
  try { r = await fetch(engineUrl(path), options) } catch { throw new Error('MontCS cannot reach its engine.') }
  const body = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(body.error || `The app answered with error ${r.status}`)
  return body
}
/** Waits for the engine the shell starts, and notices when it stops. */
async function connect() {
  await listen('engine-exit', () => { stopped.value = 'Its engine stopped. Your videos and clips are safe.'; state.value = null })
  const ready = invoke('engine').then(found => setEngine(found as any))
  // the window that asks after CS2 closes was answered yes; the shell has brought this window forward
  await listen('record-highlights', () => ready.then(recordHighlights).catch(() => {}))
  try { await ready } catch (e: any) { stopped.value = String(e) }
}
/** Restarts MontCS once its engine has finished: RESTART in main.rs. Not relaunch(), which does not wait for it. */
export const restart = () => exit(100)

let update: Update | null = null, downloaded = false
/** Offers a newer MontCS when there is one, once: app.vue asks every hour. Only release builds have the updater; elsewhere check() fails quietly. */
async function offerUpdate() {
  if (update) return
  update = await check().catch(() => null)
  if (update) askToInstall(`MontCS ${update.version} is ready to install`, update.body)
}
const askToInstall = (title: string, description?: string) => toast?.add({ title, description, duration: 0, actions: [{ label: 'Install and restart', onClick: installUpdate }] })
async function installUpdate() {
  if (!downloaded) update = await check().catch(() => null) ?? update  // the one offered can be days old, and gone from the server
  const { version } = update!, id = Symbol()
  let title = `MontCS ${version} is downloaded`, why: string | undefined, size = 0, got = 0
  // Cancel only drops the restart: the download goes on out of sight, and is offered again once it is there
  const show = () => own.set(id, { label: `Downloading MontCS ${version}`, fraction: size ? got / size : null, cancel: () => own.delete(id),
    text: `${size ? `${Math.round(size / 1e6)} MB. ` : ''}MontCS restarts when it is done` })
  show()
  try {
    if (!downloaded) {
      await update!.download((e) => {
        if (e.event === 'Started') size = e.data.contentLength ?? 0
        if (e.event === 'Progress') got += e.data.chunkLength
        if (own.has(id)) show()
      })
    }
    downloaded = true
    // Asked after the download: a job can start during it. An engine that stopped has none, and the update may be what fixes it.
    const now = await api('/state').catch(() => null)
    if (now?.jobs.some((j: any) => j.stops && ['waiting', 'running'].includes(j.state))) why = 'Install it when the current job is done.'
    else if (own.has(id)) {  // cancelled meanwhile: a restart would come out of nowhere
      own.set(id, { label: `Installing MontCS ${version}`, text: 'MontCS closes and opens again by itself', fraction: null, blocks: true, cancel: null })
      await update!.install()
      return await restart()
    }
  } catch (e: any) { title = `MontCS ${version} could not be installed`; why = e.message ?? String(e) }  // Tauri's errors are plain text
  own.delete(id)
  askToInstall(title, why)
}
// Ask with `await confirm(...)`: in the shell Tauri's dialog plugin answers it later, and a promise always counts as yes.
async function act(fn: () => unknown) {
  try { await fn() } catch (e: any) { toast?.add({ title: e.message, color: 'error', duration: 12000 }) }
}

// --- Keeping up with the app
let library = '', videoNames: string[] | null = null, polling = false
async function refresh() {
  if (polling) return
  polling = true
  try {
    state.value = await api('/state')
    preview.value?.renew(state.value.copies)
    // what a new plan needs; a recording that is over may have added only a gun cam, which the clips do not show, a preview
    // job ends with the transitions its clips offer, and a job that blocks can have cancelled a gun cam job, which only a
    // new plan starts again. Not a failed gun cam job: the new plan would start that again, for ever
    const s = state.value, recorded = s.jobs.findLast((j: any) => j.blocks ? ['done', 'failed', 'cancelled'].includes(j.state) : ['camera', 'preview'].includes(j.kind) && j.state === 'done')?.id
    const now = JSON.stringify([s.clips, s.songs, s.videos, s.matches, s.licensed, s.game, s.folders, recorded])
    const names = s.videos.map((v: any) => v.name)
    if (videoNames && names.some((n: string) => !videoNames!.includes(n))) {
      Object.assign(choice, { song: null, drop: null, order: null, without: [], cams: {}, emphasis: {}, seconds: null, preset: null })  // the next video starts fresh
      showIn('exports', names.find((n: string) => !videoNames!.includes(n)))
    }
    videoNames = names
    if (now !== library) { library = now; await plan() }
    finishDownloads()
  } catch (e: any) { state.value = null; library = ''; problem.value = e.message } finally { polling = false }
}

let planCall = 0, planned = Promise.resolve()
const planning = ref(false)  // a change is being worked into the video, and it takes more than a moment
function plan() {
  const slow = setTimeout(() => { planning.value = true }, 400)
  const mine = planned = makePlan().finally(() => { clearTimeout(slow); if (mine === planned) planning.value = false })
  return mine
}
async function makePlan() {
  const call = ++planCall
  let next: any = null, why = ''
  try { next = await api('/draft', { json: asked() }) } catch (e: any) { why = e.message }
  if (next?.shots.length && songId !== next.song) {  // the timeline needs the song with the draft
    const info = await api('/song/' + next.song).catch(() => null)
    if (call !== planCall) return
    songInfo.value = info; songId = info && next.song
  }
  if (call !== planCall) return
  draft.value = next; problem.value = why || next?.problem || ''
  // a choice for two clips that are no longer next to each other is forgotten
  const pairs = new Set(next?.shots.slice(1).map((s: any, i: number) => cut(next.shots[i], s)))
  for (const key in choice.cuts) if (next && !pairs.has(key)) delete choice.cuts[key]
  if (next?.shots.length) {
    const file = state.value.songs.find((s: any) => s.id === next.song).file
    // The preview finds a shot's small copies by its id: give it the ones to play (video), if they are there.
    // That is not a clip's id any more, so whether the clip is ready goes by the id in the draft.
    const ready = new Set(state.value.clips.filter((c: any) => c.ready).map((c: any) => c.id))
    const shots = next.shots.map((s: any) => ({ ...s, id: s.video ?? s.id }))
    preview.value?.set({ ...next, shots }, '/files/music/' + encodeURIComponent(file), new Set(shots.filter((s: any, i: number) => next.shots[i].video && ready.has(clip(next.shots[i].id)?.id)).map((s: any) => s.id)))
  } else if (preview.value?.playing) preview.value.pause()
  if (!next?.shots.some((s: any) => s.id === selected.value)) selected.value = null
}

// --- Actions
/** Opens the library at a shelf, and at one thing on it, which no filter may hide. */
function showIn(open: Shelf, id?: string) {
  shelf.open = open
  if (id && open !== 'songs') { shelf[open] = id; clearFilters(open) }
  openStep.value = 'library'
  // what was clicked is gone with its shelf: the focus goes to what it opened
  if (id) setTimeout(() => document.getElementById('picked')?.focus())
}
/** Gets new matches if asked, and records what the video needs. more: also clips it does not need, all there are or
 * those of the new matches. */
const start = (fetchMatches: boolean, more?: 'new' | 'all') => act(async () => { preview.value?.pause(); await api('/start', { json: { ...asked(), fetch: fetchMatches, more } }); await refresh() })
/** Records clips again whose recordings were made with other game settings than the ones of now. */
const recordAgain = (clips: any[]) => act(async () => {
  const took = 30 * new Set(clips.map(c => c.demo)).size + 6 * clips.reduce((t, c) => t + c.seconds, 0)
  if (!await confirm(`Record ${clips.length === 1 ? 'this clip' : `${clips.length} clips`} again with your game settings? CS2 opens for ${minutes(took)}. The new recording takes the place of the old one.`)) return
  preview.value?.pause()
  await api('/again', { json: { ids: clips.map(c => c.id) } })
  await refresh()
})
/** After CS2 closed: get the new matches and record, as the Start button does. Without a license or a song, the
 * page says what is needed first; a start that is already under way is left to finish. */
async function recordHighlights() {
  await refresh()
  const s = state.value
  if (!s?.licensed || !s.songs.length || s.jobs.some((j: any) => j.kind === 'start' && ['waiting', 'running'].includes(j.state))) return
  await start(true, s.matches.length ? 'new' : undefined)  // the first time, only what a video needs: all of it can take long
}
const exportVideo = () => act(async () => {
  preview.value?.pause()
  await showing('Making your video', 'Starting', async () => {
    await planned  // a change made a moment ago is in the video too
    await api('/export', { json: { ...asked(), song: draft.value.song, order: order() } })
    await refresh()
  }, true)
})
const undo = () => { Object.assign(choice, { song: null, drop: null, order: null, without: [], cuts: {}, cams: {}, emphasis: {}, seconds: null, preset: null }); plan() }
/** The clips in their order. Replays are not in it: they follow their clip. */
const order = () => draft.value.shots.filter((s: any) => !s.parent).map((s: any) => s.id)

/** Once clips are arranged by hand, the song and preset they were arranged for stay. */
function pin() { choice.song = draft.value.song; choice.preset = presetId() }
/** This video's preset; null: the default one. */
function setPreset(id: string | null) { choice.preset = id; plan() }
function move(id: string, to: number) {
  const ids = order(), from = ids.indexOf(id)
  if (from < 0 || to < 0 || to >= ids.length || to === from) return
  ids.splice(to, 0, ...ids.splice(from, 1))
  pin(); choice.order = ids; selected.value = id; plan()
}
/** Moves a clip this many places among the clips: an intro, an outro and replays have none of their own. */
const nudge = (id: string, step: number) => move(id, order().indexOf(id) + step)
function leaveOut(id: string) {
  pin(); choice.without.push(id)
  if (choice.order) choice.order = choice.order.filter((x: string) => x !== id)
  plan()
}
/** Whether a clip stays out of every new video, kept by the engine; leaveOut is only for this one. */
const setNever = (id: string, never: boolean) => act(async () => {
  await api(`/clips/${id}/never`, { json: { never } })
  if (never && draft.value?.shots.some((s: any) => s.id === id)) {
    pin()
    toast?.add({ title: 'Clip excluded from new videos', description: 'It stays in your library, under Clips.', actions: [{ label: 'Undo', onClick: () => setNever(id, false) }] })
  }
  await refresh(); await plan()
})
function addSpare(id: string, after: number) {
  const ids = order(), at = ids.indexOf(draft.value.shots[after]?.id.split('~')[0])
  ids.splice(after < 0 ? ids.length - 1 : at + 1, 0, id)
  pin(); choice.order = ids; selected.value = id; plan()
}
function setCut(key: string, kind: string) { pin(); if (kind) choice.cuts[key] = kind; else delete choice.cuts[key]; plan() }
/** How a clip is filmed: shape is a key of state.shapes, angle of state.angles. */
function setCam(id: string, shape: string, angle: string) { pin(); choice.cams[id] = { shape, angle }; plan() }
/** Whether a clip shows its kill messages big. The engine decides when the person has not (smoke kills, wallbangs). */
function setEmphasis(id: string, on: boolean) { choice.emphasis[id] = on; plan() }
/** How long this video should be at least; null: the default. */
function setLength(seconds: number | null) { choice.seconds = seconds; plan() }
/** The default length, kept for the next times. */
function setDefaultLength(seconds: number | null) {
  length.value = seconds
  if (seconds == null) localStorage.removeItem('length'); else localStorage.setItem('length', String(seconds))
  if (choice.seconds == null) plan()
}
function moveDrop(beat: number) { choice.drop = beat; choice.song = draft.value.song; plan() }

function upload(kind: string, file: File) {
  return act(async () => {
    try { await showing(`Adding ${file.name}`, 'Copying the file', () => api(`/${kind}?name=${encodeURIComponent(file.name)}&modified=${file.lastModified / 1000}`, { method: 'PUT', body: file })) }
    finally { await refresh() }
  })
}
async function take(files: File[]) { for (const f of files) await upload(/\.dem$/i.test(f.name) ? 'demos' : 'music', f) }

/** Asks for a smaller copy if needed, and offers to save it once the engine has made it. */
const download = (file: string, size: number | null) => act(async () => {
  wanted.add(file)
  if (size && !state.value.videos.some((v: any) => file in v.files)) await api('/shrink', { json: { file: file.replace(`-${size}MB.mp4`, '.mp4'), size } })
  await refresh()
})
function finishDownloads() {
  for (const file of wanted) {
    const job = state.value.jobs.findLast((j: any) => j.file === file)
    if (state.value.videos.some((v: any) => file in v.files)) {
      wanted.delete(file)
      // the shell's Save dialog, then it copies the file
      act(async () => { if (await showing('Saving your video', file, () => invoke('save_video', { name: file }))) toast?.add({ title: 'Your video is saved' }) })
    } else if (['failed', 'cancelled'].includes(job?.state)) wanted.delete(file)
  }
}

export function useMontage() {
  toast ??= useToast()
  return {
    state, draft, problem, stopped, connect, offerUpdate, selected, openStep, paged, shelf, showIn, openWord, safeZones, songInfo, preview, time, span, playState, volume, own, planning, choice, changed,
    length, lengthName, setLength, setDefaultLength, presetId, setPreset, formats, setFormats, takeDefaults,
    api, act, refresh, plan, start, recordAgain, exportVideo, undo, clip, cut, named,
    move, nudge, order, leaveOut, setNever, addSpare, setCut, setCam, setEmphasis, moveDrop, take, download,
  }
}
