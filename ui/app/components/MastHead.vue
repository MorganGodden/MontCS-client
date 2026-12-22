<script setup lang="ts">
// The masthead (DESIGN.md, Layout): the signature, which video this is, Undo, the library, the presets and the settings, and Export video.
const { state, changed, openStep, exportVideo, undo } = useMontage()
const next = useNextStep()
const number = computed(() => (state.value?.videos.length ?? 0) + 1)
const off = computed(() => next.value.kind === 'record' ? 'Ready once its clips are recorded'
  : next.value.kind === 'failed' ? 'Ready once every clip can be shown'
  : next.value.kind === 'preparing' || next.value.kind === 'job' ? 'Ready once the preview is prepared' : 'Ready once you have a video')
</script>

<template>
  <header class="flex h-18 shrink-0 items-center gap-5.5 border-b border-default ps-4.5 pe-8 max-[860px]:gap-4 max-[860px]:pe-5">
    <!-- slapped on: it hangs over the rule, into the stage's empty top padding -->
    <h1 class="mt-0.5 self-start leading-none"><TheSignature :width="160" /></h1>
    <span class="font-mono text-[11px] tracking-[.14em] whitespace-nowrap text-primary uppercase max-[860px]:hidden">Video No. {{ number }}</span>
    <UButton v-if="changed" class="whitespace-nowrap" @click="undo">Undo my changes</UButton>
    <nav aria-label="MontCS" class="ms-auto flex items-center gap-6.5 max-[860px]:gap-4">
      <UButton variant="link" :aria-current="openStep === 'library' ? 'page' : undefined" class="text-muted hover:text-highlighted aria-[current]:text-highlighted" @click="openStep = 'library'">Library</UButton>
      <UButton variant="link" :aria-current="openStep === 'presets' ? 'page' : undefined" class="text-muted hover:text-highlighted aria-[current]:text-highlighted" @click="openStep = 'presets'">Presets</UButton>
      <UButton variant="link" aria-haspopup="dialog" class="text-muted hover:text-highlighted" @click="openStep = 'settings'">Settings</UButton>
    </nav>
    <span aria-hidden="true" class="h-6 w-px bg-(--ui-border)" />
    <GoldButton :disabled="!next.ready" :title="next.ready ? undefined : off" @click="exportVideo">Export video</GoldButton>
  </header>
</template>
