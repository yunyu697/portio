//! russh 之上的薄封装：连接、认证、开 PTY、双向数据。
//!
//! 设计原则：这一层只做协议，不碰 UI、不碰配置存储路径——存储由调用方传进来，
//! 这样 `portio-ssh` 可以独立被 CLI 或测试驱动。

use std::sync::{Arc, Mutex};
use std::time::Duration;

use russh::client::{self, Handle};
use russh::keys::ssh_key::{HashAlg, PublicKey};
use russh::keys::{load_secret_key, PrivateKeyWithHashAlg};
use russh::{Channel, ChannelMsg, Disconnect};
use tokio::io::copy_bidirectional;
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

pub(crate) struct Handler {
    /// 之前记录过的指纹。None 表示首次连接，走 TOFU。
    expected: Option<String>,
    /// 握手过程中看到的指纹，无论成功失败都记下来，好让上层落盘或报"密钥变了"。
    seen: SeenFingerprint,
    /// 远程转发的路由表。连接建立后还能增删，所以用共享锁而不是拷一份进 Handler。
    remote_routes: RemoteRoutes,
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

pub struct SshSession {
    /// SFTP 走同一条连接、另开一条 channel——所以句柄要给同 crate 的 `sftp` 模块用。
    pub(crate) handle: Handle<Handler>,
    /// 远程转发的路由表，和 Handler 里是同一份。
    pub(crate) remote_routes: RemoteRoutes,
    /// 走跳板机时，这里抓着跳板机那条会话。通道是建在它上面的，
    /// 它一旦被 drop，最终主机的连接也会跟着断。
    _jump: Option<Box<SshSession>>,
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

fn new_handler(expected: Option<String>) -> (Handler, SeenFingerprint, RemoteRoutes) {
    let seen = Arc::new(Mutex::new(None));
    let routes = Arc::new(Mutex::new(Vec::new()));
    (
        Handler {
            expected,
            seen: seen.clone(),
            remote_routes: routes.clone(),
        },
        seen,
        routes,
    )
}

async fn authenticate(handle: &mut Handle<Handler>, opts: &ConnectOptions) -> Result<(), SshError> {
    match &opts.auth {
        AuthMethod::Password { password } => {
            let res = handle
                .authenticate_password(&opts.user, password.as_str())
                .await
                .map_err(|e| SshError::AuthFailed(e.to_string()))?;
            if !res.success() {
                return Err(SshError::AuthFailed("密码被拒绝".into()));
            }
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

impl SshSession {
    /// 建连 + 认证。返回会话和本次握手看到的主机指纹，指纹由调用方决定怎么存。
    pub async fn connect(
        opts: &ConnectOptions,
        expected_fingerprint: Option<String>,
        timeout: Duration,
    ) -> Result<(Self, String), SshError> {
        let (handler, seen, routes) = new_handler(expected_fingerprint.clone());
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
        authenticate(&mut session, opts).await?;

        Ok((
            Self {
                handle: session,
                remote_routes: routes,
                _jump: None,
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
        let (bastion, jump_fp) =
            Self::connect(jump, jump_expected, timeout)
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

        let (handler, seen, routes) = new_handler(expected_fingerprint.clone());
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
        authenticate(&mut session, opts).await?;

        Ok((
            Self {
                handle: session,
                remote_routes: routes,
                _jump: Some(Box::new(bastion)),
            },
            fingerprint,
            jump_fp,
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
    ConnectOptions {
        host: h,
        user: user.into(),
        auth,
    }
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
    fn 真换了密钥照样报成密钥变更() {
        let expected = "SHA256:OLD".to_string();
        let err = handshake_error(
            Some(&expected),
            &seen(Some("SHA256:NEW")),
            russh::Error::Disconnect,
            "h:22",
            "",
        );
        match err {
            SshError::HostKeyMismatch {
                expected: e,
                actual,
            } => {
                assert_eq!(e, "SHA256:OLD");
                assert_eq!(actual, "SHA256:NEW");
            }
            other => panic!("该报密钥变更，实际是 {other:?}"),
        }
    }
}
