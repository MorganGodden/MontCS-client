// Presets (DESIGN.md, Presets): MontCS's two, from the engine (edit.py LOOKS, where a preset is called a look), and the
// person's own, kept by usePresets. A preset is all a video is made with, but its length, its formats and how CS2 records. It is in
// the units the server plans with (look_preset there): zoom is a share of the picture, shake pixels, flash, tone, fade,
// glow, shine, corners, clarity, sharpen, blur (the shutter), shots and base (the least the game is heard) 0 to 1, contrast, saturation, gamma and the headshot ones a factor.
// cuts are the ordinary transitions, moves the ones made from clips. The editor shows them as people read them.
export type Preset = {
  name: string, speed: string, zoom: number, shake: number, flash: number, cuts: string[], drop: string, moves: string[], uses: number,
  guncam: string, contrast: number, saturation: number, gamma: number, tone: number, fade: number, glow: number,
  shine: number, corners: number, clarity: number, sharpen: number, blur: number, shots: number, zoom_headshot: number, shake_headshot: number, headshot: number, base: number, scope: boolean, killfeed: boolean, others: boolean, clans: boolean, intro: string, outro: string,
}
export type PresetKey = Exclude<keyof Preset, 'name'>

export const BUILT_IN = ['velocity', 'cinematic'] as const
/** The names of MontCS's own presets are theirs alone: none of one's own may take one, in any case or spacing. */
export const RESERVED_SAYS = 'Velocity and Cinematic are MontCS\'s own presets. Give yours another name.'
/** A name as it is compared: trimmed, single-spaced, in lower case. */
export const plainName = (name: string) => name.trim().replace(/\s+/g, ' ').toLowerCase()
export function isReserved(name: string, builtIn: Record<string, Preset> = {}) {
  const theirs = Object.values(builtIn).map(p => plainName(p.name))
  return (theirs.length ? theirs : ['velocity', 'cinematic']).includes(plainName(name))
}
export const SPEEDS: [string, string][] = [['snap', 'Snap'], ['glide', 'Glide'], ['impact', 'Impact'], ['rush', 'Rush'], ['none', 'No speed changes']]
export const CUTS: [string, string][] = [['cut', 'Hard cut'], ['dissolve', 'Dissolve'], ['white', 'White flash'], ['slide', 'Slide'], ['rise', 'Slide up'], ['blur', 'Blur']]
export const MOVES: [string, string][] = [['portal', 'Victim portal'], ['dive', 'Target dive'], ['radar', 'Map flight'], ['flick', 'Flick-through'], ['gun', 'Gun stays'], ['burn', 'Muzzle burn']]  // MOVES in moves.py
export const CAMERAS: [string, string][] = [['pov', 'Off: first person'], ['switch', 'From the last kill'], ['replay', 'Replay after'], ['whole', 'The whole clip']]

export const INTROS: [string, string][] = [['none', 'Off'], ['montage', 'Rapid kills, then black'], ['slow', 'Slow shot of you'], ['frozen', 'Fly-in, time frozen']]
export const OUTROS: [string, string][] = [['none', 'Off'], ['you', 'You, then black'], ['victim', 'Last victim, you, then black']]

/** Settings that presets shared, and videos made, before do not have yet (ADDED in edit.py). */
const ADDED: Partial<Preset> = { gamma: 1, fade: 0, glow: 0, shine: 0, clarity: 0, moves: MOVES.map(m => m[0]), scope: true, killfeed: true, others: true, clans: true, zoom_headshot: 1.5, shake_headshot: 1.5, headshot: 1.2, base: 0.3, intro: 'none', outro: 'none' }

/** One setting in the editor. A range is shown as `scale` times the value, in steps of `step`; chips are any of the
 * options, `least` of them or more; a pair is one of two. branch: a range that multiplies this one, on its own row under it. */
export type Control = {
  id: PresetKey, label: string, kind: 'range' | 'select' | 'chips' | 'pair',
  min?: number, max?: number, step?: number, scale?: number, around?: number, unit?: string, options?: [any, string][], least?: number, branch?: Control,
}
const pct = (id: PresetKey, label: string, max = 100): Control => ({ id, label, kind: 'range', min: 0, max, step: 1, scale: 100, unit: '%' })
const onHeadshots = (id: PresetKey, label: string): Control => ({ id, label: `${label} on headshots`, kind: 'range', min: 1, max: 2, step: 0.1, scale: 1, unit: '×' })
/** The editor's groups: every setting of a preset. */
export const GROUPS: [string, Control[]][] = [
  ['Time', [{ id: 'speed', label: 'Speed', kind: 'select', options: SPEEDS }]],
  ['On the kill', [
    { id: 'zoom', label: 'Zoom', kind: 'range', min: 0, max: 30, step: 1, scale: 200, unit: '%', branch: onHeadshots('zoom_headshot', 'Zoom') },
    { id: 'shake', label: 'Shake', kind: 'range', min: 0, max: 40, step: 2, scale: 2, unit: ' px', branch: onHeadshots('shake_headshot', 'Shake') },
    pct('flash', 'White flash', 50),
    { id: 'scope', label: 'Scope', kind: 'pair', options: [[true, 'On'], [false, 'Off']] }]],
  ['Sounds', [{ ...pct('shots', 'Kill shots'), branch: onHeadshots('headshot', 'Kill shots') }, pct('base', 'Minimum')]],
  ['Transitions', [
    { id: 'moves', label: 'From your clips', kind: 'chips', options: MOVES, least: 0 },
    { id: 'uses', label: 'Each of them', kind: 'pair', options: [[1, 'Once a video'], [2, 'Twice']] },
    { id: 'cuts', label: 'Between them', kind: 'chips', options: CUTS, least: 1 },
    { id: 'drop', label: 'Into the drop', kind: 'select', options: CUTS }]],
  ['Start and end', [{ id: 'intro', label: 'Intro', kind: 'select', options: INTROS }, { id: 'outro', label: 'Outro', kind: 'select', options: OUTROS }]],
  ['Gun cam', [{ id: 'guncam', label: 'On the drop', kind: 'select', options: CAMERAS }]],
  ['Colour', [
    { id: 'gamma', label: 'Brightness', kind: 'range', min: 80, max: 125, step: 1, scale: 100, around: 100, unit: '%' },
    { id: 'contrast', label: 'Contrast', kind: 'range', min: 80, max: 130, step: 1, scale: 100, around: 100, unit: '%' },
    { id: 'saturation', label: 'Saturation', kind: 'range', min: 50, max: 150, step: 1, scale: 100, around: 100, unit: '%' },
    pct('tone', 'Cool and warm'), pct('fade', 'Faded blacks')]],
  ['Light', [pct('glow', 'Glow'), pct('shine', 'Shine'), pct('corners', 'Dark corners')]],
  ['Detail', [pct('clarity', 'Clarity'), pct('sharpen', 'Sharpening'), pct('blur', 'Motion blur')]],
  ['Killfeed', [
    { id: 'killfeed', label: 'On vertical', kind: 'pair', options: [[true, 'On'], [false, 'Off']] },
    { id: 'others', label: 'Others’ kills', kind: 'pair', options: [[true, 'On'], [false, 'Off']] },
    { id: 'clans', label: 'Clan tags', kind: 'pair', options: [[true, 'On'], [false, 'Off']] }]],
]
export const CONTROLS = GROUPS.flatMap(g => g[1]).flatMap(c => c.branch ? [c, c.branch] : [c])
/** Some of a setting's options with one more or less, in the order of the options; the same when that leaves too few. */
export function toggled(c: Control, now: string[], value: string) {
  const next = c.options!.map(o => o[0]).filter(v => v === value ? !now.includes(v) : now.includes(v))
  return next.length < c.least! ? now : next
}

/** A setting as it reads: "9%", "Off", "+8%", "Snap", "Slide, Blur". An export can name a cut MontCS no longer has. */
export function says(c: Control, preset: Preset): string {
  const v = preset[c.id] ?? ADDED[c.id]
  if (c.kind === 'range') {
    const shown = Math.round((v as number) * c.scale! * 10) / 10
    if (c.around != null) return shown === c.around ? '0%' : `${shown > c.around ? '+' : '−'}${Math.round(Math.abs(shown - c.around))}%`
    if (c.unit === '×') return `×${shown.toFixed(1)}`
    return shown === 0 ? 'Off' : `${shown}${c.unit}`
  }
  if (c.kind === 'chips') {
    const on = v as string[]
    return !on.length ? 'None' : on.length === c.options!.length && on.length > 2 ? 'All' : on.map(x => c.options!.find(o => o[0] === x)?.[1] ?? x[0]!.toUpperCase() + x.slice(1)).join(', ')
  }
  return c.options!.find(o => o[0] === v)?.[1] ?? String(v)
}

/** Why most transitions from clips are not used in a preset that has them, or '' (options() in the server's moves.py). */
export const movesSay = (p: Preset) => p.speed === 'none' && p.moves.some(m => m !== 'radar') ? 'With no speed changes, only Map flight can be used.' : ''

// --- Effects that are on or off (the setup window's steps), each by what it is in a preset without it
const OFF: Record<string, Partial<Preset>> = {
  speed: { speed: 'none' }, shutter: { blur: 0 }, zoom: { zoom: 0 }, shake: { shake: 0 }, flash: { flash: 0 }, transitions: { cuts: ['cut'], drop: 'cut', moves: [] },
  color: { contrast: 1, saturation: 1, gamma: 1, tone: 0, fade: 0 }, glow: { glow: 0 }, shine: { shine: 0 }, vignette: { corners: 0 }, clarity: { clarity: 0 },
  sharpen: { sharpen: 0 }, shots: { shots: 0 }, scope: { scope: false }, killfeed: { killfeed: false }, guncam: { guncam: 'pov' },
}
const alike = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b)
export const hasEffect = (effect: string, preset: Preset) => !Object.entries(OFF[effect]!).every(([k, v]) => alike(preset[k as PresetKey], v))
/** What changes in a preset when an effect goes off. */
export const withoutEffect = (effect: string): Partial<Preset> => JSON.parse(JSON.stringify(OFF[effect]))
/** What changes when it comes on: as the first of these presets that has it has it, or at half strength. */
export function withEffect(effect: string, ...from: (Preset | undefined)[]): Partial<Preset> {
  const keys = Object.keys(OFF[effect]!) as PresetKey[], has = from.find(p => p && hasEffect(effect, p))
  return Object.fromEntries(keys.map(k => [k, has ? JSON.parse(JSON.stringify(has[k])) : 0.5]))
}

/** A preset that does nothing to a clip, with CS2's own killfeed: the before of one. */
export const plain = (preset: Preset): Preset => ({ ...preset, others: true, clans: true, ...Object.assign({}, ...Object.keys(OFF).map(withoutEffect)) })

/** A preset in one line, for lists. */
export function summary(p: Preset): string {
  const speed = p.speed === 'none' ? 'Real time' : `${SPEEDS.find(s => s[0] === p.speed)![1]} speed`
  const plain = p.cuts.every(c => c === 'cut' || c === 'dissolve')
  return [speed, p.zoom >= 0.07 ? 'strong zoom' : p.zoom > 0 ? 'slight zoom' : 'no zoom', p.shake && 'shake', p.flash && 'white flashes', p.glow && 'glow', p.shine && 'shine',
    plain ? (p.cuts.length === 1 && p.cuts[0] === 'cut' ? 'hard cuts' : 'plain cuts') : 'lively cuts',
    { pov: 'no gun cam', switch: 'gun cam from the kill', replay: 'a gun cam replay', whole: 'gun cam on the drop' }[p.guncam],
    (p.intro ?? 'none') !== 'none' && 'an intro', (p.outro ?? 'none') !== 'none' && 'an outro'].filter(Boolean).join(' · ')
}

/** A preset as a code to share: its name and settings, as text to paste under Presets › Add a shared preset. */
export const shareCode = (preset: Preset) => JSON.stringify({ montcs: 'preset', v: 1, ...preset })
const UNREADABLE = 'That is not a preset MontCS can read. Copy all of it, from { to }.'
/** A preset someone shared, read from its code: every setting there and usable (the engine checks again when it keeps
 * it). Throws, saying why, when it cannot be read. */
export function readShared(code: string): Preset {
  let got: any
  try { got = JSON.parse(code.trim()) } catch { throw new Error(UNREADABLE) }
  if (!got || typeof got !== 'object' || !['preset', 'look'].includes(got.montcs)) throw new Error(UNREADABLE)  // look: what they were called before
  got = { ...ADDED, ...got }
  const name = typeof got.name === 'string' ? got.name.trim().replace(/\s+/g, ' ').slice(0, 40) : ''
  // shared before the Zoom and Through the scope transitions went: without_removed() in edit.py
  if (Array.isArray(got.cuts) && got.cuts.includes('zoom')) {
    const left = got.cuts.filter((c: any) => c !== 'zoom')
    got.cuts = left.length ? left : ['rise']
  }
  if (got.drop === 'zoom') got.drop = 'rise'
  if (Array.isArray(got.moves)) got.moves = got.moves.filter((m: any) => m !== 'scope')
  const usable = (c: Control) => {
    const v = got[c.id]
    if (c.kind === 'range') return typeof v === 'number' && v * c.scale! >= c.min! - 1e-9 && v * c.scale! <= c.max! + 1e-9
    if (c.kind === 'chips') return Array.isArray(v) && v.length >= c.least! && new Set(v).size === v.length && v.every(x => c.options!.some(o => o[0] === x))
    return c.options!.some(o => o[0] === v)
  }
  if (!name || !CONTROLS.every(usable)) throw new Error(`${name || 'That preset'} has a setting MontCS cannot use.`)
  return { name, ...Object.fromEntries(CONTROLS.map(c => [c.id, got[c.id]])) } as Preset
}

/** What the setup window kept before presets had everything, as changes to a preset: a speed, and effects and
 * transitions switched off, for every video. */
export function before(kept: { timing?: string | null, off?: string[] }, preset: Preset): Partial<Preset> {
  const off = kept.off ?? []
  return {
    ...kept.timing ? { speed: kept.timing } : {},
    moves: preset.moves.filter(m => !off.includes(m)),
    ...Object.assign({}, ...off.filter(e => e in OFF).map(withoutEffect)),
  }
}
