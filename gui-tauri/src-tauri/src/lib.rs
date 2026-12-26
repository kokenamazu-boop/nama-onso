//! Thin Tauri layer for the DB-window pilot.
//!
//! Rust owns only the window, native dialogs, drag-out, and the lifetime of
//! the Python sidecar. Search / export logic stays in `sidecar/onso_sidecar.py`
//! (which imports the unchanged `db.py`).

use serde::{Deserialize, Serialize};
use serde_json::value::RawValue;
use serde_json::{json, Value};
use std::collections::HashMap;
use std::fs::OpenOptions;
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::mpsc::{self, Sender};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, Instant};
use tauri::{AppHandle, Emitter, Manager, State};

const CREATE_NO_WINDOW: u32 = 0x0800_0000;
const SIDECAR_LOG_NAME: &str = "sidecar.log";
const SIDECAR_LOG_LIMIT: u64 = 1024 * 1024;

/// Local wall-clock timestamp (`YYYY-MM-DD HH:MM:SS.mmm`) without extra crates.
fn log_timestamp() -> String {
    #[cfg(windows)]
    {
        #[repr(C)]
        struct SystemTime {
            year: u16,
            month: u16,
            day_of_week: u16,
            day: u16,
            hour: u16,
            minute: u16,
            second: u16,
            milliseconds: u16,
        }
        #[link(name = "kernel32")]
        extern "system" {
            fn GetLocalTime(lp_system_time: *mut SystemTime);
        }
        let mut now = SystemTime {
            year: 0,
            month: 0,
            day_of_week: 0,
            day: 0,
            hour: 0,
            minute: 0,
            second: 0,
            milliseconds: 0,
        };
        unsafe {
            GetLocalTime(&mut now);
        }
        format!(
            "{:04}-{:02}-{:02} {:02}:{:02}:{:02}.{:03}",
            now.year,
            now.month,
            now.day,
            now.hour,
            now.minute,
            now.second,
            now.milliseconds
        )
    }
    #[cfg(not(windows))]
    {
        let seconds = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|duration| duration.as_secs())
            .unwrap_or(0);
        format!("unix:{seconds}")
    }
}

/// Append-only sidecar log in the OS app-log directory (outside the repo).
/// Once the file would exceed 1 MB the old contents are discarded.
#[derive(Clone)]
struct SidecarLog {
    path: PathBuf,
    lock: Arc<Mutex<()>>,
}

impl SidecarLog {
    fn new(app: &AppHandle) -> Self {
        let dir = app
            .path()
            .app_log_dir()
            .unwrap_or_else(|_| std::env::temp_dir().join("nama-onso-logs"));
        Self {
            path: dir.join(SIDECAR_LOG_NAME),
            lock: Arc::new(Mutex::new(())),
        }
    }

    fn path(&self) -> &Path {
        &self.path
    }

    fn write(&self, message: &str) {
        let _guard = match self.lock.lock() {
            Ok(guard) => guard,
            Err(poisoned) => poisoned.into_inner(),
        };
        if let Some(parent) = self.path.parent() {
            let _ = std::fs::create_dir_all(parent);
        }
        let line = format!("[{}] {}\n", log_timestamp(), message);
        if let Ok(metadata) = std::fs::metadata(&self.path) {
            if metadata.len().saturating_add(line.len() as u64) > SIDECAR_LOG_LIMIT {
                let _ = std::fs::write(&self.path, b"");
            }
        }
        if let Ok(mut file) = OpenOptions::new()
            .create(true)
            .append(true)
            .open(&self.path)
        {
            let _ = file.write_all(line.as_bytes());
        }
    }
}

/// A sidecar line. `result` stays raw JSON so a 4,500-row search is parsed once
/// in the webview instead of becoming a serde_json::Value tree and back.
#[derive(Deserialize)]
struct BridgeMessage {
    #[serde(default)]
    id: Option<u64>,
    #[serde(default)]
    ok: Option<bool>,
    #[serde(default)]
    result: Option<Box<RawValue>>,
    #[serde(default)]
    error: Option<String>,
    #[serde(default)]
    event: Option<String>,
    #[serde(default)]
    data: Option<Value>,
}

fn null_raw() -> Box<RawValue> {
    RawValue::from_string("null".to_string()).expect("null is valid JSON")
}

struct PendingCall {
    sender: Sender<Result<Box<RawValue>, String>>,
    method: String,
    started: Instant,
}

struct Inner {
    child: Option<Child>,
    stdin: Option<ChildStdin>,
    pending: HashMap<u64, PendingCall>,
    next_id: u64,
    python: String,
}

pub struct AppState {
    inner: Arc<Mutex<Inner>>,
    start_lock: Mutex<()>,
    log: OnceLock<SidecarLog>,
}

impl AppState {
    fn new() -> Self {
        Self {
            inner: Arc::new(Mutex::new(Inner {
                child: None,
                stdin: None,
                pending: HashMap::new(),
                next_id: 1,
                python: String::new(),
            })),
            start_lock: Mutex::new(()),
            log: OnceLock::new(),
        }
    }

    /// One shared log writer for every thread; the recycle happens only once.
    fn logger(&self, app: &AppHandle) -> SidecarLog {
        self.log.get_or_init(|| SidecarLog::new(app)).clone()
    }

    fn shutdown(&self) {
        let (stdin, child) = {
            let mut guard = match self.inner.lock() {
                Ok(guard) => guard,
                Err(poisoned) => poisoned.into_inner(),
            };
            (guard.stdin.take(), guard.child.take())
        };
        let had_sidecar = stdin.is_some() || child.is_some();
        drop(stdin);
        if had_sidecar {
            if let Some(log) = self.log.get() {
                log.write("shutdown: stopping sidecar from app");
            }
        }
        if let Some(mut child) = child {
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}

fn repo_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .and_then(|path| path.parent())
        .map(|path| path.to_path_buf())
        .unwrap_or_else(|| PathBuf::from("."))
}

/// How the sidecar is launched: the frozen exe bundled with the installer, or
/// `python sidecar/onso_sidecar.py` in a development checkout.
enum SidecarProgram {
    Python { python: String, script: PathBuf },
    Exe(PathBuf),
}

fn python_missing() -> String {
    "Python 3 が見つかりません。PATH を通すか NAMA_ONSO_PYTHON を設定してください。"
        .to_string()
}

fn python_candidates() -> Vec<String> {
    let mut out = Vec::new();
    if let Ok(value) = std::env::var("NAMA_ONSO_PYTHON") {
        if !value.trim().is_empty() {
            out.push(value);
        }
    }
    #[cfg(windows)]
    {
        out.push("python".to_string());
        out.push("py".to_string());
    }
    #[cfg(not(windows))]
    {
        out.push("python3".to_string());
        out.push("python".to_string());
    }
    out
}

fn probe_python(candidate: &str) -> bool {
    let mut command = Command::new(candidate);
    command
        .arg("--version")
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    match command.output() {
        Ok(output) => {
            let text = String::from_utf8_lossy(&output.stdout).to_ascii_lowercase();
            output.status.success() && text.contains("python")
        }
        Err(_) => false,
    }
}

fn find_python() -> Option<String> {
    python_candidates()
        .into_iter()
        .find(|candidate| probe_python(candidate))
}

fn app_dir() -> PathBuf {
    std::env::current_exe()
        .ok()
        .and_then(|path| path.parent().map(|dir| dir.to_path_buf()))
        .unwrap_or_else(|| PathBuf::from("."))
}

fn bundled_sidecar(app: &AppHandle) -> Option<PathBuf> {
    let mut dirs = Vec::new();
    if let Ok(dir) = app.path().resource_dir() {
        dirs.push(dir);
    }
    dirs.push(app_dir());
    for dir in dirs {
        for candidate in [
            dir.join("onso_sidecar.exe"),
            dir.join("binaries").join("onso_sidecar.exe"),
            dir.join("sidecar").join("onso_sidecar.exe"),
        ] {
            if candidate.is_file() {
                return Some(candidate);
            }
        }
    }
    None
}

fn resolve_sidecar(app: &AppHandle) -> Result<SidecarProgram, String> {
    if let Ok(value) = std::env::var("NAMA_ONSO_SIDECAR") {
        let trimmed = value.trim();
        if !trimmed.is_empty() {
            let path = PathBuf::from(trimmed);
            if !path.is_file() {
                return Err(format!("サイドカーが見つかりません: {}", path.display()));
            }
            let is_exe = path
                .extension()
                .and_then(|value| value.to_str())
                .map(|value| value.eq_ignore_ascii_case("exe"))
                .unwrap_or(false);
            if is_exe {
                return Ok(SidecarProgram::Exe(path));
            }
            let python = find_python().ok_or_else(python_missing)?;
            return Ok(SidecarProgram::Python { python, script: path });
        }
    }
    if let Some(path) = bundled_sidecar(app) {
        return Ok(SidecarProgram::Exe(path));
    }
    let script = repo_root().join("sidecar").join("onso_sidecar.py");
    if script.is_file() {
        let python = find_python().ok_or_else(python_missing)?;
        return Ok(SidecarProgram::Python { python, script });
    }
    Err("サイドカーが見つかりません。配布版を再インストールしてください。".to_string())
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct SidecarStatus {
    running: bool,
    python: String,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct PilotPaths {
    repo_root: String,
    drag_icon: String,
}

#[tauri::command]
fn sidecar_status(state: State<'_, AppState>) -> SidecarStatus {
    let guard = match state.inner.lock() {
        Ok(guard) => guard,
        Err(poisoned) => poisoned.into_inner(),
    };
    SidecarStatus {
        running: guard.stdin.is_some(),
        python: guard.python.clone(),
    }
}

#[tauri::command]
fn pilot_paths() -> PilotPaths {
    let checkout = repo_root();
    let root = if checkout.is_dir() {
        checkout.clone()
    } else {
        app_dir()
    };
    let drag_icon = [
        checkout
            .join("gui-tauri")
            .join("src-tauri")
            .join("icons")
            .join("drag-preview.png"),
        app_dir().join("drag-preview.png"),
        app_dir().join("icons").join("drag-preview.png"),
    ]
    .into_iter()
    .find(|candidate| candidate.is_file())
    .unwrap_or_else(|| app_dir().join("drag-preview.png"));
    PilotPaths {
        repo_root: root.to_string_lossy().to_string(),
        drag_icon: drag_icon.to_string_lossy().to_string(),
    }
}

/// First existing .wav passed on the command line (`NamaOnso.exe take.wav`).
#[tauri::command]
fn startup_wav() -> Option<String> {
    std::env::args().skip(1).find(|arg| {
        !arg.starts_with('-')
            && arg.to_ascii_lowercase().ends_with(".wav")
            && PathBuf::from(arg).is_file()
    })
}

/// Preview clips are small; hand the WAV bytes to WebAudio without a custom
/// asset-protocol scope.
#[tauri::command]
fn read_file_bytes(path: String) -> Result<tauri::ipc::Response, String> {
    let bytes = std::fs::read(&path).map_err(|error| format!("ファイルを読めません: {error}"))?;
    Ok(tauri::ipc::Response::new(bytes))
}

/// True when `path` is an existing folder. Used to hide stale entries from the
/// recent-folder dropdowns without touching the sidecar.
#[tauri::command]
fn path_exists(path: String) -> bool {
    !path.trim().is_empty() && PathBuf::from(&path).is_dir()
}

#[tauri::command]
fn reveal_in_explorer(path: String) -> Result<(), String> {
    #[cfg(windows)]
    {
        Command::new("explorer")
            .arg("/select,")
            .arg(&path)
            .spawn()
            .map_err(|error| format!("エクスプローラーを開けません: {error}"))?;
        Ok(())
    }
    #[cfg(not(windows))]
    {
        let _ = path;
        Err("エクスプローラー表示は Windows のみです。".to_string())
    }
}

/// Allow just the WAV the user opened to be streamed through Tauri's asset
/// protocol (HTMLAudioElement). The config scope starts empty.
/// Open a folder or file with the OS default handler (curate result buttons).
#[tauri::command]
fn open_path(path: String) -> Result<(), String> {
    if path.trim().is_empty() || !PathBuf::from(&path).exists() {
        return Err("開くものが見つかりません。".to_string());
    }
    #[cfg(windows)]
    {
        Command::new("explorer")
            .arg(&path)
            .spawn()
            .map_err(|error| format!("開けません: {error}"))?;
        Ok(())
    }
    #[cfg(not(windows))]
    {
        let _ = path;
        Err("フォルダやファイルを開くのは Windows のみです。".to_string())
    }
}

#[tauri::command]
fn allow_media_path(app: AppHandle, path: String) -> Result<(), String> {
    let candidate = PathBuf::from(&path);
    if !candidate.is_file() {
        return Err("再生するファイルが見つかりません。".to_string());
    }
    let extension = candidate
        .extension()
        .and_then(|value| value.to_str())
        .unwrap_or("")
        .to_ascii_lowercase();
    if !matches!(
        extension.as_str(),
        "wav" | "mp3" | "flac" | "ogg" | "m4a" | "aac" | "aiff" | "aif"
    ) {
        return Err("音声ファイルではありません。".to_string());
    }
    app.asset_protocol_scope()
        .allow_file(&candidate)
        .map_err(|error| format!("再生用のパスを許可できません: {error}"))
}

fn spawn_sidecar(
    app: &AppHandle,
    inner: &Arc<Mutex<Inner>>,
    log: &SidecarLog,
) -> Result<(), String> {
    let program = resolve_sidecar(app).map_err(|error| {
        log.write(&format!("start failed: {error}"));
        format!("{error}（ログ: {}）", log.path().display())
    })?;
    let (mut command, label, working_dir) = match &program {
        SidecarProgram::Exe(path) => {
            let command = Command::new(path);
            let dir = path
                .parent()
                .map(|dir| dir.to_path_buf())
                .unwrap_or_else(app_dir);
            (command, path.display().to_string(), dir)
        }
        SidecarProgram::Python { python, script } => {
            let mut command = Command::new(python);
            command.arg(script);
            (command, python.clone(), repo_root())
        }
    };

    command
        .env("PYTHONUTF8", "1")
        .env("PYTHONIOENCODING", "utf-8")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    if working_dir.is_dir() {
        command.current_dir(&working_dir);
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(CREATE_NO_WINDOW);
    }

    let mut child = command.spawn().map_err(|error| {
        let message = format!("サイドカーを起動できません: {error}");
        log.write(&format!("start failed: {message}"));
        format!("{message}（ログ: {}）", log.path().display())
    })?;
    let pid = child.id();
    log.write(&format!("sidecar start: {label} (pid {pid})"));
    let stdin = child
        .stdin
        .take()
        .ok_or_else(|| "サイドカーの stdin を開けません。".to_string())?;
    let stdout = child
        .stdout
        .take()
        .ok_or_else(|| "サイドカーの stdout を開けません。".to_string())?;
    let stderr = child.stderr.take();

    {
        let mut guard = inner.lock().map_err(|_| "内部状態をロックできません。".to_string())?;
        guard.child = Some(child);
        guard.stdin = Some(stdin);
        guard.python = label.clone();
    }

    let stdout_app = app.clone();
    let stdout_inner = inner.clone();
    let stdout_log = log.clone();
    std::thread::spawn(move || {
        read_stdout(stdout_app, stdout_inner, stdout, stdout_log);
    });
    if let Some(stderr) = stderr {
        let stderr_log = log.clone();
        std::thread::spawn(move || {
            for line in BufReader::new(stderr).lines().map_while(Result::ok) {
                eprintln!("[sidecar] {line}");
                stderr_log.write(&format!("stderr: {line}"));
            }
        });
    }

    let _ = app.emit(
        "sidecar://status",
        json!({ "running": true, "python": label }),
    );
    Ok(())
}

fn read_stdout(
    app: AppHandle,
    inner: Arc<Mutex<Inner>>,
    stdout: std::process::ChildStdout,
    log: SidecarLog,
) {
    for line in BufReader::new(stdout).lines().map_while(Result::ok) {
        let line = line.trim();
        if line.is_empty() {
            continue;
        }
        route_message(&app, &inner, &log, line);
    }

    let (pending, child) = {
        let mut guard = match inner.lock() {
            Ok(guard) => guard,
            Err(poisoned) => poisoned.into_inner(),
        };
        guard.stdin = None;
        (std::mem::take(&mut guard.pending), guard.child.take())
    };
    let exit_code = match child {
        Some(mut child) => match child.wait() {
            Ok(status) => {
                let code = status
                    .code()
                    .map(|value| value.to_string())
                    .unwrap_or_else(|| "不明".to_string());
                log.write(&format!("sidecar exit: exit code = {code}"));
                code
            }
            Err(error) => {
                log.write(&format!("sidecar exit: exit code = 不明（wait 失敗: {error}）"));
                "不明".to_string()
            }
        },
        None => {
            log.write("sidecar exit: exit code = 不明（既に回収済み）");
            "不明".to_string()
        }
    };
    if pending.is_empty() {
        log.write("sidecar exit pending: 待ちなし");
    } else {
        let mut items: Vec<(u64, &str)> = pending
            .iter()
            .map(|(id, entry)| (*id, entry.method.as_str()))
            .collect();
        items.sort_by_key(|(id, _)| *id);
        let list = items
            .iter()
            .map(|(id, method)| format!("id={id} method={method}"))
            .collect::<Vec<_>>()
            .join(", ");
        log.write(&format!("sidecar exit pending: {list}"));
    }
    let message = format!(
        "サイドカーが終了しました（終了コード: {exit_code}）。ログ: {}",
        log.path().display()
    );
    for (_, entry) in pending {
        let _ = entry.sender.send(Err(message.clone()));
    }
    let _ = app.emit("sidecar://status", json!({ "running": false }));
}

fn route_message(app: &AppHandle, inner: &Arc<Mutex<Inner>>, log: &SidecarLog, line: &str) {
    let message: BridgeMessage = match serde_json::from_str(line) {
        Ok(message) => message,
        Err(error) => {
            eprintln!("[sidecar] stdout がJSONではありません: {error}: {line}");
            return;
        }
    };

    if let Some(id) = message.id {
        let entry = {
            let mut guard = match inner.lock() {
                Ok(guard) => guard,
                Err(poisoned) => poisoned.into_inner(),
            };
            guard.pending.remove(&id)
        };
        let ok = message.ok.unwrap_or(false);
        let status = if ok { "ok" } else { "error" };
        match entry {
            Some(entry) => {
                let elapsed_ms = entry.started.elapsed().as_millis();
                log.write(&format!(
                    "call response: id={id} method={} {status} elapsed={elapsed_ms}ms",
                    entry.method
                ));
                let outcome = if ok {
                    Ok(message.result.unwrap_or_else(null_raw))
                } else {
                    Err(message
                        .error
                        .unwrap_or_else(|| "サイドカーでエラーが発生しました。".to_string()))
                };
                let _ = entry.sender.send(outcome);
            }
            None => {
                log.write(&format!(
                    "call response: id={id} method=不明 {status} elapsed=不明"
                ));
            }
        }
        return;
    }

    if let Some(event) = message.event {
        let _ = app.emit(
            "sidecar://event",
            json!({ "event": event, "data": message.data.unwrap_or(Value::Null) }),
        );
    }
}

fn ensure_started(app: &AppHandle, state: &AppState) -> Result<(), String> {
    {
        let guard = state
            .inner
            .lock()
            .map_err(|_| "内部状態をロックできません。".to_string())?;
        if guard.stdin.is_some() {
            return Ok(());
        }
    }
    let _start = state
        .start_lock
        .lock()
        .map_err(|_| "起動ロックを取得できません。".to_string())?;
    {
        let guard = state
            .inner
            .lock()
            .map_err(|_| "内部状態をロックできません。".to_string())?;
        if guard.stdin.is_some() {
            return Ok(());
        }
    }
    let log = state.logger(app);
    spawn_sidecar(app, &state.inner, &log)
}

#[tauri::command]
async fn sidecar_call(
    app: AppHandle,
    state: State<'_, AppState>,
    method: String,
    params: Option<Value>,
) -> Result<Box<RawValue>, String> {
    let log = state.logger(&app);
    ensure_started(&app, &state)?;
    let inner = state.inner.clone();
    drop(state);

    let (id, receiver) = {
        let mut guard = inner
            .lock()
            .map_err(|_| "内部状態をロックできません。".to_string())?;
        let id = guard.next_id;
        guard.next_id += 1;
        let (sender, receiver) = mpsc::channel();
        guard.pending.insert(
            id,
            PendingCall {
                sender,
                method: method.clone(),
                started: Instant::now(),
            },
        );
        (id, receiver)
    };

    let payload = json!({
        "id": id,
        "method": method,
        "params": params.unwrap_or_else(|| json!({})),
    });
    let sent = {
        let mut guard = inner
            .lock()
            .map_err(|_| "内部状態をロックできません。".to_string())?;
        match guard.stdin.as_mut() {
            Some(stdin) => writeln!(stdin, "{payload}")
                .and_then(|_| stdin.flush())
                .map_err(|error| format!("サイドカーへ送信できません: {error}")),
            None => Err("サイドカーが起動していません。".to_string()),
        }
    };
    if let Err(error) = sent {
        if let Ok(mut guard) = inner.lock() {
            guard.pending.remove(&id);
        }
        return Err(error);
    }
    log.write(&format!("call sent: id={id} method={method}"));

    let long_running = method == "db.build"
        || method.starts_with("db.export")
        || method.starts_with("db.import")
        || method == "db.hide_duplicates"
        || method == "db.duplicates"
        || method == "wave.align"
        || method == "wave.open"
        || method == "batch.run"
        || method == "curate.run";
    let timeout = if long_running {
        Duration::from_secs(1800)
    } else {
        Duration::from_secs(120)
    };

    let received = tauri::async_runtime::spawn_blocking(move || receiver.recv_timeout(timeout))
        .await
        .map_err(|error| format!("サイドカー待機に失敗: {error}"))?;
    match received {
        Ok(outcome) => outcome,
        Err(_) => {
            if let Ok(mut guard) = inner.lock() {
                guard.pending.remove(&id);
            }
            Err("サイドカーの応答がタイムアウトしました。".to_string())
        }
    }
}

pub fn run() {
    let state = AppState::new();
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_drag::init())
        .manage(state)
        .invoke_handler(tauri::generate_handler![
            sidecar_call,
            sidecar_status,
            pilot_paths,
            startup_wav,
            read_file_bytes,
            allow_media_path,
            open_path,
            path_exists,
            reveal_in_explorer
        ])
        .setup(|app| {
            let handle = app.handle().clone();
            handle.state::<AppState>().logger(&handle);
            std::thread::spawn(move || {
                let state = handle.state::<AppState>();
                if let Err(error) = ensure_started(&handle, &state) {
                    eprintln!("[sidecar] {error}");
                    let _ = handle.emit(
                        "sidecar://status",
                        json!({ "running": false, "error": error }),
                    );
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("failed to build Nama Onso DB Pilot")
        .run(|handle, event| {
            if matches!(event, tauri::RunEvent::Exit) {
                if let Some(state) = handle.try_state::<AppState>() {
                    state.shutdown();
                }
            }
        });
}
