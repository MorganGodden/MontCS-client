<script setup lang="ts">
// A recording or a finished video in the library's column: its picture, and once clicked the video in its place.
const props = defineProps<{ src?: string, picture?: string, label: string, none?: string }>()
const watching = defineModel<boolean>({ required: true })
const { preview, volume } = useMontage()
const video = useTemplateRef<HTMLVideoElement>('video')
const failed = ref(false)
watch(() => props.src, () => { failed.value = false })
watch(video, (now, before) => {
  if (before) release(before)  // each one that is loaded holds a connection
  if (!now) return
  preview.value?.pause()
  now.volume = volume.value  // as loud as the preview: a recording at full volume is very loud
  now.focus()  // the picture that was clicked is gone
})
onBeforeUnmount(() => { if (video.value) release(video.value) })
</script>

<template>
  <p v-if="failed" role="alert" class="grid aspect-video place-items-center rounded-[4px] bg-elevated p-6 text-center text-[13px] text-error">MontCS could not play this file. It may be damaged.</p>
  <video
    v-else-if="watching && src" ref="video" :key="src" :src="src" :aria-label="label" controls autoplay class="mx-auto max-h-105 max-w-full rounded-[4px] bg-black"
    @volumechange="volume = ($event.target as HTMLVideoElement).volume" @error="failed = true"
  />
  <button v-else-if="src" type="button" :aria-label="`Watch ${label}`" class="group relative block w-full cursor-pointer rounded-[4px]" @click="watching = true">
    <LibraryThumb :src="picture" />
    <span class="absolute inset-0 m-auto grid size-12 place-items-center rounded-full bg-black/65 text-highlighted transition-colors group-hover:bg-black/85"><UIcon name="i-lucide-play" class="size-5" /></span>
  </button>
  <LibraryThumb v-else :none="none" />
</template>
