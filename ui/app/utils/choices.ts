/** A choice under a word of the sentence (WordChoices): a radio, or an action that does something at once. */
export type Choice = { value: any, label: string, desc?: string, montcs?: boolean }  // montcs: one of MontCS's own looks
export type Action = { label: string, desc?: string, run: () => void }
/** Which clips are captured, by kind (CAPTURE_KINDS in csdm.py): all, only when every kill is a headshot, or none. */
export type Capture = Record<string, 'all' | 'headshots' | 'off'>
export const CLIP_KINDS: [string, string, string][] = [
  ['2k', '2k', 'Two kills close together.'], ['3k', '3k', 'Three kills close together.'], ['4k', '4k', 'Four kills close together.'],
  ['5k', '5k', 'Five kills or more close together.'], ['smoke', 'Smoke kill', 'A kill through smoke, alone or with others.'],
  ['wallbang', 'Wallbang', 'A kill through a wall, alone or with others.'],
]
export const kindsPicked = (capture: Capture) => CLIP_KINDS.map(k => k[0]).filter(id => capture[id] !== 'off')
