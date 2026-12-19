<script setup lang="ts">
// Over a shelf's list: a box to type in, a menu for each thing to filter by, the order, and how many are left. What is
// in its slot comes first, and stays when there is nothing to filter.
const props = defineProps<{ tools: ReturnType<typeof useShelfList>['tools']['value'] }>()
const now = computed(() => props.tools.now)
const filtered = computed(() => Boolean(now.value.text.trim() || Object.values(now.value.filters).some(Boolean)))
const ALL = 'all of them'  // a menu's value cannot be empty
const pick = (id: string, value: string) => { now.value.filters[id] = value === ALL ? '' : value }
</script>

<template>
  <div v-if="tools.all || $slots.default" class="mb-6">
    <div class="flex flex-wrap items-center gap-2">
      <slot />
      <template v-if="tools.all">
        <UInput v-model="now.text" type="search" :placeholder="`Filter ${tools.name}`" :aria-label="`Filter ${tools.name}`" autocomplete="off" class="w-44" :ui="{ base: 'h-8 text-sm' }" />
        <USelect
          v-for="m in tools.menus" :key="m.id" :model-value="now.filters[m.id] || ALL" :items="[{ label: m.all, value: ALL }, ...m.options.map(o => ({ label: o, value: o }))]"
          :aria-label="`${m.label}: ${now.filters[m.id] || m.all}`" class="h-8 max-w-52 text-sm" :class="{ 'ring-primary': now.filters[m.id] }" :ui="{ content: 'min-w-fit' }"
          @update:model-value="pick(m.id, $event)"
        />
        <USelect
          v-model="now.sort" :items="tools.sorts.map((label, value) => ({ label, value }))" :aria-label="`Order: ${tools.sorts[now.sort]}`"
          icon="i-lucide-arrow-up-down" class="h-8 text-sm" :ui="{ content: 'min-w-fit' }"
        />
      </template>
    </div>
    <div class="mt-2.5 flex min-h-7 items-center gap-3 text-[13px] text-muted">
      <p role="status">{{ filtered ? `${tools.shown} of ${plural(tools.all, tools.name.replace(/(e?)s$/, (_, e) => tools.name === 'matches' ? '' : e), tools.name)}` : '' }}</p>
      <UButton v-if="filtered" class="h-7 text-[13px]" @click="clearFilters(tools.name)">Clear filters</UButton>
    </div>
    <p v-if="tools.all && !tools.shown" class="mt-4 text-muted">None of your {{ tools.name }} fit these filters.</p>
  </div>
</template>
