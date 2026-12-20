// The example loops the setup window and the look editor play, by name: data/examples/<name>.mp4 with its first picture,
// <name>.jpg (ExampleVideo), or, for pair- and move-, one image with all its pictures, <name>.webp (ExampleLoop).
// Each is a few seconds of one sample clip, 16:9, rendered by MontCS itself with one thing changed, so it shows what
// an export does. scripts/examples.py makes them; the README lists them all (EXAMPLES below).
import { CUTS, type Look, type LookKey } from '~/utils/looks'

const EFFECTS = ['shutter', 'zoom', 'shake', 'flash', 'sharpen', 'shots']
const MOVES = ['scope', 'portal', 'dive', 'radar', 'flick', 'gun', 'burn']
export const EXAMPLES = [
  'look-velocity', 'look-cinematic',
  ...['snap', 'glide', 'impact', 'rush', 'none'].map(t => `speed-${t}`),
  ...EFFECTS.map(e => `effect-${e}-on`), 'effect-color-off', 'effect-vignette-off',
  ...[...EFFECTS, 'color', 'vignette', 'killfeed'].map(e => `pair-${e}`),  // before and after, for the setup window
  'transitions-on', ...MOVES.map(m => `move-${m}`),
  ...['switch', 'replay', 'whole', 'pov'].map(s => `guncam-${s}`),
  ...CUTS.map(([c]) => `cut-${c}`),
  ...['plain', 'max', 'further', 'furthest', 'hidden', 'soft', 'strong', 'glow'].map(g => `game-${g}`),  // CS2 itself, recorded with each
]

/** The settings of a look the look editor draws over its example (lookFilter), on one without them. */
export const DRAWN: LookKey[] = ['contrast', 'saturation', 'gamma', 'tone', 'corners']

/** The example for one setting of a look, in the look editor. */
export function exampleFor(id: string, look: Look): string {
  switch (id) {
    case 'speed': return `speed-${look.speed}`
    case 'zoom': case 'shake': case 'flash': case 'sharpen': case 'shots': return `effect-${id}-on`
    case 'blur': return 'effect-shutter-on'
    case 'cuts': return `cut-${look.cuts.at(-1)}`
    case 'drop': return `cut-${look.drop}`
    case 'uses': return 'transitions-on'
    case 'guncam': return `guncam-${look.guncam}`
    case 'corners': return 'effect-vignette-off'
    default: return 'effect-color-off'  // contrast, saturation, tone: drawn over it
  }
}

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
