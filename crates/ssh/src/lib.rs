//! 协议层：SSH / SFTP。
//!
//! 分层：`client` 只负责 russh 的连接与通道，`known_hosts` 负责首次信任校验，
//! 存储路径与 UI 都在 `app` 层，这一层可以被独立测试或给 CLI 复用。

pub mod client;
pub mod compare;
pub mod keys;
pub mod known_hosts;
pub mod mask;
pub mod resume;
pub mod scp;
pub mod sftp;
pub mod tunnels;
pub mod verify;

use portio_core::HostId;

pub use client::{
    agent_endpoint, no_prompter, options, probe_agent, AgentInfo, AuthChallenge, AuthPrompt,
    AuthReply, Prompter, PtySize, RemoteRoute, ShellCommand, ShellEvent, SshSession,
    WINDOWS_AGENT_PIPE,
};
pub use compare::{compare, By, Plan as ComparePlan, Side, Totals, MTIME_SLACK};
pub use keys::{generate as generate_key, load_private, KeyError, KeyFiles, KeyKind};
pub use known_hosts::{HostKeyVerdict, KnownHostRecord, KnownHosts};
pub use mask::Mask;
pub use resume::{
    part_path, remote_part_path, resume_offset, Resume, ResumeMode, ResumePlan, DEFAULT_MIN_BYTES,
};
pub use sftp::{
    join, parent_of, perm_string, Limits, MoveOutcome, PauseGate, RateGate, RemoteEntry, Sftp,
};
pub use tunnels::{start_forward, ForwardInfo, ForwardKind, ForwardRuntime, ForwardSpec};
pub use verify::{parse_digest, RemoteDigest};

/// 连接参数。
#[derive(Debug, Clone)]
pub struct ConnectOptions {
    pub host: HostId,
    pub user: String,
    pub auth: AuthMethod,
    /// 连上后是否请服务器把 `auth-agent-req@openssh.com` 开起来，
    /// 让远端进程用上本机 agent 里的钥匙。
    ///
    /// 单独一个开关而不是跟着 `AuthMethod::Agent` 走：用口令登录的人同样
    /// 需要 agent 转发（跳板机里再 ssh 出去），而用 agent 认证的人未必想转发。
    pub forward_agent: bool,
}

impl ConnectOptions {
    /// 不带 agent 转发的常用形态，省得每处构造都写一遍 false。
    pub fn new(host: HostId, user: impl Into<String>, auth: AuthMethod) -> Self {
        Self {
            host,
            user: user.into(),
            auth,
            forward_agent: false,
        }
    }
}

#[derive(Debug, Clone)]
pub enum AuthMethod {
    /// 读取本地私钥文件。口令式解锁与 ssh-agent 在 S2 之后补。
    PrivateKeyFile {
        path: String,
    },
    Password {
        password: String,
    },
    /// 只走 keyboard-interactive，凭据全靠现场问。
    ///
    /// 存在的理由：一批机器（RHEL 系、多数堡垒机）根本没开 password 方法，
    /// 只在键盘交互里收口令。用户既不想把口令存本机、也没有私钥时，
    /// 这条路是唯一能进去的——不给它一个变体，界面就只能报「缺少认证方式」。
    Interactive,
    /// 用本机 ssh-agent 里已经装好的钥匙认证——私钥本体不出 agent，
    /// 口令（如果有）由 agent 自己问。
    ///
    /// `socket` 为 None 时按平台默认找：Unix 读 `SSH_AUTH_SOCK`，
    /// Windows 用 OpenSSH 的命名管道 `\\.\pipe\openssh-ssh-agent`。
    Agent {
        socket: Option<String>,
    },
}

impl AuthMethod {
    /// 日志里只写类型，绝不把口令打出来。
    pub fn label(&self) -> &'static str {
        match self {
            AuthMethod::PrivateKeyFile { .. } => "private-key",
            AuthMethod::Password { .. } => "password",
            AuthMethod::Interactive => "keyboard-interactive",
            AuthMethod::Agent { .. } => "agent",
        }
    }
}

#[derive(Debug, thiserror::Error, PartialEq, Eq)]
pub enum SshError {
    #[error("连接超时：{0}")]
    ConnectTimeout(String),
    /// 指纹与记录不一致。两个指纹都留着：界面要把"记录的是哪个、这次是哪个"摆出来，
    /// 才谈得上让人决定要不要重新信任。
    #[error("主机密钥校验失败：记录的是 {expected}，服务器给的是 {actual}")]
    HostKeyMismatch { expected: String, actual: String },
    /// 跳板机自己的指纹对不上。和最终主机分开报，界面才知道该让人确认哪一台。
    #[error("跳板机主机密钥校验失败：记录的是 {expected}，服务器给的是 {actual}")]
    JumpHostKeyMismatch { expected: String, actual: String },
    /// 多段链路里第 `index` 台的指纹对不上（从 1 数起）。带上是哪一台，
    /// 三跳链路里报「跳板机密钥变了」而不说是哪一跳，等于没说。
    #[error("第 {index} 跳 {hop} 的主机密钥校验失败：记录的是 {expected}，服务器给的是 {actual}")]
    HopHostKeyMismatch {
        index: usize,
        hop: String,
        expected: String,
        actual: String,
    },
    /// 链路上某一跳失败了。`detail` 是那一跳自己的错误文本（认证、拒绝、超时）。
    #[error("第 {index} 跳 {hop} 失败：{detail}")]
    HopFailed {
        index: usize,
        hop: String,
        detail: String,
    },
    /// 本机没有可用的 ssh-agent，或 agent 里一把钥匙都没有。
    #[error("本机 ssh-agent 不可用：{0}")]
    AgentUnavailable(String),
    #[error("认证失败：{0}")]
    AuthFailed(String),
    #[error("通道已断开")]
    ChannelClosed,
    #[error("协议错误：{0}")]
    Protocol(String),
    /// 远端没有能算 sha256 的工具。这不是「内容不一致」：调用方该显示「未核对」。
    #[error("远端没有能算 sha256 的工具（{0}）")]
    Unverifiable(String),
}

/// 一个已建立的连接能做的事。S2 起由 `SshSession` 实现具体能力。
pub trait Connection {
    fn open_shell(&mut self) -> Result<(), SshError>;
    fn resize(&mut self, cols: u32, rows: u32) -> Result<(), SshError>;
}

impl SshError {
    /// 主机密钥与记录不一致时，给上层一个能分辨的标记：`HOSTKEY_CHANGED|记录|本次`。
    ///
    /// 界面靠这个前缀把"密钥变了"和其它连接失败分开：前者要人拍板（去设置里确认或删记录），
    /// 后者只需要看错误文本。做成方法而不是让 app 层去拆错误字符串，改文案时就不会把契约拆坏。
    pub fn hostkey_changed_tag(&self) -> Option<String> {
        match self {
            SshError::HostKeyMismatch { expected, actual } => {
                Some(format!("HOSTKEY_CHANGED|{expected}|{actual}"))
            }
            _ => None,
        }
    }

    /// 链路上某一台的主机密钥变了：`HOPHOSTKEY_CHANGED|第几跳|主机:端口|记录|本次`。
    ///
    /// 与主机的 `HOSTKEY_CHANGED` 分开：三段链路里报"主机密钥变了"却不说哪一台，
    /// 用户只能挨个去设置里翻。段数与主机那条保持一致（末尾两段仍是两个指纹）。
    pub fn hop_hostkey_changed_tag(&self) -> Option<String> {
        match self {
            SshError::HopHostKeyMismatch {
                index,
                hop,
                expected,
                actual,
            } => Some(format!(
                "HOPHOSTKEY_CHANGED|{index}|{hop}|{expected}|{actual}"
            )),
            // 单跳老路径仍旧只报一台，按第 1 跳统一成同一前缀，前端不必维护两套解析。
            SshError::JumpHostKeyMismatch { expected, actual } => {
                Some(format!("HOPHOSTKEY_CHANGED|1|跳板机|{expected}|{actual}"))
            }
            _ => None,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hostkey_mismatch_becomes_a_tag_the_ui_can_parse() {
        let err = SshError::HostKeyMismatch {
            expected: "SHA256:OLD".into(),
            actual: "SHA256:NEW".into(),
        };
        assert_eq!(
            err.hostkey_changed_tag().as_deref(),
            Some("HOSTKEY_CHANGED|SHA256:OLD|SHA256:NEW")
        );
        // 三段、竖线分隔——前端 split("|") 取前两段，格式不能变
        assert_eq!(err.hostkey_changed_tag().unwrap().split("|").count(), 3);
    }

    #[test]
    fn other_errors_are_not_tagged() {
        for err in [
            SshError::ConnectTimeout("h:22".into()),
            SshError::AuthFailed("userauth failed".into()),
            SshError::ChannelClosed,
            SshError::Protocol("boom".into()),
            SshError::AgentUnavailable("没有命名管道".into()),
            SshError::HopFailed {
                index: 2,
                hop: "b:22".into(),
                detail: "认证失败".into(),
            },
        ] {
            assert_eq!(err.hostkey_changed_tag(), None, "{err:?} 不该当成密钥变更");
            assert_eq!(
                err.hop_hostkey_changed_tag(),
                None,
                "{err:?} 不该当成密钥变更"
            );
        }
    }

    #[test]
    fn hop_mismatch_carries_which_hop() {
        let err = SshError::HopHostKeyMismatch {
            index: 2,
            hop: "bastion2:2222".into(),
            expected: "SHA256:OLD".into(),
            actual: "SHA256:NEW".into(),
        };
        // 五段：前缀 / 第几跳 / 哪一台 / 记录 / 本次。前端按 | 切，末尾两段仍是指纹。
        let tag = err.hop_hostkey_changed_tag().unwrap();
        let parts: Vec<&str> = tag.split('|').collect();
        assert_eq!(parts.len(), 5, "{tag}");
        assert_eq!(parts[0], "HOPHOSTKEY_CHANGED");
        assert_eq!(parts[1], "2");
        assert_eq!(parts[2], "bastion2:2222");
        assert_eq!(parts[3], "SHA256:OLD");
        assert_eq!(parts[4], "SHA256:NEW");
        // 单跳老路径统一成第 1 跳，前端只维护一套解析
        let old = SshError::JumpHostKeyMismatch {
            expected: "SHA256:A".into(),
            actual: "SHA256:B".into(),
        };
        assert_eq!(
            old.hop_hostkey_changed_tag().as_deref(),
            Some("HOPHOSTKEY_CHANGED|1|跳板机|SHA256:A|SHA256:B")
        );
    }

    #[test]
    fn agent_label_does_not_leak_anything() {
        assert_eq!(AuthMethod::Agent { socket: None }.label(), "agent");
        assert_eq!(
            AuthMethod::Agent {
                socket: Some(r"\\.\pipe\openssh-ssh-agent".into())
            }
            .label(),
            "agent"
        );
    }
}
