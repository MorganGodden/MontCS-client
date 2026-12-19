<script setup lang="ts">
defineProps<{ label: string, accept: string, multiple?: boolean }>()
const emit = defineEmits<{ pick: [files: File[]] }>()
const input = useTemplateRef('input')
function picked(e: Event) {
  const box = e.target as HTMLInputElement
  emit('pick', [...box.files!]); box.value = ''
}
</script>

<template>
  <UButton icon="i-lucide-upload" class="h-10 px-4" @click="input?.click()">{{ label }}</UButton>
  <input ref="input" type="file" class="hidden" :accept="accept" :multiple="multiple" @change="picked">
</template>
