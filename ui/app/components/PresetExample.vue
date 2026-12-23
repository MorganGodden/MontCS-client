<script setup lang="ts">
// The example beside the preset editor (DESIGN.md, Presets), for the setting the person is on: a loop, an image with all
// its pictures, or the preset drawn on a still. name: from exampleFor (utils/examples.ts). A click shows the clip before
// any of it, until the next click or until the pointer or the focus leaves. close: the still moves in on the killfeed.
import type { Preset } from '~/utils/presets'
const props = defineProps<{ name: string, caption: string, preset: Preset, close?: boolean }>()
const still = matchMedia('(prefers-reduced-motion: reduce)').matches
const before = ref(false)
watch(() => props.name, () => { before.value = false })
const name = computed(() => before.value ? beforeOf(props.name)! : props.name)
const label = computed(() => before.value ? 'Example: the clip before the preset.' : `Example: ${props.caption}.`)
</script>

<template>
  <div v-if="!beforeOf(props.name)" class="mx-auto max-w-120">
    <ExampleLoop :key="name" :name="name" :still="still" :tags="['OFF', 'ON']" :label="label" />
  </div>
  <div v-else class="group relative isolate" @mouseleave="before = false" @focusout="before = false">
    <PresetStill v-if="name === 'still'" :preset="before ? plain(preset) : preset" :label="label" :close="close" />
    <ExampleLoop v-else-if="name.startsWith('move-')" :key="name" :name="name" :still="still" :label="label" />
    <ExampleVideo v-else :name="name" :label="label" :sound="name === 'effect-shots-on'" />
    <!-- under the example's own buttons (z-10), which a button around it could not hold -->
    <button type="button" aria-label="Show before" :aria-pressed="before" class="absolute inset-0 z-1 cursor-pointer rounded-[4px]" @click="before = !before" />
    <span v-if="before" aria-hidden="true" class="pointer-events-none absolute top-2.5 right-2.5 z-2 rounded-[2px] bg-primary px-1.5 font-mono text-[10px] leading-4 font-medium tracking-[.1em] text-[#0d0d0c]">BEFORE</span>
    <span aria-hidden="true" class="pointer-events-none invisible absolute bottom-2.5 left-2.5 z-2 rounded-[2px] bg-[#0d0d0c]/85 px-2 py-0.5 text-xs text-highlighted group-focus-within:visible group-hover:visible">Click for {{ before ? 'after' : 'before' }}</span>
  </div>
</template>
