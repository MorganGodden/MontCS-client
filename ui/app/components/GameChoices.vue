<script setup lang="ts">
// How CS2 looks while it records (game.py): the setup window's Game step. It says which choice was touched last, for the
// example beside it.
const game = defineModel<Game>({ required: true })
const emit = defineEmits<{ show: [example: string, label: string] }>()
function set(key: keyof Game, value: any, label: string) {
  game.value = { ...game.value, [key]: value }
  emit('show', gameExample(key, value), label)
}
const row = 'grid cursor-pointer grid-cols-[15px_minmax(0,1fr)] gap-x-2.5 rounded-md px-2 py-1 -mx-2 transition-colors hover:bg-accented'
const box = 'mt-0.75 size-[15px] shrink-0 accent-(--color-gold-400)'
const legend = 'float-left w-full pb-1.5 font-mono text-[11px] tracking-[.14em] text-muted uppercase'
const group = 'm-0 mb-3 min-w-0 border-0 border-t border-default p-0 pt-3'
</script>

<template>
  <div>
    <fieldset v-for="[key, name, options] in GAME_PICKS" :key="key" :class="group">
      <legend :class="legend">{{ name }}</legend>
      <div class="clear-left">
        <label v-for="[value, label, desc] in options" :key="value" :class="row">
          <input type="radio" :name="`game-${key}`" :checked="game[key] === value" :class="box" @change="set(key, value, label)">
          <span :class="game[key] === value ? 'font-medium text-highlighted' : ''">{{ label }}</span>
          <span class="col-start-2 text-[13px] leading-snug text-muted">{{ desc }}</span>
        </label>
      </div>
    </fieldset>
    <fieldset :class="group">
      <legend :class="legend">Light</legend>
      <div class="clear-left">
        <label :class="row">
          <input type="checkbox" :checked="game.glow" :class="box" @change="set('glow', !game.glow, game.glow ? 'No glow' : 'Glow')">
          <span :class="game.glow ? 'font-medium text-highlighted' : ''">Glow</span>
          <span class="col-start-2 text-[13px] leading-snug text-muted">Bright lights and muzzle flashes spill into the picture.</span>
        </label>
      </div>
    </fieldset>
  </div>
</template>
