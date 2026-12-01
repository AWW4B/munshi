//! Desktop shell: serves the bundled UI on one origin and forwards `/api/*` to the
//! shop server, so cookies, uploads, images and downloads behave as in a browser.
mod shop;
use shop::Shop;
use std::{fs, io::Read, path::PathBuf, sync::{atomic::{AtomicUsize, Ordering}, Mutex}, time::{Duration, Instant}};
use tauri::{http, webview::NewWindowResponse, Manager, Url, WebviewUrl, WebviewWindowBuilder};
use tauri_plugin_opener::OpenerExt;

/// The session cookie, kept on disk so a restart stays signed in (as a browser would).
struct Session { cookie: Mutex<String>, file: PathBuf }

fn send(shop: &Shop, session: &Session, req: &http::Request<Vec<u8>>) -> Result<ureq::Response, ureq::Error> {
  let target = format!("{}{}", shop.url, req.uri().path_and_query().map_or("/", |p| p.as_str()));
  let mut call = ureq::request(req.method().as_str(), &target);
  for name in ["content-type", "accept", "authorization", "x-acting-business", "x-agent-action", "idempotency-key"] {
    if let Some(v) = req.headers().get(name).and_then(|v| v.to_str().ok()) { call = call.set(name, v); }
  }
  let cookie = session.cookie.lock().unwrap().clone();
  if !cookie.is_empty() { call = call.set("cookie", &cookie); }
  if req.body().is_empty() { call.call() } else { call.send_bytes(req.body()) }
}

fn forward(shop: &Shop, session: &Session, req: http::Request<Vec<u8>>) -> http::Response<Vec<u8>> {
  let since = Instant::now();
  let res = loop {
    match send(shop, session, &req) {
      Ok(res) | Err(ureq::Error::Status(_, res)) => break res,
      // Nothing was sent, so trying again cannot post anything twice.
      Err(e) if e.kind() == ureq::ErrorKind::ConnectionFailed && shop.starting(since) =>
        std::thread::sleep(Duration::from_millis(250)),
      Err(_) => return unreachable_server(shop.down_message()),
    }
  };

  if let Some(set) = res.header("set-cookie") {
    let value = if set.contains("Max-Age=0") { "" } else { set.split(';').next().unwrap_or("") };
    *session.cookie.lock().unwrap() = value.to_string();
    if let Err(e) = fs::write(&session.file, value) { eprintln!("could not save session: {e}"); }
  }
  // A failed download link would otherwise leave the window on raw JSON with no way back.
  let page_load = req.headers().get("accept").and_then(|v| v.to_str().ok()).is_some_and(|a| a.starts_with("text/html"));
  if page_load && res.status() >= 400 { return error_page(res.status(), &res.into_string().unwrap_or_default()); }
  let mut out = http::Response::builder().status(res.status());
  for name in ["content-type", "content-disposition", "cache-control", "x-request-id"] {
    if let Some(v) = res.header(name) { out = out.header(name, v); }
  }
  let mut body = Vec::new();
  if res.into_reader().read_to_end(&mut body).is_err() { return unreachable_server(shop.down_message()); }
  out.body(body).unwrap_or_else(|_| unreachable_server(shop.down_message()))
}

fn error_page(status: u16, body: &str) -> http::Response<Vec<u8>> {
  let message = serde_json::from_str::<serde_json::Value>(body).ok()
    .and_then(|v| v["detail"].as_str().map(str::to_owned))
    .unwrap_or_else(|| format!("Request failed ({status})"))
    .replace('&', "&amp;").replace('<', "&lt;");
  let html = format!("<!doctype html><meta charset=utf-8><body style='font-family:system-ui;padding:40px'>    <p>{message}</p><p><a href='/dashboard' onclick='history.back();return false'>Go back</a></p>");
  http::Response::builder().status(status).header("content-type", "text/html; charset=utf-8")
    .body(html.into_bytes()).unwrap()
}

fn unreachable_server(message: &str) -> http::Response<Vec<u8>> {
  http::Response::builder().status(502).header("content-type", "application/json")
    .body(serde_json::json!({ "detail": message }).to_string().into_bytes()).unwrap()
}

fn is_app_url(url: &Url) -> bool {
  url.scheme() == "pos" || url.host_str() == Some("pos.localhost")
    || matches!(url.scheme(), "about" | "blob" | "data")
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
  let remote = std::env::var("POS_SERVER").ok().or_else(|| option_env!("POS_SERVER").map(str::to_owned));
  // Website pages (agent download) open in the system browser.
  let site = option_env!("POS_SITE").unwrap_or("https://munshipos.duckdns.org");

  tauri::Builder::default()
    // Two copies would run two servers over one database: focus the first instead.
    .plugin(tauri_plugin_single_instance::init(|app, _, _| {
      if let Some(window) = app.get_webview_window("main") { let _ = window.unminimize(); let _ = window.set_focus(); }
    }))
    // Rust handles links; the plugin's own click handler would swallow "Open file".
    .plugin(tauri_plugin_opener::Builder::new().open_js_links_on_click(false).build())
    .register_asynchronous_uri_scheme_protocol("pos", move |ctx, req, responder| {
      let app = ctx.app_handle().clone();
      std::thread::spawn(move || {
        let path = req.uri().path().to_string();
        responder.respond(if (path.starts_with("/api/") || path.starts_with("/q/")) {
          forward(&app.state::<Shop>(), &app.state::<Session>(), req)
        // Only pages are served here; a stray POST must fail rather than "succeed" with HTML.
        } else if req.method() != http::Method::GET {
          http::Response::builder().status(405).body(Vec::new()).unwrap()
        // Unknown paths are client-side routes; `tauri dev` has no built-in fallback.
        } else if let Some(asset) = app.asset_resolver().get(path)
          .or_else(|| app.asset_resolver().get("index.html".into())) {
          http::Response::builder().header("content-type", asset.mime_type).body(asset.bytes).unwrap()
        } else {
          http::Response::builder().status(404).body(Vec::new()).unwrap()
        });
      });
    })
    .setup(move |app| {
      let dir = app.path().app_data_dir()?;
      fs::create_dir_all(&dir)?;
      let file = dir.join("session");
      let cookie = fs::read_to_string(&file).unwrap_or_default();
      app.manage(Session { cookie: Mutex::new(cookie), file });
      app.manage(match &remote {
        Some(url) => Shop::remote(url),
        // Shop data: under Local AppData, which installing an update leaves alone.
        None => Shop::start(&app.path().resource_dir()?, &app.path().app_local_data_dir()?.join("data"))?,
      });
      let site = remote.clone().unwrap_or_else(|| site.to_owned());

      let handle = app.handle().clone();
      let opener = app.handle().clone();
      let popups = AtomicUsize::new(0);
      WebviewWindowBuilder::new(app, "main", WebviewUrl::CustomProtocol("pos://localhost/".parse()?))
        .title("Universal POS System")
        .inner_size(1280.0, 800.0)
        .min_inner_size(800.0, 600.0)
        .initialization_script(format!("window.__POS_SITE__ = {}; window.__POS_LOCAL__ = {};",
          serde_json::to_string(&site)?, remote.is_none()))
        // Website links open in the system browser.
        .on_navigation(move |url| {
          if is_app_url(url) { return true; }
          let _ = opener.opener().open_url(url.as_str(), None::<&str>);
          false
        })
        // "Open file" links use target=_blank.
        .on_new_window(move |url, _| {
          if !is_app_url(&url) {
            let _ = handle.opener().open_url(url.as_str(), None::<&str>);
          } else {
            let label = format!("file-{}", popups.fetch_add(1, Ordering::Relaxed));
            let app = handle.clone();
            // Building a window inside this callback deadlocks WebView2.
            std::thread::spawn(move || {
              if let Err(e) = WebviewWindowBuilder::new(&app, label, WebviewUrl::CustomProtocol(url))
                .title("Universal POS System: file").build() { eprintln!("could not open file: {e}"); }
            });
          }
          NewWindowResponse::Deny
        })
        .build()?;
      Ok(())
    })
    .run(tauri::generate_context!())
    .expect("error while running UniversaPOS");
}

#[cfg(test)]
mod tests {
  use super::*;
  #[test]
  fn error_page_escapes_the_server_message() {
    let page = String::from_utf8(error_page(403, r#"{"detail":"<b>no</b>"}"#).into_body()).unwrap();
    assert!(page.contains("&lt;b>no") && page.contains("Go back"));
  }

  #[test]
  fn only_app_urls_stay_inside_the_window() {
    for (url, inside) in [("http://pos.localhost/pos", true), ("pos://localhost/", true),
      ("http://127.0.0.1:8600/signup", false), ("https://example.com", false)] {
      assert_eq!(is_app_url(&url.parse().unwrap()), inside, "{url}");
    }
  }
}
