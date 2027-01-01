//! Single-file Windows portable runtime support.
//!
//! When built with `--features portable`, the release executable embeds a
//! compressed payload containing the minimal Python 3.11 runtime, required
//! wheel packages, the 芯典 API engine sources and the read-only index data.
//! On first launch (or when the payload changes) it extracts to
//! `%LOCALAPPDATA%\Xindian\engine` (or `XINDIAN_PORTABLE_DIR`) while preserving
//! any existing `.env` and `index/recent_qa` user data.

use std::fs;
use std::io::{self, Cursor};
use std::path::{Path, PathBuf};

const PAYLOAD: &[u8] = include_bytes!(concat!(env!("CARGO_MANIFEST_DIR"), "/portable/payload.zip"));

/// FNV-1a 64-bit hash used only as a cache marker for the embedded payload.
fn payload_id() -> String {
    let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
    for byte in PAYLOAD {
        hash ^= u64::from(*byte);
        hash = hash.wrapping_mul(0x0000_0100_0000_01b3);
    }
    format!("{hash:016x}-{}", PAYLOAD.len())
}

fn runtime_root() -> Option<PathBuf> {
    if let Some(dir) = std::env::var_os("XINDIAN_PORTABLE_DIR") {
        if !dir.is_empty() {
            return Some(PathBuf::from(dir));
        }
    }
    #[cfg(windows)]
    {
        if let Some(local) = std::env::var_os("LOCALAPPDATA") {
            if !local.is_empty() {
                return Some(PathBuf::from(local).join("Xindian").join("engine"));
            }
        }
    }
    std::env::var_os("HOME").map(|home| PathBuf::from(home).join(".xindian").join("engine"))
}

fn extraction_complete(root: &Path) -> bool {
    root.join("real_datasheet_qa").join("web_app.py").is_file()
        && root
            .join(".venv")
            .join("Scripts")
            .join("python.exe")
            .is_file()
}

fn extract(base: &Path) -> Result<(), String> {
    fs::create_dir_all(base).map_err(|err| format!("无法创建运行目录：{err}"))?;
    let mut archive = zip::ZipArchive::new(Cursor::new(PAYLOAD))
        .map_err(|err| format!("无法读取内置运行包：{err}"))?;
    for index in 0..archive.len() {
        let mut entry = archive
            .by_index(index)
            .map_err(|err| format!("无法读取运行包条目：{err}"))?;
        let Some(relative) = entry.enclosed_name() else {
            return Err("运行包包含不安全路径".to_string());
        };
        if relative.as_os_str().is_empty() {
            continue;
        }
        let out_path = base.join(&relative);
        if entry.is_dir() {
            fs::create_dir_all(&out_path).map_err(|err| format!("无法创建目录：{err}"))?;
            continue;
        }
        if let Some(parent) = out_path.parent() {
            fs::create_dir_all(parent).map_err(|err| format!("无法创建目录：{err}"))?;
        }
        let mut out = fs::File::create(&out_path).map_err(|err| format!("无法写入文件：{err}"))?;
        io::copy(&mut entry, &mut out).map_err(|err| format!("无法解压运行包：{err}"))?;
    }
    Ok(())
}

/// Ensure the embedded runtime is extracted and return its repository-like root.
pub fn ensure_runtime() -> Option<PathBuf> {
    let base = runtime_root()?;
    let marker = base.join(".payload-id");
    let id = payload_id();
    if extraction_complete(&base) {
        if let Ok(existing) = fs::read_to_string(&marker) {
            if existing.trim() == id {
                return Some(base);
            }
        }
    }
    if let Err(err) = extract(&base) {
        eprintln!("芯典便携运行包解压失败：{err}");
        return None;
    }
    if let Err(err) = fs::write(&marker, id) {
        eprintln!("无法写入运行包标记：{err}");
        return None;
    }
    if extraction_complete(&base) {
        Some(base)
    } else {
        None
    }
}
