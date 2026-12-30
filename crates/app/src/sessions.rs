//! 会话注册表与 SSH 相关命令。
//!
//! 这里是 `app` 层唯一的"业务编排"位置：取配置路径、写 known_hosts、把协议层的事件
//! 翻译成前端事件。协议细节一律在 `portio-ssh` 里，不在这里重复。

use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::future::Future;
use std::path::PathBuf;
use std::pin::Pin;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use portio_ssh::{
    generate_key, options, perm_string, start_forward, AuthChallenge, AuthMethod, AuthReply,
    ForwardInfo, ForwardKind, ForwardRuntime, ForwardSpec, HostKeyVerdict, KeyKind, KnownHosts,
    Limits, Mask, PauseGate, Prompter, PtySize, RateGate, RemoteEntry, Resume, ResumeMode, Sftp,
    ShellCommand, ShellEvent, SshError, SshSession,
};
use regex::Regex;
use serde::{Deserialize, Serialize};
use tauri::ipc::Channel;
use tauri::{AppHandle, Emitter, Manager, State};
use tokio::sync::mpsc::{unbounded_channel, UnboundedSender};
use tokio::sync::oneshot;
use tokio::sync::Mutex as AsyncMutex;

use crate::session_log::{self, LogSpec, SessionLog, Stamp};
use crate::verify_ledger;

struct Entry {
    session: Option<Arc<SshSession>>,
    tx: UnboundedSender<ShellCommand>,
    /// 文件面板后端。能用 SFTP 就走 SFTP；没有 sftp-server 的主机退到 SCP
    /// （dropbear / OpenWrt 就是这种：SFTP 子系统不响应，scp 却一直在）。
    /// 文件面板走哪条路，和"终端能不能用"是两件事，别再拿它当连接失败的借口。
    files: Arc<AsyncMutex<Files>>,
    /// 这台会话的总带宽闸门。多个传输并发时共用同一只令牌桶。
    rate: Arc<RateGate>,
    /// 文件面板是不是走 SFTP。放在 Entry 上而不是从 `files` 锁里读，
    /// 免得一条目录传输持锁时把并发的单文件传输也一起挡住。
    sftp: bool,
    /// 这次连接的会话日志文件。没开日志就是 None；界面拿它做「打开日志」。
    log_path: Option<String>,
    /// `user@host:port`。终端之外的东西（比如核对台账）要交代"是哪台"，而连接参数
    /// 只在这一刻拿得到，所以顺手存一份。
    who: String,
    /// 这条会话是哪一扇窗口开的（Tauri 窗口 label，主窗是 `main`）。
    /// 多窗口之后「关掉一扇窗」只该收掉它自己的会话，所以归属必须落在后端，
    /// 不能靠前端在关窗时逐个 `ssh_disconnect`——窗口被强关时前端没有机会说话。
    owner: String,
}

/// 会话归属的窗口 label：没给、给空、给一串空白，一律算主窗。
/// 多窗口之前的调用方不带这个参数，那些会话也不能因为少一个字段就变成「无主」——
/// 无主的会话在关窗时不会被回收，会一直挂着连接。
fn owner_label(win: Option<String>) -> String {
    win.as_deref()
        .map(str::trim)
        .filter(|w| !w.is_empty())
        .unwrap_or("main")
        .to_string()
}

/// 文件面板的两种后端。
enum Files {
    Sftp(Sftp),
    /// 退到 SCP。`session` 留着是因为 SCP 每移动一个文件都要开一条 exec 通道。
    Scp {
        session: Arc<SshSession>,
        note: String,
    },
}

impl Files {
    /// 没法列目录时给出的解释：带上"为什么降级 / 该怎么修"。
    fn unavailable(&self) -> String {
        match self {
            Files::Sftp(_) => "文件面板不可用：SFTP 未就绪".to_string(),
            Files::Scp { note, .. } => note.clone(),
        }
    }
}

#[derive(Default)]
pub struct Registry {
    next_id: Mutex<u32>,
    entries: Mutex<HashMap<u32, Entry>>,
    /// 每会话一个"要不要停"的开关。整目录传输是长动作，用户点取消就得真的停；
    /// 单文件传到一半没法中断（协议层没有 abort），所以这个开关只在文件与文件之间生效。
    cancels: Mutex<HashMap<u32, Arc<AtomicBool>>>,
    /// 单任务取消闸，按前端传下来的 job 令牌索引。会话级 `cancels` 是一刀切，
    /// 这里只掐一条：同一会话里并发的另一条传输照跑到完。
    /// 两道闸在 `Sftp::stopped` 处取或，所以「队列全取消」仍能靠会话闸一次停干净。
    stops: Arc<Mutex<HashMap<String, Arc<AtomicBool>>>>,
    /// 单任务暂停门，按前端传下来的 job 令牌索引。同一个会话并发两条传输时，
    /// 暂停只冻住自己那条，不能像取消那样一刀切整台会话。
    pauses: Arc<Mutex<HashMap<String, Arc<PauseGate>>>>,
    /// 单任务限速门，同样按 job 令牌索引。队级 `sftp_set_rate` 管整台会话的合计，
    /// 这里管某一条任务自己的上限；两道都过，实际速度取更紧的那条。
    caps: Arc<Mutex<HashMap<String, Arc<RateGate>>>>,
    /// 端口转发。按转发 id 存，条目里记住属于哪条会话，断开时一起撤。
    forwards: Mutex<HashMap<u32, ForwardEntry>>,
    next_forward_id: Mutex<u32>,
    /// 守护上传。一个会话最多一条，开新的就把旧的停掉。
    watches: Mutex<HashMap<u32, Arc<WatchShared>>>,
    /// 全局续传策略。设置面板改一次，之后所有传输（单文件、整目录、同步、拖出）都按它走；
    /// 出厂是「自动 + 100 KB」，和 WinSCP 的默认口径一致。
    resume: Mutex<Resume>,
    /// 并发读片深度（0 = 出厂 6）。读前取的收益来自「多条请求同时在飞」，
    /// 但远端只给一两个句柄的 NAS 上，开太多只会白占句柄——所以做成用户能选的档，
    /// 出厂 6，后端仍会在句柄不够时自动按拿到的条数降级。
    prefetch: Mutex<usize>,
    /// 交互认证的等待表。协议层问一句、这里挂一条，界面答完才让握手往下走。
    /// 单独包一层 `Arc` 是为了能把它 clone 进 prompter 闭包——命令里的 `State`
    /// 活得没闭包久，直连借用过不了编译。
    auths: Arc<AuthWaits>,
    /// 连上到界面认领之间的那段输出。认领过的条目留着（`attached = true`），
    /// 之后每段直接 emit；断开时整条删掉。
    pending: Mutex<HashMap<u32, PendingOut>>,
    /// 正在读的目录快照，按 (会话, 路径) 索引。每次进目录/刷新新建一份，
    /// 滚页与「载入中」轮询接着读同一份——不再每翻一页就重列一遍整棵目录。
    dirs: Mutex<HashMap<(u32, String), Arc<DirFill>>>,
}

/// 一次目录列举的进行中快照：后台按批往里填，界面随时来取当前这批。
struct DirFill {
    /// 已经读到的条目（按服务端给出的顺序，排序交给 `shape_items` 按请求做）
    items: std::sync::Mutex<Vec<RemoteEntry>>,
    /// 读完了（含失败）：`total` 从此就是真数
    done: AtomicBool,
    /// 失败原因。读目录读到一半断了要如实说，不能装成「目录就这么点东西」
    failed: std::sync::Mutex<Option<String>>,
    started: Instant,
    /// 被更新的一次列举取代了：后台任务看到就收手，句柄还回去
    gone: AtomicBool,
    /// 有新一批入库 / 读完了，叫醒等第一屏的人
    notify: tokio::sync::Notify,
    /// 「条目数 + 上次变化时刻」：走读器卡住时据此按已知条目结账（见 `sftp_list`）
    stall: std::sync::Mutex<Option<(usize, Instant)>>,
}

/// 交互认证的提问等待表：id → 应答通道。
///
/// 一次连接可能问多轮（口令一轮、验证码一轮），每轮一条 id，答一轮删一条。
/// 界面取消时回 `None`，协议层据此判失败并按「取消即断开」收尾。
/// 一轮提问的应答：`Some(答案)` 是照答，`None` 是界面取消。
type Answers = Option<Vec<String>>;
/// 开一条等待：拿到的 id 递给界面，receivers 那一头由认证协程等。
type AuthWait = (u64, oneshot::Receiver<Answers>);

#[derive(Default)]
pub struct AuthWaits {
    next: Mutex<u64>,
    waits: Mutex<HashMap<u64, oneshot::Sender<Answers>>>,
}

impl AuthWaits {
    fn open(&self) -> Result<AuthWait, String> {
        let (tx, rx) = oneshot::channel();
        let id = {
            let mut n = self.next.lock().map_err(|_| "内部锁出错")?;
            *n += 1;
            *n
        };
        self.waits.lock().map_err(|_| "内部锁出错")?.insert(id, tx);
        Ok((id, rx))
    }

    fn answer(&self, id: u64, answers: Option<Vec<String>>) -> bool {
        let tx = self.waits.lock().ok().and_then(|mut w| w.remove(&id));
        match tx {
            // 会话已经走了（超时或用户断开）时 send 会失败，这不算界面的错
            Some(tx) => tx.send(answers).is_ok(),
            None => false,
        }
    }

    /// 给 `auths` 拍个快照，供单测与诊断看「还挂着几条」。
    #[cfg_attr(not(test), allow(dead_code))]
    fn pending(&self) -> usize {
        self.waits.lock().map(|w| w.len()).unwrap_or(0)
    }
}

/// 守护上传的共享状态：任务线程写，命令读，前端轮询。
struct WatchShared {
    stop: AtomicBool,
    status: Mutex<SyncWatchStatus>,
}

/// 守护上传状态。`running` 为 false 时，其余数字仍是最后一次的结果，方便界面交代。
#[derive(Serialize, Clone, Default)]
pub struct SyncWatchStatus {
    running: bool,
    stopping: bool,
    uploaded: u64,
    bytes: u64,
    failed: u64,
    last_ms: u64,
    message: String,
    local_root: String,
    remote_root: String,
}

/// 守护上传对本地文件的最小指纹。用完整 `SystemTime`，同一秒内保存两次也不会漏。
#[derive(Clone, Debug, PartialEq, Eq)]
struct WatchStamp {
    is_dir: bool,
    size: u64,
    modified: Option<SystemTime>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
struct WatchChange {
    rel: String,
    is_dir: bool,
}

struct ForwardEntry {
    session_id: u32,
    runtime: ForwardRuntime,
}

#[derive(Deserialize, Default)]
pub struct JumpInput {
    host: String,
    port: u16,
    user: String,
    password: Option<String>,
    keyfile: Option<String>,
    /// 这一跳是否也用 ssh-agent。不填时跟随本次连接的选择：
    /// 选了 agent 认证的人，跳板机几乎都不会单独再配一套口令。
    use_agent: Option<bool>,
}

/// 前端连下来的一份日志设置。字段全可空：老清单里没有 `log` 时就是「不记」。
#[derive(Deserialize, Default)]
pub struct LogInput {
    #[serde(default)]
    enabled: bool,
    name: Option<String>,
    dir: Option<String>,
    template: Option<String>,
    scope: Option<String>,
    mode: Option<String>,
    /// 连接前用户自己挑的整条路径；空则仍按 dir + template 展开。
    path: Option<String>,
}

#[derive(Deserialize)]
pub struct ForwardSpecInput {
    kind: String,
    bind_host: String,
    bind_port: u16,
    target_host: Option<String>,
    target_port: Option<u16>,
}

#[derive(Serialize, Clone)]
pub struct ForwardView {
    id: u32,
    session_id: u32,
    kind: String,
    bind_host: String,
    bind_port: u16,
    target_host: String,
    target_port: u16,
}

fn forward_view(id: u32, session_id: u32, info: &ForwardInfo) -> ForwardView {
    ForwardView {
        id,
        session_id,
        kind: info.kind.as_str().to_string(),
        bind_host: info.bind_host.clone(),
        bind_port: info.bind_port,
        target_host: info.target_host.clone(),
        target_port: info.target_port,
    }
}

fn parse_forward(input: ForwardSpecInput) -> Result<ForwardSpec, String> {
    let kind = match input.kind.as_str() {
        "local" => ForwardKind::Local,
        "remote" => ForwardKind::Remote,
        "dynamic" => ForwardKind::Dynamic,
        _ => return Err(format!("未知的转发类型：{}", input.kind)),
    };
    Ok(ForwardSpec {
        kind,
        bind_host: input.bind_host,
        bind_port: input.bind_port,
        target_host: input.target_host.unwrap_or_default(),
        target_port: input.target_port.unwrap_or(0),
    })
}

fn next_forward_id(reg: &Registry) -> Result<u32, String> {
    let mut n = reg.next_forward_id.lock().map_err(|_| "内部锁出错")?;
    *n += 1;
    Ok(*n)
}

fn cancel_of(reg: &Registry, id: u32) -> Arc<AtomicBool> {
    let mut map = match reg.cancels.lock() {
        Ok(m) => m,
        Err(e) => e.into_inner(),
    };
    map.entry(id)
        .or_insert_with(|| Arc::new(AtomicBool::new(false)))
        .clone()
}

/// 取（或先建）一条传输自己的取消闸。和暂停门同理：开跑前先建，
/// 用户刚开跑就点取消那一拍才不会落空。
fn stop_of(reg: &Registry, job: &str) -> Arc<AtomicBool> {
    let mut map = match reg.stops.lock() {
        Ok(m) => m,
        Err(e) => e.into_inner(),
    };
    map.entry(job.to_string())
        .or_insert_with(|| Arc::new(AtomicBool::new(false)))
        .clone()
}

/// 命令退出时把取消闸收掉。不清会在表里留一堆置了位的死标记，
/// 下次同 key 的任务一开跑就被自己掐死。
struct StopLease {
    map: Arc<Mutex<HashMap<String, Arc<AtomicBool>>>>,
    job: String,
}

impl StopLease {
    fn new(reg: &Registry, job: String) -> Self {
        Self {
            map: Arc::clone(&reg.stops),
            job,
        }
    }
}

impl Drop for StopLease {
    fn drop(&mut self) {
        let mut map = match self.map.lock() {
            Ok(m) => m,
            Err(e) => e.into_inner(),
        };
        map.remove(&self.job);
    }
}

/// 取（或先建）一条传输的暂停门。先建出来再开跑，才不会漏掉
/// "刚点开始就点暂停"那一拍：那时传输命令还没走到挂门的地方。
fn pause_of(reg: &Registry, job: &str) -> Arc<PauseGate> {
    let mut map = match reg.pauses.lock() {
        Ok(m) => m,
        Err(e) => e.into_inner(),
    };
    map.entry(job.to_string())
        .or_insert_with(|| Arc::new(PauseGate::new()))
        .clone()
}

/// 取（或先建）一条传输自己的限速门。和暂停门同理：先建出来再开跑，
/// 用户刚开跑就改档那一拍才不会落空。`bps = 0` 表示这条不额外限速。
fn cap_of(reg: &Registry, job: &str) -> Arc<RateGate> {
    let mut map = match reg.caps.lock() {
        Ok(m) => m,
        Err(e) => e.into_inner(),
    };
    map.entry(job.to_string())
        .or_insert_with(|| Arc::new(RateGate::new(0)))
        .clone()
}

/// 命令退出时把限速门收掉，免得跑一天攒一堆死令牌。
struct CapLease {
    map: Arc<Mutex<HashMap<String, Arc<RateGate>>>>,
    job: String,
}

impl CapLease {
    fn new(reg: &Registry, job: String) -> Self {
        Self {
            map: Arc::clone(&reg.caps),
            job,
        }
    }
}

impl Drop for CapLease {
    fn drop(&mut self) {
        let mut map = match self.map.lock() {
            Ok(m) => m,
            Err(e) => e.into_inner(),
        };
        map.remove(&self.job);
    }
}

/// 命令退出时把暂停门收掉。用 RAII 而不是在每个 `?` 前手写清理：
/// 远端 mkdir / 单文件传输出错时也能把表项删掉，跑一天不会攒一堆死令牌。
struct PauseLease {
    map: Arc<Mutex<HashMap<String, Arc<PauseGate>>>>,
    job: String,
}

impl PauseLease {
    fn new(reg: &Registry, job: String) -> Self {
        Self {
            map: Arc::clone(&reg.pauses),
            job,
        }
    }
}

impl Drop for PauseLease {
    fn drop(&mut self) {
        let mut map = match self.map.lock() {
            Ok(m) => m,
            Err(e) => e.into_inner(),
        };
        map.remove(&self.job);
    }
}

#[derive(Serialize, Clone)]
pub struct ShellPayload {
    id: u32,
    kind: String,
    text: String,
}

/// 连上到界面认领之间那一段的输出。
///
/// 后端 shell 一开就可能吐字节（登录横幅、`$ ` 提示符、motd、`e2e-emit-warn` 那种主动行），
/// 而界面那边要等 `ssh_connect` 返回后才建出终端。中间这段以前直接 emit，前端 `S.get(id)` 还是个
/// 空值就整段丢——用户看到的是「刚连上时缺了头几行」。这里先攒着，认领时一次性交回去。
///
/// 上限 256 KB：正常提示符几 KB 就够，攒到超过说明界面根本没来认领（窗口崩了），
/// 那就只留最后这段并在前面写明丢了多少，不无限吃内存。
#[derive(Default)]
struct PendingOut {
    buf: Vec<ShellPayload>,
    bytes: usize,
    dropped: usize,
    attached: bool,
}

const PENDING_CAP: usize = 256 * 1024;

impl PendingOut {
    fn push(&mut self, p: ShellPayload) {
        self.bytes += p.text.len();
        self.buf.push(p);
        while self.bytes > PENDING_CAP && self.buf.len() > 1 {
            if let Some(old) = self.buf.first() {
                self.dropped += old.text.len();
                self.bytes -= old.text.len();
            }
            self.buf.remove(0);
        }
        // 丢弃过就得让用户知道少了东西，而不是装作这是完整开头
        if self.dropped > 0 {
            if let Some(first) = self.buf.first_mut() {
                first.text = format!(
                    "\r\n\x1b[2m[连接初期还有 {} 字节没留住，界面认领太晚]\x1b[0m\r\n{}",
                    self.dropped, first.text
                );
                self.dropped = 0;
            }
        }
    }
}

fn known_hosts_path(app: &AppHandle) -> Result<std::path::PathBuf, String> {
    let dir = app
        .path()
        .app_config_dir()
        .map_err(|e| format!("取配置目录失败：{e}"))?;
    Ok(dir.join("known_hosts"))
}

/// 设置里「已知主机」要的一行。
#[derive(Serialize, Clone)]
pub struct HostRecord {
    host: String,
    port: u16,
    fingerprint: String,
}

/// 已记录的主机指纹清单（按 host:port 升序）。
#[tauri::command]
pub fn hosts_list(app: AppHandle) -> Result<Vec<HostRecord>, String> {
    let kh = KnownHosts::load(known_hosts_path(&app)?);
    Ok(kh
        .records()
        .into_iter()
        .map(|r| HostRecord {
            host: r.host,
            port: r.port,
            fingerprint: r.fingerprint,
        })
        .collect())
}

/// 删掉一台主机的记录，下次连接重新走首次信任。返回是否真的删了。
#[tauri::command]
pub fn hosts_forget(app: AppHandle, host: String, port: u16) -> Result<bool, String> {
    let mut kh = KnownHosts::load(known_hosts_path(&app)?);
    Ok(kh.forget(&host, port))
}

/// 用户当场确认"就是这台机器、只是重装过"之后，用本次指纹覆盖旧记录。
/// 界面上的「信任这台机器，继续连」直接落这条，不再把人赶去设置里翻。
#[tauri::command]
pub fn hosts_trust(
    app: AppHandle,
    host: String,
    port: u16,
    fingerprint: String,
) -> Result<(), String> {
    if fingerprint.trim().is_empty() {
        return Err("本次指纹是空的，没法记".into());
    }
    let mut kh = KnownHosts::load(known_hosts_path(&app)?);
    kh.trust(&host, port, &fingerprint);
    Ok(())
}

/// 本机 agent 的现状。界面用它决定「ssh-agent」这个选项能不能点、旁边写什么。
#[derive(Serialize, Clone)]
pub struct AgentStatus {
    available: bool,
    endpoint: String,
    keys: usize,
    error: Option<String>,
}

/// 探一次本机 ssh-agent。只读、不会改动 agent 里的任何东西。
#[tauri::command]
pub async fn agent_probe(socket: Option<String>) -> AgentStatus {
    let info = portio_ssh::probe_agent(socket.as_deref()).await;
    AgentStatus {
        available: info.available(),
        endpoint: info.endpoint,
        keys: info.keys,
        error: info.error,
    }
}

/// 记录文件在哪，给想手动看一眼的人一个路径。
#[tauri::command]
pub fn hosts_path(app: AppHandle) -> Result<String, String> {
    Ok(known_hosts_path(&app)?.display().to_string())
}

/// 建连失败的对外文本：密钥变了要带上前端能解析的前缀，其它错误照原样给。
///
/// 抽成函数是为了能被单测钉住——这条前缀是 app 与界面之间的约定，
/// 以前它只在 `verify` 之后那半段代码里拼，而真正的变更早在握手阶段就被拒了，
/// 于是界面等的那句"指纹对不上"一直没人发。
///
/// 三跳以上时优先用跳板的标记：主机那条只说"某台变了"，跳板那条才说得清是第几跳。
fn connect_error_text(e: portio_ssh::SshError) -> String {
    e.hostkey_changed_tag()
        .or_else(|| e.hop_hostkey_changed_tag())
        .unwrap_or_else(|| e.to_string())
}

/// 交互认证的对外提问口。
///
/// 两件事在这里定死：
/// 1. 只有「一问、要的是不回显的口令、手头也确实存了口令」才自动用口令答，且只许用一次。
///    多问（口令 + 验证码）或要回显的输入一律问人——猜错会锁账号。
/// 2. 其余情况推给界面等，等 3 分钟没人答就按取消处理，否则连接一直吊着，
///    用户看到的是「点了连接没反应」。
fn auth_prompter(
    auths: Arc<AuthWaits>,
    on_auth: Channel<String>,
    password: Option<String>,
) -> Prompter {
    let used_pw = Arc::new(AtomicBool::new(false));
    Arc::new(move |ch: AuthChallenge| {
        let auths = auths.clone();
        let on_auth = on_auth.clone();
        let used_pw = used_pw.clone();
        let pw = password.clone();
        Box::pin(async move {
            if ch.prompts.len() == 1 && !ch.prompts[0].echo {
                if let Some(p) = pw.as_deref().filter(|p| !p.is_empty()) {
                    if !used_pw.swap(true, Ordering::SeqCst) {
                        return Ok(vec![p.to_string()]);
                    }
                }
            }

            let (id, rx) = auths
                .open()
                .map_err(|e| SshError::AuthFailed(format!("建不了提问通道：{e}")))?;
            let payload = serde_json::json!({
                "id": id,
                "name": ch.name,
                "instructions": ch.instructions,
                "prompts": ch.prompts
                    .iter()
                    .map(|p| serde_json::json!({ "text": p.text, "echo": p.echo }))
                    .collect::<Vec<_>>(),
            });
            if on_auth.send(payload.to_string()).is_err() {
                auths.answer(id, None);
                return Err(SshError::AuthFailed("界面已经走了，提问没处问".into()));
            }

            match tokio::time::timeout(Duration::from_secs(180), rx).await {
                Err(_) => {
                    // 顺手把留在表里的通道删掉，免得越挂越多
                    auths.answer(id, None);
                    Err(SshError::AuthFailed(
                        "服务器提问等了三分钟没有应答，已放弃本次连接".into(),
                    ))
                }
                Ok(Err(_)) => Err(SshError::AuthFailed("提问通道已关闭".into())),
                Ok(Ok(None)) => Err(SshError::AuthFailed("已取消服务器提问".into())),
                Ok(Ok(Some(answers))) => Ok(answers),
            }
        }) as Pin<Box<dyn Future<Output = AuthReply> + Send>>
    })
}

/// 界面作答。返回 false 表示这条提问已经过期（连接超时、已断开）。
#[tauri::command]
pub fn ssh_auth_answer(reg: State<'_, Registry>, prompt_id: u64, answers: Vec<String>) -> bool {
    reg.auths.answer(prompt_id, Some(answers))
}

/// 界面取消。协议层据此判失败并断开，不留半连的会话。
#[tauri::command]
pub fn ssh_auth_cancel(reg: State<'_, Registry>, prompt_id: u64) -> bool {
    reg.auths.answer(prompt_id, None)
}

/// 生成密钥的结果。字段全部给人看或给界面填表，不藏在后端。
#[derive(Serialize, Clone)]
#[serde(rename_all = "camelCase")]
pub struct KeyView {
    kind: String,
    private_path: String,
    public_path: String,
    public_line: String,
    fingerprint: String,
    bits: usize,
}

/// 密钥默认落在哪里：用户主目录下的 `.ssh`，和 OpenSSH 一个地方。
fn default_key_dir() -> Result<PathBuf, String> {
    let home = std::env::var("USERPROFILE")
        .or_else(|_| std::env::var("HOME"))
        .map_err(|_| "拿不到用户主目录，请手动指定密钥目录".to_string())?;
    Ok(PathBuf::from(home).join(".ssh"))
}

/// 生成一对密钥。同名已存在时往后顺延，绝不覆盖。
#[tauri::command]
pub fn ssh_keygen(
    kind: String,
    comment: Option<String>,
    dir: Option<String>,
) -> Result<KeyView, String> {
    let kind = KeyKind::parse(&kind)
        .ok_or_else(|| format!("不支持的密钥类型：{kind}（可选 ed25519、rsa-3072）"))?;
    let target = match dir.filter(|d| !d.trim().is_empty()) {
        Some(d) => PathBuf::from(d),
        None => default_key_dir()?,
    };
    let files = generate_key(
        kind,
        comment.as_deref().unwrap_or("portio"),
        target.as_path(),
    )
    .map_err(|e| e.to_string())?;
    Ok(KeyView {
        kind: files.kind.as_str().to_string(),
        private_path: files.private_path.display().to_string(),
        public_path: files.public_path.display().to_string(),
        public_line: files.public_line,
        fingerprint: files.fingerprint,
        bits: files.bits,
    })
}

/// 公钥行是否只含安全字符。它要被原样塞进远端 shell 的单引号里，
/// 所以连换行、单引号、反引号都不能放过去。
fn safe_key_line(line: &str) -> bool {
    let line = line.trim();
    if line.is_empty() || !line.contains(' ') {
        return false;
    }
    let ok_type = line
        .split_whitespace()
        .next()
        .map(|t| {
            matches!(
                t,
                "ssh-ed25519"
                    | "ssh-rsa"
                    | "ecdsa-sha2-nistp256"
                    | "ecdsa-sha2-nistp384"
                    | "ecdsa-sha2-nistp521"
                    | "sk-ssh-ed25519@openssh.com"
                    | "sk-ecdsa-sha2-nistp256@openssh.com"
            )
        })
        .unwrap_or(false);
    ok_type
        && line
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || " +/=@._-".contains(c))
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct DeployView {
    added: bool,
    target: String,
}

/// 读出一把密钥的公钥行：给 `.pub` 就直接读，给私钥就现导。
fn public_line_of(key_path: &std::path::Path) -> Result<String, String> {
    let as_pub = if key_path
        .extension()
        .map(|e| e.eq_ignore_ascii_case("pub"))
        .unwrap_or(false)
    {
        key_path.to_path_buf()
    } else {
        let mut p = key_path.to_path_buf().into_os_string();
        p.push(".pub");
        PathBuf::from(p)
    };
    if as_pub.is_file() {
        let text = std::fs::read_to_string(&as_pub)
            .map_err(|e| format!("读 {} 失败：{e}", as_pub.display()))?;
        return text
            .lines()
            .map(str::trim)
            .find(|l| !l.is_empty() && !l.starts_with('#'))
            .map(|l| l.to_string())
            .ok_or_else(|| format!("{} 里没有公钥行", as_pub.display()));
    }
    // 只剩私钥也能用：现导一份，省得用户先去 ssh-keygen -y
    let key = portio_ssh::load_private(key_path).map_err(|e| {
        format!(
            "{} 既没有同名 .pub，也当私钥读不了：{e}",
            key_path.display()
        )
    })?;
    key.public_key()
        .to_openssh()
        .map_err(|e| format!("从私钥导出公钥失败：{e}"))
}

/// 把公钥追加到**已连接会话**那台机器的 `~/.ssh/authorized_keys`。
///
/// 已经在了就什么都不写（返回 `added: false`）；不碰既有权限制——
/// 用户那台机器上 sshd 可能开着 StrictModes，动权限反而会把登录弄坏。
#[tauri::command]
pub async fn ssh_deploy_key(
    reg: State<'_, Registry>,
    id: u32,
    key_path: String,
) -> Result<DeployView, String> {
    let path = PathBuf::from(key_path.trim());
    if !path.is_file() {
        return Err(format!("找不到密钥文件：{}", path.display()));
    }
    let public_line = public_line_of(&path)?;
    if !safe_key_line(&public_line) {
        return Err("公钥格式不对：应形如「ssh-ed25519 AAAA… 注释」，且不含引号与换行".into());
    }
    let session = {
        let entries = reg.entries.lock().map_err(|_| "内部锁出错")?;
        let entry = entries.get(&id).ok_or("会话不存在或已断开")?;
        entry.session.clone().ok_or("会话没有活动的连接")?
    };
    let quoted = format!("'{}'", public_line.trim());
    let target = "~/.ssh/authorized_keys".to_string();

    let (code, ..) = session
        .exec_capture(
            &format!("grep -qxF {quoted} {target} 2>/dev/null"),
            Duration::from_secs(15),
        )
        .await
        .map_err(|e| format!("检查是否已有该公钥失败：{e}"))?;
    if code == 0 {
        return Ok(DeployView {
            added: false,
            target,
        });
    }

    let script = format!(
        "umask 077; mkdir -p ~/.ssh || exit 1; touch {target} || exit 1; \
         grep -qxF {quoted} {target} || printf '%s\\n' {quoted} >> {target}"
    );
    let (code, out, err) = session
        .exec_capture(&script, Duration::from_secs(20))
        .await
        .map_err(|e| format!("写入公钥失败：{e}"))?;
    if code != 0 {
        let detail = if err.trim().is_empty() {
            out.trim()
        } else {
            err.trim()
        };
        return Err(format!(
            "写入公钥被拒绝（退出码 {code}）：{}",
            if detail.is_empty() {
                "远端没有说明原因"
            } else {
                detail
            }
        ));
    }
    Ok(DeployView {
        added: true,
        target,
    })
}

/// 建连 + 认证 + 开 PTY。成功后返回会话 id，之后的输入/改尺寸都带这个 id。
#[tauri::command]
#[allow(clippy::too_many_arguments)]
pub async fn ssh_connect(
    app: AppHandle,
    reg: State<'_, Registry>,
    host: String,
    port: u16,
    user: String,
    password: Option<String>,
    keyfile: Option<String>,
    cols: u32,
    rows: u32,
    // 老的单跳参数，保留给还没改过来的调用方；给了 `jumps` 就以那边为准。
    jump: Option<JumpInput>,
    // 跳板链，从第一跳排到最后一跳。空 = 直连。
    jumps: Option<Vec<JumpInput>>,
    // 本次连接用本机 ssh-agent 认证（而不是口令或私钥文件）。
    use_agent: Option<bool>,
    // 连上后请服务器开 agent 转发，让远端进程也能用本机 agent。
    forward_agent: Option<bool>,
    // 指定 agent 端点；留空按平台默认（Windows 是 \\.\pipe\openssh-ssh-agent）。
    agent_socket: Option<String>,
    log: Option<LogInput>,
    on_handshake: Channel<String>,
    // 服务器要人答话时的出口（keyboard-interactive）。必传：只挂交互认证的机器
    // （RHEL 系、堡垒机）不给通道就连不上，与其留个静默失败的口子，不如让前端每次都给。
    on_auth: Channel<String>,
    // 开这条会话的窗口 label。留空按主窗算，老的调用方不用改。
    win: Option<String>,
) -> Result<u32, String> {
    let prompter = auth_prompter(
        reg.auths.clone(),
        on_auth,
        match &password {
            Some(p) if !p.is_empty() => Some(p.clone()),
            _ => None,
        },
    );
    let agent_auth = use_agent.unwrap_or(false);
    let socket = agent_socket.filter(|s| !s.trim().is_empty());
    let auth = if agent_auth {
        AuthMethod::Agent {
            socket: socket.clone(),
        }
    } else {
        match (password, keyfile) {
            (Some(password), _) if !password.is_empty() => AuthMethod::Password { password },
            (None, Some(keyfile)) => AuthMethod::PrivateKeyFile { path: keyfile },
            // 既没口令也没私钥：只挂键盘交互的机器（RHEL 系、堡垒机）就靠现场问。
            // 以前这里直接报「缺少认证方式」，那类机器永远进不去。
            _ => AuthMethod::Interactive,
        }
    };

    let mut opts = options(host, Some(port), user, auth);
    opts.forward_agent = forward_agent.unwrap_or(false);

    // 老的单跳参数并进链里，两条路径最后都走同一套多跳实现。
    let mut hop_inputs: Vec<JumpInput> = jumps.unwrap_or_default();
    if hop_inputs.is_empty() {
        if let Some(j) = jump {
            hop_inputs.push(j);
        }
    }

    let mut hop_opts: Vec<portio_ssh::ConnectOptions> = Vec::with_capacity(hop_inputs.len());
    for (i, j) in hop_inputs.into_iter().enumerate() {
        let which = i + 1;
        let jhost = j.host.trim().to_string();
        if jhost.is_empty() {
            return Err(format!("第 {which} 跳的主机地址是空的"));
        }
        let juser = j.user.trim().to_string();
        if juser.is_empty() {
            return Err(format!("第 {which} 跳的用户名是空的"));
        }
        let jauth = if j.use_agent.unwrap_or(agent_auth) {
            AuthMethod::Agent {
                socket: socket.clone(),
            }
        } else {
            match (
                j.password.filter(|p| !p.is_empty()),
                j.keyfile.filter(|k| !k.is_empty()),
            ) {
                (Some(password), _) => AuthMethod::Password { password },
                (None, Some(keyfile)) => AuthMethod::PrivateKeyFile { path: keyfile },
                // 堡垒机最常见的形态就是「只挂键盘交互」：凭据全靠现场问
                _ => AuthMethod::Interactive,
            }
        };
        let mut hop = options(
            jhost,
            Some(if j.port == 0 { 22 } else { j.port }),
            juser,
            jauth,
        );
        // 转发只挂在最终主机上：链中间那台转发出去没有接收方，
        // 而 OpenSSH 也是把 auth-agent 请求发在会话所在的那条连接上。
        hop.forward_agent = false;
        hop_opts.push(hop);
    }

    let kh_path = known_hosts_path(&app)?;
    let mut kh = KnownHosts::load(kh_path);
    let expected = kh.fingerprint_of(&opts.host.host, opts.host.port);
    let hop_expected: Vec<Option<String>> = hop_opts
        .iter()
        .map(|h| kh.fingerprint_of(&h.host.host, h.host.port))
        .collect();

    let (session, fingerprint, hop_fingerprints) = SshSession::connect_via_chain_with(
        &opts,
        expected,
        &hop_opts,
        &hop_expected,
        Duration::from_secs(12),
        prompter,
    )
    .await
    .map_err(connect_error_text)?;

    match kh
        .verify(&opts.host.host, opts.host.port, &fingerprint)
        .map_err(|e| e.to_string())?
    {
        // 正常路径走不到这里（上面 connect 已经按记录拒掉变更），留着当兜底：
        // 将来若有调用方绕过 expected 直连，仍然要给前端同一个前缀。
        HostKeyVerdict::Changed { previous } => {
            let _ = session.disconnect().await;
            return Err(format!("HOSTKEY_CHANGED|{previous}|{fingerprint}"));
        }
        verdict => {
            let first = verdict == HostKeyVerdict::FirstSeen;
            let _ = on_handshake.send(format!("{fingerprint}|{first}"));
        }
    }

    // 每一跳的指纹都进 known_hosts：下次再走同一台，就不该再问一遍。
    for (i, (hop, fp)) in hop_opts.iter().zip(hop_fingerprints.iter()).enumerate() {
        if let HostKeyVerdict::Changed { previous } = kh
            .verify(&hop.host.host, hop.host.port, fp)
            .map_err(|e| e.to_string())?
        {
            let _ = session.disconnect().await;
            return Err(format!(
                "HOPHOSTKEY_CHANGED|{}|{}:{}|{previous}|{fp}",
                i + 1,
                hop.host.host,
                hop.host.port
            ));
        }
    }

    // 日志在开 shell 之前就打开：连上后的第一条输出（motd / 登录横幅）也得进去。
    // 开不了就当场报错，而不是连上之后静默不记——用户开日志就是为了"万一要看"。
    let log_cfg = log.unwrap_or_default();
    let spec = LogSpec {
        enabled: log_cfg.enabled,
        dir: log_cfg.dir.unwrap_or_default(),
        template: log_cfg.template.unwrap_or_default(),
        scope: log_cfg.scope.unwrap_or_default(),
        mode: log_cfg.mode.unwrap_or_default(),
        file: log_cfg.path.unwrap_or_default(),
    };
    let (date, time) = session_log::now_date_time();
    let default_name = format!("{}@{}", opts.user, opts.host.host);
    let stamp = Stamp {
        name: log_cfg
            .name
            .filter(|n| !n.trim().is_empty())
            .unwrap_or(default_name),
        host: opts.host.host.clone(),
        user: opts.user.clone(),
        port: opts.host.port,
        date,
        time,
    };
    let default_dir = app
        .path()
        .app_log_dir()
        .map_err(|e| format!("拿不到日志目录：{e}"))?
        .join("sessions");
    let mut log = SessionLog::open(&spec, &stamp, &default_dir)
        .map_err(|e| format!("会话日志：{e}（可在连接设置里关掉日志）"))?;
    let log_path = log.as_ref().map(|l| l.path().display().to_string());

    let id = {
        let mut n = reg.next_id.lock().map_err(|_| "内部锁出错")?;
        *n += 1;
        *n
    };

    let (ev_tx, mut ev_rx) = unbounded_channel::<ShellEvent>();
    let (cmd_tx, cmd_rx) = unbounded_channel::<ShellCommand>();

    // 摆好接漏的筐再开 shell：登录横幅、提示符就在 `open_shell` 之后立刻到，
    // 筐晚放一步就仍然是「刚连上缺头几行」。
    reg.pending
        .lock()
        .map_err(|_| "内部锁出错")?
        .insert(id, PendingOut::default());

    session
        .open_shell(PtySize { cols, rows }, ev_tx, cmd_rx)
        .await
        .map_err(|e| e.to_string())?;

    // SFTP 不再是"连上"的前提，也不再是文件面板的唯一出路。
    // OpenWrt 这类精简系统的 dropbear 没有 sftp-server，以前这里一失败，整条连接就跟着报错，
    // 用户看到的是"SSH 连不上"，其实终端早就通了、WinSCP 也是靠 SCP 传的文件。
    let session = Arc::new(session);
    let (files, sftp) = match session.open_sftp().await {
        Ok(mut sftp) => {
            // 取消标记跟着会话走：单文件搬运也要能在半路停下
            sftp.set_cancel(cancel_of(&reg, id));
            (Files::Sftp(sftp), true)
        }
        Err(err) => (
            Files::Scp {
                session: session.clone(),
                note: format!("{}（已改用 SCP 传输）", err),
            },
            false,
        ),
    };

    reg.entries.lock().map_err(|_| "内部锁出错")?.insert(
        id,
        Entry {
            session: Some(session),
            tx: cmd_tx,
            files: Arc::new(AsyncMutex::new(files)),
            rate: Arc::new(RateGate::new(0)),
            sftp,
            log_path,
            who: format!("{}@{}:{}", stamp.user, stamp.host, stamp.port),
            owner: owner_label(win),
        },
    );

    let app_for_task = app.clone();
    tokio::spawn(async move {
        while let Some(ev) = ev_rx.recv().await {
            let (kind, text) = match ev {
                ShellEvent::Output(bytes) => {
                    // 先落盘再进界面：界面那边窗口最小化时写回调会被节流，日志不能跟着断。
                    if let Some(l) = log.as_mut() {
                        if let Err(err) = l.write(&bytes) {
                            crate::diag::write_entry(
                                &app_for_task,
                                "warn",
                                "session",
                                &format!("写会话日志失败：{err}"),
                            );
                        }
                    }
                    ("output", String::from_utf8_lossy(&bytes).to_string())
                }
                ShellEvent::Exit(code) => ("exit", code.to_string()),
                ShellEvent::Closed => ("closed", String::new()),
                ShellEvent::Error(err) => ("error", err),
            };
            let payload = ShellPayload {
                id,
                kind: kind.to_string(),
                text,
            };
            // 界面认领之前先攒着：`S.get(id)` 还没建出来时 emit 等于扔进水里。
            // 认领过（attached）就走原路直接 emit。
            let held = match app_for_task.state::<Registry>().pending.lock() {
                Ok(mut p) => match p.get_mut(&id) {
                    Some(slot) if !slot.attached => {
                        slot.push(payload.clone());
                        true
                    }
                    _ => false,
                },
                Err(_) => false,
            };
            if held {
                continue;
            }
            let _ = app_for_task.emit("shell", payload);
        }
    });

    Ok(id)
}

/// 这次连接的日志文件路径。没开日志返回 None；界面用它做「打开日志」。
#[tauri::command]
pub fn session_log_path(reg: State<'_, Registry>, id: u32) -> Result<Option<String>, String> {
    let map = reg.entries.lock().map_err(|_| "内部锁出错")?;
    Ok(map.get(&id).and_then(|e| e.log_path.clone()))
}

/// 认领这条会话「连上到现在」攒下的输出。界面建好终端后立刻叫一次，拿到的按原顺序补写。
///
/// 认领之后同一把锁里把 `attached` 置真，之后到达的每段直接 emit——两段不会既进缓冲又发事件，
/// 也不会出现「补写完了又漏一段」。重复认领返回空表（第一次已经把缓冲取走）。
#[tauri::command]
pub fn ssh_attach(reg: State<'_, Registry>, id: u32) -> Result<Vec<ShellPayload>, String> {
    let mut map = reg.pending.lock().map_err(|_| "内部锁出错")?;
    let slot = map.entry(id).or_default();
    if slot.attached {
        return Ok(Vec::new());
    }
    slot.attached = true;
    Ok(std::mem::take(&mut slot.buf))
}

#[tauri::command]
pub fn ssh_input(reg: State<'_, Registry>, id: u32, data: String) -> Result<(), String> {
    let map = reg.entries.lock().map_err(|_| "内部锁出错")?;
    let entry = map.get(&id).ok_or("会话不存在")?;
    entry
        .tx
        .send(ShellCommand::Data(data.into_bytes()))
        .map_err(|_| "会话已断开".to_string())
}

#[tauri::command]
pub fn ssh_resize(reg: State<'_, Registry>, id: u32, cols: u32, rows: u32) -> Result<(), String> {
    let map = reg.entries.lock().map_err(|_| "内部锁出错")?;
    let entry = map.get(&id).ok_or("会话不存在")?;
    entry
        .tx
        .send(ShellCommand::Resize { cols, rows })
        .map_err(|_| "会话已断开".to_string())
}

#[tauri::command]
pub async fn ssh_disconnect(reg: State<'_, Registry>, id: u32) -> Result<(), String> {
    teardown(reg.inner(), id).await
}

/// 收掉一条会话：撤转发、撤守护、摘条目、关连接、扔认领筐。
/// 单会话断开与整窗回收走同一条路，免得两处各写一半、关窗后漏撤转发。
async fn teardown(reg: &Registry, id: u32) -> Result<(), String> {
    // 断会话前先撤掉它名下的转发：远端监听是挂在 SSH 连接上的，
    // 连接断了之后再发 cancel 只会报错，条目还会永远留成「运行中」。
    stop_forwards(reg, id).await;
    stop_watch(reg, id);
    let entry = reg
        .entries
        .lock()
        .map_err(|_| "内部锁出错")?
        .remove(&id)
        .ok_or("会话不存在")?;
    let _ = entry.tx.send(ShellCommand::Close);
    if let Some(session) = entry.session {
        let _ = session.disconnect().await;
    }
    // 认领筐跟着会话走：断开的会话号不再复用，留着只会白占内存
    if let Ok(mut p) = reg.pending.lock() {
        p.remove(&id);
    }
    // 目录快照同理：连接没了，快照里的条目也没有再读的价值
    drop_session_dirs(reg, id);
    Ok(())
}

/// 窗口关掉时回收它开的会话，返回收掉几条。
///
/// 归属记在 `Entry.owner` 上而不是由前端在 `beforeunload` 里逐个断：窗口被任务管理器
/// 关掉、或前端还卡在某个 await 上时，那条路根本跑不到，连接会一直挂到进程退出。
pub async fn close_window_sessions(reg: &Registry, win: &str) -> usize {
    let ids: Vec<u32> = match reg.entries.lock() {
        Ok(map) => map
            .iter()
            .filter(|(_, e)| e.owner == win)
            .map(|(id, _)| *id)
            .collect(),
        Err(_) => return 0,
    };
    for id in &ids {
        let _ = teardown(reg, *id).await;
    }
    ids.len()
}

// ---------- 端口转发 ----------

async fn stop_forwards(reg: &Registry, session_id: u32) {
    let entries = {
        let Ok(mut map) = reg.forwards.lock() else {
            return;
        };
        let ids: Vec<u32> = map
            .iter()
            .filter(|(_, e)| e.session_id == session_id)
            .map(|(id, _)| *id)
            .collect();
        ids.into_iter()
            .filter_map(|id| map.remove(&id))
            .collect::<Vec<_>>()
    };
    for entry in entries {
        entry.runtime.stop().await;
    }
}

fn stop_watch(reg: &Registry, session_id: u32) {
    let Ok(mut map) = reg.watches.lock() else {
        return;
    };
    if let Some(shared) = map.remove(&session_id) {
        shared.stop.store(true, Ordering::Relaxed);
        if let Ok(mut st) = shared.status.lock() {
            st.running = false;
            st.stopping = false;
            st.message = "会话已断开，守护上传已停止".into();
        }
    }
}

#[tauri::command]
pub async fn forward_start(
    reg: State<'_, Registry>,
    id: u32,
    spec: ForwardSpecInput,
) -> Result<ForwardView, String> {
    let session = session_of(&reg, id)?;
    let spec = parse_forward(spec)?;
    let fid = next_forward_id(&reg)?;
    let runtime = start_forward(session, spec)
        .await
        .map_err(|e| e.to_string())?;
    let view = forward_view(fid, id, &runtime.info);
    reg.forwards.lock().map_err(|_| "内部锁出错")?.insert(
        fid,
        ForwardEntry {
            session_id: id,
            runtime,
        },
    );
    Ok(view)
}

#[tauri::command]
pub async fn forward_stop(reg: State<'_, Registry>, fid: u32) -> Result<(), String> {
    let entry = reg
        .forwards
        .lock()
        .map_err(|_| "内部锁出错")?
        .remove(&fid)
        .ok_or("转发不存在")?;
    entry.runtime.stop().await;
    Ok(())
}

#[tauri::command]
pub fn forward_list(reg: State<'_, Registry>, id: u32) -> Result<Vec<ForwardView>, String> {
    let map = reg.forwards.lock().map_err(|_| "内部锁出错")?;
    let mut rows: Vec<ForwardView> = map
        .iter()
        .filter(|(_, e)| e.session_id == id)
        .map(|(fid, e)| forward_view(*fid, e.session_id, &e.runtime.info))
        .collect();
    // HashMap 的遍历顺序每次都可能不同，按 id 排一下，列表别在刷新时换位置。
    rows.sort_by_key(|v| v.id);
    Ok(rows)
}

// ---------- 文件双栏 ----------

/// 给前端的一行文件数据。远端与本地共用一套字段，界面才能复用同一种行模板。
#[derive(Debug, Serialize, Clone)]
pub struct FileItem {
    name: String,
    path: String,
    size: u64,
    modified: i64,
    is_dir: bool,
    /// 权限串，`ls -l` 形态；本地（Windows）没有 POSIX 位，给 `—`
    perm: String,
}

impl FileItem {
    fn from_remote(e: RemoteEntry) -> Self {
        Self {
            perm: perm_string(e.perm, e.is_dir),
            name: e.name,
            path: e.path,
            size: e.size,
            modified: e.modified,
            is_dir: e.is_dir,
        }
    }
}

#[derive(Serialize, Clone)]
struct TransferPayload {
    id: u32,
    name: String,
    done: u64,
    total: u64,
    dir: String,
}

fn files_of(reg: &Registry, id: u32) -> Result<Arc<AsyncMutex<Files>>, String> {
    let map = reg.entries.lock().map_err(|_| "内部锁出错")?;
    let entry = map.get(&id).ok_or("会话不存在")?;
    Ok(entry.files.clone())
}

fn session_of(reg: &Registry, id: u32) -> Result<Arc<SshSession>, String> {
    let map = reg.entries.lock().map_err(|_| "内部锁出错")?;
    let entry = map.get(&id).ok_or("会话不存在")?;
    entry
        .session
        .clone()
        .ok_or_else(|| "会话没有可复用的 SSH 连接".to_string())
}

fn rate_of(reg: &Registry, id: u32) -> Result<Arc<RateGate>, String> {
    let map = reg.entries.lock().map_err(|_| "内部锁出错")?;
    let entry = map.get(&id).ok_or("会话不存在")?;
    Ok(entry.rate.clone())
}

fn is_sftp(reg: &Registry, id: u32) -> Result<bool, String> {
    let map = reg.entries.lock().map_err(|_| "内部锁出错")?;
    let entry = map.get(&id).ok_or("会话不存在")?;
    Ok(entry.sftp)
}

/// 当前续传策略。每次传输都现取一份：用户在设置里改完，下一条任务立刻按新口径走，
/// 不用重连、也不会把旧策略带进长任务。
fn resume_of(reg: &Registry) -> Resume {
    reg.resume.lock().map(|g| *g).unwrap_or_default()
}

/// 续传设置的界面形态。`min_bytes` 一并给出，前端不用自己乘 1024 再算一遍。
/// 字段名按前端惯例走 camelCase，别让界面里出现 `r.min_kb` 是 undefined 这种半截数据。
#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ResumeView {
    mode: String,
    min_kb: u64,
    min_bytes: u64,
}

impl ResumeView {
    fn of(r: Resume) -> Self {
        Self {
            mode: r.mode.as_str().to_string(),
            min_kb: r.min_bytes / 1024,
            min_bytes: r.min_bytes,
        }
    }
}

#[tauri::command]
pub fn resume_settings(reg: State<'_, Registry>) -> ResumeView {
    ResumeView::of(resume_of(&reg))
}

/// 改续传设置。`min_kb` 上限 1 GiB：比整盘还大的阈值等于「永不续传」，
/// 让用户明确用「关」表达，而不是填个天文数字自己都看不出结果。
#[tauri::command]
pub fn resume_settings_set(
    reg: State<'_, Registry>,
    mode: String,
    min_kb: u64,
) -> Result<ResumeView, String> {
    let resume = Resume::with_min_kb(ResumeMode::parse(&mode), min_kb.min(1024 * 1024));
    {
        let mut slot = reg.resume.lock().map_err(|_| "内部锁出错")?;
        *slot = resume;
    }
    Ok(ResumeView::of(resume))
}

/// 并发读片深度：出厂 6，夹在 1..=8。传 0 或越界一律落到夹紧后的值返回，
/// 免得界面上出现「填了 12、回读 12、实际跑 8」这种自相矛盾的数。
fn prefetch_clamp(n: usize) -> usize {
    if n == 0 {
        portio_ssh::sftp::DEFAULT_PREFETCH
    } else {
        n.clamp(1, 8)
    }
}

fn prefetch_of(reg: &Registry) -> usize {
    prefetch_clamp(reg.prefetch.lock().map(|g| *g).unwrap_or(0))
}

#[tauri::command]
pub fn prefetch_settings(reg: State<'_, Registry>) -> usize {
    prefetch_of(&reg)
}

/// 改并发读片深度。和续传策略一个口径：改完下一条任务立刻按新档走，长任务不回头改。
#[tauri::command]
pub fn prefetch_settings_set(reg: State<'_, Registry>, depth: usize) -> Result<usize, String> {
    let n = prefetch_clamp(depth);
    {
        let mut slot = reg.prefetch.lock().map_err(|_| "内部锁出错")?;
        *slot = n;
    }
    portio_ssh::sftp::set_prefetch_depth(n);
    Ok(n)
}

/// 远端落地目录：登录后的 home，界面用它做初始路径。
#[tauri::command]
pub async fn sftp_home(reg: State<'_, Registry>, id: u32) -> Result<String, String> {
    let handle = files_of(&reg, id)?;
    let guard = handle.lock().await;
    match &*guard {
        Files::Sftp(sftp) => sftp.home().await.map_err(|e| e.to_string()),
        Files::Scp { session, .. } => session.scp_home().await.map_err(|e| e.to_string()),
    }
}

/// 文件面板当前走哪条协议。界面右上角那个小标签以前写死「SFTP」，
/// 明明已经退到 SCP 了还这么写，用户会以为传输走的是另一条路。
#[derive(Serialize)]
pub struct FilesStatus {
    mode: String,
    note: String,
}

#[tauri::command]
pub async fn files_status(reg: State<'_, Registry>, id: u32) -> Result<FilesStatus, String> {
    let handle = files_of(&reg, id)?;
    let guard = handle.lock().await;
    Ok(match &*guard {
        Files::Sftp(_) => FilesStatus {
            mode: "sftp".into(),
            note: String::new(),
        },
        Files::Scp { note, .. } => FilesStatus {
            mode: "scp".into(),
            note: note.clone(),
        },
    })
}

/// 拖进来的一条本地路径是文件还是目录、多大。目录暂不支持整目录传输，
/// 界面得先问一句再决定传不传，省得每条目录都落成一条失败行。
#[derive(Serialize)]
pub struct LocalStat {
    is_dir: bool,
    size: u64,
}

/// 一条目录比较结果。缺的那一侧字段是 `None`。
#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct CompareRowView {
    name: String,
    is_dir: bool,
    local_size: Option<u64>,
    local_modified: Option<i64>,
    remote_size: Option<u64>,
    remote_modified: Option<i64>,
    status: String,
}

/// 一次目录比较的整份结果：逐行 + 汇总。
#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct DirCompareView {
    local_root: String,
    remote_root: String,
    by: String,
    only_diff: bool,
    rows: Vec<CompareRowView>,
    total: u64,
    same: u64,
    local_only: u64,
    remote_only: u64,
    local_newer: u64,
    remote_newer: u64,
    size_differ: u64,
    type_mismatch: u64,
    dirs: u64,
}

/// 只比一层：和 WinSCP 的「比较目录」一致，子目录只报「两边都有 / 只有一边有」，
/// 不递归进去比内容。要比整棵树就用同步（`sync_scan`）。
#[tauri::command]
pub async fn dir_compare(
    reg: State<'_, Registry>,
    id: u32,
    local_root: String,
    remote_root: String,
    by: Option<String>,
    only_diff: Option<bool>,
) -> Result<DirCompareView, String> {
    let by = portio_ssh::By::parse(by.as_deref().unwrap_or(""));
    let only_diff = only_diff.unwrap_or(false);

    let local_dir = PathBuf::from(local_root.trim());
    if !local_dir.is_dir() {
        return Err(format!("本机这一侧不是目录：{}", local_dir.display()));
    }
    let local = read_local_sides(&local_dir)?;

    let handle = files_of(&reg, id)?;
    let guard = handle.lock().await;
    let remote = match &*guard {
        Files::Sftp(s) => s.list(&remote_root).await.map_err(|e| e.to_string())?,
        Files::Scp { note, .. } => {
            return Err(format!(
                "目录比较需要 SFTP，这台主机退到了 SCP（{note}），列不出两边条目"
            ))
        }
    };

    let remote_sides: Vec<portio_ssh::Side> = remote
        .into_iter()
        .map(|e| portio_ssh::Side {
            name: e.name,
            is_dir: e.is_dir,
            size: e.size,
            modified: e.modified,
        })
        .collect();

    let plan = portio_ssh::compare(local, remote_sides, by, only_diff);
    let tot = plan.totals;
    Ok(DirCompareView {
        local_root: local_dir.to_string_lossy().to_string(),
        remote_root,
        by: by.as_str().to_string(),
        only_diff,
        rows: plan
            .rows
            .into_iter()
            .map(|r| CompareRowView {
                name: r.name,
                is_dir: r.is_dir,
                local_size: r.local_size,
                local_modified: r.local_modified,
                remote_size: r.remote_size,
                remote_modified: r.remote_modified,
                status: r.status.to_string(),
            })
            .collect(),
        total: tot.total,
        same: tot.same,
        local_only: tot.local_only,
        remote_only: tot.remote_only,
        local_newer: tot.local_newer,
        remote_newer: tot.remote_newer,
        size_differ: tot.size_differ,
        type_mismatch: tot.type_mismatch,
        dirs: tot.dirs,
    })
}

/// 比较行一键传完之后的「时间对齐」。
///
/// 传输本身会把目标文件的 mtime 刷成当前时刻，于是下一次「大小 + 时间」比较会把刚传完的那一行
/// 判成反方向（上传完远端更新 → 界面建议下载把内容又拉回去，或者反过来）。这里把目标时间
/// 对齐到源文件，比较结论才是「内容与时间都一致」。服务端拒改时间（配额、只读、SCP 通道）时
/// 如实报错，不吞成「传完了」——界面会提示「时间没对齐」，用户知道该换「只比大小」看。
#[tauri::command]
pub async fn cmp_align_mtime(
    reg: State<'_, Registry>,
    id: u32,
    dir: String,
    local: String,
    remote: String,
) -> Result<(), String> {
    match dir.as_str() {
        "up" => {
            let meta = std::fs::metadata(&local).map_err(|e| format!("读本机文件失败：{e}"))?;
            let secs = meta
                .modified()
                .map_err(|e| format!("读本机文件时间失败：{e}"))?
                .duration_since(UNIX_EPOCH)
                .map_err(|e| format!("本机文件时间早于 1970：{e}"))?
                .as_secs();
            // 远端 mtime 是 u32：2038 以后的时间塞不进去，宁可报错也别悄悄写个截断值
            let secs = u32::try_from(secs)
                .map_err(|_| "本机文件时间超出 2038 年，远端存不下".to_string())?;
            let handle = files_of(&reg, id)?;
            let guard = handle.lock().await;
            match &*guard {
                Files::Sftp(s) => s.set_mtime(&remote, secs).await.map_err(|e| e.to_string()),
                Files::Scp { .. } => Err("SCP 通道没有改时间的能力（要 SFTP 才能对齐）".into()),
            }
        }
        "down" => {
            let secs = {
                let handle = files_of(&reg, id)?;
                let guard = handle.lock().await;
                match &*guard {
                    Files::Sftp(s) => s.mtime_of(&remote).await.map_err(|e| e.to_string())?,
                    Files::Scp { .. } => return Err("SCP 通道读不到远端时间".into()),
                }
            };
            set_local_mtime(&local, secs)
        }
        other => Err(format!("方向只能是 up / down：{other}")),
    }
}

fn set_local_mtime(path: &str, secs: u32) -> Result<(), String> {
    let at = UNIX_EPOCH + Duration::from_secs(u64::from(secs));
    let f = std::fs::OpenOptions::new()
        .write(true)
        .open(path)
        .map_err(|e| format!("打开本机文件失败：{e}"))?;
    f.set_times(std::fs::FileTimes::new().set_accessed(at).set_modified(at))
        .map_err(|e| format!("改本机文件时间失败：{e}"))
}

/// 本地目录只读一层；软链接不跟（和同步同一套理由：跟进去可能绕圈）。
fn read_local_sides(dir: &std::path::Path) -> Result<Vec<portio_ssh::Side>, String> {
    let rd = std::fs::read_dir(dir).map_err(|e| format!("读本地目录失败：{e}"))?;
    let mut out = Vec::new();
    for ent in rd.flatten() {
        let ft = match ent.file_type() {
            Ok(t) => t,
            Err(_) => continue,
        };
        if ft.is_symlink() {
            continue;
        }
        let meta = match ent.metadata() {
            Ok(m) => m,
            Err(_) => continue,
        };
        let modified = meta
            .modified()
            .ok()
            .and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok())
            .map(|d| d.as_secs() as i64)
            .unwrap_or(0);
        out.push(portio_ssh::Side {
            name: ent.file_name().to_string_lossy().to_string(),
            is_dir: meta.is_dir(),
            size: if meta.is_dir() { 0 } else { meta.len() },
            modified,
        });
    }
    Ok(out)
}

#[tauri::command]
pub fn local_stat(path: String) -> Result<LocalStat, String> {
    let meta = std::fs::metadata(&path).map_err(|e| format!("读本地文件失败：{e}"))?;
    Ok(LocalStat {
        is_dir: meta.is_dir(),
        size: if meta.is_dir() { 0 } else { meta.len() },
    })
}

/// 一侧目录的列举结果：这一次交给界面的行 + 过滤统计。
///
/// 掩码与搜索都在后端生效，因为面板、同步、整目录上传都从这一份结果出发；
/// 前端自己藏行会让「看得见的」和「能操作的」变成两个集合。
#[derive(Debug, serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct MaskedFiles {
    pub items: Vec<FileItem>,
    /// 被掩码挡掉的条数
    pub hidden: usize,
    /// 掩码与搜索都算完之后的条数（分页之前的总数）
    pub total: usize,
    /// 这一次是从第几条开始给的
    pub offset: usize,
    /// 目录还没读完、`total` 只是「已经读到的条数」。
    ///
    /// 上万文件的目录不再等整棵读完才给第一行：后端边读边存，界面拿到的 `total`
    /// 会一轮轮涨上去，`partial` 就是「这个数还在长」的标记。判据只有一条——
    /// 说「共 N 项」的时候 N 必须是真数；没读完就如实说「已载入 X」。
    pub partial: bool,
}

#[derive(Debug, serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct LocalFiles {
    pub path: String,
    pub items: Vec<FileItem>,
    pub hidden: usize,
    pub total: usize,
    pub offset: usize,
}

/// 列表的一次查询：掩码 / 搜索 / 排序 / 分页。远端与本机共用一套，口径才不会两边不一样。
#[derive(Default, Clone)]
struct ListQuery {
    mask: Option<String>,
    q: Option<String>,
    /// `substr`（默认，按字面找）或 `regex`
    q_mode: String,
    /// `name`（默认）/ `size` / `time`
    sort: String,
    desc: bool,
    offset: usize,
    limit: Option<usize>,
}

impl ListQuery {
    fn new(
        mask: Option<String>,
        q: Option<String>,
        q_mode: Option<String>,
        sort: Option<String>,
        desc: Option<bool>,
        offset: Option<usize>,
        limit: Option<usize>,
    ) -> Self {
        // 认不出的档一律退回默认档，不报错：界面上那几个档是固定枚举，
        // 但对不上的值只可能来自旧版前端或手搓调用，没必要让整个列表打不开。
        let pick = |v: Option<String>, allowed: &[&str], dft: &str| {
            let v = v.unwrap_or_default().trim().to_lowercase();
            if allowed.contains(&v.as_str()) {
                v
            } else {
                dft.to_string()
            }
        };
        Self {
            mask,
            q: q.filter(|s| !s.trim().is_empty()),
            q_mode: pick(q_mode, &["substr", "regex"], "substr"),
            sort: pick(sort, &["name", "size", "time"], "name"),
            desc: desc.unwrap_or(false),
            offset: offset.unwrap_or(0),
            limit: limit.filter(|n| *n > 0),
        }
    }
}

/// 把一次列举结果整理成「这一次要交给界面的那些行」：掩码 → 搜索 → 排序 → 切片。
///
/// 目录恒在前：这条口径跟原来一致，排序只改组内顺序——按大小排时把目录混进文件里，
/// 双击进目录的手感会变得不可预期。
fn shape_items(items: Vec<FileItem>, q: &ListQuery) -> Result<MaskedFiles, String> {
    let mask = q.mask.as_deref().map(Mask::parse).unwrap_or_default();
    let total = items.len();
    let mut kept: Vec<FileItem> = if mask.is_empty() {
        items
    } else {
        items
            .into_iter()
            .filter(|f| mask.matches(&f.name))
            .collect()
    };
    let hidden = total - kept.len();

    if let Some(pat) = q.q.as_deref() {
        kept = if q.q_mode == "regex" {
            // 正则写错要当场说清楚：静默回退成子串会让人以为「就是没匹配到」。
            let re = Regex::new(pat).map_err(|e| format!("正则写错了：{e}"))?;
            kept.into_iter().filter(|f| re.is_match(&f.name)).collect()
        } else {
            let needle = pat.to_lowercase();
            kept.into_iter()
                .filter(|f| f.name.to_lowercase().contains(&needle))
                .collect()
        };
    }

    let cmp = |a: &FileItem, b: &FileItem| -> std::cmp::Ordering {
        let inner = match q.sort.as_str() {
            "size" => a.size.cmp(&b.size),
            "time" => a.modified.cmp(&b.modified),
            _ => a.name.to_lowercase().cmp(&b.name.to_lowercase()),
        };
        let inner = if q.desc { inner.reverse() } else { inner };
        b.is_dir.cmp(&a.is_dir).then(inner)
    };
    kept.sort_by(cmp);

    let total_kept = kept.len();
    let start = q.offset.min(total_kept);
    let items: Vec<FileItem> = match q.limit {
        Some(n) => kept.into_iter().skip(start).take(n).collect(),
        None => kept.into_iter().skip(start).collect(),
    };
    Ok(MaskedFiles {
        items,
        hidden,
        total: total_kept,
        offset: start,
        partial: false,
    })
}

/// 开一份目录快照并把后台填充任务支起来。
///
/// 语义：`reuse = false`（进目录、刷新、换筛选/排序）一定新读一遍，行为与旧版一致；
/// `reuse = true`（滚页追加、载入中轮询）接着读同一份，不再重列整棵目录。
fn start_fill(
    reg: &Registry,
    id: u32,
    path: &str,
    handle: Arc<AsyncMutex<Files>>,
    reuse: bool,
) -> Result<Arc<DirFill>, String> {
    let key = (id, path.to_string());
    let mut dirs = reg.dirs.lock().map_err(|_| "内部锁出错")?;
    if reuse {
        if let Some(f) = dirs.get(&key) {
            // 读完的那份也留着：滚页与轮询用的是同一批条目，重列一遍只会白等一次目录规模
            return Ok(f.clone());
        }
    }
    if let Some(old) = dirs.get(&key) {
        old.gone.store(true, Ordering::Relaxed);
    }
    // 快照按开封时间淘汰：两分钟前开的、已读完的就不再留着（回退翻目录的收益已经过了），
    // 还在读的一律不碰——作废它只会把正在出的那一页切断。
    if dirs.len() >= 8 {
        let stale: Vec<(u32, String)> = dirs
            .iter()
            .filter(|(_, f)| {
                f.done.load(Ordering::Relaxed)
                    && f.started.elapsed() > std::time::Duration::from_secs(120)
            })
            .map(|(k, _)| k.clone())
            .collect();
        for k in stale {
            if let Some(f) = dirs.remove(&k) {
                f.gone.store(true, Ordering::Relaxed);
            }
        }
    }
    let fill = Arc::new(DirFill {
        items: std::sync::Mutex::new(Vec::new()),
        done: AtomicBool::new(false),
        failed: std::sync::Mutex::new(None),
        started: Instant::now(),
        gone: AtomicBool::new(false),
        notify: tokio::sync::Notify::new(),
        stall: std::sync::Mutex::new(None),
    });
    dirs.insert(key, fill.clone());
    drop(dirs);

    let task_fill = fill.clone();
    let task_path = path.to_string();
    tauri::async_runtime::spawn(async move {
        // 建走读器只在这一次短暂拿一下会话锁：拿到手就放，目录列举期间不占着锁，
        // 传输、终端、别的命令都能照跑。
        let opened = {
            let mut guard = handle.lock().await;
            match &mut *guard {
                Files::Sftp(sftp) => sftp.walk_dirs(&task_path).await.map_err(|e| e.to_string()),
                Files::Scp { .. } => Err("SCP 后端不支持按批列举".to_string()),
            }
        };
        let mut walker = match opened {
            Ok(w) => w,
            Err(e) => {
                fail_fill(&task_fill, e);
                return;
            }
        };
        loop {
            if task_fill.gone.load(Ordering::Relaxed) {
                walker.cancel().await;
                return;
            }
            // 单批最多等 10 秒：服务端不再回报文时 next() 会一直挂在这儿，
            // 挂住的任务同时占着会话句柄，后面每次重列都只能拿到一份空壳（2026-12-30 实测）。
            // 到点就把已读到的当成全部收尾，让句柄回到池子、列头落数。
            let next =
                tokio::time::timeout(std::time::Duration::from_secs(10), walker.next()).await;
            let step = match next.ok() {
                Some(v) => v,
                None => {
                    task_fill.done.store(true, Ordering::Relaxed);
                    task_fill.notify.notify_waiters();
                    walker.cancel().await;
                    return;
                }
            };
            match step {
                Ok((batch, done)) => {
                    if !batch.is_empty() {
                        if let Ok(mut v) = task_fill.items.lock() {
                            v.extend(batch);
                        }
                        task_fill.notify.notify_waiters();
                    }
                    if done {
                        task_fill.done.store(true, Ordering::Relaxed);
                        task_fill.notify.notify_waiters();
                        return;
                    }
                }
                Err(e) => {
                    fail_fill(&task_fill, e.to_string());
                    return;
                }
            }
        }
    });
    Ok(fill)
}
fn fail_fill(fill: &DirFill, why: String) {
    if let Ok(mut slot) = fill.failed.lock() {
        *slot = Some(why.clone());
    }
    fill.done.store(true, Ordering::Relaxed);
    fill.notify.notify_waiters();
}

/// 会话断开时把它的目录快照一并丢掉，别让旧列表挂着一个已经断掉的连接。
pub(crate) fn drop_session_dirs(reg: &Registry, id: u32) -> usize {
    let mut n = 0;
    if let Ok(mut dirs) = reg.dirs.lock() {
        let hit: Vec<(u32, String)> = dirs.keys().filter(|(s, _)| *s == id).cloned().collect();
        for k in hit {
            if let Some(f) = dirs.remove(&k) {
                f.gone.store(true, Ordering::Relaxed);
                n += 1;
            }
        }
    }
    n
}

#[tauri::command]
#[allow(clippy::too_many_arguments)]
pub async fn sftp_list(
    reg: State<'_, Registry>,
    id: u32,
    path: String,
    mask: Option<String>,
    q: Option<String>,
    q_mode: Option<String>,
    sort: Option<String>,
    desc: Option<bool>,
    offset: Option<usize>,
    limit: Option<usize>,
    // 接着读上一次那份目录快照（滚页追加 / 「载入中」轮询）。缺省 = 新读一遍。
    reuse: Option<bool>,
    // 要「整棵树读完再排」：点列头排序时目录还在读，只排已读那一截会把子目录排丢
    // （升序第一页里一个目录都没有，目录恒在前这条就成假的）。排序点一下等两秒无妨。
    full: Option<bool>,
) -> Result<MaskedFiles, String> {
    let q = ListQuery::new(mask, q, q_mode, sort, desc, offset, limit);
    let handle = files_of(&reg, id)?;

    // SCP 后端没有 opendir 概念，保持原来「一次读完」的老路：那里本来就是逐条 exec，
    // 没有可省的往返，改成快照反而多一层。
    let is_scp = { matches!(&*handle.lock().await, Files::Scp { .. }) };
    if is_scp {
        let guard = handle.lock().await;
        let items = match &*guard {
            Files::Scp { session, .. } => session
                .scp_list(&path)
                .await
                .map_err(|e| format!("{}（{}）", e, guard.unavailable()))?,
            Files::Sftp(_) => unreachable!(),
        };
        drop(guard);
        let items: Vec<FileItem> = items.into_iter().map(FileItem::from_remote).collect();
        return shape_items(items, &q);
    }

    // 追加页一定接老快照：重开一份会把已经滚过去的行全清掉
    let reuse = reuse.unwrap_or(false) || q.offset > 0;
    let fill = start_fill(&reg, id, &path, handle, reuse)?;

    // 等第一屏：够这一页就立刻返回，剩下的让它自己在后台读。
    // 上限 1.2s 是「别让服务端半天不说一句话就把界面卡死」的兜底，正常几百毫秒内就够；
    // 一条都还没来时把上限放到 5s——有的服务端在 opendir 时就把整目录算完，几万条目录
    // 上这一步就要一两秒，这时候报「没给出任何目录项」是把服务端的慢说成失败。
    let want = q.limit.unwrap_or(200);
    let hard = Instant::now() + Duration::from_secs(5);
    let mut deadline = Instant::now() + Duration::from_millis(1200);
    loop {
        let (n, done, failed) = {
            let n = fill.items.lock().map(|v| v.len()).unwrap_or(0);
            let failed = fill.failed.lock().ok().and_then(|f| f.clone());
            (n, fill.done.load(Ordering::Relaxed), failed)
        };
        if let Some(why) = failed {
            return Err(why);
        }
        if n > 0 {
            deadline = deadline.min(hard);
        } else {
            deadline = hard;
        }
        if done || n >= want || Instant::now() >= deadline {
            break;
        }
        let _ = tokio::time::timeout(Duration::from_millis(20), fill.notify.notified()).await;
    }

    // 要排序就先等整棵树读完：只排「已读到的那一截」会把还没读到的目录排到页外，
    // 「目录恒在前」就成了假话。等 15s 还读不完（几万条目录的极端情况）就如实返回
    // partial，界面按「载入中」继续等下一轮。
    if full.unwrap_or(false) && !fill.done.load(Ordering::Relaxed) {
        let full_done = Instant::now() + Duration::from_secs(15);
        loop {
            if fill.done.load(Ordering::Relaxed) {
                break;
            }
            if let Some(why) = fill.failed.lock().ok().and_then(|f| f.clone()) {
                return Err(why);
            }
            if Instant::now() >= full_done {
                break;
            }
            let _ = tokio::time::timeout(Duration::from_millis(20), fill.notify.notified()).await;
        }
    }

    let (items, mut done) = {
        let items = fill.items.lock().map(|v| v.clone()).unwrap_or_default();
        (items, fill.done.load(Ordering::Relaxed))
    };
    // 走读器卡住自救：条目数连着 4 秒没变、又始终没报 done，就当这份快照停在这里了，
    // 按已知条目结账（partial=false）——否则列头会永远写「载入中」。
    let stalled = {
        let now = Instant::now();
        match fill.stall.lock() {
            Ok(mut g) => {
                if (*g).map(|(n, _)| n) != Some(items.len()) {
                    *g = Some((items.len(), now));
                }
                matches!(*g, Some((n, t)) if n == items.len()
                    && now.duration_since(t) >= std::time::Duration::from_millis(4000))
            }
            Err(_) => false,
        }
    };
    if stalled && !done {
        // 走读器 4 秒没再给新条目：当场按已知条目结账——置 done 并叫走读器收手（它自己会 cancel 还句柄）。
        // 只置 gone 不置 done 的话，下一次轮询又会回到「还在读」，界面就永远停在「载入中」。
        fill.gone.store(true, Ordering::Relaxed);
        fill.done.store(true, Ordering::Relaxed);
        fill.notify.notify_waiters();
        done = true;
    }

    if items.is_empty() && !done {
        // 等过首屏还是一条都没读到：先如实说「没读完」，观察会接着问，别把等待说成空目录。
        return Ok(MaskedFiles {
            items: Vec::new(),
            hidden: 0,
            total: 0,
            offset: 0,
            partial: true,
        });
    }
    if let Some(why) = fill.failed.lock().ok().and_then(|f| f.clone()) {
        if items.is_empty() {
            return Err(why);
        }
    }
    let items: Vec<FileItem> = items.into_iter().map(FileItem::from_remote).collect();
    let mut out = shape_items(items, &q)?;
    out.partial = !done && !stalled;
    Ok(out)
}

/// 目录大小的统计结果。取消时 `cancelled = true`，已经算出来的部分照样返回——
/// 「统计到一半停了」要看得见已算出的量，而不是回到 0。
#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct DirSize {
    pub bytes: u64,
    pub files: u64,
    pub dirs: u64,
    /// 读不动的子目录（多半是权限），不算失败但要说出来
    pub unreadable: u64,
    pub cancelled: bool,
}

/// 一次统计最多走这么多个目录：再大就停下来如实报「没走完」，
/// 不让一条统计把会话的连接占死。
const DIR_SIZE_MAX_DIRS: usize = 20_000;

#[tauri::command]
pub async fn sftp_dir_size(
    reg: State<'_, Registry>,
    id: u32,
    path: String,
    job: String,
) -> Result<DirSize, String> {
    let handle = files_of(&reg, id)?;
    let stop = stop_of(&reg, &job);
    let _lease = StopLease::new(&reg, job);
    let mut out = DirSize {
        bytes: 0,
        files: 0,
        dirs: 0,
        unreadable: 0,
        cancelled: false,
    };
    let mut stack = vec![path];
    let mut walked = 0usize;
    while let Some(dir) = stack.pop() {
        if stop.load(Ordering::Relaxed) || walked >= DIR_SIZE_MAX_DIRS {
            out.cancelled = true;
            break;
        }
        walked += 1;
        let listed = {
            let guard = handle.lock().await;
            match &*guard {
                Files::Sftp(sftp) => sftp.list(&dir).await.map_err(|e| e.to_string()),
                Files::Scp { session, .. } => session
                    .scp_list(&dir)
                    .await
                    .map_err(|e| format!("{}（{}）", e, guard.unavailable())),
            }
        };
        match listed {
            Ok(entries) => {
                for e in entries {
                    if e.is_dir {
                        out.dirs += 1;
                        stack.push(e.path);
                    } else {
                        out.files += 1;
                        out.bytes = out.bytes.saturating_add(e.size);
                    }
                }
            }
            // 单个子目录读不动（权限、竞态删除）不该让整条统计失败：记一笔继续走。
            Err(_) => out.unreadable += 1,
        }
    }
    Ok(out)
}

/// 播放远端媒体时用的本机落点。同名不同版（大小 / 修改时间变了）会换一个键，
/// 所以「远端更新过」这件事能自动落到新文件上，不会放到旧缓存里。
#[derive(Serialize)]
pub struct MediaCache {
    path: String,
    hit: bool,
}

/// 缓存 72 小时后由下一次取路径时顺手清掉：临时区不能无限长大，也不能今天删掉正在播的。
const MEDIA_CACHE_TTL: Duration = Duration::from_secs(72 * 3600);

/// 给远端媒体一个本机缓存路径。只算路径，不动字节；`hit` 告诉前端要不要真的去拉。
/// 放在系统临时区而不是下载目录：这是「看一眼」的副本，不该混进用户的文件堆。
#[tauri::command]
pub fn media_cache_path(
    id: u32,
    remote: String,
    size: u64,
    modified: i64,
) -> Result<MediaCache, String> {
    let remote_trim = remote.trim();
    let name = remote_trim.rsplit('/').next().unwrap_or("");
    if remote_trim.is_empty() || name.is_empty() || remote_trim.ends_with('/') {
        return Err("这不是一个文件路径".into());
    }
    let root = std::env::temp_dir().join("portio-media");
    std::fs::create_dir_all(&root).map_err(|e| format!("建播放缓存目录失败：{e}"))?;
    prune_media_cache(&root);

    let key = media_cache_key(id, remote_trim, size, modified);
    let stem = media_cache_stem(name);
    let ext = PathBuf::from(name)
        .extension()
        .map(|e| e.to_string_lossy().to_string())
        .filter(|e| e.len() <= 8 && e.chars().all(|c| c.is_ascii_alphanumeric()));
    let file = match ext {
        Some(e) => format!("{stem}-{key}.{e}"),
        None => format!("{stem}-{key}"),
    };
    let path = root.join(file);
    let hit = path.is_file();
    Ok(MediaCache {
        path: path.to_string_lossy().to_string(),
        hit,
    })
}

/// FNV-1a 64 截 12 位：只为「同一条远端文件」给出稳定文件名，不当安全用途。
fn media_cache_key(id: u32, remote: &str, size: u64, modified: i64) -> String {
    let mut h: u64 = 0xcbf2_9ce4_8422_2325;
    for b in format!("{id}|{remote}|{size}|{modified}").as_bytes() {
        h ^= u64::from(*b);
        h = h.wrapping_mul(0x0000_0100_0000_01b3);
    }
    let full = format!("{h:016x}");
    full[..12].to_string()
}

/// 文件名只留字母数字与常见分隔符，截 48 字符：中文名留着，控制字符与路径分隔符换掉。
fn media_cache_stem(name: &str) -> String {
    let raw = PathBuf::from(name)
        .file_stem()
        .map(|s| s.to_string_lossy().to_string())
        .unwrap_or_default();
    let cleaned: String = raw
        .chars()
        .take(48)
        .map(|c| {
            if c.is_alphanumeric() || matches!(c, '-' | '_' | ' ' | '.' | '(' | ')' | '[' | ']') {
                c
            } else {
                '_'
            }
        })
        .collect();
    if cleaned.trim().is_empty() {
        "media".into()
    } else {
        cleaned
    }
}

/// 过期的缓存文件清掉；正在播的文件刚被写入，不会被这条规则碰到。
fn prune_media_cache(root: &std::path::Path) {
    let Ok(rd) = std::fs::read_dir(root) else {
        return;
    };
    let now = SystemTime::now();
    for entry in rd.flatten() {
        let Ok(meta) = entry.metadata() else { continue };
        if !meta.is_file() {
            continue;
        }
        let Ok(modified) = meta.modified() else {
            continue;
        };
        if now
            .duration_since(modified)
            .map(|age| age > MEDIA_CACHE_TTL)
            .unwrap_or(false)
        {
            let _ = std::fs::remove_file(entry.path());
        }
    }
}

/// 本地目录列举。路径为空时给用户主目录，避免一进来是空白。
#[tauri::command]
#[allow(clippy::too_many_arguments)]
pub fn local_list(
    path: Option<String>,
    mask: Option<String>,
    q: Option<String>,
    q_mode: Option<String>,
    sort: Option<String>,
    desc: Option<bool>,
    offset: Option<usize>,
    limit: Option<usize>,
) -> Result<LocalFiles, String> {
    let dir = match path {
        Some(p) if !p.trim().is_empty() => PathBuf::from(p),
        _ => dirs_home(),
    };
    let items = list_local_dir(&dir)?;
    let shaped = shape_items(
        items,
        &ListQuery::new(mask, q, q_mode, sort, desc, offset, limit),
    )?;
    Ok(LocalFiles {
        path: dir.to_string_lossy().to_string(),
        items: shaped.items,
        hidden: shaped.hidden,
        total: shaped.total,
        offset: shaped.offset,
    })
}

/// 把一个本地目录读成文件行。抽出来是为了能单测中文名 / 空格 / 特殊字符不被改写。
fn list_local_dir(dir: &std::path::Path) -> Result<Vec<FileItem>, String> {
    let mut items = Vec::new();
    let rd = std::fs::read_dir(dir).map_err(|e| format!("读本地目录失败：{e}"))?;
    for entry in rd.flatten() {
        let meta = match entry.metadata() {
            Ok(m) => m,
            Err(_) => continue,
        };
        let name = entry.file_name().to_string_lossy().to_string();
        let is_dir = meta.is_dir();
        let modified = meta
            .modified()
            .ok()
            .and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok())
            .map(|d| d.as_secs() as i64)
            .unwrap_or(0);
        items.push(FileItem {
            path: entry.path().to_string_lossy().to_string(),
            name,
            size: if is_dir { 0 } else { meta.len() },
            modified,
            // Windows 没有 POSIX 权限位，本地栏不显示这一列
            perm: "—".to_string(),
            is_dir,
        });
    }
    items.sort_by(|a, b| {
        b.is_dir
            .cmp(&a.is_dir)
            .then_with(|| a.name.to_lowercase().cmp(&b.name.to_lowercase()))
    });
    Ok(items)
}

fn dirs_home() -> PathBuf {
    std::env::var("USERPROFILE")
        .or_else(|_| std::env::var("HOME"))
        .map(PathBuf::from)
        .unwrap_or_else(|_| PathBuf::from("."))
}

#[tauri::command]
pub async fn sftp_download(
    app: AppHandle,
    reg: State<'_, Registry>,
    id: u32,
    job: String,
    remote: String,
    local: String,
    bps: Option<u64>,
) -> Result<u64, String> {
    let sftp_mode = is_sftp(&reg, id)?;
    let rate = rate_of(&reg, id)?;
    let pause = pause_of(&reg, &job);
    let cap = cap_of(&reg, &job);
    let stop = stop_of(&reg, &job);
    stop.store(false, Ordering::Relaxed);
    if let Some(b) = bps {
        cap.set_rate(b);
    }
    let _lease = PauseLease::new(&reg, job.clone());
    let _cap_lease = CapLease::new(&reg, job.clone());
    let _stop_lease = StopLease::new(&reg, job.clone());

    let name = remote.rsplit('/').next().unwrap_or("file").to_string();

    let mut last_emit = 0u64;
    let mut cb = |done: u64, total: u64| {
        if done - last_emit >= 64 * 1024 || done == total {
            last_emit = done;
            let _ = app.emit(
                "transfer",
                TransferPayload {
                    id,
                    name: name.clone(),
                    done,
                    total,
                    dir: "down".into(),
                },
            );
        }
    };
    let local_path = PathBuf::from(&local);
    let result = if sftp_mode {
        // 每条传输单开一条 SFTP 通道：同一 SSH 连接可以挂多条子系统通道，
        // 这样并发下载不会互相等 files 锁，断线重连也不用为每条任务重建 SSH。
        let session = session_of(&reg, id)?;
        let mut sftp = session
            .open_sftp_for_transfer()
            .await
            .map_err(|e| format!("开传输通道失败：{e}"))?;
        // 上一次取消留下的标记要先清掉，否则这条任务一开始就被自己掐死
        let cancel = cancel_of(&reg, id);
        cancel.store(false, Ordering::Relaxed);
        sftp.set_cancel(cancel);
        sftp.set_job_cancel(stop.clone());
        sftp.set_pause(pause.clone());
        sftp.download(
            &remote,
            &local_path,
            resume_of(&reg),
            &mut cb,
            Some(&Limits {
                session: Some(&rate),
                job: Some(&cap),
            }),
        )
        .await
    } else {
        let handle = files_of(&reg, id)?;
        let guard = handle.lock().await;
        match &*guard {
            Files::Scp { session, .. } => {
                session
                    .scp_download(
                        &remote,
                        &local_path,
                        resume_of(&reg),
                        &mut cb,
                        Some(&Limits {
                            session: Some(&rate),
                            job: Some(&cap),
                        }),
                    )
                    .await
            }
            Files::Sftp(_) => unreachable!(),
        }
    };
    result.map_err(|e| e.to_string())
}

/// 拖出前把远端项目落到本地临时目录。目录会递归拉整棵树，文件按原始字节下载；
/// 进度走 `transfer` 事件，前端的传输队列据此显示「拖出准备」。
///
/// Windows 的 OLE 拖源只认真实存在的本地路径，压缩包里的条目、远端虚拟路径都不行，
/// 所以必须先把实体落盘。调用方在指针还按着时就开始这一步；若下载没跟上松手，
/// 前端会打开临时目录，让用户从那里继续拖。
#[tauri::command]
pub async fn stage_remote_drag(
    app: AppHandle,
    reg: State<'_, Registry>,
    id: u32,
    remotes: Vec<String>,
    dirs: Vec<bool>,
    sizes: Vec<u64>,
    label: String,
) -> Result<Vec<String>, String> {
    if remotes.is_empty() {
        return Err("没有要拖出的远端项目".into());
    }
    if dirs.len() != remotes.len() || sizes.len() != remotes.len() {
        return Err("拖出参数不完整".into());
    }
    let stamp = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_millis())
        .unwrap_or(0);
    let root = std::env::temp_dir()
        .join("portio-drag-out")
        .join(format!("{id}-{stamp}"));
    std::fs::create_dir_all(&root).map_err(|e| format!("建临时目录失败：{e}"))?;

    let handle = files_of(&reg, id)?;
    let guard = handle.lock().await;
    let rate = rate_of(&reg, id)?;
    let mut used = HashSet::new();
    let mut plan = Vec::with_capacity(remotes.len());
    let mut total = 0u64;

    for (idx, remote) in remotes.iter().enumerate() {
        let local = root.join(unique_staged_name(staged_base(remote), &mut used));
        let is_dir = dirs[idx];
        let tree = if is_dir {
            remote_tree(&guard, remote).await?
        } else {
            Vec::new()
        };
        let size = if is_dir {
            tree.iter().filter(|e| !e.is_dir).map(|e| e.size).sum()
        } else {
            sizes[idx]
        };
        total += size;
        plan.push((remote.clone(), local, is_dir, size, tree));
    }

    let mut done = 0u64;
    let mut last_emit = 0u64;
    for (remote, local, is_dir, size, tree) in &plan {
        if *is_dir {
            std::fs::create_dir_all(local).map_err(|e| format!("建本地目录失败：{e}"))?;
            for e in tree {
                if e.is_dir {
                    let p = local.join(e.rel.replace('/', std::path::MAIN_SEPARATOR_STR));
                    std::fs::create_dir_all(&p).map_err(|e| format!("建本地目录失败：{e}"))?;
                    continue;
                }
                let target = local.join(e.rel.replace('/', std::path::MAIN_SEPARATOR_STR));
                if let Some(parent) = target.parent() {
                    std::fs::create_dir_all(parent).map_err(|e| format!("建本地目录失败：{e}"))?;
                }
                let size = e.size;
                let base = done;
                let mut cb = |d: u64, _t: u64| {
                    let shown = base + d.min(size);
                    if shown.saturating_sub(last_emit) >= 64 * 1024 || (total > 0 && shown == total)
                    {
                        last_emit = shown;
                        let _ = app.emit(
                            "transfer",
                            TransferPayload {
                                id,
                                name: label.clone(),
                                done: shown,
                                total,
                                dir: "down".into(),
                            },
                        );
                    }
                };
                match &*guard {
                    Files::Sftp(sftp) => {
                        // 拖出准备没有队列令牌，只受会话合计上限约束
                        sftp.download(
                            &e.path,
                            &target,
                            resume_of(&reg),
                            &mut cb,
                            Some(&Limits {
                                session: Some(&rate),
                                job: None,
                            }),
                        )
                        .await
                    }
                    Files::Scp { session, .. } => {
                        // 拖出准备没有队列令牌，只受会话合计上限约束；SCP 回退通道也一样
                        session
                            .scp_download(
                                &e.path,
                                &target,
                                resume_of(&reg),
                                &mut cb,
                                Some(&Limits {
                                    session: Some(&rate),
                                    job: None,
                                }),
                            )
                            .await
                    }
                }
                .map_err(|e| e.to_string())?;
                done += size;
            }
        } else {
            if let Some(parent) = local.parent() {
                std::fs::create_dir_all(parent).map_err(|e| format!("建临时目录失败：{e}"))?;
            }
            let base = done;
            let mut cb = |d: u64, _t: u64| {
                let shown = base + d.min(*size);
                if shown.saturating_sub(last_emit) >= 64 * 1024 || (total > 0 && shown == total) {
                    last_emit = shown;
                    let _ = app.emit(
                        "transfer",
                        TransferPayload {
                            id,
                            name: label.clone(),
                            done: shown,
                            total,
                            dir: "down".into(),
                        },
                    );
                }
            };
            match &*guard {
                Files::Sftp(sftp) => {
                    sftp.download(
                        remote,
                        local,
                        resume_of(&reg),
                        &mut cb,
                        Some(&Limits {
                            session: Some(&rate),
                            job: None,
                        }),
                    )
                    .await
                }
                Files::Scp { session, .. } => {
                    session
                        .scp_download(
                            remote,
                            local,
                            resume_of(&reg),
                            &mut cb,
                            Some(&Limits {
                                session: Some(&rate),
                                job: None,
                            }),
                        )
                        .await
                }
            }
            .map_err(|e| e.to_string())?;
            done += *size;
        }
    }

    let _ = app.emit(
        "transfer",
        TransferPayload {
            id,
            name: label,
            done: total,
            total,
            dir: "down".into(),
        },
    );

    Ok(plan
        .into_iter()
        .map(|(_, local, _, _, _)| local.to_string_lossy().into_owned())
        .collect())
}

fn staged_base(remote: &str) -> String {
    let base = remote
        .trim_end_matches('/')
        .rsplit('/')
        .next()
        .unwrap_or("file");
    let clean: String = base
        .chars()
        .map(|c| {
            if c == '\\' || c == '/' || c == ':' {
                '_'
            } else {
                c
            }
        })
        .collect();
    if clean.is_empty() {
        "file".to_string()
    } else {
        clean
    }
}

/// 同一次拖出里重名时保留原名并加序号，别让 Explorer 看到 `0-a.txt`、`1-a.txt`。
fn unique_staged_name(base: String, used: &mut HashSet<String>) -> String {
    if used.insert(base.to_lowercase()) {
        return base;
    }
    let (stem, ext) = match base.rfind('.') {
        Some(i) if i > 0 => (&base[..i], &base[i..]),
        _ => (base.as_str(), ""),
    };
    let mut n = 2;
    loop {
        let candidate = format!("{stem} ({n}){ext}");
        if used.insert(candidate.to_lowercase()) {
            return candidate;
        }
        n += 1;
    }
}

#[tauri::command]
pub async fn sftp_upload(
    app: AppHandle,
    reg: State<'_, Registry>,
    id: u32,
    job: String,
    local: String,
    remote: String,
    bps: Option<u64>,
) -> Result<u64, String> {
    let sftp_mode = is_sftp(&reg, id)?;
    let rate = rate_of(&reg, id)?;
    let pause = pause_of(&reg, &job);
    let cap = cap_of(&reg, &job);
    let stop = stop_of(&reg, &job);
    stop.store(false, Ordering::Relaxed);
    if let Some(b) = bps {
        cap.set_rate(b);
    }
    let _lease = PauseLease::new(&reg, job.clone());
    let _cap_lease = CapLease::new(&reg, job.clone());
    let _stop_lease = StopLease::new(&reg, job.clone());
    let name = local
        .rsplit(['\\', '/'])
        .next()
        .unwrap_or("file")
        .to_string();

    let mut last_emit = 0u64;
    let mut cb = |done: u64, total: u64| {
        if done - last_emit >= 64 * 1024 || done == total {
            last_emit = done;
            let _ = app.emit(
                "transfer",
                TransferPayload {
                    id,
                    name: name.clone(),
                    done,
                    total,
                    dir: "up".into(),
                },
            );
        }
    };
    let local_path = PathBuf::from(&local);
    let result = if sftp_mode {
        let session = session_of(&reg, id)?;
        let mut sftp = session
            .open_sftp_for_transfer()
            .await
            .map_err(|e| format!("开传输通道失败：{e}"))?;
        let cancel = cancel_of(&reg, id);
        cancel.store(false, Ordering::Relaxed);
        sftp.set_cancel(cancel);
        sftp.set_job_cancel(stop.clone());
        sftp.set_pause(pause.clone());
        sftp.upload(
            &local_path,
            &remote,
            resume_of(&reg),
            &mut cb,
            Some(&Limits {
                session: Some(&rate),
                job: Some(&cap),
            }),
        )
        .await
    } else {
        let handle = files_of(&reg, id)?;
        let guard = handle.lock().await;
        match &*guard {
            Files::Scp { session, .. } => {
                session
                    .scp_upload(
                        &local_path,
                        &remote,
                        resume_of(&reg),
                        &mut cb,
                        Some(&Limits {
                            session: Some(&rate),
                            job: Some(&cap),
                        }),
                    )
                    .await
            }
            Files::Sftp(_) => unreachable!(),
        }
    };
    result.map_err(|e| e.to_string())
}

/// 传完核对的结果。`ok` 三态：`Some(true)` 一致、`Some(false)` 不一致、`None` 没法核对
/// （远端没有 sha256sum / shasum / openssl）。三态分开是必须的——「没法核对」和
/// 「传坏了」对用户是两件完全不同的事，不能糊成一个 false。
#[derive(Serialize)]
pub struct VerifyReport {
    pub ok: Option<bool>,
    pub alg: String,
    pub local_hex: String,
    pub remote_hex: String,
    pub note: String,
}

/// 本机文件的 sha256，流式读，多大文件都不吃内存。
fn sha256_file(path: &str) -> Result<String, String> {
    use sha2::Digest;
    use std::io::Read;
    let mut f = std::fs::File::open(path).map_err(|e| format!("打开本机文件失败：{e}"))?;
    let mut h = sha2::Sha256::new();
    let mut buf = vec![0u8; 256 * 1024];
    loop {
        let n = f
            .read(&mut buf)
            .map_err(|e| format!("读本机文件失败：{e}"))?;
        if n == 0 {
            break;
        }
        h.update(&buf[..n]);
    }
    Ok(h.finalize().iter().map(|b| format!("{b:02x}")).collect())
}

/// 传完核对：本地算一份 sha256，远端问一份，比。
///
/// 为什么单开一条命令而不是塞进 `sftp_upload`：核对发生在「传成功」之后，是独立的一步，
/// 而且它可能失败成三种样子（一致 / 不一致 / 远端没工具）。做成独立命令，界面上
/// 「已传完」与「核对过了」才不会互相冒充。
///
/// `direction` 只收 `upload` / `download`，是给台账记方向的：同一个文件名既可能被传上去
/// 也可能被拉下来，只有方向能分辨当时那对摘要是哪个动作留下的。
#[tauri::command]
pub async fn verify_transfer(
    app: AppHandle,
    reg: State<'_, Registry>,
    id: u32,
    local: String,
    remote: String,
    direction: String,
) -> Result<VerifyReport, String> {
    let (session, who) = {
        let entries = reg.entries.lock().map_err(|_| "内部锁出错")?;
        let e = entries.get(&id).ok_or("会话已断开")?;
        (
            e.session.clone().ok_or("这条会话没有 SSH 连接")?,
            e.who.clone(),
        )
    };
    let local_hex = tokio::task::spawn_blocking({
        let p = local.clone();
        move || sha256_file(&p)
    })
    .await
    .map_err(|e| format!("算本机摘要失败：{e}"))?
    .map_err(|e| format!("算本机摘要失败：{e}"))?;

    let report = match session.remote_sha256(&remote).await {
        Ok(d) => VerifyReport {
            ok: Some(d.hex == local_hex),
            alg: d.alg.to_string(),
            local_hex,
            remote_hex: d.hex,
            note: String::new(),
        },
        Err(SshError::Unverifiable(why)) => VerifyReport {
            ok: None,
            alg: String::new(),
            local_hex,
            remote_hex: String::new(),
            note: why,
        },
        Err(e) => return Err(format!("问远端摘要失败：{e}")),
    };

    // 落台账。写不进去不能把核对结论一起推翻——结论已经算出来了，用户该看见；
    // 台账是记录问题，落一行诊断，让「这次为什么没记上」有据可查。
    let record = verify_ledger::Record {
        ts: chrono::Local::now().format("%Y-%m-%d %H:%M:%S").to_string(),
        who,
        dir: if direction.eq_ignore_ascii_case("download") {
            "download".into()
        } else {
            "upload".into()
        },
        local,
        remote,
        alg: report.alg.clone(),
        local_hex: report.local_hex.clone(),
        remote_hex: report.remote_hex.clone(),
        ok: report.ok,
        note: report.note.clone(),
    };
    if let Err(err) = verify_dir(&app).and_then(|d| verify_ledger::append(&d, &record)) {
        crate::diag::write_entry(&app, "WARN", "verify", &err);
    }
    Ok(report)
}

/// 核对台账目录：`<app_log_dir>/verify`。
fn verify_dir(app: &AppHandle) -> Result<PathBuf, String> {
    app.path()
        .app_log_dir()
        .map(|d| d.join("verify"))
        .map_err(|e| format!("拿不到日志目录：{e}"))
}

/// 读最近 `limit` 条核对记录（时间正序，新的在后）。`limit` 为 0 表示全部。
#[tauri::command]
pub fn verify_history(app: AppHandle, limit: usize) -> Result<Vec<verify_ledger::Record>, String> {
    verify_ledger::load(&verify_dir(&app)?, limit)
}

/// 导出核对台账成 CSV。`target` 给了就直接写那个路径（e2e 与脚本用），
/// 没给就开保存框。返回写到的路径；用户取消返回 `None`。
#[tauri::command]
pub async fn verify_export(
    app: AppHandle,
    target: Option<String>,
) -> Result<Option<String>, String> {
    let records = verify_ledger::load(&verify_dir(&app)?, 0)?;
    if records.is_empty() {
        return Err("还没有核对记录".into());
    }
    let text = verify_ledger::to_csv(&records);
    tauri::async_runtime::spawn_blocking(move || {
        let picked = match target.filter(|t| !t.trim().is_empty()) {
            Some(t) => Some(PathBuf::from(t.trim())),
            None => rfd::FileDialog::new()
                .add_filter("CSV", &["csv"])
                .set_file_name("Portio 核对记录.csv")
                .save_file(),
        };
        let Some(mut path) = picked else {
            return Ok(None);
        };
        if path.extension().is_none() {
            path.set_extension("csv");
        }
        if let Some(parent) = path.parent() {
            std::fs::create_dir_all(parent).map_err(|e| format!("建导出目录失败：{e}"))?;
        }
        std::fs::write(&path, text).map_err(|e| format!("写 CSV 失败：{e}"))?;
        Ok(Some(path.display().to_string()))
    })
    .await
    .map_err(|e| format!("导出任务失败：{e}"))?
}

/// 设置这台会话的传输总带宽上限。0 = 不限速。
/// 界面改设置时立刻下发，正在跑的传输下一块分片就会按新速率走。
#[tauri::command]
pub fn sftp_set_rate(reg: State<'_, Registry>, id: u32, bps: u64) {
    if let Ok(rate) = rate_of(&reg, id) {
        rate.set_rate(bps);
    }
}

/// 改一个或多个远端路径的 rwx 九位。`mode` 只收 000–777，
/// 特殊位（setuid / setgid / sticky）在 SFTP 侧按原值保留，SCP 侧不碰。
#[tauri::command]
pub async fn sftp_chmod(
    reg: State<'_, Registry>,
    id: u32,
    paths: Vec<String>,
    mode: u32,
) -> Result<u32, String> {
    if paths.is_empty() {
        return Ok(0);
    }
    if mode > 0o777 {
        return Err("权限只收 000–777 三位八进制".into());
    }
    if is_sftp(&reg, id)? {
        let session = session_of(&reg, id)?;
        let sftp = session
            .open_sftp()
            .await
            .map_err(|e| format!("开权限通道失败：{e}"))?;
        for path in &paths {
            sftp.chmod(path, mode).await.map_err(|e| e.to_string())?;
        }
    } else {
        let handle = files_of(&reg, id)?;
        let guard = handle.lock().await;
        let Files::Scp { session, .. } = &*guard else {
            return Err("文件面板当前不是 SCP 模式".into());
        };
        for path in &paths {
            session
                .scp_chmod(path, mode)
                .await
                .map_err(|e| e.to_string())?;
        }
    }
    Ok(paths.len() as u32)
}

/// 取消当前会话正在跑的整目录传输：把开关拨到 true。
/// 正在传的那一个文件会传完（协议层没有中途 abort），下一个文件之前就停。
#[tauri::command]
pub fn sftp_cancel(reg: State<'_, Registry>, id: u32) {
    cancel_of(&reg, id).store(true, Ordering::Relaxed);
}

/// 只取消一条任务：`job` 是前端队列行的令牌，只把这一条自己那道闸拨到 true。
/// 同一会话里并发的另一条传输不受影响，照跑到完；整目录任务在文件边界停。
/// 返回 false 表示这条任务已经结束（闸门随命令退出被回收了），前端照旧收尾即可。
/// 把某条任务的取消闸拨到 true。抽出来是为了能单测：
/// 只动这一条，别的任务闸必须原封不动。
fn flip_stop(stops: &Mutex<HashMap<String, Arc<AtomicBool>>>, job: &str) -> bool {
    if job.trim().is_empty() {
        return false;
    }
    // 和暂停门一样只看已经开跑那条，不在这里新建：
    // 补建只会留下永不回收的死标记，还可能掐死下一次同 key 的任务。
    let map = match stops.lock() {
        Ok(m) => m,
        Err(e) => e.into_inner(),
    };
    match map.get(job) {
        Some(flag) => {
            flag.store(true, Ordering::Relaxed);
            true
        }
        None => false,
    }
}

#[tauri::command]
pub fn sftp_cancel_job(reg: State<'_, Registry>, job: String) -> bool {
    flip_stop(&reg.stops, &job)
}

/// 暂停 / 继续一条传输。`job` 是前端队列行的令牌，只冻住这一条；
/// SFTP 在 32 KB 分片边界停，SCP 没有中途暂停、只在一份文件传完后停。
#[tauri::command]
pub fn sftp_pause_job(reg: State<'_, Registry>, job: String, paused: bool) -> bool {
    if job.trim().is_empty() {
        return false;
    }
    // 只改已经开跑那条的门，不在这里新建：传输命令自己会在开跑前建门，
    // 在这里补建会把「任务已经结束、晚到的暂停点击」留成永不回收的死条目。
    let map = match reg.pauses.lock() {
        Ok(m) => m,
        Err(e) => e.into_inner(),
    };
    match map.get(&job) {
        Some(gate) => {
            gate.set(paused);
            true
        }
        None => false,
    }
}

/// 改一条传输自己的限速档。`bps = 0` 表示「跟随会话」，即这条不额外限速。
/// 和暂停门一样只改已经开跑那条的门：排队中的任务由前端在开跑时带 `bps` 下来，
/// 在这里补建只会留下永不回收的死条目。
#[tauri::command]
pub fn sftp_set_job_rate(reg: State<'_, Registry>, job: String, bps: u64) -> bool {
    if job.trim().is_empty() {
        return false;
    }
    let map = match reg.caps.lock() {
        Ok(m) => m,
        Err(e) => e.into_inner(),
    };
    match map.get(&job) {
        Some(gate) => {
            gate.set_rate(bps);
            true
        }
        None => false,
    }
}
struct RemoteNode {
    path: String,
    rel: String,
    size: u64,
    modified: i64,
    is_dir: bool,
}

async fn remote_tree(files: &Files, root: &str) -> Result<Vec<RemoteNode>, String> {
    let mut out = Vec::new();
    let mut stack = vec![(root.to_string(), String::new())];
    while let Some((dir, rel)) = stack.pop() {
        let entries = match files {
            Files::Sftp(sftp) => sftp.list(&dir).await.map_err(|e| e.to_string())?,
            Files::Scp { session, .. } => {
                session.scp_list(&dir).await.map_err(|e| e.to_string())?
            }
        };
        for e in entries {
            if e.name == "." || e.name == ".." {
                continue;
            }
            let child_rel = if rel.is_empty() {
                e.name.clone()
            } else {
                format!("{rel}/{}", e.name)
            };
            if e.is_dir {
                stack.push((e.path.clone(), child_rel.clone()));
            }
            out.push(RemoteNode {
                path: e.path,
                rel: child_rel,
                size: e.size,
                modified: e.modified,
                is_dir: e.is_dir,
            });
        }
    }
    Ok(out)
}

/// 把本地一个目录整棵传到远端。目录先建、文件逐个传，进度按字节累计。
#[tauri::command]
pub async fn sftp_upload_dir(
    app: AppHandle,
    reg: State<'_, Registry>,
    id: u32,
    job: String,
    local: String,
    remote: String,
    bps: Option<u64>,
) -> Result<u64, String> {
    let src = PathBuf::from(&local);
    if !src.is_dir() {
        return Err(format!("不是目录：{local}"));
    }
    // 先走一遍本地树：要建哪些目录、要传哪些文件、总共多大
    let mut dirs: Vec<String> = Vec::new();
    let mut files: Vec<(PathBuf, String, u64)> = Vec::new();
    let mut stack = vec![(src.clone(), String::new())];
    while let Some((dir, rel)) = stack.pop() {
        let rd = std::fs::read_dir(&dir).map_err(|e| format!("读本地目录失败：{e}"))?;
        for ent in rd.flatten() {
            let meta = match ent.metadata() {
                Ok(m) => m,
                Err(_) => continue,
            };
            let name = ent.file_name().to_string_lossy().to_string();
            let child = if rel.is_empty() {
                name.clone()
            } else {
                format!("{rel}/{name}")
            };
            if meta.is_dir() {
                dirs.push(child.clone());
                stack.push((ent.path(), child));
            } else {
                files.push((ent.path(), child, meta.len()));
            }
        }
    }
    let total: u64 = files.iter().map(|f| f.2).sum();
    let root_name = src
        .file_name()
        .map(|s| s.to_string_lossy().to_string())
        .unwrap_or_else(|| "dir".into());
    let remote_root = format!("{}/{}", remote.trim_end_matches('/'), root_name);

    let cancel = cancel_of(&reg, id);
    cancel.store(false, Ordering::Relaxed);
    let pause = pause_of(&reg, &job);
    let cap = cap_of(&reg, &job);
    let stop = stop_of(&reg, &job);
    stop.store(false, Ordering::Relaxed);
    if let Some(b) = bps {
        cap.set_rate(b);
    }
    let _lease = PauseLease::new(&reg, job.clone());
    let _cap_lease = CapLease::new(&reg, job.clone());
    let _stop_lease = StopLease::new(&reg, job.clone());
    let handle = files_of(&reg, id)?;
    let mut guard = handle.lock().await;
    if let Files::Sftp(sftp) = &mut *guard {
        sftp.set_cancel(cancel.clone());
        sftp.set_job_cancel(stop.clone());
        sftp.set_pause(pause.clone());
    }
    let rate = rate_of(&reg, id)?;

    // 根目录可能已经存在（用户重传），建失败就按"已存在"处理，真正的错留到具体文件上报
    let _ = match &*guard {
        Files::Sftp(sftp) => sftp.mkdir(&remote_root).await,
        Files::Scp { session, .. } => session.scp_mkdir(&remote_root).await,
    };
    for d in &dirs {
        pause.wait().await;
        if cancel.load(Ordering::Relaxed) || stop.load(Ordering::Relaxed) {
            return Err("已取消".into());
        }
        let path = format!("{remote_root}/{d}");
        let _ = match &*guard {
            Files::Sftp(sftp) => sftp.mkdir(&path).await,
            Files::Scp { session, .. } => session.scp_mkdir(&path).await,
        };
    }

    let mut done = 0u64;
    let mut last = 0u64;
    let mut sent = 0u64;
    for (path, rel, size) in &files {
        pause.wait().await;
        if cancel.load(Ordering::Relaxed) || stop.load(Ordering::Relaxed) {
            return Err("已取消".into());
        }
        let target = format!("{remote_root}/{rel}");
        let base = done;
        let mut cb = |d: u64, _t: u64| {
            let shown = base + d.min(*size);
            if shown == total || shown.saturating_sub(last) >= 64 * 1024 {
                last = shown;
                let _ = app.emit(
                    "transfer",
                    TransferPayload {
                        id,
                        name: root_name.clone(),
                        done: shown,
                        total,
                        dir: "up".into(),
                    },
                );
            }
        };
        match &*guard {
            Files::Sftp(sftp) => {
                sftp.upload(
                    path,
                    &target,
                    resume_of(&reg),
                    &mut cb,
                    Some(&Limits {
                        session: Some(&rate),
                        job: Some(&cap),
                    }),
                )
                .await
            }
            Files::Scp { session, .. } => {
                session
                    .scp_upload(
                        path,
                        &target,
                        resume_of(&reg),
                        &mut cb,
                        Some(&Limits {
                            session: Some(&rate),
                            job: Some(&cap),
                        }),
                    )
                    .await
            }
        }
        .map_err(|e| e.to_string())?;
        done += *size;
        sent += 1;
    }
    let _ = app.emit(
        "transfer",
        TransferPayload {
            id,
            name: root_name,
            done: total,
            total,
            dir: "up".into(),
        },
    );
    Ok(sent)
}

/// 把远端一个目录整棵拉到本地：本地先建目录，再逐个文件下载。
#[tauri::command]
pub async fn sftp_download_dir(
    app: AppHandle,
    reg: State<'_, Registry>,
    id: u32,
    job: String,
    remote: String,
    local: String,
    bps: Option<u64>,
) -> Result<u64, String> {
    let handle = files_of(&reg, id)?;
    let mut guard = handle.lock().await;
    let rate = rate_of(&reg, id)?;
    let pause = pause_of(&reg, &job);
    let cap = cap_of(&reg, &job);
    if let Some(b) = bps {
        cap.set_rate(b);
    }
    let _lease = PauseLease::new(&reg, job.clone());
    let _cap_lease = CapLease::new(&reg, job.clone());
    let _stop_lease = StopLease::new(&reg, job.clone());
    let cancel = cancel_of(&reg, id);
    cancel.store(false, Ordering::Relaxed);
    let stop = stop_of(&reg, &job);
    stop.store(false, Ordering::Relaxed);
    if let Files::Sftp(sftp) = &mut *guard {
        sftp.set_cancel(cancel.clone());
        sftp.set_job_cancel(stop.clone());
        sftp.set_pause(pause.clone());
    }
    let tree = remote_tree(&guard, &remote).await?;
    let total: u64 = tree.iter().filter(|e| !e.is_dir).map(|e| e.size).sum();
    let root_name = remote
        .trim_end_matches('/')
        .rsplit('/')
        .next()
        .filter(|s| !s.is_empty())
        .unwrap_or("dir")
        .to_string();
    let root_local = PathBuf::from(&local).join(&root_name);
    std::fs::create_dir_all(&root_local).map_err(|e| format!("建本地目录失败：{e}"))?;
    for e in &tree {
        if e.is_dir {
            let p = root_local.join(e.rel.replace('/', std::path::MAIN_SEPARATOR_STR));
            std::fs::create_dir_all(&p).map_err(|e| format!("建本地目录失败：{e}"))?;
        }
    }

    let mut done = 0u64;
    let mut last = 0u64;
    let mut sent = 0u64;
    for e in &tree {
        if e.is_dir {
            continue;
        }
        pause.wait().await;
        if cancel.load(Ordering::Relaxed) || stop.load(Ordering::Relaxed) {
            return Err("已取消".into());
        }
        let target = root_local.join(e.rel.replace('/', std::path::MAIN_SEPARATOR_STR));
        if let Some(parent) = target.parent() {
            std::fs::create_dir_all(parent).map_err(|e| format!("建本地目录失败：{e}"))?;
        }
        let size = e.size;
        let mut cb = |d: u64, _t: u64| {
            let shown = done + d.min(size);
            if shown - last >= 64 * 1024 || shown == total {
                last = shown;
                let _ = app.emit(
                    "transfer",
                    TransferPayload {
                        id,
                        name: root_name.clone(),
                        done: shown,
                        total,
                        dir: "down".into(),
                    },
                );
            }
        };
        match &*guard {
            Files::Sftp(sftp) => {
                sftp.download(
                    &e.path,
                    &target,
                    resume_of(&reg),
                    &mut cb,
                    Some(&Limits {
                        session: Some(&rate),
                        job: Some(&cap),
                    }),
                )
                .await
            }
            Files::Scp { session, .. } => {
                session
                    .scp_download(
                        &e.path,
                        &target,
                        resume_of(&reg),
                        &mut cb,
                        Some(&Limits {
                            session: Some(&rate),
                            job: Some(&cap),
                        }),
                    )
                    .await
            }
        }
        .map_err(|e| e.to_string())?;
        done += size;
        sent += 1;
    }
    let _ = app.emit(
        "transfer",
        TransferPayload {
            id,
            name: root_name,
            done: total,
            total,
            dir: "down".into(),
        },
    );
    Ok(sent)
}

/// 同步比较用的一棵树：键是相对路径，值是文件类型 / 大小 / 修改时间。
#[derive(Clone, Copy)]
struct SyncNode {
    is_dir: bool,
    size: u64,
    modified: i64,
}

#[derive(Serialize)]
pub struct SyncEntry {
    rel: String,
    is_dir: bool,
    size: u64,
    src_modified: i64,
    dst_modified: Option<i64>,
    dst_size: Option<u64>,
    status: String,
    /// 这一项要往哪边动：up=本地→远端，down=远端→本地；冲突 / 一致为空。
    action: String,
}

#[derive(Serialize)]
pub struct SyncPlan {
    direction: String,
    local_root: String,
    remote_root: String,
    entries: Vec<SyncEntry>,
    copy_files: u64,
    copy_bytes: u64,
    mkdirs: u64,
    conflicts: u64,
    same: u64,
    overwrite: bool,
}

#[derive(Serialize)]
pub struct SyncResult {
    copied: u64,
    dirs: u64,
    bytes: u64,
    skipped_conflicts: u64,
    uploaded: u64,
    downloaded: u64,
}

#[derive(Serialize, Clone)]
struct SyncProgress {
    id: u32,
    done: u64,
    total: u64,
    bytes: u64,
    total_bytes: u64,
    name: String,
}

fn local_scan(root: &std::path::Path) -> Result<BTreeMap<String, SyncNode>, String> {
    if !root.is_dir() {
        return Err(format!("不是目录：{}", root.display()));
    }
    let mut out = BTreeMap::new();
    let mut stack = vec![(root.to_path_buf(), String::new())];
    while let Some((dir, rel)) = stack.pop() {
        let rd = std::fs::read_dir(&dir)
            .map_err(|e| format!("读本地目录失败 {}：{e}", dir.display()))?;
        for ent in rd.flatten() {
            let ft = match ent.file_type() {
                Ok(t) => t,
                Err(_) => continue,
            };
            // 软链接不跟：跟进去可能绕圈，也可能把目录外的文件带进同步范围。
            if ft.is_symlink() {
                continue;
            }
            let name = ent.file_name().to_string_lossy().to_string();
            let child = if rel.is_empty() {
                name
            } else {
                format!("{rel}/{name}")
            };
            let meta = match ent.metadata() {
                Ok(m) => m,
                Err(_) => continue,
            };
            let modified = meta
                .modified()
                .ok()
                .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
                .map(|d| d.as_secs() as i64)
                .unwrap_or(0);
            if ft.is_dir() {
                out.insert(
                    child.clone(),
                    SyncNode {
                        is_dir: true,
                        size: 0,
                        modified,
                    },
                );
                stack.push((ent.path(), child));
            } else {
                out.insert(
                    child,
                    SyncNode {
                        is_dir: false,
                        size: meta.len(),
                        modified,
                    },
                );
            }
        }
    }
    Ok(out)
}

fn remote_join(root: &str, rel: &str) -> String {
    let base = root.trim_end_matches('/');
    if base.is_empty() {
        format!("/{rel}")
    } else {
        format!("{base}/{rel}")
    }
}

fn remote_parent(path: &str) -> String {
    match path.rfind('/') {
        Some(0) => "/".into(),
        Some(i) => path[..i].to_string(),
        None => ".".into(),
    }
}

async fn remote_mkdir(files: &Files, path: &str) -> Result<(), String> {
    match files {
        Files::Sftp(sftp) => sftp.mkdir(path).await.map_err(|e| e.to_string()),
        Files::Scp { session, .. } => session.scp_mkdir(path).await.map_err(|e| e.to_string()),
    }
}

fn build_both_sync_plan(
    local_root: &str,
    remote_root: &str,
    local: BTreeMap<String, SyncNode>,
    remote: BTreeMap<String, SyncNode>,
    prefer_local: bool,
) -> SyncPlan {
    let mut keys = BTreeSet::new();
    keys.extend(local.keys().cloned());
    keys.extend(remote.keys().cloned());
    let mut entries = Vec::with_capacity(keys.len());
    let mut copy_files = 0u64;
    let mut copy_bytes = 0u64;
    let mut mkdirs = 0u64;
    let mut conflicts = 0u64;
    let mut same = 0u64;

    for rel in keys {
        let l = local.get(&rel);
        let r = remote.get(&rel);
        let (status, action, is_dir, size, src_modified, dst_modified, dst_size) = match (l, r) {
            (Some(l), None) => {
                if l.is_dir {
                    mkdirs += 1;
                    (
                        "mkdir".to_string(),
                        "up".to_string(),
                        true,
                        0,
                        l.modified,
                        None,
                        None,
                    )
                } else {
                    copy_files += 1;
                    copy_bytes += l.size;
                    (
                        "new".to_string(),
                        "up".to_string(),
                        false,
                        l.size,
                        l.modified,
                        None,
                        None,
                    )
                }
            }
            (None, Some(r)) => {
                if r.is_dir {
                    mkdirs += 1;
                    (
                        "mkdir".to_string(),
                        "down".to_string(),
                        true,
                        0,
                        r.modified,
                        None,
                        None,
                    )
                } else {
                    copy_files += 1;
                    copy_bytes += r.size;
                    (
                        "new".to_string(),
                        "down".to_string(),
                        false,
                        r.size,
                        r.modified,
                        None,
                        None,
                    )
                }
            }
            (Some(l), Some(r)) if l.is_dir && r.is_dir => {
                same += 1;
                (
                    "same".to_string(),
                    String::new(),
                    true,
                    0,
                    l.modified,
                    Some(r.modified),
                    Some(0),
                )
            }
            (Some(l), Some(r)) if l.is_dir != r.is_dir => {
                conflicts += 1;
                (
                    "type-conflict".to_string(),
                    String::new(),
                    l.is_dir,
                    l.size,
                    l.modified,
                    Some(r.modified),
                    Some(r.size),
                )
            }
            (Some(l), Some(r)) => {
                if l.size == r.size && (l.modified - r.modified).abs() <= 2 {
                    same += 1;
                    (
                        "same".to_string(),
                        String::new(),
                        false,
                        l.size,
                        l.modified,
                        Some(r.modified),
                        Some(r.size),
                    )
                } else if l.modified > r.modified + 2 {
                    copy_files += 1;
                    copy_bytes += l.size;
                    (
                        "update".to_string(),
                        "up".to_string(),
                        false,
                        l.size,
                        l.modified,
                        Some(r.modified),
                        Some(r.size),
                    )
                } else if r.modified > l.modified + 2 {
                    copy_files += 1;
                    copy_bytes += r.size;
                    (
                        "update".to_string(),
                        "down".to_string(),
                        false,
                        r.size,
                        r.modified,
                        Some(l.modified),
                        Some(l.size),
                    )
                } else if prefer_local {
                    // 两边修改时间接近又对不上大小：没有可靠基线，只有用户明确勾了
                    // 「冲突时本地优先」才按本地覆盖，否则留在冲突里让人自己看。
                    copy_files += 1;
                    copy_bytes += l.size;
                    (
                        "overwrite".to_string(),
                        "up".to_string(),
                        false,
                        l.size,
                        l.modified,
                        Some(r.modified),
                        Some(r.size),
                    )
                } else {
                    conflicts += 1;
                    (
                        "conflict".to_string(),
                        String::new(),
                        false,
                        l.size,
                        l.modified,
                        Some(r.modified),
                        Some(r.size),
                    )
                }
            }
            (None, None) => unreachable!("rel 来自两边键的并集，不会两边都没有"),
        };
        entries.push(SyncEntry {
            rel,
            is_dir,
            size,
            src_modified,
            dst_modified,
            dst_size,
            status,
            action,
        });
    }
    SyncPlan {
        direction: "both".to_string(),
        local_root: local_root.to_string(),
        remote_root: remote_root.to_string(),
        entries,
        copy_files,
        copy_bytes,
        mkdirs,
        conflicts,
        same,
        overwrite: prefer_local,
    }
}

fn build_sync_plan(
    direction: &str,
    local_root: &str,
    remote_root: &str,
    local: BTreeMap<String, SyncNode>,
    remote: BTreeMap<String, SyncNode>,
    overwrite: bool,
) -> SyncPlan {
    if direction == "both" {
        return build_both_sync_plan(local_root, remote_root, local, remote, overwrite);
    }
    let (src, dst) = if direction == "down" {
        (remote, local)
    } else {
        (local, remote)
    };
    let mut entries = Vec::with_capacity(src.len());
    let mut copy_files = 0u64;
    let mut copy_bytes = 0u64;
    let mut mkdirs = 0u64;
    let mut conflicts = 0u64;
    let mut same = 0u64;

    for (rel, s) in src {
        let d = dst.get(&rel);
        let (status, dst_size, dst_modified) = match d {
            None if s.is_dir => {
                mkdirs += 1;
                ("mkdir".to_string(), None, None)
            }
            None => {
                copy_files += 1;
                copy_bytes += s.size;
                ("new".to_string(), None, None)
            }
            Some(d) if s.is_dir => {
                if d.is_dir {
                    same += 1;
                    ("same".to_string(), Some(d.size), Some(d.modified))
                } else {
                    conflicts += 1;
                    ("type-conflict".to_string(), Some(d.size), Some(d.modified))
                }
            }
            Some(d) => {
                if d.is_dir {
                    conflicts += 1;
                    ("type-conflict".to_string(), Some(d.size), Some(d.modified))
                } else if s.size == d.size && (s.modified - d.modified).abs() <= 2 {
                    same += 1;
                    ("same".to_string(), Some(d.size), Some(d.modified))
                } else if d.modified > s.modified + 2 {
                    if overwrite {
                        copy_files += 1;
                        copy_bytes += s.size;
                        ("overwrite".to_string(), Some(d.size), Some(d.modified))
                    } else {
                        conflicts += 1;
                        ("conflict".to_string(), Some(d.size), Some(d.modified))
                    }
                } else {
                    copy_files += 1;
                    copy_bytes += s.size;
                    ("update".to_string(), Some(d.size), Some(d.modified))
                }
            }
        };
        let action = if matches!(status.as_str(), "new" | "update" | "overwrite" | "mkdir") {
            direction.to_string()
        } else {
            String::new()
        };
        entries.push(SyncEntry {
            rel,
            is_dir: s.is_dir,
            size: s.size,
            src_modified: s.modified,
            dst_modified,
            dst_size,
            status,
            action,
        });
    }
    SyncPlan {
        direction: direction.to_string(),
        local_root: local_root.to_string(),
        remote_root: remote_root.to_string(),
        entries,
        copy_files,
        copy_bytes,
        mkdirs,
        conflicts,
        same,
        overwrite,
    }
}

/// 比一遍当前左右栏目录，只出计划，不动文件。`direction=up` 是本地 → 远端，`down` 反之，
/// `both` 双向合并：只在一边有的各走一边，两边都改过的按较新修改时间走。
#[tauri::command]
pub async fn sync_scan(
    reg: State<'_, Registry>,
    id: u32,
    direction: String,
    local_root: String,
    remote_root: String,
    overwrite: Option<bool>,
) -> Result<SyncPlan, String> {
    if !matches!(direction.as_str(), "up" | "down" | "both") {
        return Err(format!("未知同步方向：{direction}"));
    }
    let local = local_scan(std::path::Path::new(&local_root))?;
    let handle = files_of(&reg, id)?;
    let guard = handle.lock().await;
    let tree = remote_tree(&guard, &remote_root).await?;
    let mut remote = BTreeMap::new();
    for e in tree {
        remote.insert(
            e.rel,
            SyncNode {
                is_dir: e.is_dir,
                size: e.size,
                modified: e.modified,
            },
        );
    }
    Ok(build_sync_plan(
        &direction,
        &local_root,
        &remote_root,
        local,
        remote,
        overwrite.unwrap_or(false),
    ))
}

/// 让正在跑的同步在当前文件传完后停下。
#[tauri::command]
pub fn sync_cancel(reg: State<'_, Registry>, id: u32) -> Result<(), String> {
    cancel_of(&reg, id).store(true, Ordering::Relaxed);
    Ok(())
}

/// 执行同步。前后各扫一次，真正拷的是运行那一刻的计划；
/// 单向时目标端比源端新的文件默认不碰，除非用户勾了覆盖；双向时按每项的 action 走。
#[tauri::command]
pub async fn sync_apply(
    app: AppHandle,
    reg: State<'_, Registry>,
    id: u32,
    direction: String,
    local_root: String,
    remote_root: String,
    overwrite: Option<bool>,
) -> Result<SyncResult, String> {
    if !matches!(direction.as_str(), "up" | "down" | "both") {
        return Err(format!("未知同步方向：{direction}"));
    }
    let overwrite = overwrite.unwrap_or(false);
    let local = local_scan(std::path::Path::new(&local_root))?;
    let cancel = cancel_of(&reg, id);
    cancel.store(false, Ordering::Relaxed);
    let handle = files_of(&reg, id)?;
    let guard = handle.lock().await;
    let rate = rate_of(&reg, id)?;
    let tree = remote_tree(&guard, &remote_root).await?;
    let mut remote = BTreeMap::new();
    for e in tree {
        remote.insert(
            e.rel,
            SyncNode {
                is_dir: e.is_dir,
                size: e.size,
                modified: e.modified,
            },
        );
    }
    let plan = build_sync_plan(
        &direction,
        &local_root,
        &remote_root,
        local,
        remote,
        overwrite,
    );
    let mut actions: Vec<&SyncEntry> = plan
        .entries
        .iter()
        .filter(|e| {
            !e.action.is_empty()
                && matches!(e.status.as_str(), "new" | "update" | "overwrite" | "mkdir")
        })
        .collect();
    // 目录按层级浅的先建；文件顺序不敏感，保持扫描顺序。
    actions.sort_by_key(|e| e.rel.matches('/').count());
    let total = actions.len() as u64;
    let total_bytes = plan.copy_bytes;
    if total == 0 {
        return Ok(SyncResult {
            copied: 0,
            dirs: 0,
            bytes: 0,
            skipped_conflicts: plan.conflicts,
            uploaded: 0,
            downloaded: 0,
        });
    }

    if actions.iter().any(|e| e.action == "up") {
        let _ = remote_mkdir(&guard, remote_root.trim_end_matches('/')).await;
    }
    let mut copied = 0u64;
    let mut dirs = 0u64;
    let mut bytes = 0u64;
    let mut uploaded = 0u64;
    let mut downloaded = 0u64;
    for (idx, e) in actions.into_iter().enumerate() {
        let done = idx as u64;
        if cancel.load(Ordering::Relaxed) {
            return Err("已取消".into());
        }
        let name = e.rel.clone();
        let _ = app.emit(
            "sync-progress",
            SyncProgress {
                id,
                done,
                total,
                bytes,
                total_bytes,
                name: name.clone(),
            },
        );
        if e.is_dir {
            if e.action == "up" {
                remote_mkdir(&guard, &remote_join(&remote_root, &e.rel)).await?;
            } else {
                let p = local_root_path(&local_root, &e.rel);
                std::fs::create_dir_all(&p)
                    .map_err(|err| format!("建本地目录失败 {}：{err}", p.display()))?;
            }
            dirs += 1;
        } else if e.action == "up" {
            let src = local_root_path(&local_root, &e.rel);
            let target = remote_join(&remote_root, &e.rel);
            let parent = remote_parent(&target);
            let _ = remote_mkdir(&guard, &parent).await;
            let size = e.size;
            let base = bytes;
            let mut last = bytes;
            let mut cb = |d: u64, _t: u64| {
                let shown = base + d.min(size);
                if shown == total_bytes || shown.saturating_sub(last) >= 64 * 1024 {
                    last = shown;
                    let _ = app.emit(
                        "sync-progress",
                        SyncProgress {
                            id,
                            done,
                            total,
                            bytes: shown,
                            total_bytes,
                            name: name.clone(),
                        },
                    );
                }
            };
            match &*guard {
                Files::Sftp(sftp) => {
                    sftp.upload(
                        &src,
                        &target,
                        resume_of(&reg),
                        &mut cb,
                        Some(&Limits {
                            session: Some(&rate),
                            job: None,
                        }),
                    )
                    .await
                }
                Files::Scp { session, .. } => {
                    session
                        .scp_upload(
                            &src,
                            &target,
                            resume_of(&reg),
                            &mut cb,
                            Some(&Limits {
                                session: Some(&rate),
                                job: None,
                            }),
                        )
                        .await
                }
            }
            .map_err(|err| err.to_string())?;
            bytes += e.size;
            copied += 1;
            uploaded += 1;
        } else {
            let src = remote_join(&remote_root, &e.rel);
            let target = local_root_path(&local_root, &e.rel);
            if let Some(parent) = target.parent() {
                std::fs::create_dir_all(parent)
                    .map_err(|err| format!("建本地目录失败 {}：{err}", parent.display()))?;
            }
            let size = e.size;
            let base = bytes;
            let mut last = bytes;
            let mut cb = |d: u64, _t: u64| {
                let shown = base + d.min(size);
                if shown == total_bytes || shown.saturating_sub(last) >= 64 * 1024 {
                    last = shown;
                    let _ = app.emit(
                        "sync-progress",
                        SyncProgress {
                            id,
                            done,
                            total,
                            bytes: shown,
                            total_bytes,
                            name: name.clone(),
                        },
                    );
                }
            };
            match &*guard {
                Files::Sftp(sftp) => {
                    sftp.download(
                        &src,
                        &target,
                        resume_of(&reg),
                        &mut cb,
                        Some(&Limits {
                            session: Some(&rate),
                            job: None,
                        }),
                    )
                    .await
                }
                Files::Scp { session, .. } => {
                    session
                        .scp_download(
                            &src,
                            &target,
                            resume_of(&reg),
                            &mut cb,
                            Some(&Limits {
                                session: Some(&rate),
                                job: None,
                            }),
                        )
                        .await
                }
            }
            .map_err(|err| err.to_string())?;
            bytes += e.size;
            copied += 1;
            downloaded += 1;
        }
        let _ = app.emit(
            "sync-progress",
            SyncProgress {
                id,
                done: idx as u64 + 1,
                total,
                bytes,
                total_bytes,
                name,
            },
        );
    }
    Ok(SyncResult {
        copied,
        dirs,
        bytes,
        skipped_conflicts: plan.conflicts,
        uploaded,
        downloaded,
    })
}

// ---------- 守护上传 ----------

/// 开守护上传。基线在后台扫，命令先返回「正在建立基线」，避免大目录卡住界面。
#[tauri::command]
pub async fn sync_watch_start(
    reg: State<'_, Registry>,
    id: u32,
    local_root: String,
    remote_root: String,
) -> Result<SyncWatchStatus, String> {
    let local_root = local_root.trim().to_string();
    let remote_root = remote_root.trim().to_string();
    if local_root.is_empty() || remote_root.is_empty() {
        return Err("守护上传需要本地与远端目录".into());
    }
    if !std::path::Path::new(&local_root).is_dir() {
        return Err(format!("本地目录不存在：{local_root}"));
    }
    let files = files_of(&reg, id)?;
    let rate = rate_of(&reg, id)?;
    let cancel = cancel_of(&reg, id);
    // 之前取消过同步/传输的会话，cancel 位还是 true；守护上传拿同一把闸，
    // 不清掉的话每次上传都会立刻以「已取消」失败，而且文件会留下 .portio-part。
    cancel.store(false, Ordering::Relaxed);

    // 同一会话只留一条。先停旧的再换新的，路径改了也不会两个任务同时写。
    stop_watch(&reg, id);

    let shared = Arc::new(WatchShared {
        stop: AtomicBool::new(false),
        status: Mutex::new(SyncWatchStatus {
            running: true,
            stopping: false,
            uploaded: 0,
            bytes: 0,
            failed: 0,
            last_ms: 0,
            message: "正在建立本地基线…".into(),
            local_root: local_root.clone(),
            remote_root: remote_root.clone(),
        }),
    });
    reg.watches
        .lock()
        .map_err(|_| "内部锁出错")?
        .insert(id, shared.clone());

    tokio::spawn(run_sync_watch(
        shared.clone(),
        files,
        rate,
        cancel,
        resume_of(&reg),
        local_root,
        remote_root,
    ));
    Ok(shared.status.lock().map(|s| s.clone()).unwrap_or_default())
}

#[tauri::command]
pub fn sync_watch_stop(reg: State<'_, Registry>, id: u32) -> Result<SyncWatchStatus, String> {
    let shared = reg
        .watches
        .lock()
        .map_err(|_| "内部锁出错")?
        .get(&id)
        .cloned();
    let Some(shared) = shared else {
        return Ok(SyncWatchStatus::default());
    };
    shared.stop.store(true, Ordering::Relaxed);
    let mut status = shared.status.lock().map(|s| s.clone()).unwrap_or_default();
    status.stopping = status.running;
    status.message = if status.running {
        "正在停止守护上传…".into()
    } else {
        "守护上传已停止".into()
    };
    Ok(status)
}

#[tauri::command]
pub fn sync_watch_status(reg: State<'_, Registry>, id: u32) -> Result<SyncWatchStatus, String> {
    let map = reg.watches.lock().map_err(|_| "内部锁出错")?;
    let Some(shared) = map.get(&id) else {
        return Ok(SyncWatchStatus::default());
    };
    Ok(shared.status.lock().map(|s| s.clone()).unwrap_or_default())
}

async fn run_sync_watch(
    shared: Arc<WatchShared>,
    files: Arc<AsyncMutex<Files>>,
    rate: Arc<RateGate>,
    cancel: Arc<AtomicBool>,
    // 开守护那一刻的续传策略。守护是长任务，中途改设置不该让同一条文件忽续忽不续，
    // 所以这里拿的是快照，下次重开守护才换新口径。
    resume: Resume,
    local_root: String,
    remote_root: String,
) {
    // 打开时的目录树算基线：守护只负责「开之后又变了」的部分，
    // 而不是把整棵已有目录再传一遍。首次全量仍走「开始同步」。
    let mut baseline = match local_watch_scan(std::path::Path::new(&local_root)) {
        Ok(scan) => scan,
        Err(err) => {
            finish_watch(&shared, format!("建立基线失败：{err}"));
            return;
        }
    };
    {
        let handle = files.lock().await;
        let _ = remote_mkdir(&handle, remote_root.trim_end_matches('/')).await;
    }
    set_watch_status(&shared, |st| {
        st.message = format!("守护中，基线 {} 项", baseline.len());
    });

    loop {
        if shared.stop.load(Ordering::Relaxed) {
            finish_watch(&shared, "守护上传已停止".into());
            return;
        }
        tokio::time::sleep(Duration::from_millis(1500)).await;
        if shared.stop.load(Ordering::Relaxed) {
            finish_watch(&shared, "守护上传已停止".into());
            return;
        }
        let current = match local_watch_scan(std::path::Path::new(&local_root)) {
            Ok(scan) => scan,
            Err(err) => {
                bump_watch_failure(&shared, format!("扫描本地目录失败：{err}"));
                continue;
            }
        };
        let changes = watch_changes(&baseline, &current);
        if changes.is_empty() {
            baseline.retain(|rel, _| current.contains_key(rel));
            continue;
        }

        let handle = files.lock().await;
        for change in &changes {
            if shared.stop.load(Ordering::Relaxed) {
                break;
            }
            let target = remote_join(&remote_root, &change.rel);
            if change.is_dir {
                let _ = remote_mkdir(&handle, &target).await;
                if let Some(stamp) = current.get(&change.rel) {
                    baseline.insert(change.rel.clone(), stamp.clone());
                }
                continue;
            }
            let _ = remote_mkdir(&handle, &remote_parent(&target)).await;
            let src = local_root_path(&local_root, &change.rel);
            let size = current.get(&change.rel).map(|s| s.size).unwrap_or(0);
            let mut cb = |_d: u64, _t: u64| {};
            // 每次上传前清一次「已取消」：这把闸是会话级的，上一次同步取消留下的标记
            // 会让守护上传永远失败；用户正在传的那份由它自己的循环看着，不会因为这里被复活。
            cancel.store(false, Ordering::Relaxed);
            let result = match &*handle {
                Files::Sftp(sftp) => {
                    sftp.upload(
                        &src,
                        &target,
                        resume,
                        &mut cb,
                        Some(&Limits {
                            session: Some(&rate),
                            job: None,
                        }),
                    )
                    .await
                }
                Files::Scp { session, .. } => {
                    session
                        .scp_upload(
                            &src,
                            &target,
                            resume,
                            &mut cb,
                            Some(&Limits {
                                session: Some(&rate),
                                job: None,
                            }),
                        )
                        .await
                }
            };
            match result {
                Ok(_) => {
                    if let Some(stamp) = current.get(&change.rel) {
                        baseline.insert(change.rel.clone(), stamp.clone());
                    }
                    set_watch_status(&shared, |st| {
                        st.uploaded += 1;
                        st.bytes += size;
                        st.last_ms = now_ms();
                        st.message = format!("刚上传 {}", change.rel);
                    });
                }
                Err(err) => {
                    bump_watch_failure(
                        &shared,
                        format!("上传 {} 失败：{}", change.rel, one_line(&err.to_string())),
                    );
                }
            }
        }
        drop(handle);
        baseline.retain(|rel, _| current.contains_key(rel));
    }
}

fn finish_watch(shared: &WatchShared, message: String) {
    set_watch_status(shared, |st| {
        st.running = false;
        st.stopping = false;
        st.message = message;
    });
}

fn bump_watch_failure(shared: &WatchShared, message: String) {
    set_watch_status(shared, |st| {
        st.failed += 1;
        st.last_ms = now_ms();
        st.message = message;
    });
}

fn set_watch_status(shared: &WatchShared, f: impl FnOnce(&mut SyncWatchStatus)) {
    if let Ok(mut st) = shared.status.lock() {
        f(&mut st);
    }
}

fn now_ms() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_millis() as u64)
        .unwrap_or(0)
}

fn one_line(s: &str) -> String {
    let flat = s.lines().next().unwrap_or(s).trim();
    if flat.chars().count() > 160 {
        flat.chars().take(160).collect::<String>() + "…"
    } else {
        flat.to_string()
    }
}

/// 扫本地树，只收普通文件与目录；软链接跳过，避免跟着链接跑到别的盘。
fn local_watch_scan(root: &std::path::Path) -> Result<BTreeMap<String, WatchStamp>, String> {
    fn walk(
        dir: &std::path::Path,
        rel: &str,
        out: &mut BTreeMap<String, WatchStamp>,
    ) -> Result<(), String> {
        let entries =
            std::fs::read_dir(dir).map_err(|err| format!("读取 {} 失败：{err}", dir.display()))?;
        for entry in entries {
            let entry = entry.map_err(|err| format!("读取目录项失败：{err}"))?;
            let name = entry.file_name().to_string_lossy().to_string();
            if name.is_empty() {
                continue;
            }
            let child_rel = if rel.is_empty() {
                name
            } else {
                format!("{rel}/{name}")
            };
            let ty = entry
                .file_type()
                .map_err(|err| format!("读取类型失败 {}：{err}", child_rel))?;
            if ty.is_symlink() {
                continue;
            }
            let meta = entry
                .metadata()
                .map_err(|err| format!("读取属性失败 {}：{err}", child_rel))?;
            out.insert(
                child_rel.clone(),
                WatchStamp {
                    is_dir: meta.is_dir(),
                    size: meta.len(),
                    modified: meta.modified().ok(),
                },
            );
            if meta.is_dir() {
                walk(&entry.path(), &child_rel, out)?;
            }
        }
        Ok(())
    }

    if !root.is_dir() {
        return Err(format!("本地目录不存在：{}", root.display()));
    }
    let mut out = BTreeMap::new();
    walk(root, "", &mut out)?;
    Ok(out)
}

/// 只回「新增或内容变了」的文件；现有目录自身 mtime 变化不上传，新建目录要建。
fn watch_changes(
    before: &BTreeMap<String, WatchStamp>,
    after: &BTreeMap<String, WatchStamp>,
) -> Vec<WatchChange> {
    let mut out = Vec::new();
    for (rel, now) in after {
        match before.get(rel) {
            None => out.push(WatchChange {
                rel: rel.clone(),
                is_dir: now.is_dir,
            }),
            Some(old) if !now.is_dir && old != now => out.push(WatchChange {
                rel: rel.clone(),
                is_dir: false,
            }),
            _ => {}
        }
    }
    out.sort_by_key(|c| (c.rel.matches('/').count(), !c.is_dir, c.rel.clone()));
    out
}

fn local_root_path(root: &str, rel: &str) -> PathBuf {
    let mut p = PathBuf::from(root);
    for seg in rel.split('/') {
        if !seg.is_empty() {
            p.push(seg);
        }
    }
    p
}

/// 远端文本文件的内容。编辑器打开它、改完再写回去，就是 WinSCP 那条"编辑即回传"的路。
#[derive(Serialize)]
pub struct TextFile {
    pub text: String,
    pub size: u64,
    pub path: String,
}

fn edit_tmp(id: u32, tag: &str) -> PathBuf {
    let stamp = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    std::env::temp_dir().join(format!("portio-edit-{id}-{stamp}-{tag}"))
}

/// 读一个远端文本文件。默认上限 4 MiB：再大就不该走内置编辑器了，
/// 二进制（前 1 KiB 里出现 NUL）直接拒绝，别把一堆乱码塞进编辑框。
#[tauri::command]
pub async fn sftp_read_text(
    reg: State<'_, Registry>,
    id: u32,
    path: String,
    max: Option<u64>,
) -> Result<TextFile, String> {
    let cap = max.unwrap_or(4 * 1024 * 1024);
    let handle = files_of(&reg, id)?;
    let guard = handle.lock().await;
    let tmp = edit_tmp(id, "read");
    let mut sink = |_d: u64, _t: u64| {};
    match &*guard {
        Files::Sftp(sftp) => {
            sftp.download(&path, &tmp, resume_of(&reg), &mut sink, None)
                .await
        }
        Files::Scp { session, .. } => {
            session
                .scp_download(&path, &tmp, resume_of(&reg), &mut sink, None)
                .await
        }
    }
    .map_err(|e| e.to_string())?;
    let size = std::fs::metadata(&tmp).map(|m| m.len()).unwrap_or(0);
    if size > cap {
        let _ = std::fs::remove_file(&tmp);
        return Err(format!(
            "文件 {:.1} MB，超过编辑器 {} MB 上限：先下载下来在本地改",
            size as f64 / 1048576.0,
            cap / 1048576
        ));
    }
    let bytes = std::fs::read(&tmp).map_err(|e| format!("读临时文件失败：{e}"))?;
    let _ = std::fs::remove_file(&tmp);
    if bytes.iter().take(1024).any(|b| *b == 0) {
        return Err("这不是文本文件（含 NUL 字节），编辑器打不开".into());
    }
    Ok(TextFile {
        text: String::from_utf8_lossy(&bytes).to_string(),
        size,
        path,
    })
}

/// 把编辑后的内容写回远端同一个路径。返回字节数。
#[tauri::command]
pub async fn sftp_write_text(
    reg: State<'_, Registry>,
    id: u32,
    path: String,
    text: String,
) -> Result<u64, String> {
    let handle = files_of(&reg, id)?;
    let guard = handle.lock().await;
    let tmp = edit_tmp(id, "write");
    std::fs::write(&tmp, text.as_bytes()).map_err(|e| format!("写临时文件失败：{e}"))?;
    let mut sink = |_d: u64, _t: u64| {};
    let res = match &*guard {
        Files::Sftp(sftp) => {
            sftp.upload(&tmp, &path, resume_of(&reg), &mut sink, None)
                .await
        }
        Files::Scp { session, .. } => {
            session
                .scp_upload(&tmp, &path, resume_of(&reg), &mut sink, None)
                .await
        }
    };
    let _ = std::fs::remove_file(&tmp);
    res.map_err(|e| e.to_string())?;
    Ok(text.len() as u64)
}

/// 本地栏「浏览…」：呼出系统原生的选文件夹对话框。返回 None 表示用户取消。
#[tauri::command]
pub async fn local_pick_dir(default: Option<String>) -> Option<String> {
    tauri::async_runtime::spawn_blocking(move || {
        let mut dlg = rfd::FileDialog::new();
        if let Some(p) = default {
            let p = PathBuf::from(p);
            if p.is_dir() {
                dlg = dlg.set_directory(p);
            }
        }
        dlg.pick_folder().map(|p| p.display().to_string())
    })
    .await
    .ok()
    .flatten()
}

/// 连接前挑日志文件路径（Xshell 的「连接时询问日志文件」）。取消返回 None。
#[tauri::command]
pub async fn log_pick_path(
    default_dir: Option<String>,
    default_name: Option<String>,
) -> Result<Option<String>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let mut dlg = rfd::FileDialog::new().add_filter("会话日志", &["log", "txt"]);
        if let Some(d) = default_dir {
            let d = PathBuf::from(d);
            if d.is_dir() {
                dlg = dlg.set_directory(d);
            }
        }
        let name = default_name
            .map(|n| n.trim().to_string())
            .filter(|n| !n.is_empty())
            .unwrap_or_else(|| "session.log".into());
        let name = name.replace(['/', '\\', ':', '*', '?', '"', '<', '>', '|'], "-");
        dlg = dlg.set_file_name(if name.to_ascii_lowercase().ends_with(".log") {
            name
        } else {
            format!("{name}.log")
        });
        let Some(mut path) = dlg.save_file() else {
            return Ok(None);
        };
        if path.extension().is_none() {
            path.set_extension("log");
        }
        Ok(Some(path.display().to_string()))
    })
    .await
    .map_err(|e| e.to_string())?
}

/// 配色方案文件：路径、显示名、正文。前端只负责解析和落盘到 localStorage。
#[derive(Serialize)]
pub struct SchemeFile {
    pub path: String,
    pub name: String,
    pub text: String,
}

/// 导入 .xcs：系统原生选文件，读成 UTF-8 文本。返回 None 表示用户取消。
#[tauri::command]
pub async fn scheme_pick() -> Result<Option<SchemeFile>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let path = rfd::FileDialog::new()
            .add_filter("Xshell 配色方案", &["xcs"])
            .pick_file();
        let Some(path) = path else { return Ok(None) };
        // 老版 Xshell 的 .xcs 可能不是 UTF-8：UTF-16 带 BOM 的按宽字符解，
        // 其余按 UTF-8 宽松解——颜色键和 hex 都是 ASCII，中文名字坏掉也不该拖垮整份配色。
        let bytes = std::fs::read(&path).map_err(|e| e.to_string())?;
        let text = if bytes.starts_with(&[0xff, 0xfe]) {
            std::char::decode_utf16(
                bytes[2..]
                    .as_chunks::<2>()
                    .0
                    .iter()
                    .map(|c| u16::from_le_bytes(*c)),
            )
            .map(|r| r.unwrap_or('\u{fffd}'))
            .collect::<String>()
        } else if bytes.starts_with(&[0xfe, 0xff]) {
            std::char::decode_utf16(
                bytes[2..]
                    .as_chunks::<2>()
                    .0
                    .iter()
                    .map(|c| u16::from_be_bytes(*c)),
            )
            .map(|r| r.unwrap_or('\u{fffd}'))
            .collect::<String>()
        } else {
            String::from_utf8_lossy(&bytes).into_owned()
        };
        let name = path
            .file_stem()
            .and_then(|s| s.to_str())
            .unwrap_or("导入的配色")
            .to_string();
        Ok(Some(SchemeFile {
            path: path.display().to_string(),
            name,
            text,
        }))
    })
    .await
    .map_err(|e| e.to_string())?
}

/// 导出 .xcs：系统原生保存框。用户取消返回 None。
#[tauri::command]
pub async fn scheme_save(default_name: String, text: String) -> Result<Option<String>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let mut safe = default_name
            .trim()
            .replace(['/', '\\', ':', '*', '?', '"', '<', '>', '|'], "-");
        if safe.is_empty() {
            safe = "Portio 配色".into();
        }
        if !safe.to_ascii_lowercase().ends_with(".xcs") {
            safe.push_str(".xcs");
        }
        let path = rfd::FileDialog::new()
            .add_filter("Xshell 配色方案", &["xcs"])
            .set_file_name(safe)
            .save_file();
        let Some(mut path) = path else {
            return Ok(None);
        };
        if path.extension().is_none() {
            path.set_extension("xcs");
        }
        std::fs::write(&path, text).map_err(|e| e.to_string())?;
        Ok(Some(path.display().to_string()))
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
pub async fn sftp_mkdir(reg: State<'_, Registry>, id: u32, path: String) -> Result<(), String> {
    let handle = files_of(&reg, id)?;
    let guard = handle.lock().await;
    match &*guard {
        Files::Sftp(sftp) => sftp.mkdir(&path).await.map_err(|e| e.to_string()),
        Files::Scp { session, .. } => session.scp_mkdir(&path).await.map_err(|e| e.to_string()),
    }
}

#[tauri::command]
pub async fn sftp_remove(
    reg: State<'_, Registry>,
    id: u32,
    path: String,
    is_dir: bool,
) -> Result<(), String> {
    let handle = files_of(&reg, id)?;
    let guard = handle.lock().await;
    match &*guard {
        Files::Sftp(sftp) => sftp.remove(&path, is_dir).await.map_err(|e| e.to_string()),
        Files::Scp { session, .. } => session
            .scp_remove(&path, is_dir)
            .await
            .map_err(|e| e.to_string()),
    }
}

/// SFTP 的 rename 是"移动 + 改名"合一，所以只给同一目录内的改名调用；
/// 跨目录移动留给以后的文件操作面板，避免这里悄悄变成 mover。
#[tauri::command]
pub async fn sftp_rename(
    reg: State<'_, Registry>,
    id: u32,
    from: String,
    to: String,
) -> Result<(), String> {
    let handle = files_of(&reg, id)?;
    let guard = handle.lock().await;
    match &*guard {
        Files::Sftp(sftp) => sftp.rename(&from, &to).await.map_err(|e| e.to_string()),
        Files::Scp { session, .. } => session
            .scp_rename(&from, &to)
            .await
            .map_err(|e| e.to_string()),
    }
}

/// 批量改名的单条：`from` / `to` 都是完整路径，约定同一个目录内。
/// 界面在预览阶段就把冲突与非法名标红挡住，这里只负责"照单执行、如实回报"。
#[derive(Deserialize, Clone)]
#[serde(rename_all = "camelCase")]
pub struct RenamePair {
    pub from: String,
    pub to: String,
}

/// 批量改名里没成的那一条。`error` 是服务端 / 系统原话，不改成"失败"两个字——
/// 到底是被拒还是重名，用户要靠这句话判断下一步。
#[derive(Serialize, Clone)]
#[serde(rename_all = "camelCase")]
pub struct RenameFail {
    pub from: String,
    pub to: String,
    pub error: String,
}

/// 批量改名的回执：成了几条、哪几条没成、为什么。**部分成功是正常结果**，
/// 不是错误——一项被占住不该把前面已经改好的十几项回滚回去（回滚本身还会再失败一次）。
#[derive(Serialize, Clone)]
#[serde(rename_all = "camelCase")]
pub struct RenameReply {
    pub done: u32,
    pub failed: Vec<RenameFail>,
}

/// 批量改名的执行计划：目标撞上**同一批里的源**时必须两段走（a→b、b→a 这种互换，
/// 直着改第二项会撞上第一项刚腾出来的位置）。
/// 返回 `(第一段, 第二段)`：一段空 = 不需要预挪；第二段的 `usize` 是它在 `pairs` 里的下标。
type RenameStage = Vec<(usize, String, String)>;
fn rename_layout(pairs: &[RenamePair]) -> (RenameStage, RenameStage) {
    let srcs: HashSet<&str> = pairs.iter().map(|p| p.from.as_str()).collect();
    let swap = pairs
        .iter()
        .any(|p| p.from != p.to && srcs.contains(p.to.as_str()));
    if !swap {
        let one = pairs
            .iter()
            .enumerate()
            .map(|(i, p)| (i, p.from.clone(), p.to.clone()))
            .collect();
        return (Vec::new(), one);
    }
    // 临时名跟着源走、加一段后缀：同目录内一定同盘，改名只是目录项搬家。
    // 后缀足够短，不担心顶到 NAME_MAX；真顶到了会作为该条的失败原因如实回传。
    let hop = |i: usize, p: &RenamePair| format!("{}.portio-tmp{}", p.from, i);
    let first = pairs
        .iter()
        .enumerate()
        .map(|(i, p)| (i, p.from.clone(), hop(i, p)))
        .collect();
    let second = pairs
        .iter()
        .enumerate()
        .map(|(i, p)| (i, hop(i, p), p.to.clone()))
        .collect();
    (first, second)
}

/// 落盘前再拦一道「目标已经存在」：批量改名不替用户覆盖文件。
/// 预览里已经挡过一次（`brenPlan` 的「目录里已有同名」），这里挡的是预览之后目录变了，
/// 以及绕过界面的直接调用——`fs::rename` 在 Windows 上会**静默替换**同名目标，
/// 少这一道就等于「点了应用，别人的文件被自己的文件顶掉」。
/// 同批的源不算冲突（互换名要经过第一段预挪），原地不动也不算。
fn dest_conflict(pairs: &[RenamePair], exists: impl Fn(&str) -> bool) -> Vec<Option<String>> {
    let srcs: HashSet<&str> = pairs.iter().map(|p| p.from.as_str()).collect();
    pairs
        .iter()
        .map(|p| {
            if p.from == p.to || srcs.contains(p.to.as_str()) || !exists(&p.to) {
                None
            } else {
                Some("目标已存在，未改动".to_string())
            }
        })
        .collect()
}

/// 把两段计划跑成回执：第一段没成的条目不再进第二段，错误各自记在条目上。
fn collect_reply(pairs: &[RenamePair], errors: Vec<Option<String>>) -> RenameReply {
    let mut failed = Vec::new();
    for (i, p) in pairs.iter().enumerate() {
        if let Some(Some(err)) = errors.get(i) {
            failed.push(RenameFail {
                from: p.from.clone(),
                to: p.to.clone(),
                error: err.clone(),
            });
        }
    }
    RenameReply {
        done: (pairs.len() - failed.len()) as u32,
        failed,
    }
}

/// 远端批量改名。SFTP 与 SCP 各跑一遍同一份计划——两种通道的 rename 签名不同，
/// 但"先预挪再落地"的顺序是同一件事，不各写一套逻辑。
#[tauri::command]
pub async fn sftp_rename_many(
    reg: State<'_, Registry>,
    id: u32,
    pairs: Vec<RenamePair>,
) -> Result<RenameReply, String> {
    if pairs.is_empty() {
        return Ok(RenameReply {
            done: 0,
            failed: Vec::new(),
        });
    }
    let handle = files_of(&reg, id)?;
    let guard = handle.lock().await;
    let (first, second) = rename_layout(&pairs);
    let mut errors: Vec<Option<String>> = match &*guard {
        Files::Sftp(sftp) => {
            let mut out = Vec::with_capacity(pairs.len());
            for p in &pairs {
                let hit = p.from != p.to && sftp.exists(&p.to).await;
                if hit {
                    let same_batch = pairs.iter().any(|q| q.from == p.to);
                    out.push(if same_batch {
                        None
                    } else {
                        Some("目标已存在，未改动".to_string())
                    });
                } else {
                    out.push(None);
                }
            }
            out
        }
        // SCP 通道没有 stat，远端同一目录下「已存在」由服务端 mv 自己报错（它不覆盖）。
        Files::Scp { .. } => dest_conflict(&pairs, |_| false),
    };
    match &*guard {
        Files::Sftp(sftp) => {
            for (i, from, to) in first.iter().chain(second.iter()) {
                if errors[*i].is_some() {
                    continue;
                }
                if let Err(e) = sftp.rename(from, to).await {
                    errors[*i] = Some(e.to_string());
                }
            }
        }
        Files::Scp { session, .. } => {
            for (i, from, to) in first.iter().chain(second.iter()) {
                if errors[*i].is_some() {
                    continue;
                }
                if let Err(e) = session.scp_rename(from, to).await {
                    errors[*i] = Some(e.to_string());
                }
            }
        }
    }
    Ok(collect_reply(&pairs, errors))
}

/// 本机批量改名：与远端同一份计划（互换名同样两段走），只是落在 `std::fs::rename` 上。
#[tauri::command]
pub fn local_rename_many(pairs: Vec<RenamePair>) -> RenameReply {
    let (first, second) = rename_layout(&pairs);
    let mut errors: Vec<Option<String>> =
        dest_conflict(&pairs, |p| std::path::Path::new(p).exists());
    for (i, from, to) in first.iter().chain(second.iter()) {
        if errors[*i].is_some() {
            continue;
        }
        if let Err(e) = std::fs::rename(from, to) {
            errors[*i] = Some(e.to_string());
        }
    }
    collect_reply(&pairs, errors)
}

/// `sftp_move` 的回复。界面按 `kind` 决定下一步：`needs-copy` 时**什么都没动**，
/// 由用户决定要不要退成「复制后删」——跨分区只有这一条路，但不该替用户静默走。
#[derive(Serialize, Clone)]
pub struct MoveReply {
    /// `moved`（rename 完成）| `copied`（复制后删完成）| `needs-copy`（被拒、待确认）
    pub kind: String,
    /// `needs-copy` 时带服务端原话，其余为空
    pub reason: String,
    /// `copied` 时带复制的文件数
    pub files: usize,
}

/// 远端内移动：同盘走服务端 rename 一次完成，跨盘被拒时把决定权交回界面。
/// 与 `sftp_rename`（同目录改名）分开，是因为跨目录移动要处理「服务端不支持」这条退路。
#[tauri::command]
pub async fn sftp_move(
    reg: State<'_, Registry>,
    id: u32,
    from: String,
    to: String,
    copy_fallback: bool,
) -> Result<MoveReply, String> {
    let handle = files_of(&reg, id)?;
    let guard = handle.lock().await;
    match &*guard {
        Files::Sftp(sftp) => {
            match sftp
                .move_to(&from, &to, copy_fallback)
                .await
                .map_err(|e| e.to_string())?
            {
                portio_ssh::MoveOutcome::Renamed => Ok(MoveReply {
                    kind: "moved".into(),
                    reason: String::new(),
                    files: 0,
                }),
                portio_ssh::MoveOutcome::Copied { files } => Ok(MoveReply {
                    kind: "copied".into(),
                    reason: String::new(),
                    files,
                }),
                portio_ssh::MoveOutcome::NeedsCopy(reason) => Ok(MoveReply {
                    kind: "needs-copy".into(),
                    reason,
                    files: 0,
                }),
            }
        }
        // SCP 通道没有 SFTP 的 rename 语义，远端内移动走 `mv`（scp_rename 就是它）
        Files::Scp { session, .. } => {
            session
                .scp_rename(&from, &to)
                .await
                .map_err(|e| e.to_string())?;
            Ok(MoveReply {
                kind: "moved".into(),
                reason: String::new(),
                files: 0,
            })
        }
    }
}

#[tauri::command]
pub fn local_rename(from: String, to: String) -> Result<(), String> {
    std::fs::rename(&from, &to).map_err(|e| format!("重命名本地文件失败：{e}"))
}

/// 本地递归复制。删除一律走不可逆 API（与「不走回收站」的既有规矩一致）。
fn copy_tree_local(from: &std::path::Path, to: &std::path::Path) -> Result<usize, String> {
    if from.is_dir() {
        std::fs::create_dir_all(to).map_err(|e| format!("建本地目录失败：{e}"))?;
        let mut n = 0;
        for entry in std::fs::read_dir(from).map_err(|e| format!("读本地目录失败：{e}"))? {
            let entry = entry.map_err(|e| format!("读本地目录项失败：{e}"))?;
            n += copy_tree_local(&entry.path(), &to.join(entry.file_name()))?;
        }
        Ok(n)
    } else {
        std::fs::copy(from, to).map_err(|e| format!("复制本地文件失败：{e}"))?;
        Ok(1)
    }
}

/// 本地移动。同盘一次 `rename`；跨盘（Windows 报 OS error 17）被拒时同样交给界面确认，
/// 确认后走「复制 + 删源」，删源是不可逆的 `remove_*`，不进回收站。
#[tauri::command]
pub fn local_move(from: String, to: String, copy_fallback: bool) -> Result<MoveReply, String> {
    if from == to {
        return Err("目标与源是同一个路径".into());
    }
    match std::fs::rename(&from, &to) {
        Ok(()) => Ok(MoveReply {
            kind: "moved".into(),
            reason: String::new(),
            files: 0,
        }),
        Err(e) => {
            // 目标目录不在要说清楚，别让用户以为这是「跨盘」再去点一次复制
            let parent = std::path::Path::new(&to)
                .parent()
                .map(|p| p.to_path_buf())
                .unwrap_or_default();
            if !parent.is_dir() {
                return Err(format!("目标目录 {} 不存在", parent.display()));
            }
            if !copy_fallback {
                return Ok(MoveReply {
                    kind: "needs-copy".into(),
                    reason: e.to_string(),
                    files: 0,
                });
            }
            let src = std::path::Path::new(&from);
            let dst = std::path::Path::new(&to);
            if dst.exists() {
                return Err(format!("目标 {to} 已经存在，移动前请先改名或删除"));
            }
            let is_dir = src.is_dir();
            let files = copy_tree_local(src, dst)?;
            if is_dir {
                std::fs::remove_dir_all(src).map_err(|e| format!("删除源目录失败：{e}"))?;
            } else {
                std::fs::remove_file(src).map_err(|e| format!("删除源文件失败：{e}"))?;
            }
            Ok(MoveReply {
                kind: "copied".into(),
                reason: String::new(),
                files,
            })
        }
    }
}

/// 本地建目录。本地栏原来只能看，连个"新建文件夹"都没有——远端有、本地没有，
/// 一边能改一边不能改，用起来就会一直觉得这面板是摆设。
#[tauri::command]
pub fn local_mkdir(path: String) -> Result<(), String> {
    std::fs::create_dir_all(&path).map_err(|e| format!("建本地目录失败：{e}"))
}

/// 本地删除。目录走 `remove_dir_all`，文件走 `remove_file`；
/// 这里不做回收站——用户自己的规矩是删除就是删除。
#[tauri::command]
pub fn local_remove(path: String, is_dir: bool) -> Result<(), String> {
    let res = if is_dir {
        std::fs::remove_dir_all(&path)
    } else {
        std::fs::remove_file(&path)
    };
    res.map_err(|e| format!("删除本地这一项失败：{e}"))
}

#[cfg(test)]
mod tests {
    use super::*;
    use portio_ssh::SshError;

    fn out(text: &str) -> ShellPayload {
        ShellPayload {
            id: 1,
            kind: "output".to_string(),
            text: text.to_string(),
        }
    }

    /// 归属缺失/空白一律算主窗：多窗口之后旧调用方不传 win，这些会话不能变成无主。
    /// 有主的会话才归得上窗口；无主的在关窗时回收不到，连接会挂到进程退出。
    #[test]
    fn owner_defaults_to_main() {
        assert_eq!(owner_label(None), "main");
        assert_eq!(owner_label(Some(String::new())), "main");
        assert_eq!(owner_label(Some("   ".to_string())), "main");
        assert_eq!(owner_label(Some(" w2 ".to_string())), "w2");
        assert_eq!(owner_label(Some("main".to_string())), "main");
    }

    /// 批量改名：目标不撞源就直着改一次，撞了（互换名）必须先预挪再落地。
    /// 这两条是"批量"与"逐个调 rename"的唯一差别，错在这里就表现为文件互相覆盖或消失。
    #[test]
    fn rename_layout_stages_only_when_names_swap() {
        let straight = vec![
            RenamePair {
                from: "/d/a.txt".into(),
                to: "/d/a1.txt".into(),
            },
            RenamePair {
                from: "/d/b.txt".into(),
                to: "/d/b1.txt".into(),
            },
        ];
        let (first, second) = rename_layout(&straight);
        assert!(first.is_empty(), "没有互换就不该多跑一趟");
        assert_eq!(second.len(), 2);
        assert_eq!(second[0].2, "/d/a1.txt");

        let swap = vec![
            RenamePair {
                from: "/d/a".into(),
                to: "/d/b".into(),
            },
            RenamePair {
                from: "/d/b".into(),
                to: "/d/a".into(),
            },
        ];
        let (first, second) = rename_layout(&swap);
        assert_eq!(first.len(), 2, "互换要先挪到临时名");
        assert_eq!(first[0].2, "/d/a.portio-tmp0");
        assert_eq!(second[0].1, "/d/a.portio-tmp0");
        assert_eq!(second[0].2, "/d/b");
        assert_eq!(second[1].2, "/d/a");
    }

    /// 回执只把失败的那几条列出来，其余算成了；`done + failed == 总数` 不许漏项。
    #[test]
    fn collect_reply_counts_partial_success() {
        let pairs = vec![
            RenamePair {
                from: "/d/a".into(),
                to: "/d/x".into(),
            },
            RenamePair {
                from: "/d/b".into(),
                to: "/d/y".into(),
            },
        ];
        let reply = collect_reply(&pairs, vec![None, Some("已存在".to_string())]);
        assert_eq!(reply.done, 1);
        assert_eq!(reply.failed.len(), 1);
        assert_eq!(reply.failed[0].from, "/d/b");
        assert_eq!(reply.failed[0].error, "已存在");
        assert_eq!(reply.done as usize + reply.failed.len(), pairs.len());
    }

    /// 目标已经存在（又不是同批的源）时那条要被挡下：`fs::rename` 在 Windows 上是替换语义，
    /// 少了这一道就是静默覆盖别人的文件。互换名要放行，原地不动也不算冲突。
    #[test]
    fn dest_conflict_blocks_overwrite_but_allows_swap() {
        let pairs = vec![
            RenamePair {
                from: "/d/a".into(),
                to: "/d/taken".into(),
            },
            RenamePair {
                from: "/d/b".into(),
                to: "/d/free".into(),
            },
            RenamePair {
                from: "/d/c".into(),
                to: "/d/d".into(),
            },
            RenamePair {
                from: "/d/d".into(),
                to: "/d/c".into(),
            },
        ];
        let present = ["/d/taken", "/d/c", "/d/d"];
        let errs = dest_conflict(&pairs, |p| present.contains(&p));
        assert!(errs[0].is_some(), "撞上已存的 taken 必须被挡");
        assert_eq!(errs[0].as_deref(), Some("目标已存在，未改动"));
        assert_eq!(errs[1], None, "目标 free 盘上没有，放行");
        assert_eq!(errs[2], None, "互换的第一段放行");
        assert_eq!(errs[3], None, "互换的第二段放行");
    }

    /// 认领前的输出必须原样攒着、按顺序交回；这是「刚连上缺头几行」唯一的一道兜子。
    #[test]
    fn pending_keeps_everything_until_claimed() {
        let mut p = PendingOut::default();
        p.push(out("banner\r\n"));
        p.push(out("$ "));
        assert_eq!(p.buf.len(), 2);
        assert!(!p.attached);
        p.attached = true;
        let list = std::mem::take(&mut p.buf);
        assert_eq!(list[0].text, "banner\r\n");
        assert_eq!(list[1].text, "$ ");
    }

    /// 攒过上限就只留最后这段，并且在开头写明丢了多少——不能让用户以为开头就这么点。
    #[test]
    fn pending_caps_and_says_how_much_was_lost() {
        let mut p = PendingOut::default();
        let chunk = "x".repeat(64 * 1024);
        for _ in 0..6 {
            p.push(out(&chunk));
        }
        assert!(p.bytes <= PENDING_CAP);
        assert!(p.buf.len() < 6);
        assert!(p.buf[0].text.contains("没留住"), "首段要带丢弃说明");
    }

    /// 任务级取消只能拨自己那条：同会话并发的另一条必须原封不动。
    /// 这是「取消取回不连带别的传输」的全部依据，错在这里就要重做大文件。
    #[test]
    fn cancel_job_flips_only_its_own_gate() {
        let stops: Mutex<HashMap<String, Arc<AtomicBool>>> = Mutex::new(HashMap::new());
        for job in ["q-1-a", "q-1-b"] {
            stops
                .lock()
                .unwrap()
                .insert(job.to_string(), Arc::new(AtomicBool::new(false)));
        }
        assert!(flip_stop(&stops, "q-1-a"));
        let guard = stops.lock().unwrap();
        assert!(guard["q-1-a"].load(Ordering::Relaxed), "点的那条得停");
        assert!(!guard["q-1-b"].load(Ordering::Relaxed), "另一条不许被牵连");
        drop(guard);
        // 已经结束的任务没有闸门了：返回 false，且不留下新的死标记
        assert!(!flip_stop(&stops, "q-1-gone"));
        assert_eq!(stops.lock().unwrap().len(), 2, "不许补建条目");
        // 空令牌直接拒绝，不能当成「全部任务」
        assert!(!flip_stop(&stops, "  "));
    }

    /// 主机密钥变更是界面唯一需要"停下来问人"的连接错误，前缀必须原样、可解析。
    #[test]
    fn hostkey_change_reaches_the_ui_with_its_prefix() {
        let text = connect_error_text(SshError::HostKeyMismatch {
            expected: "SHA256:OLD".into(),
            actual: "SHA256:NEW".into(),
        });
        let parts: Vec<&str> = text.split('|').collect();
        assert_eq!(parts.len(), 3, "三段式：{text}");
        assert_eq!(parts[0], "HOSTKEY_CHANGED");
        assert_eq!(parts[1], "SHA256:OLD");
        assert_eq!(parts[2], "SHA256:NEW");
    }

    /// 其它错误不许被当成"密钥变了"，否则界面会让用户去删一条没错的记录。
    #[test]
    fn other_connect_errors_keep_their_own_wording() {
        let auth = connect_error_text(SshError::AuthFailed("userauth failed".into()));
        assert!(auth.starts_with("认证失败"), "{auth}");
        assert!(!auth.contains("HOSTKEY_CHANGED"), "{auth}");

        let timeout = connect_error_text(SshError::ConnectTimeout("h:22".into()));
        assert!(timeout.starts_with("连接超时"), "{timeout}");
    }

    /// 跳板机的密钥变更也要带前缀、也要说清是第几跳，否则界面会把整条链当成目标机变了。
    #[test]
    fn hop_hostkey_change_names_the_hop() {
        let text = connect_error_text(SshError::HopHostKeyMismatch {
            index: 2,
            hop: "bastion:2222".into(),
            expected: "SHA256:OLD".into(),
            actual: "SHA256:NEW".into(),
        });
        // 五段式：别被界面那条两段的 HOSTKEY_CHANGED 正则先吃掉
        assert!(!text.starts_with("HOSTKEY_CHANGED"), "{text}");
        let parts: Vec<&str> = text.split('|').collect();
        assert_eq!(parts.len(), 5, "五段式：{text}");
        assert_eq!(parts[0], "HOPHOSTKEY_CHANGED");
        assert_eq!(parts[1], "2");
        assert_eq!(parts[2], "bastion:2222");
        assert_eq!(parts[3], "SHA256:OLD");
        assert_eq!(parts[4], "SHA256:NEW");

        // 中间那一跳的普通失败：原文照留，界面才判得出口令错了还是端口不通
        let failed = connect_error_text(SshError::HopFailed {
            index: 1,
            hop: "bastion:2222".into(),
            detail: "认证失败：密码被拒绝".into(),
        });
        assert!(!failed.contains('|'), "不许混进密钥变更口径：{failed}");
        assert!(failed.contains("第 1 跳"), "{failed}");
        assert!(failed.contains("bastion:2222"), "{failed}");
        assert!(failed.contains("密码被拒绝"), "{failed}");
    }

    /// 掩码在后端就把行挡掉：面板上看得见的必须等于能操作的那一批。
    #[test]
    fn mask_hides_rows_and_reports_how_many() {
        let mk = |name: &str, is_dir: bool| FileItem {
            path: format!("/x/{name}"),
            name: name.to_string(),
            size: 0,
            modified: 0,
            is_dir,
            perm: "—".to_string(),
        };
        let items = vec![
            mk("a.log", false),
            mk("debug.log", false),
            mk("node_modules", true),
            mk("readme.md", false),
        ];
        let run = |m: Option<&str>| {
            shape_items(
                items.clone(),
                &ListQuery::new(m.map(str::to_string), None, None, None, None, None, None),
            )
            .unwrap()
        };

        let only_log = run(Some("*.log|debug*"));
        assert_eq!(only_log.items.len(), 1, "只该剩 a.log");
        assert_eq!(only_log.items[0].name, "a.log");
        assert_eq!(only_log.hidden, 3);

        let only_exclude = run(Some("|node_modules"));
        assert_eq!(only_exclude.items.len(), 3);
        assert_eq!(only_exclude.hidden, 1);

        let none = run(None);
        assert_eq!(none.items.len(), 4);
        assert_eq!(none.hidden, 0);
        assert_eq!(none.total, 4);
    }

    /// 排序只动组内顺序：目录恒在前，否则按大小排完连进目录的手感都变了。
    #[test]
    fn sort_keeps_dirs_first_and_orders_within_group() {
        let mk = |name: &str, is_dir: bool, size: u64, modified: i64| FileItem {
            path: format!("/x/{name}"),
            name: name.to_string(),
            size,
            modified,
            is_dir,
            perm: "—".to_string(),
        };
        let items = vec![
            mk("b.log", false, 300, 10),
            mk("zd", true, 0, 99),
            mk("a.log", false, 100, 30),
            mk("c.log", false, 200, 20),
            mk("ad", true, 0, 5),
        ];
        let names = |v: MaskedFiles| v.items.into_iter().map(|f| f.name).collect::<Vec<_>>();
        let run = |sort: &str, desc: bool| {
            names(
                shape_items(
                    items.clone(),
                    &ListQuery::new(
                        None,
                        None,
                        None,
                        Some(sort.to_string()),
                        Some(desc),
                        None,
                        None,
                    ),
                )
                .unwrap(),
            )
        };

        assert_eq!(run("name", false), ["ad", "zd", "a.log", "b.log", "c.log"]);
        assert_eq!(run("size", false), ["zd", "ad", "a.log", "c.log", "b.log"]);
        assert_eq!(run("size", true), ["zd", "ad", "b.log", "c.log", "a.log"]);
        assert_eq!(run("time", false), ["ad", "zd", "b.log", "c.log", "a.log"]);
        // 认不出的档退回名称升序，不报错也不乱序
        assert_eq!(run("bogus", false), ["ad", "zd", "a.log", "b.log", "c.log"]);
    }

    /// 搜索两档：子串不分大小写；正则写错要说清是正则错，不许静默当没匹配到。
    #[test]
    fn search_by_substring_and_regex() {
        let mk = |name: &str| FileItem {
            path: format!("/x/{name}"),
            name: name.to_string(),
            size: 0,
            modified: 0,
            is_dir: false,
            perm: "—".to_string(),
        };
        let items = vec![mk("App.log"), mk("app.conf"), mk("readme.md")];
        let q = |pat: &str, mode: Option<&str>| {
            shape_items(
                items.clone(),
                &ListQuery::new(
                    None,
                    Some(pat.to_string()),
                    mode.map(str::to_string),
                    None,
                    None,
                    None,
                    None,
                ),
            )
        };

        let sub = q("APP", None).unwrap();
        assert_eq!(sub.total, 2, "子串搜索不分大小写");

        let re = q(r"\.conf$", Some("regex")).unwrap();
        assert_eq!(re.items.len(), 1);
        assert_eq!(re.items[0].name, "app.conf");

        let bad = q("[unclosed", Some("regex")).unwrap_err();
        assert!(bad.contains("正则写错了"), "{bad}");
    }

    /// 分页：total 是过滤后的全量，offset 越界时给空页而不是报错。
    #[test]
    fn paging_reports_total_and_clamps_offset() {
        let items: Vec<FileItem> = (0..25)
            .map(|i| FileItem {
                path: format!("/x/f{i:02}.log"),
                name: format!("f{i:02}.log"),
                size: i as u64,
                modified: i,
                is_dir: false,
                perm: "—".to_string(),
            })
            .collect();
        let page = |off: usize, lim: Option<usize>| {
            shape_items(
                items.clone(),
                &ListQuery::new(None, None, None, None, None, Some(off), lim),
            )
            .unwrap()
        };

        let first = page(0, Some(10));
        assert_eq!(first.items.len(), 10);
        assert_eq!(first.total, 25);
        assert_eq!(first.offset, 0);

        let third = page(20, Some(10));
        assert_eq!(third.items.len(), 5, "最后一页只给剩下的 5 条");
        assert_eq!(third.offset, 20);

        let past = page(999, Some(10));
        assert!(past.items.is_empty());
        assert_eq!(past.offset, 25, "越界时停在末尾");
        assert_eq!(past.total, 25);

        let all = page(0, None);
        assert_eq!(all.items.len(), 25, "不传 limit 就是全量，老调用口径不变");
    }

    /// 拖出临时名：远端同目录两个 `a.txt` 不该变成 `0-a.txt` 和 `1-a.txt`。
    #[test]
    fn staged_names_keep_original_and_add_collision_index() {
        let mut used = HashSet::new();
        assert_eq!(
            unique_staged_name(staged_base("/var/log/a.txt"), &mut used),
            "a.txt"
        );
        assert_eq!(
            unique_staged_name(staged_base("/opt/a.txt"), &mut used),
            "a (2).txt"
        );
        assert_eq!(
            unique_staged_name(staged_base("/srv/dir/"), &mut used),
            "dir"
        );
        assert_eq!(
            unique_staged_name(staged_base("/srv/DIR"), &mut used),
            "DIR (2)"
        );
    }

    /// 中文名 / 空格 / 特殊字符的目录，读出来后名字必须一字不差，且目录在前。
    #[test]
    fn media_cache_key_is_stable_and_version_sensitive() {
        let a = media_cache_key(7, "/home/u/a.mp4", 1024, 1_700_000_000);
        assert_eq!(a, media_cache_key(7, "/home/u/a.mp4", 1024, 1_700_000_000));
        assert_eq!(a.len(), 12);
        // 远端改过（大小或时间变了）就换键，绝不能放旧缓存；换台站点也不能撞
        assert_ne!(a, media_cache_key(7, "/home/u/a.mp4", 2048, 1_700_000_000));
        assert_ne!(a, media_cache_key(7, "/home/u/a.mp4", 1024, 1_700_000_001));
        assert_ne!(a, media_cache_key(8, "/home/u/a.mp4", 1024, 1_700_000_000));
    }

    #[test]
    fn media_cache_stem_keeps_chinese_and_drops_path_bits() {
        assert_eq!(media_cache_stem("片头 01.mp4"), "片头 01");
        assert_eq!(media_cache_stem("a/b:c*d.mp4"), "b_c_d");
        assert_eq!(media_cache_stem("!!!.mp4"), "___");
    }

    #[test]
    fn local_list_keeps_chinese_and_special_names() {
        let dir = std::env::temp_dir().join("portio_中文测试_单元");
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(dir.join("文档 汇总")).unwrap();
        std::fs::create_dir_all(dir.join("报表#2026")).unwrap();
        std::fs::write(dir.join("配置&参考.yaml"), b"a: 1").unwrap();
        std::fs::write(dir.join("会话记录 中文.txt"), b"hello").unwrap();

        let items = list_local_dir(&dir).unwrap();
        let names: Vec<&str> = items.iter().map(|i| i.name.as_str()).collect();

        // 目录在前、同类按名字（小写）排
        assert_eq!(
            names,
            vec![
                "报表#2026",
                "文档 汇总",
                "会话记录 中文.txt",
                "配置&参考.yaml"
            ]
        );
        // 目录不显示大小、文件显示真实大小
        assert_eq!(items[0].size, 0);
        assert!(!items[2].is_dir && items[2].size == 5);
        // 本地栏没有 POSIX 位，固定占位
        assert!(items.iter().all(|i| i.perm == "—"));
        // 路径里同样是原样的中文
        assert!(items[2].path.ends_with("会话记录 中文.txt"));

        std::fs::remove_dir_all(&dir).unwrap();
    }

    fn sniff(is_dir: bool, size: u64, modified: i64) -> SyncNode {
        SyncNode {
            is_dir,
            size,
            modified,
        }
    }

    /// 单向同步先比再动：只列新增/更新，目标端更新的文件默认进冲突，不静默盖。
    #[test]
    fn sync_plan_separates_new_update_and_conflict() {
        let mut local = BTreeMap::new();
        local.insert("same.conf".into(), sniff(false, 100, 100));
        local.insert("new.conf".into(), sniff(false, 30, 120));
        local.insert("older.conf".into(), sniff(false, 50, 90));
        local.insert("newer.conf".into(), sniff(false, 40, 200));
        local.insert("logs".into(), sniff(true, 0, 100));

        let mut remote = BTreeMap::new();
        remote.insert("same.conf".into(), sniff(false, 100, 100));
        remote.insert("older.conf".into(), sniff(false, 50, 140));
        remote.insert("newer.conf".into(), sniff(false, 40, 150));

        let plan = build_sync_plan("up", "/l", "/r", local.clone(), remote.clone(), false);
        assert_eq!(plan.copy_files, 2, "new.conf + newer.conf 要传");
        assert_eq!(plan.mkdirs, 1, "logs 目录要先建");
        assert_eq!(plan.conflicts, 1, "older.conf 目标端更新，默认跳过");
        assert_eq!(plan.same, 1, "same.conf 两边一致");
        assert_eq!(plan.copy_bytes, 70);
        let st = |rel: &str| {
            plan.entries
                .iter()
                .find(|e| e.rel == rel)
                .map(|e| e.status.as_str())
                .unwrap_or("missing")
        };
        assert_eq!(st("new.conf"), "new");
        assert_eq!(st("newer.conf"), "update");
        assert_eq!(st("older.conf"), "conflict");
        assert_eq!(st("logs"), "mkdir");

        // 勾了覆盖，冲突才进入要传的集合，状态单独标成 overwrite。
        let plan = build_sync_plan("up", "/l", "/r", local.clone(), remote, true);
        assert_eq!(plan.copy_files, 3);
        assert_eq!(plan.conflicts, 0);
        assert_eq!(plan.copy_bytes, 120);
        assert_eq!(
            plan.entries
                .iter()
                .find(|e| e.rel == "older.conf")
                .unwrap()
                .status,
            "overwrite"
        );
    }

    /// 方向反过来，源和目标就对调；远端目录的路径拼接要照顾根目录 `/`。
    #[test]
    fn sync_plan_down_swaps_source_and_remote_join_handles_root() {
        let mut local = BTreeMap::new();
        local.insert("a.txt".into(), sniff(false, 10, 50));
        let mut remote = BTreeMap::new();
        remote.insert("a.txt".into(), sniff(false, 20, 80));
        let plan = build_sync_plan("down", "/l", "/r", local, remote, false);
        assert_eq!(plan.copy_files, 1);
        assert_eq!(plan.copy_bytes, 20);
        assert_eq!(plan.entries[0].status, "update");
        assert_eq!(remote_join("/", "a/b.txt"), "/a/b.txt");
        assert_eq!(remote_join("/srv/app/", "a.txt"), "/srv/app/a.txt");
    }

    /// 双向合并：只在一侧的各自单向补；两侧都有且时间差明显时较新者胜；
    /// 时间窗口内大小对不上先列冲突，勾了「本地优先」才按本地覆盖。
    #[test]
    fn sync_plan_both_merges_newer_and_keeps_ties_visible() {
        let mut local = BTreeMap::new();
        local.insert("same.conf".into(), sniff(false, 100, 100));
        local.insert("local-only.conf".into(), sniff(false, 10, 120));
        local.insert("local-newer.conf".into(), sniff(false, 30, 200));
        local.insert("remote-newer.conf".into(), sniff(false, 40, 100));
        local.insert("tie.conf".into(), sniff(false, 50, 150));
        local.insert("localdir".into(), sniff(true, 0, 100));
        local.insert("clash".into(), sniff(true, 0, 100));
        local.insert("shared-dir".into(), sniff(true, 0, 100));

        let mut remote = BTreeMap::new();
        remote.insert("same.conf".into(), sniff(false, 100, 100));
        remote.insert("remote-only.conf".into(), sniff(false, 20, 130));
        remote.insert("local-newer.conf".into(), sniff(false, 30, 100));
        remote.insert("remote-newer.conf".into(), sniff(false, 40, 200));
        remote.insert("tie.conf".into(), sniff(false, 60, 150));
        remote.insert("remotedir".into(), sniff(true, 0, 130));
        remote.insert("clash".into(), sniff(false, 800, 100));
        remote.insert("shared-dir".into(), sniff(true, 0, 100));

        let plan = build_sync_plan("both", "/l", "/r", local.clone(), remote.clone(), false);
        assert_eq!(plan.direction, "both");
        assert_eq!(plan.copy_files, 4, "两个单边新增 + 两个较新覆盖");
        assert_eq!(plan.copy_bytes, 100, "10+20+30+40");
        assert_eq!(plan.mkdirs, 2, "两个单边目录各建一次");
        assert_eq!(plan.conflicts, 2, "平手且大小不同 + 文件/目录类型冲突");
        assert_eq!(plan.same, 2, "同内容文件 + 两边同目录");
        fn pick<'a>(p: &'a SyncPlan, rel: &str) -> &'a SyncEntry {
            p.entries.iter().find(|e| e.rel == rel).unwrap()
        }
        assert_eq!(pick(&plan, "local-only.conf").action, "up");
        assert_eq!(pick(&plan, "remote-only.conf").action, "down");
        assert_eq!(pick(&plan, "local-newer.conf").action, "up");
        assert_eq!(pick(&plan, "remote-newer.conf").action, "down");
        assert_eq!(pick(&plan, "localdir").action, "up");
        assert_eq!(pick(&plan, "remotedir").action, "down");
        assert_eq!(pick(&plan, "tie.conf").status, "conflict");
        assert_eq!(pick(&plan, "tie.conf").action, "");
        assert_eq!(pick(&plan, "clash").status, "type-conflict");

        let plan = build_sync_plan("both", "/l", "/r", local, remote, true);
        assert_eq!(plan.copy_files, 5);
        assert_eq!(plan.copy_bytes, 150);
        assert_eq!(plan.conflicts, 1, "只剩类型冲突");
        assert_eq!(pick(&plan, "tie.conf").status, "overwrite");
        assert_eq!(pick(&plan, "tie.conf").action, "up");
    }

    fn watch_stamp(is_dir: bool, size: u64, ms: u64) -> WatchStamp {
        WatchStamp {
            is_dir,
            size,
            modified: Some(UNIX_EPOCH + Duration::from_millis(ms)),
        }
    }

    /// 守护基线：只回新增、文件内容变化与新建目录；删除和目录自身 mtime 不产生上传。
    #[test]
    fn watch_changes_only_reports_new_or_modified_files() {
        let mut before = BTreeMap::new();
        before.insert("same.txt".into(), watch_stamp(false, 10, 100));
        before.insert("edit.txt".into(), watch_stamp(false, 10, 100));
        before.insert("gone.txt".into(), watch_stamp(false, 10, 100));
        before.insert("folder".into(), watch_stamp(true, 0, 100));
        before.insert("folder/old.txt".into(), watch_stamp(false, 10, 100));

        let mut after = before.clone();
        after.insert("edit.txt".into(), watch_stamp(false, 20, 200));
        after.remove("gone.txt");
        after.insert("folder".into(), watch_stamp(true, 0, 900));
        after.insert("folder/new.txt".into(), watch_stamp(false, 30, 300));
        after.insert("新目录".into(), watch_stamp(true, 0, 400));
        after.insert("新目录/深文件.txt".into(), watch_stamp(false, 40, 400));

        let changes = watch_changes(&before, &after);
        let rels: Vec<&str> = changes.iter().map(|c| c.rel.as_str()).collect();
        assert_eq!(
            rels,
            vec!["新目录", "edit.txt", "folder/new.txt", "新目录/深文件.txt"],
            "目录先建、文件随后；删除项不回传"
        );
        assert!(!rels.contains(&"same.txt"));
        assert!(!rels.contains(&"gone.txt"));
        assert!(!rels.contains(&"folder"));
    }

    /// 真实文件系统上，扫描能把新增目录与同秒修改都记成不同指纹。
    #[test]
    fn local_watch_scan_sees_new_files_and_directories() {
        let root =
            std::env::temp_dir().join(format!("portio-watch-{}-{}", std::process::id(), now_ms()));
        let _ = std::fs::remove_dir_all(&root);
        std::fs::create_dir_all(root.join("sub")).unwrap();
        std::fs::write(root.join("sub/a.txt"), b"a").unwrap();
        let first = local_watch_scan(&root).unwrap();
        assert!(first["sub"].is_dir);
        assert_eq!(first["sub/a.txt"].size, 1);

        std::fs::write(root.join("sub/a.txt"), b"abc").unwrap();
        std::fs::create_dir_all(root.join("later")).unwrap();
        let second = local_watch_scan(&root).unwrap();
        let changes = watch_changes(&first, &second);
        let rels: Vec<&str> = changes.iter().map(|c| c.rel.as_str()).collect();
        assert!(rels.contains(&"sub/a.txt"), "大小变了要重传");
        assert!(rels.contains(&"later"), "新建目录要建远端目录");
        let _ = std::fs::remove_dir_all(&root);
    }

    /// 公钥行要进远端 shell 的单引号里：换行、单引号、反引号一律不许过。
    #[test]
    fn key_line_whitelist_rejects_shell_metacharacters() {
        assert!(safe_key_line(
            "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIabcdefg portio@ms-7b54"
        ));
        assert!(safe_key_line(
            "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABgQ== me@host"
        ));
        assert!(safe_key_line("ecdsa-sha2-nistp256 AAAAE2VjZHNh me@host"));
        // 注进去的东西
        assert!(!safe_key_line("ssh-ed25519 AAAA'; rm -rf ~; echo '"));
        assert!(!safe_key_line("ssh-ed25519 AAAA\nssh-ed25519 BBBB"));
        assert!(!safe_key_line("ssh-ed25519 $(id) x"));
        assert!(!safe_key_line("ssh-ed25519 `id` x"));
        // 形态不对的
        assert!(!safe_key_line(""));
        assert!(!safe_key_line("AAAAonlyblob"));
        assert!(!safe_key_line("ssh-dss AAAAB3Nza x"));
    }

    #[test]
    fn keygen_reports_paths_that_actually_exist() {
        let dir = std::env::temp_dir().join(format!("portio-keygen-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let view = ssh_keygen(
            "ed25519".into(),
            Some("portio@test".into()),
            Some(dir.display().to_string()),
        )
        .expect("生成密钥");
        assert!(std::path::Path::new(&view.private_path).exists());
        assert!(std::path::Path::new(&view.public_path).exists());
        assert!(view.public_line.contains("portio@test"));
        assert_eq!(view.kind, "ed25519");
        // 界面会拿它显示「已生成」，位数与指纹不能是空的
        assert_eq!(view.bits, 256);
        assert!(view.fingerprint.starts_with("SHA256:"));
        // 不支持的类型要明确报错，而不是生成一把别的
        assert!(ssh_keygen("dsa".into(), None, Some(dir.display().to_string())).is_err());
        let _ = std::fs::remove_dir_all(&dir);
    }

    /// 提问表的两种收尾：答了要能取回、取消了要能被认出来，且都只生效一次。
    #[test]
    fn auth_wait_table_answers_once() {
        let t = AuthWaits::default();
        let (id, rx) = t.open().unwrap();
        assert_eq!(t.pending(), 1);
        assert!(t.answer(id, Some(vec!["654321".into()])));
        assert_eq!(
            rx.blocking_recv().unwrap(),
            Some(vec!["654321".to_string()])
        );
        assert_eq!(t.pending(), 0);
        // 同一条再答一次就没人接了：界面双击「继续」不能把上一次的答案顶掉
        assert!(!t.answer(id, Some(vec!["1".into()])));

        let (id2, rx2) = t.open().unwrap();
        assert!(t.answer(id2, None));
        assert_eq!(rx2.blocking_recv().unwrap(), None);
        assert_eq!(t.pending(), 0);
    }
}
