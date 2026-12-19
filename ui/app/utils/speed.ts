// The setup window's speed curve (SpeedChart): how fast one sample clip plays with each timing, worked out as edit.py
// does (speeds() there, from TIMINGS, which the engine reports as state.timings). The sample: three kills at these
// seconds of footage, cut to a song at 120 BPM. scripts/examples.py renders the same clip, and says its KILLS and END.
export type Timing = { speed: number, min: number, max: number, kill: number, hold: number, ease: number, cruise: number, burst: number, at: number, lead: number, lead_speed: number }
export type Curve = { points: [number, number][], kills: number[], length: number }

const STEP = 1 / 120, BEAT = 0.5, KILLS = [2.9375, 4.140625, 5.375], END = 5.875
const clamp = (x: number) => Math.min(Math.max(x, 0), 1)
const smooth = (x: number) => { const c = clamp(x); return c * c * (3 - 2 * c) }

/** edit.py's speeds(): the speed at each step of one stretch between two pinned points, covering `distance` seconds. */
function speeds(a: number[], b: number[], distance: number, p: Timing, at: number) {
  const n = a.length, t = a.map((_, i) => i * STEP), ramps = p.hold + p.ease
  const sides = (isFinite(a[0]!) ? 1 : 0) + (isFinite(b[n - 1]!) ? 1 : 0)
  const squeeze = Math.min(1, t[n - 1]! / ramps / sides)
  const away = a.map((_, i) => smooth((Math.min(a[i]!, b[i]!) / squeeze - p.hold) / p.ease))
  const covered = (v: number[]) => (v.reduce((s, x) => s + x, 0) - (v[0]! + v[n - 1]!) / 2) * STEP
  const crawl = a.map(() => p.kill), base = crawl.map((c, i) => c + (p.cruise - p.kill) * away[i]!)
  if (distance <= covered(base)) {
    if (distance <= covered(crawl)) return crawl.map(c => c * distance / covered(crawl))
    const k = (distance - covered(crawl)) / covered(base.map((x, i) => x - crawl[i]!))
    return crawl.map((c, i) => c + (base[i]! - c) * k)
  }
  const burst = (half: number) => away.map((w, i) => (p.burst - p.cruise) * w * smooth((half - Math.abs(t[i]! - at * t[n - 1]!)) / p.ease))
  let low = STEP, high = t[n - 1]! + p.ease
  for (let k = 0; k < 30; k++) {
    const half = (low + high) / 2, b2 = burst(half)
    if (covered(base.map((x, i) => x + b2[i]!)) < distance) low = half; else high = half
  }
  const extra = burst(high), s = (distance - covered(base)) / covered(extra)
  return base.map((x, i) => x + extra[i]! * s)
}

/** The sample clip with a timing: the lead runs `lead` beats at lead speed, and each gap between kills takes the
 * whole beats nearest its speed, as the planner aims for. */
export function curve(p: Timing): Curve {
  const music = [0, p.lead * BEAT], source = [KILLS[0]! - p.lead * BEAT * p.lead_speed, KILLS[0]!]
  for (let i = 1; i < KILLS.length; i++) {
    const d = KILLS[i]! - KILLS[i - 1]!
    let beats = Math.max(1, Math.round(d / p.speed / BEAT))
    while (d / (beats * BEAT) > p.max) beats++
    while (beats > 1 && d / (beats * BEAT) < p.min) beats--
    music.push(music.at(-1)! + beats * BEAT); source.push(KILLS[i]!)
  }
  music.push(music.at(-1)! + BEAT); source.push(END)
  const points: [number, number][] = [], last = music.length - 2
  for (let i = 0; i <= last; i++) {
    const n = Math.max(Math.round((music[i + 1]! - music[i]!) / STEP), 2)
    const since = Array.from({ length: n + 1 }, (_, k) => k * STEP), never = since.map(() => Infinity)
    const v = speeds(i ? since : never, i < last ? [...since].reverse() : never, source[i + 1]! - source[i]!, p, i === 0 ? 0 : i === last ? 1 : p.at)
    v.forEach((x, k) => { if (k < n || i === last) points.push([music[i]! + since[k]!, x]) })
  }
  return { points, kills: music.slice(1, -1), length: music.at(-1)! }
}

/** Without speed changes: real time, the first kill on a beat and the others where they fall. */
export function realTime(): Curve {
  const lead = 1.5, length = lead + END - KILLS[0]!
  return { points: [[0, 1], [length, 1]], kills: KILLS.map(k => k - KILLS[0]! + lead), length }
}

/** A curve at `n` evenly spaced moments from its start to its end, so one can turn into another point by point. */
export function resample(c: Curve, n = 320) {
  const ys: number[] = []
  let j = 0
  for (let i = 0; i < n; i++) {
    const t = i / (n - 1) * c.length
    while (j < c.points.length - 2 && c.points[j + 1]![0] < t) j++
    const [t0, v0] = c.points[j]!, [t1, v1] = c.points[j + 1]!
    ys.push(v0 + (v1 - v0) * (t1 > t0 ? clamp((t - t0) / (t1 - t0)) : 0))
  }
  return { ys, kills: c.kills.map(k => k / c.length) }
}
