//! 运行日志与崩溃采集：只写本机，不出网。
//!
//! 一条日志占一行：`2026-11-18T15:40:12Z [ERROR] [ui] 消息`。这样尾巴读取、轮转都简单，
//! 也不会因为某条异常自带换行把整个文件撑乱。满 1 MiB 轮转成 `portio.log.1`（只留一份）。

use serde::Serialize;
use std::cell::Cell;
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use std::time::{SystemTime, UNIX_EPOCH};
use tauri::Manager;

const MAX_FILE_BYTES: u64 = 1 << 20; // 1 MiB
const MAX_MESSAGE_CHARS: usize = 4000;
const TAIL_LIMIT: usize = 200;

/// 写日志的串行闸：一条写完才轮到下一条，免得两条日志的字在文件里插成一团。
static WRITE_LOCK: Mutex<()> = Mutex::new(());

thread_local! {
    /// 「这个线程已经在写日志」：崩溃钩子里会写日志，写日志本身再 panic 就会递归。
    /// 这个是**按线程**算的——别的线程在写，不该把这一条丢掉。
    static INSIDE_WRITE: Cell<bool> = const { Cell::new(false) };
}

struct InsideGuard;

impl Drop for InsideGuard {
    fn drop(&mut self) {
        INSIDE_WRITE.with(|f| f.set(false));
    }
}

pub fn log_dir(app: &tauri::AppHandle) -> Result<PathBuf, String> {
    app.path()
        .app_log_dir()
        .map_err(|e| format!("拿不到日志目录：{e}"))
}

/// 日志文件路径：`<app_log_dir>/portio.log`
pub fn log_file(app: &tauri::AppHandle) -> Result<PathBuf, String> {
    Ok(log_dir(app)?.join("portio.log"))
}

/// 轮转后的备份路径：`portio.log` → `portio.log.1`
pub fn backup_path(file: &Path) -> PathBuf {
    let name = file
        .file_name()
        .map(|s| s.to_string_lossy().to_string())
        .unwrap_or_else(|| "portio.log".to_string());
    file.with_file_name(format!("{name}.1"))
}

/// 秒级时间戳拆成 UTC 的（年、月、日、时、分、秒）。
/// 不引 chrono：只为打日志多带一个日期库不划算，按 Howard Hinnant 的历法换算足够。
pub fn civil_utc(secs: u64) -> (i64, u32, u32, u32, u32, u32) {
    let days = (secs / 86400) as i64;
    let rem = secs % 86400;
    let (h, mi, s) = (rem / 3600, (rem % 3600) / 60, rem % 60);
    let z = days + 719468;
    let era = (if z >= 0 { z } else { z - 146096 }) / 146097;
    let doe = z - era * 146097;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = if m <= 2 { y + 1 } else { y };
    (year, m as u32, d as u32, h as u32, mi as u32, s as u32)
}

/// 秒级时间戳格式化成 UTC ISO8601，例如 `2026-11-18T15:40:12Z`。
pub fn iso8601_utc(secs: u64) -> String {
    let (year, m, d, h, mi, s) = civil_utc(secs);
    format!("{year:04}-{m:02}-{d:02}T{h:02}:{mi:02}:{s:02}Z")
}

pub fn now_secs() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

/// 级别只收三档，别的一律按 ERROR 记（宁可多记，不可丢）。
pub fn normalize_level(level: &str) -> &'static str {
    match level.trim().to_ascii_lowercase().as_str() {
        "info" | "debug" => "INFO",
        "warn" | "warning" => "WARN",
        _ => "ERROR",
    }
}

/// 来源只留 `a-z0-9._-`，最长 16 字符，避免前端塞控制字符进日志。
pub fn normalize_source(source: &str) -> String {
    let cleaned: String = source
        .chars()
        .filter(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '_' | '-'))
        .collect::<String>()
        .to_ascii_lowercase();
    if cleaned.is_empty() {
        "app".to_string()
    } else {
        cleaned.chars().take(16).collect()
    }
}

/// 一条日志必须落在同一行：换行折成 `⏎`，并按字符（不是字节）截到 4000。
pub fn clean_message(raw: &str) -> String {
    let flat = raw
        .replace("\r\n", " \u{23CE} ")
        .replace(['\r', '\n'], " \u{23CE} ");
    let mut out: String = flat.chars().take(MAX_MESSAGE_CHARS).collect();
    if flat.chars().count() > MAX_MESSAGE_CHARS {
        out.push_str("…(截断)");
    }
    out
}

pub fn format_line(stamp: &str, level: &str, source: &str, message: &str) -> String {
    format!(
        "{stamp} [{}] [{}] {}\n",
        normalize_level(level),
        normalize_source(source),
        clean_message(message)
    )
}

fn rotate_if_needed(file: &Path) -> Result<(), String> {
    let len = std::fs::metadata(file).map(|m| m.len()).unwrap_or(0);
    if len < MAX_FILE_BYTES {
        return Ok(());
    }
    let bak = backup_path(file);
    // 已有备份先删再改名，避免 Windows 上 rename 到已存在目标直接失败
    let _ = std::fs::remove_file(&bak);
    let _ = std::fs::rename(file, &bak);
    Ok(())
}

pub fn append_line(file: &Path, line: &str) -> Result<(), String> {
    if let Some(dir) = file.parent() {
        std::fs::create_dir_all(dir).map_err(|e| format!("建日志目录失败：{e}"))?;
    }
    rotate_if_needed(file)?;
    use std::io::Write;
    let mut f = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(file)
        .map_err(|e| format!("打开日志失败：{e}"))?;
    f.write_all(line.as_bytes())
        .map_err(|e| format!("写日志失败：{e}"))
}

/// 写一条日志。
///
/// 两道闸各管一件事：
///
/// - **同线程重入**直接放过：崩溃钩子里写日志、写日志本身又炸了，再往下钻会无限递归。
/// - **跨线程**排队：前端一次抛一串错误、几个 tokio 任务同时报错，谁都不许被丢，也不许把字插到别人行中间。
///
/// 任何失败都咽掉——记录日志这件事本身不该把应用带崩。
pub fn write_entry_to(file: &Path, level: &str, source: &str, message: &str) {
    if INSIDE_WRITE.with(|f| f.replace(true)) {
        return; // 这个线程已经在写（多半是写日志自己炸了、钩子又来一遍）
    }
    let _depth = InsideGuard;
    let _serial = WRITE_LOCK.lock().unwrap_or_else(|e| e.into_inner()); // 前一个写的人炸了也要继续写
    let _ = append_line(
        file,
        &format_line(&iso8601_utc(now_secs()), level, source, message),
    );
}

pub fn write_entry(app: &tauri::AppHandle, level: &str, source: &str, message: &str) {
    if let Ok(path) = log_file(app) {
        write_entry_to(&path, level, source, message);
    }
}

/// 装一个 panic 钩子：Rust 侧崩溃（含 tokio 任务里的 panic）都会先落一行日志，再走原来的钩子。
pub fn install_panic_hook(app: tauri::AppHandle) {
    let prev = std::panic::take_hook();
    std::panic::set_hook(Box::new(move |info| {
        let where_ = info
            .location()
            .map(|l| format!("{}:{}:{}", l.file(), l.line(), l.column()))
            .unwrap_or_else(|| "unknown".to_string());
        let msg = format!("{info} @ {where_}");
        write_entry(&app, "error", "rust-panic", &msg);
        prev(info);
    }));
}

#[derive(Serialize)]
pub struct DiagInfo {
    pub path: String,
    pub bytes: u64,
}

#[tauri::command]
pub fn diag_log(app: tauri::AppHandle, level: String, source: String, message: String) {
    write_entry(&app, &level, &source, &message);
}

#[tauri::command]
pub fn diag_info(app: tauri::AppHandle) -> Result<DiagInfo, String> {
    let path = log_file(&app)?;
    let bytes = std::fs::metadata(&path).map(|m| m.len()).unwrap_or(0);
    Ok(DiagInfo {
        path: path.display().to_string(),
        bytes,
    })
}

/// 从一段字节里取最后 `want` 行。
///
/// 不按 UTF-8 整体解码，而是按行切、逐行容错解码：日志里混进一个坏字节（半截写入、别的程序
/// 往这个文件里写过东西、磁盘出错），**前面的行照样能拿到**，坏字节就地变成 `�`。
/// 旧写法用 `read_to_string` 读整份，一个坏字节就让整段变成空串——日志坏掉的时候，
/// 恰恰是我最需要把它交出去的时候。
pub fn tail_of(bytes: &[u8], want: usize) -> String {
    let mut parts: Vec<&[u8]> = bytes.split(|b| *b == b'\n').collect();
    // 文件以换行结尾时最后那一段是空的，不算一行
    while parts.last().is_some_and(|p| p.is_empty()) {
        parts.pop();
    }
    let want = want.max(1);
    let skip = parts.len().saturating_sub(want);
    let mut out = String::new();
    for (i, part) in parts[skip..].iter().enumerate() {
        if i > 0 {
            out.push('\n');
        }
        let decoded = String::from_utf8_lossy(part);
        out.push_str(decoded.trim_end_matches('\r'));
    }
    out
}

/// 读文件的最后 `want` 行；文件不存在或读不动就当没有内容（不弹错）。
pub fn read_tail_file(file: &Path, want: usize) -> String {
    let current = tail_of_file(file, want);
    if !current.is_empty() {
        return current;
    }
    // 当前文件不存在、或者是个空文件（刚轮转完，新的一条还没写进来）——内容整份都在 `.1` 里。
    // 轮转发生的那一刻，恰恰是我最需要看日志的时候，这时候读空等于把东西藏起来。
    let bak = backup_path(file);
    if bak == file {
        return current;
    }
    tail_of_file(&bak, want)
}

fn tail_of_file(file: &Path, want: usize) -> String {
    match std::fs::read(file) {
        Ok(bytes) => tail_of(&bytes, want),
        Err(_) => String::new(),
    }
}

/// 读日志尾巴（最多 200 行），「复制诊断信息」用它。
#[tauri::command]
pub fn diag_tail(app: tauri::AppHandle, lines: Option<usize>) -> Result<String, String> {
    let path = log_file(&app)?;
    let want = lines.unwrap_or(40).clamp(1, TAIL_LIMIT);
    Ok(read_tail_file(&path, want))
}

/// Windows 上「在资源管理器里选中这个文件」要交给它的原始命令行是
/// `/select,"C:\Users\A B\AppData\...\portio.log"`——引号必须只包住路径本身。
///
/// 旧写法是 `.arg(format!("/select,{}", path))`，参数里一带空格，Rust 就把**整个参数**
/// （连 `/select,` 一起）括进引号，资源管理器拿到的开关名变成 `/select,C:\Users\Tyler`，
/// 于是去选一个不存在的路径。用户名含空格（`C:\Users\Tyler Zhang\…`）是最常见的一种，
/// 这类机器上这个按钮一直是哑的。路径里不可能出现 `"`（Windows 不允许），所以不必转义。
#[cfg(target_os = "windows")]
pub fn select_arg(path: &Path) -> String {
    format!("/select,\"{}\"", path.display())
}

/// 交给资源管理器的那条命令，生产路径与测试用的是同一处。
#[cfg(target_os = "windows")]
fn reveal_command(path: &Path) -> std::process::Command {
    use std::os::windows::process::CommandExt;
    let mut cmd = std::process::Command::new("explorer.exe");
    // 用 raw_arg 逐字送过去：explorer 不按常规的引号规则解析，交给它自己拼会被改坏
    cmd.raw_arg(select_arg(path));
    cmd
}

/// 在文件管理器里定位日志文件（用户点按钮才触发，不自动弹窗）。
#[tauri::command]
pub fn diag_reveal(app: tauri::AppHandle) -> Result<(), String> {
    let path = log_file(&app)?;
    let dir = path
        .parent()
        .map(Path::to_path_buf)
        .ok_or_else(|| "日志目录不可用".to_string())?;
    std::fs::create_dir_all(&dir).map_err(|e| format!("建日志目录失败：{e}"))?;
    if !path.exists() {
        // 还没有日志时先落一个空文件，否则「定位到文件」在资源管理器里选不中东西
        let _ = std::fs::write(&path, "");
    }
    #[cfg(target_os = "windows")]
    {
        reveal_command(&path)
            .spawn()
            .map_err(|e| format!("打开资源管理器失败：{e}"))?;
    }
    #[cfg(target_os = "macos")]
    {
        std::process::Command::new("open")
            .arg("-R")
            .arg(&path)
            .spawn()
            .map_err(|e| format!("打开访达失败：{e}"))?;
    }
    #[cfg(all(unix, not(target_os = "macos")))]
    {
        std::process::Command::new("xdg-open")
            .arg(&dir)
            .spawn()
            .map_err(|e| format!("打开文件管理器失败：{e}"))?;
    }
    Ok(())
}

/// 「关于」面板要的那几个路径与版本：全部现取，不在前端拼。
/// 版本取打包时写进包信息的那一份——跟 exe 属性、安装包文件名同源，界面显示不会跟包对不上。
#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct AppInfo {
    pub version: String,
    pub exe: String,
    pub data_dir: String,
    pub config_dir: String,
    pub log_path: String,
}

#[tauri::command]
pub fn app_info(app: tauri::AppHandle) -> Result<AppInfo, String> {
    let exe = std::env::current_exe()
        .map(|p| p.display().to_string())
        .unwrap_or_default();
    let data_dir = app
        .path()
        .app_data_dir()
        .map(|p| p.display().to_string())
        .unwrap_or_default();
    let config_dir = app
        .path()
        .app_config_dir()
        .map(|p| p.display().to_string())
        .unwrap_or_default();
    let log_path = log_file(&app)
        .map(|p| p.display().to_string())
        .unwrap_or_default();
    Ok(AppInfo {
        version: app.package_info().version.to_string(),
        exe,
        data_dir,
        config_dir,
        log_path,
    })
}

/// 导入/导出用的文本文件：路径 + 原文。
#[derive(Serialize)]
pub struct TextFile {
    pub path: String,
    pub text: String,
}

/// 一份设置 JSON 的上限：正常几十 KB，给到 1 MiB 足够，再大多半不是本工具导出的。
const PREF_MAX_BYTES: u64 = 1 << 20;

/// 选一份设置文件读回来（用户点「导入设置」才触发）。
#[tauri::command]
pub async fn pref_pick() -> Result<Option<TextFile>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let path = rfd::FileDialog::new()
            .add_filter("Portio 设置", &["json"])
            .pick_file();
        let Some(path) = path else { return Ok(None) };
        let bytes = std::fs::read(&path).map_err(|e| e.to_string())?;
        if bytes.len() as u64 > PREF_MAX_BYTES {
            return Err("这份文件超过 1 MiB，不像是 Portio 导出的设置".into());
        }
        Ok(Some(TextFile {
            path: path.display().to_string(),
            text: String::from_utf8_lossy(&bytes).into_owned(),
        }))
    })
    .await
    .map_err(|e| e.to_string())?
}

/// 把设置写成一份 JSON（用户点「导出设置」才触发，默认名带版本，两份不会互相覆盖）。
#[tauri::command]
pub async fn pref_save(default_name: String, text: String) -> Result<Option<String>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let mut safe = default_name
            .trim()
            .replace(['/', '\\', ':', '*', '?', '"', '<', '>', '|'], "-");
        if safe.is_empty() {
            safe = "Portio 设置".into();
        }
        if !safe.to_ascii_lowercase().ends_with(".json") {
            safe.push_str(".json");
        }
        let path = rfd::FileDialog::new()
            .add_filter("Portio 设置", &["json"])
            .set_file_name(safe)
            .save_file();
        let Some(mut path) = path else {
            return Ok(None);
        };
        if path.extension().is_none() {
            path.set_extension("json");
        }
        std::fs::write(&path, text).map_err(|e| e.to_string())?;
        Ok(Some(path.display().to_string()))
    })
    .await
    .map_err(|e| e.to_string())?
}

// ---------- 诊断包（F13） ---------------------------------------------------
//
// 「日志只落本机、不出网」是既定口径，但把材料交出去这一步不该让用户去翻
// `%LOCALAPPDATA%\…\logs` 再逐张截图。这里打一个 zip：两份日志 + 现算的说明
// + 一份写清「含什么、不含什么」的 README。
//
// 不引 zip 依赖：包里全是文本，压不压无所谓（日志本身 1 MiB 封顶），而「只写
// store 条目」的实现不到两百行、能逐字段单测；CRC32 必须算对——算错的话资源
// 管理器双击就报「压缩文件已损坏」，比不给这个包更糟。

/// 诊断包里最多列多少条 `[ERROR]` 摘要。整份日志已经在包内，这里只是「先看这几条」。
pub const DIAG_ERROR_LINES: usize = 20;

const DIAG_README: &str = "\
这个压缩包里只有本机运行日志，用来排查「装完起不来」「某次连接报错」这类问题。

包含：
  portio.log    最近的运行日志（单份上限 1 MiB）
  portio.log.1  上一份轮转日志（存在才有）
  diag.txt      版本、平台、路径与最近错误摘要
  README.txt    本文件

不含：密码、私钥内容、已知主机指纹、命令库、历史记录、终端里显示过的内容。
整个包只落在你刚才选择的位置，不上传到任何地方。
";

/// 一个 zip 条目：名字（只用 ASCII，避开各家工具对文件名编码的不同解读）+ 原文。
pub struct ZipItem {
    pub name: String,
    pub data: Vec<u8>,
}

fn push_u16(out: &mut Vec<u8>, v: u16) {
    out.extend_from_slice(&v.to_le_bytes());
}

fn push_u32(out: &mut Vec<u8>, v: u32) {
    out.extend_from_slice(&v.to_le_bytes());
}

fn crc_table() -> &'static [u32; 256] {
    static TABLE: std::sync::OnceLock<[u32; 256]> = std::sync::OnceLock::new();
    TABLE.get_or_init(|| {
        let mut t = [0u32; 256];
        for (i, slot) in t.iter_mut().enumerate() {
            let mut c = i as u32;
            for _ in 0..8 {
                c = if c & 1 != 0 {
                    0xEDB8_8320 ^ (c >> 1)
                } else {
                    c >> 1
                };
            }
            *slot = c;
        }
        t
    })
}

/// 标准 CRC-32（IEEE 802.3，反射多项式 0xEDB88320）——zip 每个条目都要。
pub fn crc32(data: &[u8]) -> u32 {
    let table = crc_table();
    let mut c = 0xFFFF_FFFFu32;
    for b in data {
        c = table[((c ^ u32::from(*b)) & 0xFF) as usize] ^ (c >> 8);
    }
    c ^ 0xFFFF_FFFF
}

/// zip 头里的 MS-DOS 时间/日期（2 秒精度，年份从 1980 起）。
fn dos_stamp(secs: u64) -> (u16, u16) {
    let (year, m, d, h, mi, s) = civil_utc(secs);
    let y = (year.clamp(1980, 2107) - 1980) as u16;
    // 位段按 MS-DOS 口径拼：时 5 位、分 6 位、秒占 5 位且只存偶数（故除以 2）。
    // 括号不省——`<<` 与 `|` 的优先级不靠读者记。
    let time = ((h as u16) << 11) | ((mi as u16) << 5) | ((s as u16) / 2);
    let date = (y << 9) | ((m as u16) << 5) | (d as u16);
    (time, date)
}

/// 把若干条目打成一个 zip（store 模式，不压缩）。
pub fn zip_store(items: &[ZipItem], stamp: u64) -> Vec<u8> {
    let (time, date) = dos_stamp(stamp);
    let mut out: Vec<u8> = Vec::new();
    // 中央目录延后写：先记（本地头偏移、crc、字节数、名字）
    let mut central: Vec<(u32, u32, u32, Vec<u8>)> = Vec::with_capacity(items.len());
    for it in items {
        let name = it.name.as_bytes();
        let offset = out.len() as u32;
        let crc = crc32(&it.data);
        let size = it.data.len() as u32;
        push_u32(&mut out, 0x0403_4b50); // 本地文件头
        push_u16(&mut out, 20); // 解压所需版本 2.0
        push_u16(&mut out, 0x0800); // 文件名按 UTF-8
        push_u16(&mut out, 0); // store
        push_u16(&mut out, time);
        push_u16(&mut out, date);
        push_u32(&mut out, crc);
        push_u32(&mut out, size);
        push_u32(&mut out, size);
        push_u16(&mut out, name.len() as u16);
        push_u16(&mut out, 0); // 没有 extra
        out.extend_from_slice(name);
        out.extend_from_slice(&it.data);
        central.push((offset, crc, size, name.to_vec()));
    }
    let cd_off = out.len() as u32;
    for (offset, crc, size, name) in &central {
        push_u32(&mut out, 0x0201_4b50); // 中央目录条目
        push_u16(&mut out, 20); // 生成方版本
        push_u16(&mut out, 20);
        push_u16(&mut out, 0x0800);
        push_u16(&mut out, 0);
        push_u16(&mut out, time);
        push_u16(&mut out, date);
        push_u32(&mut out, *crc);
        push_u32(&mut out, *size);
        push_u32(&mut out, *size);
        push_u16(&mut out, name.len() as u16);
        push_u16(&mut out, 0); // extra
        push_u16(&mut out, 0); // 注释
        push_u16(&mut out, 0); // 起始盘号
        push_u16(&mut out, 0); // 内部属性
        push_u32(&mut out, 0); // 外部属性
        push_u32(&mut out, *offset);
        out.extend_from_slice(name);
    }
    let cd_size = out.len() as u32 - cd_off;
    push_u32(&mut out, 0x0605_4b50); // 目录结束
    push_u16(&mut out, 0);
    push_u16(&mut out, 0);
    push_u16(&mut out, central.len() as u16);
    push_u16(&mut out, central.len() as u16);
    push_u32(&mut out, cd_size);
    push_u32(&mut out, cd_off);
    push_u16(&mut out, 0); // 没有注释
    out
}

/// 诊断包里的正文说明：全部现取，不抄界面上已经显示过的字符串（那样两边会漂）。
pub fn diag_report(version: &str, exe: &Path, log: &Path, stamp: u64, log_tail: &str) -> String {
    let mut s = String::new();
    s.push_str("Portio 诊断包\n");
    s.push_str(&format!("导出时刻：{}\n", iso8601_utc(stamp)));
    s.push_str(&format!("版本：{version}\n"));
    s.push_str(&format!(
        "平台：{} {}\n",
        std::env::consts::OS,
        std::env::consts::ARCH
    ));
    s.push_str(&format!("程序：{}\n", exe.display()));
    s.push_str(&format!("日志：{}\n", log.display()));
    let bytes = std::fs::metadata(log).map(|m| m.len()).unwrap_or(0);
    s.push_str(&format!("日志大小：{bytes} B\n"));
    let bak = backup_path(log);
    let bak_bytes = std::fs::metadata(&bak).map(|m| m.len()).unwrap_or(0);
    s.push_str(&format!(
        "上一份日志：{}\n",
        if bak_bytes > 0 {
            format!("{} B", bak_bytes)
        } else {
            "无".to_string()
        }
    ));
    s.push_str("\n最近错误（整份日志见同包的 portio.log）：\n");
    let errors: Vec<&str> = log_tail
        .lines()
        .filter(|l| l.contains(" [ERROR] "))
        .collect();
    if errors.is_empty() {
        s.push_str("（这段时间没有 ERROR 级条目）\n");
    } else {
        let start = errors.len().saturating_sub(DIAG_ERROR_LINES);
        for line in &errors[start..] {
            s.push_str(line);
            s.push('\n');
        }
    }
    s
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct DiagPack {
    pub path: String,
    pub bytes: u64,
    pub entries: Vec<String>,
    pub errors: usize,
}

/// 组包并落盘（用户点按钮才触发）。返回 `None` 表示用户在对话框里取消了。
///
/// `target` 只在自动化里给：有它就跳过保存对话框直接写那儿。界面上那个按钮永远不传，
/// 所以正常使用时的落点一定由人自己选。
fn export_pack(
    app: &tauri::AppHandle,
    target: Option<std::path::PathBuf>,
) -> Result<Option<DiagPack>, String> {
    let stamp = now_secs();
    let log = log_file(app)?;
    let bak = backup_path(&log);
    let version = app.package_info().version.to_string();
    let exe = std::env::current_exe().unwrap_or_default();
    let tail = read_tail_file(&log, TAIL_LIMIT);
    let errors = tail.lines().filter(|l| l.contains(" [ERROR] ")).count();

    // 日志读不动也照样出包：diag.txt 与 README 本身就是可用信息，
    // 「这次导出连日志都没读到」也是排查结论的一部分。
    let mut items: Vec<ZipItem> = Vec::new();
    items.push(ZipItem {
        name: "portio.log".into(),
        data: std::fs::read(&log).unwrap_or_default(),
    });
    if let Ok(old) = std::fs::read(&bak) {
        if !old.is_empty() {
            items.push(ZipItem {
                name: "portio.log.1".into(),
                data: old,
            });
        }
    }
    items.push(ZipItem {
        name: "diag.txt".into(),
        data: diag_report(&version, &exe, &log, stamp, &tail).into_bytes(),
    });
    items.push(ZipItem {
        name: "README.txt".into(),
        data: DIAG_README.as_bytes().to_vec(),
    });

    let entries: Vec<String> = items.iter().map(|i| i.name.clone()).collect();
    let bytes = zip_store(&items, stamp);

    let (y, mo, d, h, mi, _) = civil_utc(stamp);
    let default_name = format!("Portio-diag-{version}-{y:04}{mo:02}{d:02}-{h:02}{mi:02}.zip");
    let path = match target {
        Some(p) => p,
        None => {
            let Some(p) = rfd::FileDialog::new()
                .add_filter("Zip", &["zip"])
                .set_file_name(default_name)
                .save_file()
            else {
                return Ok(None);
            };
            p
        }
    };
    let path = if path.extension().is_none() {
        path.with_extension("zip")
    } else {
        path
    };
    std::fs::write(&path, &bytes).map_err(|e| format!("写诊断包失败：{e}"))?;
    Ok(Some(DiagPack {
        path: path.display().to_string(),
        bytes: bytes.len() as u64,
        entries,
        errors,
    }))
}

/// 导出诊断包（F13）：把两份日志与一份现算的说明打成一个 zip，落点由用户选。
#[tauri::command]
pub async fn diag_export(
    app: tauri::AppHandle,
    target: Option<String>,
) -> Result<Option<DiagPack>, String> {
    let target = target
        .filter(|t| !t.trim().is_empty())
        .map(std::path::PathBuf::from);
    tauri::async_runtime::spawn_blocking(move || export_pack(&app, target))
        .await
        .map_err(|e| e.to_string())?
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn iso8601_matches_known_dates() {
        assert_eq!(iso8601_utc(0), "1970-01-01T00:00:00Z");
        // 2026-11-18T00:00:00Z
        assert_eq!(iso8601_utc(1794960000), "2026-11-18T00:00:00Z");
        // 2024 闰年 2 月 29 日
        assert_eq!(iso8601_utc(1709164800), "2024-02-29T00:00:00Z");
        assert_eq!(
            iso8601_utc(1794960000 + 15 * 3600 + 40 * 60 + 12),
            "2026-11-18T15:40:12Z"
        );
    }

    #[test]
    fn level_is_limited_to_three_buckets() {
        assert_eq!(normalize_level("info"), "INFO");
        assert_eq!(normalize_level("DEBUG"), "INFO");
        assert_eq!(normalize_level("warn"), "WARN");
        assert_eq!(normalize_level("warning"), "WARN");
        assert_eq!(normalize_level("panic"), "ERROR");
        assert_eq!(normalize_level(""), "ERROR");
    }

    #[test]
    fn source_is_sanitized() {
        assert_eq!(normalize_source("UI"), "ui");
        assert_eq!(normalize_source("rust-panic"), "rust-panic");
        assert_eq!(normalize_source("bad source \u{7f}!"), "badsource");
        assert_eq!(normalize_source(""), "app");
        assert_eq!(
            normalize_source("averyveryverylongsource"),
            "averyveryverylon"
        );
    }

    #[test]
    fn message_stays_on_one_line() {
        let one = clean_message("第一行\nerror: 炸了\r\n  结尾");
        assert!(!one.contains('\n'), "日志条目不允许物理换行：{one}");
        assert!(!one.contains('\r'));
        assert!(one.contains("第一行"));
        assert!(one.contains("error: 炸了"));
        assert!(one.contains("结尾"));
    }

    #[test]
    fn long_message_is_truncated_by_chars() {
        let raw = "汉".repeat(MAX_MESSAGE_CHARS + 10);
        let out = clean_message(&raw);
        assert!(out.ends_with("…(截断)"));
        // 4000 个汉字 + 标记，按字节算早就爆了，这里必须按字符裁
        assert_eq!(
            out.chars().filter(|c| *c == '汉').count(),
            MAX_MESSAGE_CHARS
        );
    }

    #[test]
    fn line_format_is_stable() {
        let line = format_line("2026-11-18T15:40:12Z", "error", "ui", "boom\nstack");
        assert!(line.starts_with("2026-11-18T15:40:12Z [ERROR] [ui] boom"));
        assert_eq!(line.matches('\n').count(), 1, "一条日志只能有一个结尾换行");
        assert!(line.ends_with('\n'));
    }

    #[test]
    fn backup_name_appends_suffix() {
        assert_eq!(
            backup_path(Path::new("/tmp/portio.log")),
            PathBuf::from("/tmp/portio.log.1")
        );
    }

    #[test]
    fn append_and_rotate() {
        let dir = std::env::temp_dir().join(format!("portio-diag-test-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let file = dir.join("portio.log");
        append_line(&file, "a\n").unwrap();
        append_line(&file, "b\n").unwrap();
        let text = std::fs::read_to_string(&file).unwrap();
        assert_eq!(text, "a\nb\n");

        // 手工把文件撑过阈值，再写一条应当触发轮转：新文件只剩新行，旧内容进 .1
        let mut big = String::new();
        while (big.len() as u64) < MAX_FILE_BYTES {
            big.push_str("x\n");
        }
        std::fs::write(&file, &big).unwrap();
        append_line(&file, "after-rotate\n").unwrap();
        assert_eq!(std::fs::read_to_string(&file).unwrap(), "after-rotate\n");
        let bak = backup_path(&file);
        assert!(bak.exists(), "轮转后的备份应当存在");
        assert!(std::fs::metadata(&bak).unwrap().len() >= MAX_FILE_BYTES);
        let _ = std::fs::remove_dir_all(&dir);
    }

    /// 别的线程在写日志时，这一条不许被丢掉。
    ///
    /// 以前用一个进程级的 `AtomicBool` 挡重入：只要有人在写就把后来的整条扔掉，
    /// 于是"前端一次抛一串错误"或"一个任务正在报错、另一个任务刚好崩了"的时候，
    /// 后面的行（包括崩溃那一条）是静默消失的。
    #[test]
    fn concurrent_writers_never_lose_a_line() {
        const THREADS: usize = 8;
        const PER_THREAD: usize = 120;

        let dir = std::env::temp_dir().join(format!("portio-diag-conc-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let file = dir.join("portio.log");

        let mut handles = Vec::new();
        for t in 0..THREADS {
            let file = file.clone();
            handles.push(std::thread::spawn(move || {
                for i in 0..PER_THREAD {
                    write_entry_to(&file, "error", "ui", &format!("t{t}-{i}"));
                }
            }));
        }
        for h in handles {
            h.join().unwrap();
        }

        let raw = std::fs::read_to_string(&file).unwrap();
        let lines: Vec<&str> = raw.lines().collect();
        assert_eq!(
            lines.len(),
            THREADS * PER_THREAD,
            "并发写日志丢了行：只落下来 {} / {}",
            lines.len(),
            THREADS * PER_THREAD
        );

        // 每一条都必须完整地落在自己那一行里（不许两条日志的字插在一起）
        let mut seen: Vec<String> = Vec::new();
        for line in &lines {
            assert!(
                line.contains(" [ERROR] [ui] "),
                "行格式坏了（时间戳 / 级别 / 来源没有各自归位）：{line}"
            );
            assert_eq!(
                line.matches("[ERROR]").count(),
                1,
                "一行里塞了不止一条日志：{line}"
            );
            let msg = line.rsplit(' ').next().unwrap();
            seen.push(msg.to_string());
        }
        seen.sort();
        seen.dedup();
        assert_eq!(
            seen.len(),
            THREADS * PER_THREAD,
            "出现了重复或残缺的日志内容"
        );
        for t in 0..THREADS {
            for i in 0..PER_THREAD {
                let want = format!("t{t}-{i}");
                assert!(seen.contains(&want), "丢了这一条：{want}");
            }
        }

        let _ = std::fs::remove_dir_all(&dir);
    }

    /// 同一线程里重入（写日志自己 panic → 钩子再写一遍）必须直接放过，不能递归、也不能把闸卡死。
    #[test]
    fn reentry_on_the_same_thread_is_skipped_and_the_gate_resets() {
        let dir = std::env::temp_dir().join(format!("portio-diag-reent-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let file = dir.join("portio.log");

        // 手工把"这个线程正在写"点亮，模拟重入现场
        INSIDE_WRITE.with(|f| f.set(true));
        write_entry_to(&file, "error", "rust-panic", "递归进来的那条不该落盘");
        assert!(!file.exists(), "重入时不应该再写一条");

        // 闸放开之后必须立刻恢复，否则后面所有日志都会静默消失
        INSIDE_WRITE.with(|f| f.set(false));
        write_entry_to(&file, "info", "app", "闸放开之后的这一条");
        let raw = std::fs::read_to_string(&file).unwrap();
        assert!(raw.contains("闸放开之后的这一条"), "闸没复位：{raw}");

        let _ = std::fs::remove_dir_all(&dir);
    }

    /// 文件里混进坏字节时，前面完好的行必须照样拿得到。
    ///
    /// 旧写法 `read_to_string` 读整份文件，遇到一个非法 UTF-8 字节就整段返回空——
    /// 于是"日志坏了"这件事本身把证据也一起吞掉了。
    #[test]
    fn a_damaged_log_still_yields_the_intact_lines() {
        let dir = std::env::temp_dir().join(format!("portio-diag-damaged-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let file = dir.join("portio.log");

        let mut bytes: Vec<u8> = Vec::new();
        for i in 0..5 {
            bytes.extend_from_slice(
                format!("2026-11-19T10:00:0{i}Z [ERROR] [ui] 第{i}条\n").as_bytes(),
            );
        }
        // 半截写入 + 一坨非 UTF-8（0xFF / 孤立的续字节 / NUL）
        bytes.extend_from_slice(b"2026-11-19T10:00:06Z [ERROR] [ui] \xff\xfe\x00\x80\x81 tail\r\n");
        bytes.extend_from_slice("2026-11-19T10:00:07Z [INFO] [app] 最后一条".as_bytes());
        std::fs::write(&file, &bytes).unwrap();

        let text = read_tail_file(&file, 200);
        assert!(
            text.contains("[ERROR] [ui] 第3条"),
            "坏字节前面完好的行没拿到：{text:?}"
        );
        assert!(
            text.contains("[ERROR] [ui] 第0条"),
            "最前面那一条也该在（没超出 want 就别裁）：{text:?}"
        );
        assert!(
            text.contains("[INFO] [app] 最后一条"),
            "坏字节后面正常的行没拿到：{text:?}"
        );
        assert!(
            text.contains('\u{FFFD}'),
            "坏字节应该就地变成替换字符，而不是把整行吞掉：{text:?}"
        );
        assert!(
            !text.contains('\r'),
            "CRLF 里的 \\r 不该留在输出里：{text:?}"
        );
        assert_eq!(text.lines().count(), 7, "行数不对：{text:?}");

        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn tail_of_keeps_only_the_last_lines_and_handles_edges() {
        let raw = b"a\nb\nc\nd\n";
        assert_eq!(tail_of(raw, 2), "c\nd");
        assert_eq!(tail_of(raw, 99), "a\nb\nc\nd");
        assert_eq!(tail_of(raw, 1), "d");
        assert_eq!(tail_of(b"", 5), "");
        assert_eq!(tail_of(b"\n\n\n", 3), "");
        assert_eq!(tail_of(b"only-one-line", 3), "only-one-line");
        assert_eq!(tail_of(b"a\r\nb\r\n", 1), "b");
    }

    #[test]
    fn a_missing_log_reads_as_empty() {
        let dir = std::env::temp_dir().join(format!("portio-diag-missing-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let file = dir.join("portio.log");
        assert_eq!(read_tail_file(&file, 40), "");
        let _ = std::fs::remove_dir_all(&dir);
    }

    /// 资源管理器要的开关是 `/select,"<路径>"`：引号只包路径，`/select,` 留在外面。
    ///
    /// 旧写法把 `/select,<路径>` 当一个普通参数交给 `Command::arg`，路径一带空格
    /// （`C:\Users\Tyler Zhang\…` 就是这种机器）Rust 就把整段括进引号，开关名被吃成
    /// `/select,C:\Users\Tyler`，于是这个按钮在含空格的用户名下一直是哑的。
    #[cfg(target_os = "windows")]
    #[test]
    fn select_arg_keeps_the_switch_outside_the_quotes() {
        let spaced = Path::new(r"C:\Users\Tyler Zhang\AppData\Local\portio\logs\portio.log");
        assert_eq!(
            select_arg(spaced),
            r#"/select,"C:\Users\Tyler Zhang\AppData\Local\portio\logs\portio.log""#
        );
        // 中文目录名同样只在引号里面
        assert_eq!(
            select_arg(Path::new(r"D:\日志 目录\portio.log")),
            "/select,\"D:\\日志 目录\\portio.log\""
        );

        // 旧的调用形态：整个参数被括起来，引号落在 /select 前面
        let old = format!(
            "{:?}",
            std::process::Command::new("explorer.exe").arg(format!("/select,{}", spaced.display()))
        );
        assert!(
            old.contains("\"/select,"),
            "旧写法应当把 /select, 一起括进引号（这才是那个 Bug）：{old}"
        );

        // 新形态：/select, 在引号外面（走生产代码那条构造）
        let new = format!("{:?}", reveal_command(spaced));
        assert!(
            new.contains("/select,\""),
            "新写法应当让 /select, 留在引号外：{new}"
        );
        assert!(
            !new.contains("\"/select,"),
            "新写法不该把 /select, 括进引号：{new}"
        );
    }

    /// 轮转把整份内容搬去 `.1` 的那一瞬间，当前文件不存在；再往后一点，当前文件是个空文件。
    /// 这两种时候「看日志」都得能看到 `.1` 里的东西——出事的时候正好就是这时候。
    #[test]
    fn an_emptied_or_missing_log_falls_back_to_the_backup() {
        let dir = std::env::temp_dir().join(format!("portio-diag-{}-fallback", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let file = dir.join("portio.log");
        let bak = backup_path(&file);

        // ① 刚轮转：当前文件已被改走，只剩 `.1`
        std::fs::write(&bak, "旧的一行\n旧的最后一行\n").unwrap();
        let got = read_tail_file(&file, 5);
        assert_eq!(
            got, "旧的一行\n旧的最后一行",
            "当前文件不存在时该读 .1：{got:?}"
        );

        // ② 快照里当前文件也可能是个 0 字节的空文件
        std::fs::write(&file, b"").unwrap();
        let got = read_tail_file(&file, 5);
        assert_eq!(
            got, "旧的一行\n旧的最后一行",
            "当前文件为空时该读 .1：{got:?}"
        );

        // ③ 当前文件一旦有了新内容，就只读它，不掺旧内容
        std::fs::write(&file, "新的一条\n").unwrap();
        assert_eq!(read_tail_file(&file, 5), "新的一条");
        assert!(
            !read_tail_file(&file, 5).contains("旧的"),
            "当前文件有内容时不该把 .1 混进来"
        );

        // ④ 两份都没有 → 空串（不弹错）
        let _ = std::fs::remove_file(&file);
        let _ = std::fs::remove_file(&bak);
        assert_eq!(read_tail_file(&file, 5), "");

        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn crc32_matches_reference() {
        // CRC-32 的标准校验值：CRC32("123456789") = 0xCBF43926
        assert_eq!(crc32(b"123456789"), 0xCBF4_3926);
        assert_eq!(crc32(b""), 0);
    }

    #[test]
    fn dos_stamp_is_1980_based() {
        // 2026-12-25T21:00:00Z → 日期 46 年 + 12 月 + 25 日，时间 21:00:00
        let secs = 1_798_232_400;
        assert_eq!(iso8601_utc(secs), "2026-12-25T21:00:00Z");
        let (time, date) = dos_stamp(secs);
        assert_eq!(date, (46 << 9) | (12 << 5) | 25);
        assert_eq!(time, 21 << 11);
    }

    /// 只认自己写的 store 条目：按中央目录读回名字与字节，并逐条核 CRC。
    fn read_store(bytes: &[u8]) -> Vec<(String, Vec<u8>)> {
        let eocd = bytes.len() - 22;
        assert_eq!(&bytes[eocd..eocd + 4], b"PK\x05\x06", "目录结束记录签名");
        assert_eq!(u16::from_le_bytes([bytes[eocd + 4], bytes[eocd + 5]]), 0);
        let count = u16::from_le_bytes([bytes[eocd + 10], bytes[eocd + 11]]) as usize;
        let mut off = u32::from_le_bytes([
            bytes[eocd + 16],
            bytes[eocd + 17],
            bytes[eocd + 18],
            bytes[eocd + 19],
        ]) as usize;
        let mut out = Vec::new();
        for _ in 0..count {
            assert_eq!(&bytes[off..off + 4], b"PK\x01\x02", "中央目录条目签名");
            let crc = u32::from_le_bytes([
                bytes[off + 16],
                bytes[off + 17],
                bytes[off + 18],
                bytes[off + 19],
            ]);
            let size = u32::from_le_bytes([
                bytes[off + 24],
                bytes[off + 25],
                bytes[off + 26],
                bytes[off + 27],
            ]) as usize;
            let nlen = u16::from_le_bytes([bytes[off + 28], bytes[off + 29]]) as usize;
            let lho = u32::from_le_bytes([
                bytes[off + 42],
                bytes[off + 43],
                bytes[off + 44],
                bytes[off + 45],
            ]) as usize;
            let name = String::from_utf8(bytes[off + 46..off + 46 + nlen].to_vec()).unwrap();
            assert_eq!(&bytes[lho..lho + 4], b"PK\x03\x04", "本地文件头签名");
            let n2 = u16::from_le_bytes([bytes[lho + 26], bytes[lho + 27]]) as usize;
            assert_eq!(n2, nlen, "两份头里的文件名长度必须一致");
            let data_off = lho + 30 + n2;
            let data = bytes[data_off..data_off + size].to_vec();
            assert_eq!(crc32(&data), crc, "CRC 对不上：{name}");
            out.push((name, data));
            off += 46 + nlen;
        }
        out
    }

    #[test]
    fn zip_roundtrip_keeps_names_and_bytes() {
        let items = vec![
            ZipItem {
                name: "portio.log".into(),
                data: b"2026-12-25T00:00:00Z [INFO] [app] hi\n".to_vec(),
            },
            ZipItem {
                name: "diag.txt".into(),
                data: "中文也要能原样读回".as_bytes().to_vec(),
            },
            ZipItem {
                name: "empty.txt".into(),
                data: Vec::new(),
            },
        ];
        let zip = zip_store(&items, 1_798_232_400);
        let back = read_store(&zip);
        assert_eq!(back.len(), 3);
        assert_eq!(back[0].0, "portio.log");
        assert_eq!(back[0].1, items[0].data);
        assert_eq!(back[1].1, items[1].data);
        assert!(back[2].1.is_empty(), "空条目也要在包里（CRC 为 0）");
    }

    fn report_fixture(tag: &str) -> (PathBuf, PathBuf) {
        let dir = std::env::temp_dir().join(format!("portio-report-{tag}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        (dir.clone(), dir.join("portio.log"))
    }

    #[test]
    fn diag_report_states_version_and_only_errors() {
        let (dir, log) = report_fixture("basic");
        std::fs::write(&log, vec![b'x'; 1234]).unwrap();
        let tail = "2026-12-25T00:00:01Z [INFO] [app] 起得来\n\
2026-12-25T00:00:02Z [ERROR] [ssh] 连接被拒\n\
2026-12-25T00:00:03Z [WARN] [ui] 慢";
        let report = diag_report(
            "1.5.1-Alpha1",
            Path::new("C:/Portio/portio-app.exe"),
            &log,
            1_798_232_400,
            tail,
        );
        assert!(report.contains("版本：1.5.1-Alpha1"));
        assert!(report.contains("导出时刻：2026-12-25T21:00:00Z"));
        assert!(report.contains("日志大小：1234 B"), "{report}");
        assert!(report.contains("上一份日志：无"));
        assert!(report.contains("[ERROR] [ssh] 连接被拒"));
        assert!(
            !report.contains("[WARN] [ui] 慢"),
            "摘要只列 ERROR 级，别把别的混进来：{report}"
        );
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn diag_report_says_when_nothing_failed() {
        let (dir, log) = report_fixture("clean");
        std::fs::write(&log, "2026-12-25T00:00:01Z [INFO] [app] 一切正常\n").unwrap();
        let report = diag_report(
            "v",
            Path::new("x"),
            &log,
            0,
            "2026-12-25T00:00:01Z [INFO] [app] 一切正常",
        );
        assert!(report.contains("没有 ERROR 级条目"), "{report}");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn diag_report_caps_error_lines_at_the_tail() {
        let (dir, log) = report_fixture("cap");
        std::fs::write(&log, "").unwrap();
        let tail: String = (0..30)
            .map(|i| format!("2026-12-25T00:00:{i:02}Z [ERROR] [app] e{i}\n"))
            .collect();
        let report = diag_report("v", Path::new("x"), &log, 0, &tail);
        assert_eq!(
            report.matches("[ERROR] [app]").count(),
            DIAG_ERROR_LINES,
            "只留最后 {DIAG_ERROR_LINES} 条"
        );
        assert!(report.contains("[ERROR] [app] e29"), "留的是最近的那批");
        assert!(
            !report.contains("[ERROR] [app] e9\n"),
            "最旧的几条不该进摘要"
        );
        let _ = std::fs::remove_dir_all(&dir);
    }
}
