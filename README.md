# MontCS

Turns your CS2 matches into vertical videos of at least a minute (or the length you choose), cut to the beat of a song, for TikTok and similar.

## Set up (Linux, native CS2)

Needs Steam with CS2 installed, Node 20+, Python 3.14, Rust, WebKitGTK 4.1 (`webkit2gtk-4.1`), `libayatana-appindicator3` (the tray icon; to build, its `-dev` package) and a graphics card that encodes H.264 (`encoder.py`): NVIDIA with driver 610 or newer, or AMD (on Fedora with `mesa-va-drivers-freeworld` from RPM Fusion). `gamescope` is optional: with it, CS2 records off screen.

```sh
git clone https://github.com/MorganGodden/MontCS-client && cd MontCS-client
./setup.sh                  # Python packages, CS Demo Manager and ffmpeg (in vendor/), the page; run again any time
npm --prefix ui exec -- tauri dev   # the MontCS window; the page reloads on every change
```

Your Steam account is read from the local Steam install; nothing needs configuring. Everything the app makes (demos, clips, songs, videos) goes in `data/`; installed copies use `~/.local/share/app.montcs.desktop/library` instead. Settings › Folders keeps the demos, clips, exports or songs in another folder: their files move there, and `data/clips` and the like become links to it (`folders.py`). A picked folder has a `.montcs` file; without it MontCS takes the drive as not connected, says so, and records and exports nothing until it is back or another folder is picked.

The window is a Tauri shell (`src-tauri/`) around the page (`ui/`). It starts the engine, `app.py`, which answers only on 127.0.0.1, on a port the system picks, and only with the token it prints at start-up; the shell hands both to the page. Quitting MontCS closes the engine's stdin: it cancels a running job (after asking), puts your CS2 settings back and stops. Closing the window only hides it while MontCS runs in the background (below).

### License and server

Videos are planned on the MontCS server (a private repo): the app sends what the planner needs to know about your usable clips (no files) and the beats of your songs, and renders the plan it gets back. `remote.py` is the only part that talks to it. It needs a license key, entered once per PC in a small sign-in window that MontCS shows instead of its main one until then (and again after signing out, or when the server stops taking the key), and an internet connection to plan. Recording, previews and exports of planned videos are done here.

For development, run a server from its repo (see its README), make yourself a key there with `python -m montcs_server.admin free "me"`, and start the window with `MONTCS_SERVER=http://127.0.0.1:8000 npm --prefix ui exec -- tauri dev`.

### Releases

Every push to `main` is a release (`.github/workflows/release.yml`): GitHub Actions checks the page, runs the tests, builds the AppImage, opens it once (`scripts/try.sh`), signs it, and puts it on the server (`scripts/publish.py`). If any of that fails, nothing is released. Copies of MontCS offer the new version at their next start, or within an hour while they run, and the website's download button gives it too.

- **The version number** is the newest one out plus one (0.2.4 after 0.2.3). For a bigger step, set `version` in `src-tauri/tauri.conf.json` higher (0.3.0).
- **The notes** in the app's update message are the titles of the commits since the last release that changed the app.
- **To take a release back,** revert its commit on `main`: the updater only goes to higher numbers, so that is a new release. The newest three stay on the server.
- **To try a build without releasing it,** run the workflow by hand on another branch. The AppImage and a picture of its first window are kept with the run for 14 days.
- **GitHub's machines have no graphics card,** so the tests that encode are skipped there. Run `.venv/bin/python test_edit.py` here before merging.

`./scripts/release.sh` builds the installers (AppImage, deb). It freezes the engine with PyInstaller from the hash-locked `requirements.lock` (made by `scripts/lock.py` from `requirements-build.txt`) into `src-tauri/engine/`, then runs `tauri build` with the server's address built in. It needs `MONTCS_SERVER`. On GitHub Actions these are settings:

- Variables of the repository: `MONTCS_SERVER` (e.g. `https://api.example.com`), and `UPDATER_PUBKEY` for auto-updates.
- Secrets of the environment `release`, which only `main` may use: `TAURI_SIGNING_PRIVATE_KEY` and `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`. Only the job that signs gets them, and no installed package runs there but Tauri's signer.
- To put a release on the server: the secret `DEPLOY_KEY`, in that environment too, and the variables `DEPLOY_TO` and `DEPLOY_HOST_KEY`, made as the website's README says under Deploy. This key's line on the server is `command="rrsync -wo /home/USER/montcs-server/releases",restrict ssh-ed25519 AAAA... montcs-releases`.

Everything a release is built from is pinned: Python packages (`requirements.lock`), npm and Rust packages (their lock files), the actions and Rust itself (`release.yml`), CS Demo Manager and ffmpeg (`setup.sh`) and the AppImage tools (`scripts/release.sh`). Only Ubuntu's own packages and the page's fonts are the newest of the day.

Make the updater key once, yourself, and keep the private half only in those secrets and a password manager: anyone with it can push updates to every copy. Without it, updates for copies already out can never be signed again.

```sh
npm --prefix ui exec -- tauri signer generate -w ~/montcs-updater.key   # asks for a password; prints the public key
```

## Run

The first time, after signing in, a setup window goes through the defaults for your videos, with examples (below): the look, the speed, the effects, the transitions made from your clips, the gun cam on the drop, how CS2 looks while it records and which clips to capture, then Open MontCS. Closing it keeps the defaults as they were; Settings opens it again. It opens at 960×640, or smaller on a small screen, and can be resized down to 760×540.

1. Add a song, once. It is reused until you add others.
2. Press Get my matches. It gets your latest matchmaking games from Steam, picks clips and records them in CS2.
3. Play the preview, change what you like, then Export video, at the top.

The first time, only the clips a video needs are recorded. Once it has them all, "Record 5 more clips" in the column records the rest, for later videos; with nothing left to record it is "Check for new matches", which also records every clip of the matches it finds.

The column on the right describes the video in one sentence ("A 1:04 cut of 12 clips in Velocity, set to Night Drive."). Click an underlined word to change it: its choices open under the sentence. Click a clip in the timeline for that clip's own sentence: how it comes in, how it is filmed, and its big kill messages. Speed, effects, transitions and formats are defaults for every video, on top of its look: change them in Settings, with "Set them up again". Looks are in Looks, everything else MontCS keeps is in the Library.

The Library, at the top, has your exports, clips, songs and matches, with pictures. Each can be sorted and filtered. Pick a clip to watch it and see how it was recorded: its match, where in the demo it is, and every recording of it (first person, gun cam) with its size, length and format. Pick an export to watch, download or delete it, tick it as published, and see how it was made: its song and which part of it, every setting of its look, and each clip with when it plays, how it comes in and how it is filmed. Exports, clips and matches link to each other. How an export was made is kept in its `.json` in `data/out` (`made`, by `recipe` in `app.py`); exports from before that only know their clips, song, look and length. The pictures are made the first time they are shown and kept in `data/thumbs`, which can be deleted.

The preview shows every format you export, side by side when that is both, fitted to the space and never wider. Each has a full screen button in its corner (or View › Full screen, F, or double-click it; Space plays, Escape leaves). View › Safe zones shows what TikTok covers. The volume goes in 1% steps, starts at 10% and stays where you leave it.

How the page is designed, and the accessibility check every change to it runs (`npm --prefix ui run a11y`): `DESIGN.md`.

## In the background

Closing the window keeps MontCS running, with an icon in the tray (Open, Quit). When you close CS2 after playing for 5 minutes or more, a small window asks whether to record your highlights; yes brings the main window back and gets your matches. Settings, at the top, turns the question and the background off, starts MontCS in the background when you log in, and quits it.

- The engine watches for CS2 (`Cs2Watch` in `csdm.py`) and tells the shell on stdout. The CS2 its own recordings open does not count: it runs while a recording does, and inside a headless gamescope, which also never counts. A gamescope with a screen, to play in, does.
- Without `libayatana-appindicator3` there is no tray icon; opening MontCS again brings the window back.

## What gets used

- Only moments with 2 or more kills within 6 seconds of each other, plus single wallbang and smoke kills (`find_clips` in `csdm.py`).
- Of those, only the kinds picked in the setup window's Clips step, or in the library under Clips, Clips to capture: 2k, 3k, 4k, 5k (or more), smoke kill, wallbang, each with or without "Headshots only" (every kill in the clip is one). A clip needs to fit one of them, so a 2k with a wallbang in it counts as either (`captured` in `csdm.py`). Kept in `data/capture.json`; without it, all of them, 2k with headshots only. Videos only use these. Other clips that are already recorded or in a video stay in the library.
- The best rated go first. More kills and headshots rate a clip higher; kills through smoke or a wall rate it lower, because you hardly see them.
- MontCS puts the clip with several kills closest together on the drop, plays each map's clips together, and ends before the song gets quiet when that fits. An order you choose yourself is kept.
- Click a clip in the timeline to take it out: Remove clip is for this video only, Never use clip keeps it out of every new one (`data/never.json`). Its page in the library has Use this clip again.
- A video needs at least 61 seconds of these and stops at the first point past that, so spare clips are kept for the next one. Nothing is stretched or repeated to get there (`MIN_SECONDS` in `edit.py`).
- Settings changes that default (30 seconds to 3 minutes, `LENGTHS` in `edit.py`; the page keeps your choice). To change it for one video, click its length in the sentence that describes it; the next video goes back to your default. The planner takes 15 seconds to 10 minutes (`seconds` in what it is sent).
- Clips are used up once you tick their video as published, or free again when you untick or delete it. Clips in unpublished videos can be reused, but only when fresh ones are not enough for the length. Each video's clips are listed in the `.json` file next to it in `data/out`.

## How CS2 looks

The setup window's Game step sets how CS2 looks while MontCS records (`game.py`, kept in `data/game.json`). The game you play stays as it is.

- **Graphics:** your own video settings, or Max: CS2's own highest preset, with bullet tracers. Max is written to `cs2_video.txt` for the recording, after the backup that puts yours back.
- **Gun and arms:** as you play, further away, furthest away, or hidden. A demo has your view model in it and CS2 ignores the `viewmodel_` commands there, so further away is a wider view (`fov_cs_debug`): the gun is smaller, and more of the map shows. Through a scope the view is CS2's own. Map flight is not offered for the wider views, nor Gun stays for the furthest one or a hidden gun.
- **Depth of field:** it starts behind the furthest enemy you kill in the clip, worked out from the demo, so they stay sharp. Strong blurs your gun too, but not in the gun cam.
- CS2 takes no commands for its bloom or fog in a demo, so glow is part of a video's [preset](#presets) instead.
- With MSAA on, yours or Max's, CS2 writes its pictures with red and blue swapped. They are swapped back as the recording is encoded.

These are recorded into the picture, so they only count for new recordings. Each recording keeps what it was made with, in a `.json` beside it in `data/clips` (one without was made before there were any), and its page in the library shows it. When that is not what you want now, the clip says so, and "Record it again", or "Record 5 clips again" over the clips, films it again. In the timeline those clips are grey with a dashed edge, and the bar over it says how many there are, with a button that records them again. The old recording stays until the new one is there.

## Presets

A preset is all a video is made with: speed, effects, transitions, intro and outro, gun cam, colour, light, detail, sound, and the killfeed. Only four things are outside it, the same for every preset: how long videos are and the formats they are made in (vertical, landscape or both; Settings has these two), which clips are captured, and [how CS2 looks](#how-cs2-looks) while it records, because recordings are shared by all videos.

MontCS has two, Velocity and Cinematic, tagged MontCS, and you can make your own. Presets, at the top, is a page with all of them: pick one to see every setting, duplicate one to change any of it, with a large example of what you change. Velocity and Cinematic can't be renamed, changed or deleted, and their names are reserved: none of your own can be called either, in any case (`reserved` in `edit.py`, `isReserved` in `ui/app/utils/presets.ts`). Click the preset in the video's sentence to use another for one video; Make default in Presets changes it for the next ones. The setup window goes through the default preset a step at a time; a change to Velocity or Cinematic there makes a preset of your own from it.

The colour, light and detail are drawn by ffmpeg as a video is made, so changing them never needs a new recording:

- **Zoom and shake:** as set for each kill, and its HS slider times that for a headshot, ×1.5 unless you change it (`motion` in `edit.py`, `move` in `preview.js`).
- **Sound:** Kill shots is how loud each kill's gunshot is, and a headshot's is its HS slider times that, ×1.2 unless you change it. Minimum is the least a clip is heard, also between its kills: 30% unless you change it. It runs as fast as the picture, and the intro and outro go without (`mix_audio` in `edit.py`, `play` in `preview.js`).
- **Colour:** brightness, contrast, saturation, cool and warm, and faded blacks (`look_preset` on the server).
- **Light:** glow (what is bright spills into the picture around it), shine (glints and reflections, whatever is brighter than around it, light up) and dark corners.
- **Detail:** clarity (texture and depth), sharpening and motion blur.

Glow, shine and clarity are `light` in `edit.py`; all three together make an export about a third to a half slower. The live preview and the preset editor draw the colour, light, clarity and sharpening with the same numbers (`ui/app/utils/light.js`); the editor's still is a kill, so it has the zoom and white flash too.

**In the code:** the engine and the server call a preset a *look* (`LOOKS`, `check_look`, `data/looks.json`, `GET` and `PUT /looks`), because what the server's planner makes of one is called a preset there (`PRESETS`, `look_preset`). The server gets a preset of your own with each plan and checks every value by range. It does not know the transitions from clips, the scope and the killfeed of a preset: they reach it as effects switched off (`look_off`), except whether the killfeed has other people's kills and clan tags, which it is not told. Settings that came later have defaults for presets kept or shared before (`ADDED` in `edit.py`). The app's server has to know new settings too, so update it before the app.

Your own presets and the default one are kept with your library, in `data/looks.json`. What the page kept itself before moves there the first time, also the setup window's speed and switches from when they were for every look (`takeIn` in `usePresets.ts`). No two presets share a name. A copy of Velocity plans and renders exactly as Velocity does.

To share a preset, click Copy to share: it goes on the clipboard as a short code (its name and settings). Whoever gets it clicks "Add a shared preset" in Presets and pastes it; codes from when they were called looks work too. The engine checks a shared preset like any other before keeping it.

### Examples

The setup window and the preset editor play a short 16:9 loop beside each option: a few seconds of one sample clip, rendered by MontCS with that one thing changed, so it shows what an export does (the live preview leaves out motion blur and sharpening). They are `examples/<name>.mp4`, each with its first picture as `.jpg`, or one image with all its pictures, `<name>.webp`, for `pair-` and `move-` (many show at once, and a video player each is far slower); `pair-shots` is a video too, for its sound. All are named in `ui/app/utils/examples.ts`; one that is missing shows a card that says so. `.venv/bin/python scripts/examples.py` makes them from the best recorded clip in your library, one without CS2's own killfeed (real names) in the picture if there is one; otherwise it covers that (it needs the server's repo beside this one). A transition that clip does not offer is made with the next best clip that does, and the script says which; today that is Map flight. `pair-scope` too comes from the best clip with a kill through a sniper's scope. If it picks a new clip, put the `KILLS` and `END` it prints in `ui/app/utils/speed.ts`. They are in the repo and come with every installer, so the killfeed in them has made-up names (`made_up` in the script), and `npm --prefix ui run a11y` fails when one is missing:

- `look-velocity`, `look-cinematic`, and `look-none` and `effect-none`, the clip with nothing done to it (the second keeps Velocity's speed): what a click on those and on the `effect-` ones shows as their before
- `speed-snap`, `speed-glide`, `speed-impact`, `speed-rush`, `speed-none`: the same three kills (the speed curve beside it is drawn for that clip, `ui/app/utils/speed.ts`)
- `effect-<name>-on` for `shutter`, `zoom`, `shake`, `flash`, `sharpen` and `shots`
- `still` (`still.jpg`, `still.json`, `still-plain.png` and `still-clans.png`): one untouched picture, on which the preset editor draws a preset's colour, light, clarity and killfeed as they are set (`PresetStill.vue`). Its clip has to be recorded without CS2's own killfeed
- `pair-<name>` for those, `scope`, `color`, `glow`, `shine`, `vignette`, `clarity` and `killfeed`: before and after for the setup window, the effect by itself and as strong as in Velocity (at half strength where Velocity has none), each in the way that brings it out (a still, slowed down, close up, frame by frame, or the sound drawn; `pairs()` in the script)
- `transitions-on`, and `move-<name>` for each transition made from clips: `portal`, `dive`, `radar`, `flick`, `gun`, `burn`
- `guncam-switch`, `guncam-replay`, `guncam-whole`, `guncam-pov`
- `game-<name>` for CS2 itself with each game setting, next to `plain`: `max`, `further`, `furthest`, `hidden`, `soft`, `strong`. `scripts/examples.py game` records them, so it opens CS2, about a minute for each; the script makes them only when asked
- `cut-<name>` for each ordinary transition: `cut`, `dissolve`, `white`, `slide`, `rise`, `blur`

## Transitions made from your clips

After recording, the app looks for what each clip offers: the victim's outline, your own flicks, the muzzle flash, the gun in your hands and where on the map you are. For Map flight it builds a 3D model of the map from its radar picture; the camera leaves from your eyes at one kill and lands in them at the next. Where two clips allow it, the cut uses that. Four of them start from the kill: they stay on it for a beat (half a beat in slow songs), standing still once its kill message is in the picture, then move on. Every other cut waits at least half a second after a clip's last kill. Switch any of them off in Settings, with "Set them up again". To change one transition, click its marker between two clips in the timeline, or the clip after it, and change how it comes in. "Reset transitions" or "Undo my changes" go back to the automatic choice.

- A video uses each one at most twice (once in Cinematic; a look of your own says which), with ordinary transitions in between. Cutting on the kill makes clips shorter, so there are fewer of these when your clips only just fill a minute.
- Looking takes about 15 seconds per clip, once. The first time, it downloads two models (560 MB) to `data/models`. If it fails, ordinary transitions are used; delete the clip's `.json` in `data/preview` to try again.
- Gun stays needs the gun still in your hands when the kill message shows, 0.15 seconds after the kill, and is left out when the gun cannot be told apart from the world. The next clip has to have the same gun up by the time it comes in: a second after switching to it (`held_from`), or the planner uses another transition there. The cutout fits this machine's viewmodel settings (`GUNS` and `RIFLE` in `moves.py`), and Further away in How CS2 looks. Maps with two floors have no map flight.

## Scope on kills

After a kill through the scope of an AWP, SSG 08, SCAR-20 or G3SG1, the picture comes out of the scope: from the moment the scope comes off, right after the shot, it goes from as large as through the lens back to all of it, in a lens that opens (`scope` in `edit.py`). It takes 0.4 seconds and is over before the transition to the next clip starts. It is an effect, not a transition: every such kill in first person gets it, in any preset whose Scope is on (Presets, On the kill). When the scope comes off is read from the demo, then to the frame from the recording (`unscopes` and `scope_gone` in `moves.py`); a kill after which it stays up gets nothing.

## The killfeed

A preset has three settings for it, under Killfeed. On vertical: whether vertical videos have one. Others’ kills: also the
kills that are not yours, or only your own kills and assists. Clan tags: the players' tags before their names. All are on
in Velocity and Cinematic. [Big kill messages](#big-kill-messages) are always only your own. In 16:9, a recording from
before MontCS drew the killfeed keeps CS2's own, whatever the preset says, until it is recorded again.

**In the code:** CS Demo Manager gives one clan tag a team, which not every player in it has. A small Rust program (`clans/`,
built by `setup.sh` into `vendor/clans`) reads each player's from the demo; `csdm.clans` keeps them beside it (`<demo>.clans`).

## Big kill messages

A kill through smoke or a wall is hard to see. For those clips, the killfeed shows large: on vertical below the crosshair,
where it pops in after each kill and fades out after 1.5 seconds, in 16:9 at the top right, in place of the small
killfeed and for as long as CS2 would show it. It is on by itself for smoke kills and wallbangs; click any clip in the
timeline and change "with big kill messages on" in its sentence. It shows your own kills and assists. Until the first of
them, 16:9 has the small killfeed.

**In the code:** every killfeed in a video is drawn, not filmed. CS2 records without one, `killfeed.py` draws each row
once from the demo (four times as large as CS2 does, with the icons of your own CS2) and keeps them beside the small copies
(`<clip>-feed.png`, with clan tags `<clip>-clans-feed.png`), and `feed_rows` in `edit.py` says where they go. They are laid over the finished picture, so no effect
blurs, shakes or colours them. Recordings from before that have CS2's killfeed in the picture: where another is drawn, it
is hidden behind mirrored scenery (`hide_feed`), which can be seen. They count as older recordings, so the timeline and
the library offer to record them again. The font is Chakra Petch, because CS2's own is encrypted.

## Gun cam

Clips can also be filmed by a free camera that follows you: behind your gun, facing you, or circling you. In the timeline, click a clip and change how it is filmed in its sentence:

- Gun cam: the whole clip from the free camera.
- Gun cam from the kill: first person, then the free camera from just before the last kill.
- Replay after: the clip in first person, then its last kill again from the free camera, after a white flash. Replays do not count towards the minute.

The drop clip gets one by default (Velocity: from the kill, Cinematic: a replay, a look of your own: what it says); to switch it off, pick "First person only" in Settings, with "Set them up again". A new camera is filmed with your next recording, in its own CS2 run (25 seconds), then about 7 seconds per second of clip. Until then the preview shows a card instead of the clip that says it is not recorded yet. Using a recorded camera in another way (the whole clip instead of from the kill) needs no new recording: its preview is made by itself in a few seconds.

- How it works: the camera's place for every tick comes from the demo (`guncam.py`). Just before CS2 starts, the script CS Demo Manager starts it through (`data/headless.sh`) adds one camera move per tick to the demo's `.dem.json`. CS2 moves the camera only on ticks, so these are recorded at 128 fps, two frames per tick, and rewritten once to keep the frame of each tick that matches the camera (`guncam.steady`).
- The camera does not know the map, so it can go through walls. Pick another angle then. The demo does not say where the gun is, only where you are and look, so the gun camera follows your view: running and recoil move the gun in the picture, and for a moment while you crouch or stand up it dips and your head can show.
- Needs Steam's Linux runtime (SteamLinuxRuntime_sniper). If filming fails, the clip says so and the video cannot be exported until you try again, film it another way or remove it. MontCS never uses other footage or another clip in its place.

## Intro and outro

A preset can put something before and after the clips (Presets, Start and end). Both are off in Velocity, Cinematic and every preset from before there were any. They are whole bars long, end or start on a cut to the clips, and do not count towards the video's length.

- **Intro, Rapid kills, then black:** the last kill of up to 14 of the video's clips, at most a quarter of a second each, then at least a beat of black before the first clip. It uses the first-person recordings, so nothing new is recorded.
- **Intro, Slow shot of you:** a free camera follows you up to the first clip's first kill, along the way you just walked, so not through a wall. If you hardly moved it is behind you, and can be in one.
- **Intro, Fly-in, time frozen** (about three seconds)**:** the camera flies into your head while the world almost stands still, along the line you just walked, so not through a wall. If you hardly moved it comes from behind you, and can go through one.
- **Outro, You, then black** and **Last victim, you, then black:** free cameras at the end of the last clip; the picture fades out over two seconds.

Every video comes up from black in 0.3 seconds (the two intros with a camera take their whole length), and so does the first clip after the rapid kills. The music fades in over the first second, and all sound fades out over the last two. The rapid kills have only their gunshots, which come in over 0.3 seconds and are about half as loud as the others: there the music fades in once the picture is black. In the two intros with a camera the music takes the whole intro to come in, and starts muffled (only what is below 400 Hz) and opens up until the first clip starts. In an outro it gets muffled again until the end, and the gunshots there are muffled from the start. The timeline draws the song as loud as it plays.

The free cameras are recorded like the [gun cam](#gun-cam), once for each clip, and say so in the timeline until they are. How the frozen one works: CS2 ignores `demo_timescale` while it records, but with `cl_demo_freecam 1` and `+forward` its camera moves on every frame and not once a tick. That camera always flies at the same pace, so the way to your head decides how many ticks the shot has (under half a second), and they are recorded at the frame rate that makes 480 pictures of them, 4 seconds at 120, which the video plays a little faster (`fly`, `fly_fps` and `slow_down` in `guncam.py`). The first ticks, in which the camera gets going, are cut off. The server plans them (`bookends` in its `edit.py`).

## Good to know

- Close CS2 before you start. If Steam is closed, MontCS opens it in the background, waits until it has signed in, and leaves it open. With `gamescope` installed, CS2 records without a window, so you can keep using the PC; without it, leave CS2's window alone while it records. If you are Online in Steam, you appear offline while it records, so friends do not see you playing. Steam still counts it as CS2 playtime: CS2 cannot play demos without signing in to Steam.
- Recording takes about 5 seconds per second of footage plus 25 seconds per match, and about 1 GB of temporary space per second on the drive CS2 is on. Recordings are kept in `data/clips`.
- The preview plays small copies with the same timing as the final video. It leaves out motion blur, and is slightly brighter. The exported video has none of these differences.
- CS Demo Manager 3.21.1 overwrites your CS2 video and audio settings. This app backs them up to `data/cfg-backup` and puts them back afterwards. If it was killed while recording, start it again before you play.
- CS2 updates can break old demos, or CS Demo Manager itself. For the latter, put a newer release in `vendor/csdm`.
- Matches you removed are not downloaded again. To bring one back, add its demo file. For FACEIT and other sites, download the demo there and add it.
- The first song you add downloads an 80 MB beat detection model to `data/models`. Each model download is checked against its hash (`MODELS` in `csdm.py`).
- Song search and links need `node` or `deno`. Without one, add songs as files.
- ffmpeg is an LGPL build (`vendor/ffmpeg`, pinned in `setup.sh`), so nothing may use a GPL-only part of it: no `eq`, `perspective` or `libx264`. `test_edit.py` checks this. The flash, zoom and shake are drawn in Python (`edit.motion`), the colour grade is `lutyuv` (`edit.grade`).

## Code

`csdm.py` talks to CS Demo Manager, finds clips and protects the CS2 install. `edit.py` plans and renders; the two looks are the `PRESETS` at the top, the four ways time can run are the `TIMINGS`. `moves.py` finds, plans and draws the transitions made from your clips, `flight.py` the map flight, `guncam.py` the free camera, `game.py` how CS2 looks while it records; `ui/app/utils/preview.js` draws the same ones from the same numbers for the live preview. `app.py` is the engine, `ui/` the page (Nuxt), `src-tauri/` the window and the sign-in, prompt and setup windows. How the page is designed, and how to change it: `DESIGN.md`. Tests: `.venv/bin/python test_edit.py`. Licences of everything shipped: `.venv/bin/python scripts/notices.py` writes `THIRD_PARTY_NOTICES.txt`.
