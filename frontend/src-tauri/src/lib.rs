use tauri::webview::PageLoadEvent;
use std::sync::atomic::{AtomicBool, Ordering};

use tauri::{Emitter, Manager, Url, WebviewWindow, WindowEvent};
use tauri_plugin_opener::OpenerExt;

/// URLs the main webview may navigate to (the bundled app or the Vite dev server).
fn is_app_url(url: &Url) -> bool {
  match url.scheme() {
    "tauri" => true,
    "http" | "https" => matches!(
      (url.host_str(), url.port_or_known_default()),
      (Some("tauri.localhost"), _) | (Some("localhost"), Some(5173)) | (Some("127.0.0.1"), Some(5173))
    ),
    "about" | "data" | "blob" => true,
    _ => false,
  }
}

/// Exam kiosk state. Only the active student exam turns this on; it is
/// app-local (no OS policy, registry or system-wide hooks are touched) and is
/// fully reversed by `exam_lockdown_exit` or by quitting the process.
#[derive(Default)]
struct ExamLockdown {
  active: AtomicBool,
}

fn apply_kiosk(window: &WebviewWindow, on: bool) -> tauri::Result<()> {
  window.set_decorations(!on)?;
  window.set_always_on_top(on)?;
  window.set_fullscreen(on)?;
  window.set_minimizable(!on)?;
  window.set_maximizable(!on)?;
  window.set_closable(!on)?;
  if on {
    window.set_focus()?;
  }
  Ok(())
}

#[tauri::command]
fn exam_lockdown_enter(window: WebviewWindow, state: tauri::State<'_, ExamLockdown>) -> Result<bool, String> {
  state.active.store(true, Ordering::SeqCst);
  apply_kiosk(&window, true).map_err(|e| e.to_string())?;
  log::info!("exam lockdown entered");
  Ok(true)
}

#[tauri::command]
fn exam_lockdown_exit(window: WebviewWindow, state: tauri::State<'_, ExamLockdown>) -> Result<bool, String> {
  state.active.store(false, Ordering::SeqCst);
  apply_kiosk(&window, false).map_err(|e| e.to_string())?;
  log::info!("exam lockdown exited");
  Ok(false)
}

/// Machine name for the Operations Monitor (no other system information is read).
#[tauri::command]
fn client_hostname() -> String {
  std::env::var("COMPUTERNAME")
    .or_else(|_| std::env::var("HOSTNAME"))
    .unwrap_or_else(|_| "unknown".into())
}

#[tauri::command]
fn exam_lockdown_status(state: tauri::State<'_, ExamLockdown>) -> bool {
  state.active.load(Ordering::SeqCst)
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
  tauri::Builder::default()
    .manage(ExamLockdown::default())
    .invoke_handler(tauri::generate_handler![
      exam_lockdown_enter,
      exam_lockdown_exit,
      exam_lockdown_status,
      client_hostname
    ])
    .on_window_event(|window, event| {
      let locked = window.state::<ExamLockdown>().active.load(Ordering::SeqCst);
      if !locked {
        return;
      }
      match event {
        WindowEvent::CloseRequested { api, .. } => {
          api.prevent_close();
          let _ = window.emit("exam-lockdown://close-attempt", ());
        }
        WindowEvent::Focused(false) => {
          let _ = window.emit("exam-lockdown://focus-lost", ());
        }
        WindowEvent::Focused(true) => {
          let _ = window.emit("exam-lockdown://focus-regained", ());
        }
        WindowEvent::Resized(_) => {
          if window.is_minimized().unwrap_or(false) {
            let _ = window.emit("exam-lockdown://minimized", ());
          } else if !window.is_fullscreen().unwrap_or(true) {
            let _ = window.emit("exam-lockdown://fullscreen-exit", ());
          }
        }
        _ => {}
      }
    })
    .plugin(tauri_plugin_opener::init())
    .plugin(
      tauri::plugin::Builder::<tauri::Wry>::new("nav-guard")
        .on_navigation(|webview, url| {
          if is_app_url(url) {
            return true;
          }
          if webview.app_handle().state::<ExamLockdown>().active.load(Ordering::SeqCst) {
            // During an exam nothing leaves the app, not even to the system browser.
            let _ = webview.app_handle().emit("exam-lockdown://navigation-blocked", url.as_str());
            return false;
          }
          // External http(s)/mailto links open in the system browser; everything else is blocked.
          if matches!(url.scheme(), "http" | "https" | "mailto") {
            let _ = webview.app_handle().opener().open_url(url.as_str(), None::<&str>);
          }
          false
        })
        .build(),
    )
    .setup(|app| {
      if cfg!(debug_assertions) {
        app.handle().plugin(
          tauri_plugin_log::Builder::default()
            .level(log::LevelFilter::Info)
            .build(),
        )?;
      }
      Ok(())
    })
    .on_page_load(|_w, p| {
      if p.event() == PageLoadEvent::Finished {
        log::info!("page loaded: {}", p.url());
      }
    })
    .run(tauri::generate_context!())
    .expect("error while running VAYRON");
}
