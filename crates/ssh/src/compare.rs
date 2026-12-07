//! 目录比较：把左右两个目录的同级条目摆在一起，逐条判「一样 / 哪边新 / 只有一边有」。
//!
//! 口径照 WinSCP 的「比较目录」：默认**不递归**，先比大小再比修改时间，时间差 2 秒以内算一样
//! （有些文件系统 / FAT / 归档解压会把秒级时间抹平，卡死等值必然误报）。
//! WinSCP 还给三种可选口径：只比大小、只比时间、两者都比；这里同样支持。
//!
//! 纯函数、不碰 IO：本地与远端各自把同级条目读成 `Side` 再交给 `compare`，
//! 这样判据能在单测里钉边界，不用起服务器。

/// 时间容差（秒）：两边时间差在这之内算「一样」。
pub const MTIME_SLACK: i64 = 2;

/// 比较口径。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum By {
    /// 大小 + 时间（默认）
    SizeTime,
    /// 只比大小
    Size,
    /// 只比时间
    Time,
}

impl By {
    /// 认 `size-time` / `size` / `time`，其余（含空串、老前端不传）回落默认。
    pub fn parse(raw: &str) -> By {
        match raw.trim().to_ascii_lowercase().as_str() {
            "size" => By::Size,
            "time" => By::Time,
            _ => By::SizeTime,
        }
    }

    pub fn as_str(self) -> &'static str {
        match self {
            By::SizeTime => "size-time",
            By::Size => "size",
            By::Time => "time",
        }
    }
}

/// 一侧的一个条目。
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Side {
    pub name: String,
    pub is_dir: bool,
    pub size: u64,
    /// 修改时间（秒）；0 表示这一侧没给
    pub modified: i64,
}

/// 一条比较结果。缺的那一侧是 `None`。
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Row {
    pub name: String,
    pub is_dir: bool,
    pub local_size: Option<u64>,
    pub local_modified: Option<i64>,
    pub remote_size: Option<u64>,
    pub remote_modified: Option<i64>,
    pub status: &'static str,
}

/// 汇总。`same` 与 `dirs` 分开数：目录没比内容，只说两边都有同名目录。
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Totals {
    pub total: u64,
    pub same: u64,
    pub local_only: u64,
    pub remote_only: u64,
    pub local_newer: u64,
    pub remote_newer: u64,
    pub size_differ: u64,
    pub type_mismatch: u64,
    pub dirs: u64,
}

/// 一次比较的完整结果。
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Plan {
    pub rows: Vec<Row>,
    pub totals: Totals,
}

/// 只保留「不一样」的行：同名的两边都有且一样、以及两边都有的目录，都不算差异。
pub fn is_different(row: &Row) -> bool {
    !matches!(row.status, "same" | "dir")
}

/// 比一遍。`only_diff` 为真时只返回差异行（汇总照旧按全量算）。
pub fn compare(local: Vec<Side>, remote: Vec<Side>, by: By, only_diff: bool) -> Plan {
    let mut rows: Vec<Row> = Vec::new();

    for l in &local {
        match remote.iter().find(|r| r.name == l.name) {
            None => rows.push(Row {
                name: l.name.clone(),
                is_dir: l.is_dir,
                local_size: Some(l.size),
                local_modified: Some(l.modified),
                remote_size: None,
                remote_modified: None,
                status: "local-only",
            }),
            Some(r) => rows.push(both_row(l, r, by)),
        }
    }
    for r in &remote {
        if local.iter().any(|l| l.name == r.name) {
            continue;
        }
        rows.push(Row {
            name: r.name.clone(),
            is_dir: r.is_dir,
            local_size: None,
            local_modified: None,
            remote_size: Some(r.size),
            remote_modified: Some(r.modified),
            status: "remote-only",
        });
    }

    // 目录在前、同类型按小写名字排；和远端列表同一套习惯。
    rows.sort_by(|a, b| {
        b.is_dir
            .cmp(&a.is_dir)
            .then_with(|| a.name.to_lowercase().cmp(&b.name.to_lowercase()))
    });

    let mut totals = Totals {
        total: rows.len() as u64,
        ..Totals::default()
    };
    for row in &rows {
        match row.status {
            "same" => totals.same += 1,
            "local-only" => totals.local_only += 1,
            "remote-only" => totals.remote_only += 1,
            "local-newer" => totals.local_newer += 1,
            "remote-newer" => totals.remote_newer += 1,
            "size-differ" => totals.size_differ += 1,
            "type-mismatch" => totals.type_mismatch += 1,
            "dir" => totals.dirs += 1,
            _ => {}
        }
    }

    if only_diff {
        rows.retain(is_different);
    }
    Plan { rows, totals }
}

fn both_row(l: &Side, r: &Side, by: By) -> Row {
    let status = if l.is_dir && r.is_dir {
        "dir"
    } else if l.is_dir != r.is_dir {
        "type-mismatch"
    } else {
        match by {
            By::Size => {
                if l.size == r.size {
                    "same"
                } else {
                    "size-differ"
                }
            }
            By::Time => {
                if (l.modified - r.modified).abs() <= MTIME_SLACK {
                    "same"
                } else if l.modified > r.modified {
                    "local-newer"
                } else {
                    "remote-newer"
                }
            }
            By::SizeTime => {
                if l.size == r.size && (l.modified - r.modified).abs() <= MTIME_SLACK {
                    "same"
                } else if (l.modified - r.modified).abs() <= MTIME_SLACK {
                    // 时间一样、大小不同：能确定不一样，但说不清哪边新——
                    // 这种情况下 WinSCP 也只标「不同」，不编方向。
                    "size-differ"
                } else if l.modified > r.modified {
                    "local-newer"
                } else {
                    "remote-newer"
                }
            }
        }
    };
    Row {
        name: l.name.clone(),
        is_dir: l.is_dir,
        local_size: Some(l.size),
        local_modified: Some(l.modified),
        remote_size: Some(r.size),
        remote_modified: Some(r.modified),
        status,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn f(name: &str, size: u64, modified: i64) -> Side {
        Side {
            name: name.into(),
            is_dir: false,
            size,
            modified,
        }
    }

    fn d(name: &str) -> Side {
        Side {
            name: name.into(),
            is_dir: true,
            size: 0,
            modified: 0,
        }
    }

    fn status_of(plan: &Plan, name: &str) -> String {
        plan.rows
            .iter()
            .find(|r| r.name == name)
            .map(|r| r.status.to_string())
            .unwrap_or_else(|| "<缺行>".into())
    }

    #[test]
    fn identical_files_are_same_within_slack() {
        let plan = compare(
            vec![f("a.txt", 10, 1000), f("b.txt", 10, 1000)],
            vec![f("a.txt", 10, 1000), f("b.txt", 10, 1002)],
            By::SizeTime,
            false,
        );
        assert_eq!(status_of(&plan, "a.txt"), "same");
        assert_eq!(status_of(&plan, "b.txt"), "same");
        assert_eq!(plan.totals.same, 2);
    }

    #[test]
    fn slack_boundary_is_inclusive() {
        let plan = compare(
            vec![f("x", 1, 100)],
            vec![f("x", 1, 102)],
            By::SizeTime,
            false,
        );
        assert_eq!(status_of(&plan, "x"), "same");
        let plan = compare(
            vec![f("x", 1, 100)],
            vec![f("x", 1, 103)],
            By::SizeTime,
            false,
        );
        assert_eq!(status_of(&plan, "x"), "remote-newer");
    }

    #[test]
    fn newer_side_is_reported_by_time() {
        let plan = compare(
            vec![f("n", 5, 2000)],
            vec![f("n", 6, 1000)],
            By::SizeTime,
            false,
        );
        assert_eq!(status_of(&plan, "n"), "local-newer");
        let plan = compare(
            vec![f("n", 6, 1000)],
            vec![f("n", 5, 2000)],
            By::SizeTime,
            false,
        );
        assert_eq!(status_of(&plan, "n"), "remote-newer");
    }

    #[test]
    fn same_time_different_size_has_no_direction() {
        let plan = compare(
            vec![f("s", 10, 500)],
            vec![f("s", 20, 501)],
            By::SizeTime,
            false,
        );
        assert_eq!(status_of(&plan, "s"), "size-differ");
        assert_eq!(plan.totals.size_differ, 1);
    }

    #[test]
    fn size_only_and_time_only_modes() {
        let plan = compare(
            vec![f("s", 10, 900)],
            vec![f("s", 10, 100)],
            By::Size,
            false,
        );
        assert_eq!(status_of(&plan, "s"), "same");
        let plan = compare(
            vec![f("t", 10, 900)],
            vec![f("t", 99, 100)],
            By::Time,
            false,
        );
        assert_eq!(status_of(&plan, "t"), "local-newer");
    }

    #[test]
    fn only_one_side_and_type_mismatch() {
        let plan = compare(
            vec![f("l", 1, 1), d("shared"), d("dup")],
            vec![f("r", 1, 1), d("shared"), f("dup", 1, 1)],
            By::SizeTime,
            false,
        );
        assert_eq!(status_of(&plan, "l"), "local-only");
        assert_eq!(status_of(&plan, "r"), "remote-only");
        assert_eq!(status_of(&plan, "shared"), "dir");
        assert_eq!(status_of(&plan, "dup"), "type-mismatch");
        assert_eq!(plan.totals.local_only, 1);
        assert_eq!(plan.totals.remote_only, 1);
        assert_eq!(plan.totals.dirs, 1);
        assert_eq!(plan.totals.type_mismatch, 1);
        assert_eq!(plan.totals.total, 4);
    }

    #[test]
    fn only_diff_keeps_totals_intact() {
        let plan = compare(
            vec![f("same", 1, 1), f("new", 2, 100), d("d")],
            vec![f("same", 1, 1), d("d")],
            By::SizeTime,
            true,
        );
        assert_eq!(plan.rows.len(), 1);
        assert_eq!(plan.rows[0].name, "new");
        assert_eq!(plan.totals.total, 3);
        assert_eq!(plan.totals.same, 1);
        assert_eq!(plan.totals.dirs, 1);
        assert_eq!(plan.totals.local_only, 1);
    }

    #[test]
    fn dirs_sort_before_files_and_mode_parses() {
        let plan = compare(
            vec![f("z.txt", 1, 1), d("adir")],
            vec![],
            By::parse(""),
            false,
        );
        assert_eq!(plan.rows[0].name, "adir");
        assert_eq!(plan.rows[1].name, "z.txt");
        assert_eq!(By::parse("SIZE").as_str(), "size");
        assert_eq!(By::parse("time").as_str(), "time");
        assert_eq!(By::parse("bogus").as_str(), "size-time");
    }
}
