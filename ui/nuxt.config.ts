import { writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

// The page of the MontCS window. The Tauri shell (../src-tauri) shows the built page, or in development this dev server;
// the page talks to the engine (../app.py) at the address the shell gives it.
export default defineNuxtConfig({
  modules: ['@nuxt/ui'],
  ssr: false,
  css: ['~/assets/css/main.css'],
  app: { head: {
    title: 'MontCS', htmlAttrs: { lang: 'en' },
    link: [{ rel: 'icon', type: 'image/png', href: '/icon.png' }],
  } },
  colorMode: { preference: 'dark' },
  // The app has no icon server, so the icons Nuxt UI uses here go in the bundle
  icon: { provider: 'none', clientBundle: { scan: true, icons: ['lucide:chevron-down', 'lucide:check', 'lucide:minus', 'lucide:loader-circle', 'lucide:x'] } },
  devServer: { host: 'localhost', port: 3000 },
  vite: {
    clearScreen: false,  // keeps the shell's Rust errors on screen during `tauri dev`
    server: { strictPort: true, watch: { ignored: ['**/src-tauri/**'] } },
    // The licences of every package in the page's bundle, for THIRD_PARTY_NOTICES.txt (scripts/notices.py).
    // Vite lists them, but Nuxt leaves the file out of its output, so it is taken from the bundle into .nuxt/.
    environments: { client: { build: { license: { fileName: 'licenses.md' } } } },
    plugins: [{
      name: 'montcs:licences',
      generateBundle: { order: 'post', handler(_, bundle) {
        const list = bundle['licenses.md']
        if (list?.type === 'asset') writeFileSync(fileURLToPath(new URL('.nuxt/licenses.md', import.meta.url)), list.source)
      } },
    }],
  },
  compatibilityDate: '2026-12-01',
})
