//! 断点续传的纯逻辑：临时文件名怎么起、从哪个字节接着传。
//!
//! 这些判断不需要连服务器，所以单独抽出来做单元测试——传输主流程只负责按结论去 seek。

use std::path::{Path, PathBuf};

/// 半截文件的临时名：在原名后面接 `.portio-part`。
///
/// 不用 `with_extension`：`a.tar.gz` 会被改成 `a.tar.portio-part`，扩展名丢了，
/// 用户看到临时文件也认不出是哪个。
pub fn part_path(local: &Path) -> PathBuf {
    let name = local
        .file_name()
        .map(|n| n.to_string_lossy().to_string())
        .unwrap_or_else(|| "download".to_string());
    let dir = local.parent().unwrap_or(Path::new("."));
    dir.join(format!("{name}.portio-part"))
}

/// 远端半截文件名：`/home/u/备份.tar.gz` → `/home/u/备份.tar.gz.portio-part`。
///
/// 远端路径是 posix 的，直接拼字符串就好，不要走 `PathBuf`——Windows 上会把 `/` 折成 `\`。
pub fn remote_part_path(remote: &str) -> String {
    format!("{remote}.portio-part")
}

/// 续传策略。三档口径对齐 WinSCP 的 Resume support（Off / Auto / On）：
/// - `Off`：从不接着传，已有半截文件当场丢掉，整份重来；
/// - `Auto`：半截文件够大才续（默认 100 KB，和 WinSCP 的默认阈值一致），
///   太小的半截续下去也只省几 KB，还要多做一次远端 seek，不如从头写；
/// - `Always`：不看大小，只要半截比目标小就接着传。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ResumeMode {
    Off,
    Auto,
    Always,
}

/// 最小续传大小的出厂值：100 KB。WinSCP 的「Minimal file size to resume」默认就是它，
/// 没动过设置的用户，Portio 的续传行为应该和 WinSCP 对得上。
pub const DEFAULT_MIN_BYTES: u64 = 100 * 1024;

/// 一套完整的续传设置：档位 + 阈值。传一次文件带一份，跟随传输走，不依赖全局状态。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Resume {
    pub mode: ResumeMode,
    /// 「自动」档下，半截文件至少这么大才续。
    pub min_bytes: u64,
}

impl Default for Resume {
    fn default() -> Self {
        Self {
            mode: ResumeMode::Auto,
            min_bytes: DEFAULT_MIN_BYTES,
        }
    }
}

/// 这次传输该怎么起手。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct ResumePlan {
    /// 从第几个字节开始写，0 就是从头来。
    pub offset: u64,
    /// 盘上（或远端）那份半截文件还有没有用；false 表示留着接着追加，true 表示先删掉。
    pub discard_part: bool,
}

impl ResumeMode {
    /// 前端传的是小写档位串；拼错、老版本没传，一律按「自动」——不续不会坏文件，只会多传一遍。
    pub fn parse(raw: &str) -> Self {
        match raw.trim().to_ascii_lowercase().as_str() {
            "off" => ResumeMode::Off,
            "always" | "on" => ResumeMode::Always,
            _ => ResumeMode::Auto,
        }
    }

    pub fn as_str(self) -> &'static str {
        match self {
            ResumeMode::Off => "off",
            ResumeMode::Auto => "auto",
            ResumeMode::Always => "always",
        }
    }
}

impl Resume {
    /// 最小续传大小的 KB 口径。界面按 KB 填，这里换算成字节；负数般的大数按 0 兜住。
    pub fn with_min_kb(mode: ResumeMode, min_kb: u64) -> Self {
        Self {
            mode,
            min_bytes: min_kb.saturating_mul(1024),
        }
    }

    pub fn plan(&self, part_len: u64, total: u64) -> ResumePlan {
        // 先过尺寸关：没有半截、目标大小未知、半截已经不比目标小，都不能续。
        // 最后一种说明上次其实传完了没改名，或目标变小了，续下去就是回环脏数据。
        let reusable = part_len > 0 && total > 0 && part_len < total;
        if !reusable {
            return ResumePlan {
                offset: 0,
                discard_part: part_len > 0,
            };
        }
        let ok = match self.mode {
            ResumeMode::Off => false,
            ResumeMode::Always => true,
            ResumeMode::Auto => part_len >= self.min_bytes,
        };
        if ok {
            ResumePlan {
                offset: part_len,
                discard_part: false,
            }
        } else {
            ResumePlan {
                offset: 0,
                discard_part: true,
            }
        }
    }
}

/// 只看尺寸的原始判断：半截比目标小就返回半截长度，否则 0。
/// `Resume::plan` 在它上面加了档位与阈值；老调用点不需要策略时仍可用这条。
///
/// 只有一种情况能续：临时文件比远端小。临时文件已经和远端一样大（甚至更大），
/// 说明上次其实传完了但没改名，或者远端文件变小了——两种情况都不能续，续下去就是回环脏数据。
pub fn resume_offset(part_len: u64, remote_size: u64) -> u64 {
    Resume {
        mode: ResumeMode::Always,
        min_bytes: 0,
    }
    .plan(part_len, remote_size)
    .offset
}

#[cfg(test)]
mod tests {
    use super::*;

    /// 「自动」档的阈值语义：半截小于最小续传大小就当没有，够大才接。
    #[test]
    fn auto_mode_honours_threshold() {
        let r = Resume::default();
        assert_eq!(r.mode, ResumeMode::Auto);
        assert_eq!(r.min_bytes, 100 * 1024, "出厂阈值必须是 WinSCP 那 100 KB");

        let total = 10 * 1024 * 1024;
        let below = r.plan(60 * 1024, total);
        assert_eq!(below.offset, 0, "60 KB < 100 KB：不续，整份重来");
        assert!(below.discard_part, "不续就该把旧半截丢掉，别让它钓下一次");

        let at = r.plan(100 * 1024, total);
        assert_eq!(at.offset, 100 * 1024, "正好到阈值就该续（边界含等号）");
        assert!(!at.discard_part);

        let above = r.plan(100 * 1024 + 1, total);
        assert_eq!(above.offset, 100 * 1024 + 1);
    }

    #[test]
    fn off_mode_never_resumes_and_always_mode_ignores_threshold() {
        let off = Resume::with_min_kb(ResumeMode::Off, 100);
        let p = off.plan(120 * 1024, 10 * 1024 * 1024);
        assert_eq!(p.offset, 0, "关档不管半截多大都不续");
        assert!(p.discard_part);

        let always = Resume::with_min_kb(ResumeMode::Always, 100);
        let p = always.plan(1, 10 * 1024 * 1024);
        assert_eq!(p.offset, 1, "总是档连 1 字节的半截也接");
        assert!(!p.discard_part);
    }

    /// 尺寸不合法时不续，但「半截已存在」这件事要传出去，调用方才知道去清盘。
    #[test]
    fn impossible_sizes_never_resume_but_flag_stale_part() {
        let r = Resume::with_min_kb(ResumeMode::Always, 0);
        for (part, total) in [(0u64, 900u64), (900, 0), (900, 900), (901, 900)] {
            let p = r.plan(part, total);
            assert_eq!(p.offset, 0, "{part}/{total} 不能续");
            assert_eq!(p.discard_part, part > 0, "{part}/{total} 的残留该不该删");
        }
    }

    #[test]
    fn mode_parsing_falls_back_to_auto() {
        assert_eq!(ResumeMode::parse("off"), ResumeMode::Off);
        assert_eq!(ResumeMode::parse(" OFF "), ResumeMode::Off);
        assert_eq!(ResumeMode::parse("on"), ResumeMode::Always);
        assert_eq!(ResumeMode::parse("always"), ResumeMode::Always);
        assert_eq!(ResumeMode::parse("auto"), ResumeMode::Auto);
        assert_eq!(
            ResumeMode::parse(""),
            ResumeMode::Auto,
            "老前端不传就按自动"
        );
        assert_eq!(ResumeMode::parse("瞎写"), ResumeMode::Auto);
        assert_eq!(ResumeMode::parse("off").as_str(), "off");
        // KB 换算与溢出兜底
        assert_eq!(Resume::with_min_kb(ResumeMode::Auto, 100).min_bytes, 102400);
        assert_eq!(Resume::with_min_kb(ResumeMode::Auto, 0).min_bytes, 0);
        assert_eq!(
            Resume::with_min_kb(ResumeMode::Auto, u64::MAX).min_bytes,
            u64::MAX
        );
    }

    #[test]
    fn part_path_keeps_full_name() {
        assert_eq!(
            part_path(Path::new("/tmp/a.tar.gz")),
            PathBuf::from("/tmp/a.tar.gz.portio-part")
        );
        assert_eq!(
            part_path(Path::new("C:\\下载\\报表#2026")),
            PathBuf::from("C:\\下载\\报表#2026.portio-part")
        );
        // 没有父目录时落在当前目录
        assert_eq!(
            part_path(Path::new("x.bin")),
            PathBuf::from("x.bin.portio-part")
        );
    }

    #[test]
    fn resume_only_when_part_is_smaller() {
        assert_eq!(resume_offset(0, 100), 0, "没有半截文件就从头传");
        assert_eq!(resume_offset(40, 100), 40, "半截文件更小就接着传");
        assert_eq!(
            resume_offset(100, 100),
            0,
            "正好传满不能再续，否则会卡在 0 字节"
        );
        assert_eq!(resume_offset(120, 100), 0, "比远端还大说明远端变小了，重来");
        assert_eq!(resume_offset(40, 0), 0, "远端大小未知时不敢续");
    }

    #[test]
    fn remote_part_stays_posix_and_keeps_name() {
        assert_eq!(
            remote_part_path("/home/deploy/备份.tar.gz"),
            "/home/deploy/备份.tar.gz.portio-part"
        );
        assert_eq!(remote_part_path("报表#2026"), "报表#2026.portio-part");
        // 远端路径里的 `/` 必须原样保留，不能被 Windows 的路径分隔符改写
        assert!(!remote_part_path("/var/log/a b.log").contains('\\'));
    }

    /// 上传方向：跳过源文件已传过的部分，把剩余字节接到半截文件尾部。合起来必须等于源。
    #[test]
    fn skipping_source_head_then_appending_rebuilds_whole_file() {
        use std::io::{Read, Seek, SeekFrom, Write};

        let dir = std::env::temp_dir().join("portio_resume_upload");
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();

        let src: Vec<u8> = (0u32..300).map(|i| (i % 251) as u8).collect();
        let source = dir.join("build.log");
        std::fs::write(&source, &src).unwrap();
        // 远端那半截：只有前 120 字节到了服务器上
        let part = dir.join("build.log.portio-part");
        std::fs::write(&part, &src[..120]).unwrap();

        let start = resume_offset(std::fs::metadata(&part).unwrap().len(), src.len() as u64);
        assert_eq!(start, 120);

        let mut input = std::fs::File::open(&source).unwrap();
        input.seek(SeekFrom::Start(start)).unwrap();
        let mut rest = Vec::new();
        input.read_to_end(&mut rest).unwrap();
        let mut out = std::fs::OpenOptions::new()
            .append(true)
            .open(&part)
            .unwrap();
        out.write_all(&rest).unwrap();
        out.flush().unwrap();
        drop(out);

        assert_eq!(std::fs::read(&part).unwrap(), src);
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// 回环验证：把半截文件补完，得到的字节必须和源文件一致。
    #[test]
    fn appending_rest_rebuilds_whole_file() {
        let dir = std::env::temp_dir().join("portio_resume_单元");
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();

        let src: Vec<u8> = (0u32..300).map(|i| (i % 251) as u8).collect();
        let local = dir.join("备份.tar.gz");
        let part = part_path(&local);
        std::fs::write(&part, &src[..120]).unwrap();

        let start = resume_offset(std::fs::metadata(&part).unwrap().len(), src.len() as u64);
        assert_eq!(start, 120);

        use std::io::Write;
        let mut out = std::fs::OpenOptions::new()
            .append(true)
            .open(&part)
            .unwrap();
        out.write_all(&src[120..]).unwrap();
        out.flush().unwrap();
        drop(out);

        std::fs::rename(&part, &local).unwrap();
        assert_eq!(std::fs::read(&local).unwrap(), src);

        std::fs::remove_dir_all(&dir).unwrap();
    }
}
