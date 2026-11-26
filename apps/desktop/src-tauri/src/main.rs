// Munshi Desktop: the shop computer. By default it IS the shop's server: it starts the Munshi service on this computer, shows the
// shop app from it, and lets the owner connect the shop's phones (docs/DESKTOP_HUB.md). It can instead be pointed at a Munshi
// service elsewhere ("remote" mode, the earlier behaviour).
//
//  * The shop server is a child process (python -m munshi_cloud.hub). It prints one JSON line (ports, a per-start secret, the
//    certificate fingerprint) and stops when its standard input closes. A supervisor thread restarts it if it dies.
//  * Everything else (Records, Phones, Settings) is a page of the shop app itself; the shell only starts, shows and stops it.
//  * Closing the window keeps Munshi running in the tray (the computer serves the phones while it is on); Quit is in the tray menu.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::{
    fs,
    io::{BufRead, BufReader},
    path::{Path, PathBuf},
    process::{Child, ChildStdin, Command, Stdio},
    sync::{mpsc, Mutex},
    thread,
    time::{Duration, Instant},
};

use serde::{Deserialize, Serialize};
use tauri::{
    menu::{Menu, MenuItem},
    tray::TrayIconBuilder,
    AppHandle, Manager, RunEvent, WindowEvent,
};

#[derive(Serialize, Deserialize, Clone, Default)]
struct Settings {
    /// "server" (this computer runs the shop's server; the default) or "remote" (use the Munshi service at cloud_url)
    #[serde(default)]
    mode: String,
    /// Remote mode: where the Munshi service runs, for example https://munshi.example.com
    cloud_url: String,
    /// The Python that runs the shop server and the shop database (empty: `python` from PATH)
    python: String,
    /// Development: the repository folder that holds `cloud`, `agent` and `protocol` (empty when Munshi is installed)
    agent_path: String,
}

impl Settings {
    /// A developer chose to run the shop server from a Python or a Munshi folder. Nobody else can reach these settings any more.
    fn developer_server(&self) -> bool {
        self.mode == "server" && (!self.python.trim().is_empty() || !self.agent_path.trim().is_empty())
    }

    fn mode(&self) -> &str {
        // "server" (this computer runs the shop server from a Python it can find) only when a developer chose it AND pointed at a Python or a
        // Munshi folder. A shop owner never sees these settings any more, so an old saved "server" with neither is ignored.
        if self.developer_server() {
            "server"
        } else if !self.cloud_url.is_empty() {
            "remote"
        } else {
            "server"
        }
    }
}

/// The shop server's first output line. Only the address of its local listener is needed here: phones are managed in the shop app.
#[derive(Deserialize, Clone)]
struct HubInfo {
    local_port: u16,
}

#[derive(Default)]
struct Service {
    child: Option<Child>,
    stdin: Option<ChildStdin>,
}

#[derive(Default)]
struct Hub {
    service: Service,
    info: Option<HubInfo>,
    wanted: bool,
    starting: bool,
    recent_restarts: Vec<Instant>,
}

struct AppState {
    hub: Mutex<Hub>,
    home: Mutex<Option<tauri::Url>>,
}

fn data_dir(app: &AppHandle) -> Result<PathBuf, String> {
    let dir = app.path().app_data_dir().map_err(|e| e.to_string())?;
    fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    Ok(dir)
}

/// The address a shipped build points at when the owner has not set one. It is baked in at compile time:
///
///     MUNSHI_CLOUD_URL=https://munshi-api-fast.duckdns.org cargo tauri build
///
/// Left unset, the build defaults to DEFAULT_CLOUD_URL (https://munshi-api-fast.duckdns.org).
/// Nothing here is a secret: it is a public URL, and the desktop never holds a database password,
/// a wallet or a provider key -- it talks to the service over HTTPS and the service holds those.
const BUILD_CLOUD_URL: Option<&str> = option_env!("MUNSHI_CLOUD_URL");
const DEFAULT_CLOUD_URL: &str = "https://munshi-api-fast.duckdns.org";

fn load_settings(app: &AppHandle) -> Settings {
    let mut settings: Settings = data_dir(app)
        .ok()
        .and_then(|d| fs::read_to_string(d.join("settings.json")).ok())
        .and_then(|text| serde_json::from_str(&text).ok())
        .unwrap_or_default();
    // Where Munshi lives is part of the app, not a setting. An address saved by the old launcher (a developer's PC, an SSH tunnel that is
    // gone) must not override it: the window would show a cached copy of an old page instead of the service. Only a developer who set up
    // a local shop server keeps their own. A developer can still point a run at another service with the MUNSHI_CLOUD_URL environment variable.
    if !settings.developer_server() {
        let candidate = built_in_cloud_url();
        if valid_cloud_url(&candidate) {
            settings.cloud_url = candidate;
        }
    }
    settings
}

fn built_in_cloud_url() -> String {
    let chosen = std::env::var("MUNSHI_CLOUD_URL").ok().filter(|v| !v.trim().is_empty()).or_else(|| BUILD_CLOUD_URL.map(str::to_string));
    chosen.unwrap_or_else(|| DEFAULT_CLOUD_URL.to_string()).trim().trim_end_matches('/').to_string()
}

/// Plain http is allowed only to this computer -- a developer's own service, or an SSH tunnel to the VM. Anywhere
/// else it would send the owner's session token across the network in the clear.
fn is_local_host(host: &str) -> bool {
    matches!(host, "localhost" | "127.0.0.1" | "::1" | "[::1]") || host.ends_with(".localhost")
}

fn valid_cloud_url(url: &str) -> bool {
    match url.parse::<tauri::Url>() {
        Ok(parsed) => {
            let host = parsed.host_str().unwrap_or("");
            let scheme_ok = parsed.scheme() == "https" || (parsed.scheme() == "http" && is_local_host(host));
            scheme_ok
                && !host.is_empty()
                && parsed.username().is_empty()
                && parsed.password().is_none()
                && parsed.query().is_none()
                && parsed.fragment().is_none()
        }
        Err(_) => false,
    }
}

/// The shop server keeps an incident log, but it cannot write to it when it did not start. The app leaves one line for it to take in
/// at its next start: what failed, and the last lines of the server's own log.
fn note_incident(app: &AppHandle, code: &str, message: &str, log_name: &str) {
    use std::io::Write;
    let Ok(dir) = data_dir(app) else { return };
    let log_text = fs::read_to_string(dir.join(log_name)).unwrap_or_default();
    let tail: String = log_text.lines().rev().take(12).collect::<Vec<_>>().into_iter().rev().collect::<Vec<_>>().join("
");
    let at = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs_f64()).unwrap_or(0.0);
    let line = serde_json::json!({ "at": at, "source": "desktop", "severity": "error", "code": code, "message": message, "detail": tail });
    if let Ok(mut file) = fs::OpenOptions::new().create(true).append(true).open(dir.join("incidents.jsonl")) {
        let _ = writeln!(file, "{line}");
    }
}

/// The Munshi source folder to run the shop server from. The saved one when it exists; otherwise, for a development build, the repository the
/// app itself was built in (a saved folder can be gone: a deleted worktree). Empty when Munshi is installed and there is no source folder.
fn munshi_folder(saved: &str) -> String {
    let has_code = |p: &Path| p.join("cloud").join("munshi_cloud").is_dir();
    if !saved.is_empty() && has_code(Path::new(saved)) {
        return saved.to_string();
    }
    let found = std::env::current_exe().ok().and_then(|exe| exe.ancestors().find(|p| has_code(p)).map(|p| p.display().to_string()));
    found.unwrap_or_else(|| saved.to_string())
}

/// A Python child that speaks the "one JSON line, stop when stdin closes" protocol.
fn spawn_python(app: &AppHandle, module: &str, args: &[String], log_name: &str) -> Result<(Service, serde_json::Value), String> {
    let settings = load_settings(app);
    let python = if settings.python.trim().is_empty() { "python".to_string() } else { settings.python.clone() };
    let mut command = Command::new(&python);
    let source_tree = munshi_folder(settings.agent_path.trim());
    if source_tree.is_empty() {
        command.arg("-m").arg(module).args(args);
    } else {
        // Run from a Munshi folder: the program puts that folder's three source directories on its own search path, so it does not depend
        // on the environment the app was started from (a terminal can carry a PYTHONPATH or a Python setting of its own).
        let boot = "import sys, runpy; root = sys.argv.pop(1); sys.path[:0] = [root + '/cloud', root + '/protocol', root + '/agent'];                     name = sys.argv.pop(1); sys.argv[0] = name; runpy.run_module(name, run_name='__main__', alter_sys=True)";
        command.arg("-c").arg(boot).arg(&source_tree).arg(module).args(args);
        let root = PathBuf::from(&source_tree);
        let joined = std::env::join_paths([root.join("cloud"), root.join("protocol"), root.join("agent")]).map_err(|e| e.to_string())?;
        command.env("PYTHONPATH", joined);
    }
    // Diagnostics go to a log file the owner can send to support; the JSON line comes on standard output.
    let mut log_file = fs::File::create(data_dir(app)?.join(log_name)).ok();
    if let Some(file) = log_file.as_mut() {
        use std::io::Write;
        let _ = writeln!(file, "starting {module} with {python} (Munshi folder: {})", if source_tree.is_empty() { "none" } else { &source_tree });
    }
    let log = log_file.map(Stdio::from).unwrap_or_else(Stdio::null);
    command.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(log);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    let mut child = command.spawn().map_err(|e| format!("Could not start Python ({python}): {e}. Set the Python program in Settings, Advanced."))?;
    let stdout = child.stdout.take().ok_or("No output from the service.")?;
    let stdin = child.stdin.take();
    let (sender, receiver) = mpsc::channel();
    thread::spawn(move || {
        let mut line = String::new();
        let _ = BufReader::new(stdout).read_line(&mut line);
        let _ = sender.send(line);
    });
    let line = match receiver.recv_timeout(Duration::from_secs(40)) {
        Ok(line) if !line.trim().is_empty() => line,
        _ => {
            let _ = child.kill();
            note_incident(app, "hub_start_failed", "The shop server did not start.", log_name);
            return Err(format!("The service did not start. Check the Python program and the Munshi folder in Settings, Advanced (details in {log_name})."));
        }
    };
    let value: serde_json::Value = serde_json::from_str(line.trim()).map_err(|_| "The service answered something unexpected.".to_string())?;
    Ok((Service { child: Some(child), stdin }, value))
}

fn stop_service(service: &mut Service) {
    service.stdin.take(); // closing its input is how the service is told to stop and close its database cleanly
    if let Some(mut child) = service.child.take() {
        for _ in 0..50 {
            if matches!(child.try_wait(), Ok(Some(_))) {
                return;
            }
            thread::sleep(Duration::from_millis(100));
        }
        let _ = child.kill();
    }
}

fn alive(service: &mut Service) -> bool {
    service.child.as_mut().map(|c| matches!(c.try_wait(), Ok(None))).unwrap_or(false)
}

// ------------------------------------------------------------------ the shop server
fn launch_hub(app: &AppHandle) -> Result<HubInfo, String> {
    {
        let state = app.state::<AppState>();
        let mut hub = state.hub.lock().unwrap();
        if alive(&mut hub.service) {
            if let Some(info) = hub.info.clone() {
                return Ok(info);
            }
        }
        if hub.starting {
            return Err("The shop server is starting.".into());
        }
        hub.starting = true;
        hub.wanted = true;
    }
    let dir = data_dir(app).map(|d| d.join("hub"));
    let result = dir.and_then(|d| spawn_python(app, "munshi_cloud.hub", &["--dir".to_string(), d.display().to_string(), "--auth-url".to_string(), built_in_cloud_url()], "shop-server.log"));
    let state = app.state::<AppState>();
    let mut hub = state.hub.lock().unwrap();
    hub.starting = false;
    let (mut service, value) = result?;
    match serde_json::from_value::<HubInfo>(value) {
        Ok(info) => {
            hub.service = service;
            hub.info = Some(info.clone());
            Ok(info)
        }
        Err(_) => {
            stop_service(&mut service);
            Err("The shop server answered something unexpected.".into())
        }
    }
}

/// Restarts the shop server if it stops by itself, at most 5 times in 10 minutes (then the launcher's Try again starts it).
fn supervise(app: AppHandle) {
    thread::spawn(move || loop {
        thread::sleep(Duration::from_secs(3));
        let should_restart = {
            let state = app.state::<AppState>();
            let mut hub = state.hub.lock().unwrap();
            if !hub.wanted || hub.starting || hub.service.child.is_none() || alive(&mut hub.service) {
                false
            } else {
                hub.service = Service::default();
                hub.info = None;
                hub.recent_restarts.retain(|t| t.elapsed() < Duration::from_secs(600));
                if hub.recent_restarts.len() >= 5 {
                    hub.wanted = false;
                    false
                } else {
                    hub.recent_restarts.push(Instant::now());
                    true
                }
            }
        };
        if should_restart {
            let _ = launch_hub(&app);
        }
    });
}

// ------------------------------------------------------------------ windows
/// Show the shop app: from this computer's server, or from the remote service. `page` is an app route such as "records".
#[tauri::command]
fn open_shop(app: AppHandle, page: Option<String>) -> Result<(), String> {
    let settings = load_settings(&app);
    let route = page.filter(|p| p.chars().all(|c| c.is_ascii_alphanumeric() || c == '/' || c == '-')).map(|p| format!("#/{p}")).unwrap_or_default();
    let url = if settings.mode() == "remote" {
        format!("{}/app/{}", settings.cloud_url, route)
    } else {
        let info = launch_hub(&app)?;
        format!("http://127.0.0.1:{}/app/{}", info.local_port, route)
    };
    let window = app.get_webview_window("main").ok_or("The main window is not available.")?;
    window.navigate(url.parse().map_err(|_| "The address is not valid.".to_string())?).map_err(|e| e.to_string())
}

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

/// The tray's shortcuts: bring the window forward on a page of the shop app (Phones, Records, Settings). If the shop server cannot
/// be reached, the launcher page says why and offers Try again.
fn show_page(app: &AppHandle, page: Option<&str>) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.show();
        let _ = window.unminimize();
        let _ = window.set_focus();
    }
    if open_shop(app.clone(), page.map(str::to_string)).is_err() {
        show_home(app);
    }
}

fn stop_everything(app: &AppHandle) {
    let state = app.state::<AppState>();
    let mut hub = state.hub.lock().unwrap();
    hub.wanted = false;
    stop_service(&mut hub.service);
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.show();
                let _ = window.set_focus();
            }
        }))
        .manage(AppState { hub: Mutex::new(Hub::default()), home: Mutex::new(None) })
        .invoke_handler(tauri::generate_handler![open_shop])
        .setup(|app| {
            if let Some(window) = app.get_webview_window("main") {
                if let Ok(url) = window.url() {
                    *app.state::<AppState>().home.lock().unwrap() = Some(url);
                }
            }
            // The shop server starts with the app (the window shows its progress), and is watched from then on.
            if load_settings(app.handle()).mode() == "server" {
                let handle = app.handle().clone();
                thread::spawn(move || {
                    let _ = launch_hub(&handle);
                });
            }
            supervise(app.handle().clone());
            let open = MenuItem::with_id(app, "open", "Open Munshi", true, None::<&str>)?;
            let phones = MenuItem::with_id(app, "phones", "Phones", true, None::<&str>)?;
            let data = MenuItem::with_id(app, "data", "Records", true, None::<&str>)?;
            let settings = MenuItem::with_id(app, "settings", "Settings", true, None::<&str>)?;
            let quit = MenuItem::with_id(app, "quit", "Quit Munshi (the shop's phones will stop working)", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&open, &phones, &data, &settings, &quit])?;
            let mut tray = TrayIconBuilder::new().tooltip("Munshi is running").menu(&menu).on_menu_event(|app, event| match event.id.as_ref() {
                "open" => show_page(app, None),
                "phones" => show_page(app, Some("settings/team")),
                "data" => show_page(app, Some("records")),
                "settings" => show_page(app, Some("settings")),
                "quit" => {
                    stop_everything(app);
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
                stop_everything(app);
            }
        });
}
