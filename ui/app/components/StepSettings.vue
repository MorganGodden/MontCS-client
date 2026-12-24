<script setup lang="ts">
// Running in the background: the shell keeps these (settings, set_settings in src-tauri/src/main.rs).
import { invoke } from '@tauri-apps/api/core'
import { exit } from '@tauri-apps/plugin-process'

type Settings = { background: boolean, ask: boolean, autostart: boolean | null }  // autostart: null when unknown
const { state, act, api, refresh, length, lengthName, setDefaultLength, formats, setFormats } = useMontage()
const signOut = () => act(async () => {
  if (!await confirm('Sign out of MontCS on this PC? Your clips and videos stay here, and this PC\'s place on your license is freed. Enter your key to sign in again.')) return
  await api('/license', { method: 'DELETE' })
  await refresh()
})
// The default video length is the page's own setting (kept in localStorage), so it is there without the shell too.
const lengths = computed(() => (state.value?.lengths ?? []).map((s: number) => ({ value: s, label: lengthName(s) })))
const defaultLength = computed({ get: () => length.value ?? state.value?.minimum, set: (s: number) => setDefaultLength(s === state.value?.minimum ? null : s) })
const now = ref<Settings | null>(null)
onMounted(() => act(async () => { now.value = await invoke<Settings>('settings') }))
const change = (key: keyof Settings, on: boolean) => act(async () => { now.value = await invoke<Settings>('set_settings', { [key]: on }) })

const quit = () => act(async () => {
  // the engine finishes a running job first: a recording cut short would leave CS2's settings changed
  const job = state.value?.jobs.find((j: any) => j.state === 'running')
  if (job && !await confirm(`MontCS is busy: ${job.label.toLowerCase()}. It finishes that first, then quits. Quit?`)) return
  await exit(0)
})
</script>

<template>
  <div v-if="state" class="mb-6 grid gap-1.5 border-b border-default pb-6">
    <span id="length-label" class="text-sm font-medium text-highlighted">How long a video is</span>
    <USelect v-model="defaultLength" :items="lengths" aria-labelledby="length-label" aria-describedby="length-help" class="w-56" />
    <span id="length-help" class="text-sm text-muted">At least this long: MontCS adds clips until it is. To change it for one video, click its length in the sentence in the column.</span>
  </div>
  <fieldset class="m-0 mb-6 min-w-0 border-0 border-b border-default p-0 pb-6" aria-describedby="formats-help">
    <legend class="text-sm font-medium text-highlighted">Formats</legend>
    <div class="my-2 grid gap-1.5">
      <!-- the last one stays: a video needs one -->
      <label v-for="[id, label, size] in FORMATS" :key="id" class="flex cursor-pointer items-center gap-2.5 has-disabled:cursor-default">
        <input type="checkbox" :checked="formats.includes(id)" :disabled="formats.length === 1 && formats.includes(id)" class="size-[15px] accent-(--color-gold-400)" @change="setFormats(formatsWith(formats, id))">
        {{ label }} <span class="font-mono text-xs text-muted">{{ size }}</span>
      </label>
    </div>
    <span id="formats-help" class="text-sm text-muted">Every video is made in these. The preview shows each.</span>
  </fieldset>
  <div v-if="now" class="mb-6 grid gap-1.5 border-b border-default pb-6">
    <span id="defaults-label" class="text-sm font-medium text-highlighted">Your defaults</span>
    <span class="text-sm text-muted">The preset every video is made with, how CS2 looks while it records, and which clips are captured.</span>
    <UButton variant="outline" class="mt-1.5 h-10 justify-self-start px-4 text-highlighted ring-(--color-outline)" aria-describedby="defaults-label" @click="act(() => invoke('setup'))">Set them up again</UButton>
  </div>
  <div v-if="now" class="space-y-6">
    <USwitch
      :model-value="now.ask" label="Ask to record my highlights when I close CS2"
      description="When you have played for 5 minutes or more. Not when MontCS opens CS2 itself to record."
      @update:model-value="change('ask', $event)"
    />
    <USwitch
      :model-value="now.background" label="Keep running when this window is closed"
      description="MontCS waits in the background, with an icon in the tray, so it can ask when you close CS2. Opening MontCS again brings this window back."
      @update:model-value="change('background', $event)"
    />
    <USwitch
      v-if="now.autostart != null" :model-value="now.autostart" label="Start MontCS when I log in"
      description="In the background, without this window."
      @update:model-value="change('autostart', $event)"
    />
    <div class="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-default pt-6">
      <UButton variant="outline" class="h-10 px-4 text-highlighted ring-(--color-outline)" @click="quit">Quit MontCS</UButton>
      <span class="text-sm text-muted">Or use the tray icon.</span>
    </div>
  </div>
  <section v-if="state?.licensed" aria-labelledby="account" class="mt-6 border-t border-default pt-6">
    <h3 id="account" class="mb-1.5 font-serif text-[22px] text-highlighted">Account</h3>
    <p class="mb-3 text-[13px] text-muted">Signing out frees this PC's place on your license. Your clips and videos stay here.</p>
    <UButton variant="outline" class="h-10 px-4 text-highlighted ring-(--color-outline)" @click="signOut">Sign out</UButton>
  </section>
</template>
