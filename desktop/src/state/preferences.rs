//! User preferences persisted outside the repository.
//!
//! Default location: `%APPDATA%/xindian-desktop/preferences.json` on Windows
//! (`$XDG_CONFIG_HOME/xindian-desktop/` or `~/.config/xindian-desktop/`
//! elsewhere). `XINDIAN_PREFS_PATH` overrides the full file path (tests,
//! portable runs).
//!
//! Loading is fail-safe: a missing, unreadable or corrupt file yields
//! [`Preferences::default`] and never panics.

use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};

pub const APP_DIR_NAME: &str = "xindian-desktop";
pub const PREFS_FILE_NAME: &str = "preferences.json";
/// Optional full-path override for the preferences file.
pub const ENV_PREFS_PATH: &str = "XINDIAN_PREFS_PATH";

/// Theme preference chosen by the user.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ThemePreference {
    /// Follow the operating system / window appearance.
    #[default]
    System,
    Light,
    Dark,
}

/// Concrete appearance after resolving [`ThemePreference`].
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Appearance {
    Light,
    Dark,
}

impl Appearance {
    pub fn is_dark(self) -> bool {
        matches!(self, Appearance::Dark)
    }

    /// The opposite appearance (used by the theme toggle button).
    pub fn toggled(self) -> Self {
        match self {
            Appearance::Light => Appearance::Dark,
            Appearance::Dark => Appearance::Light,
        }
    }

    /// Preference matching this concrete appearance ("manual" choice).
    pub fn preference(self) -> ThemePreference {
        match self {
            Appearance::Light => ThemePreference::Light,
            Appearance::Dark => ThemePreference::Dark,
        }
    }
}

impl ThemePreference {
    /// Resolve to a concrete appearance given whether the system is dark.
    pub fn resolve(self, system_is_dark: bool) -> Appearance {
        match self {
            ThemePreference::System => {
                if system_is_dark {
                    Appearance::Dark
                } else {
                    Appearance::Light
                }
            }
            ThemePreference::Light => Appearance::Light,
            ThemePreference::Dark => Appearance::Dark,
        }
    }

    pub fn label(self) -> &'static str {
        match self {
            ThemePreference::System => "跟随系统",
            ThemePreference::Light => "浅色",
            ThemePreference::Dark => "深色",
        }
    }
}

/// Persisted user preferences.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Preferences {
    /// Theme choice; defaults to following the system.
    pub theme: ThemePreference,
    /// Question draft kept across restarts (cleared after sending).
    pub draft: String,
}

impl Default for Preferences {
    fn default() -> Self {
        Self {
            theme: ThemePreference::System,
            draft: String::new(),
        }
    }
}

impl Preferences {
    /// Resolve the effective appearance for a given system appearance.
    pub fn resolve_appearance(&self, system_is_dark: bool) -> Appearance {
        self.theme.resolve(system_is_dark)
    }
}

/// Parse preferences from JSON text; `None` for malformed JSON.
pub fn parse(text: &str) -> Option<Preferences> {
    serde_json::from_str::<Preferences>(text).ok()
}

/// Load preferences from `path`; missing or corrupt files yield defaults.
pub fn load_from(path: &Path) -> Preferences {
    match std::fs::read_to_string(path) {
        Ok(text) => parse(&text).unwrap_or_default(),
        Err(_) => Preferences::default(),
    }
}

/// Save preferences atomically (write temp file in the same directory, then
/// rename over the target).
pub fn save_to(path: &Path, prefs: &Preferences) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            std::fs::create_dir_all(parent).map_err(|err| format!("创建偏好目录失败：{err}"))?;
        }
    }
    let json =
        serde_json::to_string_pretty(prefs).map_err(|err| format!("序列化偏好失败：{err}"))?;
    let tmp = path.with_extension("tmp");
    std::fs::write(&tmp, json.as_bytes()).map_err(|err| format!("写入偏好失败：{err}"))?;
    std::fs::rename(&tmp, path).map_err(|err| {
        let _ = std::fs::remove_file(&tmp);
        format!("保存偏好失败：{err}")
    })
}

/// Default preferences file path, or `None` when no home directory is known.
pub fn default_preferences_path() -> Option<PathBuf> {
    if let Some(explicit) = std::env::var_os(ENV_PREFS_PATH) {
        if !explicit.is_empty() {
            return Some(PathBuf::from(explicit));
        }
    }
    config_root().map(|root| root.join(APP_DIR_NAME).join(PREFS_FILE_NAME))
}

fn config_root() -> Option<PathBuf> {
    if let Some(appdata) = non_empty_env("APPDATA") {
        return Some(appdata);
    }
    if let Some(xdg) = non_empty_env("XDG_CONFIG_HOME") {
        return Some(xdg);
    }
    non_empty_env("HOME").map(|home| home.join(".config"))
}

fn non_empty_env(name: &str) -> Option<PathBuf> {
    let value = std::env::var_os(name)?;
    if value.is_empty() {
        None
    } else {
        Some(PathBuf::from(value))
    }
}

/// Handle to the preferences file (in-memory only when no path is available).
#[derive(Debug, Clone, Default)]
pub struct PreferencesStore {
    path: Option<PathBuf>,
}

impl PreferencesStore {
    /// Store backed by the default user-directory path.
    pub fn with_default_path() -> Self {
        Self {
            path: default_preferences_path(),
        }
    }

    /// Store backed by an explicit path.
    pub fn with_path(path: impl Into<PathBuf>) -> Self {
        Self {
            path: Some(path.into()),
        }
    }

    /// Store that never touches disk (used when no user directory exists).
    pub fn in_memory() -> Self {
        Self { path: None }
    }

    pub fn path(&self) -> Option<&Path> {
        self.path.as_deref()
    }

    /// Load preferences; never fails (defaults on missing/corrupt data).
    pub fn load(&self) -> Preferences {
        match &self.path {
            Some(path) => load_from(path),
            None => Preferences::default(),
        }
    }

    /// Persist preferences. A store without a path keeps values in memory
    /// only and reports an error so callers can log it once.
    pub fn save(&self, prefs: &Preferences) -> Result<(), String> {
        match &self.path {
            Some(path) => save_to(path, prefs),
            None => Err("未找到用户配置目录，偏好未保存".to_string()),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::sync::atomic::{AtomicU64, Ordering};

    static NEXT_TAG: AtomicU64 = AtomicU64::new(0);

    struct TempDir(PathBuf);

    impl TempDir {
        fn new(tag: &str) -> Self {
            let seq = NEXT_TAG.fetch_add(1, Ordering::Relaxed);
            let nanos = std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map(|d| d.as_nanos())
                .unwrap_or(0);
            let path = std::env::temp_dir().join(format!(
                "xindian-prefs-{tag}-{}-{nanos}-{seq}",
                std::process::id()
            ));
            fs::create_dir_all(&path).unwrap();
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

    #[test]
    fn defaults_are_safe() {
        let prefs = Preferences::default();
        assert_eq!(prefs.theme, ThemePreference::System);
        assert!(prefs.draft.is_empty());
        assert_eq!(prefs.resolve_appearance(false), Appearance::Light);
        assert_eq!(prefs.resolve_appearance(true), Appearance::Dark);
    }

    #[test]
    fn theme_preference_resolution() {
        assert_eq!(ThemePreference::System.resolve(false), Appearance::Light);
        assert_eq!(ThemePreference::System.resolve(true), Appearance::Dark);
        assert_eq!(ThemePreference::Light.resolve(true), Appearance::Light);
        assert_eq!(ThemePreference::Dark.resolve(false), Appearance::Dark);
        assert_eq!(Appearance::Light.toggled(), Appearance::Dark);
        assert_eq!(Appearance::Dark.toggled(), Appearance::Light);
        assert_eq!(Appearance::Dark.preference(), ThemePreference::Dark);
        assert_eq!(ThemePreference::System.label(), "跟随系统");
    }

    #[test]
    fn parses_partial_and_unknown_fields() {
        let only_theme = parse(r#"{"theme":"dark"}"#).unwrap();
        assert_eq!(only_theme.theme, ThemePreference::Dark);
        assert!(only_theme.draft.is_empty());

        let only_draft = parse(r#"{"draft":"草稿","future_option":true}"#).unwrap();
        assert_eq!(only_draft.theme, ThemePreference::System);
        assert_eq!(only_draft.draft, "草稿");

        assert!(parse(r#"{"theme":"neon"}"#).is_none());
        assert!(parse("not json").is_none());
        assert!(parse("").is_none());
    }

    #[test]
    fn load_missing_or_corrupt_returns_defaults() {
        let temp = TempDir::new("load");
        let missing = temp.path().join("nope.json");
        assert_eq!(load_from(&missing), Preferences::default());

        let corrupt = temp.path().join("corrupt.json");
        fs::write(&corrupt, "{broken").unwrap();
        assert_eq!(load_from(&corrupt), Preferences::default());

        let wrong_type = temp.path().join("wrong.json");
        fs::write(&wrong_type, r#"{"theme": 42, "draft": "x"}"#).unwrap();
        assert_eq!(load_from(&wrong_type), Preferences::default());
    }

    #[test]
    fn save_then_load_roundtrip_and_creates_parent_dirs() {
        let temp = TempDir::new("roundtrip");
        let path = temp
            .path()
            .join("nested")
            .join("dir")
            .join("preferences.json");
        let store = PreferencesStore::with_path(&path);
        assert_eq!(store.load(), Preferences::default());

        let prefs = Preferences {
            theme: ThemePreference::Dark,
            draft: "STM32WB 的 HSE ESR 最大值？".to_string(),
        };
        store.save(&prefs).expect("save");
        assert!(path.is_file());
        assert!(
            !path.with_extension("tmp").exists(),
            "temp file must be renamed"
        );
        assert_eq!(store.load(), prefs);

        let overwritten = Preferences {
            theme: ThemePreference::Light,
            draft: String::new(),
        };
        store.save(&overwritten).expect("overwrite");
        assert_eq!(store.load(), overwritten);
    }

    #[test]
    fn save_handles_unwritable_path_without_panicking() {
        let temp = TempDir::new("unwritable");
        // A directory in place of the file makes the final rename fail.
        let path = temp.path().join("preferences.json");
        fs::create_dir_all(&path).unwrap();
        let store = PreferencesStore::with_path(&path);
        assert!(store.save(&Preferences::default()).is_err());
    }

    #[test]
    fn in_memory_store_reports_save_error_and_keeps_defaults() {
        let store = PreferencesStore::in_memory();
        assert_eq!(store.path(), None);
        assert_eq!(store.load(), Preferences::default());
        assert!(store.save(&Preferences::default()).is_err());
    }

    #[test]
    fn default_path_is_under_user_config_dir() {
        let path = default_preferences_path();
        // In normal desktop sessions a path exists (APPDATA / XDG / HOME).
        if let Some(path) = path {
            let text = path.to_string_lossy().replace('\\', "/");
            assert!(text.ends_with("xindian-desktop/preferences.json"), "{text}");
            assert!(
                !text.starts_with('/') || text.len() > "xindian-desktop/preferences.json".len()
            );
        }
    }
}
