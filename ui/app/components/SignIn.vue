<script setup lang="ts">
// Entering the license key. The shell shows this in a small window of its own (label "sign-in") while this PC is not
// signed in; in a plain browser, where there is no shell, the main page shows it.
import { invoke } from '@tauri-apps/api/core'

const props = defineProps<{ alone?: boolean }>()  // alone: the whole page of its own window
const emit = defineEmits<{ done: [] }>()
const { api } = useMontage()
const key = ref(''), busy = ref(false), error = ref(''), ready = ref(!props.alone)
const why = ref('')  // what the server said when it stopped taking this PC's key, if it did

onMounted(async () => {
  try {
    if (props.alone) setEngine(await invoke('engine'))
    ready.value = true
    const now = await api('/license')
    if (now.licensed) emit('done')  // signed in meanwhile
    why.value = now.why
  } catch (e: any) { error.value = e.message ?? String(e) }
})

async function activate() {
  busy.value = true; error.value = ''
  try {
    await api('/license', { json: { key: key.value } })
    key.value = ''
    emit('done')
  } catch (e: any) { error.value = e.message } finally { busy.value = false }
}
</script>

<template>
  <main :class="alone ? 'flex h-dvh flex-col justify-center gap-5 px-7 py-6' : 'grid gap-4'">
    <div v-if="alone">
      <h1><TheSignature :width="132" label="MontCS" class="-ms-1" /></h1>
      <h2 class="mt-1.5 font-serif text-[32px] leading-[1.08] text-highlighted">Sign in to MontCS.</h2>
      <p class="mt-1.5 text-sm leading-relaxed text-pretty text-muted">
        Enter the license key you were given. Videos are planned on the MontCS server, so this needs an internet connection.
      </p>
    </div>
    <p v-if="why" class="text-sm leading-snug text-pretty text-warning">{{ why }}</p>
    <form class="grid gap-3" @submit.prevent="activate">
      <label for="license-key" class="text-[13px] text-muted">License key</label>
      <input
        id="license-key" v-model="key" :autofocus="alone" placeholder="MONTCS-XXXXX-XXXXX-XXXXX-XXXXX" autocomplete="off" spellcheck="false"
        :aria-invalid="!!error" aria-describedby="sign-in-error"
        class="h-11 border-0 border-b border-primary bg-transparent px-0.5 font-mono text-lg text-highlighted outline-none placeholder:text-dimmed"
      >
      <div class="mt-1 flex items-center gap-4">
        <GoldButton type="submit" :disabled="!key.trim() || !ready || busy">{{ busy ? 'Signing in' : 'Sign in' }}</GoldButton>
        <span v-if="!ready && !error" class="text-xs text-muted">Starting MontCS</span>
      </div>
      <p id="sign-in-error" class="min-h-10 text-sm leading-snug text-error" role="alert">{{ error }}</p>
    </form>
  </main>
</template>
