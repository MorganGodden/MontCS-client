// Plays the planned video live: the song drives the clock, and each clip shows the frame the plan wants at that moment.
// It can draw the vertical and the landscape picture at once, each on its own canvas, from the same decoded frames.
// The frames are decoded here (WebCodecs), not played by <video> elements: in WebKitGTK, the app's webview, those
// suspend themselves, seek slowly and hand WebGL stale or black frames, which showed as freezes and glitches.

import {CORNERED, GRADED, Light} from './light.js'

/** Source seconds for song time t, read off the curve that curve() in edit.py made: one value per frame. */
/** How much a shot's big kill messages show at music time t, from 0 to 1, and how much larger than at rest they
 * are: callout() in edit.py. */
export function callout(shot, t, vertical) {
  const since = shot?.emphasis ? shot.times.slice(1, -1).filter(k => k <= t).map(k => t - k) : []
  if (!since.length) return [shot?.emphasis && !vertical ? 1 : 0, 1]
  const gone = Math.min(...since), smooth = x => { const c = Math.min(Math.max(x, 0), 1); return c * c * (3 - 2 * c) }
  return [vertical ? smooth(gone / 0.06) * (1 - smooth((gone - CALLOUT + 0.3) / 0.3)) : 1, 1 + 0.35 * (1 - smooth(gone / 0.2))]
}

/** Which killfeed rows to draw at a second of a clip and song time t, as [row, x, y, output pixels per killfeed pixel, how
 * much it shows]: feed_rows() in edit.py. */
export function feedRows(shot, at, t, vertical, small = true, others = true) {
  const all = shot?.feed ?? [], big = Boolean(shot?.emphasis && all.some(r => r.own && r.from <= at && at < r.to)), mine = big || !others
  const rows = all.map((r, i) => [i, r]).filter(([, r]) => r.from <= at && at < r.to && (r.own || !mine)).slice(-5)
  const [shown, pop] = big ? callout(shot, t, vertical) : [vertical ? Number(small) : Number(!shot?.baked), 1]
  if (!rows.length || !shown) return []
  const [size, top, right, most] = vertical ? (big ? [1.8 * pop, 1150, 0, 1040] : [1.5, 250, 0, 1040]) : big ? [2 * pop, 176, 1670, 1640] : [1, 175, 1642, 1640]
  const fit = Math.min(size, most / Math.max(...all.filter(r => r.own || !mine).map(r => r.width)))
  let y = top
  return rows.map(([i, r]) => {
    const there = Math.min(1, (r.to - at) / .25), row = [i, vertical ? (1080 - r.width * fit) / 2 : right - r.width * fit, y, fit, shown * there]
    y += 34 * fit * there
    return row
  })
}

/** How far down the killfeed in a recording's own picture has to be hidden at a second of it, or 0: feed_bottom() in edit.py. */
export function feedBottom(shot, at, vertical) {
  const rows = shot?.baked ? shot.feed.filter(r => r.from <= at && at < r.to) : []
  return rows.some(r => vertical ? r.width > 378 : shot.emphasis && r.own) ? 186 + 34 * Math.min(rows.length, 5) : 0
}

/** How much larger than usual a shot's picture is at music time t, and the radius of the lens it is seen through, while
 * a scope comes off after a kill (0: all of it is seen): scope() in edit.py. at: the second of the clip that shows. Its
 * small copy has half the frames, so the scope can still be there: that picture is not enlarged. */
export function scope(shot, t, at = Infinity) {
  const span = (shot?.scopes ?? []).find(([start, stop, off]) => start <= t && t < stop && at > off - 0.002)
  if (!span) return [1, 0]
  const left = (1 - (t - span[0]) / (span[1] - span[0])) ** 3
  return [1 + 1.2 * left, 1130 - 698 * left]
}

/** The angle of a preset's dark corners, in radians. MontCS's presets write it as a part of PI ("vignette=PI/7"), a look
 * of one's own as a number ("vignette=0.448799"). */
export function corners(vignette) {
  const [, part, number] = /=(PI\/)?([\d.]+)/.exec(vignette || '') ?? [, '', 0]
  return part ? Math.PI / number : Number(number)
}

export function remap(shot, t) {
  const {curve} = shot, at = Math.min(Math.max((t - shot.times[0] + OVERRUN) * FPS, 0), curve.length - 1)
  const i = Math.min(Math.floor(at), curve.length - 2)
  return curve[i] + (curve[i + 1] - curve[i]) * (at - i)
}

/** The song time at which the music starts to fade in: where the montage before a video goes black, as it only has its gunshots, or the start. */
export const soundFrom = shots => shots.find(s => s.black)?.black ?? shots[0].times[0]
/** The song time until which the picture and the music come in, as they do in an intro with a camera: where the first clip starts. None for the others. */
export const clearFrom = shots => shots[0].part === 'intro' && !shots.some(s => s.black) ? shots.find(s => s.part !== 'intro').times[0] : null
/** How open the music is at song time t, from 0, muffled, to 1: it opens up in an intro with a camera, and closes in an outro. */
function openness(shots, t) {
  const part = x => Math.min(Math.max(x, 0), 1), clear = clearFrom(shots), start = shots[0].times[0], end = shots.at(-1).times.at(-1)
  const leave = shots.find(s => s.part === 'outro')?.times[0]
  return ((clear === null ? 1 : part((t - start) / (clear - start))) * (leave === undefined ? 1 : part((end - t) / (end - leave)))) ** 3
}
/** How loud the music is at song time t, from 0 to 1: it fades in, and out at the end, and is quieter the more it is muffled. */
export function loudness(shots, t) {
  const part = x => Math.min(Math.max(x, 0), 1)
  const from = soundFrom(shots), clear = clearFrom(shots)
  return (DULL + (1 - DULL) * openness(shots, t)) * part((t - from) / (clear === null ? FADE_IN : clear - from)) * part((shots.at(-1).times.at(-1) - t) / FADE_OUT)
}

const FPS = 60, OVERRUN = 0.25  // as in edit.py
const CUTS_IN = 0.3, CUTS_LEVEL = 0.35  // the picture comes up from black, at the start and after the montage, and the montage's gunshots come in; those together are about half as loud as another one. As in edit.py
const PUNCH = 2, MOST = 1.3  // how strong the zoom and shake are, as in edit.py
const killHits = shot => shot.times.slice(1, -1).map((k, i) => [k, shot.hits?.[i] ?? false])
const MUFFLE = 400, DULL = 2 / 3  // Hz the muffled music goes up to, as in edit.py; and how much of its height is left (measured on eight songs)
const FADE_IN = 1, FADE_OUT = 2  // seconds the music comes in and everything goes out, as in edit.py
const AHEAD = 24  // frames decoded past the one showing, so the next ones are ready in time even at burst speed
const SILENT = 1500  // ms a decoder may take to answer; three starting at once take about 600
const CALLOUT = 1.5  // seconds the big kill messages show after a kill, as in edit.py
const SOON = 5  // seconds of clips that are here before it plays
const SHOWN = 0.15  // seconds from a kill until its message is in the picture, as in moves.py
const MIXES = ['none', 'fade', 'fadewhite', 'smoothleft', 'smoothup', 'hblur']
// The transitions of moves.py. The numbers they run on come from frames() there, compose() draws the same as blend().
const MOVES = {gun: 9, dive: 10, flick: 11, portal: 12, burn: 13, radar: 14}
const ART = {gun: s => `/files/preview/${s.id}-gun.png`, portal: s => `/files/preview/${s.id}-outline.png`, burn: s => `/files/preview/${s.id}-flash.png`}
const VERTEX = `attribute vec2 p; varying vec2 uv; void main() { uv = vec2(p.x * .5 + .5, .5 - p.y * .5); gl_Position = vec4(p, 0., 1.); }`
const FRAGMENT = `precision highp float;
varying vec2 uv;
uniform sampler2D a, b, art;
uniform mat3 a0, a1, b0, b1, m0, m1;  // output to source pixels now and one frame later, and for the art
uniform vec4 v, v1, v2, v3;
uniform vec3 next;  // v.xyz one frame later
uniform vec4 moveA, moveB;   // zoom margin, shift x, shift y, flash
uniform float hideA, hideB;  // down to where the killfeed in the picture itself has to be hidden, or 0
uniform vec2 scopeA, scopeB;  // a scope coming off: how much larger the picture is, and the lens's radius
uniform float hasA, hasB, progress, vertical, vignette;
uniform int mix_;
uniform vec4 grade;          // contrast, saturation, gamma, tone
uniform float fade, lit;  // lit: how far the picture is up from black

const vec2 SIZE = vec2(1920., 1080.);
${GRADED}
${CORNERED}

vec3 game(sampler2D tex, float hide, vec2 lens, vec2 at) {
  float away = length((at - .5) * SIZE);
  at = .5 + (at - .5) / lens.x;
  at.y = clamp(at.y, .001, .999);
  vec3 c = texture2D(tex, at).rgb;
  vec2 p = at * SIZE;
  float there = min(p.x - 1006., 1670. - p.x) / 24.;
  if (there > 0. && p.y > 176. && p.y < hide) {  // hide_feed() in edit.py
    vec3 above = texture2D(tex, vec2(p.x, 352. - p.y) / SIZE).rgb, below = texture2D(tex, vec2(p.x, 2. * hide - p.y) / SIZE).rgb;
    c = mix(c, mix(above, below, smoothstep(176., hide, p.y)), min(there, 1.));
  }
  if (lens.y > 0.) c *= 1. - smoothstep(lens.y - 14., lens.y, away);  // through_scope() in moves.py
  return c;
}
vec2 spot(vec2 at, vec4 move) {
  vec2 s = vertical > .5 ? vec2(.5 + (at.x - .5) * 608. / 1920., at.y) : at;
  return move.x + s * (1. - 2. * move.x) + move.yz;
}
vec3 clip(sampler2D tex, float has, vec4 move, float hide, vec2 lens, vec2 at) {
  if (has < .5) return vec3(.09, .13, .17);
  return graded(game(tex, hide, lens, spot(at, move)) + move.w, grade, fade);
}
vec3 A(vec2 at) { return clip(a, hasA, moveA, hideA, scopeA, at); }
vec3 B(vec2 at) { return clip(b, hasB, moveB, hideB, scopeB, at); }

vec2 through(mat3 m, vec2 p) { vec3 h = m * vec3(p, 1.); return h.xy / h.z; }
vec3 sweep(sampler2D tex, float hide, vec2 lens, mat3 from, mat3 to, vec2 p) {
  vec3 c = vec3(0.);
  float grain = fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453);  // fine noise instead of stripes
  for (int i = 0; i < 14; i++) {
    float k = (float(i) + grain) / 14. * .8;
    vec2 s = through(from * (1. - k) + to * k, p) / SIZE;
    s = 1. - abs(mod(s, 2.) - 1.);  // mirrored past the edges
    c += game(tex, hide, lens, s);
  }
  return c / 14.;
}

// The map flight, the same as strip() in flight.py. Distances are radar pixels, v.w is how many game units one is.
const vec3 SUN = vec3(.52, -.38, .76);
float clear(vec2 at) {
  float d = (texture2D(art, at / 1024.).r * 255. - 128.) / 127. * 32.;
  return max(d, max(70. / v.w - distance(at, v1.xy), 70. / v.w - distance(at, v1.zw)));
}
const float FAR = 6500.;
float spread(float away, float reach) {
  return away > FAR - 600. ? smoothstep(0., 1., reach / FAR * 1.1) : smoothstep(0., 1., (reach - away) / (20. + reach * .03) + .5);
}
vec3 front(float away, float reach) {
  float d = (away - reach) / (8. + reach * .02);
  return away > FAR - 600. ? vec3(0.) : exp(-d * d) * vec3(.9, .75, .55);
}
vec3 model(mat3 rays, vec3 eye, vec2 p, out float away) {
  vec3 ray = normalize(rays * vec3(p, 1.));
  float wall = 200. / v.w, flat_ = max(length(ray.xy), 1e-6), down = max(-ray.z, 1e-6);
  float ground = ray.z < -1e-6 ? eye.z / down : 1e5, t = ray.z < -1e-6 && eye.z > wall ? min((eye.z - wall) / down, 1e4) : 0.;
  bool top = eye.z > wall && ray.z < -1e-6 && clear(eye.xy + ray.xy * t) < 0., side = false;
  float limit = min(ground, 5000. / v.w);
  if (ray.z > 1e-6) limit = min(limit, max(wall - eye.z, 0.) / ray.z);
  for (int i = 0; i < 44; i++) {
    if (top || side || t >= limit) break;
    float d = clear(eye.xy + ray.xy * t);
    if (d < .12) side = true; else t = min(t + d / flat_, limit);
  }
  bool floor_ = !top && !side && ray.z < 0. && t >= ground * .999;
  vec3 at = eye + ray * t, tex = texture2D(art, at.xy / 1024.).rgb;
  float d = clear(at.xy);
  vec2 g = vec2(clear(at.xy + vec2(.7, 0.)) - clear(at.xy - vec2(.7, 0.)), clear(at.xy + vec2(0., .7)) - clear(at.xy - vec2(0., .7)));
  g /= max(length(g), 1e-6);
  float lit = 1., s = .8;
  for (int i = 0; i < 14; i++) {
    float near = clear(at.xy + s * SUN.xy + (side ? g : vec2(0.)));
    if (at.z + s * SUN.z < wall) lit = min(lit, clamp(.5 + near * 5. / s, 0., 1.));
    s += clamp(near, .8, 8.);
  }
  if (top) lit = 1.;
  lit *= side ? max(dot(g, SUN.xy), 0.) : SUN.z;
  float warm = clamp((tex.b * 255. - 128.) / 127., -.35, .35), tone = .12 + .4 * clamp(tex.g * 255. / 110., 0., 1.4);
  vec3 base = vec3(.93, .9, .86) * (floor_ ? tone : top ? .8 : .9) * (1. + vec3(warm, warm * .1, -warm) * (floor_ ? 1. : 0.));
  float open_ = floor_ ? .45 + .55 * pow(clamp(d * v.w / 110., 0., 1.), .6) : side ? .5 + .5 * clamp(at.z / wall, 0., 1.) : 1.;
  vec3 c = base * (lit * vec3(1.12, .94, .72) + open_ * vec3(.36, .42, .5));
  away = t * v.w;
  if (top) c += clamp(1. + d * v.w / (3. + away / 500.), 0., 1.) * .22;
  vec2 way = v1.zw - v1.xy;
  float k = clamp(dot(at.xy - v1.xy, way) / max(dot(way, way), 1e-6), 0., 1.), off = distance(at.xy, v1.xy + way * k) * v.w;
  float line = off / (7. + away / 300.), goal = distance(at.xy, v1.zw) * v.w, ring = (goal - 95.) / (5. + away / 400.);
  float trace = (exp(-line * line) + .2 * exp(-off / 70.)) * smoothstep(0., 1., (v2.w - k) / .05 + .5);
  if (!side) c += max(trace, exp(-ring * ring) + .35 * exp(-goal / 70.)) * smoothstep(200., 700., away) * vec3(1.1, .24, .1);
  bool seen = floor_ || top || side;
  c = mix(c, v2.rgb * mix(vec3(1.), vec3(.45, .66, .92), clamp(ray.z * 1.8 + .1, 0., 1.)), seen ? 1. - exp(-away * away / 9e6) : 1.);
  if (!seen) away = 6000.;
  return c;
}
vec3 compose(vec2 p) {
  if (mix_ == 9) {
    float slid = -a0[2][0], soft = max(abs(a1[2][0] - a0[2][0]), 2.);
    float there = v.x > 0. ? smoothstep(0., 1., (p.x - slid) / soft) : smoothstep(0., 1., (1920. + slid - p.x) / soft);
    return mix(mix(sweep(b, hideB, scopeB, b0, b1, p), sweep(a, hideA, scopeA, a0, a1, p), there), game(a, hideA, scopeA, p / SIZE),
      texture2D(art, p / SIZE).r * (1. - v.y));
  }
  if (mix_ <= 11) return progress < .5 ? sweep(a, hideA, scopeA, a0, a1, p) : sweep(b, hideB, scopeB, b0, b1, p);
  if (mix_ == 12) {
    float edge = (texture2D(art, through(m0, p) / SIZE).r - .5) * 32. * v.x;
    float inside = smoothstep(-1., 1., edge) * v.y, near = min(edge, 0.) / 9.;
    return mix(sweep(a, hideA, scopeA, a0, a1, p), sweep(b, hideB, scopeB, b0, b1, p), inside)
      + exp(-near * near) * (1. - inside) * (1. - progress) * v.y * vec3(1., .35, .35);
  }
  if (mix_ == 13) {
    float gone = smoothstep(0., .08, texture2D(art, p / SIZE).r - 1. + 1.1 * progress);
    return mix(sweep(a, hideA, scopeA, a0, a0, p), sweep(b, hideB, scopeB, b0, b0, p), gone) + (1. - abs(2. * gone - 1.)) * (1. - progress) * vec3(1.3, .8, .3);
  }
  vec3 c = vec3(0.);
  float away, grain = fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453);
  for (int i = 0; i < 3; i++) {  // a few moments between this frame and the next, for motion blur
    float k = (float(i) + grain) / 3. * .8, far;
    if ((v.z - 200. / v.w) * (next.z - 200. / v.w) < 0.) k = 0.;  // rising past the walls: before and after do not mix
    c += clamp(model(m0 * (1. - k) + m1 * k, v.xyz + (next - v.xyz) * k, p, far), 0., 1.) / 3.;
    if (i == 0) away = far;
  }
  // the footage turns into the model from the player outwards, and back at the other end
  if (v3.x < FAR) c = mix(sweep(a, hideA, scopeA, a0, a0, p), c, spread(away, v3.x)) + front(away, v3.x);
  if (v3.y > 0.) c = mix(c, sweep(b, hideB, scopeB, b0, b0, p), spread(away, v3.y)) + front(away, v3.y);
  return c;
}
void main() {
  vec3 c;
  float p = progress;
  if (mix_ >= 9) {
    vec3 drawn = compose(spot(uv, moveB) * SIZE) + moveB.w;
    c = graded(drawn, grade, fade);
  } else if (mix_ == 0) c = B(uv);
  else if (mix_ == 2) c = p < .5 ? mix(A(uv), vec3(1.), smoothstep(0., .4, p)) : mix(vec3(1.), B(uv), smoothstep(.5, 1., p));
  else if (mix_ == 3) c = mix(A(uv), B(uv), smoothstep(0., 1., uv.x + p * 2. - 1.));
  else if (mix_ == 4) c = mix(A(uv), B(uv), smoothstep(0., 1., uv.y + p * 2. - 1.));
  else if (mix_ == 5) {
    float spread = .22 * (1. - abs(p * 2. - 1.));
    c = vec3(0.);
    for (int i = 0; i < 12; i++) { vec2 at = vec2(clamp(uv.x + spread * (float(i) / 11. - .5), 0., 1.), uv.y); c += mix(A(at), B(at), p); }
    c /= 12.;
  } else c = mix(A(uv), B(uv), p);
  gl_FragColor = vec4(cornered(clamp(c, 0., 1.), uv, vertical, vignette) * lit, 1.);
}`

// A row of the killfeed, over the finished picture: the rows of killfeed.py, one below the other in one picture
const ROW_VERTEX = `attribute vec2 p; uniform vec4 box, part; varying vec2 uv;
void main() { vec2 at = vec2(p.x * .5 + .5, .5 - p.y * .5); uv = part.xy + at * part.zw; vec2 s = box.xy + at * box.zw; gl_Position = vec4(s.x * 2. - 1., 1. - s.y * 2., 0., 1.); }`
const ROW_FRAGMENT = `precision mediump float; varying vec2 uv; uniform sampler2D rows; uniform float shown, lit;
void main() { vec4 c = texture2D(rows, uv); gl_FragColor = vec4(c.rgb * lit, c.a * shown); }`

/** Running decoders, handed from clip to clip. In WebKitGTK starting or resetting one takes 170 to 320 ms, and they queue up
 * for it; one that runs has a frame from anywhere, of any clip with the same setup, in a few ms if it gets a keyframe first. */
class Decoders {
  free = []

  take(index) {
    const setup = JSON.stringify([index.codec, index.description])
    this.free = this.free.filter(d => d.decoder.state === 'configured')  // one that failed has closed itself
    const [idle] = this.free.filter(d => d.setup === setup).sort((a, b) => a.asked.size - b.asked.size)
    if (idle) { this.free.splice(this.free.indexOf(idle), 1); return idle }
    const made = {setup, asked: new Map(), sent: 0, heard: performance.now()}
    made.decoder = new VideoDecoder({error: () => {}, output: frame => {
      const [clip, n] = made.asked.get(frame.timestamp) ?? []
      made.asked.delete(frame.timestamp); made.heard = performance.now()
      clip && !clip.closed ? clip.receive(n, frame) : frame.close()
    }})
    // software: jumps are quicker than on NVIDIA's decoder
    made.decoder.configure({codec: index.codec, description: new Uint8Array(index.description), hardwareAcceleration: 'prefer-software', optimizeForLatency: true})
    return made
  }

  give(d) {
    if (d.decoder.state !== 'configured') return
    if (this.free.length < 3) this.free.push(d)
    else d.decoder.close()
  }

  /** Start the three that playing needs (two clips in a transition and the next one), once. Done when they have answered. */
  warm(bytes, index) {
    const [pos, size] = index.frames[0]
    return this.warmed ??= Promise.race([new Promise(done => setTimeout(done, 2 * SILENT)), Promise.all([0, 1, 2].map(() => this.take(index)).map(d => new Promise(done => {
      d.heard = performance.now()
      d.asked.set(d.sent, [{receive: (_, frame) => { frame.close(); done() }}, 0])
      d.decoder.decode(new EncodedVideoChunk({type: 'key', timestamp: d.sent++, data: bytes.subarray(pos, pos + size)}))
      this.give(d)
    })))])
  }
}

/** The frames of one clip for one shot, decoded on demand from its preview file, as the index from the engine describes them. */
class Clip {
  constructor(id, bytes, index, decoders) {
    Object.assign(this, {id, bytes, index, decoders, frames: index.frames, fps: index.fps, done: new Map(), start: 0, queued: -1, arrived: -1, since: 0})
  }

  /** Frame n if it is decoded, else the nearest one that is, as [n, VideoFrame]; asks for it and, with more, the ones after it. */
  at(n, more) {
    n = Math.min(Math.max(n, 0), this.frames.length - 1)
    // one that stopped answering would leave a single picture for the whole clip: another takes over
    if (this.d?.asked.size && performance.now() - this.d.heard > SILENT && this.d.decoder.state === 'configured') this.d.decoder.close()
    const lost = this.d?.decoder.state !== 'configured'
    // WebKitGTK hands over about four frames for each one drawn. So while dragging, the picture asked for comes first: a
    // new one for every move would only make a queue
    if (lost || more || this.arrived >= this.queued || performance.now() - this.since > 500) {
      let key = n
      while (key > 0 && !this.frames[key][2]) key--
      if (lost) this.d = this.decoders.take(this.index)
      // from the keyframe before n: for a jump, to start, and to skip what lies between
      if (lost || n < this.start || key > this.queued + 1) Object.assign(this, {start: key, queued: key - 1, arrived: key - 1})
      const until = Math.min(more && this.arrived >= n ? n + AHEAD : n, this.frames.length - 1)
      if (this.queued < until) this.since = performance.now()
      while (this.queued < until) this.ask(this.queued + 1)
    }
    let best = null
    for (const [k, frame] of this.done) if (!best || this.off(k, n) < this.off(best[0], n)) best = [k, frame]
    for (const [k, frame] of this.done) if (k !== best[0] && (k < n - 2 || k > n + AHEAD + 2)) { frame.close(); this.done.delete(k) }  // no longer needed
    return best
  }

  /** How far frame k is from n. One after n only counts if there is none just before it. */
  off(k, n) { return k <= n ? n - k : k - n + 3 }

  ask(i) {
    const [pos, size, key] = this.frames[i], {d} = this
    if (!d.asked.size) d.heard = performance.now()
    d.asked.set(d.sent, [this, i])
    d.decoder.decode(new EncodedVideoChunk({type: key ? 'key' : 'delta', timestamp: d.sent++, data: this.bytes.subarray(pos, pos + size)}))
    this.queued = i
  }

  receive(n, frame) {
    this.done.get(n)?.close(); this.done.set(n, frame)
    if (n >= this.start && n <= this.queued) this.arrived = n
  }

  close() {
    this.closed = true
    if (this.d) this.decoders.give(this.d)
    for (const frame of this.done.values()) frame.close()
    this.done.clear()
  }
}

export class Preview {
  /** canvases: {vertical, landscape}, the canvases each format is drawn on, sized 540x960 and 960x540.
   * url turns a path on the engine (/files/...) into an address the page can fetch. */
  constructor(canvases, {onTime, onState, url = path => path, volume = 0.1}) {
    Object.assign(this, {onTime, onState, url, line: null, volume, time: 0, playing: false,
      clips: new Map(), decoders: new Decoders(), files: new Map(), songUrl: '', playId: 0})
    // A view is one canvas with its own WebGL context, and what it last uploaded. Only the ones shown (on) are drawn.
    this.views = Object.entries(canvases).map(([format, canvas]) => ({
      canvas, vertical: format === 'vertical', on: format === 'vertical', uploaded: [], held: [], seconds: [], shown: null,
      gl: canvas.getContext('webgl', {preserveDrawingBuffer: true}),
    }))
    this.works = this.views.every(view => view.gl) && typeof VideoDecoder !== 'undefined'
    for (const view of this.views) if (view.gl) this.setup(view)
    // one bad frame must not stop the preview for good: carry on, and say what went wrong once
    let failed = ''
    const loop = () => {
      try { this.frame() } catch (error) { if (String(error) !== failed) console.error((failed = String(error)), error) }
      requestAnimationFrame(loop)
    }
    requestAnimationFrame(loop)
  }

  setup(view) {
    const {gl} = view
    const link = (vertex, fragment) => {
      const program = gl.createProgram()
      for (const [type, code] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
        const shader = gl.createShader(type)
        gl.shaderSource(shader, code); gl.compileShader(shader)
        if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader))
        gl.attachShader(program, shader)
      }
      gl.bindAttribLocation(program, 0, 'p')
      gl.linkProgram(program); gl.useProgram(program)
      return program
    }
    view.rows = link(ROW_VERTEX, ROW_FRAGMENT); view.sheets = new Map()
    const program = view.program = link(VERTEX, FRAGMENT)
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer())
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW)
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0)
    const uniform = view.uniform = name => gl.getUniformLocation(program, name)
    view.textures = [0, 1, 2].map(unit => {
      const texture = gl.createTexture()
      gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, texture)
      for (const [key, value] of [[gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_MIN_FILTER, gl.LINEAR]]) gl.texParameteri(gl.TEXTURE_2D, key, value)
      return texture
    })
    gl.uniform1i(uniform('a'), 0); gl.uniform1i(uniform('b'), 1); gl.uniform1i(uniform('art'), 2)
  }

  /** Which formats to draw: 'vertical', 'landscape' or both. */
  show(formats) {
    for (const view of this.views) view.on = formats.includes(view.vertical ? 'vertical' : 'landscape')
  }

  /** line: the /draft answer. ready: ids of clips that have preview files. */
  set(line, songUrl, ready) {
    const before = JSON.stringify([this.line?.shots, this.line?.preset.shots, this.line?.preset.base, this.line?.preset.headshot, this.songUrl])
    Object.assign(this, {line, ready, songUrl})
    // a clip that is not ready any more is being made again from a new recording: its old picture goes
    for (const id of this.known ?? []) if (!ready.has(id)) {
      this.drop(clip => clip.id === id)
      for (const url of this.files.keys()) if (url.startsWith(`/files/preview/${id}.`) || url.startsWith(`/files/preview/${id}-`)) this.files.delete(url)
    }
    this.known = new Set(ready)
    this.start = line.shots[0].times[0]
    this.end = line.shots.at(-1).times.at(-1)
    this.time = Math.min(this.time, this.end - this.start)
    this.prefetch()
    if (this.playing && before !== JSON.stringify([line.shots, line.preset.shots, line.preset.base, line.preset.headshot, songUrl])) this.play()
    this.onTime(this.time)
  }

  /** copies: when the app made each preview file, by name. The ones it made again since the last time are loaded again;
   * until they are here, the picture stays as it is. */
  renew(copies = {}) {
    const old = this.copies ?? copies, again = Object.keys(copies).filter(name => old[name] && old[name] !== copies[name])
    this.copies = {...old, ...copies}  // with the ones gone for now: they may come back as others
    for (const name of again) {
      const url = `/files/preview/${name}`, id = name.slice(0, -4)
      this.files.delete(url)
      for (const view of this.views) if (view.shown === url) view.shown = null
      if (name.endsWith('.mp4')) { this.files.delete(this.clipFiles(id)[2]); this.drop(clip => clip.id === id) }
    }
    if (again.length && this.line) this.prefetch()
  }

  // --- Files
  // Everything is downloaded completely and kept, until the app makes it again.
  /** The file as decoded sound or picture, a clip's bytes, or its frame index. Each is fetched once. */
  file(url) {
    if (!this.files.has(url)) {
      const entry = {value: null}
      entry.promise = (async () => {
        const answer = await fetch(this.url(url))
        if (!answer.ok) throw new Error('A preview file is missing. Reload the page.')
        entry.value = url.endsWith('.mp4') ? new Uint8Array(await answer.arrayBuffer())
          : url.endsWith('.json') ? await answer.json()
          : url.endsWith('.png') ? await createImageBitmap(await answer.blob(), {premultiplyAlpha: 'none', colorSpaceConversion: 'none'})
          : await new OfflineAudioContext(2, 1, 48000).decodeAudioData(await answer.arrayBuffer())
        return entry.value
      })()
      entry.promise.catch(() => this.files.delete(url))  // try again next time it is needed
      this.files.set(url, entry)
    }
    return this.files.get(url)
  }
  clipFiles(id) { return [`/files/preview/${id}.mp4`, `/files/preview/${id}.m4a`, `/files/preview/${id}.index.json`] }

  /** The address of the picture the transition into shots[k] needs, if any. */
  art(k) {
    const s = this.line.shots[k], kind = s.steps && s.transition[0]
    return kind === 'radar' ? `/files/radar/${s.radar}.png` : ART[kind]?.(this.line.shots[k - 1])
  }

  /** Load the song, then the clips in the order they play, a few at a time. */
  async prefetch() {
    const run = this.prefetchRun = {}
    const urls = [this.songUrl, ...this.line.shots.flatMap((s, k) => [this.art(k), s.feed?.length && s.feedArt, ...this.ready.has(s.id) ? this.clipFiles(s.id) : []].filter(Boolean))]
    const next = async () => { while (urls.length && this.prefetchRun === run) await this.file(urls.shift()).promise.catch(() => {}) }
    await Promise.all([next(), next(), next()])
  }

  // --- Sound

  async play() {
    if (!this.line) return
    this.silence()
    const id = this.starting = ++this.playId  // the clock stands still until it plays
    this.audio ??= new AudioContext()
    this.onState('loading')
    try {
      await this.audio.resume()
      const at = this.start + this.time, now = this.line.shots.findLast(s => s.times[0] <= at) ?? this.line.shots[0]
      // only what is needed to start: this clip and those of the next seconds, or the montage before a video, with a clip
      // every 0.15 s, gets ahead of its files and is without its gunshots. Those of later clips join in when their files arrive
      const files = s => this.ready.has(s.id) ? [0, 2].map(i => this.file(this.clipFiles(s.id)[i]).promise) : []
      const soon = this.line.shots.filter(s => s !== now && s.times[0] > at && s.times[0] < at + SOON)
      await Promise.all([this.file(this.songUrl).promise, ...files(now), ...soon.flatMap(files).map(p => p.catch(() => {})),
        ...[now, ...soon].filter(s => this.ready.has(s.id)).map(s => this.file(this.clipFiles(s.id)[1]).promise.catch(() => {}))])
      const [bytes, , index] = this.clipFiles(now.id).map(url => this.files.get(url)?.value)
      if (bytes && index) await this.decoders.warm(bytes, index)
    } catch (error) {
      if (id === this.playId) { this.playing = false; this.starting = 0; this.onState('paused') }
      throw error
    }
    if (id !== this.playId) return  // paused or restarted while loading
    if (this.time > this.end - this.start - 0.2) this.time = 0
    const {audio} = this, zero = audio.currentTime + 0.2  // the montage's first gunshot starts 0.1 s before the video
    this.gain = audio.createGain(); this.gain.gain.value = this.volume
    const limiter = audio.createDynamicsCompressor()
    Object.assign(limiter.threshold, {value: -3}); limiter.ratio.value = 20; limiter.attack.value = 0.002
    // everything fades out at the end, and the music fades in, also when it starts within a fade
    const begin = soundFrom(this.line.shots) - this.start
    const origin = zero - this.time, end = this.end - this.start, out = audio.createGain(), music = audio.createGain(), cuts = audio.createGain()
    const ramp = (param, from, to, a, b) => {
      const at = Math.min(Math.max((this.time - a) / (b - a), 0), 1)
      param.value = from + (to - from) * at  // until the fade
      param.setValueAtTime(from + (to - from) * at, Math.max(origin + a, zero))
      if (at < 1) param.linearRampToValueAtTime(to, origin + b)
    }
    ramp(out.gain, 1, 0, end - FADE_OUT, end); const clear = clearFrom(this.line.shots)
    ramp(music.gain, 0, 1, begin, clear === null ? begin + FADE_IN : clear - this.start); ramp(cuts.gain, 0, CUTS_LEVEL, 0, CUTS_IN)
    limiter.connect(out).connect(this.gain).connect(audio.destination); cuts.connect(limiter)
    const {shots} = this.line, low = audio.createBiquadFilter(), bright = audio.createGain(), dull = audio.createGain()
    low.frequency.value = MUFFLE; low.Q.value = -3.01  // a low-pass one, as ffmpeg's: its 0.707 in dB
    const thud = audio.createBiquadFilter()  // an outro's gunshots, muffled from the start
    thud.frequency.value = MUFFLE; thud.Q.value = low.Q.value; thud.connect(limiter)
    music.connect(bright).connect(limiter); music.connect(low).connect(dull).connect(limiter)
    const now = openness(shots, this.start + this.time), leave = shots.find(s => s.part === 'outro')?.times[0]
    bright.gain.value = now; dull.gain.value = 1 - now
    for (const [a, b] of [[this.start, clear], [leave, this.end]]) {
      const at = Math.max(a, this.start + this.time)
      if (a === undefined || b === null || at >= b) continue
      const open = Float32Array.from({length: 65}, (_, i) => openness(shots, at + (b - at) * i / 64)), when = origin + at - this.start
      bright.gain.setValueCurveAtTime(open, when, b - at); dull.gain.setValueCurveAtTime(open.map(x => 1 - x), when, b - at)
    }
    this.nodes = []
    const add = (buffer, when, offset, length, level, envelope, into = limiter) => {
      const node = audio.createBufferSource(), gain = audio.createGain()
      node.buffer = buffer; gain.gain.value = level
      if (envelope) {
        gain.gain.setValueAtTime(0, when); gain.gain.linearRampToValueAtTime(level, when + 0.05)
        gain.gain.setValueAtTime(level, when + 0.35); gain.gain.linearRampToValueAtTime(0, when + length)
      }
      node.connect(gain).connect(into); node.start(when, offset, length); this.nodes.push(node)
    }
    const from = this.start + this.time  // the first beat can be found a moment before the song starts
    add(this.file(this.songUrl).value, zero - Math.min(from, 0), Math.max(from, 0), this.end - Math.max(from, 0), 0.85, false, music)
    this.zero = origin; this.from = this.time
    const {start} = this, {shots: level, base, headshot} = this.line.preset
    // a clip's own sound, as fast as its picture runs, making way for its gunshots: as base_sound() in edit.py
    const under = (sound, s) => {
      const at = Math.max(s.times[0], start + this.from, start + audio.currentTime + 0.05 - origin), n = Math.floor((s.times.at(-1) - at) * FPS)
      if (n < 3) return
      const rates = new Float32Array(n + 1), levels = new Float32Array(n + 1), node = audio.createBufferSource(), gain = audio.createGain()
      for (let k = 0; k <= n; k++) {
        const t = at + k / FPS
        rates[k] = Math.max((remap(s, t + 1 / FPS) - remap(s, t)) * FPS, 0)
        levels[k] = k % n ? s.times.slice(1, -1).reduce((left, kill, i) => {
          const since = t - kill + Math.min(s.source[i + 1], 0.15)
          return left * (1 - Math.min(Math.max(Math.min(since / 0.05, (0.75 - since) / 0.4), 0), 1))
        }, base) : 0  // no clicks at the cuts
      }
      const when = origin + at - start
      node.buffer = sound; node.playbackRate.setValueCurveAtTime(rates, when, n / FPS); gain.gain.setValueCurveAtTime(levels, when, n / FPS)
      node.connect(gain).connect(limiter); node.start(when, Math.max(remap(s, at), 0)); node.stop(when + n / FPS); this.nodes.push(node)
    }
    if (level || base) for (const s of this.line.shots.filter(s => this.ready.has(s.id))) {
      this.file(this.clipFiles(s.id)[1]).promise.then(sound => {
        if (id !== this.playId) return
        if (base && !s.part && !s.black) under(sound, s)
        for (let i = 1; i < s.times.length - 1; i++) {
          const from = Math.max(s.source[i] - 0.15, 0), when = origin + s.times[i] - (s.source[i] - from) - start
          if (when > audio.currentTime) add(sound, when, from, 0.75, Math.max(level * (s.hits?.[i - 1] ? headshot : 1), base), true, s.part === 'outro' ? thud : s.times[i] < start + begin ? cuts : limiter)
        }
      }).catch(() => {})
    }
    this.playing = true; this.starting = 0
    this.onState('playing')
  }

  silence() { this.nodes?.forEach(n => { try { n.stop() } catch { /* not started yet */ } }); this.nodes = [] }
  pause() {
    this.playId++; this.silence(); this.playing = false; this.starting = 0
    this.onState('paused')
  }
  seek(time) {
    this.time = Math.min(Math.max(time, 0), this.end - this.start)
    this.playing ? this.play() : this.onTime(this.time)
  }
  setVolume(volume) { this.volume = volume; if (this.gain) this.gain.gain.value = volume }

  // --- Picture
  /** What a shot uses of its clip. The montage before a video can use the clip that starts it: each has its own place in it. */
  key(shot) { return `${shot.id} ${shot.source[0]}` }

  /** A shot's frame source, once the file and index of its clip are here. */
  clip(shot) {
    if (!this.ready.has(shot.id)) return null
    let clip = this.clips.get(this.key(shot))
    if (!clip) {
      const [bytes, , index] = this.clipFiles(shot.id).map(url => this.file(url).value)
      if (!bytes || !index) return null
      this.decoders.warm(bytes, index)
      this.clips.set(this.key(shot), clip = new Clip(shot.id, bytes, index, this.decoders))
    }
    return clip
  }
  drop(which) { for (const [key, clip] of this.clips) if (which(clip, key)) { clip.close(); this.clips.delete(key) } }

  /** The first frames of a shot, decoded before they are needed. */
  ahead(shot) { if (shot && this.playing) this.follow(shot, shot.times[0] - shot.transition[1] / 2 / FPS) }

  /** The frame of a clip the plan wants at song time t, as [n, VideoFrame], or null while none is decoded yet. last:
   * the moment of the clip at which it stops and stands still. */
  follow(shot, t, last = shot.length) {
    const clip = this.clip(shot)
    if (!clip) return null
    const want = Math.min(Math.max(remap(shot, t), 0), last)
    return clip.at(Math.round(want * clip.fps), this.playing)
  }

  /** As motion() in edit.py. */
  move(shot, t, earlier = []) {
    const {preset} = this.line
    const kills = [...earlier, ...killHits(shot)].filter(([k]) => t >= k)
    const pulse = (rate, harder = 1) => kills.reduce((sum, [k, head]) => sum + (head ? harder : 1) * Math.exp(-rate * (t - k)), 0)
    const [punch, shake] = ['zoom', 'shake'].map(k => PUNCH * preset[k] * Math.min(MOST * Math.max(preset[`${k}_headshot`], 1.5), pulse(6, preset[`${k}_headshot`])))
    const n = Math.round((t - shot.times[0]) * FPS)
    return [(1 - 1 / (1 + Math.max(punch, 2.4 * shake / 1080))) / 2, shake * Math.sin(n * 2.1) / 1920,
      shake * Math.sin(n * 2.9) / 1080, preset.flash * Math.min(1, pulse(14))]
  }

  frame() {
    if (!this.line || !this.works) return
    if (this.playing && !this.starting) {
      this.time = Math.max(this.audio.currentTime - this.zero, this.from)
      if (this.time >= this.end - this.start) { this.time = this.end - this.start; this.pause() }
      this.onTime(this.time)
    }
    // no width: the library hides it. Frames drawn unseen pile up, and the page waits for them when it is back
    for (const view of this.views) if (view.on && view.canvas.clientWidth) this.draw(view)
  }

  /** Draws the frame of this moment on one view. Each view works this out for itself; the decoded frames are shared. */
  draw(view) {
    const {gl, textures, uploaded, held, seconds: shown} = view, {line} = this, {shots, preset} = line, t = this.start + this.time
    let i = shots.length - 1
    while (i > 0 && t < shots[i].times[0]) i--
    // the montage before a video ends in black
    if (shots[i].black && t >= shots[i].black) { this.ahead(shots[i + 1]); gl.clearColor(0, 0, 0, 1); gl.clear(gl.COLOR_BUFFER_BIT); return }
    // A transition is centred on its cut: find the one that is running, if any
    let from = null, to = shots[i], name = 'none', progress = 0, frame = 0, echo = []
    for (const k of [i, i + 1]) {
      const s = shots[k], [kind, frames] = s?.transition ?? ['none', 0], half = frames / 2 / FPS
      const start = s?.steps ? (Math.round(s.times[0] * FPS) - frames / 2) / FPS : s?.times[0] - half  // as transition_start() in edit.py
      if (s && k > 0 && t >= start && t < start + 2 * half) {
        // a move can first hold the old kill for a while (blend() in moves.py): until then, only the old picture
        const hold = (s.hold ?? 0) / FPS, held = t - start < hold
        from = shots[k - 1]; to = s; frame = (t - start) * FPS
        name = held ? 'fade' : kind; progress = held ? 0 : (t - start - hold) / (2 * half - hold)
      }
      if (s?.steps && k === i) echo = killHits(shots[k - 1])  // the kill before it still shakes the picture
    }
    const own = from && to.steps, kept = own && line.hold.includes(to.transition[0])
    if (own) echo = killHits(from)
    const active = [from, to], next = shots[shots.indexOf(to) + 1]
    const uniform = (key, ...values) => gl[`uniform${values.length}f`](view.uniform(key), ...values)
    // the clips that are done make room first, so a new one gets a decoder that runs
    const used = [...active, next].filter(Boolean).map(s => this.key(s))
    this.drop((clip, key) => !used.includes(key))
    active.forEach((shot, unit) => {
      const still = kept && shot === from, frame = shot && this.follow(shot, t, still ? shot.source.at(-2) + SHOWN : undefined)
      if (frame && uploaded[unit] !== frame[1]) {  // a new frame: upload it, once
        gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, textures[unit])
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, frame[1])
        uploaded[unit] = frame[1]; held[unit] = shot.id; shown[unit] = frame[0] / this.clip(shot).fps
      }
      uniform(unit ? 'hasB' : 'hasA', shot && held[unit] === shot.id ? 1 : 0)
      uniform(unit ? 'moveB' : 'moveA', ...(shot ? this.move(shot, t, shot === to ? echo : []) : [0, 0, 0, 0]))
      uniform(unit ? 'hideB' : 'hideA', feedBottom(shot, shown[unit], view.vertical))
      uniform(unit ? 'scopeB' : 'scopeA', ...scope(shot, t, shown[unit]))
    })
    if (own) {
      const at = Math.min(frame, to.steps.length - 1), k = Math.min(Math.floor(at), to.steps.length - 2), between = at - k
      const step = (key, n) => to.steps[n][key].map((x, j) => x + (to.steps[Math.min(n + 1, to.steps.length - 1)][key][j] - x) * between)
      const matrix = (name, m) => gl.uniformMatrix3fv(view.uniform(name), false, [0, 3, 6, 1, 4, 7, 2, 5, 8].map(j => m[j]))
      for (const key of ['a', 'b']) { matrix(key + '0', step(key, k)); matrix(key + '1', step(key, k + 1)) }
      matrix('m0', step('m', k)); matrix('m1', step('m', k + 1))
      const values = step('v', k)
      for (let i = 0; i * 4 < values.length; i++) uniform('v' + (i || ''), ...values.slice(i * 4, i * 4 + 4))
      uniform('next', ...step('v', k + 1).slice(0, 3))
      const url = this.art(shots.indexOf(to)), picture = url && this.file(url).value
      if (picture && view.shown !== url) {
        gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, textures[2])
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, picture); view.shown = url
      }
      if (url && view.shown !== url) name = 'fade'  // still loading
    }
    this.ahead(next)
    const [contrast, saturation, gamma, tone, fade] = preset.color && preset.grade || [1, 1, 1, 0, 0]
    uniform('grade', contrast, saturation, gamma, tone); uniform('fade', fade)
    // every video comes up from black, and so does the first clip after the montage; it ends in black too. Before it plays,
    // the first picture shows instead
    const montage = shots.findIndex(s => s.black), part = x => Math.min(Math.max(x, 0), 1)
    const clear = clearFrom(shots)
    const rise = !this.playing && !this.time ? 1 : part((t - (montage >= 0 && i > montage ? shots[montage + 1].times[0] : this.start)) / (clear === null ? CUTS_IN : clear - this.start))
    const lit = rise * part((this.end - t) / (shots.at(-1).part ? 2 : 0.8))
    uniform('lit', lit)
    // glow, shine and clarity are drawn over the whole picture, and the dark corners after them
    const {glow = 0, shine = 0, clarity = 0} = preset, vignette = corners(preset.vignette)
    const sharpen = Number(/^unsharp=5:5:([\d.]+)$/.exec(preset.sharpen || '')?.[1] ?? 0), light = glow || shine || clarity || sharpen
    uniform('vignette', light ? 0 : vignette)
    uniform('vertical', view.vertical ? 1 : 0); uniform('progress', progress)
    gl.uniform1i(view.uniform('mix_'), MOVES[name] ?? MIXES.indexOf(name))
    if (light) (view.light ??= new Light(gl, view.vertical)).begin()
    else gl.viewport(0, 0, view.canvas.width, view.canvas.height)
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4)
    if (light) { view.light.end({glow, shine, clarity, sharpen, vignette}); gl.useProgram(view.program) }
    const unit = name !== 'none' && progress < 0.5 ? 0 : 1, shot = active[unit]  // in a transition, the clip there is more of
    if (shot && held[unit] === shot.id) this.feed(view, shot, feedRows(shot, shown[unit], t, view.vertical, preset.killfeed, preset.others), lit)
  }

  /** The killfeed rows of feedRows(), over what is drawn already. */
  feed(view, shot, rows, lit) {
    const {gl, sheets} = view, picture = rows.length && this.file(shot.feedArt).value
    if (!picture) return
    gl.activeTexture(gl.TEXTURE7)  // Light has those up to 6
    if (sheets.get(shot.feedArt)?.picture !== picture) {
      if (sheets.size > 3) { const [[url, old]] = sheets; gl.deleteTexture(old.texture); sheets.delete(url) }
      const texture = gl.createTexture()
      gl.bindTexture(gl.TEXTURE_2D, texture)
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, picture)
      gl.generateMipmap(gl.TEXTURE_2D); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR)
      sheets.set(shot.feedArt, {picture, texture})
    }
    gl.bindTexture(gl.TEXTURE_2D, sheets.get(shot.feedArt).texture)
    gl.useProgram(view.rows)
    const at = name => gl.getUniformLocation(view.rows, name), [w, h] = view.vertical ? [1080, 1920] : [1920, 1080]
    gl.uniform1i(at('rows'), 7); gl.uniform1f(at('lit'), lit)
    gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA)
    for (const [i, x, y, size, shown] of rows) {
      const {width} = shot.feed[i]
      gl.uniform4f(at('box'), x / w, y / h, width * size / w, 31 * size / h)
      gl.uniform4f(at('part'), 0, i * 124 / picture.height, width / 1024, 124 / picture.height)
      gl.uniform1f(at('shown'), shown)
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4)
    }
    gl.disable(gl.BLEND); gl.useProgram(view.program)
  }
}
