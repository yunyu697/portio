//! 端口转发：本地、远程、动态 SOCKS。
//!
//! 这一层只碰通道和 TCP，不认界面。三条路的共同点都是把一条 SSH
//! `direct-tcpip` 通道和一条本地 TCP 流对接起来：
//! - 本地转发：本机监听 → 远端目标；
//! - 远程转发：远端监听 → 本机目标；
//! - 动态转发：本机 SOCKS5 监听，按客户端请求决定远端目标。
//!
//! 绑定成功后才返回 `ForwardRuntime`，里面带真实端口（请求 0 时由系统/服务器分配）。

use std::sync::Arc;

use tokio::io::{copy_bidirectional, AsyncReadExt, AsyncWriteExt};
use tokio::net::{TcpListener, TcpStream};
use tokio::sync::watch;
use tokio::task::JoinHandle;

use crate::client::{RemoteRoute, SshSession};
use crate::SshError;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ForwardKind {
    Local,
    Remote,
    Dynamic,
}

impl ForwardKind {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Local => "local",
            Self::Remote => "remote",
            Self::Dynamic => "dynamic",
        }
    }
}

#[derive(Debug, Clone)]
pub struct ForwardSpec {
    pub kind: ForwardKind,
    /// 本地转发是 127.0.0.1；远程转发是远端监听地址（0.0.0.0 表示所有网卡）。
    pub bind_host: String,
    pub bind_port: u16,
    /// 本地/远程转发的目标；动态转发不需要。
    pub target_host: String,
    pub target_port: u16,
}

#[derive(Debug, Clone)]
pub struct ForwardInfo {
    pub kind: ForwardKind,
    pub bind_host: String,
    /// 实际监听端口。请求 0 时这里不是 0。
    pub bind_port: u16,
    pub target_host: String,
    pub target_port: u16,
}

struct RemoteStop {
    session: Arc<SshSession>,
    bind_host: String,
    bind_port: u32,
}

/// 一条正在运行的转发。`stop()` 之后监听/远端请求都会撤掉。
pub struct ForwardRuntime {
    pub info: ForwardInfo,
    stop: watch::Sender<bool>,
    task: Option<JoinHandle<()>>,
    remote: Option<RemoteStop>,
}

impl ForwardRuntime {
    pub async fn stop(mut self) {
        let _ = self.stop.send(true);
        if let Some(task) = self.task.take() {
            // 监听循环没有半条连接要收尾，直接 abort 比等它下一次 accept 更快。
            task.abort();
        }
        if let Some(remote) = self.remote.take() {
            // 服务器不回 cancel 时不能让「停止」永远转圈；三秒后本地照样把条目删掉。
            let _ = tokio::time::timeout(
                std::time::Duration::from_secs(3),
                remote
                    .session
                    .cancel_remote_forward(&remote.bind_host, remote.bind_port),
            )
            .await;
            remote.session.remove_remote_route(remote.bind_port);
        }
    }
}

fn clean(s: &str) -> String {
    s.trim().to_string()
}

/// 启动一条转发。绑定/远端请求失败会直接返回错误，不会留下半开监听。
pub async fn start_forward(
    session: Arc<SshSession>,
    spec: ForwardSpec,
) -> Result<ForwardRuntime, SshError> {
    let bind_host = if spec.bind_host.trim().is_empty() {
        "127.0.0.1".to_string()
    } else {
        clean(&spec.bind_host)
    };
    let target_host = clean(&spec.target_host);

    match spec.kind {
        ForwardKind::Local => {
            if target_host.is_empty() {
                return Err(SshError::Protocol("本地转发的目标主机是空的".into()));
            }
            if spec.target_port == 0 {
                return Err(SshError::Protocol("本地转发的目标端口不能是 0".into()));
            }
            start_listener(
                session,
                bind_host,
                spec.bind_port,
                target_host,
                spec.target_port,
                false,
            )
            .await
        }
        ForwardKind::Dynamic => {
            start_listener(session, bind_host, spec.bind_port, String::new(), 0, true).await
        }
        ForwardKind::Remote => {
            if bind_host.is_empty() {
                return Err(SshError::Protocol("远程转发的监听地址是空的".into()));
            }
            if target_host.is_empty() || spec.target_port == 0 {
                return Err(SshError::Protocol(
                    "远程转发缺少本机目标（主机和端口都要）".into(),
                ));
            }
            start_remote(
                session,
                bind_host,
                spec.bind_port,
                target_host,
                spec.target_port,
            )
            .await
        }
    }
}

async fn start_listener(
    session: Arc<SshSession>,
    bind_host: String,
    bind_port: u16,
    target_host: String,
    target_port: u16,
    dynamic: bool,
) -> Result<ForwardRuntime, SshError> {
    let listener = TcpListener::bind((bind_host.as_str(), bind_port))
        .await
        .map_err(|e| SshError::Protocol(format!("监听 {bind_host}:{bind_port} 失败：{e}")))?;
    let actual_port = listener
        .local_addr()
        .map_err(|e| SshError::Protocol(format!("读取监听地址失败：{e}")))?
        .port();

    let (stop_tx, mut stop_rx) = watch::channel(false);
    let conn_tx = stop_tx.clone();
    let kind = if dynamic {
        ForwardKind::Dynamic
    } else {
        ForwardKind::Local
    };
    let info = ForwardInfo {
        kind,
        bind_host,
        bind_port: actual_port,
        target_host: target_host.clone(),
        target_port,
    };

    let task = tokio::spawn(async move {
        loop {
            tokio::select! {
                _ = stop_rx.changed() => break,
                accepted = listener.accept() => {
                    let Ok((stream, peer)) = accepted else { break };
                    let session = session.clone();
                    let target_host = target_host.clone();
                    let mut conn_stop = conn_tx.subscribe();
                    tokio::spawn(async move {
                        // 停止转发要连已经接上的连接一起断；只停监听会让旧隧道继续跑。
                        let work = async {
                            if dynamic {
                                let _ = serve_socks(stream, peer, session).await;
                            } else {
                                let _ = bridge_local(stream, peer, session, target_host, target_port).await;
                            }
                        };
                        tokio::select! {
                            _ = conn_stop.wait_for(|v| *v) => {}
                            _ = work => {}
                        }
                    });
                }
            }
        }
    });

    Ok(ForwardRuntime {
        info,
        stop: stop_tx,
        task: Some(task),
        remote: None,
    })
}

async fn start_remote(
    session: Arc<SshSession>,
    bind_host: String,
    bind_port: u16,
    target_host: String,
    target_port: u16,
) -> Result<ForwardRuntime, SshError> {
    let actual_port = session
        .request_remote_forward(&bind_host, bind_port)
        .await?;
    if actual_port == 0 {
        return Err(SshError::Protocol("服务器没有返回远程监听端口".into()));
    }
    session.add_remote_route(RemoteRoute {
        bind_host: bind_host.clone(),
        bind_port: actual_port,
        target_host: target_host.clone(),
        target_port,
    });

    let (stop_tx, _stop_rx) = watch::channel(false);
    Ok(ForwardRuntime {
        info: ForwardInfo {
            kind: ForwardKind::Remote,
            bind_host: bind_host.clone(),
            bind_port: actual_port as u16,
            target_host,
            target_port,
        },
        stop: stop_tx,
        task: None,
        remote: Some(RemoteStop {
            session,
            bind_host,
            bind_port: actual_port,
        }),
    })
}

async fn bridge_local(
    mut stream: TcpStream,
    peer: std::net::SocketAddr,
    session: Arc<SshSession>,
    target_host: String,
    target_port: u16,
) -> Result<(), SshError> {
    let channel = session
        .open_direct_tcpip(
            &target_host,
            target_port,
            &peer.ip().to_string(),
            peer.port(),
        )
        .await?;
    let mut channel = channel.into_stream();
    copy_bidirectional(&mut stream, &mut channel)
        .await
        .map_err(|e| SshError::Protocol(format!("转发数据失败：{e}")))?;
    Ok(())
}

// ---------- SOCKS5 ----------

const SOCKS_VERSION: u8 = 5;
const SOCKS_CONNECT: u8 = 1;
const SOCKS_NO_AUTH: u8 = 0;
const SOCKS_CMD_NOT_SUPPORTED: u8 = 7;
const SOCKS_ADDR_NOT_SUPPORTED: u8 = 8;
const SOCKS_GENERAL_FAILURE: u8 = 1;

#[derive(Debug, PartialEq, Eq)]
struct SocksRequest {
    host: String,
    port: u16,
}

async fn serve_socks(
    mut stream: TcpStream,
    peer: std::net::SocketAddr,
    session: Arc<SshSession>,
) -> Result<(), SshError> {
    // 选认证方式：只接受「无需认证」，其余一律回绝。
    let mut head = [0u8; 2];
    stream
        .read_exact(&mut head)
        .await
        .map_err(|e| SshError::Protocol(format!("读 SOCKS 握手失败：{e}")))?;
    if head[0] != SOCKS_VERSION || head[1] == 0 {
        return Ok(());
    }
    let mut methods = vec![0u8; head[1] as usize];
    stream
        .read_exact(&mut methods)
        .await
        .map_err(|e| SshError::Protocol(format!("读 SOCKS 方法失败：{e}")))?;
    if !methods.contains(&SOCKS_NO_AUTH) {
        let _ = stream.write_all(&[SOCKS_VERSION, 0xFF]).await;
        return Ok(());
    }
    stream
        .write_all(&[SOCKS_VERSION, SOCKS_NO_AUTH])
        .await
        .map_err(|e| SshError::Protocol(format!("回 SOCKS 握手失败：{e}")))?;

    // 请求行：VER CMD RSV ATYP，然后按 ATYP 读地址和 2 字节端口。
    let mut req = [0u8; 4];
    stream
        .read_exact(&mut req)
        .await
        .map_err(|e| SshError::Protocol(format!("读 SOCKS 请求失败：{e}")))?;
    if req[0] != SOCKS_VERSION {
        return Ok(());
    }
    let mut tail = Vec::new();
    let mut pre_read = false;
    match req[3] {
        1 => tail.resize(4 + 2, 0),
        3 => {
            let mut len = [0u8; 1];
            stream
                .read_exact(&mut len)
                .await
                .map_err(|e| SshError::Protocol(format!("读 SOCKS 域名长度失败：{e}")))?;
            tail.push(len[0]);
            tail.resize(1 + len[0] as usize + 2, 0);
            // 长度字节已经在手上，后面只补「域名 + 端口」，不能把整段重读一遍
            stream
                .read_exact(&mut tail[1..])
                .await
                .map_err(|e| SshError::Protocol(format!("读 SOCKS 目标失败：{e}")))?;
            pre_read = true;
        }
        4 => tail.resize(16 + 2, 0),
        _ => {
            send_socks_reply(&mut stream, SOCKS_ADDR_NOT_SUPPORTED).await?;
            return Ok(());
        }
    }
    if !pre_read {
        stream
            .read_exact(&mut tail)
            .await
            .map_err(|e| SshError::Protocol(format!("读 SOCKS 目标失败：{e}")))?;
    }
    let mut full = Vec::with_capacity(4 + tail.len());
    full.extend_from_slice(&req);
    full.extend_from_slice(&tail);
    let parsed = match parse_socks_request(&full) {
        Ok(parsed) => parsed,
        Err(code) => {
            send_socks_reply(&mut stream, code).await?;
            return Ok(());
        }
    };
    if req[1] != SOCKS_CONNECT {
        send_socks_reply(&mut stream, SOCKS_CMD_NOT_SUPPORTED).await?;
        return Ok(());
    }

    let channel = match session
        .open_direct_tcpip(
            &parsed.host,
            parsed.port,
            &peer.ip().to_string(),
            peer.port(),
        )
        .await
    {
        Ok(channel) => channel,
        Err(_) => {
            send_socks_reply(&mut stream, SOCKS_GENERAL_FAILURE).await?;
            return Ok(());
        }
    };
    // BND.ADDR 固定 0.0.0.0:0：客户端只关心「通了」，真实出口地址对它没意义。
    send_socks_reply(&mut stream, 0).await?;
    let mut channel = channel.into_stream();
    copy_bidirectional(&mut stream, &mut channel)
        .await
        .map_err(|e| SshError::Protocol(format!("SOCKS 转发失败：{e}")))?;
    Ok(())
}

async fn send_socks_reply(stream: &mut TcpStream, code: u8) -> Result<(), SshError> {
    let reply = [SOCKS_VERSION, code, 0, 1, 0, 0, 0, 0, 0, 0];
    stream
        .write_all(&reply)
        .await
        .map_err(|e| SshError::Protocol(format!("回 SOCKS 结果失败：{e}")))
}

/// 解析完整的 SOCKS5 CONNECT 请求（4 字节头 + 地址 + 2 字节端口）。
/// 返回错误码时直接用 SOCKS 的 reply code：8 地址类型不支持 / 7 命令不支持。
fn parse_socks_request(buf: &[u8]) -> Result<SocksRequest, u8> {
    if buf.len() < 7 || buf[0] != SOCKS_VERSION {
        return Err(SOCKS_GENERAL_FAILURE);
    }
    if buf[1] != SOCKS_CONNECT {
        return Err(SOCKS_CMD_NOT_SUPPORTED);
    }
    let (host, port_at) = match buf[3] {
        1 => {
            if buf.len() < 10 {
                return Err(SOCKS_GENERAL_FAILURE);
            }
            (format!("{}.{}.{}.{}", buf[4], buf[5], buf[6], buf[7]), 8)
        }
        3 => {
            let len = buf.get(4).copied().ok_or(SOCKS_GENERAL_FAILURE)? as usize;
            if len == 0 || buf.len() < 5 + len + 2 {
                return Err(SOCKS_GENERAL_FAILURE);
            }
            (
                String::from_utf8_lossy(&buf[5..5 + len]).to_string(),
                5 + len,
            )
        }
        4 => {
            if buf.len() < 22 {
                return Err(SOCKS_GENERAL_FAILURE);
            }
            let mut parts = Vec::with_capacity(8);
            for chunk in buf[4..20].chunks(2) {
                parts.push(format!("{:x}", u16::from_be_bytes([chunk[0], chunk[1]])));
            }
            (parts.join(":"), 20)
        }
        _ => return Err(SOCKS_ADDR_NOT_SUPPORTED),
    };
    let port = u16::from_be_bytes([buf[port_at], buf[port_at + 1]]);
    if port == 0 {
        return Err(SOCKS_GENERAL_FAILURE);
    }
    Ok(SocksRequest { host, port })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn socks_ipv4_request_is_parsed() {
        let req = [5, 1, 0, 1, 10, 0, 0, 8, 0, 80];
        assert_eq!(
            parse_socks_request(&req),
            Ok(SocksRequest {
                host: "10.0.0.8".into(),
                port: 80
            })
        );
    }

    #[test]
    fn socks_domain_and_port_are_parsed() {
        let req = [5, 1, 0, 3, 3, b'd', b'b', b'1', 0x1f, 0x90];
        assert_eq!(
            parse_socks_request(&req),
            Ok(SocksRequest {
                host: "db1".into(),
                port: 8080
            })
        );
    }

    #[test]
    fn socks_ipv6_request_is_parsed() {
        let mut req = vec![5, 1, 0, 4];
        req.extend_from_slice(&[0x20, 0x01, 0x0d, 0xb8, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1]);
        req.extend_from_slice(&[0, 22]);
        assert_eq!(
            parse_socks_request(&req),
            Ok(SocksRequest {
                host: "2001:db8:0:0:0:0:0:1".into(),
                port: 22
            })
        );
    }

    #[test]
    fn socks_bad_command_and_address_type_keep_their_reply_codes() {
        assert_eq!(
            parse_socks_request(&[5, 2, 0, 1, 1, 2, 3, 4, 0, 80]),
            Err(7)
        );
        assert_eq!(parse_socks_request(&[5, 1, 0, 9, 0, 0, 80]), Err(8));
        assert_eq!(
            parse_socks_request(&[4, 1, 0, 1, 1, 2, 3, 4, 0, 80]),
            Err(1)
        );
    }

    #[test]
    fn socks_zero_port_is_rejected() {
        let req = [5, 1, 0, 1, 127, 0, 0, 1, 0, 0];
        assert_eq!(parse_socks_request(&req), Err(1));
    }
}
