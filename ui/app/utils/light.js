// Draws a look's picture in WebGL: its colour, and its glow, shine and clarity, as edit.py's grade() and light() and the
// server's look_preset() have ffmpeg do it. The live preview (preview.js) and the preset editor's example (PresetStill) use it.

/** GLSL: a colour as ffmpeg grades it. grade: contrast, saturation, gamma, tone; fade from 0 to 1. ffmpeg works on the
 * codes of the video, where black is 16 and white 235. */
export const GRADED = `
const vec3 LUMA = vec3(.2126, .7152, .0722);
vec3 graded(vec3 c, vec4 grade, float fade) {
  float grey = dot(c, LUMA), code = min((16. + 219. * grey) / 255., 1.);
  float y = (pow(clamp((code - .5) * grade.x + .5, 0., 1.), 1. / grade.z) * 255. - 16.) / 219.;
  c = clamp(y + (c - grey) * grade.y, 0., 1.);
  float l = max(c.r, max(c.g, c.b)) + min(c.r, min(c.g, c.b));  // colorbalance: where it is shadow, and where highlight
  float dark = .7 * clamp((.333 - l) * 4. + .5, 0., 1.), bright = .7 * clamp((l - .667) * 4. + .5, 0., 1.);
  c = clamp(c + grade.w * vec3(.03 * bright, 0., .04 * dark - .03 * bright), 0., 1.);
  return mix(c, vec3(1.), .12 * fade);
}`
/** GLSL: a colour with dark corners, as ffmpeg's vignette makes them: it darkens the codes of the video, so black gets a
 * little darker than black. at: from 0 to 1 across the picture. */
export const CORNERED = `
vec3 cornered(vec3 c, vec2 at, float vertical, float angle) {
  vec2 size = vertical > .5 ? vec2(1080., 1920.) : vec2(1920., 1080.);
  float left = pow(cos(min(length((at - .5) * size) / length(size * .5) * angle, 1.5)), 4.);
  return c * left - (1. - left) * 16. / 219.;
}`
const PLAIN = 'attribute vec2 p; varying vec2 uv; void main() { uv = p * .5 + .5; gl_Position = vec4(p, 0., 1.); }'
const HEAD = 'precision highp float; varying vec2 uv; uniform sampler2D tex;'
// A picture made small: each pixel from four spots. Bright: only what glows, in its own colour.
const SMALL = `${HEAD} uniform vec2 size; uniform float bright;
void main() {
  vec3 sum = vec3(0.);
  for (int i = 0; i < 4; i++) {
    vec3 c = texture2D(tex, uv + (vec2(mod(float(i), 2.), floor(float(i) / 2.)) - .5) * .5 / size).rgb;
    sum += bright > .5 ? c * clamp((dot(c, vec3(.5, .4, .1)) - .75) * 4., 0., 1.) : c;
  }
  gl_FragColor = vec4(sum / 4., 1.);
}`
const BLUR = `${HEAD} uniform vec2 far;  // one sigma
void main() {
  vec3 sum = vec3(0.);
  float all = 0.;
  for (int i = -12; i <= 12; i++) { float k = float(i) / 4., w = exp(-k * k / 2.); sum += texture2D(tex, uv + far * k).rgb * w; all += w; }
  gl_FragColor = vec4(sum / all, 1.);
}`
const LAST = `${HEAD} uniform sampler2D soft, lit; uniform float glow, shine, clarity, sharpen, vignette, vertical;
uniform vec2 pixel;  // one of the video's pixels
${CORNERED}
const vec3 LUMA = vec3(.2126, .7152, .0722);
void main() {  // luma as the codes of the video, from 0 to 1
  vec3 c = texture2D(tex, uv).rgb, g = texture2D(lit, uv).rgb * 2. * glow;
  float y = (16. + 219. * dot(c, LUMA)) / 255., over = y - (16. + 219. * dot(texture2D(soft, uv).rgb, LUMA)) / 255.;
  float now = clamp(y + .8 * clarity * over, 0., 1.);
  now = 1. - (1. - now) * (1. - clamp(5. * shine * over, 0., 1.) * y);
  now = 1. - (1. - now) * (1. - min(dot(g, LUMA) * 219. / 255., 1.));
  if (sharpen > 0.) {  // unsharp=5:5: each pixel away from the mean of the 5×5 around it
    float near = 0.;
    for (int i = 0; i < 25; i++) near += dot(texture2D(tex, uv + (vec2(mod(float(i), 5.), floor(float(i) / 5.)) - 2.) * pixel).rgb, LUMA);
    now += sharpen * (y - (16. + 219. * near / 25.) / 255.);
  }
  c += (now - y) * 255. / 219. + g - dot(g, LUMA);
  gl_FragColor = vec4(cornered(clamp(c, 0., 1.), uv, vertical, vignette), 1.);
}`

function program(gl, vertex, fragment) {
  const made = gl.createProgram()
  for (const [type, code] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
    const shader = gl.createShader(type)
    gl.shaderSource(shader, code); gl.compileShader(shader)
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader))
    gl.attachShader(made, shader)
  }
  gl.bindAttribLocation(made, 0, 'p')  // the same place in each, so one square serves them all
  gl.linkProgram(made)
  return made
}

/** Glow, shine, clarity and dark corners over a whole picture: draw the picture between begin() and end(). It uses the
 * texture units from 3 on, and needs a square from -1 to 1 bound to attribute 0. */
export class Light {
  constructor(gl, vertical) {
    const {width, height} = gl.canvas, [w, h] = [Math.round(width / 4), Math.round(height / 4)]
    Object.assign(this, {gl, vertical, width, height, w, h})
    Object.assign(this, {small: program(gl, PLAIN, SMALL), blur: program(gl, PLAIN, BLUR), last: program(gl, PLAIN, LAST)})
    const target = (unit, width, height) => {
      const texture = gl.createTexture(), buffer = gl.createFramebuffer()
      gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, texture)
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, width, height, 0, gl.RGBA, gl.UNSIGNED_BYTE, null)
      for (const [key, value] of [[gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_MIN_FILTER, gl.LINEAR]]) gl.texParameteri(gl.TEXTURE_2D, key, value)
      gl.bindFramebuffer(gl.FRAMEBUFFER, buffer)
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0)
      return {unit, buffer, width, height}
    }
    this.picture = target(3, width, height)
    this.soft = target(4, w, h); this.lit = target(5, w, h); this.spare = target(6, w, h)
  }

  begin() { const {gl, picture} = this; gl.bindFramebuffer(gl.FRAMEBUFFER, picture.buffer); gl.viewport(0, 0, picture.width, picture.height) }

  pass(used, from, to, values) {
    const {gl} = this, at = name => gl.getUniformLocation(used, name)
    gl.useProgram(used)
    gl.bindFramebuffer(gl.FRAMEBUFFER, to ? to.buffer : null)
    gl.viewport(0, 0, to ? to.width : this.width, to ? to.height : this.height)
    gl.uniform1i(at('tex'), from.unit)
    for (const [name, value] of Object.entries(values)) Array.isArray(value) ? gl.uniform2f(at(name), ...value) : gl.uniform1f(at(name), value)
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4)
  }

  /** look: glow, shine and clarity from 0 to 1, sharpen as unsharp's amount, and vignette, the angle of the dark corners. */
  end({glow, shine, clarity, sharpen = 0, vignette}) {
    const {gl, w, h, picture, soft, lit, spare, small, blur, last, vertical} = this
    for (const [on, to, bright, share] of [[shine || clarity, soft, 0, 1 / 32], [glow, lit, 1, 7 / 480]]) {
      if (!on) continue
      const sigma = share * (vertical ? 1080 / 608 : 1)  // of the picture's width
      this.pass(small, picture, to, {size: [w, h], bright})
      this.pass(blur, to, spare, {far: [sigma, 0]})
      this.pass(blur, spare, to, {far: [0, sigma * w / h]})
    }
    gl.useProgram(last)
    gl.uniform1i(gl.getUniformLocation(last, 'soft'), soft.unit); gl.uniform1i(gl.getUniformLocation(last, 'lit'), lit.unit)
    this.pass(last, picture, null, {glow, shine, clarity, sharpen, vignette, vertical: vertical ? 1 : 0, pixel: vertical ? [1 / 1080, 1 / 1920] : [1 / 1920, 1 / 1080]})
  }
}

/** One still picture in a preset, on a canvas of the picture's size: the moment of a kill, so with its zoom and white
 * flash as they are at their strongest (motion() in edit.py), and all the rest. */
export class Still {
  constructor(canvas, picture) {
    Object.assign(canvas, {width: picture.width, height: picture.height})
    const gl = this.gl = canvas.getContext('webgl', {preserveDrawingBuffer: true})
    if (!gl) throw new Error('No WebGL here')
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer())
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW)
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0)
    this.color = program(gl, PLAIN, `${HEAD} uniform vec4 grade; uniform float fade, zoom, flash; ${GRADED}
      void main() {
        vec3 c = texture2D(tex, zoom + vec2(uv.x, 1. - uv.y) * (1. - 2. * zoom)).rgb + flash * 255. / 219.;
        gl_FragColor = vec4(graded(c, grade, fade), 1.);  // not clipped first: a flash brightens luma, the colour stays
      }`)
    this.light = new Light(gl, false)
    gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, gl.createTexture())
    for (const [key, value] of [[gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_MIN_FILTER, gl.LINEAR]]) gl.texParameteri(gl.TEXTURE_2D, key, value)
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, picture)
  }

  /** look: a preset, as its editor sets it (presets.ts). */
  draw(look) {
    const {gl, color, light} = this
    light.begin()
    gl.useProgram(color)
    gl.uniform1i(gl.getUniformLocation(color, 'tex'), 0)
    gl.uniform4f(gl.getUniformLocation(color, 'grade'), look.contrast, look.saturation, look.gamma, look.tone)
    gl.uniform1f(gl.getUniformLocation(color, 'fade'), look.fade)
    gl.uniform1f(gl.getUniformLocation(color, 'zoom'), (1 - 1 / (1 + look.zoom)) / 2)
    gl.uniform1f(gl.getUniformLocation(color, 'flash'), look.flash)
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4)
    light.end({...look, vignette: look.corners * Math.PI / 4})
  }

  /** Frees the picture's memory at once; browsers allow only a few of these at a time. */
  close() { this.gl.getExtension('WEBGL_lose_context')?.loseContext() }
}
