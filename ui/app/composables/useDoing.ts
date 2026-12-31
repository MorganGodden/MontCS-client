// What MontCS is doing right now, for the one progress bar (DESIGN.md, Progress): a job of the engine (submit in app.py),
// or something this page does itself (own in useMontage: copying a file in, saving a video, an update).
export type Doing = {
  label: string            // the slim bar's: "Adding your song"
  title: string            // the title card's headline
  text: string             // what it is at
  note: string             // what the person should know while they wait
  fraction: number | null  // of all of it, 0 to 1; null: nobody knows how long it takes
  left: string             // the time left, in words
  blocks: boolean          // nothing else can be done meanwhile: the title card
  cancel: (() => void) | null
  cancelling: boolean
  more: number             // other jobs after this one
  picture: string | null   // a clip's, behind the title card
}

const NOTES: Record<string, string> = {
  start: 'CS2 runs by itself. Leave its window alone: it closes when it is done.',
  again: 'CS2 runs by itself. An old recording stays until its new one is there.',
  export: 'It opens in your library when it is done.',
  move: 'Your files stay where they are until all of them are copied.',
}
const lower = (s: string) => s.replace(/^./, c => c.toLowerCase())
const upper = (s: string) => s.replace(/^./, c => c.toUpperCase())
const timeLeft = (s: number) => s < 8 ? 'A moment left' : s < 55 ? `${Math.ceil(s / 10) * 10} seconds left` : `${upper(minutes(s))} left`

let doing: ComputedRef<Doing | null> | null = null
export function useDoing() {
  const { state, own, clip, api, act, refresh } = useMontage()
  doing ??= computed<Doing | null>(() => {
    const jobs = (state.value?.jobs ?? []).filter((j: any) => ['waiting', 'running'].includes(j.state)), now = jobs.find((j: any) => j.state === 'running')
    // one that blocks shows from the moment it is asked for, also while it waits for another
    const job = now?.blocks ? now : jobs.find((j: any) => j.blocks) ?? now ?? jobs[0]
    const mine = [...own.values()].find(o => o.blocks || !job?.blocks)
    if (mine) return { title: `${mine.label}.`, note: '', left: '', blocks: false, cancelling: false, more: 0, picture: null, ...mine }
    if (!job) return null
    const at = job.at, shown = at?.clip && clip(at.clip), waits = job.state === 'waiting' && now
    // behind a recording: the clip that came in last; behind an export: the clip it is at
    const last = job.kind === 'export' ? shown : at?.count ? state.value.clips.filter((c: any) => c.recorded).sort((a: any, b: any) => b.made - a.made)[0] : null
    return {
      label: job.label, blocks: job.blocks, cancelling: job.cancelling, fraction: job.fraction,
      title: at?.count ? `Recording ${inWords(at.count)} ${at.count === 1 ? 'clip' : 'clips'}${job.kind === 'again' ? ' again' : ''}.` : `${job.label}.`,
      text: job.cancelling ? at?.count ? 'Closing CS2 and putting your settings back' : 'Stopping'
        : waits ? `It starts after this: ${lower(now.label)}`
        : at?.count && shown ? `Clip ${at.number} of ${at.count}: ${at.cam ? 'the gun cam of ' : ''}${lower(headline(shown)).replace(/\.$/, '')}`
        : job.text || 'Starting',
      note: job.cancelling || waits || (['start', 'again'].includes(job.kind) && !at?.count) ? '' : NOTES[job.kind] ?? '',  // CS2's only while it runs
      left: job.left == null || job.cancelling ? '' : timeLeft(job.left),
      cancel: job.stops ? () => act(async () => { await api(`/jobs/${job.id}/cancel`, { method: 'POST' }); await refresh() }) : null,
      more: jobs.length - 1, picture: last?.recorded ? thumbUrl('clips', last.file, last.made) + '&large=1' : null,
    }
  })
  return doing
}
