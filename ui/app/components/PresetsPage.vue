<script setup lang="ts">
// The presets (DESIGN.md, Presets), as a page in the editor's place: the list on the left, then every setting of the one
// picked, and a large picture of it, the still. What only a loop can show, the editor shows in a popover by its row. MontCS's own carry its tag: they keep their names, and can
// be looked at and duplicated, not changed or deleted. No two share a name. Changes save as they are made, and the video
// follows. A preset is shared as a code to paste: "Copy to share", and "Add a shared preset".
const { choice, openStep, presetId, setPreset, plan, act } = useMontage()
const presets = usePresets()
const picked = ref(presetId())  // it opens at the one this video has
const own = computed(() => Boolean(presets.mine.value[picked.value]))
const preset = computed(() => presets.get(picked.value) ?? presets.get('velocity')!)
watch(() => presets.get(picked.value), p => { if (!p) picked.value = presetId() })  // deleted
const focus = ref<string | null>(null)
watch(picked, () => { focus.value = null })

const typed = ref('')  // the name as typed, which may not be one the preset can have (yet)
const nameSays = ref('')  // why the name typed cannot be kept
watch([picked, () => preset.value.name], () => { typed.value = preset.value.name; nameSays.value = '' }, { immediate: true })
const checkName = () => { nameSays.value = presets.nameSays(typed.value, picked.value) }
/** A new name, kept once it can be. */
function rename() {
  const name = typed.value.trim().replace(/\s+/g, ' ')
  nameSays.value = presets.nameSays(name, picked.value)
  if (!nameSays.value) change({ ...preset.value, name })
}

// --- Sharing: a preset as a code to paste
const toast = useToast()
const share = async () => {
  const p = preset.value
  try {
    await navigator.clipboard.writeText(shareCode(p))
    toast.add({ title: `${p.name} is copied`, description: 'Send it to someone: they add it under Presets, with "Add a shared preset".' })
  } catch { toast.add({ title: `MontCS could not copy ${p.name}. Try again.`, color: 'error', duration: 12000 }) }
}
const sharing = ref(false), code = ref(''), sharedSays = ref('')
function addShared() {
  try {
    picked.value = presets.addShared(code.value)
    toast.add({ title: `${preset.value.name} is one of your presets now` })
    sharing.value = false
  } catch (e: any) { sharedSays.value = e.message }
}
watch(sharing, () => { code.value = ''; sharedSays.value = '' })

let soon: ReturnType<typeof setTimeout> | undefined
/** A change to the preset this video has plans it again, once the person stops for a moment (the server limits plans). */
function change(next: any) {
  presets.save(picked.value, next)
  clearTimeout(soon)
  if (picked.value === presetId()) soon = setTimeout(plan, 400)
}
const use = () => setPreset(picked.value === presets.defaultId.value ? null : picked.value)
function makeDefault() {
  const used = presetId()
  presets.setDefault(picked.value)
  if (used !== presetId()) plan()
}
const duplicate = (id: string) => { picked.value = presets.copy(id) }
const remove = () => act(async () => {
  const id = picked.value, used = presetId()
  if (!await confirm(`Delete ${preset.value.name}? Videos you made with it stay as they are. What uses it now gets Velocity.`)) return
  presets.remove(id)
  if (choice.preset === id) setPreset(null)  // this video had it: the default now
  else if (used !== presetId()) plan()  // it was the default: Velocity now
})
// the still says which of its settings is being changed, if one is; the others have their popovers
const caption = computed(() => {
  const shown = exampleFor(focus.value, preset.value)
  return focus.value && shown.name === 'still' ? `${shown.caption}, in ${preset.value.name}` : `${preset.value.name}, on the sample clip`
})
const tag = 'rounded-[2px] px-1.5 font-mono text-[10px] leading-4 font-medium tracking-[.1em]'
</script>

<template>
  <main class="flex min-h-0 flex-1 flex-col">
    <div class="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-2 border-b border-default px-8 pt-6 pb-4 max-[860px]:px-6">
      <h2 class="me-2 font-serif text-[38px] leading-none text-highlighted max-[860px]:text-[28px]">Presets</h2>
      <UButton @click="duplicate(picked)">New preset</UButton>
      <UButton :aria-expanded="sharing" @click="sharing = !sharing">Add a shared preset</UButton>
      <BackButton class="ms-auto" @click="openStep = undefined">Back to your video</BackButton>
      <form v-if="sharing" class="mt-2 grid basis-full grid-cols-[minmax(0,640px)] gap-2" @submit.prevent="addShared">
        <label for="shared-preset" class="text-[13px] text-muted">Paste the preset someone shared with you</label>
        <textarea
          id="shared-preset" v-model="code" rows="3" spellcheck="false" autocomplete="off" :aria-invalid="Boolean(sharedSays)" aria-describedby="shared-preset-says"
          class="w-full resize-y rounded-[4px] border border-accented bg-default p-2 font-mono text-xs text-highlighted outline-none focus-visible:border-primary"
        />
        <p id="shared-preset-says" role="alert" class="text-[13px] text-error empty:hidden">{{ sharedSays }}</p>
        <div class="flex items-center gap-3">
          <UButton type="submit" variant="outline" class="h-10 px-4 text-highlighted ring-(--color-outline)" :disabled="!code.trim()">Add preset</UButton>
          <UButton class="h-10 px-4" @click="sharing = false">Cancel</UButton>
        </div>
      </form>
    </div>

    <div class="grid min-h-0 flex-1 grid-cols-[272px_minmax(340px,420px)_minmax(0,1fr)] grid-rows-[minmax(0,1fr)] max-[1100px]:grid-cols-[200px_minmax(310px,360px)_minmax(0,1fr)] max-[900px]:grid-cols-[150px_300px_minmax(0,1fr)]">
      <nav aria-label="Your presets" class="min-w-0 overflow-y-auto border-e border-default py-2 [scrollbar-color:var(--ui-border-accented)_transparent] [scrollbar-width:thin]">
        <button
          v-for="{ id, preset: p, own: theirs } in presets.all.value" :key="id" type="button" :aria-current="id === picked || undefined"
          class="block w-full cursor-pointer border-s-2 border-transparent py-3 ps-7.5 pe-4 text-start transition-colors hover:bg-accented aria-[current]:border-primary aria-[current]:bg-elevated max-[1100px]:ps-5 max-[900px]:pe-2"
          @click="picked = id"
        >
          <span class="block font-serif text-[20px] leading-tight text-highlighted wrap-anywhere">{{ p.name }}</span>
          <span class="mt-1 flex flex-wrap gap-1.5 empty:hidden">
            <MontcsTag v-if="!theirs" />
            <span v-if="id === presetId()" :class="[tag, 'bg-primary text-[#0d0d0c]']">IN THIS VIDEO</span>
            <span v-if="id === presets.defaultId.value" :class="[tag, 'border border-(--color-outline) text-muted']">DEFAULT</span>
          </span>
          <span class="mt-1 block text-[13px] leading-snug text-muted max-[900px]:hidden">{{ summary(p) }}</span>
        </button>
      </nav>

      <section aria-label="Settings" tabindex="0" class="min-w-0 overflow-y-auto border-e border-default px-7 pt-4 pb-8 -outline-offset-4 max-[1100px]:px-5 [scrollbar-color:var(--ui-border-accented)_transparent] [scrollbar-width:thin]">
        <template v-if="own">
          <label for="preset-name" class="sr-only">Name of this preset</label>
          <input
            id="preset-name" v-model="typed" autocomplete="off" spellcheck="false" maxlength="40"
            class="block h-10 w-full border-0 border-b border-primary bg-transparent px-0.5 font-serif text-[26px] text-highlighted outline-none"
            :aria-invalid="Boolean(nameSays)" aria-describedby="preset-name-says" @input="checkName" @change="rename"
          >
          <p id="preset-name-says" role="alert" class="text-[13px] text-error empty:hidden">{{ nameSays }}</p>
        </template>
        <h3 v-else class="font-serif text-[26px] leading-10 text-highlighted">{{ preset.name }}</h3>
        <p class="mt-1.5 text-[13px] leading-snug text-muted">
          {{ own ? `Changes save as you make them.${picked === presetId() ? ' This video uses it, so it changes too.' : ''}` : `${preset.name} comes with MontCS and stays as it is. Duplicate it to change anything.` }}
        </p>
        <div class="my-3.5 flex flex-wrap gap-2">
          <UButton v-if="picked !== presetId()" class="h-7 text-[13px]" @click="use">Use in this video</UButton>
          <UButton v-if="picked !== presets.defaultId.value" class="h-7 text-[13px]" @click="makeDefault">Make default</UButton>
          <UButton class="h-7 text-[13px]" @click="duplicate(picked)">Duplicate</UButton>
          <UButton v-if="own" class="h-7 text-[13px]" @click="share">Copy to share</UButton>
          <UButton v-if="own" class="h-7 text-[13px] text-error" @click="remove">Delete</UButton>
        </div>
        <PresetEditor :key="picked" :preset="preset" :focus="focus" :locked="!own" pop @change="change" @focus="focus = $event" />
        <p class="mt-3 border-t border-default pt-3 text-[13px] leading-snug text-muted">How long videos are, and in which formats, is in Settings. How CS2 looks while it records, and which clips are captured, are the same for every preset.</p>
      </section>

      <div class="flex min-h-0 min-w-0 flex-col justify-center px-8 py-6 max-[1100px]:px-4">
        <figure class="mx-auto w-full" :style="{ maxWidth: 'calc((100dvh - 260px) * 16 / 9)' }">
          <PresetExample name="still" :caption="caption" :preset="preset" :close="isFeed(focus)" />
          <figcaption class="mt-3 font-serif text-lg leading-snug text-default italic">{{ caption }}.</figcaption>
        </figure>
      </div>
    </div>
  </main>
</template>
