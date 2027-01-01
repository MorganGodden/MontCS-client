<script setup lang="ts">
// One picture of the preview, vertical or landscape, with its own full screen. The Preview draws on its canvas.
import { getCurrentWindow } from '@tauri-apps/api/window'
import type { Zone } from '~/utils/zones'

const props = defineProps<{
  format: 'vertical' | 'landscape'
  card: { title: string, lines: string[], small?: string } | null  // shown over the picture instead, while there is none
  zones?: Zone[] | null  // shade what a platform covers (utils/zones.ts)
}>()
const { draft, playState, preview, act } = useMontage()
const canvas = useTemplateRef<HTMLCanvasElement>('canvas'), frame = useTemplateRef<HTMLElement>('frame')
const vertical = computed(() => props.format === 'vertical')
const has = computed(() => Boolean(draft.value?.shots.length))
defineExpose({ canvas, enter: () => enter() })
const pct = (v?: number) => v == null ? undefined : `${v}%`
const zoneStyle = (z: Zone) => ({ top: pct(z.top), right: pct(z.right), bottom: pct(z.bottom), left: pct(z.left), width: pct(z.width), height: pct(z.height) })

// Full screen: the webview's own if it allows it. Otherwise the picture fills the window and the window the screen;
// it is taken to <body> for that, out of the page's size container, which would hold it in.
const native = ref(false), filling = ref(false)
const full = computed(() => native.value || filling.value)
let asking = false  // asked twice (a double-click on the button, F held down), WebKitGTK refuses the second: that is not "not allowed"
async function enter() {
  if (full.value || asking) return
  asking = true
  try {
    if (document.fullscreenEnabled) return await frame.value!.requestFullscreen()
  } catch { /* not allowed here: fill the window instead */ } finally { asking = false }
  filling.value = true
  getCurrentWindow().setFullscreen(true).catch(() => {})
}
function leave() {
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {})
  if (filling.value) {
    filling.value = false
    getCurrentWindow().setFullscreen(false).catch(() => {})
  }
}
const toggleFull = () => full.value ? leave() : enter()
const doing = useDoing()
watch(() => doing.value?.blocks, on => on && leave())  // the title card shows in the window

// In full screen the controls and the pointer go away after a moment of playing without moving the mouse.
const still = ref(false)
let stillTimer: ReturnType<typeof setTimeout> | undefined
function stir() {
  still.value = false
  clearTimeout(stillTimer)
  stillTimer = setTimeout(() => { still.value = true }, 2500)
}
const quiet = computed(() => full.value && still.value && playState.value === 'playing')

function changed() {
  native.value = document.fullscreenElement === frame.value
  if (native.value) stir()
}
function key(e: KeyboardEvent) {
  if (!full.value) return
  if (e.key === 'Escape') leave()  // the webview's own full screen may also end by itself
  // Space plays and pauses, unless a control has the focus and takes it itself
  else if (e.key === ' ' && !(e.target as HTMLElement | null)?.closest?.('button, input, [role=slider]')) {
    e.preventDefault()
    stir()
    if (preview.value?.playing) preview.value.pause()
    else act(() => preview.value?.play())
  }
}
watch(filling, on => on && stir())
onMounted(() => { document.addEventListener('fullscreenchange', changed); addEventListener('keydown', key) })
onUnmounted(() => { document.removeEventListener('fullscreenchange', changed); removeEventListener('keydown', key); clearTimeout(stillTimer) })
</script>

<template>
  <!-- Holds the picture's place in the page, also while the picture is in full screen. -->
  <div :class="vertical ? 'aspect-9/16' : 'aspect-video'">
    <Teleport to="body" :disabled="!filling">
      <div
        ref="frame"
        class="group grid place-items-center overflow-hidden bg-black select-none [container-type:size]"
        :class="[
          full ? 'rounded-none' : ['size-full ring-1 ring-(--ui-text-highlighted)/10', vertical ? 'rounded-md' : 'rounded'],
          filling ? 'fixed inset-0 z-50' : 'relative', { 'cursor-none': quiet },
        ]"
        @dblclick="toggleFull" @mousemove="full && stir()"
      >
        <!-- the picture itself, as large as fits and in its own shape: in full screen there are bars around it -->
        <div class="relative" :class="vertical ? 'aspect-9/16 w-[min(100cqw,100cqh*9/16)]' : 'aspect-video w-[min(100cqw,100cqh*16/9)]'">
          <canvas v-show="has" ref="canvas" :width="vertical ? 540 : 960" :height="vertical ? 960 : 540" class="block size-full" />
          <!-- in a short picture (the landscape one under the vertical one) only the title and the small line fit -->
          <div v-if="card" class="absolute inset-0 grid place-content-center gap-1.5 bg-elevated p-8 text-center [@container(height<11rem)]:gap-0.5 [@container(height<11rem)]:p-3">
            <strong class="font-serif text-[34px] leading-none font-normal text-highlighted [@container(height<11rem)]:text-lg">{{ card.title }}</strong>
            <span v-for="line in card.lines" :key="line" class="text-sm text-muted [@container(height<11rem)]:hidden">{{ line }}</span>
            <span v-if="card.small" class="mt-2.5 font-mono text-[11px] tracking-[.14em] text-primary uppercase [@container(height<11rem)]:mt-0">{{ card.small }}</span>
          </div>
          <div v-if="vertical && zones" aria-hidden="true">
            <i
              v-for="(z, i) in zones" :key="i" :style="zoneStyle(z)"
              class="absolute grid place-items-center border border-dashed border-(--ui-text-highlighted)/60 bg-(--ui-text-highlighted)/15 font-serif text-base text-white italic"
            ><span v-if="z.label" class="italic">{{ z.label }}</span></i>
          </div>
        </div>
        <UTooltip v-if="!full" text="Full screen (or double-click)">
          <UButton
            icon="i-lucide-maximize" color="neutral" variant="solid" size="sm" :aria-label="`Show the ${format} preview full screen`"
            class="absolute bg-black/55 text-white opacity-0 backdrop-blur-sm transition-opacity group-hover:opacity-100 hover:bg-black/75 focus-visible:opacity-100"
            :class="vertical ? 'top-4 right-4' : 'top-2.5 right-2.5'" @click="enter" @dblclick.stop
          />
        </UTooltip>
        <div
          v-if="full" class="absolute inset-x-0 bottom-0 bg-linear-to-t from-black/85 to-transparent px-6 pt-16 pb-6 transition-opacity duration-300"
          :class="{ 'pointer-events-none opacity-0': quiet }"
        >
          <PlayControls class="mx-auto max-w-3xl">
            <UButton icon="i-lucide-minimize" variant="ghost" color="neutral" aria-label="Leave full screen" @click="leave" />
          </PlayControls>
        </div>
      </div>
    </Teleport>
  </div>
</template>
