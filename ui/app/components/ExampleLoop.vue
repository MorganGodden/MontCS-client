<script setup lang="ts">
// An example on a page that shows many at once (DESIGN.md, The setup window), drawn from one still image with all its
// pictures, data/examples/<name>.webp (sheet() in scripts/examples.py). Not a video: a player for each takes seconds to
// start and 200 MB in WebKitGTK. Not an animated image: it plays those at the wrong speed. tags: what is written on it;
// two make it a before above an after, or with `side` a before left of an after. still: stopped, all of a page's
// together. dim: it is switched off. sound: there is a video of it too, played once over it when asked for.
const props = defineProps<{ name: string, label: string, still: boolean, tags?: string[], side?: boolean, sound?: boolean, dim?: boolean }>()
const ROW = 10, RATE = 20  // pictures a row and a second, as the script makes them
const canvas = useTemplateRef<HTMLCanvasElement>('canvas'), player = useTemplateRef<HTMLVideoElement>('player')
const missing = ref(false), hearing = ref(false)

let sheet: ImageBitmap | null = null, gone = false, frame = 0, drawn = -1, played = 0, since = 0  // played: ms until it last stopped
function draw() {
  const c = canvas.value, ms = played + (props.still ? 0 : performance.now() - since)
  if (!sheet || !c) return
  const { width: w, height: h } = c, n = Math.floor(ms * RATE / 1000) % (ROW * Math.round(sheet.height / h))
  if (n !== drawn) c.getContext('2d', { alpha: false })!.drawImage(sheet, n % ROW * w, Math.floor(n / ROW) * h, w, h, 0, 0, w, h)
  drawn = n
  if (!props.still) frame = requestAnimationFrame(draw)
}
watch(() => props.still, still => {
  cancelAnimationFrame(frame)
  if (still) played += performance.now() - since; else since = performance.now()
  draw()
})
onMounted(async () => {
  try {
    const made = await exampleSheet(props.name)
    if (gone) return
    sheet = made
    canvas.value!.width = made.width / ROW
    canvas.value!.height = made.width / ROW * (props.tags ? 9 / 8 : 9 / 16)
    since = performance.now()
    draw()
  } catch { missing.value = true }
})
watch(player, (_, before) => { if (before) release(before) })
onBeforeUnmount(() => {
  gone = true
  cancelAnimationFrame(frame)
  sheet = null
  dropSheet(props.name)
  if (player.value) release(player.value)
})
</script>

<template>
  <div class="relative w-full overflow-hidden rounded-[4px] bg-black" :class="tags ? 'aspect-[8/9]' : 'aspect-video'">
    <canvas v-show="!missing" ref="canvas" role="img" :aria-label="label" class="size-full" :class="dim && 'opacity-45'" />
    <!-- not on this PC: a card in its place, never other footage -->
    <div v-if="missing" role="img" :aria-label="`${label} The example is not on this PC yet.`" class="absolute inset-0 grid place-items-center bg-elevated text-xs text-muted">Not on this PC yet</div>
    <video v-if="hearing" ref="player" :src="engineUrl(`/files/examples/${encodeURIComponent(name)}.mp4`)" :aria-label="label" autoplay playsinline class="absolute inset-0 size-full" @ended="hearing = false" @error="hearing = false" />
    <span
      v-for="(tag, i) in tags" :key="tag" aria-hidden="true" :style="side && i ? { top: '10px', right: '10px' } : { top: `calc(${side ? 0 : i * 50}% + 10px)`, left: '10px' }"
      class="absolute rounded-[2px] bg-primary px-1.5 font-mono text-[10px] leading-4 font-medium tracking-[.1em] text-[#0d0d0c]"
    >{{ tag }}</span>
    <UButton
      v-if="sound && !missing" color="neutral" variant="solid" size="xs" :icon="hearing ? 'i-lucide-square' : 'i-lucide-volume-2'"
      class="absolute right-2 bottom-2 bg-[#0d0d0c]/80 text-highlighted hover:bg-[#0d0d0c]" @click="hearing = !hearing"
    >{{ hearing ? 'Stop' : 'Play with sound' }}</UButton>
  </div>
</template>
