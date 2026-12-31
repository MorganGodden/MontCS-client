export const plural = (n: number, one: string, many = one + 's') => `${n} ${n === 1 ? one : many}`
export const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
export const minutes = (s: number) => s < 90 ? 'about a minute' : `about ${Math.round(s / 60)} minutes`
export const mapName = (map: string) => { const m = map.replace(/^[a-z]+_/, ''); return m[0]!.toUpperCase() + m.slice(1) }
/** "kills", or "HS kills" when every one of them is a headshot. For clips with more than one kill. */
const killWord = (c: any) => c.tags.includes(`${c.kills}x headshot`) ? 'HS kills' : 'kills'
export const kills = (c: any) => c.kills === 1 ? (c.tags.includes('wallbang') ? 'Wallbang' : 'Smoke') : `${c.kills} ${killWord(c)}`
const NUM = ['No', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten']
/** A number as it reads in a headline: "seven", or 12. */
export const inWords = (n: number) => NUM[n]?.toLowerCase() ?? String(n)
/** A clip's kills with the number as a word: "Four kills". */
export const killsInWords = (c: any) => c.kills === 1 ? kills(c) : `${NUM[c.kills] ?? c.kills} ${killWord(c)}`
/** A clip as a headline: "Four kills with the M4A1-S, on Ancient, round 18." */
export const headline = (c: any) => `${c.kills === 1 ? (c.tags.includes('wallbang') ? 'A wallbang' : 'A kill through smoke') : killsInWords(c)} with the ${c.weapons.join(' and the ')}, on ${mapName(c.map)}, round ${c.round}.`
/** Why new videos leave a clip out, for one that is not used up: the person said so, or its kind is not captured. */
export const leftOut = (c: any) => c.never ? 'Excluded by you' : c.captured || c.used ? '' : 'Excluded by settings'
export const fullDate = (d: string | number | Date) => new Date(d).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })
/** A moment in a clip or video, to the tenth: 0:02.9 */
export const moment = (s: number) => { const t = Math.round(s * 10); return `${Math.floor(t / 600)}:${String(Math.floor(t / 10) % 60).padStart(2, '0')}.${t % 10}` }
export const shortDate = (d: string | Date) => new Date(d).toLocaleDateString([], { day: 'numeric', month: 'short' })
let engine = { url: '', token: '' }
/** Where the engine the shell started answers, and the token it wants on every request. */
export const setEngine = (found: typeof engine) => { engine = found }
export const engineUrl = (path: string) => `${engine.url}${path}${path.includes('?') ? '&' : '?'}t=${engine.token}`
export const fileUrl = (kind: 'clips' | 'out', name: string) => engineUrl(`/files/${kind}/${encodeURIComponent(name)}`)
/** A picture of a recording (clips) or a finished video (out), by its file's name. made: when, for a clip, which can be
 * recorded again under the same name. */
export const thumbUrl = (kind: 'clips' | 'out', file: string, made?: number) => engineUrl(`/thumb/${kind}/${encodeURIComponent(file)}${made ? `?made=${made}` : ''}`)
/** What a file is, as the engine read it from the file itself (media in edit.py). */
export const fileFacts = (f: any): [string, string][] => [
  ['Made', fullDate(f.made * 1000)],
  ...f.failed ? [['Picture', f.failed] as [string, string]] : [
    ['Picture', `${f.width} × ${f.height}, ${f.fps} pictures a second`] as [string, string], ['Length', moment(f.seconds)] as [string, string],
    ['Format', [f.video, f.audio].filter(Boolean).join(' and ').replace('h264', 'H.264').replace('aac', 'AAC') + `, ${Math.round(f.rate / 1e6)} Mbit a second`] as [string, string]],
  ['Size', `${Math.round(f.size / 1e6)} MB`], ['File', f.file],
]
/** A song name without the "[Official Video]" and "(Official Audio)" bits uploads carry. */
export const songTitle = (name: string) => name.replace(/\s*[[(][^\])]*\b(official|video|audio|lyrics?|visuali[sz]er|hd|4k)\b[^\])]*[\])]/gi, '').trim() || name
/** A match by name: "Mirage, 19 Dec, 9–13", the player's own rounds first. */
export const matchName = (m: any) => [mapName(m.map), shortDate(m.date), m.score?.join('–')].filter(Boolean).join(', ')
const videoParts = (v: any) => v.name.match(/^(\S+) (\d+)\.(\d+)\S* (.+)$/) ?? []
/** A finished video by when it was made, which is its file's name: "13 Dec, 10:15". */
export const videoTitle = (v: any) => { const [, day, hour, minute] = videoParts(v); return day ? `${shortDate(day + 'T12:00')}, ${hour}:${minute}` : v.name }
/** The preset in an old video's file name, for one without notes. */
export const videoStyle = (v: any) => { const style = videoParts(v)[4] ?? ''; return style.replace(/^./, (x: string) => x.toUpperCase()) }
