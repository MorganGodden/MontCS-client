// Sorting and filtering a shelf of the library (DESIGN.md, The library). What is picked stays while the app is open.
import type { Shelf } from './useMontage'

export type Filter = { id: string, label: string, all: string, of: (x: any) => string | string[] }  // of: what of it a thing is; all: the choice for any
export type Sort = { label: string, by: (a: any, b: any) => number }
type Now = { text: string, sort: number, filters: Record<string, string> }

const kept = reactive<Record<Shelf, Now>>({
  exports: { text: '', sort: 0, filters: {} }, clips: { text: '', sort: 0, filters: {} },
  songs: { text: '', sort: 0, filters: {} }, matches: { text: '', sort: 0, filters: {} },
})
export function clearFilters(name: Shelf) { Object.assign(kept[name], { text: '', filters: {} }) }

/** A shelf's things as sorted and filtered, and what LibraryTools shows for it. words: the text of a thing that typing finds. */
export function useShelfList(name: Shelf, things: () => any[], words: (x: any) => unknown[], filters: Filter[], sorts: Sort[]) {
  const now = kept[name]
  const of = (f: Filter, x: any) => [f.of(x)].flat()
  const menus = computed(() => filters.map(({ id, label, all, ...f }) => {
    const value = now.filters[id], found = new Set(things().flatMap(x => of({ id, label, all, ...f }, x)))
    if (value) found.add(value)  // still picked when the last one of it is gone
    return { id, label, all, options: [...found].sort((a, b) => a.localeCompare(b, undefined, { numeric: true })) }
  }).filter(m => m.options.length > 1 || now.filters[m.id]))
  const shown = computed(() => {
    const typed = now.text.toLowerCase().split(/\s+/).filter(Boolean)
    return things().filter((x) => {
      const text = words(x).flat().join(' ').toLowerCase()
      return typed.every(t => text.includes(t)) && filters.every(f => !now.filters[f.id] || of(f, x).includes(now.filters[f.id]!))
    }).sort(sorts[now.sort]!.by)
  })
  const tools = computed(() => ({ name, now, menus: menus.value, sorts: sorts.map(s => s.label), shown: shown.value.length, all: things().length }))
  return { shown, tools }
}
