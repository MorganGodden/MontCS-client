// The example loops the setup window and the preset editor play, by name: data/examples/<name>.mp4 with its first picture,
// <name>.jpg (ExampleVideo), or, for pair- and move-, one image with all its pictures, <name>.webp (ExampleLoop).
// Each is a few seconds of one sample clip, 16:9, rendered by MontCS itself with one thing changed, so it shows what
// an export does; still.jpg is one untouched picture of it, which PresetStill draws a preset and the killfeed (still.json) on. scripts/examples.py makes them; the README lists them all (EXAMPLES below).
import { CONTROLS, CUTS, says, type Preset } from '~/utils/presets'

const EFFECTS = ['shutter', 'zoom', 'shake', 'flash', 'sharpen', 'shots']
const MOVES = ['portal', 'dive', 'radar', 'flick', 'gun', 'burn']
export const EXAMPLES = [
  'look-velocity', 'look-cinematic', 'look-none',
  ...['snap', 'glide', 'impact', 'rush', 'none'].map(t => `speed-${t}`),
  ...EFFECTS.map(e => `effect-${e}-on`), 'effect-none', 'still',
  ...[...EFFECTS, 'scope', 'color', 'glow', 'shine', 'vignette', 'clarity', 'killfeed'].map(e => `pair-${e}`),  // before and after, for the setup window
  'transitions-on', ...MOVES.map(m => `move-${m}`),
  ...['switch', 'replay', 'whole', 'pov'].map(s => `guncam-${s}`),
  ...CUTS.map(([c]) => `cut-${c}`),
  ...['plain', 'max', 'further', 'furthest', 'hidden', 'soft', 'strong'].map(g => `game-${g}`),  // CS2 itself, recorded with each
]

/** The example for what the preset editor is on, a setting or one option of it ("moves:portal"), and its caption.
 * "still" is the sample picture at a kill with the whole preset drawn on it as it is set (PresetStill): what a picture can
 * show (zoom, white flash, colour, light and detail), so only what moves or sounds has a loop. */
export function exampleFor(focus: string | null, preset: Preset): { name: string, caption: string } {
  const [id, option] = (focus ?? '').split(':'), c = CONTROLS.find(x => x.id === id)
  if (!c) return { name: 'still', caption: preset.name }
  const name = (() => {
    switch (id) {
      case 'speed': return `speed-${preset.speed}`
      case 'shake': case 'shots': return `effect-${id}-on`
      case 'shake_headshot': return 'effect-shake-on'
      case 'headshot': return 'effect-shots-on'
      case 'blur': return 'effect-shutter-on'
      case 'cuts': case 'drop': return `cut-${option ?? (id === 'drop' ? preset.drop : preset.cuts.at(-1))}`
      case 'moves': return option || preset.moves.length ? `move-${option ?? preset.moves.at(-1)}` : 'cut-cut'
      case 'uses': return 'transitions-on'
      case 'guncam': return `guncam-${preset.guncam}`
      case 'scope': case 'killfeed': return `pair-${id}`
      default: return 'still'
    }
  })()
  const shown = option ? c.options!.find(o => o[0] === option)![1] : says(c, preset)
  return { name, caption: `${c.label}: ${shown.toLowerCase()}` }
}

/** Whether the preset editor is on a setting of the killfeed that the still shows. */
export const isFeed = (focus: string | null) => focus === 'others' || focus === 'clans'

/** The before of an example: the clip without any of it. The still is drawn without its preset instead; a pair, which
 * shows both, has none. */
export const beforeOf = (name: string) => name.startsWith('pair-') ? null
  : { speed: 'speed-none', effect: 'effect-none', cut: 'cut-cut', move: 'cut-cut', transitions: 'cut-cut', guncam: 'guncam-pov', look: 'look-none' }[name.split('-')[0]!] ?? name

/** Frees a video's player at once. WebKitGTK keeps the one of a video that only left the page, with its 200 MB. */
export function release(v: HTMLVideoElement) { v.pause(); v.removeAttribute('src'); v.load() }

const sheets = new Map<string, Promise<ImageBitmap>>()
/** An example's image with all its pictures (ExampleLoop), unpacked: once, and ahead of its page if asked for there. */
export function exampleSheet(name: string) {
  let made = sheets.get(name)
  if (!made) {
    made = fetch(engineUrl(`/files/examples/${encodeURIComponent(name)}.webp`)).then(async answer => {
      if (!answer.ok) throw new Error('This example is not on this PC yet')
      return createImageBitmap(await answer.blob())
    })
    sheets.set(name, made)
    made.catch(() => sheets.delete(name))  // try again next time it is needed
  }
  return made
}
/** Frees it: up to 50 MB each. */
export function dropSheet(name: string) { sheets.get(name)?.then(s => s.close(), () => {}); sheets.delete(name) }
