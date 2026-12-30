//! SFTP 文件传输：目录列举、上传、下载。
//!
//! 和大文件打交道时最忌讳"整个读进内存"——这里一律按 32KB 分块流式搬运，
//! 并每块回一次进度，界面才能在传输队列里画进度条。

use std::collections::BTreeMap;
use std::io::SeekFrom;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicU64, AtomicUsize, Ordering};
use std::sync::Arc;
use std::time::{Duration, Instant};

use russh_sftp::client::error::Error as SftpError;
use russh_sftp::client::fs::File;
use russh_sftp::client::SftpSession;
use russh_sftp::protocol::{FileAttributes, OpenFlags};
use tokio::io::{AsyncReadExt, AsyncSeekExt, AsyncWriteExt};
use tokio::sync::{mpsc, Mutex as AsyncMutex, Notify};
use tokio::task::JoinSet;

use crate::resume::Resume;
use crate::{SshError, SshSession};

/// 没装 sftp-server 时对端不会回版本包，客户端只能干等到超时。
/// 把这句话留成常量，错误文案才不会在几处实现里各写一版。
pub const NO_SFTP_SERVER: &str = "服务器没有响应 SFTP 子系统：这台主机多半没装 sftp-server\
（OpenWrt/dropbear：apk add openssh-sftp-server；Debian/Ubuntu：apt install openssh-sftp-server）。终端连接不受影响。";

/// 一次 SFTP 读/写带多少字节。
///
/// 32 KB 时每片就是一次往返：本机回环 RTT 极低，1 MB/s 能跑到 0.98 MB/s（那时是闸限的）；
/// 真机远端点 RTT 30–100 ms 时，32 KB 一片的天然上限只有 0.32–1 MB/s，闸设再高也打不满。
/// 128 KB 把往返次数降到 1/4；256 KB 再降一半，闸的语义（令牌桶）一点没变。
///
/// 256 KB 是**上限**，不是拍出来的：`russh-sftp` 的默认单包 262144 B 里要扣掉 9 B 头
/// （type 1 + id 4 + data_len 4），一次 READ 最多带回 262135 B。再往上写，
/// 多出来的字节只会被切成第二趟往返，白等一个 RTT。
///
/// 实测（Alpha8，本机延迟垫片，4 MB 一份，见 `docs/split-bench.json`）：
/// 30 ms 时 128/256 KB 持平（3.18 MB/s），50 ms 1.99→2.65，100 ms 0.88→1.45；
/// 垫片自己每片还有 30–40 ms 的固定开销，真链路只会更接近「按 RTT 翻倍」。
///
/// 依旧不是终点：一条 READ 在飞时，绝对天花板就是 `分片 / RTT`。
/// 50 ms 下 256 KB 也只有 5 MB/s 出头——这一段由读前取（`prefetch_depth`）补，
/// 已经不是靠继续加大分片了。
///
/// SCP 回退通道也用这一档（`scp.rs` 里 `use crate::sftp::CHUNK_SIZE`）：
/// 两条通道分片一致，限速的停顿时机才一致，用户不会出现「换条通道速度就变」。
pub(crate) const CHUNK_SIZE: usize = 256 * 1024;

/// 运行时改写过的分片字节数（0 = 用默认 `CHUNK_SIZE`）。
///
/// 这是留给 e2e 的测量口：128 KB 与 256 KB 在高 RTT 下到底差多少，
/// 只有同一份二进制在两个档位各跑一遍才量得准；重编两次会把构建噪声混进结果。
static CHUNK_OVERRIDE: AtomicUsize = AtomicUsize::new(0);

/// 只给 e2e 用的开关：跳过 rename、直接走「复制 + 删源」。
///
/// 同盘的 rename 不会失败，而跨盘的失败在自动化里造不出第二块盘——没有这个口，
/// 「复制后删」这条分支就只能靠人工点一次，等于没有回归。走的是正式代码路径本身。
static MOVE_FORCE_COPY: AtomicBool = AtomicBool::new(false);

/// 设置「强制走复制分支」，返回生效后的值。
pub fn set_force_copy(on: bool) -> bool {
    MOVE_FORCE_COPY.store(on, Ordering::Relaxed);
    on
}

/// 下一次读/写实际用多少字节：默认 256 KB，测试口改过就按改过的走。
pub fn chunk_size() -> usize {
    match CHUNK_OVERRIDE.load(Ordering::Relaxed) {
        0 => CHUNK_SIZE,
        n => n,
    }
}

/// 测试口：设置分片字节数，传 0 恢复默认。返回值是生效后的值。
///
/// 范围夹在 32 KB..1 MB：比 32 KB 小没必要（Alpha5 已量过更差），
/// 比 1 MB 大只是把每次停顿拉长，也顶不住多数服务端的 `max_read_len`。
pub fn set_chunk_size(n: usize) -> usize {
    let v = if n == 0 {
        0
    } else {
        n.clamp(32 * 1024, 1024 * 1024)
    };
    CHUNK_OVERRIDE.store(v, Ordering::Relaxed);
    chunk_size()
}

/// 默认同时在飞的读片数。1 = 一片读完才发下一片的 READ（老行为）。
///
/// 一条 READ 在飞时吞吐天花板就是 `分片 / RTT`，256 KB / 100 ms 只有 2.5 MB/s。
/// 读前取把请求先排队再走：服务端（OpenSSH 的 sftp-server 是单线程）读完一片时，
/// 下一片请求已经在它手上了，RTT 的空等从每片一次压成每批一次。
///
/// 实测（本机延迟垫片，4 MB，256 KB 一片，深度 1/3/4/6）：100 ms 下 1.77 / 1.99 /
/// 1.99 / 2.65 MB/s，30 ms 下 5.30 / 5.30 / 5.30 / 7.94 MB/s——3、4 那两档跟 1 没差别，
/// 6 才真的把片压满（垫片自己每片另有 30–40 ms 固定开销，纯 RTT 下只会更明显）。
/// 每条并行段额外占一个远端句柄（部分 NAS 只给 10 个）与一片的内存，
/// 6 是「压满管道」与「不惹事」之间的档，再往上收益已经落在噪声里。
pub const DEFAULT_PREFETCH: usize = 6;

/// 运行时改写的读前取深度（0 = 用 `DEFAULT_PREFETCH`）。设置面板的「并发读片」与
/// e2e 测量口共用这一个值：一次设置，之后所有下载现取现用，不用重连。
static PREFETCH_OVERRIDE: AtomicUsize = AtomicUsize::new(0);

/// 上传同时在写的句柄数。**不跟「并发读片」这个深度走**——两个方向的最优值不一样。
///
/// 实测（本机延迟垫片，4 MB，256 KB 一片，句柄池 1 / 2 / 4 / 6）：
/// 30 ms 7.82 / 11.95 / — / 7.06 MB/s，50 ms 8.72 / 9.34 / 7.50 / —，100 ms 4.69 / 4.83 / 3.86 / 3.23。
/// 2 个句柄是唯一的非负档（30 ms 上 1.53×，50/100 ms 持平），再往上全是负收益：
/// 服务端每片要串行处理 WRITE，句柄一多就变成互相插队的随机写，还多占远端句柄配额。
/// 读者容易以为「读都能并行、写也该并行」，这里的数是反着来的，所以单独钉一个常量。
const UPLOAD_DEPTH: usize = 2;

/// 下一次下载同时在飞的读片数。
pub fn prefetch_depth() -> usize {
    match PREFETCH_OVERRIDE.load(Ordering::Relaxed) {
        0 => DEFAULT_PREFETCH,
        n => n,
    }
}

/// 设置读前取深度（0 = 恢复默认），返回生效后的值。设置面板的「并发读片」和 e2e 测量口都走这里。
///
/// 夹在 1..=8：1 是串行（对照组），8 以上远端句柄配额先撑不住。
pub fn set_prefetch_depth(n: usize) -> usize {
    let v = if n == 0 { 0 } else { n.clamp(1, 8) };
    PREFETCH_OVERRIDE.store(v, Ordering::Relaxed);
    prefetch_depth()
}

/// SFTP 通道的建立入口挂在会话上——同一个 SSH 连接上可以同时跑终端和文件传输。
impl SshSession {
    pub async fn open_sftp(&self) -> Result<Sftp, SshError> {
        self.open_sftp_ex(true).await
    }

    /// `with_lister`：是否顺手开第二条只做列举的子系统通道。
    ///
    /// 文件面板要（上万文件的目录得按批读，首屏才不用等整棵目录读完）；
    /// 单条传输不要（传输自己那条通道就够，多开一条等于让远端多起一个 sftp-server）。
    async fn open_sftp_ex(&self, with_lister: bool) -> Result<Sftp, SshError> {
        let channel = self
            .handle
            .channel_open_session()
            .await
            .map_err(|e| SshError::Protocol(e.to_string()))?;
        // RFC 4254：必须先在会话通道上请求 sftp 子系统，服务端才会拉起 sftp-server。
        // 漏掉这一步直接发 FXP_INIT，对端不会回版本包，只会干等到请求超时，
        // 前端再把那条 Timeout 误判成"网络不可达"。
        channel.request_subsystem(true, "sftp").await.map_err(|e| {
            SshError::Protocol(format!("请求 SFTP 子系统被拒绝：{e}。{NO_SFTP_SERVER}"))
        })?;
        // 版本协商也设上限：有的实现（dropbear 缺 sftp-server 时）会收下子系统请求却不拉起进程，
        // 于是 FXP_INIT 发出去没人应答。不设上限就会卡到天荒地老。
        let session = tokio::time::timeout(
            Duration::from_secs(8),
            SftpSession::new(channel.into_stream()),
        )
        .await
        .map_err(|_| SshError::Protocol(NO_SFTP_SERVER.into()))?
        .map_err(|e| SshError::Protocol(format!("打开 SFTP 失败：{e}")))?;
        let lister = if with_lister {
            self.open_listing_session().await
        } else {
            None
        };
        Ok(Sftp {
            inner: session,
            lister,
            cancel: None,
            job_cancel: None,
            pause: None,
        })
    }

    /// 第二条子系统通道，只用来 opendir/readdir。
    ///
    /// 打不开就当没有（返回 `None`）：有的服务端限子系统路数，也有的 NAS 只给一条。
    /// 那时列举退回「一次读完」的老路——慢一点，但不会连列表都打不开。
    async fn open_listing_session(&self) -> Option<Arc<russh_sftp::client::RawSftpSession>> {
        let channel = self.handle.channel_open_session().await.ok()?;
        channel.request_subsystem(true, "sftp").await.ok()?;
        let raw = Arc::new(russh_sftp::client::RawSftpSession::new(
            channel.into_stream(),
        ));
        tokio::time::timeout(Duration::from_secs(8), raw.init())
            .await
            .ok()?
            .ok()?;
        Some(raw)
    }

    /// 单条传输开通道用这个：并发开子系统时，个别服务端会漏答一次版本协商
    /// （paramiko / 部分 NAS 实测），重开一条就能过。
    /// 只对「没有响应 SFTP 子系统」重试，真没装 sftp-server 的主机不至于被拖两遍 8 秒。
    pub async fn open_sftp_for_transfer(&self) -> Result<Sftp, SshError> {
        match self.open_sftp().await {
            Ok(sftp) => Ok(sftp),
            Err(err) => {
                if !err.to_string().contains("没有响应 SFTP 子系统") {
                    return Err(err);
                }
                tokio::time::sleep(Duration::from_millis(150)).await;
                self.open_sftp().await
            }
        }
    }
}

fn err(context: &str, e: SftpError) -> SshError {
    let raw = e.to_string();
    // 连接被对端/链路掐掉时，russh-sftp 只会回一句 "session closed"，
    // 界面照抄出来用户看不懂，也不知道该干什么。这里补一句人话。
    if raw.contains("session closed") || raw.contains("disconnected") {
        return SshError::Protocol(format!("{context}：连接已断开（重新连接后重试）"));
    }
    SshError::Protocol(format!("{context}：{raw}"))
}

/// 远端目录项：名字、大小、修改时间，外加权限位。
#[derive(Debug, Clone)]
pub struct RemoteEntry {
    pub name: String,
    pub path: String,
    pub is_dir: bool,
    pub size: u64,
    /// 修改时间（秒），0 表示服务器没给
    pub modified: i64,
    /// 服务器给的权限位（POSIX mode），`None` 表示这次 readdir 没带
    pub perm: Option<u32>,
}

/// 读目录的走读器：能按批就走批，不能就一次性给完。
///
/// 存在的理由就是「首屏别等整棵目录」：`SftpSession::read_dir` 要把 EOF 读到底才返回，
/// 上万文件的目录首行就被目录规模绑死；这里每次只把服务端这一批（OpenSSH 常是 100 条）
/// 转成 `RemoteEntry` 交出去，界面先拿到就能先画。
///
/// 服务端不给第二条子系统时退 `Eager`：一次读完再一次交出，慢，但列表照样能开。
pub struct DirWalker {
    kind: WalkKind,
}

enum WalkKind {
    Batches {
        raw: Arc<russh_sftp::client::RawSftpSession>,
        path: String,
        handle: Option<String>,
        done: bool,
    },
    Eager {
        items: Option<Vec<RemoteEntry>>,
    },
}

impl DirWalker {
    async fn open(
        raw: Arc<russh_sftp::client::RawSftpSession>,
        path: &str,
    ) -> Result<Self, SshError> {
        let handle = raw
            .opendir(path.to_string())
            .await
            .map_err(|e| err("列远端目录", e))?;
        Ok(Self {
            kind: WalkKind::Batches {
                raw,
                path: path.to_string(),
                handle: Some(handle.handle),
                done: false,
            },
        })
    }

    /// 读下一批。`done = true` 表示这一批之后目录已经读完（句柄已关）。
    pub async fn next(&mut self) -> Result<(Vec<RemoteEntry>, bool), SshError> {
        let (raw, path, handle, done) = match &mut self.kind {
            WalkKind::Eager { items } => {
                return Ok((items.take().unwrap_or_default(), true));
            }
            WalkKind::Batches {
                raw,
                path,
                handle,
                done,
            } => (raw.clone(), path.clone(), handle.clone(), *done),
        };
        if done || handle.is_none() {
            Self::finish_kind(&mut self.kind).await;
            return Ok((Vec::new(), true));
        }
        match raw.readdir(handle.unwrap()).await {
            Ok(name) => {
                let mut out = Vec::with_capacity(name.files.len());
                for f in name.files {
                    if f.filename == "." || f.filename == ".." {
                        continue;
                    }
                    let attrs = f.attrs;
                    let full = join(&path, &f.filename);
                    out.push(RemoteEntry {
                        is_dir: attrs.is_dir(),
                        size: attrs.size.unwrap_or(0),
                        modified: attrs.mtime.unwrap_or(0) as i64,
                        perm: attrs.permissions,
                        path: full,
                        name: f.filename,
                    });
                }
                // 空批就是「没有更多条目了」：有的服务端在 EOF 之前先回一个空批，
                // 照旧当成「还没完」的话，走读器会原地空转——条目不再涨、done 永不置真，
                // 界面上就是永远「载入中」（2026-12-30 实测：15 条已齐、partial 卡 25 秒不落）。
                if out.is_empty() {
                    Self::finish_kind(&mut self.kind).await;
                    return Ok((Vec::new(), true));
                }
                Ok((out, false))
            }
            Err(SftpError::Status(status))
                if status.status_code == russh_sftp::protocol::StatusCode::Eof =>
            {
                Self::finish_kind(&mut self.kind).await;
                Ok((Vec::new(), true))
            }
            Err(e) => {
                Self::finish_kind(&mut self.kind).await;
                Err(err("列远端目录", e))
            }
        }
    }

    /// 读完或中途放弃都要把句柄还回去：SFTP 服务端的句柄配额很小（OpenSSH 默认 64），
    /// 漏关几次就会让后续的连接被「句柄不够」挡住。
    async fn finish_kind(kind: &mut WalkKind) {
        if let WalkKind::Batches { raw, handle, .. } = kind {
            if let Some(h) = handle.take() {
                let _ = raw.close(h).await;
            }
        }
    }

    /// 提前放弃（换目录、会话断开）。
    pub async fn cancel(&mut self) {
        Self::finish_kind(&mut self.kind).await;
    }
}

/// 远端内移动的结果。`NeedsCopy` 表示 rename 被服务端拒绝、此时**一个字节都还没动**，
/// 要不要退成「复制后删」由用户点一下决定，不在底层静默改语义。
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum MoveOutcome {
    /// 服务端 rename 直接完成（同盘一次系统调用）
    Renamed,
    /// rename 被拒后改用「复制 + 删源」完成，带复制的文件数
    Copied { files: usize },
    /// rename 被拒、未做任何改动，带服务端原话
    NeedsCopy(String),
}

/// 把 POSIX mode 排成 `ls -l` 那串：`drwxr-xr-x`。
/// 只认最常见的 rwx 三组，setuid / sticky 这些少见位统一显示成 `s` / `t`。
pub fn perm_string(perm: Option<u32>, is_dir: bool) -> String {
    let Some(mode) = perm else {
        return "—".to_string();
    };
    let mut out = String::with_capacity(10);
    out.push(if is_dir { 'd' } else { '-' });
    let bits = [
        (0o400, 'r'),
        (0o200, 'w'),
        (0o100, 'x'),
        (0o040, 'r'),
        (0o020, 'w'),
        (0o010, 'x'),
        (0o004, 'r'),
        (0o002, 'w'),
        (0o001, 'x'),
    ];
    for (bit, ch) in bits {
        out.push(if mode & bit != 0 { ch } else { '-' });
    }
    out
}

/// 改权限时只动 rwx 九位：文件类型位和 setuid/setgid/sticky 都按原值留着。
fn chmod_permissions(existing: u32, mode: u32) -> u32 {
    (existing & !0o777) | (mode & 0o777)
}

pub struct Sftp {
    inner: SftpSession,
    /// 专供目录列举的第二条子系统通道。
    ///
    /// 为什么另开一条：`SftpSession::read_dir` 是一次性读完（先 opendir、再一路 readdir
    /// 到 EOF 才返回），上万文件的目录必须把整棵树读穿才能给出第一行，首屏时延被目录规模
    /// 绑死。要「先给一页、后面接着读」就只能自己拿 `opendir`/`readdir` 按批走，
    /// 而这层接口只在 `RawSftpSession` 上公开；一条通道里的原始会话不能从 `SftpSession`
    /// 里抠出来，所以列举单独开一条。元数据与传输仍走 `inner`，行为不变。
    lister: Option<Arc<russh_sftp::client::RawSftpSession>>,
    /// 界面按下"取消"后置 true：单文件搬运也要能在半路停下，
    /// 不能只在每个文件之间看一眼标记（大文件一传半小时就取消不掉）。
    cancel: Option<Arc<AtomicBool>>,
    /// 单任务取消闸：只掐挂了这个门的那一条传输。会话级 `cancel` 是一刀切，
    /// 两道闸取或——哪个先置位都停，但同会话别的任务不受牵连。
    job_cancel: Option<Arc<AtomicBool>>,
    /// 单任务暂停：只冻住挂了这个门的这一条传输，同一会话的其它并发任务照跑。
    pause: Option<Arc<PauseGate>>,
}

/// 一条传输自己的暂停开关。`wait` 每 250ms 醒一次，顺带让取消
/// 在暂停期间也能立刻生效（否则取消要等恢复才看得见）。
pub struct PauseGate {
    paused: AtomicBool,
    wake: Notify,
}

impl PauseGate {
    pub fn new() -> Self {
        Self {
            paused: AtomicBool::new(false),
            wake: Notify::new(),
        }
    }

    pub fn set(&self, paused: bool) {
        self.paused.store(paused, Ordering::Relaxed);
        if !paused {
            self.wake.notify_waiters();
        }
    }

    pub fn is_paused(&self) -> bool {
        self.paused.load(Ordering::Relaxed)
    }

    pub async fn wait(&self) {
        while self.is_paused() {
            let _ = tokio::time::timeout(Duration::from_millis(250), self.wake.notified()).await;
        }
    }
}

impl Default for PauseGate {
    fn default() -> Self {
        Self::new()
    }
}

impl Sftp {
    /// 会话建立后把该会话的取消标记挂上来，搬运循环每 32 KB 看一次。
    pub fn set_cancel(&mut self, flag: Arc<AtomicBool>) {
        self.cancel = Some(flag);
    }

    /// 单条传输的暂停门。目录传输复用同一条 SFTP 通道时，每次开跑前换成本任务的。
    pub fn set_pause(&mut self, gate: Arc<PauseGate>) {
        self.pause = Some(gate);
    }

    /// 单条传输自己的取消闸。和暂停门一样按任务挂：只掐这一条，
    /// 同会话并发的其它传输照跑到完。
    pub fn set_job_cancel(&mut self, flag: Arc<AtomicBool>) {
        self.job_cancel = Some(flag);
    }

    fn stopped(&self) -> bool {
        let whole = self
            .cancel
            .as_ref()
            .map(|c| c.load(Ordering::Relaxed))
            .unwrap_or(false);
        let mine = self
            .job_cancel
            .as_ref()
            .map(|c| c.load(Ordering::Relaxed))
            .unwrap_or(false);
        whole || mine
    }

    /// 每个 32 KB 分片前过一道：先看取消，再等暂停，恢复后重新确认取消。
    async fn checkpoint(&self) -> Result<(), SshError> {
        if self.stopped() {
            return Err(SshError::Protocol("已取消".into()));
        }
        if let Some(pause) = &self.pause {
            pause.wait().await;
        }
        if self.stopped() {
            return Err(SshError::Protocol("已取消".into()));
        }
        Ok(())
    }
}

/// 一个会话共用的令牌桶：并发传输都从这里取令牌，限制的是这台会话的总带宽，
/// 不是单条连接各自限一遍。`bps = 0` 表示不限速。
pub struct RateGate {
    bps: AtomicU64,
    state: AsyncMutex<RateState>,
}

struct RateState {
    tokens: f64,
    last: Instant,
}

impl RateGate {
    pub fn new(bps: u64) -> Self {
        Self {
            bps: AtomicU64::new(bps),
            state: AsyncMutex::new(RateState {
                tokens: bps as f64,
                last: Instant::now(),
            }),
        }
    }

    pub fn set_rate(&self, bps: u64) {
        self.bps.store(bps, Ordering::Relaxed);
        let mut st = match self.state.try_lock() {
            Ok(st) => st,
            Err(_) => return, // 正在等令牌的传输会把新速率带进下一轮，不用在这里阻塞
        };
        st.tokens = st.tokens.min(bps as f64);
        st.last = Instant::now();
    }

    pub fn rate(&self) -> u64 {
        self.bps.load(Ordering::Relaxed)
    }

    /// 这次要过闸得先等多久：**只算不扣**。`ZERO` 表示现在就能过。
    /// 两道闸一起用时先各算一遍、睡较大值，再各自扣令牌，这样实际速度取更紧那条，
    /// 而不是把两个等待相加（Alpha3 就是相加，会话 1 MB/s + 单条 1 MB/s 会掉到 0.33 MB/s）。
    pub async fn delay_for(&self, bytes: u64) -> Duration {
        let bps = self.bps.load(Ordering::Relaxed);
        if bps == 0 || bytes == 0 {
            return Duration::ZERO;
        }
        let st = self.state.lock().await;
        let now = Instant::now();
        let elapsed = now.duration_since(st.last).as_secs_f64();
        let cap = (bps as f64).max(32.0 * 1024.0);
        let tokens = (st.tokens + elapsed * bps as f64).min(cap);
        let need = bytes as f64;
        if tokens >= need {
            Duration::ZERO
        } else {
            Duration::from_secs_f64((need - tokens) / bps as f64)
        }
    }

    pub async fn consume(&self, bytes: u64) {
        let bps = self.bps.load(Ordering::Relaxed);
        if bps == 0 || bytes == 0 {
            return;
        }
        let mut st = self.state.lock().await;
        let now = Instant::now();
        let elapsed = now.duration_since(st.last).as_secs_f64();
        let cap = (bps as f64).max(32.0 * 1024.0);
        st.tokens = (st.tokens + elapsed * bps as f64).min(cap);
        st.last = now;
        let need = bytes as f64;
        if st.tokens >= need {
            st.tokens -= need;
            return;
        }
        // 记成欠账而不是把桶清零：Windows 的 sleep 粒度约 15.6 ms，睡多了的那部分
        // 下次按经过时间补回来（清零会让每一次都白等一个粒度，1 MB/s 实测掉到 0.33 MB/s）。
        st.tokens -= need;
        let deficit = -st.tokens; // 之前欠下的部分（正数）
                                  // 令牌桶锁一直握着：并发传输在这里排队，合起来才不会超过总带宽。
        tokio::time::sleep(Duration::from_secs_f64(deficit / bps as f64)).await;
    }
}

/// 一把传输要过的两道闸：会话合计上限（队列级）与这条任务自己的上限。
/// 两道都在时**取更紧的那条**：先各算一次要等多久，睡较大值，再各自扣令牌。
/// 任一道没有（或 `bps = 0`）就是不限，只按另一道走。
pub struct Limits<'a> {
    pub session: Option<&'a RateGate>,
    pub job: Option<&'a RateGate>,
}

impl Limits<'_> {
    pub async fn consume(&self, bytes: u64) {
        if bytes == 0 {
            return;
        }
        let ds = match self.session {
            Some(gate) => gate.delay_for(bytes).await,
            None => Duration::ZERO,
        };
        let dj = match self.job {
            Some(gate) => gate.delay_for(bytes).await,
            None => Duration::ZERO,
        };
        let wait = ds.max(dj);
        if !wait.is_zero() {
            tokio::time::sleep(wait).await;
        }
        // 睡够之后两道各扣一次：更松的那道已经攒够，不会再睡；更紧的那道刚好够。
        if let Some(gate) = self.session {
            gate.consume(bytes).await;
        }
        if let Some(gate) = self.job {
            gate.consume(bytes).await;
        }
    }
}

impl Sftp {
    /// 登录后的落脚点，通常是 /home/<user>。
    pub async fn home(&self) -> Result<String, SshError> {
        self.inner
            .canonicalize(".")
            .await
            .map_err(|e| err("取远端当前目录", e))
    }

    pub async fn list(&self, path: &str) -> Result<Vec<RemoteEntry>, SshError> {
        let mut out = Vec::new();
        let dir = self
            .inner
            .read_dir(path.to_string())
            .await
            .map_err(|e| err("列远端目录", e))?;
        for item in dir {
            let name = item.file_name();
            if name == "." || name == ".." {
                continue;
            }
            let meta = item.metadata();
            let full = join(path, &name);
            out.push(RemoteEntry {
                is_dir: meta.is_dir(),
                size: meta.size.unwrap_or(0),
                modified: meta.mtime.unwrap_or(0) as i64,
                perm: meta.permissions,
                path: full,
                name,
            });
        }
        // 目录在前、同类型按名字排——运维眼睛习惯了这一套
        out.sort_by(|a, b| {
            b.is_dir
                .cmp(&a.is_dir)
                .then_with(|| a.name.to_lowercase().cmp(&b.name.to_lowercase()))
        });
        Ok(out)
    }

    /// 开一支读目录的走读器：有第二条列举通道就按批读，没有就退回「一次读完」。
    pub async fn walk_dirs(&mut self, path: &str) -> Result<DirWalker, SshError> {
        match self.lister.clone() {
            Some(raw) => DirWalker::open(raw, path).await,
            None => {
                let items = self.list(path).await?;
                Ok(DirWalker {
                    kind: WalkKind::Eager { items: Some(items) },
                })
            }
        }
    }

    /// 远端 → 本地。先写半截文件，传完再改名，避免中断留下半截文件冒充成品。
    /// 中断后重下一次会从半截文件末尾接着传（见 `resume`），不用从头再来。
    pub async fn download(
        &self,
        remote: &str,
        local: &Path,
        resume: Resume,
        progress: &mut (dyn FnMut(u64, u64) + Send),
        limit: Option<&Limits<'_>>,
    ) -> Result<u64, SshError> {
        let mut file = self
            .inner
            .open(remote.to_string())
            .await
            .map_err(|e| err("打开远端文件", e))?;
        let total = self
            .inner
            .metadata(remote.to_string())
            .await
            .ok()
            .and_then(|m| m.size)
            .unwrap_or(0);

        if let Some(parent) = local.parent() {
            std::fs::create_dir_all(parent).map_err(|e| SshError::Protocol(e.to_string()))?;
        }
        let tmp: PathBuf = crate::resume::part_path(local);
        let part_len = tokio::fs::metadata(&tmp)
            .await
            .map(|m| m.len())
            .unwrap_or(0);
        let plan = resume.plan(part_len, total);
        if plan.discard_part {
            // 半截文件已经不能续（太小没过阈值、远端变小、或早就传满），
            // 留着只会误导下一次，直接丢掉
            let _ = tokio::fs::remove_file(&tmp).await;
        }
        let start = plan.offset;
        let mut out = if start > 0 {
            tokio::fs::OpenOptions::new()
                .append(true)
                .open(&tmp)
                .await
                .map_err(|e| SshError::Protocol(e.to_string()))?
        } else {
            tokio::fs::File::create(&tmp)
                .await
                .map_err(|e| SshError::Protocol(e.to_string()))?
        };
        if start > 0 {
            file.seek(SeekFrom::Start(start))
                .await
                .map_err(|e| SshError::Protocol(format!("远端定位到 {start} 失败：{e}")))?;
        }

        // 读前取：一条 READ 在飞时吞吐被 RTT 卡死（= 分片 / RTT）。
        // 做法是把文件切成连续几段，每段一条自己的句柄顺序读，段内偏移由它按实际读回的
        // 字节自己往前推；成品按段序落盘。不预测「一片一定读回多少」：服务端单包上限比
        // `chunk` 少 9 字节、短读也合法，按固定步长预先算偏移会错位或丢字节（首版就栽在这）。
        let chunk = chunk_size();
        let depth = prefetch_depth();
        let known = total > start;
        // 段数不能超过「这份文件有几片」：小文件切六段纯属白开销（还多占五个远端句柄）
        let depth = if known {
            (((total - start).div_ceil(chunk as u64)) as usize).clamp(1, depth)
        } else {
            1
        };
        // 第一个句柄就是上面刚打开的那个；再多开几个凑够并行段数。
        let mut readers: Vec<File> = vec![file];
        for _ in 1..depth {
            match self.inner.open(remote.to_string()).await {
                Ok(f) => readers.push(f),
                // 远端不给多开句柄（部分 NAS 只允许一两个）就按手上这几条跑，不当失败
                Err(_) => break,
            }
        }
        let parts = readers.len() as u64;
        // 每段只许压两片在管道里：读不能跑到写前面太远，否则整份文件先在内存里排一遍队，
        // 「大文件不整读进内存」这条就破了。压一片不够——段与段交接那一刻，下一段手里
        // 只留一片就又空等一个 RTT（实测 6 段 4 MB：压 1 片 1.27×，压 2 片 1.50×）。
        let cap = if parts > 1 { 2 } else { depth };
        let span = if known {
            (total - start).div_ceil(parts)
        } else {
            0
        };

        let mut rxs = Vec::with_capacity(readers.len());
        let mut reads: JoinSet<()> = JoinSet::new();
        for (k, mut h) in readers.into_iter().enumerate() {
            let (tx, rx) = mpsc::channel::<Result<(Vec<u8>, usize), String>>(cap);
            rxs.push(rx);
            let lo = start + span * k as u64;
            // total 未知（服务器没给 metadata）时读到空片为止
            let hi = if known {
                (lo + span).min(total)
            } else {
                u64::MAX
            };
            reads.spawn(async move {
                let mut off = lo;
                loop {
                    if off >= hi {
                        break;
                    }
                    let want = if known {
                        ((hi - off) as usize).min(chunk)
                    } else {
                        chunk
                    };
                    if let Err(e) = h.seek(SeekFrom::Start(off)).await {
                        let _ = tx.send(Err(format!("远端定位到 {off} 失败：{e}"))).await;
                        break;
                    }
                    let mut buf = vec![0u8; want];
                    match h.read(&mut buf).await {
                        Ok(0) => break,
                        Ok(n) => {
                            off += n as u64;
                            if tx.send(Ok((buf, n))).await.is_err() {
                                break;
                            }
                        }
                        Err(e) => {
                            let _ = tx.send(Err(e.to_string())).await;
                            break;
                        }
                    }
                }
            });
        }

        let mut done = start;
        progress(done, total);
        // 按段序把成品写出去：进度、续传偏移、限速都得跟文件顺序一致
        for mut rx in rxs {
            while let Some(msg) = rx.recv().await {
                self.checkpoint().await?;
                let (buf, n) = msg.map_err(SshError::Protocol)?;
                if let Some(gate) = limit {
                    gate.consume(n as u64).await;
                }
                out.write_all(&buf[..n])
                    .await
                    .map_err(|e| SshError::Protocol(e.to_string()))?;
                done += n as u64;
                progress(done, total);
            }
        }
        // 读线程在接收端全丢之后会自己退出；这里等它们收尾，别让句柄留在半路
        while reads.join_next().await.is_some() {}

        out.flush()
            .await
            .map_err(|e| SshError::Protocol(e.to_string()))?;
        drop(out);
        tokio::fs::rename(&tmp, local)
            .await
            .map_err(|e| SshError::Protocol(e.to_string()))?;
        Ok(done)
    }

    /// 本地 → 远端。断点续传先不做，但 resumable 的钩子留在这里。
    pub async fn upload(
        &self,
        local: &Path,
        remote: &str,
        resume: Resume,
        progress: &mut (dyn FnMut(u64, u64) + Send),
        limit: Option<&Limits<'_>>,
    ) -> Result<u64, SshError> {
        let mut input = tokio::fs::File::open(local)
            .await
            .map_err(|e| SshError::Protocol(e.to_string()))?;
        let total = input.metadata().await.map(|m| m.len()).unwrap_or(0);

        // 远端先写半截文件，传完改名。中断后再传，从半截长度接着走。
        let tmp = crate::resume::remote_part_path(remote);
        let part_len = self
            .inner
            .metadata(tmp.clone())
            .await
            .ok()
            .and_then(|m| m.size)
            .unwrap_or(0);
        let plan = resume.plan(part_len, total);
        if plan.discard_part {
            // 半截文件已经不能续（太小没过阈值、本地变小、或早就传满），删掉重来
            let _ = self.inner.remove_file(tmp.clone()).await;
        }
        let start = plan.offset;

        let file = if start > 0 {
            input
                .seek(SeekFrom::Start(start))
                .await
                .map_err(|e| SshError::Protocol(format!("本地定位到 {start} 失败：{e}")))?;
            // 半截文件已存在，只申请写权限（create 会截断，那就白续了）
            let mut f = self
                .inner
                .open_with_flags(tmp.clone(), OpenFlags::WRITE)
                .await
                .map_err(|e| err("打开远端半截文件", e))?;
            f.seek(SeekFrom::Start(start))
                .await
                .map_err(|e| SshError::Protocol(format!("远端定位到 {start} 失败：{e}")))?;
            f
        } else {
            self.inner
                .create(tmp.clone())
                .await
                .map_err(|e| err("创建远端文件", e))?
        };

        // 上传一样吃 RTT：一片写完要等服务端回状态才能发下一片。多开一个句柄各写各的片，
        // 写入就叠起来了；每一片落在哪一段由偏移决定，完成先后不影响文件内容。
        // 但池子**不能跟着「并发读片」加深**：实测 2 个句柄是唯一的非负档（见 UPLOAD_DEPTH），
        // 4 / 6 会掉到 0.7–0.9×——服务端的 WRITE 本来就要串行处理，句柄一多就成了互相插队。
        let chunk = chunk_size();
        let mut free: Vec<File> = vec![file];
        for _ in 1..UPLOAD_DEPTH {
            let Ok(mut f) = self
                .inner
                .open_with_flags(tmp.clone(), OpenFlags::WRITE)
                .await
            else {
                // 远端不给多开句柄（部分 NAS 只允许一两个）就按手上这几条跑
                break;
            };
            if f.seek(SeekFrom::Start(start)).await.is_err() {
                break;
            }
            free.push(f);
        }

        let mut set: JoinSet<(File, u64, usize, std::io::Result<()>)> = JoinSet::new();
        let mut settled: BTreeMap<u64, usize> = BTreeMap::new();
        let mut next_off = start;
        let mut done = start;
        let mut at_eof = false;
        progress(done, total);
        loop {
            while !at_eof {
                let Some(mut h) = free.pop() else { break };
                // 半截远端文件留着，下次上传还能接着走
                self.checkpoint().await?;
                let mut buf = vec![0u8; chunk];
                let n = input
                    .read(&mut buf)
                    .await
                    .map_err(|e| SshError::Protocol(e.to_string()))?;
                if n == 0 {
                    at_eof = true;
                    free.push(h);
                    break;
                }
                // 限速的令牌在「落定」那侧扣（见下面 drain），不在派活这侧：
                // 在派活侧扣的话，1 MB 的文件会先睡满 1 秒把令牌全领走、再一次性写完，
                // 进度就从 0 直接跳满——「逐条进度有中间值」「暂停后字节不再增长」两条门禁抓到过。
                buf.truncate(n);
                let off = next_off;
                next_off += n as u64;
                set.spawn(async move {
                    let r = async {
                        h.seek(SeekFrom::Start(off)).await?;
                        h.write_all(&buf).await?;
                        Ok::<_, std::io::Error>(())
                    }
                    .await;
                    (h, off, n, r)
                });
            }
            if set.is_empty() {
                break;
            }
            let joined = set.join_next().await.expect("刚判过还有在飞的写片");
            let (h, off, n, r) =
                joined.map_err(|e| SshError::Protocol(format!("写片任务中止：{e}")))?;
            r.map_err(|e| SshError::Protocol(e.to_string()))?;
            // 取消/暂停在「收片」这侧也要过一道：文件小到深度那么多片就够整个派出去了
            // （2 MB / 256 KB = 8 片，深度 6 时派活循环很快就到 EOF 不再转），
            // 只在派活侧看取消，那几条在飞的片会一路传完、取消等于没取消——e2e 抓到过。
            self.checkpoint().await?;
            free.push(h);
            settled.insert(off, n);
            // 完成顺序是乱的，进度只能按文件顺序往前推；限速令牌也在这按顺序扣，
            // 进度才会像串行那会儿一样一个字一个字长
            while let Some(step) = settled.remove(&done) {
                if let Some(gate) = limit {
                    gate.consume(step as u64).await;
                }
                done += step as u64;
                progress(done, total);
            }
        }
        drop(free);
        if let Err(e) = self.inner.rename(tmp.clone(), remote.to_string()).await {
            // 有的服务器 rename 不覆盖同名文件，先删目标再改名
            let _ = self.inner.remove_file(remote.to_string()).await;
            self.inner
                .rename(tmp.clone(), remote.to_string())
                .await
                .map_err(|_| err("改名远端文件", e))?;
        }
        Ok(done)
    }

    pub async fn mkdir(&self, path: &str) -> Result<(), SshError> {
        self.inner
            .create_dir(path.to_string())
            .await
            .map_err(|e| err("建远端目录", e))
    }

    /// 删远端条目。目录按 SCP 回退路径同一口径递归删（那边本来就是 `rm -rf`），
    /// 否则界面写着"整个目录连内容"、SFTP 一删就顶回 Failure，两边行为对不上。
    pub async fn remove(&self, path: &str, is_dir: bool) -> Result<(), SshError> {
        if !is_dir {
            return self
                .inner
                .remove_file(path.to_string())
                .await
                .map_err(|e| err("删远端文件", e));
        }
        // 先自顶向下把整棵树摊平，再自底向上删；不做 async 递归，省掉装箱
        let mut stack = vec![path.to_string()];
        let mut dirs = Vec::new();
        let mut files = Vec::new();
        while let Some(dir) = stack.pop() {
            for entry in self.list(&dir).await? {
                if entry.is_dir {
                    stack.push(entry.path);
                } else {
                    files.push(entry.path);
                }
            }
            dirs.push(dir);
        }
        for f in files {
            self.inner
                .remove_file(f)
                .await
                .map_err(|e| err("删远端文件", e))?;
        }
        for d in dirs.iter().rev() {
            self.inner
                .remove_dir(d.clone())
                .await
                .map_err(|e| err("删远端目录", e))?;
        }
        Ok(())
    }

    pub async fn rename(&self, from: &str, to: &str) -> Result<(), SshError> {
        self.inner
            .rename(from.to_string(), to.to_string())
            .await
            .map_err(|e| err("重命名远端文件", e))
    }

    /// 远端内移动。服务端的 rename 就是 `rename(2)`：同盘一次调用完成，跨盘时内核回 EXDEV、
    /// 服务端把它压成一个笼统的 Failure，客户端分不出是哪一种。
    ///
    /// 所以这里**不猜、也不静默改语义**：`copy_fallback=false` 时只试 rename，被拒就回
    /// `NeedsCopy`（附服务端原话，此时一个字节都还没动）；要不要退成「复制后删」由用户点一下决定。
    pub async fn move_to(
        &self,
        from: &str,
        to: &str,
        copy_fallback: bool,
    ) -> Result<MoveOutcome, SshError> {
        if from == to {
            return Err(SshError::Protocol("目标与源是同一个路径".into()));
        }
        // 测试口：同盘的 rename 永远成功，「复制后删」那条分支在真机上只能靠造第二块盘才走得到。
        // 打开它就跳过 rename、直接按「被拒」往下走，走的是正式代码路径本身。
        let forced = MOVE_FORCE_COPY.load(Ordering::Relaxed);
        let refused = if forced {
            "测试口强制走复制分支".to_string()
        } else {
            match self.rename(from, to).await {
                Ok(()) => return Ok(MoveOutcome::Renamed),
                Err(e) => e.to_string(),
            }
        };
        self.finish_copy(from, to, copy_fallback, refused).await
    }

    /// rename 被拒之后的那一半：先判目标目录在不在，再由调用方决定要不要复制。
    async fn finish_copy(
        &self,
        from: &str,
        to: &str,
        copy_fallback: bool,
        reason: String,
    ) -> Result<MoveOutcome, SshError> {
        // 目标目录不在就先说清楚：否则「目标目录不存在」会被当成「跨分区」，
        // 用户点了「复制后删除」才在创建文件那一刻看到真正的错。
        let parent = parent_of(to);
        let parent_is_dir = match self.inner.metadata(parent.clone()).await {
            Ok(m) => m.is_dir(),
            Err(_) => false,
        };
        if !parent_is_dir {
            return Err(SshError::Protocol(format!("目标目录 {parent} 不存在")));
        }
        if !copy_fallback {
            return Ok(MoveOutcome::NeedsCopy(reason));
        }
        // 复制到已有目标等于合并：目录会叠在一起、文件会互相覆盖，都不是「移动」的语义。
        // 宁可让用户先处理目标，也不在这里替他决定覆盖。
        if self.inner.metadata(to.to_string()).await.is_ok() {
            return Err(SshError::Protocol(format!(
                "目标 {to} 已经存在，移动前请先改名或删除"
            )));
        }
        let meta = self
            .inner
            .metadata(from.to_string())
            .await
            .map_err(|e| err("读远端条目", e))?;
        let files = self.copy_tree(from, to).await?;
        // 复制全成功才删源；中途失败就保留源，半成品留在目标处并写进错误文案
        self.remove(from, meta.is_dir()).await?;
        Ok(MoveOutcome::Copied { files })
    }

    /// 远端 → 远端复制。返回复制的文件数（目录只是容器，不计）。
    async fn copy_tree(&self, from: &str, to: &str) -> Result<usize, SshError> {
        let meta = self
            .inner
            .metadata(from.to_string())
            .await
            .map_err(|e| err("读远端条目", e))?;
        if !meta.is_dir() {
            self.copy_file(from, to).await?;
            return Ok(1);
        }
        // async 递归要装箱，这里照样摊成两张表：顺带保证「父目录全部先建、再落文件」。
        let mut stack = vec![(from.to_string(), to.to_string())];
        let mut dirs: Vec<(String, String)> = vec![(from.to_string(), to.to_string())];
        let mut files: Vec<(String, String)> = Vec::new();
        while let Some((src, dst)) = stack.pop() {
            for e in self.list(&src).await? {
                let d = join(&dst, &e.name);
                if e.is_dir {
                    stack.push((e.path.clone(), d.clone()));
                    dirs.push((e.path, d));
                } else {
                    files.push((e.path, d));
                }
            }
        }
        // 按目标路径层级排：父目录必须先建出来。**根那一条也要建**——目标是新的，
        // 跳过它会让「建子目录」直接报 No such file（第一版就这么错的）。
        dirs.sort_by_key(|(_, d)| d.matches('/').count());
        for (_, dst) in &dirs {
            self.inner
                .create_dir(dst.clone())
                .await
                .map_err(|e| err("建远端目录", e))?;
        }
        let mut n = 0;
        for (src, dst) in files {
            self.checkpoint().await?;
            self.copy_file(&src, &dst).await?;
            n += 1;
        }
        // 目录的权限与时间放到最后补：先设只读会把后面要写入的目录锁死
        for (src, dst) in &dirs {
            self.copy_attrs(src, dst).await;
        }
        Ok(n)
    }

    /// 单文件远端复制，分片流式，不整读进内存。
    async fn copy_file(&self, from: &str, to: &str) -> Result<u64, SshError> {
        let mut src = self
            .inner
            .open(from.to_string())
            .await
            .map_err(|e| err("打开远端文件", e))?;
        let mut dst = self
            .inner
            .create(to.to_string())
            .await
            .map_err(|e| err("创建远端文件", e))?;
        let chunk = chunk_size();
        let mut buf = vec![0u8; chunk];
        let mut done = 0u64;
        loop {
            self.checkpoint().await?;
            let n = src
                .read(&mut buf)
                .await
                .map_err(|e| SshError::Protocol(format!("读远端文件失败：{e}")))?;
            if n == 0 {
                break;
            }
            dst.write_all(&buf[..n])
                .await
                .map_err(|e| SshError::Protocol(format!("写远端文件失败：{e}")))?;
            done += n as u64;
        }
        dst.flush()
            .await
            .map_err(|e| SshError::Protocol(format!("落盘远端文件失败：{e}")))?;
        drop(dst);
        // 复制出来的是同一份文件：可执行位与 mtime 不该因为换了目录就丢
        self.copy_attrs(from, to).await;
        Ok(done)
    }

    /// 把源条目的权限与修改时间照抄到目标。服务端不认就跳过——attrs 失败不该让一次
    /// 已经搬完文件的移动整条判失败。
    async fn copy_attrs(&self, from: &str, to: &str) {
        let Ok(meta) = self.inner.metadata(from.to_string()).await else {
            return;
        };
        let attrs = FileAttributes {
            permissions: meta.permissions,
            mtime: meta.mtime,
            ..Default::default()
        };
        if attrs.permissions.is_none() && attrs.mtime.is_none() {
            return;
        }
        let _ = self.inner.set_metadata(to.to_string(), attrs).await;
    }

    /// 只改 rwx 九位，setuid / setgid / sticky 原样保留。
    /// 先读一次现有 attrs，再只替换低 9 位——直接拿 `mode` 覆盖会把文件类型位和特殊位一起抹掉。
    pub async fn chmod(&self, path: &str, mode: u32) -> Result<(), SshError> {
        let existing = self
            .inner
            .metadata(path.to_string())
            .await
            .map_err(|e| err("读远端权限", e))?;
        let keep = chmod_permissions(existing.permissions.unwrap_or(0), mode);
        // 只回写 permissions 一个字段，别把读到的 size/uid/gid/mtime 再塞回 setstat，
        // 否则服务端可能因为无权改属主或时间而整条拒绝。
        let attrs = FileAttributes {
            permissions: Some(keep),
            ..Default::default()
        };
        self.inner
            .set_metadata(path.to_string(), attrs)
            .await
            .map_err(|e| err("改远端权限", e))
    }

    /// 远端某个路径在不在。批量改名落盘前用它拦「目标已经存在」——
    /// 目录里已经有的名字不能被别人的文件顶掉，读不到就当不存在（由随后的 rename 自己报错）。
    pub async fn exists(&self, path: &str) -> bool {
        self.inner.metadata(path.to_string()).await.is_ok()
    }

    /// 读远端文件的修改时间（epoch 秒）。服务端没回时间就当错误——比较行拿它对齐时间，
    /// 读不到还硬写 0 会把文件时间改成 1970。
    pub async fn mtime_of(&self, path: &str) -> Result<u32, SshError> {
        let meta = self
            .inner
            .metadata(path.to_string())
            .await
            .map_err(|e| err("读远端文件时间", e))?;
        meta.mtime
            .ok_or_else(|| SshError::Protocol("服务端没有回文件修改时间".into()))
    }

    /// 只写 mtime，别的字段不动（同 chmod 的道理：整份 attrs 覆盖可能被服务端整条拒绝）。
    pub async fn set_mtime(&self, path: &str, secs: u32) -> Result<(), SshError> {
        let attrs = FileAttributes {
            mtime: Some(secs),
            ..Default::default()
        };
        self.inner
            .set_metadata(path.to_string(), attrs)
            .await
            .map_err(|e| err("对齐远端文件时间", e))
    }
}

/// POSIX 拼路径。远端不认 Windows 反斜杠，这里统一用 `/`。
pub fn join(dir: &str, name: &str) -> String {
    if dir.is_empty() || name.starts_with('/') {
        return name.to_string();
    }
    if dir.ends_with('/') {
        format!("{dir}{name}")
    } else {
        format!("{dir}/{name}")
    }
}

/// 上一级目录。到 `/` 就停在 `/`。
pub fn parent_of(path: &str) -> String {
    let trimmed = path.trim_end_matches('/');
    match trimmed.rfind('/') {
        Some(0) => "/".to_string(),
        Some(i) => trimmed[..i].to_string(),
        None => "/".to_string(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn join_handles_slashes() {
        assert_eq!(join("/var", "log"), "/var/log");
        assert_eq!(join("/var/", "log"), "/var/log");
        assert_eq!(join("", "log"), "log");
    }

    #[test]
    fn join_keeps_chinese_names() {
        // 远端路径拼接只认 `/`，名字里的中文、空格、# 一律原样带过去
        assert_eq!(join("/home/用户", "文档 汇总"), "/home/用户/文档 汇总");
        assert_eq!(join("/srv", "报表#2026"), "/srv/报表#2026");
        assert_eq!(parent_of("/home/用户/文档 汇总"), "/home/用户");
        assert_eq!(parent_of("/用户"), "/");
    }

    #[test]
    fn parent_stops_at_root() {
        assert_eq!(parent_of("/var/log"), "/var");
        assert_eq!(parent_of("/var"), "/");
        assert_eq!(parent_of("/"), "/");
    }

    #[test]
    fn perm_string_renders_rwx() {
        // 目录 0755、文件 0644，运维最常看到的两种
        assert_eq!(perm_string(Some(0o755), true), "drwxr-xr-x");
        assert_eq!(perm_string(Some(0o644), false), "-rw-r--r--");
        // 全空 / 全开
        assert_eq!(perm_string(Some(0o000), false), "----------");
        assert_eq!(perm_string(Some(0o777), true), "drwxrwxrwx");
        // 执行位与跨组：0750 只有组可读可执行
        assert_eq!(perm_string(Some(0o750), false), "-rwxr-x---");
        // 服务器没给权限位时不留空列
        assert_eq!(perm_string(None, false), "—");
        assert_eq!(perm_string(None, true), "—");
    }

    #[test]
    fn chmod_keeps_type_and_special_bits() {
        // 普通文件 0644 → 0755：文件类型位 0100000 不能被抹掉
        assert_eq!(chmod_permissions(0o100644, 0o755), 0o100755);
        // 目录 0755 → 0700：目录类型位 040000 留着
        assert_eq!(chmod_permissions(0o040755, 0o700), 0o040700);
        // setuid 文件 4755 → 0644：setuid 位保留，只换 rwx
        assert_eq!(chmod_permissions(0o104755, 0o644), 0o104644);
        // 超过九位的输入只取低 9 位
        assert_eq!(chmod_permissions(0o100644, 0o4755), 0o100755);
    }

    #[tokio::test]
    async fn rate_gate_delays_over_budget() {
        // 64 KB/s、一次要 1 KB：桶刚清空，至少应等约 15ms，不能立刻放行
        let gate = RateGate::new(0);
        gate.set_rate(64 * 1024);
        let t = Instant::now();
        gate.consume(1024).await;
        assert!(
            t.elapsed() >= Duration::from_millis(10),
            "限速没有生效：{:?}",
            t.elapsed()
        );
        // 改成不限之后立刻放行
        gate.set_rate(0);
        let t = Instant::now();
        gate.consume(1024).await;
        assert!(t.elapsed() < Duration::from_millis(5));
    }

    #[tokio::test]
    async fn limits_take_the_tighter_of_two_gates() {
        // 每段用一对新闸：上一段消费掉的令牌桶会攒回令牌，复用同一对就量不出第二段的等待
        let s1 = RateGate::new(0);
        let j1 = RateGate::new(0);
        // 会话 64 KB/s、单条 1 MB/s：1 KB 被会话那道卡住，至少等约 15ms
        s1.set_rate(64 * 1024);
        j1.set_rate(1024 * 1024);
        let t = Instant::now();
        Limits {
            session: Some(&s1),
            job: Some(&j1),
        }
        .consume(1024)
        .await;
        assert!(
            t.elapsed() >= Duration::from_millis(10),
            "会话闸没卡住：{:?}",
            t.elapsed()
        );

        // 反过来让单条更紧：仍然要等，而不是只按会话算
        let s2 = RateGate::new(0);
        let j2 = RateGate::new(0);
        s2.set_rate(1024 * 1024);
        j2.set_rate(64 * 1024);
        let t = Instant::now();
        Limits {
            session: Some(&s2),
            job: Some(&j2),
        }
        .consume(1024)
        .await;
        assert!(
            t.elapsed() >= Duration::from_millis(10),
            "单条闸没卡住：{:?}",
            t.elapsed()
        );

        // 拖出准备这类没有队列令牌的调用：job 为 None 只走会话闸，不 panic
        let s3 = RateGate::new(0);
        s3.set_rate(64 * 1024);
        let t = Instant::now();
        Limits {
            session: Some(&s3),
            job: None,
        }
        .consume(1024)
        .await;
        assert!(
            t.elapsed() >= Duration::from_millis(10),
            "会话闸在 job=None 时没生效：{:?}",
            t.elapsed()
        );
    }

    #[tokio::test]
    async fn one_mb_per_second_over_32kb_chunks_takes_about_four_seconds() {
        // 真链路一轮 4 MB 走 32 KB 一片，1 MB/s 应当约 4 s；Windows 的 sleep 粒度会带来一点富余
        let g = RateGate::new(0);
        g.set_rate(1024 * 1024);
        let t = Instant::now();
        for _ in 0..128 {
            Limits {
                session: None,
                job: Some(&g),
            }
            .consume(32 * 1024)
            .await;
        }
        let ms = t.elapsed().as_millis();
        println!("128 × 32 KB @1MB/s = {ms} ms");
        assert!((3500..=6000).contains(&ms), "1 MB/s 实际跑了 {ms} ms");
    }

    #[tokio::test]
    async fn two_mbps_gates_do_not_add_up_over_4mb() {
        let s = RateGate::new(0);
        let j = RateGate::new(0);
        s.set_rate(1024 * 1024);
        j.set_rate(1024 * 1024);
        let t = Instant::now();
        for _ in 0..128 {
            Limits {
                session: Some(&s),
                job: Some(&j),
            }
            .consume(32 * 1024)
            .await;
        }
        let ms = t.elapsed().as_millis();
        println!("两道 1 MB/s、128×32KB = {ms} ms");
        assert!((3500..=6000).contains(&ms), "两道同时开跑了 {ms} ms");
    }

    #[tokio::test]
    async fn two_gates_do_not_add_up() {
        // 会话 64 KB/s + 单条 64 KB/s 同开，过 16 KB：取更紧那条应当约 0.25 s，
        // 串行相加会变成 0.5 s。判据只要「明显小于相加」，不写死上限。
        let s = RateGate::new(0);
        let j = RateGate::new(0);
        s.set_rate(64 * 1024);
        j.set_rate(64 * 1024);
        let t = Instant::now();
        Limits {
            session: Some(&s),
            job: Some(&j),
        }
        .consume(16 * 1024)
        .await;
        let one_gate = 16.0 * 1024.0 / (64.0 * 1024.0); // ≈ 0.25 s
        assert!(
            t.elapsed() >= Duration::from_millis(200),
            "两道闸都没卡住：{:?}",
            t.elapsed()
        );
        assert!(
            t.elapsed() < Duration::from_secs_f64(one_gate * 1.6),
            "两道闸的等待相加了：{:?}（单道应约 {:.2}s）",
            t.elapsed(),
            one_gate
        );
    }

    #[test]
    fn chunk_size_is_bigger_than_alpha4() {
        // Alpha5 是 128 KB，Alpha8 抬到 256 KB：远端点 RTT 一高，一片就是一次往返。
        // 这条钉住「别再改回去」，也钉住「别超过单包上限」。
        let chunk = CHUNK_SIZE;
        assert!(chunk >= 64 * 1024, "分片又回到 32 KB 了：{chunk}");
        assert!(
            chunk.is_multiple_of(32 * 1024),
            "分片要是 32 KB 的整数倍：{chunk}"
        );
        // russh-sftp 默认单包 262144 B（含 9 B 头），一次 READ 最多带回 262135 B。
        // 分片再大也切不上去，只会把缓冲白占着。
        assert!(
            chunk <= 262144,
            "分片超过单包上限 262144 B（载荷 262135 B）：{chunk}"
        );
    }

    #[tokio::test]
    async fn a_chunk_bigger_than_one_second_of_tokens_still_paces() {
        // 200 KB/s 下过 4 片 256 KB：每片都比「一秒的令牌」（200 KB）大。
        // 理想是 0.28 + 3×1.28 ≈ 4.1 s，实测 6.3 s——`Limits::consume` 是「先算等待睡一次、
        // 再由闸自己扣一次」，分片超过一秒的令牌时第二段还要补睡一截，于是每片多睡 ~0.25 s。
        // 这一段只在「分片 > 一秒的令牌」时出现，也就是 cap < 256 KB/s 的极慢档；
        // 1 MB/s 以上（分片只占 1/4 秒）走的是直接扣令牌，没有这笔额外开销。
        // 这条用例守的是「大分片也照样按令牌桶走、不会提前放行」，所以给足上界。
        let g = RateGate::new(0);
        g.set_rate(200 * 1024);
        let t = Instant::now();
        for _ in 0..4 {
            Limits {
                session: None,
                job: Some(&g),
            }
            .consume(CHUNK_SIZE as u64)
            .await;
        }
        let ms = t.elapsed().as_millis();
        println!("4 × 256 KB @200KB/s = {ms} ms");
        assert!((4500..=8000).contains(&ms), "大片没按令牌桶走：{ms} ms");
    }

    #[test]
    fn chunk_override_is_clamped_and_reversible() {
        // 测试口只给 e2e 在同一份二进制里换档位用：改得进、夹得住、能恢复默认。
        // 这一条自己串起来跑（全局量），跑完一定要回到默认，别把别的用例带偏。
        assert_eq!(chunk_size(), CHUNK_SIZE, "默认就该是 CHUNK_SIZE");
        assert_eq!(set_chunk_size(256 * 1024), 256 * 1024, "256 KB 应原样生效");
        assert_eq!(chunk_size(), 256 * 1024);
        assert_eq!(set_chunk_size(1024), 32 * 1024, "比 32 KB 小要夹到 32 KB");
        assert_eq!(
            set_chunk_size(4 * 1024 * 1024),
            1024 * 1024,
            "比 1 MB 大要夹到 1 MB"
        );
        assert_eq!(set_chunk_size(0), CHUNK_SIZE, "传 0 恢复默认");
        assert_eq!(chunk_size(), CHUNK_SIZE);
    }

    #[test]
    fn prefetch_depth_is_clamped_and_reversible() {
        // 和分片那个口同规矩：改得进、夹得住（1..8）、传 0 回默认。
        assert_eq!(prefetch_depth(), DEFAULT_PREFETCH, "默认就该是 6 条并行读");
        assert_eq!(set_prefetch_depth(5), 5, "5 条应原样生效");
        assert_eq!(prefetch_depth(), 5);
        assert_eq!(
            set_prefetch_depth(0),
            DEFAULT_PREFETCH,
            "1 会夹到 1 而不是回默认"
        );
        assert_eq!(set_prefetch_depth(1), 1, "1 是串行对照组，得能设进去");
        assert_eq!(set_prefetch_depth(99), 8, "比 8 大要夹到 8");
        assert_eq!(set_prefetch_depth(0), DEFAULT_PREFETCH, "传 0 恢复默认");
        assert_eq!(prefetch_depth(), DEFAULT_PREFETCH);
    }

    #[test]
    fn upload_pool_does_not_follow_prefetch_depth() {
        // 上传和下载的最优句柄数不一样：读越深越快，写 2 个之后就负收益（见 UPLOAD_DEPTH 的实测）。
        // 这条钉住「把读深度调到 1 或 8，上传池都不跟着变」——否则 Alpha9 那个档会顺手把上传拖慢。
        set_prefetch_depth(8);
        assert_eq!(UPLOAD_DEPTH, 2, "读片 8 时上传池仍是 2");
        set_prefetch_depth(1);
        assert_eq!(UPLOAD_DEPTH, 2, "读片 1 时上传池仍是 2");
        assert_eq!(set_prefetch_depth(0), DEFAULT_PREFETCH);
    }
}
