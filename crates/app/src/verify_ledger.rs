//! 传完核对的台账：一次核对一条，落本机 JSONL，可导出 CSV。
//!
//! 为什么要落盘：核对结论只在队列行上待一会儿——队列清空、窗口关掉、断线重连，
//! 「这个文件当时核过没有、两端摘要是什么」就没了。用户拿这个跟远端对账、跟同事交代，
//! 靠的是能翻出来的记录，不是屏幕上一瞬间的绿字。
//!
//! 为什么是 JSONL：一行一条，追加不重写整文件；某一行写坏了也只坏那一行，
//! 读的时候跳过就行，不会一条坏行把整个台账带走。
//!
//! 和会话日志（`session_log`）分工：那边记终端字节流，这边记传输事实。
//! 两条路互不干扰——没开会话日志的会话，核对照样留痕。

use std::io::Write;
use std::path::Path;

/// 一条核对记录。字段全部落盘，缺哪个都能看出来是缺的。
#[derive(Debug, Clone, Default, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct Record {
    /// 本地时间 `%Y-%m-%d %H:%M:%S`。
    pub ts: String,
    /// `user@host:port`，核对时的那条会话。
    pub who: String,
    /// `upload` 或 `download`。
    pub dir: String,
    pub local: String,
    pub remote: String,
    /// 远端那次算摘要用的工具名；没核成时为空。
    pub alg: String,
    pub local_hex: String,
    pub remote_hex: String,
    /// 三态，和界面一致：`true` 一致、`false` 不一致、`None` 没法核对。
    pub ok: Option<bool>,
    pub note: String,
}

impl Record {
    /// 结论的中文说法。界面副行与 CSV 用同一套词，别各写一份。
    pub fn verdict(&self) -> &'static str {
        match self.ok {
            Some(true) => "一致",
            Some(false) => "不一致",
            None => "未核对",
        }
    }

    /// 方向的中文说法。
    pub fn way(&self) -> &'static str {
        if self.dir.eq_ignore_ascii_case("download") {
            "下载"
        } else {
            "上传"
        }
    }
}

/// 台账文件名。单一文件、只追加；量级是「一个人一天的传输」，不值得按天切。
pub const FILE: &str = "verify.jsonl";

/// 追加一条。目录不存在就建。
pub fn append(dir: &Path, r: &Record) -> Result<(), String> {
    std::fs::create_dir_all(dir).map_err(|e| format!("建核对台账目录失败：{e}"))?;
    let mut line = serde_json::to_string(r).map_err(|e| format!("序列化核对记录失败：{e}"))?;
    line.push('\n');
    let path = dir.join(FILE);
    let mut f = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(&path)
        .map_err(|e| format!("打开核对台账失败：{}：{e}", path.display()))?;
    f.write_all(line.as_bytes())
        .map_err(|e| format!("写核对台账失败：{e}"))
}

/// 读最近 `limit` 条，文件顺序即时间顺序（新的在后）。
///
/// 坏行跳过而不是报错：台账是给人看的历史，一行写坏不该让整本打不开。
pub fn load(dir: &Path, limit: usize) -> Result<Vec<Record>, String> {
    let path = dir.join(FILE);
    if !path.exists() {
        return Ok(Vec::new());
    }
    let body = std::fs::read_to_string(&path).map_err(|e| format!("读核对台账失败：{e}"))?;
    let mut out: Vec<Record> = Vec::new();
    for line in body.lines() {
        if line.trim().is_empty() {
            continue;
        }
        if let Ok(r) = serde_json::from_str::<Record>(line) {
            out.push(r);
        }
    }
    if limit > 0 && out.len() > limit {
        out.drain(..out.len() - limit);
    }
    Ok(out)
}

/// 表头。列顺序改了要同步 `csv_row`，e2e 会核表头。
pub const CSV_HEAD: &str = "时间,会话,方向,本机路径,远端路径,算法,结论,本机摘要,远端摘要,备注";

/// 一个格子：有逗号、引号、换行就整体加引号，内部引号翻倍（RFC 4180）。
fn cell(s: &str) -> String {
    if s.contains(',') || s.contains('"') || s.contains('\n') || s.contains('\r') {
        format!("\"{}\"", s.replace('"', "\"\""))
    } else {
        s.to_string()
    }
}

fn csv_row(r: &Record) -> String {
    [
        r.ts.as_str(),
        r.who.as_str(),
        r.way(),
        r.local.as_str(),
        r.remote.as_str(),
        r.alg.as_str(),
        r.verdict(),
        r.local_hex.as_str(),
        r.remote_hex.as_str(),
        r.note.as_str(),
    ]
    .iter()
    .map(|s| cell(s))
    .collect::<Vec<_>>()
    .join(",")
}

/// 整本导出成 CSV 文本（含表头，`\r\n` 行尾，Excel 打开不乱行）。
pub fn to_csv(records: &[Record]) -> String {
    let mut s = String::from(CSV_HEAD);
    s.push_str("\r\n");
    for r in records {
        s.push_str(&csv_row(r));
        s.push_str("\r\n");
    }
    s
}

#[cfg(test)]
mod tests {
    use super::*;

    fn tmp(tag: &str) -> std::path::PathBuf {
        let d = std::env::temp_dir().join(format!("portio_vfy_台账_{tag}"));
        let _ = std::fs::remove_dir_all(&d);
        d
    }

    fn rec(ok: Option<bool>, ts: &str) -> Record {
        Record {
            ts: ts.into(),
            who: "root@10.0.8.12:22".into(),
            dir: "upload".into(),
            local: "C:\\tmp\\a.bin".into(),
            remote: "/rem/a.bin".into(),
            alg: "sha256sum".into(),
            local_hex: "aa".repeat(32),
            remote_hex: "aa".repeat(32),
            ok,
            note: String::new(),
        }
    }

    #[test]
    fn append_then_load_roundtrip() {
        let d = tmp("round");
        append(&d, &rec(Some(true), "2026-12-19 10:00:00")).unwrap();
        append(&d, &rec(Some(false), "2026-12-19 10:01:00")).unwrap();
        let got = load(&d, 0).unwrap();
        assert_eq!(got.len(), 2);
        assert_eq!(got[1].ok, Some(false));
        assert_eq!(got[0].verdict(), "一致");
        assert_eq!(got[1].verdict(), "不一致");
        std::fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn limit_keeps_newest() {
        let d = tmp("limit");
        for i in 0..5 {
            append(&d, &rec(Some(true), &format!("2026-12-19 10:0{i}:00"))).unwrap();
        }
        let got = load(&d, 2).unwrap();
        assert_eq!(got.len(), 2);
        assert_eq!(got[1].ts, "2026-12-19 10:04:00");
        std::fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn broken_line_is_skipped_not_fatal() {
        let d = tmp("bad");
        append(&d, &rec(Some(true), "2026-12-19 10:00:00")).unwrap();
        let path = d.join(FILE);
        let mut f = std::fs::OpenOptions::new()
            .append(true)
            .open(&path)
            .unwrap();
        f.write_all(b"{ this is not json\n").unwrap();
        drop(f);
        append(&d, &rec(None, "2026-12-19 10:02:00")).unwrap();
        let got = load(&d, 0).unwrap();
        assert_eq!(got.len(), 2, "坏行只该少一条，不该少两条");
        assert_eq!(got[1].ok, None);
        std::fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn missing_file_is_empty_not_error() {
        let d = tmp("missing");
        assert!(load(&d, 10).unwrap().is_empty());
    }

    #[test]
    fn csv_quotes_cells_that_need_it() {
        let mut r = rec(Some(false), "2026-12-19 10:00:00");
        r.local = "C:\\我的 文件\\a,b.bin".into();
        r.note = "远端说 \"没有\"".into();
        let text = to_csv(&[r]);
        let mut lines = text.split("\r\n");
        assert_eq!(lines.next().unwrap(), CSV_HEAD);
        let row = lines.next().unwrap();
        assert!(row.starts_with("2026-12-19 10:00:00,root@10.0.8.12:22,上传,"));
        assert!(row.contains("\"C:\\我的 文件\\a,b.bin\""), "row={row}");
        assert!(row.contains("\"远端说 \"\"没有\"\"\""), "row={row}");
        assert!(row.contains(",不一致,"), "row={row}");
    }
}
