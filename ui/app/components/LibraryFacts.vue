<script setup lang="ts">
// Facts in the library's column: a name and what it is, a line each. The slot adds rows with links in them.
defineProps<{ rows: [string, string][] }>()
</script>

<template>
  <dl class="grid grid-cols-[88px_minmax(0,1fr)] gap-x-4 gap-y-1.5 text-[13px] leading-relaxed [&_dd]:wrap-anywhere [&_dt]:text-muted">
    <slot />
    <template v-for="[name, what] in rows" :key="name"><dt>{{ name }}</dt><dd>{{ what }}</dd></template>
  </dl>
</template>
