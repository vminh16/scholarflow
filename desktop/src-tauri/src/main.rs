//! ScholarFlow desktop shell.
//!
//! The window first shows `ui/index.html` (a splash). Meanwhile the bundled Python backend
//! (`backend/scholarflow-backend desktop`) starts, prints `READY <url>`, and the window navigates
//! to that URL: from then on everything (setup, model download, reading) is the backend's web UI.
//!
//! The backend exits when its stdin closes, so it never outlives this process, even after a crash.
//! Its log goes to `<app log dir>/backend.log`.
//!
//! Development: set `SCHOLARFLOW_DEV_URL=http://127.0.0.1:8799` and run `scholarflow desktop
//! --port 8799` yourself; the shell then only opens a window on it.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::fs::File;
use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::thread;
use std::time::Duration;

use tauri::{AppHandle, Manager, RunEvent, Url};

const BACKEND_EXE: &str = if cfg!(windows) { "scholarflow-backend.exe" } else { "scholarflow-backend" };

/// The running backend; taken and stopped on exit.
struct Backend(Mutex<Option<Child>>);

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .manage(Backend(Mutex::new(None)))
        .setup(|app| {
            let handle = app.handle().clone();
            thread::spawn(move || {
                if let Err(err) = launch(&handle) {
                    show_error(&handle, "Không khởi động được ScholarFlow", &err);
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("failed to build the Tauri app")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                stop_backend(app);
            }
        });
}

/// Start (or, in development, find) the backend and point the window at it.
fn launch(app: &AppHandle) -> Result<(), String> {
    let url = match std::env::var("SCHOLARFLOW_DEV_URL") {
        Ok(url) => url,
        Err(_) => spawn_backend(app)?,
    };
    let url = Url::parse(&url).map_err(|e| format!("bad backend URL {url}: {e}"))?;
    let window = app.get_webview_window("main").ok_or("main window is missing")?;
    window.navigate(url).map_err(|e| e.to_string())
}

fn spawn_backend(app: &AppHandle) -> Result<String, String> {
    let resources = app.path().resource_dir().map_err(|e| e.to_string())?;
    let exe = resources.join("backend").join(BACKEND_EXE);
    let log_path = log_file(app)?;
    let log = File::create(&log_path).map_err(|e| format!("{}: {e}", log_path.display()))?;

    let mut cmd = Command::new(&exe);
    cmd.args(["desktop", "--watch-stdin", "--llama-dir"])
        .arg(resources.join("llama"))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::from(log));
    hide_console(&mut cmd);
    let mut child = cmd.spawn().map_err(|e| format!("cannot start {}: {e}", exe.display()))?;

    let stdout = child.stdout.take().ok_or("backend stdout is not piped")?;
    let mut lines = BufReader::new(stdout).lines();
    // The backend prints nothing else on stdout before READY (logs go to stderr).
    let url = loop {
        match lines.next() {
            Some(Ok(line)) => {
                if let Some(url) = line.strip_prefix("READY ") {
                    break url.trim().to_string();
                }
            }
            _ => {
                let _ = child.wait();
                return Err(format!("the backend stopped during start; see {}", log_path.display()));
            }
        }
    };
    // keep draining stdout so the backend never blocks on a full pipe
    thread::spawn(move || lines.for_each(drop));
    *app.state::<Backend>().0.lock().unwrap() = Some(child);
    Ok(url)
}

fn stop_backend(app: &AppHandle) {
    let Some(mut child) = app.state::<Backend>().0.lock().unwrap().take() else { return };
    drop(child.stdin.take()); // EOF: the backend shuts llama-server down and exits
    for _ in 0..50 {
        if matches!(child.try_wait(), Ok(Some(_))) {
            return;
        }
        thread::sleep(Duration::from_millis(100));
    }
    let _ = child.kill();
}

fn log_file(app: &AppHandle) -> Result<PathBuf, String> {
    let dir = app.path().app_log_dir().map_err(|e| e.to_string())?;
    std::fs::create_dir_all(&dir).map_err(|e| format!("{}: {e}", dir.display()))?;
    Ok(dir.join("backend.log"))
}

fn show_error(app: &AppHandle, message: &str, detail: &str) {
    eprintln!("{message}: {detail}");
    if let Some(window) = app.get_webview_window("main") {
        let js = format!("window.showError({:?}, {:?})", message, detail);
        let _ = window.eval(&js);
    }
}

#[cfg(windows)]
fn hide_console(cmd: &mut Command) {
    use std::os::windows::process::CommandExt;
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    cmd.creation_flags(CREATE_NO_WINDOW);
}

#[cfg(not(windows))]
fn hide_console(_cmd: &mut Command) {}
