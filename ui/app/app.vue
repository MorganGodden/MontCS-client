<script setup lang="ts">
import { invoke } from '@tauri-apps/api/core'
import { listen } from '@tauri-apps/api/event'
import { getCurrentWindow } from '@tauri-apps/api/window'

const { state, openStep, openWord, paged, connect, offerUpdate, refresh, take, takeDefaults } = useMontage()
const doing = useDoing()
// The shell also opens this page in windows of their own: one asks, after CS2 closes, whether to record highlights
// (label "prompt"), one takes the license key while this PC is not signed in ("sign-in"), and one sets the defaults
// for the first time, or again from Settings ("setup").
const label = (() => { try { return getCurrentWindow().label } catch { return 'main' } })()
const shell = '__TAURI_INTERNALS__' in window  // not in a plain browser: there the key is entered in the column
const over = ref(false)  // files are being dragged over the page

// The masthead opens the library and the presets as pages in the editor's place, and the settings as a slideover.
const settings = computed({ get: () => openStep.value === 'settings' && Boolean(state.value), set: (v: boolean) => { if (!v) openStep.value = undefined } })
const page = computed(() => paged.value && Boolean(state.value))
// Settings leaves the page's part of the window to the progress bar, whose Cancel has to stay in reach: so it is not a
// modal of the component's own, and the page behind it is made inert here.
const keepOpen = (e: any) => { if ((e.detail.originalEvent.target as HTMLElement | null)?.closest?.('#progress')) e.preventDefault() }
const blocked = computed(() => Boolean(doing.value?.blocks))
watch(blocked, (on) => { if (on) { if (settings.value) settings.value = false; openWord.value = null } })

const hasFiles = (e: DragEvent) => e.dataTransfer!.types.includes('Files')
function dragOver(e: DragEvent) { if (hasFiles(e)) { e.preventDefault(); over.value = !blocked.value } }
function dragLeave(e: DragEvent) { if (!e.relatedTarget) over.value = false }
function dropFiles(e: DragEvent) { if (hasFiles(e)) { e.preventDefault(); over.value = false; if (!blocked.value) take([...e.dataTransfer!.files]) } }

// Not signed in, or not any more (signed out, or the key stopped working): the shell's sign-in window takes this one's place.
const signIn = () => { if (shell && state.value?.licensed === false && !document.hidden) invoke('sign_in').catch(() => {}) }
watch(() => state.value?.licensed, signIn)

let timer: ReturnType<typeof setInterval>, updates: ReturnType<typeof setInterval>
// While the window is hidden (MontCS in the background) the engine is not asked every second; once shown, at once.
const tick = () => { if (!document.hidden) refresh() }
const visible = () => { tick(); signIn() }  // asked once each time it is shown, not every second: that would keep taking the focus
onMounted(async () => {
  if (label !== 'main') return
  if (shell) await listen('signed-in', () => refresh())
  if (shell) await listen('setup-done', () => takeDefaults())
  for (const [name, fn] of [['dragover', dragOver], ['dragleave', dragLeave], ['drop', dropFiles]] as const) addEventListener(name, fn as any)
  await connect()
  await loadPresets().catch(() => {})  // before the first plan, which asks for the default one
  refresh(); timer = setInterval(tick, 1000)
  document.addEventListener('visibilitychange', visible)
  offerUpdate(); updates = setInterval(offerUpdate, 3600_000)  // MontCS can stay open for days, or start before the internet is there
  ;(window as any).montage = useMontage()  // for the browser console
})
onUnmounted(() => { clearInterval(timer); clearInterval(updates); document.removeEventListener('visibilitychange', visible) })
</script>

<template>
  <UApp :tooltip="{ delayDuration: 300 }">
    <RecordPrompt v-if="label === 'prompt'" />
    <SignIn v-else-if="label === 'sign-in'" alone @done="invoke('signed_in')" />
    <SetupWindow v-else-if="label === 'setup'" />
    <!-- The editor (DESIGN.md, Layout): the masthead; the stage and the column; the timeline, docked. -->
    <div v-else class="flex h-dvh flex-col" :class="{ 'outline-2 -outline-offset-8 outline-dashed outline-primary': over }">
      <div class="flex min-h-0 flex-1 flex-col" :inert="settings">
        <MastHead />
        <LibraryPage v-if="page && openStep === 'library'" />
        <PresetsPage v-else-if="page" />
        <!-- hidden, not gone: the preview draws on the stage's canvases -->
        <div v-show="!page" class="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_440px] grid-rows-[minmax(0,1fr)] max-[1100px]:grid-cols-[minmax(0,1fr)_360px] max-[860px]:grid-cols-[minmax(0,1fr)_312px]">
          <StagePreview />
          <StoryColumn />
        </div>
        <TimelineStrip v-show="!page" />
      </div>
      <Transition enter-active-class="transition-opacity duration-200" enter-from-class="opacity-0" leave-active-class="transition-opacity duration-200" leave-to-class="opacity-0">
        <div v-if="settings" class="fixed inset-0 z-50 bg-elevated/75" />
      </Transition>
      <ProgressBar />
      <USlideover
        v-model:open="settings" :modal="false" :overlay="false" :content="{ onInteractOutside: keepOpen }" title="Settings" description="How long videos are and their formats, where files are kept, MontCS in the background, and your account"
        :ui="{ content: `sm:max-w-[560px] bg-elevated ${doing && !blocked ? 'bottom-12' : ''}`, title: 'font-serif text-[30px] font-normal text-highlighted', description: 'text-[13px] text-muted' }"
      >
        <template #body>
          <StepSettings />
        </template>
      </USlideover>
    </div>
  </UApp>
</template>
