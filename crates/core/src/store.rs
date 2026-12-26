//! 会话清单：把"怎么连"记下来，换标签、重启、换机器都能复用。
//!
//! 红线：这里只管数据规则（去重、排序、上限、校验），不管文件落在哪儿、也不管 UI 怎么画。
//! 真正的读写交给外壳层，JSON 的解析规则也只有一套——前端和后端不会各写一份。

use crate::CoreError;
use serde::{Deserialize, Serialize};

/// 会话清单最多记这么多条，再多就把最久没用的挤出去。
pub const MAX_RECORDS: usize = 40;

fn default_port() -> u16 {
    22
}

fn default_auth() -> String {
    "password".to_string()
}

/// 跳板机（只在"经过它去连目标机"时有）。**同样不存口令**：
/// 勾了记住口令，口令进凭据库（键前缀 `jump|`），清单里只留怎么找到它。
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct JumpRecord {
    pub host: String,
    #[serde(default = "default_port")]
    pub port: u16,
    pub user: String,
    #[serde(default)]
    pub keyfile: Option<String>,
    /// 这一跳走本机 ssh-agent 的钥匙认证。三跳里可以只有某一跳这么走。
    /// 收两种写法：前端历史上写过 camelCase，落盘口径统一成 snake_case。
    #[serde(default, alias = "useAgent")]
    pub use_agent: Option<bool>,
}

/// 一条"怎么连"的记录。**刻意没有 password 字段**：密码不进清单，也不落盘。
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct SessionRecord {
    pub host: String,
    #[serde(default = "default_port")]
    pub port: u16,
    pub user: String,
    #[serde(default = "default_auth")]
    pub auth: String,
    #[serde(default)]
    pub keyfile: Option<String>,
    #[serde(default)]
    pub name: Option<String>,
    /// 最近一次用它的时间戳（毫秒），越大越靠前。
    #[serde(default)]
    pub last_used: u64,
    /// 勾过「记住口令」。这里只记该不该去凭据库取，口令本体不在清单里。
    /// 以前缺这个字段，serde 写盘时把它整个丢掉：勾了也白勾，重启就要重新输。
    #[serde(default)]
    pub remember: bool,
    /// 走哪台跳板机。以前缺这个字段，存了跳板机的连接一重启就变成直连。
    #[serde(default)]
    pub jump: Option<JumpRecord>,
    /// 多跳链路，从第一跳排到最后一跳。
    ///
    /// 光有 `jump` 那一格时，三跳的连接存下去只剩第一跳——重启后连接直接打偏，
    /// 而且用户看到的清单还写着"已保存"。这里存整条链，`jump` 只留给老记录读。
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub jumps: Option<Vec<JumpRecord>>,
    /// 用本机 ssh-agent 的钥匙登录目标机（口令/私钥两档之外的那一档）。
    #[serde(default, alias = "useAgent")]
    pub use_agent: bool,
    /// 登录后把 agent 转发给远端（远端 ssh / git 直接用这些钥匙）。
    #[serde(default, alias = "forwardAgent")]
    pub forward_agent: bool,
    /// 会话日志怎么记。缺这字段时 serde 写盘会把它丢掉：勾了日志，重启就白勾。
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub log: Option<LogRecord>,
}

/// 一条连接的日志设置。和 `session_log::LogSpec` 同口径，但这里只管存取，
/// 文件名模板的展开与净化仍在写日志那一侧做。
#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct LogRecord {
    #[serde(default)]
    pub on: bool,
    #[serde(default)]
    pub dir: String,
    #[serde(default)]
    pub tpl: String,
    #[serde(default)]
    pub scope: String,
    #[serde(default)]
    pub mode: String,
    /// 连接前先弹保存对话框挑日志文件（Xshell 的「连接时询问」）。
    #[serde(default)]
    pub ask: bool,
}

impl SessionRecord {
    /// 清单里的去重键：同一台机器同一个账号只有一条。
    pub fn key(&self) -> String {
        format!("{}@{}:{}", self.user, self.host, self.port)
    }

    fn validate(&self) -> Result<(), CoreError> {
        let host = self.host.trim();
        let user = self.user.trim();
        if host.is_empty() || user.is_empty() {
            return Err(CoreError::BadSession("主机和用户名都不能为空".into()));
        }
        if self.port == 0 {
            return Err(CoreError::BadSession("端口不能是 0".into()));
        }
        match self.auth.as_str() {
            "password" => {}
            "agent" => {}
            "key" => {
                let keyfile = self.keyfile.as_deref().unwrap_or("").trim();
                if keyfile.is_empty() {
                    return Err(CoreError::BadSession("密钥认证必须给出私钥路径".into()));
                }
            }
            other => {
                return Err(CoreError::BadSession(format!("不认识的认证方式：{other}")));
            }
        }
        Ok(())
    }
}

/// 整份清单。带 `records` 一层壳是为了以后加版本号/分组字段时旧文件还能读进来。
#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct SessionStore {
    /// 文件格式版本。现在只有 1；读到更新的版本就拒绝，不猜。
    #[serde(default = "format_version")]
    pub version: u32,
    #[serde(default)]
    pub records: Vec<SessionRecord>,
}

fn format_version() -> u32 {
    1
}

impl SessionStore {
    pub fn new() -> Self {
        Self {
            version: 1,
            records: Vec::new(),
        }
    }

    /// 新增或覆盖一条：命中同键就替换并提到最前，否则插到最前；超过上限截断尾部。
    pub fn upsert(&mut self, mut rec: SessionRecord) -> Result<(), CoreError> {
        rec.host = rec.host.trim().to_string();
        rec.user = rec.user.trim().to_string();
        if rec.port == 0 {
            rec.port = 22;
        }
        rec.validate()?;
        let key = rec.key();
        self.records.retain(|r| r.key() != key);
        self.records.insert(0, rec);
        self.records.truncate(MAX_RECORDS);
        Ok(())
    }

    /// 删除一条，返回是否真删掉了。
    pub fn remove(&mut self, key: &str) -> bool {
        let before = self.records.len();
        self.records.retain(|r| r.key() != key);
        self.records.len() != before
    }

    pub fn find(&self, key: &str) -> Option<&SessionRecord> {
        self.records.iter().find(|r| r.key() == key)
    }

    /// 导入：逐条校验合并，坏记录跳过并计数。返回（成功条数，跳过条数）。
    pub fn merge(&mut self, other: SessionStore) -> (usize, usize) {
        let mut added = 0usize;
        let mut skipped = 0usize;
        // 倒序插入，保证导入文件里的第一条最后插、因而排在最前
        for rec in other.records.into_iter().rev() {
            if rec.validate().is_ok() {
                let _ = self.upsert(rec);
                added += 1;
            } else {
                skipped += 1;
            }
        }
        (added, skipped)
    }

    pub fn to_json(&self) -> String {
        // 手写序列化也不该失败；真失败了给一份空清单，不让调用方炸
        serde_json::to_string_pretty(self)
            .unwrap_or_else(|_| "{\"version\":1,\"records\":[]}".into())
    }

    /// 解析清单文件。能容错的地方容错：纯数组（手写的简易文件）也认。
    pub fn from_json(text: &str) -> Result<Self, CoreError> {
        let text = text.trim();
        if text.is_empty() {
            return Ok(Self::new());
        }
        if let Ok(store) = serde_json::from_str::<SessionStore>(text) {
            if store.version > 1 {
                return Err(CoreError::BadSession(format!(
                    "清单版本 {} 比当前程序支持的还新，先升级 Portio",
                    store.version
                )));
            }
            return Ok(store);
        }
        // 兼容"只给一个数组"的写法
        let records: Vec<SessionRecord> = serde_json::from_str(text)
            .map_err(|e| CoreError::BadSession(format!("不是合法的会话清单：{e}")))?;
        Ok(Self {
            version: 1,
            records,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn rec(host: &str, user: &str, port: u16) -> SessionRecord {
        SessionRecord {
            host: host.into(),
            port,
            user: user.into(),
            auth: "password".into(),
            keyfile: None,
            name: None,
            last_used: 0,
            remember: false,
            jump: None,
            jumps: None,
            use_agent: false,
            forward_agent: false,
            log: None,
        }
    }

    #[test]
    fn log_settings_survive_round_trip() {
        let mut s = SessionStore::new();
        let mut r = rec("web-01", "deploy", 22);
        r.log = Some(LogRecord {
            on: true,
            dir: "D:\\logs".into(),
            tpl: "{name}-{date}.log".into(),
            scope: "text".into(),
            mode: "append".into(),
            ask: false,
        });
        s.upsert(r).unwrap();
        let back = SessionStore::from_json(&serde_json::to_string(&s).unwrap()).unwrap();
        assert_eq!(
            back.records[0].log, s.records[0].log,
            "日志设置不能在存取途中丢掉"
        );
        // 没勾日志的老记录读回来仍是 None，不该被写成空对象
        let mut s2 = SessionStore::new();
        s2.upsert(rec("a", "root", 22)).unwrap();
        let back2 = SessionStore::from_json(&serde_json::to_string(&s2).unwrap()).unwrap();
        assert!(back2.records[0].log.is_none());
    }

    #[test]
    fn upsert_puts_newest_first_and_dedupes() {
        let mut s = SessionStore::new();
        s.upsert(rec("a.example", "root", 22)).unwrap();
        s.upsert(rec("b.example", "root", 22)).unwrap();
        s.upsert(rec("a.example", "root", 22)).unwrap();
        assert_eq!(s.records.len(), 2, "同键应该只留一条");
        assert_eq!(s.records[0].host, "a.example", "最近用过的排最前");
        assert_eq!(s.records[1].host, "b.example");
    }

    #[test]
    fn port_takes_part_in_key() {
        let mut s = SessionStore::new();
        s.upsert(rec("x", "root", 22)).unwrap();
        s.upsert(rec("x", "root", 2222)).unwrap();
        assert_eq!(s.records.len(), 2, "同机器不同端口算两条");
    }

    /// 「记住口令」和跳板机以前不在结构体里，serde 写盘时被静默丢掉，
    /// 于是勾了记不住、存了跳板机一重启变直连。这条钉住写读一整轮。
    #[test]
    fn remember_and_jump_survive_roundtrip() {
        let one = SessionRecord {
            remember: true,
            jump: Some(JumpRecord {
                host: "bastion.example".into(),
                port: 2222,
                user: "ops".into(),
                keyfile: None,
                use_agent: None,
            }),
            ..rec("web-01", "deploy", 22)
        };
        let mut s = SessionStore::new();
        s.upsert(one.clone()).unwrap();
        let back = SessionStore::from_json(&serde_json::to_string(&s).unwrap()).unwrap();
        assert_eq!(back.records[0], one, "写一遍再读回来必须一模一样");
    }

    /// 老清单里没有这两个字段，读的时候不能报错（升级不丢历史记录）。
    #[test]
    fn old_json_without_new_fields_still_parses() {
        let old = r#"{"version":1,"records":[{"host":"10.0.0.9","port":22,"user":"root","auth":"key","keyfile":"~/.ssh/id_ed25519","name":null,"last_used":0}]}"#;
        let s = SessionStore::from_json(old).unwrap();
        assert_eq!(s.records.len(), 1);
        assert!(!s.records[0].remember);
        assert!(s.records[0].jump.is_none());
    }

    /// 三跳链路与 agent 两档：结构体里以前根本没有这些字段，
    /// 前端存下去、后端 from_json→to_json 一整轮就静默丢光——
    /// 用户看到的是"已保存"，重启后连接直接打偏，还找不到丢在哪。
    #[test]
    fn three_hops_and_agent_fields_survive_roundtrip() {
        let hop = |host: &str, port: u16| JumpRecord {
            host: host.into(),
            port,
            user: "ops".into(),
            keyfile: None,
            use_agent: None,
        };
        let one = SessionRecord {
            auth: "agent".into(),
            use_agent: true,
            forward_agent: true,
            jumps: Some(vec![hop("b1", 2201), hop("b2", 2202), hop("t", 22)]),
            ..rec("web-02", "deploy", 22)
        };
        let mut s = SessionStore::new();
        s.upsert(one.clone()).unwrap();
        let back = SessionStore::from_json(&serde_json::to_string(&s).unwrap()).unwrap();
        assert_eq!(back.records[0], one, "写一遍再读回来必须一模一样");
        assert_eq!(back.records[0].jumps.as_ref().map(|j| j.len()), Some(3));
    }

    /// 前端写过 camelCase（useAgent / forwardAgent）：读的时候要认，写回去统一 snake_case。
    #[test]
    fn camel_case_agent_fields_are_accepted() {
        let text = r#"{"version":1,"records":[{"host":"h","port":22,"user":"u","auth":"agent","useAgent":true,"forwardAgent":true,"jumps":[{"host":"b","port":2201,"user":"o","useAgent":true}]}]}"#;
        let s = SessionStore::from_json(text).unwrap();
        assert!(s.records[0].use_agent, "camelCase 的 useAgent 要能读进来");
        assert!(s.records[0].forward_agent);
        assert_eq!(
            s.records[0].jumps.as_ref().unwrap()[0].use_agent,
            Some(true)
        );
    }

    /// agent 是合法的一档认证：导入时不能把它当坏记录跳过。
    #[test]
    fn agent_auth_passes_validate() {
        let mut s = SessionStore::new();
        let one = SessionRecord {
            auth: "agent".into(),
            ..rec("web-03", "deploy", 22)
        };
        assert!(s.upsert(one).is_ok(), "agent 认证必须存得进去");
    }

    #[test]
    fn cap_keeps_newest_and_drops_oldest() {
        let mut s = SessionStore::new();
        for i in 0..(MAX_RECORDS + 5) {
            s.upsert(rec(&format!("h{i}"), "root", 22)).unwrap();
        }
        assert_eq!(s.records.len(), MAX_RECORDS);
        assert_eq!(s.records[0].host, format!("h{}", MAX_RECORDS + 4));
        assert!(
            !s.records.iter().any(|r| r.host == "h0"),
            "最老的应该被挤掉"
        );
    }

    #[test]
    fn validate_rejects_empty_fields_and_bad_auth() {
        let mut s = SessionStore::new();
        let mut empty_host = rec("  ", "root", 22);
        assert!(s.upsert(empty_host.clone()).is_err());
        empty_host.host = "ok".into();
        empty_host.user = " ".into();
        assert!(s.upsert(empty_host).is_err());

        let mut key_without_path = rec("ok", "root", 22);
        key_without_path.auth = "key".into();
        assert!(s.upsert(key_without_path).is_err());

        let mut key_with_path = rec("ok", "root", 22);
        key_with_path.auth = "key".into();
        key_with_path.keyfile = Some("/home/u/.ssh/id_ed25519".into());
        assert!(s.upsert(key_with_path).is_ok());

        // agent 现在是合法的一档（见 agent_auth_passes_validate），这里换一个真的不认识的写法
        let mut weird = rec("ok", "root", 22);
        weird.auth = "kerberos".into();
        assert!(s.upsert(weird).is_err());
        assert_eq!(s.records.len(), 1, "只有合法的那条进来了");
    }

    #[test]
    fn json_round_trip() {
        let mut s = SessionStore::new();
        s.upsert(rec("a", "root", 2222)).unwrap();
        s.upsert(rec("b", "deploy", 22)).unwrap();
        let text = s.to_json();
        let back = SessionStore::from_json(&text).unwrap();
        assert_eq!(back, s);
    }

    #[test]
    fn json_accepts_bare_array_and_empty_text() {
        let text = r#"[{"host":"a","user":"root","port":2222}]"#;
        let s = SessionStore::from_json(text).unwrap();
        assert_eq!(s.records.len(), 1);
        assert_eq!(s.records[0].port, 2222);

        let empty = SessionStore::from_json("   ").unwrap();
        assert!(empty.records.is_empty());
    }

    #[test]
    fn json_rejects_garbage_and_future_version() {
        assert!(SessionStore::from_json("{ not json").is_err());
        let future = r#"{"version":9,"records":[]}"#;
        assert!(SessionStore::from_json(future).is_err());
    }

    #[test]
    fn merge_counts_added_and_skipped() {
        let mut s = SessionStore::new();
        s.upsert(rec("a", "root", 22)).unwrap();
        let mut incoming = SessionStore::new();
        incoming.records = vec![
            rec("b", "root", 22),
            rec("c", "deploy", 22),
            SessionRecord {
                host: "".into(),
                ..rec("d", "root", 22)
            },
        ];
        let (added, skipped) = s.merge(incoming);
        assert_eq!((added, skipped), (2, 1));
        assert_eq!(s.records.len(), 3);
        assert!(s.find("deploy@c:22").is_some());
    }

    #[test]
    fn remove_only_removes_matching_key() {
        let mut s = SessionStore::new();
        s.upsert(rec("a", "root", 22)).unwrap();
        assert!(s.remove("root@a:22"));
        assert!(!s.remove("root@a:22"), "删过了再删应该报 false");
        assert!(s.records.is_empty());
    }
}
