// The axe check (DESIGN.md, The axe check): runs axe-core over the built page (ui/.output/public) in each state, with a
// stand-in engine (engine.py) and a stub of the Tauri bridge, and fails on any violation. "Needs review" results are
// listed for a person to look at; they do not fail it. Exceptions, each with its reason: exceptions.json.
//   npm --prefix ui run a11y          builds the page, then checks it
//   node ui/a11y/check.mjs [shots/]   checks the page as built; with a folder, also saves a picture of each state
// CHROMIUM_PATH: a Chromium to use in place of Playwright's own. FONTS_CSS: see open().
import { spawn } from 'node:child_process'
import { readFileSync, mkdirSync } from 'node:fs'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

const require = createRequire(import.meta.url)
const { chromium } = require('playwright')
const here = path.dirname(fileURLToPath(import.meta.url))
const AXE = readFileSync(require.resolve('axe-core/axe.min.js'), 'utf8')
const EXCEPTIONS = JSON.parse(readFileSync(path.join(here, 'exceptions.json'), 'utf8'))
const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice']
const PORT = 8765, BASE = `http://127.0.0.1:${PORT}`
const shots = process.argv[2]
if (shots) mkdirSync(shots, { recursive: true })

const engine = spawn(process.env.PYTHON || 'python3', [path.join(here, 'engine.py'), path.join(here, '../.output/public'), String(PORT)], { stdio: 'inherit' })
for (let i = 0; ; i++) {
  try { await fetch(BASE + '/license'); break } catch { if (i > 50) throw new Error('the stand-in engine did not start') }
  await new Promise(r => setTimeout(r, 200))
}
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {})

/** The Tauri bridge, as the shell gives it to the page: the engine's address, settings, and the window's label. */
function bridge({ label, base }) {
  window.__TAURI_EVENT_PLUGIN_INTERNALS__ = { unregisterListener() {} }
  window.__TAURI_INTERNALS__ = {
    metadata: { currentWindow: { label }, currentWebview: { windowLabel: label, label } },
    transformCallback() { return Math.floor(Math.random() * 1e9) }, unregisterCallback() {},
    async invoke(cmd) {
      if (cmd === 'engine') return { url: base, token: 'x' }
      if (cmd === 'settings') return { background: true, ask: true, set_up: true, autostart: false }
      if (cmd.startsWith('plugin:updater')) throw new Error('no updater here')
      return null
    },
  }
}

let failed = 0, page
const results = []
async function open(scenario, label = 'main', size = { width: 1360, height: 900 }, motion = false) {
  await fetch(BASE + '/scenario', { method: 'POST', body: JSON.stringify({ name: scenario }) })
  await page?.context().close()
  const context = await browser.newContext({ viewport: size, reducedMotion: motion ? 'no-preference' : 'reduce' })
  page = await context.newPage()
  page.on('pageerror', e => console.log(`  page error (${scenario}): ${e.message}`))
  await page.addInitScript(bridge, { label, base: BASE })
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
  await open('recording'); await check('recording')
  await open('short'); await check('not enough clips')
  await open('ready'); await check('ready')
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
  for (const name of ['Looks', 'Settings']) {
    await step(`the ${name} slideover`, () => page.getByRole('button', { name: new RegExp(`^${name}`) }).first().click())
    if (name === 'Looks') {
      await step('the Looks slideover, editing a look of your own', () => page.getByRole('button', { name: 'New look' }).click())
      await step('the Looks slideover, a setting of the look picked', () => page.getByRole('slider', { name: 'Zoom' }).focus())
      await step('the Looks slideover, a name MontCS keeps', async () => {
        await page.getByLabel('Name of this look').fill('velocity'); await page.getByLabel('Name of this look').press('Enter')
      })
      const name = page.getByLabel('Name of this look')
      await name.fill('')  // what is typed stays as typed, also while it cannot be kept
      if (await name.inputValue() !== '') throw new Error('the name came back while it was being changed')
      await name.pressSequentially('Night'); await name.press('Enter')
      await step('the Looks slideover, with a look of your own', () => page.getByRole('button', { name: 'Done' }).click())
      await page.getByRole('heading', { name: 'Night', exact: true }).waitFor({ timeout: 3000 })
      await step('the Looks slideover, adding a look someone shared', () => page.getByRole('button', { name: 'Add a look someone shared' }).click())
      await step('the Looks slideover, a shared look that cannot be read', async () => {
        await page.getByLabel('Paste the look someone shared with you').fill('{"not": "a look"}')
        await page.getByRole('button', { name: 'Add look' }).click()
      })
      await step('the look word\'s choices, with a look of your own', async () => {
        await page.keyboard.press('Escape'); await page.waitForTimeout(300)
        await page.locator('aside p button[aria-label*="the look"]').click()
      })
      await page.keyboard.press('Escape')
      continue
    }
    await page.keyboard.press('Escape'); await page.waitForTimeout(300)
  }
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
  await about(page).getByRole('button', { name: 'Use this clip again' }).waitFor({ timeout: 3000 })
  await step('the library: a clip excluded by settings', () => group('Excluded by settings'))
  await about(page).getByRole('button', { name: 'Change the clips to capture' }).waitFor({ timeout: 3000 })
  await step('the library: the published clips', () => group('Published'))
  await group('Usable clips')
  await step('the library: a clip recorded with other game settings', () => page.getByRole('button', { name: /Other game settings/ }).first().click())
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
  await open('failed'); await check('a clip that cannot be shown')
  await step('the sentence of a clip that cannot be shown', () => page.locator('[role=option]').first().click())
  await open('ready', 'main', { width: 720, height: 560 }); await check('ready, in the smallest window')
  await step('a seam, in the smallest window', () => page.locator('button[aria-label^="Transition into"]').nth(1).click())
  await step('the library, in the smallest window', library)
  await step('the library: clips, in the smallest window', async () => { await shelf('Clips'); await group('Excluded by settings') })
  await open('first-run', 'main', { width: 720, height: 560 }); await check('first run, in the smallest window')
  await open('signed-out', 'sign-in', { width: 480, height: 470 }); await check('the sign-in window')
  await step('the sign-in window, with an error', async () => {
    await page.getByLabel('License key').fill('MONTCS-WRONG')
    await page.evaluate(() => { document.getElementById('sign-in-error').textContent = 'That key is not one MontCS knows. Check it and try again.' })
  })
  await open('ready', 'prompt', { width: 460, height: 264 }); await check('the prompt window')
  await open('ready', 'setup', { width: 960, height: 640 }); await check('the setup window: the look')
  const next = () => page.getByRole('button', { name: /^Next: / }).click()
  await step('the setup window: your own look', () => page.getByRole('radio', { name: /^Your own/ }).click())
  await step('the setup window: your own look, a setting picked', () => page.getByRole('slider', { name: 'Zoom' }).focus())
  await step('the setup window: your own look, a name MontCS keeps', () => page.getByLabel('Name', { exact: true }).fill('Cinematic'))
  await page.getByLabel('Name', { exact: true }).fill('My look')
  await step('the setup window: the speed on your own look', next)
  await page.getByRole('button', { name: 'Back', exact: true }).click()
  await page.getByRole('button', { name: /^Back to MontCS/ }).click()
  await step('the setup window: the look picked', () => page.getByRole('radio', { name: /^Velocity/ }).check())
  await step('the setup window: speed', next)
  await step('the setup window: speed, another picked', () => page.getByRole('radio', { name: /^Rush/ }).check())
  await step('the setup window: effects', next)
  await step('the setup window: transitions', next)
  await step('the setup window: gun cam', next)
  await step('the setup window: game', next)
  await step('the setup window: game, others picked', async () => {
    for (const name of [/^Max/, /^Hidden/, /^Strong/]) await page.getByRole('radio', { name }).check()
    await page.getByRole('checkbox', { name: /^Glow/ }).check()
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
  await page.getByRole('button', { name: /^one of six kinds: the clips/ }).waitFor({ timeout: 3000 })
  await page.getByRole('button', { name: /^max graphics: how CS2 looks/ }).waitFor({ timeout: 3000 })
  await step('the setup window: finish, no format picked', () => page.getByRole('checkbox', { name: /^Vertical/ }).uncheck())
  if (await page.getByRole('button', { name: 'Open MontCS' }).isEnabled()) { failed++; console.log('✗ the setup window finishes with no format picked') }
  await page.getByRole('checkbox', { name: /^Landscape/ }).check()
  const [sent, game] = await Promise.all([page.waitForRequest(/\/capture/), page.waitForRequest(/\/game/), page.getByRole('button', { name: 'Open MontCS' }).click()])
  if (JSON.stringify(game.postDataJSON()) !== JSON.stringify({ graphics: 'max', gun: 'hidden', dof: 'strong', glow: true })) { failed++; console.log('✗ the game settings picked are not the ones sent') }
  if (JSON.stringify(sent.postDataJSON()) !== JSON.stringify({ '2k': 'headshots', '3k': 'off', '4k': 'off', '5k': 'off', smoke: 'off', wallbang: 'off' })) { failed++; console.log('✗ the clips picked are not the ones sent') }
  await page.waitForFunction(() => JSON.parse(localStorage.getItem('look') || '{}').formats?.join() === 'landscape', null, { timeout: 3000 })
  await open('ready', 'setup', { width: 760, height: 540 }); await check('the setup window, in its smallest size')
  await step('the setup window: speed, in its smallest size', next)
  await step('the setup window: effects, in its smallest size', next)
  for (let i = 0; i < 2; i++) await next()
  await step('the setup window: game, in its smallest size', next)
  await step('the setup window: clips, in its smallest size', next)
  await step('the setup window: finish, in its smallest size', next)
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
