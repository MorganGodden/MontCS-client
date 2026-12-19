<script setup lang="ts">
// Play, where the preview is, and how loud: under the pictures, and over one in full screen. The slot adds buttons.
const { draft, time, span, playState, preview, act, volume } = useMontage()
const has = computed(() => Boolean(draft.value?.shots.length))
const total = computed(() => has.value ? span.value[1] - span.value[0] : 0)
const toggle = () => preview.value!.playing ? preview.value!.pause() : act(() => preview.value!.play())

// In steps of 1%. The wheel moves it 1% a notch; the speaker mutes, and brings back the level from before.
const percent = computed({ get: () => Math.round(volume.value * 100), set: (v: number) => { volume.value = v / 100 } })
let before = 0
function mute() {
  if (volume.value) [before, volume.value] = [volume.value, 0]
  else volume.value = before || 0.1
}
const wheel = (e: WheelEvent) => { percent.value = Math.min(Math.max(percent.value - Math.sign(e.deltaY), 0), 100) }
</script>

<template>
  <div class="flex items-center gap-3">
    <UButton
      :disabled="!has" color="neutral" variant="solid" size="lg" class="size-9 shrink-0 justify-center rounded-full bg-(--ui-text-highlighted) text-(--ui-bg) hover:bg-white"
      :icon="{ loading: 'i-lucide-loader-circle', playing: 'i-lucide-pause', paused: 'i-lucide-play' }[playState]"
      :ui="{ leadingIcon: playState === 'loading' ? 'animate-spin' : '' }"
      :aria-label="{ loading: 'Loading', playing: 'Pause', paused: 'Play' }[playState]" @click="toggle"
    />
    <span class="font-mono text-[13px] whitespace-nowrap tabular-nums"><span class="text-highlighted">{{ clock(has ? time : 0) }}</span><span class="text-dimmed"> / {{ clock(total) }}</span></span>
    <div class="flex items-center gap-1.5 text-muted" @wheel.prevent="wheel">
      <UButton
        variant="ghost" color="neutral" size="xs" :aria-label="volume ? 'Mute' : 'Unmute'" @click="mute"
        :icon="!volume ? 'i-lucide-volume-x' : volume < 0.5 ? 'i-lucide-volume-1' : 'i-lucide-volume-2'"
      />
      <USlider v-model="percent" :min="0" :max="100" :step="1" size="xs" color="neutral" class="w-20 max-[860px]:w-14" aria-label="Volume" />
      <span class="w-9 text-right font-mono text-xs tabular-nums max-[860px]:hidden" aria-hidden="true">{{ percent }}%</span>
    </div>
    <slot />
  </div>
</template>
