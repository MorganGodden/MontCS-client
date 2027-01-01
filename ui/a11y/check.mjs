// The axe check (DESIGN.md, The axe check): runs axe-core over the built page (ui/.output/public) in each state, with a
// stand-in engine (engine.py) and a stub of the Tauri bridge, and fails on any violation. "Needs review" results are
// listed for a person to look at; they do not fail it. Exceptions, each with its reason: exceptions.json.
//   npm --prefix ui run a11y          builds the page, then checks it
//   node ui/a11y/check.mjs [shots/]   checks the page as built; with a folder, also saves a picture of each state
// CHROMIUM_PATH: a Chromium to use in place of Playwright's own. FONTS_CSS: see open().
import { spawn } from 'node:child_process'
import { existsSync, readFileSync, mkdirSync } from 'node:fs'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

const require = createRequire(import.meta.url)
const { chromium } = require('playwright')
const here = path.dirname(fileURLToPath(import.meta.url))
const AXE = readFileSync(require.resolve('axe-core/axe.min.js'), 'utf8')
const EXCEPTIONS = JSON.parse(readFileSync(path.join(here, 'exceptions.json'), 'utf8'))
const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice']
const PORT = Number(process.env.PORT || 8765), BASE = `http://127.0.0.1:${PORT}`
const shots = process.argv[2]
if (shots) mkdirSync(shots, { recursive: true })

const engine = spawn(process.env.PYTHON || 'python3', [path.join(here, 'engine.py'), path.join(here, '../.output/public'), String(PORT)], { stdio: 'inherit' })
for (let i = 0; ; i++) {
  try { await fetch(BASE + '/license'); break } catch { if (i > 50) throw new Error('the stand-in engine did not start') }
  await new Promise(r => setTimeout(r, 200))
}
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {})

/** The Tauri bridge, as the shell gives it to the page: the engine's address, settings, and the window's label. */
function bridge({ label, base, update }) {
  const asked = window.asked = []  // what the page told the updater and the shell to do
  window.__TAURI_EVENT_PLUGIN_INTERNALS__ = { unregisterListener() {} }
  window.__TAURI_INTERNALS__ = {
    metadata: { currentWindow: { label }, currentWebview: { windowLabel: label, label } },
    transformCallback() { return Math.floor(Math.random() * 1e9) }, unregisterCallback() {},
    async invoke(cmd, args) {
      if (update && /^plugin:(updater|process)/.test(cmd)) {
        asked.push(cmd.split('|')[1] + (args?.code ?? ''))
        if (cmd.endsWith('|check')) return asked.length > 1 ? { rid: 1, currentVersion: '0.1.0', version: '0.2.0', body: 'Faster exports.', rawJson: {} } : null
        if (cmd.endsWith('|download')) {
          args.onEvent.onmessage({ event: 'Started', data: { contentLength: 759e6 } })
          args.onEvent.onmessage({ event: 'Progress', data: { chunkLength: 319e6 } })
          return new Promise(done => { window.downloaded = () => done(2) })
        }
        return null
      }
      if (cmd === 'engine') return { url: base, token: 'x' }
      if (cmd === 'settings') return { background: true, ask: true, set_up: true, autostart: false }
      if (cmd.startsWith('plugin:updater')) throw new Error('no updater here')
      return null
    },
  }
}

let failed = 0, page

// every example the page can ask for comes with the app
const { EXAMPLES } = await require('jiti').createJiti(import.meta.url, { alias: { '~': path.join(here, '../app') } }).import('../app/utils/examples.ts')
const filesOf = name => name === 'still' ? ['still.jpg', 'still.json', 'still-plain.png', 'still-clans.png']
  : name === 'pair-shots' ? ['pair-shots.webp', 'pair-shots.mp4'] : /^(pair|move)-/.test(name) ? [`${name}.webp`] : [`${name}.mp4`, `${name}.jpg`]
for (const file of EXAMPLES.flatMap(filesOf)) if (!existsSync(path.join(here, '../../examples', file))) { failed++; console.log(`✗ an example is not there: ${file}`) }

const results = []
async function open(scenario, label = 'main', size = { width: 1360, height: 900 }, motion = false, update = false) {
  await fetch(BASE + '/scenario', { method: 'POST', body: JSON.stringify({ name: scenario }) })
  await page?.context().close()
  const context = await browser.newContext({ viewport: size, reducedMotion: motion ? 'no-preference' : 'reduce' })
  page = await context.newPage()
  page.on('pageerror', e => console.log(`  page error (${scenario}): ${e.message}`))
  page.on('response', r => { if (r.url().includes('/files/examples/') && !r.ok()) { failed++; console.log(`✗ an example is not there: ${r.url()}`) } })
  await page.addInitScript(bridge, { label, base: BASE, update })
  if (update) await page.clock.install()
  // FONTS_CSS: a stylesheet with the faces, where the build could not bundle them (a machine that cannot reach
  // fonts.google.com); the look then matches the release, which has them
  if (process.env.FONTS_CSS) await page.addInitScript(href => addEventListener('DOMContentLoaded', () => document.head.append(Object.assign(document.createElement('link'), { rel: 'stylesheet', href }))), process.env.FONTS_CSS)
  await page.goto(BASE + '/')
  await page.waitForSelector(label === 'main' ? 'aside[aria-label="Your video"]' : 'main', { timeout: 20000 })
  await page.waitForTimeout(900)
}
async function check(name) {
  if (shots) await page.screenshot({ path: path.join(shots, `${name.replace(/[^a-z0-9]+/gi, '-')}.png`) })
  if (!(await page.evaluate(() => 'axe' in window))) await page.addScriptTag({ content: AXE })
  const r = await page.evaluate(tags => axe.run(document, { runOnly: { type: 'tag', values: tags } }), TAGS)
  const excepted = (v, n) => EXCEPTIONS.some(x => x.rule === v.id && n.target.join(' ').includes(x.selector))
  const violations = r.violations.map(v => ({ ...v, nodes: v.nodes.filter(n => !excepted(v, n)) })).filter(v => v.nodes.length)
  failed += violations.length
  results.push({ name, violations: violations.length, review: r.incomplete.map(i => `${i.id} (${i.nodes.length})`) })
  console.log(`${violations.length ? '✗' : '✓'} ${name}${violations.length ? '' : `: ${r.passes.length} rules pass`}`)
  for (const v of violations) for (const n of v.nodes.slice(0, 5)) console.log(`    ${v.impact} ${v.id}: ${n.target.join(' ')}\n      ${(n.failureSummary || '').replace(/\s+/g, ' ')}`)
}
const step = async (name, fn) => { await fn(); await page.waitForTimeout(350); await check(name) }

try {
  await open('first-run'); await check('first run')
  await open('matches'); await check('no matches yet')
  // the progress bar (DESIGN.md, Progress): a card over everything while the person has to wait
  const wrong = why => { failed++; console.log(`✗ ${why}`) }
  const card = page => page.getByRole('dialog', { name: 'Recording seven clips.' }), focused = () => page.evaluate(() => document.activeElement?.textContent.trim())
  const become = name => fetch(BASE + '/scenario', { method: 'POST', body: JSON.stringify({ name }) })
  await open('recording'); await check('recording')
  if (await page.getByRole('progressbar').count() !== 1) wrong('there is not one progress bar')
  if (await focused() !== 'Recording seven clips.') wrong(`the card's headline does not have the focus: ${await focused()}`)
  await page.keyboard.press('Escape'); await page.keyboard.press('Enter'); await page.keyboard.press('f')
  await page.waitForTimeout(1300)
  if (!await card(page).isVisible() || await page.getByText('Cancelling').count() || await page.evaluate(() => document.fullscreenElement)) wrong('a key gets past the card')
  for (const n of [1, 2, 3]) { await page.keyboard.press('Tab'); if (!await card(page).evaluate(e => e.contains(document.activeElement))) wrong(`the focus leaves the card after ${n} tabs`) }
  if (await page.getByRole('button', { name: 'Library', exact: true }).count()) wrong('the page behind the card can be reached')
  await step('cancelling a recording', async () => {
    const [sent] = await Promise.all([page.waitForRequest(/\/jobs\//), page.getByRole('button', { name: 'Cancel' }).click()])
    if (!sent.url().includes('/jobs/7/cancel')) wrong('the wrong job is cancelled')
    await page.getByRole('button', { name: 'Cancelling' }).waitFor()
  })
  if (await page.getByRole('button', { name: 'Cancelling' }).isEnabled()) wrong('a job can be cancelled twice')
  await become('ready'); await card(page).waitFor({ state: 'hidden' })
  await page.getByRole('button', { name: 'Library', exact: true }).click()
  await page.getByRole('heading', { name: 'Library' }).waitFor()
  await become('recording'); await card(page).waitFor(); await become('ready'); await card(page).waitFor({ state: 'hidden' })
  if (!await page.getByRole('heading', { name: 'Library' }).isVisible()) wrong('the page that was open is gone after a job')
  await open('fetching'); await check('getting matches')
  await open('exporting'); await check('exporting')
  await open('recording', 'main', { width: 720, height: 560 }); await check('recording, in the smallest window')
  // and a slim bar on every page while they can go on
  const bar = page => page.getByRole('region', { name: 'What MontCS is doing' })
  await open('song'); await check('adding a song')
  await step('adding a song: the library', () => page.getByRole('button', { name: 'Library', exact: true }).click())
  if (!await bar(page).isVisible()) wrong('the library has no progress bar')
  await step('adding a song: the presets', () => page.getByRole('button', { name: 'Presets', exact: true }).click())
  if (!await bar(page).isVisible()) wrong('the presets have no progress bar')
  await step('adding a song: the Settings slideover', () => page.getByRole('button', { name: /^Settings/ }).first().click())
  await page.getByRole('combobox').first().click(); await page.getByRole('option').last().click(); await page.waitForTimeout(400)
  if (!await page.getByRole('dialog', { name: 'Settings' }).isVisible()) wrong('picking from a list closes Settings')
  const panel = page.getByRole('dialog', { name: 'Settings' }), [low, high] = await Promise.all([panel.boundingBox(), bar(page).boundingBox()])
  if (low.y + low.height > high.y + 0.5) wrong('Settings covers the progress bar')
  if (await page.getByRole('button', { name: 'Library', exact: true }).evaluate(b => { const before = document.activeElement; b.focus(); const got = document.activeElement === b; before.focus(); return got })) wrong('the page behind Settings can be reached')
  await bar(page).getByText('Finding the beat').click(); await page.waitForTimeout(400)
  if (!await panel.isVisible()) wrong('a click on the progress bar closes Settings')
  await Promise.all([page.waitForRequest(/\/jobs\/7\/cancel/), page.getByRole('button', { name: 'Cancel: Adding your song' }).click()])
  await bar(page).waitFor({ state: 'hidden' })
  if (!await panel.isVisible()) wrong('Cancel in the progress bar closes Settings')
  await page.mouse.click(300, 400); await panel.waitFor({ state: 'hidden' })  // the shade
  await page.getByRole('button', { name: /^Settings/ }).first().click(); await panel.waitFor()
  await become('recording'); await card(page).waitFor(); await panel.waitFor({ state: 'hidden' })
  await open('song', 'main', { width: 720, height: 560 }); await check('adding a song, in the smallest window')
  await open('first-song'); await check('adding the first song')
  await open('preparing'); await check('preparing the preview')
  if (await page.getByRole('button', { name: /^Cancel/ }).count()) wrong('what MontCS does by itself can be cancelled')
  await open('waiting'); await check('a recording that waits for a song')
  await page.getByRole('status').getByText('It starts after this: adding your song').waitFor()
  await open('short'); await check('not enough clips')
  await open('steam'); await check('Steam is missing')
  await open('folders'); await check('a folder is missing')
  await step('the Settings slideover: a folder is missing', () => page.getByRole('button', { name: 'Open Settings' }).click())
  await page.getByRole('button', { name: 'Change the folder for clips' }).scrollIntoViewIfNeeded()
  if (shots) await page.screenshot({ path: path.join(shots, 'folders.png') })
  await open('ready'); await check('ready')
  // WebKitGTK refuses full screen asked for a second time on the way in; the preview then covered the whole window for good
  await page.evaluate(() => { let asked = 0; window.was = Element.prototype.requestFullscreen; Element.prototype.requestFullscreen = async () => { if (asked++) throw new TypeError('refused') } })
  await page.getByRole('button', { name: /preview full screen/ }).first().evaluate(b => { b.click(); b.click() }); await page.waitForTimeout(200)
  if (await page.locator('body > .fixed.inset-0').count()) wrong('a double-click on the full-screen button covers the window')
  await page.evaluate(() => { Element.prototype.requestFullscreen = window.was })
  // a change that takes a while to work in, and an export that takes a while to start
  const slow = (path, ms) => page.route(`**${path}*`, async (route) => { await new Promise(r => setTimeout(r, ms)); await route.continue().catch(() => {}) })
  const film = page.getByRole('button', { name: 'Export video' })
  await slow('/draft', 1500)
  await page.locator('aside p button[aria-expanded]').first().click(); await page.getByRole('radio').last().click()
  await page.getByText('Updating', { exact: true }).waitFor({ timeout: 1200 })
  if (await film.isEnabled()) wrong('a video can be exported while a change is worked in')
  await check('updating')
  await page.getByText(/^Ready to export/).waitFor({ timeout: 4000 })
  if (!await film.isEnabled()) wrong('a video cannot be exported after a change')
  await page.unroute('**/draft*'); await slow('/export', 1500)
  let exports = 0; page.on('request', r => { if (r.url().includes('/export')) exports++ })
  await film.dblclick(); await page.getByRole('dialog', { name: 'Making your video.' }).waitFor({ timeout: 1000 })
  await page.getByRole('dialog', { name: 'Making your video.' }).waitFor({ state: 'hidden', timeout: 5000 })
  if (exports !== 1) wrong(`a double click exports ${exports} times`)
  await page.unroute('**/export*'); await open('ready')
  const words = page.locator('aside p button[aria-expanded]')
  for (let i = 0; i < await words.count(); i++) {
    const label = await words.nth(i).getAttribute('aria-label')
    await step(`ready, the choices of "${label.replace(/: [^:]*\. Change it$/, '')}" open`, () => words.nth(i).click())
    await page.keyboard.press('Escape')
  }
  await step('a clip\'s sentence', () => page.locator('[role=option]').nth(3).click())
  const clipWords = page.locator('aside p button[aria-expanded]')
  for (let i = 0; i < await clipWords.count(); i++) {
    const label = await clipWords.nth(i).getAttribute('aria-label')
    await step(`a clip, the choices of "${label.replace(/: [^:]*\. Change it$/, '')}" open`, () => clipWords.nth(i).click())
    await page.keyboard.press('Escape')
  }
  await step('a seam: the next clip\'s way in', () => page.locator('button[aria-label^="Transition into"]').nth(1).click())
  await page.getByRole('button', { name: 'Back to the whole video' }).click()
  await step('View, with safe zones on', async () => {
    await page.getByRole('button', { name: 'View', exact: true }).click()
    await page.getByRole('menuitemcheckbox', { name: 'TikTok' }).click()
    await page.getByRole('button', { name: 'View', exact: true }).click()
  })
  await page.keyboard.press('Escape')
  await step('the key', () => page.getByRole('button', { name: 'Key' }).click())
  await page.keyboard.press('Escape')
  await step('the Settings slideover', () => page.getByRole('button', { name: /^Settings/ }).first().click())
  const tick = name => page.getByRole('checkbox', { name }), sets = () => page.evaluate(() => localStorage.getItem('formats'))
  if (await tick(/^Vertical/).isEnabled()) { failed++; console.log('✗ the last format can be switched off') }
  await step('the Settings slideover: both formats', () => tick(/^Landscape/).check())
  if (await sets() !== '["vertical","landscape"]') { failed++; console.log('✗ the formats picked are not kept') }
  await tick(/^Landscape/).uncheck()
  await page.keyboard.press('Escape'); await page.waitForTimeout(300)
  const settings = page.getByRole('region', { name: 'Settings' })
  await step('the presets: one of MontCS\'s', () => page.getByRole('button', { name: 'Presets', exact: true }).click())
  if (await settings.getByRole('slider', { name: 'Zoom', exact: true }).isEnabled()) { failed++; console.log('✗ one of MontCS\'s own presets can be changed') }
  await step('the presets: one of your own', () => page.getByRole('button', { name: 'New preset' }).click())
  await step('the presets: zoom on headshots', () => settings.getByRole('slider', { name: 'HS: Zoom on headshots' }).fill('2'))
  if (await settings.locator('#preset-zoom_headshot').getAttribute('aria-valuetext') !== '×2.0' || await settings.locator('#preset-zoom').inputValue() !== '18') { failed++; console.log('✗ a branch does not change on its own') }
  await step('the presets: glow', () => settings.getByRole('slider', { name: 'Glow' }).fill('60'))
  // what moves shows in a small popover over what is pointed at; what a picture can show (zoom) is on the still instead
  await settings.locator('label[for="preset-zoom"]').hover(); await page.waitForTimeout(600)
  if (await page.getByRole('region', { name: 'Example of Zoom' }).count()) { failed++; console.log('✗ zoom, which the still shows, has a popover') }
  await step('the presets: a loop in a popover', () => settings.getByLabel('Speed').hover())
  const pops = page.getByRole('region', { name: 'Example of Speed' }), select = await settings.getByLabel('Speed').boundingBox(), pop = await pops.boundingBox()
  if (!pop || pop.width > 300 || pop.y + pop.height > select.y + 2 || Math.abs(pop.x + pop.width / 2 - (select.x + select.width / 2)) > 4) { failed++; console.log('✗ the popover is not small and over the control pointed at', pop, select) }
  await page.mouse.move(5, 5); await pops.waitFor({ state: 'hidden' })
  await settings.getByRole('slider', { name: 'Shake', exact: true }).focus()
  await page.getByRole('region', { name: 'Example of Shake' }).waitFor()
  await settings.getByRole('slider', { name: 'Glow' }).focus()
  await page.getByRole('region', { name: 'Example of Shake' }).waitFor({ state: 'hidden' })
  const shown = page.locator('figure'), flip = shown.getByRole('button', { name: 'Show before' }), drawing = () => shown.locator('canvas').first().evaluate(c => c.toDataURL())
  const after = await drawing()
  await step('the presets: the example before', () => flip.click())
  if (await flip.getAttribute('aria-pressed') !== 'true' || !(await shown.getByText('BEFORE').isVisible())) { failed++; console.log('✗ a click on the example does not show the before') }
  if (await drawing() === after) { failed++; console.log('✗ the example looks the same before') }
  await flip.click()
  if (await flip.getAttribute('aria-pressed') !== 'false') { failed++; console.log('✗ another click does not bring the after back') }
  await flip.click(); await page.mouse.move(5, 5)
  if (await flip.getAttribute('aria-pressed') !== 'false' || await drawing() !== after) { failed++; console.log('✗ leaving the example does not bring the after back') }
  await step('the presets: a transition from clips left out', () => settings.getByRole('button', { name: 'Map flight' }).click())
  await settings.getByLabel('Speed').selectOption('none')
  await settings.getByText('With no speed changes, only Map flight can be used.').waitFor()
  await step('the presets: no speed changes', () => settings.getByRole('button', { name: 'Map flight' }).scrollIntoViewIfNeeded())
  await step('the presets: the killfeed on vertical', () => settings.getByRole('radiogroup', { name: 'On vertical' }).getByRole('radio', { name: 'Off', exact: true }).check())
  await step('the presets: no clan tags', () => settings.getByRole('radiogroup', { name: 'Clan tags' }).getByRole('radio', { name: 'Off', exact: true }).check())
  await settings.getByRole('radiogroup', { name: 'Others’ kills' }).getByRole('radio', { name: 'Off', exact: true }).check()
  const name = page.getByLabel('Name of this preset')
  await step('the presets: a name MontCS keeps', async () => { await name.fill('velocity'); await name.press('Enter') })
  await name.fill('')  // what is typed stays as typed, also while it cannot be kept
  if (await name.inputValue() !== '') throw new Error('the name came back while it was being changed')
  await name.pressSequentially('Night'); await name.press('Enter')
  await page.getByRole('navigation', { name: 'Your presets' }).getByRole('button', { name: /^Night/ }).waitFor()
  await step('the presets: adding a shared one', () => page.getByRole('button', { name: 'Add a shared preset' }).click())
  await step('the presets: a shared one that cannot be read', async () => {
    await page.getByLabel('Paste the preset someone shared with you').fill('{"not": "a preset"}')
    await page.getByRole('button', { name: 'Add preset' }).click()
  })
  await page.getByRole('button', { name: 'Cancel' }).click()
  const [drawn] = await Promise.all([page.waitForRequest(/\/draft/), page.getByRole('button', { name: 'Use in this video' }).click()])
  const asked = drawn.postDataJSON()
  if (asked.formats.join() !== 'vertical' || asked.look?.name !== 'Night' || asked.look.moves.includes('radar') || asked.look.killfeed || asked.look.others || asked.look.clans || asked.look.glow !== 0.6) { failed++; console.log('✗ the video is not asked for with the preset picked') }
  await step('the preset word\'s choices, with a preset of your own', async () => {
    await page.getByRole('button', { name: 'Back to your video' }).click()
    await page.locator('aside p button[aria-label*="the preset"]').click()
  })
  await page.getByRole('radio', { name: /^Velocity/ }).click()  // closes the choices
  await page.keyboard.press('Escape')
  page.once('dialog', d => d.accept())
  const [old] = await Promise.all([page.waitForRequest(/\/again/), page.getByRole('button', { name: 'Record them again' }).click()])
  if (JSON.stringify(old.postDataJSON()) !== '{"ids":["c1","c3"]}') { failed++; console.log('✗ the timeline does not record its clips with other game settings again') }
  const library = () => page.getByRole('button', { name: 'Library', exact: true }).click()
  const shelf = name => page.getByRole('tab', { name: new RegExp(`^${name}`) }).click()
  const group = async (name) => { await page.getByRole('combobox', { name: /^Which clips/ }).click(); await page.getByRole('option', { name: new RegExp(`^${name}`) }).click() }
  const about = page => page.locator('aside[aria-label^="About"]')
  await step('the library: exports', library)
  await step('the library: an export from before its details were kept', () => page.getByRole('button', { name: /^8 Dec|^Dec 8/ }).click())
  await step('the library: clips', () => shelf('Clips'))
  await step('the library: a clip excluded by you', () => group('Excluded by you'))
  await about(page).getByRole('button', { name: 'Use this clip again' }).waitFor()
  await step('the library: a clip excluded by settings', () => group('Excluded by settings'))
  await about(page).getByRole('button', { name: 'Change the clips to capture' }).waitFor()
  await step('the library: the published clips', () => group('Published'))
  await group('Usable clips')
  await step('the library: a clip recorded with other game settings', () => page.getByRole('button', { name: /Older recording/ }).first().click())
  page.once('dialog', d => d.accept())
  const [again] = await Promise.all([page.waitForRequest(/\/again/), about(page).getByRole('button', { name: 'Record it again' }).click()])
  if (JSON.stringify(again.postDataJSON()) !== '{"ids":["c1"]}') { failed++; console.log('✗ the library does not record the clip picked again') }
  await step('the library: the clips to capture', () => page.getByRole('button', { name: 'Clips to capture', exact: true }).click())
  const [kept] = await Promise.all([page.waitForRequest(/\/capture/), page.getByRole('checkbox', { name: /^3k/ }).uncheck()])
  if (kept.postDataJSON()['3k'] !== 'off') { failed++; console.log('✗ the library does not keep the clips to capture') }
  await page.keyboard.press('Escape'); await page.waitForTimeout(300)
  await step('the library: clips, filtered', async () => {
    await page.getByRole('combobox', { name: /^Weapon/ }).click(); await page.getByRole('option', { name: 'AK-47' }).click()
  })
  await step('the library: clips, filtered to none', () => page.getByRole('searchbox', { name: 'Filter clips' }).fill('nothing like this'))
  await page.getByRole('button', { name: 'Clear filters' }).click()
  await step('the library: a clip that cannot be played', () => page.getByRole('button', { name: 'Watch this clip' }).click())
  await step('the library: a recording that cannot be read', () => page.getByRole('main').getByRole('button', { name: /^3 kills, M4A1-S/ }).click())
  await group('Excluded by you')
  await step('the library: a clip that is not recorded', () => page.getByRole('main').getByRole('button', { name: /^Not recorded yet/ }).click())
  await step('the library: the match of a clip, by its link', () => about(page).getByRole('button', { name: /^Dust2/ }).click())
  if (await page.evaluate(() => document.activeElement?.id) !== 'picked') { failed++; console.log('✗ a link in the library does not move the focus to what it opens') }
  await step('the library: songs', () => shelf('Songs'))
  await page.getByRole('button', { name: 'Back to your video' }).click()
  await open('matches'); await step('the library, empty', library)
  await step('the library: clips, with none', () => shelf('Clips'))
  if (await page.getByRole('combobox', { name: /^Which clips/ }).count()) { failed++; console.log('✗ the menu of which clips shows without any') }
  await step('the library: matches, with none', () => shelf('Matches'))
  await open('ready')
  await step('a clip that is never used', async () => {
    await page.locator('[role=option]').nth(3).click()
    const [sent] = await Promise.all([page.waitForRequest(/\/never/), page.getByRole('button', { name: 'Never use clip' }).click()])
    if (!sent.url().includes('/clips/c3/never') || sent.postDataJSON().never !== true) { failed++; console.log('✗ the wrong clip is never used') }
  })
  await open('unrecorded'); await check('clips that are not recorded yet')
  await step('a clip whose gun cam is not recorded yet', () => page.locator('[role=option]').first().click())
  await open('bookends'); await check('an intro and an outro')
  await step('the sentence of the intro', () => page.locator('[role=option]').first().click())
  await step('the sentence of the outro', () => page.locator('[role=option]').last().click())
  await open('failed'); await check('a clip that cannot be shown')
  await step('the sentence of a clip that cannot be shown', () => page.locator('[role=option]').first().click())
  await open('ready', 'main', { width: 720, height: 560 }); await check('ready, in the smallest window')
  await step('a seam, in the smallest window', () => page.locator('button[aria-label^="Transition into"]').nth(1).click())
  await step('the library, in the smallest window', library)
  await step('the library: clips, in the smallest window', async () => { await shelf('Clips'); await group('Excluded by settings') })
  await step('the presets, in the smallest window', async () => {
    await page.getByRole('button', { name: 'Presets', exact: true }).click(); await page.getByRole('button', { name: 'New preset' }).click()
    await page.getByRole('slider', { name: 'Shine' }).fill('50')
  })
  await open('first-run', 'main', { width: 720, height: 560 }); await check('first run, in the smallest window')
  await open('signed-out', 'sign-in', { width: 480, height: 520 }); await check('the sign-in window')
  await step('the sign-in window, with an error', async () => {
    await page.getByLabel('License key').fill('MONTCS-WRONG')
    await page.evaluate(() => { document.getElementById('sign-in-error').textContent = 'That key is not one MontCS knows. Check it and try again.' })
  })
  await open('ready', 'prompt', { width: 460, height: 312 }); await check('the prompt window')
  await open('ready', 'setup', { width: 960, height: 640 }); await check('the setup window: the preset')
  const next = () => page.getByRole('button', { name: /^Next: / }).click()
  await step('the setup window: your own preset', () => page.getByRole('radio', { name: /^Your own/ }).click())
  await step('the setup window: your own preset, a setting picked', () => page.getByRole('slider', { name: 'Zoom', exact: true }).focus())
  await step('the setup window: your own preset, with glow', () => page.getByRole('slider', { name: 'Glow' }).fill('40'))
  await step('the setup window: your own preset, a name MontCS keeps', () => page.getByLabel('Name', { exact: true }).fill('Cinematic'))
  await page.getByLabel('Name', { exact: true }).fill('My own')
  await step('the setup window: the speed of your own preset', next)
  await page.getByRole('button', { name: 'Back', exact: true }).click()
  await page.getByRole('button', { name: /^Back to MontCS/ }).click()
  await step('the setup window: the preset picked', () => page.getByRole('radio', { name: /^Velocity/ }).check())
  await step('the setup window: speed', next)
  await step('the setup window: speed, another picked', () => page.getByRole('radio', { name: /^Rush/ }).check())
  await step('the setup window: effects', next)
  await step('the setup window: effects, one more', () => page.getByRole('checkbox', { name: 'Glow' }).check())
  await step('the setup window: transitions', next)
  await page.getByRole('checkbox', { name: 'Muzzle burn' }).uncheck()
  await step('the setup window: gun cam', next)
  await step('the setup window: game', next)
  await step('the setup window: game, others picked', async () => {
    for (const name of [/^Max/, /^Hidden/, /^Strong/]) await page.getByRole('radio', { name }).check()
  })
  await step('the setup window: clips', next)
  await step('the setup window: clips, none picked', async () => {
    for (const box of await page.getByRole('checkbox').all()) await box.uncheck()
  })
  if (await page.getByRole('button', { name: /^Next: / }).isEnabled()) { failed++; console.log('✗ the setup window goes on with no kind of clip picked') }
  await step('the setup window: clips, one for headshots only', async () => {
    await page.getByRole('checkbox', { name: /^2k/ }).check(); await page.getByRole('switch').first().click()
  })
  await step('the setup window: finish', next)
  await page.getByRole('button', { name: /^one of six kinds: the clips/ }).waitFor()
  await page.getByRole('button', { name: /^max graphics: how CS2 looks/ }).waitFor()
  await step('the setup window: finish, no format picked', () => page.getByRole('checkbox', { name: /^Vertical/ }).uncheck())
  if (await page.getByRole('button', { name: 'Open MontCS' }).isEnabled()) { failed++; console.log('✗ the setup window finishes with no format picked') }
  await page.getByRole('checkbox', { name: /^Landscape/ }).check()
  const [sent, game, put] = await Promise.all([page.waitForRequest(/\/capture/), page.waitForRequest(/\/game/), page.waitForRequest(r => r.method() === 'PUT' && r.url().includes('/looks')), page.getByRole('button', { name: 'Open MontCS' }).click()])
  if (JSON.stringify(game.postDataJSON()) !== JSON.stringify({ graphics: 'max', gun: 'hidden', dof: 'strong' })) { failed++; console.log('✗ the game settings picked are not the ones sent') }
  if (JSON.stringify(sent.postDataJSON()) !== JSON.stringify({ '2k': 'headshots', '3k': 'off', '4k': 'off', '5k': 'off', smoke: 'off', wallbang: 'off' })) { failed++; console.log('✗ the clips picked are not the ones sent') }
  // the steps changed Velocity, so it was kept as a preset of one's own, with all of it, and as the default
  const { looks, default: first } = put.postDataJSON(), made = looks[first]
  if (made?.name !== 'My preset' || made.speed !== 'rush' || made.glow !== 0.5 || made.moves.includes('burn') || !made.moves.includes('portal') || made.scope !== true || made.zoom !== 0.09) { failed++; console.log('✗ the preset made in the setup window is not the one kept', made) }
  await page.waitForFunction(() => localStorage.getItem('formats') === '["landscape"]')
  // what it kept beside the presets before they had everything goes into them
  await open('ready')
  await page.evaluate(() => localStorage.setItem('look', JSON.stringify({ timing: 'glide', off: ['vignette', 'gun'], formats: ['vertical', 'landscape'] })))
  const [moved] = await Promise.all([page.waitForRequest(r => r.method() === 'PUT' && r.url().includes('/looks') && r.postData().includes('glide')), page.reload()])
  const was = moved.postDataJSON(), now = was.looks[was.default]
  if (now?.speed !== 'glide' || now.corners !== 0 || now.moves.includes('gun') || now.zoom !== 0.09) { failed++; console.log('✗ the defaults from before are not in the preset', now) }
  await page.waitForFunction(() => localStorage.getItem('look') === null && localStorage.getItem('formats') === '["vertical","landscape"]')
  await open('ready', 'setup', { width: 760, height: 540 }); await check('the setup window, in its smallest size')
  await step('the setup window: speed, in its smallest size', next)
  await step('the setup window: effects, in its smallest size', next)
  for (let i = 0; i < 2; i++) await next()
  await step('the setup window: game, in its smallest size', next)
  await step('the setup window: clips, in its smallest size', next)
  await step('the setup window: finish, in its smallest size', next)
  // an update that came out while MontCS was open, and a job that started while it was downloading
  await open('ready', 'main', undefined, false, true)
  const install = () => page.getByRole('button', { name: 'Install and restart' }), told = async () => (await page.evaluate(() => window.asked)).join()
  if (await install().count()) { failed++; console.log('✗ an update is offered before there is one') }
  await step('an update is ready', async () => { await page.clock.fastForward('01:00:00'); await install().waitFor() })
  await step('an update is downloading', () => install().click())
  if (await page.getByRole('progressbar', { name: 'Downloading MontCS 0.2.0' }).getAttribute('aria-valuenow') !== '42') { failed++; console.log('✗ the download does not show how far it is') }
  await become('song')
  await step('an update that waits for a job', async () => { await page.evaluate(() => window.downloaded()); await page.getByText('Install it when the current job is done.').first().waitFor() })
  if (await told() !== 'check,check,check,download') { failed++; console.log('✗ an update does not wait for the job', await told()) }
  await fetch(BASE + '/scenario', { method: 'POST', body: JSON.stringify({ name: 'ready' }) })
  await install().click(); await page.waitForTimeout(500)
  if (await told() !== 'check,check,check,download,install,exit100') { failed++; console.log('✗ an update is not installed after the job, or downloaded twice', await told()) }
  await open('ready', 'main', { width: 720, height: 560 }, false, true)
  await page.clock.fastForward('01:00:00'); await install().click()
  await step('an update is downloading, in the smallest window', () => page.getByRole('progressbar', { name: 'Downloading MontCS 0.2.0' }).waitFor())
  await page.getByRole('button', { name: 'Cancel: Downloading MontCS 0.2.0' }).click(); await page.waitForTimeout(500)
  await page.evaluate(() => window.downloaded()); await install().waitFor()
  if (await told() !== 'check,check,check,download') { failed++; console.log('✗ an update restarts MontCS after it was cancelled', await told()) }
  // with motion, the signature is the WebGL sticker (where the browser has WebGL2; otherwise the SVG again)
  await open('ready', 'main', undefined, true)
  await page.locator('header canvas').waitFor({ state: 'visible', timeout: 5000 }).catch(() => console.log('    (no WebGL2 here: the SVG signature)'))
  await check('ready, with motion: the WebGL signature')
} finally {
  await browser.close()
  engine.kill()
}
const review = results.filter(r => r.review.length)
if (review.length) console.log('\nFor a person to look at (axe could not decide):\n' + review.map(r => `  ${r.name}: ${r.review.join(', ')}`).join('\n'))
console.log(failed ? `\n${failed} violations.` : `\nNo violations in ${results.length} states.`)
process.exit(failed ? 1 : 0)
