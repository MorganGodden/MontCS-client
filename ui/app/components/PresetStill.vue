<script setup lang="ts">
// A preset drawn on one still picture of the sample clip, as it is being set (DESIGN.md, Presets): its colour, light, clarity
// and dark corners, as an export has them (utils/light.js). What moves, and sharpening, has loops instead (ExampleVideo).
// The picture is data/examples/still.jpg (scripts/examples.py); without it, a card says so.
import { Still } from '~/utils/light.js'
import type { Preset } from '~/utils/presets'
const props = defineProps<{ preset: Preset, label: string }>()
const canvas = useTemplateRef<HTMLCanvasElement>('canvas')
const missing = ref(false)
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
  } catch { missing.value = true }
})
watch(() => props.preset, preset => still?.draw(preset))
onBeforeUnmount(() => { gone = true; still?.close() })
</script>

<template>
  <div class="relative aspect-video w-full overflow-hidden rounded-[4px] bg-black">
    <canvas v-show="!missing" ref="canvas" role="img" :aria-label="label" class="size-full object-contain" />
    <!-- not on this PC: a card in its place, never other footage -->
    <div v-if="missing" role="img" :aria-label="`${label} The example is not on this PC yet.`" class="absolute inset-0 bg-[radial-gradient(90%_120%_at_50%_45%,#5a4d38,#352d22_55%,#1b1813)]">
      <UIcon name="i-lucide-crosshair" class="absolute top-1/2 left-1/2 size-7 -translate-1/2 text-highlighted opacity-50" />
    </div>
    <span aria-hidden="true" class="absolute top-2.5 left-2.5 rounded-[2px] bg-primary px-1.5 font-mono text-[10px] leading-4 font-medium tracking-[.1em] text-[#0d0d0c]">EXAMPLE</span>
    <p v-if="missing" class="absolute bottom-3 left-3 rounded-[2px] bg-[#0d0d0c]/80 px-2 py-0.5 text-xs text-muted">Not on this PC yet</p>
  </div>
</template>
