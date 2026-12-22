<script setup lang="ts">
// Before the first video: what happens, in order, with where you are now (DESIGN.md, States).
const next = useNextStep()
const now = computed(() => next.value.kind === 'song' ? 0 : 1)
const steps = [
  { title: 'Add a song', text: 'Your clips are cut to its beat. Search for one on the right, use a file, or drop one on this window.' },
  { title: 'Get your matches', text: 'MontCS downloads your recent matchmaking games from Steam, picks your best clips and records them. CS2 opens by itself, so close it first.' },
  { title: 'Play it, then export', text: 'Change the song, the preset or the clips if you like. It all shows up right away.' },
]
</script>

<template>
  <!-- it scrolls in a small window, so it takes the focus for the arrow keys -->
  <div role="region" aria-labelledby="first-steps" tabindex="0" class="flex min-h-0 flex-1 items-center-safe justify-center overflow-y-auto">
    <div class="w-full max-w-130">
      <h3 id="first-steps" class="mb-5.5 font-mono text-[11px] tracking-[.14em] text-muted uppercase">From your matches to a video</h3>
      <ol class="border-b border-default">
        <li
          v-for="(s, i) in steps" :key="s.title" :aria-current="i === now ? 'step' : undefined"
          class="grid grid-cols-[64px_minmax(0,1fr)] gap-4 border-t py-4.5" :class="i === now ? 'border-primary' : 'border-default'"
        >
          <span aria-hidden="true" class="font-serif text-[44px] leading-[.9]" :class="i === now ? 'text-primary' : 'text-(--color-outline)'">0{{ i + 1 }}</span>
          <span>
            <strong class="block font-serif text-[26px] leading-tight font-normal" :class="i === now ? 'text-highlighted' : 'text-default'">
              {{ s.title }}<span v-if="i === now" class="ms-2 font-sans text-xs tracking-[.14em] text-muted uppercase">now</span>
            </strong>
            <span class="mt-1 block text-muted">{{ s.text }}</span>
          </span>
        </li>
      </ol>
    </div>
  </div>
</template>
