//! Logging: winlldp_service.log next to the executable, plus the console.
//! Every log file obeys LLDP_LOG_LEVEL and is limited to MAX_LOG_BYTES plus one older part (`.1`)

use chrono::Local;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};

/// Size at which a log file moves to `<name>.1` (replacing the previous one)
pub const MAX_LOG_BYTES: u64 = 1024 * 1024;

/// What is written to the log files (LLDP_LOG_LEVEL)
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum Level {
    Off,
    /// Errors and warnings
    Error,
    Info,
    Debug,
}

impl Level {
    /// Empty means the default (info)
    pub fn parse(value: &str) -> Result<Level, String> {
        match value.trim().to_ascii_lowercase().as_str() {
            "off" => Ok(Level::Off),
            "error" => Ok(Level::Error),
            "" | "info" => Ok(Level::Info),
            "debug" => Ok(Level::Debug),
            _ => Err(format!("LLDP_LOG_LEVEL must be off, error, info or debug, not '{value}'")),
        }
    }

    pub fn as_str(self) -> &'static str {
        match self {
            Level::Off => "off",
            Level::Error => "error",
            Level::Info => "info",
            Level::Debug => "debug",
        }
    }
}

/// Level of the log files. The configuration rejects invalid values; until it does, they mean info
pub fn file_level() -> Level {
    std::env::var("LLDP_LOG_LEVEL").ok().and_then(|v| Level::parse(&v).ok()).unwrap_or(Level::Info)
}

/// Append a line to a log file, keeping its size limited
pub fn append(path: &Path, line: &str) {
    append_limited(path, line, MAX_LOG_BYTES);
}

fn append_limited(path: &Path, line: &str, max: u64) {
    if fs::metadata(path).is_ok_and(|m| m.len() >= max) {
        let _ = rotate(path, max);
    }
    if let Ok(mut f) = OpenOptions::new().create(true).append(true).open(path) {
        let _ = writeln!(f, "{line}");
    }
}

/// Keep the last `max` bytes in `<name>.1` and empty the file. Copying (not renaming) also shrinks
/// the huge logs of earlier versions and works while another process has the file open.
fn rotate(path: &Path, max: u64) -> io::Result<()> {
    let mut file = File::open(path)?;
    let start = file.metadata()?.len().saturating_sub(max);
    file.seek(SeekFrom::Start(start))?;
    let mut tail = Vec::new();
    file.take(max).read_to_end(&mut tail)?;
    if start > 0 {
        // Drop the partial first line
        let first = tail.iter().position(|&b| b == b'\n').map_or(0, |i| i + 1);
        tail.drain(..first);
    }
    let mut old = path.as_os_str().to_owned();
    old.push(".1");
    let saved = fs::write(PathBuf::from(old), tail);
    // Empty the file even when the older part cannot be saved: the limit matters more
    OpenOptions::new().write(true).truncate(true).open(path)?;
    saved
}

static VERBOSE: AtomicBool = AtomicBool::new(false);
static CONSOLE: AtomicBool = AtomicBool::new(false);

/// `console` prints INFO and above to stderr (DEBUG too when `verbose`)
pub fn init(verbose: bool, console: bool) {
    VERBOSE.store(verbose, Ordering::Relaxed);
    CONSOLE.store(console, Ordering::Relaxed);
}

pub fn verbose() -> bool {
    VERBOSE.load(Ordering::Relaxed)
}

pub fn log_file() -> std::path::PathBuf {
    crate::paths::app_log_file()
}

fn log(severity: Level, level: &str, message: &str) {
    let asctime = Local::now().format("%Y-%m-%d %H:%M:%S,%3f");
    let line = format!("{asctime} - WinLLDP - {level} - {message}");
    if severity <= file_level() {
        append(&log_file(), &line);
    }
    if CONSOLE.load(Ordering::Relaxed) {
        if verbose() {
            eprintln!("{line}");
        } else if level != "DEBUG" {
            eprintln!("{level}:WinLLDP:{message}");
        }
    }
}

pub fn info(message: &str) {
    log(Level::Info, "INFO", message);
}

pub fn warning(message: &str) {
    log(Level::Error, "WARNING", message);
}

pub fn error(message: &str) {
    log(Level::Error, "ERROR", message);
}

pub fn debug(message: &str) {
    log(Level::Debug, "DEBUG", message);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn levels() {
        for level in [Level::Off, Level::Error, Level::Info, Level::Debug] {
            assert_eq!(Level::parse(level.as_str()), Ok(level));
        }
        assert_eq!(Level::parse(" OFF "), Ok(Level::Off));
        assert_eq!(Level::parse(""), Ok(Level::Info));
        assert!(Level::parse("loud").unwrap_err().contains("'loud'"));
        assert!(Level::Off < Level::Error && Level::Error < Level::Info && Level::Info < Level::Debug);
    }

    #[test]
    fn log_files_are_limited() {
        let dir = std::env::temp_dir().join(format!("winlldp-test-log-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let (file, old) = (dir.join("x.log"), dir.join("x.log.1"));

        // A huge log of an earlier version: only its last whole lines are kept
        let lines: Vec<String> = (0..1000).map(|i| format!("line {i:04}")).collect();
        fs::write(&file, lines.join("\n") + "\n").unwrap();
        append_limited(&file, "new", 105);
        assert_eq!(fs::read_to_string(&file).unwrap(), "new\n");
        let kept = fs::read_to_string(&old).unwrap();
        assert!(kept.starts_with("line 0990\n") && kept.ends_with("line 0999\n"), "{kept}");

        for i in 0..1000 {
            append_limited(&file, &format!("line {i:04}"), 105);
            assert!(fs::metadata(&file).unwrap().len() <= 105 + 10);
            assert!(fs::metadata(&old).unwrap().len() <= 105);
        }
        assert!(fs::read_to_string(&file).unwrap().ends_with("line 0999\n"));
        fs::remove_dir_all(&dir).unwrap();
    }
}
