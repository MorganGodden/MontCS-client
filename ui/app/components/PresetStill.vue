<script setup lang="ts">
// A preset drawn on one still picture of the sample clip, as it is being set (DESIGN.md, Presets): its colour, light, clarity
// and dark corners, as an export has them (utils/light.js). What moves, and sharpening, has loops instead (ExampleVideo).
// The picture is data/examples/still.jpg (scripts/examples.py); without it, a card says so. Over it goes the killfeed as an
// export in 16:9 has it at that moment (still.json, still-plain.png and still-clans.png). close: move in on that.
import { Still } from '~/utils/light.js'
import { feedRows } from '~/utils/preview.js'
import type { Preset } from '~/utils/presets'
const props = defineProps<{ preset: Preset, label: string, close?: boolean }>()
const canvas = useTemplateRef<HTMLCanvasElement>('canvas')
const feedCanvas = useTemplateRef<HTMLCanvasElement>('feedCanvas')
const feed = shallowRef<{ at: number, plain: any[], clans: any[], art: Record<string, HTMLImageElement> }>()
const missing = ref(false)
function drawFeed() {
  const c = feedCanvas.value?.getContext('2d'), f = feed.value
  if (!c || !f) return
  const which = props.preset.clans ? 'clans' : 'plain', rows = f[which]
  c.clearRect(0, 0, 1920, 1080)
  c.imageSmoothingQuality = 'high'
  for (const [i, x, y, size, shown] of feedRows({ feed: rows }, f.at, f.at, false, true, props.preset.others) as number[][]) {
    const { width } = rows[i!]
    c.globalAlpha = shown!
    c.drawImage(f.art[which]!, 0, i! * 124, width * 4, 124, x!, y!, width * size!, 31 * size!)  // SCALE and HEIGHT in killfeed.py
  }
}
/** The killfeed's rows and their pictures. A still from before there were any has CS2's own in it. */
async function loadFeed() {
  const answer = await fetch(engineUrl('/files/examples/still.json'))
  if (!answer.ok) return
  const art = Object.fromEntries(await Promise.all(['plain', 'clans'].map(async name => {
    const image = new Image()
    image.src = engineUrl(`/files/examples/still-${name}.png`)
    await image.decode()
    return [name, image]
  })))
  feed.value = { ...await answer.json(), art }
}
watch([feed, () => props.preset], drawFeed, { flush: 'post' })
let still: Still | null = null, gone = false
onMounted(async () => {
  try {
    const answer = await fetch(engineUrl('/files/examples/still.jpg'))
    if (!answer.ok) throw new Error('This example is not on this PC yet')
    const picture = await createImageBitmap(await answer.blob())
    if (gone) return
    still = new Still(canvas.value!, picture)
    picture.close()
    still.draw(props.preset)
    loadFeed().catch(() => {})  // the picture is right without it
  } catch { missing.value = true }
})
watch(() => props.preset, preset => still?.draw(preset))
onBeforeUnmount(() => { gone = true; still?.close() })
</script>

<template>
  <div class="relative aspect-video w-full overflow-hidden rounded-[4px] bg-black">
    <div
      v-show="!missing" role="img" :aria-label="label" class="relative size-full origin-[94%_4%] transition-transform duration-300 motion-reduce:transition-none"
      :class="close && feed && 'scale-240'"
    >
      <canvas ref="canvas" class="size-full object-contain" />
      <canvas v-if="feed" ref="feedCanvas" width="1920" height="1080" class="absolute inset-0 size-full" />
    </div>
    <!-- not on this PC: a card in its place, never other footage -->
    <div v-if="missing" role="img" :aria-label="`${label} The example is not on this PC yet.`" class="absolute inset-0 bg-[radial-gradient(90%_120%_at_50%_45%,#5a4d38,#352d22_55%,#1b1813)]">
      <UIcon name="i-lucide-crosshair" class="absolute top-1/2 left-1/2 size-7 -translate-1/2 text-highlighted opacity-50" />
    </div>
    <span aria-hidden="true" class="absolute top-2.5 left-2.5 rounded-[2px] bg-primary px-1.5 font-mono text-[10px] leading-4 font-medium tracking-[.1em] text-[#0d0d0c]">EXAMPLE</span>
    <p v-if="missing" class="absolute bottom-3 left-3 rounded-[2px] bg-[#0d0d0c]/80 px-2 py-0.5 text-xs text-muted">Not on this PC yet</p>
  </div>
</template>
