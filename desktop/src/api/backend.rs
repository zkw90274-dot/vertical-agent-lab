//! Local engine discovery and lifecycle.
//!
//! Resolution order for the API endpoint:
//! 1. `XINDIAN_API_URL` — connect to an already running service (never spawns).
//! 2. `XINDIAN_API_PORT` — port on `127.0.0.1` (may auto-start the sidecar).
//! 3. default `http://127.0.0.1:8765` (may auto-start the sidecar).
//!
//! When the endpoint is not reachable and auto-start is allowed, the manager
//! locates the repository root (starting from the current executable and the
//! working directory, walking upwards), finds `.venv` Python and
//! `real_datasheet_qa/web_app.py`, launches it hidden (`CREATE_NO_WINDOW` on
//! Windows) with `--no-browser --host 127.0.0.1 --port <port>`, and waits for
//! `/api/meta` to become ready. Only a process started here is ever stopped.

use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use super::client::{ApiClient, ApiError};
use super::models::Meta;

pub const DEFAULT_HOST: &str = "127.0.0.1";
pub const DEFAULT_PORT: u16 = 8765;
pub const DEFAULT_BASE_URL: &str = "http://127.0.0.1:8765";

pub const ENV_API_URL: &str = "XINDIAN_API_URL";
pub const ENV_API_PORT: &str = "XINDIAN_API_PORT";
/// Optional override for the repository root search (tests, dev launchers).
pub const ENV_REPO_ROOT: &str = "XINDIAN_REPO_ROOT";

const DEFAULT_STARTUP_TIMEOUT: Duration = Duration::from_secs(30);
const DEFAULT_POLL_INTERVAL: Duration = Duration::from_millis(200);
const SCRIPT_RELATIVE: &str = "real_datasheet_qa/web_app.py";

/// Normalize a user-supplied base URL. Returns `None` when it is not an
/// `http(s)://` URL with a host part.
pub fn normalize_base_url(raw: &str) -> Option<String> {
    let trimmed = raw.trim().trim_end_matches('/');
    if trimmed.is_empty() || trimmed.chars().any(char::is_whitespace) {
        return None;
    }
    if !(trimmed.starts_with("http://") || trimmed.starts_with("https://")) {
        return None;
    }
    let (_, rest) = trimmed.split_once("://")?;
    if rest.is_empty() || rest.starts_with('/') {
        return None;
    }
    parse_authority(trimmed)?;
    Some(trimmed.to_string())
}

fn parse_authority(url: &str) -> Option<(String, Option<u16>)> {
    let (_, rest) = url.split_once("://")?;
    let authority = rest.split(['/', '?', '#']).next()?;
    let host_port = authority
        .rsplit_once('@')
        .map(|(_, host_port)| host_port)
        .unwrap_or(authority);
    if host_port.is_empty() {
        return None;
    }
    if let Some(stripped) = host_port.strip_prefix('[') {
        let end = stripped.find(']')?;
        let host = &stripped[..end];
        if host.is_empty() {
            return None;
        }
        let after = &stripped[end + 1..];
        let port = match after.strip_prefix(':') {
            Some(raw_port) => Some(parse_port(raw_port)?),
            None if after.is_empty() => None,
            None => return None,
        };
        return Some((host.to_string(), port));
    }
    match host_port.rsplit_once(':') {
        Some((host, raw_port)) => {
            if host.is_empty() {
                return None;
            }
            Some((host.to_string(), Some(parse_port(raw_port)?)))
        }
        None => Some((host_port.to_string(), None)),
    }
}

fn parse_port(raw: &str) -> Option<u16> {
    let port = raw.trim().parse::<u16>().ok()?;
    if port == 0 { None } else { Some(port) }
}

/// Resolved API endpoint.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BackendTarget {
    base_url: String,
    host: String,
    port: u16,
    explicit_url: bool,
}

impl BackendTarget {
    /// Resolve from the process environment.
    pub fn from_env() -> Self {
        let url = std::env::var(ENV_API_URL).ok();
        let port = std::env::var(ENV_API_PORT).ok();
        Self::resolve_from(url.as_deref(), port.as_deref())
    }

    /// Pure resolution logic (unit-testable).
    pub fn resolve_from(env_url: Option<&str>, env_port: Option<&str>) -> Self {
        if let Some(url) = env_url.and_then(normalize_base_url) {
            let (host, port) =
                parse_authority(&url).unwrap_or_else(|| (DEFAULT_HOST.to_string(), None));
            let port = port.unwrap_or(if url.starts_with("https://") { 443 } else { 80 });
            return Self {
                base_url: url,
                host,
                port,
                explicit_url: true,
            };
        }
        let port = env_port.and_then(parse_port).unwrap_or(DEFAULT_PORT);
        Self::from_host_port(DEFAULT_HOST, port)
    }

    pub fn from_host_port(host: impl Into<String>, port: u16) -> Self {
        let host = host.into();
        Self {
            base_url: format!("http://{host}:{port}"),
            host,
            port,
            explicit_url: false,
        }
    }

    pub fn base_url(&self) -> &str {
        &self.base_url
    }

    pub fn host(&self) -> &str {
        &self.host
    }

    pub fn port(&self) -> u16 {
        self.port
    }

    /// True when the user pointed at a specific URL (`XINDIAN_API_URL`).
    /// Such services are considered externally managed and never spawned.
    pub fn explicit_url(&self) -> bool {
        self.explicit_url
    }

    /// Whether the manager may start the Python sidecar for this target.
    pub fn allows_autostart(&self) -> bool {
        !self.explicit_url
    }
}

impl Default for BackendTarget {
    fn default() -> Self {
        Self::from_host_port(DEFAULT_HOST, DEFAULT_PORT)
    }
}

/// How the backend became available.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BackendOrigin {
    /// An already running service answered the probe.
    External,
    /// This process launched the Python sidecar.
    Spawned,
}

/// Successful discovery result.
#[derive(Debug, Clone, PartialEq)]
pub struct BackendReport {
    pub origin: BackendOrigin,
    pub target: BackendTarget,
    /// PID of the child we spawned (`None` for external services).
    pub pid: Option<u32>,
    pub meta: Meta,
}

/// Why discovery failed.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum BackendError {
    RepoRootNotFound,
    PythonNotFound(PathBuf),
    ScriptNotFound(PathBuf),
    Spawn(String),
    Exited { code: Option<i32> },
    Timeout { secs: u64 },
    Http(String),
}

impl std::fmt::Display for BackendError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            BackendError::RepoRootNotFound => write!(
                f,
                "未找到仓库根目录（需包含 {SCRIPT_RELATIVE}），请从仓库目录运行或设置 {ENV_REPO_ROOT}"
            ),
            BackendError::PythonNotFound(python) => {
                write!(f, "未找到 .venv 中的 Python 解释器：{}", python.display())
            }
            BackendError::ScriptNotFound(script) => {
                write!(f, "未找到后端脚本：{}", script.display())
            }
            BackendError::Spawn(message) => write!(f, "启动本地服务失败：{message}"),
            BackendError::Exited { code } => match code {
                Some(code) => write!(f, "本地服务启动后立即退出（退出码 {code}）"),
                None => write!(f, "本地服务启动后立即退出"),
            },
            BackendError::Timeout { secs } => write!(f, "等待本地服务就绪超时（{secs} 秒）"),
            BackendError::Http(message) => write!(f, "无法连接本地服务：{message}"),
        }
    }
}

impl std::error::Error for BackendError {}

/// Everything needed to launch the Python sidecar.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LaunchPlan {
    pub repo_root: PathBuf,
    pub python: PathBuf,
    pub script: PathBuf,
    pub host: String,
    pub port: u16,
}

impl LaunchPlan {
    /// Locate Python + script under `repo_root` for `target`.
    pub fn locate(repo_root: &Path, target: &BackendTarget) -> Result<Self, BackendError> {
        let script = repo_root.join("real_datasheet_qa").join("web_app.py");
        if !script.is_file() {
            return Err(BackendError::ScriptNotFound(script));
        }
        let python = find_python(repo_root)
            .ok_or_else(|| BackendError::PythonNotFound(venv_python_path(repo_root)))?;
        let host = if target.host().is_empty() {
            DEFAULT_HOST.to_string()
        } else {
            target.host().to_string()
        };
        Ok(Self {
            repo_root: repo_root.to_path_buf(),
            python,
            script,
            host,
            port: target.port(),
        })
    }

    /// Arguments passed to `web_app.py`.
    pub fn args(&self) -> Vec<String> {
        vec![
            "--no-browser".to_string(),
            "--host".to_string(),
            self.host.clone(),
            "--port".to_string(),
            self.port.to_string(),
        ]
    }
}

/// Build the hidden sidecar command (stdin/stdout/stderr detached).
pub fn build_command(plan: &LaunchPlan) -> Command {
    let mut command = Command::new(&plan.python);
    command.arg(&plan.script);
    command.args(plan.args());
    command.current_dir(&plan.repo_root);
    command
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        /// Do not open (or flash) a console window for the hidden sidecar.
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    command
}

/// True when `dir` looks like the repository root.
pub fn is_repo_root(dir: &Path) -> bool {
    dir.join("real_datasheet_qa").join("web_app.py").is_file()
}

/// Walk from `start` (file or directory) upwards looking for the repo root.
pub fn find_repo_root_from(start: &Path) -> Option<PathBuf> {
    // A directory is checked itself first; a file (e.g. the running exe) is
    // checked from its parent directory upwards.
    let mut current = if start.is_dir() {
        Some(start)
    } else {
        start.parent()
    };
    while let Some(dir) = current {
        if is_repo_root(dir) {
            return Some(dir.to_path_buf());
        }
        current = dir.parent();
    }
    None
}

/// Locate the repository root: `XINDIAN_REPO_ROOT` override first, then the
/// current executable's directory and the working directory, walking upwards.
pub fn locate_repo_root() -> Option<PathBuf> {
    if let Some(override_root) = std::env::var_os(ENV_REPO_ROOT).map(PathBuf::from) {
        if is_repo_root(&override_root) {
            return Some(override_root);
        }
    }
    #[cfg(feature = "portable")]
    if let Some(portable_root) = crate::portable::ensure_runtime() {
        if is_repo_root(&portable_root) {
            return Some(portable_root);
        }
    }
    let mut starts = Vec::new();
    if let Ok(exe) = std::env::current_exe() {
        starts.push(exe);
    }
    if let Ok(cwd) = std::env::current_dir() {
        starts.push(cwd);
    }
    starts.iter().find_map(|start| find_repo_root_from(start))
}

/// Platform-specific `.venv` Python path.
pub fn venv_python_path(repo_root: &Path) -> PathBuf {
    let venv = repo_root.join(".venv");
    #[cfg(windows)]
    {
        let scripts_python = venv.join("Scripts").join("python.exe");
        if scripts_python.is_file() {
            return scripts_python;
        }
        venv.join("Scripts").join("python.exe")
    }
    #[cfg(not(windows))]
    {
        let bin_python = venv.join("bin").join("python");
        if bin_python.is_file() {
            return bin_python;
        }
        venv.join("bin").join("python")
    }
}

/// Locate the virtualenv Python, if present.
pub fn find_python(repo_root: &Path) -> Option<PathBuf> {
    let candidate = venv_python_path(repo_root);
    if candidate.is_file() {
        Some(candidate)
    } else {
        None
    }
}

struct ManagerState {
    child: Option<Child>,
    report: Option<BackendReport>,
}

/// Owns the optional Python sidecar started by this process.
pub struct BackendManager {
    target: BackendTarget,
    auto_start: bool,
    startup_timeout: Duration,
    poll_interval: Duration,
    state: Mutex<ManagerState>,
}

impl BackendManager {
    pub fn new(target: BackendTarget) -> Self {
        let auto_start = target.allows_autostart();
        Self {
            target,
            auto_start,
            startup_timeout: DEFAULT_STARTUP_TIMEOUT,
            poll_interval: DEFAULT_POLL_INTERVAL,
            state: Mutex::new(ManagerState {
                child: None,
                report: None,
            }),
        }
    }

    pub fn with_auto_start(mut self, auto_start: bool) -> Self {
        self.auto_start = auto_start;
        self
    }

    pub fn with_startup_timeout(mut self, timeout: Duration) -> Self {
        self.startup_timeout = timeout;
        self
    }

    pub fn with_poll_interval(mut self, interval: Duration) -> Self {
        self.poll_interval = interval;
        self
    }

    pub fn target(&self) -> BackendTarget {
        self.target.clone()
    }

    pub fn report(&self) -> Option<BackendReport> {
        self.lock().report.clone()
    }

    /// True when this process spawned the sidecar and is responsible for it.
    pub fn is_owner(&self) -> bool {
        self.lock().child.is_some()
    }

    /// Ensure the backend is reachable: reuse an existing service or start
    /// the Python sidecar and wait for `/api/meta` to answer.
    ///
    /// Blocks; call from a background thread.
    pub fn ensure_ready(&self, client: &ApiClient) -> Result<BackendReport, BackendError> {
        // 1. Reuse an already running service.
        let probe_error = match client.probe() {
            Ok(meta) => {
                let report = BackendReport {
                    origin: BackendOrigin::External,
                    target: self.target.clone(),
                    pid: None,
                    meta,
                };
                self.lock().report = Some(report.clone());
                return Ok(report);
            }
            Err(err) => err,
        };
        if !self.auto_start {
            return Err(self.http_error(probe_error));
        }

        // 2. Locate and spawn the sidecar.
        let repo_root = locate_repo_root().ok_or(BackendError::RepoRootNotFound)?;
        let plan = LaunchPlan::locate(&repo_root, &self.target)?;
        let child = build_command(&plan)
            .spawn()
            .map_err(|err| BackendError::Spawn(err.to_string()))?;
        let pid = child.id();
        {
            let mut state = self.lock();
            state.child = Some(child);
            state.report = None;
        }

        // 3. Wait until /api/meta answers or the child exits / times out.
        let deadline = Instant::now() + self.startup_timeout;
        loop {
            if let Ok(meta) = client.probe() {
                let report = BackendReport {
                    origin: BackendOrigin::Spawned,
                    target: self.target.clone(),
                    pid: Some(pid),
                    meta,
                };
                self.lock().report = Some(report.clone());
                return Ok(report);
            }

            match self.child_status() {
                Ok(Some(code)) => {
                    // The process exited (already reaped); forget it.
                    self.lock().child = None;
                    return Err(BackendError::Exited { code });
                }
                Ok(None) => {}
                Err(message) => {
                    self.stop();
                    return Err(BackendError::Spawn(message));
                }
            }

            if Instant::now() >= deadline {
                self.stop();
                return Err(BackendError::Timeout {
                    secs: self.startup_timeout.as_secs(),
                });
            }
            std::thread::sleep(self.poll_interval);
        }
    }

    /// Stop the sidecar only if this manager started it. Never touches an
    /// externally managed service.
    pub fn stop(&self) {
        let child = self.lock().child.take();
        if let Some(mut child) = child {
            let _ = child.kill();
            let _ = child.wait();
        }
    }

    fn http_error(&self, err: ApiError) -> BackendError {
        BackendError::Http(format!(
            "{}（{}）",
            err.user_message(),
            self.target.base_url()
        ))
    }

    /// Returns `Ok(Some(code))` when the child exited (and reaps it), `Ok(None)`
    /// while it is still running.
    fn child_status(&self) -> Result<Option<Option<i32>>, String> {
        let mut state = self.lock();
        let Some(child) = state.child.as_mut() else {
            return Ok(Some(None));
        };
        match child.try_wait() {
            Ok(Some(status)) => Ok(Some(status.code())),
            Ok(None) => Ok(None),
            Err(err) => Err(format!("检查本地服务进程状态失败：{err}")),
        }
    }

    fn lock(&self) -> std::sync::MutexGuard<'_, ManagerState> {
        self.state
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner())
    }
}

impl Drop for BackendManager {
    fn drop(&mut self) {
        self.stop();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::api::client::ClientConfig;
    use std::fs;
    use std::io::{Read as _, Write as _};
    use std::net::TcpListener;
    use std::sync::Arc;
    use std::sync::atomic::{AtomicU64, Ordering};

    static NEXT_TAG: AtomicU64 = AtomicU64::new(0);

    struct TempDir(PathBuf);

    impl TempDir {
        fn new(tag: &str) -> Self {
            let nanos = std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map(|d| d.as_nanos())
                .unwrap_or(0);
            let seq = NEXT_TAG.fetch_add(1, Ordering::Relaxed);
            let path = std::env::temp_dir().join(format!(
                "xindian-backend-{tag}-{}-{nanos}-{seq}",
                std::process::id()
            ));
            fs::create_dir_all(&path).expect("create temp dir");
            Self(path)
        }

        fn path(&self) -> &Path {
            &self.0
        }
    }

    impl Drop for TempDir {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    fn create_repo_skeleton(root: &Path) {
        fs::create_dir_all(root.join("real_datasheet_qa")).unwrap();
        fs::write(root.join("real_datasheet_qa").join("web_app.py"), "# stub").unwrap();
        let python = venv_python_path(root);
        fs::create_dir_all(python.parent().unwrap()).unwrap();
        fs::write(&python, "").unwrap();
    }

    #[test]
    fn defaults_when_no_env() {
        let target = BackendTarget::resolve_from(None, None);
        assert_eq!(target.base_url(), "http://127.0.0.1:8765");
        assert_eq!(target.host(), "127.0.0.1");
        assert_eq!(target.port(), 8765);
        assert!(!target.explicit_url());
        assert!(target.allows_autostart());
        assert_eq!(BackendTarget::default(), target);
    }

    #[test]
    fn url_env_wins_and_disables_autostart() {
        let target = BackendTarget::resolve_from(Some("  http://localhost:9000/  "), Some("9999"));
        assert_eq!(target.base_url(), "http://localhost:9000");
        assert_eq!(target.host(), "localhost");
        assert_eq!(target.port(), 9000);
        assert!(target.explicit_url());
        assert!(!target.allows_autostart());
        assert!(!target.allows_autostart());
    }

    #[test]
    fn url_without_port_uses_scheme_default_for_display() {
        let http = BackendTarget::resolve_from(Some("http://127.0.0.1"), None);
        assert_eq!(http.port(), 80);
        assert!(http.explicit_url());
        let https = BackendTarget::resolve_from(Some("https://example.test/api/"), None);
        assert_eq!(https.base_url(), "https://example.test/api");
        assert_eq!(https.port(), 443);
    }

    #[test]
    fn invalid_url_falls_back_to_port_then_default() {
        for bad in [
            "not a url",
            "ftp://127.0.0.1:9000",
            "http://",
            "http:///path",
            "",
        ] {
            let target = BackendTarget::resolve_from(Some(bad), Some("9123"));
            assert_eq!(
                target.base_url(),
                "http://127.0.0.1:9123",
                "bad url: {bad:?}"
            );
            assert!(!target.explicit_url());
            assert!(target.allows_autostart());
        }

        let target = BackendTarget::resolve_from(Some("nope"), Some("9123"));
        assert_eq!(target.port(), 9123);

        for bad_port in ["abc", "0", "70000", "-1", "  "] {
            let target = BackendTarget::resolve_from(None, Some(bad_port));
            assert_eq!(target.port(), DEFAULT_PORT, "bad port: {bad_port:?}");
        }

        let target = BackendTarget::resolve_from(None, Some(" 9001 "));
        assert_eq!(target.port(), 9001);
        assert_eq!(target.base_url(), "http://127.0.0.1:9001");
    }

    #[test]
    fn ipv6_authority_is_parsed() {
        let target = BackendTarget::resolve_from(Some("http://[::1]:8765"), None);
        assert_eq!(target.host(), "::1");
        assert_eq!(target.port(), 8765);
        assert!(target.explicit_url());
    }

    #[test]
    fn launch_plan_locate_and_args() {
        let temp = TempDir::new("plan");
        create_repo_skeleton(temp.path());
        let target = BackendTarget::from_host_port(DEFAULT_HOST, 9123);

        let plan = LaunchPlan::locate(temp.path(), &target).expect("plan");
        assert_eq!(
            plan.script,
            temp.path().join("real_datasheet_qa").join("web_app.py")
        );
        assert_eq!(plan.python, venv_python_path(temp.path()));
        assert_eq!(plan.host, "127.0.0.1");
        assert_eq!(plan.port, 9123);
        assert_eq!(
            plan.args(),
            vec!["--no-browser", "--host", "127.0.0.1", "--port", "9123"]
        );

        let command = build_command(&plan);
        let args: Vec<String> = command
            .get_args()
            .map(|a| a.to_string_lossy().into_owned())
            .collect();
        let expected: Vec<String> = [
            plan.script.to_string_lossy().into_owned(),
            "--no-browser".to_string(),
            "--host".to_string(),
            "127.0.0.1".to_string(),
            "--port".to_string(),
            "9123".to_string(),
        ]
        .into_iter()
        .collect();
        assert_eq!(args, expected);
        assert_eq!(command.get_current_dir(), Some(temp.path()));
    }

    #[test]
    fn launch_plan_reports_missing_python_or_script() {
        let temp = TempDir::new("missing");
        let target = BackendTarget::default();
        assert_eq!(
            LaunchPlan::locate(temp.path(), &target).unwrap_err(),
            BackendError::ScriptNotFound(temp.path().join("real_datasheet_qa").join("web_app.py"))
        );

        fs::create_dir_all(temp.path().join("real_datasheet_qa")).unwrap();
        fs::write(
            temp.path().join("real_datasheet_qa").join("web_app.py"),
            "# stub",
        )
        .unwrap();
        assert_eq!(
            LaunchPlan::locate(temp.path(), &target).unwrap_err(),
            BackendError::PythonNotFound(venv_python_path(temp.path()))
        );
    }

    #[test]
    fn repo_root_walks_up_from_deep_directory_and_exe_path() {
        let temp = TempDir::new("root");
        let root = temp.path().join("repo");
        let deep = root.join("desktop").join("target").join("debug");
        fs::create_dir_all(&deep).unwrap();
        assert!(!is_repo_root(temp.path()));
        assert_eq!(find_repo_root_from(&deep), None);

        create_repo_skeleton(&root);
        assert!(is_repo_root(&root));
        assert_eq!(find_repo_root_from(&deep), Some(root.clone()));

        let exe = deep.join("xindian-desktop.exe");
        fs::write(&exe, "").unwrap();
        assert_eq!(find_repo_root_from(&exe), Some(root.clone()));
        assert_eq!(find_repo_root_from(&root), Some(root.clone()));
        assert_eq!(find_repo_root_from(&root.join("desktop")), Some(root));
    }

    fn serve_one_meta(listener: TcpListener) {
        std::thread::spawn(move || {
            if let Ok((mut stream, _)) = listener.accept() {
                let mut buf = [0u8; 1024];
                let _ = stream.read(&mut buf);
                let body =
                    r#"{"app":"芯典","model":"mock-model","config_ok":true,"index_ready":true}"#;
                let response = format!(
                    "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                    body.len(),
                    body
                );
                let _ = stream.write_all(response.as_bytes());
            }
        });
    }

    #[test]
    fn ensure_ready_reuses_external_service() {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = listener.local_addr().unwrap();
        serve_one_meta(listener);

        let target = BackendTarget::resolve_from(Some(&format!("http://{addr}")), None);
        let client = ApiClient::new(ClientConfig::new(format!("http://{addr}"))).unwrap();
        let manager =
            BackendManager::new(target.clone()).with_startup_timeout(Duration::from_millis(500));

        let report = manager.ensure_ready(&client).expect("external ready");
        assert_eq!(report.origin, BackendOrigin::External);
        assert_eq!(report.pid, None);
        assert_eq!(report.meta.model, "mock-model");
        assert_eq!(report.target, target);
        assert!(!manager.is_owner());
        manager.stop(); // must not panic / touch anything
        assert_eq!(manager.report().unwrap().origin, BackendOrigin::External);
    }

    #[test]
    fn ensure_ready_without_autostart_reports_http_error() {
        // Bind and immediately drop to obtain a refused port.
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = listener.local_addr().unwrap();
        drop(listener);

        let url = format!("http://{addr}");
        let target = BackendTarget::resolve_from(Some(&url), None);
        assert!(!target.allows_autostart());
        let client = ApiClient::new(ClientConfig::new(&url)).unwrap();
        let manager = Arc::new(BackendManager::new(target));
        let err = manager.ensure_ready(&client).unwrap_err();
        assert!(matches!(err, BackendError::Http(_)), "{err:?}");
        assert!(err.to_string().contains(&url));
        assert!(!manager.is_owner());
    }

    #[test]
    fn errors_display_actionable_messages() {
        assert!(
            BackendError::RepoRootNotFound
                .to_string()
                .contains("XINDIAN_REPO_ROOT")
        );
        assert!(
            BackendError::PythonNotFound(PathBuf::from("C:/x/python.exe"))
                .to_string()
                .contains("python.exe")
        );
        assert!(
            BackendError::Exited { code: Some(2) }
                .to_string()
                .contains("2")
        );
        assert!(
            BackendError::Timeout { secs: 30 }
                .to_string()
                .contains("30")
        );
        assert_eq!(BackendTarget::default().port(), DEFAULT_PORT);
    }
}
