<script setup lang="ts">
// The stage (DESIGN.md, Layout): every format being exported, side by side at its own shape; under them the figure
// caption (the clip under the playhead, in words: the pictures' text alternative), the transport and View.
import { Preview } from '~/utils/preview'
import { SAFE_ZONES } from '~/utils/zones'

const { draft, choice, time, span, playState, clip, preview, volume, safeZones, openStep } = useMontage()
const next = useNextStep()
const tall = useTemplateRef<any>('tall'), wide = useTemplateRef<any>('wide')
const shows = (format: string) => choice.formats.includes(format)

onMounted(() => {
  const p: Preview = new Preview({ vertical: tall.value.canvas, landscape: wide.value.canvas }, {
    url: engineUrl,
    volume: volume.value,
    onTime(t: number) {
      time.value = t
      if (p.start !== span.value[0] || p.end !== span.value[1]) span.value = [p.start, p.end]
    },
    onState(now: typeof playState.value) { playState.value = now },
  })
  p.show(choice.formats)
  preview.value = p
  addEventListener('keydown', key)
})
onUnmounted(() => removeEventListener('keydown', key))
watch(() => choice.formats, formats => preview.value?.show(formats))

const at = computed(() => Math.max(draft.value?.shots.findLastIndex((s: any) => s.times[0] <= span.value[0] + time.value) ?? -1, 0))
/** What shows over the picture: nothing once the clip under the playhead has the preview files chosen for it. Until then it
 * says what is missing; other footage never plays in its place. */
const card = computed(() => {
  const shot = draft.value?.shots[at.value]
  if (!shot) return { title: 'Your preview shows here', lines: [] }
  if (preview.value && !preview.value.works) return { title: 'No preview here', lines: ['It needs WebGL and WebCodecs, which are not available here. Exporting still works.'] }
  const c = clip(shot.id)
  if (!c || (c.ready && shot.video)) return null
  const what = `${c.weapons.join(', ')} · ${mapName(c.map)}, round ${c.round}`
  if (shot.failed) return { title: kills(c), lines: [what, shot.failed], small: 'Cannot be shown' }
  return { title: kills(c), lines: [what], small: !shot.unrecorded ? 'Preparing the preview' : c.recorded ? 'Gun cam not recorded yet' : 'Not recorded yet' }
})
const NUM = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten']
/** The figure caption: the clip under the playhead, in words. */
const caption = computed(() => {
  const d = draft.value, c = d?.shots.length && clip(d.shots[at.value].id)
  if (!c) return null
  const who = c.kills === 1 ? kills(c) : `${NUM[c.kills]?.replace(/^./, x => x.toUpperCase()) ?? c.kills} kills`
  return { fig: `${at.value + 1}/${d.shots.length}`, text: `${who} with the ${c.weapons.join(' and the ')}, ${mapName(c.map)}, round ${c.round}` }
})
const zones = computed(() => SAFE_ZONES.find(z => z.id === safeZones.value)?.zones ?? null)
const fullScreen = () => (shows('vertical') ? tall : wide).value?.enter()
const view = computed(() => [
  [{ type: 'label' as const, label: 'Safe zones' },
    { label: 'Off', type: 'checkbox' as const, checked: !safeZones.value, onUpdateChecked: () => { safeZones.value = null } },
    ...SAFE_ZONES.map(z => ({ label: z.zones ? z.name : `${z.name}, coming later`, type: 'checkbox' as const, disabled: !z.zones,
      checked: safeZones.value === z.id, onUpdateChecked: () => { safeZones.value = z.id } }))],
  [{ label: 'Full screen', kbds: ['f'], onSelect: fullScreen }],
])
/** F: full screen, unless typing or in the library, which covers the pictures */
function key(e: KeyboardEvent) {
  if (e.key !== 'f' || openStep.value === 'library' || e.ctrlKey || e.metaKey || e.altKey || (e.target as HTMLElement)?.closest?.('input, textarea, select, [contenteditable]')) return
  if (draft.value?.shots.length) { e.preventDefault(); fullScreen() }
}
const firstRun = computed(() => !draft.value?.shots.length && ['song', 'matches'].includes(next.value.kind))
</script>

<template>
  <main class="flex min-h-0 min-w-0 flex-col px-8 pt-6 pb-3.5">
    <h2 class="sr-only">Preview</h2>
    <FirstSteps v-if="firstRun" />
    <!-- the canvases stay, hidden, before the first video: the preview draws on them -->
    <div v-show="!firstRun" class="flex min-h-0 flex-1 flex-col">
      <div class="flex min-h-0 flex-1 items-center justify-center gap-6">
        <PreviewScreen v-show="shows('vertical')" ref="tall" format="vertical" :card :zones class="h-full flex-none" />
        <PreviewScreen v-show="shows('landscape')" ref="wide" format="landscape" :card class="max-h-full max-w-220 min-w-0 flex-1" />
      </div>
      <div class="mt-3 flex h-12 shrink-0 items-center gap-3.5">
        <p class="m-0 flex min-w-0 items-baseline gap-3 overflow-hidden whitespace-nowrap">
          <template v-if="caption">
            <span class="font-mono text-[11px] tracking-[.12em] text-muted">FIG. {{ caption.fig }}</span>
            <span class="truncate font-serif text-lg text-highlighted italic">{{ caption.text }}</span>
          </template>
        </p>
        <PlayControls class="ms-auto">
          <UDropdownMenu :items="view" :modal="false" :portal="false" :content="{ side: 'top', align: 'end' }" :ui="{ content: 'w-64' }">
            <UButton trailing-icon="i-lucide-chevron-up">View</UButton>
          </UDropdownMenu>
        </PlayControls>
      </div>
    </div>
  </main>
</template>
