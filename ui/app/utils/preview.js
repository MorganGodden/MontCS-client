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

/** How far down CS2's own killfeed reaches at a second of a clip with big kill messages, which replace it, or 0:
 * feed_bottom() in edit.py. */
export function feedBottom(shot, at) {
  const rows = Math.min((shot?.feed ?? []).filter(([start, end]) => start <= at && at < end).length, 5)
  return rows ? 186 + 34 * rows : 0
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

const FPS = 60, OVERRUN = 0.25  // as in edit.py
const AHEAD = 24  // frames decoded past the one showing, so the next ones are ready in time even at burst speed
const CALLOUT = 1.5  // seconds the big kill messages show after a kill, as in edit.py
const SHOWN = 0.15  // seconds from a kill until its message is in the picture, as in moves.py
const MIXES = ['none', 'fade', 'fadewhite', 'smoothleft', 'smoothup', 'zoomin', 'hblur']
// The transitions of moves.py. The numbers they run on come from frames() there, compose() draws the same as blend().
const MOVES = {gun: 9, dive: 10, flick: 11, portal: 12, scope: 13, burn: 14, radar: 15}
const ART = {gun: s => `/files/preview/${s.id}-gun.png`, portal: s => `/files/preview/${s.id}-outline.png`, burn: s => `/files/preview/${s.id}-flash.png`}
const VERTEX = `attribute vec2 p; varying vec2 uv; void main() { uv = vec2(p.x * .5 + .5, .5 - p.y * .5); gl_Position = vec4(p, 0., 1.); }`
// Each video frame is 960x710: the game picture, then the killfeed rows, then their mask. Beside those, for vertical: the
// part of the game picture long killfeed rows reach into, without them (for_preview() in edit.py).
const FRAGMENT = `precision highp float;
varying vec2 uv;
uniform sampler2D a, b, art;
uniform mat3 a0, a1, b0, b1, m0, m1;  // output to source pixels now and one frame later, and for the art
uniform vec4 v, v1, v2, v3;
uniform vec3 next;  // v.xyz one frame later
uniform vec4 moveA, moveB;   // zoom margin, shift x, shift y, flash
// the big kill messages: how much they show, how much larger than at rest, if the clip has them, and down to where they hide CS2's own
uniform vec4 calloutA, calloutB;
uniform float hasA, hasB, progress, vertical, killfeed, vignette;
uniform int mix_;
uniform vec4 grade;          // contrast, saturation, gamma, tone
uniform float fade;
const float GAME = 1080. / 1420., FEED = 170. / 1420.;

const vec2 SIZE = vec2(1920., 1080.);
${GRADED}
${CORNERED}

vec3 game(sampler2D tex, vec4 call, vec2 at) {
  at.y = clamp(at.y, .001, .999);
  vec3 c = texture2D(tex, vec2(at.x, at.y * GAME)).rgb;
  vec2 p = at * SIZE;
  if (vertical > .5 && p.x > 920. && p.x < 1268. && p.y > 172. && p.y < 400.) {
    vec2 t = p.y < 340. ? p - vec2(920., 172.) : p + vec2(480., -340.);
    t = vec2(t.x / 1920., GAME + t.y / 1420.);
    c = mix(c, texture2D(tex, t).rgb, smoothstep(.4, .6, texture2D(tex, t + vec2(0., FEED)).r));
  }
  float there = min(p.x - 1006., 1670. - p.x) / 24.;
  // hide_feed() in edit.py: on landscape, while the mask has a first row, so a big one lies over it
  if (vertical < .5 && there > 0. && p.y > 176. && p.y < call.w && texture2D(tex, vec2(.5, GAME + FEED + 16. / 1420.)).r > .5) {
    vec3 above = texture2D(tex, vec2(p.x, 352. - p.y) / vec2(1920., 1420.)).rgb, below = texture2D(tex, vec2(p.x, 2. * call.w - p.y) / vec2(1920., 1420.)).rgb;
    c = mix(c, mix(above, below, smoothstep(176., call.w, p.y)), min(there, 1.));
  }
  return c;
}
vec2 spot(vec2 at, vec4 move) {
  vec2 s = vertical > .5 ? vec2(.5 + (at.x - .5) * 608. / 1920., at.y) : at;
  return move.x + s * (1. - 2. * move.x) + move.yz;
}
vec3 finish(sampler2D tex, vec3 c, vec2 at, vec4 call) {
  if (call.x > 0.) {  // the killfeed rows large, below the crosshair or over CS2's own: with_callout() in edit.py
    vec2 screen = vertical > .5 ? vec2(1080., 1920.) : SIZE;
    float s = (vertical > .5 ? 1.8 : 2.) * call.y;
    vec2 f = (at * screen - (vertical > .5 ? vec2(540. - 360. * s, 1150.) : vec2(1670. - 720. * s, 176.))) / s;  // killfeed pixels
    if (vertical < .5 && f.x > 0. && f.x < 720. && f.y > 0. && f.y < 170.) {  // lined up on the right: how far does this row reach?
      float reach = 0., line = GAME + FEED + (floor(f.y / 34.) * 34. + 16.) / 1420.;
      for (int i = 0; i < 9; i++) {
        float further = reach + 180. / exp2(float(i));
        if (texture2D(tex, vec2((960. + further) / 1920., line)).r > .5) reach = further;
      }
      f.x -= 360. - floor(reach + .5);
    }
    if (f.x > 0. && f.x < 720. && f.y > 0. && f.y < 170.) {
      vec2 t = vec2((600. + f.x) / 1920., GAME + f.y / 170. * FEED);
      c = mix(c, texture2D(tex, t).rgb, smoothstep(.4, .6, texture2D(tex, t + vec2(0., FEED)).r) * call.x);
    }
  }
  c = graded(c, grade, fade);
  if (vertical > .5 && killfeed > .5 && call.z < .5) {  // the big messages replace it
    vec2 f = vec2(at.x, (at.y * 1920. - 250.) / 255.);
    if (f.y > 0. && f.y < 1.) {
      vec2 t = vec2((600. + f.x * 720.) / 1920., GAME + f.y * FEED);
      c = mix(c, texture2D(tex, t).rgb, smoothstep(.4, .6, texture2D(tex, t + vec2(0., FEED)).r));
    }
  }
  return c;
}
vec3 clip(sampler2D tex, float has, vec4 move, vec4 call, vec2 at) {
  if (has < .5) return vec3(.09, .13, .17);
  vec2 s = spot(at, move);
  return finish(tex, game(tex, call, s) + move.w, at, call);
}
vec3 A(vec2 at) { return clip(a, hasA, moveA, calloutA, at); }
vec3 B(vec2 at) { return clip(b, hasB, moveB, calloutB, at); }

vec2 through(mat3 m, vec2 p) { vec3 h = m * vec3(p, 1.); return h.xy / h.z; }
vec3 sweep(sampler2D tex, vec4 call, mat3 from, mat3 to, vec2 p) {
  vec3 c = vec3(0.);
  float grain = fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453);  // fine noise instead of stripes
  for (int i = 0; i < 14; i++) {
    float k = (float(i) + grain) / 14. * .8;
    vec2 s = through(from * (1. - k) + to * k, p) / SIZE;
    s = 1. - abs(mod(s, 2.) - 1.);  // mirrored past the edges
    c += game(tex, call, s);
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
  vec2 off = p - SIZE / 2.;
  if (mix_ == 9) {
    float slid = -a0[2][0], soft = max(abs(a1[2][0] - a0[2][0]), 2.);
    float there = v.x > 0. ? smoothstep(0., 1., (p.x - slid) / soft) : smoothstep(0., 1., (1920. + slid - p.x) / soft);
    return mix(mix(sweep(b, calloutB, b0, b1, p), sweep(a, calloutA, a0, a1, p), there), game(a, calloutA, p / SIZE),
      texture2D(art, p / SIZE).r * (1. - v.y));
  }
  if (mix_ <= 11) return progress < .5 ? sweep(a, calloutA, a0, a1, p) : sweep(b, calloutB, b0, b1, p);
  if (mix_ == 12) {
    float edge = (texture2D(art, through(m0, p) / SIZE).r - .5) * 32. * v.x;
    float inside = smoothstep(-1., 1., edge) * v.y, near = min(edge, 0.) / 9.;
    return mix(sweep(a, calloutA, a0, a1, p), sweep(b, calloutB, b0, b1, p), inside)
      + exp(-near * near) * (1. - inside) * (1. - progress) * v.y * vec3(1., .35, .35);
  }
  if (mix_ == 13) return (mix(sweep(a, calloutA, a0, a1, p), sweep(b, calloutB, b0, b1, p), v.y) + v.z) * (1. - smoothstep(v.x - 14., v.x, length(off)));
  if (mix_ == 14) {
    float gone = smoothstep(0., .08, texture2D(art, p / SIZE).r - 1. + 1.1 * progress);
    return mix(sweep(a, calloutA, a0, a0, p), sweep(b, calloutB, b0, b0, p), gone) + (1. - abs(2. * gone - 1.)) * (1. - progress) * vec3(1.3, .8, .3);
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
  if (v3.x < FAR) c = mix(sweep(a, calloutA, a0, a0, p), c, spread(away, v3.x)) + front(away, v3.x);
  if (v3.y > 0.) c = mix(c, sweep(b, calloutB, b0, b0, p), spread(away, v3.y)) + front(away, v3.y);
  return c;
}
void main() {
  vec3 c;
  float p = progress;
  if (mix_ >= 9) {
    vec3 drawn = compose(spot(uv, moveB) * SIZE) + moveB.w;
    c = p < .5 ? finish(a, drawn, uv, calloutA) : finish(b, drawn, uv, calloutB);
  } else if (mix_ == 0) c = B(uv);
  else if (mix_ == 2) c = p < .5 ? mix(A(uv), vec3(1.), smoothstep(0., .4, p)) : mix(vec3(1.), B(uv), smoothstep(.5, 1., p));
  else if (mix_ == 3) c = mix(A(uv), B(uv), smoothstep(0., 1., uv.x + p * 2. - 1.));
  else if (mix_ == 4) c = mix(A(uv), B(uv), smoothstep(0., 1., uv.y + p * 2. - 1.));
  else if (mix_ == 5) c = mix(A(.5 + (uv - .5) * max(1. - p * 2., .02)), B(uv), smoothstep(.5, 1., p));
  else if (mix_ == 6) {
    float spread = .22 * (1. - abs(p * 2. - 1.));
    c = vec3(0.);
    for (int i = 0; i < 12; i++) { vec2 at = vec2(clamp(uv.x + spread * (float(i) / 11. - .5), 0., 1.), uv.y); c += mix(A(at), B(at), p); }
    c /= 12.;
  } else c = mix(A(uv), B(uv), p);
  gl_FragColor = vec4(cornered(clamp(c, 0., 1.), uv, vertical, vignette), 1.);
}`

/** One clip's frames, decoded on demand from its preview file, as the index from the engine describes them. */
class Clip {
  constructor(bytes, index) {
    Object.assign(this, {bytes, frames: index.frames, fps: index.fps, done: new Map(), start: 0, queued: -1})
    // software: resetting NVIDIA's decoder for a jump takes about 270 ms, software decoding about 10
    this.config = {codec: index.codec, description: new Uint8Array(index.description), hardwareAcceleration: 'prefer-software', optimizeForLatency: true}
  }

  /** Frame n if it is decoded, else the nearest decoded one before it, as [n, VideoFrame]; asks for the ones after it. */
  at(n) {
    n = Math.min(Math.max(n, 0), this.frames.length - 1)
    if (this.decoder?.state !== 'configured' || n < this.start || n > this.queued + AHEAD) this.restart(n)
    for (let i = this.queued + 1; i <= Math.min(n + AHEAD, this.frames.length - 1); i++) {
      const [pos, size, key] = this.frames[i]
      this.decoder.decode(new EncodedVideoChunk({type: key ? 'key' : 'delta', timestamp: i, data: this.bytes.subarray(pos, pos + size)}))
      this.queued = i
    }
    let best = null
    for (const [k, frame] of this.done) {
      if (k < n - 2 || k > n + AHEAD + 2) { frame.close(); this.done.delete(k) }  // no longer needed
      else if (k <= n && (!best || k > best[0])) best = [k, frame]
    }
    return best
  }

  /** Decode from the keyframe at or before n: for a jump, and to start. */
  restart(n) {
    if (this.decoder?.state !== 'configured') {
      this.decoder?.state !== 'closed' && this.decoder?.close()
      this.decoder = new VideoDecoder({output: frame => { this.done.get(frame.timestamp)?.close(); this.done.set(frame.timestamp, frame) }, error: () => {}})
    } else this.decoder.reset()
    this.decoder.configure(this.config)
    let key = n
    while (key > 0 && !this.frames[key][2]) key--
    this.start = key; this.queued = key - 1
  }

  close() {
    if (this.decoder && this.decoder.state !== 'closed') this.decoder.close()
    for (const frame of this.done.values()) frame.close()
    this.done.clear()
  }
}

export class Preview {
  /** canvases: {vertical, landscape}, the canvases each format is drawn on, sized 540x960 and 960x540.
   * url turns a path on the engine (/files/...) into an address the page can fetch. */
  constructor(canvases, {onTime, onState, url = path => path, volume = 0.1}) {
    Object.assign(this, {onTime, onState, url, line: null, volume, time: 0, playing: false,
      clips: new Map(), files: new Map(), songUrl: '', playId: 0})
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
    const {gl} = view, program = gl.createProgram()
    for (const [type, code] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
      const shader = gl.createShader(type)
      gl.shaderSource(shader, code); gl.compileShader(shader)
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader))
      gl.attachShader(program, shader)
    }
    gl.bindAttribLocation(program, 0, 'p')
    gl.linkProgram(program); gl.useProgram(program)
    view.program = program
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
    const before = JSON.stringify([this.line?.shots, this.line?.preset.shots, this.songUrl])
    Object.assign(this, {line, ready, songUrl})
    // a clip that is not ready any more is being made again from a new recording: its old picture goes
    for (const id of this.known ?? []) if (!ready.has(id)) {
      this.clips.get(id)?.close(); this.clips.delete(id)
      for (const url of this.files.keys()) if (url.startsWith(`/files/preview/${id}.`) || url.startsWith(`/files/preview/${id}-`)) this.files.delete(url)
    }
    this.known = new Set(ready)
    this.start = line.shots[0].times[0]
    this.end = line.shots.at(-1).times.at(-1)
    this.time = Math.min(this.time, this.end - this.start)
    this.prefetch()
    if (this.playing && before !== JSON.stringify([line.shots, line.preset.shots, songUrl])) this.play()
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
      if (name.endsWith('.mp4')) { this.files.delete(this.clipFiles(id)[2]); this.clips.get(id)?.close(); this.clips.delete(id) }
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
    const urls = [this.songUrl, ...this.line.shots.flatMap((s, k) => [this.art(k), ...this.ready.has(s.id) ? this.clipFiles(s.id) : []].filter(Boolean))]
    const next = async () => { while (urls.length && this.prefetchRun === run) await this.file(urls.shift()).promise.catch(() => {}) }
    await Promise.all([next(), next(), next()])
  }

  // --- Sound

  async play() {
    if (!this.line) return
    this.silence()
    const id = ++this.playId
    this.audio ??= new AudioContext()
    this.onState('loading')
    try {
      await this.audio.resume()
      const now = this.line.shots.findLast(s => s.times[0] <= this.start + this.time) ?? this.line.shots[0]
      // only what is needed to start; gunshots join in when their files arrive
      const [video, , index] = this.clipFiles(now.id)
      await Promise.all([this.file(this.songUrl).promise, ...this.ready.has(now.id) ? [this.file(video).promise, this.file(index).promise] : []])
    } catch (error) {
      if (id === this.playId) { this.playing = false; this.onState('paused') }
      throw error
    }
    if (id !== this.playId) return  // paused or restarted while loading
    if (this.time > this.end - this.start - 0.2) this.time = 0
    const {audio} = this, zero = audio.currentTime + 0.12
    this.gain = audio.createGain(); this.gain.gain.value = this.volume
    const limiter = audio.createDynamicsCompressor()
    Object.assign(limiter.threshold, {value: -3}); limiter.ratio.value = 20; limiter.attack.value = 0.002
    limiter.connect(this.gain).connect(audio.destination)
    this.nodes = []
    const add = (buffer, when, offset, length, level, envelope) => {
      const node = audio.createBufferSource(), gain = audio.createGain()
      node.buffer = buffer; gain.gain.value = level
      if (envelope) {
        gain.gain.setValueAtTime(0, when); gain.gain.linearRampToValueAtTime(level, when + 0.05)
        gain.gain.setValueAtTime(level, when + 0.35); gain.gain.linearRampToValueAtTime(0, when + length)
      }
      node.connect(gain).connect(limiter); node.start(when, offset, length); this.nodes.push(node)
    }
    add(this.file(this.songUrl).value, zero, this.start + this.time, this.end - this.start - this.time, 0.85)
    this.zero = zero - this.time
    const {zero: origin, start} = this, level = this.line.preset.shots
    if (level) for (const s of this.line.shots.filter(s => this.ready.has(s.id))) {
      this.file(this.clipFiles(s.id)[1]).promise.then(sound => {
        if (id !== this.playId) return
        for (let i = 1; i < s.times.length - 1; i++) {
          const from = Math.max(s.source[i] - 0.15, 0), when = origin + s.times[i] - (s.source[i] - from) - start
          if (when > audio.currentTime) add(sound, when, from, 0.75, level, true)
        }
      }).catch(() => {})
    }
    this.playing = true
    this.onState('playing')
  }

  silence() { this.nodes?.forEach(n => { try { n.stop() } catch { /* not started yet */ } }); this.nodes = [] }
  pause() {
    this.playId++; this.silence(); this.playing = false
    this.onState('paused')
  }
  seek(time) {
    this.time = Math.min(Math.max(time, 0), this.end - this.start)
    this.playing ? this.play() : this.onTime(this.time)
  }
  setVolume(volume) { this.volume = volume; if (this.gain) this.gain.gain.value = volume }

  // --- Picture
  /** A clip's frame source, once its file and index are here. */
  clip(id) {
    if (!this.ready.has(id)) return null
    let clip = this.clips.get(id)
    if (!clip) {
      const [bytes, , index] = this.clipFiles(id).map(url => this.file(url).value)
      if (!bytes || !index) return null
      this.clips.set(id, clip = new Clip(bytes, index))
    }
    return clip
  }

  /** The frame of a clip the plan wants at song time t, as [n, VideoFrame], or null while none is decoded yet. last:
   * the moment of the clip at which it stops and stands still. */
  follow(shot, t, last = shot.length) {
    const clip = this.clip(shot.id)
    if (!clip) return null
    const want = Math.min(Math.max(remap(shot, t), 0), last)
    return clip.at(Math.round(want * clip.fps))
  }

  move(shot, t, earlier = []) {
    const {zoom, shake, flash} = this.line.preset
    const kills = [...earlier, ...shot.times.slice(1, -1)].filter(k => t >= k)
    const pulse = rate => kills.reduce((sum, k) => sum + Math.exp(-rate * (t - k)), 0)
    const hit = Math.min(1.3, pulse(6)), n = Math.round((t - shot.times[0]) * FPS)
    return [(1 - 1 / (1 + Math.max(zoom, shake ? 0.02 : 0) * hit)) / 2, shake * hit * Math.sin(n * 2.1) / 1920,
      shake * hit * Math.sin(n * 2.9) / 1080, flash * Math.min(1, pulse(14))]
  }

  frame() {
    if (!this.line || !this.works) return
    if (this.playing) {
      this.time = Math.max(this.audio.currentTime - this.zero, 0)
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
      if (s?.steps && k === i) echo = shots[k - 1].times.slice(1, -1)  // the kill before it still shakes the picture
    }
    const own = from && to.steps, kept = own && line.hold.includes(to.transition[0])
    if (own) echo = from.times.slice(1, -1)
    const active = [from, to], next = shots[shots.indexOf(to) + 1]
    const uniform = (key, ...values) => gl[`uniform${values.length}f`](view.uniform(key), ...values)
    active.forEach((shot, unit) => {
      const still = kept && shot === from, frame = shot && this.follow(shot, t, still ? shot.source.at(-2) + SHOWN : undefined)
      if (frame && uploaded[unit] !== frame[1]) {  // a new frame: upload it, once
        gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, textures[unit])
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, frame[1])
        uploaded[unit] = frame[1]; held[unit] = shot.id; shown[unit] = frame[0] / this.clip(shot.id).fps
      }
      uniform(unit ? 'hasB' : 'hasA', shot && held[unit] === shot.id ? 1 : 0)
      uniform(unit ? 'moveB' : 'moveA', ...(shot ? this.move(shot, t, shot === to ? echo : []) : [0, 0, 0, 0]))
      uniform(unit ? 'calloutB' : 'calloutA', ...callout(shot, t, view.vertical), shot?.emphasis ? 1 : 0, feedBottom(shot, shown[unit]))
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
    if (next) this.follow(next, next.times[0] - next.transition[1] / 2 / FPS)  // its first frames, decoded before they are needed
    for (const [id, clip] of this.clips) if (!active.some(s => s?.id === id) && next?.id !== id) { clip.close(); this.clips.delete(id) }
    const [contrast, saturation, gamma, tone, fade] = preset.color && preset.grade || [1, 1, 1, 0, 0]
    uniform('grade', contrast, saturation, gamma, tone); uniform('fade', fade)
    // glow, shine and clarity are drawn over the whole picture, and the dark corners after them
    const {glow = 0, shine = 0, clarity = 0} = preset, vignette = corners(preset.vignette)
    const sharpen = Number(/^unsharp=5:5:([\d.]+)$/.exec(preset.sharpen || '')?.[1] ?? 0), light = glow || shine || clarity || sharpen
    uniform('vignette', light ? 0 : vignette)
    uniform('killfeed', preset.killfeed ? 1 : 0); uniform('vertical', view.vertical ? 1 : 0); uniform('progress', progress)
    gl.uniform1i(view.uniform('mix_'), MOVES[name] ?? MIXES.indexOf(name))
    if (light) (view.light ??= new Light(gl, view.vertical)).begin()
    else gl.viewport(0, 0, view.canvas.width, view.canvas.height)
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4)
    if (light) { view.light.end({glow, shine, clarity, sharpen, vignette}); gl.useProgram(view.program) }
  }
}
