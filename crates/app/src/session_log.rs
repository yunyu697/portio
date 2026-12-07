//! 会话日志：把终端输出原样落盘。
//!
//! 和 `diag` 分开：那边记的是"程序自己出了什么事"，这里记的是"用户在远端干了什么、
//! 远端回了什么"。所以这里的写入点是 shell 的输出泵，而不是任何错误处理分支。
//!
//! 参考 Xshell 的口径（会话属性 → 高级 → 日志）：
//! - 默认关，开了才记；
//! - 文件名支持占位符（`{name}` `{host}` `{user}` `{port}` `{date}` `{time}`）；
//! - 记录范围可选「只记可打印文本」或「连终端控制码一起记」；
//! - 同名文件可选追加，或另起 `-2` `-3` 序号。
//!
//! 写入发生在后端、在字节流进界面之前：窗口最小化时 xterm 的写回调会被节流，
//! 但日志不能因此缺行——这条是 Alpha10 排障时留下的教训。

use std::fs::{File, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};

/// 一条连接带下来的日志配置。字段都可空，空值走默认。
#[derive(Debug, Clone, Default)]
pub struct LogSpec {
    pub enabled: bool,
    pub dir: String,
    pub template: String,
    /// `text`（默认，去掉 ANSI 控制序列）或 `all`（原样字节）。
    pub scope: String,
    /// `append`（默认，同名接着写）或 `new`（同名另起序号）。
    pub mode: String,
    /// 用户在连接前自己挑的整条路径。非空时压过 `dir` + `template`。
    pub file: String,
}

/// 模板里能替换的几个值。时间由调用方给，测试才能钉住结果。
#[derive(Debug, Clone)]
pub struct Stamp {
    pub name: String,
    pub host: String,
    pub user: String,
    pub port: u16,
    pub date: String,
    pub time: String,
}

pub const DEFAULT_TEMPLATE: &str = "{name}-{date}.log";

/// 现在这一刻的本地日期/时间（`%Y%m%d` / `%H%M%S`）。
pub fn now_date_time() -> (String, String) {
    let now = chrono::Local::now();
    (
        now.format("%Y%m%d").to_string(),
        now.format("%H%M%S").to_string(),
    )
}

/// 把模板展开成文件名（不含目录）。
///
/// 未知占位符原样留着——这样用户写错 `{nam}` 时能在文件名里一眼看见，而不是被静默吞掉。
pub fn expand(template: &str, st: &Stamp) -> String {
    let tpl = if template.trim().is_empty() {
        DEFAULT_TEMPLATE
    } else {
        template.trim()
    };
    let out = tpl
        .replace("{name}", &st.name)
        .replace("{host}", &st.host)
        .replace("{user}", &st.user)
        .replace("{port}", &st.port.to_string())
        .replace("{date}", &st.date)
        .replace("{time}", &st.time);
    sanitize_file_name(&out)
}

/// Windows 文件名不许出现的字符换成 `_`，再去掉首尾空白和末尾的点。
///
/// 会话名是用户随手起的（`生产/DB:主库` 这种很常见），不处理就会在 `create` 时
/// 报一个和"日志"毫无关系的系统错误。
pub fn sanitize_file_name(raw: &str) -> String {
    let mut s: String = raw
        .chars()
        .map(|c| match c {
            '<' | '>' | ':' | '"' | '/' | '\\' | '|' | '?' | '*' => '_',
            c if (c as u32) < 0x20 => '_',
            c => c,
        })
        .collect();
    s = s.trim().trim_end_matches('.').trim().to_string();
    if s.is_empty() {
        s = "session.log".to_string();
    }
    // 资源管理器对超长名会直接拒绝；截断按字符算，别切坏中文。
    if s.chars().count() > 120 {
        s = s.chars().take(120).collect();
    }
    s
}

/// ANSI 转义序列的跨块状态机。
///
/// 一次输出可能把 `\x1b[32m` 切成两半（`\x1b[3` + `2m`），所以状态必须留在
/// writer 上，不能每个 chunk 单独过滤。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Esc {
    None,
    Start,
    Csi,
    Osc,
    OscTail,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Scope {
    Text,
    All,
}

#[derive(Debug)]
pub struct SessionLog {
    file: File,
    path: PathBuf,
    scope: Scope,
    esc: Esc,
}

impl SessionLog {
    pub fn path(&self) -> &Path {
        &self.path
    }

    /// 按配置开一个日志文件。返回 `None` 表示本次没开日志。
    ///
    /// `default_dir` 是应用日志目录（`<app_log_dir>/sessions`），配置里没填目录时用它。
    pub fn open(spec: &LogSpec, st: &Stamp, default_dir: &Path) -> Result<Option<Self>, String> {
        if !spec.enabled {
            return Ok(None);
        }
        let scope = if spec.scope.trim().eq_ignore_ascii_case("all") {
            Scope::All
        } else {
            Scope::Text
        };
        let mode = spec.mode.trim().to_ascii_lowercase();
        // 连接前用户自己挑的路径优先：不再按目录 + 模板展开，同名处理仍走 mode。
        let path = if spec.file.trim().is_empty() {
            let dir = if spec.dir.trim().is_empty() {
                default_dir.to_path_buf()
            } else {
                PathBuf::from(spec.dir.trim())
            };
            if !dir.is_absolute() {
                return Err(format!("日志目录要是绝对路径：{}", dir.display()));
            }
            std::fs::create_dir_all(&dir).map_err(|e| format!("建日志目录失败：{e}"))?;
            let name = expand(&spec.template, st);
            if mode == "new" {
                unique_path(&dir, &name)
            } else {
                dir.join(&name)
            }
        } else {
            let p = PathBuf::from(spec.file.trim());
            if !p.is_absolute() {
                return Err(format!("日志文件要是绝对路径：{}", p.display()));
            }
            let parent = p
                .parent()
                .map_or_else(|| default_dir.to_path_buf(), Path::to_path_buf);
            std::fs::create_dir_all(&parent).map_err(|e| format!("建日志目录失败：{e}"))?;
            let name = p.file_name().map_or_else(
                || expand(&spec.template, st),
                |n| n.to_string_lossy().into_owned(),
            );
            if mode == "new" && p.exists() {
                unique_path(&parent, &name)
            } else {
                p
            }
        };
        let file = OpenOptions::new()
            .create(true)
            .append(true)
            .open(&path)
            .map_err(|e| format!("打开日志文件失败：{}", e))?;
        Ok(Some(Self {
            file,
            path,
            scope,
            esc: Esc::None,
        }))
    }

    /// 写一段终端输出。`text` 模式会去掉 ANSI 控制序列与其它控制字节。
    pub fn write(&mut self, bytes: &[u8]) -> Result<(), String> {
        let out: Vec<u8> = match self.scope {
            Scope::All => bytes.to_vec(),
            Scope::Text => {
                let mut out = Vec::with_capacity(bytes.len());
                for &b in bytes {
                    if self.feed(b) {
                        out.push(b);
                    }
                }
                out
            }
        };
        if out.is_empty() {
            return Ok(());
        }
        self.file
            .write_all(&out)
            .map_err(|e| format!("写日志失败：{e}"))
    }

    /// 处理一个字节，返回它该不该进日志。状态跨调用保留。
    fn feed(&mut self, b: u8) -> bool {
        match self.esc {
            Esc::None => {
                if b == 0x1b {
                    self.esc = Esc::Start;
                    false
                } else {
                    // 保留换行/回车/制表，其余 C0 控制符（退格、响铃、翻页）不落日志
                    b == b'\r' || b == b'\n' || b == b'\t' || b >= 0x20
                }
            }
            Esc::Start => {
                match b {
                    b'[' => self.esc = Esc::Csi,
                    b']' => self.esc = Esc::Osc,
                    // 单字符转义（`ESC ( B` 之类）：吃掉紧随的一个字符
                    _ => self.esc = Esc::None,
                }
                false
            }
            Esc::Csi => {
                if (0x40..=0x7e).contains(&b) {
                    self.esc = Esc::None;
                }
                false
            }
            Esc::Osc => {
                if b == 0x07 {
                    self.esc = Esc::None;
                } else if b == 0x1b {
                    self.esc = Esc::OscTail;
                }
                false
            }
            Esc::OscTail => {
                self.esc = if b == b'\\' { Esc::None } else { Esc::Osc };
                false
            }
        }
    }
}

/// `name` 已存在时找 `stem-2.ext`、`stem-3.ext`……最多试 100 个。
fn unique_path(dir: &Path, name: &str) -> PathBuf {
    let first = dir.join(name);
    if !first.exists() {
        return first;
    }
    let p = Path::new(name);
    let stem = p
        .file_stem()
        .map(|s| s.to_string_lossy().to_string())
        .unwrap_or_else(|| "session".to_string());
    let ext = p.extension().map(|s| s.to_string_lossy().to_string());
    for i in 2..=100 {
        let candidate = match &ext {
            Some(ext) => dir.join(format!("{stem}-{i}.{ext}")),
            None => dir.join(format!("{stem}-{i}")),
        };
        if !candidate.exists() {
            return candidate;
        }
    }
    // 100 个都占了就退回带秒级时间戳的名字，别再往下数
    let (date, time) = now_date_time();
    match &ext {
        Some(ext) => dir.join(format!("{stem}-{date}-{time}.{ext}")),
        None => dir.join(format!("{stem}-{date}-{time}")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn stamp() -> Stamp {
        Stamp {
            name: "生产库".into(),
            host: "10.0.8.12".into(),
            user: "root".into(),
            port: 22,
            date: "20261207".into(),
            time: "175500".into(),
        }
    }

    #[test]
    fn expands_default_and_named_tokens() {
        assert_eq!(expand("", &stamp()), "生产库-20261207.log");
        assert_eq!(
            expand("{user}@{host}-{port}-{time}.txt", &stamp()),
            "root@10.0.8.12-22-175500.txt"
        );
    }

    #[test]
    fn unknown_token_survives_so_typos_are_visible() {
        assert_eq!(expand("{nam}-{date}.log", &stamp()), "{nam}-20261207.log");
    }

    #[test]
    fn illegal_chars_become_underscores() {
        assert_eq!(
            expand(
                "{name}.log",
                &Stamp {
                    name: "生产/DB:主库".into(),
                    ..stamp()
                }
            ),
            "生产_DB_主库.log"
        );
        assert_eq!(
            expand(
                "{name}",
                &Stamp {
                    name: "  ..  ".into(),
                    ..stamp()
                }
            ),
            "session.log"
        );
    }

    #[test]
    fn text_scope_strips_ansi_even_when_split_across_chunks() {
        let dir = std::env::temp_dir().join("portio_log_text_单元");
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let spec = LogSpec {
            enabled: true,
            dir: dir.display().to_string(),
            template: "t.log".into(),
            scope: "text".into(),
            mode: "append".into(),
            ..Default::default()
        };
        let mut log = SessionLog::open(&spec, &stamp(), &dir).unwrap().unwrap();
        log.write(b"\x1b[32mgreen\x1b[0m\r\n").unwrap();
        // 转义序列被切成两块：`\x1b[3` + `2m`
        log.write(b"\x1b[3").unwrap();
        log.write(b"2mred\x1b]0;title\x07!\n").unwrap();
        let got = std::fs::read_to_string(log.path()).unwrap();
        assert_eq!(got, "green\r\nred!\n");
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn all_scope_keeps_bytes_as_is() {
        let dir = std::env::temp_dir().join("portio_log_all_单元");
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let spec = LogSpec {
            enabled: true,
            dir: dir.display().to_string(),
            template: "raw.log".into(),
            scope: "all".into(),
            mode: "append".into(),
            ..Default::default()
        };
        let mut log = SessionLog::open(&spec, &stamp(), &dir).unwrap().unwrap();
        let raw = b"\x1b[1mhi\x1b[0m\n";
        log.write(raw).unwrap();
        assert_eq!(std::fs::read(log.path()).unwrap(), raw);
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn append_keeps_writing_same_file_and_new_mode_adds_suffix() {
        let dir = std::env::temp_dir().join("portio_log_mode_单元");
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let base = LogSpec {
            enabled: true,
            dir: dir.display().to_string(),
            template: "{name}-{date}.log".into(),
            scope: "text".into(),
            mode: "append".into(),
            ..Default::default()
        };
        let mut a = SessionLog::open(&base, &stamp(), &dir).unwrap().unwrap();
        a.write(b"one\n").unwrap();
        let mut b = SessionLog::open(&base, &stamp(), &dir).unwrap().unwrap();
        b.write(b"two\n").unwrap();
        assert_eq!(std::fs::read_to_string(a.path()).unwrap(), "one\ntwo\n");

        let spec_new = LogSpec {
            mode: "new".into(),
            ..base
        };
        let c = SessionLog::open(&spec_new, &stamp(), &dir)
            .unwrap()
            .unwrap();
        assert!(c
            .path()
            .to_string_lossy()
            .ends_with("生产库-20261207-2.log"));
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn disabled_means_no_file() {
        let dir = std::env::temp_dir();
        let spec = LogSpec::default();
        assert!(SessionLog::open(&spec, &stamp(), &dir).unwrap().is_none());
    }

    #[test]
    fn relative_dir_is_rejected_with_readable_message() {
        let spec = LogSpec {
            enabled: true,
            dir: "logs".into(),
            ..Default::default()
        };
        let err = SessionLog::open(&spec, &stamp(), Path::new("C:\\")).unwrap_err();
        assert!(err.contains("绝对路径"), "err={err}");
    }

    #[test]
    fn explicit_file_beats_dir_and_template() {
        let dir = std::env::temp_dir().join("portio_log_explicit_单元");
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let picked = dir.join("我挑的.log");
        let spec = LogSpec {
            enabled: true,
            dir: "C:\\不存在的目录".into(),
            template: "不会用到.log".into(),
            file: picked.display().to_string(),
            ..Default::default()
        };
        let mut a = SessionLog::open(&spec, &stamp(), &dir).unwrap().unwrap();
        assert_eq!(a.path(), picked);
        a.write(b"one\n").unwrap();

        // append 档：再开一次还是同一个文件，不另起序号
        let mut b = SessionLog::open(&spec, &stamp(), &dir).unwrap().unwrap();
        assert_eq!(b.path(), picked);
        b.write(b"two\n").unwrap();
        drop(a);
        drop(b);
        let body = std::fs::read_to_string(&picked).unwrap();
        assert_eq!(body, "one\ntwo\n");
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn explicit_file_with_new_mode_finds_next_number() {
        let dir = std::env::temp_dir().join("portio_log_explicit_new_单元");
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let picked = dir.join("我挑的.log");
        std::fs::write(&picked, b"old\n").unwrap();
        let spec = LogSpec {
            enabled: true,
            file: picked.display().to_string(),
            mode: "new".into(),
            ..Default::default()
        };
        let c = SessionLog::open(&spec, &stamp(), &dir).unwrap().unwrap();
        assert!(
            c.path().to_string_lossy().ends_with("我挑的-2.log"),
            "path={:?}",
            c.path()
        );
        drop(c);
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
