// The MontCS window. It starts the engine (app.py, frozen in releases), tells the page where it answers, and stops
// it by closing its stdin: the engine then cancels a running job, which puts the user's CS2 settings back, and exits.
// Quitting asks first when that would cancel something the person asked for.
//
// It can stay in the background: closing the window then only hides it, and a tray icon brings it back. The engine
// says when the player closes CS2, and the shell asks in a small window whether to record their highlights.
// Until this PC is signed in, a small sign-in window takes the main window's place; then, until the person has set
// their defaults (or skipped it), the setup window does.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::ffi::CString;
use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::TrayIconBuilder;
use tauri::webview::Color;
use tauri::{AppHandle, Emitter, LogicalSize, Manager, Monitor, RunEvent, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent};
use tauri_plugin_autostart::ManagerExt;
use tauri_plugin_dialog::{DialogExt, MessageDialogButtons};

/// What a login start passes, so the window stays hidden until it is needed.
const BACKGROUND_ARG: &str = "--background";
/// The exit code the page asks for a restart with (restart() in useMontage.ts). Tauri's own restart cannot wait for
/// the engine: it ignores prevent_exit.
const RESTART: i32 = 100;

#[derive(Default)]
struct Engine {
    child: Mutex<Option<Child>>,
    ready: Mutex<Option<Value>>, // {url, token} once it has said so
    doing: Mutex<Option<String>>, // the job that quitting would cancel
    asking: AtomicBool,           // whether to quit all the same
    quitting: AtomicBool,
}

/// The person's choices about running in the background, kept in the app's config folder.
#[derive(Clone, Serialize, Deserialize)]
#[serde(default)]
struct Settings {
    background: bool, // closing the window keeps MontCS running
    ask: bool,        // ask to record highlights when the player closes CS2
    set_up: bool,     // the setup window was finished or skipped
}

impl Default for Settings {
    fn default() -> Self {
        Self { background: true, ask: true, set_up: false }
    }
}

#[derive(Default)]
struct Prefs(Mutex<Settings>);

fn settings_file(app: &AppHandle) -> Result<PathBuf, String> {
    Ok(app.path().app_config_dir().map_err(|e| e.to_string())?.join("settings.json"))
}

fn load_settings(app: &AppHandle) -> Settings {
    let text = settings_file(app).and_then(|f| std::fs::read_to_string(f).map_err(|e| e.to_string()));
    text.ok().and_then(|t| serde_json::from_str(&t).ok()).unwrap_or_default()
}

fn save_settings(app: &AppHandle, settings: &Settings) -> Result<(), String> {
    let file = settings_file(app)?;
    let saved = (|| {
        std::fs::create_dir_all(file.parent().expect("a folder"))?;
        let part = file.with_extension("json.part");
        std::fs::write(&part, serde_json::to_vec_pretty(settings)?)?;
        std::fs::rename(part, &file) // whole or not at all
    })();
    saved.map_err(|e: std::io::Error| format!("Could not save the settings: {e}"))
}

/// Where the user's demos, clips and videos live. In development: the checkout's data/, as before.
fn data_dir(app: &AppHandle) -> Result<PathBuf, String> {
    if cfg!(debug_assertions) {
        return Ok(PathBuf::from(concat!(env!("CARGO_MANIFEST_DIR"), "/../data")));
    }
    // its own folder: the app data folder also holds the webview's storage and caches
    Ok(app.path().app_data_dir().map_err(|e| e.to_string())?.join("library"))
}

fn start_engine(app: &AppHandle) -> Result<Child, String> {
    let mut command = if cfg!(debug_assertions) {
        let root = concat!(env!("CARGO_MANIFEST_DIR"), "/..");
        let mut command = Command::new(format!("{root}/.venv/bin/python"));
        command.arg(format!("{root}/app.py"));
        command
    } else {
        // bundle.linux.*.files puts it here: inside the AppImage when run as one ($APPDIR), else the deb's place
        let root = PathBuf::from(std::env::var("APPDIR").unwrap_or_else(|_| "/".into()));
        Command::new(root.join("usr/share/montcs/engine/montcs-engine"))
    };
    // The server's address is baked in by the release build (CI sets MONTCS_SERVER); in development it comes from the shell.
    if let Some(server) = option_env!("MONTCS_SERVER") {
        command.env("MONTCS_SERVER", server);
    }
    command
        .env("MONTCS_DATA", data_dir(app)?)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| format!("Could not start the engine: {e}"))
}

/// Reads the engine's READY line, then acts on the events it prints ({"event": ...}) and logs everything else.
fn watch_engine(app: AppHandle, mut child: Child) {
    let stdout = child.stdout.take().expect("piped stdout");
    let stderr = child.stderr.take().expect("piped stderr");
    app.state::<Engine>().child.lock().unwrap().replace(child);
    std::thread::spawn(move || {
        for line in BufReader::new(stderr).lines().map_while(Result::ok) {
            log::info!(target: "engine", "{line}");
        }
    });
    std::thread::spawn(move || {
        let mut lines = BufReader::new(stdout).lines().map_while(Result::ok);
        match lines.next().map(|line| serde_json::from_str::<Value>(&line)) {
            Some(Ok(ready)) if ready["ready"] == true => {
                let found = json!({"url": format!("http://127.0.0.1:{}", ready["port"]), "token": ready["token"]});
                app.state::<Engine>().ready.lock().unwrap().replace(found);
            }
            other => log::error!(target: "engine", "no READY line: {other:?}"),
        }
        for line in lines {
            match serde_json::from_str::<Value>(&line) {
                Ok(said) if said["event"] == "cs2-closed" => ask_to_record(&app),
                Ok(said) if said["event"] == "busy" => {
                    *app.state::<Engine>().doing.lock().unwrap() = said["doing"].as_str().map(String::from);
                }
                _ => log::info!(target: "engine", "{line}"),
            }
        }
        // stdout closed: the engine has stopped
        if !app.state::<Engine>().quitting.load(Ordering::SeqCst) {
            log::error!(target: "engine", "stopped unexpectedly");
            let _ = app.emit("engine-exit", ());
        }
    });
}

/// Brings the main window forward, or the sign-in window while this PC is not signed in, or the setup window until
/// the defaults are set.
fn show_main(app: &AppHandle) {
    if !has_license(app) {
        return open_sign_in(app);
    }
    if !app.state::<Prefs>().0.lock().unwrap().set_up {
        return open_setup(app);
    }
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.show();
        let _ = window.unminimize();
        let _ = window.set_focus();
    }
}

/// Whether this PC has a license key, as the engine keeps it (remote.py). Whether the key still works only the server
/// knows: when it does not, the engine forgets it and the main page asks for the sign-in window (sign_in).
fn has_license(app: &AppHandle) -> bool {
    data_dir(app).is_ok_and(|dir| dir.join("license.json").is_file())
}

/// The small window for the license key, in place of the main one. The page shows it when its window is "sign-in".
fn open_sign_in(app: &AppHandle) {
    if let Some(main) = app.get_webview_window("main") {
        let _ = main.hide();
    }
    if let Some(window) = app.get_webview_window("sign-in") {
        let _ = window.show();
        let _ = window.unminimize();
        let _ = window.set_focus();
        return;
    }
    let made = WebviewWindowBuilder::new(app, "sign-in", WebviewUrl::default())
        .title("Sign in")
        .inner_size(480.0, 520.0)
        .resizable(false)
        .maximizable(false)
        .center()
        .background_color(Color(13, 13, 12, 255))
        .disable_drag_drop_handler()
        .build();
    if let Err(error) = made {
        log::error!("could not open the sign-in window: {error}");
    }
}

/// The size a window opens at: `most`, or what the screen has room for beside its panels and the title bar (a small laptop
/// at 125% has about 614 points of height). On Wayland nothing else makes it fit: KDE left the timeline below the screen.
fn fitting(app: &AppHandle, most: (f64, f64), least: (f64, f64)) -> LogicalSize<f64> {
    let width = |screen: &Monitor| screen.size().to_logical::<f64>(screen.scale_factor()).width;
    // shortcut: on Wayland none is the primary one and nobody says on which it opens, so the widest; on a smaller one
    // beside it the window can still be too large. Fit it again once it is shown (current_monitor) if that comes up.
    let widest = || app.available_monitors().ok()?.into_iter().max_by(|a, b| width(a).total_cmp(&width(b)));
    let Some(screen) = app.primary_monitor().ok().flatten().or_else(widest) else { return LogicalSize::new(most.0, most.1) };
    let room = screen.work_area().size.to_logical::<f64>(screen.scale_factor());
    // 96: the title bar, and the desktop's panel, which Wayland counts as room
    LogicalSize::new((room.width - 32.0).clamp(least.0, most.0), (room.height - 96.0).clamp(least.1, most.1))
}

/// The medium window that sets the defaults for every video, in place of the main one. The page shows it when its
/// window is "setup".
fn open_setup(app: &AppHandle) {
    if let Some(main) = app.get_webview_window("main") {
        let _ = main.hide();
    }
    if let Some(window) = app.get_webview_window("setup") {
        let _ = window.show();
        let _ = window.unminimize();
        let _ = window.set_focus();
        return;
    }
    // never under 760x540, where the page still fits: its columns scroll, and its example shrinks to the space left
    let size = fitting(app, (960.0, 640.0), (760.0, 540.0));
    let made = WebviewWindowBuilder::new(app, "setup", WebviewUrl::default())
        .title("Set up MontCS")
        .inner_size(size.width, size.height)
        .min_inner_size(760.0, 540.0)
        .resizable(true)
        .maximizable(false)
        .center()
        .background_color(Color(13, 13, 12, 255))
        .disable_drag_drop_handler()
        .build();
    if let Err(error) = made {
        log::error!("could not open the setup window: {error}");
    }
}

/// The setup window is done, finished or skipped: it is not shown by itself again, and the main window takes its place.
fn setup_finished(app: &AppHandle) -> Result<(), String> {
    {
        let prefs = app.state::<Prefs>();
        let mut now = prefs.0.lock().unwrap();
        now.set_up = true;
        save_settings(app, &now)?;
    }
    show_main(app);
    app.emit_to("main", "setup-done", ()).map_err(|e| e.to_string())
}

/// The player closed CS2 (not one of the engine's recordings): offer to record their highlights, in a small window of
/// its own, so the main one can stay hidden. The page shows the question when its window is called "prompt".
fn ask_to_record(app: &AppHandle) {
    if !app.state::<Prefs>().0.lock().unwrap().ask {
        return;
    }
    if let Some(prompt) = app.get_webview_window("prompt") {
        let _ = prompt.set_focus();
        return;
    }
    let made = WebviewWindowBuilder::new(app, "prompt", WebviewUrl::default())
        .title("MontCS")
        .inner_size(460.0, 312.0)
        .resizable(false)
        .maximizable(false)
        .minimizable(false)
        .always_on_top(true)
        .center()
        .background_color(Color(13, 13, 12, 255))
        .disable_drag_drop_handler()
        .build();
    if let Err(error) = made {
        log::error!("could not ask to record highlights: {error}");
    }
}

/// Asks whether to quit although the engine is doing something, and quits on a yes.
fn ask_to_quit(app: &AppHandle, doing: &str) {
    if app.state::<Engine>().asking.swap(true, Ordering::SeqCst) {
        return; // the question is on screen already
    }
    let mut question = app
        .dialog()
        .message(format!("MontCS is still busy {}{}. Quitting cancels that.", doing[..1].to_lowercase(), &doing[1..]))
        .title("Quit MontCS?")
        .buttons(MessageDialogButtons::OkCancelCustom("Quit".into(), "Keep going".into()));
    if let Some(main) = app.get_webview_window("main").filter(|main| main.is_visible().unwrap_or(false)) {
        question = question.parent(&main);
    }
    let app = app.clone();
    question.show(move |yes| {
        let engine = app.state::<Engine>();
        engine.asking.store(false, Ordering::SeqCst);
        if yes {
            engine.doing.lock().unwrap().take();
            app.exit(0);
        }
    });
}

/// Whether a tray icon can be shown. It needs libayatana-appindicator3 (or libappindicator3), and building one without
/// it panics; without one, MontCS still runs in the background, and opening it again shows the window.
fn tray_available() -> bool {
    ["libayatana-appindicator3.so.1", "libappindicator3.so.1"].iter().any(|name| {
        let name = CString::new(*name).expect("no NUL");
        // SAFETY: loading and unloading a library by name; nothing of it is called here
        unsafe {
            let handle = libc::dlopen(name.as_ptr(), libc::RTLD_LAZY | libc::RTLD_LOCAL);
            !handle.is_null() && libc::dlclose(handle) == 0
        }
    })
}

fn add_tray(app: &AppHandle) -> tauri::Result<()> {
    let open = MenuItem::with_id(app, "open", "Open MontCS", true, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "Quit MontCS", true, None::<&str>)?;
    let menu = Menu::with_items(app, &[&open, &PredefinedMenuItem::separator(app)?, &quit])?;
    let mut tray = TrayIconBuilder::with_id("main")
        .tooltip("MontCS")
        .menu(&menu)
        .on_menu_event(|app, event| match event.id.as_ref() {
            "open" => show_main(app),
            "quit" => app.exit(0), // RunEvent::ExitRequested stops the engine first
            _ => {}
        });
    if let Some(icon) = app.default_window_icon() {
        tray = tray.icon(icon.clone());
    }
    tray.build(app)?;
    Ok(())
}

/// Where the engine answers and its token, once it is ready.
#[tauri::command]
async fn engine(state: tauri::State<'_, Engine>) -> Result<Value, String> {
    for _ in 0..1200 {
        if let Some(found) = state.ready.lock().unwrap().clone() {
            return Ok(found);
        }
        let gone = match state.child.lock().unwrap().as_mut() {
            Some(child) => !matches!(child.try_wait(), Ok(None)),
            None => true,
        };
        if gone {
            return Err("The engine could not start. Is MontCS already running?".into());
        }
        tokio::time::sleep(std::time::Duration::from_millis(50)).await;
    }
    Err("The engine took more than a minute to start.".into())
}

/// Asks where to save a finished video, then copies it there. False when the person cancels.
#[tauri::command]
async fn save_video(app: AppHandle, name: String) -> Result<bool, String> {
    // Only a plain file name from the videos folder: the page must not be able to read anything else.
    let plain = name.ends_with(".mp4") && !name.starts_with('.') && !name.contains(['/', '\\', '\0']);
    let source = data_dir(&app)?.join("out").join(&name);
    if !plain || !source.is_file() {
        return Err("That video is not there any more.".into());
    }
    let picked = app.dialog().file().set_file_name(&name).add_filter("Video", &["mp4"]).blocking_save_file();
    let Some(target) = picked else { return Ok(false) };
    let target = target.into_path().map_err(|e| e.to_string())?;
    std::fs::copy(&source, &target).map_err(|e| format!("Could not save the video: {e}"))?;
    Ok(true)
}

/// The background settings, and whether MontCS starts at login (null when that cannot be read).
#[tauri::command]
fn settings(app: AppHandle, prefs: tauri::State<'_, Prefs>) -> Value {
    let now = prefs.0.lock().unwrap().clone();
    json!({"background": now.background, "ask": now.ask, "set_up": now.set_up, "autostart": app.autolaunch().is_enabled().ok()})
}

/// Changes the settings given; returns them all, as settings() does.
#[tauri::command]
fn set_settings(
    app: AppHandle,
    prefs: tauri::State<'_, Prefs>,
    background: Option<bool>,
    ask: Option<bool>,
    autostart: Option<bool>,
) -> Result<Value, String> {
    if let Some(on) = autostart {
        let launch = app.autolaunch();
        if on { launch.enable() } else { launch.disable() }.map_err(|e| format!("Could not change starting at login: {e}"))?;
    }
    {
        let mut now = prefs.0.lock().unwrap();
        now.background = background.unwrap_or(now.background);
        now.ask = ask.unwrap_or(now.ask);
        save_settings(&app, &now)?;
    }
    Ok(settings(app, prefs))
}

/// The main page found that this PC is not signed in (any more): the sign-in window takes its place.
#[tauri::command]
fn sign_in(app: AppHandle) {
    open_sign_in(&app);
}

/// The sign-in window's key worked: the main window takes its place, and its page looks again.
#[tauri::command]
fn signed_in(app: AppHandle, window: WebviewWindow) -> Result<(), String> {
    show_main(&app);
    app.emit_to("main", "signed-in", ()).map_err(|e| e.to_string())?;
    window.destroy().map_err(|e| e.to_string())
}

/// Settings asks to set the defaults again: the setup window takes the main window's place.
#[tauri::command]
fn setup(app: AppHandle) {
    open_setup(&app);
}

/// The setup window kept its choices (the page saved them), or was skipped: the main window takes its place, and
/// its page takes the new defaults.
#[tauri::command]
fn setup_done(app: AppHandle, window: WebviewWindow) -> Result<(), String> {
    setup_finished(&app)?;
    window.destroy().map_err(|e| e.to_string())
}

/// The prompt's answer: "record" brings the main window and has it start, "never" stops these questions, anything
/// else only closes the prompt.
#[tauri::command]
async fn answer_prompt(app: AppHandle, window: WebviewWindow, prefs: tauri::State<'_, Prefs>, answer: String) -> Result<(), String> {
    if answer == "never" {
        let mut now = prefs.0.lock().unwrap();
        now.ask = false;
        save_settings(&app, &now)?;
    }
    if answer == "record" {
        show_main(&app);
        app.emit_to("main", "record-highlights", ()).map_err(|e| e.to_string())?;
    }
    window.destroy().map_err(|e| e.to_string())
}

fn main() {
    tauri::Builder::default()
        // first, so a second launch only brings this window forward
        .plugin(tauri_plugin_single_instance::init(|app, _, _| show_main(app)))
        .plugin(tauri_plugin_log::Builder::new().level(log::LevelFilter::Info).build())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_process::init())
        .plugin(tauri_plugin_autostart::Builder::new().arg(BACKGROUND_ARG).build())
        .manage(Engine::default())
        .manage(Prefs::default())
        .invoke_handler(tauri::generate_handler![engine, save_video, settings, set_settings, answer_prompt, sign_in, signed_in, setup, setup_done])
        .setup(|app| {
            // Only builds given the signing key's public half and the update address (by CI, through --config) update.
            if app.config().plugins.0.contains_key("updater") {
                app.handle().plugin(tauri_plugin_updater::Builder::new().build())?;
            }
            let handle = app.handle().clone();
            *app.state::<Prefs>().0.lock().unwrap() = load_settings(&handle);
            if tray_available() {
                add_tray(&handle)?;
            } else {
                log::warn!("no tray icon: libayatana-appindicator3 is not installed");
            }
            if let (Some(main), Some(made)) = (app.get_webview_window("main"), app.config().app.windows.first()) {
                let least = (made.min_width.unwrap_or_default(), made.min_height.unwrap_or_default());
                main.set_size(fitting(&handle, (made.width, made.height), least))?;
            }
            // the window starts hidden (tauri.conf.json); a start at login leaves it so. Not signed in: the sign-in window.
            if !std::env::args().any(|arg| arg == BACKGROUND_ARG) {
                show_main(&handle);
            }
            let child = start_engine(&handle)?;
            watch_engine(handle, child);
            Ok(())
        })
        .on_window_event(|window, event| {
            let WindowEvent::CloseRequested { api, .. } = event else { return };
            let app = window.app_handle();
            let background = app.state::<Prefs>().0.lock().unwrap().background;
            match window.label() {
                "main" if background => {
                    api.prevent_close();
                    let _ = window.hide();
                }
                // MontCS closes with its window, unless the person keeps it going (ask_to_quit)
                "main" => {
                    api.prevent_close();
                    app.exit(0);
                }
                // Closed without signing in: as when the main window is closed, which is hidden behind it meanwhile.
                "sign-in" if !background => app.exit(0),
                // Closed without finishing: as skipping it, so it does not come back by itself.
                "setup" => {
                    if let Err(error) = setup_finished(app) {
                        log::error!("{error}");
                    }
                }
                _ => {}
            }
        })
        .build(tauri::generate_context!())
        .expect("error while building MontCS")
        .run(|app, event| {
            if let RunEvent::ExitRequested { code, api, .. } = event {
                let state = app.state::<Engine>();
                let doing = state.doing.lock().unwrap().clone();
                if let (Some(0), Some(doing)) = (code, doing) {
                    api.prevent_exit();
                    return ask_to_quit(app, &doing);
                }
                let Some(mut child) = state.child.lock().unwrap().take() else { return };
                // Wait for the engine: it closes a recording's CS2 and puts its settings back.
                // shortcut: the window is gone meanwhile, and a second launch finds nothing to show; a "finishing" window would fix that.
                api.prevent_exit();
                state.quitting.store(true, Ordering::SeqCst);
                for window in app.webview_windows().values() {
                    let _ = window.hide();
                }
                drop(child.stdin.take()); // EOF: the engine's signal to stop
                let app = app.clone();
                std::thread::spawn(move || {
                    let _ = child.wait();
                    if code == Some(RESTART) {
                        app.restart();
                    } else {
                        app.exit(code.unwrap_or(0));
                    }
                });
            }
        });
}
