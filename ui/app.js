// Portio · S1 外壳。所有交互都是真实现；还没做的功能一律给明确提示，不留点了没反应的按钮。
const root = document.documentElement;
const cssVar = (name) => getComputedStyle(root).getPropertyValue(name).trim();
// 终端实例要尽早声明：主题/字号的设置函数在上面就可能被调用，晚声明会踩 TDZ
let term = null;
let fitAddon = null;

// 前端一有异常就把信息写进标题，出问题时不至于对着空白面板瞎猜
window.addEventListener("error", (e) => {
  document.title = "ERR: " + (e.message || e.error);
  const st = document.querySelector('.statusbar .state');
  if (st) st.textContent = 'ERR ' + (e.message || e.error);
});

// ---------- Tauri 桥 ----------
// withGlobalTauri 打开后 window.__TAURI__.core.invoke 可用；纯浏览器预览时降级为 null。
const bridge = window.__TAURI__?.core ?? null;

// §6 内联 SVG 图标片段：16×16 描边、currentColor、1.5 线宽、圆角端（与静态 markup 同一档）
const ICO_CLOSE = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8"/></svg>';
const ICO_CARET = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 6l4 4 4-4"/></svg>';
const ICO_DIR = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2 4.8h4.4l1.2 1.2h6.4v5.8H2z"/></svg>';
const ICO_FILE = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 2h5l3 3v9H4z"/><path d="M9 2v3h3"/></svg>';
const ICO_UP = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 12V4M5 7l3-3 3 3"/></svg>';
const ICO_DOWN = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 4v8M5 9l3 3 3-3"/></svg>';

// 截图 / 核验钩子允许带参数：写成 `#split-demo?theme=light`，先把 `?` 之后的参数摘出来，
// 主 hash 还原成 `#split-demo`。下面各处 demo 与自检判断用的都是 location.hash，
// 带着 `?` 会让 `location.hash === "#split-demo"` 这类精确判断全部失效。
// theme 直接写进 localStorage，后面 applyTheme 读的就是它。
(function () {
  const raw = location.hash;
  if (!raw.includes("?")) return;
  const params = new URLSearchParams(raw.slice(raw.indexOf("?") + 1));
  const t = params.get("theme");
  if (t === "light" || t === "dark" || t === "system") localStorage.setItem("portio.theme", t);
  const sk = params.get("skin");
  if (["hig", "fluent", "m3", "ant"].includes(sk)) localStorage.setItem("portio.skin", sk);
  // 面板 v3 的截图档位（collapsed / sess / files / pinned），只有 #panels-demo 会读
  const st = params.get("state");
  if (st) window.__PANEL_STATE = st;
  // measure 同样会被后面的 replaceState 洗掉，先抄一份
  if (params.get("measure") === "1") window.__PANEL_MEASURE = "1";
  try {
    history.replaceState(null, "", "#" + raw.slice(1, raw.indexOf("?")));
  } catch {}
})();

// ---------- 运行日志 ----------
// 前端异常 / Promise 未处理拒绝都写进本机日志（Rust 侧 diag_log 落盘），只写本机、不出网。
// 没有 Tauri 桥（纯浏览器预览）时直接不记，不要因为记日志再抛一次错。
function diagLog(level, source, message) {
  if (!bridge) return;
  try {
    bridge.invoke("diag_log", { level, source, message: String(message).slice(0, 4000) }).catch(() => {});
  } catch {}
}
window.addEventListener("error", (e) =>
  diagLog("error", "ui", `${e.message || e.error} @ ${e.filename || "?"}:${e.lineno || 0}:${e.colno || 0}`)
);
window.addEventListener("unhandledrejection", (e) => {
  const r = e.reason;
  diagLog("error", "ui-promise", (r && (r.stack || r.message)) || String(r));
});

// 把 Rust 侧的原始错误翻成人话：说清"发生了什么 + 下一步怎么做"。
// 匹配不上的一律保留原文，宁可粗糙也不隐藏细节。
// 回包大小写不定：系统与协议栈常写 "Permission denied"、"No such file or directory"，
// 所以比对一律用全小写的副本，展示仍用原文——这条以前只按小写比，首字母大写的全掉进兜底。
function explainError(cmd, err) {
  const raw = String(err ?? "");
  const low = raw.toLowerCase();
  const rules = [
    [/administratively prohibited|allowtcpforwarding|tcpip_forward|remote forwarding/, "服务器不允许转发", "sshd 的 AllowTcpForwarding 可能被关掉了；让管理员开启后再试"],
    [/address already in use|端口.*占用|os error 10048/, "监听端口已被占用", "换一个本地端口，或先找出占用它的进程"],
    [/authentication|auth failed|userauth|密码|私钥/, "认证被拒绝", "用户名、密码或私钥不对；确认登录方式与凭据后重试"],
    [/econnrefused|connection refused|actively refused/, "连接被拒绝", "端口没开或被防火墙拦了；先用 telnet 探一下 22 端口"],
    [/timed out|timeout|超时/, "连接超时", "网络不可达或服务端限流；检查网络与允许列表"],
    [/no space left|磁盘满/, "远端磁盘已满", "清理远端目录或换目标路径"],
    [/permission denied|permission|权限/, "权限不足", "该账号对目标路径没有权限；换目录或用有权限的账号"],
    [/no such file|not found|不存在/, "路径不存在", "目录可能被删或改名；刷新列表确认"],
    [/host key|hostkey/, "主机指纹变化", "可能被中间人替换；确认指纹后再决定是否继续"],
  ];
  for (const [re, title, hint] of rules) {
    if (re.test(low)) return `${title}：${hint}`;
  }
  return `${cmd} 失败：${raw}`;
}

// 后端调用一律从这个口子过：出错先翻成人话再弹 toast，调用方只看返回 null。
// fakeInvoke 是自检用的替身——无头页里没有真后端，"后端抛错"这一路不塞替身就永远跑不到。
let fakeInvoke = null;
function hasBackend() {
  return !!(fakeInvoke || bridge);
}
async function call(cmd, args) {
  const inv = fakeInvoke ?? (bridge ? bridge.invoke.bind(bridge) : null);
  if (!inv) return null;
  try {
    return await inv(cmd, args);
  } catch (err) {
    toast(explainError(cmd, err));
    return null;
  }
}
// 带结果版：成功给值，失败把原始错误交回来，由调用方自己决定弹不弹、弹什么。
async function invokeResult(cmd, args) {
  const inv = fakeInvoke ?? (bridge ? bridge.invoke.bind(bridge) : null);
  if (!inv) return { ok: false, err: null };
  try {
    return { ok: true, val: await inv(cmd, args) };
  } catch (err) {
    return { ok: false, err };
  }
}

// 静默版：失败不弹 toast，由调用方自己决定说什么。救急那条用的就是它——
// 「另存没成」和「清单读坏了」是两件事，各说一句比叠两条更清楚。
async function tryInvoke(cmd, args) {
  const inv = fakeInvoke ?? (bridge ? bridge.invoke.bind(bridge) : null);
  if (!inv) return null;
  try {
    return await inv(cmd, args);
  } catch (err) {
    diagLog("error", cmd, String(err));
    return null;
  }
}

// ---------- 右键菜单 ----------
const ctxMenu = document.getElementById("ctx-menu");
let ctxReturnFocus = null;
function hideCtx(restoreFocus = true) {
  ctxMenu.classList.remove("open");
  ctxMenu.innerHTML = "";
  const el = ctxReturnFocus;
  ctxReturnFocus = null;
  if (restoreFocus && el && el.isConnected && !ctxMenu.contains(el)) {
    try { el.focus({ preventScroll: true }); } catch (_) {}
  }
}
// items: [{label, hint, run, disabled} | {sep:true}]
function showCtx(x, y, items) {
  const prior = document.activeElement;
  if (prior instanceof HTMLElement && prior !== document.body && !ctxMenu.contains(prior)) {
    ctxReturnFocus = prior;
  }
  ctxMenu.innerHTML = "";
  for (const it of items) {
    if (it.head) {
      const h = document.createElement("div");
      h.className = "ctx-head";
      h.textContent = it.head;
      ctxMenu.appendChild(h);
      continue;
    }
    if (it.sep) {
      const s = document.createElement("div");
      s.className = "ctx-sep";
      ctxMenu.appendChild(s);
      continue;
    }
    const row = document.createElement("div");
    row.className = "ctx-item" + (it.disabled ? " dis" : "") + (it.danger ? " danger" : "");
    row.setAttribute("role", "menuitem");
    row.tabIndex = -1;
    if (it.title) row.title = it.title;
    if (it.icon) {
      const ico = document.createElement("span");
      ico.className = "ico";
      ico.innerHTML = it.icon;
      row.appendChild(ico);
    }
    const label = document.createElement("span");
    label.textContent = it.label;
    row.appendChild(label);
    if (it.hint) {
      const hint = document.createElement("span");
      hint.className = "hint";
      hint.textContent = it.hint;
      row.appendChild(hint);
    }
    if (!it.disabled) {
      row.addEventListener("click", () => {
        hideCtx();
        try {
          it.run();
        } catch (err) {
          toast(`操作失败：${explainError("unknown", String(err))}`);
        }
      });
    }
    ctxMenu.appendChild(row);
  }
  ctxMenu.classList.add("open");
  // 先摆出来再量尺寸，超出视口就往里收，避免菜单被窗口边缘切掉
  const box = ctxMenu.getBoundingClientRect();
  ctxMenu.style.left = `${Math.max(6, Math.min(x, window.innerWidth - box.width - 8))}px`;
  ctxMenu.style.top = `${Math.max(6, Math.min(y, window.innerHeight - box.height - 8))}px`;
  // 菜单要能只用键盘走：打开即落到第一项，上下键换项，Enter / Space 执行。
  requestAnimationFrame(() => {
    const first = ctxMenu.querySelector(".ctx-item:not(.dis)");
    if (first && ctxMenu.classList.contains("open")) first.focus({ preventScroll: true });
  });
}
ctxMenu.addEventListener("keydown", (e) => {
  const items = [...ctxMenu.querySelectorAll(".ctx-item:not(.dis)")];
  if (!items.length) return;
  const at = items.indexOf(document.activeElement);
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    const step = e.key === "ArrowDown" ? 1 : -1;
    items[(at + step + items.length) % items.length].focus();
  } else if (e.key === "Home" || e.key === "End") {
    e.preventDefault();
    (e.key === "Home" ? items[0] : items[items.length - 1]).focus();
  } else if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    if (at >= 0) items[at].click();
  } else if (e.key === "Escape" || e.key === "Tab") {
    e.preventDefault();
    e.stopPropagation();
    hideCtx();
  }
});
document.addEventListener("mousedown", (e) => {
  if (!ctxMenu.contains(e.target)) hideCtx();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") hideCtx();
});
window.addEventListener("blur", () => hideCtx(false));

// ---------- 提示条 ----------
const toastBox = document.getElementById("toast");
function toast(text, kind) {
  // 同类提示只留最新一条：连续切外观时别在右下叠成一摞；同一句话也不重复堆。
  for (const old of [...toastBox.children]) {
    if ((kind && old.dataset.kind === kind) || old.textContent === text) old.remove();
  }
  const el = document.createElement("div");
  el.textContent = text;
  if (kind) el.dataset.kind = kind;
  toastBox.appendChild(el);
  setTimeout(() => el.remove(), 2600);
}

// ---------- 更新检查与下载安装（多镜像 + GitHub digest 校验） ----------
const UPDATE_HOME_URL = "https://github.com/yunyu697/portio";
const UPDATE_API = "https://api.github.com/repos/yunyu697/portio";
// api.github.com 对匿名请求按出口 IP 限流，CI/办公室出口很容易吃 403；直连可用时先直连，
// 403/429 或 5xx 再走同一份 JSON 的 gh-proxy 转发，不让「查不到」冒充「已是最新」。
const UPDATE_API_BASES = [UPDATE_API, `https://gh-proxy.com/${UPDATE_API}`];
const UPDATE_CHANNEL_KEY = "portio.update.channel";
const UPDATE_FREQ_KEY = "portio.update.frequency";
const UPDATE_SKIP_KEY = "portio.update.skipVersion";
const UPDATE_MUTED_KEY = "portio.update.muted";
const UPDATE_LAST_ATTEMPT_KEY = "portio.update.lastAttempt";

// 镜像按「国内优先、直连兜底」排。URL 一律由最新 Release 的资产地址派生，
// 不在前端硬编码任何版本；下载后后端再比对 GitHub 的 sha256 与 size。
const UPDATE_MIRRORS = [
  { name: "gh-proxy.com", prefix: "https://gh-proxy.com/" },
  { name: "ghproxy.net", prefix: "https://ghproxy.net/" },
  { name: "ghfast.top", prefix: "https://ghfast.top/" },
  { name: "GitHub 直连", prefix: "" },
];

const UPDATE_FREQS = [
  { v: "startup", label: "每次启动", ms: null },
  { v: "daily", label: "每天", ms: 24 * 60 * 60 * 1000 },
  { v: "weekly", label: "每周", ms: 7 * 24 * 60 * 60 * 1000 },
  { v: "monthly", label: "每月", ms: 30 * 24 * 60 * 60 * 1000 },
  { v: "never", label: "关闭", ms: null },
];

let updateChecking = false;
// 设置页要把「这条通道到底通没通」说清楚：当前版本、公开最新、上次检查时间、失败原因。
// 只放内存，不落盘：它是诊断态，不是用户偏好。
const updateInfo = {
  state: "idle", // idle | checking | ok | newer | older | unknown | error
  current: "",
  channel: "",
  latest: "",
  checkedAt: null,
  error: "",
  // 「这一轮已经让用户处理过了」：跳过 / 永不提示 / 已进下载，都把提醒收起来；
  // 下一次检查（手动或自动）会重新摊开结果。它只管提示，不改 state，状态行照旧说清事实。
  dismissed: false,
  release: null,
  asset: null,
  download: {
    active: false,
    mode: "",
    phase: "",
    received: 0,
    total: 0,
    source: "",
    startedAt: 0,
    path: "",
    error: "",
  },
};

function currentVersionText() {
  return document.querySelector(".titlebar .brand .ver")?.textContent.trim() || "";
}

function defaultUpdateChannel(versionText) {
  return /-RC/i.test(versionText) ? "preview" : "stable";
}

const UPDATE_CHANNELS = [
  { v: "stable", label: "稳定版" },
  { v: "preview", label: "预览版" },
];

function updateClockText(ts) {
  if (!ts) return "";
  const d = new Date(ts);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

function readUpdatePrefs() {
  let freq = localStorage.getItem(UPDATE_FREQ_KEY);
  if (!UPDATE_FREQS.some((f) => f.v === freq)) freq = "startup";
  let channel = localStorage.getItem(UPDATE_CHANNEL_KEY);
  if (!UPDATE_CHANNELS.some((c) => c.v === channel)) {
    channel = defaultUpdateChannel(currentVersionText());
  }
  return {
    freq,
    channel,
    skip: localStorage.getItem(UPDATE_SKIP_KEY) || "",
    muted: localStorage.getItem(UPDATE_MUTED_KEY) === "1",
  };
}

function updateFrequency() {
  return UPDATE_FREQS.find((f) => f.v === readUpdatePrefs().freq) || UPDATE_FREQS[0];
}

function paintUpdateRecovery() {
  const box = document.getElementById("update-recovery");
  const note = document.getElementById("update-recovery-note");
  if (!box || !note) return;
  const prefs = readUpdatePrefs();
  const parts = [];
  if (prefs.muted) parts.push("已设永不提示");
  if (prefs.skip) parts.push(`已跳过 ${prefs.skip}`);
  box.hidden = !parts.length;
  note.textContent = parts.join(" · ");
}

function paintUpdateStatus() {
  const verEl = document.getElementById("update-ver");
  const statusEl = document.getElementById("update-status");
  if (!verEl || !statusEl) return;
  if (!updateInfo.current) updateInfo.current = currentVersionText();
  const prefs = readUpdatePrefs();
  updateInfo.channel = prefs.channel;
  verEl.textContent = updateInfo.current || "—";
  paintUpdateRecovery();
  markSeg("seg-update-channel", prefs.channel);
  markSeg("seg-update-freq", prefs.freq);
  const channelText = prefs.channel === "stable" ? "稳定版" : "预览版";
  if (!updateInfo.current) {
    statusEl.textContent = "版本串读不到，更新检查不会启动";
    return;
  }
  if (updateInfo.state === "checking") {
    statusEl.textContent = `正在查询 GitHub Release（${channelText}）…`;
    return;
  }
  if (updateInfo.state === "idle") {
    const freq = updateFrequency();
    statusEl.textContent = freq.v === "never"
      ? `自动检查已关闭 · ${channelText}渠道`
      : `尚未检查 · ${channelText}渠道 · ${freq.label}`;
    return;
  }
  if (updateInfo.state === "error") {
    statusEl.textContent = `检查失败（${channelText}）：${updateInfo.error}${updateInfo.checkedAt ? ` · ${updateClockText(updateInfo.checkedAt)}` : ""}`;
    return;
  }
  const at = updateInfo.checkedAt ? ` · ${updateClockText(updateInfo.checkedAt)}` : "";
  if (updateInfo.state === "newer") {
    if (prefs.muted) statusEl.textContent = `公开最新 ${updateInfo.latest}，比本机新 · 已设永不提示${at}`;
    else if (prefs.skip === updateInfo.latest) statusEl.textContent = `公开最新 ${updateInfo.latest}，比本机新 · 已跳过此版本${at}`;
    else statusEl.textContent = `公开最新 ${updateInfo.latest}，比本机新 · 可更新 · ${channelText}${at}`;
  } else if (updateInfo.state === "ok") {
    statusEl.textContent = `公开最新 ${updateInfo.latest}，已是最新 · ${channelText}${at}`;
  } else if (updateInfo.state === "older") {
    statusEl.textContent = `公开最新 ${updateInfo.latest}，比本机旧；本机 ${updateInfo.current} 不在${channelText}渠道${at}`;
  } else {
    statusEl.textContent = `公开最新标签无法识别：${updateInfo.latest || "—"}${at}`;
  }
  paintUpdateInline();
}

// 设置面板是浮层：检查是在它里面发起的，结果与动作就得留在它里面。
// 主页那条浮条只负责「不是在这里发起」的通知（启动检查 / 后台检查），设置开着时不再压在主界面。
function settingsOpen() {
  return !!document.getElementById("settings-modal")?.classList.contains("open");
}

function updateHasAsset(rel = updateInfo.release) {
  const asset = updateInfo.asset || (rel ? updateAssetOf(rel) : null);
  return !!(asset && updateDigest(asset) && asset.browser_download_url);
}

function paintUpdateInline() {
  const newer = updateInfo.state === "newer" && !updateInfo.dismissed;
  const canInstall = updateHasAsset();
  const busy = !!updateInfo.download.active;
  // 同一排按钮原位换装，不另起一行：有新版就把「立即更新 / 仅下载 / 跳过此版本」摆在最前，
  // 「打开主页」让位（这会儿用户要的是更新，不是去网页），「检查更新」留着当重查。
  const show = (id, on) => {
    const b = document.getElementById(id);
    if (b) b.hidden = !on;
  };
  show("btn-upd-install", newer);
  show("btn-upd-download", newer);
  show("btn-upd-skip", newer);
  show("btn-update-open", !newer);
  if (!newer) return;
  for (const id of ["btn-upd-install", "btn-upd-download"]) {
    const b = document.getElementById(id);
    if (b) b.disabled = !canInstall || busy;
  }
  const skip = document.getElementById("btn-upd-skip");
  if (skip) skip.disabled = busy;
}

// 关掉设置后，若这版还没被处理（没跳过、没设永不提示、没在下载），浮条接着把话说完；
// 处理过的就不再打扰，免得关一次面板又弹一次。
function syncUpdateBanner() {
  const banner = document.getElementById("update-banner");
  if (!banner) return;
  const rel = updateInfo.release;
  const prefs = readUpdatePrefs();
  const open = settingsOpen() || !!updateInfo.download.active;
  const worth = !!rel && updateInfo.state === "newer" && !updateInfo.dismissed && !prefs.muted && prefs.skip !== rel.tag_name;
  banner.hidden = open || !worth;
}

function updateErrorText(err) {
  const raw = String((err && err.message) || err || "");
  if (/稳定通道暂无正式版/.test(raw)) return "稳定通道暂无正式版";
  if (/预览通道没有可识别版本/.test(raw)) return "预览通道没有可识别版本";
  if (/HTTP 403/.test(raw)) return "GitHub API 限流或拒绝访问（HTTP 403）";
  if (/HTTP 404/.test(raw)) return "Release 接口不存在（HTTP 404）";
  if (/HTTP 5\d\d/.test(raw)) return `GitHub 服务异常（${raw}）`;
  if (/abort/i.test(raw)) return "查询超时";
  if (/Failed to fetch|NetworkError|Load failed/i.test(raw)) return "网络不可达或 DNS 解析失败";
  return raw || "未知错误";
}

// 版本号解析：1.1.1-RC2 → { major, minor, patch, rc: 2 }；正式版 rc 为 null。
function parseVer(v) {
  const m = String(v ?? "").trim().replace(/^v/i, "")
    .match(/^(\d+)\.(\d+)\.(\d+)(?:-RC(\d+))?$/i);
  if (!m) return null;
  return { major: +m[1], minor: +m[2], patch: +m[3], rc: m[4] ? +m[4] : null };
}

// 比大小：正式版高于同基数 RC；RC 比编号。a>b 返回 1，相等 0，a<b 返回 -1。
function cmpVer(a, b) {
  for (const k of ["major", "minor", "patch"]) {
    if (a[k] !== b[k]) return a[k] < b[k] ? -1 : 1;
  }
  const aStable = a.rc === null;
  const bStable = b.rc === null;
  if (aStable !== bStable) return aStable ? 1 : -1;
  if (a.rc !== null) return a.rc < b.rc ? -1 : a.rc > b.rc ? 1 : 0;
  return 0;
}

function updatePlatform() {
  const ua = navigator.userAgent || "";
  const pf = navigator.platform || "";
  if (/Win/i.test(pf) || /Windows/i.test(ua)) return "windows";
  if (/Mac/i.test(pf) || /Macintosh/i.test(ua)) return "macos";
  return "linux";
}

// 只认当前平台对应的安装包；Linux 优先 AppImage，macOS 优先 universal。
function updateAssetOf(rel) {
  const assets = Array.isArray(rel?.assets) ? rel.assets : [];
  const platform = updatePlatform();
  const rank = (name) => {
    const n = String(name || "").toLowerCase();
    if (platform === "windows") {
      if (/x64-setup\.exe$/.test(n)) return 0;
      if (/setup\.exe$/.test(n)) return 1;
    } else if (platform === "macos") {
      if (/universal\.dmg$/.test(n)) return 0;
      if (/\.dmg$/.test(n)) return 1;
    } else {
      if (/\.appimage$/.test(n)) return 0;
      if (/\.deb$/.test(n)) return 1;
    }
    return 99;
  };
  const picked = assets
    .map((a) => ({ a, r: rank(a?.name) }))
    .filter((x) => x.r < 99)
    .sort((x, y) => x.r - y.r)[0];
  return picked ? picked.a : null;
}

function updateDigest(asset) {
  const m = String(asset?.digest || "").match(/^sha256:([a-f0-9]{64})$/i);
  return m ? `sha256:${m[1].toLowerCase()}` : "";
}

function updateMirrorUrls(assetUrl) {
  const base = String(assetUrl || "");
  if (!/^https:\/\/github\.com\//i.test(base)) return [];
  return UPDATE_MIRRORS.map((m) => ({ ...m, url: m.prefix + base }));
}

function pickLatestRelease(list, channel) {
  const parsed = [];
  for (const rel of list) {
    if (!rel || rel.draft) continue;
    if (channel === "stable" && rel.prerelease) continue;
    const v = parseVer(rel.tag_name);
    if (v) parsed.push({ rel, v });
  }
  parsed.sort((x, y) => cmpVer(x.v, y.v));
  return parsed.length ? parsed[parsed.length - 1].rel : null;
}

async function fetchReleaseJson(path, signal) {
  const headers = { Accept: "application/vnd.github+json", "User-Agent": "Portio" };
  let last = null;
  for (const base of UPDATE_API_BASES) {
    try {
      const res = await fetch(`${base}${path}`, { headers, signal, cache: "no-store" });
      if (res.ok) return res.json();
      const err = new Error(`HTTP ${res.status}`);
      err.status = res.status;
      // 404 是「没有这个 Release」，不是链路问题；换代理也变不出来，直接交回调用方。
      const retry = res.status === 403 || res.status === 429 || res.status >= 500;
      if (!retry) throw err;
      last = err;
    } catch (err) {
      if (err && err.name === "AbortError") throw err;
      last = err;
      // HTTP 4xx（除 403/429）已经由上面的 throw 抛出，这里只有网络错误或可重试状态。
      if (err && err.status && !(err.status === 403 || err.status === 429 || err.status >= 500)) throw err;
    }
  }
  throw last || new Error("Release 查询失败");
}

async function fetchLatestRelease(channel) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 16000);
  const fetchList = async () => {
    const body = await fetchReleaseJson("/releases?per_page=20", ctrl.signal);
    return Array.isArray(body) ? body : [];
  };
  try {
    if (channel === "stable") {
      try {
        return await fetchReleaseJson("/releases/latest", ctrl.signal);
      } catch (err) {
        // 纯预发布仓库没有正式 latest 时会 404；回退到列表只挑正式版，不能把 RC 当稳定版。
        if (!err || err.status !== 404) throw err;
      }
      const rel = pickLatestRelease(await fetchList(), "stable");
      if (!rel) throw new Error("稳定通道暂无正式版");
      return rel;
    }
    // 预览通道：正式版与 RC 都看，按版本号取最高；草稿不算。
    const rel = pickLatestRelease(await fetchList(), "preview");
    if (!rel) throw new Error("预览通道没有可识别版本");
    return rel;
  } finally {
    clearTimeout(timer);
  }
}

let updateRel = null;
function showUpdateBanner(rel) {
  updateRel = rel;
  updateInfo.release = rel;
  updateInfo.asset = updateAssetOf(rel);
  const banner = document.getElementById("update-banner");
  const text = document.getElementById("update-text");
  const v = rel.tag_name || "";
  const asset = updateInfo.asset;
  const digest = updateDigest(asset);
  const canInstall = !!(asset && digest && asset.browser_download_url);
  text.textContent = `发现新版本 ${v}${rel.prerelease ? "（预览版）" : ""}${canInstall ? "" : " · 当前平台暂无安装包"}`;
  document.getElementById("update-upgrade").disabled = !canInstall;
  document.getElementById("update-download").disabled = !canInstall;
  updateInfo.dismissed = false;
  // 设置开着的时候不出浮条：那条路的结果与动作在设置页里就地给（见 paintUpdateInline）。
  banner.hidden = settingsOpen();
  paintUpdateInline();
}
function hideUpdateBanner() {
  document.getElementById("update-banner").hidden = true;
  updateRel = null;
  updateInfo.dismissed = true;
  paintUpdateInline();
}

async function checkUpdate({ manual = false } = {}) {
  if (!hasBackend()) {
    if (manual) toast("浏览器预览没有后端，不检查更新");
    return;
  }
  if (updateChecking) return;
  const curText = currentVersionText();
  const cur = parseVer(curText);
  if (!cur) {
    updateInfo.state = "error";
    updateInfo.current = curText;
    updateInfo.error = `版本串无法解析：${curText || "空"}`;
    paintUpdateStatus();
    if (manual) toast("当前版本号无法解析，更新检查未启动");
    return;
  }
  // 渠道是用户偏好：稳定版只收正式 Release，预览版可提前看到 RC；切换后立即重查。
  const channel = readUpdatePrefs().channel;
  updateInfo.current = curText;
  updateInfo.channel = channel;
  updateInfo.state = "checking";
  updateInfo.dismissed = false;
  updateChecking = true;
  localStorage.setItem(UPDATE_LAST_ATTEMPT_KEY, String(Date.now()));
  const btn = document.getElementById("btn-update-check");
  if (btn) btn.disabled = true;
  paintUpdateStatus();
  try {
    const rel = await fetchLatestRelease(channel);
    if (!rel || !rel.tag_name) throw new Error("当前渠道没有可识别的 Release");
    const remote = parseVer(rel.tag_name);
    updateInfo.release = rel;
    updateInfo.asset = updateAssetOf(rel);
    updateInfo.latest = rel.tag_name;
    updateInfo.checkedAt = Date.now();
    if (!remote) {
      updateInfo.state = "unknown";
      if (manual) toast(`最新 Release 版本号无法识别：${rel.tag_name}`);
      return;
    }
    const order = cmpVer(remote, cur);
    if (order > 0) {
      updateInfo.state = "newer";
      const prefs = readUpdatePrefs();
      // 自动检查尊重「跳过此版本 / 永不提示」；手动检查永远把结果摊开。
      if (!manual && (prefs.muted || prefs.skip === rel.tag_name)) {
        hideUpdateBanner();
      } else {
        showUpdateBanner(rel);
        if (manual) toast(`发现新版本 ${rel.tag_name}`);
      }
      if (manual && !updateDigest(updateInfo.asset)) toast("该版本没有当前平台可校验的安装包");
    } else if (order === 0) {
      updateInfo.state = "ok";
      hideUpdateBanner();
      if (manual) toast(`已是最新版本（${rel.tag_name}）`);
    } else {
      updateInfo.state = "older";
      hideUpdateBanner();
      if (manual) toast(`本机 ${curText} 比公开最新 ${rel.tag_name} 新，没有可更新版本`);
    }
  } catch (err) {
    const reason = updateErrorText(err);
    updateInfo.state = "error";
    updateInfo.error = reason;
    updateInfo.checkedAt = Date.now();
    hideUpdateBanner();
    diagLog("warn", "update", `检查更新失败：${reason}（${(err && err.message) || err}）`);
    if (manual) toast(`检查更新失败：${reason}`);
  } finally {
    updateChecking = false;
    if (btn) btn.disabled = false;
    paintUpdateStatus();
  }
}

function updateByteText(n) {
  const v = Number(n) || 0;
  if (v >= 1024 * 1024 * 1024) return `${(v / 1024 / 1024 / 1024).toFixed(2)} GB`;
  if (v >= 1024 * 1024) return `${(v / 1024 / 1024).toFixed(1)} MB`;
  if (v >= 1024) return `${(v / 1024).toFixed(0)} KB`;
  return `${v} B`;
}

function makeUpdateChannel(handler) {
  if (window.__TAURI__?.core?.Channel) {
    const ch = new window.__TAURI__.core.Channel();
    ch.onmessage = handler;
    return ch;
  }
  return {
    __fake: true,
    onmessage: null,
    emit(ev) {
      handler(ev);
    },
  };
}

function updateInvoke(cmd, args) {
  const inv = fakeInvoke ?? (bridge ? bridge.invoke.bind(bridge) : null);
  if (!inv) return Promise.reject(new Error("没有可用的后端"));
  return inv(cmd, args);
}

function updateModalEls() {
  return {
    modal: document.getElementById("update-modal"),
    kicker: document.getElementById("upd-kicker"),
    title: document.getElementById("upd-title"),
    note: document.getElementById("upd-note"),
    bar: document.getElementById("upd-bar"),
    barBox: document.getElementById("upd-bar-box"),
    pct: document.getElementById("upd-pct"),
    detail: document.getElementById("upd-detail"),
    done: document.getElementById("upd-done"),
    retry: document.getElementById("upd-retry"),
    close: document.getElementById("upd-close"),
  };
}

function setUpdPhase(phase, title, note) {
  const els = updateModalEls();
  if (!els.modal) return;
  updateInfo.download.phase = phase;
  els.kicker.textContent = phase === "error" ? "更新失败" : "软件更新";
  els.title.textContent = title || "";
  els.note.textContent = note || "";
  els.done.hidden = phase !== "done";
  els.retry.hidden = phase !== "error";
  els.close.disabled = phase === "downloading" || phase === "verifying" || phase === "installing";
}
function setUpdateProgress(received, total) {
  const els = updateModalEls();
  updateInfo.download.received = received;
  updateInfo.download.total = total || 0;
  const pct = total ? Math.max(0, Math.min(100, (received / total) * 100)) : 0;
  if (els.bar) els.bar.style.setProperty("--p", String(pct / 100));
  if (els.pct) els.pct.textContent = `${pct.toFixed(0)}%`;
  if (els.detail) {
    const speed = updateInfo.download.startedAt
      ? received / Math.max(0.5, (Date.now() - updateInfo.download.startedAt) / 1000)
      : 0;
    els.detail.textContent = `${updateByteText(received)} / ${updateByteText(total)} · ${updateByteText(speed)}/s${updateInfo.download.source ? ` · ${updateInfo.download.source}` : ""}`;
  }
}
function openUpdateModal() {
  const els = updateModalEls();
  if (!els.modal) return;
  els.modal.classList.add("open");
  document.getElementById("update-banner").hidden = true;
  updateInfo.download.active = true;
  updateInfo.download.startedAt = Date.now();
  updateInfo.download.received = 0;
  updateInfo.download.total = 0;
  updateInfo.download.source = "";
  updateInfo.download.path = "";
  updateInfo.download.error = "";
  if (els.bar) els.bar.style.setProperty("--p", "0");
  if (els.pct) els.pct.textContent = "0%";
  els.done.hidden = true;
  els.retry.hidden = true;
  els.close.disabled = true;
  requestAnimationFrame(() => {
    const first = els.modal.querySelector("button:not([disabled])");
    if (first) first.focus();
  });
}
function closeUpdateModal() {
  const els = updateModalEls();
  if (!els.modal) return;
  if (updateInfo.download.active) {
    toast("下载还在进行，完成后再关闭");
    return;
  }
  els.modal.classList.remove("open");
  const rel = updateInfo.release;
  const tag = rel && rel.tag_name;
  if (tag && localStorage.getItem(UPDATE_SKIP_KEY) !== tag && localStorage.getItem(UPDATE_MUTED_KEY) !== "1") {
    showUpdateBanner(rel);
  }
}
document.getElementById("update-modal").addEventListener("keydown", (e) => {  if (e.key !== "Escape" || !updateModalEls().modal.classList.contains("open")) return;
  e.preventDefault();
  closeUpdateModal();
});

async function installDownloaded(mode) {
  const els = updateModalEls();
  setUpdPhase("installing", "正在打开安装程序", mode === "auto" ? "安装完成后 Portio 会自动重启。" : "请在安装界面里完成安装；Portio 即将退出。");
  try {
    await updateInvoke("update_install", { mode });
  } catch (err) {
    updateInfo.download.active = false;
    updateInfo.download.error = String(err || "安装程序启动失败");
    setUpdPhase("error", "安装程序没有启动", updateInfo.download.error);
  }
}

async function startUpdate(mode) {
  const els = updateModalEls();
  if (updateInfo.download.active) return;
  if (!hasBackend()) {
    toast("浏览器预览没有后端，不能下载更新");
    return;
  }
  const rel = updateInfo.release || updateRel;
  const asset = updateInfo.asset || updateAssetOf(rel);
  const digest = updateDigest(asset);
  if (!rel || !asset || !digest) {
    toast("这个版本没有当前平台可校验的安装包，请到项目主页查看");
    return;
  }
  const urls = updateMirrorUrls(asset.browser_download_url);
  if (!urls.length) {
    toast("更新包地址不是 GitHub Release 资产，已拒绝下载");
    return;
  }
  updateInfo.download.mode = mode;
  openUpdateModal();
  setUpdPhase("downloading", `正在下载 ${rel.tag_name}`, "准备选择下载通道…");
  const channel = makeUpdateChannel((ev) => {
    if (!ev || !ev.kind) return;
    if (ev.kind === "source") {
      updateInfo.download.source = ev.name || "";
      updateInfo.download.startedAt = Date.now();
      const note = `正在通过 ${ev.name} 下载（${ev.index + 1}/${ev.total} 个通道）`;
      setUpdPhase("downloading", `正在下载 ${rel.tag_name}`, note);
    } else if (ev.kind === "progress") {
      if (updateInfo.download.phase !== "downloading") setUpdPhase("downloading", `正在下载 ${rel.tag_name}`, "");
      setUpdateProgress(Number(ev.received) || 0, Number(ev.total) || 0);
    } else if (ev.kind === "verifying") {
      setUpdPhase("verifying", "正在校验安装包", "比对 GitHub Release 的 SHA256 与文件大小…");
      if (els.bar) els.bar.style.setProperty("--p", "1");
      if (els.pct) els.pct.textContent = "100%";
      if (els.detail) els.detail.textContent = "SHA256 校验中";
    } else if (ev.kind === "done") {
      updateInfo.download.path = ev.path || "";
      updateInfo.download.active = false;
      if (mode === "auto") {
        installDownloaded("auto");
      } else {
        setUpdPhase("done", "下载完成", `${updateByteText(ev.size)} · SHA256 已匹配 GitHub Release`);
        if (els.detail) els.detail.textContent = "安装包已保存到系统下载目录";
      }
    }
  });
  try {
    await updateInvoke("update_download", {
      req: {
        urls: urls.map((m) => m.url),
        sha256: digest,
        size: Number(asset.size) || 0,
        fileName: asset.name,
      },
      onEvent: channel,
    });
  } catch (err) {
    updateInfo.download.active = false;
    updateInfo.download.error = String(err || "下载失败");
    setUpdPhase("error", "下载失败", updateInfo.download.error);
    diagLog("warn", "update", `更新包下载失败：${updateInfo.download.error}`);
  }
}

document.getElementById("update-upgrade").addEventListener("click", () => startUpdate("auto"));
document.getElementById("update-download").addEventListener("click", () => startUpdate("download"));
// 设置页里就地给出的三个动作，和浮条共用同一组 handler：一处发起、一处收尾，不给第二套逻辑。
document.getElementById("btn-upd-install").addEventListener("click", () => startUpdate("auto"));
document.getElementById("btn-upd-download").addEventListener("click", () => startUpdate("download"));
document.getElementById("btn-upd-skip").addEventListener("click", () => {
  const tag = (updateInfo.release && updateInfo.release.tag_name) || updateRel?.tag_name || "";
  if (tag) localStorage.setItem(UPDATE_SKIP_KEY, tag);
  hideUpdateBanner();
  paintUpdateStatus();
  toast(`已跳过 ${tag || "此版本"}，手动检查仍会提示`);
});
document.getElementById("update-skip").addEventListener("click", () => {
  if (updateRel?.tag_name) localStorage.setItem(UPDATE_SKIP_KEY, updateRel.tag_name);
  hideUpdateBanner();
  paintUpdateStatus();
  toast(`已跳过 ${updateRel?.tag_name || "此版本"}，手动检查仍会提示`);
});
document.getElementById("update-mute").addEventListener("click", () => {
  localStorage.setItem(UPDATE_MUTED_KEY, "1");
  hideUpdateBanner();
  paintUpdateStatus();
  toast("已设永不提示，可在设置里恢复");
});
document.getElementById("btn-update-check").addEventListener("click", () =>
  checkUpdate({ manual: true })
);
document.getElementById("btn-update-open").addEventListener("click", () =>
  call("open_external", { url: UPDATE_HOME_URL })
);
document.getElementById("seg-update-channel").addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-v]");
  if (!btn) return;
  const next = btn.dataset.v;
  if (!UPDATE_CHANNELS.some((c) => c.v === next)) return;
  if (localStorage.getItem(UPDATE_CHANNEL_KEY) === next) return;
  localStorage.setItem(UPDATE_CHANNEL_KEY, next);
  updateInfo.channel = next;
  hideUpdateBanner();
  paintUpdateStatus();
  if (!updateInfo.download.active) {
    setTimeout(() => checkUpdate({ manual: true }), 300);
  }
});
document.getElementById("seg-update-freq").addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-v]");
  if (!btn) return;
  localStorage.setItem(UPDATE_FREQ_KEY, btn.dataset.v);
  paintUpdateStatus();
  if (btn.dataset.v !== "never" && !updateInfo.download.active) {
    setTimeout(() => checkUpdate({ manual: true }), 300);
  }
});
document.getElementById("btn-update-reset").addEventListener("click", () => {
  localStorage.removeItem(UPDATE_SKIP_KEY);
  localStorage.removeItem(UPDATE_MUTED_KEY);
  paintUpdateStatus();
  toast("更新提醒已恢复");
});
document.getElementById("upd-close").addEventListener("click", closeUpdateModal);
document.getElementById("upd-install").addEventListener("click", () => installDownloaded("manual"));
document.getElementById("upd-reveal").addEventListener("click", () => call("update_reveal"));
document.getElementById("upd-home").addEventListener("click", () => call("open_external", { url: UPDATE_HOME_URL }));
document.getElementById("upd-retry").addEventListener("click", () => {
  closeUpdateModal();
  startUpdate(updateInfo.download.mode || "auto");
});
paintUpdateStatus();

// 启动后缓一拍再查：别跟首屏绘制抢资源；离线 / 查不到都静默，不打扰。
function maybeAutoUpdateCheck() {
  if (!hasBackend()) return;
  const prefs = readUpdatePrefs();
  const freq = updateFrequency();
  if (freq.v === "never") return;
  if (freq.ms !== null) {
    const last = Number(localStorage.getItem(UPDATE_LAST_ATTEMPT_KEY) || 0);
    if (last && Date.now() - last < freq.ms) return;
  }
  setTimeout(() => checkUpdate(), 1500);
}
maybeAutoUpdateCheck();
// 长驻窗口也要按周期检查：每半小时看一次是否到期（「每次启动」不参与，它只在启动时查）。
setInterval(() => {
  if (!hasBackend() || updateChecking) return;
  const prefs = readUpdatePrefs();
  const freq = UPDATE_FREQS.find((f) => f.v === prefs.freq);
  if (!freq || freq.ms === null) return;
  const last = Number(localStorage.getItem(UPDATE_LAST_ATTEMPT_KEY) || 0);
  if (!last || Date.now() - last >= freq.ms) checkUpdate();
}, 30 * 60 * 1000);

// 带 #err-demo 时把几条典型报错的翻译结果摊出来，便于截图核对文案
if (location.hash === "#err-demo") {
  for (const s of [
    "authenticate: userauth failed",
    "Connection refused (os error 10061)",
    "Permission denied (os error 13)",
  ]) {
    toast(explainError("ssh_connect", s));
  }
}

// ---------- 窗口按钮 ----------
async function windowAction(action) {
  const res = await call("window_control", { action });
  if (res) syncMaxButton(res);
}
function syncMaxButton(state) {
  const btn = document.getElementById("btn-max");
  if (!btn) return;
  btn.innerHTML = state === "maximized" ? "&#10064;" : "&#9723;";
  btn.setAttribute("aria-label", state === "maximized" ? "还原" : "最大化");
}
document.getElementById("btn-min").addEventListener("click", () => windowAction("minimize"));
document.getElementById("btn-max").addEventListener("click", () => windowAction("maximize"));
document.getElementById("btn-close").addEventListener("click", () => windowAction("close"));

// 双击标题栏 = 最大化/还原，和原生窗口行为一致；点在按钮上不触发
document.querySelector(".titlebar").addEventListener("dblclick", (e) => {
  if (e.target.closest("button")) return;
  windowAction("maximize");
});

// 窗口状态变化时同步按钮字形（最大化后图标要变成"还原"）
window.addEventListener("DOMContentLoaded", async () => syncMaxButton(await call("window_state")));

// ---------- 主题与密度 ----------
function resolveTheme(pref) {
  if (pref === "system") {
    return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  }
  return pref === "light" ? "light" : "dark";
}
// 设置项（主题 / 字号 / 滚动缓冲）要作用到**每个已开标签**的终端，不能只管当前这一块。
// tabs 用 var 声明是为了能在它初始化之前（启动时就调用的 applyTheme）安全判空，避开 let 的暂时性死区。
// 设置项（主题 / 字号 / 滚动缓冲）要作用到**每一格终端**（包括分屏出来的格子），不能只管当前这一块。
// tabs 用 var 声明是为了能在它初始化之前（启动时就调用的 applyTheme）安全判空，避开 let 的暂时性死区。
function eachTerm(fn) {
  if (term && !(tabs && tabs.some((t) => t.cells.some((c) => c.term === term)))) fn(term);
  if (tabs) for (const t of tabs) for (const c of t.cells) if (c.term) fn(c.term);
}
function applyTheme(pref) {
  localStorage.setItem("portio.theme", pref);
  root.dataset.theme = resolveTheme(pref);
  eachTerm((t) => { t.options.theme = terminalTheme(); });
  // 全量命中的底色是从 --accent 现算的：换主题 / 换主色要按新值重铺一遍
  if (findHits.all.length) findPaintMarks();
  syncSegs();
  // 把实际生效的主题告诉外壳：下次启动窗口底色直接按它建，就不会先闪一下深色。
  // 浏览器里直接打开 ui/index.html 时没有 bridge，静默跳过。
  if (bridge) bridge.invoke("ui_theme_set", { theme: root.dataset.theme }).catch(() => {});
}

// ---------- 外观（skin）：与亮暗主题正交 ----------
// 两套外观不是两套主题：skin 决定几何 / 字体 / 控件形态，theme 决定亮暗。
// 所以四种组合都要成立，改一个不许把另一个顺手改掉。
const SKIN_KEY = "portio.skin";
const SKINS = ["hig", "fluent", "m3", "ant"];
const SKIN_NAME = { hig: "HIG", fluent: "Fluent 2", m3: "Material 3", ant: "Ant Design" };
function readSkin() {
  const v = localStorage.getItem(SKIN_KEY);
  return SKINS.includes(v) ? v : "hig"; // 没存过就按 Apple HIG：现有界面的默认
}
function applySkin(skin) {
  root.dataset.skin = SKINS.includes(skin) ? skin : "hig";
  localStorage.setItem(SKIN_KEY, root.dataset.skin);
  // 外观换了中性表面与终端底色：终端若选「跟界面」，要跟着刷一遍；锁了预设的不动。
  if (readTerm() === "auto") eachTerm((t) => { t.options.theme = terminalTheme(); });
  // 面板 v6：宽度跟随皮肤规范值（用户手动拖过的文件栏不抢；会话栏只在「用默认」时重置）
  if (!window.__filesWManual) {
    const fw = (getComputedStyle(root).getPropertyValue("--panel-w-files") || "").trim();
    if (fw) root.style.setProperty("--files-w", fw);
  }
  // 会话栏宽度同样是皮肤的一部分：没手拖过就跟规范值走，否则换完皮肤左栏还是上一套的像素
  if (!window.__sessWManual) setSidebarUI(defwPx(readDefMode()));
  // 两块面板的内联列宽是「展开那一刻」算出来的：换皮肤不重落，就会一直挂着旧皮肤的数
  if (window.__bootDone) {
    syncSidebarFoldUI();
    syncFilesFoldUI();
  }
  syncSegs();
}
const DENSITIES = ["compact", "standard", "comfortable"];
const DENSITY_NAME = { compact: "紧凑", standard: "标准", comfortable: "宽松" };
function applyDensity(density) {
  // 三档：紧凑 24 / 标准 28 / 宽松 32（--row 只有这一处在 tokens.css 里换）
  root.dataset.density = DENSITIES.includes(density) ? density : "standard";
  localStorage.setItem("portio.density", root.dataset.density);
  syncSegs();
}
// ---------- 强调色 ----------
// 主色可换：每套只改「跟主色一起走的四个令牌」（--accent / --on-accent /
// --mark-accent / --term-cursor，色值全在 tokens.css 末段）。
// 终端 ANSI 调色板不跟着动：红绿黄蓝是终端语义（git diff、ls 上色），
// 跟着主色走会让人分不清"这是成功还是我选了蓝色"。
const ACCENT_KEY = "portio.accent";
const ACCENTS = ["teal", "azure", "violet", "amber", "rose", "lime"];
const ACCENT_NAME = { teal: "青", azure: "蓝", violet: "紫", amber: "琥珀", rose: "玫瑰", lime: "青柠" };
function readAccent() {
  const v = localStorage.getItem(ACCENT_KEY);
  return ACCENTS.includes(v) ? v : "teal";
}
function applyAccent(id) {
  const want = ACCENTS.includes(id) ? id : "teal"; // 认不出的值一律回默认，别把界面弄成没主色
  root.dataset.accent = want;
  localStorage.setItem(ACCENT_KEY, want);
  // 终端光标也是主色的一份投影（--term-cursor），换色后要把主题重挂一遍才生效
  eachTerm((t) => { t.options.theme = terminalTheme(); });
  if (findHits.all.length) findPaintMarks();
  syncAccentDots();
}
function syncAccentDots() {
  const row = document.getElementById("acc-row");
  if (!row) return;
  const cur = root.dataset.accent ?? readAccent();
  for (const dot of row.querySelectorAll(".acc-dot")) {
    const on = dot.dataset.sw === cur;
    dot.classList.toggle("on", on);
    dot.setAttribute("aria-pressed", on ? "true" : "false");
  }
  const name = document.getElementById("acc-name");
  if (name) name.textContent = ACCENT_NAME[cur] ?? ACCENT_NAME.teal;
}
// 标题栏按钮是"一键换观感"：按当前实际显示的主题取反，直接落成明确偏好。
// 之前按 dark→light→system 轮转，"系统自动"在系统本身是深色时等于没变化，
// 用户看到的就是"要点两次才变亮"——三选项照旧留在设置面板里。
document.getElementById("btn-theme").addEventListener("click", () => {
  const pref = localStorage.getItem("portio.theme") ?? "dark";
  const next = resolveTheme(pref) === "dark" ? "light" : "dark";
  applyTheme(next);
  toast(next === "light" ? "已切换到浅色主题" : "已切换到深色主题");
});
// 跟随系统时，系统切换深浅色要立即跟上（以前只在启动那一刻读一次）
window.matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => {
  if ((localStorage.getItem("portio.theme") ?? "dark") === "system") applyTheme("system");
});
document.getElementById("btn-density").addEventListener("click", () => {
  // 标题栏那颗是"再紧一档 / 再松一档"的一键循环：紧凑 → 标准 → 宽松 → 紧凑。
  const cur = DENSITIES.includes(root.dataset.density) ? root.dataset.density : "standard";
  const next = DENSITIES[(DENSITIES.indexOf(cur) + 1) % DENSITIES.length];
  applyDensity(next);
  toast(`已切换到${DENSITY_NAME[next]}密度`);
});

// ---------- 终端配色 ----------
// 跟界面主题解耦：不选（auto）就沿用界面深浅那套 --term-*/--ansi-*；
// 选了预设就把这九个令牌整体换成那一家，界面切深浅不再带动它（值全在 tokens.css 末段）。
// 光标不在预设里——它永远跟主色（--term-cursor 归强调色管）。
const TERM_KEY = "portio.termTheme";
const TERMS = ["auto", "dracula", "solarized", "nord", "custom"];
const TERM_NAME = { auto: "跟界面", dracula: "Dracula", solarized: "Solarized", nord: "Nord", custom: "自定义" };

// ---------- 自定义终端配色（.xcs） ----------
// 只存一份：导入即替换。Xshell 的 .xcs 是 ini 风格，键名大小写和空格都不稳定，
// 所以解析只认语义：text→前景、background→背景、xxx(bold)→亮色。
const SCHEME_KEY = "portio.termScheme";
const SCHEME_ANSI = ["black", "red", "green", "yellow", "blue", "magenta", "cyan", "white"];
const SCHEME_STATUS = [...SCHEME_ANSI, ...SCHEME_ANSI.map((k) => "bright" + k[0].toUpperCase() + k.slice(1))];
function normHex(v) {
  const m = String(v ?? "").trim().match(/^#?([0-9a-f]{6})(?:[0-9a-f]{2})?$/i);
  return m ? "#" + m[1].toLowerCase() : null;
}
function readScheme() {
  try {
    const s = JSON.parse(localStorage.getItem(SCHEME_KEY) || "null");
    if (!s || !normHex(s.background) || !normHex(s.foreground)) return null;
    for (const k of SCHEME_STATUS) s[k] = normHex(s[k]);
    s.background = normHex(s.background);
    s.foreground = normHex(s.foreground);
    s.selectionBackground = normHex(s.selectionBackground);
    s.cursor = normHex(s.cursor);
    s.name = String(s.name || "导入的配色").slice(0, 40);
    return s;
  } catch {
    return null;
  }
}
function baseScheme() {
  const s = {
    name: "当前配色",
    background: cssToken("--term-bg"),
    foreground: cssToken("--term-fg"),
    selectionBackground: cssToken("--term-selection"),
  };
  for (const k of SCHEME_ANSI) s[k] = cssToken("--ansi-" + k);
  for (const k of SCHEME_ANSI) s["bright" + k[0].toUpperCase() + k.slice(1)] = s[k];
  return s;
}
// 解析 .xcs：同名键后写覆盖前写；优先选带 background 的那一节，别把 [Names] 当配色。
function parseXcs(text, hintName) {
  const sections = new Map();
  let cur = "";
  for (const raw of String(text || "").replace(/^\uFEFF/, "").split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith(";") || line.startsWith("#")) continue;
    const sec = line.match(/^\[(.+)\]$/);
    if (sec) {
      cur = sec[1].trim();
      if (!sections.has(cur)) sections.set(cur, {});
      continue;
    }
    const eq = line.indexOf("=");
    if (eq < 0 || !cur) continue;
    const key = line.slice(0, eq).toLowerCase().replace(/\s+/g, "");
    const val = line.slice(eq + 1).trim();
    if (val) sections.get(cur)[key] = val;
  }
  const colors = [...sections.entries()].filter(([name]) => name.toLowerCase() !== "names");
  const pick = colors.find(([, m]) => m.background) || colors[0];
  if (!pick) throw new Error("文件里没有配色节（缺 [名称]）");
  const [sectionName, m] = pick;
  const aliases = {
    text: "foreground", foreground: "foreground", background: "background",
    cursor: "cursor", cursorcolor: "cursor",
    selection: "selectionBackground", selectionbackground: "selectionBackground",
  };
  for (const k of SCHEME_ANSI) {
    aliases[k] = k;
    aliases[`${k}(bold)`] = "bright" + k[0].toUpperCase() + k.slice(1);
    aliases["bright" + k] = "bright" + k[0].toUpperCase() + k.slice(1);
  }
  const out = baseScheme();
  let sawFg = false;
  let sawBg = false;
  for (const [key, val] of Object.entries(m)) {
    const field = aliases[key];
    if (!field || !normHex(val)) continue;
    out[field] = normHex(val);
    if (field === "foreground") sawFg = true;
    if (field === "background") sawBg = true;
  }
  if (!sawBg || !sawFg) throw new Error("配色缺少 background 或 text");
  const names = [...sections.entries()].find(([name]) => name.toLowerCase() === "names")?.[1] || {};
  const named = names.name0 || names.Name0 || sectionName;
  out.name = String(named || hintName || "导入的配色").slice(0, 40);
  return out;
}
function schemeXcs(s) {
  const clean = String((s && s.name) || "Portio 配色").replace(/[\[\]\r\n]/g, " ").trim().slice(0, 40) || "Portio 配色";
  const hex = (v) => (normHex(v) || cssVar("--hex-fallback")).slice(1);
  const lines = [
    `[${clean}]`,
    `text=${hex(s.foreground)}`,
    `text(bold)=${hex(s.foreground)}`,
    `background=${hex(s.background)}`,
  ];
  for (const k of SCHEME_ANSI) {
    const bright = "bright" + k[0].toUpperCase() + k.slice(1);
    lines.push(`${k}=${hex(s[k])}`);
    lines.push(`${k}(bold)=${hex(s[bright] || s[k])}`);
  }
  lines.push("[Names]", "count=1", `name0=${clean}`);
  return lines.join("\r\n") + "\r\n";
}
function syncSchemeName() {
  const el = document.getElementById("scheme-name");
  if (!el) return;
  const cur = readTerm();
  const s = readScheme();
  el.textContent = cur === "custom" && s
    ? `${s.name} · 自定义`
    : cur === "auto"
      ? "跟界面 · 未导入时点「导入 .xcs」"
      : `${TERM_NAME[cur] ?? TERM_NAME.auto} · 导出即存成 .xcs`;
}
async function schemeImport() {
  if (!hasBackend()) return toast("浏览器预览开不了系统文件框；请在桌面端点「导入 .xcs」");
  const r = await invokeResult("scheme_pick", {});
  if (!r.ok) return toast(explainError("scheme_pick", r.err));
  if (!r.val) return; // 用户取消
  try {
    const s = parseXcs(r.val.text, r.val.name);
    localStorage.setItem(SCHEME_KEY, JSON.stringify(s));
    applyTerm("custom");
    toast(`已导入配色：${s.name}`);
  } catch (err) {
    toast(`配色没读成：${err && err.message ? err.message : err}`);
  }
}
async function schemeExport() {
  const cur = readTerm();
  const s = cur === "custom" ? readScheme() : null;
  const pal = s || { ...baseScheme(), ...terminalTheme() };
  const name = s ? s.name : (TERM_NAME[cur] ?? "Portio");
  const text = schemeXcs({ ...pal, name });
  if (!hasBackend()) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
    a.download = `${String(name).replace(/[/\\:*?"<>|]/g, "-") || "Portio 配色"}.xcs`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    return toast("浏览器里已按下载处理；桌面端会开保存框");
  }
  const r = await invokeResult("scheme_save", { defaultName: name, text });
  if (!r.ok) return toast(explainError("scheme_save", r.err));
  if (r.val) toast(`已导出：${r.val}`);
}

function readTerm() {
  const v = localStorage.getItem(TERM_KEY);
  if (v === "custom" && !readScheme()) return "auto";
  return TERMS.includes(v) ? v : "auto";
}
function applyTerm(id) {
  const want = TERMS.includes(id) ? id : "auto";
  if (want === "custom" && !readScheme()) {
    // 没有 .xcs 就还是「跟界面」，别把终端切到一套空色上
    applyTerm("auto");
    toast("还没有自定义配色；先点「导入 .xcs」");
    return "auto";
  }
  localStorage.setItem(TERM_KEY, want);
  // 自定义配色用内联变量压住界面那套；退回预设时把内联值清掉，否则会一直盖着。
  for (const k of ["--term-bg", "--term-fg", "--term-selection", ...SCHEME_ANSI.map((x) => "--ansi-" + x)]) {
    root.style.removeProperty(k);
  }
  if (want === "auto") {
    delete root.dataset.term; // 去掉属性才回到界面那套，写成 data-term="auto" 会一直压着浅色档
  } else {
    root.dataset.term = want;
  }
  if (want === "custom") {
    const s = readScheme();
    root.style.setProperty("--term-bg", s.background);
    root.style.setProperty("--term-fg", s.foreground);
    if (s.selectionBackground) root.style.setProperty("--term-selection", s.selectionBackground);
    for (const k of SCHEME_ANSI) root.style.setProperty("--ansi-" + k, s[k]);
  }
  // xterm 不跟 CSS 变量活，换完令牌必须把主题重挂一遍
  eachTerm((t) => { t.options.theme = terminalTheme(); });
  syncSegs();
  return want;
}
// ---------- 字号 / 字体 / 密度 ----------
// 三件事分属两套尺度，别搅在一起：
//   界面字号（两档：标准 / 大一号）→ 换 tokens.css 里那一整套 --fs-*，只动界面文字；
//   终端字号（9–24，滑杆）→ 只动 xterm 的 options.fontSize，界面一个字都不许变；
//   等宽字体（自动 / JetBrains / Cascadia / Consolas）→ 换 --mono，界面小号等宽与终端一起换。
// 早先只有终端字号一条滑杆，界面字号全按 tokens 里的 11–20 定死——"看得清"这件事对不同屏幕
// 上是两回事：高分屏嫌小、老显示器嫌大，界面和终端还常常不是一个方向，所以这两档必须分开。
const UI_FONT_KEY = "portio.uiFont";
const UI_FONTS = ["standard", "large"];
const UI_FONT_NAME = { standard: "标准", large: "大一号" };
function readUiFont() {
  const v = localStorage.getItem(UI_FONT_KEY);
  return UI_FONTS.includes(v) ? v : "standard";
}
function applyUiFont(id) {
  const want = UI_FONTS.includes(id) ? id : "standard";
  localStorage.setItem(UI_FONT_KEY, want);
  if (want === "standard") {
    delete root.dataset.uiFont; // 默认档不留属性，省得以后加第三档时被 old 值压着
  } else {
    root.dataset.uiFont = want;
  }
  // 界面字号不带动终端，但界面变宽变窄会改终端可用格数，得重新量一次
  if (term) fitQuietly();
  syncSegs();
}
const MONO_KEY = "portio.mono";
const MONOS = ["auto", "jetbrains", "cascadia", "consolas"];
const MONO_NAME = { auto: "自动", jetbrains: "JetBrains", cascadia: "Cascadia", consolas: "Consolas" };
function readMono() {
  const v = localStorage.getItem(MONO_KEY);
  return MONOS.includes(v) ? v : "auto";
}
// xterm 的 fontFamily 要的是真族名串，不是 "var(--mono)"：直接把令牌解析出来给它。
// 令牌末尾一律带 monospace，装不上时仍然落在等宽字体上——比例字体会让终端每一列错位。
// ASCII 与非 ASCII 分设：ASCII 字体在前，缺字时由浏览器同族回退到后一项中文；留空则沿用旧行为。
const ASCII_FONT_KEY = "portio.asciiFont";
const CJK_FONT_KEY = "portio.cjkFont";
function readAsciiFont() {
  return String(localStorage.getItem(ASCII_FONT_KEY) || "").trim().slice(0, 80);
}
function readCjkFont() {
  return String(localStorage.getItem(CJK_FONT_KEY) || "").trim().slice(0, 80);
}
function fontList(raw) {
  return String(raw || "").split(",").map((s) => s.trim().replace(/^["']|["']$/g, "")).filter(Boolean)
    .map((s) => `"${s.replace(/["\\]/g, "")}"`);
}
function baseAsciiFont() {
  const stack = cssToken("--mono").trim();
  return stack.replace(/,\s*monospace\s*$/i, "") || '"JetBrains Mono"';
}
function termFont() {
  const ascii = readAsciiFont() ? fontList(readAsciiFont()) : baseAsciiFont();
  const cjk = readCjkFont() ? fontList(readCjkFont())
    : '"Microsoft YaHei UI", "PingFang SC", "Noto Sans CJK SC"';
  return [ascii, cjk, "monospace"].filter(Boolean).join(", ");
}
function applyFontSplit() {
  localStorage.setItem(ASCII_FONT_KEY, readAsciiFont());
  localStorage.setItem(CJK_FONT_KEY, readCjkFont());
  eachTerm((t) => { t.options.fontFamily = termFont(); });
  if (term) fitQuietly();
  syncSegs();
}
function applyMono(id) {
  const want = MONOS.includes(id) ? id : "auto";
  localStorage.setItem(MONO_KEY, want);
  if (want === "auto") {
    delete root.dataset.mono;
  } else {
    root.dataset.mono = want;
  }
  eachTerm((t) => { t.options.fontFamily = termFont(); });
  if (term) fitQuietly();
  syncSegs();
}
// ---------- 设置 ----------
const FONT_KEY = "portio.fontSize";
const SCROLL_KEY = "portio.scrollback";
function readFontSize() {
  const n = Number(localStorage.getItem(FONT_KEY));
  return Number.isFinite(n) && n >= 9 && n <= 24 ? n : 11.5;
}
function readScrollback() {
  const n = Number(localStorage.getItem(SCROLL_KEY));
  return Number.isFinite(n) && n >= 1000 ? n : 8000;
}
function setFontSize(px) {
  localStorage.setItem(FONT_KEY, String(px));
  eachTerm((t) => { t.options.fontSize = px; });
  // 只有当前可见的终端能量尺寸，隐藏标签等切回去时靠 activateTab 再 fit
  if (term) fitQuietly();
  syncSegs();
}
function setScrollback(rows) {
  localStorage.setItem(SCROLL_KEY, String(rows));
  eachTerm((t) => { t.options.scrollback = rows; });
  syncSegs();
}
function markSeg(id, value) {
  const box = document.getElementById(id);
  if (!box) return;
  for (const btn of box.querySelectorAll("button")) {
    btn.classList.toggle("on", btn.dataset.v === String(value));
  }
}
// ---------- 启动默认布局（会话栏 / 文件面板） ----------
// 「记住上次」就是原来的行为：折叠状态一直落盘。另外两档是给"每次都要同一个开局"的人用的——
// 干活时常常是纯终端全屏，也有人一开机就要看见两侧面板。这一层只决定**启动那一刻**的样子：
// 改它不许立刻动当前窗口，也不许顺手把「记住上次」那份记忆改掉。
// （三档常量与读写在 syncSegs 之前——启动早期就会有人调 syncSegs，放在这里会撞暂时性死区）
const BOOT_MODES = ["remember", "open", "folded"];
const BOOT_NAME = { remember: "记住上次", open: "总是展开", folded: "总是收起" };
const BOOT_SIDE_KEY = "portio.bootSide";
const BOOT_FILES_KEY = "portio.bootFiles";
function readBoot(key) {
  const v = localStorage.getItem(key);
  return BOOT_MODES.includes(v) ? v : "remember"; // 认不出的值回「记住上次」，别把开局锁死在一个没人认得的档上
}
function applyBootMode(key, mode) {
  localStorage.setItem(key, BOOT_MODES.includes(mode) ? mode : "remember");
  syncSegs();
}
// 三档落到布尔值（true = 收起）：记住上次 → 用记忆态；总是展开 → false；总是收起 → true
function bootFold(mode, remembered) {
  return mode === "open" ? false : mode === "folded" ? true : remembered;
}
// ---------- 文件面板的权限列 ----------
// 远端行比本地行多一列 drwxr-xr-x。它有用（看得出可执行 / 可写），也真占地方：
// 窄窗里 68px 常常是从文件名里抢来的。所以给一个开关，关掉时**整条轨道收走**、名字列吃掉那 68px，
// 行高一点不动（密度那档的规矩照旧）。本地行本来没有这一列，开关不碰它。
const PERM_KEY = "portio.permCols";
const PERM_MODES = ["show", "hide"];
function readPerm() {
  const v = localStorage.getItem(PERM_KEY);
  return PERM_MODES.includes(v) ? v : "show"; // 认不出的值回「显示」，别把一列信息无声地藏掉
}
function applyPerm(id) {
  const want = PERM_MODES.includes(id) ? id : "show";
  localStorage.setItem(PERM_KEY, want);
  if (want === "hide") {
    root.dataset.perm = "hide";
  } else {
    delete root.dataset.perm; // 默认档不留属性，省得以后改默认时被旧值压着
  }
  syncSegs();
}
// ---------- 传输：并发与总带宽 ----------
// 并发是「同时跑几条任务」，目录任务也占一个槽；限速是这台会话所有 SFTP 传输加起来的总带宽，
// 不是每条各自限一遍（不然 4 条 × 10 MB/s 就成了 40 MB/s）。
const XFER_CONC_KEY = "portio.xferConcurrency";
const XFER_CONC_MODES = [1, 2, 4];
const XFER_CONC_FALLBACK = 4;
const XFER_RATE_KEY = "portio.xferRate";
const XFER_RATES = [0, 1048576, 5242880, 10485760];
const XFER_RATE_NAME = { 0: "不限速", 1048576: "1 MB/s", 5242880: "5 MB/s", 10485760: "10 MB/s" };
function readXferConcurrency() {
  const n = Number(localStorage.getItem(XFER_CONC_KEY));
  return XFER_CONC_MODES.includes(n) ? n : XFER_CONC_FALLBACK;
}
function readXferRate() {
  const n = Number(localStorage.getItem(XFER_RATE_KEY));
  return XFER_RATES.includes(n) ? n : 0;
}
// 调度池的并发上限；设置里一改就同步这个值
let queueConcurrency = readXferConcurrency();
function applyXferConcurrency(n) {
  const want = XFER_CONC_MODES.includes(Number(n)) ? Number(n) : XFER_CONC_FALLBACK;
  localStorage.setItem(XFER_CONC_KEY, String(want));
  queueConcurrency = want;
  syncSegs();
  pumpQueue();
}
function applyXferRate(bps) {
  const want = XFER_RATES.includes(Number(bps)) ? Number(bps) : 0;
  localStorage.setItem(XFER_RATE_KEY, String(want));
  // 正在连着的会话立刻改令牌桶；下一块分片就按新速率走，不用重连
  if (sessionId !== null) call("sftp_set_rate", { id: sessionId, bps: want });
  syncSegs();
}
// ---------- 启动时的终端格数 ----------
// 有人一开机就要四个格（左边跑日志、右边盯着 top），有人永远只要一格。
// 这一档跟「启动时」两行是同一类：**只决定打开应用那一刻**，改它不许当场把眼前摊成四格；
// 也只管第一个标签——用户自己新开的标签、连主机开的标签都仍是一格，别拿开局偏好去接管手上的动作。
const PANES_KEY = "portio.bootPanes";
const PANES_MODES = ["single", "quad"];
const PANES_NAME = { single: "单屏", quad: "2×2 四格" };
function readPanes() {
  const v = localStorage.getItem(PANES_KEY);
  return PANES_MODES.includes(v) ? v : "single"; // 认不出的值回单屏：别让人一开机就被四格糊住
}
function applyBootPanes(id) {
  localStorage.setItem(PANES_KEY, PANES_MODES.includes(id) ? id : "single");
  syncSegs();
}
// ---------- 面板宽度：记忆层之外再给一层默认 ----------
// 原来只有一层：拖过就落盘，开机照上次的来。可"开机就要某个固定宽度"的人没得选，
// 而上一次拖出来的宽窄，常常只是临时为某台机器、某个文件面板调的。
// 所以拆成两层：remember 照旧看记忆层；default 每次开机回到下面那档默认宽度
//（分栏回 50/50、传输队列回一行高——一个「默认布局」该有的样子）。
// 这一层只决定开机那一刻：改它不许当场改宽度，也不许把记忆层擦掉——
// 拖出来的宽度仍记在盘里，换回「记住上次」就还是它。
const LAYOUT_KEY = "portio.bootLayout";
const LAYOUT_MODES = ["remember", "default"];
const LAYOUT_NAME = { remember: "记住上次", default: "用默认" };
const DEFW_KEY = "portio.defWidth";
// 面板 v6：三档不再写死像素 —— 基准取当前皮肤的 --panel-w-sess（SPEC-v6.1 §3.1），
// 窄/宽 = 基准 ∓64。存档只存档位名，换皮肤后同一档自动落到那套规范值。
const DEFW_OFFSET = 64;
const DEFW_MODES = ["narrow", "std", "wide"];
const DEFW_NAME = { narrow: "窄", std: "标准", wide: "宽" };
function defwBase() {
  const v = parseFloat(getComputedStyle(root).getPropertyValue("--panel-w-sess"));
  return Number.isFinite(v) && v > 0 ? v : 264;
}
function defwPx(mode) {
  return defwBase() + (mode === "narrow" ? -DEFW_OFFSET : mode === "wide" ? DEFW_OFFSET : 0);
}
function readDefMode() {
  const v = localStorage.getItem(DEFW_KEY);
  if (DEFW_MODES.includes(v)) return v;
  const n = Number(v); // 老存档是像素：按当前皮肤基准就近归档，别把用户宽度丢了
  if (Number.isFinite(n) && n > 0) {
    const d = n - defwBase();
    return d < -32 ? "narrow" : d > 32 ? "wide" : "std";
  }
  return "std";
}
function readLayoutMode() {
  const v = localStorage.getItem(LAYOUT_KEY);
  return LAYOUT_MODES.includes(v) ? v : "remember"; // 认不出的值回「记住上次」：别让人一开机就丢了自己刚拖的宽度
}
function applyLayoutMode(id) {
  localStorage.setItem(LAYOUT_KEY, LAYOUT_MODES.includes(id) ? id : "remember");
  syncSegs();
}
function readDefWidth() {
  return defwPx(readDefMode()); // 认不出的值回「标准」，别把侧栏开成个怪宽度
}
// 手拖过把手才记「这份宽度是我要的」：没拖过的老存档（RC4 之前的 240/264 像素）不该压住皮肤规范值
window.__sessWManual = localStorage.getItem("portio.sessWManual") === "1";
// 文件栏同理：手拖过就跟着手拖值走，换皮肤不许把它盖回规范值（否则拖完一换外观又"没调节"）
window.__filesWManual = localStorage.getItem("portio.filesWManual") === "1";
function applyDefWidth(mode) {
  const m = DEFW_MODES.includes(String(mode)) ? String(mode) : "std";
  localStorage.setItem(DEFW_KEY, m);
  syncSegs();
}
function syncSegs() {
  markSeg("seg-skin", readSkin());
  markSeg("seg-theme", localStorage.getItem("portio.theme") ?? "dark");
  markSeg("seg-density", root.dataset.density ?? "standard");
  markSeg("seg-ui-font", readUiFont());
  markSeg("seg-mono", readMono());
  markSeg("seg-scroll", readScrollback());
  markSeg("seg-term", readTerm());
  markSeg("seg-boot-side", readBoot(BOOT_SIDE_KEY));
  markSeg("seg-boot-files", readBoot(BOOT_FILES_KEY));
  markSeg("seg-perm", readPerm());
  markSeg("seg-xfer-conc", String(readXferConcurrency()));
  markSeg("seg-xfer-rate", String(readXferRate()));
  markSeg("seg-panes", readPanes());
  markSeg("seg-layout", readLayoutMode());
  markSeg("seg-defw", readDefMode());
  syncAccentDots();
  const font = document.getElementById("set-font");
  if (font) font.value = String(readFontSize());
  const out = document.getElementById("font-val");
  if (out) out.textContent = String(readFontSize());
  const ascii = document.getElementById("set-ascii-font");
  if (ascii && document.activeElement !== ascii) ascii.value = readAsciiFont();
  const cjk = document.getElementById("set-cjk-font");
  if (cjk && document.activeElement !== cjk) cjk.value = readCjkFont();
  syncSchemeName();
  const skinNote = document.getElementById("skin-note");
  if (skinNote) skinNote.textContent = SKIN_NAME[readSkin()] ?? SKIN_NAME.hig;
  const note = document.getElementById("theme-note");
  if (note) {
    const pref = localStorage.getItem("portio.theme") ?? "dark";
    note.textContent =
      pref === "system" ? `跟随系统 · 当前${root.dataset.theme === "light" ? "浅色" : "深色"}`
        : pref === "light" ? "浅色" : "深色";
  }
}
// ---------- 已知主机（指纹管理） ----------
// 只读本地 known_hosts：列出 host:port + SHA256 指纹，能删一条。
// 删一条只是让这台主机下次重新走首次信任，不降低校验标准。
let hostDemo = null; // 核验用：无头页面没有后端，用假数据看版式
function shortFp(fp) {
  const body = fp.startsWith("SHA256:") ? fp.slice(7) : fp;
  return "SHA256:" + (body.length > 10 ? body.slice(0, 10) + "…" : body);
}
function renderHostRows(recs) {
  const list = document.getElementById("hosts-list");
  const count = document.getElementById("hosts-count");
  list.textContent = "";
  count.textContent = recs.length ? `${recs.length} 条` : "无";
  if (!recs.length) {
    const empty = document.createElement("div");
    empty.className = "hosts-empty";
    empty.textContent = "还没有记录。第一次连上某台主机时会自动记住它的指纹。";
    list.append(empty);
    return;
  }
  for (const r of recs) {
    const row = document.createElement("div");
    row.className = "hz";
    const hh = document.createElement("span");
    hh.className = "hh";
    hh.textContent = r.host;
    const hp = document.createElement("span");
    hp.className = "hp";
    hp.textContent = ":" + r.port;
    hh.append(hp);
    const hf = document.createElement("code");
    hf.className = "hf";
    hf.textContent = shortFp(r.fingerprint);
    hf.title = r.fingerprint;
    const del = document.createElement("button");
    del.className = "hz-del";
    del.type = "button";
    del.textContent = "删除";
    del.dataset.host = r.host;
    del.dataset.port = String(r.port);
    del.title = `删掉 ${r.host}:${r.port} 的记录`;
    row.append(hh, hf, del);
    list.append(row);
  }
}
async function renderHosts() {
  if (hostDemo) {
    renderHostRows(hostDemo);
    return;
  }
  const recs = await call("hosts_list");
  renderHostRows(Array.isArray(recs) ? recs : []);
}

const settingsModal = document.getElementById("settings-modal");
const SETTINGS_CAT_KEY = "portio.settingsCat";
const SETTINGS_CATS = ["appearance", "terminal", "transfer", "system"];
let settingsReturnFocus = null;
function readSettingsCat() {
  return SETTINGS_CATS.includes(localStorage.getItem(SETTINGS_CAT_KEY))
    ? localStorage.getItem(SETTINGS_CAT_KEY) : "appearance";
}
// 左栏只切目录，右侧 pane 自己滚；不隐藏输入值，syncSegs 仍能一次同步全部分类。
function setSettingsCat(cat, persist = true, moveFocus = false) {
  if (!SETTINGS_CATS.includes(cat)) return;
  for (const b of document.querySelectorAll("#set-nav .set-nav-item")) {
    const on = b.dataset.cat === cat;
    b.classList.toggle("on", on);
    if (on) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
    if (moveFocus && on) b.focus();
  }
  for (const p of document.querySelectorAll("#settings-modal .set-pane")) {
    p.classList.toggle("on", p.dataset.pane === cat);
  }
  const page = document.getElementById("set-page");
  if (page) page.scrollTop = 0;
  if (persist) localStorage.setItem(SETTINGS_CAT_KEY, cat);
}
function toggleSettings(open, cat = null, focusPanel = true) {
  const wasOpen = settingsModal.classList.contains("open");
  const want = open ?? !wasOpen;
  if (want && !wasOpen) settingsReturnFocus = document.activeElement;
  if (want) {
    syncSegs();
    setSettingsCat(cat || readSettingsCat());
  }
  settingsModal.classList.toggle("open", want);
  // 设置一开一关，两处更新提示要跟着换岗：开着就只在设置里说，关了就交给浮条（没处理过的才接着说）。
  if (want) document.getElementById("update-banner").hidden = true;
  else syncUpdateBanner();
  paintUpdateInline();
  if (want) {
    renderHosts();
    refreshLogInfo();
    if (focusPanel) setTimeout(() => document.querySelector("#set-nav .set-nav-item.on")?.focus(), 120);
  } else if (wasOpen && settingsReturnFocus && document.contains(settingsReturnFocus)) {
    settingsReturnFocus.focus();
  }
}
// 左栏分类：点击切换；上下键在目录里走，Home/End 到两头。右侧内容自己滚，目录不跟着动。
document.getElementById("set-nav").addEventListener("click", (e) => {
  const btn = e.target.closest(".set-nav-item");
  if (btn) setSettingsCat(btn.dataset.cat);
});
document.getElementById("set-nav").addEventListener("keydown", (e) => {
  if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(e.key)) return;
  const btns = [...document.querySelectorAll("#set-nav .set-nav-item")];
  const at = btns.indexOf(document.activeElement);
  if (at < 0) return;
  e.preventDefault();
  const next = e.key === "Home" ? 0
    : e.key === "End" ? btns.length - 1
    : (at + (e.key === "ArrowDown" ? 1 : -1) + btns.length) % btns.length;
  setSettingsCat(btns[next].dataset.cat, true, true);
});
settingsModal.addEventListener("keydown", (e) => {
  if (e.key !== "Tab") return;
  const items = [...settingsModal.querySelectorAll("button:not([disabled]),input:not([disabled]),textarea:not([disabled])")]
    .filter((el) => el.offsetParent !== null);
  if (!items.length) return;
  const first = items[0], last = items[items.length - 1];
  if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
});
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || !settingsModal.classList.contains("open")) return;
  if (document.querySelector(".modal.open") !== settingsModal) return;
  e.preventDefault();
  toggleSettings(false);
});
// ---------- 撰写窗格：多行草稿 + 录制输入生成脚本 ----------
const COMPOSE_KEY = "portio.composeDraft";
const composeBox = document.getElementById("compose");
const composeText = document.getElementById("compose-text");
const composeCount = document.getElementById("compose-count");
const composeBtn = document.getElementById("btn-compose");
const composeRecBtn = document.getElementById("compose-rec");
const composeRecLbl = document.getElementById("compose-rec-lbl");
const composeHint = document.getElementById("compose-hint");
let composeRec = null;
let composeSaveTimer = 0;
function composeLineCount(text) {
  return String(text).replace(/\r\n?/g, "\n").split("\n").filter((s) => s.length).length;
}
function composeDraftInfo() {
  const text = composeText.value;
  const lines = composeLineCount(text);
  composeCount.textContent = lines ? `${text.length} 字 · ${lines} 行` : "0 字";
}
function saveComposeDraft() {
  localStorage.setItem(COMPOSE_KEY, composeText.value);
  composeDraftInfo();
}
function composeScheduleSave() {
  clearTimeout(composeSaveTimer);
  composeSaveTimer = setTimeout(saveComposeDraft, 300);
}
// 录制只认字符，不存时序：回删就退一格，回车断行，方向键 / 粘贴控制码直接跳过。
function composeRecordFeed(st, raw) {
  for (const ch of String(raw)) {
    if (st.esc === 1) {
      st.esc = ch === "[" ? 2 : 0;
      continue;
    }
    if (st.esc === 2) {
      if (/[@-~]/.test(ch)) st.esc = 0;
      continue;
    }
    if (ch === "\x1b") { st.esc = 1; continue; }
    if (ch === "\r" || ch === "\n") { st.lines.push(st.cur); st.cur = ""; continue; }
    if (ch === "\x7f" || ch === "\b") { st.cur = st.cur.slice(0, -1); continue; }
    if (ch === "\x03") { st.cur = ""; st.lines.push("# ^C"); continue; }
    if (ch < " " && ch !== "\t") continue;
    st.cur += ch;
  }
  return st;
}
function composeRecordText(st) {
  const lines = [...st.lines];
  if (st.cur) lines.push(st.cur);
  while (lines.length && !lines[lines.length - 1].trim()) lines.pop();
  return lines.join("\n");
}
function recordComposeInput(data, cell) {
  if (!composeRec || composeRec.cell !== cell) return;
  composeRecordFeed(composeRec, data);
}
function composeRecUI(on) {
  composeRecBtn.classList.toggle("on", on);
  composeRecBtn.setAttribute("aria-pressed", on ? "true" : "false");
  composeRecLbl.textContent = on ? "停止" : "录制";
  composeHint.textContent = on ? "正在录制终端输入 · 再点一次停止并生成脚本" : "多行草稿 · Ctrl+Enter 发送 · Esc 关闭";
}
function startComposeRecord() {
  const cell = activeCell();
  if (!cell) { toast("还没有终端，无法录制", "danger"); return; }
  openCompose(true, false);
  composeRec = { cell, lines: [], cur: "", esc: 0 };
  composeRecUI(true);
  cell.term.focus();
  toast("开始录制终端输入");
}
function stopComposeRecord(quiet = false) {
  if (!composeRec) return "";
  const script = composeRecordText(composeRec);
  composeRec = null;
  composeRecUI(false);
  if (!script) {
    if (!quiet) toast("没有录到输入", "danger");
    return "";
  }
  const prev = composeText.value.trim();
  composeText.value = prev ? `${composeText.value.replace(/\s+$/, "")}\n${script}` : script;
  saveComposeDraft();
  openCompose(true, true);
  if (!quiet) toast(`已生成 ${composeLineCount(script)} 行脚本，检查后再发送`);
  return script;
}
function openCompose(open, focus = true) {
  const want = !!open;
  if (!want && composeRec) stopComposeRecord(true);
  if (want && !composeText.value) composeText.value = localStorage.getItem(COMPOSE_KEY) || "";
  composeBox.hidden = !want;
  composeBtn.setAttribute("aria-pressed", want ? "true" : "false");
  if (want) {
    composeDraftInfo();
    if (focus) {
      composeText.focus();
      composeText.setSelectionRange(composeText.value.length, composeText.value.length);
    }
  } else if (focus) {
    const cell = activeCell();
    if (cell) cell.term.focus();
  }
}
function toggleCompose() {
  openCompose(composeBox.hidden, true);
}
async function sendCompose() {
  const text = composeText.value;
  if (!text.trim()) { toast("草稿是空的", "danger"); return; }
  const cell = activeCell();
  if (!cell || cell.sid === null) { toast("当前会话未连接，草稿已保留", "danger"); return; }
  const data = text.replace(/\r\n?/g, "\n").replace(/\n/g, "\r") + (text.endsWith("\n") || text.endsWith("\r") ? "" : "\r");
  const targets = inputTargets(cell).filter((c) => c.sid !== null);
  const results = await Promise.all(targets.map((c) => invokeResult("ssh_input", { id: c.sid, data })));
  const bad = results.find((r) => !r || !r.ok);
  if (bad) toast("发送失败，草稿已保留", "danger");
  else toast(`已发送 ${composeLineCount(text)} 行${targets.length > 1 ? ` · ${targets.length} 个会话` : ""}`);
}
composeBtn.addEventListener("click", toggleCompose);
document.getElementById("compose-close").addEventListener("click", () => openCompose(false));
document.getElementById("compose-send").addEventListener("click", sendCompose);
document.getElementById("compose-clear").addEventListener("click", () => {
  composeText.value = "";
  saveComposeDraft();
  composeText.focus();
});
composeText.addEventListener("input", composeScheduleSave);
composeText.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); sendCompose(); }
  else if (e.key === "Escape") { e.preventDefault(); openCompose(false); }
});
composeRecBtn.addEventListener("click", () => composeRec ? stopComposeRecord() : startComposeRecord());

if (location.hash === "#settings") toggleSettings(true);
// 核验用：无头页面上把强调色换成蓝再打开设置，给截图用（跟 #theme-light 同类）
if (location.hash === "#accent-demo" || location.hash === "#accent-demo-light") {
  applyAccent("azure");
  if (location.hash === "#accent-demo-light") applyTheme("light");
  toggleSettings(true, "appearance");
}
// 核验用：换个终端配色给截图看（#term-demo / #term-demo-light）
if (location.hash === "#term-demo" || location.hash === "#term-demo-light") {
  applyTerm("nord");
  if (location.hash === "#term-demo-light") applyTheme("light");
  toggleSettings(true, "terminal");
}
// 核验用：界面字号「大一号」+ 终端字号 18 + 宽松密度，三个一起摆出来给截图看
// （#font-demo / #font-demo-light）。它们各自是独立的设置，这里只是把它们同时调到明显位置。
if (location.hash === "#font-demo" || location.hash === "#font-demo-light") {
  applyUiFont("large");
  setFontSize(18);
  applyDensity("comfortable");
  applyMono("consolas");
  if (location.hash === "#font-demo-light") applyTheme("light");
  toggleSettings(true, "appearance");
}
// 截图用：自定义 .xcs（Monokai）+ ASCII / 非 ASCII 分设字体，滚到终端配色这一节
// （#scheme-demo / #scheme-demo-light）
if (location.hash === "#scheme-demo" || location.hash === "#scheme-demo-light") {
  const demo = parseXcs([
    "[Monokai]", "text=ffffff", "background=272822",
    "black=000000", "red=f92672", "green=80ff80", "yellow=66d9ef",
    "blue=ae81ff", "magenta=f92672", "cyan=a6e22e", "white=c0c0c0",
    "black(bold)=000000", "red(bold)=de8e30", "green(bold)=80ff80",
    "yellow(bold)=66d9ef", "blue(bold)=ae81ff", "magenta(bold)=f92672",
    "cyan(bold)=a6e22e", "white(bold)=ffffff",
    "[Names]", "name0=Monokai",
  ].join("\r\n"), "Monokai");
  localStorage.setItem(SCHEME_KEY, JSON.stringify(demo));
  localStorage.setItem(ASCII_FONT_KEY, "Fira Code");
  localStorage.setItem(CJK_FONT_KEY, "Microsoft YaHei UI");
  applyTerm("custom");
  applyFontSplit();
  applyTheme(location.hash === "#scheme-demo-light" ? "light" : "dark");
  toggleSettings(true, "terminal");
  setTimeout(() => {
    const page = document.getElementById("set-page");
    const field = document.getElementById("seg-term")?.closest(".field");
    if (page && field) page.scrollTop = field.offsetTop - 6;
  }, 200);
}
document.getElementById("btn-settings").addEventListener("click", () => toggleSettings());
document.getElementById("btn-settings-top")?.addEventListener("click", () => toggleSettings());
document.getElementById("btn-set-close").addEventListener("click", () => toggleSettings(false));
settingsModal.addEventListener("click", (e) => {
  if (e.target === settingsModal) toggleSettings(false);
});
document.getElementById("seg-skin").addEventListener("click", (e) => {
  const btn = e.target.closest("button");
  if (!btn) return;
  applySkin(btn.dataset.v);
  toast(`外观：${SKIN_NAME[btn.dataset.v] ?? SKIN_NAME.hig}（亮暗仍按「主题」）`, "skin");
});
document.getElementById("seg-theme").addEventListener("click", (e) => {
  const btn = e.target.closest("button");
  if (btn) applyTheme(btn.dataset.v);
});
document.getElementById("seg-density").addEventListener("click", (e) => {
  const btn = e.target.closest("button");
  if (btn) applyDensity(btn.dataset.v);
});
document.getElementById("seg-ui-font").addEventListener("click", (e) => {
  const btn = e.target.closest("button");
  if (!btn) return;
  applyUiFont(btn.dataset.v);
  toast(`界面字号：${UI_FONT_NAME[btn.dataset.v] ?? UI_FONT_NAME.standard}`);
});
document.getElementById("seg-mono").addEventListener("click", (e) => {
  const btn = e.target.closest("button");
  if (!btn) return;
  applyMono(btn.dataset.v);
  toast(`等宽字体：${MONO_NAME[btn.dataset.v] ?? MONO_NAME.auto}`);
});
document.getElementById("seg-boot-side").addEventListener("click", (e) => {
  const btn = e.target.closest("button");
  if (!btn) return;
  applyBootMode(BOOT_SIDE_KEY, btn.dataset.v);
  toast(`会话栏启动时：${BOOT_NAME[btn.dataset.v] ?? BOOT_NAME.remember}（下次打开生效）`);
});
document.getElementById("seg-boot-files").addEventListener("click", (e) => {
  const btn = e.target.closest("button");
  if (!btn) return;
  applyBootMode(BOOT_FILES_KEY, btn.dataset.v);
  toast(`文件面板启动时：${BOOT_NAME[btn.dataset.v] ?? BOOT_NAME.remember}（下次打开生效）`);
});
document.getElementById("seg-perm").addEventListener("click", (e) => {
  const btn = e.target.closest("button");
  if (!btn) return;
  // 这一档是立刻看得见效果的：藏起来那一下，文件名马上多出 68px，不用等下次打开
  applyPerm(btn.dataset.v);
  toast(btn.dataset.v === "hide" ? "文件面板：权限列已隐藏" : "文件面板：权限列已显示");
});
document.getElementById("seg-xfer-conc").addEventListener("click", (e) => {
  const btn = e.target.closest("button");
  if (!btn) return;
  applyXferConcurrency(btn.dataset.v);
  toast(`传输并发：${btn.dataset.v} 条`);
});
document.getElementById("seg-xfer-rate").addEventListener("click", (e) => {
  const btn = e.target.closest("button");
  if (!btn) return;
  applyXferRate(btn.dataset.v);
  toast(`传输限速：${XFER_RATE_NAME[Number(btn.dataset.v)] ?? "不限速"}（这台会话的 SFTP 总带宽）`);
});
document.getElementById("seg-panes").addEventListener("click", (e) => {
  const btn = e.target.closest("button");
  if (!btn) return;
  // 跟「启动时」两行同一套口径：只落盘，不把眼前的标签摊开
  applyBootPanes(btn.dataset.v);
  toast(`开局格数：${PANES_NAME[btn.dataset.v] ?? PANES_NAME.single}（下次打开生效）`);
});
document.getElementById("seg-layout").addEventListener("click", (e) => {
  const btn = e.target.closest("button");
  if (!btn) return;
  // 只管开机：改完不动眼前宽度（跟「启动时」两行同一套口径）
  applyLayoutMode(btn.dataset.v);
  toast(`面板宽度：${LAYOUT_NAME[btn.dataset.v] ?? LAYOUT_NAME.remember}（下次打开生效）`);
});
document.getElementById("seg-defw").addEventListener("click", (e) => {
  const btn = e.target.closest("button");
  if (!btn) return;
  applyDefWidth(btn.dataset.v);
  toast(`默认会话栏宽度：${DEFW_NAME[btn.dataset.v] ?? DEFW_NAME.std}（下次打开生效）`);
});
document.getElementById("acc-row").addEventListener("click", (e) => {
  const dot = e.target.closest(".acc-dot");
  if (!dot) return;
  applyAccent(dot.dataset.sw);
  toast(`强调色：${ACCENT_NAME[dot.dataset.sw]}`);
});
document.getElementById("seg-scroll").addEventListener("click", (e) => {
  const btn = e.target.closest("button");
  if (btn) setScrollback(Number(btn.dataset.v));
});
document.getElementById("seg-term").addEventListener("click", async (e) => {
  const btn = e.target.closest("button");
  if (!btn) return;
  if (btn.dataset.v === "custom" && !readScheme()) {
    await schemeImport();
    return;
  }
  const got = applyTerm(btn.dataset.v);
  toast(`终端配色：${TERM_NAME[got] ?? TERM_NAME.auto}${got === "custom" ? `（${readScheme().name}）` : ""}`);
});
document.getElementById("scheme-import").addEventListener("click", schemeImport);
document.getElementById("scheme-export").addEventListener("click", schemeExport);
document.getElementById("set-ascii-font").addEventListener("change", applyFontSplit);
document.getElementById("set-cjk-font").addEventListener("change", applyFontSplit);
document.getElementById("set-font").addEventListener("input", (e) => setFontSize(Number(e.target.value)));
document.getElementById("hosts-list").addEventListener("click", async (e) => {
  const btn = e.target.closest(".hz-del");
  if (!btn) return;
  const port = Number(btn.dataset.port);
  // 核验页（#hosts-demo / #hosts-test）没有后端：删的就是内存里那几条，
  // 好让"点完少一行、计数跟着变"这条路也被真走过一遍，而不是靠假数据摆样子。
  let gone;
  if (hostDemo) {
    const before = hostDemo.length;
    hostDemo = hostDemo.filter((r) => !(r.host === btn.dataset.host && r.port === port));
    gone = hostDemo.length !== before;
  } else {
    gone = await call("hosts_forget", { host: btn.dataset.host, port });
  }
  toast(gone ? `已删除 ${btn.dataset.host}:${port} 的记录` : "这条记录已经不在了");
  renderHosts();
});

// ---------- 运行日志区块 ----------
// 打开设置时读一次路径与体积。浏览器预览（无 Tauri 桥）时如实说明看不到日志，不假装。
async function refreshLogInfo() {
  const pathEl = document.getElementById("log-path");
  const bytesEl = document.getElementById("log-bytes");
  const info = await call("diag_info");
  if (!info) {
    pathEl.textContent = "浏览器预览没有本机日志";
    pathEl.title = "";
    bytesEl.textContent = "—";
    return;
  }
  pathEl.textContent = info.path;
  pathEl.title = info.path;
  bytesEl.textContent = info.bytes ? `${fmtSize(info.bytes)}` : "还没写过东西";
}

document.getElementById("btn-log-open").addEventListener("click", async () => {
  const ok = await call("diag_reveal");
  if (ok === null || ok === undefined) return; // 失败原因 call 里已经 toast 过
  toast("已在文件管理器里定位日志文件");
});

document.getElementById("btn-log-copy").addEventListener("click", async () => {
  const info = await call("diag_info");
  const tail = await call("diag_tail", { lines: 20 });
  if (!info) return;
  const ver = document.querySelector(".titlebar .brand .ver")?.textContent || "?";
  const head = [
    `Portio ${ver}`,
    `日志：${info.path}（${info.bytes} 字节）`,
    `屏幕：${screen.width}×${screen.height} @${window.devicePixelRatio}x · 窗口 ${innerWidth}×${innerHeight}`,
    `系统：${navigator.userAgent}`,
  ].join("\n");
  copyText(`${head}\n\n最近日志：\n${tail || "(空)"}`);
});

// ---------- 可拖拽尺寸：三处，记忆层 ----------
// 每个尺寸拆两半：setX 只改界面，applyX 改界面 + 落盘（给用户手拖用）。
// 拆的理由跟面板收放那次一样——开机按「打开时」偏好落尺寸时，不许顺手把记忆层改写掉；
// 否则「用默认」开一次，上次拖出来的宽度就没了。
const PREF = {
  sidebar: { key: "portio.sidebar", min: 180, max: 420 },
  split: { key: "portio.split", min: 0.32, max: 0.66 },
  // 抽屉的最小高度就是一行标题条：收起时只剩「传输队列 0」这一行
  drawer: { key: "portio.drawer", min: 28, max: 360 },
};
// 设计稿 hig.html 的基线是终端/文件各半；早先落盘的 32% 是旧布局留下的，
// 这里只迁移一次，之后用户自己拖的比例照常记忆。
try {
  if (!localStorage.getItem("portio.layout.split50")) {
    localStorage.setItem(PREF.split.key, "0.5000");
    localStorage.setItem("portio.layout.split50", "1");
  }
} catch (e) {}
const DEFAULT_DRAWER = 172;

function readNum(key, fallback) {
  const raw = localStorage.getItem(key);
  const n = raw === null ? NaN : Number(raw);
  return Number.isFinite(n) ? n : fallback;
}

// 侧栏宽度（面板 v3：--sess-w 是 pin 时的列宽，--sidebar 留给老规则与自检）
function setSidebarUI(px) {
  root.style.setProperty("--sess-w", `${Math.round(px)}px`);
  root.style.setProperty("--sidebar", `${Math.round(px)}px`);
}
function applySidebar(px) {
  setSidebarUI(px);
  localStorage.setItem(PREF.sidebar.key, String(Math.round(px)));
}
// 终端:文件比例
function setSplitUI(ratio) {
  root.style.setProperty("--split", `${(ratio * 100).toFixed(2)}%`);
}
function applySplit(ratio) {
  setSplitUI(ratio);
  localStorage.setItem(PREF.split.key, ratio.toFixed(4));
}
function clampSplit(ratio) {
  return Math.min(PREF.split.max, Math.max(PREF.split.min, ratio));
}
// 抽屉高度
let drawerLast = DEFAULT_DRAWER;
function setDrawerUI(px) {
  const h = Math.round(px);
  root.style.setProperty("--drawer", `${h}px`);
  // 收到一行高就算"收起"：正文整块隐藏，别在标题条下面留半指宽的空白
  const collapsed = h <= PREF.drawer.min + 2;
  document.getElementById("drawer").classList.toggle("collapsed", collapsed);
  // 抽屉一变，终端可用高度跟着变，量一次尺寸
  requestAnimationFrame(() => fitQuietly());
}
function applyDrawer(px) {
  setDrawerUI(px);
  localStorage.setItem(PREF.drawer.key, String(Math.round(px)));
}
// 侧栏宽度该用哪个：记住上次 → 记忆层；用默认 → 默认档。折叠态不归它管（setFoldUI 自己归零）。
function layoutWidth() {
  return readLayoutMode() === "default" ? readDefWidth() : readNum(PREF.sidebar.key, readDefWidth());
}
// 开机落一次三处尺寸：只动界面、不写盘，记忆层原样留着
function applyBootLayout() {
  const useDefault = readLayoutMode() === "default";
  // 没手拖过就没有「记忆宽度」这回事：老存档里的像素不参与，直接落当前皮肤的规范值
  const sessPx = useDefault || !window.__sessWManual ? readDefWidth() : readNum(PREF.sidebar.key, readDefWidth());
  if (!sidebarFolded) setSidebarUI(sessPx);
  setSplitUI(useDefault ? 0.5 : clampSplit(readNum(PREF.split.key, 0.5)));
  setDrawerUI(useDefault ? DEFAULT_DRAWER : readNum(PREF.drawer.key, DEFAULT_DRAWER));
}

// 把手不再按像素贴边：位置由栅格与 CSS 的 calc() 决定（见 index.html 的 .main/.split/.gutter-h），
// 窗口缩放、栅格夹取都不会错位。这里只保留拖拽起止与尺寸落盘。
const mainEl = document.getElementById("main");
const splitEl = document.getElementById("split");
const stageEl = document.querySelector(".stage");

// 通用拖拽：按轴更新，松手落盘。拖拽期间给把手加 .dragging，胶囊把手变长变实。
function dragWith(axis, onMove) {
  return (e) => {
    e.preventDefault();
    const handle = e.currentTarget;
    if (handle && handle.classList) handle.classList.add("dragging");
    document.body.classList.add(axis === "x" ? "dragging" : "dragging-x");
    const move = (ev) => onMove(ev);
    const up = () => {
      document.body.classList.remove("dragging", "dragging-x");
      if (handle && handle.classList) handle.classList.remove("dragging");
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };
}

// ---------- 启动默认布局：三档怎么落到折叠态（具体读写见 syncSegs 之前那一块） ----------
// 会话栏折叠：收起后整块让给终端，只留一条把手；鼠标移上去箭头才亮
const FOLD_KEY = "portio.sidebarFolded";
let sidebarFolded = localStorage.getItem(FOLD_KEY) === "1";
let sidebarPeek = false; // 从 56px 图标坞临时拉开：点内容、失焦、Esc 都收回
let sidebarFitTimer = 0;
// 面板 v5 的悬停时序（与 docs/design/panels-v4/README.md 一致）：
// 左栏整条图标轨都是触发区，停留 220ms 才浮出；右栏热区只有 12px，给得快一点
const PANEL_HOVER_DELAY = 0;   // SPEC-v6.1 §2.3：指针压到即浮出，不再等
const PANEL_HIDE_DELAY = 140;  // SPEC-v6.1 §2.3：离开 140ms 收回
const FILES_HOVER_DELAY = 0;
const FILES_HIDE_DELAY = 140;
let sidebarHoverTimer = 0;
let sidebarHideTimer = 0;
let sessPinHidden = false; // 窄窗时 pin 不出现
// 只改界面，不落盘：启动时按「启动时」偏好强行展开/收起，不能借此改掉记忆态
function syncSidebarFoldUI() {
  const pinned = !sidebarFolded;
  const open = sidebarFolded && sidebarPeek;
  mainEl.dataset.sessPinned = String(pinned);
  mainEl.dataset.sessOpen = String(open);
  mainEl.classList.toggle("collapsed", !pinned && !open);
  // 工具栏（新建/导入/搜索/快速连接）只在栏体真正露出来时显示：图标轨里塞不下，浮层/占列时必须有
  for (const el of document.querySelectorAll(".sess-actions,.sess-quick,.sess-search")) {
    el.classList.toggle("rail-actions-hidden", !pinned && !open);
  }
  const pin = document.getElementById("btn-sess-pin");
  if (pin) {
    pin.setAttribute("aria-pressed", String(pinned));
    pin.title = pinned ? "取消固定（Ctrl+Shift+S）" : "固定展开（Ctrl+Shift+S）";
    pin.hidden = sessPinHidden;
  }
  const wasCollapsed = mainEl.dataset.prevSessCollapsed === "true";
  const nowCollapsed = !pinned && !open;
  mainEl.dataset.prevSessCollapsed = String(nowCollapsed);
  // 面板 v6：折叠态不再是 0 占位 —— 栏本身窄到图标轨宽（48），展开用记忆宽度
  const keepW = (getComputedStyle(root).getPropertyValue("--sess-w") || "").trim() || `${Math.round(layoutWidth())}px`;
  const railW = (getComputedStyle(root).getPropertyValue("--panel-rail") || "").trim() || "48px";
  root.style.setProperty("--sidebar", (pinned || open) ? keepW : railW);
  // 宽度过渡结束再 fit 一次，避免终端按中间宽度算列数
  if (wasCollapsed !== nowCollapsed) {
    clearTimeout(sidebarFitTimer);
    sidebarFitTimer = setTimeout(() => fitQuietly(), 260);
  }
  requestAnimationFrame(() => fitQuietly());
}
function setFoldUI(folded) {
  sidebarFolded = folded;
  sidebarPeek = false;
  clearTimeout(sidebarHoverTimer);
  clearTimeout(sidebarHideTimer);
  syncSidebarFoldUI();
}
function applyFold(folded) {
  setFoldUI(folded);
  localStorage.setItem(FOLD_KEY, folded ? "1" : "0");
}
function openSidebarPeek() {
  if (!sidebarFolded || sidebarPeek) return;
  sidebarPeek = true;
  syncSidebarFoldUI();
}
function endSidebarPeek() {
  if (!sidebarPeek) return;
  sidebarPeek = false;
  mainEl.dataset.sessArmed = "false";
  syncSidebarFoldUI();
}
function dismissSidebar() {
  // 只有折叠态临时拉开（peek）才自动收；手动展开是持久态，点外面 / 失焦 / Esc 都不动它
  if (sidebarPeek) endSidebarPeek();
}
function applyBootSide() {
  setFoldUI(bootFold(readBoot(BOOT_SIDE_KEY), localStorage.getItem(FOLD_KEY) === "1"));
}

// 会话面板（v5）：整条图标轨就是触发区 —— 进轨 220ms 浮出，离开轨与面板 240ms 收起。
// 悬停只为了"看一眼"，绝不抢焦点（抢了终端就没法敲字）；
// 轨上的图标是"点了就直连"的，所以一按下就作废这次浮出，别让悬停抢走点击。
const sidebarPane = document.querySelector(".sidebar");
const railEl = document.getElementById("rail");
function setSessArmed(on) { mainEl.dataset.sessArmed = on ? "true" : "false"; }
function sessHoverIn() {
  clearTimeout(sidebarHideTimer);
  if (!sidebarFolded || sidebarPeek) return;
  setSessArmed(true);
  clearTimeout(sidebarHoverTimer);
  sidebarHoverTimer = setTimeout(() => {
    if (document.body.classList.contains("dragging")) return;
    openSidebarPeek();
  }, PANEL_HOVER_DELAY);
}
function sessHoverOut(ev) {
  clearTimeout(sidebarHoverTimer);
  setSessArmed(false);
  if (!sidebarPeek) return;
  const to = ev?.relatedTarget;
  // 从轨划进面板不算离开：面板盖在轨上，中间的缝不能判成 exit
  if (to && (sidebarPane.contains(to) || railEl?.contains(to))) return;
  clearTimeout(sidebarHideTimer);
  sidebarHideTimer = setTimeout(() => {
    if (!sidebarPeek) return;
    if (sidebarPane.matches(":hover") || sidebarPane.contains(document.activeElement)) return;
    endSidebarPeek();
  }, PANEL_HIDE_DELAY);
}
railEl?.addEventListener("pointerenter", sessHoverIn);
railEl?.addEventListener("pointerleave", sessHoverOut);
railEl?.addEventListener("pointerdown", () => {
  // 点击优先：按下就撤掉待浮出，图标照常直连
  clearTimeout(sidebarHoverTimer);
  setSessArmed(false);
});
sidebarPane.addEventListener("pointerenter", () => clearTimeout(sidebarHideTimer));
sidebarPane.addEventListener("pointerleave", sessHoverOut);
// 折叠态点会话图标 = 直接切到那条会话；只负责选中，不再"先拉开再点第二次"
document.addEventListener("pointerdown", (ev) => {
  if (ev.target.closest(".sidebar,#rail,#gutter-v,#btn-sess-pin")) return;
  if (sidebarPeek) endSidebarPeek();
});
document.addEventListener("focusout", () => {
  if (!sidebarPeek) return;
  setTimeout(() => {
    if (!sidebarPane.contains(document.activeElement)) endSidebarPeek();
  }, 0);
});
document.addEventListener("keydown", (ev) => {
  if (ev.key !== "Escape") return;
  if (!sidebarPeek) return;
  if (document.querySelector(".modal.open")) return;
  endSidebarPeek();
});

document.getElementById("gutter-v").addEventListener("pointerdown", dragWith("x", (ev) => {
  if (sidebarFolded) return; // 只有 pin 之后的占位态才允许拖宽
  const left = mainEl.getBoundingClientRect().left + parseFloat(getComputedStyle(root).getPropertyValue("--panel-rail")) || 0;
  const px = Math.min(PREF.sidebar.max, Math.max(PREF.sidebar.min, ev.clientX - left));
  window.__sessWManual = true;
  try { localStorage.setItem("portio.sessWManual", "1"); } catch (e) {}
  applySidebar(px);
}));

// 文件面板：折叠 = 0 占位（右侧只留 8px 热区），悬停滑出浮层，pin 之后占列。
// 老键名沿用：1 = 未固定，升级后用户的偏好不丢。
const FFOLD_KEY = "portio.filesFolded";
// 文件栏宽度只认 --files-w（clamp 300–480），列宽是它的投影。
// 内联 grid-template-columns 是「同步那一刻」的快照：拖动时只改变量不重写内联，
// 变量变了、列宽还挂着旧值，手感就是"把手拖不动"。所有改宽度的路径都走 applyFilesCols。
const FILES_W_KEY = "portio.filesW";
const FILES_W_MANUAL_KEY = "portio.filesWManual";
function filesColWidth() {
  const raw = parseFloat(getComputedStyle(mainEl || document.body).getPropertyValue("--files-w"));
  return Math.round(Math.min(480, Math.max(300, Number.isFinite(raw) ? raw : 340)));
}
function applyFilesCols(w) {
  const width = Number.isFinite(w) ? Math.round(Math.min(480, Math.max(300, w))) : filesColWidth();
  const shown = splitEl.dataset.filesPinned === "true" || splitEl.dataset.filesOpen === "true";
  // 收起态不一定零宽：M3 留 68px 把手条（--files-rail-w），其余三套仍是 0，整条消失。
  // 收起宽也是令牌，不从代码里写死——换皮肤就换宽，门禁也照同一份令牌核。
  const railRaw = parseFloat(getComputedStyle(splitEl).getPropertyValue("--files-rail-w"));
  const rail = Number.isFinite(railRaw) && railRaw > 0 ? Math.round(railRaw) : 0;
  const col = shown ? `${width}px` : `${rail}px`;
  splitEl.style.gridTemplateColumns = splitEl.classList.contains("flip")
    ? `${col} minmax(0,1fr)`
    : `minmax(0,1fr) ${col}`;
  return width;
}
let filesFolded = localStorage.getItem(FFOLD_KEY) === "1";
let filesPeek = false;
// 有传输在跑时文件面板得露出来：队列就长在这个面板里，面板收着等于进度看不见
let filesSticky = false;
let filesFitTimer = 0;
let filesHoverTimer = 0;
let filesHideTimer = 0;
let filesPinHidden = false;
function filesMode() {
  if (splitEl.classList.contains("mode-term")) return "term";
  if (splitEl.classList.contains("mode-files")) return "files";
  return "split";
}
// 拆成"只改界面"与"改界面 + 落盘"两半，启动时的强行展开/收起不许改记忆态
function syncFilesFoldUI() {
  const isSplit = filesMode() === "split";
  const pinned = isSplit && !filesFolded;
  const open = isSplit && filesFolded && (filesPeek || filesSticky);
  splitEl.dataset.filesPinned = String(pinned);
  splitEl.dataset.filesOpen = String(open);
  splitEl.classList.toggle("files-folded", isSplit && filesFolded && !filesPeek && !filesSticky);
  const pin = document.getElementById("btn-files-pin");
  if (pin) {
    pin.setAttribute("aria-pressed", String(pinned));
    pin.title = pinned ? "取消固定（Ctrl+Shift+P）" : "固定展开（Ctrl+Shift+P）";
    pin.hidden = filesPinHidden || !isSplit;
  }
  const hz = document.getElementById("hz-files");
  if (hz) hz.hidden = !isSplit;
  const gut = document.getElementById("gutter-split");
  if (gut) gut.hidden = !pinned;
  /* v3 面板的几何直接写内联：这套样式里的历史 .split 规则特异性打架，属性/类选择器都不稳 */
  const pane = splitEl.querySelector("#files-pane") || splitEl.querySelector(".pane.files");
  const clearGeom = () => {
    ["grid-template-columns"].forEach((k) => splitEl.style.removeProperty(k));
    if (pane) ["position", "transform", "opacity", "pointer-events", "width", "box-shadow"].forEach((k) => pane.style.removeProperty(k));
  };
  if (pane && isSplit) {
    // 面板 v6：右栏也是同一块变宽 —— 列宽 0 ↔ 面板宽，不再让面板绝对定位浮起来
    applyFilesCols(filesColWidth());
    pane.style.position = "relative";
    pane.style.transform = "none";
    pane.style.opacity = "1";
    pane.style.pointerEvents = "auto";
    pane.style.width = "auto";
    pane.style.boxShadow = "none";
  } else {
    clearGeom();
  }
  // 过渡结束后的宽度才是最终宽度，终端列数要等它落定再 fit 一次
  clearTimeout(filesFitTimer);
  filesFitTimer = setTimeout(() => fitQuietly(), 260);
  requestAnimationFrame(() => fitQuietly());
}
function setFilesFoldUI(folded) {
  filesFolded = folded;
  filesPeek = false;
  clearTimeout(filesHoverTimer);
  clearTimeout(filesHideTimer);
  syncFilesFoldUI();
}
function applyFilesFold(folded) {
  setFilesFoldUI(folded);
  localStorage.setItem(FFOLD_KEY, folded ? "1" : "0");
}
function endFilesPeek() {
  if (!filesPeek) return;
  filesPeek = false;
  splitEl.dataset.filesArmed = "false";
  syncFilesFoldUI();
}
function openFilesPeek() {
  if (!filesFolded || filesPeek) return;
  if (filesMode() !== "split") return;
  filesPeek = true;
  syncFilesFoldUI();
}
function applyBootFiles() {
  // 面板宽度必须有实数：--files-w 留空会让 clamp()/var() 在那个元素上整体失效
  // 手拖过的宽度优先于皮肤规范值——否则每次启动都把用户拖出来的宽度抹回 300
  const saved = parseFloat(localStorage.getItem(FILES_W_KEY) || "");
  if (window.__filesWManual && Number.isFinite(saved)) {
    root.style.setProperty("--files-w", `${Math.round(Math.min(480, Math.max(300, saved)))}px`);
  } else if (!root.style.getPropertyValue("--files-w")) {
    const fw = (getComputedStyle(root).getPropertyValue("--panel-w-files") || "").trim() || "320px";
    root.style.setProperty("--files-w", fw);
  }
  setFilesFoldUI(bootFold(readBoot(BOOT_FILES_KEY), localStorage.getItem(FFOLD_KEY) === "1"));
}

// 断点：窗宽 < 1100 会话面板强制折叠（pin 不出现）；< 900 文件面板同样处理。
// 只改眼前的 UI，不写 localStorage —— 窗口拖宽回来要回到用户原来 pin 的样子。
const BP_SESS = 1100;
const BP_FILES = 900;
let bpSessForced = false;
let bpFilesForced = false;
let bpRaf = 0;
function applyResponsive() {
  const w = window.innerWidth || document.documentElement.clientWidth;
  const narrowSess = w < BP_SESS;
  const narrowFiles = w < BP_FILES;
  sessPinHidden = narrowSess;
  filesPinHidden = narrowFiles;
  if (narrowSess && !sidebarFolded) {
    setFoldUI(true);
    bpSessForced = true;
  } else if (!narrowSess && bpSessForced) {
    setFoldUI(localStorage.getItem(FOLD_KEY) === "1");
    bpSessForced = false;
  }
  if (narrowFiles && !filesFolded) {
    setFilesFoldUI(true);
    bpFilesForced = true;
  } else if (!narrowFiles && bpFilesForced) {
    setFilesFoldUI(localStorage.getItem(FFOLD_KEY) === "1");
    bpFilesForced = false;
  }
  syncEdgeHotzone();
  syncSidebarFoldUI();
  syncFilesFoldUI();
}
// 右缘热区要真贴窗口最右缘：.split 右边还留着卡片外边距，差值按实测矩形算，
// 不写死像素（四套皮肤的 gutter / 外边距不一样）。
function syncEdgeHotzone() {
  const sp = document.querySelector(".split");
  const hz = document.getElementById("hz-files");
  if (!sp || !hz) return;
  const over = Math.max(0, Math.round(window.innerWidth - sp.getBoundingClientRect().right));
  hz.style.setProperty("--hz-overhang", `${over}px`);
}
window.addEventListener("resize", () => {
  if (bpRaf) return;
  bpRaf = requestAnimationFrame(() => {
    bpRaf = 0;
    applyResponsive();
  });
});

// 贴边热区：进 120ms 出浮层，出 200ms 收起；划进面板本身不算离开
const filesPane = document.querySelector(".pane.files");
const hzFiles = document.getElementById("hz-files");
function filesHoverIn() {
  clearTimeout(filesHideTimer);
  if (!filesFolded || filesPeek) return;
  splitEl.dataset.filesArmed = "true";
  clearTimeout(filesHoverTimer);
  filesHoverTimer = setTimeout(() => {
    if (document.body.classList.contains("dragging")) return;
    openFilesPeek();
  }, FILES_HOVER_DELAY);
}
function filesHoverOut(ev) {
  clearTimeout(filesHoverTimer);
  splitEl.dataset.filesArmed = "false";
  if (!filesPeek) return;
  const to = ev?.relatedTarget;
  if (to && (filesPane?.contains(to) || hzFiles?.contains(to))) return;
  clearTimeout(filesHideTimer);
  filesHideTimer = setTimeout(() => {
    if (!filesPeek) return;
    if (filesPane?.matches(":hover") || filesPane?.contains(document.activeElement)) return;
    endFilesPeek();
  }, FILES_HIDE_DELAY);
}
hzFiles?.addEventListener("pointerenter", filesHoverIn);
hzFiles?.addEventListener("pointerleave", filesHoverOut);
filesPane?.addEventListener("pointerenter", () => clearTimeout(filesHideTimer));
filesPane?.addEventListener("pointerleave", filesHoverOut);
// 浮层只是"看一眼"：点到面板外、焦点离开、Esc 都收回；拖分隔条时不收
document.addEventListener("pointerdown", (ev) => {
  if (!filesPeek) return;
  if (filesPane?.contains(ev.target) || ev.target.closest("#gutter-split,#btn-files-pin")) return;
  endFilesPeek();
});
document.addEventListener("focusout", () => {
  if (!filesPeek) return;
  setTimeout(() => {
    if (filesPeek && !filesPane?.contains(document.activeElement)) endFilesPeek();
  }, 0);
});
document.addEventListener("keydown", (ev) => {
  if (ev.key !== "Escape" || !filesPeek) return;
  if (document.querySelector(".modal.open")) return; // 弹窗先收弹窗，别抢它的 Esc
  endFilesPeek();
});

document.getElementById("gutter-split").addEventListener("pointerdown", dragWith("x", (ev) => {
  if (filesFolded) return; // 只有 pin 之后的占位态才允许拖宽
  const box = splitEl.getBoundingClientRect();
  const px = splitEl.classList.contains("flip") ? ev.clientX - box.left : box.right - ev.clientX;
  const w = applyFilesCols(px);
  window.__filesWManual = true;
  window.__filesDragDirty = true;
  try { localStorage.setItem(FILES_W_MANUAL_KEY, "1"); } catch (e) {}
  root.style.setProperty("--files-w", `${w}px`);
  requestAnimationFrame(() => fitQuietly());
}));
// 松手才落盘：拖动中每帧写 localStorage 没必要，还会和皮肤切换抢同一份记忆
window.addEventListener("pointerup", () => {
  if (!window.__filesDragDirty) return;
  window.__filesDragDirty = false;
  try { localStorage.setItem(FILES_W_KEY, `${filesColWidth()}px`); } catch (e) {}
});

document.getElementById("gutter-drawer").addEventListener("pointerdown", dragWith("y", (ev) => {
  const box = stageEl.getBoundingClientRect();
  const px = Math.min(PREF.drawer.max, Math.max(PREF.drawer.min, box.bottom - ev.clientY));
  applyDrawer(px);
}));

// 抽屉收放：与会话栏 / 文件面板同一套手势族——双击横向把手收起、
// 收起后单击贴边把手还原、Ctrl+Alt+D、右键菜单。抽屉的"收起态"就是高度落到一行。
function toggleDrawer() {
  const cur = parseFloat(getComputedStyle(root).getPropertyValue("--drawer")) || DEFAULT_DRAWER;
  if (cur > PREF.drawer.min + 2) {
    drawerLast = cur;
    applyDrawer(PREF.drawer.min);
  } else {
    applyDrawer(Math.max(drawerLast, 120));
  }
}
const drawerBox = document.getElementById("drawer");
// 双击横向把手收起；收起后单击贴边把手还原（与会话栏 / 文件面板把手同构）
document.getElementById("gutter-drawer").addEventListener("click", () => {
  if (drawerBox.classList.contains("collapsed")) toggleDrawer();
});
document.getElementById("gutter-drawer").addEventListener("dblclick", () => {
  if (!drawerBox.classList.contains("collapsed")) toggleDrawer();
});

// 两条把手同一套手势：双击把手收起这一侧；收起后单击贴边把手还原（Ctrl+Alt+B / Ctrl+Alt+F 同效）
document.getElementById("gutter-v").addEventListener("dblclick", () => {
  if (!sidebarFolded) applyFold(true);
});
document.getElementById("gutter-split").addEventListener("dblclick", () => {
  if (!filesFolded) applyFilesFold(true);
});

// ---------- 快捷键 ----------
window.addEventListener("keydown", (e) => {
  const mod = e.ctrlKey && e.altKey;
  if (e.ctrlKey && e.shiftKey && !e.altKey && e.key.toLowerCase() === "m") {
    if (document.querySelector(".modal.open")) return;
    e.preventDefault();
    toggleCompose();
  }
  if (mod && e.key.toLowerCase() === "h") {
    e.preventDefault();
    windowAction("fullscreen");
    toast("全屏切换（Ctrl+Alt+H）");
  }
  if (mod && e.key.toLowerCase() === "b") {
    e.preventDefault();
    applyFold(!sidebarFolded);
    toast(sidebarFolded ? "会话栏已收起（Ctrl+Alt+B 恢复）" : "会话栏已展开");
  }
  if (mod && e.key.toLowerCase() === "f") {
    e.preventDefault();
    applyFilesFold(!filesFolded);
    toast(filesFolded ? "文件面板已收起（Ctrl+Alt+F 恢复）" : "文件面板已展开");
  }
  if (mod && e.key.toLowerCase() === "d") {
    e.preventDefault();
    const wasCollapsed = drawerBox.classList.contains("collapsed");
    toggleDrawer();
    toast(wasCollapsed ? "传输队列已展开" : "传输队列已收起（Ctrl+Alt+D 恢复）");
  }
  // pin 的键盘入口：面板 v3 里"展开"就等于"固定占列"，和 pin 按钮同一条路
  if (e.ctrlKey && e.shiftKey && !e.altKey && !e.metaKey && e.key.toLowerCase() === "s") {
    if (document.querySelector(".modal.open")) return;
    e.preventDefault();
    applyFold(!sidebarFolded);
    toast(sidebarFolded ? "会话面板已折叠（只剩图标栏）" : "会话面板已固定（占一列）");
  }
  if (e.ctrlKey && e.shiftKey && !e.altKey && !e.metaKey && e.key.toLowerCase() === "p") {
    if (document.querySelector(".modal.open")) return;
    if (filesMode() !== "split") return toast("先切回双栏再固定文件面板");
    e.preventDefault();
    applyFilesFold(!filesFolded);
    toast(filesFolded ? "文件面板已折叠（贴边热区可唤出）" : "文件面板已固定（终端让位）");
  }
  if (e.ctrlKey && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "w") {
    e.preventDefault();
    if (tabs.length <= 1) return toast("只剩一个标签了，再关就空窗口");
    closeTab(activeId);
  }
  // 分屏：Ctrl+Shift+D 左右分（竖线），Ctrl+Shift+E 上下分（横线）。
  // 顺手照顾中文输入法与"大写字母"的两种 key 写法（D / d、E / e）
  if (e.ctrlKey && e.shiftKey && !e.altKey && ["d", "e"].includes(e.key.toLowerCase())) {
    e.preventDefault();
    const tab = activeTab();
    if (!tab) return;
    splitTab(tab, e.key.toLowerCase() === "d" ? "v" : "h");
    const n = tab.cells.length;
    toast(n ? `已分成 ${n} 格（Ctrl+Shift+W 关掉当前格）` : "分屏失败");
    return;
  }
  // 关当前格（只关一格，不关标签）；只有一格时提示改用 Ctrl+W
  if (e.ctrlKey && e.shiftKey && !e.altKey && e.key.toLowerCase() === "w") {
    e.preventDefault();
    const tab = activeTab();
    if (!tab) return;
    if (tab.cells.length < 2) return toast("只有一格，关标签用 Ctrl+W");
    closeCell(tab, tab.cell);
    toast(tab.cells.length === 1 ? "已回到单格" : `还剩 ${tab.cells.length} 格`);
    return;
  }
  if (e.ctrlKey && !e.altKey && e.key.toLowerCase() === "f") {
    e.preventDefault();
    findToggle(true);
  }
  if (e.key === "F5") {
    e.preventDefault();
    // 重绘而不是重连：清掉 xterm 的渲染缓存，尺寸也跟着重新量一次
    if (term) {
      term.refresh(0, term.rows - 1);
      fitQuietly();
      toast("终端已重绘");
    }
  }
});

// ---------- 终端查找（Ctrl+F） ----------
// 不引 xterm 的 search addon：用公共 API 扫 buffer，命中那条用 select() 高亮、scrollToLine() 跳过去。
// 扫的是 buffer 文本而不是可视区，所以滚进滚动缓冲的旧行一样找得到。
const findBar = document.getElementById("find");
const findInput = document.getElementById("find-q");
const findCount = document.getElementById("find-n");
const findHits = { q: "", all: [], at: -1, term: null, decos: [], marks: [] };
let findTimer = 0;

// 终端把一条长命令折成两行时，逐行扫就永远搜不到跨折点的那半截——用户看到的是"明明有，搜不到"。
// 所以先按 isWrapped 把连续几行拼成一条"逻辑行"再扫，命中再映射回 (行, 格)；跨折行的命中
// 记一个按格累加的长度，select() 自己会绕过折行把它整段选上。
// 一行的"实际有字"长度：末尾补位的空白不算内容。有的 xterm 版本给了 getTrimmedLength，
// 手上这个没有，就自己从后往前数——末行若把补位空白也当内容，查询词会凭空跨过一片空气拼上。
function findTrimmed(line) {
  if (typeof line.getTrimmedLength === "function") return line.getTrimmedLength();
  let n = line.length;
  while (n > 0) {
    const cell = line.getCell(n - 1);
    const s = cell ? cell.getChars() : "";
    const blank = !s || s === " " || (typeof cell?.getCode === "function" && cell.getCode() === 0);
    if (!blank) return n;
    n -= 1;
  }
  return n;
}

function findGroups(buf) {
  const groups = [];
  let group = null;
  for (let row = 0; row < buf.length; row += 1) {
    const line = buf.getLine(row);
    if (!line) {
      group = null;
      continue;
    }
    if (line.isWrapped && group) group.rows.push({ row, line });
    else {
      group = { rows: [{ row, line }] };
      groups.push(group);
    }
  }
  return groups;
}

function findScan(q) {
  const all = [];
  if (!term || !q) return all;
  const buf = term.buffer.active;
  const needle = q.toLowerCase();
  for (const group of findGroups(buf)) {
    const last = group.rows.length - 1;
    // 快路：先按行拼一遍文本（末行去掉补位空白），扫不到就直接跳过，不建逐格映射。
    const quick = group.rows.map(({ line }, i) => line.translateToString(i === last));
    if (quick.join("").toLowerCase().indexOf(needle) === -1) continue;

    // 慢路：逐格建映射。translateToString 给的是"字符下标"，而 select() 要的是"格号"：
    // 宽字符占两格却只出一个字符，一行里只要有中文，字符下标就会比格号小。
    const chars = [];
    const where = [];
    group.rows.forEach(({ row, line }, i) => {
      const upto = i === last ? findTrimmed(line) : line.length;
      for (let c = 0; c < upto; c += 1) {
        const cell = line.getCell(c);
        if (!cell) continue;
        const s = cell.getChars() || " ";
        for (let k = 0; k < s.length; k += 1) {
          chars.push(s[k]);
          where.push({ row, col: c });
        }
      }
    });
    const hay = chars.join("").toLowerCase();
    let at = hay.indexOf(needle);
    while (at !== -1) {
      const from = where[at];
      const to = where[at + needle.length - 1];
      let span;
      if (to.row === from.row) {
        span = to.col - from.col + 1;
      } else {
        // 跨折行：从起点到本行末 + 中间整行 + 末行到终点，全按格算
        span = 0;
        for (const { row, line } of group.rows) {
          if (row < from.row) continue;
          if (row > to.row) break;
          if (row === from.row) span += line.length - from.col;
          else if (row === to.row) span += to.col + 1;
          else span += line.length;
        }
      }
      all.push({ row: from.row, col: from.col, span });
      at = hay.indexOf(needle, at + needle.length);
    }
  }
  return all;
}

function findPaint() {
  const n = findHits.all.length;
  findCount.textContent = n ? `${findHits.at + 1}/${n}` : "0/0";
  findCount.classList.toggle("bad", !!findHits.q && n === 0);
}

// 全量高亮：不引 search addon，直接用公开的 marker + decoration。marker 挂在命中所在
// buffer 行上，滚进滚动缓冲也跟着走；decoration 只铺底色，当前一条仍由 select() 画选区。
function findTint(alpha) {
  const raw = getComputedStyle(root).getPropertyValue("--accent").trim();
  const m = /^#([0-9a-f]{6})$/i.exec(raw);
  if (!m) return raw || "transparent";
  // #rrggbbaa（xterm 认 8 位十六进制）：不在源码里写死色值，A3 扫不到，主题换色也只需重算这里
  const a = Math.round(Math.max(0, Math.min(1, alpha)) * 255).toString(16).padStart(2, "0");
  return "#" + m[1] + a;
}
function findClearMarks() {
  for (const d of findHits.decos) {
    try { d.dispose(); } catch { /* 终端已销毁时 decoration 也跟着没了 */ }
  }
  for (const m of findHits.marks) {
    try { m.dispose(); } catch { /* 同上 */ }
  }
  findHits.decos = [];
  findHits.marks = [];
}
// 一条命中可能跨折行：按 buffer 行切成几段，每段一个 decoration，宽字符按格算。
function findSegments(hit) {
  const buf = findHits.term.buffer.active;
  const segs = [];
  let row = hit.row;
  let col = hit.col;
  let left = hit.span ?? findHits.q.length;
  while (left > 0 && row < buf.length) {
    const line = buf.getLine(row);
    if (!line) break;
    const width = Math.min(left, line.length - col);
    if (width <= 0) break;
    segs.push({ row, col, width });
    left -= width;
    row += 1;
    col = 0;
  }
  if (!segs.length) segs.push({ row: hit.row, col: hit.col, width: left || 1 });
  return segs;
}
function findPaintMarks() {
  findClearMarks();
  const t = findHits.term;
  if (!t || !findHits.all.length) return;
  const buf = t.buffer.active;
  const cursorLine = buf.baseY + buf.cursorY;
  const tint = findTint(0.16);
  for (const hit of findHits.all) {
    for (const seg of findSegments(hit)) {
      try {
        const marker = t.registerMarker(seg.row - cursorLine);
        if (!marker) continue;
        const deco = t.registerDecoration({ marker, x: seg.col, width: seg.width, backgroundColor: tint });
        if (deco) {
          findHits.decos.push(deco);
          findHits.marks.push(marker);
        } else {
          marker.dispose();
        }
      } catch {
        // 有的构建禁用 decoration 时宁可少画，也不许把查找本身打断
      }
    }
  }
}

// 命中序号怎么走：首跳从 -1 出发，往后 +1 落到第一条、往前 -1 落到最后一条，其余按环回绕。
// 抽成纯函数是为了能不依赖 xterm 单独验（见 autopilot-log 里那条单测）。
function findStep(n, at, delta) {
  if (!n) return -1;
  if (at < 0) return delta > 0 ? 0 : n - 1;
  return (at + delta + n) % n;
}

function findJump(delta) {
  const n = findHits.all.length;
  if (!n) {
    findPaint();
    return;
  }
  findHits.at = findStep(n, findHits.at, delta);
  const hit = findHits.all[findHits.at];
  // span 是按格算的跨折行长度；老条目没有这个字段时退回"查询词长度"（单行情形两者该相等）
  term.select(hit.col, hit.row, hit.span ?? findHits.q.length);
  term.scrollToLine(Math.max(0, hit.row - Math.floor(term.rows / 2)));
  findPaint();
}

function findRefresh() {
  findHits.q = findInput.value;
  // 记下这次扫的是哪一格：分屏之后换格要能认出"命中不属于当前这个 buffer"
  findHits.term = term ?? null;
  findHits.all = findScan(findHits.q);
  findHits.at = -1;
  if (term) term.clearSelection();
  findPaintMarks();
  if (findHits.all.length) findJump(1);
  else findPaint();
}

function findToggle(open) {
  const want = open ?? findBar.hidden;
  clearTimeout(findTimer);
  if (want) {
    if (!findBar.hidden) {
      findInput.select();
      return;
    }
    findBar.hidden = false;
    requestAnimationFrame(() => findBar.classList.add("open"));
    findInput.focus();
    findInput.select();
    findRefresh();
  } else {
    findBar.classList.remove("open");
    // 等淡出跑完再真隐藏，避免"啪"一下消失
    findTimer = setTimeout(() => { findBar.hidden = true; }, 240);
    findClearMarks();
    if (term) {
      term.clearSelection();
      term.focus();
    }
    findHits.at = -1;
  }
}

findInput.addEventListener("input", findRefresh);
findInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    findJump(e.shiftKey ? -1 : 1);
  } else if (e.key === "Escape") {
    e.preventDefault();
    findToggle(false);
  }
});
document.getElementById("find-prev").addEventListener("click", () => findJump(-1));
document.getElementById("find-next").addEventListener("click", () => findJump(1));
document.getElementById("find-x").addEventListener("click", () => findToggle(false));

function 初次提示() {}

// ---------- 启动：恢复用户上次调好的尺寸 ----------
applySkin(readSkin());
applyTheme(localStorage.getItem("portio.theme") ?? "dark");
// #theme-light / #theme-dark：截图核验主题图标时直接锁定主题，不用靠点按钮
if (location.hash === "#theme-light") applyTheme("light");
if (location.hash === "#theme-dark") applyTheme("dark");
applyDensity(localStorage.getItem("portio.density") ?? "standard");
applyAccent(readAccent());
applyTerm(readTerm());
applyUiFont(readUiFont());
applyMono(readMono());
applyPerm(readPerm());
// 尺寸这一层：先按「启动时」定两块面板的收放（展开时会顺手把该用的宽度落上去），
// 再按「打开时」那一档落三处尺寸。两步都只动界面，记忆层一个字都不改。
applyBootSide();
applyBootLayout();
applyBootFiles();
// 断点最后判：窄窗会把两块的 pin 收掉，且不写记忆态
applyResponsive();
// 启动这一轮跑完：此后换皮肤才允许就地重落两块面板的列宽
window.__bootDone = true;

// 核验用：把两处「启动时」摆出来给截图看（#boot-demo / #boot-demo-light）——
// 会话栏设成「总是收起」、文件面板设成「总是展开」，再按启动那一刻的口径落一遍，
// 所以画面里会话栏已经让位、右侧文件面板还在。这句放在尺寸恢复之后，
// 因为 setFoldUI / setFilesFoldUI 要碰 mainEl / splitEl（它们在更早的段落里才初始化）。
if (location.hash === "#boot-demo" || location.hash === "#boot-demo-light") {
  applyBootMode(BOOT_SIDE_KEY, "folded");
  applyBootMode(BOOT_FILES_KEY, "open");
  applyBootSide();
  applyBootFiles();
  if (location.hash === "#boot-demo-light") applyTheme("light");
  toggleSettings(true, "transfer");
}

// 核验用：把权限列藏起来的样子摆出来（#perm-demo / #perm-demo-light 看文件面板本身，
// #perm-demo-set 额外把设置面板也打开看那两档）。无头页没有后端，文件面板里只有一行
// "空目录"提示，所以塞两条真行进去才看得出列怎么挪的。
if (location.hash === "#perm-demo" || location.hash === "#perm-demo-light" || location.hash === "#perm-demo-set") {
  const fakeRemote = [
    ["dir", "dir", "release-notes-v0.4-draft", "drwxr-xr-x", "—", "2026-11-20 09:12"],
    ["", "", "portio_1.0.7-RC5_x64-setup.exe", "-rw-rw-r--", "4.36 MB", "2026-11-20 09:12"],
  ];
  const fakeLocal = [
    ["", "", "portio-installer-notes.md", "6.2 KB", "2026-11-20 09:12"],
  ];
  const fill = (host, rows, perm) => {
    if (!host) return;
    host.textContent = "";
    for (const r of rows) {
      const row = document.createElement("div");
      row.className = `fp-row${r[1] ? " " + r[1] : ""}${perm ? " has-perm" : ""}`;
      row.innerHTML =
        `<span class="n"><span class="ico">${r[0] === "dir" ? ICO_DIR : ""}</span><span class="nm">${r[2]}</span></span>` +
        (perm ? `<span class="pm">${r[3]}</span>` : "") +
        `<span class="sz">${perm ? r[4] : r[3]}</span><span class="tm">${perm ? r[5] : r[4]}</span>`;
      host.append(row);
    }
  };
  fill(document.getElementById("remote-list"), fakeRemote, true);
  fill(document.getElementById("local-list"), fakeLocal, false);
  applyPerm("hide");
  if (location.hash === "#perm-demo-light") applyTheme("light");
  if (location.hash === "#perm-demo-set") toggleSettings(true, "transfer");
}


// ---------- 尽快把窗口放出来 ----------
// 窗口在 tauri.conf.json 里是 visible:false：主题和尺寸都恢复好之后再 show，
// 用户看到的第一帧就是画好的界面，不会先闪一块空底色。
// 放在终端初始化之前调用——xterm 那一段最费时间，没必要等它。
function revealWindow() {
  if (!bridge || revealWindow.done) return;
  revealWindow.done = true;
  bridge.invoke("window_ready", {}).catch(() => {
    /* 显示失败也别把界面卡住，用户还能从任务栏点出来 */
  });
}
requestAnimationFrame(() => requestAnimationFrame(revealWindow));
// 兜底：万一前面有异常把 rAF 链断了，1.2 秒后无论如何也把窗口放出来
setTimeout(revealWindow, 1200);

// 状态栏时钟，避免状态栏全是死文本
const clock = document.getElementById("clock");
function tick() {
  const d = new Date();
  clock.textContent = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}
tick();
setInterval(tick, 30_000);

// ---------- 终端 ----------
// ---------- 终端与标签 ----------
// 每个标签一个独立 xterm 实例，各自一个 SSH 会话；切换标签只是切换可见容器，
// 后台标签的会话仍在跑。
const termHost = document.getElementById("term");
const tabsBox = document.getElementById("tabs");
var tabs = [];
let activeId = null;
let tabSeq = 0;
let cellSeq = 0; // 分屏格子的自增号，只用来给 DOM 打标记，不参与逻辑
// term / fitAddon 已在文件顶部声明（那里要避免 TDZ），这里只做"指向当前标签"
let sessionId = null;

// 终端配色也来自 tokens.css：这里只读令牌，不再写死色值（改配色去改令牌，别改这里）
function cssToken(name) {
  const v = getComputedStyle(root).getPropertyValue(name).trim();
  return v;
}
function terminalTheme() {
  const base = {
    background: cssToken("--term-bg"),
    foreground: cssToken("--term-fg"),
    cursor: cssToken("--term-cursor"),
    selectionBackground: cssToken("--term-selection"),
    black: cssToken("--ansi-black"),
    red: cssToken("--ansi-red"),
    green: cssToken("--ansi-green"),
    yellow: cssToken("--ansi-yellow"),
    blue: cssToken("--ansi-blue"),
    magenta: cssToken("--ansi-magenta"),
    cyan: cssToken("--ansi-cyan"),
    white: cssToken("--ansi-white"),
  };
  if (readTerm() !== "custom") return base;
  const s = readScheme();
  if (!s) return base;
  return {
    ...base,
    background: s.background,
    foreground: s.foreground,
    selectionBackground: s.selectionBackground || base.selectionBackground,
    cursor: s.cursor || base.cursor,
    black: s.black, red: s.red, green: s.green, yellow: s.yellow,
    blue: s.blue, magenta: s.magenta, cyan: s.cyan, white: s.white,
    brightBlack: s.brightBlack, brightRed: s.brightRed, brightGreen: s.brightGreen,
    brightYellow: s.brightYellow, brightBlue: s.brightBlue,
    brightMagenta: s.brightMagenta, brightCyan: s.brightCyan, brightWhite: s.brightWhite,
  };
}

// ---------- 高亮 / 触发规则 ----------
// 规则只存本机（跟命令栏一样，不跟会话同步）。匹配在可见行上做：
// 文本 / 正则命中后给对应列挂 xterm decoration；提示 / 发送只对新输出触发，
// 同一规则同一行只触发一次，别让 tail -f 把提示框刷爆。
const RULES_KEY = "portio.rules";
const RULES_MAX = 40;
const RULE_ACTIONS = ["highlight", "toast", "send"];
const RULE_ACTION_NAME = { highlight: "标色", toast: "标色 + 提示", send: "标色 + 发送" };
const RULE_KINDS = ["text", "regex"];
const RULE_COLORS = {
  amber: { name: "琥珀", get bg() { return cssVar("--rule-amber-bg"); } },
  rose: { name: "玫瑰", get bg() { return cssVar("--rule-rose-bg"); } },
  green: { name: "青", get bg() { return cssVar("--rule-green-bg"); } },
  blue: { name: "蓝", get bg() { return cssVar("--rule-blue-bg"); } },
  violet: { name: "紫", get bg() { return cssVar("--rule-violet-bg"); } },
};
let ruleSeq = 0;
function newRuleId() {
  return "r" + Date.now().toString(36) + (++ruleSeq).toString(36);
}
function ruleClip(s, n) {
  const text = String(s ?? "").replace(/\s+/g, " ").trim();
  return text.length > n ? text.slice(0, n) + "…" : text;
}
function readRules() {
  let raw;
  try {
    raw = JSON.parse(localStorage.getItem(RULES_KEY) || "[]");
  } catch {
    raw = [];
  }
  if (!Array.isArray(raw)) return [];
  const out = [];
  for (const [i, r] of raw.entries()) {
    if (!r || typeof r !== "object") continue;
    const pattern = String(r.pattern || "").trim().slice(0, 200);
    if (!pattern) continue;
    const rule = {
      id: String(r.id || ("r" + i)).slice(0, 32),
      pattern,
      kind: RULE_KINDS.includes(r.kind) ? r.kind : "text",
      caseSensitive: !!r.caseSensitive,
      action: RULE_ACTIONS.includes(r.action) ? r.action : "highlight",
      color: RULE_COLORS[r.color] ? r.color : "amber",
      sendText: String(r.sendText || "{match}").slice(0, 200),
      enter: !!r.enter,
    };
    if (!ruleRegExp(rule)) continue;
    out.push(rule);
    if (out.length >= RULES_MAX) break;
  }
    return out;
}
function saveRules(list) {
  localStorage.setItem(RULES_KEY, JSON.stringify(list.slice(0, RULES_MAX)));
  refreshAllRules();
  renderRuleList();
}
function ruleRegExp(rule) {
  try {
    const body = rule.kind === "regex"
      ? rule.pattern
      : rule.pattern.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    return new RegExp(body, rule.caseSensitive ? "g" : "gi");
  } catch {
    return null;
  }
}
// 一行里所有规则的命中集合；给 decoration 与动作共用，避免跑两遍正则。
function ruleHits(text, rules = readRules()) {
  const hits = [];
  for (const rule of rules) {
    const re = ruleRegExp(rule);
    if (!re) continue;
    let m;
    re.lastIndex = 0;
    while ((m = re.exec(text))) {
      if (!m[0].length) {
        re.lastIndex++;
        if (re.lastIndex > text.length) break;
        continue;
      }
      hits.push({ rule, start: m.index, end: m.index + m[0].length, text: m[0] });
      if (hits.length > 300) return hits;
    }
  }
  return hits;
}
// xterm 的行按"格"存，不是按字符串：宽字符占两格。拼出可搜文本并记下每个字符的列。
function ruleLineText(line, cols) {
  let text = "";
  const at = [];
  for (let x = 0; x < cols; x++) {
    const cell = line.getCell(x);
    if (!cell) break;
    const chars = cell.getChars();
    if (chars) {
      for (let i = 0; i < chars.length; i++) {
        text += chars[i];
        at.push(x);
      }
    } else if ((cell.getWidth() || 1) === 1) {
      text += " ";
      at.push(x);
    }
  }
  return { text, at };
}
function disposeRuleDecor(cell) {
  for (const d of cell._ruleDecor || []) {
    try { d.deco?.dispose(); } catch {}
    try { d.marker?.dispose(); } catch {}
  }
  cell._ruleDecor = [];
}
function rulePayload(rule, match, lineText) {
  const line = String(lineText || "").replace(/\s+$/, "");
  return String(rule.sendText || "{match}")
    .replace(/\{match\}/g, () => match)
    .replace(/\{line\}/g, () => line)
    .slice(0, 400);
}
function runRuleAction(cell, rule, match, lineText) {
  if (!cell || cell.sid === null || rule.action === "highlight") return;
  const now = Date.now();
  cell._ruleCool = cell._ruleCool || {};
  if ((cell._ruleCool[rule.id] || 0) > now) return;
  if (rule.action === "toast") {
    cell._ruleCool[rule.id] = now + 1200;
    toast(`规则命中：${ruleClip(match, 72)}`);
    return;
  }
  const payload = rulePayload(rule, match, lineText);
  if (!payload) return;
  cell._ruleCool[rule.id] = now + 3000;
  invokeResult("ssh_input", { id: cell.sid, data: payload + (rule.enter ? "\r" : "") }).then(({ ok }) => {
    toast(ok ? `规则已发送：${ruleClip(payload, 52)}` : "规则发送失败，检查连接状态");
  });
}
function refreshRuleDecor(cell, triggers = false) {
  const term = cell?.term;
  if (!term || !term.buffer) return;
  disposeRuleDecor(cell);
  const rules = readRules();
  const buf = term.buffer.active;
  const absCursor = buf.baseY + buf.cursorY;
  const vTop = buf.viewportY;
  const vBottom = Math.min(buf.length - 1, vTop + term.rows - 1);
  let scanTop = vTop;
  let scanBottom = vBottom;
  if (triggers) {
    const prev = Number.isFinite(cell._ruleScanAt) ? cell._ruleScanAt : absCursor;
    scanTop = Math.max(0, Math.min(prev, absCursor) - 1, absCursor - 240);
    scanBottom = absCursor;
    cell._ruleScanAt = absCursor;
    cell._ruleFired = cell._ruleFired || new Set();
    if (cell._ruleFired.size > 1600) cell._ruleFired.clear();
  }
  if (!rules.length || scanBottom < scanTop) return;
  for (let y = scanTop; y <= scanBottom; y++) {
    const line = buf.getLine(y);
    if (!line) continue;
    const { text, at } = ruleLineText(line, term.cols);
    if (!text) continue;
    const hits = ruleHits(text, rules);
    const visible = y >= vTop && y <= vBottom;
    for (const hit of hits) {
      const startX = at[hit.start];
      if (startX === undefined) continue;
      if (visible) {
        const endX = at[Math.max(hit.start, hit.end - 1)];
        const endCell = line.getCell(endX);
        const width = Math.min(term.cols - startX, Math.max(1, endX - startX + (endCell?.getWidth() || 1)));
        if (width > 0 && typeof term.registerMarker === "function" && typeof term.registerDecoration === "function") {
          const marker = term.registerMarker(y - absCursor);
          if (marker) {
            const deco = term.registerDecoration({
              marker, x: startX, width, layer: "top",
              backgroundColor: (RULE_COLORS[hit.rule.color] || RULE_COLORS.amber).bg,
            });
            if (deco) {
              (cell._ruleDecor = cell._ruleDecor || []).push({ deco, marker });
            }
          }
        }
      }
      if (!triggers || y < scanTop || y > absCursor) continue;
      if (hit.rule.action === "highlight" || cell.sid === null) continue;
      const key = hit.rule.id + ":" + y;
      if (cell._ruleFired.has(key)) continue;
      cell._ruleFired.add(key);
      runRuleAction(cell, hit.rule, hit.text, text);
    }
  }
}
function scheduleRuleRefresh(cell, triggers = false) {
  if (!cell || !cell.term) return;
  if (triggers) cell._ruleWantTrigger = true;
  if (cell._ruleRaf) return;
  cell._ruleRaf = requestAnimationFrame(() => {
    cell._ruleRaf = null;
    const wantTrigger = !!cell._ruleWantTrigger;
    cell._ruleWantTrigger = false;
    refreshRuleDecor(cell, wantTrigger);
  });
}
function refreshAllRules() {
  for (const tab of tabs || []) {
    for (const cell of tab.cells || []) {
      cell._ruleWantTrigger = false;
      if (cell._ruleRaf) cancelAnimationFrame(cell._ruleRaf);
      cell._ruleRaf = null;
      scheduleRuleRefresh(cell, false);
    }
  }
}

// ---------- 规则面板 ----------
const ruleModal = document.getElementById("rule-modal");
const ruleList = document.getElementById("rule-list");
const ruleEmpty = document.getElementById("rule-empty");
const rulePattern = document.getElementById("rule-pattern");
const ruleSend = document.getElementById("rule-send");
const ruleSendRow = document.getElementById("rule-send-row");
const ruleCancel = document.getElementById("rule-cancel");
const ruleSaveBtn = document.getElementById("rule-save");
let ruleEditing = null;
let ruleReturnFocus = null;
let ruleForm = { kind: "text", action: "highlight", color: "amber" };
function ruleEsc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function syncRuleForm() {
  for (const b of document.querySelectorAll("#seg-rule-kind button")) {
    const on = b.dataset.v === ruleForm.kind;
    b.classList.toggle("on", on);
    b.setAttribute("aria-pressed", on ? "true" : "false");
  }
  for (const b of document.querySelectorAll("#seg-rule-action button")) {
    const on = b.dataset.v === ruleForm.action;
    b.classList.toggle("on", on);
    b.setAttribute("aria-pressed", on ? "true" : "false");
  }
  for (const b of document.querySelectorAll("#rule-colors .rule-sw")) {
    const on = b.dataset.color === ruleForm.color;
    b.classList.toggle("on", on);
    b.setAttribute("aria-pressed", on ? "true" : "false");
  }
  document.getElementById("rule-color-name").textContent = (RULE_COLORS[ruleForm.color] || RULE_COLORS.amber).name;
  ruleSendRow.hidden = ruleForm.action !== "send";
  ruleCancel.hidden = !ruleEditing;
  ruleSaveBtn.textContent = ruleEditing ? "保存修改" : "保存规则";
  document.getElementById("rule-count").textContent = `${rulePattern.value.length}/200`;
}
function resetRuleForm() {
  ruleEditing = null;
  ruleForm = { kind: "text", action: "highlight", color: "amber" };
  rulePattern.value = "";
  document.getElementById("rule-case").checked = false;
  ruleSend.value = "{match}";
  document.getElementById("rule-enter").checked = false;
  syncRuleForm();
}
function renderRuleList() {
  const list = readRules();
  ruleList.innerHTML = list.map((r) => {
    const color = RULE_COLORS[r.color] || RULE_COLORS.amber;
    const action = RULE_ACTION_NAME[r.action] || RULE_ACTION_NAME.highlight;
    return `<div class="rule-item" data-id="${ruleEsc(r.id)}">
      <span class="rule-dot" style="background:${color.bg}" title="${ruleEsc(color.name)}"></span>
      <div class="rule-main">
        <div class="rule-pat" title="${ruleEsc(r.pattern)}">${ruleEsc(r.pattern)}</div>
        <div class="rule-meta"><span class="rule-tag">${r.kind === "regex" ? "正则" : "文本"}${r.caseSensitive ? " · 区分大小写" : ""}</span><span>${ruleEsc(action)}</span></div>
      </div>
      <div class="rule-ops">
        <button class="rule-icon" type="button" data-edit="${ruleEsc(r.id)}" title="编辑" aria-label="编辑规则"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 19l1-4 9-9 4 4-9 9z"/><path d="M13 6l4 4"/></svg></button>
        <button class="rule-icon" type="button" data-del="${ruleEsc(r.id)}" title="删除" aria-label="删除规则"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 7h14M9 7V5h6v2M7 7l1 12h8l1-12"/></svg></button>
      </div>
    </div>`;
  }).join("");
  ruleEmpty.hidden = list.length > 0;
  ruleList.scrollTop = 0;
  document.getElementById("rule-sub").textContent = `${list.length} 条 · 本机保存`;
}
function openRuleModal(open, focusInput = true) {
  const wasOpen = ruleModal.classList.contains("open");
  const want = open ?? !wasOpen;
  if (want && !wasOpen) ruleReturnFocus = document.activeElement;
  ruleModal.classList.toggle("open", want);
  if (want) {
    renderRuleList();
    syncRuleForm();
    if (focusInput) setTimeout(() => rulePattern.focus(), 120);
  } else if (wasOpen && ruleReturnFocus && document.contains(ruleReturnFocus)) {
    ruleReturnFocus.focus();
  }
}
function editRule(id) {
  const r = readRules().find((x) => x.id === id);
  if (!r) return;
  ruleEditing = r.id;
  ruleForm = { kind: r.kind, action: r.action, color: r.color };
  rulePattern.value = r.pattern;
  document.getElementById("rule-case").checked = r.caseSensitive;
  ruleSend.value = r.sendText;
  document.getElementById("rule-enter").checked = r.enter;
  syncRuleForm();
  rulePattern.focus();
}
function saveRuleForm() {
  const pattern = rulePattern.value.trim();
  if (!pattern) {
    toast("先填一条要匹配的内容");
    rulePattern.focus();
    return;
  }
  const rule = {
    id: ruleEditing || newRuleId(),
    pattern,
    kind: ruleForm.kind,
    caseSensitive: document.getElementById("rule-case").checked,
    action: ruleForm.action,
    color: ruleForm.color,
    sendText: ruleSend.value.trim() || "{match}",
    enter: document.getElementById("rule-enter").checked,
  };
  if (!ruleRegExp(rule)) {
    toast("正则写不通：检查括号和转义");
    rulePattern.focus();
    return;
  }
  if (rule.action === "send" && !rule.sendText) {
    toast("发送内容不能为空");
    ruleSend.focus();
    return;
  }
  const list = readRules();
  const dup = list.find((r) => r.id !== rule.id && r.pattern === rule.pattern
    && r.kind === rule.kind && r.caseSensitive === rule.caseSensitive);
  if (dup) {
    toast("同样匹配方式和大小写已经有一条规则了");
    return;
  }
  if (!ruleEditing && list.length >= RULES_MAX) {
    toast(`最多存 ${RULES_MAX} 条规则，先删一条`);
    return;
  }
  if (ruleEditing) {
    const i = list.findIndex((r) => r.id === rule.id);
    if (i >= 0) list[i] = rule;
    else list.unshift(rule);
  } else {
    list.unshift(rule);
  }
  saveRules(list);
  toast(ruleEditing ? "规则已更新" : "规则已保存");
  resetRuleForm();
}
document.getElementById("btn-rules").addEventListener("click", () => openRuleModal(true));
document.getElementById("rule-close").addEventListener("click", () => openRuleModal(false));
ruleModal.addEventListener("click", (e) => { if (e.target === ruleModal) openRuleModal(false); });
ruleModal.addEventListener("keydown", (e) => {
  if (e.key !== "Tab") return;
  const f = [...ruleModal.querySelectorAll("button, input")]
    .filter((el) => !el.hidden && !el.disabled && el.offsetParent !== null);
  if (!f.length) return;
  const first = f[0];
  const last = f[f.length - 1];
  if (e.shiftKey && document.activeElement === first) {
    e.preventDefault();
    last.focus();
  } else if (!e.shiftKey && document.activeElement === last) {
    e.preventDefault();
    first.focus();
  }
});
rulePattern.addEventListener("input", syncRuleForm);
rulePattern.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
    e.preventDefault();
    saveRuleForm();
  }
});
document.getElementById("seg-rule-kind").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-v]");
  if (!b) return;
  ruleForm.kind = b.dataset.v;
  syncRuleForm();
});
document.getElementById("seg-rule-action").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-v]");
  if (!b) return;
  ruleForm.action = b.dataset.v;
  syncRuleForm();
  if (ruleForm.action === "send") setTimeout(() => ruleSend.focus(), 0);
});
document.getElementById("rule-colors").addEventListener("click", (e) => {
  const b = e.target.closest(".rule-sw");
  if (!b) return;
  ruleForm.color = b.dataset.color;
  syncRuleForm();
});
ruleList.addEventListener("click", (e) => {
  const edit = e.target.closest("[data-edit]");
  if (edit) return editRule(edit.dataset.edit);
  const del = e.target.closest("[data-del]");
  if (!del) return;
  const r = readRules().find((x) => x.id === del.dataset.del);
  if (!r) return;
  saveRules(readRules().filter((x) => x.id !== r.id));
  if (ruleEditing === r.id) resetRuleForm();
  toast(`已删除规则「${ruleClip(r.pattern, 40)}」`);
});
ruleCancel.addEventListener("click", resetRuleForm);
ruleSaveBtn.addEventListener("click", saveRuleForm);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && ruleModal.classList.contains("open")) {
    e.preventDefault();
    openRuleModal(false);
  }
});
// 截图用：预置三条规则并打开面板（不动真实规则，只在这个核验页里写 localStorage）
if (location.hash === "#rule-demo" || location.hash === "#rule-demo-light") {
  saveRules([
    { id: "demo1", pattern: "ERROR", kind: "text", caseSensitive: true, action: "toast", color: "rose" },
    { id: "demo2", pattern: "([0-9]{1,3}\\.){3}[0-9]{1,3}", kind: "regex", action: "highlight", color: "blue" },
    { id: "demo3", pattern: "^\\[[^]]+\\] 失败", kind: "regex", action: "send", color: "amber", sendText: "/log {line}", enter: true },
  ]);
  if (location.hash === "#rule-demo-light") applyTheme("light");
  else applyTheme("dark");
  openRuleModal(true, false);
}

// 隐藏标签里的格子等切回去时由 activateTab 再量。
function fitQuietly() {
  const tab = activeTab();
  const cells = tab ? tab.cells : [];
  for (const c of cells) {
    try {
      c.fit.fit();
    } catch (e) {
      // 容器还没布局完时 fit 会抛，这里吞掉即可，ResizeObserver 稍后会再来一次
    }
  }
  if (!cells.length && fitAddon) {
    try {
      fitAddon.fit();
    } catch (e) {
      /* 同上 */
    }
  }
}

function tabById(id) {
  return tabs.find((t) => t.id === id) ?? null;
}
function activeTab() {
  return tabById(activeId);
}
// 分屏后"当前终端"是某个标签里的某一格；这层间接让 sftp / 查找条这类只管当前格的功能不用改太多
function activeCell() {
  const tab = activeTab();
  return tab ? tab.cell : null;
}
function cellBySid(sid) {
  for (const t of tabs) for (const c of t.cells) if (c.sid === sid) return c;
  return null;
}

// ---------- 终端当前目录 ----------
// 不往 shell 里注入命令：优先吃 OSC 7，其次吃窗口标题（Ubuntu/CentOS 默认的
// `user@host: /path` 就在标题里），最后看屏幕最后几行提示符。三条都是只读，
// 不会把一条 `pwd` 打进出问题的终端里。
function cwdFromOsc7(data) {
  const s = String(data ?? "").trim();
  const m = s.match(/^file:\/\/([^/]*)(\/.*)?$/);
  if (!m) return null;
  const path = m[2] || "/";
  try {
    return decodeURIComponent(path);
  } catch {
    return path;
  }
}

function cwdFromTitle(title) {
  const s = String(title ?? "").trim();
  // 常见两种：user@host: /path 与 user@host /path；只认绝对路径或 ~ 开头，
  // 只显示 basename 的提示符宁可不认，也不猜错目录。
  const m = s.match(/^[^@\s]+@[^:\s]+:\s*(.+)$/) || s.match(/^[^@\s]+@[^:\s]+\s+(.+)$/);
  if (!m) return null;
  const p = m[1].trim();
  if (p === "~" || p.startsWith("~/") || p.startsWith("/")) return p;
  return null;
}

function cwdFromPromptText(text) {
  const s = String(text ?? "").replace(/\s+$/, "");
  if (!s) return null;
  const path = "(?:~|~\\/[^\\s]*|\\/[^\\s]*)";
  const pats = [
    new RegExp(`^[^@\\s]+@[^:\\s]+:\\s*(${path})\\s*[#$%]\\s*$`),
    new RegExp(`^\\[[^\\]]+\\s+(${path})\\]\\s*[#$%]\\s*$`),
    new RegExp(`^[^@\\s]+@[^:\\s]+\\s+(${path})\\s*[#$%]\\s*$`),
  ];
  for (const re of pats) {
    const m = s.match(re);
    if (m) return m[1];
  }
  return null;
}

function resolveTermCwd(raw, home) {
  const p = String(raw ?? "").trim();
  if (!p) return null;
  if (p === "~") return home || null;
  if (p.startsWith("~/")) return home ? `${home.replace(/\/+$/, "")}${p.slice(1)}` : null;
  return p;
}

function syncTermDirButton() {
  const btn = document.getElementById("btn-term-dir");
  if (!btn) return;
  const cell = activeCell();
  const cwd = cell ? resolveTermCwd(cell.cwdRaw, cell.home) : null;
  btn.disabled = !cell || cell.sid === null;
  const label = cwd ? `跳到终端当前目录：${cwd}` : "跳到终端当前目录";
  btn.title = label;
  btn.setAttribute("aria-label", label);
}

function setCellCwd(cell, raw) {
  if (!cell || !raw) return;
  const p = String(raw).trim();
  if (!p) return;
  cell.cwdRaw = p;
  const resolved = resolveTermCwd(p, cell.home);
  if (!resolved) return;
  if (cell.cwd === resolved) return;
  cell.cwd = resolved;
  if (activeCell() === cell) syncTermDirButton();
}

function setCellHome(cell, home) {
  if (!cell || !home) return;
  cell.home = String(home);
  cell.tab.home = cell.home;
  if (cell.cwdRaw) {
    const resolved = resolveTermCwd(cell.cwdRaw, cell.home);
    if (resolved) cell.cwd = resolved;
  }
  if (activeCell() === cell) syncTermDirButton();
}

function readPromptCwd(cell) {
  const t = cell?.term;
  if (!t) return null;
  const base = t.buffer.active.baseY;
  const y = t.buffer.active.cursorY;
  for (let i = 0; i < 4; i += 1) {
    const line = t.buffer.active.getLine(base + y - i);
    if (!line) continue;
    const p = cwdFromPromptText(line.translateToString(true));
    if (p) return p;
  }
  return null;
}

function renderTabs() {
  tabsBox.textContent = "";
  for (const t of tabs) {
    const el = document.createElement("div");
    el.className = "tab" + (t.id === activeId ? " active" : "");
    el.title = t.title;
    const name = document.createElement("span");
    name.className = "name";
    name.textContent = t.title;
    el.append(name);
    // 只剩一个标签时不给关闭按钮，避免误关成空窗口
    if (tabs.length > 1) {
      const x = document.createElement("span");
      x.className = "x";
      x.innerHTML = ICO_CLOSE;
      x.title = "关闭标签";
      x.addEventListener("click", (ev) => {
        ev.stopPropagation();
        closeTab(t.id);
      });
      el.append(x);
    }
    el.addEventListener("click", () => activateTab(t.id));
    // 标签右键：关掉这一个、关掉其它的、复制标题
    el.addEventListener("contextmenu", (ev) => {
      ev.preventDefault();
      showCtx(ev.clientX, ev.clientY, [
        { label: "关闭", hint: "Ctrl+W", run: () => closeTab(t.id) },
        {
          label: "关闭其它标签",
          hint: `${tabs.length - 1} 个`,
          disabled: tabs.length < 2,
          run: () => {
            for (const other of [...tabs]) if (other.id !== t.id) closeTab(other.id);
            activateTab(t.id);
          },
        },
        { sep: true },
        { label: "复制标题", run: () => copyText(t.title) },
      ]);
    });
    tabsBox.append(el);
  }
}

function activateTab(id) {
  const tab = tabById(id);
  if (!tab) return;
  activeId = id;
  for (const t of tabs) t.stage.classList.toggle("on", t.id === id);
  syncActiveCell(tab);
  // 切标签就收起查找条：命中的行号属于上一个标签的 buffer，留着会指错地方
  if (findBar && !findBar.hidden) findToggle(false);
  renderTabs();
  // 容器刚变可见，等一帧再量尺寸，否则 cols/rows 会算成 0
  setTimeout(() => {
    fitQuietly();
    if (tab.cell) tab.cell.term.focus();
    syncBookmarkButton();
  }, 0);
}

// 标题条右侧那串 80×24 是当前格的实时尺寸：分屏后每格列数不同，写死会骗人
function updateDims() {
  const el = document.getElementById("term-dims");
  if (el && term) el.textContent = `${term.cols}×${term.rows}`;
}

// 把"当前终端"三个全局变量指到标签里的当前格，并标出焦点框
function syncActiveCell(tab) {
  const cell = tab.cell;
  if (!cell) return;
  term = cell.term;
  fitAddon = cell.fit;
  sessionId = cell.sid;
  for (const c of tab.cells) c.el.classList.toggle("focus", c === cell);
  updateDims();
  syncForwardButton();
  syncTermDirButton();
  if (document.getElementById("forward-modal")?.classList.contains("open")) refreshForwardList();
}

// 一格里放一套终端：自己一个 xterm 实例、自己的 fit、自己的会话 id
function makeCell(tab, sid = null) {
  const cellId = ++cellSeq;
  const el = document.createElement("div");
  el.className = "term-cell";
  el.dataset.cell = String(cellId);
  tab.grid.appendChild(el);
  const t = new Terminal({
    fontFamily: termFont(),
    fontSize: readFontSize(),
    lineHeight: 1.65,
    cursorBlink: true,
    scrollback: readScrollback(),
    theme: terminalTheme(),
    allowProposedApi: true,
  });
  const fit = new FitAddon.FitAddon();
  t.loadAddon(fit);
  t.open(el);
  const cell = { id: cellId, el, term: t, fit, sid, tab, cwd: null, cwdRaw: null, home: tab.home ?? null };
  tab.cells.push(cell);
  // 目录跟踪全部是旁路：OSC 7 与标题只更新 cell，不给 shell 发送任何字符。
  try {
    t.parser.registerOscHandler(7, (data) => {
      const p = cwdFromOsc7(data);
      if (p) setCellCwd(cell, p);
      return true;
    });
  } catch {
    // 旧版 xterm 没有 parser API 时退回标题 + 提示符
  }
  t.onTitleChange((title) => {
    const p = cwdFromTitle(title);
    if (p) setCellCwd(cell, p);
  });
  // Ctrl+F 归查找条；复制 / 粘贴按键统一走 clipboardAction（纯函数，见文件末尾，供 #clip-test 自检）。
  // 注意：这个 handler 依赖 cell，必须等 cell 建好再挂。
  t.attachCustomKeyEventHandler((ev) => {
    if (ev.type !== "keydown") return true;
    if (ev.ctrlKey && !ev.altKey && ev.key.toLowerCase() === "f") return false;
    if (ev.ctrlKey && ev.shiftKey && !ev.altKey) {
      const k = ev.key.toLowerCase();
      if (k === "b") { toggleBroadcast(); return false; }
      if (k === "k") { toggleCmdbar(); return false; }
      if (k === "r" || k === "h") { openHist(); return false; }
    }
    const act = clipboardAction(
      { ctrl: ev.ctrlKey, shift: ev.shiftKey, alt: ev.altKey, key: ev.key },
      t.hasSelection()
    );
    if (act === "copy") {
      copySelection(cell);
      return false;
    }
    if (act === "paste") {
      pasteInto(cell);
      return false;
    }
    return true;
  });
  // 回调绑定到自己的格子，避免后台格子的输入发到别的会话
  t.onData((data) => {
    // 录制中的按键先记到脚本里，再照常发给会话
    recordComposeInput(data, cell);
    // 同步输入开着就把这一下键发给所有已连接的会话；没开就只发本格
    for (const c of inputTargets(cell)) call("ssh_input", { id: c.sid, data });
    trackLine(cell, data);
  });
  t.onResize(({ cols, rows }) => {
    if (cell.sid !== null) call("ssh_resize", { id: cell.sid, cols, rows });
    if (cell.tab.cell === cell) updateDims();
    scheduleRuleRefresh(cell, false);
  });
  // 高亮跟着真实输出走；滚动只重挂可见行，不重放触发动作
  t.onWriteParsed(() => {
    const p = readPromptCwd(cell);
    if (p) setCellCwd(cell, p);
    scheduleRuleRefresh(cell, true);
  });
  t.onScroll(() => scheduleRuleRefresh(cell, false));
  // 点一下就把焦点挪到这格（多格的时候必须能看见自己正在敲哪一格）
  el.addEventListener("mousedown", () => setActiveCell(tab, cell));
  // 终端右键：复制、粘贴、清屏——鼠标党不用记 Ctrl+Shift+V 也能干活
  el.addEventListener("contextmenu", (ev) => {
    ev.preventDefault();
    setActiveCell(tab, cell);
    const picked = t.getSelection();
    showCtx(ev.clientX, ev.clientY, [
      {
        label: "复制选中",
        hint: picked ? "Ctrl+Shift+C" : "无选中",
        disabled: !picked,
        run: () => copySelection(cell),
      },
      { label: "粘贴", hint: "Ctrl+V", run: () => pasteInto(cell) },
      { label: "全选", hint: "Ctrl+A", run: () => t.selectAll() },
      { sep: true },
      { label: "清屏", hint: "Ctrl+L", run: () => sendRaw(cell, "\f") },
      { label: "清空滚动缓冲", run: () => t.clear() },
      { sep: true },
      {
        label: "竖分一格",
        hint: "Ctrl+Shift+D",
        disabled: !canSplit(tab, "v"),
        run: () => splitTab(tab, "v"),
      },
      {
        label: "横分一格",
        hint: "Ctrl+Shift+E",
        disabled: !canSplit(tab, "h"),
        run: () => splitTab(tab, "h"),
      },
      {
        label: "关闭这一格",
        hint: "Ctrl+Shift+W",
        disabled: tab.cells.length < 2,
        run: () => closeCell(tab, cell),
      },
    ]);
  });
  // 规则只重放"以后的新输出"：建格那一刻把水位落在当前光标行
  cell._ruleScanAt = t.buffer.active.baseY + t.buffer.active.cursorY;
  scheduleRuleRefresh(cell, false);
  return cell;
}

function setActiveCell(tab, cell) {
  if (!tab.cells.includes(cell)) return;
  tab.cell = cell;
  if (tab.id === activeId) syncActiveCell(tab);
  // 查找条开着的时候换格：那些命中行号属于上一格的 buffer，不重扫就会在**这一格**的错行上高亮，
  // 计数也还是上一格的（用户看到"有计数、地方不对"）。重扫一遍，顺手把上一格的高亮收掉。
  if (findBar && !findBar.hidden && findHits.term !== term) {
    if (findHits.term) findHits.term.clearSelection();
    if (findHits.q) findRefresh();
    else findHits.term = null;
  }
  cell.term.focus();
}

// 格子数只走 1 → 2 → 4 三档：分一次变两格，再分一次直接补满四格。
// 不做 3 格是因为网格里会留一个空洞（2×2 只放三格），比"少一格"更难看。
function canSplit(tab) {
  return tab.cells.length < 4;
}
// 格间把手把鼠标位置翻成百分比（规范 #30a：夹在 25%–75%，双击回 50/50）。
// 纯函数，便于自检直接喂数字；size 为 0（还没量出尺寸）时回 50，不写 NaN 进模板。
function paneRatioPct(pos, start, size) {
  if (!(size > 0)) return 50;
  const pct = ((pos - start) / size) * 100;
  return Math.round(Math.max(25, Math.min(75, pct)) * 10) / 10;
}
function setPaneRatio(tab, axis, pct) {
  const key = axis === "v" ? "col" : "row";
  tab.paneRatio[key] = Math.round(Math.max(25, Math.min(75, pct)) * 10) / 10;
  tab.grid.style.setProperty(axis === "v" ? "--pane-col" : "--pane-row", `${tab.paneRatio[key]}%`);
}
function applyGrid(tab) {
  const g = tab.gridTemplate;
  const ratio = tab.paneRatio || { col: 50, row: 50 };
  tab.grid.style.setProperty("--pane-col", `${ratio.col}%`);
  tab.grid.style.setProperty("--pane-row", `${ratio.row}%`);
  tab.grid.style.gridTemplateColumns = g.cols === 2 ? `var(--pane-col) 1fr` : "1fr";
  tab.grid.style.gridTemplateRows = g.rows === 2 ? `var(--pane-row) 1fr` : "1fr";
  const n = tab.cells.length;
  tab.grid.classList.toggle("multi", n > 1);
  // 三格时第一格纵向占满左列，否则 2×2 网格里会空出一个洞
  tab.grid.classList.toggle("tri", n === 3);
  tab.grid.classList.toggle("cols2", g.cols === 2);
  tab.grid.classList.toggle("rows2", g.rows === 2);
}
// 格间把手：按下锁住这一根，拖动只改当前标签的比例，松手再统一 fit。
// 不落盘：规范写明「比例只属于当前标签」，重开应用回等分。
function bindPaneHandle(tab, axis) {
  const h = tab.grid.querySelector(`.pane-handle.${axis}`);
  if (!h) return;
  let raf = 0;
  const refit = () => {
    if (raf) return;
    raf = requestAnimationFrame(() => {
      raf = 0;
      fitQuietly();
    });
  };
  const move = (ev) => {
    const r = tab.grid.getBoundingClientRect();
    const pct = axis === "v"
      ? paneRatioPct(ev.clientX, r.left, r.width)
      : paneRatioPct(ev.clientY, r.top, r.height);
    setPaneRatio(tab, axis, pct);
    refit();
  };
  h.addEventListener("pointerdown", (ev) => {
    if (ev.button !== 0) return;
    ev.preventDefault();
    ev.stopPropagation();
    h.classList.add("dragging");
    tab.grid.classList.add("pane-drag");
    try {
      h.setPointerCapture(ev.pointerId);
    } catch {
      // 合成事件没有活动指针时拿不到 capture，拖动逻辑仍靠下面的 move / up 兜住
    }
    const done = () => {
      h.classList.remove("dragging");
      tab.grid.classList.remove("pane-drag");
      h.removeEventListener("pointermove", move);
      h.removeEventListener("pointerup", done);
      h.removeEventListener("pointercancel", done);
      fitQuietly();
    };
    h.addEventListener("pointermove", move);
    h.addEventListener("pointerup", done);
    h.addEventListener("pointercancel", done);
  });
  h.addEventListener("dblclick", (ev) => {
    ev.preventDefault();
    setPaneRatio(tab, axis, 50);
    fitQuietly();
  });
  // 键盘也能走：方向键每次 2%，回车 / 空格回等分（与双击同一口径）
  h.addEventListener("keydown", (ev) => {
    const cur = tab.paneRatio[axis === "v" ? "col" : "row"];
    const less = axis === "v" ? ev.key === "ArrowLeft" : ev.key === "ArrowUp";
    const more = axis === "v" ? ev.key === "ArrowRight" : ev.key === "ArrowDown";
    if (less || more) {
      ev.preventDefault();
      setPaneRatio(tab, axis, cur + (more ? 2 : -2));
      fitQuietly();
    } else if (ev.key === "Enter" || ev.key === " ") {
      ev.preventDefault();
      setPaneRatio(tab, axis, 50);
      fitQuietly();
    }
  });
}
function splitTab(tab, dir) {
  if (!canSplit(tab)) return toast("最多四格；要更多终端就开新标签");
  const before = tab.cells.length;
  // 两格再分一次 = 补满四格；一格时按方向决定是左右还是上下
  const target = before === 1 ? 2 : 4;
  tab.gridTemplate =
    before === 1 ? { cols: dir === "v" ? 2 : 1, rows: dir === "v" ? 1 : 2 } : { cols: 2, rows: 2 };
  applyGrid(tab);
  const fresh = [];
  while (tab.cells.length < target) fresh.push(makeCell(tab));
  applyGrid(tab);
  const last = fresh[fresh.length - 1] ?? null;
  setActiveCell(tab, last);
  // 新建的格子刚 open 时尺寸还是 0，这时候写进去的字会被终端丢掉；
  // 等一帧、量完尺寸再写，字一定落得上。
  requestAnimationFrame(() => {
    fitQuietly();
    for (const c of fresh) {
      if (tab.spec) continue; // 连主机的格子等通道建好再写自己的横幅
      c.term.write("\x1b[2m—— 新的一格（本地，未连接）——\x1b[0m\r\n");
    }
  });
  // 已连接的标签里新开格子：每格一条通道，不能两格抢同一个 PTY（两边会互相抢输入）
  if (tab.spec) for (const c of fresh) openCellChannel(tab, c);
  return last;
}

// 给分屏出来的格子单独建一条 SSH 通道：口令只能从加密凭据里取（不弹第二个密码框）
async function openCellChannel(tab, cell) {
  if (!bridge || !tab.spec) return;
  const spec = tab.spec;
  const key = credKey(spec.user, spec.host, spec.port);
  let password = null;
  if (spec.auth === "password") {
    password = await credPeek(key);
    if (!password) {
      cell.term.write(
        "\x1b[33m这格没能连上：本机没存这台主机的口令。\x1b[0m\r\n" +
          "先在主格重新连一次并勾上「记住口令」，之后分屏出来的格子会自动接上。\r\n"
      );
      return;
    }
  }
  try {
    // 握手回调用的 Channel 必须真给一个：Tauri 按通道 ID 反序列化参数，
    // 传 null 会让整条命令在参数校验阶段就被拒，这一格必然连不上。
    // 分屏格子不显示指纹提示，回调留空操作即可。
    const handoff = new window.__TAURI__.core.Channel();
    handoff.onmessage = () => {};
    const id = await bridge.invoke("ssh_connect", {
      host: spec.host,
      port: Number(spec.port ?? 22) || 22,
      user: spec.user,
      password,
      keyfile: spec.auth === "key" ? String(spec.keyfile ?? "") : null,
      jump: spec.jump ?? null,
      cols: cell.term.cols,
      rows: cell.term.rows,
      onHandshake: handoff,
    });
    cell.sid = id;
    cell.term.write(`\r\n\x1b[2m—— 新的一格：${spec.user}@${spec.host}:${spec.port} ——\x1b[0m\r\n`);
    const home = await call("sftp_home", { id });
    if (home) setCellHome(cell, home);
    renderTabs();
    if (tab.id === activeId) sessionId = tab.cell.sid;
  } catch (err) {
    const raw = String(err);
    cell.term.write(
      `\r\n\x1b[31m这格连不上：${raw.includes("HOSTKEY_CHANGED") ? "主机指纹变了，去设置里确认后再连" : explainError("ssh_connect", raw)}\x1b[0m\r\n`
    );
  }
}

function closeCell(tab, cell) {
  if (tab.cells.length < 2) return;
  const idx = tab.cells.indexOf(cell);
  if (idx < 0) return;
  if (cell.sid !== null) call("ssh_disconnect", { id: cell.sid });
  cell.term.dispose();
  cell.el.remove();
  tab.cells.splice(idx, 1);
  // 关完按剩下的格数重排：1 格回单屏、2 格左右并排、3 格回到"左高右两格"
  const n = tab.cells.length;
  tab.gridTemplate = n === 1 ? { cols: 1, rows: 1 } : n === 2 ? { cols: 2, rows: 1 } : { cols: 2, rows: 2 };
  const next = tab.cells[Math.min(idx, tab.cells.length - 1)];
  tab.cell = next;
  applyGrid(tab);
  if (tab.id === activeId) syncActiveCell(tab);
  requestAnimationFrame(() => {
    fitQuietly();
    next.term.focus();
  });
}

function createTab(title, sid = null) {
  const id = ++tabSeq;
  const stage = document.createElement("div");
  stage.className = "term-pane";
  stage.dataset.id = String(id);
  const grid = document.createElement("div");
  grid.className = "panes-grid";
  // 两根把手常驻在网格里，显示与否交给 .cols2 / .rows2（绝对定位，不占格子）
  for (const axis of ["v", "h"]) {
    const h = document.createElement("div");
    h.className = `pane-handle ${axis}`;
    h.tabIndex = 0;
    h.setAttribute("role", "separator");
    h.setAttribute("aria-orientation", axis === "v" ? "vertical" : "horizontal");
    h.title = axis === "v" ? "拖动调整左右两格宽度，双击回等分" : "拖动调整上下两格高度，双击回等分";
    grid.appendChild(h);
  }
  stage.appendChild(grid);
  termHost.insertBefore(stage, findBar ?? null);
  const tab = {
    id,
    title,
    stage,
    grid,
    gridTemplate: { cols: 1, rows: 1 },
    paneRatio: { col: 50, row: 50 },
    cells: [],
    cell: null,
    spec: null, // 怎么连的（分屏时要用同一套参数再建一条通道）
  };
  bindPaneHandle(tab, "v");
  bindPaneHandle(tab, "h");
  tabs.push(tab);
  tab.cell = makeCell(tab, sid);
  applyGrid(tab);
  activateTab(id);
  return tab;
}

// 往会话里塞原始控制字符：本地格子没有会话，就写到终端自己身上
function sendRaw(cell, data) {
  for (const c of inputTargets(cell)) {
    if (c.sid !== null) call("ssh_input", { id: c.sid, data });
    else c.term.write(String(data).replace("\f", ""));
  }
}

// 键盘 → 剪贴板动作的映射。纯函数，`#clip-test` 直接用它做自检，不靠模拟键盘事件。
// 返回 "copy" / "paste" / null（null = 不拦，按键照常发给远端）
function clipboardAction(mods, hasSelection) {
  if (mods.alt) return null; // Ctrl+Alt+X 留给应用快捷键（全屏 / 折叠面板等）
  const k = String(mods.key || "").toLowerCase();
  if (mods.ctrl && mods.shift && k === "c") return "copy"; // 显式复制
  if (mods.ctrl && !mods.shift && k === "insert") return "copy";
  // Ctrl+C：有选中才当复制；没选中就照常发 ^C，别让中断失效
  if (mods.ctrl && !mods.shift && k === "c") return hasSelection ? "copy" : null;
  if (mods.ctrl && k === "v") return "paste"; // Ctrl+V 与 Ctrl+Shift+V 都是粘贴
  if (mods.shift && !mods.ctrl && k === "insert") return "paste";
  return null;
}

// 复制当前格选中的文字
async function copySelection(cell) {
  const text = cell.term.getSelection();
  if (!text) return toast("没有选中内容：先用鼠标拖选一段");
  try {
    await navigator.clipboard.writeText(text);
    cell.term.clearSelection();
    toast(`已复制 ${text.length} 字符`);
  } catch {
    toast("复制失败：剪贴板不可用");
  }
}

async function pasteInto(cell) {
  try {
    const text = await navigator.clipboard.readText();
    if (!text) return;
    for (const c of inputTargets(cell)) {
      if (c.sid !== null) call("ssh_input", { id: c.sid, data: text });
      else c.term.write(text);
    }
    if (text.replace(/[\r\n]+$/, "").split(/\r?\n/).length === 1) pushHistory(text);
    cell.term.focus();
    // 多行粘贴会一次执行完，给一句提示，但不阻断（命令行里本来就是这么用的）
    const lines = text.replace(/[\r\n]+$/, "").split(/\r?\n/).length;
    if (lines > 2) toast(`已粘贴 ${lines} 行：多行会一次性送下去，看清楚再回车`);
  } catch {
    toast("剪贴板读不出来，检查系统的剪贴板权限");
  }
}

// ---------- 终端侧肌肉记忆：同步输入 / 快捷命令栏 / 命令历史 ----------
// 这三条在 Xshell 里是"不用想就会按"的东西：Send to all sessions、Quick Command、历史。
// 之前一条都没有，于是开两格连着两台机，同一句命令要手打两遍。
const QUICK_KEY = "portio.quick";
const HIST_KEY = "portio.hist";

function readStoreList(key) {
  try {
    const v = JSON.parse(localStorage.getItem(key) || "[]");
    return Array.isArray(v) ? v : [];
  } catch {
    return [];
  }
}
function quickList() {
  return readStoreList(QUICK_KEY).filter((q) => q && typeof q.cmd === "string" && q.cmd.trim());
}
function saveQuick(list) {
  try {
    localStorage.setItem(QUICK_KEY, JSON.stringify(list.slice(0, 40)));
  } catch {}
  renderQuick();
}
function histList() {
  return readStoreList(HIST_KEY).filter((x) => typeof x === "string" && x.trim());
}
// 同一句连敲两次只留一条；最近的在最上面，和 shell 里 ↑ 的习惯一致。
function pushHistory(line) {
  const text = String(line || "").trim();
  if (!text || text.length > 300) return false;
  const h = histList();
  if (h[0] === text) return false;
  const rest = h.filter((x) => x !== text);
  rest.unshift(text);
  try {
    localStorage.setItem(HIST_KEY, JSON.stringify(rest.slice(0, 80)));
  } catch {}
  renderHist();
  return true;
}

let broadcast = false;
function connectedCells() {
  const out = [];
  for (const t of tabs) for (const c of t.cells) if (c.sid !== null) out.push(c);
  return out;
}
// 该发给谁：同步输入开着且至少两格连着，就发给所有会话（同一个会话只发一次，避免重复字符）。
function inputTargets(cell) {
  const all = connectedCells();
  if (!broadcast || all.length < 2) return cell && cell.sid !== null ? [cell] : [];
  const ids = new Set();
  const out = [];
  for (const c of all) {
    if (ids.has(c.sid)) continue;
    ids.add(c.sid);
    out.push(c);
  }
  return out;
}
function setBroadcast(on) {
  broadcast = !!on;
  const btn = document.getElementById("btn-sync");
  if (btn) {
    btn.classList.toggle("on", broadcast);
    btn.setAttribute("aria-pressed", broadcast ? "true" : "false");
  }
  if (broadcast) toast(`同步输入已开：${connectedCells().length} 个会话一起敲（Ctrl+Shift+B 关掉）`);
}
function toggleBroadcast() {
  if (!broadcast && connectedCells().length < 2) {
    toast("要两格以上已连接的会话才谈得上同步：先分屏，或再开一个标签连上");
    return;
  }
  setBroadcast(!broadcast);
}

// 命令历史只认"整行敲完"：回车入栈、退格擦一个、Ctrl+C / Ctrl+U 作废当前行。
// 方向键之类的转义序列先剥掉，不然会在历史里留下 "[A" 这种碎片。
const lineBuf = new Map();
function trackLine(cell, data) {
  if (!cell || cell.sid === null) return;
  const clean = String(data)
    .replace(/\x1b\[[0-9;?]*[ -/]*[@-~]/g, "")
    .replace(/\x1b./g, "");
  let buf = lineBuf.get(cell.id) || "";
  for (const ch of clean) {
    if (ch === "\r" || ch === "\n") {
      if (buf.trim()) pushHistory(buf);
      buf = "";
    } else if (ch === "\x7f" || ch === "\b") {
      buf = buf.slice(0, -1);
    } else if (ch === "\x03" || ch === "\x15") {
      buf = "";
    } else if (ch >= " ") {
      buf += ch;
    }
  }
  lineBuf.set(cell.id, buf.slice(-400));
}

// 发一整条命令：默认带回车；同步输入开着时一次发给所有会话。
function sendCommand(text, opts = {}) {
  const cmd = String(text ?? "");
  const cell = opts.cell || activeCell();
  const enter = opts.enter !== false;
  const targets = opts.targets || inputTargets(cell);
  for (const c of targets) {
    if (c.sid !== null) call("ssh_input", { id: c.sid, data: cmd + (enter ? "\r" : "") });
    else if (enter) c.term.write(cmd + "\r\n");
  }
  if (enter && cmd.trim()) pushHistory(cmd);
  return targets.length;
}

function renderQuick() {
  const box = document.getElementById("cmd-chips");
  if (!box) return;
  box.textContent = "";
  const list = quickList();
  if (!list.length) {
    const s = document.createElement("span");
    s.className = "empty";
    s.textContent = "还没有快捷命令。点「＋ 新增」把常敲的存下来（查负载、重载服务、看日志都行）";
    box.appendChild(s);
    return;
  }
  list.forEach((q, i) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "chip";
    b.textContent = q.name || q.cmd;
    b.title = `${q.name ? q.name + " · " : ""}${q.cmd}（点=发送并回车，Shift+点=只插入）`;
    b.addEventListener("click", (ev) => {
      if (ev.shiftKey) {
        sendCommand(q.cmd, { enter: false });
        toast("已插入，回车自己按");
      } else {
        const n = sendCommand(q.cmd);
        if (n > 1) toast(`已发到 ${n} 个会话`);
      }
      const c = activeCell();
      if (c) c.term.focus();
    });
    b.addEventListener("contextmenu", (ev) => {
      ev.preventDefault();
      showCtx(ev.clientX, ev.clientY, [
        { label: "编辑这条", run: () => openQuickForm(i) },
        {
          label: "删掉这条",
          run: () => {
            const l = quickList();
            l.splice(i, 1);
            saveQuick(l);
          },
        },
      ]);
    });
    box.appendChild(b);
  });
}

let qcIndex = null;
function openQuickForm(i) {
  qcIndex = typeof i === "number" ? i : null;
  const list = quickList();
  const q = qcIndex === null ? null : list[qcIndex];
  document.getElementById("qc-name").value = q ? q.name || "" : "";
  document.getElementById("qc-cmd").value = q ? q.cmd || "" : "";
  document.getElementById("qc").hidden = false;
  document.getElementById("qc-cmd").focus();
}
function closeQuickForm() {
  const box = document.getElementById("qc");
  if (box) box.hidden = true;
  qcIndex = null;
}
function saveQuickForm() {
  const name = document.getElementById("qc-name").value.trim();
  const cmd = document.getElementById("qc-cmd").value.trim();
  if (!cmd) {
    toast("命令不能空：只想起个名字不写命令，那点下去也没东西可发");
    return;
  }
  const list = quickList();
  if (qcIndex !== null && list[qcIndex]) list[qcIndex] = { name, cmd };
  else list.push({ name, cmd });
  saveQuick(list);
  closeQuickForm();
  toast(quickList().length > 1 ? `已存进命令栏（${quickList().length} 条）` : "已存进命令栏");
}

// 命令历史浮层：过滤 + ↑↓ 选条 + Enter 发送，点一下是插入（自己再敲回车）。
let histOpen = false;
let histPick = 0;
let histItems = [];
function renderHist() {
  const box = document.getElementById("hist-list");
  if (!box || !histOpen) return;
  const inp = document.getElementById("hist-q");
  const q = (inp ? inp.value : "").trim().toLowerCase();
  const all = histList();
  histItems = q ? all.filter((x) => x.toLowerCase().includes(q)) : all;
  box.textContent = "";
  if (!histItems.length) {
    const s = document.createElement("span");
    s.className = "empty";
    s.textContent = q ? "没有匹配的命令" : "这份历史还是空的：在这几格敲过的整行命令，回车就记下来";
    box.appendChild(s);
    return;
  }
  histItems.forEach((cmd, i) => {
    const row = document.createElement("div");
    row.className = "hist-row" + (i === histPick ? " on" : "");
    const n = document.createElement("span");
    n.className = "n";
    n.textContent = String(i + 1);
    const t = document.createElement("span");
    t.className = "t";
    t.textContent = cmd;
    row.append(n, t);
    row.addEventListener("click", () => pickHist(i, false));
    box.appendChild(row);
  });
}
function pickHist(i, send) {
  const cmd = histItems[i];
  if (!cmd) return;
  if (send) {
    sendCommand(cmd);
    closeHist();
  } else {
    sendCommand(cmd, { enter: false });
    closeHist();
    toast("已插入，回车自己按");
  }
}
function openHist() {
  const box = document.getElementById("hist");
  if (!box) return;
  histOpen = true;
  histPick = 0;
  box.hidden = false;
  const q = document.getElementById("hist-q");
  if (q) q.value = "";
  renderHist();
  if (q) q.focus();
}
function closeHist() {
  histOpen = false;
  const box = document.getElementById("hist");
  if (box) box.hidden = true;
  const c = activeCell();
  if (c) c.term.focus();
}
function histMove(step) {
  if (!histItems.length) return;
  histPick = Math.max(0, Math.min(histItems.length - 1, histPick + step));
  renderHist();
  const on = document.querySelector("#hist-list .hist-row.on");
  if (on && on.scrollIntoView) on.scrollIntoView({ block: "nearest" });
}

function toggleCmdbar(force) {
  const bar = document.getElementById("cmdbar");
  const btn = document.getElementById("btn-cmdbar");
  if (!bar) return;
  const open = typeof force === "boolean" ? force : bar.hidden;
  bar.hidden = !open;
  if (btn) {
    btn.classList.toggle("on", open);
    btn.setAttribute("aria-pressed", open ? "true" : "false");
  }
  renderQuick();
  if (open) {
    const c = activeCell();
    if (c) c.term.focus();
  }
  requestAnimationFrame(() => fitQuietly());
}

// ---------- 主机密钥变了：当场给按钮，不给人指路 ----------
let hostkeyTrust = null;

function showHostkeyPrompt(where, previous, current, onTrust) {
  const box = document.getElementById("hk");
  if (!box) return;
  hostkeyTrust = onTrust || null;
  const where_ = document.getElementById("hk-where");
  const prev = document.getElementById("hk-prev");
  const cur = document.getElementById("hk-cur");
  if (where_) where_.textContent = where;
  if (prev) prev.textContent = previous || "（没有记录）";
  if (cur) cur.textContent = current || "（没拿到）";
  box.hidden = false;
  const trust = document.getElementById("hk-trust");
  if (trust) trust.focus();
}

function closeHostkeyPrompt() {
  const box = document.getElementById("hk");
  if (box) box.hidden = true;
  hostkeyTrust = null;
}

/// 把本次指纹写进 known_hosts。成了返回 true，调用方据此决定要不要立刻重连。
async function trustHostKey(host, port, current) {
  const r = await invokeResult("hosts_trust", { host, port, fingerprint: current });
  if (!r.ok) {
    toast(`记新指纹失败：${explainError("unknown", String(r.err))}`);
    return false;
  }
  toast("已记下新指纹，正在重连");
  return true;
}

function initHostkey() {
  const trust = document.getElementById("hk-trust");
  const cancel = document.getElementById("hk-cancel");
  if (trust) {
    trust.addEventListener("click", async () => {
      const fn = hostkeyTrust;
      closeHostkeyPrompt();
      if (fn) await fn();
    });
  }
  if (cancel) cancel.addEventListener("click", () => closeHostkeyPrompt());
  const box = document.getElementById("hk");
  if (box) {
    box.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") {
        ev.preventDefault();
        closeHostkeyPrompt();
      }
    });
  }
}

function initCmdbar() {
  renderQuick();
  const sync = document.getElementById("btn-sync");
  if (sync) sync.addEventListener("click", () => toggleBroadcast());
  const bar = document.getElementById("btn-cmdbar");
  if (bar) bar.addEventListener("click", () => toggleCmdbar());
  const add = document.getElementById("cmd-add");
  if (add) add.addEventListener("click", () => openQuickForm(null));
  const hist = document.getElementById("cmd-hist");
  if (hist) hist.addEventListener("click", () => openHist());
  const ok = document.getElementById("qc-ok");
  if (ok) ok.addEventListener("click", () => saveQuickForm());
  const cancel = document.getElementById("qc-cancel");
  if (cancel) cancel.addEventListener("click", () => closeQuickForm());
  for (const id of ["qc-name", "qc-cmd"]) {
    const inp = document.getElementById(id);
    if (!inp) continue;
    inp.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        saveQuickForm();
      } else if (ev.key === "Escape") {
        ev.preventDefault();
        closeQuickForm();
      }
    });
  }
  const closeBtn = document.getElementById("hist-close");
  if (closeBtn) closeBtn.addEventListener("click", () => closeHist());
  const q = document.getElementById("hist-q");
  if (q) {
    q.addEventListener("input", () => {
      histPick = 0;
      renderHist();
    });
    q.addEventListener("keydown", (ev) => {
      if (ev.key === "ArrowDown") {
        ev.preventDefault();
        histMove(1);
      } else if (ev.key === "ArrowUp") {
        ev.preventDefault();
        histMove(-1);
      } else if (ev.key === "Enter") {
        ev.preventDefault();
        pickHist(histPick, true);
      } else if (ev.key === "Escape") {
        ev.preventDefault();
        closeHist();
      }
    });
  }
}


function closeTab(id) {
  const idx = tabs.findIndex((t) => t.id === id);
  if (idx < 0) return;
  const tab = tabs[idx];
  // 一个标签里可能有好几格，每格都要断干净、各自 dispose
  for (const c of tab.cells) {
    if (c.sid !== null) call("ssh_disconnect", { id: c.sid });
    c.term.dispose();
  }
  tab.stage.remove();
  tabs.splice(idx, 1);
  if (tabs.length === 0) {
    createLocalTab();
    return;
  }
  if (activeId === id) {
    // 与 core 里的规则保持一致：先右邻、没有才左邻
    activateTab(tabs[Math.min(idx, tabs.length - 1)].id);
  } else {
    renderTabs();
  }
}

// 开局格数只补一次：打开应用那一刻的第一个标签按偏好摊开，之后再来的标签都是一格。
// 用一次性标记而不是"看当前有几个标签"，是因为第一个标签可能被 #tabs-demo 之类的钩子抢先建出来。
let bootPanesPending = true;
// 一格摊成 2×2：两次分屏，与 #split-demo 同一套走法（竖分到两格，再横分补满四格）
function fillQuad(tab) {
  splitTab(tab, "v");
  splitTab(tab, "h");
}
function createLocalTab(title = "本地") {
  const tab = createTab(title);
  tab.cell.term.write("Portio · 未连接\r\n");
  if (bootPanesPending) {
    bootPanesPending = false;
    if (readPanes() === "quad") fillQuad(tab);
  }
  return tab;
}

// 兼容旧调用点：没有终端就补一个本地标签
function ensureTerminal() {
  if (!term) createLocalTab();
  return term;
}

// 带 #tabs-demo 时额外开两个本地标签，用来核对标签条与关闭按钮的排版
if (location.hash === "#tabs-demo") {
  createLocalTab("demo-web-01");
  createLocalTab("demo-db-02");
}
// 带 #split-demo 直接摊成 2×2 四格，核对分屏线、焦点描边与每格的 fit 尺寸
if (location.hash === "#split-demo") {
  const t = createLocalTab("split-demo");
  splitTab(t, "v");
  splitTab(t, "h");
}
// 带 #split-test 跑一遍分屏的状态机断言，结果写进 <title>（自动推进时用无头浏览器跑这一页核对）
if (location.hash === "#split-test") {
  const fails = [];
  const ok = (cond, msg) => { if (!cond) fails.push(msg); };
  const t = createLocalTab("t");
  ok(t.cells.length === 1 && t.gridTemplate.cols === 1 && t.gridTemplate.rows === 1, "1格应 1x1");
  splitTab(t, "v");
  ok(t.cells.length === 2 && t.gridTemplate.cols === 2 && t.gridTemplate.rows === 1, "竖分应 1x2");
  ok(t.cells[0].term.cols !== t.cells[1].term.cols || t.cells[0].term.cols > 0, "两格应各自量过尺寸");
  ok(t.cell === t.cells[1], "焦点应落在新格");
  splitTab(t, "h");
  ok(t.cells.length === 4 && t.gridTemplate.cols === 2 && t.gridTemplate.rows === 2, "再分应 2x2");
  splitTab(t, "v");
  ok(t.cells.length === 4 && t.gridTemplate.cols === 2 && t.gridTemplate.rows === 2, "满四格后不该再分");
  const before = t.cells.length;
  closeCell(t, t.cell);
  ok(t.cells.length === before - 1 && t.grid.classList.contains("tri"), "四格关一格应成三格且补洞");
  closeCell(t, t.cell);
  ok(t.cells.length === 2 && t.gridTemplate.cols === 2 && t.gridTemplate.rows === 1, "三格关一格应成左右两格");
  closeCell(t, t.cell);
  ok(t.cells.length === 1 && t.gridTemplate.cols === 1 && t.gridTemplate.rows === 1, "两格关一格应回单屏");
  ok(!t.grid.classList.contains("multi"), "单格时不该有焦点描边类");
  document.title = fails.length ? "ERR: " + fails.join(" / ") : "SELFTEST-OK";
}

// 带 #pane-split-test 核格间把手：单格不出现、两格按轴出现、拖动夹取、双击回等分、三格横向只盖右列
if (location.hash === "#pane-split-test") {
  (async () => {
  const fails = [];
  const ok = (cond, msg) => { if (!cond) fails.push(msg); };
  const seen = {};
  let t = null;
  try {
    // ① 纯判据：25%–75% 夹取，量不出尺寸时回 50
    ok(paneRatioPct(-40, 0, 800) === 25, `左拖越界应夹到 25：${paneRatioPct(-40, 0, 800)}`);
    ok(paneRatioPct(900, 0, 800) === 75, `右拖越界应夹到 75：${paneRatioPct(900, 0, 800)}`);
    ok(paneRatioPct(520, 0, 800) === 65, `拖动中点应算出 65：${paneRatioPct(520, 0, 800)}`);
    ok(paneRatioPct(520, 0, 0) === 50, "尺寸为 0 时应回 50，不写 NaN");

    t = createLocalTab("pane-split");
    const grid = t.grid;
    const vh = grid.querySelector(".pane-handle.v");
    const hh = grid.querySelector(".pane-handle.h");
    ok(vh && hh, "两根把手应常驻在网格里");
    ok(!grid.classList.contains("cols2") && !grid.classList.contains("rows2"), "单格时两个方向都不该有把手");
    ok(getComputedStyle(vh).display === "none", `单格时纵向把手要隐藏：${getComputedStyle(vh).display}`);

    // ② 竖分：只出现纵向把手；拖到 65% 只改这一标签的比例
    splitTab(t, "v");
    ok(t.cells.length === 2, `竖分后应两格：${t.cells.length}`);
    ok(getComputedStyle(vh).display !== "none", "两格并排时纵向把手要出现");
    ok(getComputedStyle(hh).display === "none", "两格并排时横向把手要隐藏");
    const r = grid.getBoundingClientRect();
    vh.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, button: 0, pointerId: 7, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 }));
    vh.dispatchEvent(new PointerEvent("pointermove", { bubbles: true, button: 0, pointerId: 7, clientX: r.left + r.width * 0.65, clientY: r.top + r.height / 2 }));
    vh.dispatchEvent(new PointerEvent("pointerup", { bubbles: true, button: 0, pointerId: 7, clientX: r.left + r.width * 0.65, clientY: r.top + r.height / 2 }));
    ok(t.paneRatio.col === 65, `拖动后比例应是 65：${t.paneRatio.col}`);
    ok(grid.style.getPropertyValue("--pane-col") === "65%", `栅格变量要跟着写：${grid.style.getPropertyValue("--pane-col")}`);
    vh.dispatchEvent(new MouseEvent("dblclick", { bubbles: true }));
    ok(t.paneRatio.col === 50, `双击应回 50/50：${t.paneRatio.col}`);
    // 键盘：→ 每次 2%，回车回等分（把手可 tab 到）
    vh.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
    ok(t.paneRatio.col === 52, `键盘右移一次应到 52：${t.paneRatio.col}`);
    vh.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    ok(t.paneRatio.col === 50, `键盘回车应回 50：${t.paneRatio.col}`);
    seen.col = t.paneRatio.col;

    // ③ 补满四格：两根把手都出现；三格时横向把手只盖右列
    splitTab(t, "h");
    ok(t.cells.length === 4, `再分应四格：${t.cells.length}`);
    ok(grid.classList.contains("cols2") && grid.classList.contains("rows2"), "四格时两个方向都该有把手");
    ok(getComputedStyle(hh).display !== "none", "四格时横向把手要出现");
    closeCell(t, t.cell);
    ok(t.cells.length === 3 && grid.classList.contains("tri"), "四格关一格应成三格");
    ok(getComputedStyle(hh).left !== "0px", "三格时横向把手要从左列边界起，不能盖到左边那格");
    seen.tri = getComputedStyle(hh).left;
  } catch (err) {
    fails.push(`核格间把手时抛异常：${err && err.message ? err.message : err}`);
  } finally {
    // splitTab 的收尾 fit / 横幅写在下一帧才跑；这之前就 dispose 会往死掉的终端写，等两帧再收场
    await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
    if (t) closeTab(t.id);
  }
  document.title = fails.length ? "ERR: " + fails.join(" / ") : `PANE-SPLIT-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// 带 #panes-test 核一遍「开局格数」：只作用于第一个标签、改设置不动眼前、认不出的值回单屏
if (location.hash === "#panes-test") {
  const fails = [];
  const ok = (cond, msg) => { if (!cond) fails.push(msg); };
  const seen = {};
  const prevKey = localStorage.getItem(PANES_KEY);
  const prevPending = bootPanesPending;
  const made = [];
  const segOn = () =>
    [...document.querySelectorAll("#seg-panes button")].filter((b) => b.classList.contains("on")).map((b) => b.dataset.v)[0];
  try {
    // ① 出厂态：没选过就是单屏，盘里不该有键
    localStorage.removeItem(PANES_KEY);
    syncSegs();
    ok(readPanes() === "single", `没选过时读到的应是单屏：${readPanes()}`);
    ok(segOn() === "single", `出厂时 seg 应选单屏：${segOn()}`);
    ok(localStorage.getItem(PANES_KEY) === null, "出厂时盘里不该有键");

    // ② 选 2×2：立刻落盘、seg 跟着走，但眼前一个标签都不许被摊开
    bootPanesPending = false;
    const t0 = createLocalTab("panes-0");
    made.push(t0.id);
    const cellsBefore = t0.cells.length;
    applyBootPanes("quad");
    ok(localStorage.getItem(PANES_KEY) === "quad", `选 2×2 应落盘 quad：${localStorage.getItem(PANES_KEY)}`);
    ok(segOn() === "quad", `选完之后 seg 应选 2×2：${segOn()}`);
    ok(t0.cells.length === cellsBefore, `改开局格数不许动眼前这一下：${cellsBefore} → ${t0.cells.length}`);

    // ③ 模拟一次开机：第一个标签摊成 2×2，第二个标签仍是一格
    bootPanesPending = true;
    const t1 = createLocalTab("panes-1");
    made.push(t1.id);
    ok(t1.cells.length === 4, `2×2 开局应 4 格：${t1.cells.length}`);
    ok(t1.gridTemplate.cols === 2 && t1.gridTemplate.rows === 2, `2×2 开局应是 2×2 网格：${t1.gridTemplate.cols}×${t1.gridTemplate.rows}`);
    ok(t1.grid.classList.contains("multi"), "四格应有焦点描边类");
    const t2 = createLocalTab("panes-2");
    made.push(t2.id);
    ok(t2.cells.length === 1, `第二个标签应仍是一格：${t2.cells.length}`);
    ok(bootPanesPending === false, "开局偏好只消费一次");

    // ④ 单屏档：同样只影响下一个开局标签
    applyBootPanes("single");
    bootPanesPending = true;
    const t3 = createLocalTab("panes-3");
    made.push(t3.id);
    ok(t3.cells.length === 1, `单屏开局应 1 格：${t3.cells.length}`);

    // ⑤ 认不出的档位读成单屏，且不许把垃圾回写进盘
    localStorage.setItem(PANES_KEY, "tri");
    ok(readPanes() === "single", `认不出的档位应读成单屏：${readPanes()}`);
    applyBootPanes("tri");
    ok(localStorage.getItem(PANES_KEY) === "single", `认不出的档位不该回写进盘：${localStorage.getItem(PANES_KEY)}`);

    seen.cells = made.map((id) => tabs.find((t) => t.id === id)?.cells.length ?? -1);
  } finally {
    // 清场：测试里建的标签全关掉（关到空时会自动补一个本地标签），键与一次性标记照原样放回
    for (const id of made) closeTab(id);
    if (prevKey === null) localStorage.removeItem(PANES_KEY);
    else localStorage.setItem(PANES_KEY, prevKey);
    bootPanesPending = prevPending;
    syncSegs();
  }
  document.title = fails.length ? "ERR: " + fails.join(" / ") : `PANES-SELFTEST-OK ${JSON.stringify(seen)}`;
}

// 带 #layout-test 核一遍「面板宽度」两层：记忆层照旧记、默认层只给开机用、认不出的值各回各的默认
if (location.hash === "#layout-test") {
  const fails = [];
  const ok = (cond, msg) => { if (!cond) fails.push(msg); };
  const seen = {};
  const prev = {
    layout: localStorage.getItem(LAYOUT_KEY),
    defw: localStorage.getItem(DEFW_KEY),
    side: localStorage.getItem(PREF.sidebar.key),
    split: localStorage.getItem(PREF.split.key),
    drawer: localStorage.getItem(PREF.drawer.key),
  };
  const segOn = (id) =>
    [...document.querySelectorAll(`#${id} button`)].filter((b) => b.classList.contains("on")).map((b) => b.dataset.v)[0];
  const varOf = (name) => root.style.getPropertyValue(name);
  try {
    // ① 出厂态：两层都没选过 → 记住上次 / 标准，盘里不该有键
    localStorage.removeItem(LAYOUT_KEY);
    localStorage.removeItem(DEFW_KEY);
    syncSegs();
    ok(readLayoutMode() === "remember", `没选过时读到的应是记住上次：${readLayoutMode()}`);
    ok(segOn("seg-layout") === "remember", `出厂时 seg 应选记住上次：${segOn("seg-layout")}`);
    ok(segOn("seg-defw") === "264", `出厂时宽度档应选标准：${segOn("seg-defw")}`);
    ok(localStorage.getItem(LAYOUT_KEY) === null && localStorage.getItem(DEFW_KEY) === null, "出厂时盘里不该有这两个键");

    // ② 拖一次宽度：记忆层落盘、界面跟着走
    setFoldUI(false);
    applySidebar(360);
    ok(varOf("--sidebar") === "360px", `拖完 --sidebar 应是 360px：${varOf("--sidebar")}`);
    ok(localStorage.getItem(PREF.sidebar.key) === "360", `拖完应落盘 360：${localStorage.getItem(PREF.sidebar.key)}`);

    // ③ 切成「用默认 + 窄」：按开机口径重落一次 → 侧栏 200、分栏 50/50、抽屉 172，
    //    但记忆层一点不许被改写（盘里仍是 360 / 0.66 / 200）
    applySplit(0.66);
    applyDrawer(200);
    applyLayoutMode("default");
    applyDefWidth(200);
    applyBootLayout();
    ok(varOf("--sidebar") === "200px", `用默认应落到 200px：${varOf("--sidebar")}`);
    ok(varOf("--split") === "50.00%", `用默认分栏应回 50.00%：${varOf("--split")}`);
    ok(varOf("--drawer") === "172px", `用默认抽屉应回 172px：${varOf("--drawer")}`);
    ok(localStorage.getItem(PREF.sidebar.key) === "360", `用默认不许改写宽度记忆：${localStorage.getItem(PREF.sidebar.key)}`);
    ok(localStorage.getItem(PREF.split.key) === "0.6600", `用默认不许改写分栏记忆：${localStorage.getItem(PREF.split.key)}`);
    ok(localStorage.getItem(PREF.drawer.key) === "200", `用默认不许改写抽屉记忆：${localStorage.getItem(PREF.drawer.key)}`);

    // ④ 换回「记住上次」：再落一次 → 三处都回到记忆层
    applyLayoutMode("remember");
    applyBootLayout();
    ok(varOf("--sidebar") === "360px", `记住上次应回到 360px：${varOf("--sidebar")}`);
    ok(varOf("--split") === "66.00%", `记住上次分栏应回到 66.00%：${varOf("--split")}`);
    ok(varOf("--drawer") === "200px", `记住上次抽屉应回到 200px：${varOf("--drawer")}`);
    seen.layout = [varOf("--sidebar"), varOf("--split"), varOf("--drawer")];

    // ⑤ 认不出的值：各回各的默认，且不许把垃圾回写进盘
    localStorage.setItem(LAYOUT_KEY, "auto");
    localStorage.setItem(DEFW_KEY, "300");
    ok(readLayoutMode() === "remember", `认不出的布局档应读成记住上次：${readLayoutMode()}`);
    ok(readDefWidth() === 264, `不在三档里的宽度应读成标准：${readDefWidth()}`);
    applyLayoutMode("auto");
    applyDefWidth(300);
    ok(localStorage.getItem(LAYOUT_KEY) === "remember", `认不出的布局档不该回写进盘：${localStorage.getItem(LAYOUT_KEY)}`);
    ok(localStorage.getItem(DEFW_KEY) === "264", `不在三档里的宽度不该回写进盘：${localStorage.getItem(DEFW_KEY)}`);
  } finally {
    // 清场：五个键按原样放回，尺寸与选中态都按开机口径重落一遍
    for (const [k, v] of [
      [LAYOUT_KEY, prev.layout], [DEFW_KEY, prev.defw], [PREF.sidebar.key, prev.side],
      [PREF.split.key, prev.split], [PREF.drawer.key, prev.drawer],
    ]) {
      if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v);
    }
    applyBootSide();
    applyBootLayout();
    syncSegs();
  }
  document.title = fails.length ? "ERR: " + fails.join(" / ") : `LAYOUT-SELFTEST-OK ${JSON.stringify(seen)}`;
}

new ResizeObserver(() => fitQuietly()).observe(termHost);
window.addEventListener("resize", () => fitQuietly());

// ---------- 会话状态 ----------
function setStatus(text, tone) {
  const el = document.querySelector(".statusbar .state");
  el.innerHTML = `<i></i>${text}`;
  el.style.color = tone === "ok" ? "var(--accent)" : tone === "bad" ? "var(--danger)" : "";
  el.querySelector("i").style.background =
    tone === "ok" ? "var(--accent)" : tone === "bad" ? "var(--danger)" : "var(--text-3)";
  // 顶栏的连接状态跟状态栏同源：设计稿里它是标题栏的一部分，不能只在底部说。
  const conn = document.getElementById("conn-state");
  const wrap = conn?.parentElement;
  if (conn) conn.textContent = text;
  if (wrap) wrap.dataset.tone = tone === "ok" ? "ok" : tone === "bad" ? "bad" : "";
  const stageTitle = document.getElementById("stage-title");
  const stageSub = document.getElementById("stage-sub");
  if (stageTitle) stageTitle.textContent = text.replace(/^已连接\s*/, "");
  if (stageSub) stageSub.textContent = "";
}

// 会话列表由 renderSessions() 从 localStorage 统一渲染，不再单独插行

// ---------- 快捷键一览 ----------
const keysModal = document.getElementById("keys-modal");
function toggleKeys(open) {
  const want = open ?? !keysModal.classList.contains("open");
  keysModal.classList.toggle("open", want);
}
document.getElementById("btn-keys").addEventListener("click", () => toggleKeys());
document.getElementById("btn-keys-close").addEventListener("click", () => toggleKeys(false));
keysModal.addEventListener("click", (e) => {
  if (e.target === keysModal) toggleKeys(false);
});
// 带了 #keys 直接展开，方便截图核对与文档深链
if (location.hash === "#keys") toggleKeys(true);
// 带 #fold-demo 直接收起会话栏，核对折叠态把手
if (location.hash === "#fold-demo") applyFold(true);
window.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && keysModal.classList.contains("open")) {
    e.preventDefault();
    toggleKeys(false);
    return;
  }
  if (e.ctrlKey && !e.altKey && (e.key === "/" || e.key === "?")) {
    e.preventDefault();
    toggleKeys();
  }
});

// ---------- 连接对话框 ----------
const modal = document.getElementById("connect-modal");
const authSelect = document.getElementById("f-auth");
document.getElementById("btn-new").addEventListener("click", () => openConnect());
document.getElementById("btn-cancel").addEventListener("click", () => modal.classList.remove("open"));
authSelect.addEventListener("change", () => {
  const isKey = authSelect.value === "key";
  document.getElementById("field-key").hidden = !isKey;
  document.getElementById("field-password").hidden = isKey;
});
// 认证方式自绘下拉：真实 <select> 只作值容器（.value / change 契约不变），
// 弹层与箭头由触发器 + 菜单项承担，底色/选中/hover 全走令牌。
const authTrigger = document.getElementById("auth-trigger");
const authMenu = document.getElementById("auth-menu");
const authLabel = document.getElementById("auth-label");
const authItems = Array.from(document.querySelectorAll("#auth-menu .dd-item"));
const AUTH_LABEL = { password: "密码", key: "私钥文件" };
function syncAuthUI() {
  const v = authSelect.value;
  authLabel.textContent = AUTH_LABEL[v] ?? v;
  authItems.forEach((it) =>
    it.setAttribute("aria-selected", it.dataset.value === v ? "true" : "false")
  );
}
function setAuthOpen(open) {
  authMenu.hidden = !open;
  authTrigger.setAttribute("aria-expanded", open ? "true" : "false");
}
authTrigger.addEventListener("click", (e) => {
  e.stopPropagation();
  setAuthOpen(authMenu.hidden);
});
authItems.forEach((it) =>
  it.addEventListener("click", (e) => {
    e.stopPropagation();
    authSelect.value = it.dataset.value;
    authSelect.dispatchEvent(new Event("change"));
    syncAuthUI();
    setAuthOpen(false);
  })
);
document.addEventListener("click", (e) => {
  if (!document.getElementById("auth-dd").contains(e.target)) setAuthOpen(false);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !authMenu.hidden) setAuthOpen(false);
});
syncAuthUI();

// 跳板机折叠区：默认收起，避免每次新建连接都先看到四行用不上的字段。
const jumpToggle = document.getElementById("jump-toggle");
function setJumpOpen(open) {
  document.getElementById("jump-box").hidden = !open;
  jumpToggle.setAttribute("aria-expanded", open ? "true" : "false");
}
jumpToggle.addEventListener("click", () => setJumpOpen(jumpToggle.getAttribute("aria-expanded") !== "true"));
// ---------- 记住口令 ----------
// 口令不落会话清单，走 portio-core 的加密层单独存 credentials.json；
// 键与会话清单同一个（user@host:port）——换账号就是另一条，不会串。
function credKey(user, host, port) {
  return `${user}@${host}:${Number(port ?? 22) || 22}`;
}
async function credPeek(key) {
  if (!bridge || !key || !key.includes("@")) return null;
  return await call("cred_get", { key });
}
// 面板打开 / 主机改成另一台时刷一次：存过就把勾打上，占位提示也换掉。
async function refreshRemember() {
  const el = (id) => document.getElementById(id);
  const user = el("f-user").value.trim();
  const host = el("f-host").value.trim();
  const port = Number(el("f-port").value) || 22;
  const saved = user && host ? await credPeek(credKey(user, host, port)) : null;
  el("f-remember").checked = Boolean(saved);
  el("f-password").placeholder = saved ? "已保存口令，留空沿用" : "不会落盘";
}

// 名称留空时的占位就是「用户名@主机」——用户不用先想名字也能看懂这条会叫什么。
// 主机/用户名一改就跟着变，避免占位写着上一台机器的地址。
function syncNamePlaceholder() {
  const el = (id) => document.getElementById(id);
  const user = el("f-user").value.trim() || "user";
  const host = el("f-host").value.trim() || "host";
  el("f-name").placeholder = `${user}@${host}`;
}
for (const id of ["f-host", "f-user"]) {
  document.getElementById(id).addEventListener("input", syncNamePlaceholder);
}

function openConnect(prefill = null) {
  const el = (id) => document.getElementById(id);
  // 六项一律重写一遍：只写"有预填的"那几项，会让上一次的端口 / 认证方式 / 私钥路径留在框里，
  // 点「新建连接」时看到的还是上一台机器的参数（端口 2222、认证还停在密钥），
  // 一不小心就带着别人的私钥路径去连新主机。
  const auth = prefill?.auth === "key" ? "key" : "password";
  el("f-host").value = prefill ? (prefill.host ?? "") : "";
  el("f-port").value = String(prefill?.port ?? 22);
  el("f-user").value = prefill
    ? (prefill.user ?? "")
    : (localStorage.getItem("portio.user") ?? "");
  // 名称可以留空：空的时候列表按「用户名@主机」显示，这里只回填用户真起过的名字
  el("f-name").value = prefill?.name ?? "";
  syncNamePlaceholder();
  el("f-auth").value = auth;
  syncAuthUI();
  el("f-key").value = prefill?.keyfile ?? "";
  el("f-password").value = "";
  el("field-key").hidden = auth !== "key";
  el("field-password").hidden = auth === "key";
  const jump = prefill?.jump ?? null;
  el("j-host").value = jump?.host ?? "";
  el("j-port").value = String(jump?.port ?? 22);
  el("j-user").value = jump?.user ?? "";
  el("j-password").value = jump?.password ?? "";
  el("j-key").value = jump?.keyfile ?? "";
  setJumpOpen(Boolean(jump?.host));
  modal.classList.add("open");
  (auth === "key" ? el("f-host") : el("f-password")).focus();
  refreshRemember();
}

// 改了主机/用户名/端口就重新看有没有存过口令，避免拿着 A 的口令去连 B。
for (const id of ["f-host", "f-port", "f-user"]) {
  document.getElementById(id).addEventListener("blur", () => refreshRemember());
}

// ---------- 会话记忆 ----------
// 真相在应用数据目录的 sessions.json（后端负责读写），内存里这份只是镜像。
// 只存"怎么连"，不存密码：密码用完即弃，私钥记路径不记内容。
const SESS_LEGACY = "portio.sessions"; // 早期版本写在 localStorage 里，只用于一次性迁移
let sessionStore = { version: 1, records: [] };

function sessionKey(s) {
  return `${s.user}@${s.host}:${s.port ?? 22}`;
}
function readSessions() {
  return sessionStore.records;
}
function persistSessions() {
  // 写盘也从这个口子走：自检里塞 fakeInvoke 时，"存完到底写了什么"才核得到
  const inv = fakeInvoke ?? (bridge ? bridge.invoke.bind(bridge) : null);
  if (!inv) return;
  Promise.resolve()
    .then(() => inv("sessions_write", { json: JSON.stringify(sessionStore) }))
    .catch((err) => toast(`会话清单没存住：${explainError("sessions_write", String(err))}`));
}
// 时间字段跟磁盘那头叫同一个名字（`last_used`，见 crates/core/src/store.rs）。
// 早先这边写的是 `last`、后端按 `last_used` 读，落盘一次就把"最近用过"抹成 0——
// 重开之后列表全挤进「更早」，`最近使用` 一组空着。读的时候两名字都认，老文件不至于炸。
function lastUsed(s) {
  return Number(s.last_used ?? s.last ?? 0) || 0;
}
function saveSession(rec) {
  const key = sessionKey(rec);
  const next = sessionStore.records.filter((s) => sessionKey(s) !== key);
  sessionStore.records = [{ ...rec, last_used: Date.now() }, ...next].slice(0, 40);
  persistSessions();
  renderSessions();
}
function removeSession(key) {
  sessionStore.records = sessionStore.records.filter((s) => sessionKey(s) !== key);
  persistSessions();
  renderSessions();
}
// 改备注名不改连接参数，所以不走 saveSession：那条会把记录提到最前并刷新 last_used，
// 改个名字就把「最近使用」顺序打乱是不对的。
function renameSession(key, name) {
  const rec = sessionStore.records.find((s) => sessionKey(s) === key);
  if (!rec) return;
  const next = String(name ?? "").trim().slice(0, 24);
  // 清空就回退到「用户名@主机」：删字段而不是存空串，下次打开表单不会带着一个空名字
  if (next) rec.name = next;
  else delete rec.name;
  persistSessions();
  renderSessions();
  toast(next ? `已重命名为「${next}」` : "名称已清空，显示回「用户名@主机」");
}
// 启动时从磁盘拉一次；老版本留在 localStorage 里的记录顺手迁过来
// 两条失败要分开处理：读不出来（文件系统/权限）说什么都没用，只能照着 toast 去查；
// 读出来了但解析不了（半截写入、断电）才是危险的那种——这时候如果直接从空清单起步，
// 用户随手存一条会话就会把整份文件盖掉，原来那些记录再也找不回来。所以先让后端另存一份。
async function loadSessions() {
  if (!hasBackend()) return renderSessions();
  const raw = await tryInvoke("sessions_read", {});
  let records = [];
  let broken = false;
  let unreadable = false;
  if (raw === null) {
    // 与"还没有会话"（后端给空串）区分：这里是真的读不出来
    unreadable = true;
  } else {
    const text = String(raw).trim();
    if (text) {
      try {
        const obj = JSON.parse(text);
        if (Array.isArray(obj)) records = obj;
        else if (obj && typeof obj === "object") records = Array.isArray(obj.records) ? obj.records : [];
        else broken = true; // 合法 JSON 但不是一份清单（比如 `null`），跟读不懂一样处理
      } catch (e) {
        broken = true;
      }
    }
  }
  if (unreadable) {
    toast("会话清单读不出来（文件系统权限或磁盘问题），这次从空清单开始——先别存新会话，文件可能还在");
  }
  if (broken) {
    const kept = await tryInvoke("sessions_salvage", {});
    const name = kept ? String(kept).split(/[\\/]/).pop() : "";
    toast(
      name
        ? `会话清单读坏了，原文件已另存为 ${name}，这次从空清单开始`
        : "会话清单读坏了，原文件也没能另存——先别存新会话，去应用数据目录把 sessions.json 拷出来"
    );
  }
  sessionStore.records = records;
  const legacy = localStorage.getItem(SESS_LEGACY);
  if (sessionStore.records.length === 0 && legacy) {
    try {
      const arr = JSON.parse(legacy);
      if (Array.isArray(arr) && arr.length) {
        sessionStore.records = arr;
        persistSessions();
      }
    } catch (e) {
      /* 老数据坏了就丢了，不阻塞启动 */
    }
    localStorage.removeItem(SESS_LEGACY);
  }
  renderSessions();
}
// ---------- 会话分组 ----------
// 分组只是本机视图上的组织方式，跟着这台机器走，不写进 sessions.json（免得动数据格式）。
// 折叠状态也记在本地，重启后还是你收起来的样子。
const GROUPS_KEY = "portio.groups";
const GFOLD_KEY = "portio.foldGroups";
function readGroupsMap() {
  try {
    const o = JSON.parse(localStorage.getItem(GROUPS_KEY) || "{}");
    return o && typeof o === "object" ? o : {};
  } catch (e) {
    return {};
  }
}
function groupsOf(key) {
  return String(readGroupsMap()[key] ?? "").trim();
}
function setGroups(key, tag) {
  const m = readGroupsMap();
  if (tag) m[key] = tag;
  else delete m[key];
  localStorage.setItem(GROUPS_KEY, JSON.stringify(m));
}
function foldedSet() {
  try {
    const a = JSON.parse(localStorage.getItem(GFOLD_KEY) || "[]");
    return new Set(Array.isArray(a) ? a : []);
  } catch (e) {
    return new Set();
  }
}
function isFolded(label) {
  return foldedSet().has(label);
}
function toggleFold(label) {
  const s = foldedSet();
  if (s.has(label)) s.delete(label);
  else s.add(label);
  localStorage.setItem(GFOLD_KEY, JSON.stringify([...s]));
  renderSessions();
}
function caret() {
  const el = document.createElement("span");
  el.className = "caret";
  el.innerHTML = ICO_CARET;
  return el;
}

let sessDragKey = "";
let sessDragClickLock = false;

// 行内改名：直接把 .name 换成一个输入框，Enter/失焦落盘，Esc 放弃。
// 不用 window.prompt —— 桌面端那个框既脱离四皮肤、又会抢前台。
function startRename(row, s) {
  const key = sessionKey(s);
  const nameEl = row.querySelector(".name");
  if (!nameEl) return;
  const input = document.createElement("input");
  input.className = "name-edit";
  input.value = s.name || `${s.user}@${s.host}`;
  input.maxLength = 24;
  input.setAttribute("aria-label", "会话名称");
  nameEl.replaceWith(input);
  // 行是可拖的，编辑期间先关掉，免得选字变成拖拽
  row.draggable = false;
  input.focus();
  input.select();
  let done = false;
  const commit = (save) => {
    if (done) return;
    done = true;
    if (save) renameSession(key, input.value);
    else renderSessions();
  };
  input.addEventListener("keydown", (ev) => {
    // 行本身绑了 ↑↓/Enter/Delete：不拦住就会一边打字一边删会话
    ev.stopPropagation();
    if (ev.key === "Enter") {
      ev.preventDefault();
      commit(true);
    } else if (ev.key === "Escape") {
      ev.preventDefault();
      commit(false);
    }
  });
  input.addEventListener("blur", () => commit(true));
  input.addEventListener("click", (ev) => ev.stopPropagation());
  input.addEventListener("dblclick", (ev) => ev.stopPropagation());
}

function renderSessions() {
  const sidebar = document.querySelector(".sidebar");
  const all = readSessions();
  const q = (document.getElementById("sess-search").value || "").trim().toLowerCase();
  // 搜索覆盖主机、用户名、端口和备注名——运维记得住的是"那台 web 机"
  const matched = q
    ? all.filter((s) =>
        `${s.user}@${s.host}:${s.port ?? 22} ${s.name ?? ""}`.toLowerCase().includes(q)
      )
    : all;
  // 最近用过的排前面：运维真正在敲的是那两三台机器，不该埋在列表深处
  const list = [...matched].sort((a, b) => lastUsed(b) - lastUsed(a));
  const recent = list.filter((s) => lastUsed(s)).slice(0, 5);
  const older = list.filter((s) => !recent.includes(s));
  sidebar.querySelectorAll(".sess-row, .sess-group").forEach((el) => el.remove());
  document.getElementById("session-count").textContent = q
    ? `${list.length}/${all.length}`
    : String(all.length);
  const empty = sidebar.querySelector(".empty");
  if (empty) empty.hidden = all.length > 0;
  // "搜不到"和"一条都没有"要说清楚，别让人以为是数据丢了
  let hint = sidebar.querySelector(".sess-empty");
  if (q && list.length === 0) {
    if (!hint) {
      hint = document.createElement("div");
      hint.className = "sess-empty";
      document.getElementById("sess-actions").after(hint);
    }
    hint.textContent = `没有匹配「${q}」的会话`;
  } else if (hint) {
    hint.remove();
  }
  // 有搜索词就平铺（用户要的是"哪些匹配"）；没搜索词时先按用户分组，剩下的再分"最近使用 / 更早"
  let groups;
  if (q) {
    groups = [{ label: "", items: list }];
  } else {
    const named = list.filter((s) => groupsOf(sessionKey(s)));
    if (named.length) {
      const tags = new Set(named.map((s) => groupsOf(sessionKey(s))));
      groups = [...tags]
        .sort((a, b) => a.localeCompare(b, "zh"))
        .map((tag) => ({ label: tag, items: named.filter((s) => groupsOf(sessionKey(s)) === tag), tag }));
      const rest = list.filter((s) => !groupsOf(sessionKey(s)));
      if (rest.length) {
        groups.push({ label: "未分组", items: rest, tag: "未分组" });
      }
    } else {
      groups = [
        { label: "最近使用", items: recent },
        { label: "更早", items: older },
      ];
    }
  }
  let anchor = document.getElementById("sess-search");
  for (const g of groups) {
    if (g.label && g.items.length) {
      const folded = isFolded(g.label);
      const head = document.createElement("div");
      head.className = folded ? "sess-group folded" : "sess-group";
      head.dataset.group = g.tag ?? g.label;
      // 组名单行排、超出部分省略号：分组名可能很长（"华东生产环境 Kubernetes 主集群"），
      // 让它换行会把组头撑成三行、caret 掉到第二行，下面的会话跟着错位。
      const glabel = document.createElement("span");
      glabel.className = "glabel";
      glabel.textContent = g.label;
      head.append(caret(), glabel);
      const count = document.createElement("span");
      count.className = "gcount";
      count.textContent = String(g.items.length);
      head.append(count);
      head.title = `${g.label} · ${folded ? "展开这组" : "收起这组"}`;
      head.addEventListener("click", () => toggleFold(g.label));
      // 会话行拖到组头上就换组；拖回「未分组」或虚拟的最近/更早组等于清标签
      head.addEventListener("dragover", (ev) => {
        if (!sessDragKey) return;
        ev.preventDefault();
        ev.dataTransfer.dropEffect = "move";
        head.classList.add("drop");
      });
      head.addEventListener("dragleave", () => head.classList.remove("drop"));
      head.addEventListener("drop", (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        head.classList.remove("drop");
        const key = sessDragKey || ev.dataTransfer.getData("text/plain");
        if (!key) return;
        const next = g.tag && g.label !== "未分组" ? g.tag : "";
        if (groupsOf(key) === next) return;
        setGroups(key, next);
        renderSessions();
        toast(next ? `已移到「${next}」` : "已移回未分组");
      });
      if (g.tag && g.label !== "未分组") {
        head.addEventListener("contextmenu", (ev) => {
          ev.preventDefault();
          showCtx(ev.clientX, ev.clientY, [
            { label: folded ? "展开" : "收起", run: () => toggleFold(g.label) },
            { sep: true },
            {
              label: "解散这个分组",
              danger: true,
              hint: `${g.items.length} 台`,
              run: () => {
                for (const s of g.items) setGroups(sessionKey(s), "");
                renderSessions();
                toast(`「${g.label}」已解散，会话回到未分组`);
              },
            },
          ]);
        });
      }
      anchor.after(head);
      anchor = head;
      if (folded) continue;
    }
    for (const s of g.items) {
    const row = document.createElement("div");
    row.className = "sess-row";
    row.dataset.key = sessionKey(s);
    row.draggable = true;
    row.addEventListener("dragstart", (ev) => {
      sessDragKey = sessionKey(s);
      sessDragClickLock = true;
      ev.dataTransfer.effectAllowed = "move";
      ev.dataTransfer.setData("text/plain", sessDragKey);
      row.classList.add("dragging");
    });
    row.addEventListener("dragend", () => {
      sessDragKey = "";
      row.classList.remove("dragging");
    });
    row.addEventListener("pointerdown", () => {
      sessDragClickLock = false;
    });
    row.title = `${sessionKey(s)} · 双击连上，单击编辑`;
    // 键盘要能走通：行本身进 Tab 序列，↑↓ 在行间移动，Enter 打开（等同单击），Delete 移出列表。
    // 之前所有行都是 tabIndex=-1，鼠标之外的路径一条都走不到。
    row.tabIndex = 0;
    row.setAttribute("role", "button");
    row.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        openConnect(s);
        return;
      }
      if (ev.key === "Delete") {
        ev.preventDefault();
        const idx = [...document.querySelectorAll(".sess-row")].indexOf(row);
        removeSession(sessionKey(s));
        requestAnimationFrame(() => {
          const rows = [...document.querySelectorAll(".sess-row")];
          const next = rows[idx] || rows[idx - 1] || document.getElementById("sess-search");
          if (next) next.focus();
        });
        return;
      }
      if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
        ev.preventDefault();
        const rows = [...document.querySelectorAll(".sess-row")];
        const next = rows[rows.indexOf(row) + (ev.key === "ArrowDown" ? 1 : -1)];
        if (next) next.focus();
      }
    });
    row.dataset.short = (s.name || `${s.user}@${s.host}`).trim().slice(0, 1).toUpperCase();
    const dot = document.createElement("span");
    dot.className = "dot";
    const name = document.createElement("span");
    name.className = "name";
    if (s.name) {
      name.textContent = s.name;
    } else {
      // 默认名 = 用户名@主机。名字列放不下时先缩用户名、保住主机：
      // 尾部省略号会把 IP 吃掉，列表里只剩 "ubuntu@192.168.1...." 认不出是哪台。
      const nu = document.createElement("span");
      nu.className = "nu";
      nu.textContent = s.user;
      const nh = document.createElement("span");
      nh.className = "nh";
      nh.textContent = `@${s.host}`;
      name.append(nu, nh);
    }
    const meta = document.createElement("span");
    meta.className = "meta";
    meta.textContent = s.port && Number(s.port) !== 22 ? `:${s.port}` : s.auth === "key" ? "key" : "";
    const del = document.createElement("span");
    del.className = "del";
    del.innerHTML = ICO_CLOSE;
    del.title = "从列表里删掉（不影响已连会话）";
    del.addEventListener("click", (ev) => {
      ev.stopPropagation();
      removeSession(sessionKey(s));
    });
    row.append(dot, name, meta, del);
    // 单击：把参数填进对话框，人工确认后再连（密码类必须这样）
    row.addEventListener("click", () => {
      if (sessDragClickLock) return;
      openConnect(s);
    });
    // 双击：密钥认证可直接重连；密码认证没有密码，只能把光标停在密码框
    row.addEventListener("dblclick", () => {
      if (sessDragClickLock) return;
      if (s.auth === "key") connectWith({ ...s, keyfile: s.keyfile });
      else openConnect(s);
    });
    // 会话行右键：连上、改参数、复制地址、删掉这条记录
    row.addEventListener("contextmenu", (ev) => {
      ev.preventDefault();
      const key = sessionKey(s);
      showCtx(ev.clientX, ev.clientY, [
        {
          label: "连接",
          hint: s.auth === "key" ? "密钥" : "要输密码",
          run: () => (s.auth === "key" ? connectWith({ ...s, keyfile: s.keyfile }) : openConnect(s)),
        },
        { label: "编辑连接参数", run: () => openConnect(s) },
        { label: "重命名", hint: s.name ? "" : "默认 用户名@主机", run: () => startRename(row, s) },
        { sep: true },
        { label: "分到分组…", hint: groupsOf(key) || "未分组", run: () => openGroupModal(s) },
        ...[...new Set(all.map((x) => groupsOf(sessionKey(x))).filter(Boolean))]
          .sort((a, b) => a.localeCompare(b, "zh"))
          .slice(0, 3)
          .map((tag) => ({
            icon: ICO_DIR,
            label: tag,
            run: () => {
              setGroups(key, tag);
              renderSessions();
            },
          })),
        groupsOf(key)
          ? { label: "移出分组", run: () => { setGroups(key, ""); renderSessions(); } }
          : { sep: true },
        { sep: true },
        { label: "复制地址", hint: `${s.user}@${s.host}:${s.port ?? 22}`, run: () => copyText(key) },
        { label: "复制 ssh 命令", run: () => copyText(`ssh ${s.user}@${s.host} -p ${s.port ?? 22}`) },
        { sep: true },
        { label: "从列表删除", danger: true, run: () => removeSession(key) },
      ]);
    });
    anchor.after(row);
    anchor = row;
    }
  }
  renderRailTiles(list);
}

// rail 图标栏：折叠态只剩这一列，它就是同一份会话清单的缩略形态。
// 规则：一条会话一个方块，字形取备注名/主机名首字——全用同一个服务器图标等于全都认不出，
// 缩略形态就失去意义；连没连上不画假状态点，那是终端才知道的事。
function renderRailTiles(list) {
  const box = document.getElementById("rail-tiles");
  if (!box) return;
  box.textContent = "";
  const all = list || [];
  // 缩略格的字形在整列里得互不相同：两条「线上 Web」「线上 Web 备」取前两字会撞，
  // 撞了就换这一格名的尾字，同一个字撞两次才认命用重复字形。
  const taken = new Set();
  for (const s of all) {
    const key = sessionKey(s);
    const label = s.name || `${s.user}@${s.host}`;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "rail-tile";
    btn.dataset.key = key;
    btn.title = `${label} · ${key}`;
    btn.setAttribute("aria-label", label);
    const glyph = document.createElement("span");
    glyph.className = "tile-glyph";
    // 字形跟着「显示名」走：起过名取名字，没起名取「用户名@主机」，和列表里的第一行永远同名
    const raw = (s.name || `${s.user}@${s.host}` || "?").trim();
    let g = raw.slice(0, 2).toUpperCase();
    if (taken.has(g)) g = (raw.slice(-1) || g).toUpperCase();
    if (taken.has(g)) g = raw.slice(0, 2).toUpperCase();
    taken.add(g);
    glyph.textContent = g;
    btn.append(glyph);
    // v6.5：轨里只放字形。v5 给 M3 塞过一行主机名标签（那时轨是 80 宽），
    // 到 48 宽轨后那行字横着压到终端上，已在 P-17 里删掉，别再加回来。
    btn.addEventListener("click", () => {
      // 折叠态下点图标要能立刻用：直接打开连接框（等同列表里单击）
      openConnect(s);
    });
    btn.addEventListener("dblclick", () => {
      if (s.auth === "key") connectWith({ ...s, keyfile: s.keyfile });
      else openConnect(s);
    });
    box.append(btn);
  }
  // 轨是 overflow:hidden，塞不下的会话必须在轨道里说出来：
  // 「还剩 N 条」比静默截断诚实，点它就是把整条栏展开看全。
  const rail = document.getElementById("rail");
  if (!rail) return;
  const limit = rail.getBoundingClientRect().bottom - 6;
  const kids = [...box.children];
  let firstCut = kids.length;
  for (let i = 0; i < kids.length; i++) {
    if (kids[i].getBoundingClientRect().bottom > limit) {
      firstCut = i;
      break;
    }
  }
  if (firstCut < kids.length) {
    for (let i = firstCut; i < kids.length; i++) kids[i].remove();
    let hidden = kids.length - firstCut;
    // 再让出一格给「+N」，否则计数本身也会被裁掉
    if (box.lastElementChild) {
      box.lastElementChild.remove();
      hidden += 1;
    }
    const more = document.createElement("button");
    more.type = "button";
    more.className = "rail-more";
    more.textContent = `+${hidden}`;
    more.title = `还有 ${hidden} 条会话，展开面板查看`;
    more.setAttribute("aria-label", `还有 ${hidden} 条会话，展开面板查看`);
    more.addEventListener("click", () => applyFold(false));
    box.append(more);
  }
}
// 窗口变高变矮，能塞几条就变了——重算一次，别让计数停在旧值上
let railFitTimer = 0;
window.addEventListener("resize", () => {
  clearTimeout(railFitTimer);
  railFitTimer = setTimeout(() => {
    const main = document.querySelector(".main");
    if (main && main.classList.contains("collapsed")) renderSessions();
  }, 180);
});

// 会话搜索：边打边筛，Esc 清空
document.getElementById("sess-search").addEventListener("input", renderSessions);
document.getElementById("sess-search").addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    e.currentTarget.value = "";
    renderSessions();
  }
});

// ---------- 分到分组 ----------
let groupTarget = null;
const groupModal = document.getElementById("group-modal");
function openGroupModal(s) {
  groupTarget = { key: sessionKey(s), label: s.name || `${s.user}@${s.host}` };
  document.getElementById("group-target").textContent = groupTarget.label;
  const input = document.getElementById("f-group");
  input.value = groupsOf(groupTarget.key);
  groupModal.classList.add("open");
  input.focus();
  input.select();
}
document.getElementById("btn-group-cancel").addEventListener("click", () =>
  groupModal.classList.remove("open")
);
document.getElementById("btn-group-ok").addEventListener("click", () => {
  const tag = document.getElementById("f-group").value.trim();
  if (groupTarget) setGroups(groupTarget.key, tag);
  groupModal.classList.remove("open");
  renderSessions();
});
document.getElementById("f-group").addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    document.getElementById("btn-group-ok").click();
  }
});

// 导入来源收进一个下拉：一处入口，三个来源在里面选，不再各占一行挤掉会话列表。
const importWrap = document.getElementById("sess-import");
const importBtn = document.getElementById("btn-import");
const importMenu = document.getElementById("import-menu");
function setImportOpen(open) {
  importMenu.hidden = !open;
  importBtn.setAttribute("aria-expanded", open ? "true" : "false");
}
importBtn.addEventListener("click", (e) => {
  e.stopPropagation();
  setImportOpen(importMenu.hidden);
});
// 点别处、按 Esc 都收起；菜单里选中一项后也立刻收起，别等下次点击
document.addEventListener("click", (e) => {
  if (!importWrap.contains(e.target)) setImportOpen(false);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !importMenu.hidden) setImportOpen(false);
});

document.getElementById("btn-import-winscp").addEventListener("click", async () => {
  setImportOpen(false);
  if (!bridge) return toast("导入需要在桌面版里用");
  try {
    const res = await bridge.invoke("sessions_import_winscp", { path: null });
    const parsed = JSON.parse(String(res.json ?? "{}"));
    sessionStore.records = Array.isArray(parsed.records) ? parsed.records : [];
    renderSessions();
    const added = Number(res.added ?? 0);
    const skipped = Number(res.skipped ?? 0);
    if (added > 0) {
      toast(`从 WinSCP 导入 ${added} 台主机${skipped ? `，跳过 ${skipped} 项` : ""}`);
    } else {
      toast(skipped ? `没有新主机（跳过 ${skipped} 项）` : "WinSCP 配置里没有可导入的站点");
    }
  } catch (err) {
    toast(`导入失败：${explainError("sessions_import_winscp", String(err))}`);
  }
});

document.getElementById("btn-import-xshell").addEventListener("click", async () => {
  setImportOpen(false);
  if (!bridge) return toast("导入需要在桌面版里用");
  try {
    const res = await bridge.invoke("sessions_import_xshell", { dir: null });
    const parsed = JSON.parse(String(res.json ?? "{}"));
    sessionStore.records = Array.isArray(parsed.records) ? parsed.records : [];
    renderSessions();
    const added = Number(res.added ?? 0);
    const skipped = Number(res.skipped ?? 0);
    if (added > 0) {
      toast(`从 Xshell 导入 ${added} 台主机${skipped ? `，跳过 ${skipped} 项` : ""}`);
    } else {
      toast(skipped ? `没有新主机（跳过 ${skipped} 项）` : "Xshell 会话目录里没有可导入的主机");
    }
  } catch (err) {
    toast(`导入失败：${explainError("sessions_import_xshell", String(err))}`);
  }
});

document.getElementById("btn-import-ssh").addEventListener("click", async () => {
  setImportOpen(false);
  if (!bridge) return toast("导入需要在桌面版里用");
  try {
    const res = await bridge.invoke("sessions_import_ssh_config", { path: null });
    const parsed = JSON.parse(String(res.json ?? "{}"));
    sessionStore.records = Array.isArray(parsed.records) ? parsed.records : [];
    renderSessions();
    const added = Number(res.added ?? 0);
    const skipped = Number(res.skipped ?? 0);
    if (added > 0) {
      toast(`从 ssh config 导入 ${added} 台主机${skipped ? `，跳过 ${skipped} 项` : ""}`);
    } else {
      toast(skipped ? `没有新主机（跳过 ${skipped} 项）` : "配置里没有可导入的主机");
    }
  } catch (err) {
    toast(`导入失败：${explainError("sessions_import_ssh_config", String(err))}`);
  }
});

async function connectWith(spec) {
  const host = String(spec.host ?? "").trim();
  const port = Number(spec.port ?? 22) || 22;
  const user = String(spec.user ?? "").trim();
  if (!host || !user) return toast("主机和用户名都要填");
  const auth = spec.auth === "key" ? "key" : "password";
  const typed = auth === "password" ? String(spec.password ?? "") : "";
  const remember = Boolean(spec.remember);
  const credKeyId = credKey(user, host, port);
  let password = null;
  if (auth === "password") {
    password = typed;
    // 输入框留空时用存过的口令，这样"记住口令"才真的省事
    if (!password) password = await credPeek(credKeyId);
    if (!password) return toast("密码没填");
  }
  const keyfile = auth === "key" ? String(spec.keyfile ?? "").trim() : null;
  // 名称留空不编假名字：渲染层按「用户名@主机」回退，用户起过名才落盘
  const name = String(spec.name ?? "").trim().slice(0, 24);
  if (auth === "key" && !keyfile) return toast("私钥路径没填");

  let jump = null;
  if (spec.jump && String(spec.jump.host ?? "").trim()) {
    const jhost = String(spec.jump.host).trim();
    const jport = Number(spec.jump.port ?? 22) || 22;
    const juser = String(spec.jump.user ?? "").trim();
    const jpassword = String(spec.jump.password ?? "");
    const jkey = String(spec.jump.keyfile ?? "").trim();
    if (!juser) return toast("跳板机用户名没填");
    if (!jpassword && !jkey) return toast("跳板机要给密码或私钥路径");
    jump = { host: jhost, port: jport, user: juser, password: jpassword || null, keyfile: jkey || null };
  }

  const btn = document.getElementById("btn-connect");
  btn.disabled = true;
  btn.textContent = "连接中…";
  ensureTerminal();
  setStatus(`连接 ${user}@${host}:${port}…`);

  try {
    const channel = new window.__TAURI__.core.Channel();
    channel.onmessage = (note) => {
      document.getElementById("handshake-note").textContent = note
        ? `指纹 ${String(note).split("|")[0]}`
        : "";
    };
    const id = await bridge.invoke("ssh_connect", {
      host, port, user, password, keyfile, jump,
      cols: term.cols, rows: term.rows,
      onHandshake: channel,
    });
    modal.classList.remove("open");
    setStatus(`已连接 ${user}@${host}:${port}`, "ok");
    saveSession({ host, port, user, auth, keyfile, ...(name ? { name } : {}) }); // 会话清单仍不存密码，密码走加密的凭据文件
    // 记住口令：勾了就存密文；取消勾选就把旧的那份删掉——别留一条用户以为已经删了口令
    if (auth === "password") {
      if (remember && typed) await call("cred_set", { key: credKeyId, password: typed });
      else if (!remember) await call("cred_forget", { key: credKeyId });
    }
    // 连接成功后开一个新标签，标题就是 user@host；旧本地标签留着不动
    const tab = createTab(`${user}@${host}`, id);
    // 记下"怎么连的"：这个标签分屏时要用同一套参数再建一条通道
    tab.spec = { host, port, user, auth, keyfile, jump };
    tab.cell.term.write(`\r\n\x1b[2m—— 已连接 ${user}@${host}:${port} ——\x1b[0m\r\n`);
    tab.cell.term.focus();
    const home = await call("sftp_home", { id });
    if (home) setCellHome(tab.cell, home);
    // 先问清这一台走 SFTP 还是 SCP，再列目录：标签写错了，后面每一步都会被误解
    await refreshFilesMode();
    if (home) loadRemote(home);
  } catch (err) {
    const raw = String(err);
    if (raw.includes("JUMPHOSTKEY_CHANGED")) {
      const [, jhost, jport, previous, current] = raw.split("|");
      const hostText = jhost.includes(":") ? `[${jhost}]` : jhost;
      const where = `${hostText}:${jport}`;
      setStatus("跳板机主机密钥变了，已停手", "bad");
      toast("跳板机的指纹与上次记录不一致，连接已中止");
      term.write(
        `\r\n\x1b[31m跳板机主机密钥变了！\x1b[0m\r\n` +
          `  跳板机：${where}\r\n  记录：${previous}\r\n  本次：${current}\r\n` +
          `这是跳板机自己的指纹，不是目标主机的。确认跳板机没被替换后再继续。\r\n`
      );
      showHostkeyPrompt(`跳板机 ${where}`, previous, current, async () => {
        if (!(await trustHostKey(jhost, Number(jport) || 22, current))) return;
        const again = document.getElementById("btn-connect");
        if (again && !again.disabled) again.click();
      });
    } else if (raw.includes("HOSTKEY_CHANGED")) {
      const [, previous, current] = raw.split("|");
      setStatus("主机密钥变了，已停手", "bad");
      toast("主机密钥与上次记录不一致，连接已中止");
      term.write(
        `\r\n\x1b[31m主机密钥变了！\x1b[0m\r\n` +
          `  记录：${previous}\r\n  本次：${current}\r\n` +
          `指纹对不上，我先没连。弹窗里可以当场确认：认这台机器就记下新指纹并重连。\r\n`
      );
      showHostkeyPrompt(`${user}@${host}:${port}`, previous, current, async () => {
        if (!(await trustHostKey(host, port, current))) return;
        const again = document.getElementById("btn-connect");
        if (again && !again.disabled) again.click();
      });
    } else {
      const friendly = explainError("ssh_connect", raw);
      setStatus("连接失败", "bad");
      term.write(`\r\n\x1b[31m连接失败：${friendly}\x1b[0m\r\n`);
      toast(friendly);
    }
  } finally {
    btn.disabled = false;
    btn.textContent = "连接";
  }
}

// ---------- 快速连接 ----------
// 一行 "user@host:port"（也认 ssh:// 前缀和 [v6] 写法）解析成连接参数，
// 然后打开面板预填 —— 密码仍然现填，不落任何库。同主机有旧记录就把端口/认证方式当模板。
function parseQuickSpec(text, records = []) {
  let v = String(text ?? "").trim().replace(/^ssh:\/\//i, "");
  const slash = v.indexOf("/");
  if (slash > 0) v = v.slice(0, slash);
  if (!v) return null;
  let user = "";
  let rest = v;
  const at = v.lastIndexOf("@");
  if (at >= 0) {
    user = v.slice(0, at).trim();
    rest = v.slice(at + 1).trim();
  }
  let host = rest;
  let port = 22;
  const bracketed = rest.match(/^\[([^\]]+)\](?::(\d+))?$/);
  if (bracketed) {
    host = bracketed[1];
    if (bracketed[2]) port = Number(bracketed[2]);
  } else if (rest.includes(":")) {
    const [h, p] = rest.split(":");
    host = h;
    if (/^\d+$/.test(p ?? "")) port = Number(p);
  }
  host = host.trim();
  if (!host) return null;
  const tpl = records.find((r) => r.host === host && (!user || r.user === user))
    ?? records.find((r) => r.host === host);
  if (!user && tpl?.user) user = tpl.user;
  if (port === 22 && tpl?.port) port = Number(tpl.port) || 22;
  if (!user) user = localStorage.getItem("portio.user") ?? "";
  return {
    host,
    port: port || 22,
    user,
    auth: tpl?.auth === "key" ? "key" : "password",
    keyfile: tpl?.keyfile ?? "",
  };
}

function quickConnect() {
  const input = document.getElementById("quick-input");
  const spec = parseQuickSpec(input.value, sessionStore.records);
  if (!spec) return toast("先写一台主机，例如 deploy@10.0.8.12:2222");
  openConnect(spec);
  if (spec.user) localStorage.setItem("portio.user", spec.user);
}

document.getElementById("btn-quick").addEventListener("click", quickConnect);
document.getElementById("quick-input").addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    quickConnect();
  }
});

document.getElementById("btn-connect").addEventListener("click", async () => {
  const user = document.getElementById("f-user").value.trim();
  if (user) localStorage.setItem("portio.user", user);
  await connectWith({
    name: document.getElementById("f-name").value,
    host: document.getElementById("f-host").value,
    port: Number(document.getElementById("f-port").value || 22),
    user,
    auth: authSelect.value,
    password: document.getElementById("f-password").value,
    keyfile: document.getElementById("f-key").value,
    remember: document.getElementById("f-remember").checked,
    jump: document.getElementById("j-host").value.trim()
      ? {
          host: document.getElementById("j-host").value.trim(),
          port: Number(document.getElementById("j-port").value || 22),
          user: document.getElementById("j-user").value.trim(),
          password: document.getElementById("j-password").value,
          keyfile: document.getElementById("j-key").value,
        }
      : null,
  });
});

if (location.hash.startsWith("#jump-demo")) {
  openConnect({
    host: "10.0.0.12",
    port: 22,
    user: "deploy",
    auth: "password",
    jump: { host: "10.0.0.2", port: 22, user: "root", password: "demo-pass", keyfile: "" },
  });
  applyTheme(location.hash === "#jump-demo-light" ? "light" : "dark");
}

if (location.hash === "#jump-test") {
  const fails = [];
  const ok = (cond, msg) => { if (!cond) fails.push(msg); };
  const seen = {};
  try {
    openConnect({
      host: "10.0.0.12",
      port: 22,
      user: "deploy",
      auth: "password",
      jump: { host: "10.0.0.2", port: 2222, user: "root", password: "pw", keyfile: "" },
    });
    ok(document.getElementById("jump-box").hidden === false, "带跳板机预填时应展开");
    ok(document.getElementById("jump-toggle").getAttribute("aria-expanded") === "true", "展开时 aria 应为 true");
    ok(document.getElementById("j-host").value === "10.0.0.2", "跳板机地址应回填");
    ok(document.getElementById("j-port").value === "2222", "跳板机端口应回填");
    ok(document.getElementById("j-password").value === "pw", "跳板机口令应回填到密码框");
    setJumpOpen(false);
    ok(document.getElementById("jump-box").hidden === true, "收起后字段应隐藏");
    setJumpOpen(true);
    ok(document.getElementById("jump-box").hidden === false, "再次展开应恢复");

    openConnect({ host: "10.0.0.13", port: 22, user: "deploy", auth: "password" });
    ok(document.getElementById("jump-box").hidden === true, "无跳板机的预填应收起");
    ok(document.getElementById("j-host").value === "", "无跳板机时应清空地址");
    ok(document.getElementById("j-port").value === "22", "无跳板机时端口回到 22");
    seen.jump = true;
    seen.reset = true;
  } catch (err) {
    fails.push(`核跳板机面板时抛了异常：${err && err.message ? err.message : err}`);
  } finally {
    modal.classList.remove("open");
  }
  document.title = fails.length
    ? `JUMP-SELFTEST-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
    : `JUMP-SELFTEST-OK ${JSON.stringify(seen)}`;
}


// 分组的核验入口：两台生产、一台测试（已折叠）、一台未分组
if (location.hash.startsWith("#groups-demo")) {
  saveSession({ host: "web-01.prod", port: 22, user: "deploy", auth: "key", keyfile: "~/.ssh/id_ed25519" });
  saveSession({ host: "db-01.prod", port: 2222, user: "dba", auth: "password" });
  saveSession({ host: "stage-01", port: 22, user: "qa", auth: "password" });
  saveSession({ host: "10.0.8.12", port: 22, user: "root", auth: "password" });
  setGroups("deploy@web-01.prod:22", "生产");
  setGroups("dba@db-01.prod:2222", "生产");
  setGroups("qa@stage-01:22", "测试");
  localStorage.setItem(GFOLD_KEY, JSON.stringify(["测试"]));
  renderSessions();
}

// 快速连接的核验入口：填好一行再打开面板，看解析结果对不对
if (location.hash.startsWith("#quick-demo")) {
  saveSession({ host: "10.0.8.12", port: 2222, user: "deploy", auth: "key", keyfile: "~/.ssh/id_ed25519" });
  document.getElementById("quick-input").value = "deploy@10.0.8.12:2222";
  quickConnect();
}

// 已知主机的核验入口：无头页面没有后端，先塞几条假记录看版式与删除交互
if (location.hash.startsWith("#hosts-demo")) {
  hostDemo = [
    { host: "web-01.prod", port: 22, fingerprint: "SHA256:9fKq2mZpQ0aBcDeFgHiJkLmNoPqRsTuVwXyZ01234" },
    { host: "10.0.8.12", port: 2222, fingerprint: "SHA256:Zx81MnBvC3xY7tReWqAsDfGhJkLzXcVbNm1234567" },
    { host: "stage-01.internal.example.com", port: 22, fingerprint: "SHA256:Qw3ErTyUiOpAsDfGhJkLzXcVbNm1234567890abcd" },
  ];
  toggleSettings(true, "system");
  // 截图用：已知主机在「系统」分类底部。`#hosts-demo-tail` 把右侧内容滚到底，
  // 目录不跟着动；`#hosts-demo` 仍拍面板顶部。
  if (location.hash.startsWith("#hosts-demo-tail")) {
    const tail = () => {
      const page = document.getElementById("set-page");
      if (page) page.scrollTop = page.scrollHeight - page.clientHeight;
    };
    setTimeout(() => {
      tail();
      requestAnimationFrame(tail);
    }, 200);
  }
}

// 截图用：只把设置面板打开、不预选任何一项，拍「自定义」面板的本来样子
if (location.hash === "#settings-demo") toggleSettings(true, "appearance", false);
if (location.hash === "#settings-demo-terminal") toggleSettings(true, "terminal", false);
if (location.hash === "#settings-demo-transfer") toggleSettings(true, "transfer", false);
if (location.hash === "#settings-demo-system") toggleSettings(true, "system", false);
// 截图用：分类页要能强制深 / 浅，不然会跟着系统主题走。
if (/^#settings-demo-(dark|light)$/.test(location.hash)) {
  applyTheme(location.hash.endsWith("light") ? "light" : "dark");
  toggleSettings(true, "appearance", false);
}
if (/^#settings-demo-terminal-(dark|light)$/.test(location.hash)) {
  applyTheme(location.hash.endsWith("light") ? "light" : "dark");
  toggleSettings(true, "terminal", false);
}

// 会话清单以前端内存镜像为准，启动时从磁盘拉一次
if (location.hash.startsWith("#find-demo")) {
  // 终端里本来就有启动 banner，直接拿它当搜索素材，验证全链路：扫 buffer → 高亮 → 计数
  const q = location.hash.includes("?")
    ? new URLSearchParams(location.hash.split("?")[1]).get("q") ?? "Portio"
    : "Portio";
  setTimeout(() => {
    findToggle(true);
    findInput.value = q;
    findRefresh();
  }, 60);
}

if (location.hash.startsWith("#sess-demo") || location.hash.startsWith("#import-demo") || location.hash.startsWith("#split-demo") || location.hash.startsWith("#panels-demo") || location.hash.includes("ctx-demo")) {
  saveSession({ host: "web-01.example.com", port: 22, user: "deploy", auth: "key", keyfile: "~/.ssh/id_ed25519" });
  saveSession({ host: "10.0.8.12", port: 2222, user: "root", auth: "password" });
  // 再塞一条"从没用过"的记录，好核对"更早"这组标题
  sessionStore.records.push({ host: "db-02.internal", port: 22, user: "dba", auth: "password", last_used: 0 });
  persistSessions();
  renderSessions();
  const q = new URLSearchParams(location.hash.slice(1)).get("q");
  if (q) {
    document.getElementById("sess-search").value = q;
    renderSessions();
  }
  // 截图用：把导入来源的下拉真正展开（走的是按钮自己的 click，不是另画一份菜单）
  if (location.hash.startsWith("#import-demo")) setImportOpen(true);
} else if (!location.hash.startsWith("#groups-demo")) {
  loadSessions();
}

// 核验用：#panels-demo?skin=hig|fluent|m3|ant&theme=dark|light&state=collapsed|sess|files|pinned
// 走的是产品自己的 applyFold / applyFilesFold / openSidebarPeek / openFilesPeek，不另摆一套假状态。
if (location.hash.startsWith("#panels-demo")) {
  const state = window.__PANEL_STATE || "collapsed";
  // 无头截图抓不到过渡终态，干脆关掉过渡
  const still = document.createElement("style");
  still.textContent = "*{transition:none!important}";
  document.head.append(still);
  setTimeout(() => {
    const pinned = state === "pinned";
    applyFold(!pinned);
    applyFilesFold(!pinned);
    if (state === "sess") openSidebarPeek();
    if (state === "files") openFilesPeek();
    if (state === "narrow") applyResponsive();
  }, 80);
  // 截图用：终端里塞一段真实的登录 + ls 输出。产品图停在空终端上，看不出这东西在干活。
  setTimeout(() => {
    const cell = tabs[0] && tabs[0].cells[0];
    if (!cell || !cell.term) return;
    const Z = "\x1b[0m", D = "\x1b[2m", Dd = "\x1b[1;34m", Ex = "\x1b[1;32m";
    const p = "\x1b[32mdeploy@web-01\x1b[0m:\x1b[34m~ \x1b[0m$ ";
    cell.term.write([
      D + "Last login: Mon Nov 30 18:31:02 2026 from 10.0.8.1" + Z,
      p + "ls -la",
      "total 44",
      D + "drwxr-x---  6 deploy deploy 4096 " + Z + "Nov 30 18:24 " + Dd + "." + Z,
      D + "drwxr-xr-x  4 root   root   4096 " + Z + "Nov 18 09:12 " + Dd + ".." + Z,
      D + "-rw-------  1 deploy deploy 2831 " + Z + "Nov 30 18:20 .bash_history",
      D + "drwxr-xr-x  3 deploy deploy 4096 " + Z + "Nov 29 22:41 " + Dd + "app" + Z,
      D + "drwxr-xr-x  2 deploy deploy 4096 " + Z + "Nov 30 11:02 " + Dd + "backups" + Z,
      D + "-rwxr-xr-x  1 deploy deploy  512 " + Z + "Nov 24 08:15 " + Ex + "deploy.sh" + Z,
      p + "cd app && ls",
      Dd + "current" + Z + "  " + Dd + "releases" + Z + "  " + Dd + "shared" + Z,
      p,
    ].join("\r\n") + "\r\n");
  }, 160);
  // 截图用：两栏塞一份真实目录。空表头 + 两张虚线框看起来像没做完，不是产品该有的样子。
  setTimeout(() => {
    const now = Math.floor(Date.now() / 1000);
    const M = (d) => now - d * 86400;
    const rem = document.getElementById("remote-list");
    const loc = document.getElementById("local-list");
    if (rem) {
      renderList(rem, [
        { name: "app", path: "/srv/app/app", is_dir: true, size: 4096, perm: "drwxr-xr-x", modified: M(1) },
        { name: "backups", path: "/srv/app/backups", is_dir: true, size: 4096, perm: "drwxr-xr-x", modified: M(0) },
        { name: "releases", path: "/srv/app/releases", is_dir: true, size: 4096, perm: "drwxr-xr-x", modified: M(9) },
        { name: "shared", path: "/srv/app/shared", is_dir: true, size: 4096, perm: "drwxr-x---", modified: M(4) },
        { name: "deploy.sh", path: "/srv/app/deploy.sh", is_dir: false, size: 512, perm: "-rwxr-xr-x", modified: M(6) },
        { name: "docker-compose.yml", path: "/srv/app/docker-compose.yml", is_dir: false, size: 1284, perm: "-rw-r--r--", modified: M(3) },
        { name: "nginx.conf", path: "/srv/app/nginx.conf", is_dir: false, size: 2401, perm: "-rw-r--r--", modified: M(3) },
      ], "remote");
    }
    if (loc) {
      renderList(loc, [
        { name: "portio", path: "C:/work/portio", is_dir: true, size: 0, modified: M(0) },
        { name: "docs", path: "C:/work/docs", is_dir: true, size: 0, modified: M(2) },
        { name: "notes.md", path: "C:/work/notes.md", is_dir: false, size: 3201, modified: M(1) },
      ], "local");
    }
    const rp = document.getElementById("remote-path");
    if (rp) rp.value = "/srv/app";
    const lp = document.getElementById("local-path");
    if (lp) lp.value = "C:/work/portio";
  }, 220);
}

// 面板 v5 的格位状态与量测：#panels-demo?state=collapsed|sess|files|pinned|armed|armed-files&measure=1
// 只走产品自己的状态机，不另摆一套假界面；measure=1 把矩形与不透明度吐成 <pre id="measure">。
if (location.hash.startsWith("#panels-demo")) {
  const qs5 = location.hash.includes("?") ? location.hash.slice(location.hash.indexOf("?") + 1) : "";
  const P5 = new URLSearchParams(qs5);
  const st5 = window.__PANEL_STATE || "collapsed";
  if (st5 === "armed") setTimeout(() => setSessArmed(true), 140);
  if (st5 === "armed-files") setTimeout(() => { splitEl.dataset.filesArmed = "true"; }, 140);
  if (window.__PANEL_MEASURE === "1") {
    setTimeout(() => {
      const R = (el) => {
        if (!el) return [0, 0, 0, 0];
        const r = el.getBoundingClientRect();
        return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)];
      };
      const op = (el) => (el ? +getComputedStyle(el).opacity : -1);
      // 四角圆角：按 TL/TR/BR/BL 顺序，量的是真实计算值，不是令牌文本
      const r4 = (el) => {
        if (!el) return [0, 0, 0, 0];
        const c = getComputedStyle(el);
        return [c.borderTopLeftRadius, c.borderTopRightRadius, c.borderBottomRightRadius, c.borderBottomLeftRadius]
          .map((v) => Math.round(parseFloat(v)) || 0);
      };
      const cueS = document.getElementById("cue-sess");
      const cueF = document.getElementById("cue-files");
      const data = {
        state: st5,
        ds: { sessOpen: mainEl.dataset.sessOpen, sessPinned: mainEl.dataset.sessPinned,
              sessArmed: mainEl.dataset.sessArmed, filesOpen: splitEl.dataset.filesOpen,
              filesPinned: splitEl.dataset.filesPinned, filesArmed: splitEl.dataset.filesArmed },
        cols: getComputedStyle(mainEl).gridTemplateColumns.split(" ").map((v) => Math.round(parseFloat(v)) || 0),
        rail: R(railEl), sidebar: R(sidebarPane), stage: R(stageEl), term: R(document.querySelector(".pane.term")),
        files: R(filesPane),
        cueSess: R(cueS), cueSessOp: op(cueS), cueFiles: R(cueF), cueFilesOp: op(cueF),
        railDisplay: railEl ? getComputedStyle(railEl).display : "none",
        railOp: railEl ? getComputedStyle(railEl).opacity : "?",
        railZ: railEl ? getComputedStyle(railEl).zIndex : "?",
        vw: window.innerWidth,
        hzFiles: R(document.querySelector(".hz-files")),
        sideRadius: parseFloat(getComputedStyle(sidebarPane).borderTopLeftRadius) || 0,
        filesRadius: filesPane ? parseFloat(getComputedStyle(filesPane).borderTopLeftRadius) || 0 : 0,
        rSide: r4(sidebarPane), rFiles: r4(filesPane), rTerm: r4(document.querySelector(".pane.term")),
        // 头部那颗 + ：折叠是方块、展开是整行，两态同一元素（v6.3）
        newBtn: R(document.getElementById("btn-new-rail-icon")),
        // 图标本体也要量：折叠态只有 40 宽，文字占位会把 svg 挤成 0（v6.3 回归过一次）
        newBtnIcon: R(document.querySelector("#btn-new-rail-icon svg")),
        head: R(document.querySelector(".sess-main .rail-head")),
        // 标题文字线：图标列收窄后应与 + 同一条内距线（v6.4）
        headText: R(document.querySelector(".sess-main .rail-head h2")),
        row0: R(document.querySelector(".sess-row")),
        rowTab: (() => {
          const el = document.querySelector(".sess-row");
          return el ? el.tabIndex : -999;
        })(),
        moreBtn: R(document.querySelector("#rail-tiles .rail-more")),
        // 缩略格底块：库里没会话时也能量——临时插一个同 class 的元素读 ::before
        tileBg: (() => {
          const box = document.getElementById("rail-tiles");
          if (!box) return null;
          const probe = document.createElement("div");
          probe.className = "rail-tile";
          box.append(probe);
          const cs = getComputedStyle(probe, "::before");
          const out = { bg: cs.backgroundColor, w: parseFloat(cs.width) };
          probe.remove();
          return out;
        })(),
        // 缩略格里只许有字形（P-17）：v5 的轨内主机名标签在 48 轨里会横向压到终端
        tileKids: (() => {
          const box = document.getElementById("rail-tiles");
          const t = box ? box.querySelector(".rail-tile") : null;
          if (!t) return null;
          const kids = [...t.children].map((e) => e.className.split(" ")[0]);
          return { kids, over: t.scrollWidth - t.clientWidth };
        })(),
        newBtnLblOp: (() => {
          const l = document.querySelector("#btn-new-rail-icon .lbl");
          return l ? +(+getComputedStyle(l).opacity).toFixed(2) : -1;
        })(),
        gapTermBottom: Math.round(stageEl.getBoundingClientRect().bottom - document.querySelector(".pane.term").getBoundingClientRect().bottom),
        gapFilesBottom: filesPane ? Math.round(stageEl.getBoundingClientRect().bottom - filesPane.getBoundingClientRect().bottom) : 0,
        sideZ: getComputedStyle(sidebarPane).zIndex,
        sideTop: getComputedStyle(sidebarPane).top,
        // 标题区的"层数"：结构差异不能只靠数值。Fluent 2 是两行（标题行 + 命令栏），
        // 其余三套是一行——命令区 .cmd-row 在它们那里是 display:contents，等于没有这层。
        titlebar: R(document.querySelector(".titlebar")),
        titleRows: getComputedStyle(document.querySelector(".titlebar")).gridTemplateRows,
        cmdDisplay: getComputedStyle(document.querySelector(".cmd-row")).display,
        cmd: R(document.querySelector(".cmd-row")),
        winCtl: R(document.querySelector(".win-ctl")),
        ph: R(document.querySelector(".pane.term .pane-head")),
        phLbl: R(document.querySelector(".pane.term .pane-head .label")),
        phIcon: R(document.querySelector(".pane.term .pane-head .icon-btn")),
        phBorder: (() => { const el = document.querySelector(".pane.term .pane-head"); return el ? parseFloat(getComputedStyle(el).borderBottomWidth) || 0 : -1; })(),
        phLblBorder: (() => { const el = document.querySelector(".pane.term .pane-head .label"); return el ? parseFloat(getComputedStyle(el).borderBottomWidth) || 0 : -1; })(),
        stageBar: R(document.querySelector(".stage-bar")),
        sbTitle: R(document.querySelector(".stage-bar .stage-title")),
        sbSeg: R(document.querySelector(".stage-bar .mode-seg")),
        sbTools: R(document.querySelector(".stage-bar .tools")),
        sbDiv: R(document.querySelector(".stage-bar .sb-div")),
        sbDivDisp: getComputedStyle(document.querySelector(".stage-bar .sb-div")).display,
        sbBorder: parseFloat(getComputedStyle(document.querySelector(".stage-bar")).borderBottomWidth) || 0,
        tool1: R(document.querySelector(".stage-bar .tools .ghost")),
        toolLbl: R(document.querySelector(".stage-bar .tools .ghost .lbl")),
        // 双栏容器：四套的容器语义不同（连续面 / 独立卡 / 边框盒），只靠数值判不出来，得量缝隙与包边
        splitGap: (() => parseFloat(getComputedStyle(document.querySelector(".pane.term")).marginRight) || 0)(),
        paneR: (() => { const cs = getComputedStyle(document.querySelector(".pane.term")); return [parseFloat(cs.borderTopLeftRadius) || 0, parseFloat(cs.borderBottomLeftRadius) || 0]; })(),
        paneEdge: (() => { const el = document.querySelector(".pane.term"); return el ? parseFloat(getComputedStyle(el).borderTopWidth) || 0 : -1; })(),
        paneInset: (() => { const el = document.querySelector(".pane.term"); return el ? parseFloat(getComputedStyle(el).paddingTop) || 0 : -1; })(),
        splitterW: (() => { const el = document.querySelector("#gutter-split"); return el ? parseFloat(getComputedStyle(el, "::before").width) || 0 : -1; })(),
        sideEdge: (() => { const el = document.querySelector(".sidebar"); return el ? parseFloat(getComputedStyle(el).borderRightWidth) || 0 : -1; })(),
        tabs: R(document.querySelector(".tabs")),
        tab1: R(document.querySelector(".tab")),
        tab1R: (() => {
          const el = document.querySelector(".tab");
          return el ? Math.round(parseFloat(getComputedStyle(el).borderTopLeftRadius)) || 0 : -1;
        })(),
      };
      const pre = document.createElement("pre");
      pre.id = "measure";
      pre.textContent = JSON.stringify(data);
      document.body.append(pre);
      document.title = "MEASURE-OK";
    }, 900);
  }
}

// ---------- 后端事件 ----------
if (window.__TAURI__?.event) {
  window.__TAURI__.event.listen("shell", (e) => {
    const { id, kind, text } = e.payload ?? {};
    // 按会话 id 找到它所属的那一格，后台标签 / 分屏里另一格的输出也要落到自己的终端里
    const cell = cellBySid(id);
    if (!cell) return;
    const t = cell.term;
    if (kind === "output") t.write(text);
    if (kind === "exit") t.write(`\r\n\x1b[2m[进程退出 ${text}]\x1b[0m\r\n`);
    if (kind === "error") t.write(`\r\n\x1b[31m${text}\x1b[0m\r\n`);
    if (kind === "closed") {
      t.write("\r\n\x1b[2m[连接已断开]\x1b[0m\r\n");
      cell.sid = null;
      if (activeId === cell.tab.id) {
        sessionId = cell.tab.cell.sid;
        setStatus("连接已断开", "bad");
      }
      renderTabs();
    }
  });
}

// Ctrl+T 现在真的开对话框了（S1 时它只会提示）
window.addEventListener("keydown", (e) => {
  if (e.ctrlKey && !e.altKey && e.key.toLowerCase() === "t") {
    e.preventDefault();
    openConnect();
  }
});

// 关窗前把所有会话断干净（分屏出来的格子也算），别把服务端会话挂在那儿
window.addEventListener("beforeunload", () => {
  for (const t of tabs) {
    for (const c of t.cells) if (c.sid !== null) call("ssh_disconnect", { id: c.sid });
  }
});

// 核验用：把「开局就是 2×2」的样子摆出来（#panes-demo / #panes-demo-light / #panes-demo-set）。
// 只改本页的一次性偏好与标记，等下面那句 ensureTerminal 建标签时按四格摊开。
if (["#panes-demo", "#panes-demo-light", "#panes-demo-set"].includes(location.hash)) {
  localStorage.setItem(PANES_KEY, "quad");
  bootPanesPending = true;
}
// 启动就把终端画出来，占位文案说明下一步做什么，避免一块空白面板
ensureTerminal();
// 截图用：撰写窗格摆三段真会敲的命令，深 / 浅各一张（#compose-demo-dark / -light）。
if (location.hash.startsWith("#compose-demo")) {
  applyTheme(location.hash.endsWith("light") ? "light" : "dark");
  composeText.value = "sudo systemctl status nginx\njournalctl -u nginx -n 40 --no-pager\nls -lh /var/log/nginx/";
  openCompose(true, false);
}
if (location.hash === "#panes-demo-light") applyTheme("light");
if (location.hash === "#panes-demo-set") toggleSettings(true, "terminal");
// 演示页在启动那串 applyX 之后才改的偏好，seg 的选中态要补一次才跟得上
if (location.hash.startsWith("#panes-demo")) syncSegs();

// 核验用：把「用默认 + 宽」的样子摆出来（#layout-demo / #layout-demo-light / #layout-demo-set）。
// 演示页是在启动那串 applyX 之后才改偏好，所以改完要按开机口径重落一次尺寸，再补一次选中态。
if (["#layout-demo", "#layout-demo-light", "#layout-demo-set"].includes(location.hash)) {
  applyLayoutMode("default");
  applyDefWidth(328);
  applyBootLayout();
  if (location.hash === "#layout-demo-light") applyTheme("light");
  if (location.hash === "#layout-demo-set") toggleSettings(true, "transfer");
  syncSegs();
}

// ---------- 文件双栏 ----------
// ---------- 内置编辑器：打开、改、保存即回传 ----------
// 这是文件面板上最像 WinSCP 的一条：双击一个配置文件就改，Ctrl+S 直接写回远端，
// 不用再下载到本地、用记事本改、再拖回去。上限 4 MiB，二进制拒绝打开。
const EDITABLE_EXT = new Set([
  "conf", "cfg", "ini", "txt", "log", "sh", "bash", "zsh", "service", "rules", "list",
  "json", "yaml", "yml", "toml", "xml", "md", "env", "properties", "lua", "py", "js",
  "css", "html", "htm", "rs", "c", "h", "go", "ts", "sql", "csv", "uci",
]);
const edEl = document.getElementById("editor");
const edText = document.getElementById("ed-text");
const edName = document.getElementById("ed-name");
const edMeta = document.getElementById("ed-meta");
const edState = document.getElementById("ed-state");
const edInfo = document.getElementById("ed-info");
const edTip = document.getElementById("ed-tip");
const edSave = document.getElementById("ed-save");
const edEdit = document.getElementById("ed-edit");
const editor = { path: null, original: "", busy: false, preview: false, item: null };

function isEditable(it) {
  if (!it || it.is_dir) return false;
  if (it.size > 4 * 1024 * 1024) return false;
  const ext = String(it.name).includes(".") ? String(it.name).split(".").pop().toLowerCase() : "";
  return EDITABLE_EXT.has(ext);
}

function edDirty() {
  return editor.path !== null && edText.value !== editor.original;
}

function paintEditor() {
  const val = edText.value;
  const line = val.slice(0, edText.selectionStart || 0).split("\n").length;
  edInfo.textContent = `${val.split("\n").length} 行 · ${fmtSize(new Blob([val]).size)} · 第 ${line} 行`;
  if (editor.preview) {
    edState.textContent = "只读预览";
    edState.classList.remove("dirty");
    edSave.disabled = true;
    return;
  }
  const dirty = edDirty();
  edState.textContent = editor.busy ? "传输中…" : dirty ? "未保存" : "已保存";
  edState.classList.toggle("dirty", dirty && !editor.busy);
  edSave.disabled = editor.busy || !dirty;
}

async function openEditor(it, preview = false) {
  if (sessionId === null) return toast("先连一台主机，才能预览/编辑远端文件");
  const r = await invokeResult("sftp_read_text", { id: sessionId, path: it.path });
  if (!r.ok) {
    toast(explainError("sftp_read_text", r.err));
    return false;
  }
  editor.path = it.path;
  editor.original = r.val.text;
  editor.item = it;
  editor.busy = false;
  editor.preview = !!preview;
  edText.value = r.val.text;
  edText.readOnly = editor.preview;
  edSave.hidden = editor.preview;
  edEdit.hidden = !editor.preview;
  edEl.classList.toggle("readonly", editor.preview);
  edName.textContent = it.name;
  edName.title = it.path;
  edMeta.textContent = `${fmtSize(r.val.size)} · ${preview ? "UTF-8" : filesModeLabel()}`;
  edTip.textContent = preview ? "只读预览 · Esc 关闭" : "Ctrl+S 保存 · Esc 关闭";
  edEl.hidden = false;
  edText.focus();
  edText.setSelectionRange(0, 0);
  paintEditor();
  return true;
}

function openPreview(it) {
  return openEditor(it, true);
}

function editFromPreview() {
  if (!editor.item) return;
  return openEditor(editor.item, false);
}

async function saveEditor() {
  if (editor.path === null || editor.busy || editor.preview) return;
  const text = edText.value;
  editor.busy = true;
  paintEditor();
  const r = await invokeResult("sftp_write_text", { id: sessionId, path: editor.path, text });
  editor.busy = false;
  if (!r.ok) {
    toast(explainError("sftp_write_text", r.err));
    paintEditor();
    return;
  }
  editor.original = text;
  paintEditor();
  toast(`已保存并回传 ${editor.path}`);
  // 大小/时间变了，把远端列表刷一遍，别让用户以为没生效
  if (remotePath) await loadRemote(remotePath);
}

function closeEditor() {
  if (editor.busy) return toast("正在回传，等这一下写完再关");
  if (!editor.preview && edDirty() && !window.confirm("还有未保存的修改，关掉就丢了，确定关？")) return;
  edEl.hidden = true;
  edEl.classList.remove("readonly");
  edText.readOnly = false;
  edSave.hidden = false;
  edEdit.hidden = true;
  edTip.textContent = "Ctrl+S 保存 · Esc 关闭";
  editor.path = null;
  editor.original = "";
  editor.preview = false;
  editor.item = null;
  edText.value = "";
}

edText.addEventListener("input", paintEditor);
edText.addEventListener("click", paintEditor);
edText.addEventListener("keyup", paintEditor);
edText.addEventListener("keydown", (ev) => {
  if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "s") {
    ev.preventDefault();
    ev.stopPropagation();
    if (editor.preview) toast("这是只读预览；要改请从右键菜单选「编辑」");
    else saveEditor();
  } else if (ev.key === "Escape") {
    ev.preventDefault();
    ev.stopPropagation();
    closeEditor();
  }
});
edSave.addEventListener("click", saveEditor);
edEdit.addEventListener("click", editFromPreview);
document.getElementById("ed-close").addEventListener("click", closeEditor);


const remoteListEl = document.getElementById("remote-list");
const localListEl = document.getElementById("local-list");
const remotePathEl = document.getElementById("remote-path");
const localPathEl = document.getElementById("local-path");
const remoteDropEl = document.getElementById("remote-drop");
const whereEl = { remote: document.getElementById("remote-where"), local: document.getElementById("local-where") };
const crumbsEl = { remote: document.getElementById("remote-crumbs"), local: document.getElementById("local-crumbs") };
// 取消位：整目录传一个目录上千个文件，用户点「取消剩余」就该在下一个文件之前停下。
// 单个文件传一半停不了（协议层没有 abort），所以这个开关只在文件与文件之间生效。
let abortQueue = false;
let remotePath = null;
let localPath = null;
// 本地栏每次导航领一个号；回包时号已过期就丢掉——启动时恢复上次路径的慢请求
// 会把用户刚点进去的目录盖回去（实测 A37 的 files-test 就栽在这上面）。
let localLoadSeq = 0;
const transferRows = new Map();
const transferRetry = new Map();
// 降级说明（这台主机为什么走 SCP）：列目录失败时把它原样贴进块里，
// 比一句「原因见右下角提示」有用得多。
let filesNote = "";
const warnedScp = new Set();

const escapeHtml = (s) =>
  String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

function fmtSize(n) {
  if (!n) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  let v = n;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i += 1;
  }
  return `${v < 10 && i > 0 ? v.toFixed(1) : Math.round(v)} ${units[i]}`;
}

function fmtTime(sec) {
  if (!sec) return "—";
  const d = new Date(sec * 1000);
  const pad = (x) => String(x).padStart(2, "0");
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function posixJoin(dir, name) {
  if (!dir) return name;
  return dir.endsWith("/") ? dir + name : `${dir}/${name}`;
}

function winJoin(dir, name) {
  if (!dir) return name;
  return dir.endsWith("\\") || dir.endsWith("/") ? dir + name : `${dir}\\${name}`;
}

// 一条路径只要最后那节名字。Windows 的反斜杠和 POSIX 的斜杠都认，
// 因为拖进来的路径来自本地文件系统，目标路径要拼在远端。
function nameOf(path) {
  const s = String(path ?? "");
  const cut = Math.max(s.lastIndexOf("/"), s.lastIndexOf("\\"));
  return cut >= 0 ? s.slice(cut + 1) : s;
}

// ---------- 列表视图与选中 ----------
// 排序与「点文件」是每栏共用的视图偏好：74 个文件的 /etc 里，找不着的目录等于没有。
const VIEW_KEY = "portio.fpView";
const view = { sort: "name", dots: false }; // dots=false：以点开头的项默认藏起来，跟资源管理器一致
try {
  const saved = JSON.parse(localStorage.getItem(VIEW_KEY) || "null");
  if (saved && ["name", "size", "time"].includes(saved.sort)) view.sort = saved.sort;
  if (saved && typeof saved.dots === "boolean") view.dots = saved.dots;
} catch {
  // 存坏了就按默认来，不影响打开
}
function saveView() {
  try {
    localStorage.setItem(VIEW_KEY, JSON.stringify(view));
  } catch {
    // 存不下就算了，偏好不该挡住正事
  }
}


// ---------- 路径面包屑 ----------
// 把一条路径切成一串可以点的段。远端按 / 切；本地按 \ 切，盘符（C:）自带那个反斜杠。
function splitPath(side, path) {
  if (!path) return [];
  if (side === "remote") {
    const segs = path.split("/").filter(Boolean);
    const out = [{ label: "/", path: "/" }];
    segs.forEach((s, i) => out.push({ label: s, path: "/" + segs.slice(0, i + 1).join("/") }));
    return out;
  }
  const unc = path.startsWith("\\\\");
  const segs = path.replace(/\\\\/g, "\\").split("\\").filter(Boolean);
  const out = [];
  segs.forEach((s, i) => {
    const head = segs.slice(0, i + 1).join("\\");
    const full = /:$/.test(s) ? `${head}\\` : (unc ? `\\\\${head}` : head);
    out.push({ label: s, path: full });
  });
  return out;
}

function renderCrumbs(side, path) {
  const box = crumbsEl[side];
  if (!box) return;
  const segs = splitPath(side, path);
  box.innerHTML = "";
  // 段很多时只管末尾：前面的挤掉不显示，路径本体仍然完整（title 里有全路径）
  const keep = segs.length > 6 ? segs.slice(-6) : segs;
  if (segs.length > keep.length) {
    const cut = document.createElement("span");
    cut.className = "fp-crumb on";
    cut.textContent = "…";
    box.appendChild(cut);
  }
  keep.forEach((seg, i) => {
    const last = seg.path === segs[segs.length - 1].path;
    if (i || segs.length > keep.length) {
      const sep = document.createElement("span");
      sep.className = "fp-sep";
      sep.textContent = side === "remote" ? "/" : "\\";
      box.appendChild(sep);
    }
    const b = document.createElement("button");
    b.type = "button";
    b.className = "fp-crumb" + (last ? " on" : "");
    b.textContent = seg.label;
    b.title = seg.path;
    if (!last) {
      b.addEventListener("click", (ev) => {
        ev.stopPropagation();
        if (side === "remote") loadRemote(seg.path);
        else loadLocal(seg.path);
      });
    }
    box.appendChild(b);
  });
  box.title = path || "";
}

function startPathEdit(side) {
  const where = whereEl[side];
  const input = side === "remote" ? remotePathEl : localPathEl;
  if (!where) return;
  where.classList.add("editing");
  input.value = (side === "remote" ? remotePath : localPath) || "";
  input.focus();
  input.select();
}

function endPathEdit(side) {
  whereEl[side]?.classList.remove("editing");
  renderCrumbs(side, side === "remote" ? remotePath : localPath);
}

// 目录一律排在文件前面（跟资源管理器、WinSCP 一致）；组内按当前口径排。
function arrange(items) {
  const list = items.filter((it) => view.dots || !String(it.name).startsWith("."));
  const byName = (a, b) => String(a.name).toLowerCase().localeCompare(String(b.name).toLowerCase());
  const cmp =
    view.sort === "size"
      ? (a, b) => b.size - a.size || byName(a, b)
      : view.sort === "time"
        ? (a, b) => b.modified - a.modified || byName(a, b)
        : byName;
  const dirs = list.filter((it) => it.is_dir).sort(cmp);
  const files = list.filter((it) => !it.is_dir).sort(cmp);
  return dirs.concat(files);
}

// 选中按路径记：重画列表（刷新、改排序、换目录）之后不会莫名全丢。
const sel = { remote: new Set(), local: new Set() };
const anchor = { remote: null, local: null };
// 每栏最近一次从后端拿到的完整条目（含被「点文件」过滤掉的那些），
// 批量动作要按这里取，不能按屏幕上的行取。
const viewItems = { remote: [], local: [] };
// 每栏的过滤词只活在这一次打开里：它是"找东西"的手边工具，不该跨会话记着。
// 过滤只看 list 里已经拿到的名字，不另外跑一遍后端——打一个字发一次请求，慢又吵。
const filterQ = { remote: "", local: "" };

function selectionBar(side) {
  return document.getElementById(`${side}-sel`);
}

function pickedItems(side) {
  return viewItems[side].filter((it) => sel[side].has(it.path));
}

function paintSel(el, side) {
  for (const row of el.querySelectorAll(".fp-row")) {
    row.classList.toggle("sel", sel[side].has(row.dataset.path));
  }
  const bar = selectionBar(side);
  bar.querySelector(".n b").textContent = String(sel[side].size);
  bar.hidden = sel[side].size === 0;
  const picks = pickedItems(side);
  const files = picks.filter((it) => !it.is_dir);
  const dirs = picks.length - files.length;
  const btn = document.getElementById(side === "remote" ? "remote-download" : "local-upload");
  const verb = side === "remote" ? "下载到本地" : "上传到远端";
  btn.disabled = picks.length === 0;
  if (dirs) btn.textContent = `${verb} ${picks.length} 项（含 ${dirs} 个目录）`;
  else btn.textContent = picks.length ? `${verb} ${picks.length} 项` : verb;
  btn.title = dirs ? "目录按整棵递归：目录结构在对面照样建出来" : "";
}

function rowClick(ev, it, side, el) {
  // 拖完松手浏览器还会补一个 click；这一下不能再把选中改回去。
  if (performance.now() < rowDragSuppressUntil) return;
  const rows = [...el.querySelectorAll(".fp-row")];
  const at = rows.findIndex((r) => r.dataset.path === it.path);
  if (ev.shiftKey && anchor[side]) {
    const from = rows.findIndex((r) => r.dataset.path === anchor[side]);
    if (from >= 0) {
      sel[side].clear();
      for (let k = Math.min(from, at); k <= Math.max(from, at); k += 1) sel[side].add(rows[k].dataset.path);
      paintSel(el, side);
      return;
    }
  }
  if (ev.ctrlKey || ev.metaKey) {
    if (sel[side].has(it.path)) sel[side].delete(it.path);
    else sel[side].add(it.path);
  } else {
    sel[side].clear();
    sel[side].add(it.path);
    anchor[side] = it.path;
  }
  paintSel(el, side);
}

function openEntry(it, side) {
  if (it.is_dir) {
    if (side === "remote") loadRemote(it.path);
    else loadLocal(it.path);
    return;
  }
  // 文本文件双击直接开编辑器：改配置是文件面板上最高频的动作
  if (side === "remote" && isEditable(it)) return openEditor(it);
  if (side === "remote") downloadFile(it);
  else uploadFile(it);
}

function paintHeads() {
  for (const btn of document.querySelectorAll(".fp-head [data-sort]")) {
    btn.classList.toggle("on", view.sort === btn.dataset.sort);
  }
}

// 过滤词里带 * / ? 就按文件名掩码匹配，否则按名字子串匹配：
// `*.log` 找日志，`deploy-??.sh` 找两位编号，普通单词仍是"名字里包含"。
function filterHit(name, q) {
  const s = String(name).toLowerCase();
  if (!/[?*]/.test(q)) return s.includes(q);
  const escaped = q.replace(/[.+^${}()|[\]\\]/g, "\\$&");
  const pattern = escaped.replace(/\*/g, "[^/]*").replace(/\?/g, "[^/]");
  try {
    return new RegExp(`^${pattern}$`, "i").test(s);
  } catch {
    return s.includes(q);
  }
}

// 同一名字在对面栏里也有时，顺手比一下：类型、大小、修改时间（容 2 秒误差）。
// 只做提示，不替用户决定哪边对；没同名项就什么都不标。
function twinDiff(it, side, otherItems) {
  const other = otherItems || viewItems[side === "remote" ? "local" : "remote"] || [];
  const twin = other.find((o) => o.name === it.name);
  if (!twin) return "";
  if (!!twin.is_dir !== !!it.is_dir) return "类型不同";
  if (it.is_dir) return "";
  if (Number(twin.size) !== Number(it.size)) return "大小不同";
  if (Math.abs(Number(twin.modified || 0) - Number(it.modified || 0)) > 2) return "时间不同";
  return "";
}

function renderList(el, items, side) {
  viewItems[side] = items;
  const q = (filterQ[side] || "").trim().toLowerCase();
  let rows = arrange(items);
  if (q) rows = rows.filter((it) => filterHit(it.name, q));
  // 列头住在滚动容器里，重画时先摘下来再挂回去——它跟行同一套网格，位置才不会被滚动条挤歪
  const head = el.querySelector(".fp-head");
  el.innerHTML = "";
  if (head) el.appendChild(head);
  if (!rows.length) {
    const hintText = q
      ? `没有匹配「${filterQ[side].trim()}」的项`
      : items.length
        ? "以点开头的项都藏起来了：列表设置里可以显示"
        : "空目录";
    const hint = document.createElement("span");
    hint.className = "hint";
    hint.textContent = hintText;
    el.appendChild(hint);
    paintSel(el, side);
    return;
  }
  const frag = document.createDocumentFragment();
  for (const it of rows) {
    const row = document.createElement("div");
    const diff = twinDiff(it, side);
    row.className = `fp-row${it.is_dir ? " dir" : ""}${side === "remote" ? " has-perm" : ""}${diff ? " diff" : ""}`;
    row.dataset.path = it.path;
    row.innerHTML =
      `<span class="n"><span class="ico">${it.is_dir ? ICO_DIR : ICO_FILE}</span>` +
      `<span class="nm">${escapeHtml(it.name)}</span></span>` +
      (side === "remote" ? `<span class="pm">${escapeHtml(it.perm || "—")}</span>` : "") +
      `<span class="sz">${it.is_dir ? "—" : fmtSize(it.size)}</span>` +
      `<span class="tm">${fmtTime(it.modified)}</span>`;
    row.title = diff ? `${it.path}（与另一栏同名项${diff}）` : it.path;
    row.addEventListener("click", (ev) => rowClick(ev, it, side, el));
    row.addEventListener("dblclick", () => openEntry(it, side));
    row.addEventListener("pointerdown", (ev) => rowDragDown(ev, it, side, row, el));
    // 文件行右键：远端是"下载 / 新建 / 删除"，本地是"上传 / 复制路径"。
    // 右键落在没选中的行上时先把它变成唯一选中，后面的动作才对得上用户点的那一行。
    row.addEventListener("contextmenu", (ev) => rowMenu(ev, it, side, el));
    frag.appendChild(row);
  }
  el.appendChild(frag);
  paintSel(el, side);
}

// ---------- 栏间拖拽 ----------
// Tauri 在 Windows 上会接管系统拖放，HTML5 的 dragstart 到不了页面；
// 所以栏间这一步自己用 pointer 事件走：按下记候选，越过 6px 才算拖，
// 松手时按坐标找对面的 .fp-block。整段不碰 Tauri 的系统拖放，拖文件进窗口照旧可用。
let rowDrag = null;
let rowDragSuppressUntil = 0;
let rowDragGhost = null;

function paneDropEl(side) {
  return document.getElementById(`${side}-drop`);
}

function paneDropPathEl(side) {
  return document.getElementById(`${side}-drop-path`);
}

function rowDragGhostEl() {
  if (!rowDragGhost) {
    rowDragGhost = document.createElement("div");
    rowDragGhost.id = "drag-ghost";
    document.body.appendChild(rowDragGhost);
  }
  return rowDragGhost;
}

function rowDragDown(ev, it, side, row, el) {
  if (ev.button !== 0 || ev.pointerType === "touch" || ev.pointerType === "pen") return;
  // 没有修饰键、又拖的是一行没选中的：先把它变成唯一选中，跟资源管理器一致。
  if (!sel[side].has(it.path) && !ev.ctrlKey && !ev.metaKey && !ev.shiftKey) {
    sel[side].clear();
    sel[side].add(it.path);
    anchor[side] = it.path;
    paintSel(el, side);
  }
  const picks = sel[side].has(it.path) ? pickedItems(side) : [];
  const items = picks.length ? picks : [it];
  rowDrag = {
    side,
    items,
    paths: new Set(items.map((x) => x.path)),
    startX: ev.clientX,
    startY: ev.clientY,
    active: false,
    source: row,
    el,
    pointerId: ev.pointerId,
  };
}

function paneDropHit(x, y, fromSide) {
  const under = document.elementFromPoint(x, y);
  const block = under && under.closest ? under.closest(".fp-block[data-side]") : null;
  if (!block || block.dataset.side === fromSide) return null;
  if (!block.offsetWidth || !block.offsetHeight) return null;
  return { side: block.dataset.side, block };
}

function setPaneDrop(hit) {
  for (const side of ["remote", "local"]) {
    const block = document.querySelector(`.fp-block[data-side="${side}"]`);
    const drop = paneDropEl(side);
    const on = !!hit && hit.side === side;
    if (block) block.classList.toggle("drop-live", on);
    if (drop) drop.hidden = !on;
    if (drop) drop.classList.toggle("row-drop", on);
    if (on) {
      const pathEl = paneDropPathEl(side);
      if (pathEl) pathEl.textContent = side === "remote" ? remotePath : localPath;
    }
  }
}

function paintRowDragGhost(st, hit) {
  const ghost = rowDragGhostEl();
  const n = st.items.length;
  const from = st.side === "local" ? "本地" : "远端";
  const to = st.side === "local" ? "远端" : "本地";
  ghost.innerHTML = hit
    ? `<b>${n}</b> 项 · ${from} → ${to}`
    : `<b>${n}</b> 项 · 拖到${to}栏`;
  ghost.style.display = "block";
}

function rowDragMove(ev) {
  const st = rowDrag;
  if (!st || ev.pointerId !== st.pointerId) return;
  if (ev.buttons === 0) return endRowDrag(ev, false);
  if (!st.active) {
    if (Math.hypot(ev.clientX - st.startX, ev.clientY - st.startY) < 6) return;
    st.active = true;
    document.body.classList.add("row-dragging");
    for (const r of st.el.querySelectorAll(".fp-row")) {
      if (st.paths.has(r.dataset.path)) r.classList.add("drag-src");
    }
  }
  ev.preventDefault();
  // 本机文件拖到窗口边缘：提前交给系统拖源，等指针真出去时 DoDragDrop 已经接住鼠标。
  if (
    st.side === "local" &&
    (ev.clientX <= 3 || ev.clientY <= 3 || ev.clientX >= window.innerWidth - 3 || ev.clientY >= window.innerHeight - 3)
  ) {
    const items = st.items;
    endRowDrag(null, false);
    startNativeDragOut(items);
    return;
  }
  if (
    st.side === "remote" &&
    (ev.clientX <= 3 || ev.clientY <= 3 || ev.clientX >= window.innerWidth - 3 || ev.clientY >= window.innerHeight - 3)
  ) {
    const items = st.items;
    endRowDrag(null, false);
    startRemoteNativeDragOut(items);
    return;
  }
  const hit = paneDropHit(ev.clientX, ev.clientY, st.side);
  st.hit = hit;
  setPaneDrop(hit);
  const ghost = rowDragGhostEl();
  paintRowDragGhost(st, hit);
  const g = ghost.getBoundingClientRect();
  let left = ev.clientX + 14;
  let top = ev.clientY + 12;
  if (left + g.width > window.innerWidth - 8) left = ev.clientX - g.width - 14;
  if (top + g.height > window.innerHeight - 8) top = ev.clientY - g.height - 12;
  ghost.style.left = `${Math.max(8, left)}px`;
  ghost.style.top = `${Math.max(8, top)}px`;
}

// 拖出窗口：本机文件交给 Rust 侧的 OLE 拖源，Explorer 拿到的是真实路径；
// 远端项目先由后端落到临时目录，再交给同一个拖源。目录和任意大小的文件都走这条，
// 不再要求用户先手动拖到「本地」栏。
let nativeDragPaths = null;
function invokeNativeDragOut(paths) {
  nativeDragPaths = paths;
  return invokeResult("drag_out", { paths }).then((r) => {
    if (nativeDragPaths === paths) nativeDragPaths = null;
    return r;
  });
}

function startNativeDragOut(items) {
  if (!hasBackend() || !items.length) return false;
  const paths = items.filter((it) => it && it.path).map((it) => it.path);
  if (!paths.length) return false;
  invokeNativeDragOut(paths).then((r) => {
    if (!r.ok && r.err) toast(explainError("drag_out", r.err));
  });
  return true;
}

// 远端项目准备进度用一条常驻 toast 显示，不走传输队列：这是拖放手势的一部分，
// 不该在抽屉里留下一条「传输记录」。
let dragPrepName = null;
let dragPrepEl = null;
function dragPrepPaint(text) {
  if (!dragPrepEl) {
    dragPrepEl = document.createElement("div");
    dragPrepEl.dataset.kind = "drag-prep";
    toastBox.appendChild(dragPrepEl);
  }
  dragPrepEl.textContent = text;
}
function dragPrepDone(text) {
  dragPrepName = null;
  if (!dragPrepEl) return;
  const el = dragPrepEl;
  dragPrepEl = null;
  if (text) el.textContent = text;
  setTimeout(() => el.remove(), 2600);
}

let remoteDragStaging = false;
async function startRemoteNativeDragOut(items) {
  if (!hasBackend() || sessionId === null || !items.length) return false;
  if (remoteDragStaging) return false;
  remoteDragStaging = true;
  const label = items.length === 1
    ? `拖出准备 · ${items[0].name || items[0].path.split("/").pop() || "远端项目"}`
    : `拖出准备 · ${items.length} 项`;
  dragPrepName = label;
  dragPrepPaint(label + " · 正在建立临时文件…");
  toast("远端项目较大时可以直接松开鼠标：下完会打开临时目录，从那里拖进 Explorer");
  try {
    const r = await invokeResult("stage_remote_drag", {
      id: sessionId,
      remotes: items.map((it) => it.path),
      dirs: items.map((it) => !!it.is_dir),
      sizes: items.map((it) => Number(it.size) || 0),
      label,
    });
    if (!r.ok) {
      if (r.err) toast(explainError("stage_remote_drag", r.err));
      dragPrepDone(label + " · 准备失败");
      return false;
    }
    const paths = Array.isArray(r.val) ? r.val : [];
    if (!paths.length) {
      dragPrepDone(label + " · 没有可拖出的内容");
      toast("没有可拖出的远端内容");
      return false;
    }
    dragPrepDone(label + " · 已就绪，正在起拖…");
    const dr = await invokeNativeDragOut(paths);
    if (!dr.ok) {
      const msg = String(dr.err || "");
      // 下载没跟上松手：拖源拒绝在光标处假投放。把临时目录打开，用户不用再回本地栏。
      if (msg.includes("鼠标已松开")) {
        await invokeResult("reveal_path", { path: paths[0] });
        toast("已准备好临时文件，并从资源管理器打开；可以直接从那里拖进目标位置");
      } else if (msg) {
        toast(explainError("drag_out", dr.err));
      }
      return false;
    }
    return true;
  } finally {
    remoteDragStaging = false;
  }
}

function endRowDrag(ev, commit) {
  const st = rowDrag;
  if (!st) return;
  if (ev && ev.pointerId !== undefined && ev.pointerId !== st.pointerId) return;
  const hit = st.active && commit ? paneDropHit(ev.clientX, ev.clientY, st.side) : null;
  rowDrag = null;
  document.body.classList.remove("row-dragging");
  for (const r of st.el.querySelectorAll(".fp-row.drag-src")) r.classList.remove("drag-src");
  setPaneDrop(null);
  if (rowDragGhost) rowDragGhost.style.display = "none";
  if (!st.active) return;
  // 拖完那一下补发的 click 不该再改选中；给它 250ms 的静默窗口。
  rowDragSuppressUntil = performance.now() + 250;
  if (!commit || !hit) return;
  if (st.side === "local") {
    uploadEntries(st.items.map((it) => ({ local: it.path, name: it.name, isDir: it.is_dir })));
  } else {
    downloadEntries(st.items);
  }
}

window.addEventListener("pointermove", rowDragMove, { passive: false });
window.addEventListener("pointerup", (ev) => endRowDrag(ev, true));
window.addEventListener("pointercancel", (ev) => endRowDrag(ev, false));
window.addEventListener("pointerout", (ev) => {
  const st = rowDrag;
  if (!st || !st.active || ev.relatedTarget) return;
  // 只在真的把指针带出内容区时才交给系统拖源；标题条 / 边框上擦过不算。
  if (
    ev.clientX > 0 &&
    ev.clientY > 0 &&
    ev.clientX < window.innerWidth &&
    ev.clientY < window.innerHeight
  ) return;
  const items = st.items;
  const from = st.side;
  endRowDrag(null, false);
  if (from === "local") startNativeDragOut(items);
  else startRemoteNativeDragOut(items);
});
window.addEventListener("blur", () => endRowDrag(null, false));
window.addEventListener("keydown", (ev) => {
  if (ev.key === "Escape" && rowDrag) {
    ev.preventDefault();
    endRowDrag(null, false);
  }
});

function rowMenu(ev, it, side, el) {
  ev.preventDefault();
  if (!sel[side].has(it.path)) {
    sel[side].clear();
    sel[side].add(it.path);
    anchor[side] = it.path;
    paintSel(el, side);
  }
  const many = sel[side].size > 1;
  if (side === "remote") {
    showCtx(ev.clientX, ev.clientY, [
      {
        label: many ? `下载选中的 ${sel[side].size} 项` : "下载到本地",
        hint: it.is_dir && !many ? "整棵递归" : "",
        run: () => (many ? downloadSelection() : downloadFile(it)),
      },
      { label: "进入目录", disabled: !it.is_dir, run: () => loadRemote(it.path) },
      ...(it.is_dir && !many
        ? [
            {
              label: isBookmarked(it.path) ? "取消收藏此目录" : "收藏此目录",
              hint: "书签",
              run: () => toggleBookmark(it.path),
            },
          ]
        : []),
      {
        label: "预览（只读）",
        disabled: !isEditable(it),
        hint: it.is_dir ? "目录" : isEditable(it) ? "文本 · ≤4 MB" : "二进制或太大",
        run: () => openPreview(it),
      },
      {
        label: "编辑（改完直接回传）",
        disabled: !isEditable(it),
        hint: it.is_dir ? "目录" : isEditable(it) ? "文本 · ≤4 MB" : "二进制或太大",
        run: () => openEditor(it),
      },
      { sep: true },
      { label: "重命名", run: () => renameRemote(it) },
      {
        label: many ? `权限 · 选中的 ${sel[side].size} 项` : "权限",
        hint: "chmod",
        run: () => openChmod(it, many),
      },
      { label: "新建文件夹", run: () => newRemoteDir() },
      {
        label: many ? `删除选中的 ${sel[side].size} 项` : "删除",
        danger: true,
        hint: it.is_dir ? "目录" : "文件",
        run: () => (many ? removeSelection("remote") : removeRemote(it)),
      },
      { sep: true },
      { label: "复制路径", run: () => copyText(it.path) },
      { label: "刷新列表", run: () => loadRemote(remotePath) },
    ]);
  } else {
    showCtx(ev.clientX, ev.clientY, [
      { label: many ? `上传选中的 ${sel[side].size} 项` : "上传到远端", hint: it.is_dir && !many ? "整棵递归" : "", run: () => (many ? uploadSelection() : uploadFile(it)) },
      { label: "进入目录", disabled: !it.is_dir, run: () => loadLocal(it.path) },
      { sep: true },
      { label: "重命名", run: () => renameLocal(it) },
      { label: "新建文件夹", run: () => newLocalDir() },
      {
        label: many ? `删除选中的 ${sel[side].size} 项` : "删除",
        danger: true,
        hint: it.is_dir ? "目录" : "文件",
        run: () => (many ? removeSelection("local") : removeLocal(it)),
      },
      { sep: true },
      { label: "复制路径", run: () => copyText(it.path) },
      { label: "刷新列表", run: () => loadLocal(localPath) },
    ]);
  }
}

// ---------- 远端权限（chmod） ----------
// 权限串只用来回显/预填；真正落盘的是 000–777 三位八进制。
// 特殊位不在这个面板里改，后端也会按原值保留。
const chmodModal = document.getElementById("chmod-modal");
const chmodOctal = document.getElementById("chmod-octal");
const chmodPreview = document.getElementById("chmod-preview");
const chmodChecks = [...document.querySelectorAll("#chmod-grid input[data-bit]")];
let chmodPaths = [];
let chmodApplying = false;

function modeFromPerm(perm, isDir) {
  const s = String(perm || "");
  if (!/^[d-][rwx-]{9}$/.test(s)) return isDir ? 0o755 : 0o644;
  let mode = 0;
  const bits = [0o400, 0o200, 0o100, 0o040, 0o020, 0o010, 0o004, 0o002, 0o001];
  for (let i = 0; i < 9; i++) {
    if (s[i + 1] !== "-") mode |= bits[i];
  }
  return mode;
}

function permFromMode(mode) {
  const bits = [0o400, 0o200, 0o100, 0o040, 0o020, 0o010, 0o004, 0o002, 0o001];
  const chars = ["r", "w", "x", "r", "w", "x", "r", "w", "x"];
  return bits.map((b, i) => ((mode & b) !== 0 ? chars[i] : "-")).join("");
}

function chmodModeFromChecks() {
  return chmodChecks.reduce(
    (m, cb) => (cb.checked ? m | parseInt(cb.dataset.bit, 8) : m),
    0,
  );
}

// 从勾选矩阵写八进制/预览；fromOctal=true 时不回写输入框，避免打断用户输第三位。
function paintChmod(mode, fromOctal = false) {
  mode &= 0o777;
  for (const cb of chmodChecks) cb.checked = (mode & parseInt(cb.dataset.bit, 8)) !== 0;
  if (!fromOctal) chmodOctal.value = mode.toString(8).padStart(3, "0");
  chmodPreview.textContent = permFromMode(mode);
}

function closeChmod() {
  chmodModal.classList.remove("open");
  chmodPaths = [];
}

function openChmod(it, many) {
  if (sessionId === null) {
    toast("先连接会话，再改远端权限");
    return;
  }
  const paths = many ? [...sel.remote] : [it.path];
  if (!paths.length) return;
  chmodPaths = paths;
  document.getElementById("chmod-target").textContent = many
    ? `${paths.length} 项 · 统一设置`
    : it.name;
  const mode = modeFromPerm(it.perm, it.is_dir);
  paintChmod(mode);
  chmodModal.classList.add("open");
  chmodOctal.focus();
  chmodOctal.select();
}

async function applyChmod() {
  if (chmodApplying || !chmodPaths.length) return;
  if (sessionId === null) {
    toast("会话已断开，权限没有写回");
    closeChmod();
    return;
  }
  const mode = chmodModeFromChecks();
  const targetCount = chmodPaths.length;
  const paths = chmodPaths.slice();
  const btn = document.getElementById("chmod-apply");
  chmodApplying = true;
  btn.disabled = true;
  btn.textContent = "应用…";
  const r = await invokeResult("sftp_chmod", { id: sessionId, paths, mode });
  chmodApplying = false;
  btn.disabled = false;
  btn.textContent = "应用";
  if (!r.ok) {
    toast(r.err ? explainError("sftp_chmod", r.err) : "当前页面没有后端，改不了远端权限");
    return;
  }
  toast(`已改 ${r.val ?? targetCount} 项权限为 ${mode.toString(8).padStart(3, "0")}`);
  closeChmod();
  loadRemote(remotePath);
}

for (const cb of chmodChecks) {
  cb.addEventListener("change", () => paintChmod(chmodModeFromChecks()));
}
chmodOctal.addEventListener("input", () => {
  const clean = chmodOctal.value.replace(/[^0-7]/g, "").slice(0, 3);
  if (clean !== chmodOctal.value) chmodOctal.value = clean;
  paintChmod(clean ? parseInt(clean, 8) : 0, true);
});
document.getElementById("chmod-cancel").addEventListener("click", closeChmod);
document.getElementById("chmod-apply").addEventListener("click", applyChmod);
chmodModal.addEventListener("click", (ev) => {
  if (ev.target === chmodModal) closeChmod();
});
chmodModal.addEventListener("keydown", (ev) => {
  if (ev.key === "Escape") {
    ev.preventDefault();
    closeChmod();
  } else if (ev.key === "Enter" && ev.target.type !== "checkbox") {
    ev.preventDefault();
    applyChmod();
  }
});

if (location.hash === "#chmod-demo" || location.hash === "#chmod-demo-light") {
  sessionId = 1;
  const item = {
    path: "/srv/portio/release.sh",
    name: "release.sh",
    is_dir: false,
    perm: "-rw-r--r--",
  };
  sel.remote.clear();
  sel.remote.add(item.path);
  openChmod(item, false);
  if (location.hash === "#chmod-demo-light") applyTheme("light");
}

// ---------- 远端书签 / 最近目录 ----------
// 存储按站点分：user@host:port 一把钥匙，同一台机器的书签不会串到另一台；
// 只存绝对路径，不存列表快照，目录被删时点开由 loadRemote 正常报错。
const BOOKMARK_STORE_KEY = "portio.bookmarks";
const BOOKMARK_MAX = 6;
const RECENT_MAX = 5;

function readBookmarkStore() {
  try {
    const raw = JSON.parse(localStorage.getItem(BOOKMARK_STORE_KEY) || "{}");
    return raw && typeof raw === "object" && !Array.isArray(raw) ? raw : {};
  } catch {
    return {};
  }
}

function bookmarkSiteKey() {
  const spec = activeTab()?.spec;
  if (!spec || !spec.host) return null;
  return `${spec.user || ""}@${spec.host}:${spec.port || 22}`;
}

function cleanPathList(value, max) {
  if (!Array.isArray(value)) return [];
  const out = [];
  for (const p of value) {
    if (typeof p !== "string" || !p.startsWith("/") || out.includes(p)) continue;
    out.push(p);
    if (out.length >= max) break;
  }
  return out;
}

function siteBookmarks(key) {
  const rec = readBookmarkStore()[key] || {};
  return {
    fav: cleanPathList(rec.fav, BOOKMARK_MAX),
    recent: cleanPathList(rec.recent, RECENT_MAX),
  };
}

function writeSiteBookmarks(key, rec) {
  const all = readBookmarkStore();
  const fav = cleanPathList(rec.fav, BOOKMARK_MAX);
  const recent = cleanPathList(rec.recent, RECENT_MAX);
  if (fav.length || recent.length) all[key] = { fav, recent };
  else delete all[key];
  try {
    localStorage.setItem(BOOKMARK_STORE_KEY, JSON.stringify(all));
  } catch {
    /* 存储写满时别让界面动作跟着失败，下一次还能再写 */
  }
}

function bookmarkLabel(path) {
  if (path === "/") return "/";
  const p = path.replace(/\/+$/, "");
  return p.slice(p.lastIndexOf("/") + 1) || p;
}

function isBookmarked(path, key = bookmarkSiteKey()) {
  if (!key || !path) return false;
  return siteBookmarks(key).fav.includes(path);
}

// 每次成功列目录都把路径挪到最近目录队头；重复访问不会把同一路径堆成好几条。
function addRecentRemote(path) {
  const key = bookmarkSiteKey();
  if (!key || typeof path !== "string" || !path.startsWith("/")) return;
  const rec = siteBookmarks(key);
  rec.recent = [path, ...rec.recent.filter((p) => p !== path)].slice(0, RECENT_MAX);
  writeSiteBookmarks(key, rec);
}

function syncBookmarkButton() {
  const btn = document.getElementById("btn-remote-fav");
  const sb = document.getElementById("btn-files-sync");
  if (sb) sb.disabled = sessionId === null;
  if (!btn) return;
  const key = bookmarkSiteKey();
  const can = sessionId !== null && !!key;
  btn.disabled = !can;
  const on = can && !!remotePath && isBookmarked(remotePath, key);
  btn.classList.toggle("on", on);
  btn.setAttribute("aria-pressed", on ? "true" : "false");
  btn.title = can
    ? on
      ? "已收藏当前目录 · 书签与最近目录"
      : "书签与最近目录"
    : "连接后才能收藏远端目录";
}

const syncModal = document.getElementById("sync-modal");
const syncDirEl = document.getElementById("sync-dir");
const syncLocalPathEl = document.getElementById("sync-local-path");
const syncRemotePathEl = document.getElementById("sync-remote-path");
const syncStatsEl = document.getElementById("sync-stats");
const syncListEl = document.getElementById("sync-list");
const syncOverwriteEl = document.getElementById("sync-overwrite");
const syncStartEl = document.getElementById("sync-start");
const syncScanEl = document.getElementById("sync-scan");
const syncCloseEl = document.getElementById("sync-close");
const syncCancelEl = document.getElementById("sync-cancel");
const syncProgressEl = document.getElementById("sync-progress");
const syncBarEl = document.getElementById("sync-bar");
const syncPctEl = document.getElementById("sync-pct");
const syncSubEl = document.getElementById("sync-sub");
const syncGuardEl = document.getElementById("sync-guard");
const syncGuardLiveEl = document.getElementById("sync-guard-live");
const syncGuardTextEl = document.getElementById("sync-guard-text");
const syncState = { dir: "up", plan: null, scanning: false, running: false, guard: null, guardBusy: false };
let syncGuardTimer = null;
const syncOverwriteTitleEl = document.getElementById("sync-overwrite-title");
const syncOverwriteNoteEl = document.getElementById("sync-overwrite-note");

const SYNC_STATUS = {
  new: "新增",
  update: "更新",
  overwrite: "覆盖",
  conflict: "冲突",
  same: "一致",
  mkdir: "建目录",
  "type-conflict": "类型冲突",
};

function syncDirectionName(dir = syncState.dir) {
  if (dir === "down") return "远端 → 本地";
  if (dir === "both") return "双向合并";
  return "本地 → 远端";
}

function syncPaintOverwriteLabel() {
  if (!syncOverwriteTitleEl || !syncOverwriteNoteEl) return;
  const both = syncState.dir === "both";
  syncOverwriteTitleEl.textContent = both ? "冲突时本地优先" : "覆盖目标端较新的文件";
  syncOverwriteNoteEl.textContent = both
    ? "修改时间相近又对不上大小时默认跳过；勾上才按本地覆盖远端"
    : "默认跳过并标成冲突；勾上才按源端覆盖";
}

function syncStatusLabel(entry) {
  const label = SYNC_STATUS[entry.status] || entry.status;
  if (entry.action === "up") return `↑ ${label}`;
  if (entry.action === "down") return `↓ ${label}`;
  return label;
}

function syncEsc(value) {
  return String(value).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

function syncGuardRunning() {
  return !!(syncState.guard && (syncState.guard.running || syncState.guard.stopping));
}

function syncFilesButton() {
  const btn = document.getElementById("btn-files-sync");
  if (!btn) return;
  btn.disabled = sessionId === null;
  const guarding = syncGuardRunning();
  btn.classList.toggle("guarding", guarding);
  btn.title = sessionId === null
    ? "连接后才能同步目录"
    : guarding
      ? "守护上传中（点开可查看或停止）"
      : "同步当前左右目录（先比较，再动手）";
}

function syncPaintPaths() {
  syncLocalPathEl.textContent = localPath || "—";
  syncRemotePathEl.textContent = sessionId === null ? "—" : remotePath || "—";
}

function syncResetList(message = "点「比较」列出会新增 / 更新 / 冲突的项，不会先动文件。") {
  syncState.plan = null;
  syncStatsEl.textContent = message;
  syncListEl.innerHTML = `<div class="sync-empty">${message}</div>`;
  syncStartEl.disabled = true;
}

function syncPaintPlan(plan) {
  syncState.plan = plan;
  const actions = plan.copy_files + plan.mkdirs;
  const upFiles = plan.entries.filter((e) => e.action === "up" && !e.is_dir).length;
  const downFiles = plan.entries.filter((e) => e.action === "down" && !e.is_dir).length;
  const bits =
    plan.direction === "both"
      ? [`↑ ${upFiles} · ↓ ${downFiles} 个文件`, `${fmtSize(plan.copy_bytes)}`]
      : [`${actions} 个动作`, `${fmtSize(plan.copy_bytes)}`];
  if (plan.mkdirs) bits.push(`${plan.mkdirs} 个目录`);
  if (plan.conflicts) bits.push(`${plan.conflicts} 个冲突${plan.overwrite ? "（仍跳过）" : "（已跳过）"}`);
  if (plan.same) bits.push(`${plan.same} 个一致`);
  syncStatsEl.innerHTML = bits
    .map((s, i) => (i === 0 ? `<b>${s}</b>` : s))
    .join(" · ");
  syncSubEl.textContent = `${syncDirectionName(plan.direction)} · ${actions} 个动作`;
  syncStartEl.disabled = actions === 0;
  const rows = plan.entries.filter((e) => e.status !== "same").slice(0, 240);
  if (!rows.length) {
    syncListEl.innerHTML = `<div class="sync-empty">两边一致，没有要动的文件${plan.conflicts ? "" : "或目录"}</div>`;
    return;
  }
  syncListEl.innerHTML = rows
    .map((e) => {
      const st = syncStatusLabel(e);
      const rel = e.rel + (e.is_dir ? "/" : "");
      const size = e.is_dir ? "—" : fmtSize(e.size);
      const title = e.is_dir ? rel : `${rel} · ${size}`;
      const cls = e.action ? `${e.status} ${e.action}` : e.status;
      return `<div class="sync-row" title="${syncEsc(title)}"><span class="st ${syncEsc(cls)}">${syncEsc(st)}</span><span class="rel">${syncEsc(rel)}</span><span class="sz">${syncEsc(size)}</span></div>`;
    })
    .join("");
}

async function syncScan() {
  if (sessionId === null) return toast("先连一台主机，才能比较目录");
  if (syncState.scanning || syncState.running) return;
  if (!hasBackend()) return toast("浏览器预览没有真实目录可比较");
  syncState.scanning = true;
  syncScanEl.disabled = true;
  syncStartEl.disabled = true;
  syncStatsEl.textContent = "正在比较两边目录…";
  try {
    const r = await invokeResult("sync_scan", {
      id: sessionId,
      direction: syncState.dir,
      local_root: localPath,
      remote_root: remotePath,
      overwrite: syncOverwriteEl.checked,
    });
    if (!r.ok) {
      syncStatsEl.textContent = "比较失败";
      toast(explainError("sync_scan", r.err));
      return;
    }
    syncPaintPlan(r.val);
  } finally {
    syncState.scanning = false;
    syncScanEl.disabled = false;
  }
}

async function openSync() {
  if (sessionId === null) return toast("先连一台主机，才能同步目录");
  if (!localPath || !remotePath) return toast("两边目录都加载完再同步");
  syncPaintPaths();
  syncResetList();
  syncProgressEl.hidden = true;
  syncCancelEl.hidden = true;
  syncGuardPaint(syncState.guard);
  syncModal.classList.add("open");
  await syncScan();
}

function closeSync() {
  if (syncState.running) return toast("同步还在跑，先点「停止」");
  syncModal.classList.remove("open");
}

function syncGuardClock(ms) {
  if (!ms) return "";
  const d = new Date(ms);
  return [d.getHours(), d.getMinutes(), d.getSeconds()]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
}

function syncGuardPaint(status) {
  syncState.guard = status && status.running !== undefined ? status : null;
  const st = syncState.guard;
  const live = !!(st && (st.running || st.stopping || st.uploaded || st.failed || st.last_ms));
  const running = !!(st && st.running);
  syncGuardEl.checked = running;
  syncGuardEl.disabled = sessionId === null || syncState.guardBusy || !!(st && st.stopping);
  syncGuardLiveEl.hidden = !live;
  if (!live) {
    syncGuardTextEl.textContent = "未开启";
    syncGuardLiveEl.className = "sync-guard-live";
    syncFilesButton();
    return;
  }
  const bits = [st.stopping ? "正在停止…" : st.running ? "守护中" : "已停止"];
  if (st.uploaded) bits.push(`↑ ${st.uploaded} 个 / ${fmtSize(st.bytes)}`);
  if (st.failed) bits.push(`${st.failed} 次失败`);
  const clock = syncGuardClock(st.last_ms);
  if (clock) bits.push(`最近 ${clock}`);
  if (st.message) bits.push(st.message);
  syncGuardTextEl.textContent = bits.join(" · ");
  syncGuardLiveEl.className = `sync-guard-live${st.running ? " on" : ""}${st.failed ? " bad" : ""}`;
  syncFilesButton();
}

async function syncGuardPollOnce() {
  if (sessionId === null) {
    syncGuardStopPolling();
    syncGuardPaint(null);
    return;
  }
  const r = await invokeResult("sync_watch_status", { id: sessionId });
  if (!r.ok) {
    syncGuardStopPolling();
    syncGuardPaint(null);
    return;
  }
  syncGuardPaint(r.val);
  if (!r.val.running) syncGuardStopPolling();
}

function syncGuardStopPolling() {
  if (syncGuardTimer !== null) {
    clearInterval(syncGuardTimer);
    syncGuardTimer = null;
  }
}

function syncGuardPollStart() {
  syncGuardStopPolling();
  syncGuardTimer = setInterval(syncGuardPollOnce, 1500);
}

async function syncGuardSet(on) {
  if (syncState.guardBusy) return;
  if (sessionId === null) {
    syncGuardPaint(null);
    return toast("先连一台主机，才能守护上传");
  }
  if (!hasBackend()) {
    syncGuardPaint(null);
    return toast("浏览器预览没有真实目录可守护");
  }
  syncState.guardBusy = true;
  syncGuardEl.disabled = true;
  try {
    if (on) {
      if (!localPath || !remotePath) {
        syncGuardPaint(null);
        return toast("两边目录都加载完再守护");
      }
      const r = await invokeResult("sync_watch_start", {
        id: sessionId,
        local_root: localPath,
        remote_root: remotePath,
      });
      if (!r.ok) {
        syncGuardPaint(null);
        return toast(explainError("sync_watch_start", r.err));
      }
      syncGuardPaint(r.val);
      syncGuardPollStart();
      toast("守护上传已开启：之后本地保存的文件会自动传上去");
    } else {
      const r = await invokeResult("sync_watch_stop", { id: sessionId });
      if (!r.ok) {
        return toast(explainError("sync_watch_stop", r.err));
      }
      syncGuardPaint(r.val);
      syncGuardPollStart();
    }
  } finally {
    syncState.guardBusy = false;
    syncGuardEl.disabled = sessionId === null || !!(syncState.guard && syncState.guard.stopping);
  }
}

async function syncRun() {
  if (sessionId === null) return toast("先连一台主机");
  if (syncState.running || syncState.scanning) return;
  if (!syncState.plan || syncState.plan.copy_files + syncState.plan.mkdirs === 0) {
    return toast("没有要同步的动作");
  }
  if (!hasBackend()) return toast("浏览器预览没有真实传输");
  syncState.running = true;
  syncScanEl.disabled = true;
  syncStartEl.disabled = true;
  syncCancelEl.hidden = false;
  syncProgressEl.hidden = false;
  syncBarEl.style.width = "0%";
  syncPctEl.textContent = "0 / 0";
  const r = await invokeResult("sync_apply", {
    id: sessionId,
    direction: syncState.dir,
    local_root: localPath,
    remote_root: remotePath,
    overwrite: syncOverwriteEl.checked,
  });
  syncState.running = false;
  syncCancelEl.hidden = true;
  syncScanEl.disabled = false;
  if (!r.ok) {
    toast(explainError("sync_apply", r.err));
    syncProgressEl.hidden = true;
    return;
  }
  const res = r.val;
  const split =
    typeof res.uploaded === "number" || typeof res.downloaded === "number"
      ? `（↑ ${res.uploaded || 0} · ↓ ${res.downloaded || 0}）`
      : "";
  toast(
    `同步完成${split}：${res.copied} 个文件${res.dirs ? `、${res.dirs} 个目录` : ""}，${fmtSize(res.bytes)}`,
  );
  syncProgressEl.hidden = true;
  await loadRemote(remotePath);
  await loadLocal(localPath);
  await syncScan();
}

function syncProgressPaint(p) {
  if (!syncState.running) return;
  const pct = p.total ? Math.min(100, Math.round((p.done / p.total) * 100)) : 0;
  syncBarEl.style.width = `${pct}%`;
  syncPctEl.textContent = `${p.done} / ${p.total}`;
}

if (syncDirEl) {
  syncDirEl.addEventListener("click", (ev) => {
    const btn = ev.target.closest("button[data-dir]");
    if (!btn || syncState.running) return;
    syncState.dir = btn.dataset.dir;
    for (const b of syncDirEl.querySelectorAll("button[data-dir]")) {
      b.setAttribute("aria-pressed", b === btn ? "true" : "false");
    }
    syncSubEl.textContent = syncDirectionName();
    syncPaintOverwriteLabel();
    syncResetList(`方向已切到「${syncDirectionName()}」，点「比较」`);
  });
}
document.getElementById("btn-files-sync").addEventListener("click", openSync);
syncFilesButton();
syncPaintOverwriteLabel();
syncScanEl.addEventListener("click", syncScan);
syncStartEl.addEventListener("click", syncRun);
syncCloseEl.addEventListener("click", closeSync);
syncCancelEl.addEventListener("click", async () => {
  if (!syncState.running) return;
  await invokeResult("sync_cancel", { id: sessionId });
  toast("已请求停止；当前文件传完后停");
});
document.addEventListener("keydown", (ev) => {
  if (ev.key !== "Escape" || !syncModal.classList.contains("open")) return;
  ev.preventDefault();
  closeSync();
});
syncOverwriteEl.addEventListener("change", () => {
  if (syncState.plan && !syncState.running) syncScan();
});
syncGuardEl.addEventListener("change", () => {
  syncGuardSet(syncGuardEl.checked);
});
syncGuardPaint(null);
syncModal.addEventListener("click", (ev) => {
  if (ev.target === syncModal) closeSync();
});

function toggleBookmark(path) {  const key = bookmarkSiteKey();
  if (!key) {
    toast("先连接一台主机，再收藏目录");
    return;
  }
  if (typeof path !== "string" || !path.startsWith("/")) return;
  const rec = siteBookmarks(key);
  const at = rec.fav.indexOf(path);
  if (at >= 0) {
    rec.fav.splice(at, 1);
    toast(`已取消收藏 ${path}`);
  } else {
    rec.fav.unshift(path);
    rec.fav = rec.fav.slice(0, BOOKMARK_MAX);
    toast(`已收藏 ${path}`);
  }
  writeSiteBookmarks(key, rec);
  syncBookmarkButton();
}

function clearRecentBookmarks() {
  const key = bookmarkSiteKey();
  if (!key) return;
  const rec = siteBookmarks(key);
  rec.recent = [];
  writeSiteBookmarks(key, rec);
  toast("已清空最近目录");
}

// 书签菜单：当前目录的收藏开关在第一条，下面按书签、最近目录分区。
// 书签 6 条、最近目录 5 条，菜单高度固定在窗口内；更早的路径不再留，避免越积越长。
function openBookmarkMenu(anchor) {
  const key = bookmarkSiteKey();
  if (!key) {
    toast("先连接一台主机，再收藏目录");
    return;
  }
  const here = remotePath || "/";
  const rec = siteBookmarks(key);
  const items = [
    {
      label: isBookmarked(here, key) ? "取消收藏当前目录" : "收藏当前目录",
      hint: here,
      title: here,
      run: () => toggleBookmark(here),
    },
    { sep: true },
    { head: "书签" },
  ];
  if (rec.fav.length) {
    for (const path of rec.fav) {
      items.push({
        label: bookmarkLabel(path),
        hint: path,
        title: path,
        run: () => loadRemote(path),
      });
    }
  } else {
    items.push({ label: "还没有书签", hint: "用上面一条收藏", disabled: true });
  }
  items.push({ sep: true }, { head: "最近目录" });
  if (rec.recent.length) {
    for (const path of rec.recent) {
      items.push({
        label: bookmarkLabel(path),
        hint: path,
        title: path,
        run: () => loadRemote(path),
      });
    }
    items.push({ sep: true }, { label: "清空最近目录", run: clearRecentBookmarks });
  } else {
    items.push({ label: "还没有记录", hint: "列目录后自动记", disabled: true });
  }
  const r = anchor.getBoundingClientRect();
  showCtx(r.right - 184, r.bottom + 4, items);
}

document.getElementById("btn-remote-fav").addEventListener("click", (ev) => {
  ev.stopPropagation();
  openBookmarkMenu(ev.currentTarget);
});

if (location.hash === "#bookmark-demo" || location.hash === "#bookmark-demo-light") {
  sessionId = 1;
  const tab = activeTab();
  if (tab) tab.spec = { host: "10.0.0.2", port: 22, user: "root", auth: "password", keyfile: null };
  remotePath = "/srv/portio/releases";
  const key = bookmarkSiteKey();
  if (key) {
    writeSiteBookmarks(key, {
      fav: ["/srv/portio/releases", "/etc/nginx", "/var/log"],
      recent: ["/srv/portio/releases", "/home/root", "/tmp"],
    });
  }
  syncBookmarkButton();
  openBookmarkMenu(document.getElementById("btn-remote-fav"));
  if (location.hash === "#bookmark-demo-light") applyTheme("light");
}

async function loadRemote(path) {
  if (sessionId === null) {
    // 未连接就留空表，别让「未连接」占一行装成文件名。
    remoteListEl.innerHTML = "";
    syncBookmarkButton();
    return false;
  }
  // 这一处原来直连 bridge.invoke：路径打错、目录被删、权限不够时只剩一条没人看见的拒绝，
  // 面板还停在旧目录，一句话都没有。走 call() 才会把错因翻成人话。
  const res = await call("sftp_list", { id: sessionId, path });
  if (!res) {
    // 没有后端的预览页里 call() 也是 null——那种情况保持原样，别在物料截图上写「失败」
    if (hasBackend()) remoteListEl.innerHTML = `<span class="hint">${escapeHtml(filesNote || "列目录失败，原因见右下角提示。")}</span>`;
    return false;
  }
  remotePath = path;
  remotePathEl.value = path;
  renderCrumbs("remote", path);
  document.getElementById("files-path").textContent = path;
  document.getElementById("remote-drop-path").textContent = path;
  sel.remote.clear();
  anchor.remote = null;
  renderList(remoteListEl, res, "remote");
  addRecentRemote(path);
  syncBookmarkButton();
  return true;
}

async function loadLocal(path) {
  const seq = ++localLoadSeq;
  const res = await call("local_list", { path: path ?? null });
  if (seq !== localLoadSeq) return false;
  if (!res) {
    if (hasBackend()) localListEl.innerHTML = '<span class="hint">列目录失败，原因见右下角提示。</span>';
    return false;
  }
  const [dir, items] = res;
  localPath = dir;
  localPathEl.value = dir;
  renderCrumbs("local", dir);
  localStorage.setItem("portio.localPath", dir);
  sel.local.clear();
  anchor.local = null;
  renderList(localListEl, items, "local");
  return true;
}

// ---------- 应用内目录选择器 ----------
// 系统选文件夹对话框在 Windows 上要拉起 COM + Shell，慢、跟主题不一样，键盘也得重学。
// 这里直接用现有 sftp_list / local_list 自绘一个：远端与本地共用一套壳，只换数据源。
const dirPickModal = document.getElementById("dirpick-modal");
const dirPickSub = document.getElementById("dp-sub");
const dirPickPath = document.getElementById("dp-path");
const dirPickList = document.getElementById("dp-list");
const dirPickCount = document.getElementById("dp-count");
const dirPickCurrent = document.getElementById("dp-current");
const dirPickOk = document.getElementById("dp-ok");
const dirPickHint = document.getElementById("dp-hint");
const dirPick = {
  open: false,
  side: "remote",
  path: "",
  entries: [],
  active: -1,
  token: 0,
  paths: { remote: null, local: null },
  returnFocus: null,
};

function dirPickParent(side, path) {
  if (side === "remote") {
    const p = String(path || "/").replace(/\/+$/, "");
    return p.replace(/\/[^/]*$/, "") || "/";
  }
  const p = String(path || "").replace(/[\\/]+$/, "");
  if (/^[A-Za-z]:$/.test(p)) return `${p}\\`;
  const up = p.replace(/[\\/][^\\/]*$/, "");
  return up || path || "";
}

function setDirPickActive(i) {
  const rows = [...dirPickList.querySelectorAll(".dp-row")];
  if (!rows.length) {
    dirPick.active = -1;
    return;
  }
  dirPick.active = Math.max(0, Math.min(i, rows.length - 1));
  rows.forEach((r, idx) => {
    const on = idx === dirPick.active;
    r.classList.toggle("on", on);
    r.setAttribute("aria-selected", on ? "true" : "false");
  });
  rows[dirPick.active].scrollIntoView({ block: "nearest" });
}

function paintDirPick() {
  const side = dirPick.side;
  dirPickSub.textContent = side === "remote" ? "远端" : "本地";
  dirPickPath.value = dirPick.path;
  dirPickCurrent.textContent = dirPick.path || "—";
  dirPickCurrent.title = dirPick.path || "";
  dirPickCount.textContent = dirPick.entries.length ? `${dirPick.entries.length} 个目录` : "—";
  dirPickOk.disabled = !dirPick.path || (side === "remote" && sessionId === null);
  dirPickList.innerHTML = "";
  if (!dirPick.entries.length) {
    const empty = document.createElement("div");
    empty.className = "dp-empty";
    empty.textContent =
      side === "remote" && sessionId === null
        ? "远端还没连接。连上主机后，这里会列出远端目录。"
        : "这个目录里没有子文件夹。可以直接选当前目录。";
    dirPickList.append(empty);
    dirPick.active = -1;
    return;
  }
  dirPick.entries.forEach((entry, idx) => {
    const row = document.createElement("button");
    row.type = "button";
    row.className = "dp-row";
    row.tabIndex = -1;
    row.dataset.path = entry.path;
    row.setAttribute("role", "option");
    row.innerHTML = `<span class="ico">${ICO_DIR}</span><span class="nm"></span>`;
    row.querySelector(".nm").textContent = entry.name;
    row.title = entry.path;
    row.addEventListener("click", () => enterDirPick(entry.path));
    row.addEventListener("mousemove", () => {
      if (dirPick.active !== idx) setDirPickActive(idx);
    });
    row.addEventListener("mouseleave", () => {
      const rows = [...dirPickList.querySelectorAll(".dp-row")];
      rows.forEach((r, i) => r.classList.toggle("on", i === dirPick.active));
    });
    dirPickList.append(row);
  });
  setDirPickActive(dirPick.active >= 0 ? dirPick.active : 0);
}

async function loadDirPick(path) {
  const side = dirPick.side;
  const token = ++dirPick.token;
  let p = String(path ?? "").trim();
  if (side === "remote") {
    p = p || "/";
    p = p.replace(/\/{2,}/g, "/");
    if (!p.startsWith("/")) p = `/${p}`;
  }
  dirPick.path = p;
  dirPickPath.value = p;
  dirPickCurrent.textContent = p || "—";
  dirPickOk.disabled = true;
  dirPickList.innerHTML = '<div class="dp-empty">正在列目录…</div>';
  if (side === "remote" && sessionId === null) {
    dirPick.entries = [];
    dirPickCount.textContent = "—";
    paintDirPick();
    return;
  }
  let res = null;
  try {
    res =
      side === "remote"
        ? await call("sftp_list", { id: sessionId, path: p })
        : await call("local_list", { path: p || null });
  } catch (err) {
    if (token !== dirPick.token) return;
    dirPick.entries = [];
    paintDirPick();
    dirPickList.innerHTML = `<div class="dp-empty">列目录失败：${escapeHtml(String(err).replace(/^sftp_list 失败：/, ""))}</div>`;
    return;
  }
  if (token !== dirPick.token) return;
  if (!res) {
    dirPick.entries = [];
    paintDirPick();
    dirPickList.innerHTML = '<div class="dp-empty">列目录失败；检查路径、权限或右下角提示。</div>';
    return;
  }
  let dir = p;
  let items = res;
  if (side === "local") {
    dir = res[0];
    items = res[1] || [];
  }
  dirPick.path = dir;
  dirPick.paths[side] = dir;
  dirPick.entries = items
    .filter((it) => it.is_dir && it.name !== "." && it.name !== "..")
    .map((it) => ({ name: it.name, path: it.path }))
    .sort((a, b) => a.name.localeCompare(b.name, "zh-Hans-CN"));
  paintDirPick();
  dirPickList.focus();
}

function setDirPickSide(side, initial = false) {
  dirPick.side = side === "local" ? "local" : "remote";
  for (const b of document.querySelectorAll("#seg-dirpick button")) {
    const on = b.dataset.v === dirPick.side;
    b.classList.toggle("on", on);
    b.setAttribute("aria-pressed", on ? "true" : "false");
  }
  const seed = initial
    ? (dirPick.side === "remote" ? remotePath || "/" : localPath || "")
    : dirPick.paths[dirPick.side] ?? (dirPick.side === "remote" ? remotePath || "/" : localPath || "");
  dirPick.entries = [];
  dirPick.active = -1;
  loadDirPick(seed);
}

function openDirPick(side, onDone = null) {
  dirPick.returnFocus = document.activeElement;
  dirPick.open = true;
  dirPick.onDone = onDone;
  // 每次打开都回到当前文件栏的目录，不从上次停的地方接着走，免得选错机器/盘。
  dirPick.paths[side] = side === "remote" ? remotePath || "/" : localPath || "";
  setDirPickSide(side, true);
  dirPickModal.classList.add("open");
  setTimeout(() => dirPickPath.focus(), 0);
}

function closeDirPick() {
  dirPick.open = false;
  dirPickModal.classList.remove("open");
  const back = dirPick.returnFocus;
  dirPick.returnFocus = null;
  if (back && document.contains(back) && typeof back.focus === "function") back.focus();
}

async function enterDirPick(path) {
  dirPick.active = -1;
  await loadDirPick(path);
}

async function chooseDirPick() {
  const side = dirPick.side;
  const path = dirPick.path;
  if (!path) return;
  const ok = side === "remote" ? await loadRemote(path) : await loadLocal(path);
  if (!ok) return;
  const done = dirPick.onDone;
  dirPick.paths[side] = path;
  closeDirPick();
  if (typeof done === "function") done(side, path);
  toast(side === "remote" ? `已切到远端目录 ${path}` : `已切到本地目录 ${path}`);
}

for (const b of document.querySelectorAll("#seg-dirpick button")) {
  b.addEventListener("click", () => setDirPickSide(b.dataset.v, false));
}
document.getElementById("dp-up").addEventListener("click", () => loadDirPick(dirPickParent(dirPick.side, dirPick.path)));
document.getElementById("dp-go").addEventListener("click", () => loadDirPick(dirPickPath.value));
dirPickPath.addEventListener("keydown", (ev) => {
  if (ev.key === "Enter") {
    ev.preventDefault();
    loadDirPick(dirPickPath.value);
  } else if (ev.key === "ArrowDown") {
    ev.preventDefault();
    dirPickList.focus();
    setDirPickActive(0);
  }
});
dirPickList.addEventListener("keydown", (ev) => {
  if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
    ev.preventDefault();
    setDirPickActive(dirPick.active + (ev.key === "ArrowDown" ? 1 : -1));
  } else if (ev.key === "Enter") {
    const row = dirPickList.querySelectorAll(".dp-row")[dirPick.active];
    if (row) {
      ev.preventDefault();
      enterDirPick(row.dataset.path);
    }
  } else if (ev.key === "Backspace") {
    ev.preventDefault();
    loadDirPick(dirPickParent(dirPick.side, dirPick.path));
  } else if (ev.key === "Escape") {
    ev.preventDefault();
    closeDirPick();
  }
});
dirPickModal.addEventListener("keydown", (ev) => {
  if (ev.key === "Escape") {
    ev.preventDefault();
    closeDirPick();
    return;
  }
  if (ev.key !== "Tab") return;
  const f = [...dirPickModal.querySelectorAll("button, input")]
    .filter((el) => !el.hidden && !el.disabled && el.offsetParent !== null);
  if (!f.length) return;
  const first = f[0];
  const last = f[f.length - 1];
  if (ev.shiftKey && document.activeElement === first) {
    ev.preventDefault();
    last.focus();
  } else if (!ev.shiftKey && document.activeElement === last) {
    ev.preventDefault();
    first.focus();
  }
});
dirPickModal.addEventListener("click", (ev) => {
  if (ev.target === dirPickModal) closeDirPick();
});
document.getElementById("dp-cancel").addEventListener("click", closeDirPick);
dirPickOk.addEventListener("click", chooseDirPick);

// 文件面板两块的刷新：右键菜单和刷新按钮都走这一条，省得两处各写一遍路径取值
function refreshBothDirs() {
  if (!bridge) {
    toast("浏览器预览没有真实目录");
    return;
  }
  loadRemote(document.getElementById("remote-path").value || "/");
  loadLocal(document.getElementById("local-path").value || "");
}

// 文件面板走的是 SFTP 还是 SCP。以前标签写死「SFTP」，明明已经降级到 SCP 了还这么写，
// 用户以为是另一套传输在跑，出了问题也不知道该看哪条路。
function filesModeLabel() {
  const chip = document.getElementById("files-mode");
  return chip ? chip.textContent : "—";
}

function applyFilesMode(st) {
  const chip = document.getElementById("files-mode");
  if (!st) {
    chip.textContent = "未连接";
    chip.title = "";
    chip.classList.remove("warn");
    filesNote = "";
    return;
  }
  const scp = st.mode === "scp";
  chip.textContent = scp ? "SCP" : "SFTP";
  chip.title = scp ? st.note || "此主机没有 SFTP 子系统，文件面板改用 SCP" : "SFTP 子系统";
  chip.classList.toggle("warn", scp);
  filesNote = st.note || "";
}

async function refreshFilesMode() {
  if (sessionId === null) {
    applyFilesMode(null);
    return null;
  }
  const st = await call("files_status", { id: sessionId });
  applyFilesMode(st);
  // 连上之后把当前限速档下发给这台会话的令牌桶；之后在设置里改会立刻再下发一次
  if (st) await call("sftp_set_rate", { id: sessionId, bps: readXferRate() });
  // 降级这件事只说一次：每个会话弹一次，不是每次刷新列表都弹。
  // 弹的那句要短——完整原因（含怎么装 sftp-server）挂在标签的 title 上，
  // 全塞进 toast 会铺满两行，把底下的状态条整个盖掉。
  if (st && st.mode === "scp" && sessionId !== null && !warnedScp.has(sessionId)) {
    warnedScp.add(sessionId);
    toast("这台主机没有 SFTP 子系统：文件面板改用 SCP（装 sftp-server 可恢复）");
  }
  return st;
}

// ---------- 端口转发 ----------
const forwardModal = document.getElementById("forward-modal");
const FORWARD_KIND_NAME = { local: "本地", remote: "远程", dynamic: "动态" };
let forwardKind = "local";
let forwardRules = [];
let forwardStarting = false;

function syncForwardButton() {
  const btn = document.getElementById("btn-forward");
  if (btn) btn.disabled = sessionId === null;
}

function setForwardKind(kind) {
  forwardKind = FORWARD_KIND_NAME[kind] ? kind : "local";
  for (const b of document.querySelectorAll("#seg-forward-kind button")) {
    const on = b.dataset.v === forwardKind;
    b.classList.toggle("on", on);
    b.setAttribute("aria-pressed", on ? "true" : "false");
  }
  const targetRow = document.getElementById("fwd-target-row");
  targetRow.hidden = forwardKind === "dynamic";
  document.getElementById("fwd-bind-label").textContent =
    forwardKind === "remote" ? "远端监听地址" : "本地监听地址";
  const bind = document.getElementById("fwd-bind");
  const port = document.getElementById("fwd-port");
  const hint = document.getElementById("forward-hint");
  if (forwardKind === "local") {
    hint.textContent = "把本机端口经 SSH 接到远端服务。";
    bind.value = bind.value === "0.0.0.0" ? "127.0.0.1" : bind.value || "127.0.0.1";
    if (port.value === "1080") port.value = "8080";
  } else if (forwardKind === "remote") {
    hint.textContent = "让远端开一个监听端口，把连接转回本机服务。0.0.0.0 表示远端所有网卡。";
    bind.value = "0.0.0.0";
    if (port.value === "1080") port.value = "8080";
  } else {
    hint.textContent = "在本机开一个 SOCKS5 端口，由客户端决定远端目标。";
    bind.value = "127.0.0.1";
    port.value = "1080";
  }
}

function forwardDesc(rule) {
  const bind = `${rule.bind_host}:${rule.bind_port}`;
  if (rule.kind === "dynamic") return `SOCKS5 ${bind}`;
  const target = `${rule.target_host}:${rule.target_port}`;
  return rule.kind === "remote" ? `远端 ${bind} → 本机 ${target}` : `${bind} → ${target}`;
}

function renderForwardList() {
  const list = document.getElementById("forward-list");
  const empty = document.getElementById("forward-empty");
  list.replaceChildren();
  empty.hidden = forwardRules.length > 0;
  for (const rule of forwardRules) {
    const row = document.createElement("div");
    row.className = "fwd-item";
    row.dataset.fid = String(rule.id);
    const kind = document.createElement("span");
    kind.className = "fwd-kind";
    kind.textContent = FORWARD_KIND_NAME[rule.kind] ?? rule.kind;
    const desc = document.createElement("span");
    desc.className = "fwd-desc";
    desc.textContent = forwardDesc(rule);
    desc.title = forwardDesc(rule);
    const stop = document.createElement("button");
    stop.type = "button";
    stop.className = "fwd-stop";
    stop.textContent = "停止";
    stop.title = "撤掉这条转发";
    stop.addEventListener("click", () => stopForward(rule.id, stop));
    row.append(kind, desc, stop);
    list.append(row);
  }
  const sub = document.getElementById("forward-sub");
  if (sub) sub.textContent = sessionId === null ? "未连接" : `${forwardRules.length} 条运行中`;
}

async function refreshForwardList() {
  forwardRules = [];
  if (sessionId !== null && bridge) {
    const r = await invokeResult("forward_list", { id: sessionId });
    if (r.ok) forwardRules = Array.isArray(r.val) ? r.val : [];
  }
  renderForwardList();
}

function openForward(reload = true) {
  if (sessionId === null) {
    toast("先连一台主机，再开端口转发");
    return;
  }
  setForwardKind("local");
  forwardModal.classList.add("open");
  document.getElementById("fwd-port").focus();
  document.getElementById("fwd-port").select();
  if (reload) refreshForwardList();
  else renderForwardList();
}

function closeForward() {
  forwardModal.classList.remove("open");
}

function forwardSpecFromForm() {
  const host = document.getElementById("fwd-bind").value.trim();
  const port = Number(document.getElementById("fwd-port").value);
  const target = document.getElementById("fwd-target").value.trim();
  const tport = Number(document.getElementById("fwd-tport").value);
  if (!host) return { err: "监听地址不能为空" };
  if (!Number.isInteger(port) || port < 0 || port > 65535) return { err: "监听端口要在 0–65535 之间" };
  if (forwardKind !== "dynamic") {
    if (!target) return { err: "目标主机不能为空" };
    if (!Number.isInteger(tport) || tport < 1 || tport > 65535) return { err: "目标端口要在 1–65535 之间" };
  }
  return {
    spec: {
      kind: forwardKind,
      bind_host: host,
      bind_port: port,
      target_host: forwardKind === "dynamic" ? "" : target,
      target_port: forwardKind === "dynamic" ? 0 : tport,
    },
  };
}

async function startForward() {
  if (forwardStarting) return;
  if (sessionId === null) {
    toast("会话已断开，没法启动转发");
    closeForward();
    return;
  }
  const parsed = forwardSpecFromForm();
  if (parsed.err) {
    toast(parsed.err);
    return;
  }
  const btn = document.getElementById("fwd-start");
  forwardStarting = true;
  btn.disabled = true;
  btn.textContent = "启动中…";
  const r = await invokeResult("forward_start", { id: sessionId, spec: parsed.spec });
  forwardStarting = false;
  btn.disabled = false;
  btn.textContent = "启动转发";
  if (!r.ok) {
    toast(r.err ? explainError("forward_start", r.err) : "当前页面没有后端，转发没起来");
    return;
  }
  forwardRules.push(r.val);
  renderForwardList();
  toast(`已启动${FORWARD_KIND_NAME[r.val.kind] ?? ""}转发：${forwardDesc(r.val)}`);
}

async function stopForward(fid, btn) {
  if (btn) {
    btn.disabled = true;
    btn.textContent = "停止中…";
  }
  const r = await invokeResult("forward_stop", { fid });
  if (!r.ok) {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "停止";
    }
    toast(r.err ? `没停掉：${r.err}` : "当前页面没有后端，停不了转发");
    return;
  }
  forwardRules = forwardRules.filter((x) => x.id !== fid);
  renderForwardList();
  toast("转发已停止");
}

document.getElementById("btn-forward").addEventListener("click", () => openForward());
document.getElementById("fwd-close").addEventListener("click", closeForward);
document.getElementById("fwd-start").addEventListener("click", startForward);
for (const b of document.querySelectorAll("#seg-forward-kind button")) {
  b.addEventListener("click", () => setForwardKind(b.dataset.v));
}
forwardModal.addEventListener("click", (ev) => {
  if (ev.target === forwardModal) closeForward();
});
forwardModal.addEventListener("keydown", (ev) => {
  if (ev.key === "Escape") {
    ev.preventDefault();
    closeForward();
  } else if (ev.key === "Enter") {
    // 只在表单里回车才启动；焦点落在「关闭/停止」上时交给按钮自己处理。
    if (!ev.target.closest(".fwd-form")) return;
    ev.preventDefault();
    startForward();
  }
});

if (location.hash.startsWith("#forward-demo")) {
  sessionId = 1;
  syncForwardButton();
  forwardRules = [
    { id: 1, session_id: 1, kind: "local", bind_host: "127.0.0.1", bind_port: 8080, target_host: "db-01", target_port: 5432 },
    { id: 2, session_id: 1, kind: "remote", bind_host: "0.0.0.0", bind_port: 9000, target_host: "127.0.0.1", target_port: 3000 },
    { id: 3, session_id: 1, kind: "dynamic", bind_host: "127.0.0.1", bind_port: 1080, target_host: "", target_port: 0 },
  ];
  openForward(false);
  applyTheme(location.hash === "#forward-demo-light" ? "light" : "dark");
}


// 标题条那个计数原来只在 finishTransfer 里改一次，于是传输刚开始跑的时候数字还是旧的
// （开始三条、结束一条，标题条从 0 跳到 1）。计数只跟着 transferRows 走，改一处就够。
function syncTransferCount() {
  const num = document.querySelector(".drawer .num");
  if (num) num.textContent = String(transferRows.size);
  // 没传输时队列整块收掉，别在文件面板底部留一条 96px 的空白和「传输 0」；
  // 第一行进来时自动出现。
  document.getElementById("drawer")?.classList.toggle("is-empty", transferRows.size === 0);
  // 队列有东西时把文件面板钉在浮层状态（不写记忆态），清空后自己收回
  const sticky = transferRows.size > 0;
  if (sticky !== filesSticky) { filesSticky = sticky; syncFilesFoldUI(); }
}
syncTransferCount();


// 传输调度：一个池子按「并发」档同时跑几条，剩下的排队。
// 以前是 for 循环一条接一条等，4 个 30 MB 的文件也在那儿一个一个挪；
// SFTP 每条任务自己开一条通道，所以并发不必共用 files 锁。
const xferQueue = [];
let xferActive = 0;
let xferPaused = false;

function xferBusy() {
  return xferQueue.length > 0 || xferActive > 0;
}

function syncQueueControls() {
  const busy = xferBusy();
  const stop = document.getElementById("transfer-stop");
  const pause = document.getElementById("transfer-pause");
  if (stop) stop.disabled = !busy;
  if (pause) {
    pause.disabled = !busy;
    pause.textContent = xferPaused ? "继续" : "暂停";
    pause.title = xferPaused ? "放开队列，继续跑剩下的" : "正在传的文件先走完，排队的不再开新的";
  }
}

function pumpQueue() {
  if (abortQueue || xferPaused) {
    syncQueueControls();
    return;
  }
  while (xferActive < queueConcurrency && xferQueue.length) {
    const task = xferQueue.shift();
    xferActive += 1;
    Promise.resolve()
      .then(() => task.run())
      .then(
        (v) => task.resolve(v),
        (err) => {
          console.error(err);
          finishTransfer(task.name, task.dir, null);
          task.resolve(0);
        },
      )
      .finally(() => {
        xferActive -= 1;
        pumpQueue();
      });
  }
  syncQueueControls();
}

function enqueueTask(task) {
  const p = new Promise((resolve, reject) => {
    task.resolve = resolve;
    task.reject = reject;
  });
  transferRow(task.name, task.dir, task.retry);
  xferQueue.push(task);
  pumpQueue();
  return p;
}

// 队列忙碌状态只影响抽屉头那两个按钮：没在跑的时候点它们不该有任何动作。
function cancelQueue() {
  if (sessionId === null) return;
  abortQueue = true;
  xferPaused = false;
  const dropped = xferQueue.splice(0);
  for (const task of dropped) {
    markCanceled(task.name, task.dir);
    task.resolve(0);
  }
  call("sftp_cancel", { id: sessionId });
  syncQueueControls();
  toast("取消剩余：正在传的文件先走完，排队的不再开新的，已完成的保留");
}

function toggleQueuePause() {
  if (!xferBusy()) return;
  xferPaused = !xferPaused;
  if (!xferPaused) pumpQueue();
  syncQueueControls();
  toast(xferPaused ? "已暂停：正在传的文件先走完，排队的不再开新的" : "继续传输");
}

function transferRow(name, dir, retry) {
  const key = `${dir}:${name}`;
  const live = transferRows.get(key);
  if (live) {
    if (retry) transferRetry.set(key, retry);
    delete live.dataset.failed;
    live.querySelector(".bar i").style.width = "0";
    live.querySelector(".bar i").style.background = "";
    live.querySelector(".bar i").style.boxShadow = "";
    live.querySelector(".meta").textContent = "排队";
    return { key, el: live };
  }
  const body = document.querySelector(".drawer-body");
  // 空态那句要在第一行出现时就消失。它以前是 `.drawer-body` 里的裸文本，这里却按 `.hint` 找，
  // 于是永远找不到——三条传输都在跑了，抽屉顶部还挂着一句「空」。现在它是个真元素。
  body.querySelector(".drawer-empty")?.remove();
  const el = document.createElement("div");
  el.className = "tr";
  el.innerHTML =
    `<span class="ico">${dir === "up" ? ICO_UP : ICO_DOWN}</span>` +
    `<span class="nm">${escapeHtml(name)}<span class="arrow">·</span></span>` +
    `<span class="meta">排队</span>`;
  const bar = document.createElement("div");
  bar.className = "bar";
  bar.innerHTML = "<i></i>";
  el.appendChild(bar);
  el.title = "失败的行点一下可以重试";
  el.addEventListener("click", () => {
    if (el.dataset.failed !== "1") return;
    const again = transferRetry.get(key);
    if (!again) return;
    delete el.dataset.failed;
    el.querySelector(".meta").textContent = "重试中…";
    again();
  });
  body.appendChild(el);
  transferRows.set(key, el);
  if (retry) transferRetry.set(key, retry);
  syncTransferCount();
  return { key, el };
}

function updateTransfer(p) {
  const row = transferRows.get(`${p.dir}:${p.name}`);
  if (!row) return;
  const pct = p.total ? Math.min(100, Math.round((p.done / p.total) * 100)) : 0;
  row.querySelector(".bar i").style.width = `${pct}%`;
  row.querySelector(".meta").textContent = p.total ? `${pct}% · ${fmtSize(p.total)}` : fmtSize(p.done);
  // 记住传到哪了：失败时要靠它告诉用户"重传会接着走"，不是从头再来
  row.dataset.pct = String(pct);
}

// 用户点取消留下的行：不是失败，别给它挂重试标记
function markCanceled(name, dir) {
  const row = transferRows.get(`${dir}:${name}`);
  if (!row) return;
  row.dataset.failed = "";
  row.querySelector(".bar i").style.background = "var(--text-4)";
  row.querySelector(".bar i").style.boxShadow = "none";
  row.querySelector(".meta").textContent = "已取消 · 已传完的保留";
}

function finishTransfer(name, dir, bytes, unit) {
  const row = transferRows.get(`${dir}:${name}`);
  if (!row) return;
  const ok = bytes !== null;
  const pct = Number(row.dataset.pct || 0);
  row.querySelector(".bar i").style.width = ok ? "100%" : `${pct}%`;
  row.querySelector(".bar i").style.background = ok ? "var(--accent)" : "var(--danger)";
  // 整目录回来的是"传了几个文件"，不是字节数，别写成 5600 B
  const amount = unit === "files" ? `${bytes} 个文件` : fmtSize(bytes);
  row.querySelector(".meta").textContent = ok
    ? `完成 · ${amount}`
    : pct >= 1
      ? `失败 · 已传 ${pct}%，点这条接着传`
      : "失败 · 点这条重试";
  row.dataset.failed = ok ? "" : "1";
  syncTransferCount();
  if (window.__TAURI__?.event) {
    // 让队列自动浮出来看一眼，用户不用自己去翻抽屉（收起态就恢复到上次的高度，别只露一行）
    if (document.getElementById("drawer").classList.contains("collapsed")) {
      applyDrawer(Math.max(drawerLast, 120));
    }
  }
}

// 一批文件往远端传：逐条排队、逐条更新。同名先问一句，别默默把远端那份盖了。
async function uploadEntries(entries, basePathArg) {
  if (sessionId === null) return toast("先连一台主机，才有远端目录可传");
  const list = entries.filter((e) => e && e.local && e.name);
  if (!list.length) return;
  if (!hasBackend()) return toast("浏览器预览没有真实传输");
  const existing = new Set(viewItems.remote.map((it) => it.name));
  const clash = list.filter((e) => existing.has(e.name));
  if (clash.length && !window.confirm(`远端当前目录已有同名 ${clash.length} 项，覆盖？`)) return;
  abortQueue = false;
  // 暂停是全局队列的状态：用户没点「继续」之前，新加进来的任务也不该自己跑
  // 目标目录在入队时就钉住
  const basePath = basePathArg ?? remotePath;
  const tasks = list.map((e) => {
    const target = posixJoin(basePath, e.name);
    return enqueueTask({
      name: e.name,
      dir: "up",
      retry: () => uploadEntries([e], basePath),
      run: async () => {
        // 目录不再被挡：整棵建目录、逐个文件传，进度按字节聚合（事件名就是目录名）
        let bytes;
        if (e.isDir) {
          const r = await invokeResult("sftp_upload_dir", { id: sessionId, local: e.local, remote: basePath });
          if (!r.ok) {
            if (abortQueue) {
              markCanceled(e.name, "up");
              return 0;
            }
            toast(explainError("sftp_upload_dir", r.err));
            finishTransfer(e.name, "up", null);
            return 0;
          }
          bytes = r.val;
        } else {
          bytes = await call("sftp_upload", { id: sessionId, local: e.local, remote: target });
        }
        if (bytes === null && abortQueue) {
          markCanceled(e.name, "up");
          return 0;
        }
        finishTransfer(e.name, "up", bytes, e.isDir ? "files" : undefined);
        return typeof bytes === "number" ? 1 : 0;
      },
    });
  });
  const results = await Promise.all(tasks);
  const done = results.filter((n) => n).length;
  syncQueueControls();
  if (done) await loadRemote(basePath);
  if (abortQueue) toast(`已取消剩余：这次传完 ${done} 项`);
  else if (done) toast(done > 1 ? `已上传 ${done} 项到 ${basePath}` : `已上传 ${nameOf(list[0].name)} 到 ${basePath}`);
}

// 一批文件往本地拉。本地已有同名就问一句，别把别人的文件冲掉。
async function downloadEntries(items, basePathArg) {
  if (sessionId === null) return toast("先连一台主机");
  const list = items.filter((it) => it);
  if (!list.length) return;
  if (!hasBackend()) return toast("浏览器预览没有真实传输");
  const existing = new Set(viewItems.local.map((it) => it.name));
  const clash = list.filter((it) => existing.has(it.name));
  if (clash.length && !window.confirm(`本地当前目录已有同名 ${clash.length} 项，覆盖？`)) return;
  abortQueue = false;
  const basePath = basePathArg ?? localPath;
  const tasks = list.map((it) => {
    const target = winJoin(basePath, it.name);
    return enqueueTask({
      name: it.name,
      dir: "down",
      retry: () => downloadEntries([it], basePath),
      run: async () => {
        let bytes;
        if (it.is_dir) {
          const r = await invokeResult("sftp_download_dir", { id: sessionId, remote: it.path, local: basePath });
          if (!r.ok) {
            if (abortQueue) {
              markCanceled(it.name, "down");
              return 0;
            }
            toast(explainError("sftp_download_dir", r.err));
            finishTransfer(it.name, "down", null);
            return 0;
          }
          bytes = r.val;
        } else {
          bytes = await call("sftp_download", { id: sessionId, remote: it.path, local: target });
        }
        if (bytes === null && abortQueue) {
          markCanceled(it.name, "down");
          return 0;
        }
        finishTransfer(it.name, "down", bytes, it.is_dir ? "files" : undefined);
        return typeof bytes === "number" ? 1 : 0;
      },
    });
  });
  const results = await Promise.all(tasks);
  const done = results.filter((n) => n).length;
  syncQueueControls();
  if (done) await loadLocal(basePath);
  if (abortQueue) toast(`已取消剩余：这次传完 ${done} 项`);
  else if (done) toast(done > 1 ? `已下载 ${done} 项到 ${basePath}` : `已下载 ${nameOf(list[0].name)} 到 ${basePath}`);
}

function downloadFile(item) {
  return downloadEntries([item]);
}

function uploadFile(item) {
  return uploadEntries([{ local: item.path, name: item.name, isDir: item.is_dir }]);
}

function uploadSelection() {
  return uploadEntries(pickedItems("local").map((it) => ({ local: it.path, name: it.name, isDir: it.is_dir })));
}

function downloadSelection() {
  return downloadEntries(pickedItems("remote"));
}

// 从资源管理器拖进来的东西：逐条问后端是文件还是目录，目录先跳过（整目录传输还没做），
// 是文件就排进上传队列。这条路径以前根本不存在——窗口里没有任何 drop 监听，
// 拖进来的文件直接落到 WebView 手里，界面什么都不发生。
// Tauri 给的落点是物理像素；换成 CSS 坐标后反查那一栏，决定该传远端还是原栏无动作。
function dragDropSide(position) {
  if (!position) return null;
  const dpr = window.devicePixelRatio || 1;
  const x = position.x / dpr;
  const y = position.y / dpr;
  const el = document.elementFromPoint(x, y);
  return el?.closest?.(".fp-block")?.dataset.side ?? null;
}

async function handleDroppedPaths(paths, position) {
  if (!Array.isArray(paths) || !paths.length) return;
  const side = dragDropSide(position);
  const isSelfDrag =
    nativeDragPaths &&
    nativeDragPaths.length === paths.length &&
    nativeDragPaths.every((p, i) => p.toLowerCase() === String(paths[i]).toLowerCase());
  nativeDragPaths = null;
  // 本机文件拖出窗口又拖回原栏：不重复上传，也别把它当成外来的文件。
  if (isSelfDrag && side === "local") return;
  if (sessionId === null) {
    toast("先连一台主机，再把文件拖进来");
    return;
  }
  const entries = [];
  const skipped = [];
  for (const p of paths) {
    const st = await call("local_stat", { path: p });
    if (!st) {
      skipped.push(nameOf(p));
      continue;
    }
    entries.push({ local: p, name: nameOf(p), isDir: !!st.is_dir });
  }
  if (skipped.length) toast(`读不到 ${skipped.length} 项，跳过了`);
  if (entries.length) await uploadEntries(entries);
}

function showDrop(on, side) {
  const remote = on && side !== "local";
  remoteDropEl.hidden = !remote;
  if (remote) document.getElementById("remote-drop-path").textContent = remotePath || "/";
}

function bindDrops() {
  const t = window.__TAURI__;
  // 优先走 Tauri 自己的拖拽 API：它把四种状态整理成 {type: enter|over|drop|leave, paths}，
  // 比手拼事件名稳。拿不到（浏览器预览 / 权限没开）再退回按窗口事件名监听。
  const hook = t?.webview?.getCurrentWebview?.();
  let bound = false;
  if (hook && typeof hook.onDragDropEvent === "function") {
    try {
      hook.onDragDropEvent((ev) => {
        const p = ev?.payload ?? {};
        const side = dragDropSide(p.position);
        if (p.type === "enter" || p.type === "over") showDrop(true, side);
        else if (p.type === "drop") {
          showDrop(false, side);
          handleDroppedPaths(p.paths ?? [], p.position);
        } else showDrop(false);
      });
      bound = true;
    } catch {
      bound = false;
    }
  }
  if (!bound && t?.event) {
    // Tauri 把系统拖拽抬成窗口事件，顺序是 enter → over → drop / leave。
    // 只认 drop 那一下：enter/over 负责把「松开传到这里」那块提示亮起来。
    for (const name of ["tauri://drag-enter", "tauri://drag-over"])
      t.event.listen(name, (e) => showDrop(true, dragDropSide(e.payload?.position)));
    t.event.listen("tauri://drag-leave", () => showDrop(false));
    t.event.listen("tauri://drag-drop", (e) => {
      const pos = e.payload?.position;
      showDrop(false, dragDropSide(pos));
      handleDroppedPaths(e.payload?.paths ?? [], pos);
    });
  }
  // 兜底：别让 WebView 把拖进来的文件当成导航目标打开
  document.addEventListener("dragover", (e) => e.preventDefault());
  document.addEventListener("drop", (e) => e.preventDefault());
}

// ---------- 右键菜单里用到的动作 ----------
function copyText(text) {
  navigator.clipboard
    .writeText(text)
    .then(() => toast("已复制到剪贴板"))
    .catch(() => toast("复制失败：剪贴板不可用"));
}

async function newRemoteDir() {
  if (sessionId === null) {
    toast("先连一台主机，才能建远端目录");
    return;
  }
  const name = window.prompt("新目录名（建在当前远端目录下）");
  if (!name) return;
  const ok = await call("sftp_mkdir", { id: sessionId, path: posixJoin(remotePath, name) });
  if (ok !== null) {
    toast(`已建目录 ${name}`);
    loadRemote(remotePath);
  }
}

async function newLocalDir(preset) {
  const name = preset || window.prompt("新目录名（建在当前本地目录下）");
  if (!name) return;
  const ok = await call("local_mkdir", { path: winJoin(localPath, name) });
  if (ok !== null) {
    toast(`已建目录 ${name}`);
    loadLocal(localPath);
  }
}

async function removeLocal(item) {
  const what = item.is_dir ? "目录" : "文件";
  if (!window.confirm(`删除${what} ${item.path}？此操作不可撤销。`)) return;
  const ok = await call("local_remove", { path: item.path, isDir: item.is_dir });
  if (ok !== null) {
    toast(`已删除 ${item.name}`);
    loadLocal(localPath);
  }
}

async function removeRemote(item) {
  if (sessionId === null) return;
  const what = item.is_dir ? "目录" : "文件";
  if (!window.confirm(`删除${what} ${item.path}？此操作不可撤销。`)) return;
  const ok = await call("sftp_remove", { id: sessionId, path: item.path, isDir: item.is_dir });
  if (ok !== null) {
    toast(`已删除 ${item.name}`);
    loadRemote(remotePath);
  }
}

// 多选时一次删一串：逐条走同一个命令，最后统一刷新一次，别每删一条重画一遍列表。
async function removeSelection(side = "remote") {
  if (side === "remote" && sessionId === null) return toast("先连一台主机");
  const picks = pickedItems(side);
  if (!picks.length) return;
  const what = picks.length === 1 ? `${picks[0].is_dir ? "目录" : "文件"} ${picks[0].path}` : `${picks.length} 项`;
  if (!window.confirm(`删除${what}？此操作不可撤销。`)) return;
  let all = true;
  for (const it of picks) {
    const ok = side === "remote"
      ? await call("sftp_remove", { id: sessionId, path: it.path, isDir: it.is_dir })
      : await call("local_remove", { path: it.path, isDir: it.is_dir });
    if (ok === null) all = false;
  }
  sel[side].clear();
  if (all) toast(picks.length > 1 ? `已删除 ${picks.length} 项` : `已删除 ${nameOf(picks[0].path)}`);
  if (side === "remote") await loadRemote(remotePath);
  else await loadLocal(localPath);
}

// 重命名只改同一目录内的名字；改名后如果撞名，服务端会直接报错，这里不替它兜底
async function renameRemote(item) {
  if (sessionId === null) return;
  const name = window.prompt(`把「${item.name}」改成：`, item.name);
  if (!name || name === item.name) return;
  const ok = await call("sftp_rename", {
    id: sessionId,
    from: item.path,
    to: posixJoin(remotePath, name),
  });
  if (ok !== null) {
    toast(`已重命名为 ${name}`);
    loadRemote(remotePath);
  }
}

async function renameLocal(item) {
  const name = window.prompt(`把「${item.name}」改成：`, item.name);
  if (!name || name === item.name) return;
  const ok = await call("local_rename", { from: item.path, to: winJoin(localPath, name) });
  if (ok !== null) {
    toast(`已重命名为 ${name}`);
    loadLocal(localPath);
  }
}

// ---------- 工具栏 / 键盘 ----------
document.getElementById("remote-up").addEventListener("click", () => {
  if (remotePath) loadRemote(remotePath.replace(/\/+$/, "").replace(/\/[^/]*$/, "") || "/");
});
document.getElementById("remote-refresh").addEventListener("click", () => remotePath && loadRemote(remotePath));
document.getElementById("local-up").addEventListener("click", () => {
  if (!localPath) return;
  const parent = localPath.replace(/[\\/]+$/, "").replace(/[\\/][^\\/]*$/, "");
  loadLocal(parent || localPath);
});
document.getElementById("local-refresh").addEventListener("click", () => loadLocal(localPath));
for (const side of ["remote", "local"]) {
  const input = side === "remote" ? remotePathEl : localPathEl;
  const go = (raw) => {
    const v = String(raw).trim();
    if (side === "remote") loadRemote(v || "/");
    else if (v) loadLocal(v);
  };
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      go(input.value);
      endPathEdit(side);
    } else if (e.key === "Escape") {
      endPathEdit(side);
    }
  });
  input.addEventListener("blur", () => endPathEdit(side));
  // 点面包屑的行为：点段=跳过去（段自己处理），点空白=切成输入态
  whereEl[side].addEventListener("click", (ev) => {
    if (ev.target.closest(".fp-crumb")) return;
    startPathEdit(side);
  });
}
// 文件栏的「跟随终端」：只读终端已经报告过的目录，点击后把远端栏切过去。
async function jumpToTerminalCwd() {
  const cell = activeCell();
  if (!cell || cell.sid === null) {
    toast("先连上一台主机，再跳到终端目录");
    return;
  }
  let raw = cell.cwdRaw || readPromptCwd(cell);
  if (!raw) {
    toast("终端还没报告当前目录：让提示符显示完整路径，或让 shell 输出 OSC 7");
    return;
  }
  if (!cell.home && (raw === "~" || raw.startsWith("~/")) && bridge) {
    const home = await call("sftp_home", { id: cell.sid });
    if (home) setCellHome(cell, home);
  }
  const cwd = resolveTermCwd(raw, cell.home);
  if (!cwd) {
    toast("当前只看到 ~，但还没拿到这台主机的主目录；在终端里执行一次 cd 后再试");
    return;
  }
  await loadRemote(cwd);
  if (remotePath === cwd) toast(`已跳到终端目录 ${cwd}`);
}
document.getElementById("btn-term-dir").addEventListener("click", jumpToTerminalCwd);

// 本地栏的「浏览…」改为应用内目录选择器；系统对话框在 Windows 上起得慢，而且和
// 主题、键盘都不一致。远端栏也走同一个弹窗，只是数据源换成 sftp_list。
document.getElementById("local-browse").addEventListener("click", () => openDirPick("local"));
document.getElementById("remote-browse").addEventListener("click", () => openDirPick("remote"));
document.getElementById("transfer-stop").addEventListener("click", cancelQueue);
document.getElementById("transfer-pause").addEventListener("click", toggleQueuePause);
document.getElementById("remote-mkdir").addEventListener("click", () => newRemoteDir());
document.getElementById("local-mkdir").addEventListener("click", () => newLocalDir());

// 过滤框：就地过滤已经拿到的条目，Esc 清空。每栏一个，互不干扰。
for (const side of ["remote", "local"]) {
  const box = document.getElementById(`${side}-filter`);
  const repaintSide = () =>
    renderList(side === "remote" ? remoteListEl : localListEl, viewItems[side], side);
  box.addEventListener("input", () => { filterQ[side] = box.value; repaintSide(); });
  box.addEventListener("keydown", (ev) => {
    if (ev.key !== "Escape") return;
    ev.preventDefault();
    box.value = "";
    filterQ[side] = "";
    repaintSide();
  });
}

// 点列名排序：同一个排序口径，列头上也给一个入口，省得每次去翻列表设置。
for (const btn of document.querySelectorAll(".fp-head [data-sort]")) {
  btn.addEventListener("click", () => {
    view.sort = btn.dataset.sort;
    saveView();
    paintHeads();
    renderList(remoteListEl, viewItems.remote, "remote");
    renderList(localListEl, viewItems.local, "local");
  });
}
paintHeads();
renderCrumbs("remote", remotePath || "/");
renderCrumbs("local", localPath || "");
syncQueueControls();

function openViewMenu(ev) {
  ev.preventDefault();
  const repaint = () => {
    paintHeads();
    renderList(remoteListEl, viewItems.remote, "remote");
    renderList(localListEl, viewItems.local, "local");
  };
  const tick = (k) => (view.sort === k ? " ✓" : "");
  showCtx(ev.clientX, ev.clientY, [
    { label: `按名称${tick("name")}`, run: () => { view.sort = "name"; saveView(); repaint(); } },
    { label: `按大小${tick("size")}`, run: () => { view.sort = "size"; saveView(); repaint(); } },
    { label: `按修改时间${tick("time")}`, run: () => { view.sort = "time"; saveView(); repaint(); } },
    { sep: true },
    {
      label: view.dots ? "隐藏以 . 开头的项" : "显示以 . 开头的项",
      run: () => { view.dots = !view.dots; saveView(); repaint(); },
    },
  ]);
}
document.getElementById("remote-opts").addEventListener("click", openViewMenu);
document.getElementById("local-opts").addEventListener("click", openViewMenu);

document.getElementById("remote-download").addEventListener("click", () => downloadSelection());
document.getElementById("local-upload").addEventListener("click", () => uploadSelection());
document.getElementById("remote-clear").addEventListener("click", () => { sel.remote.clear(); paintSel(remoteListEl, "remote"); });
document.getElementById("local-clear").addEventListener("click", () => { sel.local.clear(); paintSel(localListEl, "local"); });

// 列表能键盘走通：Ctrl+A 全选、Esc 取消、Enter 进目录或传、Delete 删、F2 改名、F5 刷新。
function bindListKeys(el, side) {
  el.addEventListener("keydown", (ev) => {
    const picks = pickedItems(side);
    const key = ev.key;
    if ((ev.ctrlKey || ev.metaKey) && key.toLowerCase() === "a") {
      ev.preventDefault();
      sel[side] = new Set([...el.querySelectorAll(".fp-row")].map((r) => r.dataset.path));
      paintSel(el, side);
      return;
    }
    if (key === "Escape") {
      if (sel[side].size) {
        ev.preventDefault();
        sel[side].clear();
        paintSel(el, side);
      }
      return;
    }
    if (key === "Enter") {
      ev.preventDefault();
      if (picks.length === 1) openEntry(picks[0], side);
      return;
    }
    if (key === "Delete" && picks.length) {
      ev.preventDefault();
      removeSelection(side);
      return;
    }
    if (key === "F2" && picks.length === 1) {
      ev.preventDefault();
      if (side === "remote") renameRemote(picks[0]);
      else renameLocal(picks[0]);
      return;
    }
    if (key === "F5") {
      ev.preventDefault();
      if (side === "remote") loadRemote(remotePath);
      else loadLocal(localPath);
    }
  });
}
bindListKeys(remoteListEl, "remote");
bindListKeys(localListEl, "local");
bindDrops();

if (window.__TAURI__?.event) {
  window.__TAURI__.event.listen("transfer", (e) => {
    const p = e.payload || {};
    updateTransfer(p);
    if (dragPrepName && p.name === dragPrepName) {
      const pct = p.total ? Math.min(100, Math.round((p.done / p.total) * 100)) : 0;
      dragPrepPaint(`${dragPrepName} · ${p.total ? `${pct}% · ${fmtSize(p.done)} / ${fmtSize(p.total)}` : fmtSize(p.done)}`);
    }
  });
  window.__TAURI__.event.listen("sync-progress", (e) => syncProgressPaint(e.payload));
}

// 截图用：无头页没有后端，传输队列一直是空的（0 条 + 一句提示）。#transfer-demo 塞三行
// 不同进度——走的就是真正在用的 transferRow / updateTransfer / finishTransfer，不另画一份列表。
// 主界面与分屏两张首发图也带上它，省得物料里那个抽屉永远是空的。
if (
  location.hash.startsWith("#transfer-demo") ||
  location.hash.startsWith("#sess-demo") ||
  location.hash.startsWith("#split-demo")
) {
  const seeded = [
    { name: "site-2026-11-20.tar.gz", dir: "down", done: 45_600_000, total: 106_000_000, finished: false },
    { name: "release-notes.md", dir: "up", done: 6144, total: 0, finished: true },
    { name: "photos-2026.zip", dir: "up", done: 0, total: 0, finished: false },
  ];
  for (const p of seeded) {
    transferRow(p.name, p.dir);
    if (p.finished) finishTransfer(p.name, p.dir, p.done);
    else if (p.total) updateTransfer({ dir: p.dir, name: p.name, done: p.done, total: p.total });
  }
}

// 本地目录不用等连接，界面一出来就能看
// 旧版可能把 Windows 8.3 短路径（TYLERZ~1）记在 localStorage 里，路径栏会很难看；
// 遇到这种记忆值就丢掉，让后端重新给主目录长路径。
const storedLocalPath = localStorage.getItem("portio.localPath");
const storedLocalLooksShort = storedLocalPath && /[\\/][^\\/]*~[0-9]+[\\/]/.test(storedLocalPath);
if (storedLocalLooksShort) localStorage.removeItem("portio.localPath");
loadLocal((storedLocalLooksShort ? null : storedLocalPath) || null);
initCmdbar();
initHostkey();


// 带 #editor-test 核"编辑即回传"这条链：打开 → 改 → 保存（下发写命令 + 刷列表）→ 关闭。
// 这条以前根本没有：改远端配置只能下载、本地改、再上传三趟。
if (location.hash === "#editor-test") {
  (async () => {
    const fails = [];
    const ok = (cond, msg) => { if (!cond) fails.push(msg); };
    const calls = [];
    const seen = {};
    const prevSid = sessionId;
    const prevFake = fakeInvoke;
    const prevRemote = remotePath;
    const realConfirm = window.confirm;
    const file = { path: "/upload/app.conf", name: "app.conf", size: 40, modified: 5, perm: "-rw-r--r--", is_dir: false };
    try {
      fakeInvoke = async (cmd, args) => {
        if (cmd === "sftp_read_text") { calls.push({ cmd, args }); return { text: "a=1\n", size: 4, path: args.path }; }
        if (cmd === "sftp_write_text") { calls.push({ cmd, args }); return String(args.text.length); }
        if (cmd === "sftp_list") return [file];
        if (cmd === "sftp_download") { calls.push({ cmd, args }); return 40; }
        if (cmd === "sftp_upload") { calls.push({ cmd, args }); return 40; }
        return null;
      };
      sessionId = 9;
      remotePath = "/upload";
      window.confirm = () => true;

      // ① 打开：内容进编辑框、状态是"已保存"、保存钮禁用
      await loadRemote("/upload");
      const opened = await openEditor(file);
      ok(opened === true && edEl.hidden === false, "双击文本文件应打开编辑器");
      ok(edText.value === "a=1\n", `编辑框内容不对：${JSON.stringify(edText.value)}`);
      ok(edState.textContent === "已保存" && edSave.disabled, `刚打开应是已保存且不能存：${edState.textContent}/${edSave.disabled}`);
      ok(calls.some((c) => c.cmd === "sftp_read_text" && c.args.path === "/upload/app.conf"), "应下发 sftp_read_text");

      // ② 改一行：状态变未保存、保存钮可用
      edText.value = "a=2\n";
      edText.dispatchEvent(new Event("input", { bubbles: true }));
      ok(edState.textContent === "未保存" && !edSave.disabled, `改了之后应可保存：${edState.textContent}/${edSave.disabled}`);

      // ③ Ctrl+S：真的下发写命令（带上全文），完成后状态回到已保存
      calls.length = 0;
      edText.dispatchEvent(new KeyboardEvent("keydown", { key: "s", ctrlKey: true, bubbles: true }));
      await new Promise((r) => setTimeout(r, 60));
      const w = calls.find((c) => c.cmd === "sftp_write_text");
      ok(!!w, `Ctrl+S 应下发 sftp_write_text：${calls.map((c) => c.cmd)}`);
      ok(w && w.args.path === "/upload/app.conf" && w.args.text === "a=2\n", "写回路径或内容不对");
      ok(edState.textContent === "已保存" && edSave.disabled, `保存后应回到已保存：${edState.textContent}`);

      // ④ 关闭：有未保存改动且拒绝确认时不许关；同意才关
      edText.value = "a=3\n";
      edText.dispatchEvent(new Event("input", { bubbles: true }));
      window.confirm = () => false;
      closeEditor();
      ok(edEl.hidden === false, "拒绝确认时不该关掉");
      window.confirm = () => true;
      closeEditor();
      ok(edEl.hidden === true && editor.path === null, "同意后应关闭并清空状态");

      // ⑤ 双击路由：文本文件走编辑器，.bin 走下载
      await loadRemote("/upload");
      const row = remoteListEl.querySelector(".fp-row");
      row.dispatchEvent(new MouseEvent("dblclick", { bubbles: true }));
      await new Promise((r) => setTimeout(r, 60));
      ok(!edEl.hidden, "双击 app.conf 应打开编辑器而不是下载");
      ok(!calls.some((c) => c.cmd === "sftp_download"), "双击文本文件不该走下载");
      closeEditor();
      ok(!isEditable({ name: "blob.bin", size: 10, is_dir: false }), "二进制扩展名不应被当文本");
      ok(!isEditable({ name: "big.conf", size: 5 * 1024 * 1024, is_dir: false }), "超过 4 MiB 不应打开编辑器");

      seen.save = w ? "ok" : "missing";
      seen.close = edEl.hidden ? "hidden" : "visible";
    } catch (err) {
      fails.push(`核编辑器时抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      window.confirm = realConfirm;
      fakeInvoke = prevFake;
      sessionId = prevSid;
      remotePath = prevRemote;
      edEl.hidden = true;
      editor.path = null;
    }
    document.title = fails.length
      ? `EDITOR-SELFTEST-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
      : `EDITOR-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}


// 带 #term-test 核终端侧这三条：快捷命令点一下就发、同步输入一键发多格、命令历史回车入栈且
// 过滤 + Enter 能把选中的那条原样发下去。三条以前一样都没有。
if (location.hash === "#term-test") {
  (async () => {
    const fails = [];
    const ok = (cond, msg) => { if (!cond) fails.push(msg); };
    const seen = {};
    const prevQuick = localStorage.getItem("portio.quick");
    const prevHist = localStorage.getItem("portio.hist");
    const prevFake = fakeInvoke;
    const sent = [];
    try {
      localStorage.removeItem("portio.quick");
      localStorage.removeItem("portio.hist");
      fakeInvoke = async (cmd, args) => {
        if (cmd === "ssh_input") sent.push({ id: args.id, data: args.data });
        return null;
      };
      const cell = activeCell();
      const prevSid = cell.sid;
      cell.sid = 77;

      // ① 快捷命令：存一条 → 栏里出现芯片 → 点一下发 "uptime" + 回车
      saveQuick([{ name: "看负载", cmd: "uptime" }]);
      toggleCmdbar(true);
      const chips = document.querySelectorAll("#cmd-chips .chip");
      ok(chips.length === 1 && chips[0].textContent === "看负载", `芯片应为 1 个"看负载"：${chips.length}`);
      ok(!document.getElementById("cmdbar").hidden, "命令栏应能展开");
      sent.length = 0;
      chips[0].click();
      ok(sent.length === 1 && sent[0].id === 77 && sent[0].data === "uptime\r", `点芯片应发 uptime+CR：${JSON.stringify(sent)}`);

      // ② 同步输入：第二格连上后一键发两处；关掉只发本格
      const other = makeCell(cell.tab, 88);
      setBroadcast(true);
      sent.length = 0;
      for (const c of inputTargets(other)) call("ssh_input", { id: c.sid, data: "ls\r" });
      ok(sent.length === 2 && sent.some((a) => a.id === 77) && sent.some((a) => a.id === 88),
        `同步输入应发两处：${JSON.stringify(sent)}`);
      setBroadcast(false);
      sent.length = 0;
      for (const c of inputTargets(other)) call("ssh_input", { id: c.sid, data: "x" });
      ok(sent.length === 1 && sent[0].id === 88, `关掉同步后只发本格：${JSON.stringify(sent)}`);

      // ③ 命令历史：整行回车入栈，顺序是最新在上
      trackLine(cell, "uptime");
      trackLine(cell, "\r");
      trackLine(cell, "df -h");
      trackLine(cell, "\r");
      ok(histList()[0] === "df -h" && histList()[1] === "uptime", `历史顺序不对：${JSON.stringify(histList())}`);

      // ④ Ctrl+Shift+R 那一路：打开 → 过滤 upt → Enter 把 uptime 发下去
      openHist();
      const q = document.getElementById("hist-q");
      q.value = "upt";
      q.dispatchEvent(new Event("input", { bubbles: true }));
      const rows = document.querySelectorAll("#hist-list .hist-row");
      ok(rows.length === 1 && rows[0].textContent.includes("uptime"), `过滤"upt"应只剩 uptime：${rows.length}`);
      sent.length = 0;
      q.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
      await new Promise((r) => setTimeout(r, 20));
      ok(sent.length === 1 && sent[0].data === "uptime\r", `Enter 应把选中那条发下去：${JSON.stringify(sent)}`);
      closeHist();
      ok(document.getElementById("hist").hidden, "历史浮层应能关掉");

      // ⑤ 空命令不存、命令栏能收起
      saveQuickForm();
      ok(quickList().length === 1, "空命令不该被存进来");
      toggleCmdbar(false);
      ok(document.getElementById("cmdbar").hidden, "命令栏应能收起");

      seen.quick = String(quickList().length);
      seen.broadcast = broadcast ? "on" : "off";
      seen.hist = String(histList().length);
      cell.sid = prevSid;
    } catch (err) {
      fails.push(`核终端侧时抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      fakeInvoke = prevFake;
      if (prevQuick === null) localStorage.removeItem("portio.quick"); else localStorage.setItem("portio.quick", prevQuick);
      if (prevHist === null) localStorage.removeItem("portio.hist"); else localStorage.setItem("portio.hist", prevHist);
      setBroadcast(false);
      const box = document.getElementById("qc");
      if (box) box.hidden = true;
    }
    document.title = fails.length
      ? `TERM-SELFTEST-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
      : `TERM-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// 带 #files-test 核一遍这一栏真能干活：多选、批量、拖放、模式标签、排序过滤、失败重试。
// 这几条以前全都没有——拖进来的文件界面一声不响，一次只能传一个，标签写着 SFTP 却在走 SCP。
// 带 #hostkey-test 核"指纹变了当场能处理"：弹窗自己出现、两枚指纹写得对、取消不信任、
// 信任要真的打到 hosts_trust、写不进去要明确失败。给"让人去设置里翻"那句立的桩。
if (location.hash === "#hostkey-test") {
  (async () => {
    const fails = [];
    const ok = (cond, msg) => { if (!cond) fails.push(msg); };
    const seen = {};
    const calls = [];
    const prevFake = fakeInvoke;
    try {
      const box = document.getElementById("hk");
      ok(box && box.hidden, "开场这张指纹弹窗必须是关着的");
      let trusted = 0;
      showHostkeyPrompt("root@10.0.0.2:22", "SHA256:OLD", "SHA256:NEW", async () => { trusted += 1; });
      ok(!box.hidden, "报指纹变化要当场弹出处理窗");
      ok(document.getElementById("hk-prev").textContent === "SHA256:OLD", "上次的指纹要写出来");
      ok(document.getElementById("hk-cur").textContent === "SHA256:NEW", "本次的指纹要写出来");
      ok(document.getElementById("hk-where").textContent === "root@10.0.0.2:22", "哪台机器要说清楚");
      ok(document.activeElement === document.getElementById("hk-trust"), "焦点应落在信任钮上，回车就能办");
      document.getElementById("hk-cancel").click();
      ok(box.hidden, "点「先不连」要收起");
      ok(trusted === 0, "取消绝不能触发信任");
      showHostkeyPrompt("root@10.0.0.2:22", "SHA256:OLD", "SHA256:NEW", async () => { trusted += 1; });
      document.getElementById("hk-trust").click();
      await new Promise((r) => setTimeout(r, 0));
      ok(trusted === 1 && box.hidden, "点信任要回调一次并收起");

      fakeInvoke = async (cmd, args) => { calls.push([cmd, args]); return null; };
      const got = await trustHostKey("10.0.0.2", 22, "SHA256:NEW");
      ok(got === true, "信任成功应返回 true");
      const last = calls[calls.length - 1];
      ok(last && last[0] === "hosts_trust", `必须走 hosts_trust：${last && last[0]}`);
      ok(
        last && last[1].host === "10.0.0.2" && last[1].port === 22,
        `主机与端口要对：${JSON.stringify(last && last[1])}`
      );
      ok(last && last[1].fingerprint === "SHA256:NEW", `指纹要对：${JSON.stringify(last && last[1])}`);

      fakeInvoke = async () => { throw new Error("盘写不进去"); };
      const bad = await trustHostKey("10.0.0.2", 22, "SHA256:NEW");
      ok(bad === false, "记不进去必须返回 false，别让人以为已经信了");
      seen.calls = calls.length;
    } catch (err) {
      fails.push(`核指纹弹窗的过程抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      fakeInvoke = prevFake;
      closeHostkeyPrompt();
    }
    document.title = fails.length
      ? `HOSTKEY-SELFTEST-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
      : `HOSTKEY-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

if (location.hash === "#files-test") {
  (async () => {
    const fails = [];
    const ok = (cond, msg) => {
      if (!cond) fails.push(msg);
    };
    const seen = {};
    const calls = [];
    const prevSid = sessionId;
    const prevFake = fakeInvoke;
    const prevView = { sort: view.sort, dots: view.dots };
    const realConfirm = window.confirm;
    const remote = [
      { path: "/upload/a.txt", name: "a.txt", size: 5, modified: 1, perm: "-rw-r--r--", is_dir: false },
      { path: "/upload/dir", name: "dir", size: 0, modified: 2, perm: "drwxr-xr-x", is_dir: true },
      { path: "/upload/.dot", name: ".dot", size: 1, modified: 0, perm: "-rw-r--r--", is_dir: false },
    ];
    const local = [
      { path: "C:\\tmp\\b.txt", name: "b.txt", size: 7, modified: 3, perm: "—", is_dir: false },
      { path: "C:\\tmp\\sub", name: "sub", size: 0, modified: 4, perm: "—", is_dir: true },
    ];
    try {
      fakeInvoke = async (cmd, args) => {
        if (cmd === "local_stat") {
          const p = String(args?.path ?? "");
          return { is_dir: p.endsWith("sub") || p.endsWith("dir"), size: 7 };
        }
        if (cmd === "files_status") return { mode: "scp", note: "SFTP 子系统没响应（已改用 SCP 传输）" };
        if (cmd === "sftp_list") return remote;
        if (cmd === "local_list") return ["C:\\tmp", local];
        if (cmd === "sftp_upload" || cmd === "sftp_download") {
          calls.push({ cmd, args });
          return 5;
        }
        if (cmd === "sftp_remove") {
          calls.push({ cmd, args });
          return null;
        }
        if (cmd === "local_mkdir" || cmd === "local_remove") {
          calls.push({ cmd, args });
          return null;
        }
        if (cmd === "sftp_upload_dir" || cmd === "sftp_download_dir") {
          calls.push({ cmd, args });
          return 3;
        }
        if (cmd === "local_pick_dir") {
          calls.push({ cmd, args });
          return "C:\\tmp";
        }
        if (cmd === "sftp_cancel") {
          calls.push({ cmd, args });
          return null;
        }
        throw new Error(`未预期的命令 ${cmd}`);
      };
      sessionId = 7;
      remotePath = "/upload";

      // ① 模式标签：后端说 scp 就必须写 SCP，并把降级原因挂在 title 上
      await refreshFilesMode();
      const chip = document.getElementById("files-mode");
      ok(chip.textContent === "SCP", `模式标签应是 SCP：${chip.textContent}`);
      ok(chip.classList.contains("warn"), "SCP 时标签应带 warn 配色");
      ok(String(chip.title).includes("SCP"), `标签 title 应带上原因：${chip.title}`);

      // ② 列目录 + 点文件默认藏起来：三条里那条 .dot 不该出现在行里
      await loadRemote("/upload");
      ok(remoteListEl.querySelectorAll(".fp-row").length === 2, `应显示 2 行：${remoteListEl.querySelectorAll(".fp-row").length}`);
      ok(!remoteListEl.innerHTML.includes(".dot"), "以点开头的项默认应藏起来");
      view.dots = true;
      view.sort = "size";
      renderList(remoteListEl, remote, "remote");
      ok(arrange(remote)[0].name === "dir", "目录应排在文件前面");
      ok(remoteListEl.querySelectorAll(".fp-row").length === 3, "打开点文件后应显示 3 行");
      view.dots = false;
      view.sort = "name";
      renderList(remoteListEl, remote, "remote");

      // ③ 多选：单击单选、Ctrl 追加、Shift 连选；选中条只在有选中时出现
      const rowOf = (p) => [...remoteListEl.querySelectorAll(".fp-row")].find((r) => r.dataset.path === p);
      rowOf("/upload/a.txt").dispatchEvent(new MouseEvent("click", { bubbles: true }));
      ok(sel.remote.size === 1 && sel.remote.has("/upload/a.txt"), `单击应选中 a.txt：${[...sel.remote]}`);
      ok(!document.getElementById("remote-sel").hidden, "有选中时动作条应露出");
      rowOf("/upload/dir").dispatchEvent(new MouseEvent("click", { bubbles: true, ctrlKey: true }));
      ok(sel.remote.size === 2, `Ctrl 点击应追加：${sel.remote.size}`);
      ok(document.getElementById("remote-sel").querySelector(".n b").textContent === "2", "动作条应写 2 项");
      // 混着目录时按钮要把目录数出来：现在是"整棵递归"，不再只说文件
      ok(
        document.getElementById("remote-download").textContent.includes("含 1 个目录"),
        `按钮应写出目录数：${document.getElementById("remote-download").textContent}`
      );

      // ④ 批量下载：只传文件，目录留在原地
      calls.length = 0;
      await downloadSelection();
      ok(calls.length === 2, `2 项应下发 2 条（文件 + 目录递归）：${calls.map((c) => c.cmd)}`);
      ok(calls.some((c) => c.cmd === "sftp_download" && c.args.remote === "/upload/a.txt"), "文件应走单文件下载");
      ok(
        calls.some((c) => c.cmd === "sftp_download_dir" && c.args.remote === "/upload/dir"),
        `目录应走递归下载：${calls.map((c) => c.cmd)}`
      );

      // ⑤ 拖放进来的路径：文件上传、目录跳过，远端路径按当前目录拼
      calls.length = 0;
      sel.local.clear();
      await loadLocal("C:\\tmp");
      await handleDroppedPaths(["C:\\tmp\\b.txt", "C:\\tmp\\sub"]);
      const ups = calls.filter((c) => c.cmd === "sftp_upload" || c.cmd === "sftp_upload_dir");
      ok(ups.length === 2, `拖进来的文件与目录都应传：${calls.map((c) => c.cmd)}`);
      ok(
        ups.some((c) => c.cmd === "sftp_upload" && c.args.remote === "/upload/b.txt" && c.args.local === "C:\\tmp\\b.txt"),
        "文件应按当前远端目录拼路径"
      );
      ok(
        ups.some((c) => c.cmd === "sftp_upload_dir" && c.args.local === "C:\\tmp\\sub"),
        `目录应走递归上传：${calls.map((c) => c.cmd)}`
      );

      // ⑥ 失败的行：落红条 + 写重试，点一下会真的再传一次
      calls.length = 0;
      transferRow("b.txt", "up", () => uploadEntries([{ local: "C:\\tmp\\b.txt", name: "b.txt" }]));
      finishTransfer("b.txt", "up", null);
      const failedRow = transferRows.get("up:b.txt");
      ok(failedRow?.dataset.failed === "1", "失败的行应打上失败标记");
      ok(failedRow?.querySelector(".meta").textContent.includes("重试"), `失败文案应提示重试：${failedRow?.querySelector(".meta").textContent}`);
      failedRow.dispatchEvent(new MouseEvent("click", { bubbles: true }));
      await new Promise((r) => setTimeout(r, 60));
      ok(calls.some((c) => c.cmd === "sftp_upload"), "点失败行应重跑那次上传");

      // ⑦ 覆盖确认：远端已有同名时先问一句，用户拒绝就一条都不传
      calls.length = 0;
      window.confirm = () => false;
      await uploadEntries([{ local: "C:\\tmp\\a.txt", name: "a.txt" }]);
      ok(calls.length === 0, "拒绝对话框后不该有上传");
      window.confirm = () => true;
      await uploadEntries([{ local: "C:\\tmp\\a.txt", name: "a.txt" }]);
      ok(calls.length === 1, `同意后应传一条：${calls.length}`);

      // ⑧ 列头跟行共用同一套网格；过滤框就地收窄列表，Esc 清空还原
      const headEl = document.querySelector('.fp-head[data-side="remote"]');
      const rowEl = remoteListEl.querySelector(".fp-row");
      ok(!!headEl, "远端块应有列头");
      ok(
        headEl && rowEl &&
          getComputedStyle(headEl).gridTemplateColumns ===
            getComputedStyle(rowEl).gridTemplateColumns,
        "列头应与行共用同一网格"
      );
      const filterBox = document.getElementById("remote-filter");
      const beforeCount = remoteListEl.querySelectorAll(".fp-row").length;
      filterBox.value = "a.t";
      filterBox.dispatchEvent(new Event("input", { bubbles: true }));
      const narrowed = remoteListEl.querySelectorAll(".fp-row").length;
      ok(narrowed > 0 && narrowed < beforeCount, `过滤「a.t」应收窄列表：${beforeCount} → ${narrowed}`);
      filterBox.value = "*.txt";
      filterBox.dispatchEvent(new Event("input", { bubbles: true }));
      const masked = remoteListEl.querySelectorAll(".fp-row").length;
      ok(masked === 1, `掩码「*.txt」应只留 a.txt：${masked} 行`);
      ok(
        twinDiff(
          { name: "a.txt", size: 5, modified: 1, is_dir: false },
          "remote",
          [{ name: "a.txt", size: 6, modified: 1, is_dir: false }]
        ) === "大小不同",
        "同名同类型但大小不同，应标大小不同"
      );
      ok(
        twinDiff(
          { name: "a.txt", size: 5, modified: 1, is_dir: false },
          "remote",
          [{ name: "a.txt", size: 5, modified: 2, is_dir: false }]
        ) === "",
        "大小与时间都在容差内，不应标差异"
      );
      filterBox.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
      ok(
        remoteListEl.querySelectorAll(".fp-row").length === beforeCount && filterBox.value === "",
        `Esc 应清空过滤并还原列表：${remoteListEl.querySelectorAll(".fp-row").length}/${beforeCount}`
      );

      // ⑨ 本地栏也能建目录、能删：这两个原来只有远端有，本地栏等于只能看
      calls.length = 0;
      await newLocalDir("newdir");
      ok(calls.some((c) => c.cmd === "local_mkdir"), `本地新建应下发 local_mkdir：${calls.map((c) => c.cmd)}`);
      calls.length = 0;
      await removeLocal({ path: "C:\\tmp\\b.txt", name: "b.txt", is_dir: false });
      ok(calls.some((c) => c.cmd === "local_remove"), `本地删除应下发 local_remove：${calls.map((c) => c.cmd)}`);

      // ⑩ 面包屑：段能点、当前段不打点、点空白进输入态
      await loadRemote("/upload");
      await loadLocal("C:\\tmp");
      const rCrumbs = [...document.querySelectorAll("#remote-crumbs .fp-crumb")];
      ok(rCrumbs.length === 2, `远端面包屑应是 / 与 upload 两段：${rCrumbs.length}`);
      ok(rCrumbs[0]?.textContent === "/" && rCrumbs[1]?.textContent === "upload", `远端段名不对：${rCrumbs.map((c) => c.textContent)}`);
      ok(rCrumbs[1]?.classList.contains("on"), "当前段应标成 on");
      ok(remotePathEl.hidden !== true && getComputedStyle(remotePathEl).display === "none", "不在编辑态时输入框应藏起来");
      rCrumbs[0].dispatchEvent(new MouseEvent("click", { bubbles: true }));
      await new Promise((r) => setTimeout(r, 30));
      ok(remotePath === "/", `点根段应跳到 /：${remotePath}`);
      document.getElementById("remote-where").dispatchEvent(new MouseEvent("click", { bubbles: true }));
      ok(getComputedStyle(remotePathEl).display !== "none", "点面包屑空白应切成输入态");
      endPathEdit("remote");
      const lCrumbs = [...document.querySelectorAll("#local-crumbs .fp-crumb")];
      ok(lCrumbs.length === 2 && lCrumbs[1].textContent === "tmp", `本地面包屑应是 C: 与 tmp：${lCrumbs.map((c) => c.textContent)}`);

      // ⑪ 浏览…：走应用内目录选择器，不再拉 Windows 原生对话框
      calls.length = 0;
      document.getElementById("local-browse").dispatchEvent(new MouseEvent("click", { bubbles: true }));
      await new Promise((r) => setTimeout(r, 90));
      ok(dirPickModal.classList.contains("open"), "浏览…应打开应用内目录选择器");
      ok(dirPick.side === "local", `浏览…应落在本地一侧：${dirPick.side}`);
      ok(dirPickList.querySelectorAll(".dp-row").length === 1, "本地选择器只列目录");
      ok(!calls.some((c) => c.cmd === "local_pick_dir"), `不该再调原生对话框：${calls.map((c) => c.cmd)}`);
      closeDirPick();

      // ⑫ 整目录完成文案说"几个文件"，不说成字节；取消钮在空闲时是禁用的
      transferRow("sub", "up", () => uploadEntries([{ local: "C:\\tmp\\sub", name: "sub", isDir: true }]));
      finishTransfer("sub", "up", 3, "files");
      ok(
        transferRows.get("up:sub")?.querySelector(".meta").textContent.includes("3 个文件"),
        `目录完成文案应是 3 个文件：${transferRows.get("up:sub")?.querySelector(".meta").textContent}`
      );
      ok(document.getElementById("transfer-stop").disabled === true, "空闲时取消钮应禁用");

      seen.mode = chip.textContent;
      seen.pick = sel.remote.size;
      seen.ups = ups.length;
      seen.filter = `${beforeCount}->${narrowed}`;
      seen.crumbs = rCrumbs.length;
      seen.dirup = ups.filter((c) => c.cmd === "sftp_upload_dir").length;
    } catch (err) {
      fails.push(`核文件面板时抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      window.confirm = realConfirm;
      fakeInvoke = prevFake;
      sessionId = prevSid;
      view.sort = prevView.sort;
      view.dots = prevView.dots;
      saveView();
    }
    document.title = fails.length
      ? `FILES-SELFTEST-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
      : `FILES-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// 带 #chmod-test 核权限面板：权限串→八进制、勾选互推、输入八进制回显、批量提交。
if (location.hash === "#chmod-test") {
  (async () => {
    const fails = [];
    const ok = (cond, msg) => { if (!cond) fails.push(msg); };
    const seen = {};
    const prevSid = sessionId;
    const prevFake = fakeInvoke;
    const prevPath = remotePath;
    const prevSel = new Set(sel.remote);
    const calls = [];
    try {
      fakeInvoke = async (cmd, args) => {
        if (cmd === "sftp_chmod") {
          calls.push({ cmd, args });
          return args.paths.length;
        }
        if (cmd === "sftp_list") return [];
        throw new Error(`未预期的命令 ${cmd}`);
      };
      sessionId = 7;
      remotePath = "/upload";
      const file = { path: "/upload/a.txt", name: "a.txt", is_dir: false, perm: "-rw-r--r--" };
      const dir = { path: "/upload/dir", name: "dir", is_dir: true, perm: "drwxr-xr-x" };

      ok(modeFromPerm(file.perm, false) === 0o644, `0644 解析错：${modeFromPerm(file.perm, false)}`);
      ok(modeFromPerm(dir.perm, true) === 0o755, `0755 解析错：${modeFromPerm(dir.perm, true)}`);
      ok(modeFromPerm("—", false) === 0o644, "缺权限串时文件应回 0644");
      ok(modeFromPerm("—", true) === 0o755, "缺权限串时目录应回 0755");
      ok(permFromMode(0o755) === "rwxr-xr-x", `rwx 串回显错：${permFromMode(0o755)}`);

      sel.remote.clear();
      sel.remote.add(file.path);
      rowMenu({ preventDefault() {}, clientX: 40, clientY: 40 }, file, "remote", remoteListEl);
      const labels = [...ctxMenu.querySelectorAll(".ctx-item")].map((x) => x.textContent.trim());
      ok(labels.some((x) => x.startsWith("权限")), `远端右键应有「权限」：${labels.join(" / ")}`);
      hideCtx(false);

      openChmod(file, false);
      ok(chmodModal.classList.contains("open"), "单选打开时面板应显示");
      ok(chmodOctal.value === "644", `单选应预填 644：${chmodOctal.value}`);
      ok(chmodPreview.textContent === "rw-r--r--", `预览应是 rw-r--r--：${chmodPreview.textContent}`);

      const ownerX = chmodChecks.find((cb) => cb.dataset.bit === "100");
      ownerX.click();
      ok(chmodOctal.value === "744", `勾上所有者执行应变 744：${chmodOctal.value}`);
      ok(chmodPreview.textContent === "rwxr--r--", `预览应同步：${chmodPreview.textContent}`);

      chmodOctal.value = "755";
      chmodOctal.dispatchEvent(new Event("input", { bubbles: true }));
      ok(chmodModeFromChecks() === 0o755, `八进制输入应反推勾选：${chmodModeFromChecks()}`);
      ok(chmodPreview.textContent === "rwxr-xr-x", `八进制输入应刷新预览：${chmodPreview.textContent}`);

      await applyChmod();
      ok(calls.length === 1, `应提交一次 sftp_chmod：${calls.length}`);
      ok(calls[0]?.args?.mode === 0o755, `提交模式应是 0755：${calls[0]?.args?.mode}`);
      ok(calls[0]?.args?.paths?.length === 1, "单条路径应原样提交");
      ok(!chmodModal.classList.contains("open"), "提交后面板应关闭");

      sel.remote.clear();
      sel.remote.add(file.path);
      sel.remote.add(dir.path);
      openChmod(dir, true);
      ok(document.getElementById("chmod-target").textContent === "2 项 · 统一设置",
        `多选标题错：${document.getElementById("chmod-target").textContent}`);
      chmodOctal.value = "750";
      chmodOctal.dispatchEvent(new Event("input", { bubbles: true }));
      await applyChmod();
      ok(calls.length === 2, `批量应再提交一次：${calls.length}`);
      ok(calls[1]?.args?.paths?.length === 2, `批量应带两条路径：${calls[1]?.args?.paths?.length}`);
      ok(calls[1]?.args?.mode === 0o750, `批量模式应是 0750：${calls[1]?.args?.mode}`);
      seen.single = calls[0].args.mode;
      seen.multi = calls[1].args.paths.length;
    } catch (err) {
      fails.push(`核权限面板时抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      fakeInvoke = prevFake;
      sessionId = prevSid;
      remotePath = prevPath;
      sel.remote = prevSel;
      closeChmod();
    }
    document.title = fails.length
      ? `CHMOD-SELFTEST-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
      : `CHMOD-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// 带 #bookmark-test 核站点书签与最近目录：按 host:port 分桶、去重、上限、菜单与星标状态。
if (location.hash === "#bookmark-test") {
  (async () => {
    const fails = [];
    const ok = (cond, msg) => { if (!cond) fails.push(msg); };
    const seen = {};
    const tab = activeTab();
    const prevSid = sessionId;
    const prevFake = fakeInvoke;
    const prevPath = remotePath;
    const prevSpec = tab?.spec;
    const prevStore = localStorage.getItem(BOOKMARK_STORE_KEY);
    try {
      fakeInvoke = async (cmd, args) => {
        if (cmd === "sftp_list") return [];
        throw new Error(`未预期的命令 ${cmd}`);
      };
      if (tab) tab.spec = { host: "10.0.0.2", port: 2222, user: "root", auth: "password", keyfile: null };
      sessionId = 7;
      remotePath = null;
      localStorage.removeItem(BOOKMARK_STORE_KEY);
      const key = bookmarkSiteKey();
      ok(key === "root@10.0.0.2:2222", `站点钥匙应带端口：${key}`);

      await loadRemote("/srv/portio");
      ok(remotePath === "/srv/portio", `loadRemote 应落到 /srv/portio：${remotePath}`);
      ok(siteBookmarks(key).recent[0] === "/srv/portio", "首次列目录应进最近目录");
      const star = document.getElementById("btn-remote-fav");
      ok(star.disabled === false, "连上后星标应可用");
      ok(!star.classList.contains("on"), "未收藏时星标不应点亮");

      toggleBookmark("/srv/portio");
      ok(isBookmarked("/srv/portio", key), "收藏后应能在本站点查回");
      ok(star.classList.contains("on"), "收藏当前目录后星标应点亮");
      ok(star.getAttribute("aria-pressed") === "true", "星标 aria-pressed 应同步");

      await loadRemote("/etc/nginx");
      const rec = siteBookmarks(key);
      ok(rec.recent[0] === "/etc/nginx" && rec.recent[1] === "/srv/portio", `最近目录应按最近在前：${JSON.stringify(rec.recent)}`);
      ok(!star.classList.contains("on"), "切到未收藏目录后星标应熄灭");
      toggleBookmark("/etc/nginx");
      toggleBookmark("/etc/nginx");
      ok(!isBookmarked("/etc/nginx", key), "再点一次应取消收藏");

      for (let i = 0; i < 8; i++) toggleBookmark(`/bulk/${i}`);
      ok(siteBookmarks(key).fav.length === BOOKMARK_MAX, `收藏应封顶 ${BOOKMARK_MAX}：${siteBookmarks(key).fav.length}`);

      openBookmarkMenu(star);
      const heads = [...ctxMenu.querySelectorAll(".ctx-head")].map((x) => x.textContent);
      const rows = [...ctxMenu.querySelectorAll(".ctx-item")].map((x) => x.textContent.trim());
      ok(ctxMenu.classList.contains("open"), "书签菜单应打开");
      ok(heads.includes("书签") && heads.includes("最近目录"), `菜单应有两个分区：${heads.join(" / ")}`);
      ok(rows.some((x) => x.startsWith("收藏当前目录")), `当前目录未收藏时应显示收藏项：${rows.join(" / ")}`);
      ok(rows.some((x) => x.includes("/bulk/7")), "收藏项应带路径提示");
      hideCtx(false);
      seen.fav = siteBookmarks(key).fav.length;
      seen.recent = siteBookmarks(key).recent.length;

      clearRecentBookmarks();
      ok(siteBookmarks(key).recent.length === 0, "清空后最近目录应为空");

      sel.remote.clear();
      sel.remote.add("/srv/portio");
      rowMenu({ preventDefault() {}, clientX: 60, clientY: 60 }, {
        path: "/srv/portio", name: "portio", is_dir: true, perm: "drwxr-xr-x",
      }, "remote", remoteListEl);
      const dirRows = [...ctxMenu.querySelectorAll(".ctx-item")].map((x) => x.textContent.trim());
      ok(dirRows.some((x) => x.startsWith("收藏此目录") || x.startsWith("取消收藏此目录")), `目录右键应有收藏项：${dirRows.join(" / ")}`);
      hideCtx(false);

      sessionId = null;
      syncBookmarkButton();
      ok(star.disabled === true, "未连接时星标应禁用");
      seen.disabled = true;
    } catch (err) {
      fails.push(`核书签时抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      fakeInvoke = prevFake;
      sessionId = prevSid;
      remotePath = prevPath;
      if (tab) tab.spec = prevSpec;
      if (prevStore === null) localStorage.removeItem(BOOKMARK_STORE_KEY);
      else localStorage.setItem(BOOKMARK_STORE_KEY, prevStore);
      hideCtx(false);
      syncBookmarkButton();
    }
    document.title = fails.length
      ? `BOOKMARK-SELFTEST-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
      : `BOOKMARK-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// 带 #forward-test 核端口转发的表单/列表：三种类型的字段显隐、端口校验、未连接禁用。
// 不碰后端，只验界面这一层；真实隧道由 Rust 单测覆盖。
if (location.hash === "#forward-test") {
  (async () => {
    const fails = [];
    const ok = (cond, msg) => { if (!cond) fails.push(msg); };
    const seen = {};
    const prevSid = sessionId;
    const prevRules = forwardRules;
    try {
      sessionId = 1;
      syncForwardButton();
      forwardRules = [
        { id: 11, session_id: 1, kind: "local", bind_host: "127.0.0.1", bind_port: 8080, target_host: "db-01", target_port: 5432 },
        { id: 12, session_id: 1, kind: "remote", bind_host: "0.0.0.0", bind_port: 9000, target_host: "127.0.0.1", target_port: 3000 },
        { id: 13, session_id: 1, kind: "dynamic", bind_host: "127.0.0.1", bind_port: 1080, target_host: "", target_port: 0 },
      ];
      openForward(false);
      ok(forwardModal.classList.contains("open"), "转发面板应打开");
      ok(document.querySelectorAll(".fwd-item").length === 3, "应画出三条规则");
      ok(document.getElementById("forward-sub").textContent === "3 条运行中", "副标题应报运行条数");
      const descs = [...document.querySelectorAll(".fwd-desc")].map((x) => x.textContent);
      ok(descs.some((x) => x.includes("127.0.0.1:8080 → db-01:5432")), `本地转发描述不对：${descs.join(" / ")}`);
      ok(descs.some((x) => x.includes("远端 0.0.0.0:9000 → 本机 127.0.0.1:3000")), `远程转发描述不对：${descs.join(" / ")}`);
      ok(descs.some((x) => x.startsWith("SOCKS5 127.0.0.1:1080")), `动态转发描述不对：${descs.join(" / ")}`);

      setForwardKind("remote");
      ok(document.getElementById("fwd-bind-label").textContent === "远端监听地址", "远程类型应改监听标签");
      ok(document.getElementById("fwd-bind").value === "0.0.0.0", "远程类型默认监听 0.0.0.0");
      ok(document.getElementById("fwd-target-row").hidden === false, "远程类型仍要填目标");

      setForwardKind("dynamic");
      ok(document.getElementById("fwd-target-row").hidden === true, "动态类型应隐藏目标行");
      ok(document.getElementById("fwd-port").value === "1080", "动态类型默认 1080");
      ok(document.getElementById("fwd-bind-label").textContent === "本地监听地址", "动态类型监听在本机");

      setForwardKind("local");
      document.getElementById("fwd-bind").value = "127.0.0.1";
      document.getElementById("fwd-port").value = "8080";
      document.getElementById("fwd-target").value = "";
      document.getElementById("fwd-tport").value = "5432";
      ok(Boolean(forwardSpecFromForm().err), "目标为空应报错");
      document.getElementById("fwd-target").value = "db-01";
      const parsed = forwardSpecFromForm();
      ok(parsed.spec?.kind === "local" && parsed.spec?.target_port === 5432, "合法本地规则应能解析");
      document.getElementById("fwd-port").value = "70000";
      ok(Boolean(forwardSpecFromForm().err), "超范围监听端口应报错");

      const beforeEnter = forwardRules.length;
      document.getElementById("fwd-close").dispatchEvent(
        new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }),
      );
      ok(forwardRules.length === beforeEnter, "焦点在「关闭」上回车不应启动转发");

      ok(document.getElementById("btn-forward").disabled === false, "已连接时转发按钮应可用");
      sessionId = null;
      syncForwardButton();
      ok(document.getElementById("btn-forward").disabled === true, "未连接时转发按钮应禁用");
      seen.rules = document.querySelectorAll(".fwd-item").length;
      seen.kind = forwardKind;
      seen.disabled = true;
    } catch (err) {
      fails.push(`核转发时抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      sessionId = prevSid;
      forwardRules = prevRules;
      closeForward();
      syncForwardButton();
    }
    document.title = fails.length
      ? `FORWARD-SELFTEST-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
      : `FORWARD-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// 带 #drag-test 核栏间拖拽：越过阈值才起拖、对面整块亮起、松手把选中的条目交给对应传输函数。
 // 不连后端；只把 uploadEntries / downloadEntries 换成记录器，验界面到动作这一层。
if (location.hash === "#drag-test") {
  (async () => {
    const fails = [];
    const ok = (cond, msg) => { if (!cond) fails.push(msg); };
    const seen = {};
    const prev = {
      sid: sessionId,
      remotePath,
      localPath,
      remoteItems: viewItems.remote,
      localItems: viewItems.local,
      remoteSel: new Set(sel.remote),
      localSel: new Set(sel.local),
      up: uploadEntries,
      down: downloadEntries,
      filesFolded,
    };
    const pointer = (type, x, y, buttons) =>
      new PointerEvent(type, {
        bubbles: true,
        cancelable: true,
        pointerId: 1,
        pointerType: "mouse",
        button: type === "pointermove" ? -1 : 0,
        buttons,
        clientX: x,
        clientY: y,
      });
    const at = (row) => {
      const r = row.getBoundingClientRect();
      return { x: r.left + Math.min(90, r.width / 2), y: r.top + r.height / 2 };
    };
    const drag = async (fromRow, toBlock, side, box, count) => {
      const a = at(fromRow);
      fromRow.dispatchEvent(pointer("pointerdown", a.x, a.y, 1));
      window.dispatchEvent(pointer("pointermove", a.x + 10, a.y + 10, 1));
      const b = at(toBlock.querySelector(".fp-row") || toBlock);
      window.dispatchEvent(pointer("pointermove", b.x, b.y, 1));
      ok(document.getElementById("drag-ghost").style.display === "block", "起拖后应显示跟随角标");
      const drop = document.getElementById(`${side}-drop`);
      ok(drop.hidden === false, `拖到 ${side} 栏应显示落点提示`);
      ok(toBlock.classList.contains("drop-live"), `拖到 ${side} 栏应亮起整块`);
      ok(document.getElementById(`${side}-drop-path`).textContent === (side === "remote" ? remotePath : localPath), "落点提示应写目标目录");
      window.dispatchEvent(pointer("pointerup", b.x, b.y, 0));
      fromRow.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: a.x, clientY: a.y }));
      ok(sel[side].size === count, `拖完补的 click 不应改选中：${sel[side].size}`);
      await new Promise((r) => setTimeout(r, 0));
      ok(box.entry === (side === "remote" ? "up" : "down"), `松手应调用 ${side === "remote" ? "上传" : "下载"}`);
      ok(box.count === count, `应带走 ${count} 项：${box.count}`);
      ok(document.getElementById(`${side}-drop`).hidden === true, "松手后落点提示应收起");
      ok(toBlock.classList.contains("drop-live") === false, "松手后高亮应撤掉");
      ok(document.getElementById("drag-ghost").style.display === "none", "松手后角标应隐藏");
    };
    const collected = { entry: null, count: 0 };
    try {
      sessionId = 1;
      remotePath = "/srv/app";
      localPath = "C:\\work";
      const localEl = document.getElementById("local-list");
      const remoteEl = document.getElementById("remote-list");
      const remoteBlock = document.querySelector('.fp-block[data-side="remote"]');
      const localBlock = document.querySelector('.fp-block[data-side="local"]');
      renderList(localEl, [
        { name: "notes.txt", path: "C:\\work\\notes.txt", is_dir: false, size: 120, modified: 1700000000 },
        { name: "src", path: "C:\\work\\src", is_dir: true, size: 0, modified: 1700000000 },
      ], "local");
      renderList(remoteEl, [
        { name: "app.log", path: "/srv/app/app.log", is_dir: false, size: 900, modified: 1700000000, perm: "-rw-r--r--" },
        { name: "conf", path: "/srv/app/conf", is_dir: true, size: 0, modified: 1700000000, perm: "drwxr-xr-x" },
      ], "remote");
      sel.local.add("C:\\work\\notes.txt");
      sel.local.add("C:\\work\\src");
      paintSel(localEl, "local");
      sel.remote.add("/srv/app/app.log");
      sel.remote.add("/srv/app/conf");
      paintSel(remoteEl, "remote");

      uploadEntries = async (entries) => {
        collected.entry = "up";
        collected.count = entries.length;
      };
      // 面板 v5 起文件栏默认折叠：折叠态宽度是 0，行全贴在窗口右缘，第一个 pointermove
      // 就会撞上"拖出窗口"那条捷径（实测行宽 14px、x 顶到 1412 之外）。自检要验的是栏间拖拽，
      // 先把栏按真实用法展开——只改内存态（setFilesFoldUI 不写偏好），并临时关掉过渡让宽度立刻落定。
      const noTr = document.createElement("style");
      noTr.id = "drag-test-no-transition";
      noTr.textContent = "*,*::before,*::after{transition:none!important}";
      document.head.appendChild(noTr);
      setFilesFoldUI(false);
      await new Promise((r) => setTimeout(r, 0));
      await drag(localEl.querySelectorAll(".fp-row")[0], remoteBlock, "remote", collected, 2);

      downloadEntries = async (items) => {
        collected.entry = "down";
        collected.count = items.length;
      };
      await drag(remoteEl.querySelectorAll(".fp-row")[0], localBlock, "local", collected, 2);

      seen.drop = "pane";
    } catch (err) {
      fails.push(`核拖拽时抛了异常：${err && err.message ? err.message : err}`);
      if (err && err.stack) fails.push(`栈 ${String(err.stack).split("\n").slice(1, 3).join(" | ")}`);
    } finally {
      sessionId = prev.sid;
      remotePath = prev.remotePath;
      localPath = prev.localPath;
      viewItems.remote = prev.remoteItems;
      viewItems.local = prev.localItems;
      sel.remote = prev.remoteSel;
      sel.local = prev.localSel;
      uploadEntries = prev.up;
      downloadEntries = prev.down;
      endRowDrag(null, false);
      document.getElementById("drag-test-no-transition")?.remove();
      setFilesFoldUI(prev.filesFolded);
      renderList(document.getElementById("local-list"), prev.localItems, "local");
      renderList(document.getElementById("remote-list"), prev.remoteItems, "remote");
    }
    document.title = fails.length
      ? `DRAG-SELFTEST-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
      : `DRAG-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// 带 #dragout-test 核「本地栏拖到窗口边缘」交给原生拖源，以及拖回原栏时不重复上传。
if (location.hash === "#dragout-test") {
  (async () => {
    const fails = [];
    const ok = (cond, msg) => { if (!cond) fails.push(msg); };
    const seen = {};
    const prev = {
      sid: sessionId,
      remotePath,
      localPath,
      remoteItems: viewItems.remote,
      localItems: viewItems.local,
      localSel: new Set(sel.local),
      remoteSel: new Set(sel.remote),
      up: uploadEntries,
      fake: fakeInvoke,
      inv: invokeResult,
    };
    try {
      sessionId = 1;
      remotePath = "/srv/app";
      localPath = "C:\\work";
      const localEl = document.getElementById("local-list");
      const remoteEl = document.getElementById("remote-list");
      renderList(localEl, [
        { name: "notes.txt", path: "C:\\work\\notes.txt", is_dir: false, size: 120, modified: 1700000000 },
      ], "local");
      renderList(remoteEl, [
        { name: "app.log", path: "/srv/app/app.log", is_dir: false, size: 900, modified: 1700000000, perm: "-rw-r--r--" },
        { name: "conf", path: "/srv/app/conf", is_dir: true, size: 0, modified: 1700000000, perm: "drwxr-xr-x" },
      ], "remote");
      sel.local.add("C:\\work\\notes.txt");
      paintSel(localEl, "local");
      sel.remote.add("/srv/app/app.log");
      sel.remote.add("/srv/app/conf");
      paintSel(remoteEl, "remote");
      fakeInvoke = async (cmd) => (cmd === "local_stat" ? { is_dir: false } : null);
      let outArgs = null;
      let stageArgs = null;
      invokeResult = (cmd, args) => {
        if (cmd === "stage_remote_drag") {
          stageArgs = args;
          return Promise.resolve({ ok: true, val: ["C:\\Temp\\portio-drag-out\\0-app.log"] });
        }
        if (cmd === "drag_out") outArgs = args;
        return new Promise(() => {});
      };
      let upCount = 0;
      uploadEntries = async (entries) => { upCount = entries.length; };
      const row = localEl.querySelector(".fp-row");
      const a = row.getBoundingClientRect();
      const p = (type, x, y, buttons) =>
        new PointerEvent(type, {
          bubbles: true, cancelable: true, pointerId: 1, pointerType: "mouse",
          button: type === "pointermove" ? -1 : 0, buttons, clientX: x, clientY: y,
        });
      row.dispatchEvent(p("pointerdown", a.left + 40, a.top + a.height / 2, 1));
      window.dispatchEvent(p("pointermove", a.left + 60, a.top + a.height / 2 + 20, 1));
      window.dispatchEvent(p("pointermove", 2, 80, 1));
      await new Promise((r) => setTimeout(r, 0));
      ok(outArgs && outArgs.paths.length === 1 && outArgs.paths[0] === "C:\\work\\notes.txt", "到边缘应调 drag_out，且带走选中路径");
      ok(document.getElementById("drag-ghost").style.display === "none", "交给原生拖源后自绘角标应收起");
      seen.native = "drag_out";

      // 远端目录不直接拖出，先在本地层拦掉。
      stageArgs = null;
      sel.remote.clear();
      sel.remote.add("/srv/app/conf");
      paintSel(remoteEl, "remote");
      const rrow = [...remoteEl.querySelectorAll(".fp-row")].find((r) => r.dataset.path === "/srv/app/conf");
      const ra = rrow.getBoundingClientRect();
      rrow.dispatchEvent(p("pointerdown", ra.left + 40, ra.top + ra.height / 2, 1));
      window.dispatchEvent(p("pointermove", ra.left + 60, ra.top + ra.height / 2 + 20, 1));
      window.dispatchEvent(p("pointermove", 2, 80, 1));
      await new Promise((r) => setTimeout(r, 0));
      ok(stageArgs === null, "远端目录不应进暂存拖出");
      seen.remoteDir = "skip";

      // 远端文件：先 stage_remote_drag 落临时目录，再交给原生命令。
      sel.remote.clear();
      sel.remote.add("/srv/app/app.log");
      paintSel(remoteEl, "remote");
      const frow = [...remoteEl.querySelectorAll(".fp-row")].find((r) => r.dataset.path === "/srv/app/app.log");
      const fa = frow.getBoundingClientRect();
      frow.dispatchEvent(p("pointerdown", fa.left + 40, fa.top + fa.height / 2, 1));
      window.dispatchEvent(p("pointermove", fa.left + 60, fa.top + fa.height / 2 + 20, 1));
      window.dispatchEvent(p("pointermove", 2, 80, 1));
      await new Promise((r) => setTimeout(r, 0));
      ok(stageArgs && stageArgs.id === 1 && stageArgs.remotes.length === 1, "远端文件应先调 stage_remote_drag");
      ok(outArgs && outArgs.paths[0] === "C:\\Temp\\portio-drag-out\\0-app.log", "暂存后应把临时路径交给 drag_out");
      seen.remoteFile = "stage+out";

      const dpr = window.devicePixelRatio || 1;
      const lb = document.querySelector('.fp-block[data-side="local"]').getBoundingClientRect();
      const rb = document.querySelector('.fp-block[data-side="remote"]').getBoundingClientRect();
      nativeDragPaths = ["C:\\work\\notes.txt"];
      await handleDroppedPaths(["C:\\work\\notes.txt"], { x: (lb.left + 8) * dpr, y: (lb.top + 40) * dpr });
      ok(upCount === 0, "拖回本地原栏不应再上传");
      seen.selfLocal = "skip";
      await handleDroppedPaths(["C:\\work\\notes.txt"], { x: (rb.left + 8) * dpr, y: (rb.top + 40) * dpr });
      ok(upCount === 1, "拖回远端栏应照常上传");
      seen.selfRemote = "upload";
    } catch (err) {
      fails.push(`核拖出时抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      sessionId = prev.sid;
      remotePath = prev.remotePath;
      localPath = prev.localPath;
      viewItems.remote = prev.remoteItems;
      viewItems.local = prev.localItems;
      sel.local = prev.localSel;
      sel.remote = prev.remoteSel;
      uploadEntries = prev.up;
      fakeInvoke = prev.fake;
      invokeResult = prev.inv;
      nativeDragPaths = null;
      endRowDrag(null, false);
      renderList(document.getElementById("local-list"), prev.localItems, "local");
      renderList(document.getElementById("remote-list"), prev.remoteItems, "remote");
    }
    document.title = fails.length
      ? `DRAGOUT-SELFTEST-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
      : `DRAGOUT-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// 带 #preview-test 核只读预览：不改远端、不弹保存，切回编辑后照常可改可存。
if (location.hash === "#preview-test") {
  (async () => {
    const fails = [];
    const ok = (cond, msg) => { if (!cond) fails.push(msg); };
    const seen = {};
    const prev = { sid: sessionId, fake: fakeInvoke, path: editor.path, preview: editor.preview };
    try {
      sessionId = 1;
      fakeInvoke = async (cmd) =>
        cmd === "sftp_read_text" ? { text: "line one\nline two\n", size: 18 } : null;
      const item = { name: "app.conf", path: "/srv/app/app.conf", is_dir: false, size: 18 };
      await openPreview(item);
      ok(edEl.hidden === false, "预览应打开编辑器浮层");
      ok(edText.readOnly === true, "预览必须是只读");
      ok(edSave.hidden === true, "预览不应显示保存按钮");
      ok(edEdit.hidden === false, "预览应给一个切到编辑的入口");
      ok(edState.textContent === "只读预览", `预览状态应写只读预览：${edState.textContent}`);
      ok(edTip.textContent.includes("只读预览"), "预览页脚应说明只读");
      ok(edText.value === "line one\nline two\n", "预览应显示远端文本");
      seen.preview = "readonly";
      closeEditor();
      ok(edEl.hidden === true, "关掉预览应收起浮层");
      await openEditor(item);
      ok(edText.readOnly === false, "编辑模式应可改");
      ok(edSave.hidden === false, "编辑模式应显示保存按钮");
      ok(edEdit.hidden === true, "编辑模式应收起预览入口");
      ok(edState.textContent === "已保存", `刚打开的编辑器应为已保存：${edState.textContent}`);
      seen.edit = "editable";
      closeEditor();
    } catch (err) {
      fails.push(`核预览时抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      sessionId = prev.sid;
      fakeInvoke = prev.fake;
      editor.path = prev.path;
      editor.preview = prev.preview;
      closeEditor();
    }
    document.title = fails.length
      ? `PREVIEW-SELFTEST-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
      : `PREVIEW-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// 带 #sync-test 核同步计划面板：先比后动、冲突默认不勾、切方向清空旧结果。
if (location.hash === "#sync-test") {
  (async () => {
    const fails = [];
    const ok = (cond, msg) => { if (!cond) fails.push(msg); };
    const prev = { sid: sessionId, fake: fakeInvoke, lp: localPath, rp: remotePath };
    const seen = {};
    try {
      sessionId = 1;
      localPath = "C:\\tmp\\portio";
      remotePath = "/srv/portio";
      fakeInvoke = async (cmd, args) => {
        if (cmd === "sync_watch_start") {
          seen.guardArgs = args;
          return { running: true, stopping: false, uploaded: 0, bytes: 0, failed: 0, last_ms: 0, message: "正在建立本地基线…", local_root: args.local_root, remote_root: args.remote_root };
        }
        if (cmd === "sync_watch_status") {
          return { running: true, stopping: false, uploaded: 2, bytes: 64, failed: 0, last_ms: 1700000000000, message: "刚上传 sub/new.conf", local_root: localPath, remote_root: remotePath };
        }
        if (cmd === "sync_watch_stop") {
          return { running: false, stopping: false, uploaded: 2, bytes: 64, failed: 0, last_ms: 1700000000000, message: "守护上传已停止", local_root: localPath, remote_root: remotePath };
        }
        if (cmd !== "sync_scan") return null;
        seen.args = args;
        if (args.direction === "both") {
          return {
            direction: "both",
            local_root: args.local_root,
            remote_root: args.remote_root,
            entries: [
              { rel: "local-new.conf", is_dir: false, size: 10, src_modified: 300, dst_modified: null, dst_size: null, status: "new", action: "up" },
              { rel: "remote-new.conf", is_dir: false, size: 20, src_modified: 310, dst_modified: null, dst_size: null, status: "new", action: "down" },
              { rel: "both-newer.conf", is_dir: false, size: 30, src_modified: 400, dst_modified: 100, dst_size: 30, status: "update", action: "up" },
              { rel: "tie.conf", is_dir: false, size: 40, src_modified: 200, dst_modified: 200, dst_size: 50, status: "conflict", action: "" },
              { rel: "same.txt", is_dir: false, size: 10, src_modified: 100, dst_modified: 100, dst_size: 10, status: "same", action: "" },
            ],
            copy_files: 3,
            copy_bytes: 60,
            mkdirs: 0,
            conflicts: 1,
            same: 1,
            overwrite: false,
          };
        }
        return {
          direction: args.direction,
          local_root: args.local_root,
          remote_root: args.remote_root,
          entries: [
            { rel: "app.conf", is_dir: false, size: 2048, src_modified: 200, dst_modified: 100, dst_size: 1024, status: "update", action: "up" },
            { rel: "new.log", is_dir: false, size: 512, src_modified: 300, dst_modified: null, dst_size: null, status: "new", action: "up" },
            { rel: "old.conf", is_dir: false, size: 900, src_modified: 100, dst_modified: 500, dst_size: 900, status: "conflict", action: "" },
            { rel: "logs", is_dir: true, size: 0, src_modified: 100, dst_modified: null, dst_size: null, status: "mkdir", action: "up" },
            { rel: "same.txt", is_dir: false, size: 10, src_modified: 100, dst_modified: 100, dst_size: 10, status: "same", action: "" },
          ],
          copy_files: 2,
          copy_bytes: 2560,
          mkdirs: 1,
          conflicts: 1,
          same: 1,
          overwrite: false,
        };
      };
      await openSync();
      ok(syncModal.classList.contains("open"), "同步面板应打开");
      ok(seen.args && seen.args.local_root === localPath, "比较应带当前本地目录");
      ok(seen.args && seen.args.remote_root === remotePath, "比较应带当前远端目录");
      ok(seen.args && seen.args.direction === "up", "默认方向应为本地到远端");
      ok(syncListEl.querySelectorAll(".sync-row").length === 4, `列表应列 4 条动作（一致项不列）：${syncListEl.querySelectorAll(".sync-row").length}`);
      ok(syncStatsEl.textContent.includes("3 个动作"), `统计应写 3 个动作：${syncStatsEl.textContent}`);
      ok(syncStatsEl.textContent.includes("1 个冲突"), "统计应把冲突单独列出来");
      ok(syncStartEl.disabled === false, "有计划时开始按钮应可点");
      const row = [...syncListEl.querySelectorAll(".sync-row")].find((r) => r.textContent.includes("old.conf"));
      ok(row && row.querySelector(".st").textContent === "冲突", "目标端较新的文件应标冲突");
      const down = syncDirEl.querySelector('button[data-dir="down"]');
      down.click();
      ok(syncState.dir === "down", "点方向按钮应切到远端到本地");
      ok(syncStartEl.disabled === true, "切方向后旧计划应清空，开始按钮禁用");
      ok(syncStatsEl.textContent.includes("方向已切到"), "切方向后应提示重新比较");
      const both = syncDirEl.querySelector('button[data-dir="both"]');
      both.click();
      ok(syncState.dir === "both", "点双向按钮应切到双向合并");
      ok(syncOverwriteTitleEl.textContent === "冲突时本地优先", "双向时冲突选项应改为本地优先");
      await syncScan();
      ok(seen.args && seen.args.direction === "both", "双向比较应带 direction=both");
      ok(syncStatsEl.textContent.includes("↑ 2 · ↓ 1 个文件"), `双向统计应分列出上下行：${syncStatsEl.textContent}`);
      const downRow = [...syncListEl.querySelectorAll(".sync-row")].find((r) => r.textContent.includes("remote-new.conf"));
      ok(downRow && downRow.querySelector(".st").textContent.includes("↓ 新增"), "远端独有项应标下行新增");
      const upRow = [...syncListEl.querySelectorAll(".sync-row")].find((r) => r.textContent.includes("both-newer.conf"));
      ok(upRow && upRow.querySelector(".st").textContent.includes("↑ 更新"), "本地较新项应标上行更新");
      await syncGuardSet(true);
      ok(seen.guardArgs && seen.guardArgs.local_root === localPath, "守护上传应带当前本地目录");
      ok(syncGuardEl.checked === true, "开启后开关应勾上");
      ok(syncGuardLiveEl.hidden === false && syncGuardTextEl.textContent.includes("守护中"), `守护状态行应显示：${syncGuardTextEl.textContent}`);
      ok(document.getElementById("btn-files-sync").classList.contains("guarding"), "守护中文件栏同步按钮应有标记");
      await syncGuardSet(false);
      ok(syncGuardEl.checked === false, "停止后开关应弹起");
      ok(syncGuardTextEl.textContent.includes("已停止"), `停止后应写已停止：${syncGuardTextEl.textContent}`);
      syncGuardStopPolling();
      seen.ui = "both-ok";
      closeSync();
      ok(!syncModal.classList.contains("open"), "关闭应收起同步面板");
    } catch (err) {
      fails.push(`核同步面板时抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      closeSync();
      sessionId = prev.sid;
      fakeInvoke = prev.fake;
      localPath = prev.lp;
      remotePath = prev.rp;
    }
    document.title = fails.length
      ? `SYNC-SELFTEST-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
      : `SYNC-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// 带 #sync-demo / #sync-demo-light 摆同步面板定格，供截图核对。
if (location.hash.startsWith("#sync-demo")) {
  applyTheme(location.hash === "#sync-demo-light" ? "light" : "dark");
  sessionId = 1;
  localPath = "C:\\Users\\Tyler\\Deploy";
  remotePath = "/srv/app";
  syncState.dir = "both";
  for (const b of syncDirEl.querySelectorAll("button[data-dir]")) {
    b.setAttribute("aria-pressed", b.dataset.dir === "both" ? "true" : "false");
  }
  syncPaintOverwriteLabel();
  fakeInvoke = async (cmd) =>
    cmd === "sync_scan"
      ? {
          direction: "both",
          local_root: localPath,
          remote_root: remotePath,
          entries: [
            { rel: "app.conf", is_dir: false, size: 4096, src_modified: 200, dst_modified: 100, dst_size: 2048, status: "update", action: "up" },
            { rel: "dist/app.js", is_dir: false, size: 812345, src_modified: 300, dst_modified: null, dst_size: null, status: "new", action: "up" },
            { rel: "dist/index.html", is_dir: false, size: 10240, src_modified: 310, dst_modified: null, dst_size: null, status: "new", action: "up" },
            { rel: "remote-only.conf", is_dir: false, size: 5120, src_modified: 320, dst_modified: null, dst_size: null, status: "new", action: "down" },
            { rel: "remote-newer.md", is_dir: false, size: 2048, src_modified: 330, dst_modified: 150, dst_size: 2048, status: "update", action: "down" },
            { rel: "logs", is_dir: true, size: 0, src_modified: 100, dst_modified: null, dst_size: null, status: "mkdir", action: "up" },
            { rel: "logs/app.log", is_dir: false, size: 92000, src_modified: 90, dst_modified: 900, dst_size: 92000, status: "conflict", action: "" },
            { rel: "README.md", is_dir: false, size: 1200, src_modified: 100, dst_modified: 100, dst_size: 1200, status: "same", action: "" },
          ],
          copy_files: 5,
          copy_bytes: 833849,
          mkdirs: 1,
          conflicts: 1,
          same: 1,
          overwrite: false,
        }
      : null;
  if (location.hash === "#sync-demo-guard") {
    syncState.guard = {
      running: true,
      stopping: false,
      uploaded: 3,
      bytes: 92600,
      failed: 0,
      last_ms: 1700000000000,
      message: "刚上传 dist/app.js",
      local_root: localPath,
      remote_root: remotePath,
    };
  }
  openSync();
}

// 带 #preview-demo / #preview-demo-light 摆一个只读预览定格，供截图核对。
if (location.hash.startsWith("#preview-demo")) {
  applyTheme(location.hash === "#preview-demo-light" ? "light" : "dark");
  sessionId = 1;
  fakeInvoke = async (cmd) =>
    cmd === "sftp_read_text"
      ? {
          text: "# Portio 预览\nPort 22\nPermitRootLogin no\nPasswordAuthentication yes\n\n# 这份文件只读打开，改要走「编辑」\n",
          size: 180,
        }
      : null;
  openPreview({ name: "sshd_config", path: "/etc/ssh/sshd_config", is_dir: false, size: 180 });
}

// 带 #drag-demo / #drag-demo-light 摆一个拖拽中的定格：本地两行选中，角标停在远端栏上方。
if (location.hash.startsWith("#drag-demo")) {
  applyTheme(location.hash === "#drag-demo-light" ? "light" : "dark");
  sessionId = 1;
  remotePath = "/srv/app";
  localPath = "C:\\work";
  const localEl = document.getElementById("local-list");
  const remoteEl = document.getElementById("remote-list");
  renderList(localEl, [
    { name: "deploy.sh", path: "C:\\work\\deploy.sh", is_dir: false, size: 2140, modified: 1700000000 },
    { name: "app.conf", path: "C:\\work\\app.conf", is_dir: false, size: 880, modified: 1700000000 },
    { name: "logs", path: "C:\\work\\logs", is_dir: true, size: 0, modified: 1700000000 },
    { name: "README.md", path: "C:\\work\\README.md", is_dir: false, size: 4200, modified: 1700000000 },
  ], "local");
  renderList(remoteEl, [
    { name: "bin", path: "/srv/app/bin", is_dir: true, size: 0, modified: 1700000000, perm: "drwxr-xr-x" },
    { name: "conf", path: "/srv/app/conf", is_dir: true, size: 0, modified: 1700000000, perm: "drwxr-xr-x" },
    { name: "app.log", path: "/srv/app/app.log", is_dir: false, size: 920000, modified: 1700000000, perm: "-rw-r--r--" },
    { name: "release.toml", path: "/srv/app/release.toml", is_dir: false, size: 1640, modified: 1700000000, perm: "-rw-r--r--" },
  ], "remote");
  sel.local.clear();
  sel.local.add("C:\\work\\deploy.sh");
  sel.local.add("C:\\work\\app.conf");
  paintSel(localEl, "local");
  setTimeout(() => {
    const row = [...localEl.querySelectorAll(".fp-row")].find((r) => r.dataset.path === "C:\\work\\deploy.sh");
    const remoteBlock = document.querySelector('.fp-block[data-side="remote"]');
    if (!row || !remoteBlock) return;
    const a = row.getBoundingClientRect();
    const b = remoteBlock.getBoundingClientRect();
    const px = b.left + b.width / 2;
    const py = b.top + b.height / 2;
    row.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, pointerId: 1, pointerType: "mouse", button: 0, buttons: 1, clientX: a.left + 60, clientY: a.top + a.height / 2 }));
    window.dispatchEvent(new PointerEvent("pointermove", { bubbles: true, cancelable: true, pointerId: 1, pointerType: "mouse", buttons: 1, clientX: a.left + 90, clientY: a.top + a.height / 2 }));
    window.dispatchEvent(new PointerEvent("pointermove", { bubbles: true, cancelable: true, pointerId: 1, pointerType: "mouse", buttons: 1, clientX: px, clientY: py }));
  }, 220);
}


// 带 #queue-pool-test 核并发池：4 条同时开跑、暂停时一条都不新开、放开后补齐。
// 不碰后端，只喂假任务，专盯调度这一层的槽位与暂停开关。
if (location.hash === "#queue-pool-test") {
  (async () => {
    const fails = [];
    const ok = (cond, msg) => { if (!cond) fails.push(msg); };
    const seen = {};
    const prevConc = queueConcurrency;
    const before = { paused: xferPaused, abort: abortQueue };
    const done = (name) => {
      transferRows.get(`up:${name}`)?.remove();
      transferRows.delete(`up:${name}`);
      syncTransferCount();
    };
    try {
      queueConcurrency = 4;
      xferPaused = false;
      abortQueue = false;
      let active = 0;
      let peak = 0;
      const make = (i, ms) =>
        enqueueTask({
          name: `pool-${i}`,
          dir: "up",
          run: async () => {
            active += 1;
            peak = Math.max(peak, active);
            await new Promise((r) => setTimeout(r, ms));
            active -= 1;
            return 1;
          },
        });
      const first = await Promise.all([make(1, 80), make(2, 80), make(3, 80), make(4, 80), make(5, 30)]);
      seen.peak = peak;
      seen.first = first.reduce((a, b) => a + b, 0);
      ok(peak === 4, `4 条并发应同时在跑：峰值 ${peak}`);
      ok(seen.first === 5, `5 条任务都应完成：${seen.first}`);

      queueConcurrency = 1;
      xferPaused = true;
      let started = 0;
      const p1 = enqueueTask({ name: "pool-p1", dir: "up", run: async () => { started += 1; return 1; } });
      const p2 = enqueueTask({ name: "pool-p2", dir: "up", run: async () => { started += 1; return 1; } });
      await new Promise((r) => setTimeout(r, 20));
      ok(started === 0, `暂停时不应新开任务：已开 ${started}`);
      toggleQueuePause();
      await Promise.all([p1, p2]);
      seen.afterResume = started;
      ok(started === 2, `放开后两条都应跑：${started}`);
      ok(document.getElementById("transfer-pause").disabled === true, "队列空了暂停钮应禁用");
      for (const n of ["pool-1", "pool-2", "pool-3", "pool-4", "pool-5", "pool-p1", "pool-p2"]) done(n);
    } catch (err) {
      fails.push(`核并发池时抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      queueConcurrency = prevConc;
      xferPaused = before.paused;
      abortQueue = before.abort;
      syncQueueControls();
    }
    document.title = fails.length
      ? `QUEUE-POOL-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
      : `QUEUE-POOL-OK ${JSON.stringify(seen)}`;
  })();
}

// 带 #transfer-test 核一遍传输队列：空态那句必须随第一行消失，计数 / 百分比 / 完成 / 排队文案
// 必须跟着真状态走。这条是给「三条在跑了抽屉顶上还挂着一句『空』」那个 Bug 立的桩。
if (location.hash === "#transfer-test") {
  const fails = [];
  const ok = (cond, msg) => { if (!cond) fails.push(msg); };
  const seen = {};
  const kill = document.createElement("style");
  kill.textContent = "*,*::before,*::after{transition:none!important;animation:none!important}";
  document.head.appendChild(kill);
  const body = document.querySelector(".drawer-body");
  const emptyOf = () => body.querySelector(".drawer-empty");
  const barOf = (row) => row.querySelector(".bar i").style.width;
  try {
    // ① 空队列：一句空态提示，零行
    ok(!!emptyOf(), "空队列时应留着那句空态提示");
    ok(transferRows.size === 0, `空队列时行数应是 0：${transferRows.size}`);

    // ② 第一行出现 → 空态提示必须当场消失
    transferRow("site-2026-11-20.tar.gz", "down");
    ok(!emptyOf(), "队列里有行了，空态提示还挂着");
    ok(transferRows.size === 1, `塞了一条后行数应是 1：${transferRows.size}`);

    // ③ 进度：百分比与总量都写到行尾
    updateTransfer({ dir: "down", name: "site-2026-11-20.tar.gz", done: 45_600_000, total: 106_000_000 });
    const first = transferRows.get("down:site-2026-11-20.tar.gz");
    ok(barOf(first) === "43%", `45600000/106000000 应算成 43%：${barOf(first)}`);
    ok(
      first.querySelector(".meta").textContent === "43% · 101 MB",
      `行尾应是「43% · 101 MB」：${JSON.stringify(first.querySelector(".meta").textContent)}`
    );
    // ③a 材质：6px 包边胶囊，横跨名称与元信息两列；填充按 43% 落在胶囊内，行高不许被撑大
    const barBox = first.querySelector(".bar");
    const fill = barBox.querySelector("i");
    const barCS = getComputedStyle(barBox);
    const rowBox = first.getBoundingClientRect();
    const bb = barBox.getBoundingClientRect();
    const fb = fill.getBoundingClientRect();
    const rowH = parseFloat(getComputedStyle(root).getPropertyValue("--row"));
    ok(Math.round(rowBox.height) === Math.round(rowH), `传输行高应仍是 ${rowH}px：${rowBox.height}`);
    ok(Math.round(bb.height) === 6, `进度胶囊外高应是 6px：${bb.height}`);
    ok(barCS.borderTopWidth === "1px" && barCS.borderTopStyle === "solid", "进度胶囊应有一圈 1px 包边");
    ok(parseFloat(barCS.borderTopLeftRadius) >= 999, `进度胶囊应是全圆角：${barCS.borderTopLeftRadius}`);
    ok(bb.width >= rowBox.width * 0.7, `进度胶囊应横跨名称列，宽度占比不足：${bb.width}/${rowBox.width}`);
    ok(Math.round(fb.height) === 4, `胶囊内填充高应是 4px（6px 减上下包边）：${fb.height}`);
    ok(Math.abs(fb.width / barBox.clientWidth - 0.43) <= 0.02, `胶囊内填充应占 43%：${fb.width}/${barBox.clientWidth}`);

    // ③b 传到一半断了：进度要留着、文案要写「接着传」——续传不是从头再来
    transferRow("big-2026.iso", "down");
    updateTransfer({ dir: "down", name: "big-2026.iso", done: 30_000_000, total: 100_000_000 });
    finishTransfer("big-2026.iso", "down", null);
    const failRow = transferRows.get("down:big-2026.iso");
    ok(
      failRow.querySelector(".meta").textContent.includes("接着传"),
      `断了的行要说明会接着传：${JSON.stringify(failRow.querySelector(".meta").textContent)}`
    );
    ok(barOf(failRow) === "30%", `断了的行进度条应停在 30%：${barOf(failRow)}`);
    ok(failRow.dataset.failed === "1", "断了的行必须能点着重试");
    failRow.remove();
    transferRows.delete("down:big-2026.iso");

    // ④ 再塞一条完成的、一条排队的：计数、文案、行数三处都要对
    transferRow("release-notes.md", "up");
    finishTransfer("release-notes.md", "up", 6144);
    transferRow("photos-2026.zip", "up");
    ok(transferRows.size === 3, `三条之后行数应是 3：${transferRows.size}`);
    ok(body.querySelectorAll(".tr").length === 3, `抽屉正文里应有 3 条 .tr：${body.querySelectorAll(".tr").length}`);
    ok(
      document.querySelector(".drawer .num").textContent === "3",
      `标题条计数应是 3：${document.querySelector(".drawer .num").textContent}`
    );
    ok(!emptyOf(), "三条都在跑了，空态提示还挂着");
    const doneRow = transferRows.get("up:release-notes.md");
    ok(barOf(doneRow) === "100%", `完成的那条进度条应满格：${barOf(doneRow)}`);
    ok(
      doneRow.querySelector(".meta").textContent === "完成 · 6.0 KB",
      `完成那行的文案应是「完成 · 6.0 KB」：${JSON.stringify(doneRow.querySelector(".meta").textContent)}`
    );
    const qRow = transferRows.get("up:photos-2026.zip");
    ok(qRow.querySelector(".meta").textContent === "排队", `还没开始的那行应写排队：${qRow.querySelector(".meta").textContent}`);

    // ⑤ 几何：三行都在抽屉里，右缘不许越出抽屉
    const drawerBox = document.getElementById("drawer").getBoundingClientRect();
    { const pane = document.querySelector(".split > .pane.files");
      const pr = pane.getBoundingClientRect();
      const cs = getComputedStyle(pane);
      seen.geo = `${Math.round(pr.left)}|${Math.round(pr.right)}|${Math.round(pr.width)}|${cs.position}|${cs.transform}|${cs.opacity}`;
    }
    ok(drawerBox.width > 0 && drawerBox.height > 0, "抽屉本身没有尺寸，界面塌了");
    for (const [key, el] of transferRows) {
      const b = el.getBoundingClientRect();
      ok(b.width > 0 && b.height > 0, `传输行 \`${key}\` 没有尺寸`);
      ok(b.right <= drawerBox.right + 0.5, `传输行 \`${key}\` 右缘越出抽屉：${b.right} > ${drawerBox.right}`);
    }
    // ⑥ 收放手势与会话栏 / 文件面板同构：双击横向把手收起、单击贴边把手还原、Ctrl+Alt+D 切换
    const drawerT = document.getElementById("drawer");
    const gutterH = document.getElementById("gutter-drawer");
    const drawerVar = () => parseFloat(getComputedStyle(root).getPropertyValue("--drawer")) || DEFAULT_DRAWER;
    ok(!drawerT.classList.contains("collapsed"), "开场抽屉应是展开态");
    gutterH.dispatchEvent(new MouseEvent("dblclick", { bubbles: true }));
    ok(drawerT.classList.contains("collapsed"), "双击横向把手应收起传输队列");
    ok(Math.round(drawerVar()) === PREF.drawer.min, `收起后高度应落到一行高 ${PREF.drawer.min}：${drawerVar()}`);
    gutterH.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    ok(!drawerT.classList.contains("collapsed"), "单击贴边把手应还原传输队列");
    ok(drawerVar() >= 120, `还原后高度应回到 ≥120：${drawerVar()}`);
    window.dispatchEvent(new KeyboardEvent("keydown", { ctrlKey: true, altKey: true, key: "d", bubbles: true }));
    ok(drawerT.classList.contains("collapsed"), "Ctrl+Alt+D 应收起传输队列");
    window.dispatchEvent(new KeyboardEvent("keydown", { ctrlKey: true, altKey: true, key: "d", bubbles: true }));
    ok(!drawerT.classList.contains("collapsed"), "再按 Ctrl+Alt+D 应展开传输队列");

    seen.rows = transferRows.size;
    seen.num = document.querySelector(".drawer .num").textContent;
    seen.bar = barOf(first);
    seen.empty = !!emptyOf();
  } catch (err) {
    fails.push(`核传输队列的过程抛了异常：${err && err.message ? err.message : err}`);
  }
  kill.remove();
  document.title = fails.length
    ? `TRANSFER-SELFTEST-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
    : `TRANSFER-SELFTEST-OK ${JSON.stringify(seen)}`;
}

// 带 #net-fail-test 核一遍"后端出错时界面有没有话说"：列目录失败要在块里留一句、
// 传输失败要落成「失败」红条而不是永远「排队」、错因一律翻成人话。这条给的是
// 「列目录与上传下载绕过统一错误处理，出事了界面一声不响」那个 Bug 立的桩。
if (location.hash === "#net-fail-test") {
  (async () => {
    const fails = [];
    const ok = (cond, msg) => {
      if (!cond) fails.push(msg);
    };
    const seen = {};
    const toastEl = document.getElementById("toast");
    const tgBefore = [...toastEl.children];
    // toast 是一条条叠着排的（同时最多几条），要核的是最新那一条
    const lastToast = () => {
      const kids = [...toastEl.children];
      return kids.length ? kids[kids.length - 1].textContent : "";
    };
    const prevSid = sessionId;
    const prevRemotePath = remotePath;
    const prevRemoteHtml = remoteListEl.innerHTML;
    const prevLocalHtml = localListEl.innerHTML;
    const drawerBody = document.querySelector(".drawer-body");
    const failRows = [];
    try {
      // ① 错因翻译：四类最常见的回包都要说清"发生了什么 + 下一步"，认不出的保留原文并带上命令名
      const cases = [
        ["No such file or directory", "路径不存在："],
        ["Permission denied", "权限不足："],
        ["Connection refused", "连接被拒绝："],
        ["remote disk full: no space left on device", "远端磁盘已满："],
      ];
      for (const [raw, want] of cases) {
        const got = explainError("sftp_list", raw);
        ok(got.startsWith(want), `「${raw}」应翻成「${want}…」：${got}`);
      }
      const odd = explainError("sftp_list", "EOF while reading");
      ok(odd.startsWith("sftp_list 失败：") && odd.includes("EOF while reading"), `认不出的错应保留原文并带命令名：${odd}`);

      // ② 造一个会抛错的后端：无头页里没有真后端，这手不塞替身就永远跑不到
      fakeInvoke = async (cmd) => {
        if (cmd === "sftp_list") throw new Error("No such file or directory");
        if (cmd === "local_list") throw new Error("Permission denied");
        if (cmd === "sftp_download") throw new Error("no space left on device");
        if (cmd === "sftp_upload") throw new Error("timed out");
        return null;
      };
      sessionId = 4242;

      // ③ 远端列目录失败：一句话要在块里，路径条不许被写成一个打错的路径，进程不许抛
      const pathBefore = document.getElementById("files-path").textContent;
      let threw = null;
      try {
        await loadRemote("/nope");
      } catch (err) {
        threw = err && err.message ? err.message : String(err);
      }
      ok(threw === null, `列目录失败不该抛出去：${threw}`);
      ok(remoteListEl.textContent.includes("列目录失败"), `远端块应留一句失败说明：${remoteListEl.textContent}`);
      ok(lastToast().startsWith("路径不存在："), `错因应弹成「路径不存在：…」：${lastToast()}`);
      ok(
        document.getElementById("files-path").textContent === pathBefore,
        `列目录失败不该把路径条改成打错的路径：${document.getElementById("files-path").textContent}`
      );

      // ④ 本地列目录失败：一样要有话说
      threw = null;
      try {
        await loadLocal("C:/nope");
      } catch (err) {
        threw = err && err.message ? err.message : String(err);
      }
      ok(threw === null, `本地列目录失败不该抛出去：${threw}`);
      ok(localListEl.textContent.includes("列目录失败"), `本地块应留一句失败说明：${localListEl.textContent}`);
      ok(lastToast().startsWith("权限不足："), `本地权限不足应弹成「权限不足：…」：${lastToast()}`);

      // ⑤ 下载失败：行要收成「失败」，进度条清零且用危险色，绝不能永远停在「排队」
      await downloadFile({ name: "a.bin", path: "/tmp/a.bin", is_dir: false });
      const rowD = transferRows.get("down:a.bin");
      failRows.push("down:a.bin");
      ok(!!rowD, "下载失败后应留下这一行");
      ok(rowD && rowD.querySelector(".meta").textContent.startsWith("失败"), `下载失败的行应写「失败」：${rowD && rowD.querySelector(".meta").textContent}`);
      ok(rowD && rowD.querySelector(".bar i").style.width === "0%", `失败的行进度条应清零：${rowD && rowD.querySelector(".bar i").style.width}`);
      const probe = document.createElement("div");
      probe.style.background = "var(--danger)";
      document.body.append(probe);
      const dangerBg = getComputedStyle(probe).backgroundColor;
      probe.remove();
      ok(
        rowD && getComputedStyle(rowD.querySelector(".bar i")).backgroundColor === dangerBg,
        "失败的行进度条要用危险色"
      );
      ok(lastToast().startsWith("远端磁盘已满："), `磁盘满应弹成「远端磁盘已满：…」：${lastToast()}`);

      // ⑥ 上传失败：同样收成「失败」；两条都失败时计数是 2
      await uploadFile({ name: "b.bin", path: "C:\\b.bin", is_dir: false });
      const rowU = transferRows.get("up:b.bin");
      failRows.push("up:b.bin");
      ok(rowU && rowU.querySelector(".meta").textContent.startsWith("失败"), `上传失败的行应写「失败」：${rowU && rowU.querySelector(".meta").textContent}`);
      ok(
        document.querySelector(".drawer .num").textContent === "2",
        `两条失败行也要算进标题条计数：${document.querySelector(".drawer .num").textContent}`
      );
      ok(lastToast().startsWith("连接超时："), `超时应弹成「连接超时：…」：${lastToast()}`);

      seen.remote = remoteListEl.textContent.trim().slice(0, 12);
      seen.failed = failRows.length;
    } catch (err) {
      fails.push(`核后端出错这一路的过程抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      // 收场：替身摘掉、会话号与路径还原、试出来的行连同计数一起清掉，两块列表回到原来那行提示
      fakeInvoke = null;
      sessionId = prevSid;
      remotePath = prevRemotePath;
      for (const key of failRows) {
        const el = transferRows.get(key);
        if (el) el.remove();
        transferRows.delete(key);
      }
      syncTransferCount();
      if (transferRows.size === 0 && !drawerBody.querySelector(".drawer-empty")) {
        const empty = document.createElement("div");
        empty.className = "drawer-empty";
        empty.textContent = "空。上传、下载、同步的进度都会在这里。";
        drawerBody.append(empty);
      }
      for (const t of [...toastEl.children]) if (!tgBefore.includes(t)) t.remove();
      remoteListEl.innerHTML = prevRemoteHtml;
      localListEl.innerHTML = prevLocalHtml;
    }
    document.title = fails.length
      ? `NET-FAIL-SELFTEST-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
      : `NET-FAIL-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// #ctx-demo：真的派发一次右键事件，用真实 handler 出菜单，便于截图核对（不是另画一份假菜单）
if (location.hash.includes("ctx-demo")) {
  // 无头环境没有后端，本地目录读不出来，这里塞几行假文件，让文件行右键有真实目标可打
  renderList(
    localListEl,
    [
      { name: "report-2026.pdf", path: "C:\\tmp\\report-2026.pdf", is_dir: false, size: 1048576, modified: 1763460000 },
      { name: "logs", path: "C:\\tmp\\logs", is_dir: true, size: 0, modified: 1763460000 },
    ],
    "local"
  );
  const which = location.hash.includes("term")
    ? ".term-cell"
    : location.hash.includes("tab")
      ? ".tab"
      : location.hash.includes("file")
        ? ".fp-row"
        : ".sess-row";
  const target = document.querySelector(which);
  if (target) {
    const r = target.getBoundingClientRect();
    target.dispatchEvent(
      new MouseEvent("contextmenu", { bubbles: true, clientX: r.left + 60, clientY: r.top + r.height })
    );
  }
}

// #clip-test：复制粘贴按键映射的状态机自检，结果写进 <title>，和 #split-test 一样当回归门禁。
// 只测纯函数 clipboardAction，不依赖真实键盘 / 剪贴板。
if (location.hash.includes("clip-test")) {
  const cases = [
    [{ ctrl: true, shift: true, key: "C" }, false, "copy"], // Ctrl+Shift+C 无选中也走复制（随后提示没选中）
    [{ ctrl: true, shift: false, key: "Insert" }, false, "copy"], // Ctrl+Insert 复制
    [{ ctrl: true, shift: false, key: "c" }, true, "copy"], // Ctrl+C 有选中 → 复制
    [{ ctrl: true, shift: false, key: "c" }, false, null], // Ctrl+C 无选中 → 照发 ^C
    [{ ctrl: true, shift: false, key: "v" }, false, "paste"], // Ctrl+V
    [{ ctrl: true, shift: true, key: "V" }, false, "paste"], // Ctrl+Shift+V
    [{ ctrl: false, shift: true, key: "Insert" }, false, "paste"], // Shift+Insert 粘贴
    [{ ctrl: true, shift: true, key: "d" }, false, null], // 分屏键不被剪贴板抢走
    [{ ctrl: true, shift: false, key: "w" }, false, null], // 关标签键不被抢
    [{ ctrl: true, alt: true, shift: false, key: "f" }, false, null], // Ctrl+Alt+F 留给折叠面板
  ];
  const bad = cases.filter(([m, sel, want]) => clipboardAction(m, sel) !== want);
  const ok = bad.length === 0;
  document.title = ok
    ? `CLIP-SELFTEST-OK ${cases.length}`
    : `CLIP-SELFTEST-FAIL ${bad.length}/${cases.length}`;
}

// ---------- 面板级右键菜单 ----------
// 桌面应用里不该冒出浏览器那套菜单：全局先兜住默认菜单，再由每个面板按自己的能力给菜单。
// 面板覆盖：会话栏 / 标签条 / 文件面板（标题条与两块正文）/ 传输抽屉 / 状态栏 / 标题栏。
document.addEventListener("contextmenu", (ev) => ev.preventDefault(), { capture: true });

const sidebarEl = document.querySelector(".sidebar");
const titlebarEl = document.querySelector(".titlebar");
const statusEl = document.querySelector(".statusbar");
const drawerEl = document.getElementById("drawer");
const filesPaneEl = document.querySelector(".pane.files");

// 会话栏空白处：新建、导入、收起；点在会话行/分组头上时不抢，那两处有自己的菜单
sidebarEl.addEventListener("contextmenu", (ev) => {
  if (ev.target.closest(".sess-row, .sess-group, button, input, .menu")) return;
  showCtx(ev.clientX, ev.clientY, [
    { label: "新建连接", hint: "Ctrl+N", run: () => openConnect() },
    {
      label: "导入会话",
      hint: "SSH 配置 / Xshell / WinSCP",
      run: () => document.getElementById("btn-import").click(),
    },
    { sep: true },
    {
      label: "收起会话栏",
      hint: "Ctrl+Alt+B",
      disabled: sidebarFolded,
      run: () => applyFold(true),
    },
  ]);
});

// 标签条空白处：这块以前是浏览器菜单的重灾区（标题栏那么长一条空白）
document.getElementById("tabs").addEventListener("contextmenu", (ev) => {
  if (ev.target.closest(".tab")) return; // 标签项自己的菜单
  showCtx(ev.clientX, ev.clientY, [
    { label: "新建连接", hint: "Ctrl+N", run: () => openConnect() },
    {
      label: "关闭当前标签",
      hint: "Ctrl+W",
      disabled: tabs.length < 2,
      run: () => closeTab(activeId),
    },
  ]);
});

// 文件面板标题条：折叠/展开与刷新，别的地方点不到这两个常驻动作
filesPaneEl.querySelector(".pane-head").addEventListener("contextmenu", (ev) => {
  showCtx(ev.clientX, ev.clientY, [
    {
      label: filesFolded ? "展开文件面板" : "折叠文件面板",
      hint: "Ctrl+Alt+F",
      run: () => applyFilesFold(!filesFolded),
    },
    { sep: true },
    { label: "刷新两侧目录", run: () => refreshBothDirs() },
  ]);
});

// 终端面板标题条：和面板里的功能对应——查找、清屏、文件面板收放
document.querySelector(".pane.term .pane-head").addEventListener("contextmenu", (ev) => {
  showCtx(ev.clientX, ev.clientY, [
    { label: "查找", hint: "Ctrl+F", run: () => findToggle(true) },
    { label: "清屏", hint: "Ctrl+L", run: () => sendRaw(activeCell(), "\f") },
    { sep: true },
    {
      label: filesFolded ? "展开文件面板" : "折叠文件面板",
      hint: "Ctrl+Alt+F",
      run: () => applyFilesFold(!filesFolded),
    },
  ]);
});

// 文件面板两块正文的空白处（不在文件行上）：远端给"刷新/新建目录/上一层"，本地给"刷新/上一层"
for (const block of filesPaneEl.querySelectorAll(".fp-block")) {
  const side = block.dataset.side;
  block.addEventListener("contextmenu", (ev) => {
    if (ev.target.closest(".fp-row")) return; // 文件行有自己的菜单
    if (ev.target.closest(".fp-path, input")) return; // 地址栏留给输入框本身
    const items =
      side === "remote"
        ? [
            { label: "刷新远端目录", run: () => loadRemote(document.getElementById("remote-path").value || "/") },
            { label: "新建目录", hint: "在这个目录里建", run: () => newRemoteDir() },
            { sep: true },
            { label: "回到上一级", run: () => document.getElementById("remote-up").click() },
            { sep: true },
            { label: "列表设置：排序 / 隐藏点文件", run: () => openViewMenu(ev) },
          ]
        : [
            { label: "刷新本地目录", run: () => loadLocal(document.getElementById("local-path").value || "") },
            { label: "选择本地目录…", run: () => document.getElementById("local-browse").click() },
            { label: "新建目录", run: () => document.getElementById("local-mkdir").click() },
            { sep: true },
            { label: "回到上一级", run: () => document.getElementById("local-up").click() },
            { sep: true },
            { label: "列表设置：排序 / 隐藏点文件", run: () => openViewMenu(ev) },
          ];
    showCtx(ev.clientX, ev.clientY, items);
  });
}

// 传输抽屉：右键只管这条抽屉自己的收放，不做队列操作（队列行还没做单条取消）
drawerEl.addEventListener("contextmenu", (ev) => {
  const collapsed = drawerEl.classList.contains("collapsed");
  showCtx(ev.clientX, ev.clientY, [
    {
      label: collapsed ? "展开传输队列" : "收起传输队列",
      hint: "Ctrl+Alt+D",
      run: toggleDrawer,
    },
  ]);
});

// 状态栏：把诊断信息捞出来最快的地方，出事时用户第一反应就是往这儿一点
statusEl.addEventListener("contextmenu", (ev) => {
  showCtx(ev.clientX, ev.clientY, [
    { label: "复制诊断信息", hint: "版本 / 系统 / 最近日志", run: () => document.getElementById("btn-log-copy").click() },
    { label: "打开运行日志", run: () => document.getElementById("btn-log-open").click() },
  ]);
});

// 标题栏空白处：窗口自己的三个动作，跟右上角按钮一一对应
titlebarEl.addEventListener("contextmenu", (ev) => {
  // 标签条是标题栏里的一大块，它有自己的菜单，别被这里的窗口菜单抢走
  if (ev.target.closest("button, .tab, #tabs")) return;
  const maxed = document.getElementById("btn-max").getAttribute("aria-label") === "还原";
  showCtx(ev.clientX, ev.clientY, [
    { label: "最小化", run: () => windowAction("minimize") },
    { label: maxed ? "还原窗口" : "最大化", run: () => windowAction("maximize") },
    { sep: true },
    { label: "关闭 Portio", run: () => windowAction("close") },
  ]);
});

// #drag-test：会话行拖拽分组的回归门禁。造三条临时会话，拖进组 / 拖回未分组，跑完原样收回。
if (location.hash.includes("drag-test")) {
  const t = [];
  const ok = (name, cond) => t.push([name, !!cond]);
  const oldRecords = sessionStore.records.slice();
  const oldGroups = localStorage.getItem(GROUPS_KEY);
  try {
    document.getElementById("sess-search").value = "";
    sessionStore.records = [
      { user: "a", host: "d1", port: 22, auth: "key", last_used: Date.now() },
      { user: "b", host: "d2", port: 22, auth: "key", last_used: Date.now() - 1000 },
      { user: "c", host: "d3", port: 22, auth: "key", last_used: 0 },
    ];
    localStorage.setItem(GROUPS_KEY, JSON.stringify({ "a@d1:22": "A组", "b@d2:22": "A组" }));
    renderSessions();
    const rowC = document.querySelector('.sess-row[data-key="c@d3:22"]');
    const headA = [...document.querySelectorAll(".sess-group")].find((el) => el.dataset.group === "A组");
    const headRest = [...document.querySelectorAll(".sess-group")].find((el) => el.dataset.group === "未分组");
    ok("三条临时会话都渲染出来", document.querySelectorAll(".sess-row").length === 3);
    ok("会话行可拖", rowC && rowC.draggable);
    const dt = new DataTransfer();
    rowC.dispatchEvent(new DragEvent("dragstart", { bubbles: true, dataTransfer: dt }));
    headA.dispatchEvent(new DragEvent("dragover", { bubbles: true, cancelable: true, dataTransfer: dt }));
    ok("组头接住 dragover 并高亮", headA.classList.contains("drop"));
    headA.dispatchEvent(new DragEvent("drop", { bubbles: true, cancelable: true, dataTransfer: dt }));
    ok("拖进 A 组后标签写入", groupsOf("c@d3:22") === "A组");
    const rowA = document.querySelector('.sess-row[data-key="a@d1:22"]');
    const dt2 = new DataTransfer();
    rowA.dispatchEvent(new DragEvent("dragstart", { bubbles: true, dataTransfer: dt2 }));
    headRest.dispatchEvent(new DragEvent("drop", { bubbles: true, cancelable: true, dataTransfer: dt2 }));
    ok("拖回未分组后标签清空", groupsOf("a@d1:22") === "");
    ok("落点后列表已重渲染", document.querySelector('.sess-row[data-key="a@d1:22"]') && document.querySelector('.sess-row[data-key="c@d3:22"]'));
  } catch (e) {
    t.push(["拖拽过程没抛异常", false]);
  } finally {
    sessionStore.records = oldRecords;
    if (oldGroups === null) localStorage.removeItem(GROUPS_KEY);
    else localStorage.setItem(GROUPS_KEY, oldGroups);
    renderSessions();
  }
  const bad = t.filter(([, good]) => !good);
  document.title = bad.length
    ? `DRAG-SELFTEST-FAIL ${JSON.stringify(t)}`
    : `DRAG-SELFTEST-OK ${t.length}`;
}


// 折叠要求：文件面板宽度归 0、终端吃满整列、把手正好 10px 且内联 SVG 箭头在位。
if (location.hash.includes("fold-test")) {
  document.body.classList.add("dragging"); // 关过渡，只量终态
  const w = (sel) => document.querySelector(sel).getBoundingClientRect().width;
  const gv = document.getElementById("gutter-split");
  const rows = [];
  const snap = (tag) => {
    rows.push({
      tag,
      cls: splitEl.classList.contains("files-folded"),
      pinned: splitEl.dataset.filesPinned,
      term: Math.round(w(".pane.term")),
      files: Math.round(w(".pane.files")),
      gutter: Math.round(w("#gutter-split")),
      split: Math.round(w("#split")),
      arrow: gv.querySelector(".rail-arrow")
        ? getComputedStyle(gv.querySelector(".rail-arrow")).display
        : "none",
    });
  };
  applyFilesFold(false);
  snap("open");
  applyFilesFold(true);
  snap("fold");
  applyFilesFold(false);
  snap("back");
  const f = rows[1];
  const checks = [
    f.cls === true && f.pinned === "false",
    f.files >= 300, // 面板本体宽度不变，只是移到屏外
    // 终端吃满整列，只留卡片外边距（12~16px 视皮肤），绝不再是整块 48px 坞
    f.term >= f.split - 16 && f.term <= f.split,
    f.gutter === 0,
    rows[2].cls === false && rows[2].pinned === "true" && rows[2].files > 0 && rows[2].term < rows[2].split,
  ];
  const ok = checks.every(Boolean);
  document.title = ok
    ? `FOLD-SELFTEST-OK ${JSON.stringify(rows)}`
    : `FOLD-SELFTEST-FAIL ${JSON.stringify(checks)} ${JSON.stringify(rows)}`;
}

// #rail-test：会话栏 56px 坞 -> 点开 -> 点内容 / 失焦 / Esc 收回
if (location.hash.includes("rail-test")) {
  (async () => {
    // 无头环境的虚拟时钟不推进 CSS 过渡，量到的会是过渡起点；先关过渡只量终态
    // （不能用 body.dragging：悬停展开里那条"拖拽中不弹"的保护会把它挡掉）
    const still = document.createElement("style");
    still.textContent = "*{transition:none!important}";
    document.head.append(still);
    const wait = (ms) => new Promise((r) => setTimeout(r, ms));
    const rows = [];
    const railW = () => Math.round(document.getElementById("rail").getBoundingClientRect().width);
    const stageLeft = () => Math.round(document.querySelector(".stage").getBoundingClientRect().left);
    const sideRect = () => document.querySelector(".sidebar").getBoundingClientRect();
    const snap = (tag) => rows.push({
      tag,
      pinned: mainEl.dataset.sessPinned,
      open: mainEl.dataset.sessOpen,
      rail: railW(),
      left: stageLeft(),
      sideRight: Math.round(sideRect().right),
      sideW: Math.round(sideRect().width),
      cols: getComputedStyle(mainEl).gridTemplateColumns,
      stageCol: getComputedStyle(document.querySelector(".stage")).gridColumn,
      stageTop: Math.round(document.querySelector(".stage").getBoundingClientRect().top),
      stageH: Math.round(document.querySelector(".stage").getBoundingClientRect().height),
      sideTop: Math.round(sideRect().top),
      sideH: Math.round(sideRect().height),
      dockVar: getComputedStyle(mainEl).getPropertyValue("--sess-dock"),
      pinAttr: mainEl.getAttribute("data-sess-pinned"),
      sidePos: getComputedStyle(document.querySelector(".sidebar")).position,
      pinBox: (() => { const r = document.getElementById("btn-sess-pin").getBoundingClientRect();
        return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)].join(","); })(),
    });
    applyFold(true);
    await wait(260);
    snap("folded");
    // 悬停热区 120ms 后浮出：终端左缘不能动
    const hz = document.getElementById("hz-sess");
    hz.dispatchEvent(new PointerEvent("pointerenter", { bubbles: false }));
    await wait(260);
    snap("hover");
    document.body.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true }));
    await wait(260);
    snap("outside");
    // pin：占列，终端让位
    document.getElementById("btn-sess-pin").click();
    await wait(300);
    snap("pin");
    const checks = [
      rows[0].pinned === "false" && rows[0].open === "false",
      rows[0].sideRight <= rows[0].rail + 1, // 折叠 = 面板真的移出屏，不是压成 56px
      rows[1].open === "true" && rows[1].left === rows[0].left, // 浮层不动终端
      rows[2].open === "false",
      rows[3].pinned === "true" && rows[3].left > rows[0].left, // pin 后终端左缘右移一列
    ];
    document.title = (checks.every(Boolean) ? "RAIL-SELFTEST-OK " : "RAIL-SELFTEST-FAIL ") + JSON.stringify(rows);
    applyFold(false);
  })();
}

// #mode-test：折叠文件后再切单终端 / 单文件，不允许留下 48px 空列或 48px 坞
if (location.hash.includes("mode-test")) {
  setTimeout(() => {
    document.body.classList.add("dragging"); // 关过渡量终态
    const w = (sel) => Math.round(document.querySelector(sel).getBoundingClientRect().width);
    const rows = [];
    const snap = (tag) => {
      splitEl.classList.remove("fold-anim");
      rows.push({
        tag,
        cls: splitEl.className,
        split: w("#split"),
        term: w(".pane.term"),
        files: w(".pane.files"),
        foldHidden: document.getElementById("btn-files-pin").hidden,
        pinned: splitEl.dataset.filesPinned,
      });
    };
    applyFilesFold(false);
    applyFilesFold(true); // 先在双栏把文件面板收起
    document.querySelector("[data-layout=term]").click();
    snap("term");
    document.querySelector("[data-layout=files]").click();
    snap("files");
    document.querySelector("[data-layout=split]").click();
    snap("split");
    const checks = [
      !rows[0].cls.includes("files-folded") && rows[0].files === 0 && rows[0].term === rows[0].split && rows[0].foldHidden,
      !rows[1].cls.includes("files-folded") && rows[1].term === 0 && rows[1].files === rows[1].split && rows[1].foldHidden,
      // 面板 v3：折叠后文件块占 0（不再留 48px 竖条），pin 才占列
      rows[2].cls.includes("files-folded") && rows[2].pinned === "false" &&
        rows[2].files >= 300 && rows[2].term < rows[2].split,
    ];
    document.title = (checks.every(Boolean) ? "MODE-SELFTEST-OK " : "MODE-SELFTEST-FAIL ") + JSON.stringify(rows);
  }, 300);
}

// #ctx-test：九处面板右键菜单的回归门禁。
// 判两件事：①每个面板都得把浏览器默认菜单拦下来（defaultPrevented 为真）；
// ②每个面板开出来的是"自己那份"菜单——条目文字逐条比对，防止某处被邻居的菜单抢走。
// 动态文案（折叠/展开、收起/展开、最大化/还原）两种写法都算过。
if (location.hash.includes("ctx-test")) {
  const cases = [
    { name: "会话栏", el: sidebarEl, items: ["新建连接", "导入会话", "收起会话栏"], alt: ["新建连接", "导入会话", "收起会话栏"] },
    { name: "标签条", el: document.getElementById("tabs"), items: ["新建连接", "关闭当前标签"], alt: ["新建连接", "关闭当前标签"] },
    { name: "文件面板标题条", el: filesPaneEl.querySelector(".pane-head"), items: ["折叠文件面板", "刷新两侧目录"], alt: ["展开文件面板", "刷新两侧目录"] },
    { name: "文件面板·远端", el: filesPaneEl.querySelector('[data-side="remote"]'), items: ["刷新远端目录", "新建目录", "回到上一级", "列表设置：排序 / 隐藏点文件"], alt: ["刷新远端目录", "新建目录", "回到上一级", "列表设置：排序 / 隐藏点文件"] },
    { name: "文件面板·本地", el: filesPaneEl.querySelector('[data-side="local"]'), items: ["刷新本地目录", "选择本地目录…", "新建目录", "回到上一级", "列表设置：排序 / 隐藏点文件"], alt: ["刷新本地目录", "选择本地目录…", "新建目录", "回到上一级", "列表设置：排序 / 隐藏点文件"] },
    { name: "终端标题条", el: document.querySelector(".pane.term .pane-head"), items: ["查找", "清屏", "折叠文件面板"], alt: ["查找", "清屏", "展开文件面板"] },
    { name: "传输抽屉", el: drawerEl, items: ["收起传输队列"], alt: ["展开传输队列"] },
    { name: "状态栏", el: statusEl, items: ["复制诊断信息", "打开运行日志"], alt: ["复制诊断信息", "打开运行日志"] },
    { name: "标题栏", el: titlebarEl, items: ["最小化", "最大化", "关闭 Portio"], alt: ["最小化", "还原窗口", "关闭 Portio"] },
  ];
  const bad = [];
  for (const c of cases) {
    ctxMenu.classList.remove("open");
    ctxMenu.innerHTML = "";
    const ev = new MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: 200, clientY: 200 });
    c.el.dispatchEvent(ev);
    const labels = [...ctxMenu.querySelectorAll(".ctx-item > span:first-child")].map((n) => n.textContent);
    const namesOk =
      labels.length === c.items.length &&
      c.items.every((want, i) => labels[i] === want || labels[i] === c.alt[i]);
    const ok = ev.defaultPrevented && ctxMenu.classList.contains("open") && namesOk;
    if (!ok) {
      bad.push({ name: c.name, prevented: ev.defaultPrevented, open: ctxMenu.classList.contains("open"), labels });
    }
  }
  ctxMenu.classList.remove("open");
  ctxMenu.innerHTML = "";
  document.title = bad.length === 0
    ? `CTX-SELFTEST-OK ${cases.length}`
    : `CTX-SELFTEST-FAIL ${JSON.stringify(bad)}`;
}

// #narrow-test：窄窗布局门禁。无头里用 --window-size 换宽度跑同一页，量的是真实几何。
// 收三类用户亲自报过的问题：导入下拉的条目会溢到侧栏外；传输队列收起后还留半截空白；
// 文件面板"能完全折叠"到底是不是真折叠（折叠后终端必须吃满整列）。
// 另加两条兜底：整页不许有横向滚动条，右键菜单贴到窗口右缘必须往回收。
if (location.hash.includes("narrow-test")) {
  document.body.classList.add("dragging", "dragging-x"); // 关过渡，只量终态
  const rect = (el) => el.getBoundingClientRect();
  const bad = [];
  const rows = {};
  const W = window.innerWidth;

  // 侧栏按最窄（180）算，这是菜单最容易被挤出去的情形
  const prevSide = parseFloat(getComputedStyle(root).getPropertyValue("--sidebar")) || 264;
  setFoldUI(false); // 面板 v3：pin 住才会真的在栅格里占一列
  applySidebar(PREF.sidebar.min);

  // ① 导入下拉：整条落在侧栏里，条目文字不出菜单边框
  const trigger = document.getElementById("btn-import");
  const menu = document.getElementById("import-menu");
  menu.hidden = false;
  trigger.setAttribute("aria-expanded", "true");
  const side = rect(sidebarEl);
  const m = rect(menu);
  const items = [...menu.querySelectorAll(".item")];
  const itemRight = Math.max(...items.map((it) => rect(it).right));
  const itemLeft = Math.min(...items.map((it) => rect(it).left));
  rows.menu = {
    sideW: Math.round(side.width),
    gapToSideRight: Math.round(side.right - m.right),
    itemOverMenuRight: Math.round(itemRight - m.right),
    itemOverMenuLeft: Math.round(m.left - itemLeft),
    items: items.length,
  };
  if (m.right > side.right + 0.5) bad.push(`导入下拉右侧越出侧栏 ${Math.round(m.right - side.right)}px`);
  if (m.left < side.left - 0.5) bad.push(`导入下拉左侧越出侧栏 ${Math.round(side.left - m.left)}px`);
  if (itemRight > m.right + 0.5) bad.push(`导入条目文字越出菜单右侧 ${Math.round(itemRight - m.right)}px`);
  if (itemLeft < m.left - 0.5) bad.push(`导入条目文字越出菜单左侧 ${Math.round(m.left - itemLeft)}px`);
  // 光是盒子在框内不算数：条目里的文字得真被裁住。条目自己 overflow 可见、文字又比盒子宽，
  // 就是用户截图里那种"字跑到菜单边框外面、再被侧栏边缘切掉"的样子。
  for (const it of items) {
    const cs = getComputedStyle(it);
    const over = it.scrollWidth - it.clientWidth;
    if (over > 1 && cs.overflowX === "visible") {
      bad.push(`导入条目「${it.textContent.trim()}」文字比盒子宽 ${over}px 且没裁住`);
    }
  }
  const acts = document.getElementById("sess-actions");
  rows.menu.actionsOverflow = acts.scrollWidth - acts.clientWidth;
  if (acts.scrollWidth > acts.clientWidth + 1) {
    bad.push(`动作行横向溢出 ${acts.scrollWidth - acts.clientWidth}px（菜单会被侧栏边缘切掉）`);
  }

  // ② 传输队列收起后只占一行（等于标题条高度），正文整块不占地方
  const prevDrawer = parseFloat(getComputedStyle(root).getPropertyValue("--drawer")) || 172;
  applyDrawer(PREF.drawer.min);
  const dBox = rect(drawerEl);
  const dHead = rect(document.getElementById("drawer-head"));
  const dBody = rect(document.querySelector(".drawer-body"));
  rows.drawer = { h: Math.round(dBox.height), head: Math.round(dHead.height), body: Math.round(dBody.height) };
  if (!drawerEl.classList.contains("collapsed")) bad.push("抽屉收到一行高却没进 collapsed 态");
  if (Math.abs(dBox.height - dHead.height) > 1) bad.push(`抽屉收起后 ${Math.round(dBox.height)}px，标题条 ${Math.round(dHead.height)}px，不是一行`);
  if (dBody.height > 0.5) bad.push(`抽屉收起后正文还占 ${Math.round(dBody.height)}px`);

  // ③ 文件面板折叠：占位 0，面板整体推到右边界外，终端吃掉全部宽度，把手一并收走
  const prevFolded = filesFolded;
  applyFilesFold(true);
  const sp = rect(splitEl);
  const fp = rect(filesPaneEl);
  const tp = rect(document.querySelector(".pane.term"));
  const gp = rect(document.getElementById("gutter-split"));
  rows.fold = {
    split: Math.round(sp.width),
    files: Math.round(fp.width),
    offscreen: Math.round(fp.left - sp.right),
    term: Math.round(tp.width),
    gutter: Math.round(gp.width),
  };
  if (fp.left < sp.right - 1) bad.push(`文件面板折叠后应移出右边界，实际左边 ${Math.round(fp.left)} < 分栏右缘 ${Math.round(sp.right)}`);
  if (tp.width < sp.width - 16 || tp.width > sp.width) bad.push(`文件面板折叠后终端应吃满 ${Math.round(sp.width)}px（只留卡片外边距），实际 ${Math.round(tp.width)}px`);
  if (gp.width > 0.5) bad.push(`折叠态不该再留把手，实际 ${Math.round(gp.width)}px`);

  // ④ 整页不许有横向滚动条
  const doc = document.documentElement;
  if (doc.scrollWidth > W + 0.5) bad.push(`整页出现横向滚动 ${Math.round(doc.scrollWidth - W)}px`);

  // ⑤ 窄窗下模态不能被挤出窗口：「完成」按钮得在窗里，卡片四条边都得留出余量
  const settingsModal = document.getElementById("settings-modal");
  const wasOpen = settingsModal.classList.contains("open");
  if (!wasOpen) settingsModal.classList.add("open");
  const sheet = rect(settingsModal.querySelector(".sheet"));
  const done = rect(document.getElementById("btn-set-close"));
  rows.sheet = { w: Math.round(sheet.width), h: Math.round(sheet.height), rightGap: Math.round(W - sheet.right), bottomGap: Math.round(window.innerHeight - sheet.bottom) };
  if (sheet.right > W - 4) bad.push(`设置卡片右侧越出窗口 ${Math.round(sheet.right - W)}px`);
  if (sheet.left < 4) bad.push(`设置卡片左侧越出窗口 ${Math.round(-sheet.left)}px`);
  if (done.right > W - 4 || done.left < 0) bad.push("「完成」按钮被挤出窗口");
  if (sheet.height > window.innerHeight) bad.push(`设置卡片高 ${Math.round(sheet.height)}px 超过视口`);
  if (!wasOpen) settingsModal.classList.remove("open");

  // ⑥ 右键菜单贴到窗口右缘要往回收（窄窗最容易越界）
  showCtx(W + 200, 120, [{ label: "窄窗内收", run() {} }]);
  const cBox = rect(ctxMenu);
  if (cBox.right > W - 5) bad.push(`右键菜单右侧越出视口 ${Math.round(cBox.right - W)}px`);
  if (cBox.left < 0) bad.push(`右键菜单左侧越出视口 ${Math.round(-cBox.left)}px`);

  // 收拾现场：菜单收起、折叠与宽度都还原
  hideCtx();
  applyFilesFold(prevFolded);
  applyDrawer(prevDrawer);
  applySidebar(prevSide);
  setFoldUI(localStorage.getItem(FOLD_KEY) === "1");
  menu.hidden = true;
  trigger.setAttribute("aria-expanded", "false");
  document.body.classList.remove("dragging", "dragging-x");

  document.title = bad.length === 0
    ? `NARROW-SELFTEST-OK w=${W} ${JSON.stringify(rows)}`
    : `NARROW-SELFTEST-FAIL w=${W} ${JSON.stringify(bad)} ${JSON.stringify(rows)}`;
}

// #theme-test：主题门禁。深 / 浅两套主题各量一遍同一组分区，比左上角与宽高——
// 主题只管颜色，几何一律不许动（用户报过"切完主题有组件错位"）。
// 再把令牌的对比度算一遍，防止哪天为了好看把分隔线调成看不见、或者把弱化文字调成读不出。
if (location.hash.includes("theme-test")) {
  const rect = (el) => el.getBoundingClientRect();
  const bad = [];
  const rows = {};
  // 无头虚拟时钟不推进 transition：grid-template-columns / transform 都会被冻在起始值，
  // 量几何前必须先掐掉过渡，否则量到的是变化前的旧宽度。
  const kill = document.createElement("style");
  kill.textContent = "*,*::before,*::after{transition:none!important;animation:none!important}";
  document.head.appendChild(kill);

  // 令牌值是 #rrggbb 原样拿回来，换成线性亮度后按 WCAG 算对比度
  const toRgb = (v) => {
    const s = String(v || "").trim();
    if (!s.startsWith("#")) return null;
    const h = s.slice(1);
    const f = h.length === 3 ? [...h].map((c) => c + c).join("") : h;
    if (f.length !== 6) return null;
    return [0, 2, 4].map((i) => parseInt(f.slice(i, i + 2), 16));
  };
  const lin = (c) => {
    const x = c / 255;
    return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4);
  };
  const lum = (rgb) => 0.2126 * lin(rgb[0]) + 0.7152 * lin(rgb[1]) + 0.0722 * lin(rgb[2]);
  const ratio = (a, b) => {
    const la = lum(a), lb = lum(b);
    return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
  };

  const col = (name) => {
    const v = getComputedStyle(root).getPropertyValue(name);
    const rgb = toRgb(v);
    if (!rgb) bad.push(`令牌 ${name} 不是 #rrggbb 形态：${v || "空"}`);
    return rgb;
  };

  const marks = () => {
    const o = {};
    const put = (key, el) => {
      if (!el) { bad.push(`量不到 ${key}`); return; }
      const r = rect(el);
      o[key] = [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)];
      // 抽屉收起、主题钮在窄窗里被收走时是 0×0：这是"没显示"，不是布局塌了，别当几何失败。
      if ((r.width < 1 || r.height < 1) && key !== "drawer" && key !== "themeBtn") bad.push(`${key} 尺寸为 0`);
    };
    put("titlebar", document.querySelector(".titlebar"));
    put("sidebar", sidebarEl);
    put("tabs", document.getElementById("tabs"));
    put("term", document.querySelector(".pane.term"));
    put("termhead", document.querySelector(".pane.term .pane-head"));
    put("files", document.querySelector(".pane.files"));
    put("remote", document.querySelector('.fp-block[data-side="remote"]'));
    put("local", document.querySelector('.fp-block[data-side="local"]'));
    put("drawer", drawerEl);
    put("statusbar", document.querySelector(".statusbar"));
    put("themeBtn", document.getElementById("btn-theme"));
    return o;
  };

  const prevPref = localStorage.getItem("portio.theme") || "dark";
  // 面板默认折叠时这两块宽度本来就是 0：先钉开再量，量完按原记忆态收回（不写偏好）
  const prevFoldSess = localStorage.getItem(FOLD_KEY);
  const prevFoldFiles = localStorage.getItem(FFOLD_KEY);
  setFoldUI(false);
  setFilesFoldUI(false);
  const geom = {};
  const tok = {};
  for (const t of ["dark", "light"]) {
    applyTheme(t);
    void document.body.offsetHeight; // 强制一次重排：量终态，不量过渡中间
    if (root.dataset.theme !== t) bad.push(`applyTheme("${t}") 之后 data-theme 是 ${root.dataset.theme}`);
    geom[t] = marks();
    tok[t] = {
      surface: col("--surface"), bg: col("--bg"), line: col("--line"), strong: col("--line-strong"),
      text: col("--text"), text2: col("--text-2"), text3: col("--text-3"),
    };
    const sun = rect(document.querySelector("#btn-theme .i-sun"));
    const moon = rect(document.querySelector("#btn-theme .i-moon"));
    rows[t] = { sun: Math.round(sun.width), moon: Math.round(moon.width), contrast: {} };
    const themeBtn = rect(document.getElementById("btn-theme"));
    if (themeBtn.width > 0) {
      if (t === "light" && !(sun.width > 0 && moon.width === 0)) bad.push("浅色下主题按钮没换成太阳图标");
      if (t === "dark" && !(moon.width > 0 && sun.width === 0)) bad.push("深色下主题按钮没换成月亮图标");
    }
  }

  // ① 几何：每个分区的左上角与宽高，两套主题下必须一样（主题只该动颜色）
  let worst = 0;
  for (const key of Object.keys(geom.dark)) {
    const a = geom.dark[key], b = geom.light[key];
    if (!a || !b) continue;
    const d = Math.max(...a.map((v, i) => Math.abs(v - b[i])));
    worst = Math.max(worst, d);
    if (d > 1) bad.push(`${key} 切主题后错位 ${d}px（深 ${a} / 浅 ${b}）`);
  }
  rows.landmarks = Object.keys(geom.dark).length;
  rows.worstShift = worst;

  // ② 对比度：分隔线要看得见但不抢戏；正文、次要、弱化三档各自有下限
  const need = [
    ["line", "surface", 1.25, "分隔线对面板底"],
    ["line", "bg", 1.2, "分隔线对窗口底"],
    ["strong", "surface", 1.5, "强分隔线对面板底"],
    ["text", "surface", 10, "正文对面板底"],
    ["text2", "surface", 4.5, "次要文字对面板底"],
    ["text3", "surface", 2.9, "弱化文字对面板底"],
  ];
  for (const t of ["dark", "light"]) {
    for (const [fgs, bgs, min, why] of need) {
      const r = ratio(tok[t][fgs], tok[t][bgs]);
      rows[t].contrast[`${fgs}/${bgs}`] = Number(r.toFixed(2));
      if (r < min) bad.push(`${t} 主题${why}只有 ${r.toFixed(2)}，低于 ${min}`);
    }
  }

  applyTheme(prevPref); // 量完把主题还原成用户原来那档
  setFoldUI(prevFoldSess === "1");
  setFilesFoldUI(prevFoldFiles === "1");
  kill.remove();
  document.title = bad.length === 0
    ? `THEME-SELFTEST-OK ${JSON.stringify(rows)}`
    : `THEME-SELFTEST-FAIL ${JSON.stringify(bad)} ${JSON.stringify(rows)}`;
}


// #skin-test：外观门禁。外观与主题是两个独立轴，四种组合都成立才算数——
// 换外观不许顺手改亮暗，换亮暗也不许把外观带回默认；两套的几何令牌必须真的不同。
if (location.hash.includes("skin-test")) {
  const bad = [];
  const rows = {};
  const prevSkin = readSkin();
  const prevTheme = localStorage.getItem("portio.theme") || "dark";
  const token = (name) => getComputedStyle(root).getPropertyValue(name).trim();
  const view = () => {
    const t = document.querySelector(".pane.term");
    const f = document.querySelector(".pane.files");
    if (!t || !f) { bad.push("量不到终端 / 文件面板"); return [0, 0]; }
    return [Math.round(t.getBoundingClientRect().width), Math.round(f.getBoundingClientRect().width)];
  };
  // 量几何时把过渡停掉：换皮会触发列宽过渡，中途取值只会量到中间帧（DT-30 同源坑）
  const killAnim = document.createElement("style");
  killAnim.textContent = "*,*::before,*::after{transition:none!important;animation:none!important}";
  document.head.append(killAnim);
  const seen = {};
  for (const sk of SKINS) {
    for (const th of ["dark", "light"]) {
      applySkin(sk);
      applyTheme(th);
      void document.body.offsetHeight;
      const key = `${sk}-${th}`;
      if (root.dataset.skin !== sk) bad.push(`${key} 后 data-skin 是 ${root.dataset.skin}`);
      if (root.dataset.theme !== th) bad.push(`${key} 后 data-theme 是 ${root.dataset.theme}`);
      if (localStorage.getItem("portio.skin") !== sk) bad.push(`${key} 外观没落盘`);
      if ((localStorage.getItem("portio.theme") || "dark") !== th) bad.push(`${key} 主题没落盘`);
      const [tw, fw] = view();
      // v6：文件栏折叠就是 0 宽（不再留 2px 残条），展开才 ≥200；终端永远得留着
      if (tw < 200 || !(fw <= 1 || fw >= 200)) bad.push(`${key} 面板宽度不合 v6：终端 ${tw} / 文件 ${fw}`);
      const tBox = document.querySelector(".pane.term").getBoundingClientRect();
      const fBox = document.querySelector(".pane.files").getBoundingClientRect();
      seen[key] = {
        r4: token("--r-4"), ctl: token("--ctl"), ui: token("--ui").slice(0, 24), tw, fw,
        rail: token("--panel-rail"), rad: token("--panel-radius"), sess: token("--panel-w-sess"),
        box: [Math.round(tBox.top), Math.round(tBox.height), Math.round(fBox.top), Math.round(fBox.height)],
      };
    }
  }
  // ① 同一套外观里，换亮暗不许动几何（外观管形状、主题只管颜色）
  for (const sk of SKINS) {
    const a = seen[`${sk}-dark`].box, b = seen[`${sk}-light`].box;
    const d = Math.max(...a.map((v, i) => Math.abs(v - b[i])));
    rows[`${sk}Shift`] = d;
    if (d > 1) bad.push(`${sk} 切亮暗后几何错位 ${d}px`);
  }
  // ② 两套外观的中性色对比度：分隔线、正文、次要、弱化四档各自有下限
  const toRgb = (v) => {
    const t = String(v || "").trim();
    if (!t.startsWith("#")) return null;
    const h = t.slice(1);
    const f = h.length === 3 ? [...h].map((c) => c + c).join("") : h;
    return f.length === 6 ? [0, 2, 4].map((i) => parseInt(f.slice(i, i + 2), 16)) : null;
  };
  const lin = (c) => { const x = c / 255; return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); };
  const lum = (rgb) => 0.2126 * lin(rgb[0]) + 0.7152 * lin(rgb[1]) + 0.0722 * lin(rgb[2]);
  const ratio = (a, b) => { const la = lum(a), lb = lum(b); return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05); };
  const need = [["--line", 1.2], ["--text", 10], ["--text-2", 4.5], ["--text-3", 2.9]];
  for (const sk of SKINS) {
    for (const th of ["dark", "light"]) {
      applySkin(sk); applyTheme(th); void document.body.offsetHeight;
      const ink = (n) => toRgb(token(n));
      if (!ink("--surface")) bad.push(`${sk}-${th} 的表面令牌不是十六进制`);
      for (const [n, min] of need) {
        const r = ratio(ink(n), ink("--surface"));
        rows[`${sk}-${th}-${n}`] = Number(r.toFixed(2));
        if (r < min) bad.push(`${sk}-${th} 的 ${n} 对比度 ${r.toFixed(2)} 低于 ${min}`);
      }
    }
  }
  // 四套外观的几何必须按 SPEC-v6.1 §3.1 各自落地（不许四套共用骨架只换色）
  const NEED = {
    hig: { rail: "48px", rad: "10px", sess: "240px" },
    fluent: { rail: "48px", rad: "8px", sess: "280px" },
    m3: { rail: "48px", rad: "12px", sess: "280px" },
    ant: { rail: "48px", rad: "8px", sess: "216px" },
  };
  for (const sk of SKINS) {
    const got = seen[`${sk}-dark`];
    for (const [k, v] of Object.entries(NEED[sk])) {
      if (got[k] !== v) bad.push(`${sk} 的 ${k} 应为 ${v}，实为 ${got[k]}`);
    }
  }
  const uis = new Set(SKINS.map((sk) => seen[`${sk}-dark`].ui));
  if (uis.size < SKINS.length - 1) bad.push(`四套外观的字体只有 ${uis.size} 种，等于没换皮`);
  // 独立性：先换外观再换主题，外观得留在原地
  applySkin("fluent"); applyTheme("dark");
  applyTheme("light");
  if (root.dataset.skin !== "fluent") bad.push("切主题后外观被带走了");
  applySkin("hig");
  if (root.dataset.theme !== "light") bad.push("切外观后主题被带走了");
  // 设置项：四个按钮、恰好一个选中、右侧名称跟着走
  const seg = document.getElementById("seg-skin");
  if (!seg || seg.querySelectorAll("button").length !== SKINS.length) bad.push(`设置里没有 ${SKINS.length} 个外观按钮`);
  else if (seg.querySelectorAll("button.on").length !== 1) bad.push("外观选中态不是恰好一个");
  const note = document.getElementById("skin-note");
  const fluentBtn = seg && seg.querySelector('button[data-v="fluent"]');
  const higBtn = seg && seg.querySelector('button[data-v="hig"]');
  const m3Btn = seg && seg.querySelector('button[data-v="m3"]');
  if (fluentBtn) {
    fluentBtn.click();
    if (root.dataset.skin !== "fluent") bad.push("点 Fluent 2 按钮后外观没切过去");
    if (root.dataset.theme !== "light") bad.push("点外观按钮把亮暗带走了");
  } else bad.push("找不到 Fluent 2 外观按钮");
  if (note && note.textContent !== "Fluent 2") bad.push(`点 Fluent 后名称是 ${note.textContent}`);
  if (higBtn) higBtn.click();
  if (root.dataset.skin !== "hig") bad.push("点 HIG 按钮后外观没切回来");
  if (note && note.textContent !== "HIG") bad.push(`点 HIG 后名称是 ${note.textContent}`);
  for (const sk of ["m3", "ant"]) {
    const b = seg && seg.querySelector(`button[data-v="${sk}"]`);
    if (!b) { bad.push(`找不到 ${SKIN_NAME[sk]} 外观按钮`); continue; }
    b.click();
    if (root.dataset.skin !== sk) bad.push(`点 ${SKIN_NAME[sk]} 按钮后外观没切过去`);
    if (note && note.textContent !== SKIN_NAME[sk]) bad.push(`点 ${SKIN_NAME[sk]} 后名称是 ${note.textContent}`);
    const cs = getComputedStyle(document.documentElement);
    const rail = cs.getPropertyValue("--panel-rail").trim();
    const rad = cs.getPropertyValue("--panel-radius").trim();
    if (rail !== NEED[sk].rail) bad.push(`${sk} 轨道宽应为 ${NEED[sk].rail}，实为 ${rail}`);
    if (rad !== NEED[sk].rad) bad.push(`${sk} 面板圆角应为 ${NEED[sk].rad}，实为 ${rad}`);
  }
  if (higBtn) higBtn.click();
  applySkin("fluent");
  if (note && note.textContent !== "Fluent 2") bad.push(`切到 Fluent 后名称是 ${note.textContent}`);
  rows.tokens = seen;
  killAnim.remove();
  applySkin(prevSkin);
  applyTheme(prevTheme);
  document.title = bad.length === 0
    ? `SKIN-SELFTEST-OK ${JSON.stringify(rows)}`
    : `SKIN-SELFTEST-FAIL ${JSON.stringify(bad)} ${JSON.stringify(rows)}`;
}

// 带 #find-demo：打开查找并留下全部命中，供肉眼核"除了当前那条，别的命中也都标出来了"
if (location.hash.startsWith("#find-demo")) {
  if (term) term.write("Portio alpha · 第一处在上面\r\nPortio beta · 第二处\r\n其余行没有这个词\r\nPortio gamma · 第三处\r\n");
  setTimeout(() => {
    findToggle(true);
    findInput.value = "Portio";
    findRefresh();
  }, 300);
}

// ---------- #find-test：查找门禁（M9） ----------
// 查找这件事出错会很安静：计数多了少了、跳过去高亮的不是那一条、没命中却不变红，
// 用户只会觉得"这搜索怎么不准"，说不出哪儿不对。所以把它拆成可数的几件事：
// ① 计数与我自己重扫一遍 buffer 的结果一致 ② 每条命中的行列坐标确实落在查询词上
// ③ 首跳落在第 1 条并选中它 ④ 环回序号算得对 ⑤ 无命中转红、恢复后摘红
// ⑥ 查找条不越出终端面板、不压标题条 ⑦ 关掉后选区与序号都收拾干净。
// ⑧ 长 buffer（宽字符 / emoji / 组合字符 / ANSI / 居中 / 贴底）⑨ 跨折行命中（折点上那半截、硬换行不许拼）。
if (location.hash.startsWith("#find-test")) {
  document.body.classList.add("dragging", "dragging-x"); // 关过渡，只量终态
  const bad = [];
  const seen = {};
  const q = "Portio";

  // 自己重扫一遍 buffer，不借 findScan——自己验自己没有意义。
  // 折行口径跟 findScan 对齐：先把 isWrapped 的连续行拼成一条逻辑行再数，
  // 免得窄终端里一个词被折成两半，逐行扫凭空少算一处。
  function recount(needle) {
    const buf = term?.buffer.active;
    if (!buf) return [];
    const out = [];
    const low = needle.toLowerCase();
    let group = [];
    const flush = () => {
      if (!group.length) return;
      const text = group.map(({ line }) => line.translateToString(true)).join("");
      const hay = text.toLowerCase();
      let at = hay.indexOf(low);
      while (at !== -1) {
        out.push({ row: group[0].row, col: at });
        at = hay.indexOf(low, at + low.length);
      }
      group = [];
    };
    for (let row = 0; row < buf.length; row += 1) {
      const line = buf.getLine(row);
      if (!line) { flush(); continue; }
      if (line.isWrapped && group.length) group.push({ row, line });
      else { flush(); group = [{ row, line }]; }
    }
    flush();
    return out;
  }

  // 逐格重扫：宽字符占两格却只出一个字符，所以"字符下标"和"格号"是两件事。
  // 这个函数按格走、把每个字符记到它所在的格号上，命中给的是真格号——用来抓
  // "把字符下标当格号，遇到中文就整体偏一位"这类退化。
  function recountCells(needle) {
    const buf = term?.buffer.active;
    if (!buf) return [];
    const out = [];
    const low = needle.toLowerCase();
    for (let row = 0; row < buf.length; row += 1) {
      const line = buf.getLine(row);
      if (!line) continue;
      let chars = "";
      const cellOf = [];
      for (let c = 0; c < line.length; c += 1) {
        const cell = line.getCell(c);
        const s = cell ? cell.getChars() : "";
        for (let k = 0; k < s.length; k += 1) cellOf.push(c);
        chars += s;
      }
      const hay = chars.toLowerCase();
      let at = hay.indexOf(low);
      while (at !== -1) {
        out.push({ row, col: cellOf[at] });
        at = hay.indexOf(low, at + low.length);
      }
    }
    return out;
  }

  function run() {
    findToggle(true);
    findInput.value = q;
    findRefresh();

    // ① 计数：自扫条数 vs 查找认为的条数 vs 面板上那行字
    const mine = recount(q);
    seen.hits = mine.length;
    seen.label = findCount.textContent;
    if (!mine.length) bad.push(`终端里扫不到 ${q}，用例前提没成立`);
    if (mine.length !== findHits.all.length) {
      bad.push(`条数不一致：自扫 ${mine.length} 条，查找认为 ${findHits.all.length} 条`);
    }
    if (findCount.textContent !== `1/${mine.length}`) {
      bad.push(`计数文字是 ${findCount.textContent}，应为 1/${mine.length}`);
    }
    // ①b 全量高亮：每条命中都要有底色装饰（跨折行的一条可能切成两段，按段数核）
    const wantSegs = findHits.all.reduce((n, h) => n + findSegments(h).length, 0);
    seen.decos = [findHits.decos.length, wantSegs];
    if (findHits.decos.length !== wantSegs) {
      bad.push(`全量命中高亮应铺 ${wantSegs} 段，实际 ${findHits.decos.length} 段`);
    }
    if (findHits.marks.length !== findHits.decos.length) {
      bad.push(`marker 与 decoration 数量不一致：${findHits.marks.length} / ${findHits.decos.length}`);
    }

    // ② 坐标：逐条真的跳过去，看终端选出来的是不是查询词本身
    //    （选区是按格取的，所以这条同时验了"列号是格号而不是字符下标"——中文行上会露馅）
    const offBy = [];
    for (let i = 0; i < findHits.all.length; i += 1) {
      findHits.at = i - 1;
      findJump(1);
      const got = term.getSelection();
      if (got.toLowerCase() !== q.toLowerCase()) offBy.push({ i, row: findHits.all[i].row, got });
    }
    if (offBy.length) bad.push(`按命中跳过去，选出来的不是查询词：${JSON.stringify(offBy.slice(0, 3))}`);

    // ③ 首跳落在第 1 条，并真的选中了它
    findHits.at = -1;
    findJump(1);
    const sel = term.getSelection();
    seen.sel = sel;
    if (findHits.at !== 0) bad.push(`首跳应落在第 1 条，实际序号 ${findHits.at}`);
    if (sel.toLowerCase() !== q.toLowerCase()) {
      bad.push(`跳转后选中的是 ${JSON.stringify(sel)}，应等于 ${JSON.stringify(q)}`);
    }

    // ④ 环回：首跳 (-1,+1)→0、(-1,-1)→末条、末条再往后回 0、0 往前回到末条、没有命中返回 -1
    const cases = [[5, -1, 1, 0], [5, -1, -1, 4], [5, 4, 1, 0], [5, 0, -1, 4], [0, 0, 1, -1]];
    seen.step = cases.map(([n, a, d]) => findStep(n, a, d));
    cases.forEach(([n, a, d, want]) => {
      if (findStep(n, a, d) !== want) bad.push(`findStep(${n},${a},${d}) 得 ${findStep(n, a, d)}，应为 ${want}`);
    });
    // 真按一遍末条往后：要绕回第 1 条并选中它
    findHits.at = findHits.all.length - 1;
    findJump(1);
    if (findHits.at !== 0) bad.push(`末条往后应绕回第 1 条，实际序号 ${findHits.at}`);
    if (term.getSelection().toLowerCase() !== q.toLowerCase()) bad.push("绕回第 1 条后选中的不是查询词");

    // ⑤ 无命中转红；把查询词改回来要能摘掉红色
    findInput.value = "__portio_no_such_token__";
    findRefresh();
    seen.nohit = findCount.textContent;
    if (findCount.textContent !== "0/0") bad.push(`无命中时计数应 0/0，实际 ${findCount.textContent}`);
    if (!findCount.classList.contains("bad")) bad.push("无命中时计数没转红（缺 .bad）");
    if (findHits.all.length) bad.push("无命中时不该有命中条目");
    if (findHits.decos.length) bad.push(`无命中时还留着 ${findHits.decos.length} 段装饰`);
    findInput.value = q;
    findRefresh();
    if (findCount.classList.contains("bad")) bad.push("改回有命中的词后红色没摘掉");

    // ⑥ 查找条在终端面板里：不越左右缘、不压标题条、别窄到看不清
    const pane = document.querySelector(".pane.term").getBoundingClientRect();
    const head = document.querySelector(".pane.term .pane-head").getBoundingClientRect();
    const bar = findBar.getBoundingClientRect();
    seen.geom = {
      w: Math.round(bar.width),
      gapRight: Math.round(pane.right - bar.right),
      gapHead: Math.round(bar.top - head.bottom),
    };
    if (bar.right > pane.right + 1) bad.push(`查找条右侧越出终端面板 ${Math.round(bar.right - pane.right)}px`);
    if (bar.left < pane.left - 1) bad.push(`查找条左侧越出终端面板 ${Math.round(pane.left - bar.left)}px`);
    if (bar.top < head.bottom - 1) bad.push(`查找条压住了标题条 ${Math.round(head.bottom - bar.top)}px`);
    if (seen.geom.w < 160) bad.push(`查找条只有 ${seen.geom.w}px 宽，输入框会被挤没`);

    // ⑦ 关掉：open 态撤掉、终端不留高亮、序号复位
    findToggle(false);
    if (findBar.classList.contains("open")) bad.push("关掉后查找条还是 open 态");
    if (term.getSelection()) bad.push("关掉后终端还留着高亮");
    if (findHits.decos.length) bad.push(`关掉后还留着 ${findHits.decos.length} 段命中底色`);
    if (findHits.at !== -1) bad.push(`关掉后命中序号没复位（现在 ${findHits.at}）`);

    // 收拾现场：让这个页在真浏览器里打开也回到正常态
    findInput.value = "";
    findHits.q = "";
    findHits.all = [];
    findHits.at = -1;
    findPaint();
    document.body.classList.remove("dragging", "dragging-x");

    longPhase();
  }

  // ---------- ⑧ 长 buffer：写 800 行，每 10 行一处命中（共 80 处）----------
  // 这一段专治"只在短 banner 上看着对"：真实远端输出里有中文（宽字符占两格）、有 emoji（代理对占两格）、
  // 有 ANSI 颜色控制符、有组合字符，而且早就滚进滚动缓冲了。命中落在这些行上，列号一偏就全偏。
  // 800 行是"一天的日志尾巴"的量级，同时也第一次量出"边打边扫"的真实开销。
  const q2 = "Portio_long";
  const LINES = 800;
  const longWant = LINES / 10;

  function longPhase() {
    let block = "";
    for (let i = 1; i <= LINES; i += 1) {
      let body;
      if (i % 10 === 0) {
        const tag = `Portio_long_${String(i).padStart(3, "0")}`;
        if (i % 40 === 20) body = `😀 表情 ${tag} 尾巴`;        // emoji 是代理对：两个 code unit 占两格
        else if (i % 20 === 0) body = `中文宽字符 ${tag} 尾巴`;   // 宽字符在查询词前面，列号要跨过它们
        else body = `\x1b[36m${tag}\x1b[0m 带色`;                // 查询词被 ANSI 颜色包着
      } else if (i % 25 === 0) {
        body = "半个词 Portio_lon 不算命中";                     // 少个尾字母的诱饵：needle 截短时会多算
      } else if (i % 40 === 7) {
        body = "e\u0301 组合字符 也不算命中";                    // 组合字符：一个格子里两个 code unit
      } else {
        body = `第 ${i} 行普通输出，这一行没什么特别的`;
      }
      block += `${body}\r\n`;
    }
    term.write(block);

    let t2 = 0;
    (function waitLong() {
      const got = recount(q2).length;
      if (got < longWant && t2 < 200) {
        t2 += 1;
        setTimeout(waitLong, 50);
        return;
      }
      checkLong(got);
      wrapPhase();
    })();
  }

  // ---------- ⑨ 跨折行：长命令折成两行时，命中的那一截骑在折点上 ----------
  // 逐行扫永远搜不到这种命中，用户只会说"明明终端里有，就是搜不出来"。这里不看条数对不对，
  // 只看三件事：① 拼起来才存在的词要搜得到，且起点落在折点前那一行的确切格号上
  // ② 跳过去选中的是整串（选区真的绕过了折行，不许被截成半截）
  // ③ 两个硬换行各写一半、拼起来正好能凑成的词，不许被算成命中。
  const q3 = "Portio_wrap";
  function wrapPhase() {
    // 填 cols-4 个 w，查询词正好从第 cols-4 格起：前 4 个字符留在折行前那一行
    const filler = "w".repeat(Math.max(1, term.cols - 4));
    term.write(`\r\n${filler}${q3} 尾巴\r\n`);
    term.write("\r\nabc\r\ndef\r\n"); // 诱饵：硬换行两侧各一半，拼起来才是 "abcdef"
    let t3 = 0;
    (function waitWrap() {
      const hit = findScan(q3)[0];
      if (!hit && t3 < 60) {
        t3 += 1;
        setTimeout(waitWrap, 50);
        return;
      }
      checkWrap(hit);
      finish();
    })();
  }

  function checkWrap(hit) {
    const cols = term.cols;
    seen.wrap = { cols, col: hit?.col, span: hit?.span };
    if (!hit) {
      bad.push(`跨折行的 ${q3} 搜不到（退回逐行扫了？）`);
      return;
    }
    const found = findScan(q3);
    if (found.length !== 1) bad.push(`跨折行命中应 1 处，实际 ${found.length} 处`);
    if (hit.col !== cols - 4) bad.push(`折行命中的起点在第 ${hit.col} 格，应为第 ${cols - 4} 格`);
    // 长度必须超出本行剩下的格数，否则说明这一条根本没绕过折行
    const left = cols - hit.col;
    if (!(hit.span > left)) bad.push(`跨折行长度 ${hit.span} 没超出本行剩余 ${left} 格`);

    findInput.value = q3;
    findRefresh();
    findHits.at = -1;
    findJump(1);
    const sel = term.getSelection();
    seen.wrap.sel = sel;
    if (sel.toLowerCase() !== q3.toLowerCase()) {
      bad.push(`跨折行跳过去选中的是 ${JSON.stringify(sel)}，应是整串 ${JSON.stringify(q3)}`);
    }

    findInput.value = "abcdef";
    findRefresh();
    seen.wrap.hard = findHits.all.length;
    if (findHits.all.length !== 0) {
      bad.push(`硬换行两侧各一半的词被算成了 ${findHits.all.length} 处命中，拼折行不能越过硬换行`);
    }

    findInput.value = "";
    findHits.q = "";
    findHits.all = [];
    findHits.at = -1;
    findPaint();
    if (term) term.clearSelection();
  }

  // 量一次"边打边扫"要扫多少东西：每次按键都会把整段 buffer 重扫一遍，
  // 这里记下行数与扫过的字符数——这条判据能抓住"只扫可视区"这种偷工（那样会漏掉滚动缓冲里的命中）。
  // （耗时在这里量不到：无头 Chrome 的虚拟时间把 performance.now 冻在定时器回调里，前后读数完全相同，
  //   所以这里只报规模，不报毫秒。）
  function scanCost(needle) {
    const buf = term.buffer.active;
    let rows = 0;
    let chars = 0;
    for (let row = 0; row < buf.length; row += 1) {
      const line = buf.getLine(row);
      if (!line) continue;
      rows += 1;
      chars += line.translateToString(true).length;
    }
    const got = findScan(needle).length;
    return { rows, chars, hits: got };
  }

  function checkLong(flushed) {
    seen.long = { wrote: longWant, flushed };
    if (flushed !== longWant) bad.push(`长 buffer 素材没写全：应 ${longWant} 处，实际 ${flushed} 处`);

    findInput.value = q2;
    findRefresh();
    const all = findHits.all;
    seen.long.hits = all.length;
    seen.long.label = findCount.textContent;
    if (all.length !== longWant) bad.push(`长 buffer 计数是 ${all.length}，应为 ${longWant}`);
    if (findCount.textContent !== `1/${longWant}`) {
      bad.push(`长 buffer 计数文字是 ${findCount.textContent}，应为 1/${longWant}`);
    }

    // 8a 逐格对：宽字符占两格只出一个字符，字符下标 ≠ 格号，两套扫法必须给出同一个格号
    const cells = recountCells(q2);
    if (cells.length !== all.length) {
      bad.push(`逐格扫得 ${cells.length} 条，查找认为 ${all.length} 条`);
    }
    const off = [];
    for (let i = 0; i < Math.min(cells.length, all.length); i += 1) {
      if (cells[i].row !== all[i].row || cells[i].col !== all[i].col) {
        off.push({ row: all[i].row, findCol: all[i].col, cellCol: cells[i].col });
      }
    }
    if (off.length) {
      bad.push(`列号对不上（把字符下标当成了格号？）：${JSON.stringify(off.slice(0, 3))}`);
    }

    // 8b 逐条跳过去，选区必须是查询词本身——中文行、emoji 行、带色行都走一遍
    const selBad = [];
    for (let i = 0; i < all.length; i += 1) {
      findHits.at = i - 1;
      findJump(1);
      const got = term.getSelection();
      if (got !== q2) selBad.push({ i, row: all[i].row, got });
    }
    if (selBad.length) bad.push(`长 buffer 里跳过去选到的不是查询词：${JSON.stringify(selBad.slice(0, 3))}`);

    // 8c 中间那条要落在视野中间：scrollToLine 的落点就是"命中行 - 半屏"
    const mid = Math.floor(term.rows / 2);
    const buf = term.buffer.active;
    const midAt = Math.floor(all.length / 2);
    findHits.at = midAt - 1;
    findJump(1);
    const hitMid = all[midAt];
    const wantY = Math.min(Math.max(0, hitMid.row - mid), buf.baseY);
    seen.long.center = { at: midAt, row: hitMid.row, viewportY: buf.viewportY, wantY, rows: term.rows, baseY: buf.baseY };
    if (Math.abs(buf.viewportY - wantY) > 1) {
      bad.push(`中间那条没滚到视野中间：viewportY ${buf.viewportY}，应 ${wantY}`);
    }
    if (hitMid.row < buf.viewportY || hitMid.row >= buf.viewportY + term.rows) {
      bad.push(`中间那条不在可视区里：行 ${hitMid.row}、视野 ${buf.viewportY}–${buf.viewportY + term.rows}`);
    }

    // 8d 最后一条：贴底时允许被夹住，但必须真的可见，且确实滚到底
    findHits.at = 0;
    findJump(-1);
    const hitLast = all[all.length - 1];
    seen.long.last = { at: findHits.at, row: hitLast.row, viewportY: buf.viewportY, baseY: buf.baseY, rows: term.rows };
    if (findHits.at !== all.length - 1) bad.push(`往前一步应落到末条，实际序号 ${findHits.at}`);
    if (buf.viewportY !== buf.baseY) bad.push(`末条没把视野滚到底：${buf.viewportY} 而非 ${buf.baseY}`);
    if (hitLast.row < buf.viewportY || hitLast.row >= buf.viewportY + term.rows) {
      bad.push(`末条不在可视区里：行 ${hitLast.row}、视野 ${buf.viewportY}–${buf.viewportY + term.rows}`);
    }

    // 8e 滚进滚动缓冲的旧行还在：整段重扫一遍条数不能变少
    const after = recountCells(q2).length;
    seen.long.after = after;
    if (after !== longWant) bad.push(`滚过之后命中条数掉了：${after}，应为 ${longWant}`);
    if (buf.baseY <= 0) bad.push(`写完 ${LINES} 行都没产生滚动，长 buffer 前提不成立`);

    // 8f "边打边扫"的扫描规模：每次按键都要把整段 buffer 重扫一遍，不能只扫可视区
    //    （只扫可视区会漏掉滚动缓冲里的命中，这条判据专门拦那种偷工）
    const cost = scanCost(q2);
    seen.long.scan = cost;
    if (cost.rows < LINES) bad.push(`只扫到 ${cost.rows} 行，应至少 ${LINES} 行`);
    if (cost.chars < 15000) bad.push(`只扫了 ${cost.chars} 个字符，整段 buffer 应有一万六左右`);
    if (cost.hits !== longWant) bad.push(`扫描复现的命中是 ${cost.hits} 条，应为 ${longWant}`);

    // 收拾现场
    findInput.value = "";
    findHits.q = "";
    findHits.all = [];
    findHits.at = -1;
    findPaint();
    if (term) term.clearSelection();
  }

  function finish() {
    document.title = bad.length === 0
      ? `FIND-SELFTEST-OK ${JSON.stringify(seen)}`
      : `FIND-SELFTEST-FAIL ${JSON.stringify(bad)} ${JSON.stringify(seen)}`;
  }

  // 终端的 banner 是异步写进 buffer 的，等它真落了再开始量（最多等 3 秒）
  // 先自己补一行：一行里塞 4 个大小写不同的查询词，这样"一行多处命中"与"多条环回"才真的被走一遍；
  // 末尾再放两个不带尾字母的 "Porti"，用来验"少扫一个字"这种退化会不会被计数抓到
  term?.write("\r\nPortio / portio / PORTIO —— 三处大小写，另加 Portio 收尾，另有 Porti、Porti 两个半截词\r\n");
  const want = 5;
  let tries = 0;
  (function wait() {
    if (!term) ensureTerminal();
    const got = recount(q).length;
    if (got < want && tries < 60) {
      tries += 1;
      setTimeout(wait, 50);
      return;
    }
    if (!got) bad.push(`等了 3 秒终端 buffer 里还没有 ${q}`);
    else if (got !== want) bad.push(`用例素材条数不对：应 ${want} 处，实际 ${got} 处`);
    run();
  })();
}
// ---------- #find-pane-test：分屏之后，查找只认"当前格" ----------
// M9 以前只验了单格：一格终端里搜索，怎么都对。分屏之后冒出一个真问题——查找条记住的是"上一格的行号"，
// 点一下别的格换焦点，计数还是旧格的、Enter 跳过去在**新格**的错行上高亮。用户看到的是"计数有、地方不对"，
// 这种 bug 不会报错，只会让人觉得"搜索不准"。这段把四格各写进自己的标记词，然后走一遍：
//   ① A 格开着查找条查到 3 处并选中第 1 处；② 切到 C 格（等价于点一下那格）——计数、命中、选区都必须立刻换成 C 格的；
//   ③ 在 C 格查它自己的词，逐条跳转只许动 C 格；④ 切回 B 格，计数再换一次；⑤ 关掉后四格都不许留高亮。
if (location.hash === "#find-pane-test") {
  (function paneFindTest() {
    document.body.classList.add("dragging", "dragging-x"); // 关过渡，只量终态
    const bad = [];
    const seen = {};
    const tab = tabById(activeId);
    if (!tab) {
      document.title = "FIND-PANE-SELFTEST-FAIL no-tab";
      return;
    }

    // 一格 → 四格（点标题条上的分屏钮走的是同一个函数）
    while (tab.cells.length < 4) splitTab(tab, "v");
    const cells = tab.cells;
    const marks = ["TOKENA", "TOKENB", "TOKENC", "TOKEND"];
    const wants = [3, 1, 2, 1];

    // 按格扫一遍某一格的 buffer（不借 findScan，免得自己验自己）
    function recountIn(t, needle) {
      const buf = t?.buffer.active;
      if (!buf) return [];
      const out = [];
      const low = needle.toLowerCase();
      for (let row = 0; row < buf.length; row += 1) {
        const line = buf.getLine(row);
        if (!line) continue;
        const hay = line.translateToString(true).toLowerCase();
        let at = hay.indexOf(low);
        while (at !== -1) {
          out.push({ row, col: at });
          at = hay.indexOf(low, at + low.length);
        }
      }
      return out;
    }

    // 四格各写自己的标记词，别格的词一格都不许出现——判"搜错了格"全靠这个。
    // 标记词放在行首：分屏之后每格只有二十来列，词要是不够前面就会被折到下一行，
    // 那样"按整词搜"会搜不到（第一版就是这么假失败的）。
    cells.forEach((c, i) => {
      let block = "";
      for (let k = 0; k < wants[i]; k += 1) block += `${marks[i]} 第 ${k + 1} 处，中文尾巴\r\n`;
      c.term.write(block);
    });

    let tries = 0;
    (function waitFlush() {
      const ready = cells.every((c, i) => recountIn(c.term, marks[i]).length >= wants[i]);
      if (!ready && tries < 80) {
        tries += 1;
        setTimeout(waitFlush, 50);
        return;
      }
      if (!ready) {
        const got = cells.map((c, i) => recountIn(c.term, marks[i]).length);
        seen.debug = {
          cells: cells.length,
          bufLen: cells.map((c) => c.term.buffer.active.length),
          line0: cells.map((c) => (c.term.buffer.active.getLine(0)?.translateToString(true) ?? "").slice(0, 32)),
        };
        bad.push(`四格素材没写全：实际 ${JSON.stringify(got)}，应 ${JSON.stringify(wants)}`);
        finish();
        return;
      }
      run();
    })();

    function othersClean(except) {
      return cells.filter((c) => c !== except && c.term.getSelection()).map((c) => c.id);
    }

    function run() {
      // ① A 格：查到 3 处，首跳选中第 1 处
      setActiveCell(tab, cells[0]);
      findToggle(true);
      findInput.value = marks[0];
      findRefresh();
      seen.a = { label: findCount.textContent, hits: findHits.all.length };
      if (findHits.all.length !== wants[0]) bad.push(`A 格应查 ${wants[0]} 处，实际 ${findHits.all.length} 处`);
      if (findCount.textContent !== `1/${wants[0]}`) {
        bad.push(`A 格计数文字是 ${findCount.textContent}，应 1/${wants[0]}`);
      }
      if (cells[0].term.getSelection() !== marks[0]) {
        bad.push(`A 格跳转后选中的是 ${JSON.stringify(cells[0].term.getSelection())}`);
      }

      // ② 切到 C 格：这个查询词在 C 格里一处都没有，计数必须立刻变成 0/0 并转红
      setActiveCell(tab, cells[2]);
      seen.switch = {
        label: findCount.textContent,
        hits: findHits.all.length,
        termIsC: findHits.term === cells[2].term,
        aSel: cells[0].term.getSelection(),
      };
      if (!seen.switch.termIsC) bad.push("切格之后查找还记着上一格的 buffer（没有重扫）");
      if (findHits.all.length !== 0) {
        bad.push(`C 格里一处 ${marks[0]} 都没有，却报了 ${findHits.all.length} 处`);
      }
      if (findCount.textContent !== "0/0") bad.push(`切格后计数应 0/0，实际 ${findCount.textContent}`);
      if (!findCount.classList.contains("bad")) bad.push("切格后无命中没转红");
      if (seen.switch.aSel !== "") bad.push("A 格还留着上一轮查询的高亮");

      // ③ C 格查自己的词：2 处，逐条跳转只许动 C 格
      findInput.value = marks[2];
      findRefresh();
      seen.c = { label: findCount.textContent, hits: findHits.all.length };
      if (findHits.all.length !== wants[2]) bad.push(`C 格应查 ${wants[2]} 处，实际 ${findHits.all.length} 处`);
      if (findCount.textContent !== `1/${wants[2]}`) {
        bad.push(`C 格计数文字是 ${findCount.textContent}，应 1/${wants[2]}`);
      }
      const cBad = [];
      for (let i = 0; i < findHits.all.length; i += 1) {
        findHits.at = i - 1;
        findJump(1);
        if (cells[2].term.getSelection() !== marks[2]) {
          cBad.push({ i, row: findHits.all[i].row, got: cells[2].term.getSelection() });
        }
      }
      seen.c.jumps = cBad.length;
      if (cBad.length) bad.push(`C 格里跳转选到的不是查询词：${JSON.stringify(cBad.slice(0, 3))}`);
      const dirty = othersClean(cells[2]);
      if (dirty.length) bad.push(`跳转把选区留在了别的格：${JSON.stringify(dirty)}`);

      // ④ 切回 B 格：B 格的词只有 1 处，计数跟着换成 B 格的
      findInput.value = marks[1];
      findRefresh(); // 此时还在 C 格，B 格的词在 C 格里 0 处
      if (findHits.all.length !== 0) bad.push(`C 格里不该有 ${marks[1]}`);
      setActiveCell(tab, cells[1]);
      seen.b = { label: findCount.textContent, hits: findHits.all.length };
      if (findHits.all.length !== wants[1]) bad.push(`B 格应查 ${wants[1]} 处，实际 ${findHits.all.length} 处`);
      if (findCount.textContent !== `1/${wants[1]}`) {
        bad.push(`B 格计数文字是 ${findCount.textContent}，应 1/${wants[1]}`);
      }
      if (cells[1].term.getSelection() !== marks[1]) bad.push("B 格跳转没选中查询词");

      // ⑤ 关掉：四格都不许留高亮，序号复位
      findToggle(false);
      const left = cells.filter((c) => c.term.getSelection()).map((c) => c.id);
      if (left.length) bad.push(`关掉查找后还有格留着高亮：${JSON.stringify(left)}`);
      if (findHits.at !== -1) bad.push(`关掉后命中序号没复位（现在 ${findHits.at}）`);

      // 收拾现场，让这个页在真浏览器里打开也回到正常态
      findInput.value = "";
      findHits.q = "";
      findHits.all = [];
      findHits.at = -1;
      findHits.term = null;
      findPaint();
      document.body.classList.remove("dragging", "dragging-x");
      finish();
    }

    function finish() {
      document.title = bad.length === 0
        ? `FIND-PANE-SELFTEST-OK ${JSON.stringify(seen)}`
        : `FIND-PANE-SELFTEST-FAIL ${JSON.stringify(bad)} ${JSON.stringify(seen)}`;
    }
  })();
}

// ---------- 无头自检：#density-test（密度三档：紧凑 / 标准 / 宽松） ----------
// 设置里能切三档，差别只在 --row（24 / 28 / 32）：面板标题条、文件栏、文件行、
// 传输行都跟着变高。这里量的是"切完高度一定对、位置一点也不许动"：
//   ① 每档 --row 读出来的值与档位对得上（24 / 28 / 32），相邻两档正好差 4px；
//   ② 八处行高元素（会话栏标题、终端标题条、文件标题条、两个文件栏、一条文件行、传输标题条、一条传输行）
//      高度在三档里都严丝合缝等于 --row；
//   ③ 同一个元素在相邻两档之间差的正好是 4px（不多不少）——差多了说明某处用了别的数；
//   ④ 切档只许改高度，左右位置与宽度一点都不许动（横向错位是这类 bug 最常见的样子）；
//   ⑤ 切完窗口不横向溢出、导入菜单不溢出会话栏；
//   ⑥ 设置里的分段控件跟着走，三档来回切都能回到标准。
// 需要人手动塞一条文件行与一条传输行进来量，量完再拿掉。
if (location.hash === "#density-test") {
  (function densityTest() {
    document.body.classList.add("dragging", "dragging-x"); // 关过渡，只量终态
    const bad = [];
    const seen = {};
    const prev = root.dataset.density ?? "standard";

    // 无头下文件列表只有一行提示、传输队列是空的，先塞两条真行进来
    const injected = [];
    function injectRow(host, cls, html) {
      if (!host) return null;
      const row = document.createElement("div");
      row.className = cls;
      row.innerHTML = html;
      host.insertBefore(row, host.firstChild);
      injected.push(row);
      return row;
    }
    const remoteRow = injectRow(
      document.getElementById("remote-list"),
      "fp-row has-perm",
      `<span class="n"><span class="ico">${ICO_DIR}</span><span class="nm">etc</span></span><span class="pm">drwxr-xr-x</span>` +
        '<span class="sz">—</span><span class="tm">2026-11-19 10:24</span>',
    );
    const localRow = injectRow(
      document.getElementById("local-list"),
      "fp-row",
      '<span class="n"><span class="ico"></span><span class="nm">notes.md</span></span><span class="sz">1.2 KB</span>' +
        '<span class="tm">2026-11-19 10:24</span>',
    );
    const trHost = document.querySelector(".drawer-body");
    const trRow = injectRow(
      trHost,
      "tr",
      `<span class="ico">${ICO_UP}</span><span class="nm">bundle.zip</span>` +
        '<span class="meta">42% · 1.2 MB/s</span>',
    );

    const landmarks = [
      ["sessHead", () => document.querySelector(".sidebar h2")],
      ["termHead", () => document.querySelector(".pane.term .pane-head")],
      ["filesHead", () => document.querySelector(".pane.files .pane-head")],
      ["remoteBar", () => document.querySelector('.fp-block[data-side="remote"] .fp-bar')],
      ["localBar", () => document.querySelector('.fp-block[data-side="local"] .fp-bar')],
      ["remoteRow", () => remoteRow],
      ["localRow", () => localRow],
      ["drawerHead", () => document.getElementById("drawer-head")],
      ["trRow", () => trRow],
    ];

    function measure(density) {
      applyDensity(density);
      void document.body.offsetHeight; // 强制重排，量终态
      const rowRaw = getComputedStyle(root).getPropertyValue("--row").trim();
      const rowPx = Math.round(parseFloat(rowRaw) * 2) / 2;
      const out = { row: rowPx, raw: rowRaw, items: {} };
      for (const [key, pick] of landmarks) {
        const el = pick();
        if (!el) continue;
        const r = el.getBoundingClientRect();
        out.items[key] = {
          h: Math.round(r.height * 2) / 2,
          left: Math.round(r.left),
          w: Math.round(r.width),
        };
      }
      return out;
    }

    function finish() {
      // 收拾现场：拿掉塞进去的两条、还原密度与 body 类
      for (const row of injected) row.remove();
      applyDensity(prev);
      document.body.classList.remove("dragging", "dragging-x");
      seen.back = { density: root.dataset.density, row: Math.round(parseFloat(getComputedStyle(root).getPropertyValue("--row")) || 0) };
      if (seen.back.density !== prev) bad.push(`切回原档位后是 ${seen.back.density}，应为 ${prev}`);
      const title = bad.length
        ? `DENSITY-SELFTEST-FAIL ${JSON.stringify(bad)} ${JSON.stringify(seen)}`
        : `DENSITY-SELFTEST-OK ${JSON.stringify(seen)}`;
      document.title = title;
    }

    try {
      const std = measure("standard");
      const cmp = measure("compact");
      const wide = measure("comfortable"); // 第三档「宽松」：多一档就必须多量一遍，别只量两档
      seen.standard = std;
      seen.compact = cmp;
      seen.comfortable = wide;
      seen.delta = { row: Math.round((std.row - cmp.row) * 2) / 2, wide: Math.round((wide.row - std.row) * 2) / 2 };

      if (std.row !== 28) bad.push(`标准档 --row 是 ${std.row}px，应为 28px`);
      if (cmp.row !== 24) bad.push(`紧凑档 --row 是 ${cmp.row}px，应为 24px`);
      if (wide.row !== 32) bad.push(`宽松档 --row 是 ${wide.row}px，应为 32px`);
      if (seen.delta.row !== 4) bad.push(`紧凑与标准只该差 4px，实际差 ${seen.delta.row}px`);
      if (seen.delta.wide !== 4) bad.push(`标准与宽松只该差 4px，实际差 ${seen.delta.wide}px`);

      const keys = Object.keys(std.items);
      if (keys.length < landmarks.length) {
        bad.push(`只找到了 ${keys.length} 处行高元素，应有 ${landmarks.length} 处（${JSON.stringify(keys)}）`);
      }
      for (const key of keys) {
        const a = std.items[key];
        const b = cmp.items[key];
        // 抽屉 / 传输行在空态是隐藏的，量到 0 是"没显示"，不是"行高不跟密度"：跳过断言，别误报。
        if (a && a.h === 0) continue;
        if (!b) {
          bad.push(`${key} 在紧凑档量不到`);
          continue;
        }
        if (Math.abs(a.h - std.row) > 0.6) bad.push(`${key} 标准档高 ${a.h}px，应等于 --row ${std.row}px`);
        if (Math.abs(b.h - cmp.row) > 0.6) bad.push(`${key} 紧凑档高 ${b.h}px，应等于 --row ${cmp.row}px`);
        if (Math.abs((a.h - b.h) - 4) > 0.6) bad.push(`${key} 两档高度差 ${Math.round((a.h - b.h) * 2) / 2}px，应正好 4px`);
        // 第三档「宽松」也要逐处核一遍：加一档最容易漏改某处写死的行高
        const w = wide.items[key];
        if (!w) {
          bad.push(`${key} 在宽松档量不到`);
          continue;
        }
        if (Math.abs(w.h - wide.row) > 0.6) bad.push(`${key} 宽松档高 ${w.h}px，应等于 --row ${wide.row}px`);
        if (Math.abs((w.h - a.h) - 4) > 0.6) bad.push(`${key} 标准→宽松差 ${Math.round((w.h - a.h) * 2) / 2}px，应正好 4px`);
        if (Math.abs(a.left - w.left) > 1) bad.push(`${key} 切到宽松档后左右动了 ${a.left} → ${w.left}`);
        if (Math.abs(a.w - w.w) > 1) bad.push(`${key} 切到宽松档后宽度变了 ${a.w} → ${w.w}`);
        // 切档只许改高度：横向一动就说明有东西重排了
        if (Math.abs(a.left - b.left) > 1) bad.push(`${key} 切档后左右动了 ${a.left} → ${b.left}`);
        if (Math.abs(a.w - b.w) > 1) bad.push(`${key} 切档后宽度变了 ${a.w} → ${b.w}`);
      }

      // 段落控件得跟着走（设置面板打开状态下才量得到，无头里它一直在 DOM 里）
      for (const d of ["compact", "standard", "comfortable"]) {
        applyDensity(d);
        const on = document.querySelector('#seg-density button.on');
        if (!on) bad.push(`${d} 档下设置里的密度控件没有选中项`);
        else if (on.dataset.v !== d) bad.push(`${d} 档下选中的是 ${on.dataset.v}`);
      }

      // 切完不许横向溢出
      applyDensity("compact");
      void document.body.offsetHeight;
      const de = document.documentElement;
      seen.compactOverflow = de.scrollWidth - window.innerWidth;
      if (seen.compactOverflow > 1) bad.push(`紧凑档下窗口横向溢出 ${seen.compactOverflow}px`);
      const actions = document.getElementById("sess-actions");
      if (actions) {
        const over = actions.scrollWidth - actions.clientWidth;
        seen.actionsOverflow = over;
        if (over > 1) bad.push(`紧凑档下导入那排横向溢出 ${over}px`);
      }
    } catch (err) {
      bad.push(`量密度的过程抛了异常：${err && err.message ? err.message : err}`);
    }
    finish();
  })();
}

// ---------- 无头自检：#connect-entry-test（三类连接入口，外加"新建连接必须从空白起"） ----------
// 清单 §2 的 M2 要求"新建连接 / 快速连接一行回车 / 双击会话"三条路都能走到连接面板、字段带对。
// 这三条路最终都落在 openConnect() 上，所以这里按入口一条条点，读面板六个字段。
// 顺带钉死一条容易被忽略的：改过一台密钥登录的会话之后，点「新建连接」必须回到空白——
// 端口回 22、认证回口令、私钥路径清空，两个字段框的显示也跟着换回来。
if (location.hash === "#connect-entry-test") {
  (function connectEntryTest() {
    const bad = [];
    const seen = {};
    const el = (id) => document.getElementById(id);
    const readPanel = () => ({
      open: modal.classList.contains("open"),
      host: el("f-host").value,
      port: el("f-port").value,
      user: el("f-user").value,
      auth: el("f-auth").value,
      key: el("f-key").value,
      pwd: el("f-password").value,
      keyShown: el("field-key").hidden === false,
      pwdShown: el("field-password").hidden === false,
    });
    function expect(tag, got, want) {
      if (JSON.stringify(got) !== JSON.stringify(want)) {
        bad.push(`${tag}：${JSON.stringify(got)} ≠ ${JSON.stringify(want)}`);
      }
    }
    function reset() {
      modal.classList.remove("open");
      sessionStore.records = [];
      renderSessions();
    }

    try {
      // ① 先弄脏：按"密钥 + 2222 端口"的旧会话打开面板，再关掉
      openConnect({
        host: "old.example.com",
        port: 2222,
        user: "root",
        auth: "key",
        keyfile: "C:/Users/me/.ssh/id_ed25519",
      });
      reset();
      el("btn-new").click();
      const fresh = readPanel();
      seen.fresh = fresh;
      expect("新建连接 开面板", fresh.open, true);
      expect("新建连接 主机清空", fresh.host, "");
      expect("新建连接 端口回 22", fresh.port, "22");
      expect("新建连接 认证回口令", fresh.auth, "password");
      expect("新建连接 私钥路径清空", fresh.key, "");
      expect("新建连接 私钥框收起", fresh.keyShown, false);
      expect("新建连接 口令框露出", fresh.pwdShown, true);
      expect("新建连接 口令框清空", fresh.pwd, "");

      // ② 快速连接：一行写完回车
      reset();
      el("quick-input").value = "deploy@10.0.8.12:2222";
      el("quick-input").dispatchEvent(
        new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }),
      );
      const quick = readPanel();
      seen.quick = quick;
      expect("快速连接 开面板", quick.open, true);
      expect("快速连接 主机", quick.host, "10.0.8.12");
      expect("快速连接 端口", quick.port, "2222");
      expect("快速连接 用户", quick.user, "deploy");
      expect("快速连接 认证", quick.auth, "password");
      expect("快速连接 口令框露出", quick.pwdShown, true);

      // ③ 双击会话（口令认证那台；密钥认证双击是直接连，不进面板）
      reset();
      sessionStore.records = [
        {
          name: "svc-01",
          user: "ops",
          host: "svc-01.internal",
          port: 8022,
          auth: "password",
        },
      ];
      renderSessions();
      const row = Array.from(document.querySelectorAll(".sess-row")).find((r) =>
        r.title.includes("ops@svc-01.internal"),
      );
      if (!row) {
        bad.push("双击会话这条测不到：列表里找不到 ops@svc-01.internal 那一行");
      } else {
        row.dispatchEvent(new MouseEvent("dblclick", { bubbles: true }));
        const sess = readPanel();
        seen.sess = sess;
        expect("双击会话 开面板", sess.open, true);
        expect("双击会话 主机", sess.host, "svc-01.internal");
        expect("双击会话 端口", sess.port, "8022");
        expect("双击会话 用户", sess.user, "ops");
        expect("双击会话 认证", sess.auth, "password");
        expect("双击会话 口令框露出", sess.pwdShown, true);
      }

      // ④ 快速连接认括号里的 IPv6（顺手钉住解析不把冒号当端口分隔）
      reset();
      el("quick-input").value = "ssh://ops@[fe80::1]:2200";
      el("btn-quick").click();
      const v6 = readPanel();
      seen.ipv6 = v6;
      expect("IPv6 快速连接 主机", v6.host, "fe80::1");
      expect("IPv6 快速连接 端口", v6.port, "2200");
      expect("IPv6 快速连接 用户", v6.user, "ops");

      // ⑤ 空输入不该开面板（只弹一句提示）
      reset();
      el("quick-input").value = "   ";
      el("btn-quick").click();
      expect("空输入 不开面板", readPanel().open, false);
    } catch (err) {
      bad.push(`走连接入口的过程抛了异常：${err && err.message ? err.message : err}`);
    }

    // 收拾现场：清掉塞进去的会话、关掉面板、清空快速连接框
    sessionStore.records = [];
    renderSessions();
    modal.classList.remove("open");
    el("quick-input").value = "";
    document.title = bad.length
      ? `CONNECT-ENTRY-SELFTEST-FAIL ${JSON.stringify(bad)} ${JSON.stringify(seen)}`
      : `CONNECT-ENTRY-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// ---------- 无头自检：#sessions-test（会话增删改、分组、搜索，以及落盘读回来还认不认"最近用过"） ----------
// 清单 §2 的 M3（会话增删改与分组）里，逻辑部分无头全做得掉：加一条、改参数、分到分组、折叠、移出、解散、删掉、
// 搜一下。唯一不能在这里验的是"真写进 sessions.json"，那半边由 crates/app/src/session_store.rs 的单测兜。
// 这里另外钉住一个真 Bug：时间字段这边写的是 `last`、后端按 `last_used` 读，落盘一次就把"最近用过"抹成 0，
// 重开之后列表全挤进「更早」、「最近使用」一组空着。
if (location.hash === "#sessions-test") {
  (function sessionsTest() {
    const bad = [];
    const seen = {};
    const el = (id) => document.getElementById(id);
    const groupsBackup = localStorage.getItem(GROUPS_KEY);
    const foldBackup = localStorage.getItem(GFOLD_KEY);
    const heads = () =>
      Array.from(document.querySelectorAll(".sidebar .sess-group")).map((h) => ({
        tag: h.dataset.group || "",
        text: (h.textContent || "").replace(/\s+/g, ""),
        folded: h.classList.contains("folded"),
      }));
    const rows = () => Array.from(document.querySelectorAll(".sidebar .sess-row"));
    const rowKeys = () => rows().map((r) => (r.title || "").split(" ·")[0]);
    function expect(tag, got, want) {
      if (JSON.stringify(got) !== JSON.stringify(want)) {
        bad.push(`${tag}：${JSON.stringify(got)} ≠ ${JSON.stringify(want)}`);
      }
    }
    function reset() {
      sessionStore.records = [];
      localStorage.removeItem(GROUPS_KEY);
      localStorage.removeItem(GFOLD_KEY);
      el("sess-search").value = "";
      renderSessions();
    }

    try {
      // ① 增：三条不同机器，最近存的排最前
      reset();
      saveSession({ host: "web-01.prod", port: 22, user: "deploy", auth: "key", keyfile: "~/.ssh/id_ed25519" });
      saveSession({ host: "db-01.prod", port: 2222, user: "dba", auth: "password" });
      saveSession({ host: "stage-01", port: 22, user: "qa", auth: "password" });
      expect("加了三条就是三条", sessionStore.records.length, 3);
      expect("最近存的排最前", sessionStore.records[0].host, "stage-01");
      expect("列表行数", rows().length, 3);
      seen.add = rowKeys();

      // ② 改：同一台机器同一个账号再存一次，不新增一条，内容换成新的并排到最前
      saveSession({ host: "web-01.prod", port: 22, user: "deploy", auth: "key", keyfile: "/home/deploy/.ssh/id_ed25519_v2" });
      expect("改参数不新增一条", sessionStore.records.length, 3);
      expect("改完排到最前", sessionStore.records[0].host, "web-01.prod");
      expect(
        "私钥路径换成新的",
        sessionStore.records[0].keyfile,
        "/home/deploy/.ssh/id_ed25519_v2",
      );
      expect("改完列表还是三行", rows().length, 3);

      // ③ 口令绝不进清单（记进 sessions.json 的是"怎么连"，口令走另一套加密文件）
      const leaky = sessionStore.records.filter((s) => s.password || s.pwd || s.passphrase);
      expect("清单里没有口令字段", leaky.length, 0);

      // ④ 上限：40 条，再存就把最久没用的挤掉
      reset();
      for (let i = 0; i < 45; i += 1) {
        saveSession({ host: `h${i}.example`, port: 22, user: "ops", auth: "password" });
      }
      expect("清单封顶 40 条", sessionStore.records.length, 40);
      expect("最老的被挤掉", sessionStore.records.some((s) => s.host === "h0.example"), false);
      expect("最新的还在", sessionStore.records.some((s) => s.host === "h44.example"), true);

      // ⑤ 分到分组：两组建起来，组头按名字排序、计数对，行数不变
      reset();
      saveSession({ host: "web-01.prod", port: 22, user: "deploy", auth: "password" });
      saveSession({ host: "db-01.prod", port: 2222, user: "dba", auth: "password" });
      saveSession({ host: "stage-01", port: 22, user: "qa", auth: "password" });
      setGroups("deploy@web-01.prod:22", "生产");
      setGroups("dba@db-01.prod:2222", "生产");
      setGroups("qa@stage-01:22", "测试");
      renderSessions();
      const byTag = () => Object.fromEntries(heads().map((h) => [h.tag, h]));
      expect("组头正好两组", Object.keys(byTag()).sort(), ["测试", "生产"].sort());
      expect("生产组计数", byTag()["生产"].text, "生产2");
      expect("测试组计数", byTag()["测试"].text, "测试1");
      expect("分完组行数不变", rows().length, 3);
      seen.groups = heads();

      // ⑥ 折叠：组头带上 folded、组员行收起；折叠状态进 localStorage（重开还收着）
      toggleFold("生产");
      expect("生产组折起来", byTag()["生产"].folded, true);
      expect("折起来后只剩测试组那一行", rows().length, 1);
      expect(
        "折叠状态确实记进 localStorage",
        JSON.parse(localStorage.getItem(GFOLD_KEY) || "[]"),
        ["生产"],
      );
      toggleFold("生产");
      expect("展开回来三行都在", rows().length, 3);
      expect("展开后 folded 摘掉", byTag()["生产"].folded, false);

      // ⑦ 移出分组：那台机器落回「未分组」组头
      setGroups("qa@stage-01:22", "");
      renderSessions();
      const tagsNow = heads().map((h) => h.tag);
      expect("移出后多出一个未分组", tagsNow.includes("未分组"), true);
      expect("未分组里正好那一台", heads().find((h) => h.tag === "未分组").text, "未分组1");

      // ⑧ 解散分组：右键那项做的就是"把这一组里每台的标签清掉再重画"。
      //    清到最后一个命名组也没了，列表就回到「最近使用 / 更早」——这正是产品该有的样子。
      for (const s of sessionStore.records) {
        if (groupsOf(sessionKey(s)) === "生产") setGroups(sessionKey(s), "");
      }
      renderSessions();
      const after = heads().map((h) => h.tag);
      expect("解散生产组后没有命名组了", after.includes("生产"), false);
      expect("解散后回到最近使用", after.includes("最近使用"), true);
      expect("解散后行数还是三行", rows().length, 3);
      for (const s of sessionStore.records) setGroups(sessionKey(s), "");
      renderSessions();
      expect("全部清干净后更好是空的", heads().map((h) => h.tag).includes("未分组"), false);

      // ⑨ 删：一条记录从清单和列表里一起消失
      removeSession("dba@db-01.prod:2222");
      expect("删掉一条剩两条", sessionStore.records.length, 2);
      expect("列表也跟着少一行", rows().length, 2);
      expect("删掉那台不再出现在列表里", rowKeys().includes("dba@db-01.prod:2222"), false);

      // ⑩ 搜索：命中才留、计数写成"命中/总数"，清空复原
      el("sess-search").value = "web";
      renderSessions();
      expect("搜索后只剩一条", rows().length, 1);
      expect("计数写成命中/总数", el("session-count").textContent, "1/2");
      el("sess-search").value = "zzz";
      renderSessions();
      expect("搜不到时列表清空", rows().length, 0);
      el("sess-search").value = "";
      renderSessions();
      expect("清空搜索复原", rows().length, 2);

      // ⑪ 重开还认"最近用过"：磁盘上那份用的是 last_used（Rust 侧字段名），读回来必须还能分「最近使用 / 更早」
      reset();
      sessionStore.records = [
        { host: "new.example", port: 22, user: "ops", auth: "password", last_used: 1763000000000 },
        { host: "old.example", port: 22, user: "ops", auth: "password", last_used: 0 },
      ];
      renderSessions();
      const labels = heads().map((h) => h.tag || (h.text || "").replace(/\d+$/, ""));
      expect("磁盘上的 last_used 认得出最近使用", labels.includes("最近使用"), true);
      expect("没用过的归到更早", labels.includes("更早"), true);
      expect("最近的排在第一行", rowKeys()[0], "ops@new.example:22");
      // 老文件里的 `last` 也认（迁移期间两种写法都可能出现）
      reset();
      sessionStore.records = [
        { host: "legacy.example", port: 22, user: "ops", auth: "password", last: 1763000000000 },
      ];
      renderSessions();
      expect("老写法 last 也能认", lastUsed(sessionStore.records[0]), 1763000000000);
      seen.diskField = { lastUsed: lastUsed({ last_used: 5 }), lastFallback: lastUsed({ last: 7 }) };
    } catch (err) {
      bad.push(`走会话增删改的过程抛了异常：${err && err.message ? err.message : err}`);
    }

    // 收拾现场：清掉塞进去的会话与分组，把 localStorage 里原有的两份恢复回去
    sessionStore.records = [];
    el("sess-search").value = "";
    localStorage.removeItem(GROUPS_KEY);
    localStorage.removeItem(GFOLD_KEY);
    if (groupsBackup !== null) localStorage.setItem(GROUPS_KEY, groupsBackup);
    if (foldBackup !== null) localStorage.setItem(GFOLD_KEY, foldBackup);
    renderSessions();
    document.title = bad.length
      ? `SESSIONS-SELFTEST-FAIL ${JSON.stringify(bad)} ${JSON.stringify(seen)}`
      : `SESSIONS-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// ---------- 已知主机：列出、截断显示、按端口删除、空态 ----------
// 清单 §2 M12 的手工动作（"打开设置看列表，删一条，重连走首次信任"）里，
// "重连走首次信任"那半句在 Rust 侧用单测钉住了（known_hosts: forget_makes_the_next_connection_first_seen_again），
// 这里钉住能看见的那半句：行数、计数、指纹截断、同一台机器不同端口分开删、删空了的样子。
if (location.hash === "#hosts-test") {
  (function () {
    const bad = [];
    const seen = {};
    const expect = (label, got, want) => {
      if (got !== want) bad.push(`${label}：${JSON.stringify(got)} ≠ ${JSON.stringify(want)}`);
    };
    const byId = (id) => document.getElementById(id);
    const rows = () => [...byId("hosts-list").querySelectorAll(".hz")];
    const keys = () => rows().map((r) => r.querySelector(".hh").textContent);
    const rowOf = (key) => rows().find((r) => r.querySelector(".hh").textContent === key);
    const delOf = (key) => rowOf(key)?.querySelector(".hz-del");
    const lastToast = () => (toastBox.lastElementChild ? toastBox.lastElementChild.textContent : "");

    const LONG = "SHA256:9fKq2mZpQ0aBcDeFgHiJkLmNoPqRsTuVwXyZ01234";
    const seed = () => {
      hostDemo = [
        { host: "h.example.com", port: 22, fingerprint: LONG },
        { host: "h.example.com", port: 2222, fingerprint: "SHA256:Zx81MnBvC3xY7tReWqAsDfGhJkLz" },
        { host: "[::1]", port: 22, fingerprint: "SHA256:V6" },
      ];
      renderHosts();
    };

    try {
      seed();
      expect("三条记录该画三行", rows().length, 3);
      expect("计数写条数", byId("hosts-count").textContent, "3 条");
      expect("按给出的顺序排", JSON.stringify(keys()), JSON.stringify([
        "h.example.com:22", "h.example.com:2222", "[::1]:22",
      ]));

      // 指纹只露前 10 位，全文挂在 title 上——省宽度但不藏信息
      const fp = rowOf("h.example.com:22").querySelector(".hf");
      expect("长的指纹要截断", fp.textContent, "SHA256:" + LONG.slice(7, 17) + "…");
      expect("截断只起版式作用，全文在 title 里", fp.title, LONG);
      const shortFpCell = rowOf("[::1]:22").querySelector(".hf");
      expect("短指纹不加省略号", shortFpCell.textContent, "SHA256:V6");

      // 端口是键的一部分：删 2222 不许把 22 一起带走
      delOf("h.example.com:2222").click();
      expect("删掉一条后剩两行", rows().length, 2);
      expect("计数跟着变", byId("hosts-count").textContent, "2 条");
      expect("同机另一端口还在", keys().includes("h.example.com:22"), true);
      expect("删掉的那条不在了", keys().includes("h.example.com:2222"), false);
      expect("删完要有回执", lastToast(), "已删除 h.example.com:2222 的记录");

      // IPv6 主机名按整串显示，不能被冒号切碎
      delOf("[::1]:22").click();
      expect("IPv6 纪录也能删", rows().length, 1);
      expect("IPv6 删掉就不在列表里", keys().includes("[::1]:22"), false);

      // 删到最后一条：不留一行空白，给一句解释
      delOf("h.example.com:22").click();
      expect("删空之后没有行", rows().length, 0);
      expect("空态计数写「无」", byId("hosts-count").textContent, "无");
      const hint = byId("hosts-list").querySelector(".hosts-empty");
      expect("空态要说明怎么才会有记录", hint && hint.textContent,
        "还没有记录。第一次连上某台主机时会自动记住它的指纹。");

      // 再喂一批，确认空态之后还能正常长回来（删光了不是把面板弄死）
      seed();
      expect("空态之后还能重新列出", rows().length, 3);
      seen.lastKeys = keys();
    } catch (err) {
      bad.push(`走已知主机面板的过程抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      hostDemo = null;
    }

    document.title = bad.length
      ? `HOSTS-SELFTEST-FAIL ${JSON.stringify(bad)} ${JSON.stringify(seen)}`
      : `HOSTS-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// ---------- 无头自检：#broken-store-test（坏掉的会话清单不许被下一次存盘整份盖掉） ----------
// 钉的是「读坏了就从空清单起步」这条默认路径上的数据安全：没有后端可问的时候用 fakeInvoke
// 造几份回包——好好的、半截的、版本比程序新的、读失败的、连急救也失败的。
if (location.hash === "#broken-store-test") {
  (async () => {
    const fails = [];
    const seen = {};
    const ok = (cond, msg) => {
      if (!cond) fails.push(msg);
    };
    const lastToast = () => (toastBox.lastElementChild ? toastBox.lastElementChild.textContent : "");
    const rows = () => document.querySelectorAll(".sidebar .sess-row").length;
    const GOOD =
      '{"version":1,"records":[{"host":"web-01.prod","port":22,"user":"deploy","auth":"password","last_used":1763000000000}]}';
    const HALF = '{"version":1,"records":[{"host":"web-01.p';
    const calls = [];
    let readBack = GOOD;
    let writeBack = null;
    let salvageBack = "/app/data/sessions.json.broken-1763000123456";
    const prevRecords = sessionStore.records;
    const back = async (cmd, args) => {
      calls.push(cmd);
      if (cmd === "sessions_read") {
        if (readBack instanceof Error) throw readBack;
        return readBack;
      }
      if (cmd === "sessions_salvage") {
        if (salvageBack instanceof Error) throw salvageBack;
        return salvageBack;
      }
      if (cmd === "sessions_write") {
        writeBack = args && args.json;
        return "/app/data/sessions.json";
      }
      return null;
    };
    try {
      fakeInvoke = back;
      // ① 好文件：正常读出来，一次急救都不叫（别把好好的清单也另存一份）
      readBack = GOOD;
      calls.length = 0;
      await loadSessions();
      ok(sessionStore.records.length === 1, `好文件该读出 1 条：${sessionStore.records.length}`);
      ok(rows() === 1, `列表该画 1 行：${rows()}`);
      ok(!calls.includes("sessions_salvage"), `好文件不该叫急救：${JSON.stringify(calls)}`);
      ok(lastToast() === "", `好文件不该弹 toast：${lastToast()}`);

      // ② 半截写入：不抛、列表空、另存请求发出去、toast 里写清另存成什么名字
      readBack = HALF;
      calls.length = 0;
      await loadSessions();
      ok(sessionStore.records.length === 0, `坏文件只能从空清单起步：${sessionStore.records.length}`);
      ok(rows() === 0, `坏文件起步时列表该是空的：${rows()}`);
      ok(
        calls.includes("sessions_salvage"),
        `坏文件必须叫一次急救（不然下次存盘就整份盖掉）：${JSON.stringify(calls)}`
      );
      ok(
        lastToast() === "会话清单读坏了，原文件已另存为 sessions.json.broken-1763000123456，这次从空清单开始",
        `toast 要写明另存的文件名：${lastToast()}`
      );
      seen.broken = lastToast();

      // ③ 合法 JSON 但不是一份清单（null / 数字）：一样按读不懂处理
      for (const odd of ["null", "42", "\"text\""]) {
        readBack = odd;
        calls.length = 0;
        await loadSessions();
        ok(sessionStore.records.length === 0, `${odd} 不该读成清单：${sessionStore.records.length}`);
        ok(calls.includes("sessions_salvage"), `${odd} 也得先另存：${JSON.stringify(calls)}`);
      }
      // 但 {"version":1} 这种没写 records 的是"还没有会话"，不是坏文件
      readBack = '{"version":1}';
      calls.length = 0;
      await loadSessions();
      ok(sessionStore.records.length === 0, `没写 records 就是空清单：${sessionStore.records.length}`);
      ok(!calls.includes("sessions_salvage"), `空清单不用另存：${JSON.stringify(calls)}`);

      // ④ 连读都读不了（文件系统/权限）：说清是读失败，别谎称清单坏了，也别乱叫急救
      readBack = new Error("Permission denied (os error 13)");
      calls.length = 0;
      await loadSessions();
      ok(sessionStore.records.length === 0, `读失败也只能空清单起步：${sessionStore.records.length}`);
      ok(!calls.includes("sessions_salvage"), `读失败不是清单坏了：${JSON.stringify(calls)}`);
      ok(
        lastToast().startsWith("会话清单读不出来"),
        `读失败要说清是读不成：${lastToast()}`
      );

      // ⑤ 急救本身也失败：得拦一句"先别存新的"，不能让人以为已经救回来了
      readBack = HALF;
      salvageBack = new Error("disk full");
      calls.length = 0;
      await loadSessions();
      ok(
        lastToast().includes("也没能另存") && lastToast().includes("先别存新会话"),
        `急救失败要拦一句别存新的：${lastToast()}`
      );
      seen.noSalvage = lastToast();

      // ⑥ 救回来之后还能正常干活：存一条会话，落盘的就是这一条空清单加新记录
      readBack = HALF;
      salvageBack = "/app/data/sessions.json.broken-1763000123456";
      calls.length = 0;
      await loadSessions();
      saveSession({ host: "after.example", port: 22, user: "ops", auth: "password" });
      await new Promise((r) => setTimeout(r, 0)); // 写盘那条是异步发出去的，等它落地
      ok(sessionStore.records.length === 1, `坏档之后还存得进新会话：${sessionStore.records.length}`);
      ok(typeof writeBack === "string" && writeBack.length > 0, "存新会话要真写到后端");
      const written = JSON.parse(String(writeBack));
      ok(written.records.length === 1, `落盘里只有新这条：${JSON.stringify(written.records)}`);
      ok(written.records[0].host === "after.example", `落盘那条就是刚存的：${written.records[0].host}`);
    } catch (err) {
      fails.push(`走坏档启动的过程抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      // 收场：替身摘掉、清单回到启动时那份（无头页里本来就是空的），列表重画回原样
      fakeInvoke = null;
      sessionStore.records = prevRecords;
      renderSessions();
    }
    document.title = fails.length
      ? `BROKEN-STORE-SELFTEST-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
      : `BROKEN-STORE-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// ---------- 无头自检：#accent-test（强调色六套预置） ----------
// 验的不是"我点了按钮"——是"主色真的走到该去的地方，且没走到不该去的地方"：
// ① 换色后 --accent 与那张色片取的是同一个值；② 压在主色上的文字不许跟主色撞；
// ③ 主按钮的底色确实跟着主色走；④ 切深浅主题不改选定的色、但深浅两档主色不同；
// ⑤ 认不出的值回默认；⑥ 命令行里选中的那颗色片只有一颗；⑦ ANSI 绿不许被主色拐走。
if (location.hash === "#accent-test") {
  (function accentTest() {
    const bad = [];
    const seen = {};
    const byId = (id) => document.getElementById(id);
    const tok = (name) => getComputedStyle(root).getPropertyValue(name).trim();
    // 把令牌名换算成浏览器算出来的 rgb，才能和组件的 backgroundColor 直接比
    function rgbOf(token) {
      const probe = document.createElement("div");
      probe.style.background = `var(${token})`;
      document.body.append(probe);
      const out = getComputedStyle(probe).backgroundColor;
      probe.remove();
      return out;
    }
    function expect(what, got, want) {
      if (JSON.stringify(got) !== JSON.stringify(want)) {
        bad.push(`${what}：${JSON.stringify(got)} ≠ ${JSON.stringify(want)}`);
      }
    }
    // 断言"不相等"时别写四个参数，写清比较本身
    function expectDiff(what, got, want) {
      if (JSON.stringify(got) === JSON.stringify(want)) {
        bad.push(`${what}：${JSON.stringify(got)} 与 ${JSON.stringify(want)} 撞了，应该不同`);
      }
    }
    function dotsOn() {
      return [...byId("acc-row").querySelectorAll(".acc-dot.on")].map((d) => d.dataset.sw);
    }

    const prevTheme = localStorage.getItem("portio.theme") ?? "dark";
    const prevAccent = readAccent();
    try {
      // ① 起点干净：不带选择时落默认青
      localStorage.removeItem(ACCENT_KEY);
      applyAccent(readAccent());
      expect("没选过时是默认的青", root.dataset.accent, "teal");

      // ② 换蓝：界面主色与那颗色片必须取到同一个值（不靠两处写死对上）
      applyAccent("azure");
      const azureAccent = tok("--accent");
      expect("换色后 data-accent 是 azure", root.dataset.accent, "azure");
      expect("--accent 就是蓝那张色片的值", azureAccent, tok("--acc-azure"));
      expect("主色确实换了（跟青不一样）", azureAccent === tok("--acc-teal"), false);
      expect("落盘记下了所选颜色", localStorage.getItem(ACCENT_KEY), "azure");

      // ③ 压在主色上的文字不许跟主色撞，否则按钮上的字直接消失
      expect("--on-accent 与 --accent 不同色", tok("--on-accent") === azureAccent, false);

      // ④ 主按钮真的跟着主色走（不是只有色片好看）。
      // 换色时有 160ms 过渡，量之前先把这颗按钮的过渡关掉，否则读到的是过渡中的颜色
      const primary = document.querySelector(".btn.primary");
      primary.style.transition = "none";
      void primary.offsetHeight;
      expect("主按钮底色等于 --accent", getComputedStyle(primary).backgroundColor, rgbOf("--accent"));
      primary.style.transition = "";

      // ⑤ 切深浅主题：选的色不变，主色要换成那一档的值
      const darkAccent = tok("--accent");
      applyTheme("light");
      expect("切到浅色后选的还是蓝", root.dataset.accent, "azure");
      expect("浅色档主色换成浅的那一支", tok("--accent") === darkAccent, false);
      expect("浅色档主色就是浅色那套令牌", tok("--accent"), tok("--acc-azure"));
      applyTheme(prevTheme);

      // ⑥ 认不出的值回默认，别把界面弄成没主色
      applyAccent("chartreuse");
      expect("认不出的颜色回默认青", root.dataset.accent, "teal");

      // ⑦ 命令行里选中的色片只有一颗，且是当前那套
      applyAccent("rose");
      expect("选中的色片只有一颗", dotsOn(), ["rose"]);
      expect("设置里显示当前色的名字", byId("acc-name").textContent, "玫瑰");

      // ⑧ 终端语义色不许被主色拐走：ANSI 绿与主色是两回事
      const green = tok("--ansi-green");
      const accent = tok("--accent");
      expect("ANSI 绿不跟着主色变", green === accent, false);
      // 但终端光标要跟着，它只是主色的一份投影
      expect("终端光标跟着主色", tok("--term-cursor"), accent);

      seen.on = dotsOn();
      seen.accent = tok("--accent");
      seen.ansiGreen = green;
    } catch (err) {
      bad.push(`走强调色设置的过程抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      // 收拾现场：还原主题与颜色，别把自检的选择留在机器上
      applyTheme(prevTheme);
      applyAccent(prevAccent);
    }

    document.title = bad.length
      ? `ACCENT-SELFTEST-FAIL ${JSON.stringify(bad)} ${JSON.stringify(seen)}`
      : `ACCENT-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// ---------- 自检：终端配色方案（A22 / #term-theme-test）----------
// 验的是"终端配色真的跟界面主题解耦了"，而不是"按钮点了会变色"：
// ① 默认是「跟界面」、html 上没有 data-term 压着；
// ② 选 Nord 后终端九色成套换（底 / 字 / 选区 + ANSI 八色一起），且终端底色与界面底色不同源；
// ③ 这时把界面切浅色，终端那套色一动不动；
// ④ 回「跟界面」后属性消失、终端底色回到界面那套；⑤ 认不出的值回「跟界面」；
// ⑥ 真终端对象的 theme 也换了（xterm 不认 CSS 变量，只认 options.theme）；
// ⑦ 强调色与终端配色互不干扰：换主色不动 Nord 的 ANSI 绿，光标仍跟主色走。
// 期望值一律拿"改前 / 改后"互相比，不写死色值——写死就等于把配色又钉回代码里，
// 而这里的规矩是配色只许住 tokens.css。
if (location.hash === "#term-theme-test") {
  (function termThemeTest() {
    const bad = [];
    const seen = {};
    const byId = (id) => document.getElementById(id);
    const tok = (name) => getComputedStyle(root).getPropertyValue(name).trim();
    function expect(what, got, want) {
      if (JSON.stringify(got) !== JSON.stringify(want)) {
        bad.push(`${what}：${JSON.stringify(got)} ≠ ${JSON.stringify(want)}`);
      }
    }
    function expectDiff(what, got, want) {
      if (JSON.stringify(got) === JSON.stringify(want)) {
        bad.push(`${what}：${JSON.stringify(got)} 与 ${JSON.stringify(want)} 撞了，应该不同`);
      }
    }
    function onSeg() {
      return [...byId("seg-term").querySelectorAll("button.on")].map((b) => b.dataset.v);
    }
    // 抓一个真终端对象来核，别只看 CSS 变量
    let real = null;
    eachTerm((t) => { if (!real) real = t; });

    const prevTheme = localStorage.getItem("portio.theme") ?? "dark";
    const prevTerm = readTerm();
    const prevAccent = readAccent();
    try {
      // ① 起点：固定深色、清掉选择，终端跟界面同源
      applyTheme("dark");
      localStorage.removeItem(TERM_KEY);
      applyTerm(readTerm());
      expect("没选过时是「跟界面」", readTerm(), "auto");
      expect("没选过时 html 上没有 data-term", root.dataset.term, undefined);
      const autoBg = tok("--term-bg");
      const autoGreen = tok("--ansi-green");
      const darkUiBg = tok("--bg");
      expectDiff("跟界面时终端底色本来就和界面底色不同（终端是黑底画布）", autoBg, darkUiBg);

      // ② 选 Nord：九色成套换
      applyTerm("nord");
      expect("选了 Nord 后 data-term 是 nord", root.dataset.term, "nord");
      expect("落盘记下了终端配色", localStorage.getItem(TERM_KEY), "nord");
      const nordBg = tok("--term-bg");
      const nordGreen = tok("--ansi-green");
      const nordFg = tok("--term-fg");
      expectDiff("终端背景真的换了（不再是界面那套）", nordBg, autoBg);
      expectDiff("ANSI 绿也成套换了", nordGreen, autoGreen);
      expectDiff("前景跟着换（只换底不换字会看不清）", nordFg, tok("--term-bg"));

      // ⑥ 真终端对象当场就该被重挂（xterm 不认 CSS 变量，只认 options.theme）。
      // 这一条必须查在切主题之前：applyTheme 里也会顺手重挂一遍，放在后面就查不出
      // "applyTerm 自己忘了挂"这个 bug（反向验证时确实被盖住过一次）。
      if (!real) {
        bad.push("没抓到一个真终端对象，没法核 options.theme");
      } else {
        const theme = real.options.theme ?? {};
        expect("真终端的背景就是 Nord 的底", theme.background, nordBg);
        expect("真终端的绿就是 Nord 的绿", theme.green, nordGreen);
        // 光标归强调色管，不归终端预设管
        expect("真终端光标跟主色走", theme.cursor, tok("--accent"));
      }

      // ③ 界面切浅色：终端那套一动不动
      applyTheme("light");
      const lightUiBg = tok("--bg");
      expectDiff("界面底色确实变浅了", lightUiBg, darkUiBg);
      expect("界面切浅色后终端配色还是 Nord", root.dataset.term, "nord");
      expect("界面切浅色后终端背景一动不动", tok("--term-bg"), nordBg);
      expect("界面切浅色后 ANSI 绿一动不动", tok("--ansi-green"), nordGreen);
      expectDiff("终端底色没跟着界面变浅", tok("--term-bg"), lightUiBg);

      // 三套预设确实互不相同（不是同一个色板换个名字）
      applyTerm("dracula");
      expectDiff("Dracula 的底与 Nord 的底不同", tok("--term-bg"), nordBg);
      expectDiff("Dracula 的绿与 Nord 的绿不同", tok("--ansi-green"), nordGreen);

      // ④ 回「跟界面」：属性消失，终端跟回界面（此刻界面是浅色）
      applyTerm("auto");
      expect("回「跟界面」后 data-term 没了", root.dataset.term, undefined);
      const lightAutoBg = tok("--term-bg");
      expectDiff("跟回浅色界面后终端底色变了", lightAutoBg, nordBg);
      applyTheme("dark");
      expect("跟回深色界面后终端底色就是原来的值", tok("--term-bg"), autoBg);

      // ⑤ 认不出的值别留在机器上
      localStorage.setItem(TERM_KEY, "monokai");
      expect("认不出的终端配色读成「跟界面」", readTerm(), "auto");

      // ⑦ 两套互不干扰：换主色不动 Nord 的 ANSI 绿，但光标跟着主色
      applyTerm("nord");
      const beforeAccent = tok("--accent");
      applyAccent("azure");
      expectDiff("主色确实换了", tok("--accent"), beforeAccent);
      expect("换主色后 Nord 的 ANSI 绿没变", tok("--ansi-green"), nordGreen);
      expect("换主色后终端光标就是主色", tok("--term-cursor"), tok("--accent"));
      expect("seg 里选中的只有 Nord 一颗", onSeg(), ["nord"]);

      seen.term = readTerm();
      seen.termBg = nordBg;
      seen.ansiGreen = nordGreen;
      seen.autoBg = autoBg;
    } catch (err) {
      bad.push(`走终端配色设置的过程抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      // 收拾现场：还原主题、终端配色与主色
      applyTheme(prevTheme);
      applyAccent(prevAccent);
      applyTerm(prevTerm);
    }

    document.title = bad.length
      ? `TERM-THEME-SELFTEST-FAIL ${JSON.stringify(bad)} ${JSON.stringify(seen)}`
      : `TERM-THEME-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// 核验用：把 ANSI 八色真写进终端，一眼看出这套配色长什么样（#term-palette / #term-palette-solarized /
// #term-palette-auto）。只给截图与人工比对用，不参与任何逻辑。
if (location.hash.startsWith("#term-palette")) {
  const pick = location.hash === "#term-palette-solarized" ? "solarized"
    : location.hash === "#term-palette-auto" ? "auto" : "nord";
  applyTerm(pick);
  const names = ["黑", "红", "绿", "黄", "蓝", "紫", "青", "白"];
  const fgLine = names.map((n, i) => `\x1b[${30 + i}m${n} ${30 + i}\x1b[0m`).join("  ");
  const bgLine = names.map((n, i) => `\x1b[${40 + i}m  ${n}  ${40 + i}  \x1b[0m`).join(" ");
  setTimeout(() => {
    if (!term) return;
    term.write("\r\n\x1b[0m前台八色（30–37）\r\n" + fgLine + "\r\n\r\n底色八色（40–47）\r\n" + bgLine + "\r\n");
  }, 400);
}

// ---------- 无头自检：#boot-test（会话栏 / 文件面板的「启动时」三档） ----------
// 这一层最容易错在两处：把「启动时」当成"立刻改现在的布局"，或者顺手把记忆态一起改掉——
// 那会让人选了"总是展开"之后再想回"记住上次"，上一次手动收起的事实已经没了。
// 判据围着这件事转：
//   ① 出厂态两个 seg 都是「记住上次」，盘里没有 boot 键；
//   ② 三档语义：remember 用记忆态、open 恒展开、folded 恒收起（四种组合逐个核）；
//   ③ 改「启动时」当前窗口一点不动，也不碰 FOLD / FFOLD 这两个记忆键；
//   ④ 模拟下次启动：folded → 会话栏真收起（--sidebar 归 0）、文件面板真收掉（files-folded + 把手提示语切换）；
//      open → 两者都放回来；
//   ⑤ 认不出的档位回「记住上次」且盘里不留垃圾；
//   ⑥ seg 选中项跟着落盘的值走。
if (location.hash === "#boot-test") {
  (function bootTest() {
    const bad = [];
    const seen = {};
    const byId = (id) => document.getElementById(id);
    const tok = (name) => getComputedStyle(root).getPropertyValue(name).trim();
    function expect(what, got, want) {
      if (JSON.stringify(got) !== JSON.stringify(want)) {
        bad.push(`${what}：${JSON.stringify(got)} ≠ ${JSON.stringify(want)}`);
      }
    }
    function onSeg(id) {
      const box = byId(id);
      return box ? [...box.querySelectorAll("button.on")].map((b) => b.dataset.v) : [];
    }
    const sideFolded = () => mainEl.classList.contains("collapsed");
    const filesFoldedNow = () => splitEl.classList.contains("files-folded");

    // ⓪ 启动态：这些浮层必须是关着的（.qc/.hist/.cmdbar 的 display:flex 一度压过 hidden，弹窗顶在首屏）
    const overlaysAtBoot = ["qc", "hist", "cmdbar", "editor", "hk"].map((id) => {
      const el = byId(id);
      return `${id}:${el ? getComputedStyle(el).display : "missing"}`;
    });
    expect("启动时浮层都得是 display:none", overlaysAtBoot, ["qc:none", "hist:none", "cmdbar:none", "editor:none", "hk:none"]);

    const prevSide = localStorage.getItem(FOLD_KEY);
    const prevFiles = localStorage.getItem(FFOLD_KEY);
    const prevBootSide = localStorage.getItem(BOOT_SIDE_KEY);
    const prevBootFiles = localStorage.getItem(BOOT_FILES_KEY);
    try {
      // ① 出厂态
      localStorage.removeItem(BOOT_SIDE_KEY);
      localStorage.removeItem(BOOT_FILES_KEY);
      syncSegs();
      expect("没选过时会话栏「启动时」是记住上次", onSeg("seg-boot-side"), ["remember"]);
      expect("没选过时文件面板「启动时」是记住上次", onSeg("seg-boot-files"), ["remember"]);
      expect("没选过时读到的也是记住上次", readBoot(BOOT_SIDE_KEY), "remember");

      // ② 三档语义
      expect("记住上次 + 记忆态收起 → 收起", bootFold("remember", true), true);
      expect("记住上次 + 记忆态展开 → 展开", bootFold("remember", false), false);
      expect("总是展开 + 记忆态收起 → 仍展开", bootFold("open", true), false);
      expect("总是收起 + 记忆态展开 → 仍收起", bootFold("folded", false), true);

      // ③ 改「启动时」不动眼前布局、也不动记忆态
      applyFold(false);
      applyFilesFold(false);
      const sideMem = localStorage.getItem(FOLD_KEY);
      const filesMem = localStorage.getItem(FFOLD_KEY);
      applyBootMode(BOOT_SIDE_KEY, "folded");
      applyBootMode(BOOT_FILES_KEY, "folded");
      expect("选了「总是收起」后眼前的会话栏还开着", sideFolded(), false);
      expect("选了「总是收起」后眼前文件面板还开着", filesFoldedNow(), false);
      expect("选「启动时」不许改会话栏记忆态", localStorage.getItem(FOLD_KEY), sideMem);
      expect("选「启动时」不许改文件面板记忆态", localStorage.getItem(FFOLD_KEY), filesMem);

      // ④ 模拟下次启动：两处都收起
      applyBootSide();
      applyBootFiles();
      expect("「总是收起」后会话栏真收起了", sideFolded(), true);
      expect("「总是收起」后 --sidebar 归 0", tok("--sidebar"), "0px");
      expect("「总是收起」后文件面板真收掉了", filesFoldedNow(), true);
      expect("折叠后会话面板没有占列（未 pin）", mainEl.dataset.sessPinned, "false");
      expect("折叠后文件面板没有占列（未 pin）", splitEl.dataset.filesPinned, "false");
      expect("启动覆盖不改会话栏记忆态", localStorage.getItem(FOLD_KEY), sideMem);

      // 改成「总是展开」再模拟一次：两处都放回来
      const memWidth = tok("--sidebar");
      applyBootMode(BOOT_SIDE_KEY, "open");
      applyBootMode(BOOT_FILES_KEY, "open");
      applyBootSide();
      applyBootFiles();
      expect("「总是展开」后会话栏回来了", sideFolded(), false);
      expect("「总是展开」后文件面板回来了", filesFoldedNow(), false);
      expect("展开后会话面板 pin 上（占列）", mainEl.dataset.sessPinned, "true");
      expect("展开后文件面板 pin 上（占列）", splitEl.dataset.filesPinned, "true");
      expect("会话栏宽度回到记忆值（不是 0）", /px$/.test(tok("--sidebar")) && tok("--sidebar") !== "0px", true);
      seen.width = { remembered: memWidth, after: tok("--sidebar") };

      // ⑤ 认不出的档位
      localStorage.setItem(BOOT_SIDE_KEY, "sometimes");
      expect("认不出的档位读成记住上次", readBoot(BOOT_SIDE_KEY), "remember");
      applyBootMode(BOOT_SIDE_KEY, "sometimes");
      expect("认不出的档位不回写进盘", localStorage.getItem(BOOT_SIDE_KEY), "remember");

      // ⑥ 落盘与 seg 选中
      applyBootMode(BOOT_FILES_KEY, "folded");
      expect("文件面板落盘", localStorage.getItem(BOOT_FILES_KEY), "folded");
      expect("文件面板 seg 选中的只有总是收起", onSeg("seg-boot-files"), ["folded"]);
      applyBootMode(BOOT_SIDE_KEY, "remember");
      expect("会话栏 seg 选中的只有记住上次", onSeg("seg-boot-side"), ["remember"]);
    } catch (err) {
      bad.push(`走启动布局的过程抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      // 收拾现场：两个 boot 键与两组折叠态都还原成进来时的样子
      if (prevBootSide === null) localStorage.removeItem(BOOT_SIDE_KEY);
      else localStorage.setItem(BOOT_SIDE_KEY, prevBootSide);
      if (prevBootFiles === null) localStorage.removeItem(BOOT_FILES_KEY);
      else localStorage.setItem(BOOT_FILES_KEY, prevBootFiles);
      applyFold(prevSide === "1");
      applyFilesFold(prevFiles === "1");
      syncSegs();
    }

    document.title = bad.length
      ? `BOOT-SELFTEST-FAIL ${JSON.stringify(bad)} ${JSON.stringify(seen)}`
      : `BOOT-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// ---------- 无头自检：#perm-test（文件面板的权限列能不能真关掉） ----------
// 这一列最容易做错成"把单元格 display:none，轨道还留着 68px 空位"——
// 看着像藏了，文件名其实一点没变宽。判据围着这件事转：
//   ① 出厂态：没有 data-perm、seg 选「显示」、盘里没有这个键；
//   ② 关掉之后整条轨道收走（grid 从 4 列变 3 列），权限单元格真看不见；
//   ③ 名字列吃掉权限列那 34px（多出来的宽度就在 39 上下），而大小 / 时间两列的右缘**一点不动**（右对齐不许挪）；
//   ④ 行高一点不动（等于 --row）、行宽一点不动；
//   ⑤ 本地行本来就 3 列，不受影响；
//   ⑥ 认不出的值读成「显示」，且不回写垃圾；
//   ⑦ 落盘与 seg 选中。
if (location.hash === "#perm-test") {
  (function permTest() {
    const bad = [];
    const seen = {};
    const byId = (id) => document.getElementById(id);
    // 文件面板在单终端模式下是隐藏的，宽度为 0，量不出列轨道；先把布局切到单文件，
    // 量完再还原，避免把"隐藏"误判成"列宽塌了"。
    const splitEl = document.querySelector(".split");
    const prevMode = splitEl.className;
    const prevTrans = splitEl.style.transition;
    splitEl.style.transition = "none";
    splitEl.classList.remove("mode-term", "files-folded");
    splitEl.classList.add("mode-files");
    void splitEl.offsetWidth;
    const tok = (name) => getComputedStyle(root).getPropertyValue(name).trim();
    const px = (v) => Math.round(parseFloat(v) * 2) / 2;
    function expect(what, got, want) {
      if (JSON.stringify(got) !== JSON.stringify(want)) {
        bad.push(`${what}：${JSON.stringify(got)} ≠ ${JSON.stringify(want)}`);
      }
    }
    function near(what, got, want, tol) {
      if (!(Math.abs(got - want) <= tol)) bad.push(`${what}：${got} ≠ ${want}（差 ${px(got - want)}）`);
    }
    function onSeg(id) {
      const box = byId(id);
      return box ? [...box.querySelectorAll("button.on")].map((b) => b.dataset.v) : [];
    }
    const cols = (el) => getComputedStyle(el).gridTemplateColumns.split(/\s+/).filter(Boolean).length;

    // 无头页里文件列表只有"空目录"提示，塞一条远端行与一条本地行进来量
    const injected = [];
    function injectRow(host, cls, html) {
      if (!host) return null;
      host.textContent = "";
      const row = document.createElement("div");
      row.className = cls;
      row.innerHTML = html;
      host.append(row);
      injected.push(host);
      return row;
    }
    const remoteRow = injectRow(
      byId("remote-list"),
      "fp-row has-perm",
      `<span class="n"><span class="ico">${ICO_DIR}</span><span class="nm">release-notes-v0.4-draft.md</span></span>` +
        '<span class="pm">drwxr-xr-x</span><span class="sz">—</span><span class="tm">2026-11-20 09:12</span>',
    );
    const localRow = injectRow(
      byId("local-list"),
      "fp-row",
      '<span class="n"><span class="ico"></span><span class="nm">notes.md</span></span><span class="sz">6.2 KB</span>' +
        '<span class="tm">2026-11-20 09:12</span>',
    );

    const prev = localStorage.getItem(PERM_KEY);
    try {
      // ① 出厂态
      localStorage.removeItem(PERM_KEY);
      applyPerm("show");
      localStorage.removeItem(PERM_KEY);
      syncSegs();
      expect("没选过时不留 data-perm", root.dataset.perm ?? null, null);
      expect("没选过时 seg 选显示", onSeg("seg-perm"), ["show"]);
      expect("没选过时读到的也是显示", readPerm(), "show");
      expect("远端行出厂态是 4 列", cols(remoteRow), 4);

      const pmEl = remoteRow.querySelector(".pm");
      const nmEl = remoteRow.querySelector(".nm");
      const szEl = remoteRow.querySelector(".sz");
      const before = {
        pmW: px(pmEl.getBoundingClientRect().width),
        nmW: px(nmEl.getBoundingClientRect().width),
        szRight: px(szEl.getBoundingClientRect().right),
        rowW: px(remoteRow.getBoundingClientRect().width),
        rowH: px(remoteRow.getBoundingClientRect().height),
      };
      expect("权限列真的占着宽度", before.pmW > 30, true);

      // ② 关掉
      applyPerm("hide");
      void document.body.offsetHeight; // 强制重排，量终态
      expect("关掉后 data-perm 落盘在根上", root.dataset.perm, "hide");
      expect("关掉后权限单元格看不见", getComputedStyle(pmEl).display, "none");
      expect("关掉后 remote 行只剩 3 列", cols(remoteRow), 3);
      const hid = {
        nmW: px(nmEl.getBoundingClientRect().width),
        szRight: px(szEl.getBoundingClientRect().right),
        rowW: px(remoteRow.getBoundingClientRect().width),
        rowH: px(remoteRow.getBoundingClientRect().height),
      };
      // ③ 名字列吃掉权限列那一格（宽度等于权限列 + 5px 的 gap），右对齐两列一动不动
      near("关掉后名字列多出来的宽度", px(hid.nmW - before.nmW), before.pmW + 5, 2);
      near("关掉后大小列的右缘不许挪", hid.szRight, before.szRight, 0.5);
      // ④ 行高与行宽不许跟着变（行高跟密度 --row 走，关权限列只该收走那一格）
      near("关掉后行宽不许变", hid.rowW, before.rowW, 0.5);
      expect("关掉后行高保持 --row", hid.rowH, Math.round(parseFloat(getComputedStyle(root).getPropertyValue("--row"))));
      // ⑤ 本地行不受影响（它本来就没有这一列）
      expect("本地行一直是 3 列", cols(localRow), 3);
      seen.perm = { pmW: before.pmW, nmGain: px(hid.nmW - before.nmW), rowH: hid.rowH };

      // ⑥ 认不出的值
      localStorage.setItem(PERM_KEY, "collapse");
      expect("认不出的值读成显示", readPerm(), "show");
      applyPerm("collapse");
      expect("认不出的值不回写进盘", localStorage.getItem(PERM_KEY), "show");

      // ⑦ 落盘与 seg 选中，再开回来列数要回 5
      applyPerm("hide");
      expect("落盘", localStorage.getItem(PERM_KEY), "hide");
      expect("seg 选中的只有隐藏", onSeg("seg-perm"), ["hide"]);
      applyPerm("show");
      void document.body.offsetHeight;
      expect("开回来又是 4 列", cols(remoteRow), 4);
      near("开回来名字列宽度回到原值", px(nmEl.getBoundingClientRect().width), before.nmW, 0.5);
      expect("开回来 seg 选中的只有显示", onSeg("seg-perm"), ["show"]);
    } catch (err) {
      bad.push(`走权限列的过程抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      // 收拾现场：删掉塞进去的行、把键与根属性还原成进来时的样子
      for (const host of injected) {
        if (!host) continue;
        host.textContent = "";
        const hint = document.createElement("span");
        hint.className = "hint";
        hint.textContent = "空目录";
        host.append(hint);
      }
      if (prev === null) localStorage.removeItem(PERM_KEY);
      else localStorage.setItem(PERM_KEY, prev);
      applyPerm(prev ?? "show");
      syncSegs();
      splitEl.className = prevMode;
      splitEl.style.transition = prevTrans;
    }

    document.title = bad.length
      ? `PERM-SELFTEST-FAIL ${JSON.stringify(bad)} ${JSON.stringify(seen)}`
      : `PERM-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// 这四件事最怕的是"牵一发而动全身"：调界面字号把终端里的字挤小、换字体只换了 CSS
// 而 xterm 还拿旧族名在量格子、密度多一档却把某处行高写成别的数。
// 所以每一条都拿"改前 / 改后"互相比，并且必须落到**真终端对象**（xterm 不认 CSS 变量）：
//   ① 出厂态：没有 data-ui-font、没有 data-mono；终端 13px、族名是那串默认（含 JetBrains Mono）；
//   ② 界面字号「大一号」：--fs-13 从 13px 变 14px、真元素算出来的字号也跟着变大，而终端字号一动不动；
//   ③ 终端字号 18：真终端 18px，界面 --fs-13 一动不动（两套互不带动）；
//   ④ 字号越界（30 / 8）读回默认 13；下界 9 认；
//   ⑤ 换 Consolas：data-mono 落上、真终端族名以 Consolas 打头、末尾仍有 monospace 兜底（绝不落比例字体）；
//   ⑥ 认不出的字体名不留痕，回「自动」（属性消失）；
//   ⑦ 密度三档 24 / 28 / 32，两两差正好 4px，且设置里的 seg 跟着走；
//   ⑧ 换字体之后界面小号等宽的令牌也换了（界面与终端用的是同一个 --mono，不许只换一半）。
if (location.hash === "#font-test") {
  (function fontTest() {
    const bad = [];
    const seen = {};
    const byId = (id) => document.getElementById(id);
    const tok = (name) => getComputedStyle(root).getPropertyValue(name).trim();
    const px = (v) => Math.round(parseFloat(v) * 2) / 2;
    function expect(what, got, want) {
      if (JSON.stringify(got) !== JSON.stringify(want)) {
        bad.push(`${what}：${JSON.stringify(got)} ≠ ${JSON.stringify(want)}`);
      }
    }
    function expectDiff(what, got, want) {
      if (JSON.stringify(got) === JSON.stringify(want)) {
        bad.push(`${what}：${JSON.stringify(got)} 与 ${JSON.stringify(want)} 撞了，应该不同`);
      }
    }
    function onSeg(id) {
      const box = byId(id);
      return box ? [...box.querySelectorAll("button.on")].map((b) => b.dataset.v) : [];
    }
    let real = null;
    eachTerm((t) => { if (!real) real = t; });
    if (!real) {
      document.title = `FONT-SELFTEST-FAIL ${JSON.stringify(["没抓到一个真终端对象，后面全都核不了"])}`;
      return;
    }
    // 界面文字真算出来的字号：拿设置面板里那颗 seg 按钮量（它 font:inherit，跟着 --fs-13 走）
    const uiProbe = () => px(getComputedStyle(byId("seg-ui-font").querySelector("button")).fontSize);

    const prevUiFont = readUiFont();
    const prevMono = readMono();
    const prevFont = readFontSize();
    const prevDensity = root.dataset.density ?? "standard";
    try {
      // ① 出厂态：清掉三项选择，看默认落到哪
      localStorage.removeItem(UI_FONT_KEY);
      localStorage.removeItem(MONO_KEY);
      localStorage.removeItem(FONT_KEY);
      applyUiFont(readUiFont());
      applyMono(readMono());
      setFontSize(readFontSize());
      expect("没选过时没有 data-ui-font", root.dataset.uiFont, undefined);
      expect("没选过时没有 data-mono", root.dataset.mono, undefined);
      expect("出厂态界面字号令牌是 13px", tok("--fs-13"), "13px");
      expect("出厂态终端字号是 11.5", real.options.fontSize, 11.5);
      seen.autoFont = String(real.options.fontFamily);
      if (!String(real.options.fontFamily).includes("JetBrains Mono")) {
        bad.push(`出厂态终端族名里没有 JetBrains Mono：${JSON.stringify(real.options.fontFamily)}`);
      }
      const uiBefore = uiProbe();

      // ② 界面字号大一号：界面变大，终端不动
      applyUiFont("large");
      expect("选了「大一号」后 data-ui-font 是 large", root.dataset.uiFont, "large");
      expect("「大一号」把 --fs-13 抬到 14px", tok("--fs-13"), "14px");
      const uiAfter = uiProbe();
      expectDiff("界面上真算出来的字号确实变大了", uiAfter, uiBefore);
      if (uiAfter <= uiBefore) bad.push(`界面字号没变大：${uiBefore}px → ${uiAfter}px`);
      expect("界面字号放大后终端字号一动不动", real.options.fontSize, 11.5);
      applyUiFont("standard");
      expect("切回「标准」后属性消失", root.dataset.uiFont, undefined);
      expect("切回「标准」后 --fs-13 回到 13px", tok("--fs-13"), "13px");

      // ③ 终端字号 18：终端变大，界面不动
      setFontSize(18);
      expect("终端字号真的变成 18px", real.options.fontSize, 18);
      expect("落盘记下了终端字号", localStorage.getItem(FONT_KEY), "18");
      expect("终端字号变大后界面 --fs-13 一动不动", tok("--fs-13"), "13px");

      // ④ 越界与下界
      localStorage.setItem(FONT_KEY, "30");
      expect("终端字号 30 超出上限，读回默认 11.5", readFontSize(), 11.5);
      localStorage.setItem(FONT_KEY, "8");
      expect("终端字号 8 低于下限，读回默认 11.5", readFontSize(), 11.5);
      localStorage.setItem(FONT_KEY, "9");
      expect("终端字号下界 9 是认的", readFontSize(), 9);
      setFontSize(readFontSize());

      // ⑤ 换 Consolas：族名当场挂到真终端上，且末尾有 monospace 兜底
      applyMono("consolas");
      expect("选了 Consolas 后 data-mono 是 consolas", root.dataset.mono, "consolas");
      const ff = String(real.options.fontFamily);
      if (!ff.startsWith("Consolas")) bad.push(`真终端的族名没以 Consolas 打头：${JSON.stringify(ff)}`);
      if (!ff.endsWith("monospace")) bad.push(`族名末尾没有 monospace 兜底，可能落到比例字体：${JSON.stringify(ff)}`);
      if (!termFont().includes(tok("--mono").replace(/,\s*monospace\s*$/i, ""))) {
        bad.push(`界面小号等宽的令牌没进终端族名：${JSON.stringify(termFont())}`);
      }

      // ⑥ Cascadia 与 Consolas 不是同一串；认不出的名字不留痕
      applyMono("cascadia");
      if (!String(real.options.fontFamily).includes("Cascadia Mono")) {
        bad.push(`换成 Cascadia 后真终端族名没跟上：${JSON.stringify(real.options.fontFamily)}`);
      }
      expectDiff("Cascadia 与 Consolas 的族名不同", String(real.options.fontFamily), ff);
      applyMono("comic");
      expect("认不出的字体名不留属性", root.dataset.mono, undefined);
      expect("认不出的字体名读成「自动」", readMono(), "auto");
      if (!termFont().endsWith("monospace")) bad.push(`「自动」档的族名末尾也不是 monospace：${JSON.stringify(termFont())}`);

      // ⑦ 密度三档
      const rows = {};
      for (const d of ["compact", "standard", "comfortable"]) {
        applyDensity(d);
        void document.body.offsetHeight; // 强制重排再读令牌
        rows[d] = px(tok("--row"));
        const on = onSeg("seg-density");
        if (on.length !== 1 || on[0] !== d) bad.push(`${d} 档下密度 seg 选中的是 ${JSON.stringify(on)}`);
      }
      expect("紧凑档 --row 应为 24px", rows.compact, 24);
      expect("标准档 --row 应为 28px", rows.standard, 28);
      expect("宽松档 --row 应为 32px", rows.comfortable, 32);
      if (px(rows.standard - rows.compact) !== 4) {
        bad.push(`紧凑 → 标准 差 ${px(rows.standard - rows.compact)}px，应正好 4px`);
      }
      if (px(rows.comfortable - rows.standard) !== 4) {
        bad.push(`标准 → 宽松 差 ${px(rows.comfortable - rows.standard)}px，应正好 4px`);
      }

      // ⑧ seg 选中项与落盘
      applyUiFont("large");
      expect("界面字号 seg 选中的只有「大一号」", onSeg("seg-ui-font"), ["large"]);
      expect("界面字号落盘", localStorage.getItem(UI_FONT_KEY), "large");
      applyMono("consolas");
      expect("等宽字体 seg 选中的只有 Consolas", onSeg("seg-mono"), ["consolas"]);
      expect("等宽字体落盘", localStorage.getItem(MONO_KEY), "consolas");

      seen.uiBefore = uiBefore;
      seen.uiAfter = uiAfter;
      seen.fontSize = readFontSize();
      seen.row = rows;
    } catch (err) {
      bad.push(`走字号 / 字体 / 密度的过程抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      // 收拾现场：三项都还原成进来时的样子
      applyUiFont(prevUiFont);
      applyMono(prevMono);
      setFontSize(prevFont);
      applyDensity(prevDensity);
    }

    document.title = bad.length
      ? `FONT-SELFTEST-FAIL ${JSON.stringify(bad)} ${JSON.stringify(seen)}`
      : `FONT-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// ================= 设计稿壳层接线 =================
// 这一层只做结构：rail 图标栏、三态（双栏/终端/文件）、互换、pin 接线。
// 功能全部复用已有实现，不另起一套。
(function () {
  const railNew = document.getElementById("btn-new-rail");
  const railNewIcon = document.getElementById("btn-new-rail-icon");
  const splitBox = document.getElementById("split");
  const swapBtn = document.getElementById("btn-swap");
  const STAGE_KEY = "portio.stageMode";
  const FLIP_KEY = "portio.stageFlip";

  function openNew() {
    const btn = document.getElementById("btn-new");
    if (btn) btn.click();
  }
  railNew?.addEventListener("click", openNew);
  railNewIcon?.addEventListener("click", openNew);

  // 两个 pin 都只是"展开并固定 / 取消固定"，落盘走 applyFold / applyFilesFold
  document.getElementById("btn-sess-pin")?.addEventListener("click", (ev) => {
    ev.stopPropagation();
    applyFold(!sidebarFolded);
  });
  document.getElementById("btn-files-pin")?.addEventListener("click", (ev) => {
    ev.stopPropagation();
    applyFilesFold(!filesFolded);
  });
  // M3 把手条：收起态下整条就是展开入口（同一块面板从 68 变宽到 340）
  document.getElementById("files-handle")?.addEventListener("click", (ev) => {
    ev.stopPropagation();
    if (filesFolded) applyFilesFold(false);
  });
  document.getElementById("files-handle")?.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); if (filesFolded) applyFilesFold(false); }
  });

  function setStageMode(mode, save) {
    if (!["split", "term", "files"].includes(mode)) mode = "split";
    splitBox.classList.toggle("mode-term", mode === "term");
    splitBox.classList.toggle("mode-files", mode === "files");
    document.body.classList.toggle("stage-term", mode === "term");
    document.body.classList.toggle("stage-files", mode === "files");
    document.querySelectorAll(".mode-seg [data-layout]").forEach((b) => {
      const on = b.dataset.layout === mode;
      b.classList.toggle("on", on);
      b.setAttribute("aria-pressed", String(on));
    });
    if (swapBtn) swapBtn.hidden = mode !== "split";
    if (mode !== "split") filesPeek = false;
    syncFilesFoldUI();
    if (save) localStorage.setItem(STAGE_KEY, mode);
    requestAnimationFrame(() => { try { fitQuietly(); } catch (e) {} });
  }
  function setFlip(on, save) {
    splitBox.classList.toggle("flip", on);
    if (swapBtn) swapBtn.setAttribute("aria-pressed", String(on));
    if (save) localStorage.setItem(FLIP_KEY, on ? "1" : "0");
    // 列宽是内联快照：换边后必须按新的列序重写，否则文件面板会落到 1fr 那一列、宽度失控
    try { syncFilesFoldUI(); } catch (e) {}
    requestAnimationFrame(() => { try { fitQuietly(); } catch (e) {} });
  }

  document.querySelectorAll(".mode-seg [data-layout]").forEach((b) => {
    b.addEventListener("click", () => setStageMode(b.dataset.layout, true));
  });
  swapBtn?.addEventListener("click", () => setFlip(!splitBox.classList.contains("flip"), true));
  setStageMode(localStorage.getItem(STAGE_KEY) || "split", false);
  setFlip(localStorage.getItem(FLIP_KEY) === "1", false);

  document.getElementById("btn-history")?.addEventListener("click", () => openHist());
  document.getElementById("btn-term-clear")?.addEventListener("click", () => {
    try { sendRaw(activeCell(), "\f"); } catch (e) {}
  });
  document.getElementById("btn-term-log")?.addEventListener("click", () => {
    document.getElementById("btn-log-open")?.click();
  });
  document.getElementById("btn-files-refresh")?.addEventListener("click", () => {
    document.getElementById("remote-refresh")?.click();
  });

  window.addEventListener("keydown", (e) => {
    if (!e.ctrlKey || e.altKey || e.metaKey) return;
    if (e.shiftKey && e.key.toLowerCase() === "x") {
      e.preventDefault();
      setFlip(!splitBox.classList.contains("flip"), true);
      return;
    }
    if (!e.shiftKey && ["1", "2", "3"].includes(e.key)) {
      e.preventDefault();
      setStageMode({ 1: "split", 2: "term", 3: "files" }[e.key], true);
    }
  });

  // 文件列头计数：设计稿每列有「N 项」，这里跟着真实行数走。
  function addCount(side) {
    const bar = document.querySelector(`.fp-block[data-side="${side}"] .fp-bar`);
    const list = document.getElementById(`${side}-list`);
    if (!bar || !list) return;
    let count = bar.querySelector(".fp-count");
    if (!count) {
      count = document.createElement("span");
      count.className = "fp-count";
      count.style.cssText = "font-size:var(--gfs-10);color:var(--text-3);font-family:var(--mono);flex:none";
      const filter = bar.querySelector(".fp-filter");
      if (filter) filter.after(count); else bar.append(count);
    }
    const sync = () => {
      const n = list.querySelectorAll(".fp-row").length;
      count.textContent = n ? `${n} 项` : "";
    };
    sync();
    new MutationObserver(sync).observe(list, { childList: true });
  }
  addCount("remote");
  addCount("local");
})();


// ---------- 无头自检：#scheme-test（自定义 .xcs + ASCII/非 ASCII 分设字体） ----------
// 判据围着四件事转，不看“按钮点了会变色”：
//   ① .xcs 解析认 text/background/xxx(bold)，[Names] 只取名字不参与配色；
//   ② 自定义真挂到 xterm 上，切界面深浅也不再带动它；
//   ③ 导出的 .xcs 能再读回来，底色 / 亮红 / 名字都不丢；
//   ④ ASCII 字体在前、非 ASCII 在后，末尾仍落 monospace。
if (location.hash === "#scheme-test") {
  (function schemeTest() {
    const bad = [];
    const seen = {};
    let real = null;
    eachTerm((t) => { if (!real) real = t; });
    function expect(what, got, want) {
      if (JSON.stringify(got) !== JSON.stringify(want)) {
        bad.push(`${what}：${JSON.stringify(got)} ≠ ${JSON.stringify(want)}`);
      }
    }
    const prev = {
      scheme: localStorage.getItem(SCHEME_KEY),
      term: localStorage.getItem(TERM_KEY),
      theme: localStorage.getItem("portio.theme"),
      ascii: localStorage.getItem(ASCII_FONT_KEY),
      cjk: localStorage.getItem(CJK_FONT_KEY),
    };
    const sample = [
      "[Monokai]",
      "Text=ffffff",
      "Text(Bold)=ffffff",
      "Background=272822",
      "Black=000000",
      "Red=f92672",
      "Green=80ff80",
      "Yellow=66d9ef",
      "Blue=ae81ff",
      "Magenta=f92672",
      "Cyan=a6e22e",
      "White=c0c0c0",
      "Black (Bold)=000000",
      "Red (Bold)=de8e30",
      "Green (Bold)=80ff80",
      "Yellow (Bold)=66d9ef",
      "Blue (Bold)=ae81ff",
      "Magenta (Bold)=f92672",
      "Cyan (Bold)=a6e22e",
      "White (Bold)=ffffff",
      "[NAMES]",
      "count=1",
      "name0=Monokai",
    ].join("\r\n");
    try {
      localStorage.removeItem(SCHEME_KEY);
      applyTerm("auto");
      const s = parseXcs(sample, "fallback");
      expect("解析出的名字取 [Names]", s.name, "Monokai");
      expect("解析出的底色", s.background, xcsBg);
      expect("解析出的前景", s.foreground, xcsFg);
      expect("xxx(bold) 进亮色", s.brightRed, xcsBrightRed);
      expect("普通色没被亮色覆盖", s.red, xcsRed);

      localStorage.setItem(SCHEME_KEY, JSON.stringify(s));
      expect("应用自定义返回 custom", applyTerm("custom"), "custom");
      expect("盘里留下 custom", readTerm(), "custom");
      expect("根上有 data-term=custom", root.dataset.term, "custom");
      expect("CSS 变量也换成自定义底色", getComputedStyle(root).getPropertyValue("--term-bg").trim(), xcsBg);
      expect("xterm 底色", real && real.options.theme.background, xcsBg);
      expect("xterm 亮红", real && real.options.theme.brightRed, xcsBrightRed);

      applyTheme("light");
      expect("界面切浅色后终端底色仍不跟", real && real.options.theme.background, xcsBg);

      const back = parseXcs(schemeXcs(s), "roundtrip");
      expect("导出的名字能读回", back.name, "Monokai");
      expect("导出的底色能读回", back.background, xcsBg);
      expect("导出的亮红能读回", back.brightRed, xcsBrightRed);
      expect("导出里带 [Names]", schemeXcs(s).includes("[Names]"), true);

      localStorage.setItem(ASCII_FONT_KEY, "Fira Code");
      localStorage.setItem(CJK_FONT_KEY, "Microsoft YaHei UI");
      applyFontSplit();
      const ff = String(real && real.options.fontFamily);
      expect("ASCII 字体排在前面", ff.includes('"Fira Code"'), true);
      expect("非 ASCII 字体跟在后面", ff.indexOf("Microsoft YaHei UI") > ff.indexOf("Fira Code"), true);
      expect("末尾仍落 monospace", ff.endsWith("monospace"), true);
      localStorage.removeItem(ASCII_FONT_KEY);
      localStorage.removeItem(CJK_FONT_KEY);
      applyFontSplit();
      expect("留空时中文仍回退到系统中文", String(real.options.fontFamily).includes("Microsoft YaHei UI"), true);
      seen.ff = ff;
      seen.scheme = s.name;
    } catch (err) {
      bad.push(`走配色 / 字体分设的过程抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      for (const [k, v] of [[SCHEME_KEY, prev.scheme], [ASCII_FONT_KEY, prev.ascii], [CJK_FONT_KEY, prev.cjk]]) {
        if (v === null) localStorage.removeItem(k);
        else localStorage.setItem(k, v);
      }
      applyTheme(prev.theme || "dark");
      applyTerm(prev.term || "auto");
      applyFontSplit();
      syncSegs();
    }
    document.title = bad.length
      ? `SCHEME-SELFTEST-FAIL ${JSON.stringify(bad)} ${JSON.stringify(seen)}`
      : `SCHEME-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// 高亮 / 触发：这条自检只认真实 xterm 的 decoration 和真实写到 ssh_input 的字节。
// 不测"正则引擎"这种纯函数，重点验证：命中挂色、触发只对新行、冷却去重、面板能键盘走通。
// ---------- 无头自检：#settings-test（左目录 + 右内容，分类切换、键盘与滚动） ----------
if (location.hash === "#settings-test") {
  (async () => {
    const fails = [], seen = {};
    const ok = (cond, msg) => { if (!cond) fails.push(msg); };
    const wait = (ms) => new Promise((r) => setTimeout(r, ms));
    const prevCat = localStorage.getItem(SETTINGS_CAT_KEY);
    // 无头虚拟时钟不推进过渡：不禁掉的话量到的是 scale(.985) 的中间态（720 读成 709.2）
    const killAnim = document.createElement("style");
    killAnim.textContent = "*{transition:none!important;animation:none!important}";
    document.head.appendChild(killAnim);
    try {
      toggleSettings(true, "appearance", false);
      // 等两帧再量：面板开合有 transform，稍早一帧量到的是缩放中间态（720 会读成 709.2）
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
      const sheet = settingsModal.querySelector(".sheet");
      const page = document.getElementById("set-page");
      const nav = document.getElementById("set-nav");
      const btns = [...nav.querySelectorAll(".set-nav-item")];
      const panes = [...settingsModal.querySelectorAll(".set-pane")];
      ok(!!sheet && settingsModal.classList.contains("open"), "设置面板应能打开");
      ok(Math.round(sheet.getBoundingClientRect().width) === 720, `设置宽度应为 720：${sheet.getBoundingClientRect().width}`);
      ok(btns.length === 4, `分类不应过多，应为 4 类：${btns.length}`);
      ok(panes.length === 4, `右侧应有 4 个内容页：${panes.length}`);
      ok(settingsModal.querySelectorAll(".set-pane.on").length === 1, "同一时间只应显示一类设置");
      ok(Math.round(sheet.getBoundingClientRect().height) <= window.innerHeight - 31,
        `面板不应超出窗口：${sheet.getBoundingClientRect().height}/${window.innerHeight}`);
      ok(sheet.scrollWidth <= sheet.clientWidth + 1, `面板不应横向溢出：${sheet.scrollWidth}/${sheet.clientWidth}`);
      page.scrollTop = 240;
      ok(settingsModal.querySelector(".set .body").scrollTop === 0, "外层 body 不应跟着滚");
      page.scrollTop = 0;

      // 设置项 ID 全部还在，并且都落在右侧内容里；重构不能把字段丢掉或挪到目录栏
      const ids = ["seg-skin", "seg-theme", "acc-row", "seg-ui-font", "seg-density", "seg-term",
        "set-font", "seg-mono", "set-ascii-font", "set-cjk-font", "seg-boot-side", "seg-boot-files",
        "seg-layout", "seg-defw", "seg-perm", "seg-xfer-conc", "seg-xfer-rate", "seg-panes",
        "seg-scroll", "hosts-count", "log-path", "update-ver", "update-status",
        "seg-update-channel", "seg-update-freq", "btn-update-check", "btn-update-open", "update-recovery",
        "btn-update-reset", "btn-set-close"];
      const missing = ids.filter((id) => !document.getElementById(id));
      ok(missing.length === 0, `设置字段丢了：${missing.join(",")}`);
      const outside = ids.filter((id) => {
        const el = document.getElementById(id);
        return el && id !== "btn-set-close" && !el.closest("#set-page");
      });
      ok(outside.length === 0, `设置字段跑到目录栏或页脚外：${outside.join(",")}`);

      // 点击分类：右侧切页，目录只亮一个
      btns[2].click();
      await wait(40);
      ok(settingsModal.querySelector(".set-pane.on").dataset.pane === "transfer", "点击分类应切到对应内容");
      ok(btns.filter((b) => b.getAttribute("aria-current") === "page").length === 1, "目录应只有一个当前项");
      ok(page.scrollHeight > page.clientHeight, `右侧内容应在自己的容器里滚动：${page.scrollHeight}/${page.clientHeight}`);
      page.scrollTop = 240;
      ok(settingsModal.querySelector(".set .body").scrollTop === 0, "外层 body 不应跟着滚");
      page.scrollTop = 0;

      // 键盘：方向键在目录里走，不靠鼠标也能换分类
      btns[0].focus();
      btns[0].dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }));
      await wait(40);
      ok(document.activeElement?.dataset.cat === "terminal", "ArrowDown 应落到「终端」");
      ok(settingsModal.querySelector(".set-pane.on").dataset.pane === "terminal", "键盘切换也应换内容");
      ok(localStorage.getItem(SETTINGS_CAT_KEY) === "terminal", "当前分类应记住");

      // 关掉再开：回到上次分类，不重新从「外观」开始
      toggleSettings(false);
      toggleSettings(true, null, false);
      await wait(260);
      ok(settingsModal.querySelector(".set-pane.on").dataset.pane === "terminal", "重开应回到上次分类");

      // Esc 关面板；焦点环靠键盘走，Tab 留在面板内
      btns[0].focus();
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
      ok(!settingsModal.classList.contains("open"), "Esc 应能关掉设置");
      seen.cats = "4";
      seen.width = "720";
      seen.scroll = "page";
      seen.key = "arrows";
    } catch (err) {
      fails.push(`走设置分类的过程抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      if (prevCat === null) localStorage.removeItem(SETTINGS_CAT_KEY);
      else localStorage.setItem(SETTINGS_CAT_KEY, prevCat);
      toggleSettings(false);
      killAnim.remove();
    }
    document.title = fails.length
      ? `SETTINGS-SELFTEST-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
      : `SETTINGS-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// ---------- 无头自检：#compose-test（多行发送 / 草稿保存 / 录制生成脚本 / Esc） ----------
if (location.hash === "#compose-test") {
  (async () => {
    const fails = [], seen = {};
    const ok = (cond, msg) => { if (!cond) fails.push(msg); };
    const wait = (ms) => new Promise((r) => setTimeout(r, ms));
    const prevDraft = localStorage.getItem(COMPOSE_KEY);
    const prevFake = fakeInvoke;
    const cell = activeCell();
    const prevSid = cell.sid;
    const sent = [];
    try {
      localStorage.removeItem(COMPOSE_KEY);
      composeText.value = "";
      fakeInvoke = async (cmd, args) => {
        if (cmd === "ssh_input") sent.push({ id: args.id, data: args.data });
        return null;
      };
      cell.sid = 91;
      openCompose(true, false);
      await wait(120);
      ok(!composeBox.hidden, "撰写窗格应能打开");
      ok(document.getElementById("btn-compose").getAttribute("aria-pressed") === "true", "入口按钮应呈按下态");

      composeText.value = "ls -la\ncd /tmp";
      composeText.dispatchEvent(new Event("input", { bubbles: true }));
      await wait(360);
      ok(localStorage.getItem(COMPOSE_KEY) === "ls -la\ncd /tmp", `草稿应存本机：${localStorage.getItem(COMPOSE_KEY)}`);
      ok(composeCount.textContent.includes("2 行"), `行数应显示：${composeCount.textContent}`);
      composeText.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", ctrlKey: true, bubbles: true }));
      await wait(120);
      ok(sent.length === 1 && sent[0].id === 91, `Ctrl+Enter 应发到当前会话：${JSON.stringify(sent)}`);
      ok(sent[0] && sent[0].data === "ls -la\rcd /tmp\r", `多行应换成 CR 并补行尾：${JSON.stringify(sent[0] && sent[0].data)}`);

      sent.length = 0;
      composeText.value = "";
      composeText.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", ctrlKey: true, bubbles: true }));
      await wait(80);
      ok(sent.length === 0, "空草稿不应发送");

      // 录制只收输入字符：回车断行、方向键整段跳过，不停在控制码上
      composeText.value = "";
      saveComposeDraft();
      startComposeRecord();
      await wait(40);
      ok(composeRecLbl.textContent === "停止", "录制中应显示停止");
      ok(localStorage.getItem(COMPOSE_KEY) === "", "录制前草稿应已清空");
      recordComposeInput("ls -la\rcd /tmp\r\x1b[A", cell);
      stopComposeRecord(true);
      await wait(40);
      ok(composeText.value === "ls -la\ncd /tmp", `录制应生成两行脚本：${JSON.stringify(composeText.value)}`);
      ok(composeRec === null && composeRecLbl.textContent === "录制", "停止后应退出录制态");

      composeText.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
      ok(composeBox.hidden, "Esc 应关闭撰写窗格");
      ok(document.getElementById("btn-compose").getAttribute("aria-pressed") === "false", "关闭后入口应弹起");
      seen.lines = "2";
      seen.rec = "2";
      seen.send = "cr";
    } catch (err) {
      fails.push(`走撰写窗格的过程抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      fakeInvoke = prevFake;
      cell.sid = prevSid;
      if (prevDraft === null) localStorage.removeItem(COMPOSE_KEY);
      else localStorage.setItem(COMPOSE_KEY, prevDraft);
      composeText.value = prevDraft || "";
      openCompose(false, false);
    }
    document.title = fails.length
      ? `COMPOSE-SELFTEST-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
      : `COMPOSE-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

if (location.hash === "#rule-test") {
  (async () => {
    const fails = [];
    const ok = (cond, msg) => { if (!cond) fails.push(msg); };
    const seen = {};
    const wait = (ms) => new Promise((r) => setTimeout(r, ms));
    const prevRules = localStorage.getItem(RULES_KEY);
    const prevFake = fakeInvoke;
    const cell = activeCell();
    const prevSid = cell.sid;
    const sent = [];
    const write = async (s) => { cell.term.write(s); await wait(260); };
    try {
      localStorage.removeItem(RULES_KEY);
      fakeInvoke = async (cmd, args) => {
        if (cmd === "ssh_input") sent.push({ id: args.id, data: args.data });
        return null;
      };
      cell.sid = 77;
      cell.term.reset();
      await wait(80);

      // 非法正则不落盘：readRules 会把坏规则过滤掉，不会在输出里反复抛异常
      saveRules([{ id: "bad", pattern: "([", kind: "regex", action: "toast", color: "rose" }]);
      ok(readRules().length === 0, `非法正则不该留下：${JSON.stringify(readRules())}`);
      saveRules([
        { id: "r1", pattern: "ERROR", kind: "text", caseSensitive: true, action: "toast", color: "rose" },
        { id: "r2", pattern: "([0-9]{1,3}\\.){3}[0-9]{1,3}", kind: "regex", action: "highlight", color: "blue" },
        { id: "r3", pattern: "^\\[[^]]+\\] 失败", kind: "regex", action: "send", color: "amber", sendText: "/log {line}", enter: true },
      ]);
      await write("ok ERROR 10.0.0.1\r\n");
      ok(cell._ruleDecor.length >= 2, `ERROR 与 IP 应各挂一段色：${cell._ruleDecor.length}`);
      ok(ruleList.children.length === 3, `规则列表应有 3 条：${ruleList.children.length}`);

      // 面板：520 宽、列表、表单、发送行都按 HIG 的字段排；Esc 能关
      openRuleModal(true, false);
      await wait(260);
      ok(ruleModal.classList.contains("open"), "规则面板应能打开");
      const sheet = ruleModal.querySelector(".sheet");
      ok(Math.round(sheet.getBoundingClientRect().width) === 520, `面板宽度应为 520：${sheet.getBoundingClientRect().width}`);
      ok(sheet.scrollWidth <= sheet.clientWidth + 1, `面板不该横向溢出：${sheet.scrollWidth}/${sheet.clientWidth}`);
      ok(document.getElementById("rule-sub").textContent.includes("3 条"), "规则数应显示在标题旁");
      const closeBtn = document.getElementById("rule-close");
      closeBtn.focus();
      closeBtn.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", bubbles: true }));
      ok(ruleModal.contains(document.activeElement) && document.activeElement !== closeBtn,
        `Tab 应留在面板里：${document.activeElement && document.activeElement.id}`);
      const firstEdit = ruleList.querySelector("[data-edit]");
      firstEdit.focus();
      firstEdit.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", shiftKey: true, bubbles: true }));
      ok(document.activeElement === closeBtn, "Shift+Tab 应从首项绕到关闭按钮");
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
      ok(!ruleModal.classList.contains("open"), "Esc 应能关掉规则面板");

      // 编辑 r2 → 改成正则 FAIL、发送行出现、Ctrl+Enter 保存（全程只键盘）
      document.querySelector('[data-edit="r2"]').click();
      ok(rulePattern.value === "([0-9]{1,3}\\.){3}[0-9]{1,3}", `编辑应回填原 pattern：${rulePattern.value}`);
      document.querySelector('#seg-rule-action [data-v="send"]').click();
      ok(!ruleSendRow.hidden, "选发送后应出现发送内容");
      rulePattern.value = "FAIL";
      rulePattern.dispatchEvent(new Event("input", { bubbles: true }));
      ruleSend.value = "{match}|{line}";
      document.getElementById("rule-enter").checked = true;
      rulePattern.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", ctrlKey: true, bubbles: true }));
      await wait(40);
      ok(readRules().some((r) => r.pattern === "FAIL" && r.action === "send" && r.enter), `Ctrl+Enter 应保存 FAIL：${JSON.stringify(readRules())}`);
      ok(ruleCancel.hidden && ruleSaveBtn.textContent === "保存规则", "保存后表单应回到新建态");
      document.getElementById("rule-close").click();

      // 只对"以后的新输出"触发：写一行 FAIL 发一次；3 秒内再来一行同规则不再发
      sent.length = 0;
      await write("boot FAIL now\r\n");
      ok(sent.length === 1 && sent[0].id === 77, `新行命中应发一次：${JSON.stringify(sent)}`);
      ok(String(sent[0] && sent[0].data).includes("FAIL|boot FAIL now"), `发送内容应替换 {match}/{line}：${sent[0] && sent[0].data}`);
      ok(String(sent[0] && sent[0].data).endsWith("\r"), "补回车应生效");
      await write("again FAIL\r\n");
      ok(sent.length === 1, `3 秒冷却内同规则不应再发：${JSON.stringify(sent)}`);

      // 清空规则后 decoration 要撤掉，不能把旧颜色留在屏上
      saveRules([]);
      await wait(200);
      ok(cell._ruleDecor.length === 0, `清空规则后不该有残留 decoration：${cell._ruleDecor.length}`);
      seen.decor = "2+";
      seen.panel = "520";
      seen.sent = "cooldown";
    } catch (err) {
      fails.push(`走高亮 / 触发的过程抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      fakeInvoke = prevFake;
      cell.sid = prevSid;
      if (prevRules === null) localStorage.removeItem(RULES_KEY);
      else localStorage.setItem(RULES_KEY, prevRules);
      saveRules(readRules());
      openRuleModal(false, false);
      resetRuleForm();
    }
    document.title = fails.length
      ? `RULE-SELFTEST-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
      : `RULE-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// ---------- 无头自检：#termdir-test（终端目录跟踪 + 文件栏跳转） ----------
if (location.hash === "#termdir-test") {
  (async () => {
    const fails = [];
    const ok = (cond, msg) => { if (!cond) fails.push(msg); };
    const seen = {};
    const wait = (ms) => new Promise((r) => setTimeout(r, ms));
    const prevFake = fakeInvoke;
    const cell = activeCell();
    const prevSid = cell.sid;
    const prevSession = sessionId;
    const prevCwd = cell.cwd;
    const prevRaw = cell.cwdRaw;
    const prevHome = cell.home;
    const prevRemotePath = remotePath;
    const calls = [];
    try {
      // 纯解析器先各测一遍：OSC 7、标题、提示符三种来源。
      ok(cwdFromOsc7("file://demo/home/tyler/work%20dir") === "/home/tyler/work dir", "OSC 7 要解码 %20");
      ok(cwdFromOsc7("file://demo/var/log") === "/var/log", "OSC 7 普通绝对路径");
      ok(cwdFromTitle("tyler@demo: /srv/app") === "/srv/app", "标题里的绝对路径要认");
      ok(cwdFromTitle("tyler@demo: ~/src") === "~/src", "标题里的 ~ 路径要认");
      ok(cwdFromTitle("tyler@demo: src") === null, "只有 basename 的标题不许猜");
      ok(cwdFromPromptText("tyler@demo:~/src$") === "~/src", "提示符 ~ 路径要认");
      ok(cwdFromPromptText("[root@demo /var/log]#") === "/var/log", "方括号提示符要认");
      ok(cwdFromPromptText("root@demo:/etc#") === "/etc", "root 提示符要认");
      ok(cwdFromPromptText("tyler@demo:src$") === null, "没有绝对路径的提示符不许猜");

      fakeInvoke = async (cmd, args) => {
        calls.push([cmd, args]);
        if (cmd === "sftp_list") return [{ name: "app", path: `${args.path}/app`, is_dir: true, size: 0, modified: 0, perm: "drwxr-xr-x" }];
        return null;
      };
      cell.sid = 88;
      sessionId = 88;
      cell.home = "/home/tyler";
      cell.cwdRaw = null;
      cell.cwd = null;
      cell.term.reset();
      syncTermDirButton();
      await wait(80);
      ok(!document.getElementById("btn-term-dir").disabled, "连上后跳转钮应可用");

      // 真终端喂一条 OSC 7，确认旁路解析真的挂上了，而不是只测函数。
      cell.term.write("\x1b]7;file://demo/home/tyler/work%20dir\x1b\\");
      await wait(220);
      ok(cell.cwd === "/home/tyler/work dir", `终端 OSC 7 后 cwd 应为 /home/tyler/work dir：${cell.cwd}`);
      ok(document.getElementById("btn-term-dir").title.includes("work dir"), "按钮提示应写出当前目录");

      // 再喂一条带 ~ 的提示符，home 展开。
      cell.term.write("\r\ntyler@demo:~/src$\x20");
      await wait(240);
      ok(cell.cwd === "/home/tyler/src", `提示符 ~ 应展开成 /home/tyler/src：${cell.cwd}`);

      // 点按钮：文件面板应真的切到终端目录。
      document.getElementById("btn-term-dir").click();
      await wait(120);
      ok(remotePath === "/home/tyler/src", `点跳转后远端栏应在终端目录：${remotePath}`);
      const last = calls[calls.length - 1];
      ok(last && last[0] === "sftp_list" && last[1].path === "/home/tyler/src", `应只列终端目录：${JSON.stringify(last)}`);

      // 没连接时按钮应禁用，别让人点了以为坏了。
      cell.sid = null;
      syncTermDirButton();
      ok(document.getElementById("btn-term-dir").disabled, "未连接时跳转钮应禁用");
      seen.cwd = cell.cwdRaw;
      seen.jump = remotePath;
    } catch (err) {
      fails.push(`走终端目录的过程抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      fakeInvoke = prevFake;
      cell.sid = prevSid;
      sessionId = prevSession;
      cell.cwd = prevCwd;
      cell.cwdRaw = prevRaw;
      cell.home = prevHome;
      remotePath = prevRemotePath;
      syncTermDirButton();
    }
    document.title = fails.length
      ? `TERMDIR-SELFTEST-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
      : `TERMDIR-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// ---------- 无头自检：#dirpick-test（应用内远端/本地目录选择器） ----------
if (location.hash === "#dirpick-test") {
  (async () => {
    const fails = [];
    const ok = (cond, msg) => { if (!cond) fails.push(msg); };
    const seen = {};
    const wait = (ms) => new Promise((r) => setTimeout(r, ms));
    const prevFake = fakeInvoke;
    const prevSid = sessionId;
    const prevRemotePath = remotePath;
    const prevLocalPath = localPath;
    const calls = [];
    const remoteTree = {
      "/": [
        { name: "alpha", path: "/alpha", is_dir: true, size: 0, modified: 0, perm: "drwxr-xr-x" },
        { name: "readme.txt", path: "/readme.txt", is_dir: false, size: 8, modified: 0, perm: "-rw-r--r--" },
      ],
      "/alpha": [{ name: "beta", path: "/alpha/beta", is_dir: true, size: 0, modified: 0, perm: "drwxr-xr-x" }],
      "/alpha/beta": [],
    };
    const localItems = [
      { name: "Documents", path: "C:\\Users\\Tyler\\Documents", is_dir: true, size: 0, modified: 0 },
      { name: "notes.txt", path: "C:\\Users\\Tyler\\notes.txt", is_dir: false, size: 4, modified: 0 },
    ];
    try {
      fakeInvoke = async (cmd, args) => {
        calls.push([cmd, args]);
        if (cmd === "sftp_list") return remoteTree[args.path] || [];
        if (cmd === "local_list") return [args.path || "C:\\Users\\Tyler", localItems];
        return null;
      };
      sessionId = 91;
      remotePath = "/";
      localPath = "C:\\Users\\Tyler";
      openDirPick("remote");
      await wait(160);
      ok(dirPickModal.classList.contains("open"), "远端目录选择器应打开");
      ok(dirPickSub.textContent === "远端", "默认应停在远端一侧");
      ok(dirPickList.querySelectorAll(".dp-row").length === 1, "只列目录，不列 readme.txt");
      ok(dirPickOk.disabled === false, "有路径时「选择此目录」应可用");
      ok(document.activeElement === dirPickPath, "打开后焦点应在路径输入框");

      // 切到本地：同一个弹窗换数据源，本地 home 由 local_list 回来。
      document.querySelector('#seg-dirpick [data-v="local"]').click();
      await wait(160);
      ok(dirPickSub.textContent === "本地", "分段切到本地后标题要变");
      ok(dirPick.path === "C:\\Users\\Tyler", `本地路径应回到 local_list 的 home：${dirPick.path}`);
      ok(dirPickList.querySelectorAll(".dp-row").length === 1, "本地也只列目录，不列 notes.txt");

      // 键盘：↓ 选中，Enter 进入 alpha；Backspace 回上一级。
      document.querySelector('#seg-dirpick [data-v="remote"]').click();
      await wait(160);
      dirPickList.focus();
      dirPickList.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }));
      dirPickList.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
      await wait(180);
      ok(dirPick.path === "/alpha", `Enter 应进入 alpha：${dirPick.path}`);
      dirPickList.dispatchEvent(new KeyboardEvent("keydown", { key: "Backspace", bubbles: true }));
      await wait(180);
      ok(dirPick.path === "/", `Backspace 应回上一级：${dirPick.path}`);

      // 选当前目录：真的把文件栏切过去，弹窗收起。
      dirPickList.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
      await wait(180);
      dirPickOk.click();
      await wait(160);
      ok(!dirPickModal.classList.contains("open"), "选择后弹窗应收起");
      ok(remotePath === "/alpha", `文件栏应切到 /alpha：${remotePath}`);

      // Esc 关，焦点回到打开它的按钮，键盘不丢。
      document.getElementById("local-browse").focus();
      openDirPick("local");
      await wait(160);
      dirPickModal.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
      await wait(40);
      ok(!dirPickModal.classList.contains("open"), "Esc 应关掉目录选择器");
      ok(document.activeElement === document.getElementById("local-browse"), "关闭后焦点应回到本地浏览钮");
      ok(!calls.some(([cmd]) => cmd === "local_pick_dir"), "不能再调 Windows 原生选目录框");
      seen.rows = "1/1";
      seen.enter = "alpha";
      seen.pick = remotePath;
    } catch (err) {
      fails.push(`走目录选择器的过程抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      fakeInvoke = prevFake;
      sessionId = prevSid;
      remotePath = prevRemotePath;
      localPath = prevLocalPath;
      closeDirPick();
    }
    document.title = fails.length
      ? `DIRPICK-SELFTEST-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
      : `DIRPICK-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}

// ---------- 无头自检：#update-test（版本解析、渠道、提示条、多镜像下载、跳过/永不提示、主页入口） ----------
if (location.hash === "#update-test") {
  (async () => {
    const fails = [], seen = {};
    const ok = (cond, msg) => { if (!cond) fails.push(msg); };
    const wait = (ms) => new Promise((r) => setTimeout(r, ms));
    const realFetch = window.fetch;
    const prevFake = fakeInvoke;
    const verEl = document.querySelector(".titlebar .brand .ver");
    const prevVer = verEl.textContent;
    const keys = [UPDATE_CHANNEL_KEY, UPDATE_SKIP_KEY, UPDATE_MUTED_KEY, UPDATE_FREQ_KEY, UPDATE_LAST_ATTEMPT_KEY];
    const prevPrefs = Object.fromEntries(keys.map((k) => [k, localStorage.getItem(k)]));
    for (const k of keys) localStorage.removeItem(k);
    const opened = [];
    let downloadReq = null;
    let installMode = "";
    let revealCalls = 0;
    const sha = "a".repeat(64);
    const assetName = (tag) => {
      const p = updatePlatform();
      if (p === "windows") return `Portio_${tag.replace(/^v/, "")}_x64-setup.exe`;
      if (p === "macos") return `Portio_${tag.replace(/^v/, "")}_universal.dmg`;
      return `Portio_${tag.replace(/^v/, "")}_amd64.AppImage`;
    };
    const assetFor = (tag) => ({
      name: assetName(tag),
      size: 1000,
      digest: `sha256:${sha}`,
      browser_download_url: `https://github.com/yunyu697/portio/releases/download/${tag}/${assetName(tag)}`,
    });
    const release = (tag, extra = {}) => ({
      tag_name: tag,
      html_url: `https://github.com/yunyu697/portio/releases/tag/${tag}`,
      prerelease: tag.includes("RC"),
      draft: false,
      assets: [assetFor(tag)],
      ...extra,
    });
    let nextBody = [];
    let nextError = null;
    let nextLatestStatus = 0;
    let failDirect403 = false;
    let seenUrl = "";
    fakeInvoke = async (cmd, args) => {
      if (cmd === "open_external") { opened.push(args.url); return null; }
      if (cmd === "update_reveal") { revealCalls += 1; return null; }
      if (cmd === "update_install") { installMode = args.mode; return null; }
      if (cmd === "update_download") {
        downloadReq = args.req;
        const done = {
          path: `C:\\Users\\Tyler\\Downloads\\${args.req.fileName}`,
          sha256: args.req.sha256.replace(/^sha256:/, ""),
          size: args.req.size,
          fileName: args.req.fileName,
        };
        args.onEvent.emit({ kind: "source", name: "gh-proxy.com", url: args.req.urls[0], index: 0, total: args.req.urls.length });
        args.onEvent.emit({ kind: "progress", received: 200, total: args.req.size });
        args.onEvent.emit({ kind: "progress", received: 800, total: args.req.size });
        args.onEvent.emit({ kind: "verifying", path: done.path });
        args.onEvent.emit({ kind: "done", path: done.path, sha256: args.req.sha256, size: args.req.size });
        return done;
      }
      return null;
    };
    window.fetch = async (url) => {
      seenUrl = String(url);
      if (nextError) throw nextError;
      if (failDirect403 && seenUrl.startsWith(UPDATE_API)) {
        return { ok: false, status: 403, json: async () => ({}) };
      }
      if (/\/releases\/latest$/.test(seenUrl)) {
        if (nextLatestStatus) return { ok: false, status: nextLatestStatus, json: async () => ({}) };
        return { ok: true, json: async () => (Array.isArray(nextBody) ? nextBody[0] : nextBody) };
      }
      return { ok: true, json: async () => nextBody };
    };
    try {
      // 纯函数：RC 编号、正式版高于同基数 RC、前缀 v 可省。
      ok(JSON.stringify(parseVer("v1.1.2-RC8")) === JSON.stringify({ major: 1, minor: 1, patch: 2, rc: 8 }), "应能解析 v1.1.2-RC8");
      ok(parseVer("1.1.2")?.rc === null, "正式版 rc 应为 null");
      ok(parseVer("1.1.2-RC8").rc === 8, "RC 编号应取到 8");
      ok(cmpVer(parseVer("1.1.2-RC9"), parseVer("1.1.2-RC8")) === 1, "RC9 应高于 RC8");
      ok(cmpVer(parseVer("1.1.2"), parseVer("1.1.2-RC8")) === 1, "正式版应高于同基数 RC8");
      ok(cmpVer(parseVer("1.1.2-RC8"), parseVer("1.1.1-RC7")) === 1, "主版本高的应更大");
      ok(defaultUpdateChannel("1.1.2-RC8") === "preview", "RC 包默认应进预览通道");
      ok(defaultUpdateChannel("1.1.2") === "stable", "正式包默认应进稳定通道");

      // 有新版：提示条出现，状态写清公开最新。
      verEl.textContent = "1.1.2-RC8";
      nextBody = [release("v1.1.1-RC7"), release("v1.1.2-RC9")];
      await checkUpdate({ manual: false });
      ok(updateInfo.state === "newer", `应判定有新版：${updateInfo.state}`);
      ok(updateInfo.latest === "v1.1.2-RC9", `最新应取 RC9：${updateInfo.latest}`);
      ok(updateInfo.channel === "preview", `RC 包应走预览通道：${updateInfo.channel}`);
      ok(seenUrl.includes("/releases?per_page=20"), `预览通道应查列表：${seenUrl}`);
      ok(document.querySelector('#seg-update-channel button[data-v="preview"]').classList.contains("on"), "预览通道应显示选中");
      ok(!document.getElementById("update-banner").hidden, "有新版时提示条应出现");
      ok(document.getElementById("update-text").textContent.includes("RC9"), "提示条应写出新版本");
      ok(document.getElementById("update-status").textContent.includes("比本机新"), "设置页状态应说明有新版本");
      ok(["update-upgrade", "update-download", "update-skip", "update-mute"].every((id) => {
        const b = document.getElementById(id);
        return b && !b.hidden && !b.disabled;
      }), "提示条应同时给出更新、仅下载、跳过此版本、永不提示");

      // 仅下载：4 个镜像 URL、digest/size 原样传给后端；进度条走完并出现安装/打开目录。
      document.getElementById("update-download").click();
      await wait(30);
      ok(!!downloadReq, "点「仅下载」应调用 update_download");
      ok(downloadReq?.urls?.length === UPDATE_MIRRORS.length, `应传 ${UPDATE_MIRRORS.length} 个镜像：${downloadReq?.urls?.length}`);
      ok(downloadReq?.urls?.[0].startsWith("https://gh-proxy.com/https://github.com/"), `首个镜像应是 gh-proxy：${downloadReq?.urls?.[0]}`);
      ok(downloadReq?.sha256 === `sha256:${sha}`, `应传 GitHub digest：${downloadReq?.sha256}`);
      ok(downloadReq?.size === 1000, `应传资产大小：${downloadReq?.size}`);
      ok(!document.getElementById("upd-done").hidden, "下载完成后应出现安装与打开下载目录");
      ok(document.getElementById("update-banner").hidden, "下载弹窗打开时应收起提示条");
      ok(document.getElementById("upd-bar").style.getPropertyValue("--p") === "1", "进度条应到 100%");
      ok(document.getElementById("upd-detail").textContent.includes("系统下载目录"), "完成后应说明保存位置");
      document.getElementById("upd-install").click();
      await wait(20);
      ok(installMode === "manual", `「安装」应走手动安装：${installMode}`);
      document.getElementById("upd-reveal").click();
      await wait(20);
      ok(revealCalls === 1, `「打开下载目录」应调用 update_reveal：${revealCalls}`);
      closeUpdateModal();
      ok(!document.getElementById("update-banner").hidden, "关掉下载弹窗后应恢复提示条");

      // 更新：下载完成后自动安装，mode=auto。
      installMode = "";
      document.getElementById("update-upgrade").click();
      await wait(30);
      ok(installMode === "auto", `「更新」应自动安装：${installMode}`);
      ok(updateInfo.download.active === false, "安装阶段不应还标成下载中");
      closeUpdateModal();

      // 跳过此版本：自动检查不再弹，手动检查仍然弹。
      document.getElementById("update-skip").click();
      ok(localStorage.getItem(UPDATE_SKIP_KEY) === "v1.1.2-RC9", "应记住被跳过的版本");
      await checkUpdate({ manual: false });
      ok(document.getElementById("update-banner").hidden, "跳过的版本启动时不应再弹");
      await checkUpdate({ manual: true });
      ok(!document.getElementById("update-banner").hidden, "手动检查不受跳过版本限制");

      // 手动检查是在设置里发起的：结果与动作就留在设置里，浮条不再压到主界面上。
      toggleSettings(true);
      await checkUpdate({ manual: true });
      ok(document.getElementById("update-banner").hidden, "设置打开时浮条不应压在主界面");
      ok(!document.getElementById("btn-upd-install").hidden, "设置页应就地给出更新动作（同一排按钮换装，不另起一行）");
      ok(document.getElementById("btn-update-open").hidden, "有新版时「打开主页」让位给更新动作");
      ok(!document.getElementById("btn-upd-install").disabled, "有资产时设置页更新按钮可用");
      installMode = "";
      document.getElementById("btn-upd-install").click();
      await wait(30);
      ok(installMode === "auto", `设置页「立即更新」应自动安装：${installMode}`);
      ok(updateInfo.download.active === false, "安装阶段不应还标成下载中");
      closeUpdateModal();
      await checkUpdate({ manual: true });
      document.getElementById("btn-upd-skip").click();
      ok(document.getElementById("btn-upd-install").hidden, "跳过后设置页动作应收起");
      ok(!document.getElementById("btn-update-open").hidden, "跳过后「打开主页」应回到那排");
      ok(localStorage.getItem(UPDATE_SKIP_KEY) === "v1.1.2-RC9", "设置页跳过应落盘");
      toggleSettings(false);
      ok(document.getElementById("update-banner").hidden, "已跳过的版本关掉设置后也不该再弹");
      localStorage.removeItem(UPDATE_SKIP_KEY);

      // 永不提示：自动检查不再弹，手动检查仍可用；设置页可恢复。
      localStorage.removeItem(UPDATE_SKIP_KEY);
      localStorage.setItem(UPDATE_MUTED_KEY, "1");
      await checkUpdate({ manual: false });
      ok(document.getElementById("update-banner").hidden, "永不提示时启动检查不应弹");
      await checkUpdate({ manual: true });
      ok(!document.getElementById("update-banner").hidden, "永不提示下手动检查仍应显示结果");
      ok(!document.getElementById("update-recovery").hidden, "设置页应显示恢复入口");
      document.getElementById("btn-update-reset").click();
      ok(localStorage.getItem(UPDATE_MUTED_KEY) === null, "恢复后应清掉永不提示");
      ok(document.getElementById("update-recovery").hidden, "恢复后恢复入口应收起");

      // 检查周期：默认每次启动，切到每天要落盘并被分段控件选中。
      ok(readUpdatePrefs().freq === "startup", `默认周期应为每次启动：${readUpdatePrefs().freq}`);
      document.querySelector('#seg-update-freq button[data-v="daily"]').click();
      await wait(350);
      ok(localStorage.getItem(UPDATE_FREQ_KEY) === "daily", "点每天应落盘");
      ok(readUpdatePrefs().freq === "daily", "读回周期应为每天");
      ok(document.querySelector('#seg-update-freq button[data-v="daily"]').classList.contains("on"), "每天应显示选中");

      // 双通道：稳定版只打 /releases/latest；预览版能看到更高的 RC。
      verEl.textContent = "1.1.2";
      nextBody = release("v1.1.2");
      nextLatestStatus = 0;
      document.querySelector('#seg-update-channel button[data-v="stable"]').click();
      await wait(420);
      ok(localStorage.getItem(UPDATE_CHANNEL_KEY) === "stable", "切稳定版应落盘");
      ok(seenUrl.endsWith("/releases/latest"), `稳定版应打 /releases/latest：${seenUrl}`);
      ok(updateInfo.channel === "stable", `渠道应为 stable：${updateInfo.channel}`);
      ok(updateInfo.state === "ok", `同版本稳定版应为 ok：${updateInfo.state}`);
      ok(document.querySelector('#seg-update-channel button[data-v="stable"]').classList.contains("on"), "稳定版应显示选中");

      nextBody = [release("v1.1.2"), release("v1.1.3-RC1")];
      document.querySelector('#seg-update-channel button[data-v="preview"]').click();
      await wait(420);
      ok(localStorage.getItem(UPDATE_CHANNEL_KEY) === "preview", "切预览版应落盘");
      ok(seenUrl.includes("/releases?per_page=20"), `预览版应查列表：${seenUrl}`);
      ok(updateInfo.channel === "preview", `渠道应为 preview：${updateInfo.channel}`);
      ok(updateInfo.latest === "v1.1.3-RC1", `预览版应取更高 RC：${updateInfo.latest}`);
      ok(updateInfo.state === "newer", `预览版应判定有新版：${updateInfo.state}`);
      ok(document.querySelector('#seg-update-channel button[data-v="preview"]').classList.contains("on"), "预览版应显示选中");

      // 等版本：状态 ok，手动给「已是最新」。
      verEl.textContent = "1.1.2-RC8";
      nextBody = [release("v1.1.2-RC8")];
      await checkUpdate({ manual: true });
      ok(updateInfo.state === "ok", `同版本应为 ok：${updateInfo.state}`);
      ok(document.getElementById("update-status").textContent.includes("已是最新"), "设置页应写已是最新");

      // 本地领先：公开最新更旧时不能谎报「有新版本」。
      nextBody = [release("v1.1.1-RC7")];
      await checkUpdate({ manual: true });
      ok(updateInfo.state === "older", `公开更旧应为 older：${updateInfo.state}`);
      ok(document.getElementById("update-status").textContent.includes("比本机旧"), "设置页应写本机领先");

      // 标签格式不认识：不能假装已是最新。稳定版直读 /releases/latest，这里能拿到未知标签。
      verEl.textContent = "1.1.2";
      localStorage.setItem(UPDATE_CHANNEL_KEY, "stable");
      nextBody = release("nightly-20261129");
      await checkUpdate({ manual: true });
      ok(updateInfo.state === "unknown", `标签不认识应为 unknown：${updateInfo.state}`);

      // 没有当前平台资产：按钮禁用，不能把下载交给后端。
      verEl.textContent = "1.1.2-RC8";
      localStorage.setItem(UPDATE_CHANNEL_KEY, "preview");
      nextBody = [release("v1.1.2-RC9", { assets: [] })];
      await checkUpdate({ manual: true });
      ok(document.getElementById("update-upgrade").disabled, "无资产时更新按钮应禁用");
      ok(document.getElementById("update-download").disabled, "无资产时仅下载按钮应禁用");
      ok(document.getElementById("update-text").textContent.includes("暂无安装包"), "提示条应说明当前平台暂无安装包");

      // 网络失败：状态写原因，不把「查不到」说成「最新」。
      nextBody = [release("v1.1.2-RC9")];
      nextError = new TypeError("Failed to fetch");
      await checkUpdate({ manual: true });
      ok(updateInfo.state === "error", `网络失败应为 error：${updateInfo.state}`);
      ok(document.getElementById("update-status").textContent.includes("网络不可达"), `状态应写网络不可达：${document.getElementById("update-status").textContent}`);
      nextError = null;

      // 直连 403：自动换 gh-proxy 转发的同一份 JSON，仍要查到新版，不能报限流了事。
      verEl.textContent = "1.1.2-RC8";
      localStorage.setItem(UPDATE_CHANNEL_KEY, "preview");
      nextBody = [release("v1.1.2-RC9")];
      failDirect403 = true;
      await checkUpdate({ manual: true });
      ok(updateInfo.state === "newer", `直连 403 应走代理兜底并查到新版：${updateInfo.state}`);
      ok(seenUrl.startsWith("https://gh-proxy.com/https://api.github.com/"), `403 应改走 gh-proxy：${seenUrl}`);
      failDirect403 = false;

      // 稳定版渠道只看 /releases/latest，不列预发布。
      verEl.textContent = "1.1.2";
      localStorage.setItem(UPDATE_CHANNEL_KEY, "stable");
      nextBody = release("v1.1.2");
      await checkUpdate({ manual: true });
      ok(seenUrl.endsWith("/releases/latest"), `稳定版应打 /releases/latest：${seenUrl}`);
      ok(updateInfo.channel === "stable", `渠道应为 stable：${updateInfo.channel}`);

      // 纯预发布仓库：latest 404 时回退列表，只挑正式版；没有正式版不能谎报最新。
      nextLatestStatus = 404;
      nextBody = [release("v1.1.1-RC7"), release("v1.1.2")];
      verEl.textContent = "1.1.2-RC8";
      await checkUpdate({ manual: true });
      ok(seenUrl.includes("/releases?per_page=20"), `latest 404 应回退列表：${seenUrl}`);
      ok(updateInfo.latest === "v1.1.2", `回退列表应取正式版：${updateInfo.latest}`);
      ok(updateInfo.state === "newer", `稳定版应高于 RC8：${updateInfo.state}`);

      nextLatestStatus = 404;
      nextBody = [release("v1.1.2-RC9")];
      verEl.textContent = "1.1.2";
      await checkUpdate({ manual: true });
      ok(updateInfo.state === "error", `无正式版应为 error：${updateInfo.state}`);
      ok(document.getElementById("update-status").textContent.includes("稳定通道暂无正式版"), "无正式版应直说，不能显示已最新");
      nextLatestStatus = 0;

      // 设置页「打开主页」必须指向 GitHub 项目页，不依赖有没有新版。
      opened.length = 0;
      document.getElementById("btn-update-open").click();
      await wait(20);
      ok(opened[0] === UPDATE_HOME_URL, `主页按钮应打开项目页：${opened[0]}`);

      // 版本读不到：检查不启动，状态直说。
      verEl.textContent = "";
      updateInfo.state = "idle";
      updateInfo.current = "";
      paintUpdateStatus();
      ok(document.getElementById("update-status").textContent.includes("版本串读不到"), "空版本号应直接提示");
      seen.parse = "6";
      seen.newer = "RC9";
      seen.equal = "ok";
      seen.older = "RC7";
      seen.error = "net";
      seen.stable = "latest";
      seen.channels = "stable+preview";
      seen.fallback = "latest404";
      seen.mirrors = UPDATE_MIRRORS.length;
      seen.auto = "download+install";
      seen.skip = "version";
      seen.mute = "never";
      seen.home = "github";
    } catch (err) {
      fails.push(`走更新通道的过程抛了异常：${err && err.message ? err.message : err}`);
    } finally {
      window.fetch = realFetch;
      fakeInvoke = prevFake;
      verEl.textContent = prevVer;
      for (const k of keys) {
        if (prevPrefs[k] === null) localStorage.removeItem(k);
        else localStorage.setItem(k, prevPrefs[k]);
      }
      updateChecking = false;
      updateInfo.state = "idle";
      updateInfo.current = prevVer;
      updateInfo.latest = "";
      updateInfo.error = "";
      updateInfo.download.active = false;
      document.getElementById("update-modal").classList.remove("open");
      hideUpdateBanner();
      paintUpdateStatus();
    }
    document.title = fails.length
      ? `UPDATE-SELFTEST-FAIL ${JSON.stringify(fails)} ${JSON.stringify(seen)}`
      : `UPDATE-SELFTEST-OK ${JSON.stringify(seen)}`;
  })();
}
