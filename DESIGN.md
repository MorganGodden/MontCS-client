# MontCS design

How MontCS screens are designed and built. A new screen, part or state starts here. If what you need is not
here, add it here first, with the reason, in the same pull request. That way the next person finds it.

The direction is **editorial**: the app reads like a magazine page about your video, not like a control panel. The
page (`ui/`) is built to it. The design canvas holds the boards: the editor when ready, while recording and on first
run, these foundations, the signature, and the gold buttons that were tried (the page uses F, "Gold edge"). An
earlier, denser "editor" pass is kept on the canvas for comparison. [What the move changed](#what-the-move-changed),
at the end, lists what changed from the page before.

Contents: [Principles](#principles) · [Layout](#layout) · [The sentence](#the-sentence) · [Presets](#presets) ·
[The setup window](#the-setup-window) · [The library](#the-library) · [Tokens](#tokens) · [The signature](#the-signature) · [Parts](#parts) ·
[States](#states) · [Words](#words) ·
[Accessibility](#accessibility) · [The axe check](#the-axe-check) · [Making a change](#making-a-change) ·
[What the move changed](#what-the-move-changed)

## Principles

1. **Ink, paper and gold.** Everything around the picture is warm ink and paper, and gold is the interface's one
   colour: the signature, the one button, and where you are. The footage brings the rest.
2. **Type leads.** A serif tells the story: the video, as a sentence. A plain sans does the work, and a mono counts.
   Lines divide the page. Boxes are only for the picture and for things that float.
3. **Say it as a sentence.** The video is described in one sentence, and its settings are words in it. More detail
   is always one step further in, never all at once ([The sentence](#the-sentence)).
4. **One next step.** Every state says in plain words what is happening and what to do next. It has at most one
   gold button: Export video in the masthead, or, before there is a video, the step's own button in the column.
   Every other action is an outline button, and the way back is a gold-tinted one. Only the masthead's places and the
   words of a sentence are bare words.
5. **Every state is designed.** Each screen is drawn and built for each state in [States](#states), not only for
   the ready one.
6. **No platform by default.** MontCS makes videos for TikTok, YouTube Shorts and others. Anything that belongs to
   one platform, such as safe zones, is a view option. It is off until chosen, and never part of the layout.
7. **Accessible as built.** WCAG 2.2 AA. axe checks it on every pull request ([The axe check](#the-axe-check)), and
   a keyboard pass checks what axe cannot.

## Layout

### The editor

| Region | Size | Element | Holds |
|---|---|---|---|
| Masthead | 72px high | `<header>`, the signature as the `<h1>` | the signature, "Video No. 4" in gold, Undo my changes · Library, Presets, Settings as text buttons · **Export video** |
| Stage | the rest of the width | `<main>` | the picture(s), then one row: the figure caption, and play, time, volume, View |
| Column | 440px wide | `<aside aria-label="Your video">`, scrolls on its own | the kicker, the sentence, its choices, the standfirst |
| Timeline | 192px high, full width | `<section aria-labelledby>` | a 42px bar (count, how many older recordings there are and "Record them again", Add a spare clip, Reset transitions, Key), the ruler, the Clips lane, the Song lane |

- Everything is on one surface, ink. 1px rules split the regions. There are no padding wrappers or cards around
  regions, and nothing in a region is boxed again.
- The column's kicker carries the state of the video ("Ready to export · 1:04"). What MontCS is doing is in the
  [progress bar](#progress), and nowhere else.
- Every format being exported shows at once. They sit side by side, fitted into the stage, at their own shapes.
  They never make the window or another region wider.
- The figure caption names the clip under the playhead in serif italic ("FIG. 4/12 Four kills with the M4A1-S,
  Ancient, round 18"). It is the text alternative for the picture, which is a canvas.
- All timeline lanes share one time scale, the video's. Lane labels are serif italic ("Clips", "Song").
- The drop sits on the drop clip. Dragging the Song lane slides the song under the clips, a bar at a time; with the
  lane focused, ← and → do the same.

### Window sizes

- The default window is 1360×900, or smaller to fit the screen's work area (`fitting` in `src-tauri/src/main.rs`), and the smallest is 720×560 (`src-tauri/tauri.conf.json`). Check every change at
  1360×900, 1920×1080 and 720×560.
- The setup window opens at 960×640, or smaller in the same way, and is never smaller than 760×540
  (`open_setup` in `src-tauri/src/main.rs`). Check it at both. Under 900px wide it leaves out the "Your defaults"
  kicker, and under 860px the columns pad 24.
- Under 1100px wide, the column narrows to 360px and pads 32; the sentence drops to 40px and a clip's headline to 32.
- Under 860px, the column narrows to 312px and pads 24; the sentence is 34px, a clip's headline 28 and its sentence
  22. The masthead leaves out "Video No.". The stage and the column stay side by side, so the sentence is always in
  view; the column and the first-run steps scroll, and a word's choices scroll into view when they open.

### Other surfaces

| Surface | For | Never for |
|---|---|---|
| A page in the editor's place, under the masthead ([The library](#the-library), [Presets](#presets)) | what needs room: looking through what MontCS keeps, and making presets | changing the video being edited |
| Slideover (`USlideover`, 560px, serif title) | the app's own options: Settings | changing the video being edited |
| Menu (`UDropdownMenu`) | options set rarely: View › Safe zones, Full screen | anything needed to finish a video |
| Toast (`UToast`) | results: an export is done, an update is ready (and its download) | errors that need an action (they go in the column) |
| Small window (prompt, sign-in) | one question or one form: the signature, one sentence, one gold button | more than one task |
| Medium window (setup, 960×640 down to 760×540) | setting the defaults for every video: the preset, gone through a step at a time, then what is recorded, with examples ([The setup window](#the-setup-window)) | anything about one video |

## The sentence

A video's settings come in two layers, one step further in, in the same column. Nobody sees more than they asked for.

1. **The sentence.** The video in one sentence, in the serif. Each underlined word is a setting.
   - The video: "A **1:04** cut of **12 clips** in **Velocity**, set to **Night Drive**." Length, clips, preset,
     song. The preset comes after the clips, so that any preset's name reads in it, the person's own too ("…in Night
     ops…").
   - A clip, once clicked in the timeline, gets its own headline and sentence: "Four kills with the M4A1-S, on
     Ancient, round 18." "It comes in with **a dissolve**, filmed **in first person**, with big kill messages
     **off**." Transition in, camera, big kill messages. "Back to the whole video" goes back.
2. **The choices.** A word opens its choices right under the sentence, below an accent rule. They push the rest down
   and never float over it. The open word turns italic, and its underline turns to the accent.
   - One word is open at a time. Picking a choice applies it and closes the choices; Escape closes them too.
   - There are two to six choices, one line each, with at most one more line of description. A longer list of
     short choices (lengths, transitions) takes two columns.
   - The list may end with one link further in: Your presets; Change your default in Settings;
     Open the library.

Speed, effects and transitions made from your clips are not set one by one for a video: they are its
[preset](#presets). The default length and the formats, which are for every video, and the app's own options, such as
running in the background, are in Settings.

Rules:

- A sentence has at most four words to change. They are values and nouns ("Velocity", "12 clips"), never
  verbs.
- The sentence must read as plain English with every possible choice in it. Write the word for the sentence: "It
  comes in with a white flash", not "It comes in White flash". A choice's label may leave out what its legend
  already says ("Comes in" › "White flash"), and "Automatic" says what it is now ("Now a dissolve.").
- A clip's tags (headshot, wallbang) go in its kicker: "Clip 4 of 12 · headshot".
- Where a new setting goes depends on how often it changes:
  - in most videos: a word in a sentence;
  - rarely, or for one platform: a menu;
  - for every video, once: the setup window, or Settings for the app's own options;
  - how every video is made: in the preset ([Presets](#presets)).
- A setting lives in one layer only. Never repeat a word's choices elsewhere in the column.

## Presets

A preset is all a video is made with, together and named: speed, effects, transitions, gun cam, colour, light, detail,
sound, and the killfeed. There are MontCS's two, **Velocity** and **Cinematic**, and as many of
the person's own as they make. Outside it, and the same for every preset, are only the video length and the
formats (Settings), the clips to capture, and how CS2 looks while it records (Game): the last two are about recordings,
which all videos share. A new
setting of the finished video goes into the preset, never beside it.

- **MontCS's own:** Velocity and Cinematic carry the MontCS tag wherever presets are listed (the Presets page, the
  preset word's choices, the setup window's Preset step): mono 10, caps, accent text on a Strong rule edge, so it reads
  apart from IN THIS VIDEO (accent fill) and DEFAULT (Outline edge). Their names are reserved: none of one's own
  may take one, in any case or spacing. The name field then says "Velocity and Cinematic are MontCS's own presets. Give
  yours another name." in Error, with `aria-invalid`, and nothing is kept until it changes. They are never renamed,
  changed or deleted, only duplicated; the engine refuses one of one's own under their names too.
- **Where:** the preset word in the video's sentence picks one for this video. Its choices are every preset, each with a
  one-line summary ("Snap speed · strong zoom · shake · white flashes · lively cuts · gun cam from the kill");
  the default one says "Your default.", and the link further in is "Your presets". The next video goes back to the
  default, as with length.
- **The Presets page** (masthead, "Presets") takes the editor's place, as [the library](#the-library) does, and "Back to
  your video" leaves it. Three columns that scroll on their own: every preset, 272px, the picked one with an accent edge
  and `aria-current`, its tags and summary; its settings, 340 to 420px; and a picture of it, the still with the preset
  drawn on it, as large as fits, 16:9, in the middle of what is left, always in view. The still is the moment of a kill,
  so it shows the zoom and the white flash at their strongest too, and sharpening: whatever a picture can show is shown
  on it, others’ kills and clan tags too: for those two it moves in on the killfeed (2.4 times, at once with reduced motion). It is never a video: a setting that only a loop can show, because it moves or sounds (speed, shake, gunshots,
  transitions, gun cam, motion blur, the killfeed on vertical), shows it in a small popover (272px, a pair 200px) over the control
  pointed at or with the focus, or over its row (`UPopover`, hover, 350ms), with a caption under it. Under 1100px the first two are 200 and 310 to 360px, under 900px 150 and 300
  and the summaries go. It opens at the preset this video has.
- **The actions** of the one picked are small outline buttons over its settings: Use in this video, Make default,
  Duplicate, and for the person's own Copy to share and Delete (in Error). "New preset", beside the headline, copies the
  one picked. Deleting asks first and says what stays ("Videos you made with it stay as they are"); what used it gets
  Velocity. MontCS's own show every setting too, turned off, under a line that says to duplicate them.
- **Names are their own:** no two presets share a name, in any case or spacing. The name field says why one cannot be
  kept as it is typed, in Error under it with `aria-invalid`: "You have a preset called Night ops already. Give this one
  another name." A copy, a shared preset or one moved from before gets a free name by itself: "My preset 2", "Velocity
  (yours)".
- **Sharing:** "Copy to share" puts a preset on the clipboard as a code (its name and settings as JSON, marked
  `"montcs": "preset"`), and a toast says how the other person adds it. "Add a shared preset", beside the headline,
  opens a field under it to paste one into; a code that cannot be read says so in Error, and one that can becomes one of
  the person's own.
- **The preset editor** (`PresetEditor`) shows every setting in groups with a kicker legend and a rule: Time (speed), On
  the kill (zoom, shake, white flash, scope), Sounds (kill shots, minimum), Transitions (from your clips, how often each of them, the ordinary ones
  between them, into the drop), Start and end (intro, outro), Gun cam (on the drop), Colour (brightness, contrast, saturation, cool and warm, faded
  blacks), Light (glow, shine, dark corners), Detail (clarity, sharpening, motion blur), Killfeed
  (on vertical, others’ kills, clan tags). One row each, 116px for the label: a native range with its value in mono on the right, a native
  select, toggle buttons (`aria-pressed`; the last ordinary transition stays on; a line under the transitions from clips says when the speed
  rules most of them out), or a pair of radios.
  Zoom, shake and kill shots each have a branch: a lower row under the slider, joined to it by an accent elbow, with HS and a
  slider of how many times as strong a headshot has it (×1.0 to ×2.0). It is off while the slider above it is.
  Values read as people read them: "9%", "Off", "+8%", "14 px". Changes save as they are made; the name is a serif input
  with an accent underline.
- **In the setup window its example** (`PresetExample`) is of the setting being changed, or the option of it ("moves:portal"), with a one-line
  caption: "Zoom: 6%, in My preset." For zoom, white flash, Colour, Light, clarity, sharpening, others’ kills and clan tags, and before a setting is picked, it is one
  still picture with the whole preset drawn on it as it is set (`PresetStill`), as an export has it; everything else has
  an example loop of its own.
- **Before and after:** a click on the example shows the clip without any of the preset, under a BEFORE tag; another
  click, or the pointer or the focus leaving it, brings the preset back. A line over the picture says so while it is
  pointed at or focused. It is a toggle button under the example's own (`aria-pressed`, "Show before"). The killfeed's
  example shows both already, so it has none.
- **Kept with the library:** the person's own presets and the default one are kept by the engine in `data/looks.json`
  (`GET` and `PUT /looks`, checked by `check_looks` in `edit.py`), so they last as long as their clips and videos. The
  page shows a change at once and keeps it a moment later; what the page kept before moves there the first time.
- **In the code:** `utils/presets.ts` (the settings, sharing), `composables/usePresets.ts` (the person's own, kept through
  the engine), `PresetsPage.vue`, `PresetEditor.vue`. The engine and the server call a preset a look (the README says why).

## The setup window

The medium window the shell opens once this PC is signed in, in place of the main window, until the person finishes or
closes it; Settings › "Set them up again" opens it again. It sets the defaults for every video, one step after another:
Preset, Speed, Effects, Transitions, Gun cam, Game, Clips, Finish. There is no short way through and nothing to skip.

- **Layout** (960×640 down to 760×540, see [Window sizes](#window-sizes)): a 56px header (the signature at 120 as the
  `<h1>`, the kicker "Your defaults", and the steps as text buttons on the right, the current one in gold with a 2px accent
  rule, the ones not reached yet turned off); the step's column on the left, 300 to 392px, padded 32, with a serif headline (30px), a
  standfirst and the choices, scrolling by itself where it does not fit; the example on the right, 16:9, as large as
  the space allows, with one line under it: "FIG. 3" in mono and a serif italic caption. Nothing else on the right.
  Effects and Transitions take the whole width instead, with an example over each option (transitions four in a row, three under
  860px); Clips does too, with no examples. A 60px footer: the back button, the gold button last.
- **The steps:** "Pick a preset for your videos." (Velocity, Cinematic and Your own), then Speed, Effects, Transitions and
  Gun cam, which change that preset. One of MontCS's own stays as it is: the first change makes it a preset of the
  person's own, "My preset", and Finish says so and where to name it. "Next: Speed" goes on, Back goes
  back, and the header goes to any step reached before. Finish says the choices as one sentence ("They use Velocity at
  Snap speed, with ten of thirteen effects, all six transitions made from your clips, and the gun cam on the drop. MontCS
  records every kind of clip, one of them headshots only, in max graphics with soft depth of field."), each word a way back to its step, then the Formats (Vertical,
  Landscape), which Settings has too, as checkboxes, at least one picked, and has **Open MontCS**.
- **Effects** shows every effect at once, also those the preset does not have (their picture dimmed, not its tags).
  Ticked, one comes on as it was, as strong as in Velocity, or at half strength. Each is a before and an after in one loop, on cards at least 280px wide, so that
  both fit on the screen at once, with a line under the name saying what to look for. At full speed and under the others most effects cannot be seen, so each is
  shown by itself and in the way that brings it out, never stronger than in Velocity (or at half strength where Velocity has none): zoom, shake and flash on a still, 5
  to 8 times slower, with fixed lines to see the movement against; the scope 3 times slower; motion blur frame by frame; gunshots drawn as their
  sound. Before is above after, but for colour, glow, shine, clarity and sharpening, where a line sweeps over one picture.
  **Transitions** shows every transition at once. One that is unticked dims its example. **Gun cam** shows only gun cam
  footage, and only first person once "First person only" is picked.
- **Game** is how CS2 looks while it records (`GameChoices`): graphics, the gun and depth of field as radios,
  under mono legends. The example is CS2 itself with only the choice touched last, and the caption
  names it. It says that clips recorded before stay as they are.
- **Clips** is a list of the kinds of clips to record (2k, 3k, 4k, 5k, Smoke kill, Wallbang): a checkbox each, and at the end
  of its line a "Headshots only" switch, turned off with the kind. All are on at first, 2k with headshots only. At least one has to be picked to go on.
- **Examples change only when something is picked.** Pointing at an option or scrolling never
  changes or restarts one, here or in the preset editor. Examples are short 16:9 loops of one sample clip (a
  transition it does not offer uses another that does), rendered by MontCS
  itself (`utils/examples.ts` names them, `scripts/examples.py` makes them; they are files in `examples/`, and come with the app). One that is missing shows a card that says
  "Not on this PC yet", never other footage. They play silently and by themselves, with a pause button (Lucide, with a
  tooltip); with reduced motion they wait to be played. Where a page shows many at once (Effects, Transitions) they are
  drawn from one still image each with all its pictures (`ExampleLoop`), never a video each: WebKitGTK takes seconds and
  200 MB for every player, and plays animated images at the wrong speed. One "Pause
  examples" beside the headline stops them all, and Gunshot sounds has "Play with sound", which plays a video once. A
  video shows its first picture until it plays and frees its player when it goes (`release` in `utils/examples.ts`).
- **The speed curve** (`SpeedChart`, Speed only): a 136px lane under the step, like the timeline's, as wide as the
  window (its strokes do not stretch with it). The sample clip's speed from its cut in to its cut out across the whole
  width, whatever its length, on a log scale from 0.42× to 7×
  that stays put: the line is 2px accent; real time is a 1.5px dashed Muted line; kills are 1px dashed Outline lines;
  beats are ticks along the bottom, taller on each bar. The fastest moment between the kills is numbered beside its
  top. Picking another speed moves the line to the new curve in 450ms, easing in and out (at once with reduced
  motion), while the beats and the number fade out and back. A playhead follows the example; pointing at the curve
  reads it ("0:02.8 · 1.1×"). The `<svg>` is named with a summary of the curve. The curve is edit.py's `speeds()`
  (`utils/speed.ts`), from the timings the engine reports.
- **Saving:** nothing is kept until "Open MontCS": then the preset becomes the default (one of one's own is kept
  first; if it cannot be, a toast says why and the window stays). The kinds of clips go to the engine (`data/capture.json`). Closing the window changes nothing. Either way the shell shows the main window, and its page takes the defaults.

## The library

Everything MontCS keeps, on one page: too much, with its pictures and details, for a slideover. It takes the place of
the stage, the column and the timeline, under the masthead, and "Back to your video" leaves it. The editor stays in
the page, hidden, because the preview draws on its canvases; the preview pauses, and F does nothing.

- **Four shelves,** as tabs (`UTabs`, `variant="link"`) with their counts: Exports, Clips, Songs, Matches. It opens
  at Exports, and again there when a video has just been made.
- **A shelf** (`LibraryShelf`) is a list, and the column beside it, as wide as the editor's, about the one picked. One is
  always picked, with an accent ring (or an accent edge in the matches' list) and `aria-current`. Songs have no column.
- **Sorting and filtering** (`LibraryTools`, `useShelfList`) are over every list: a box to type in, a menu for each thing
  to filter by (one with a single choice is left out), and the order. A filter that is on has an accent edge, and how many
  fit is said, with Clear filters. They stay while the app is open. A link clears those of the shelf it goes to, so what it
  opens always shows.
- **Clips to capture,** over the clips, opens a slideover with the setup window's list (`ClipKinds`). Each change is kept at
  once, as long as one kind is picked.
- **Older recordings:** a recording keeps the game settings it was made with, as facts under How it was recorded. When
  they are not the ones of now, or CS2's own killfeed is still in its picture, its tile says "Older recording" in warning text, and its column says so first, beside a
  warning edge, with "Record it again". Over the clips, "Record 5 clips again" does all the usable ones. Both ask first and
  say how long CS2 takes. The old recording stays until the new one is there. In the timeline such a clip is grey with a
  dashed warning edge and says "Older" where that fits, when the picture it shows there is the one concerned; the
  timeline's bar counts them, with "Record them again".
- **Never use clip,** in a clip's column and in the timeline's clip sentence, keeps it out of every new video; it stays in
  the library, with "Use this clip again". Remove clip, in the timeline
  only, is for the video being made.
- **Watching** (`LibraryPlayer`): the picture in the column, with a play mark, is the button, and the video takes its
  place. A clip's is at the very top, over its headline, with a menu when there are more recordings of it. It starts as loud
  as the preview, and they share their volume.
- **Which clips** is the first menu over the clips, with counts: Usable clips, Published, Excluded by you, and Excluded by
  settings for those the clips to capture leave out (`leftOut` in `utils/format.ts`). All but the first are in it only while
  they have clips, and alone the first needs no menu. The column of an excluded clip says why first, beside a warning edge,
  with the button that changes it. Clear filters leaves this choice as it is.
- **Pictures** (`LibraryThumb`) are 16:9, with a vertical video whole between black sides. A clip that is not recorded is
  striped and says so. No other picture ever takes its place.
- **Details** are facts a line each (`LibraryFacts`), under serif headings with a rule above. What a recording or an
  export is (size, pictures a second, format) is read from the file itself. What was not kept is said, never guessed.
  Here, where every detail is asked for, formats have their names (H.264).
- **Links** (`LibraryLink`, underlined as a word is) go from a clip to its match and exports, from an export to its
  matches and clips, and from a match to its clips and exports. The focus goes to the heading of what opens.
- A running job shows in the page's kicker, as the column that says it is hidden.

## Tokens

Tokens are Nuxt UI's CSS variables, set in `ui/app/assets/css/main.css`, with Tailwind's warm `stone` greys as the
neutral. Components use their classes (`bg-default`, `text-muted`, `border-default` and so on), never raw hex values
or arbitrary pixel values. `main.css` is the only place a hex value appears, apart from the signature's own paper,
outline and gold in `TheSignature.vue` and `utils/sticker.ts`. A new value goes there, under a name, and into this
file.

### Colour

Contrast ratios are against Ink. Text needs 4.5:1. An outline that is the only sign of a control or its state needs
3:1.

| Name | Variable | Value | Use | On Ink |
|---|---|---|---|---|
| Ink | `--ui-bg` | #0d0d0c | the page and the stage | — |
| Raised | `--ui-bg-elevated` | #151513 | menus, slideovers, timeline lanes | — |
| Hover | `--ui-bg-accented` | #1f1e1b | a row under the pointer | — |
| Rule | `--ui-border` | #2b2a26 | lines between parts | decoration |
| Strong rule | `--ui-border-accented` | #3b3a35 | menu edges, dashed empty lanes | decoration |
| Kill | `--color-kill` (in `@theme`: `bg-kill`) | #ff3b30 | the kills on the timeline | 5.5 |
| Outline | `--color-outline` (in `@theme`: `border-outline`, `decoration-outline`) | #78746b | underlines under words, radios, the outline button | 4.18 |
| Paper | `--ui-text-highlighted` | #f2eee6 | titles, the sentence, the play button | 16.80 |
| Text | `--ui-text` | #dcd8cf | body, the clip sentence | 13.67 |
| Muted | `--ui-text-muted` | #a8a399 | kickers, standfirsts, labels, the masthead's places | 7.74 |
| Dimmed | `--ui-text-dimmed` | #8c887f | asides only | 5.50 (4.72 on Hover) |
| Error | `--ui-error` | #f0968c | failures | 8.75 |
| Warning | `--ui-warning` | #e6c36a | not enough clips, a choice that was overruled | 11.46 |

**The accent** is `primary`, defined as a full scale in `main.css`. It is gold (#dcb866, 10.27 on Ink, and ink text
on it at 10.27) by default. It is used only for:

- the gold button's edge and text;
- the back button's text, arrow and tint;
- the selection ring;
- the rule over open choices;
- the drop;
- transitions made from your clips;
- progress;
- "now" tags (REC, DROP);
- radio and checkbox fills;
- the MontCS tag's text, on MontCS's own presets;
- "Video No." in the masthead.

Words in a sentence are underlined in a dark gold (`--color-underline`, #8a7445); the open word is italic and its
underline is the accent. The accent can also be Paper (#f2eee6, 16.8), Blue (#5f81ff, 5.62) or Rose (#f2a7b8,
10.18); then the button's edge is flat in that colour. Orange is not used anywhere.

**The gold edge** (`.gold-edge` in `main.css`) is the one button's, and only metal outside the signature. It was
picked from six tries on the canvas (the Gold buttons board) because it reads as gold without a slab of metal:

- The face is Raised (#151513). Its 1px edge is a metallic gradient, `linear-gradient(120deg, #f6e3a6, #9c7127 45%,
  #e8c977 70%, #a67a2c)`, drawn as a `border-box` background under a `padding-box` face, so the corners stay round.
- The text is gold, #ecd08a, at 12.2:1 on the face, weight 600. Pressed, it lightens to #f6e3a6.
- On hover the face warms to #1f1d17 and a soft glow comes up (20px of the accent at 20%). Turned off, the button is
  at 55% opacity, with a `title` saying when it turns on.
- The signature's gold is in [The signature](#the-signature).

Clip thumbnails without a picture use a dark tint per map, with paper text (8.9:1 or more). Transitions made from
your clips are accent bars; ordinary cuts are Outline bars, so the two differ in lightness as well as colour.

### Type

| Role | Face, size | Where |
|---|---|---|
| Sentence (the video) | Instrument Serif 46, line 1.1, −0.01em; the open word in italic | the column |
| Headline (a clip, a page, an empty state) | Instrument Serif 38–46 | the column |
| Clip sentence | Instrument Serif 25, line 1.3; the open word in italic | the column |
| Figure caption, lane labels, asides | Instrument Serif italic 17–22 | the stage, the timeline, the column |
| Standfirst | Geist 16, line 1.55, muted | under the sentence |
| Controls, choices, links | Geist 14 (13 in bars) | everywhere |
| Kicker | Geist Mono 11, caps, 0.14em, muted | above headlines, legends, FIG. |
| Times and sizes | Geist Mono 13, `tabular-nums` | the transport, the ruler |

- Instrument Serif is light and narrow, so it is never under 17px, and never used for controls or long text.
- Serif headlines end with a full stop ("Add a song to start."). Kickers, buttons and labels do not.
- Prose stays under 40 characters a line in the column, and under 60 elsewhere.
- All four faces come from Google Fonts through `@nuxt/fonts`, which bundles them at build time, so the app stays
  offline. All are under the SIL Open Font License, listed in `THIRD_PARTY_NOTICES.txt`. Kristi, the signature's
  font, is not among them: its letters are outlined into `ui/app/utils/signature.ts`, and its licence is listed
  there too (`licenses/fonts/`).

### Space, size, corners

- Space is on a 4px grid.
  - The stage and the timeline pad 32 at the sides; the column pads 44.
  - Within a group, items sit 8 to 14 apart. Between groups there is a rule, with 18 to 34 above and 14 to 18
    below.
- Sizes:
  - the gold button is 40 high in the masthead and 44 in the column;
  - the outline button is 40, and 28 to 32 in rows, lists and toolbars;
  - the back button is 32, 40 in a footer;
  - the play button is 36 round.
- Every click target is at least 24×24 (WCAG 2.5.8). A thin visual, such as a transition seam, gets an invisible
  24px-wide hit area.
- Corners:
  - 2: tags;
  - 3: clips;
  - 4: buttons and the landscape picture;
  - 6: the vertical picture and hover rows;
  - 8: menus.
- Shadows are only on things that float.

### Motion and icons

- Colour and opacity change in 150ms. Nothing moves more than 200ms. Layout never animates while a video plays.
  With `prefers-reduced-motion`, nothing animates.
- Words are preferred to icons: "Vol.", "View", "Library". Icons appear only where a word will not fit: play and
  pause, full screen. Move earlier and Move later have a chevron beside their words, on the side the clip goes. Those are Lucide (`i-lucide-*`), with an `aria-label` and a tooltip with the same words.

## The signature

The wordmark is "MontCS" signed with a heavy pen, like a player's gold signature sticker. The signature board on
the canvas shows it, with its light and its peel.

- **Lettering:** Kristi, with the stroke thickened by 3.5 units at a 132-unit size, tilted 6° up.
- **Two textures:**
  - gold: a warm gradient, brushed grain, a bevel from the stroke edges, and a specular highlight;
  - a black outline (2.4 units) under the gold.
- **The sticker:** a die-cut paper edge (7 units) around both, lifted a little off the page by a soft shadow.
- **A fingerprint:** one faint print, on the C and S, as ridges that dull the shine. It is meant to be found, not
  seen.
- **Light:** the highlight follows the pointer while it is over the signature.
- **The peel:** resting the pointer on it lifts the top-right corner, showing the paper back with a shadow under it.
  Dragging peels it as far as you pull, in any direction inwards; let go and it springs back.
- **In the masthead** it hangs about 12px over the rule, into the stage's empty top padding, as if slapped on.
- **Where it goes:** the masthead, the sign-in window, the prompt window and the setup window, at least 120px wide.
  Never in copy, and
  never as decoration. In the sign-in and prompt windows it is centred, and the title does not say MontCS again:
  "Sign in.", not "Sign in to MontCS."
- **Its name:** it is the window's `<h1>`, named "MontCS".

**In the app** it is `ui/app/components/TheSignature.vue`: an SVG first, which a WebGL2 sticker replaces once the
page has settled. Both are drawn from the same outlined letters.

The SVG, also the fallback without WebGL2 or with `prefers-reduced-motion`:

- **The letters:** one path in `ui/app/utils/signature.ts`, Kristi shaped with HarfBuzz (so its kerning and its
  contextual "o" match the font) and outlined. The font is not shipped.
- **Layers:** the same path stroked three times, with round joins: the paper edge (17.5 units), the black outline
  (8.3), then the gold (3.5). Strokes keep the weight the same at every size; a morphology filter does not, because
  it snaps to whole pixels.
- **Size:** set by its `width` (160 in the masthead, 220 in the sign-in window, 200 in the prompt, 120 in the setup window). It is never
  scaled with CSS `transform`, which blurs the strokes.
- **Gold:** a gradient lit by `feSpecularLighting` with an `fePointLight` that follows the pointer; the fingerprint is
  a set of fine rings, roughened and clipped to the letters, laid over in `overlay`.
- **Peel:** CSS only (`.peel` in `main.css`). `--t`, a registered `@property`, is how far the corner is lifted; hover
  takes it to 0.21 of the width, and the paper back is the path again, mirrored, with a drop shadow.
- **Reduced motion:** the light stays put and the corner does not lift.

The WebGL2 sticker, `ui/app/utils/sticker.ts`, plain WebGL2 with no library:

- **Maps,** made once a page from the same path on a 2D canvas, at two pixels a unit (60 to 110ms, while the page is
  idle): the paper, the outline and the gold (here 2.4 units wide, because its bevel catches the light right to the
  edge, where the SVG's goes dark), the fingerprint's ridges, and a normal map from a bevel at every layer's edge,
  the gold's brushed grain and the ridges. The paper, blurred, gives the shadows.
- **Light:** the room's light from the top left, as in the SVG, and a warm key light at the pointer whose highlight
  the fingerprint dulls and spreads. The gold keeps the SVG's gradient.
- **Peel:** a mesh two units a square, curled in the vertex shader round a cylinder at the fold, then laid back
  over the sheet face down. The fold is square to the pull, half way to where the corner is pulled; near the
  corner it keeps to 45°, so the sheet lies flat when it is down. The corner is the paper's furthest point to the
  top right. Hover lifts the fold 24 units in; a drag moves the corner with the pointer, up to 150 units; a
  critically damped spring follows (quick while dragging, softer back).
- **Shading:** the flap's back is paper (#d9d1c0), darker into the curl and at its cut edge, with a little sheen.
  The flap casts a shadow on the sheet a little further in than itself, and the sticker one on the page.
- **Quiet:** it draws only while the pointer is on it, a spring is moving or the light is settling.
- **Its name:** the outer element has `role="img"` and the label "MontCS"; the SVG and the canvas are `aria-hidden`.
  In the prompt, where a visually hidden `<h1>` names the window, it is all `aria-hidden`.

### The icon

The icon of the app, its tray and the website's tab is the signature's M as a sticker of its own, with no tile behind it:
the same gold, black outline and paper edge.

- **The letter** is made 1.4 times as wide: cut out alone, the signature's M reads as an H. Its legs are moved apart and
  the middle dips between them; the strokes, feet and lean are the signature's. The brushed grain is left out, because at
  this size it looks like scratches.
- **Two drawings,** in `src-tauri/`: `app-icon.svg` for 48px and up, and `app-icon-small.svg` for 32px and less, with
  heavier strokes, flat gold and no paper edge. `app-icon.png` is the first at 1024px, as Chromium draws it.
- **The files** are made from them, in `src-tauri/`. `tauri icon app-icon.png` makes all of `icons/` (leave out its
  `android/` and `ios/`). Then `tauri icon app-icon-small.svg -p 32 -p 128` into another folder makes `icons/32x32.png`,
  which is also the window's and the tray's, and `icon.png` in `ui/public/` and in the website's `public/` (the 128px one).
- **It is only an icon.** On a page or in a window, MontCS is the whole signature.

## Parts

Use Nuxt UI components in these variants. Shared `ui` presets go in `ui/app/app.config.ts`, not in each use.

| Part | Component | Looks | When |
|---|---|---|---|
| Gold button | `GoldButton` (a native `<button>` with `.gold-edge`); `large` in the column | the gold edge, gold text, 40 high in the masthead, 44 in the column | the one next step. A verb and its object: "Export video", "Find song" |
| Outline button | `UButton variant="outline"` | Outline edge, 40; small (28 to 32) in rows and toolbars; Error text to delete | every action but the one next step: Done, Use in this video, Remove clip. It is the default `UButton` (`app.config.ts`) |
| Back button | `BackButton` (`UButton color="primary" variant="soft"`, Lucide arrow-left) | gold text on a gold tint | the one way back, at the top of what it leaves or first in a footer. It says where to: "Back to your video" |
| Text button | `UButton variant="link"` | muted; paper on hover | only the masthead's places: Library, Looks, Settings |
| Word | a `<button>` in the sentence | underlined in dark gold; italic, with the accent underline, while open | a setting ([The sentence](#the-sentence)) |
| Choices | `WordChoices`: native radios (or action buttons) in a `fieldset` with a kicker `legend` | a gold rule above, gold radios, rows that light on hover | under the sentence |
| Kicker | `<p>` | mono caps, muted | above a headline; the state |
| Rule | a 1px `border` in Rule | | between regions and groups |
| Link further in | small outline button, 13 | Outline edge | under choices: Speed, effects and transitions; Open the library |
| Menu | `UDropdownMenu` with `:modal="false" :portal="false"` | Raised, Strong rule edge | View: Safe zones, Full screen; Add a spare clip |
| Progress | `ProgressRail`: a `role="progressbar"` with `aria-label`; 4px, on the title card 6px | a gold rule that fills; the whole rule, faint and pulsing, when nobody knows how long it takes | only the [progress bar](#progress) |

Menus are not modal and stay in place in the page: a modal menu hides the rest of the page from screen readers
while focus can still reach it, and a portalled one sits outside every landmark. axe fails both.

Timeline parts are MontCS's own:

- **Clip:** a `role="option"` button in a `role="listbox"`. Its name starts with its visible text ("2 kills, AK-47,
  Dust2 round 3. Clip 1 of 12."). When selected, it has an accent ring. A clip that is not recorded yet is
  striped, with an Outline edge, and says "Not recorded" where that fits. So is a clip whose gun cam is not recorded
  yet. One that cannot be shown is striped too, and says "Failed"; its name gives the reason.
- **Intro and outro:** lower than the clips, under their name in small accent capitals, with an accent line between them
  and the video. The rapid kills are one box, its pictures side by side and its black end black.
- **Transition seam:** a 24px-wide button over the cut. Its name says the transition ("Transition into clip 4:
  a dissolve, picked by you").
- **Playhead:** a range input, with `aria-valuetext` given as times.
- **Drop:** a range input on the Song lane, with `aria-valuetext` given as times.
- **Tags** (DROP, REC): mono 10, accent fill, ink text.

**On the picture,** a clip without the footage chosen for it has a card in place of the picture that says why: "Not recorded
yet", "Gun cam not recorded yet", "Preparing the preview", or "Cannot be shown" with the reason. Other footage never
plays in its place, not even first person for a gun cam.

Platform safe zones are data, one entry per platform: name, boxes in per cent, labels. They live in
`ui/app/utils/zones.ts`, so YouTube Shorts is one more entry when its numbers are known. Until then the View menu
lists it as "Coming later". The overlay is paper at 16% with a dashed edge and a serif label ("TikTok covers
this").

## Progress

One bar shows everything MontCS is doing, on every page (`ProgressBar`, fed by `useDoing`). No other part shows a
percentage of its own: the column's thin rule under "Not enough clips yet" is how much of the length there is, not work
being done. It has two forms, and the job decides which: does the person have to wait for it?

| Form | When | Looks |
|---|---|---|
| Title card | recording, getting matches, exporting, moving a folder, installing an update | the whole window: the signature, the last clip recorded (or the one being exported) dimmed behind, the time left as kicker, "Recording seven clips." and the percentage at 96px, one line on what it is at, Cancel, a 6px rule on the bottom edge |
| Slim bar | adding a song or a demo, a smaller copy, saving a video, downloading an update, preparing the preview | along the bottom of every page, under the timeline: a 4px rule over a 44px row with what it is, what it is at, the percentage and the time left, Cancel |

- **Nothing gets past the title card:** not Escape, a shortcut or a dropped file. Settings, a word's choices and full
  screen close for it; the page that was open is there again afterwards. The window can still be hidden or closed.
- **Cancel always works, and says what stays.** What was finished is kept, what was half done is removed. It is an
  outline button. The title card gives the focus to its headline, not to Cancel, so that an Enter meant for the button
  before does not press it.
- **No Cancel** on what MontCS does by itself (the preview, the gun cam: it makes way for anything asked for) and on
  installing an update, which takes a moment.
- **The percentage is of the whole job,** by time, and never goes back. No number is shown while it cannot be known.
- Settings ends above the slim bar, so that Cancel stays in reach.
- Quitting while something runs asks first ("Quit", "Keep going"), then cancels it.

## States

Every screen handles each of these. While the title card shows, it covers them.

| State | Kicker | Headline or sentence | Standfirst | Gold button |
|---|---|---|---|---|
| Starting | Starting | MontCS is starting. | | none |
| Not signed in | none: the sign-in window shows instead | | | |
| No song | Before your first video | Add a song to start. The song form follows. The stage shows the three steps | Your clips are cut to its beat… | Find song |
| No matches | Before your first video | Get your matches. | what happens, and to close CS2 first | Start |
| Something is being added, and there is no video yet | One moment | Adding your song. | You can go on when it is done. | none |
| Not enough clips | Not enough clips yet | the sentence, with the length word in Warning | how many seconds are missing, and what to do | Check for new matches |
| Ready | Ready to export · 1:04 | the sentence | Play it through, then export it at the top… and how many more clips are not recorded yet, and how long that takes | Export video, in the masthead. In the column, an outline button: "Record 5 more clips", or "Check for new matches" when all are recorded |
| Updating (a change takes more than 0.4 s to work in) | Updating | the sentence | Your change is being worked in. | none |
| A job failed | Did not work | what did not work | what to do, in Error | the retry, if there is one |
| Engine stopped | Stopped | MontCS stopped working. | | Restart |

While the slim bar shows, the sentence still works. When Export video is turned off, it has a `title` saying when it will turn on.

## Words

- Plain words, second person, sentence case. Say what happens and what to do: "CS2 opens by itself, so close it
  first."
- In serif headlines, numbers under ten are words ("Four kills", "Recording seven clips."). Everywhere else they
  are digits, and times are m:ss in mono.
- When every kill of a clip is a headshot, they are HS kills: "2 HS kills", "Two HS kills" (`kills` and `killsInWords` in
  `utils/format.ts`).
- Use the same names everywhere: Clips, Song, Look, Looks, Length, Formats, Library, Exports, Settings, Big
  kill messages, Safe zones.
- Buttons start with a verb. Never "OK", "Submit" or "Click here".
- An error says what happened, then what to do. A confirmation is only for something that cannot be undone, and
  it says what stays ("Your clips and videos stay here").
- No exclamation marks, no jargon (render, encode, codec, FPS), and no platform names in general copy.

## Accessibility

WCAG 2.2 AA:

- **Structure.**
  - Each window has one `<h1>` (the signature), landmarks as in [Layout](#layout), and headings in order.
  - Where the sentence stands in for a heading, a visually hidden `h2` ("Your video") comes before it.
- **Names.**
  - Every control has a visible label or an `aria-label`. An accessible name starts with, or contains, the
    control's visible text (2.5.3).
  - A word's name is the word, then what it changes: "Velocity: the preset. Change it". It has `aria-expanded`, and,
    while its choices are open, `aria-controls` pointing at them.
  - Choices are native radios in a `fieldset` with a `legend`.
  - Menus have names.
  - A region that scrolls by itself, such as the first-run steps in a small window, takes the focus (`tabindex="0"`)
    and has a name, so the arrow keys can scroll it.
- **Keyboard.** Everything works without a mouse, with a 2px paper `:focus-visible` ring and a 3px gap. Keys:
  - Space: play or pause;
  - F: full screen;
  - Escape: close a word's choices, a menu or full screen;
  - ← and →: on the ruler, move one second (with Shift, five); on the Song lane, move the drop one bar;
  - on a clip: ← and → move the focus, and with Alt they move the clip.
- **Contrast.** As in [Colour](#colour). Text over footage (safe zone labels, the big kill message) gets its own
  backing, because axe cannot measure text over a picture.
- **Live text.**
  - The kicker is `role="status"`, and the standfirst is `aria-live="polite"`.
  - Progress is announced in steps (each clip, each part of a job), not each percent.
- **Motion.** `prefers-reduced-motion` is respected. The interface never flashes. The Velocity flash belongs to
  the footage, so it shows only in the picture.

## The axe check

Every pull request and push to `main` that touches `ui/` runs axe-core over the built page in each state
(`.github/workflows/ui.yml`), and fails on any violation. Hosted runners can do this: it needs no GPU, unlike the
engine's tests.

- **What it does** is checked on the way too: what the presets page, the setup window and the move of older defaults send to the engine.
- **What runs:** `ui/a11y/check.mjs`, with Playwright's Chromium and `axe-core`, against `ui/.output/public`.
  - A stand-in engine, `ui/a11y/engine.py` (Python's standard library only), serves the page and fixed scenarios:
    first run, no matches, recording, not enough clips, ready, signed out. Its drafts take their clips from
    `testdata/plans.json`, and its songs are generated tones.
  - A stub of the Tauri bridge answers `engine`, `settings` and the window label, so the prompt and sign-in windows
    are checked too. Motion is reduced, so nothing is caught mid-animation, except in the one state that checks the WebGL signature.
- **States checked (89):**
  - first run; no matches yet; recording; not enough clips; ready;
  - each word of the video's sentence with its choices open;
  - a clip's sentence, and each of its words open; a transition seam;
  - clips that are not recorded yet, and the sentence of one whose gun cam is not;
  - a clip that cannot be shown, and its sentence;
  - the View menu with safe zones on; the key;
  - a clip that is never used; one recorded with other game settings;
  - the library: exports, one from before its details were kept, clips, the clips to capture, filtered, filtered to none, a recording that cannot be
    played, one that cannot be read, a clip that is not recorded, a match opened by its link, songs; empty; and in the smallest window;
  - Steam that is missing; a folder that is missing, in the column and in Settings; the Settings slideover, and with both formats; the presets: one of MontCS's, one of one's own, glow, a loop in a popover, its before, a transition left out, no speed changes, the killfeed, a
    name MontCS keeps, adding a shared one, one that cannot be read, and in the smallest window; the preset word's choices;
  - ready, a seam and first run in the smallest window (720×560);
  - the sign-in window, alone and with an error; the prompt window;
  - the setup window: the preset, one of one's own (with a setting picked, a name MontCS keeps, and its Speed step),
    each step, another speed, other game settings, no kind of clip picked, one for headshots only; the preset, Speed, Effects, Game and Clips in its smallest size (760×540);
  - ready with motion, where the signature is the WebGL sticker.
- **Rules:** tags `wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa`, `wcag22aa` and `best-practice`. A violation fails the
  job. "Needs review" results are listed at the end of the log for a person to check; they do not fail it. Most are
  colour contrast where text sits on a gradient, a picture or an overlay, which axe cannot measure.
- **Exceptions:** `ui/a11y/exceptions.json`. Each entry has the rule, the selector, why, and the date. Add one only
  when a fix is not possible. Remove it when the code it names changes. There are none today.
- **Locally:** `npm --prefix ui run a11y` builds the page, starts the stand-in engine and prints each state's
  results. After a build, `node ui/a11y/check.mjs shots/` checks again and saves a picture of each state.
  `CHROMIUM_PATH` uses another Chromium; `FONTS_CSS` adds a stylesheet of fonts where the build could not bundle
  them. When the job fails, it keeps the pictures as the `a11y-shots` artifact.
- **The page before the move** had four serious violations: an unnamed progress bar, buttons in the summary
  sentence whose names left out their visible text, 12px transition seams, and an unnamed clip popover. The move
  fixed them all.

## Making a change

1. **Find the pattern here.** If none fits, change this file in the same pull request and say why. A new colour,
   size or part needs a reason that the existing ones cannot meet. A new setting needs its layer
   ([The sentence](#the-sentence)).
2. **Draw every state** from [States](#states) that the change touches. Anything across regions is mocked up on
   the design canvas first.
3. **Build with tokens and parts only.** No hex values or arbitrary pixel values in components. A one-off needs a
   comment saying why.
4. **Check it:**
   - `npx vue-tsc --noEmit -p .nuxt/tsconfig.app.json` in `ui/`;
   - `npm --prefix ui run a11y`;
   - a keyboard pass;
   - a look at 1360×900, 1920×1080 and 720×560.
5. **Put the checklist in the pull request:**

```md
- [ ] Follows DESIGN.md (or changes it, with the reason)
- [ ] New settings are in the right layer: word, menu, setup window or Settings
- [ ] Every state it touches, drawn and built
- [ ] Tokens and parts only; no new hex or px values in components
- [ ] axe: no violations; needs-review items looked at
- [ ] Keyboard: reachable, visible focus, Escape closes
- [ ] Checked at 1360×900, 1920×1080 and 720×560
```

## What the move changed

| Before | Now |
|---|---|
| Orange (signal) for actions and marks | gold: flat for marks, a gold edge for the one button, metal for the signature; no orange |
| Geist only; "CS2 montage" in mono caps | Instrument Serif for the story, Geist for controls, Geist Mono for counts; the gold signature sticker as the `<h1>` |
| The summary sentence of buttons, each opening a slideover | the sentence, each word opening its choices under it; a clip gets its own sentence |
| The next-step heading at 40px, and its button | the kicker, the sentence or headline and the standfirst in the column; Export video and Undo my changes in the masthead |
| The clip popover | the clip's sentence in the column ("Back to the whole video"); a seam opens its "Comes in" word |
| Look's slideover (style, speed, effects, transitions, formats) | the preset word, and all of them on the Presets page; the formats in Settings |
| The timeline in a bordered, padded card, inside a bordered, padded footer | a docked region, edge to edge, split by one rule |
| The waveform of the whole song over the clips | the Song lane in video time; dragging it moves the drop |
| The "Show what TikTok covers" switch under the preview | View › Safe zones: Off, TikTok, YouTube Shorts (coming later) |
| Header buttons with icons; Sign out in the header | text buttons: Library, Exports, Settings; Sign out in Settings › Account |
| Seams 12px wide; progress bars and the popover without names | 24px seams; every progress bar, menu and set of choices has a name |

Looks and Settings are slideovers, restyled with these tokens. The small prompt and sign-in windows
take the signature, one serif sentence and one gold button; they grew to 460×312 and 480×520 to fit them.
