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

/** How CS2 looks while it records (CHOICES in game.py). It is in the footage: a clip keeps what it was recorded with. */
export type Game = { graphics: 'mine' | 'max', gun: 'mine' | 'further' | 'furthest' | 'hidden', dof: 'off' | 'soft' | 'strong', glow: boolean }
export const GAME_PICKS: ['graphics' | 'gun' | 'dof', string, [string, string, string][]][] = [
  ['graphics', 'Graphics', [
    ['mine', 'Your own', 'The video settings you play with.'],
    ['max', 'Max', 'CS2’s highest, with bullet tracers. Takes longer to record. Yours are put back afterwards.'],
  ]],
  ['gun', 'Gun and arms', [
    ['mine', 'As you play', 'Your own view model.'],
    ['further', 'Further away', 'A wider view: a smaller gun, and more of the map. No Map flight.'],
    ['furthest', 'Furthest away', 'Wider still. The Gun stays transition is left out.'],
    ['hidden', 'Hidden', 'Only the map and the enemies. The Gun stays transition is left out.'],
  ]],
  ['dof', 'Depth of field', [
    ['off', 'Off', 'Everything is sharp.'],
    ['soft', 'Soft', 'What is far behind your enemies blurs.'],
    ['strong', 'Strong', 'It blurs more, and your gun does too.'],
  ]],
]
/** The example of one of them (utils/examples.ts). Without any of them they all look the same. */
export const gameExample = (key: keyof Game, value: string | boolean) => `game-${['mine', 'off', false].includes(value) ? 'plain' : value === true ? key : value}`
/** A recording's settings, a fact a line. A gun cam does not show the gun as you hold it. */
export const gameFacts = (game: Game, cam: boolean): [string, string][] => [
  ...GAME_PICKS.filter(([key]) => !(cam && key === 'gun')).map(([key, name, options]): [string, string] => [name === 'Gun and arms' ? 'Gun' : name, options.find(o => o[0] === game[key])![1]]),
  ['Glow', game.glow ? 'On' : 'Off'],
]
