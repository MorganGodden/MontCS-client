<script setup lang="ts">
// The whole page of the small window the shell opens when the player closes CS2 (its label is "prompt").
import { invoke } from '@tauri-apps/api/core'

/** record: the main window comes forward and starts; never: no more of these (Settings turns them back on). */
const answer = (answer: 'record' | 'later' | 'never') => invoke('answer_prompt', { answer }).catch(() => {})
const key = (e: KeyboardEvent) => { if (e.key === 'Escape') answer('later') }
onMounted(() => addEventListener('keydown', key))
onUnmounted(() => removeEventListener('keydown', key))
</script>

<template>
  <main class="flex h-dvh flex-col justify-between gap-3 px-6 pt-5 pb-5">
    <div>
      <h1 class="sr-only">MontCS</h1>
      <TheSignature :width="200" label="" aria-hidden="true" class="mx-auto" />
      <h2 class="mt-1 font-serif text-[28px] leading-[1.1] text-highlighted">Make a video of your highlights?</h2>
      <p class="mt-1.5 text-sm leading-relaxed text-pretty text-muted">MontCS gets the matches you just played from Steam, picks your best clips and records them. CS2 opens by itself for that.</p>
    </div>
    <div class="flex items-center gap-3">
      <GoldButton autofocus @click="answer('record')">Record highlights</GoldButton>
      <UButton class="h-10 px-4" @click="answer('later')">Not now</UButton>
      <UButton class="ms-auto h-10 text-[13px]" @click="answer('never')">Don't ask again</UButton>
    </div>
  </main>
</template>
