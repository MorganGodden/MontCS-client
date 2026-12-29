// The state of things, in words, for the column's kicker and headline and the masthead's Export (DESIGN.md, States).
import { invoke } from '@tauri-apps/api/core'
import { relaunch } from '@tauri-apps/plugin-process'

export type Next = {
  kind: 'stopped' | 'starting' | 'signin' | 'job' | 'steam' | 'folder' | 'song' | 'matches' | 'short' | 'record' | 'failed' | 'preparing' | 'ready'
  kicker: string
  title: string       // the headline, where the sentence does not stand in for it
  detail: string      // the standfirst
  part: number | null // progress, 0 to 1
  busy: boolean       // progress with no end in sight
  warn: boolean
  go: { label: string, run: () => void } | null  // the column's gold button
  more: { label: string, run: () => void } | null  // a second button: record more, once the video has all it needs
  job: any
  ready: boolean      // Export can run
  sentence: boolean   // the video's sentence shows
}

let next: ComputedRef<Next> | null = null
export function useNextStep() {
  const { state, draft, problem, stopped, clip, start, openStep } = useMontage()
  next ??= computed<Next>(() => {
    const s = state.value, d = draft.value, shots = Boolean(d?.shots.length)
    const job = s?.jobs.find((j: any) => j.state === 'running'), waiting = s?.jobs.filter((j: any) => j.state === 'waiting').length
    const n: Next = { kind: 'starting', kicker: '', title: '', detail: '', part: null, busy: false, warn: false, go: null, more: null, job, ready: false, sentence: false }
    if (stopped.value) return { ...n, kind: 'stopped', kicker: 'Stopped', title: 'MontCS stopped working.', detail: stopped.value, go: { label: 'Restart', run: () => relaunch() } }
    if (!s) return { ...n, kicker: 'Starting', title: 'MontCS is starting.', busy: true }
    if (!s.licensed) {
      // the shell shows its sign-in window instead, so this is seen for a moment, or in a plain browser
      const why = problem.value.includes('license') && !problem.value.startsWith('Enter your license key') ? ` ${problem.value}` : ''
      return { ...n, kind: 'signin', kicker: 'Not signed in', title: 'Sign in to MontCS.', detail: `Enter the license key you were given.${why}`,
        go: '__TAURI_INTERNALS__' in window ? { label: 'Sign in', run: () => invoke('sign_in') } : null }
    }
    if (job) {
      const part = job.fraction
      let detail = `${job.text || 'Working'}.`
      if (job.text?.startsWith('Recording')) detail += ' Leave the CS2 window alone: it closes by itself.'
      if (waiting) detail += ` ${plural(waiting, 'more job')} after this.`
      return { ...n, kind: 'job', kicker: part == null ? job.label : `${job.label} · ${Math.round(part * 100)}%`, title: `${job.label}.`, detail, part, busy: part == null, sentence: shots }
    }
    if (s.steam) return { ...n, kind: 'steam', kicker: 'Steam is missing', title: 'MontCS cannot find Steam.', detail: s.steam, warn: true }
    const gone = s.folders.find((f: any) => f.missing)  // before the rest: without it, songs or matches seem to be gone
    if (gone) {
      return { ...n, kind: 'folder', kicker: 'A folder is missing', title: 'MontCS cannot find your files.', warn: true,
        detail: `${gone.path} is not there. Connect its drive, or pick another folder in Settings.`, go: { label: 'Open Settings', run: () => { openStep.value = 'settings' } } }
    }
    if (!s.songs.length) return { ...n, kind: 'song', kicker: 'Before your first video', title: 'Add a song to start.', detail: 'Your clips are cut to its beat, and everything after it is automatic.' }
    if (!s.matches.length) {
      return { ...n, kind: 'matches', kicker: 'Before your first video', title: 'Get your matches.',
        detail: 'MontCS downloads your recent matchmaking games from Steam, picks your best clips and records them. CS2 opens by itself, so close it first.',
        go: { label: 'Get my matches', run: () => start(true) } }
    }
    if (problem.value || !d) {
      const short = Boolean(d && d.seconds < d.minimum)
      return { ...n, kind: 'short', kicker: short ? 'Not enough clips yet' : 'This video needs a change', title: short ? 'Not enough clips for a video yet.' : 'This video needs a change.',
        detail: problem.value + (short ? ' Play some more matches, then check again. New clips are recorded in CS2 by themselves.' : ''),
        part: Math.min((d?.seconds ?? 0) / (d?.minimum ?? s.minimum), 1), warn: true, sentence: shots, go: { label: 'Check for new matches', run: () => start(true, 'new') } }
    }
    if (d.missing) {
      return { ...n, kind: 'record', kicker: `Needs ${plural(d.missing, 'recording')}`, sentence: true,
        detail: `To finish it, CS2 opens, plays back ${d.missing === 1 ? 'one clip' : `${d.missing} clips`} and closes again. It takes ${minutes(d.record_seconds)}. Close CS2 first and leave its window alone.`,
        go: { label: 'Record clips', run: () => start(false) } }
    }
    const clips = d.shots.filter((x: any) => !x.part)
    const broken = d.shots.flatMap((x: any) => x.failed ? [`${x.part ? `The ${x.part}` : `Clip ${clips.indexOf(x) + 1}`}: ${x.failed}`] : [])
    if (broken.length) {
      return { ...n, kind: 'failed', kicker: `${plural(broken.length, 'clip')} cannot be shown`, sentence: true, warn: true,
        detail: `${broken.join(' ')} Click a clip below to film it another way or remove it, or try again with CS2 closed.`, go: { label: 'Try again', run: () => start(false) } }
    }
    if (!d.shots.every((x: any) => x.video && clip(x.id)?.ready)) return { ...n, kind: 'preparing', kicker: 'Preparing the preview', busy: true, sentence: true, detail: 'It plays here in a moment.' }
    const again = clips.filter((x: any) => clip(x.id).reused).length, all = again === clips.length
    const spare = s.clips.filter((c: any) => c.captured && !c.recorded && !c.used && !c.failed), took = 30 * new Set(spare.map((c: any) => c.demo)).size + 6 * spare.reduce((t: number, c: any) => t + c.seconds, 0)
    return { ...n, kind: 'ready', kicker: `Ready to export · ${clock(d.seconds)}`, ready: true, sentence: true,
      more: spare.length ? { label: `Record ${plural(spare.length, 'more clip')}`, run: () => start(false, 'all') } : { label: 'Check for new matches', run: () => start(true, 'new') },
      detail: all ? 'All of these clips are already in finished videos, but none of those are published. Try another song or preset, or get new matches from the library.'
        : 'It is ready. Play it through, then export it at the top. Change any underlined word, or click a clip below to change just that clip.'
          + (again ? ` ${again} of the ${clips.length} clips are also in finished videos you haven't published.` : '')
          + (spare.length ? ` ${spare.length === 1 ? 'One more clip is' : `${spare.length} more clips are`} not recorded yet: ${minutes(took)} in CS2, for this video or the next.` : '') }
  })
  return next
}
