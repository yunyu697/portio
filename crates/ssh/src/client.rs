//! russh 之上的薄封装：连接、认证、开 PTY、双向数据。
//!
//! 设计原则：这一层只做协议，不碰 UI、不碰配置存储路径——存储由调用方传进来，
//! 这样 `portio-ssh` 可以独立被 CLI 或测试驱动。

use std::future::Future;
use std::io;
use std::pin::Pin;
use std::sync::{Arc, Mutex};
use std::task::{Context, Poll};
use std::time::Duration;

use russh::client::{self, AuthResult, Handle, KeyboardInteractiveAuthResponse};
use russh::keys::agent::client::AgentClient;
use russh::keys::agent::AgentIdentity;
use russh::keys::ssh_key::{HashAlg, PublicKey};
use russh::keys::{load_secret_key, PrivateKeyWithHashAlg};
use russh::{Channel, ChannelMsg, Disconnect, MethodKind};
use tokio::io::copy_bidirectional;
use tokio::io::{AsyncRead, AsyncWrite, ReadBuf};
use tokio::net::TcpStream;
use tokio::sync::mpsc::{UnboundedReceiver, UnboundedSender};

use portio_core::HostId;

use crate::{AuthMethod, ConnectOptions, SshError};

/// 终端尺寸。远端 vim / tmux 依赖这个值决定重排。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct PtySize {
    pub cols: u32,
    pub rows: u32,
}

impl Default for PtySize {
    fn default() -> Self {
        Self { cols: 80, rows: 24 }
    }
}

/// 界面 → 协议层的指令。
#[derive(Debug, Clone)]
pub enum ShellCommand {
    Data(Vec<u8>),
    Resize { cols: u32, rows: u32 },
    Close,
}

/// 协议层 → 界面的事件。
#[derive(Debug, Clone)]
pub enum ShellEvent {
    Output(Vec<u8>),
    Exit(u32),
    Closed,
    Error(String),
}

/// 远程转发的一条路由。服务器接受一条 `forwarded-tcpip` 通道时，
/// 按连接端口找到这里对应的本机目标。
#[derive(Debug, Clone)]
pub struct RemoteRoute {
    pub bind_host: String,
    pub bind_port: u32,
    pub target_host: String,
    pub target_port: u16,
}

pub(crate) type SeenFingerprint = Arc<Mutex<Option<String>>>;
pub(crate) type RemoteRoutes = Arc<Mutex<Vec<RemoteRoute>>>;

/// Windows 上 OpenSSH 自带 agent 的固定端点。Windows 没有 `SSH_AUTH_SOCK`，
/// 服务装好就是这个命名管道名，用户不必自己去填路径。
pub const WINDOWS_AGENT_PIPE: &str = r"\\.\pipe\openssh-ssh-agent";

/// 本机 agent 的端点：显式给的优先，否则按平台默认。
///
/// 只认这两个来源，不去猜 Cygwin/MSYS 自己的 socket——猜错时错误会变成
/// 「认证失败」，用户根本看不出是端点找错了。
pub fn agent_endpoint(explicit: Option<&str>) -> Result<String, SshError> {
    if let Some(s) = explicit.map(str::trim).filter(|s| !s.is_empty()) {
        return Ok(s.to_string());
    }
    #[cfg(windows)]
    {
        Ok(WINDOWS_AGENT_PIPE.to_string())
    }
    #[cfg(unix)]
    {
        std::env::var("SSH_AUTH_SOCK")
            .ok()
            .map(|s| s.trim().to_string())
            .filter(|s| !s.is_empty())
            .ok_or_else(|| SshError::AgentUnavailable("没有设置 SSH_AUTH_SOCK".into()))
    }
}

/// agent 客户端要的那条字节流。做成枚举而不是 trait object：
/// `Box<dyn Trait>` 不会自动实现 `AsyncRead`，泛型参数反而过不了 `AgentClient<R>` 的约束。
enum AgentStream {
    #[cfg(windows)]
    Pipe(tokio::net::windows::named_pipe::NamedPipeClient),
    #[cfg(unix)]
    Uds(tokio::net::UnixStream),
}

impl AsyncRead for AgentStream {
    fn poll_read(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        buf: &mut ReadBuf<'_>,
    ) -> Poll<io::Result<()>> {
        match &mut *self {
            #[cfg(windows)]
            AgentStream::Pipe(s) => Pin::new(s).poll_read(cx, buf),
            #[cfg(unix)]
            AgentStream::Uds(s) => Pin::new(s).poll_read(cx, buf),
        }
    }
}

impl AsyncWrite for AgentStream {
    fn poll_write(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        buf: &[u8],
    ) -> Poll<io::Result<usize>> {
        match &mut *self {
            #[cfg(windows)]
            AgentStream::Pipe(s) => Pin::new(s).poll_write(cx, buf),
            #[cfg(unix)]
            AgentStream::Uds(s) => Pin::new(s).poll_write(cx, buf),
        }
    }

    fn poll_flush(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        match &mut *self {
            #[cfg(windows)]
            AgentStream::Pipe(s) => Pin::new(s).poll_flush(cx),
            #[cfg(unix)]
            AgentStream::Uds(s) => Pin::new(s).poll_flush(cx),
        }
    }

    fn poll_shutdown(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        match &mut *self {
            #[cfg(windows)]
            AgentStream::Pipe(s) => Pin::new(s).poll_shutdown(cx),
            #[cfg(unix)]
            AgentStream::Uds(s) => Pin::new(s).poll_shutdown(cx),
        }
    }
}

/// 连上本机 agent。命名管道短暂 `ERROR_PIPE_BUSY` 是常态
/// （OpenSSH 的 agent 服务一次只接一个连接），退几步再试比直接报错合适。
async fn open_agent_stream(endpoint: &str) -> Result<AgentStream, SshError> {
    let mut last: Option<String> = None;
    for attempt in 0..4u32 {
        #[cfg(windows)]
        {
            match tokio::net::windows::named_pipe::ClientOptions::new().open(endpoint) {
                Ok(p) => return Ok(AgentStream::Pipe(p)),
                Err(e) => last = Some(e.to_string()),
            }
        }
        #[cfg(unix)]
        {
            match tokio::net::UnixStream::connect(endpoint).await {
                Ok(s) => return Ok(AgentStream::Uds(s)),
                Err(e) => last = Some(e.to_string()),
            }
        }
        if attempt < 3 {
            tokio::time::sleep(Duration::from_millis(50)).await;
        }
    }
    Err(SshError::AgentUnavailable(format!(
        "连不上 {endpoint}：{}",
        last.unwrap_or_else(|| "未知原因".into())
    )))
}

async fn open_agent(
    socket: Option<&str>,
) -> Result<(AgentClient<AgentStream>, String, Vec<AgentIdentity>), SshError> {
    let endpoint = agent_endpoint(socket)?;
    let stream = open_agent_stream(&endpoint).await?;
    let mut client = AgentClient::connect(stream);
    let ids = client
        .request_identities()
        .await
        .map_err(|e| SshError::AgentUnavailable(format!("查询 {endpoint} 里的钥匙失败：{e}")))?;
    Ok((client, endpoint, ids))
}

/// 本机 agent 的现状：给界面判断「能不能选 agent 认证」「有没有钥匙可试」。
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AgentInfo {
    pub endpoint: String,
    pub keys: usize,
    /// 拿不到时是 None；有值时 `keys` 恒为 0。
    pub error: Option<String>,
}

impl AgentInfo {
    pub fn available(&self) -> bool {
        self.error.is_none()
    }
}

/// 探一次本机 agent。界面在打开连接弹窗时调它，把结果写在认证方式旁边。
pub async fn probe_agent(socket: Option<&str>) -> AgentInfo {
    match open_agent(socket).await {
        Ok((_, endpoint, ids)) => AgentInfo {
            endpoint,
            keys: ids.len(),
            error: None,
        },
        Err(err) => AgentInfo {
            endpoint: agent_endpoint(socket).unwrap_or_else(|_| String::from("未确定")),
            keys: 0,
            error: Some(err.to_string()),
        },
    }
}

pub(crate) struct Handler {
    /// 之前记录过的指纹。None 表示首次连接，走 TOFU。
    expected: Option<String>,
    /// 握手过程中看到的指纹，无论成功失败都记下来，好让上层落盘或报"密钥变了"。
    seen: SeenFingerprint,
    /// 远程转发的路由表。连接建立后还能增删，所以用共享锁而不是拷一份进 Handler。
    remote_routes: RemoteRoutes,
    /// 允许远端开 `auth-agent` 通道时，把请求桥到本机这个端点；None 表示不接。
    agent_socket: Option<String>,
}

impl client::Handler for Handler {
    type Error = russh::Error;

    async fn check_server_key(&mut self, key: &PublicKey) -> Result<bool, Self::Error> {
        let fp = key.fingerprint(HashAlg::Sha256).to_string();
        *self.seen.lock().expect("seen 锁中毒") = Some(fp.clone());
        Ok(match &self.expected {
            Some(expected) => expected == &fp,
            None => true,
        })
    }

    /// 远端进程要连它的 `SSH_AUTH_SOCK`：把这条通道接到本机 agent 上。
    ///
    /// 不接的话通道会一直悬着，远端 `ssh-add -l` 之类只会卡住；所以没开转发时
    /// 明确返回错误，让远端立刻失败而不是等超时。
    async fn server_channel_open_agent_forward(
        &mut self,
        channel: Channel<client::Msg>,
        _session: &mut client::Session,
    ) -> Result<(), Self::Error> {
        let Some(endpoint) = self.agent_socket.clone() else {
            return Err(russh::Error::RequestDenied);
        };
        let Ok(mut local) = open_agent_stream(&endpoint).await else {
            return Err(russh::Error::RequestDenied);
        };
        tokio::spawn(async move {
            let mut remote = channel.into_stream();
            let _ = copy_bidirectional(&mut local, &mut remote).await;
        });
        Ok(())
    }

    /// 服务器替远程监听端口接受了一个连接：连本机目标，把通道和 TCP 对接起来。
    async fn server_channel_open_forwarded_tcpip(
        &mut self,
        channel: Channel<client::Msg>,
        connected_address: &str,
        connected_port: u32,
        _originator_address: &str,
        _originator_port: u32,
        _session: &mut client::Session,
    ) -> Result<(), Self::Error> {
        let route = {
            let routes = self.remote_routes.lock().expect("remote_routes 锁中毒");
            routes
                .iter()
                .find(|r| {
                    r.bind_port == connected_port
                        && (r.bind_host == connected_address
                            || r.bind_host == "0.0.0.0"
                            || r.bind_host == "::")
                })
                .or_else(|| routes.iter().find(|r| r.bind_port == connected_port))
                .cloned()
        };
        let Some(route) = route else {
            // 没有对应路由就让它自然关闭，别把一条来路不明的通道接到本机。
            return Ok(());
        };
        tokio::spawn(async move {
            let Ok(mut local) =
                TcpStream::connect((route.target_host.as_str(), route.target_port)).await
            else {
                return;
            };
            let mut remote = channel.into_stream();
            let _ = copy_bidirectional(&mut local, &mut remote).await;
        });
        Ok(())
    }
}

/// 服务器提出的一问。`echo` 为假表示输入不该回显（口令类），界面要用密码框。
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AuthPrompt {
    pub text: String,
    pub echo: bool,
}

/// 服务器的**一轮**提问。多轮认证时每收到一轮就来一次；`name` / `instructions`
/// 是服务端给的说明（比如「密码已过期，请设置新密码」），界面要原样显示。
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct AuthChallenge {
    pub name: String,
    pub instructions: String,
    pub prompts: Vec<AuthPrompt>,
}

/// 一轮提问的答案。数量必须与 `prompts` 一致；拒绝（用户取消、没有通道）就返回 Err。
pub type AuthReply = Result<Vec<String>, SshError>;

/// 应答通道。协议层只负责把问题交出去，怎么答（读已填口令、弹窗、直接拒绝）由上层定。
///
/// 做成 trait object 而不是 `ConnectOptions` 的字段，是因为连接参数要能 `Debug + Clone`，
/// 而应答过程带着异步与界面状态，塞进参数里会让这条类型到处传染。
pub type Prompter =
    Arc<dyn Fn(AuthChallenge) -> Pin<Box<dyn Future<Output = AuthReply> + Send>> + Send + Sync>;

/// 没有应答通道时的默认实现：明确报错，而不是拿空串去猜。
///
/// 空串应答比报错更坏——服务端会把它当"输错一次"，连续几次之后把账号锁掉。
pub fn no_prompter() -> Prompter {
    Arc::new(|ch: AuthChallenge| {
        Box::pin(async move {
            let what = if ch.prompts.is_empty() {
                ch.name.clone()
            } else {
                ch.prompts
                    .iter()
                    .map(|p| p.text.trim())
                    .collect::<Vec<_>>()
                    .join(" / ")
            };
            Err(SshError::AuthFailed(format!(
                "服务器要求交互认证（{what}），但本次连接没有提供应答通道"
            )))
        })
    })
}

/// 一轮问不完、服务端可以继续追问；这里封顶，免得对端无限追问把连接吊住。
const MAX_AUTH_ROUNDS: usize = 8;

pub struct SshSession {
    /// SFTP 走同一条连接、另开一条 channel——所以句柄要给同 crate 的 `sftp` 模块用。
    pub(crate) handle: Handle<Handler>,
    /// 远程转发的路由表，和 Handler 里是同一份。
    pub(crate) remote_routes: RemoteRoutes,
    /// 链路上排在前面的会话，从最近一跳排到第一跳。
    ///
    /// 通道是建在上一跳上面的，它一旦被 drop，后面的连接也会跟着断。
    /// 两跳以上时这里是多台，所以拿 Vec 而不是 Option——原来只存一跳，
    /// 三跳链路走这条路径时中间那台会被提前释放。
    _chain: Vec<SshSession>,
    /// 这条连接要不要请服务器开 agent 转发（远端进程用本机 agent）。
    forward_agent: bool,
}

fn fp_now(seen: &SeenFingerprint) -> String {
    seen.lock()
        .expect("seen 锁中毒")
        .clone()
        .unwrap_or_else(|| "未知".into())
}

fn ssh_config() -> Arc<client::Config> {
    Arc::new(client::Config {
        // 以前这里是 `inactivity_timeout: 30s`：russh 只要 30 秒没收到数据就直接判死整条连接。
        // 传完一个目录、去看了眼别的东西再回来点上传，就报"session closed"——杀掉的是空闲会话，
        // 不是真的断线。改成 OpenSSH 同款做法：闲着就每 20 秒发一次 keepalive 全局请求，
        // 连续 4 次没有任何回包（≈80 秒）才认为对端真的没了。
        inactivity_timeout: None,
        keepalive_interval: Some(Duration::from_secs(20)),
        keepalive_max: 4,
        ..<_>::default()
    })
}

fn new_handler(
    expected: Option<String>,
    agent_socket: Option<String>,
) -> (Handler, SeenFingerprint, RemoteRoutes) {
    let seen = Arc::new(Mutex::new(None));
    let routes = Arc::new(Mutex::new(Vec::new()));
    (
        Handler {
            expected,
            seen: seen.clone(),
            remote_routes: routes.clone(),
            agent_socket,
        },
        seen,
        routes,
    )
}

/// 密码被拒之后，服务端是否还留了 keyboard-interactive 这道门。
///
/// 留了就必须再试一次：RHEL 系与大量堡垒机的 PAM 只挂 keyboard-interactive，
/// 用户明明填了口令，`password` 认证却永远是拒绝——以前这里直接报「密码被拒绝」，
/// 用户只能去换别的工具验证自己的口令没错。
///
/// 服务端不给剩余方式列表时也试一次：老服务端常常回一个空的列表，而这时
/// 「多走一轮」的代价只是一次往返，比让人怀疑自己输错口令便宜。
fn failure_allows_keyboard_interactive(res: &AuthResult) -> bool {
    match res {
        AuthResult::Success => false,
        AuthResult::Failure {
            remaining_methods, ..
        } => {
            remaining_methods.is_empty()
                || remaining_methods.contains(&MethodKind::KeyboardInteractive)
        }
    }
}

/// 走 keyboard-interactive：服务端问一轮、我们答一轮，直到成功或失败。
///
/// 这里的每一轮都交给 `prompter`——「口令 + OTP」这类两问认证，第一问能用已保存的口令
/// 自动答，第二问必须由人来输，是否自动由上层决定，协议层不猜。
async fn keyboard_interactive(
    handle: &mut Handle<Handler>,
    opts: &ConnectOptions,
    prompter: &Prompter,
) -> Result<(), SshError> {
    let mut resp = handle
        .authenticate_keyboard_interactive_start(opts.user.clone(), None)
        .await
        .map_err(|e| SshError::AuthFailed(e.to_string()))?;

    for _ in 0..MAX_AUTH_ROUNDS {
        match resp {
            KeyboardInteractiveAuthResponse::Success => return Ok(()),
            KeyboardInteractiveAuthResponse::Failure { .. } => {
                return Err(SshError::AuthFailed("交互认证被拒绝".into()));
            }
            KeyboardInteractiveAuthResponse::InfoRequest {
                name,
                instructions,
                prompts,
            } => {
                let challenge = AuthChallenge {
                    name,
                    instructions,
                    prompts: prompts
                        .into_iter()
                        .map(|p| AuthPrompt {
                            text: p.prompt,
                            echo: p.echo,
                        })
                        .collect(),
                };
                let want = challenge.prompts.len();
                let answers = prompter(challenge).await?;
                if answers.len() != want {
                    // 数量对不上时服务端只会回一个笼统的失败，这里先拦下来把原因说清楚。
                    return Err(SshError::AuthFailed(format!(
                        "交互认证的应答数量不对：服务器问了 {want} 项，回传了 {} 项",
                        answers.len()
                    )));
                }
                resp = handle
                    .authenticate_keyboard_interactive_respond(answers)
                    .await
                    .map_err(|e| SshError::AuthFailed(e.to_string()))?;
            }
        }
    }
    Err(SshError::AuthFailed("交互认证追问过多，已中止".into()))
}

async fn authenticate(
    handle: &mut Handle<Handler>,
    opts: &ConnectOptions,
    prompter: &Prompter,
) -> Result<(), SshError> {
    match &opts.auth {
        AuthMethod::Password { password } => {
            let res = handle
                .authenticate_password(&opts.user, password.as_str())
                .await
                .map_err(|e| SshError::AuthFailed(e.to_string()))?;
            if res.success() {
                return Ok(());
            }
            if failure_allows_keyboard_interactive(&res) {
                return keyboard_interactive(handle, opts, prompter).await;
            }
            return Err(SshError::AuthFailed("密码被拒绝".into()));
        }
        AuthMethod::PrivateKeyFile { path } => {
            let key = load_secret_key(path, None)
                .map_err(|e| SshError::AuthFailed(format!("读取私钥失败：{e}")))?;
            let hash = handle
                .best_supported_rsa_hash()
                .await
                .map_err(|e| SshError::AuthFailed(e.to_string()))?
                .flatten();
            let res = handle
                .authenticate_publickey(&opts.user, PrivateKeyWithHashAlg::new(Arc::new(key), hash))
                .await
                .map_err(|e| SshError::AuthFailed(e.to_string()))?;
            if !res.success() {
                return Err(SshError::AuthFailed("私钥被拒绝".into()));
            }
        }
        // 只挂键盘交互的机器：一句不问直接开问，凭据全靠 prompter
        AuthMethod::Interactive => {
            return keyboard_interactive(handle, opts, prompter).await;
        }
        // 用 agent 里的钥匙：一把一把试，签名在 agent 里发生，私钥本体不出 agent。
        AuthMethod::Agent { socket } => {
            let (mut agent, endpoint, ids) = open_agent(socket.as_deref()).await?;
            if ids.is_empty() {
                // 空 agent 是配置问题，不该退化报「认证失败」——那会让人去怀疑口令。
                return Err(SshError::AgentUnavailable(format!(
                    "{endpoint} 里没有钥匙（可以先用 ssh-add 加进去）"
                )));
            }
            let hash = handle
                .best_supported_rsa_hash()
                .await
                .map_err(|e| SshError::AuthFailed(e.to_string()))?
                .flatten();
            let total = ids.len();
            let mut tried = 0usize;
            let mut last: Option<AuthResult> = None;
            for id in &ids {
                tried += 1;
                // 证书与裸公钥必须分开送：把证书当公钥发，服务端只回一个笼统的失败。
                let res = match id {
                    AgentIdentity::PublicKey { .. } => {
                        handle
                            .authenticate_publickey_with(
                                opts.user.clone(),
                                id.public_key().into_owned(),
                                hash,
                                &mut agent,
                            )
                            .await
                    }
                    AgentIdentity::Certificate { certificate, .. } => {
                        handle
                            .authenticate_certificate_with(
                                opts.user.clone(),
                                certificate.clone(),
                                hash,
                                &mut agent,
                            )
                            .await
                    }
                }
                .map_err(|e| {
                    SshError::AuthFailed(format!("用 {endpoint} 里的钥匙签名失败：{e}"))
                })?;
                if res.success() {
                    return Ok(());
                }
                let still_publickey = match &res {
                    AuthResult::Success => true,
                    AuthResult::Failure {
                        remaining_methods, ..
                    } => {
                        // 空列表按「还能试」处理：老服务端不给剩余方式，
                        // 这时多试一把的代价只是一次往返。
                        remaining_methods.is_empty()
                            || remaining_methods.contains(&MethodKind::PublicKey)
                    }
                };
                let wants_kbi = failure_allows_keyboard_interactive(&res);
                last = Some(res);
                if !still_publickey {
                    // 服务端已经不收公钥：剩下的钥匙再试只是多刷几次失败，
                    // 还可能把账号锁掉，直接转交互或收工。
                    if wants_kbi {
                        return keyboard_interactive(handle, opts, prompter).await;
                    }
                    break;
                }
            }
            if last
                .as_ref()
                .is_some_and(failure_allows_keyboard_interactive)
            {
                return keyboard_interactive(handle, opts, prompter).await;
            }
            return Err(SshError::AuthFailed(format!(
                "{endpoint} 里的钥匙都被拒绝（试了 {tried}/{total} 把）"
            )));
        }
    }
    Ok(())
}
fn handshake_error(
    expected: Option<&String>,
    seen: &Arc<Mutex<Option<String>>>,
    err: russh::Error,
    addr: &str,
    prefix: &str,
) -> SshError {
    // 主机密钥被拒时，russh 只会给一个笼统的错误，这里翻译成人话。
    //
    // 只有「真的看到了另一把密钥」才算密钥变了。对面根本没应答（端口关着、网络断了）
    // 时 seen 是空的，此时报「主机密钥变了 · 现 未知」会把断网说成安全事件，
    // 让用户去点「就是这台，信任并重连」——信任一台没应答的机器毫无意义。
    if let Some(expected) = expected {
        let actual = fp_now(seen);
        let saw = seen.lock().expect("seen 锁中毒").is_some();
        if saw && &actual != expected {
            return SshError::HostKeyMismatch {
                expected: expected.clone(),
                actual,
            };
        }
    }
    SshError::Protocol(format!("{prefix}{addr}：{err}"))
}

/// 这条连接要不要接 agent 转发，接到哪个端点。
///
/// 转发用的端点跟认证用的保持同一个：既用 agent 认证又转发时，
/// 远端拿到的钥匙集合就该和进来时用的那套一样。
fn forward_endpoint(opts: &ConnectOptions) -> Option<String> {
    if !opts.forward_agent {
        return None;
    }
    let explicit = match &opts.auth {
        AuthMethod::Agent { socket } => socket.as_deref(),
        _ => None,
    };
    agent_endpoint(explicit).ok()
}

/// 把某一跳的失败包上「第几跳、哪一台」。原文照留，界面才判得出口令错了还是端口不通。
fn as_hop_error(index: usize, hop: &ConnectOptions, err: SshError) -> SshError {
    let name = format!("{}:{}", hop.host.host, hop.host.port);
    match err {
        SshError::HostKeyMismatch { expected, actual } => SshError::HopHostKeyMismatch {
            index,
            hop: name,
            expected,
            actual,
        },
        SshError::HopHostKeyMismatch { .. } | SshError::HopFailed { .. } => err,
        other => SshError::HopFailed {
            index,
            hop: name,
            detail: other.to_string(),
        },
    }
}

impl SshSession {
    /// 建连 + 认证。返回会话和本次握手看到的主机指纹，指纹由调用方决定怎么存。
    ///
    /// 这条路没有应答通道：服务端要求交互认证就当场报错。要做交互认证请用
    /// [`SshSession::connect_with`]——那里把每一轮提问交出去。
    pub async fn connect(
        opts: &ConnectOptions,
        expected_fingerprint: Option<String>,
        timeout: Duration,
    ) -> Result<(Self, String), SshError> {
        Self::connect_with(opts, expected_fingerprint, timeout, no_prompter()).await
    }

    /// 与 [`SshSession::connect`] 相同，但把服务器的每一轮提问交给 `prompter`。
    pub async fn connect_with(
        opts: &ConnectOptions,
        expected_fingerprint: Option<String>,
        timeout: Duration,
        prompter: Prompter,
    ) -> Result<(Self, String), SshError> {
        let (handler, seen, routes) =
            new_handler(expected_fingerprint.clone(), forward_endpoint(opts));
        let addr = (opts.host.host.clone(), opts.host.port);
        let connected = tokio::time::timeout(timeout, client::connect(ssh_config(), addr, handler))
            .await
            .map_err(|_| {
                SshError::ConnectTimeout(format!("{}:{}", opts.host.host, opts.host.port))
            })?;

        let mut session = match connected {
            Ok(h) => h,
            Err(err) => {
                return Err(handshake_error(
                    expected_fingerprint.as_ref(),
                    &seen,
                    err,
                    &format!("{}:{}", opts.host.host, opts.host.port),
                    "连接",
                ))
            }
        };

        let fingerprint = fp_now(&seen);
        authenticate(&mut session, opts, &prompter).await?;

        Ok((
            Self {
                handle: session,
                remote_routes: routes,
                _chain: Vec::new(),
                forward_agent: opts.forward_agent,
            },
            fingerprint,
        ))
    }

    /// 经跳板机建连：先登录跳板机，再从它开一条 direct-tcpip 通道，
    /// 在这条通道上跑最终主机的 SSH 握手。
    ///
    /// 返回 `(最终会话, 最终主机指纹, 跳板机指纹)`。跳板机会被会话持有到断开为止。
    pub async fn connect_via_jump(
        opts: &ConnectOptions,
        expected_fingerprint: Option<String>,
        jump: &ConnectOptions,
        jump_expected: Option<String>,
        timeout: Duration,
    ) -> Result<(Self, String, String), SshError> {
        Self::connect_via_jump_with(
            opts,
            expected_fingerprint,
            jump,
            jump_expected,
            timeout,
            no_prompter(),
        )
        .await
    }

    /// 与 [`SshSession::connect_via_jump`] 相同，但把两台的交互提问都交给同一个 `prompter`。
    ///
    /// 跳板机自己也可能要 OTP（堡垒机几乎都是这种），所以应答通道只设一个、两台共用。
    pub async fn connect_via_jump_with(
        opts: &ConnectOptions,
        expected_fingerprint: Option<String>,
        jump: &ConnectOptions,
        jump_expected: Option<String>,
        timeout: Duration,
        prompter: Prompter,
    ) -> Result<(Self, String, String), SshError> {
        let (bastion, jump_fp) = Self::connect_with(jump, jump_expected, timeout, prompter.clone())
            .await
            .map_err(|e| match e {
                SshError::HostKeyMismatch { expected, actual } => {
                    SshError::JumpHostKeyMismatch { expected, actual }
                }
                other => other,
            })?;

        let channel = tokio::time::timeout(
            timeout,
            bastion.handle.channel_open_direct_tcpip(
                opts.host.host.clone(),
                opts.host.port as u32,
                "127.0.0.1",
                0,
            ),
        )
        .await
        .map_err(|_| {
            SshError::ConnectTimeout(format!(
                "经跳板连 {}:{} 时开通道超时",
                opts.host.host, opts.host.port
            ))
        })?
        .map_err(|e| {
            SshError::Protocol(format!(
                "跳板机无法连到 {}:{}：{e}",
                opts.host.host, opts.host.port
            ))
        })?;
        let stream = channel.into_stream();

        let (handler, seen, routes) =
            new_handler(expected_fingerprint.clone(), forward_endpoint(opts));
        let connected = tokio::time::timeout(
            timeout,
            client::connect_stream(ssh_config(), stream, handler),
        )
        .await
        .map_err(|_| {
            SshError::ConnectTimeout(format!("经跳板连 {}:{}", opts.host.host, opts.host.port))
        })?;

        let mut session = match connected {
            Ok(h) => h,
            Err(err) => {
                return Err(handshake_error(
                    expected_fingerprint.as_ref(),
                    &seen,
                    err,
                    &format!("{}:{}", opts.host.host, opts.host.port),
                    "经跳板连接",
                ))
            }
        };
        let fingerprint = fp_now(&seen);
        authenticate(&mut session, opts, &prompter).await?;

        Ok((
            Self {
                handle: session,
                remote_routes: routes,
                _chain: vec![bastion],
                forward_agent: opts.forward_agent,
            },
            fingerprint,
            jump_fp,
        ))
    }

    /// 经任意多跳建连：`hops` 从第一跳排到最后一跳，最终主机是 `opts`。
    ///
    /// 第 N 跳是从第 N-1 跳上开一条 direct-tcpip 通道连过去的；第一跳直连。
    /// 返回 `(最终会话, 最终主机指纹, 每一跳的指纹)`——链路上每一台都记指纹，
    /// 少记一台，下次再连同一台就又得重新信任一遍。
    ///
    /// 跳板机自己也可能要 OTP（堡垒机几乎都是这种），所以应答通道只设一个、全链共用；
    /// 报错时会带上是第几跳，两跳以上时只说「跳板机失败」等于没说。
    pub async fn connect_via_chain_with(
        opts: &ConnectOptions,
        expected_fingerprint: Option<String>,
        hops: &[ConnectOptions],
        hop_fingerprints: &[Option<String>],
        timeout: Duration,
        prompter: Prompter,
    ) -> Result<(Self, String, Vec<String>), SshError> {
        let mut chain: Vec<SshSession> = Vec::new();
        let mut hop_fps: Vec<String> = Vec::new();

        for (i, hop) in hops.iter().enumerate() {
            let index = i + 1;
            let expected = hop_fingerprints.get(i).cloned().flatten();
            let linked = match chain.last() {
                None => Self::connect_with(hop, expected, timeout, prompter.clone()).await,
                Some(prev) => {
                    Self::connect_over(prev, hop, expected, timeout, prompter.clone()).await
                }
            };
            match linked {
                Ok((session, fp)) => {
                    chain.push(session);
                    hop_fps.push(fp);
                }
                Err(err) => return Err(as_hop_error(index, hop, err)),
            }
        }

        let linked = match chain.last() {
            None => Self::connect_with(opts, expected_fingerprint, timeout, prompter.clone()).await,
            Some(prev) => {
                Self::connect_over(prev, opts, expected_fingerprint, timeout, prompter.clone())
                    .await
            }
        };
        // 最终主机不包成「第 N 跳」：它是目标本身，错误文本要能被界面照旧判成
        // HOSTKEY_CHANGED / 认证失败，不能混进跳板机的口径里。
        let (mut session, fingerprint) = linked?;

        // 前面的会话整体交给最终会话持有；从最近一跳开始放，宿主先断、通道后断。
        session._chain = chain.into_iter().rev().collect();
        Ok((session, fingerprint, hop_fps))
    }

    /// 不经跳板的多跳便捷版（`hops` 为空时等价于直连）。
    pub async fn connect_via_chain(
        opts: &ConnectOptions,
        expected_fingerprint: Option<String>,
        hops: &[ConnectOptions],
        hop_fingerprints: &[Option<String>],
        timeout: Duration,
    ) -> Result<(Self, String, Vec<String>), SshError> {
        Self::connect_via_chain_with(
            opts,
            expected_fingerprint,
            hops,
            hop_fingerprints,
            timeout,
            no_prompter(),
        )
        .await
    }

    /// 从已建立的 `prev` 上开一条 direct-tcpip 通道，在通道里跑 `opts` 的握手与认证。
    async fn connect_over(
        prev: &SshSession,
        opts: &ConnectOptions,
        expected_fingerprint: Option<String>,
        timeout: Duration,
        prompter: Prompter,
    ) -> Result<(Self, String), SshError> {
        let channel = tokio::time::timeout(
            timeout,
            prev.handle.channel_open_direct_tcpip(
                opts.host.host.clone(),
                opts.host.port as u32,
                "127.0.0.1",
                0,
            ),
        )
        .await
        .map_err(|_| {
            SshError::ConnectTimeout(format!(
                "经上一跳连 {}:{} 时开通道超时",
                opts.host.host, opts.host.port
            ))
        })?
        .map_err(|e| {
            SshError::Protocol(format!(
                "上一跳无法连到 {}:{}：{e}",
                opts.host.host, opts.host.port
            ))
        })?;
        let stream = channel.into_stream();

        let (handler, seen, routes) =
            new_handler(expected_fingerprint.clone(), forward_endpoint(opts));
        let connected = tokio::time::timeout(
            timeout,
            client::connect_stream(ssh_config(), stream, handler),
        )
        .await
        .map_err(|_| {
            SshError::ConnectTimeout(format!("经上一跳连 {}:{}", opts.host.host, opts.host.port))
        })?;

        let mut session = match connected {
            Ok(h) => h,
            Err(err) => {
                return Err(handshake_error(
                    expected_fingerprint.as_ref(),
                    &seen,
                    err,
                    &format!("{}:{}", opts.host.host, opts.host.port),
                    "经上一跳连接",
                ))
            }
        };
        let fingerprint = fp_now(&seen);
        authenticate(&mut session, opts, &prompter).await?;

        Ok((
            Self {
                handle: session,
                remote_routes: routes,
                _chain: Vec::new(),
                forward_agent: opts.forward_agent,
            },
            fingerprint,
        ))
    }

    /// 跑一条命令，收回 stdout / stderr 与退出码。
    ///
    /// 只给「一句话就能问完」的场景用（部署公钥、探测远端有没有某个工具）；
    /// 输出会边跑边涨的东西走 shell 通道，别拿它当管道。
    pub async fn exec_capture(
        &self,
        command: &str,
        timeout: Duration,
    ) -> Result<(u32, String, String), SshError> {
        let mut channel = self
            .handle
            .channel_open_session()
            .await
            .map_err(|e| SshError::Protocol(format!("打开通道失败：{e}")))?;
        channel
            .exec(true, command.as_bytes().to_vec())
            .await
            .map_err(|e| SshError::Protocol(format!("远端拒绝执行命令：{e}")))?;
        let mut out = Vec::new();
        let mut err = Vec::new();
        let mut code = 0u32;
        loop {
            match tokio::time::timeout(timeout, channel.wait()).await {
                Ok(Some(ChannelMsg::Data { data })) => out.extend_from_slice(&data),
                Ok(Some(ChannelMsg::ExtendedData { data, .. })) => err.extend_from_slice(&data),
                Ok(Some(ChannelMsg::ExitStatus { exit_status })) => code = exit_status,
                Ok(Some(ChannelMsg::Eof)) | Ok(Some(ChannelMsg::Close)) | Ok(None) => break,
                Ok(Some(_)) => {}
                Err(_) => {
                    return Err(SshError::Protocol(format!(
                        "远端命令超时（{} 秒）",
                        timeout.as_secs()
                    )))
                }
            }
        }
        Ok((
            code,
            String::from_utf8_lossy(&out).into_owned(),
            String::from_utf8_lossy(&err).into_owned(),
        ))
    }

    /// 开一条 direct-tcpip 通道。本地/动态转发都靠它把 TCP 流接到远端目标。
    pub(crate) async fn open_direct_tcpip(
        &self,
        host: &str,
        port: u16,
        originator_address: &str,
        originator_port: u16,
    ) -> Result<Channel<client::Msg>, SshError> {
        self.handle
            .channel_open_direct_tcpip(
                host.to_string(),
                port as u32,
                originator_address.to_string(),
                originator_port as u32,
            )
            .await
            .map_err(|e| SshError::Protocol(format!("打开到 {host}:{port} 的通道失败：{e}")))
    }

    pub(crate) async fn request_remote_forward(
        &self,
        bind_host: &str,
        bind_port: u16,
    ) -> Result<u32, SshError> {
        self.handle
            .tcpip_forward(bind_host.to_string(), bind_port as u32)
            .await
            .map_err(|e| {
                SshError::Protocol(format!("让远端监听 {bind_host}:{bind_port} 失败：{e}"))
            })
    }

    pub(crate) async fn cancel_remote_forward(
        &self,
        bind_host: &str,
        bind_port: u32,
    ) -> Result<(), SshError> {
        self.handle
            .cancel_tcpip_forward(bind_host.to_string(), bind_port)
            .await
            .map_err(|e| SshError::Protocol(format!("撤销远端监听失败：{e}")))
    }

    pub(crate) fn add_remote_route(&self, route: RemoteRoute) {
        self.remote_routes
            .lock()
            .expect("remote_routes 锁中毒")
            .push(route);
    }

    pub(crate) fn remove_remote_route(&self, bind_port: u32) {
        self.remote_routes
            .lock()
            .expect("remote_routes 锁中毒")
            .retain(|r| r.bind_port != bind_port);
    }

    /// 开一个 PTY 会话，之后由后台任务负责双向搬运。
    pub async fn open_shell(
        &self,
        pty: PtySize,
        out: UnboundedSender<ShellEvent>,
        mut input: UnboundedReceiver<ShellCommand>,
    ) -> Result<(), SshError> {
        let channel = self
            .handle
            .channel_open_session()
            .await
            .map_err(|e| SshError::Protocol(e.to_string()))?;

        channel
            .request_pty(true, "xterm-256color", pty.cols, pty.rows, 0, 0, &[])
            .await
            .map_err(|e| SshError::Protocol(e.to_string()))?;
        if self.forward_agent {
            // 服务器不认这条请求时只是回 false，不当成连接失败：
            // 转发是加成功能，缺了它终端照样能用。
            let _ = channel.agent_forward(true).await;
        }
        channel
            .request_shell(true)
            .await
            .map_err(|e| SshError::Protocol(e.to_string()))?;

        let (mut read_half, write_half) = channel.split();

        tokio::spawn(async move {
            loop {
                tokio::select! {
                    cmd = input.recv() => {
                        let Some(cmd) = cmd else { break };
                        let res = match cmd {
                            ShellCommand::Data(bytes) => write_half.data(&bytes[..]).await,
                            ShellCommand::Resize { cols, rows } => {
                                write_half.window_change(cols, rows, 0, 0).await
                            }
                            ShellCommand::Close => {
                                let _ = write_half.eof().await;
                                let _ = write_half.close().await;
                                break;
                            }
                        };
                        if let Err(err) = res {
                            let _ = out.send(ShellEvent::Error(err.to_string()));
                            break;
                        }
                    }
                    msg = read_half.wait() => {
                        // None = 通道任务已经结束（链路断了/对端把连接掐了）。
                        // 以前这里直接 break，一个事件都不发，界面就一直显示"已连接"，
                        // 用户接下来点什么都只报 session closed。断线必须让界面知道。
                        let Some(msg) = msg else {
                            let _ = out.send(ShellEvent::Closed);
                            break;
                        };
                        match msg {
                            ChannelMsg::Data { data } => {
                                let _ = out.send(ShellEvent::Output(data.to_vec()));
                            }
                            ChannelMsg::ExtendedData { data, .. } => {
                                let _ = out.send(ShellEvent::Output(data.to_vec()));
                            }
                            ChannelMsg::ExitStatus { exit_status } => {
                                let _ = out.send(ShellEvent::Exit(exit_status));
                            }
                            ChannelMsg::Eof | ChannelMsg::Close => {
                                let _ = out.send(ShellEvent::Closed);
                                break;
                            }
                            _ => {}
                        }
                    }
                    else => break,
                }
            }
        });

        Ok(())
    }

    /// 断开这条连接。只借不吞：SCP 回退要把同一个会话共享给文件面板
    ///（`Arc<SshSession>`），消费语义在这里就没人用得上了。
    pub async fn disconnect(&self) -> Result<(), SshError> {
        self.handle
            .disconnect(Disconnect::ByApplication, "", "")
            .await
            .map_err(|e| SshError::Protocol(e.to_string()))
    }
}

/// 给上层用的便捷构造。
pub fn options(
    host: impl Into<String>,
    port: Option<u16>,
    user: impl Into<String>,
    auth: AuthMethod,
) -> ConnectOptions {
    let mut h = HostId::new(host);
    if let Some(p) = port {
        h.port = p;
    }
    ConnectOptions::new(h, user, auth)
}

#[cfg(test)]
mod tests {
    use super::*;

    type Seen = Arc<Mutex<Option<String>>>;

    fn seen(v: Option<&str>) -> Seen {
        Arc::new(Mutex::new(v.map(str::to_string)))
    }

    #[test]
    fn 对面没应答就不算主机密钥变了() {
        // 端口关着 / 网络断了：一次握手都没发生，seen 是空的。
        // 这时候报「主机密钥变了 · 现 未知」等于把断线说成安全事件，
        // 还会给一颗「就是这台，信任并重连」——信任一台没应答的机器没有意义。
        let expected = "SHA256:OLD".to_string();
        let err = handshake_error(
            Some(&expected),
            &seen(None),
            russh::Error::Disconnect,
            "h:22",
            "",
        );
        assert!(err.hostkey_changed_tag().is_none(), "{err}");
        assert!(err.to_string().contains("h:22"), "{err}");
    }

    #[test]
    fn 显式给的_agent_端点优先() {
        assert_eq!(
            agent_endpoint(Some(r"\\.\pipe\custom-agent")).unwrap(),
            r"\\.\pipe\custom-agent"
        );
        // 空白串等于没给，回落到平台默认
        let fallback = agent_endpoint(Some("   "));
        #[cfg(windows)]
        assert_eq!(fallback.unwrap(), WINDOWS_AGENT_PIPE);
        #[cfg(not(windows))]
        let _ = fallback;
    }

    #[test]
    fn 没开转发就不接_agent_通道() {
        let mut opts = options(
            "h",
            Some(22),
            "u",
            AuthMethod::Password {
                password: "x".into(),
            },
        );
        assert_eq!(forward_endpoint(&opts), None);
        opts.forward_agent = true;
        opts.auth = AuthMethod::Agent {
            socket: Some(r"\\.\pipe\explicit".into()),
        };
        // 转发端点跟着认证端点走：远端拿到的钥匙集合要和进来时那套一致
        assert_eq!(
            forward_endpoint(&opts).as_deref(),
            Some(r"\\.\pipe\explicit")
        );
    }

    #[test]
    fn 某一跳失败会报出是第几跳() {
        let hop = options("bastion2", Some(2222), "ops", AuthMethod::Interactive);
        let err = as_hop_error(
            2,
            &hop,
            SshError::HostKeyMismatch {
                expected: "SHA256:OLD".into(),
                actual: "SHA256:NEW".into(),
            },
        );
        match &err {
            SshError::HopHostKeyMismatch {
                index,
                hop,
                expected,
                ..
            } => {
                assert_eq!(*index, 2);
                assert_eq!(hop, "bastion2:2222");
                assert_eq!(expected, "SHA256:OLD");
            }
            other => panic!("该报第 2 跳密钥变更，实际是 {other:?}"),
        }
        // 文案里带得上第几跳与地址，用户才找得到是哪台
        assert!(err.to_string().contains("第 2 跳"), "{err}");
        assert!(err.to_string().contains("bastion2:2222"), "{err}");

        let auth = as_hop_error(3, &hop, SshError::AuthFailed("密码被拒绝".into()));
        assert_eq!(
            auth,
            SshError::HopFailed {
                index: 3,
                hop: "bastion2:2222".into(),
                detail: "认证失败：密码被拒绝".into(),
            }
        );
        // 已经是跳板口径的错误不再套一层，否则文案里会出现两个「第 N 跳」
        let again = as_hop_error(
            1,
            &hop,
            SshError::HopFailed {
                index: 2,
                hop: "b:22".into(),
                detail: "x".into(),
            },
        );
        assert_eq!(again.to_string().matches("第 ").count(), 1, "{again}");
    }
}
