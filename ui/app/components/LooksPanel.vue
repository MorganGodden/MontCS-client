<script setup lang="ts">
// The Looks slideover (DESIGN.md, Looks): every look, which one this video has and which is the default, and the
// person's own to edit, copy, share and delete. MontCS's own, Velocity and Cinematic, carry the MontCS tag: they keep
// their names, and are never changed or deleted, only duplicated. No two looks share a name. Editing one shows each
// setting on the sample clip, as in the setup window; changes save as they are made, and the video follows. A look is
// shared as a code to paste: "Copy to share", and "Add a look someone shared".
const { choice, lookId, setLook, plan, act } = useMontage()
const looks = useLooks()
const editing = ref<string | null>(null)
const focus = ref<string | null>(null)
const look = computed(() => editing.value ? looks.mine.value[editing.value] : undefined)
const typed = ref('')  // the name as typed, which may not be one the look can have (yet)
watch(() => look.value?.name, name => { typed.value = name ?? '' })
const nameSays = ref('')  // why the name typed cannot be kept
watch(editing, () => { nameSays.value = '' })
/** Says as it is typed whether a name can be kept: not empty, not MontCS's, not another look's. */
const checkName = () => { nameSays.value = looks.nameSays(typed.value, editing.value) }
/** A new name, kept once it can be. */
function rename() {
  const name = typed.value.trim().replace(/\s+/g, ' ')
  nameSays.value = looks.nameSays(name, editing.value)
  if (!nameSays.value) change({ ...look.value, name })
}

// --- Sharing: a look as a code to paste
const toast = useToast()
async function share(id: string) {
  const l = looks.get(id)!
  try {
    await navigator.clipboard.writeText(shareCode(l))
    toast.add({ title: `${l.name} is copied`, description: 'Send it to someone: they add it under Looks, with "Add a look someone shared".' })
  } catch { toast.add({ title: `MontCS could not copy ${l.name}. Try again.`, color: 'error', duration: 12000 }) }
}
const sharing = ref(false), code = ref(''), sharedSays = ref('')
function addShared() {
  try {
    const id = looks.addShared(code.value)
    toast.add({ title: `${looks.get(id)!.name} is one of your looks now` })
    sharing.value = false; code.value = ''; sharedSays.value = ''
  } catch (e: any) { sharedSays.value = e.message }
}
watch(look, l => { if (editing.value && !l) editing.value = null })  // deleted elsewhere

let soon: ReturnType<typeof setTimeout> | undefined
/** A change to the look this video has plans it again, once the person stops for a moment (the server limits plans). */
function change(next: any) {
  looks.save(editing.value!, next)
  clearTimeout(soon)
  if (editing.value === lookId()) soon = setTimeout(plan, 400)
}
function use(id: string) { setLook(id === looks.defaultId.value ? null : id) }
function makeDefault(id: string) {
  const used = lookId()
  looks.setDefault(id)
  if (used !== lookId()) plan()
}
function edit(id: string) { editing.value = id; focus.value = null }
const duplicate = (id: string) => edit(looks.copy(id))
const remove = (id: string) => act(async () => {
  const l = looks.get(id)!
  if (!confirm(`Delete ${l.name}? Videos you made with it stay as they are. What uses it now gets Velocity.`)) return
  const before = lookId()
  looks.remove(id)
  editing.value = null
  if (choice.look === id) setLook(null)  // this video had it: the default now
  else if (before !== lookId()) plan()  // it was the default: Velocity now
})
const figure = computed(() => {
  const l = look.value
  if (!l) return null
  const c = CONTROLS.find(x => x.id === focus.value)
  return { name: c ? exampleFor(c.id, l) : 'look-velocity', caption: c ? `${c.label}: ${says(c, l).toLowerCase()}` : l.name }
})
</script>

<template>
  <div v-if="!look">
    <ul class="border-b border-default">
      <li v-for="{ id, look: l, own } in looks.all.value" :key="id" class="grid grid-cols-[112px_minmax(0,1fr)] gap-x-4 border-t border-default py-4">
        <div aria-hidden="true" class="aspect-video rounded-[4px] bg-[radial-gradient(90%_120%_at_50%_45%,#7a6448,#4a3b2c_55%,#1b1612)]" :style="{ filter: lookFilter(l).filter }" />
        <div class="min-w-0">
          <div class="flex flex-wrap items-center gap-2.5">
            <h3 class="font-serif text-[22px] leading-tight text-highlighted">{{ l.name }}</h3>
            <MontcsTag v-if="!own" />
            <span v-if="id === lookId()" class="rounded-[2px] bg-primary px-1.5 font-mono text-[10px] leading-4 font-medium tracking-[.1em] text-[#0d0d0c]">IN THIS VIDEO</span>
            <span v-if="id === looks.defaultId.value" class="rounded-[2px] border border-(--color-outline) px-1.5 font-mono text-[10px] leading-4 font-medium tracking-[.1em] text-muted">DEFAULT</span>
          </div>
          <p class="mt-1 text-[13px] leading-snug text-muted">{{ summary(l) }}</p>
          <div class="mt-2.5 flex flex-wrap gap-2">
            <UButton v-if="id !== lookId()" class="h-7 text-[13px]" @click="use(id)">Use in this video</UButton>
            <UButton v-if="id !== looks.defaultId.value" class="h-7 text-[13px]" @click="makeDefault(id)">Make default</UButton>
            <UButton v-if="own" class="h-7 text-[13px]" :aria-label="`Edit ${l.name}`" @click="edit(id)">Edit</UButton>
            <UButton class="h-7 text-[13px]" :aria-label="`Duplicate ${l.name}`" @click="duplicate(id)">Duplicate</UButton>
            <UButton v-if="own" class="h-7 text-[13px]" :aria-label="`Copy to share: ${l.name}`" @click="share(id)">Copy to share</UButton>
            <UButton v-if="own" class="h-7 text-[13px] text-error" :aria-label="`Delete ${l.name}`" @click="remove(id)">Delete</UButton>
          </div>
        </div>
      </li>
    </ul>
    <div class="mt-4.5 flex items-center gap-4">
      <UButton variant="outline" class="h-10 px-4 text-highlighted ring-(--color-outline)" @click="duplicate(lookId())">New look</UButton>
      <span class="text-[13px] text-muted">A copy of the look this video uses, to change.</span>
    </div>
    <UButton v-if="!sharing" class="mt-3 h-7 text-[13px]" @click="sharing = true">Add a look someone shared</UButton>
    <form v-else class="mt-4 grid gap-2" @submit.prevent="addShared">
      <label for="shared-look" class="text-[13px] text-muted">Paste the look someone shared with you</label>
      <textarea
        id="shared-look" v-model="code" rows="3" spellcheck="false" autocomplete="off" :aria-invalid="Boolean(sharedSays)" aria-describedby="shared-look-says"
        class="w-full resize-y rounded-[4px] border border-accented bg-default p-2 font-mono text-xs text-highlighted outline-none focus-visible:border-primary"
      />
      <p id="shared-look-says" role="alert" class="text-[13px] text-error empty:hidden">{{ sharedSays }}</p>
      <div class="flex items-center gap-3">
        <UButton type="submit" variant="outline" class="h-10 px-4 text-highlighted ring-(--color-outline)" :disabled="!code.trim()">Add look</UButton>
        <UButton class="h-10 px-4" @click="sharing = false; code = ''; sharedSays = ''">Cancel</UButton>
      </div>
    </form>
    <p class="mt-3.5 text-[13px] text-dimmed">Velocity and Cinematic are MontCS's own: they can't be renamed, changed or deleted. Duplicate one to make it yours. Your looks are kept with your clips and videos.</p>
  </div>

  <div v-else>
    <BackButton class="mb-3" @click="editing = null">Back to all looks</BackButton>
    <label for="look-name" class="sr-only">Name of this look</label>
    <input
      id="look-name" v-model="typed" autocomplete="off" spellcheck="false" maxlength="40"
      class="mt-1 block h-10 w-full border-0 border-b border-primary bg-transparent px-0.5 font-serif text-[26px] text-highlighted outline-none"
      :aria-invalid="Boolean(nameSays)" aria-describedby="look-name-says" @input="checkName" @change="rename"
    >
    <p id="look-name-says" role="alert" class="text-[13px] text-error empty:hidden">{{ nameSays }}</p>
    <p class="mt-1.5 text-[13px] text-muted">Changes save as you make them.{{ editing === lookId() ? ' This video uses it, so it changes too.' : '' }}</p>
    <figure v-if="figure" class="m-0 mt-3.5">
      <ExampleVideo :name="figure.name" :label="`Example: ${figure.caption}.`" :look="DRAWN.includes(focus as any) ? look : undefined" :sound="focus === 'shots'" />
      <figcaption class="mt-2 font-serif text-[17px] italic text-default">{{ figure.caption }}, in {{ look.name }}.</figcaption>
    </figure>
    <div class="mt-3">
      <LookEditor :look="look" :focus="focus" @change="change" @focus="focus = $event" />
    </div>
    <div class="mt-4 flex items-center gap-3 border-t border-default pt-4">
      <UButton variant="outline" class="h-10 px-4 text-highlighted ring-(--color-outline)" @click="editing = null">Done</UButton>
      <UButton class="h-10 px-4" @click="duplicate(editing!)">Duplicate</UButton>
      <UButton class="ms-auto h-10 px-4 text-error" @click="remove(editing!)">Delete this look</UButton>
    </div>
  </div>
</template>
