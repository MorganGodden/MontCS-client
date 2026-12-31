<script setup lang="ts">
// The one progress bar (DESIGN.md, Progress): a slim bar along the bottom of every page while MontCS does something, and
// a title card over the whole window while the person has to wait for it.
const doing = useDoing()
const slim = computed(() => doing.value?.blocks ? null : doing.value)
// what the card shows stays while it fades out
const card = computed<Doing | null>(before => doing.value?.blocks ? doing.value : before ?? null)
const percent = (d: Doing) => d.fraction == null ? '' : `${Math.round(d.fraction * 100)}%`
const title = useTemplateRef<HTMLElement>('title')
// not Cancel, which the component would pick: an Enter meant for the button before would press it
const focus = (e: Event) => { e.preventDefault(); title.value?.focus() }
const big = 'font-serif text-[96px] leading-[.98] tracking-[-.02em] max-[1100px]:text-[68px] max-[860px]:text-[52px]'
</script>

<template>
  <section v-if="slim" id="progress" aria-label="What MontCS is doing" class="relative z-60 shrink-0 bg-elevated">
    <ProgressRail :label="slim.label" :fraction="slim.fraction" class="h-1" />
    <div class="flex h-11 items-center gap-4 px-8 text-[13px]">
      <p role="status" class="flex min-w-0 flex-1 items-baseline gap-3">
        <span class="max-w-[60%] shrink-0 truncate font-medium text-highlighted">{{ slim.label }}</span>
        <span class="truncate text-muted">{{ slim.text }}{{ slim.more ? `. ${plural(slim.more, 'more job')} after this` : '' }}</span>
      </p>
      <span class="shrink-0 font-mono text-xs text-muted tabular-nums">{{ [percent(slim), slim.left].filter(Boolean).join(' · ') }}</span>
      <UButton v-if="slim.cancel" class="h-7" :disabled="slim.cancelling" :aria-label="`Cancel: ${slim.label}`" @click="slim.cancel()">Cancel</UButton>
    </div>
  </section>
  <UModal
    :open="Boolean(doing?.blocks)" fullscreen :dismissible="false" :title="card?.title" :description="card?.note || card?.text"
    :content="{ onOpenAutoFocus: focus }" :ui="{ content: 'divide-none bg-default' }"
  >
    <template #content>
      <template v-if="card">
        <img v-if="card.picture" :src="card.picture" alt="" class="absolute inset-0 size-full object-cover opacity-55">
        <div v-if="card.picture" class="absolute inset-0 bg-linear-to-t from-(--ui-bg) from-20% via-(--ui-bg)/70 via-50% to-(--ui-bg)/10" />
        <div class="relative ps-4.5 pt-0.5"><TheSignature :width="160" label="" /></div>
        <div class="relative flex min-h-0 flex-1 flex-col justify-end px-16 pb-10 max-[860px]:px-8 max-[860px]:pb-7">
          <p class="mb-4 min-h-4 font-mono text-[11px] tracking-[.14em] text-default uppercase">{{ card.left }}</p>
          <div class="flex items-end justify-between gap-10">
            <h2 ref="title" tabindex="-1" class="text-balance text-highlighted outline-none!" :class="big">{{ card.title }}</h2>
            <span class="text-primary tabular-nums" :class="big">{{ percent(card) }}</span>
          </div>
          <div class="mt-8 flex min-h-13 items-center justify-between gap-8 max-[860px]:mt-5">
            <p role="status" class="max-w-[70ch] text-base leading-relaxed text-pretty text-default"><span class="text-highlighted">{{ card.text }}.</span> {{ card.note }}</p>
            <UButton v-if="card.cancel" class="h-11 shrink-0 px-6 text-highlighted" :disabled="card.cancelling" @click="card.cancel()">{{ card.cancelling ? 'Cancelling' : 'Cancel' }}</UButton>
          </div>
        </div>
        <ProgressRail :label="card.label" :fraction="card.fraction" class="relative h-1.5" />
      </template>
    </template>
  </UModal>
</template>
