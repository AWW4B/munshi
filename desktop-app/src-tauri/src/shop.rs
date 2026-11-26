//! The Shop PC server. Normally the app starts its own bundled server on this computer,
//! so selling works with no internet and shop data stays here. Setting `POS_SERVER`
//! (when running or building) points the app at a server elsewhere instead.
use std::{net::TcpListener, path::Path, process::{Child, Command, Stdio}, sync::Mutex, time::{Duration, Instant}};

pub struct Shop {
  pub url: String,
  /// Held for the app's lifetime: the server exits when this process's pipe closes.
  child: Option<Mutex<Child>>,
}

/// A cold start on an old computer takes several seconds.
const START_LIMIT: Duration = Duration::from_secs(60);

impl Shop {
  pub fn remote(url: &str) -> Self { Shop { url: url.trim_end_matches('/').into(), child: None } }

  pub fn start(resources: &Path, data: &Path) -> Result<Self, String> {
    // Let the system pick a free port, so a server already on 8600 is never mistaken for ours.
    let port = TcpListener::bind("127.0.0.1:0").and_then(|l| l.local_addr()).map_err(|e| e.to_string())?.port();
    let mut command = if cfg!(debug_assertions) {
      let source = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../universapos");
      let mut c = Command::new(source.join(".venv/Scripts/python.exe"));
      c.arg(source.join("shop_server.py"));
      c
    } else {
      Command::new(resources.join("shop-server").join("shop-server.exe"))
    };
    command.env("POS_DATA_DIR", data).env("POS_PORT", port.to_string())
      .stdin(Stdio::piped()).stdout(Stdio::null()).stderr(Stdio::null());
    #[cfg(windows)]
    std::os::windows::process::CommandExt::creation_flags(&mut command, 0x0800_0000); // no console window
    let child = command.spawn().map_err(|e| format!("The shop server could not be started: {e}"))?;
    Ok(Shop { url: format!("http://127.0.0.1:{port}"), child: Some(Mutex::new(child)) })
  }

  /// True while a refused connection is worth retrying: our server is alive and still starting.
  pub fn starting(&self, since: Instant) -> bool {
    self.child.as_ref().is_some_and(|c| since.elapsed() < START_LIMIT
      && c.lock().unwrap().try_wait().is_ok_and(|exit| exit.is_none()))
  }

  pub fn down_message(&self) -> &'static str {
    if self.child.is_some() { "The shop server on this computer is not responding. Close the app and open it again." }
    else { "Cannot reach the server. Check the internet connection." }
  }
}

#[cfg(test)]
mod tests {
  use super::*;
  #[test]
  fn a_remote_server_is_never_waited_for() {
    let shop = Shop::remote("https://example.com/");
    assert_eq!(shop.url, "https://example.com");
    assert!(!shop.starting(Instant::now()));
  }
}
