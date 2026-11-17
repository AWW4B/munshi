// Munshi Desktop: the shop computer's window onto Munshi, and the home of the shop's own database.
//
//  * The main window shows the Munshi shop app from the cloud address the owner configured.
//  * "Shop data" is a second window for the shop's own database (their own tables, backups). It talks to a local service that this app
//    starts and stops; that service listens on 127.0.0.1 only, behind a per-start secret, and only this app knows the secret.
//  * Closing the window keeps Munshi running in the tray (the shop computer serves phones and WhatsApp while it is on); Quit is in the tray menu.
//
// The shop app loaded from the cloud has no access to this shell: only the pages bundled in ../ui may call the commands below.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::{
    fs,
    io::{BufRead, BufReader},
    path::PathBuf,
    process::{Child, ChildStdin, Command, Stdio},
    sync::{mpsc, Mutex},
    thread,
    time::Duration,
};

use serde::{Deserialize, Serialize};
use tauri::{
    menu::{Menu, MenuItem},
    tray::TrayIconBuilder,
    AppHandle, Manager, RunEvent, State, WebviewUrl, WebviewWindowBuilder, WindowEvent,
};

#[derive(Serialize, Deserialize, Clone, Default)]
struct Settings {
    /// Where the Munshi cloud runs, for example https://munshi.example.com or http://127.0.0.1:8080
    cloud_url: String,
    /// The Python that runs the local database service (empty: `python` from PATH)
    python: String,
    /// Development: the repository folder that holds `agent` and `protocol` (empty when Munshi's agent is installed)
    agent_path: String,
}

#[derive(Serialize, Clone)]
struct LocalInfo {
    port: u16,
    secret: String,
    encryption: String,
    /// Present only on the run that created the database. The window must show it to the owner once.
    recovery_key: Option<String>,
}

#[derive(Default)]
struct LocalDb {
    child: Option<Child>,
    stdin: Option<ChildStdin>,
    info: Option<LocalInfo>,
}

struct AppState {
    db: Mutex<LocalDb>,
    home: Mutex<Option<tauri::Url>>,
}

fn data_dir(app: &AppHandle) -> Result<PathBuf, String> {
    let dir = app.path().app_data_dir().map_err(|e| e.to_string())?;
    fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    Ok(dir)
}

fn load_settings(app: &AppHandle) -> Settings {
    data_dir(app)
        .ok()
        .and_then(|d| fs::read_to_string(d.join("settings.json")).ok())
        .and_then(|text| serde_json::from_str(&text).ok())
        .unwrap_or_default()
}

fn valid_cloud_url(url: &str) -> bool {
    match url.parse::<tauri::Url>() {
        Ok(parsed) => {
            (parsed.scheme() == "https" || parsed.scheme() == "http")
                && parsed.host_str().is_some()
                && parsed.username().is_empty()
                && parsed.password().is_none()
                && parsed.query().is_none()
                && parsed.fragment().is_none()
        }
        Err(_) => false,
    }
}

#[tauri::command]
fn get_settings(app: AppHandle) -> Settings {
    load_settings(&app)
}

#[tauri::command]
fn save_settings(app: AppHandle, mut settings: Settings) -> Result<(), String> {
    settings.cloud_url = settings.cloud_url.trim().trim_end_matches('/').to_string();
    if !settings.cloud_url.is_empty() && !valid_cloud_url(&settings.cloud_url) {
        return Err("The cloud address must look like https://munshi.example.com (no password, no extra parts).".into());
    }
    let text = serde_json::to_string_pretty(&settings).map_err(|e| e.to_string())?;
    fs::write(data_dir(&app)?.join("settings.json"), text).map_err(|e| e.to_string())
}

/// Show the Munshi shop app (from the configured cloud) in the main window.
#[tauri::command]
fn open_cloud(app: AppHandle) -> Result<(), String> {
    let settings = load_settings(&app);
    if settings.cloud_url.is_empty() {
        return Err("Set the cloud address first.".into());
    }
    let url = format!("{}/app/", settings.cloud_url);
    let window = app.get_webview_window("main").ok_or("The main window is not available.")?;
    window.navigate(url.parse().map_err(|_| "The cloud address is not valid.".to_string())?).map_err(|e| e.to_string())
}

/// Back to the settings page that ships inside this app.
fn show_home(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let home = app.state::<AppState>().home.lock().unwrap().clone();
        if let Some(url) = home {
            let _ = window.navigate(url);
        }
        let _ = window.show();
        let _ = window.set_focus();
    }
}

#[tauri::command]
fn start_local_db(app: AppHandle, state: State<AppState>) -> Result<LocalInfo, String> {
    let mut db = state.db.lock().unwrap();
    let running = db.child.as_mut().map(|c| matches!(c.try_wait(), Ok(None))).unwrap_or(false);
    if running {
        if let Some(info) = db.info.clone() {
            return Ok(LocalInfo { recovery_key: None, ..info });
        }
    }
    let settings = load_settings(&app);
    let shop_dir = data_dir(&app)?.join("shop");
    let python = if settings.python.trim().is_empty() { "python".to_string() } else { settings.python.clone() };
    let mut command = Command::new(&python);
    command.args(["-m", "munshi_agent.localdb", "--dir"]).arg(&shop_dir);
    if !settings.agent_path.trim().is_empty() {
        let root = PathBuf::from(settings.agent_path.trim());
        let joined = std::env::join_paths([root.join("agent"), root.join("protocol")]).map_err(|e| e.to_string())?;
        command.env("PYTHONPATH", joined);
    }
    command.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    let mut child = command.spawn().map_err(|e| format!("Could not start Python ({python}): {e}. Set the Python path in Settings."))?;
    let stdout = child.stdout.take().ok_or("No output from the database service.")?;
    let stdin = child.stdin.take();
    let (sender, receiver) = mpsc::channel();
    thread::spawn(move || {
        let mut line = String::new();
        let _ = BufReader::new(stdout).read_line(&mut line);
        let _ = sender.send(line);
    });
    let line = match receiver.recv_timeout(Duration::from_secs(25)) {
        Ok(line) if !line.trim().is_empty() => line,
        _ => {
            let _ = child.kill();
            return Err("The database service did not start. Check the Python path and the agent folder in Settings.".into());
        }
    };
    let value: serde_json::Value = serde_json::from_str(line.trim()).map_err(|_| "The database service answered something unexpected.".to_string())?;
    let info = LocalInfo {
        port: value["port"].as_u64().ok_or("No port from the database service.")? as u16,
        secret: value["secret"].as_str().ok_or("No secret from the database service.")?.to_string(),
        encryption: value["encryption"].as_str().unwrap_or("unknown").to_string(),
        recovery_key: value["recovery_key"].as_str().map(|s| s.to_string()),
    };
    db.child = Some(child);
    db.stdin = stdin;
    db.info = Some(LocalInfo { recovery_key: None, ..info.clone() }); // the recovery key is handed out once, here
    Ok(info)
}

#[tauri::command]
fn local_db_info(state: State<AppState>) -> Option<LocalInfo> {
    let mut db = state.db.lock().unwrap();
    let alive = db.child.as_mut().map(|c| matches!(c.try_wait(), Ok(None))).unwrap_or(false);
    if alive { db.info.clone() } else { None }
}

fn stop_db(state: &AppState) {
    let mut db = state.db.lock().unwrap();
    db.stdin.take(); // closing its input is how the service is told to stop and close the database cleanly
    if let Some(mut child) = db.child.take() {
        for _ in 0..40 {
            if matches!(child.try_wait(), Ok(Some(_))) {
                break;
            }
            thread::sleep(Duration::from_millis(100));
        }
        let _ = child.kill();
    }
    db.info = None;
}

#[tauri::command]
fn stop_local_db(state: State<AppState>) {
    stop_db(&state);
}

#[tauri::command]
fn open_shop_data(app: AppHandle) -> Result<(), String> {
    if let Some(window) = app.get_webview_window("shop-data") {
        let _ = window.show();
        return window.set_focus().map_err(|e| e.to_string());
    }
    WebviewWindowBuilder::new(&app, "shop-data", WebviewUrl::App("tables.html".into()))
        .title("Munshi: shop data")
        .inner_size(1100.0, 760.0)
        .min_inner_size(760.0, 520.0)
        .build()
        .map(|_| ())
        .map_err(|e| e.to_string())
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.show();
                let _ = window.set_focus();
            }
        }))
        .manage(AppState { db: Mutex::new(LocalDb::default()), home: Mutex::new(None) })
        .invoke_handler(tauri::generate_handler![get_settings, save_settings, open_cloud, start_local_db, local_db_info, stop_local_db, open_shop_data])
        .setup(|app| {
            if let Some(window) = app.get_webview_window("main") {
                if let Ok(url) = window.url() {
                    *app.state::<AppState>().home.lock().unwrap() = Some(url);
                }
            }
            let open = MenuItem::with_id(app, "open", "Open Munshi", true, None::<&str>)?;
            let data = MenuItem::with_id(app, "data", "Shop data", true, None::<&str>)?;
            let settings = MenuItem::with_id(app, "settings", "Settings", true, None::<&str>)?;
            let quit = MenuItem::with_id(app, "quit", "Quit Munshi (phones and WhatsApp will stop working)", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&open, &data, &settings, &quit])?;
            let mut tray = TrayIconBuilder::new().tooltip("Munshi is running").menu(&menu).on_menu_event(|app, event| match event.id.as_ref() {
                "open" => {
                    show_home(app);
                    let _ = open_cloud(app.clone());
                }
                "data" => {
                    let _ = open_shop_data(app.clone());
                }
                "settings" => show_home(app),
                "quit" => {
                    stop_db(&app.state::<AppState>());
                    app.exit(0);
                }
                _ => {}
            });
            if let Some(icon) = app.default_window_icon() {
                tray = tray.icon(icon.clone());
            }
            tray.build(app)?;
            Ok(())
        })
        .on_window_event(|window, event| {
            // Closing the main window hides it: the computer keeps serving the shop. Quit is in the tray menu.
            if let WindowEvent::CloseRequested { api, .. } = event {
                if window.label() == "main" {
                    api.prevent_close();
                    let _ = window.hide();
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("could not start Munshi Desktop")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                stop_db(&app.state::<AppState>());
            }
        });
}
