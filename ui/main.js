// Portio · Ant 皮肤的前端行为
// 一段会话 = 一个终端 + 一个文件域，全部挂在 sessions 映射里，按会话 id 路由，互不串。
// 常驻只有顶上一行 32px；文件是右侧浮层，错误是行内条，凭据才弹窗。

const core = window.__TAURI__?.core ?? null;
const bus = window.__TAURI__?.event ?? null;
const $ = (id) => document.getElementById(id);
const call = (cmd, args) => (core ? core.invoke(cmd, args) : Promise.reject(new Error("no backend")));
const demo = new URLSearchParams(location.search).get("demo");
// 这扇窗是谁：主窗是 main，新开的窗口带 ?win=wN。
// 界面本身完全一样，差别只在「落盘用哪个命名空间」与「起来时要不要连一台」。
const WIN_LABEL = (new URLSearchParams(location.search).get("win") || "main").trim() || "main";
const IS_SUB_WIN = WIN_LABEL !== "main";
// 每窗一份命名空间：不在主窗的，键后缀 ::wN。标签栏、格名、分组都按窗分开，
// 一扇窗关掉不会把另一扇窗的栏改掉。
const winKey = (k) => (IS_SUB_WIN ? `${k}::${WIN_LABEL}` : k);
window.__portioWin = WIN_LABEL;

// WebView 自带的右键菜单一律不要：右键只用页面里自绘的菜单（标签、文件行、抽屉、分栏柄），
// 没自绘的地方右击就当没发生。Windows 上 Rust 侧已把 WebView2 默认菜单关掉，
// 这条是其它平台与兜底；捕获阶段只挡默认，自绘菜单在元素上的 contextmenu 监听照常跑。
document.addEventListener("contextmenu", (e) => e.preventDefault(), true);

const S = new Map();   // id → 会话
let cur = null;
const store = new Map();   // user@host:port → 记录

const key = (r) => `${r.user}@${r.host}:${r.port || 22}`;
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const initials = (s) => String(s || "?").trim().slice(0, 1).toUpperCase();
const cssToken = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

/* ---------- 命令历史（1.2.6-Alpha9） ----------
   只记本机；最多 80 条、去重、最近在队头。写入前先看终端当前行是否真的回显了这段输入，
   口令提示这类不回显的内容不会进历史。 */
const HIST_KEY = "portio.hist";
const HIST_MAX = 80;
let histRows = [];
let histIdx = -1;

function readHistory() {
  try {
    const list = JSON.parse(localStorage.getItem(HIST_KEY) || "[]");
    if (!Array.isArray(list)) return [];
    return list.map((x) => String(x || "").trim()).filter(Boolean).slice(0, HIST_MAX);
  } catch (_) { return []; }
}
function writeHistory(list) {
  try { localStorage.setItem(HIST_KEY, JSON.stringify(list.slice(0, HIST_MAX))); } catch (_) {}
}
function pushHistory(cmd) {
  const text = String(cmd || "").replace(/[\r\n]+/g, " ").trim().slice(0, 300);
  if (!text) return;
  const list = readHistory().filter((x) => x !== text);
  list.unshift(text);
  writeHistory(list);
}
function visibleEndsWith(s, cmd) {
  try {
    const b = s.term.buffer.active;
    const line = b.getLine(b.baseY + b.cursorY);
    const text = line ? line.translateToString(true) : "";
    return !!text && text.endsWith(cmd);
  } catch (_) { return false; }
}
function recordTermInput(s, data) {
  const raw = String(data || "");
  if (!raw) return;
  const pasted = raw.includes("\x1b[200~");
  let text = raw.replace(/\x1b\[200~/g, "").replace(/\x1b\[201~/g, "");
  text = text.replace(/\x1b\][^\x07]*(?:\x07|\x1b\\)/g, "")
    .replace(/\x1b\[[0-9;?]*[ -/]*[@-~]/g, "")
    .replace(/\x1bO[@-~]/g, "");
  if (!text) return;
  s.cmdBuf = s.cmdBuf || "";
  // 多行粘贴直接按行记，不依赖回显检查；单行粘贴仍等回车时核一次回显。
  if (pasted && /[\r\n]/.test(text)) {
    const lines = text.split(/\r?\n/);
    for (let i = 0; i < lines.length - 1; i++) pushHistory(lines[i]);
    s.cmdBuf = lines[lines.length - 1] || "";
    return;
  }
  for (const ch of text) {
    if (ch === "\r" || ch === "\n") {
      const cmd = s.cmdBuf.trim();
      s.cmdBuf = "";
      if (cmd && visibleEndsWith(s, cmd)) pushHistory(cmd);
    } else if (ch === "\x7f" || ch === "\b") {
      s.cmdBuf = s.cmdBuf.slice(0, -1);
    } else if (ch === "\x03" || ch === "\x15") {
      s.cmdBuf = "";
    } else if (ch === "\t" || ch >= " ") {
      s.cmdBuf += ch;
    }
  }
}
function openHistory() {
  if (!cur) { toast("请先连接会话，命令历史才有内容"); return; }
  closeFavs();
  histRows = readHistory();
  histIdx = -1;
  $("hist-q").value = "";
  $("history").hidden = false;
  renderHistory("");
  setTimeout(() => $("hist-q").focus(), 0);
}
function closeHistory() {
  $("history").hidden = true;
  histRows = [];
  histIdx = -1;
  cur?.term.focus();
}
function renderHistory(q) {
  const query = String(q || "").trim().toLowerCase();
  histRows = readHistory().filter((x) => !query || x.toLowerCase().includes(query));
  if (histIdx >= histRows.length) histIdx = histRows.length - 1;
  const list = $("hist-list");
  list.textContent = "";
  $("hist-count").textContent = histRows.length ? `${histRows.length} 条` : "没有匹配";
  if (!histRows.length) {
    const li = document.createElement("li");
    li.className = "p-empty";
    li.textContent = query ? "没有匹配的命令" : "暂无记录。在终端中执行一条命令后返回";
    list.append(li);
    return;
  }
  histRows.forEach((cmd, i) => {
    const li = document.createElement("li");
    li.className = "p-item";
    li.dataset.plain = "1";
    li.dataset.idx = String(i);
    li.tabIndex = 0;
    if (i === histIdx) li.classList.add("sel");
    li.innerHTML = `<span class="p-addr">${esc(cmd)}</span>`;
    li.addEventListener("click", () => histPick(cmd, false));
    li.addEventListener("dblclick", () => histPick(cmd, true));
    list.append(li);
  });
}
function histMove(d) {
  if (!histRows.length) return;
  histIdx = (histIdx + d + histRows.length) % histRows.length;
  [...$("hist-list").children].forEach((el, i) => el.classList.toggle("sel", i === histIdx));
  $("hist-list").children[histIdx]?.scrollIntoView({ block: "nearest" });
}
function histPick(cmd, send) {
  const s = cur;
  closeHistory();
  if (!s) return;
  try {
    s.term.paste(cmd);
    if (send && !s.demo) call("ssh_input", { id: s.id, data: "\r" }).catch(() => {});
    else if (send && s.demo) s.term.write("\r\n");
  } catch (_) { toast("该命令无法填入终端"); }
}

/* ---------- 书签 / 最近目录（1.2.6-Alpha9） ----------
   按站点分桶，只存绝对路径；收藏上限 6、最近上限 5，最近在队头。 */
const BM_KEY = "portio.bookmarks";
const BM_MAX = 6;
const RECENT_MAX = 5;

function readBookmarks() {
  try {
    const raw = JSON.parse(localStorage.getItem(BM_KEY) || "{}");
    if (!raw || typeof raw !== "object") return {};
    const out = {};
    for (const [k, v] of Object.entries(raw)) {
      if (!v || typeof v !== "object") continue;
      out[k] = {
        bookmarks: Array.isArray(v.bookmarks) ? v.bookmarks.map(String).filter(Boolean).slice(0, BM_MAX) : [],
        recent: Array.isArray(v.recent) ? v.recent.map(String).filter(Boolean).slice(0, RECENT_MAX) : [],
      };
    }
    return out;
  } catch (_) { return {}; }
}
function writeBookmarks(db) {
  try { localStorage.setItem(BM_KEY, JSON.stringify(db)); } catch (_) {}
}
function bookmarkSite(t = cur?.t) {
  return t && t.host ? `${t.user || ""}@${t.host}:${t.port || 22}` : "";
}
function bmBucket(db, site) {
  if (!db[site]) db[site] = { bookmarks: [], recent: [] };
  return db[site];
}
function normRemotePath(p) {
  let t = String(p || "").trim();
  if (!t || t === ".") return "";
  if (!t.startsWith("/")) t = "/" + t;
  t = t.replace(/\/+/g, "/");
  if (t.length > 1) t = t.replace(/\/+$/, "");
  return t;
}
function addRecentRemote(path) {
  const site = bookmarkSite();
  const p = normRemotePath(path);
  if (!site || !p) return;
  const db = readBookmarks();
  const b = bmBucket(db, site);
  b.recent = [p, ...b.recent.filter((x) => x !== p)].slice(0, RECENT_MAX);
  writeBookmarks(db);
  paintFav();
}
function favPaths() {
  const site = bookmarkSite();
  return site ? (readBookmarks()[site]?.bookmarks || []) : [];
}
function isFav(path) {
  const p = normRemotePath(path);
  return !!p && favPaths().includes(p);
}
function paintFav() {
  const btn = $("d-fav");
  if (!btn) return;
  const on = !!cur && fmode === "remote" && isFav(cur.cwd);
  btn.classList.toggle("on", on);
  btn.title = on ? "已收藏当前目录 · 点击管理" : "书签与最近目录";
}
function toggleFavCurrent() {
  if (!cur || fmode !== "remote") { toast("请先切换到远端文件栏"); return; }
  const p = normRemotePath(cur.cwd);
  if (!p) { toast("当前没有可收藏的远端目录"); return; }
  const site = bookmarkSite();
  const db = readBookmarks();
  const b = bmBucket(db, site);
  if (b.bookmarks.includes(p)) {
    b.bookmarks = b.bookmarks.filter((x) => x !== p);
    toast(`已取消收藏 ${p}`);
  } else {
    if (b.bookmarks.length >= BM_MAX) { toast(`每个站点最多 ${BM_MAX} 个书签，请先删除一个`); return; }
    b.bookmarks = [p, ...b.bookmarks];
    toast(`已收藏 ${p}`);
  }
  writeBookmarks(db);
  paintFav();
  renderFavs();
}
function removeFav(path) {
  const site = bookmarkSite();
  const p = normRemotePath(path);
  const db = readBookmarks();
  const b = bmBucket(db, site);
  b.bookmarks = b.bookmarks.filter((x) => x !== p);
  writeBookmarks(db);
  paintFav();
  renderFavs();
}
function clearRecent() {
  const site = bookmarkSite();
  const db = readBookmarks();
  if (site) bmBucket(db, site).recent = [];
  writeBookmarks(db);
  renderFavs();
}
function favRow(path, kind) {
  const li = document.createElement("li");
  li.className = "p-item";
  li.dataset.plain = "1";
  li.dataset.path = path;
  li.tabIndex = 0;
  const addr = document.createElement("span");
  addr.className = "p-addr";
  addr.textContent = path;
  li.append(addr);
  if (kind === "bookmark") {
    const right = document.createElement("span");
    right.className = "p-right";
    const del = document.createElement("button");
    del.type = "button";
    del.className = "icon-btn";
    del.title = "取消收藏";
    del.innerHTML = `<svg viewBox="0 0 16 16"><path d="M4.2 4.2l7.6 7.6M11.8 4.2l-7.6 7.6"/></svg>`;
    del.addEventListener("click", (e) => { e.stopPropagation(); removeFav(path); });
    right.append(del);
    li.append(right);
  }
  li.addEventListener("click", () => favGo(path));
  li.addEventListener("keydown", (e) => { if (e.key === "Enter") favGo(path); });
  return li;
}
function renderFavs() {
  const list = $("favs-list");
  if (!list) return;
  list.textContent = "";
  const site = bookmarkSite();
  const db = readBookmarks();
  const b = site ? bmBucket(db, site) : { bookmarks: [], recent: [] };
  $("favs-title").textContent = cur ? `书签与最近目录 · ${cur.t.name || cur.t.host}` : "书签与最近目录";
  $("favs-count").textContent = `${b.bookmarks.length}/${BM_MAX} 书签 · ${b.recent.length}/${RECENT_MAX} 最近`;
  const add = document.createElement("li");
  add.className = "p-group";
  add.textContent = "书签";
  list.append(add);
  if (!b.bookmarks.length) {
    const empty = document.createElement("li");
    empty.className = "p-empty";
    empty.textContent = "当前站点尚无书签";
    list.append(empty);
  } else b.bookmarks.forEach((p) => list.append(favRow(p, "bookmark")));
  const rg = document.createElement("li");
  rg.className = "p-group";
  rg.textContent = "最近目录";
  list.append(rg);
  if (!b.recent.length) {
    const empty = document.createElement("li");
    empty.className = "p-empty";
    empty.textContent = "尚未打开远端目录";
    list.append(empty);
  } else b.recent.forEach((p) => list.append(favRow(p, "recent")));
  $("fav-add").textContent = isFav(cur?.cwd) ? "取消收藏当前" : "收藏当前";
}
function openFavs() {
  if (!cur) { toast("请先连接会话"); return; }
  closeHistory();
  renderFavs();
  $("favs").hidden = false;
}
function closeFavs() { $("favs").hidden = true; }

// 会话日志：拿到路径就在资源管理器里定位；没开日志就说清楚在哪儿开
async function openSessionLog() {
  if (!cur) { toast("请先连接会话，再打开其日志"); return; }
  if (cur.demo) { toast("示例会话不写日志"); return; }
  let p = cur.logPath || "";
  if (!p && cur.id) {
    try { p = (await call("session_log_path", { id: cur.id })) || ""; } catch (_) { p = ""; }
    cur.logPath = p;
  }
  if (!p) {
    toast("此会话未启用日志：连接设置 →「记录会话日志」，下次连接开始记录");
    return;
  }
  try { await call("reveal_path", { path: p }); } catch (err) { toast(`打开日志失败：${err}`); }
}
function favGo(path) {
  const p = normRemotePath(path);
  if (!p || !cur) return;
  closeFavs();
  if ($("drawer").hidden) openFiles(p);
  else if (fmode !== "remote") setMode("remote", p);
  else ls(p);
  cur.term.focus();
}

/* ---------- 命令库 / 撰写窗格 / 触发规则（1.2.6-Alpha10，命令库 1.2.7-Alpha5） ----------
   三样都只存本机，谁也不上云：
   · 命令库 portio.cmds.v1 = {groups:[{id,name}], cmds:[{id,group,name,cmd,star}]}，
     分组 ≤ 12、命令 ≤ 120、星标 ≤ 20；命令栏芯片就是星标那几条，点芯片发 cmd + \r；
     旧版 portio.quick 在首次读取时整批迁进来（都打星标），迁完不再写旧键；
   · 命令里的 {{名字}} 是占位符，运行前就地填，填了才发；
   · 撰写窗格草稿按站点存 portio.draft，发送时换行统一成 \r 并补一个尾回车；
   · 触发规则 portio.rules 最多 40 条，只对已连接会话的新输出生效——标色用 xterm decoration
     盖住命中那一行，提示走条内提示，发送默认不补回车且 3 秒冷却；同一规则同一行只触发一次。 */

const QUICK_KEY = "portio.quick";
const LIB_KEY = "portio.cmds.v1";
const QUICK_MAX = 20;
const LIB_GROUP_MAX = 12;
const LIB_CMD_MAX = 120;
const LIB_PARAM_MAX = 6;
const LIB_NAME_MAX = 16;
const LIB_TEXT_MAX = 300;
// 1.2.7-Alpha7：分组可标站点标签（≤24 字，空 = 通用）、占位符可带默认值、填过的值记在本机
const LIB_SITE_MAX = 24;
const LIB_PARAM_NAME_MAX = 24;
const LIB_PARAM_DEF_MAX = 40;
const LIB_VALS_KEY = "portio.cmds.vals.v1";
const LIB_VALS_MAX = 60;
// 1.2.7-Alpha8：「只看本站」是筛选视图，不是删分组——开关状态记本机，默认关（不偷偷藏东西）
const LIB_HERE_KEY = "portio.lib.here.v1";
// 1.2.8-Alpha9：搜索框查的是**全库**（不受「只看本站」影响），命中行带分组与站点徽标
const LIB_SEARCH_MAX = 40;
const DRAFT_KEY = "portio.draft";
const RULES_KEY = "portio.rules";
const RULES_MAX = 40;
const UI_KEY = "portio.ui";
// token-ok: 规则标色四支与 --rule-* 同值；xterm 装饰层要 hex 拼 rgba，取不了变量
const RULE_COLORS = { blue: "#1677ff", green: "#52c41a", orange: "#fa8c16", red: "#ff4d4f" };
const RULE_COOLDOWN = 3000;
// 同一规则的回发冷却：3 秒内只发一次，别让一条刷屏把远端敲爆
const ruleCool = new Map();

/* ---- 界面开关：命令栏 / 撰写窗格是全局状态，跟着机器走 ---- */

function readUi() {
  try {
    const o = JSON.parse(localStorage.getItem(UI_KEY) || "{}");
    return {
      cmdbar: !!(o && o.cmdbar),
      compose: !!(o && o.compose),
      // 关窗口留在托盘：默认退出——没有托盘习惯的人点了叉就该走
      tray: !!(o && o.tray),
      // 事件通知：默认开，但只在窗口不在前面时才发（见 notifEmit）
      events: o && typeof o.events === "boolean" ? o.events : true,
    };
  } catch (_) { return { cmdbar: false, compose: false, tray: false, events: true }; }
}
function saveUi(patch) {
  const next = Object.assign(readUi(), patch);
  try { localStorage.setItem(UI_KEY, JSON.stringify(next)); } catch (_) {}
  return next;
}
function applyPaneUi(s) {
  if (!s) return;
  const ui = readUi();
  if (s.cmdbarEl) { s.cmdbarEl.hidden = !ui.cmdbar; renderCmdbar(s); }
  if (s.composeEl) { s.composeEl.hidden = !ui.compose; paintCompose(s); }
  if (s.view && s.view.offsetParent !== null) requestAnimationFrame(() => { try { s.fit.fit(); } catch (_) {} });
}
/* ---- 事件出应用（1.4.3-Alpha1）：关窗留托盘 + 系统通知 ---- */

// 用户正看着界面时再弹一条系统通知就是打扰：只在窗口不在前面时才发。
function notifFront() {
  try { return document.visibilityState === "visible" && document.hasFocus(); } catch (_) { return false; }
}

// 开关管「要不要发」，force 只用来在 e2e 里绕过「窗口在前台就不发」这条，
// 不绕过开关——否则「关掉通知」这条断言永远是绿的。
async function notifEmit(title, body, tag, force) {
  if (!readUi().events) return null;
  if (!force && notifFront()) return null;
  try { return await call("notify_show", { title, body, tag: tag || "" }); } catch (_) { return null; }
}

// 关窗偏好要落到 Rust 那边才拦得住：窗口事件里没有前端可问。
async function traySync() {
  try { await call("tray_pref_set", { on: !!readUi().tray }); } catch (_) {}
}

// 后台页把两个开关画成当前值：分段控件用 .on，勾选直接用 checked。
function bgPaint() {
  const ui = readUi();
  const tray = $("s-tray");
  if (tray) for (const b of tray.children) {
    const on = b.dataset.v === (ui.tray ? "tray" : "quit");
    b.classList.toggle("on", on);
    b.setAttribute("aria-pressed", on ? "true" : "false");
  }
  if ($("s-events")) $("s-events").checked = ui.events;
}

/* 命令栏入口在顶栏（Alpha11）：它是「一直亮着的一条」的开关，和「文件」同排；
   有会话才出现，按下态用 aria-pressed 表达，颜色由 .bar-cmd[aria-pressed=true] 接管。 */function paintCmdbarBtn() {
  const b = $("btn-cmdbar");
  if (!b) return;
  b.hidden = !cur;
  b.setAttribute("aria-pressed", cur && readUi().cmdbar ? "true" : "false");
}
function toggleCmdbar(force) {
  if (!cur) { toast("请先连接会话，命令栏才有可发送的对象"); return; }
  const on = force === undefined ? !readUi().cmdbar : !!force;
  saveUi({ cmdbar: on });
  for (const s of S.values()) applyPaneUi(s);
  if (on) renderCmdbar(cur);
  paintCmdbarBtn();
}

/* ---- 命令库：分组 + 命令 + 星标 ---- */

function libDefaultGroup() { return { id: "g-default", name: "默认", site: "" }; }
function libFresh() { return { groups: [libDefaultGroup()], cmds: [] }; }
function libUid(prefix) {
  return `${prefix}-${Date.now().toString(36).slice(-4)}${Math.random().toString(36).slice(2, 5)}`;
}
function libName(v) { return String(v || "").replace(/\s+/g, " ").trim().slice(0, LIB_NAME_MAX); }
function libText(v) { return String(v || "").replace(/[\r\n]+/g, " ").trim().slice(0, LIB_TEXT_MAX); }
// 站点标签是自由文本（主机名 / 别名都行），只做空白归一与长度截断；空串就是「通用」
function libSite(v) { return String(v || "").replace(/\s+/g, " ").trim().slice(0, LIB_SITE_MAX); }

// 读进来先过一遍：空分组名不留、悬空命令归第一组、星标超过 20 的按先来后到砍掉。
// 坏 JSON 不整份丢弃：当成空库重来，原字节还在 localStorage 里，用户自己能拷走。
function libSanitize(raw) {
  const out = libFresh();
  out.groups = [];
  const gids = new Set();
  for (const g of (raw && Array.isArray(raw.groups)) ? raw.groups : []) {
    const name = libName(g && g.name);
    if (!name || out.groups.length >= LIB_GROUP_MAX) continue;
    let id = String((g && g.id) || "").trim() || libUid("g");
    if (gids.has(id)) id = libUid("g");
    gids.add(id);
    out.groups.push({ id, name, site: libSite(g && g.site) });
  }
  if (!out.groups.length) out.groups.push(libDefaultGroup());
  const fallback = out.groups[0].id;
  out.cmds = [];
  const cids = new Set();
  let stars = 0;
  for (const c of (raw && Array.isArray(raw.cmds)) ? raw.cmds : []) {
    const text = libText(c && c.cmd);
    if (!text || out.cmds.length >= LIB_CMD_MAX) continue;
    let id = String((c && c.id) || "").trim() || libUid("c");
    if (cids.has(id)) id = libUid("c");
    cids.add(id);
    const group = gids.has(c && c.group) ? c.group : fallback;
    const star = !!(c && c.star) && stars < QUICK_MAX;
    if (star) stars++;
    out.cmds.push({ id, group, name: libName(c && c.name), cmd: text, star });
  }
  return out;
}

function readLib() {
  let raw = null;
  try { raw = JSON.parse(localStorage.getItem(LIB_KEY) || "null"); } catch (_) { raw = null; }
  if (raw && typeof raw === "object") return libSanitize(raw);
  const legacy = libMigrateQuick();
  if (legacy.cmds.length) { writeLib(legacy); return legacy; }
  return libFresh();
}
function writeLib(lib) {
  try { localStorage.setItem(LIB_KEY, JSON.stringify(lib)); } catch (_) {}
}
// 旧版只有「命令栏 20 条芯片」，没有分组：整批搬进默认组、全部保留星标，行为看起来不变
function libMigrateQuick() {
  const out = libFresh();
  let arr = [];
  try { arr = JSON.parse(localStorage.getItem(QUICK_KEY) || "[]"); } catch (_) { arr = []; }
  if (!Array.isArray(arr)) return out;
  for (const x of arr.slice(0, QUICK_MAX)) {
    const text = libText(x && x.cmd);
    if (!text) continue;
    out.cmds.push({ id: libUid("c"), group: out.groups[0].id, name: libName(x && x.name), cmd: text, star: true });
  }
  return out;
}

// 命令栏芯片 = 星标那几条。返回结构保持旧的 {name, cmd, auto}，renderCmdbar / sendQuick 不用改。
function readQuick() {
  return readLib()
    .cmds.filter((c) => c.star)
    .slice(0, QUICK_MAX)
    .map((c) => ({ name: c.name, cmd: c.cmd, auto: !c.name, id: c.id }));
}
function defaultChipName(cmd) {
  const head = String(cmd || "").trim().split(/\s+/)[0] || "命令";
  return head.slice(0, LIB_NAME_MAX);
}
function quickAdd(name, cmd) {
  const text = libText(cmd);
  if (!text) return { ok: false, why: "命令不能为空" };
  const lib = readLib();
  const hit = lib.cmds.find((c) => c.cmd === text);
  if (hit) {
    // 同一条命令只留一份：重加只补星标与分组，不重复占位
    hit.star = true;
    if (name) hit.name = libName(name);
    if (libGroupSel && lib.groups.some((g) => g.id === libGroupSel)) hit.group = libGroupSel;
    writeLib(lib); paintQuick();
    return { ok: true, row: hit, why: "该命令已在库中，已补充星标" };
  }
  if (lib.cmds.filter((c) => c.star).length >= QUICK_MAX) {
    return { ok: false, why: `命令栏最多 ${QUICK_MAX} 条，请先取消一条星标` };
  }
  if (lib.cmds.length >= LIB_CMD_MAX) {
    return { ok: false, why: `命令库最多 ${LIB_CMD_MAX} 条，请先删除一条` };
  }
  const group = libGroupSel && lib.groups.some((g) => g.id === libGroupSel) ? libGroupSel : lib.groups[0].id;
  const row = { id: libUid("c"), group, name: libName(name), cmd: text, star: true };
  lib.cmds.unshift(row);
  writeLib(lib); paintQuick();
  return { ok: true, row };
}
function quickRemove(cmd) {
  const lib = readLib();
  const key = String(cmd || "");
  lib.cmds = lib.cmds.filter((c) => c.cmd !== key && c.id !== key);
  writeLib(lib); paintQuick();
}
// 「清空命令栏」只摘星标，不删库里的命令——库里一条一条写进去的东西，一下点没了没人受得了
function quickClear() {
  const lib = readLib();
  let n = 0;
  for (const c of lib.cmds) if (c.star) { c.star = false; n++; }
  writeLib(lib); paintQuick();
  return n;
}
function paintQuick() {
  for (const s of S.values()) renderCmdbar(s);
  renderLib();
}
function renderCmdbar(s) {
  const box = s && s.cmdbarScroll;
  if (!box) return;
  const list = readQuick();
  box.textContent = "";
  if (!list.length) {
    const tip = document.createElement("span");
    tip.className = "cmdbar-empty";
    tip.textContent = "暂无快捷命令：点击右侧「+」添加";
    box.append(tip);
    return;
  }
  list.forEach((item) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "chip";
    chip.dataset.cmd = item.cmd;
    chip.title = `${item.cmd}（点击发送并回车）`;
    if (item.auto) {
      // 没起名字的芯片直接印命令本身，别再重复一遍首词
      const code = document.createElement("span");
      code.className = "chip-cmd";
      code.textContent = item.cmd;
      chip.append(code);
    } else {
      const name = document.createElement("span");
      name.className = "chip-name";
      name.textContent = item.name;
      chip.append(name);
      if (item.name !== item.cmd) {
        const code = document.createElement("span");
        code.className = "chip-cmd";
        code.textContent = item.cmd;
        chip.append(code);
      }
    }
    chip.addEventListener("click", () => sendQuick(item));
    box.append(chip);
  });
}
function sendQuick(item) {
  const s = cur;
  if (!s || !item || !item.cmd) return false;
  // 带占位符的不许直接发：{{x}} 原样敲给远端就是一条错命令
  if (cmdParams(item.cmd).length) return openRun(item.cmd, item.name || "命令栏");
  const data = item.cmd + "\r";
  if (s.demo) s.term.write(`${item.cmd}\r\n`);
  else if (s.id) call("ssh_input", { id: s.id, data }).catch(() => toast("该命令发送失败"));
  else { toast("当前会话尚未连接"); return false; }
  pushHistory(item.cmd);
  s.term.focus();
  return true;
}
/* ---- 命令库面板：左边分组、右边这一组的命令 ---- */

let libGroupSel = "";
let libQuery = "";

/* 「只看本站」：开了只列「通用 + 当前这台」的分组，别的机器那些收起来。
   收起来的分组数要写在分组头，看得见「藏了几个」才不会以为命令丢了。 */
function libHereOnlyRead() {
  try { return localStorage.getItem(LIB_HERE_KEY) === "1"; } catch (_) { return false; }
}
let libHereOnly = libHereOnlyRead();
function libSetHereOnly(on) {
  libHereOnly = Boolean(on);
  try { localStorage.setItem(LIB_HERE_KEY, libHereOnly ? "1" : "0"); } catch (_) {}
  renderLib();
  return libHereOnly;
}
function libVisibleGroups(lib) {
  if (!libHereOnly) return lib.groups;
  return lib.groups.filter((g) => !g.site || siteIsHere(g.site));
}

function libRowsOf(lib, gid) { return lib.cmds.filter((c) => c.group === gid); }

/* 搜索：查的是**全库**，不看「只看本站」那层筛子。名字、命令、分组名、站点四个字段里含子串就算命中，
   命中行带分组名与站点徽标——不然一堆同名的「重启服务」分不清是哪台的。
   1.2.10-Alpha6：认 `site:站点` 这个前缀词（中英文冒号都收，别名写法按别名解析），过滤完再按文字搜；
   上限 40 条：命令库本身最多 120 条，超出时把总数一起报出来，别让人以为库里只有 40 条。 */
/* 1.2.10-Alpha8：`site:` 可以给多个（`site:a site:b`，也能 `site:a,b`），站点之间是「或」；
   `group:分组` / `分组:分组` 按分组名收窄（子串、不区分大小写），和站点是「与」。 */
function libQueryParse(raw) {
  const sites = [];
  let group = "";
  const words = [];
  const addSite = (v) => {
    for (const s of String(v || "").split(/[,，]/)) {
      const t = s.trim();
      if (t && !sites.some((x) => libSiteSame(x, t))) sites.push(t);
    }
  };
  for (const tok of String(raw || "").trim().split(/\s+/)) {
    if (!tok) continue;
    const sm = /^(?:site|站点)[:：](.+)$/i.exec(tok);
    if (sm) { addSite(sm[1]); continue; }
    const gm = /^(?:group|分组)[:：](.+)$/i.exec(tok);
    if (gm) { if (!group) group = String(gm[1]).trim(); continue; }
    words.push(tok);
  }
  return { sites, group, text: words.join(" ") };
}

function libSiteSame(a, b) {
  const x = aliasResolve(aliasNorm(String(a || "")));
  const y = aliasResolve(aliasNorm(String(b || "")));
  return !!x && x === y;
}

function libSearchMatches(lib) {
  const p = libQueryParse(libQuery);
  const q = p.text.toLowerCase();
  const grp = p.group.toLowerCase();
  // 只打了 site: / group: 也算搜——那是在问「这些范围里都有哪些」
  if (!q && !p.sites.length && !grp) return null;
  const out = [];
  let total = 0;
  for (const c of lib.cmds) {
    const g = lib.groups.find((x) => x.id === c.group) || null;
    // 站点是「或」：命中任意一个写法的分组都收（别名写法算同一台）
    if (p.sites.length && !(g && g.site && p.sites.some((s) => libSiteSame(g.site, s)))) continue;
    if (grp && !((g && g.name.toLowerCase().includes(grp)) || c.group.toLowerCase().includes(grp))) continue;
    const hay = `${c.name} ${c.cmd} ${g ? g.name : ""} ${g ? g.site : ""}`.toLowerCase();
    if (q && !hay.includes(q)) continue;
    total++;
    if (out.length < LIB_SEARCH_MAX) out.push({ c, g });
  }
  return { rows: out, total, sites: p.sites, group: p.group, text: p.text };
}

// 一行命令：正常运行只显示名字与命令；搜索结果多挂「分组 · 站点」小徽标
function libCmdRow(c, group) {
  const li = document.createElement("li");
  li.className = "p-item lib-cmd";
  li.dataset.id = c.id;
  li.tabIndex = 0;
  li.title = `${c.cmd}（点击填写参数并选择会话）`;
  const name = document.createElement("span");
  name.className = "p-name";
  name.textContent = c.name;
  // 没起名字的行只印命令本身；名字再印一遍命令，读起来像两条
  if (!c.name) name.hidden = true;
  const text = document.createElement("span");
  text.className = "lib-cmd-text";
  text.textContent = c.cmd;
  let where = null;
  if (group) {
    where = document.createElement("span");
    where.className = "lib-where";
    where.textContent = group.site ? `${group.name} · ${group.site}` : `${group.name} · 通用`;
    where.title = group.site ? `这条属于「${group.name}」，为 ${group.site} 备的` : `这条属于通用分组「${group.name}」`;
  }
  const right = document.createElement("span");
  right.className = "p-right";
  const star = document.createElement("button");
  star.type = "button";
  star.className = "lib-star" + (c.star ? " on" : "");
  star.title = c.star ? "从命令栏摘掉" : "放进命令栏";
  star.innerHTML = `<svg viewBox="0 0 16 16"><path d="M8 2.6l1.6 3.3 3.6.5-2.6 2.5.6 3.6L8 11.3l-3.2 1.7.6-3.6L2.8 6.4l3.6-.5z"/></svg>`;
  star.addEventListener("click", (e) => { e.stopPropagation(); libStar(c.id); });
  const run = document.createElement("button");
  run.type = "button";
  run.className = "icon-btn";
  run.title = "运行";
  run.innerHTML = `<svg viewBox="0 0 16 16"><path d="M5.4 3.4l7 4.6-7 4.6z"/></svg>`;
  run.addEventListener("click", (e) => { e.stopPropagation(); openRun(c.cmd, c.name || c.cmd); });
  const del = document.createElement("button");
  del.type = "button";
  del.className = "icon-btn";
  del.title = "删掉这条";
  del.innerHTML = `<svg viewBox="0 0 16 16"><path d="M4.5 4.5l7 7M11.5 4.5l-7 7"/></svg>`;
  del.addEventListener("click", (e) => { e.stopPropagation(); libDelete(c.id); });
  right.append(star, run, del);
  // 顺序：名字 → 命令 → 来源徽标 → 按钮；徽标落在命令尾巴上，不抢名字那一格
  li.append(name, text);
  if (where) li.append(where);
  li.append(right);
  li.addEventListener("click", () => openRun(c.cmd, c.name || c.cmd));
  return li;
}

function renderLib() {
  const lib = readLib();
  const shown = libVisibleGroups(lib);
  // 收起筛选时选中的那组被藏了：改选第一组可见的，别让右边停在一条看不见的组上
  if (!shown.some((g) => g.id === libGroupSel)) libGroupSel = shown.length ? shown[0].id : "";
  const bent = $("lib-here-only");
  if (bent) {
    bent.classList.toggle("on", libHereOnly);
    bent.setAttribute("aria-pressed", libHereOnly ? "true" : "false");
  }
  if ($("lib-hidden")) {
    const hidden = lib.groups.length - shown.length;
    // 176px 的分组列放不下一句话：只写「藏 N」，完整说明放 title，别把分组名挤没了
    $("lib-hidden").textContent = libHereOnly && hidden ? `藏 ${hidden}` : "";
    $("lib-hidden").title = libHereOnly && hidden ? `已藏起 ${hidden} 个非本站分组（通用分组仍在）` : "";
  }
  const stars = lib.cmds.filter((c) => c.star).length;
  if ($("quick-count")) {
    $("quick-count").textContent = `${stars}/${QUICK_MAX} 芯片 · ${lib.cmds.length}/${LIB_CMD_MAX} 条`;
  }
  const gl = $("lib-groups");
  if (gl) {
    gl.textContent = "";
    for (const g of shown) {
      const li = document.createElement("li");
      // 标了站点、又不是当前这台的分组灰着显示：不是藏起来，是让人一眼看出「这是别人那台的」
      const here = g.site ? siteIsHere(g.site) : false;
      li.className = "p-item lib-group" + (g.id === libGroupSel ? " on" : "") + (g.site && !here ? " offsite" : "");
      li.dataset.id = g.id;
      li.dataset.site = g.site || "";
      li.tabIndex = 0;
      li.title = g.site
        ? (here ? `为 ${g.site} 准备的分组（当前会话即此站点）` : `为 ${g.site} 准备的分组（当前会话非此站点，灰显）`)
        : "通用分组：哪台机器都能用";
      const name = document.createElement("span");
      name.className = "p-name";
      name.textContent = g.name;
      const n = document.createElement("span");
      n.className = "lib-n";
      n.textContent = String(libRowsOf(lib, g.id).length);
      li.append(name);
      if (g.site) {
        const badge = document.createElement("span");
        badge.className = "lib-site" + (here ? " here" : "");
        badge.textContent = g.site;
        li.append(badge);
      }
      li.append(n);
      li.addEventListener("click", () => { libGroupSel = g.id; renderLib(); });
      gl.append(li);
    }
  }
  const sel = lib.groups.find((g) => g.id === libGroupSel);
  // 搜索命中：查全库，不受「只看本站」影响；空查询就按分组浏览
  const hits = libSearchMatches(lib);
  if ($("lib-title")) {
    const said = hits ? (hits.text ? `全库搜「${hits.text}」` : "全库浏览") : "";
    const parts = [];
    if (hits && hits.sites.length) {
      parts.push(hits.sites.length === 1 ? `站点 ${hits.sites[0]}` : `站点 ${hits.sites.join("、")}`);
    }
    if (hits && hits.group) parts.push(`分组 ${hits.group}`);
    $("lib-title").textContent = hits
      ? (parts.length ? `${parts.join(" · ")} · ${said}` : said)
      : (sel ? (sel.site ? `${sel.name} · ${sel.site}` : sel.name) : "—");
  }
  if ($("lib-search-clear")) $("lib-search-clear").hidden = !String(libQuery).trim();
  const list = $("lib-list");
  if (!list) return;
  const rows = hits ? hits.rows.map((x) => x.c) : (sel ? libRowsOf(lib, sel.id) : []);
  const cut = hits && hits.total > rows.length;
  list.textContent = "";
  $("lib-n").textContent = hits
    ? (cut ? `${rows.length}/${hits.total} 条 · 已截断` : `${rows.length} 条 · 搜全库`)
    : `${rows.length} 条`;
  $("lib-n").title = cut ? `命中 ${hits.total} 条，只列前 ${rows.length} 条：再加一个词，或加 site:站点 缩小范围` : "";
  if (!rows.length) {
    const empty = document.createElement("li");
    empty.className = "p-empty";
    const narrow = hits && (hits.sites.length || hits.group)
      ? (hits.sites.length > 1
        ? "这几个站点都没有匹配的命令：去掉一个 site: 或少一个 group: 再搜"
        : (hits.group
          ? "这个范围里没有匹配的命令：换个 group: 分组名，或去掉 group: 再搜"
          : "这个站点没有匹配的命令：换成 site:别的站点，或去掉 site: 再搜"))
      : "";
    empty.textContent = hits
      ? (narrow || "全库里没有匹配的命令：名字、命令、分组名、站点都能搜")
      : "该分组尚无命令；可在下方添加，或将其他分组的命令标星后放入命令栏";
    list.append(empty);
    return;
  }
  for (const c of rows) {
    const g = lib.groups.find((x) => x.id === c.group) || null;
    list.append(libCmdRow(c, hits ? g : null));
  }
  if (cut) {
    const more = document.createElement("li");
    more.className = "lib-more";
    more.textContent = `还有 ${hits.total - rows.length} 条没列出来：再加一个词，或加 site:站点 缩小范围`;
    list.append(more);
  }
}

function libAdd(name, cmd) {
  const text = libText(cmd);
  if (!text) return { ok: false, why: "命令不能为空" };
  const lib = readLib();
  if (lib.cmds.some((c) => c.cmd === text)) return { ok: false, why: "该命令已在库中" };
  if (lib.cmds.length >= LIB_CMD_MAX) return { ok: false, why: `命令库最多 ${LIB_CMD_MAX} 条，请先删除一条` };
  const group = libGroupSel && lib.groups.some((g) => g.id === libGroupSel) ? libGroupSel : lib.groups[0].id;
  const row = { id: libUid("c"), group, name: libName(name), cmd: text, star: false };
  lib.cmds.unshift(row);
  writeLib(lib); paintQuick();
  return { ok: true, row };
}
function libDelete(id) {
  const lib = readLib();
  const row = lib.cmds.find((c) => c.id === id);
  if (!row) return { ok: false, why: "该条目已不存在" };
  lib.cmds = lib.cmds.filter((c) => c.id !== id);
  writeLib(lib); paintQuick();
  return { ok: true, cmd: row.cmd };
}
function libStar(id) {
  const lib = readLib();
  const row = lib.cmds.find((c) => c.id === id);
  if (!row) return { ok: false, why: "该条目已不存在" };
  if (!row.star && lib.cmds.filter((c) => c.star).length >= QUICK_MAX) {
    toast(`命令栏最多 ${QUICK_MAX} 条，请先取消一条星标`);
    return { ok: false, why: `命令栏最多 ${QUICK_MAX} 条` };
  }
  row.star = !row.star;
  writeLib(lib); paintQuick();
  return { ok: true, star: row.star };
}
function libGroupAdd(name) {
  const lib = readLib();
  const text = libName(name);
  if (!text) return { ok: false, why: "分组名不能为空" };
  if (lib.groups.some((g) => g.name === text)) return { ok: false, why: "该分组已存在" };
  if (lib.groups.length >= LIB_GROUP_MAX) return { ok: false, why: `最多 ${LIB_GROUP_MAX} 个分组` };
  const g = { id: libUid("g"), name: text };
  lib.groups.push(g);
  writeLib(lib);
  libGroupSel = g.id;
  paintQuick();
  return { ok: true, group: g };
}
// 删分组不删命令：这一组的命令整体挪到另一个分组，谁写的命令都不能被一次点没了
function libGroupDel() {
  const lib = readLib();
  if (lib.groups.length <= 1) return { ok: false, why: "仅剩一个分组，无法删除" };
  const keep = lib.groups.find((g) => g.id !== libGroupSel) || lib.groups[0];
  const n = lib.cmds.filter((c) => c.group === libGroupSel).length;
  lib.cmds.forEach((c) => { if (c.group === libGroupSel) c.group = keep.id; });
  lib.groups = lib.groups.filter((g) => g.id !== libGroupSel);
  writeLib(lib);
  libGroupSel = keep.id;
  paintQuick();
  return { ok: true, moved: n, to: keep.name };
}
// 分组标站点：标的是一台机器的名字（主机名或会话名都行），换到别的机器时这组灰着显示。
// 留空就退回「通用」——通用分组哪台都能用，不该逼人先标一台。
function libGroupSite(site) {
  const lib = readLib();
  const g = lib.groups.find((x) => x.id === libGroupSel) || lib.groups[0];
  if (!g) return { ok: false, why: "当前没有分组" };
  g.site = libSite(site);
  writeLib(lib);
  paintQuick();
  return { ok: true, group: g.name, site: g.site };
}

/* ---- 占位符 {{名字}} / {{名字=默认}}：运行前就地填，填完才发 ---- */

// 一条命令里的占位符：{{名字}} 或 {{名字=默认}}，按出现顺序去重；名字与默认值各截一段。
// 「=」只在名字后第一次出现处切，默认值里再带等号就留在值里，不把名字切错。
function cmdParamSpecs(cmd) {
  const out = [];
  const re = /\{\{([^{}]{1,64}?)\}\}/g;
  const text = String(cmd || "");
  let m;
  while ((m = re.exec(text)) && out.length < LIB_PARAM_MAX) {
    const raw = m[1].trim();
    const eq = raw.indexOf("=");
    const name = (eq >= 0 ? raw.slice(0, eq) : raw).trim().slice(0, LIB_PARAM_NAME_MAX);
    const def = (eq >= 0 ? raw.slice(eq + 1) : "").trim().slice(0, LIB_PARAM_DEF_MAX);
    if (!name || out.some((p) => p.name === name)) continue;
    out.push({ name, def });
  }
  return out;
}
function cmdParams(cmd) { return cmdParamSpecs(cmd).map((p) => p.name); }
function cmdFill(cmd, values) {
  return String(cmd || "").replace(/\{\{([^{}]{1,64}?)\}\}/g, (all, raw) => {
    const eq = raw.indexOf("=");
    const name = (eq >= 0 ? raw.slice(0, eq) : raw).trim();
    return Object.prototype.hasOwnProperty.call(values, name) ? values[name] : all;
  });
}

/* ---- 站点别名（1.2.9-Alpha10）
   同一台机器常有两种写法：IP（10.0.0.5）和主机名（web-01）。分桶按站点记，两种写法就各一桶，
   掩码、「上次填过的值」、「只看本站」全认不出来。这里加一张「写法 → 站点」的表，
   所有比较前先顺着表走到同一个键（只归一比较用的键，不回头改写已经存下来的桶）。
   表存 portio.sitalias.v1，最多 40 条，自己指自己、绕成环的都拒掉。 ---- */
const ALIAS_PREF = "portio.sitalias.v1";
const ALIAS_MAX = 40;
let aliasMap = {};

function aliasNorm(v) {
  return String(v || "").replace(/\s+/g, " ").trim().toLowerCase().slice(0, 60);
}
function aliasRead() {
  let p = {};
  try { p = JSON.parse(localStorage.getItem(ALIAS_PREF) || "{}") || {}; } catch (_) { p = {}; }
  aliasMap = {};
  if (!p || typeof p !== "object" || Array.isArray(p)) return aliasMap;
  let n = 0;
  for (const [a, b] of Object.entries(p)) {
    const ka = aliasNorm(a);
    const kb = aliasNorm(b);
    if (!ka || !kb || ka === kb) continue;
    aliasMap[ka] = kb;
    if (++n >= ALIAS_MAX) break;
  }
  // 老版本可能存着 A→B→C：读进来就拍平成 A→C、B→C，界面上一个站点只出现一组
  let flatChanged = false;
  for (const k of Object.keys(aliasMap)) {
    const root = aliasResolve(k);
    if (root !== aliasMap[k]) { aliasMap[k] = root; flatChanged = true; }
  }
  // 拍平结果写回盘：不然下次打开又要再拍一遍，`saved()` 读到的还是旧链
  if (flatChanged) aliasWrite();
  return aliasMap;
}
function aliasWrite() {
  try { localStorage.setItem(ALIAS_PREF, JSON.stringify(aliasMap)); } catch (_) {}
}
// 顺着别名链走到头（A→B→C），最多 4 跳；成环或断链就停在能走到的那一步。
// 1.2.10-Alpha5 起新表只留一层（见 aliasAdd 的拍平），这个循环只为兜老版本存下来的链。
function aliasResolve(v) {
  const start = aliasNorm(v);
  let at = start;
  for (let i = 0; i < 4; i++) {
    const next = aliasMap[at];
    if (!next || next === at) break;
    at = next;
  }
  return at;
}
function aliasRows() { return Object.keys(aliasMap).map((from) => ({ from, to: aliasMap[from] })); }
// 一拖多：一个站点键能挂多个写法。表还是「写法 → 站点键」，按站点归组只是为了显示。
function aliasGroups() {
  const out = {};
  for (const [from, to] of Object.entries(aliasMap)) {
    if (!out[to]) out[to] = [];
    out[to].push(from);
  }
  for (const to of Object.keys(out)) out[to].sort();
  return out;
}
// 把「指向 oldSite 的写法」整体改指 newSite：a→b、b→c 加完就拍成 a→c、b→c，
// 不留 A→B→C 那种要跳好几次的链，resolve 一眼到底。
function aliasFlatten(oldSite, newSite) {
  for (const k of Object.keys(aliasMap)) {
    if (aliasMap[k] === oldSite) aliasMap[k] = newSite;
  }
}
// 输入框里可以一次写多个（逗号、顿号、分号、空白都算分隔）；每个都归一
function aliasTokens(v) {
  return String(v || "").split(/[\s,，、;；]+/).map(aliasNorm).filter(Boolean).slice(0, ALIAS_MAX);
}
// 加别名时把旧桶并到新键：不然以前按「web-01」存的掩码与上次值，加了别名反而看不见了。
// 掩码两侧各取有的那份、上次值按名字补齐（新键已有的优先，不覆盖人后来改过的）。
function aliasMigrate(from, to) {
  const mb = mkBySite[from];
  if (mb) {
    const tb = mkBySite[to] || { local: "", remote: "" };
    mkBySite[to] = { local: tb.local || mb.local, remote: tb.remote || mb.remote };
    delete mkBySite[from];
    try { localStorage.setItem(MK_PREF, JSON.stringify(mkBySite)); } catch (_) {}
  }
  const vb = valBySite[from];
  if (vb) {
    const tv = Object.assign({}, valBySite[to] || {});
    for (const [n, v] of Object.entries(vb)) if (!tv[n]) tv[n] = v;
    valBySite[to] = tv;
    delete valBySite[from];
    valStoreWrite();
  }
}
function aliasAdd(from, to) {
  const sites = aliasTokens(to);
  if (sites.length !== 1) return { ok: false, why: "站点键只能填写一个" };
  const b = sites[0];
  const tokens = aliasTokens(from);
  if (!tokens.length) return { ok: false, why: "至少填写一种写法" };
  // 满了先让人挑（1.2.11-Alpha1）：Alpha10 只告知「会挤掉最早加的那条」，挤谁仍由代码决定
  return aliasPutOrPick(tokens, b);
}
// 还放得下就直接写；放不下就开候选面板，等人挑一条退场再写。数的是「这次会新增几条写法」：
// 已存在的写法只是改指，不占新位置。
function aliasPutOrPick(tokens, b) {
  const root = aliasResolve(b);
  const room = ALIAS_MAX - Object.keys(aliasMap).length;
  const fresh = tokens.filter((a) => !Object.prototype.hasOwnProperty.call(aliasMap, a) && a !== root).length;
  if (fresh > room) {
    aliasPickOpen(tokens, b);
    return { ok: false, pending: true, why: `别名表已满 ${ALIAS_MAX} 条，请选择一条移除` };
  }
  return aliasPut(tokens, b);
}
function aliasPut(tokens, b) {
  const added = [];
  const skipped = [];
  const existed = tokens.some((t) => Object.prototype.hasOwnProperty.call(aliasMap, t));
  let ring = "";
  for (const a of tokens) {
    const root = aliasResolve(b);
    if (a === root) {
      // 写法就是站点自己：要么纯重复，要么是「站点 → 它自己的写法」这种环
      if (a === b) skipped.push(a);
      else { skipped.push(a); ring = ring || `「${b}」已经指回「${a}」，加成环了`; }
      continue;
    }
    // a 自己要是某个站点的键（已有写法指向它），这些写法一起跟到新根，不留两层
    aliasFlatten(a, root);
    aliasMigrate(a, root);
    aliasMap[a] = root;
    added.push(a);
  }
  const keys = Object.keys(aliasMap);
  for (const old of keys.slice(0, Math.max(0, keys.length - ALIAS_MAX))) {
    if (!added.includes(old)) delete aliasMap[old];
  }
  const count = Object.keys(aliasMap).length;
  if (!added.length) {
    const why = ring || (tokens.length === 1 ? "两种写法一样，不用加" : "这些写法都指回站点自己，没法加");
    return { ok: false, why, added, skipped, count };
  }
  aliasWrite();
  aliasPaint();
  aliasTouch();
  // 别名刚变：活会话的同机提示要按新表重算（刚并过去的会话，提示该消失）
  twinRescan().catch(() => {});
  return { ok: true, existed, added, skipped, count };
}
function aliasDel(from) {
  const a = aliasNorm(from);
  if (!Object.prototype.hasOwnProperty.call(aliasMap, a)) return false;
  delete aliasMap[a];
  aliasWrite();
  aliasPaint();
  aliasTouch();
  // 别名刚删：本来并在一起的两种写法又分开了，提示该回来——不用重连
  twinRescan().catch(() => {});
  return true;
}
// 别名改了，按站点算的那些「当前生效值」要立刻重算：掩码面板与列表别继续用旧键
function aliasTouch() {
  if (typeof mkReload === "function") mkReload();
  if ($("mask-sum") && typeof mkSum === "function") mkSum();
}
/* 顶层计数（1.2.10-Alpha10）：Alpha5 起别名表能一个站点挂多种写法，但满 40 条时挤掉谁看不见。
   这里在列表上方常驻「几个站点、几条写法」，满了改成提醒色并说明会挤掉最早加的那条。 */
function aliasCountPaint() {
  const box = $("alias-count");
  if (!box) return;
  const n = Object.keys(aliasMap).length;
  const sites = Object.keys(aliasGroups()).length;
  const full = n >= ALIAS_MAX;
  box.textContent = full
    ? `已记 ${sites} 个站点、${n} 条写法：已达 ${ALIAS_MAX} 条上限，新增写法前需先选择移除项`
    : `已记 ${sites} 个站点、${n} 条写法 / 上限 ${ALIAS_MAX} 条`;
  box.classList.toggle("full", full);
}
/* 别名表满了挑谁退场（1.2.11-Alpha1）：跟同机忽略同一套——按加入先后列出，第一条标「最早」，
   点谁谁退场、新写法随即记上；点「先不记」条数与存储一字不动。不再由代码静默挤掉最早那条。 */
let aliasPick = null;
function aliasOrder() { return Object.keys(aliasMap).map((from) => ({ from, to: aliasMap[from] })); }
function aliasPickOpen(tokens, b) {
  if (!tokens || !tokens.length) return false;
  if (Object.keys(aliasMap).length < ALIAS_MAX) return false;
  aliasPick = { tokens, to: b };
  const why = $("aliaspick-why");
  if (why) {
    why.textContent = `要记录「${tokens.join("、")}」到「${b}」，但写法已达 ${ALIAS_MAX} 条上限。请选择下方任意一条移除，本次写法随即写入；选择「暂不记录」则保持不变。`;
  }
  const box = $("aliaspick-list");
  if (box) {
    box.textContent = "";
    aliasOrder().forEach((r, i) => {
      const row = document.createElement("button");
      row.type = "button";
      row.className = "twin-off-chip twin-pick-row";
      row.title = `让「${r.from} → ${r.to}」退场，把新写法记上`;
      const k = document.createElement("span");
      k.className = "twin-off-k";
      k.textContent = `${r.from} → ${r.to}`;
      row.append(k);
      if (!i) {
        const old = document.createElement("span");
        old.className = "twin-off-old";
        old.textContent = "最早";
        row.append(old);
      }
      row.addEventListener("click", () => aliasPickChoose(r.from));
      box.append(row);
    });
  }
  const wrap = $("aliaspick");
  if (wrap) wrap.hidden = false;
  return true;
}
function aliasPickClose() {
  aliasPick = null;
  const wrap = $("aliaspick");
  if (wrap) wrap.hidden = true;
}
function aliasPickChoose(from) {
  if (!aliasPick) return false;
  const p = aliasPick;
  aliasPick = null;
  const wrap = $("aliaspick");
  if (wrap) wrap.hidden = true;
  if (!Object.prototype.hasOwnProperty.call(aliasMap, from)) return false;
  delete aliasMap[from];
  aliasWrite();
  aliasPaint();
  aliasTouch();
  // 一次挑不够（比如一次想记两条、空位只有一个）就再开一次面板，接着挑下一条
  const r = aliasPutOrPick(p.tokens, p.to);
  if (r && r.ok) toast(`已移除「${from}」，已记录「${r.added.join("、")}」`);
  else if (!r || !r.pending) toast((r && r.why) || "没记上");
  return !!(r && r.ok);
}
function aliasPaint() {
  const box = $("alias-list");
  if (!box) return;
  box.textContent = "";
  const groups = aliasGroups();
  const sites = Object.keys(groups).sort();
  if (!sites.length) {
    const p = document.createElement("p");
    p.className = "small muted alias-empty";
    p.textContent = "尚无别名：同一台主机的多种写法将分别记录。";
    box.append(p);
    aliasCountPaint();
    return;
  }
  // 满 40 条时把最早加的那条标出来（1.2.11-Alpha1）：键的插入顺序就是加入先后
  const full = Object.keys(aliasMap).length >= ALIAS_MAX;
  const oldest = Object.keys(aliasMap)[0];
  for (const site of sites) {
    const group = document.createElement("div");
    group.className = "alias-group";
    group.dataset.site = site;
    const head = document.createElement("span");
    head.className = "alias-site";
    // 站点键单占一格（140 定宽），长键只在自己那格里省略，不把芯片挤到第二行
    const keyEl = document.createElement("span");
    keyEl.className = "alias-key";
    keyEl.textContent = site;
    keyEl.title = site;
    head.append(keyEl);
    // 每个站点几个写法（顶层计数的下钻）：多写法的站点一眼看出几条
    const num = document.createElement("span");
    num.className = "alias-n";
    num.textContent = `· ${groups[site].length} 条`;
    head.append(num);
    group.append(head);
    // 芯片单独一列：网格两列（站点键 / 写法），芯片自己换行
    const chipBox = document.createElement("span");
    chipBox.className = "alias-chips";
    group.append(chipBox);
    for (const from of groups[site]) {
      const chip = document.createElement("span");
      chip.className = "alias-chip";
      chip.dataset.from = from;
      chip.dataset.to = site;
      const pair = document.createElement("span");
      pair.className = "alias-pair";
      pair.textContent = from;
      pair.title = `${from} → ${site}`;
      const del = document.createElement("button");
      del.type = "button";
      del.className = "icon-btn alias-del";
      del.title = `删掉别名 ${from}`;
      del.setAttribute("aria-label", `删掉别名 ${from}`);
      del.textContent = "×";
      del.addEventListener("click", () => { aliasDel(from); });
      chip.append(pair, del);
      if (full && from === oldest) {
        const old = document.createElement("span");
        old.className = "twin-off-old";
        old.textContent = "最早";
        chip.append(old);
      }
      chipBox.append(chip);
    }
    box.append(group);
  }
  aliasCountPaint();
}
aliasRead();

/* ---- 填过的值：按站点分桶（1.2.8-Alpha9）
   老版本按占位符名字平铺记一份，于是生产的 {{svc}} 与家里的 {{svc}} 互相覆盖。
   现在存 {"<站点>": {名字: 值}, "": {名字: 值}}：站点键与掩码同一套（主机名优先、其次会话名、小写归一），
   没连会话时落在 "" 通用桶。读的时候本站有就用本站，没有回落通用（只回落显示，不替人写进本站桶）；
   老平铺格式读到就整份搬进通用桶。 ---- */
const VAL_GENERIC = "";
const VAL_SITE_MAX = 60;
let valBySite = {};

function valSiteKey() { return sessionSiteKey(cur) || VAL_GENERIC; }
function valStoreWrite() {
  try { localStorage.setItem(LIB_VALS_KEY, JSON.stringify(valBySite)); } catch (_) {}
}
function valClean(bucket) {
  const out = {};
  for (const [n, v] of Object.entries(bucket || {})) {
    if (!n || typeof v !== "string" || !v) continue;
    out[n] = v.slice(0, 200);
  }
  return out;
}
function valRead() {
  let p = {};
  try { p = JSON.parse(localStorage.getItem(LIB_VALS_KEY) || "{}") || {}; } catch (_) { p = {}; }
  if (!p || typeof p !== "object" || Array.isArray(p)) p = {};
  const entries = Object.entries(p);
  // 老平铺：每个值都是字符串。空对象按「还没有值」处理，不写成空桶
  if (entries.length && entries.every(([, v]) => typeof v === "string")) {
    valBySite = { [VAL_GENERIC]: valClean(p) };
    valStoreWrite();
    return;
  }
  valBySite = {};
  for (const [k, v] of entries) {
    if (!v || typeof v !== "object" || Array.isArray(v)) continue;
    const bucket = valClean(v);
    if (Object.keys(bucket).length) valBySite[String(k).toLowerCase()] = bucket;
  }
  return;
}
// 当前站点生效值：本站桶里有就用它，没有回落通用；都没有就是空（预填再退到命令里写的默认值）
function valPick(name) {
  const key = String(name || "");
  const here = valSiteKey();
  const own = valBySite[here];
  if (own && Object.prototype.hasOwnProperty.call(own, key)) {
    return { value: own[key], scope: here ? "site" : "generic", key: here };
  }
  const gen = valBySite[VAL_GENERIC];
  if (gen && Object.prototype.hasOwnProperty.call(gen, key)) {
    return { value: gen[key], scope: "generic", key: here };
  }
  return { value: "", scope: "none", key: here };
}
function lastVal(name) { return valPick(name).value; }
// values 写进哪些站点桶：多台一次下发时，真正发到的每一台都记一份（1.2.10-Alpha11）。
// sites 不传就是「当前站点」——单台发送、测试口写值、老调用点都走这条，口径不变。
function saveVals(values, sites) {
  const keys = Array.isArray(sites) && sites.length
    ? [...new Set(sites.map((k) => String(k || "").trim().toLowerCase() || VAL_GENERIC))]
    : [valSiteKey()];
  for (const key of keys) {
    const bucket = Object.assign({}, valBySite[key] || {});
    for (const [k, v] of Object.entries(values || {})) {
      if (!k || !v) continue;
      // 先删再插到末尾：同一个名字再发一次就算「最近用过」，淘汰时先掉最久没用的
      delete bucket[k];
      bucket[k] = String(v).slice(0, 200);
    }
    const names = Object.keys(bucket);
    for (const old of names.slice(0, Math.max(0, names.length - LIB_VALS_MAX))) delete bucket[old];
    if (Object.keys(bucket).length) valBySite[key] = bucket;
    else delete valBySite[key];
  }
  const all = Object.keys(valBySite);
  for (const old of all.slice(0, Math.max(0, all.length - VAL_SITE_MAX))) {
    if (old !== VAL_GENERIC) delete valBySite[old];
  }
  valStoreWrite();
  if (keys.length === 1) return valBySite[keys[0]] || {};
  return Object.fromEntries(keys.map((k) => [k, valBySite[k] || {}]));
}
valRead();

/* ---- 当前会话的「本站」：主机名或会话名，命中任一个就算本站 ---- */
function curSiteNames() {
  const t = cur && cur.t;
  if (!t) return [];
  return [t.host, t.name].filter(Boolean).map((x) => String(x).trim().toLowerCase());
}
function siteIsHere(site) {
  const s = String(site || "").trim().toLowerCase();
  if (!s) return false;
  return curSiteNames().includes(s);
}
function siteIsHere(site) {
  const s = aliasNorm(site);
  if (!s) return false;
  // 两侧都先过别名表：存的时候写的是「web-01」、现在是「10.0.0.5」，也能认成本站
  const here = aliasResolve(s);
  return curSiteNames().map(aliasResolve).includes(here);
}
// 站点桶的键：主机名优先、其次会话名，小写归一后截 60 字；没会话返回空串（= 通用桶）。
// 掩码与「填过的值」共用这一份口径，免得两处各算一遍又慢慢分叉。
// 1.2.9-Alpha10：过一遍站点别名，IP 与主机名归一成同一个键。
function sessionSiteKey(s) {
  const t = s && s.t;
  const host = String((t && t.host) || "").trim().toLowerCase();
  if (host) return aliasResolve(host).slice(0, 60);
  const name = String((t && t.name) || "").trim().toLowerCase();
  return aliasResolve(name).slice(0, 60);
}

/* ---- 同一台机器的另一种写法：拿主机指纹认，不靠写法猜（1.2.10-Alpha2） ----
   值桶与掩码都按站点键分，而站点键来自 host 文本：同一台机器用主机名连过、又用 IP 连一次，
   就是两个桶，值看着像丢了。别名表能修，但得用户先发现。这里用 known_hosts 里的指纹当证据：
   两颗写法不同的 host 若指纹一样，就是同一台机器，运行面板的行尾标一句「同机 · <另一个键>」，
   点一下就按别名并过去（aliasAdd 自己会并桶）。只提示、不自动改键——自动改会把两个刻意的
   桶悄悄合掉，比提示更糟。 */
let hostRecs = null;
let hostRecsAt = 0;
async function hostRecords(force) {
  if (!force && hostRecs && Date.now() - hostRecsAt < 30_000) return hostRecs;
  try { hostRecs = (await call("hosts_list")) || []; } catch (_) { hostRecs = []; }
  hostRecsAt = Date.now();
  return hostRecs;
}
function hostRecOf(recs, t) {
  const host = String((t && t.host) || "").trim();
  const port = (t && t.port) || 22;
  if (!host) return null;
  return recs.find((r) => r.host === host && (r.port || 22) === port) || null;
}
async function siteTwin(s) {
  const t = s && s.t;
  if (!t || !t.host) return null;
  const recs = await hostRecords();
  const me = hostRecOf(recs, t);
  if (!me || !me.fingerprint) return null;
  const key = sessionSiteKey(s);
  const seen = new Set([key]);
  const out = [];
  for (const r of recs) {
    if (r.fingerprint !== me.fingerprint) continue;
    if (r.host === me.host && (r.port || 22) === (me.port || 22)) continue;
    const k = aliasResolve(String(r.host).trim().toLowerCase()).slice(0, 60);
    if (!k || seen.has(k)) continue;
    if (twinOffHas(key, k)) continue;
    seen.add(k);
    out.push({ key: k, host: r.host });
  }
  if (!out.length) return null;
  // 优先指向「真存过值」的那个键：提示说「值也记在那儿」，那就得真在那儿
  const has = (k) => Object.prototype.hasOwnProperty.call(valBySite, k) ? 1 : 0;
  out.sort((a, b) => has(b.key) - has(a.key));
  return out[0];
}
function twinPaint() {
  if ($("quick") && !$("quick").hidden) { try { renderLib(); } catch (_) {} }
  if ($("cmdrun") && !$("cmdrun").hidden) { try { renderRunTargets(); } catch (_) {} }
}
function twinDrop(s) {
  if (!s) return;
  s.twin = null;
  twinPaint();
}
function twinAdopt(s) {
  if (!s || !s.twin) return false;
  const from = String((s.t && s.t.host) || "").trim().toLowerCase();
  const key = s.twin.key;
  const r = aliasAdd(from, key);
  if (!r || !r.ok) { toast((r && r.why) || "并不过去"); return false; }
  twinDrop(s);
  toast(`已将「${from}」合并到「${key}」，掩码与上次使用的值按此站点识别`);
  return true;
}
/* 同机提示的忽略项（1.2.10-Alpha7）：指纹一样但确实是两台（同镜像、克隆盘、容器里同一个镜像），
   提示每次连都会冒出来，只剩「并桶」一条路可选。这里记一对「两个站点键」，之后这两个键之间的对照
   不再提示；别的键照旧。存 portio.twin.off.v1，最多 40 对，设置 · 站点 里可一键全部恢复。 */
const TWIN_OFF_KEY = "portio.twin.off.v1";
const TWIN_OFF_MAX = 40;
function twinOffKey(a, b) {
  const x = aliasResolve(String(a || "").trim().toLowerCase());
  const y = aliasResolve(String(b || "").trim().toLowerCase());
  if (!x || !y || x === y) return "";
  return x < y ? `${x}\u0000${y}` : `${y}\u0000${x}`;
}
function twinOffRead() {
  try {
    const v = JSON.parse(localStorage.getItem(TWIN_OFF_KEY) || "[]");
    return Array.isArray(v) ? v.filter((x) => typeof x === "string" && x.includes("\u0000")) : [];
  } catch (_) { return []; }
}
function twinOffWrite(list) {
  try { localStorage.setItem(TWIN_OFF_KEY, JSON.stringify(list.slice(-TWIN_OFF_MAX))); } catch (_) {}
  renderTwinOff();
}
function twinOffHas(a, b) {
  const k = twinOffKey(a, b);
  return !!k && twinOffRead().includes(k);
}
function twinOffAdd(a, b) {
  const k = twinOffKey(a, b);
  if (!k) return false;
  const list = twinOffRead().filter((x) => x !== k);
  list.push(k);
  twinOffWrite(list);
  return true;
}
function twinOffClear() { twinOffWrite([]); }
/* 单对撤销（1.2.10-Alpha9）：只去掉这一对，别的忽略项不动；撤销后这两个写法之间回到「同机就提示」。 */
function twinOffRemove(a, b) {
  const k = twinOffKey(a, b);
  if (!k) return false;
  const list = twinOffRead();
  if (!list.includes(k)) return false;
  twinOffWrite(list.filter((x) => x !== k));
  return true;
}
function twinOffList() {
  return twinOffRead().map((k) => { const p = k.split("\u0000"); return { a: p[0], b: p[1] }; });
}
/* 满了让谁来让位（1.2.10-Alpha10）：Alpha7 起是「静默挤掉最早的一对」，用户看不到也不知道挤了谁。
   现在满了先弹一个面板，把 40 对按加入先后列出来（第一条标「最早」），点谁就让谁退场，新的一对随即记上；
   点「先不记」就原样不动——宁可这次不记，也不替人决定丢哪一条。 */
let twinPick = null;
function twinOffPickOpen(s) {
  if (!s || !s.twin) return false;
  const me = sessionSiteKey(s);
  const key = s.twin.key;
  if (!twinOffKey(me, key)) return false;
  twinPick = { s, me, key };
  const why = $("twinpick-why");
  if (why) why.textContent = `要记录「${me}」与「${key}」，但已达 ${TWIN_OFF_MAX} 对上限。请选择下方任意一对移除，本次记录随即写入；选择「暂不记录」则保持不变。`;
  const box = $("twinpick-list");
  if (box) {
    box.textContent = "";
    twinOffList().forEach((r, i) => {
      const row = document.createElement("button");
      row.type = "button";
      row.className = "twin-off-chip twin-pick-row";
      row.title = `让「${r.a}」与「${r.b}」退场，把新的一对记上`;
      const k = document.createElement("span");
      k.className = "twin-off-k";
      k.textContent = `${r.a} ↔ ${r.b}`;
      row.append(k);
      if (!i) {
        const old = document.createElement("span");
        old.className = "twin-off-old";
        old.textContent = "最早";
        row.append(old);
      }
      row.addEventListener("click", () => twinOffPickChoose(r.a, r.b));
      box.append(row);
    });
  }
  const wrap = $("twinpick");
  if (wrap) wrap.hidden = false;
  return true;
}
function twinOffPickClose() {
  twinPick = null;
  const wrap = $("twinpick");
  if (wrap) wrap.hidden = true;
}
function twinOffPickChoose(a, b) {
  if (!twinPick) return false;
  const { s, me, key } = twinPick;
  if (!twinOffRemove(a, b)) { twinOffPickClose(); return false; }
  twinOffAdd(me, key);
  twinOffPickClose();
  twinDrop(s);
  twinRescan().catch(() => {});
  toast(`已恢复「${a}」与「${b}」的提示，并记录「${me}」与「${key}」`);
  return true;
}
function renderTwinOff() {
  const box = $("twin-off-list");
  if (!box) return;
  const rows = twinOffList();
  const full = rows.length >= TWIN_OFF_MAX;
  box.innerHTML = "";
  if (!rows.length) {
    const p = document.createElement("p");
    p.className = "small muted twin-off-empty";
    p.textContent = "没有忽略的同机提示。";
    box.append(p);
  } else {
    rows.forEach((r, i) => {
      const chip = document.createElement("span");
      chip.className = "twin-off-chip";
      chip.title = "这两个写法之间不再提示「同机」";
      const k = document.createElement("span");
      k.className = "twin-off-k";
      k.textContent = `${r.a} ↔ ${r.b}`;
      chip.append(k);
      // 列表顺序就是加入先后（add 会先摘掉再追加），满 40 时把第一条标出来，好知道谁该让位
      if (full && i === 0) {
        const old = document.createElement("span");
        old.className = "twin-off-old";
        old.textContent = "最早";
        chip.append(old);
      }
      const del = document.createElement("button");
      del.type = "button";
      del.className = "alias-del twin-off-del";
      del.textContent = "×";
      del.title = `恢复「${r.a}」与「${r.b}」之间的同机提示`;
      del.setAttribute("aria-label", `恢复「${r.a}」与「${r.b}」之间的同机提示`);
      del.addEventListener("click", (e) => {
        e.stopPropagation();
        if (!twinOffRemove(r.a, r.b)) return;
        twinRescan().catch(() => {});
        toast(`已恢复「${r.a}」与「${r.b}」的提示`);
      });
      chip.append(del);
      box.append(chip);
    });
  }
  // 上限显式化：一直是「已记 n / 40 对」，满了明说会先让人挑（Alpha7 时是静默挤掉最早的一条）
  const cnt = $("twin-off-count");
  if (cnt) {
    cnt.textContent = full
      ? `已记 ${rows.length} / ${TWIN_OFF_MAX} 对：已达上限，新增一对前需先选择移除项`
      : `已记 ${rows.length} / ${TWIN_OFF_MAX} 对`;
    cnt.classList.toggle("full", full);
  }
  const clr = $("twin-off-clear");
  if (clr) clr.disabled = !rows.length;
}
function twinIgnore(s) {
  if (!s || !s.twin) return false;
  const me = sessionSiteKey(s);
  const key = s.twin.key;
  const k = twinOffKey(me, key);
  if (!k) { toast("这两个写法已属于同一站点，无需再忽略"); return false; }
  // 满了先让人挑谁退场（1.2.10-Alpha10）：不再替用户静默挤掉最早的一条
  const list = twinOffRead();
  if (!list.includes(k) && list.length >= TWIN_OFF_MAX) {
    twinOffPickOpen(s);
    return false;
  }
  if (!twinOffAdd(me, key)) { toast("这两个写法已属于同一站点，无需再忽略"); return false; }
  twinDrop(s);
  // 同一对是对称的：别的那台会话身上也挂着这条提示，按新表重算一遍它才会一起退场
  twinRescan().catch(() => {});
  toast(`「${me}」与「${key}」不再提示同机；恢复请前往 设置 · 站点`);
  return true;
}
/* 重扫（1.2.10-Alpha3）：Alpha2 只在连上的那一刻扫一次，之后别名加了/删了、新主机信任了都不会回头，
   已经开着的会话就永远挂着旧结论（或者干脆没有）。这里把这三种「证据刚变过」的时刻统一补一遍：
   丢掉 30 秒缓存、按当前指纹清单重算每个活会话的对照键，有变化才重画。 */
async function twinRescan() {
  hostRecs = null;
  hostRecsAt = 0;
  const recs = await hostRecords(true);
  let changed = false;
  for (const s of S.values()) {
    if (!s || s.state === "closed" || !s.t || !s.t.host) continue;
    const tw = await siteTwin(s);
    const same = (tw ? tw.key : "") === (s.twin ? s.twin.key : "");
    if (!same) { s.twin = tw; changed = true; }
  }
  if (changed) twinPaint();
  return changed;
}


let runCmd = "";
let runLabel = "";
const runMap = new Map();

function openRun(cmd, label) {
  const text = libText(cmd);
  if (!text) return false;
  runCmd = text;
  runLabel = String(label || "");
  $("cmdrun-where").textContent = runLabel;
  $("cmdrun-text").textContent = text;
  const params = cmdParamSpecs(text);
  const box = $("cmdrun-params");
  box.textContent = "";
  box.hidden = !params.length;
  for (const p of params) {
    const labelEl = document.createElement("label");
    labelEl.className = "field";
    const cap = document.createElement("span");
    cap.className = "label";
    const pick = valPick(p.name);
    const last = pick.value;
    cap.textContent = p.name;
    if (last) {
      // 「上次用的值」就写在标签后面：预填的是它，用户一眼看得出值从哪来。
      // 1.2.8-Alpha9：值按站点分桶，本站没填过、用的是通用那条时要写明白
      const hint = document.createElement("span");
      hint.className = "run-last";
      hint.textContent = pick.scope === "generic" && pick.key ? "上次·通用" : "上次用过";
      cap.append(hint);
      labelEl.title = pick.scope === "generic" && pick.key
        ? `此站点尚未填写过，当前预填通用值「${last}」；修改后将单独保存到本站点`
        : `上次填的是「${last}」，改掉就覆盖`;
    } else if (p.def) {
      const hint = document.createElement("span");
      hint.className = "run-last";
      hint.textContent = "默认";
      cap.append(hint);
    }
    const input = document.createElement("input");
    input.type = "text";
    input.dataset.param = p.name;
    // 预填次序：上次真的发出去的值 > 命令里写的默认值 > 空
    input.value = last || p.def || "";
    input.placeholder = p.def ? `默认：${p.def}` : `{{${p.name}}}`;
    input.spellcheck = false;
    labelEl.append(cap, input);
    box.append(labelEl);
  }
  renderRunTargets();
  $("cmdrun").hidden = false;
  // 打开面板就重扫一遍：连接之后又改过别名/信任过新主机的话，提示不该等到重连才出现
  twinRescan().catch(() => {});
  setTimeout(() => {
    const first = box.querySelector("input");
    (first || $("cmdrun-send")).focus();
  }, 0);
  return true;
}
function closeRun() {
  $("cmdrun").hidden = true;
  runCmd = "";
  runLabel = "";
  runMap.clear();
}
// 可发的会话：连着的那些（demo 的假 shell 也算，它本来是给人试界面用的）
function runTargets() {
  const out = [];
  for (const s of S.values()) {
    if (!s || s.state === "closed") continue;
    if (!s.id && !s.demo) continue;
    out.push({
      key: `t${out.length}`,
      s,
      label: (s.t && (s.t.name || `${s.t.user}@${s.t.host}`)) || "未命名会话",
      cur: s === cur,
    });
  }
  return out;
}
function renderRunTargets() {
  const rows = runTargets();
  const list = $("cmdrun-targets");
  runMap.clear();
  list.textContent = "";
  $("cmdrun-count").textContent = `${rows.length} 台`;
  if (!rows.length) {
    const empty = document.createElement("li");
    empty.className = "p-empty";
    empty.textContent = "尚无已连接的会话，请先建立连接";
    list.append(empty);
    return;
  }
  for (const t of rows) {
    runMap.set(t.key, t.s);
    const li = document.createElement("li");
    li.className = "p-item run-target";
    li.dataset.id = t.key;
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = t.cur || rows.length === 1;
    const name = document.createElement("span");
    name.className = "p-name";
    name.textContent = t.label;
    const tag = document.createElement("span");
    tag.className = "run-tag";
    tag.textContent = t.cur ? "当前" : "";
    li.append(cb, name, tag);
    // 指纹说这台的另一种写法已经存过东西：行尾标一句，点一下就并过去（不自动并，免得把刻意的两个桶合掉）
    if (t.s && t.s.twin) {
      const tw = t.s.twin;
      const pin = document.createElement("span");
      pin.className = "run-tag twin";
      pin.dataset.key = tw.key;
      pin.textContent = `同机 · ${tw.key}`;
      pin.title = `此主机的另一种写法为「${tw.host}」，值已记录在该站点。点击可合并为一个站点。`;
      pin.addEventListener("click", (e) => { e.stopPropagation(); twinAdopt(t.s); });
      li.append(pin);
      // 「不对，这是两台」：同镜像/克隆盘指纹一样但真是两台，记一对之后不再提示（设置·站点 可恢复）
      const off = document.createElement("button");
      off.type = "button";
      off.className = "run-tag-off";
      off.dataset.key = tw.key;
      off.textContent = "×";
      off.title = `不是同一台：以后「${sessionSiteKey(t.s)}」与「${tw.key}」之间不再提示`;
      off.addEventListener("click", (e) => { e.stopPropagation(); twinIgnore(t.s); });
      li.append(off);
    }
    li.addEventListener("click", (e) => { if (e.target !== cb) cb.checked = !cb.checked; });
    list.append(li);
  }
}
function sendRun() {
  if (!runCmd) return false;
  const params = cmdParams(runCmd);
  const values = {};
  for (const p of params) {
    const input = $("cmdrun-params").querySelector(`input[data-param="${p}"]`);
    const v = input ? String(input.value) : "";
    if (!v.trim()) {
      toast(`占位符「${p}」尚未填写`);
      if (input) input.focus();
      return false;
    }
    values[p] = v.trim();
  }
  const picked = [...$("cmdrun-targets").querySelectorAll(".run-target")]
    .filter((li) => li.querySelector("input").checked)
    .map((li) => li.dataset.id);
  if (!picked.length) { toast("请至少勾选一个会话"); return false; }
  const data = cmdFill(runCmd, values) + "\r";
  let n = 0;
  // 发到哪台就记哪台：勾了几台，值就写进这几台各自的站点桶（1.2.10-Alpha11）
  const sites = [];
  for (const key of picked) {
    const s = runMap.get(key);
    if (!s) continue;
    if (s.demo) s.term.write(data.replace(/\r/g, "\r\n"));
    else if (s.id) call("ssh_input", { id: s.id, data }).catch(() => toast("有会话发送失败"));
    else continue;
    n++;
    sites.push(sessionSiteKey(s) || VAL_GENERIC);
  }
  if (!n) { toast("没有可发送的会话"); return false; }
  // 只记真正发出去的值：名字 → 最后一次用的值，下次打开这条命令就地预填；
  // 多台下发时每台各记一份，切到哪台打开都预填那一台自己的值
  saveVals(values, sites);
  pushHistory(cmdFill(runCmd, values));
  toast(Object.keys(values).length && n > 1 ? `已发到 ${n} 台会话，值按各自站点记` : `已发到 ${n} 台会话`);
  closeRun();
  if (cur) cur.term.focus();
  return true;
}

function openQuick() {
  closeHistory();
  closeFavs();
  renderLib();
  $("quick").hidden = false;
  setTimeout(() => { try { $("lib-cmd").focus(); } catch (_) {} }, 0);
}
function closeQuick() {
  $("quick").hidden = true;
  // 关面板时把搜索收干净：下次打开是「按分组浏览」，不会一开门就停在上一轮的搜索结果里
  if (libQuery) {
    libQuery = "";
    if ($("lib-search")) $("lib-search").value = "";
    // 连标题、计数、清空钮一起复位；下次打开 openQuick 虽然会重画，但测试口与状态不该各说一套
    renderLib();
  }
  if ($("lib-group-form")) $("lib-group-form").hidden = true;
  if ($("lib-site-form")) $("lib-site-form").hidden = true;
}

/* ---- 撰写窗格：按站点存草稿，发送时统一成回车 ---- */

function siteOf(s) {
  const t = s && s.t;
  return t && t.host ? `${t.user || ""}@${t.host}:${t.port || 22}` : "";
}
function readDrafts() {
  try {
    const o = JSON.parse(localStorage.getItem(DRAFT_KEY) || "{}");
    return o && typeof o === "object" && !Array.isArray(o) ? o : {};
  } catch (_) { return {}; }
}
function draftGet(site) {
  return String(readDrafts()[site] || "").slice(0, 20000);
}
function draftSet(site, text) {
  if (!site) return;
  const db = readDrafts();
  const v = String(text || "").slice(0, 20000);
  if (v) db[site] = v; else delete db[site];
  try { localStorage.setItem(DRAFT_KEY, JSON.stringify(db)); } catch (_) {}
}
function buildPaneChrome(s) {
  const bar = document.createElement("div");
  bar.className = "cmdbar";
  bar.hidden = true;
  bar.innerHTML = `<div class="cmdbar-scroll"></div>`
    + `<button class="icon-btn cmdbar-more" type="button" title="终端：历史 / 撰写 / 规则 / 日志 / 查找" aria-haspopup="menu" aria-expanded="false"><svg viewBox="0 0 16 16"><path d="M3.4 8h.01M8 8h.01M12.6 8h.01" stroke-width="2"/></svg></button>`
    + `<button class="chip-add" type="button" title="编辑命令栏"><svg viewBox="0 0 16 16"><path d="M8 3.4v9.2M3.4 8h9.2"/></svg></button>`;
  s.view.insertBefore(bar, s.holder);
  s.cmdbarEl = bar;
  s.cmdbarScroll = bar.querySelector(".cmdbar-scroll");
  bar.querySelector(".cmdbar-more").addEventListener("click", (e) => {
    e.stopPropagation();
    const btn = bar.querySelector(".cmdbar-more");
    if ($("tml").hidden) openTml(btn); else closeTml();
  });
  bar.querySelector(".chip-add").addEventListener("click", openQuick);

  const box = document.createElement("div");
  box.className = "compose";
  box.hidden = true;
  box.innerHTML = `
    <div class="compose-head">
      <span class="compose-title">撰写</span>
      <span class="compose-who"></span>
      <button class="btn btn-sm btn-text compose-rec" type="button" title="录制终端里敲的字符，直接进草稿">录制</button>
      <button class="icon-btn compose-close" type="button" title="收起（Ctrl+Shift+E）"><svg viewBox="0 0 16 16"><path d="M4.2 4.2l7.6 7.6M11.8 4.2l-7.6 7.6"/></svg></button>
    </div>
    <textarea class="compose-text" spellcheck="false" autocapitalize="off" placeholder="写多行命令：Enter 换行，Ctrl+Enter 发送；发送时统一换成回车并补一个尾回车"></textarea>
    <div class="compose-foot">
      <span class="compose-count"></span>
      <span class="compose-hint">草稿仅保存在本机</span>
      <button class="btn btn-primary btn-sm compose-send" type="button">发送</button>
    </div>`;
  s.view.append(box);
  s.composeEl = box;
  s.composeTa = box.querySelector(".compose-text");
  s.composeWho = box.querySelector(".compose-who");
  s.composeCount = box.querySelector(".compose-count");
  s.recBtn = box.querySelector(".compose-rec");
  box.querySelector(".compose-close").addEventListener("click", () => toggleCompose(false));
  box.querySelector(".compose-send").addEventListener("click", composeSend);
  s.recBtn.addEventListener("click", () => toggleRecord());
  s.composeTa.addEventListener("input", () => {
    const site = siteOf(s);
    draftSet(site, s.composeTa.value);
    paintCompose(s);
  });
  s.composeTa.addEventListener("keydown", (e) => {
    e.stopPropagation();
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); composeSend(); }
    else if (e.key === "Escape") { e.preventDefault(); toggleCompose(false); }
  });
}
function paintCompose(s) {
  if (!s || !s.composeEl) return;
  const t = s.t || {};
  s.composeWho.textContent = t.host ? `${t.user || ""}@${t.host}:${t.port || 22}` : "";
  const text = s.composeTa.value;
  const lines = text ? text.replace(/\r\n?/g, "\n").replace(/\n$/, "").split("\n").length : 0;
  s.composeCount.textContent = text ? `${text.length} 字符 · ${lines} 行` : "空草稿";
  s.recBtn.textContent = s.rec ? "录制中" : "录制";
  s.recBtn.classList.toggle("on", !!s.rec);
}
function toggleCompose(force) {
  if (!cur) { toast("请先连接会话，撰写窗格才有可发送的对象"); return; }
  const on = force === undefined ? !readUi().compose : !!force;
  saveUi({ compose: on });
  for (const s of S.values()) applyPaneUi(s);
  if (on) {
    paintCompose(cur);
    setTimeout(() => { try { cur.composeTa.focus(); } catch (_) {} }, 0);
  } else {
    cur.term.focus();
  }
}
function composePayload(raw) {
  const lines = String(raw || "").replace(/\r\n?/g, "\n").split("\n");
  while (lines.length && !lines[lines.length - 1].trim()) lines.pop();
  return { lines, data: lines.length ? lines.join("\r") + "\r" : "" };
}
function composeSend() {
  const s = cur;
  if (!s) return false;
  const { lines, data } = composePayload(s.composeTa.value);
  if (!data) { toast("撰写窗格当前没有内容"); s.composeTa.focus(); return false; }
  if (s.demo) s.term.write(data.replace(/\r/g, "\r\n"));
  else if (s.id) call("ssh_input", { id: s.id, data }).catch(() => toast("草稿发送失败，请检查连接"));
  else { toast("当前会话尚未连接"); return false; }
  lines.filter((x) => x.trim()).forEach((x) => pushHistory(x));
  s.composeTa.value = "";
  draftSet(siteOf(s), "");
  paintCompose(s);
  s.term.focus();
  // 多行会一次性送下去，回一条行数，好对账
  if (lines.length > 1) toast(`已发送 ${lines.length} 行，换行已转换为回车`);
  return true;
}
function toggleRecord(force) {
  const s = cur;
  if (!s || !s.composeEl) return;
  s.rec = force === undefined ? !s.rec : !!force;
  paintCompose(s);
  if (s.rec) toast("录制已开启：终端输入的字符将按 Enter 断行写入草稿");
}
// 录制只记输入字符：Enter 断行、Backspace 删一格、转义序列整段丢掉，不录远端输出
function recordCompose(s, data) {
  const raw = String(data || "");
  if (!raw) return;
  let text = raw.replace(/\x1b\[200~/g, "").replace(/\x1b\[201~/g, "")
    .replace(/\x1b\][^\x07]*(?:\x07|\x1b\\)/g, "")
    .replace(/\x1b\[[0-9;?]*[ -/]*[@-~]/g, "")
    .replace(/\x1bO[@-~]/g, "");
  if (!text) return;
  let draft = s.composeTa.value;
  for (const ch of text) {
    if (ch === "\r" || ch === "\n") draft += "\n";
    else if (ch === "\x7f" || ch === "\b") draft = draft.slice(0, -1);
    else if (ch === "\x03" || ch === "\x15") draft = "";
    else if (ch === "\t" || ch >= " ") draft += ch;
  }
  if (draft === s.composeTa.value) return;
  s.composeTa.value = draft.slice(0, 20000);
  s.composeTa.scrollTop = s.composeTa.scrollHeight;
  draftSet(siteOf(s), s.composeTa.value);
  paintCompose(s);
}

/* ---- 触发规则：按行匹配新输出 ---- */

let rulesCache = null;
function readRules() {
  if (rulesCache) return rulesCache;
  try {
    const list = JSON.parse(localStorage.getItem(RULES_KEY) || "[]");
    rulesCache = Array.isArray(list) ? list.filter((r) => r && r.match).map((r) => ({
      id: String(r.id || r.match.slice(0, 8)),
      name: String(r.name || "").slice(0, 12),
      match: String(r.match).slice(0, 200),
      kind: r.kind === "regex" ? "regex" : "text",
      action: ["color", "notify", "send"].includes(r.action) ? r.action : "color",
      color: RULE_COLORS[r.color] ? r.color : "blue",
      send: String(r.send || "").slice(0, 200),
      on: r.on !== false,
    })).slice(0, RULES_MAX) : [];
  } catch (_) { rulesCache = []; }
  return rulesCache;
}
function writeRules(list) {
  rulesCache = list.slice(0, RULES_MAX);
  try { localStorage.setItem(RULES_KEY, JSON.stringify(rulesCache)); } catch (_) {}
}
function ruleAdd(spec) {
  const match = String((spec && spec.match) || "").trim();
  if (!match) return { ok: false, why: "匹配内容不能为空" };
  const kind = spec.kind === "regex" ? "regex" : "text";
  if (kind === "regex") {
    try { new RegExp(match); } catch (_) { return { ok: false, why: "该正则无法编译，请换一种写法" }; }
  }
  const list = readRules();
  if (list.length >= RULES_MAX) return { ok: false, why: `最多 ${RULES_MAX} 条规则，请先删除一条` };
  const action = ["color", "notify", "send"].includes(spec.action) ? spec.action : "color";
  const row = {
    id: `r${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`,
    name: String(spec.name || "").trim().slice(0, 12),
    match, kind, action,
    color: RULE_COLORS[spec.color] ? spec.color : "blue",
    send: String(spec.send || "").slice(0, 200),
    on: true,
  };
  if (action === "send" && !row.send) return { ok: false, why: "发送动作需填写回发内容" };
  writeRules([...list, row]);
  renderRules();
  return { ok: true, row };
}
function ruleRemove(id) {
  writeRules(readRules().filter((r) => r.id !== id));
  renderRules();
}
function ruleToggle(id) {
  writeRules(readRules().map((r) => (r.id === id ? Object.assign({}, r, { on: r.on === false }) : r)));
  renderRules();
}
function ruleClear() {
  writeRules([]);
  renderRules();
}
function ruleHit(rule, line) {
  if (rule.kind === "regex") {
    try { return new RegExp(rule.match).test(line); } catch (_) { return false; }
  }
  return !!rule.match && line.includes(rule.match);
}
// 标色只盖命中那一行：marker 跟着缓冲滚动，decoration 在最上层画一层底色，不动文本。
// xterm 只把这层做成空壳 div（背景色要宿主自己刷），所以底色与左侧色条都在 onRender 里写。
function hexA(hex, a) {
  const h = String(hex || "").replace("#", "");
  if (h.length !== 6) return `rgba(22, 119, 255, ${a})`; // token-ok: 色值非法时退回品牌蓝，纯拼装
  const n = parseInt(h, 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`; // token-ok: 同上，hex 拆通道拼装
}
function decorateLine(s, row, color) {
  try {
    const b = s.term.buffer.active;
    // 只覆盖可见行：滚出视口的那一行不再往上贴底色
    if (row < b.viewportY || row >= b.viewportY + s.term.rows) return false;
    const marker = s.term.registerMarker(row - (b.baseY + b.cursorY));
    if (!marker) return false;
    const dec = s.term.registerDecoration({
      marker, width: Math.max(1, s.term.cols), height: 1, layer: "top",
    });
    if (!dec) return false;
    const ink = RULE_COLORS[color] || RULE_COLORS.blue;
    dec.onRender((el) => {
      if (!el) return;
      el.style.background = hexA(ink, 0.22);
      el.style.boxShadow = `inset 2px 0 0 ${ink}`;
    });
    s.decos = s.decos || [];
    s.decos.push(dec);
    while (s.decos.length > 80) {
      const old = s.decos.shift();
      try { old.dispose(); } catch (_) {}
    }
    return true;
  } catch (_) { return false; }
}
// 在缓冲里找这条输出落在哪一行：从最后一行往前找最近的一次「结尾对得上」。
// 不靠写回调拿行号——隐藏窗口里 xterm 的解析会被节流，回调可能迟到好几秒。
function rowOfLine(s, line) {
  try {
    const b = s.term.buffer.active;
    const want = line.trimEnd();
    const from = Math.max(0, b.length - 200);
    for (let i = b.length - 1; i >= from; i--) {
      const row = b.getLine(i);
      if (!row) continue;
      const text = row.translateToString(true);
      if (text.endsWith(want) || text.includes(want)) return i;
    }
  } catch (_) {}
  return -1;
}
// 标色时先等输出真的落到缓冲上：最多重试 12 次、每次 80 ms（约 1 秒）。
function paintLine(s, line, color, tries) {
  const left = tries === undefined ? 12 : tries;
  const row = rowOfLine(s, line);
  if (row >= 0 && decorateLine(s, row, color)) return true;
  if (left > 0) {
    setTimeout(() => paintLine(s, line, color, left - 1), 80);
    return false;
  }
  return false;
}
function fireRule(s, rule, line) {
  if (rule.action === "color") paintLine(s, line, rule.color);
  else if (rule.action === "notify") toast(`规则「${rule.name || rule.match.slice(0, 12)}」命中：${line.trim().slice(0, 40)}`);
  else if (rule.action === "send") {
    if (!rule.send || !s.id) return;
    const now = Date.now();
    if (now - (ruleCool.get(rule.id) || 0) < RULE_COOLDOWN) return;
    ruleCool.set(rule.id, now);
    call("ssh_input", { id: s.id, data: rule.send }).catch(() => {});
  }
}
// 把上一段剩下的半行拼上，只按完整的行匹配：一条输出只扫一遍，同一行不会重复触发。
// 行号不在这里算——Xterm 的解析是异步的，隐藏窗口里还会被节流；标色交给 paintLine
// 到缓冲里找最近那一行，找不到就隔 80 ms 再试。
function triggerChunk(s, text) {
  if (!s || !s.term || !text) return 0;
  if (s.demo || !s.id || s.state === "closed") return 0;
  const rules = readRules().filter((r) => r.on !== false);
  const buf = (s.outBuf || "") + String(text);
  const parts = buf.split("\n");
  const total = parts.length - 1;
  s.outBuf = total >= 0 ? parts[parts.length - 1].slice(-4000) : "";
  if (!rules.length || total <= 0) return 0;
  let fired = 0;
  for (let j = 0; j < total; j++) {
    const line = parts[j].replace(/\r$/, "");
    if (!line) continue;
    for (const r of rules) {
      if (!ruleHit(r, line)) continue;
      fired += 1;
      fireRule(s, r, line);
    }
  }
  return fired;
}
function renderRules() {
  const list = $("rules-list");
  if (!list) return;
  const rows = readRules();
  list.textContent = "";
  if ($("rules-count")) {
    $("rules-count").textContent = `${rows.length}/${RULES_MAX} 条 · ${rows.filter((r) => r.on !== false).length} 条启用`;
  }
  if (!rows.length) {
    const empty = document.createElement("li");
    empty.className = "p-empty";
    empty.textContent = "尚无规则：请在下方填写匹配条件并选择动作";
    list.append(empty);
    return;
  }
  rows.forEach((r) => {
    const li = document.createElement("li");
    li.className = "p-item" + (r.on === false ? " off" : "");
    li.dataset.id = r.id;
    if (r.name) {
      const name = document.createElement("span");
      name.className = "p-name";
      name.textContent = r.name;
      li.append(name);
    }
    const match = document.createElement("span");
    match.className = "p-cmd";
    match.textContent = r.kind === "regex" ? `/${r.match}/` : r.match;
    match.title = match.textContent;
    const tag = document.createElement("span");
    tag.className = "p-tag";
    tag.textContent = r.action === "color" ? `标色 · ${r.color}` : r.action === "notify" ? "提示" : `发送 · ${r.send}`;
    tag.title = tag.textContent;
    const right = document.createElement("span");
    right.className = "p-right";
    const sw = document.createElement("button");
    sw.type = "button";
    sw.className = "btn btn-sm btn-text";
    sw.textContent = r.on === false ? "启用" : "停用";
    sw.addEventListener("click", (e) => { e.stopPropagation(); ruleToggle(r.id); });
    const del = document.createElement("button");
    del.type = "button";
    del.className = "icon-btn";
    del.title = "删掉这条规则";
    del.innerHTML = `<svg viewBox="0 0 16 16"><path d="M4.2 4.2l7.6 7.6M11.8 4.2l-7.6 7.6"/></svg>`;
    del.addEventListener("click", (e) => { e.stopPropagation(); ruleRemove(r.id); });
    right.append(sw, del);
    li.append(match, tag, right);
    list.append(li);
  });
}
function openRules() {
  closeHistory();
  closeFavs();
  closeQuick();
  renderRules();
  $("rules").hidden = false;
  setTimeout(() => $("rule-match").focus(), 0);
}
function closeRules() { $("rules").hidden = true; }


// 读清单只走这一处。后端读不懂时会先另存再回空清单，并把副本名字递回来——
// 那个名字必须让用户看见：不然他只会觉得「这次没会话」，随手存一条就把原记录盖掉了。
async function readStore() {
  try {
    const raw = await call("sessions_read");
    const p = raw ? JSON.parse(raw) : {};
    return { text: p.text || "", salvaged: p.salvaged || null };
  } catch (_) {
    return { text: "", salvaged: null };
  }
}

let toastTimer = 0;
function toast(msg) {
  const el = $("toast");
  if (!el || !msg) return;
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 9000);
}

/* ---------- 门厅 ---------- */

async function loadRecent() {
  let recs = [];
  if (core) {
    const { text, salvaged } = await readStore();
    if (text) { try { recs = JSON.parse(text).records || []; } catch (_) {} }
    if (salvaged) {
      const name = String(salvaged).split(/[\\/]/).pop();
      toast(`会话清单无法解析，已另存为 ${name}，本次从空清单开始`);
    }
  }
  // 只有 ?demo=1 的截图态才铺示例机器；真通道为空就如实说没连过，
  // 否则首启会摆出三台不存在的主机，点下去只能报错。
  if (!recs.length && demo) {
    recs = [
      { host: "10.0.8.12", port: 2222, user: "root", name: "生产 · 广州 A", last_used: Date.now() - 9 * 60000 },
      { host: "web-01.example.com", port: 2222, user: "deploy", name: "Web 01", last_used: Date.now() - 2 * 3600000 },
      { host: "db-02.internal", port: 22, user: "dba", name: "数据库只读", last_used: Date.now() - 30 * 3600000 },
    ];
  }
  recs.sort((a, b) => (b.last_used || 0) - (a.last_used || 0));
  store.clear();
  recs.forEach((r) => store.set(key(r), r));

  const ul = $("recent");
  ul.textContent = "";
  $("recent-count").textContent = recs.length ? `${recs.length} 台` : "";
  // 宽窗并两栏只在真有记录时启用（空态右栏只剩一行说明，撑两栏就是一块空洞）。
  // 类挂在 #gate 上，判据在 hig.css 的 min-width:1100 那块。
  const gateEl = $("gate");
  if (gateEl) gateEl.classList.toggle("has-recent", recs.length > 0);
  if (!recs.length) {
    ul.innerHTML = `<li class="empty">尚未连接过任何主机。点击左上角「+」新建连接。</li>`;
    return;
  }
  for (const r of recs.slice(0, 20)) {
    const li = document.createElement("li");
    const addr = `${r.user}@${r.host}${r.port && r.port !== 22 ? ":" + r.port : ""}`;
    const name = String(r.name || "").trim();
    // 没名字时只印一次地址：以前 name 回落成 addr，同一串字并排出现两遍
    const mid = name
      ? `<span class="r-name">${esc(name)}</span><span class="r-addr">${esc(addr)}</span>`
      : `<span class="r-name only">${esc(addr)}</span>`;
    li.innerHTML = `<span class="avatar">${initials(name || r.user)}</span>
      <span class="r-main">${mid}</span>
      <span class="r-when">${ago(r.last_used)}</span>
      <span class="r-ops">
        <button class="icon-btn" data-op="edit" title="编辑这台"><svg viewBox="0 0 16 16"><path d="M11.2 2.6l2.2 2.2-8 8-3 .8.8-3z"/></svg></button>
        <button class="icon-btn" data-op="del" title="删除这台"><svg viewBox="0 0 16 16"><path d="M3 4.5h10M6.4 4.5V3h3.2v1.5M4.6 4.5l.6 8.4h5.6l.6-8.4"/></svg></button>
      </span>`;
    li.addEventListener("click", async (e) => {
      const op = e.target.closest("[data-op]");
      if (op) {
        e.stopPropagation();
        if (op.dataset.op === "edit") openConn(r);
        else await delRecord(li, r);
        return;
      }
      ask(r);
    });
    ul.append(li);
  }
}

function ago(ms) {
  if (!ms) return "";
  const s = (Date.now() - ms) / 1000;
  if (s < 3600) return `${Math.max(1, Math.round(s / 60))} 分钟前`;
  if (s < 86400) return `${Math.round(s / 3600)} 小时前`;
  return `${Math.round(s / 86400)} 天前`;
}

// 认三种写法：ssh u@h -p N、u@h:N、裸主机
function parse(line) {
  let s = line.trim().replace(/^ssh\s+/i, "");
  if (!s) return null;
  let user = "", host = "", port = 22;
  const pm = s.match(/(?:^|\s)-p\s*(\d+)/);
  if (pm) { port = Number(pm[1]); s = s.replace(pm[0], " ").trim(); }
  if (s.includes("@")) { const i = s.lastIndexOf("@"); user = s.slice(0, i); s = s.slice(i + 1); }
  if (s.includes(":")) { const i = s.lastIndexOf(":"); const p = Number(s.slice(i + 1)); if (p) { port = p; s = s.slice(0, i); } }
  host = s.trim();
  if (!host) return null;
  if (!user) { const hit = [...store.values()].find((r) => r.host === host && (r.port || 22) === port); user = hit?.user || ""; }
  return { host, port, user };
}

/* ---------- 会话 ---------- */

function ensureTerm(s) {
  const css = getComputedStyle(document.documentElement);
  const st = readSettings();
  const view = document.createElement("div");
  view.className = "view active";
  const holder = document.createElement("div");
  holder.className = "term-holder";
  view.append(holder);
  $("views").append(view);
  s.view = view; s.holder = holder;
  // 命令栏在终端上方、撰写抽屉在下方，都是 pane 里让出高度的一条，不浮在终端上
  buildPaneChrome(s);

  const pal = termPalette();
  const term = new Terminal({
    fontFamily: css.getPropertyValue("--mono").trim() || "Consolas, monospace",
    fontSize: Number(st.termFont || 13),
    lineHeight: 1.2,
    cursorBlink: true,
    theme: pal,
    // 触发规则的标色走 decoration，xterm 把它归在 proposed API 里，必须显式开
    allowProposedApi: true,
  });
  // 内衬跟终端同一个底色：浅色界面配深色终端时，6/10 的 padding 会露出一圈窗口白边，
  // 看着像「终端套了个框」。这里把持有点的底色直接压成终端自己的背景色，视觉上终端占满整块。
  holder.style.background = pal.background || "";
  const fit = new FitAddon.FitAddon();
  term.loadAddon(fit);
  term.open(holder);
  s.view = view; s.term = term; s.fit = fit;
  // 分屏里点哪一栏，活动会话就跟着哪一栏；不点也各跑各的
  view.addEventListener("mousedown", () => paneFocus(s));

  term.onData((d) => {
    recordTermInput(s, d);
    if (s.rec) recordCompose(s, d);
    // 同步态下这一串按一次、集里几台一起收；不在集里的标签照旧只发自己
    if (syncIds.has(s.id) && syncLive().length) {
      syncFan(s, d);
      return;
    }
    if (s.id && !s.demo) call("ssh_input", { id: s.id, data: d }).catch(() => {});
  });
  // 终端里的复制/粘贴与查找键位：xterm 默认会把 Ctrl 组合当输入发出去，必须先拦住。
  // Ctrl+C 只有“有选中”时才当复制，没选中照发 ^C，中断命令不能失效。
  term.attachCustomKeyEventHandler((ev) => {
    if (ev.type !== "keydown") return true;
    const mod = ev.ctrlKey || ev.metaKey;
    const k = String(ev.key || "").toLowerCase();
    if (mod && !ev.altKey && (k === "r" || k === "h")) { openHistory(); return false; }
    if (mod && !ev.altKey && k === "f") return false; // 交给全局 Ctrl+F 开查找条
    const act = clipboardAction(
      { ctrl: mod, shift: ev.shiftKey, alt: ev.altKey, key: ev.key },
      term.hasSelection()
    );
    if (act === "copy") { copyTermSelection(s); return false; }
    if (act === "paste") { pasteTerm(s); return false; }
    return true;
  });
  new ResizeObserver(() => {
    // 分屏时两栏都可见，尺寸变化都要跟着重排，不能只看 .active
    if (!s.fit || s.view.offsetParent === null) return;
    try { s.fit.fit(); } catch (_) {}
    if (s.id && !s.demo) call("ssh_resize", { id: s.id, cols: s.term.cols, rows: s.term.rows }).catch(() => {});
  }).observe(view);
  const site = siteOf(s);
  if (site) s.composeTa.value = draftGet(site);
  applyPaneUi(s);
}

// 键盘 → 剪贴板动作的映射。纯函数，供 #clip-test 与 e2e 直接断言，不依赖真实键盘。
// 返回 "copy" / "paste" / null（null = 不拦，按键照常发给远端）
function clipboardAction(mods, hasSelection) {
  if (mods.alt) return null; // Ctrl+Alt+X 留给应用快捷键（全屏 / 折叠面板等）
  const k = String(mods.key || "").toLowerCase();
  if (mods.ctrl && mods.shift && k === "c") return "copy"; // Xshell / PuTTY 的显式复制
  if (mods.ctrl && !mods.shift && k === "insert") return "copy";
  // Ctrl+C：有选中才当复制（Windows Terminal 的习惯）；没选中就照常发 ^C
  if (mods.ctrl && !mods.shift && k === "c") return hasSelection ? "copy" : null;
  if (mods.ctrl && k === "v") return "paste"; // Ctrl+V 与 Ctrl+Shift+V 都是粘贴
  if (mods.shift && !mods.ctrl && k === "insert") return "paste";
  return null;
}

// WebView2 里 navigator.clipboard 偶尔会被权限策略挡掉；保留 execCommand 兜底，
// 复制路径 / 指纹 / 终端选中都走这一条，失败才算真失败。
async function writeClipboardText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch (_) {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.append(ta);
    ta.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch (_) { ok = false; }
    ta.remove();
    return ok;
  }
}

async function copyTermSelection(s) {
  const text = s.term.getSelection();
  if (!text) { toast("未选中内容：请先用鼠标选择一段文本"); return; }
  if (await writeClipboardText(text)) {
    s.term.clearSelection();
    toast(`已复制 ${text.length} 字符`);
  } else {
    toast("复制失败：剪贴板不可用");
  }
}

async function pasteTerm(s) {
  if (!navigator.clipboard?.readText) { toast("剪贴板读取失败，请检查系统剪贴板权限"); return; }
  try {
    const text = await navigator.clipboard.readText();
    if (!text) return;
    // term.paste 会走 xterm 的 bracketed paste，再经 onData 发给远端，不另开一条通道
    s.term.paste(text);
    s.term.focus();
    const lines = text.replace(/[\r\n]+$/, "").split(/\r?\n/).length;
    if (lines > 2) toast(`已粘贴 ${lines} 行：多行将一次性发送，请确认后按回车`);
  } catch (_) {
    toast("剪贴板读取失败，请检查系统剪贴板权限");
  }
}

function newSession(id, t, demoMode, stripReuse) {
  const s = { id, t, demo: !!demoMode, home: "", cwd: "", rows: [], sel: new Set(), anchor: -1, xfer: null, cmdBuf: "" };
  // 这一台以前改过名就沿用它：重连不该把「生产 DB」变回 user@host
  s.label = tabNameOf(t);
  // 从「上次开着」那条连回来的，占回它原来的位子（连完不在栏尾重排一次）；
  // 演示会话不落盘——它不是一个真站点，下次开窗不该冒出来
  s.stripId = demoMode ? "" : (stripReuse && stripHas(stripReuse) ? stripReuse : stripPush(t));
  // 名字三层：这一格自己的名字（同一台开两格时用）→ 这台机器默认的名字 → 连接配置里的名字
  if (s.stripId) s.label = tabIdNameOf(s.stripId) || s.label;
  S.set(id, s);
  ensureTerm(s);
  // 「连上」到「终端建出来」之间吐出来的字（登录横幅、提示符、motd）后端替我们留着，
  // 这里认领一次、按原顺序补写。不认领的话它就一直攒到断开——用户看到的就是缺了开头。
  if (id && !demoMode) {
    call("ssh_attach", { id })
      .then((list) => { for (const p of (list || [])) shellEvent(p); })
      .catch(() => {});
  }
  setActive(s);
  return s;
}

function setActive(s) {
  // 分屏时点第三台会话的标签：替换当前聚焦那一栏的对面，而不是让第三台藏在后面
  if (splitLive() && s.id !== split.a && s.id !== split.b) {
    if (cur && cur.id === split.a) split.b = s.id;
    else if (cur && cur.id === split.b) split.a = s.id;
    else split.b = s.id;
    paintSplit();
  }
  cur = s;
  // 「当前那台」也落盘：重开窗口时先摆回去的是柱上这一台
  if (s.stripId) stripActive(s.stripId);
  // 换会话 = 换站点：掩码要按新站点重算（本站有就按本站，没设过回落通用），列表随后按它重列
  try { mkReload(); } catch (_) {}
  // 库面板开着时也要重画：站点徽标、「只看本站」的可见集合都跟着会话走
  if ($("quick") && !$("quick").hidden) { try { renderLib(); } catch (_) {} }
  for (const v of S.values()) v.view.classList.toggle("active", v === s);
  renderBar();
  paintFav();
  paintCompose(s);
  // 文件域跟随会话：换会话即换目录，不把上一台的列表留在面板上
  if (!$("drawer").hidden && $("drawer").dataset.sid !== String(s.id)) {
    if (s.cwd || s.home) openFiles(); else closeFiles();
  }
  // 查找条跟着活动会话走：换栏后不能拿上一栏的命中集去选新终端
  if (!$("find").hidden && findSid !== s.id) {
    findSid = s.id;
    findHits = []; findAt = -1;
    const q = $("find-q").value;
    if (q) searchFind(q, 1); else $("find-count").textContent = "";
  }
  requestAnimationFrame(() => { try { s.fit.fit(); } catch (_) {} s.term.focus(); });
}

/* ---- 标签名与工作区标签组（1.4.4-Alpha1）----
   会话是临时的：关掉标签，用户起过的名字不该跟着没。所以名字和归属都按
   ckey(t)（user@host:port）记在本机，同一台再连回来时自动套上。 */
const TABNAME_KEY = winKey("portio.tabnames.v1");
// 名字的两层：tabnames 记「这台机器默认叫什么」（关掉重连沿用），tabidnames 记「这一格单独叫什么」
// （同一台开两格才用得上；格号来自 strip 条目 id，删格即删名）
const TABIDNAME_KEY = winKey("portio.tabidnames.v1");
const TABGROUP_KEY = winKey("portio.tabgroups.v1");

let tabNameCache = null;
function tabNameAll() {
  if (tabNameCache) return tabNameCache;
  let o = null;
  try { o = JSON.parse(localStorage.getItem(TABNAME_KEY) || "{}"); } catch (_) { o = null; }
  tabNameCache = o && typeof o === "object" && !Array.isArray(o) ? o : {};
  return tabNameCache;
}
function tabNameWrite(map) {
  tabNameCache = map;
  try { localStorage.setItem(TABNAME_KEY, JSON.stringify(map)); } catch (_) {}
}
function tabNameOf(t) { return (t && tabNameAll()[ckey(t)]) || ""; }

let tabIdNameCache = null;
function tabIdNameAll() {
  if (tabIdNameCache) return tabIdNameCache;
  let o = null;
  try { o = JSON.parse(localStorage.getItem(TABIDNAME_KEY) || "{}"); } catch (_) { o = null; }
  tabIdNameCache = o && typeof o === "object" && !Array.isArray(o) ? o : {};
  return tabIdNameCache;
}
function tabIdNameWrite(map) {
  // 只留还摆在栏上的格：格被删 / 被上限挤掉，名字跟着一起走，别在盘上攒孤名
  const live = new Set(stripAll().list.map((e) => e.id));
  const out = {};
  for (const k of Object.keys(map)) if (live.has(k) && map[k]) out[k] = map[k];
  tabIdNameCache = out;
  try { localStorage.setItem(TABIDNAME_KEY, JSON.stringify(out)); } catch (_) {}
}
function tabIdNameOf(id) { return (id && tabIdNameAll()[id]) || ""; }
// 这一台在栏上摆了几格：一格时要顺带写机器默认名（关掉重连还叫这个）
function stripCountOf(t) {
  const k = ckey(t);
  return stripAll().list.filter((e) => e.key === k).length;
}

// 显示名三层：本次改的名字 → 连接配置里的名字 → user@host
function tabLabelOf(s) { return s.label || s.t.name || `${s.t.user}@${s.t.host}`; }

let tabGroupCache = null;
function tabGroupAll() {
  if (tabGroupCache) return tabGroupCache;
  let o = null;
  try { o = JSON.parse(localStorage.getItem(TABGROUP_KEY) || "null"); } catch (_) { o = null; }
  const d = { order: [], collapsed: {}, members: {} };
  if (o && typeof o === "object" && !Array.isArray(o)) {
    if (Array.isArray(o.order)) d.order = o.order.filter((x) => typeof x === "string" && x.trim()).slice(0, 20);
    if (o.collapsed && typeof o.collapsed === "object" && !Array.isArray(o.collapsed)) d.collapsed = o.collapsed;
    if (o.members && typeof o.members === "object" && !Array.isArray(o.members)) d.members = o.members;
  }
  tabGroupCache = d;
  return d;
}
function tabGroupWrite(d) {
  tabGroupCache = d;
  try { localStorage.setItem(TABGROUP_KEY, JSON.stringify(d)); } catch (_) {}
  barSig = "";
  renderBar();
}

function tabGroupOf(s) {
  if (!s || !s.t) return "";
  const d = tabGroupAll();
  const g = d.members[ckey(s.t)];
  return g && d.order.includes(g) ? g : "";
}
function tabMembers(g) { return stripAll().list.filter((e) => tabGroupOfKey(e.key) === g); }
// 标签栏上只出「这一轮还有活口」的组：组里最后一台关掉，芯片随之消失，不占位；
// 成员按站点记着，那台再连回来，芯片自己回来——不用重新分一次组。
function tabGroupNames() {
  const d = tabGroupAll();
  // 「还在栏上」= 连着的 + 上次开着还没连的：芯片的台数得与栏上看到的一致
  const keys = new Set(stripAll().list.map((e) => e.key));
  return d.order.filter((g) => Object.keys(d.members).some((k) => d.members[k] === g && keys.has(k)));
}
// 组里一个标签都不剩就撤掉：空壳组只会在标签栏上白占一格
function tabGroupPrune(d) {
  const used = Object.values(d.members);
  for (const g of [...d.order]) {
    if (used.includes(g)) continue;
    d.order = d.order.filter((x) => x !== g);
    delete d.collapsed[g];
  }
  return d;
}
function tabGroupSweep() {
  const d = tabGroupAll();
  const before = d.order.length + Object.keys(d.collapsed).length;
  tabGroupPrune(d);
  if (d.order.length + Object.keys(d.collapsed).length !== before) tabGroupWrite(d);
}
function tabGroupAssignKey(key, raw) {
  const name = String(raw || "").replace(/\s+/g, " ").trim().slice(0, 12);
  const d = tabGroupAll();
  if (!name) delete d.members[key];
  else {
    d.members[key] = name;
    if (!d.order.includes(name)) d.order.push(name);
  }
  tabGroupPrune(d);
  tabGroupWrite(d);
}
function tabGroupAssign(s, raw) { return tabGroupAssignKey(ckey(s.t), raw); }
function tabGroupOfKey(key) {
  const d = tabGroupAll();
  const g = d.members[key];
  return g && d.order.includes(g) ? g : "";
}

/* ---- 标签栏落盘：窗口关了，栏上那几台还在（1.4.5-Alpha1）----
   落盘的只是「栏上摆着哪几台」：站点、名字、顺序、当前那台。口令一个字都不存，
   也不自动连——重开窗口时它们以「上次开着」的样子回来，点一下才握手。 */
const STRIP_KEY = winKey("portio.strip.v1");
const STRIP_MAX = 24;
let stripCache = null;
function stripAll() {
  if (stripCache) return stripCache;
  let o = null;
  try { o = JSON.parse(localStorage.getItem(STRIP_KEY) || "null"); } catch (_) { o = null; }
  const d = { seq: 0, list: [], active: "" };
  if (o && typeof o === "object" && !Array.isArray(o)) {
    if (Array.isArray(o.list)) {
      d.list = o.list.filter((e) => e && typeof e.id === "string" && e.id
        && e.cfg && typeof e.cfg.host === "string" && e.cfg.host);
    }
    if (typeof o.seq === "number" && o.seq > 0) d.seq = o.seq;
    if (typeof o.active === "string") d.active = o.active;
  }
  // 编号只增不减：删掉的那条不能被下一条复用，否则「上次那台」会串味
  for (const e of d.list) {
    const n = parseInt(String(e.id).replace(/^t/, ""), 10);
    if (Number.isFinite(n) && n > d.seq) d.seq = n;
  }
  stripCache = d;
  return d;
}
function stripWrite(d) {
  stripCache = d;
  try { localStorage.setItem(STRIP_KEY, JSON.stringify(d)); } catch (_) {}
  // 格被删 / 被上限挤掉，按格记的名字一起清（tabIdNameWrite 只留还在栏上的格）
  if (tabIdNameCache && Object.keys(tabIdNameCache).length) tabIdNameWrite(tabIdNameCache);
  barSig = "";
}
function stripPush(t) {
  const d = stripAll();
  d.seq += 1;
  const id = `t${d.seq}`;
  d.list.push({
    id,
    key: ckey(t),
    cfg: { name: t.name || "", user: t.user || "", host: t.host, port: t.port || 22 },
  });
  if (d.list.length > STRIP_MAX) d.list = d.list.slice(d.list.length - STRIP_MAX);
  stripWrite(d);
  return id;
}
function stripHas(id) { return stripAll().list.some((e) => e.id === id); }
function stripDrop(id) {
  const d = stripAll();
  const n = d.list.length;
  d.list = d.list.filter((e) => e.id !== id);
  if (d.list.length !== n) {
    if (d.active === id) d.active = "";
    stripWrite(d);
    tabIdNameWrite(tabIdNameAll());
  }
}
function stripActive(id) {
  const d = stripAll();
  if (d.active === id) return;
  d.active = id;
  stripWrite(d);
}
// 栏上这几台里，哪些还连着：按 stripId 对上活会话，对不上的就是「上次开着」
function stripLiveMap() {
  const m = new Map();
  for (const s of S.values()) if (s.stripId) m.set(s.stripId, s);
  return m;
}
function stripPend() {
  const live = stripLiveMap();
  return stripAll().list.filter((e) => !live.has(e.id));
}
function stripLabel(e) {
  return tabIdNameOf(e.id) || tabNameOf(e.cfg) || `${e.cfg.user || ""}@${e.cfg.host}`;
}
/* ---------- 同步键入：同一串按键同时下发到几台 ---------- */
// 只记会话号、不落盘：同步是一次排障动作，重开窗口不该自己回到同步态
const syncIds = new Set();
const syncLive = () => [...syncIds].filter((id) => S.has(id) && !S.get(id).demo);
function syncHas(s) { return !!s && syncIds.has(s.id); }
function syncToggle(s) {
  if (!s) return;
  if (syncIds.has(s.id)) syncIds.delete(s.id); else syncIds.add(s.id);
  renderBar();
  syncPaint();
}
function syncClear() { syncIds.clear(); renderBar(); syncPaint(); }
function syncPaint() {
  const n = syncLive().length;
  const b = $("btn-sync");
  if (b) {
    b.hidden = n === 0;
    b.textContent = `同步 ${n} 台`;
    b.setAttribute("aria-pressed", n ? "true" : "false");
    b.title = n
      ? `同步键入：${syncLive().map((id) => tabLabelOf(S.get(id))).join("、")}（点击退出；Ctrl+Shift+B 把当前这台加入或退出）`
      : "同步键入";
  }
  for (const s of S.values()) {
    const el = document.querySelector(`#tabs .tab[data-sid="${s.id}"]`);
    if (el) el.classList.toggle("sync", syncIds.has(s.id));
  }
}
// 按下时不只发自己那台：集里所有还连着的会话各收一份（自己那台在集里时也只算一次）
function syncFan(s, d) {
  const ids = syncLive();
  if (!ids.includes(s.id)) ids.unshift(s.id);
  for (const id of ids) call("ssh_input", { id, data: d }).catch(() => {});
}

/* ---------- 标签拖拽排序：拖到两格之间换位，拖到组芯片上入组 ---------- */
let dragTabId = "";
function tabDragClear() {
  dragTabId = "";
  for (const el of document.querySelectorAll("#tabs .drop-l, #tabs .drop-r, #tabs .drop-in")) {
    el.classList.remove("drop-l", "drop-r", "drop-in");
  }
}
// 落点只改盘上的顺序，界面照旧由 renderBar 从盘重建：拖完重开窗口还是这个顺序
function tabReorder(fromId, toId, after) {
  if (!fromId || !toId || fromId === toId) return false;
  const d = stripAll();
  const list = d.list.slice();
  const i = list.findIndex((e) => e.id === fromId);
  if (i < 0) return false;
  const [it] = list.splice(i, 1);
  const j = list.findIndex((e) => e.id === toId);
  if (j < 0) return false;
  list.splice(after ? j + 1 : j, 0, it);
  d.list = list;
  stripWrite(d);
  renderBar();
  return true;
}

function tabGroupToggle(g) {  const d = tabGroupAll();
  if (!d.order.includes(g)) return;
  d.collapsed[g] = !d.collapsed[g];
  tabGroupWrite(d);
}
function tabGroupDrop(g) {
  const d = tabGroupAll();
  for (const k of Object.keys(d.members)) if (d.members[k] === g) delete d.members[k];
  d.order = d.order.filter((x) => x !== g);
  delete d.collapsed[g];
  tabGroupWrite(d);
}

// 改名写盘不写界面：调用方负责重建（Esc 取消也要把输入框换回名字）
// 改的是「这一格」：同一台开两格时，各叫各的，谁也不带着谁改。
// 只有这台在栏上就一格时，才顺带写机器默认名——那样关掉再连回来还叫这个（1.4.4 的老承诺）。
function tabRename(s, raw) {
  const v = String(raw || "").replace(/\s+/g, " ").trim().slice(0, 24);
  const key = ckey(s.t);
  const solo = !s.stripId || stripCountOf(s.t) <= 1;
  if (s.stripId) {
    const ids = { ...tabIdNameAll() };
    if (v) ids[s.stripId] = v; else delete ids[s.stripId];
    tabIdNameWrite(ids);
  }
  if (solo || !s.stripId) {
    const map = { ...tabNameAll() };
    if (v) map[key] = v; else delete map[key];
    tabNameWrite(map);
    // 只剩一格（或演示会话）时，同机的活会话一起改：此时它们本就该同名
    for (const x of S.values()) if (x.t && ckey(x.t) === key) x.label = v;
    if (s.stripId === "" && !v) s.label = "";
  }
  s.label = v;
}

let tabEditSid = 0;
function tabEdit(s) {
  const el = document.querySelector(`#tabs .tab[data-sid="${s.id}"]`);
  if (!el || el.querySelector(".tab-edit")) return;
  const name = el.querySelector(".name");
  if (!name) return;
  tabEditSid = s.id;
  const inp = document.createElement("input");
  inp.className = "tab-edit";
  inp.setAttribute("aria-label", "标签名");
  inp.maxLength = 24;
  inp.value = tabLabelOf(s);
  name.replaceWith(inp);
  inp.focus();
  inp.select();
  let done = false;
  const finish = (ok) => {
    if (done) return;
    done = true;
    tabEditSid = 0;
    if (ok) tabRename(s, inp.value);
    barSig = "";
    renderBar();
  };
  inp.addEventListener("click", (e) => e.stopPropagation());
  inp.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); finish(true); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); finish(false); }
  });
  // 点到别处也算确认：改名不该因为手滑丢字，取消有 Esc 这条明路
  inp.addEventListener("blur", () => finish(true));
}

/* 标签栏的菜单和文件那套分开：文件菜单认的是「当前会话 + 行」，标签认的是 sid */
let tabMenuSid = 0;
let tabMenuGroup = "";
let tabMenuPend = "";
function menuFill(box, items) {
  box.textContent = "";
  for (const it of items) {
    if (it.sep) {
      const s = document.createElement("div");
      s.className = "menu-sep";
      box.append(s);
      continue;
    }
    const b = document.createElement("button");
    b.type = "button";
    b.dataset.k = it.k;
    b.innerHTML = `<span>${esc(it.label)}</span>${it.kbd ? `<span class="kbd">${esc(it.kbd)}</span>` : ""}`;
    box.append(b);
  }
}
function menuAt(box, x, y) {
  box.style.left = "0px";
  box.style.top = "0px";
  box.style.right = "auto";
  box.hidden = false;
  const r = box.getBoundingClientRect();
  box.style.left = Math.max(8, Math.min(x, window.innerWidth - r.width - 8)) + "px";
  box.style.top = Math.max(8, Math.min(y, window.innerHeight - r.height - 8)) + "px";
}
function tabMenuOpen(ev, s) {
  tabMenuSid = s.id;
  tabMenuGroup = "";
  const mine = tabGroupOf(s);
  const items = [{ k: "name", label: "重命名", kbd: "双击" }, { sep: true }];
  items.push({ k: "sync", label: syncHas(s) ? "退出同步键入" : "加入同步键入", kbd: "Ctrl Shift B" });
  // 只有真会话才给这一项：示例会话背后没有连接，开新窗也没东西可连
  if (!s.demo) items.push({ k: "newwin", label: "在新窗口打开" });
  items.push({ sep: true });
  for (const g of tabGroupNames()) if (g !== mine) items.push({ k: `to:${g}`, label: `移入「${g}」` });
  items.push({ k: "new", label: "移入新组…" });
  if (mine) items.push({ k: "out", label: `移出「${mine}」` });
  const box = $("tabmenu");
  menuFill(box, items);
  const br = ev.currentTarget.getBoundingClientRect();
  menuAt(box, br.left, br.bottom + 4);
}
function tabGroupMenu(ev, g) {
  tabMenuSid = 0;
  tabMenuGroup = g;
  const d = tabGroupAll();
  const box = $("tabmenu");
  menuFill(box, [
    { k: "toggle", label: d.collapsed[g] ? "展开这个组" : "收起这个组" },
    { k: "syncg", label: "整组加入同步键入" },
    { sep: true },
    { k: "drop", label: `解散「${g}」` },
  ]);
  const br = ev.currentTarget.getBoundingClientRect();
  menuAt(box, br.left, br.bottom + 4);
}
function tabMenuClose() { $("tabmenu").hidden = true; tabMenuSid = 0; tabMenuGroup = ""; tabMenuPend = ""; }

// 「上次开着」那一格的菜单：连回是主句，去掉是出口；分组的动作与活标签同一套
function pendMenuOpen(ev, e) {
  tabMenuSid = 0;
  tabMenuGroup = "";
  tabMenuPend = e.id;
  const mine = tabGroupOfKey(e.key);
  const items = [{ k: "open", label: "连回这台" }, { sep: true }];
  for (const g of tabGroupNames()) if (g !== mine) items.push({ k: `to:${g}`, label: `移入「${g}」` });
  items.push({ k: "new", label: "移入新组…" });
  if (mine) items.push({ k: "out", label: `移出「${mine}」` });
  items.push({ sep: true }, { k: "forget", label: "从标签栏拿掉" });
  const box = $("tabmenu");
  menuFill(box, items);
  const br = ev.currentTarget.getBoundingClientRect();
  menuAt(box, br.left, br.bottom + 4);
}

// 点「上次开着」那一格：能免口令就连，否则问口令。连成功才接管这一格原来的位子。
async function reopenTab(id) {
  const e = stripAll().list.find((x) => x.id === id);
  if (!e) return;
  const t = { user: e.cfg.user || "", host: e.cfg.host, port: e.cfg.port || 22, name: e.cfg.name || "" };
  const known = [...store.values()].find((r) => r.host === t.host && (r.port || 22) === t.port && r.user === t.user);
  const target = {
    ...t,
    jumps: known ? await jumpsOf(known, t) : [],
    name: known?.name || t.name,
    log: known?.log || null,
    useAgent: known?.auth === "agent" || known?.use_agent === true,
    forwardAgent: known?.forwardAgent === true || known?.forward_agent === true,
  };
  if (known?.auth === "agent") { connect(target, "", "", false, null, undefined, id); return; }
  if (known && known.keyfile) { connect(target, "", known.keyfile, false, null, undefined, id); return; }
  if (known && known.remember) {
    try {
      const p = await call("cred_get", { key: ckey(t) });
      if (p) { connect(target, p, "", false, null, undefined, id); return; }
    } catch (_) {}
  }
  // 走口令框也要带这一格的号：填完口令连回来，还是占它原来那一位
  ask({ ...target, keyfile: known?.keyfile || "", stripReuse: id });
}

function stripForget(id) {
  stripDrop(id);
  barSig = "";
  renderBar();
  tabGroupSweep();
}

// 在新窗口打开：新窗另开一条同一台的会话，原标签留着不动。
// 终端缓冲与 SFTP 句柄都长在这扇窗的 webview 里，跨窗搬等于重连一次，所以口径就是「重连到新窗」。
function openInNewWindow(s) {
  if (!s || s.demo) return;
  const cfg = { ...s.t };
  call("window_open", { cfg })
    .then((label) => { if (label) toast(`已在新窗口打开：${tabLabelOf(s)}`); })
    .catch((e) => toast(String(e && e.message ? e.message : e)));
}

function tabMenuRun(k) {
  const g = tabMenuGroup;
  const s = [...S.values()].find((x) => x.id === tabMenuSid);
  const pe = tabMenuPend ? stripAll().list.find((x) => x.id === tabMenuPend) : null;
  tabMenuClose();
  if (g) {
    if (k === "toggle") return tabGroupToggle(g);
    if (k === "drop") return tabGroupDrop(g);
    if (k === "syncg") {
      // 整组入同步：只收还连着的成员，断开的那几格本来也发不出去
      for (const x of S.values()) {
        if (tabGroupOf(x) === g && !x.demo) syncIds.add(x.id);
      }
      renderBar();
      syncPaint();
      return;
    }
    return;
  }
  if (pe) {
    if (k === "open") return reopenTab(pe.id);
    if (k === "forget") return stripForget(pe.id);
    const where = `${stripLabel(pe)} 移入；同一主机重新连接时恢复到该分组`;
    if (k === "new") {
      return askName({
        title: "新建标签组", label: "组名", value: "", where, okText: "建组",
      }, (raw) => {
        const name = String(raw || "").replace(/\s+/g, " ").trim();
        if (!name) return "组名不能是空的";
        if (name.length > 12) return "组名最多 12 个字";
        tabGroupAssignKey(pe.key, name);
        return "";
      });
    }
    if (k.startsWith("to:")) return tabGroupAssignKey(pe.key, k.slice(3));
    if (k === "out") return tabGroupAssignKey(pe.key, "");
    return;
  }
  if (!s) return;
  if (k === "name") return tabEdit(s);
  if (k === "sync") return syncToggle(s);
  if (k === "newwin") return openInNewWindow(s);
  if (k === "new") {
    return askName({
      title: "新建标签组",
      label: "组名",
      value: "",
      where: `${tabLabelOf(s)} 移入；同一主机重新连接时恢复到该分组`,
      okText: "建组",
    }, (raw) => {
      const name = String(raw || "").replace(/\s+/g, " ").trim();
      if (!name) return "组名不能是空的";
      if (name.length > 12) return "组名最多 12 个字";
      tabGroupAssign(s, name);
      return "";
    });
  }
  if (k.startsWith("to:")) return tabGroupAssign(s, k.slice(3));
  if (k === "out") return tabGroupAssign(s, "");
}

// 一格（活标签或「上次开着」）都能拖：拖的是格号，落点交给 tabReorder 改盘上的顺序
function tabDragBind(el, id) {
  if (!id) return; // 没有格号的临时会话不参与排序
  el.draggable = true;
  el.addEventListener("dragstart", (ev) => {
    dragTabId = id;
    el.classList.add("dragging");
    try {
      ev.dataTransfer.setData("text/plain", id);
      ev.dataTransfer.effectAllowed = "move";
    } catch (_) {}
  });
  el.addEventListener("dragend", () => { el.classList.remove("dragging"); tabDragClear(); });
  el.addEventListener("dragover", (ev) => {
    if (!dragTabId || dragTabId === id) return;
    ev.preventDefault();
    const r = el.getBoundingClientRect();
    const after = ev.clientX > r.left + r.width / 2;
    el.classList.toggle("drop-r", after);
    el.classList.toggle("drop-l", !after);
  });
  el.addEventListener("dragleave", () => el.classList.remove("drop-l", "drop-r"));
  el.addEventListener("drop", (ev) => {
    if (!dragTabId || dragTabId === id) return;
    ev.preventDefault();
    ev.stopPropagation();
    const r = el.getBoundingClientRect();
    const after = ev.clientX > r.left + r.width / 2;
    const from = dragTabId;
    tabDragClear();
    tabReorder(from, id, after);
  });
}
// 拖到组芯片上就是「移入这个组」：与右键「移入」同一条落盘路径
function tabDropToGroup(el, g) {
  el.addEventListener("dragover", (ev) => {
    if (!dragTabId) return;
    ev.preventDefault();
    el.classList.add("drop-in");
  });
  el.addEventListener("dragleave", () => el.classList.remove("drop-in"));
  el.addEventListener("drop", (ev) => {
    if (!dragTabId) return;
    ev.preventDefault();
    ev.stopPropagation();
    const from = dragTabId;
    tabDragClear();
    const e2 = stripAll().list.find((x) => x.id === from);
    if (e2 && tabGroupOfKey(e2.key) !== g) tabGroupAssignKey(e2.key, g);
  });
}

function tabEl(s) {
  const el = document.createElement("div");
  const on = s === cur;
  el.className = "tab" + (on ? " active" : "");
  el.dataset.sid = String(s.id);
  el.title = `${s.t.user || ""}@${s.t.host}:${s.t.port || 22}（双击改名）`;
  el.innerHTML = `<i class="dot ${s.state === "closed" ? "off" : "on"}"></i>
        <span class="name">${esc(tabLabelOf(s))}</span>
        ${s.xfer != null ? `<span class="pct">${s.xfer}%</span>` : ""}
        ${s.xfer != null && !s.demo ? `<button class="xfer-x" title="取消这次传输">×</button>` : ""}`;
  el.addEventListener("click", () => setActive(s));
  el.addEventListener("dblclick", (ev) => {
    if (ev.target.closest(".tab-edit, .xfer-x")) return;
    ev.preventDefault();
    tabEdit(s);
  });
  el.addEventListener("contextmenu", (ev) => {
    ev.preventDefault();
    tabMenuOpen(ev, s);
  });
  tabDragBind(el, s.stripId || "");
  const x = el.querySelector(".xfer-x");
  if (x) x.addEventListener("click", (ev) => { ev.stopPropagation(); cancelTransfer(s); });
  return el;
}

// 收起来的组只留一颗芯片：正在看的标签在里面时把名字带出来，否则只剩组名与台数
function groupChip(g, mem, col, live) {
  const el = document.createElement("div");
  const here = !!cur && mem.some((m) => live.get(m.id) === cur);
  el.className = "tabgroup" + (col ? " collapsed" : "") + (here ? " active" : "");
  el.dataset.g = g;
  el.title = col ? `${g}：${mem.length} 台，点击展开` : `${g}：${mem.length} 台，点击收起`;
  const text = col && here ? `${g} · ${tabLabelOf(cur)}` : g;
  // 芯片上带一个开合箭头：收起和展开得看得出区别，否则两颗芯片长得一样
  el.innerHTML = `<span class="gc">${col ? "▸" : "▾"}</span>` +
    `<span class="gname">${esc(text)}</span><span class="gn">${mem.length}</span>`;
  el.addEventListener("click", () => tabGroupToggle(g));
  el.addEventListener("contextmenu", (ev) => {
    ev.preventDefault();
    ev.stopPropagation();
    tabGroupMenu(ev, g);
  });
  tabDropToGroup(el, g);
  return el;
}

// 「上次开着」的一格：虚线、空心点，名字照旧（改过的名字也还在）；
// 点一下才连——栏上留着它是提醒，不是替你先去握手
function pendEl(e) {
  const el = document.createElement("div");
  el.className = "tab pend";
  el.dataset.pend = e.id;
  el.title = `${e.cfg.user || ""}@${e.cfg.host}:${e.cfg.port}（上次已打开，点击重新连接）`;
  // 点是空心的：这一格不是「断了」，是「还没连」——别用 .off（那是红点，会被当成掉线去数）
  el.innerHTML = `<i class="dot pend"></i><span class="name">${esc(stripLabel(e))}</span>`;
  el.addEventListener("click", () => reopenTab(e.id));
  el.addEventListener("contextmenu", (ev) => {
    ev.preventDefault();
    ev.stopPropagation();
    pendMenuOpen(ev, e);
  });
  tabDragBind(el, e.id);
  return el;
}

// 进度是 64 KB 一步刷的，几 MB/s 下每秒要刷上百次。骨架没变就只改文本，
// 整条 tab 重建会让按下和松开落在不同的节点上，取消钮点不动。
let barSig = "";
function renderBar() {
  const tabs = $("tabs");
  const gd = tabGroupAll();
  const list = stripAll().list;
  const live = stripLiveMap();
  const sig = (list.length ? list.map((e) => {
    const s = live.get(e.id);
    return s
      ? `${e.id}:L:${s.t.host}:${s.t.user}:${tabLabelOf(s)}:${s.state || ""}:${s.xfer != null && !s.demo ? 1 : 0}:${s === cur ? 1 : 0}`
      : `${e.id}:P:${e.cfg.host}:${e.cfg.user}:${stripLabel(e)}`;
  }).join("|") : `none:${S.size}`) +
    `#${gd.order.join("\u0001")}#${Object.keys(gd.collapsed).filter((g) => gd.collapsed[g]).join("\u0001")}`;
  if (sig !== barSig) {
    barSig = sig;
    tabs.textContent = "";
    if (!list.length) {
      const el = document.createElement("div");
      el.className = "tab";
      el.innerHTML = `<i class="dot"></i><span class="name">未连接</span>`;
      tabs.append(el);
    } else {
      // 组占它第一个成员原来的位子：归组只是把同组的挪到一起，不把整条栏重排
      const seen = new Set();
      for (const e of list) {
        const g = tabGroupOfKey(e.key);
        if (!g) { tabs.append(live.has(e.id) ? tabEl(live.get(e.id)) : pendEl(e)); continue; }
        if (seen.has(g)) continue;
        seen.add(g);
        const mem = list.filter((x) => tabGroupOfKey(x.key) === g);
        const col = !!gd.collapsed[g];
        tabs.append(groupChip(g, mem, col, live));
        if (!col) {
          for (const m of mem) {
            const ms = live.get(m.id);
            tabs.append(ms ? tabEl(ms) : pendEl(m));
          }
        }
      }
    }
  } else {
    for (const s of S.values()) {
      const el = tabs.querySelector(`.tab[data-sid="${s.id}"]`);
      if (!el) continue;
      const p = el.querySelector(".pct");
      if (p) p.textContent = `${s.xfer}%`;
      const x = el.querySelector(".xfer-x");
      if (x) {
        const t = s.cancelling ? "…" : "×";
        if (x.textContent !== t) x.textContent = t;
        x.title = s.cancelling ? "正在取消，当前文件传完就停" : "取消这次传输";
      }
    }
  }
  $("gate").hidden = S.size > 0;
  $("btn-files").hidden = !cur;
  $("btn-disc").hidden = !cur;
  paintCmdbarBtn();
  const canSplit = S.size > 1;
  $("btn-split").hidden = !canSplit;
  $("btn-split").classList.toggle("on", splitLive());
  $("btn-split").title = splitLive() ? "退出分屏（Ctrl+\\）" : "分屏：两台会话并排（Ctrl+\\）";
  // 标签重建后「在同步里」的描边与顶栏计数要跟着新 DOM 走一遍
  syncPaint();
}

function closeSession(s) {
  if (!s) return;
  // 自己关掉的会话不许被「自动重连」捡回来：先把心思说清，再断
  s.bye = true;
  if (s.id && !s.demo) call("ssh_disconnect", { id: s.id }).catch(() => {});
  hideAlert();
  try { s.term?.dispose(); } catch (_) {}
  s.view?.remove();
  S.delete(s.id);
  // 断开的那台退出同步集，否则计数里留着一个发不出去的号
  if (syncIds.delete(s.id)) syncPaint();
  // 关掉的那一台也从标签栏上拿掉：关了还在，等于没关
  if (s.stripId) stripDrop(s.stripId);
  // 组里最后一台走了，组跟着撤：空壳组留在标签栏上没有任何可做的事
  tabGroupSweep();
  if ($("drawer").dataset.sid === String(s.id)) closeFiles();
  // 关掉的是分屏里的一栏：另一栏还在就退出分屏、独占整块；两栏都没了就回门厅
  if (split.on && (split.a === s.id || split.b === s.id)) splitOff();
  const next = S.values().next().value || null;
  if (next) setActive(next);
  else { cur = null; try { mkReload(); } catch (_) {} renderBar(); $("go").focus(); }
}

/* ---------- 分屏：两台会话同屏 ---------- */
// 每个会话仍旧只有一个 .view；分屏只是让其中两个同时可见、各占一半，
// 所以切标签、断开、关会话、抽屉跟随都走原来那套，只多一层显示状态。
// 键盘只归活动那一栏（点栏内终端即切换），另一栏保持自己的尺寸与回滚。

const split = { on: false, a: null, b: null };

const splitLive = () => !!(split.on && split.a !== split.b && S.has(split.a) && S.has(split.b));

/* 两栏宽度：默认档三选一（均分 / 左宽 6:4 / 右宽 4:6），拖把手改的是「这两台」的宽度。
   1.4.9-Alpha1 起记忆按「这两台」分桶（`splitPairs`）：换一对机器不会把上一对的宽度带过来，
   否则「A 机器配 B 机器要 6:4」会被后面随便一次 3:7 的拖拽覆盖掉。老版本那个全局 `splitRatio`
   只在「这一对还没记过」时兜一次，不再写。
   夹取 25%–75%：再窄终端就只剩几列，xterm 折行会把命令拆得没法看。 */
const SPLIT_MIN = 0.25;
const SPLIT_MAX = 0.75;
const SPLIT_DEFS = { even: 0.5, left: 0.6, right: 0.4 };
const SPLIT_PAIRS_MAX = 40;

/* 分屏桶的键：两格的标签号（`stripId`）排序拼接——分屏记的是「这两格」，不是「这两个站点」。
   同一台机器开两格（两个目录 / 两个用户）也很常见，按站点记会撞成同一个键、整条记忆失效；
   标签号落在 strip 盘上，重开窗口还是那两格，键跟着还在。关掉一格的记忆留在盘上，由 40 条上限淘汰。
   拿到键之后看下面：没有标签号（极少见的临时会话）就退回会话号，至少不会互相串。 */
function splitSlotOf(s) {
  if (!s) return "";
  if (s.stripId) return String(s.stripId);
  const t = s.t || {};
  return "sid" + String(s.id) + ":" + String(t.user || "") + "@" + String(t.host || t.name || "");
}
function splitPairKey() {
  const a = S.get(split.a), b = S.get(split.b);
  if (!a || !b) return "";
  const ka = splitSlotOf(a), kb = splitSlotOf(b);
  if (!ka || !kb || ka === kb) return "";
  return ka < kb ? ka + "|" + kb : kb + "|" + ka;
}
function splitPairs() {
  const p = readSettings().splitPairs;
  return p && typeof p === "object" && !Array.isArray(p) ? p : {};
}
function splitPairRatio(key) {
  if (!key) return null;
  const e = splitPairs()[key];
  const r = e && typeof e === "object" ? Number(e.r) : Number(e);
  if (!Number.isFinite(r)) return null;
  return Math.min(SPLIT_MAX, Math.max(SPLIT_MIN, r));
}
// 落记忆：满 40 对按「最近用过」淘汰（at 是毫秒时间戳，同毫秒也不会乱序崩）。
function splitRemember(key, r) {
  if (!key) return;
  const all = { ...splitPairs() };
  all[key] = { r: Number(r.toFixed(4)), at: Date.now() };
  const keys = Object.keys(all);
  if (keys.length > SPLIT_PAIRS_MAX) {
    keys.sort((x, y) => (Number(all[x] && all[x].at) || 0) - (Number(all[y] && all[y].at) || 0));
    for (const k of keys.slice(0, keys.length - SPLIT_PAIRS_MAX)) delete all[k];
  }
  saveSettings({ splitPairs: all });
}
function splitForget(key) {
  const all = { ...splitPairs() };
  if (!key || !(key in all)) return false;
  delete all[key];
  saveSettings({ splitPairs: all });
  return true;
}

function splitDefaultRatio() {
  return SPLIT_DEFS[readSettings().splitDef] ?? SPLIT_DEFS.even;
}

function splitRatio() {
  const s = readSettings();
  if (s.splitMem === false) return splitDefaultRatio();
  const pair = splitPairRatio(splitPairKey());
  if (pair !== null) return pair;
  const r = Number(s.splitRatio);
  if (!Number.isFinite(r)) return splitDefaultRatio();
  return Math.min(SPLIT_MAX, Math.max(SPLIT_MIN, r));
}

/* 画宽度的唯一出口：`use` 给了就画那个值（拖拽途中的在手比例），没给才回落到偏好。
   拖拽时偏好还没落盘（松手才写），这一句必须认在手值，否则「拖了没反应、松手弹回去」
   ——2026-12-23 整份 e2e 抓到的正是这条断链。 */
function paintRatio(use) {
  const box = $("views");
  // 在手值优先：关掉「记住比例」时拖出来的宽度只活这一次，但窗口一缩、抽屉一开也会重画，
  // 重画时若回偏好就会「拖完又跳回默认」——所以有在手值就按在手值画，开分屏时才从偏好取初值。
  const r = Number.isFinite(use) ? use : (Number.isFinite(split.ratio) ? split.ratio : splitRatio());
  box.style.setProperty("--pane-a", (r * 100).toFixed(2) + "%");
  const g = $("pane-grip");
  if (g) {
    g.hidden = !splitLive();
    g.setAttribute("aria-valuenow", String(Math.round(r * 100)));
  }
}

function splitSetRatio(r, keep) {
  const v = Math.min(SPLIT_MAX, Math.max(SPLIT_MIN, r));
  split.ratio = v;
  // 记住这一对：写进本机偏好（与主题/字号同一份），这一对下次分屏按这个宽度开；
  // 关掉「记住」时只在这一次生效，换分屏就回默认档；同一台机器两格不记（没有桶）。
  if (keep !== false && readSettings().splitMem !== false) splitRemember(splitPairKey(), v);
  paintRatio(v);
  fitVisible();
  return v;
}

function splitOff() {
  split.on = false;
  split.a = null;
  split.b = null;
  paintSplit();
}

function paintSplit() {
  const on = splitLive();
  $("views").classList.toggle("split", on);
  for (const s of S.values()) {
    s.view.classList.toggle("pane-a", on && s.id === split.a);
    s.view.classList.toggle("pane-b", on && s.id === split.b);
  }
  const btn = $("btn-split");
  if (btn) {
    btn.classList.toggle("on", on);
    btn.setAttribute("aria-pressed", on ? "true" : "false");
  }
  paintRatio();
  fitVisible();
}

/* 把手上的四种改法：拖（鼠标）、右键三档 + 忘记这一对、双击 / 回车（回默认档）、
   左右方向键（每次 2%，按住 Shift 每次 5%）。拖拽把 mousemove / mouseup 挂到 window：
   指针移出把手、移出终端区也还在改，松手才算定，不会出现「手一抖出界就断在半路」。 */
function splitBindGrip() {
  const g = $("pane-grip");
  const box = $("views");
  if (!g || !box) return;
  let dragging = false;
  const ratioAt = (clientX) => {
    const r = box.getBoundingClientRect();
    if (!r.width) return 0.5;
    return (clientX - r.left) / r.width;
  };
  const onMove = (e) => {
    // aria 读在手值：偏好要到松手才写，读 splitRatio() 会让读屏一直停在旧数上
    const v = splitSetRatio(ratioAt(e.clientX), false);
    g.setAttribute("aria-valuenow", String(Math.round(v * 100)));
  };
  const onUp = () => {
    if (!dragging) return;
    dragging = false;
    g.classList.remove("drag");
    window.removeEventListener("mousemove", onMove, true);
    window.removeEventListener("mouseup", onUp, true);
    splitSetRatio(Number.isFinite(split.ratio) ? split.ratio : splitRatio(), true);
    try { (split.b && S.get(split.b) || cur)?.term.focus(); } catch (_) {}
  };
  g.addEventListener("mousedown", (e) => {
    if (!splitLive() || e.button !== 0) return;
    dragging = true;
    g.classList.add("drag");
    window.addEventListener("mousemove", onMove, true);
    window.addEventListener("mouseup", onUp, true);
    e.preventDefault();
  });
  const reset = () => { if (splitLive()) splitSetRatio(splitDefaultRatio(), true); };
  g.addEventListener("dblclick", reset);
  g.addEventListener("contextmenu", (e) => { gripMenuOpen(e); });
  g.addEventListener("keydown", (e) => {
    if (!splitLive()) return;
    const step = e.shiftKey ? 0.05 : 0.02;
    if (e.key === "ArrowLeft") { splitSetRatio(splitRatio() - step, true); e.preventDefault(); }
    else if (e.key === "ArrowRight") { splitSetRatio(splitRatio() + step, true); e.preventDefault(); }
    else if (e.key === "Enter" || e.key === "Home") { reset(); e.preventDefault(); }
  });
}

/* 把手右键：三档（均分 / 左宽 / 右宽）与「忘记这两台的宽度」。
   选档 = 这对机器改用默认档：先落 splitDef，再把这一对的记忆删掉——不删的话旧记忆会一直压着，
   用户点了「左宽」却看不出变化，那是最容易误判成「按钮坏了」的一种。 */
let gripMenuKey = "";
function gripMenuOpen(ev) {
  if (!splitLive()) return;
  ev.preventDefault();
  gripMenuKey = splitPairKey();
  const has = splitPairRatio(gripMenuKey) !== null;
  const box = $("gripmenu");
  if (!box) return;
  menuFill(box, [
    { k: "even", label: "均分" },
    { k: "left", label: "左宽" },
    { k: "right", label: "右宽" },
    { sep: true },
    { k: "forget", label: has ? "忘记这两格的宽度" : "这两格还没记过宽度" },
  ]);
  if (!has) {
    const b = box.querySelector('[data-k="forget"]');
    if (b) b.disabled = true;
  }
  menuAt(box, ev.clientX, ev.clientY);
}
function gripMenuClose() { const b = $("gripmenu"); if (b) b.hidden = true; gripMenuKey = ""; }
function gripMenuRun(k) {
  const key = gripMenuKey || splitPairKey();
  gripMenuClose();
  if (!splitLive()) return;
  if (k === "even" || k === "left" || k === "right") {
    saveSettings({ splitDef: k });
    splitForget(key);
    // 不写回记忆：挑档的语义是「这两格改用默认档」，写回等于把记忆又种上，
    // 下次再点「忘记」还得再删一遍
    splitSetRatio(splitDefaultRatio(), false);
    toast(`此两栏已切换为「${k === "even" ? "均分" : k === "left" ? "左宽" : "右宽"}」`);
    return;
  }
  if (k === "forget") {
    const had = splitForget(key);
    splitSetRatio(splitDefaultRatio(), false);
    toast(had ? "忘记这两台的宽度，回到默认档" : "这两台本来就没记过");
  }
}

/* e2e 口（1.4.9-Alpha1）：分屏记忆按对分桶，只靠点界面证明不了「换一对不跟着改」——
   要能拿到这一对的桶键、桶里的数，并把分屏临时换成指定的两台。 */
window.__portioSplit = {
  pair: () => splitPairKey(),
  pairs: () => splitPairs(),
  ratio: () => splitRatio(),
  defs: () => ({ ...SPLIT_DEFS }),
  remember: (key, r) => { splitRemember(key, Number(r)); return splitPairs(); },
  forget: (key) => splitForget(key),
  // 换一对：把两栏指到指定会话（不动其它状态），用来验证「这一对没有桶就回默认档」
  use: (aId, bId) => {
    const a = S.get(aId), b = S.get(bId);
    if (!a || !b) return false;
    split.on = true;
    split.a = a.id;
    split.b = b.id;
    split.ratio = splitRatio();
    paintSplit();
    return true;
  },
  ids: () => [...S.values()].map((s) => s.id),
};

// 两栏各自重排 + 把真实行列告诉后端：分屏后每栏只有半宽，远端 shell 得知道
function fitVisible() {
  for (const s of S.values()) {
    if (!s.fit || !s.view || s.view.offsetParent === null) continue;
    try { s.fit.fit(); } catch (_) { continue; }
    if (s.id && !s.demo) call("ssh_resize", { id: s.id, cols: s.term.cols, rows: s.term.rows }).catch(() => {});
  }
}

function toggleSplit() {
  if (splitLive()) { splitOff(); cur?.term.focus(); return; }
  const list = [...S.values()];
  if (list.length < 2) { toast("分屏需要两个会话：请先在标签栏再开一个"); return; }
  const b = cur || list[0];
  const a = list.find((s) => s !== b);
  split.on = true;
  split.a = a.id;
  split.b = b.id;
  split.ratio = splitRatio();   // 开分屏从偏好取初值：桶里记过就用记过的，没有就默认档
  paintSplit();
  requestAnimationFrame(() => { try { b.term.focus(); } catch (_) {} });
}

// 点另一栏的终端就把活动会话切过去：标签高亮、抽屉目录、键盘都跟着这一栏
function paneFocus(s) {
  if (!splitLive() || s === cur) return;
  setActive(s);
}

/* ---------- 连接 ---------- */

let pending = null;

// 口令/私钥只留在内存：断开后点「重连」不用再问一遍，关掉窗口就没了。
const creds = new Map();
function ckey(t) { return `${t.user || ""}@${t.host}:${t.port || 22}`; }
// 凭据库里的跳板机口令，和目标机口令分两个键：换跳板机不会覆盖目标机那条。
// 第 2 跳起再带序号，否则三跳会互相把口令盖掉。
function jkey(t) { return `jump|${ckey(t)}`; }
function jkeyAt(t, i) { return i === 0 ? jkey(t) : `jump${i + 1}|${ckey(t)}`; }

// 清单里只留跳板「是谁」，口令按需去凭据库取；取不到就返回没有口令的那一跳。
// 老记录只有单跳 rec.jump，这里一并读成一条链，不再维护两套读法。
async function jumpsOf(rec, t) {
  const raw = Array.isArray(rec?.jumps) && rec.jumps.length
    ? rec.jumps
    : (rec?.jump?.host ? [rec.jump] : []);
  const out = [];
  for (let i = 0; i < raw.length; i++) {
    const j = raw[i] || {};
    // 落盘口径是 use_agent（后端结构体的字段名），老文件里可能还是 useAgent
    const isAgent = j.use_agent === true || j.useAgent === true;
    const hop = {
      host: j.host || "",
      port: j.port || 22,
      user: j.user || "",
      keyfile: j.keyfile || "",
      password: null,
      useAgent: isAgent ? true : null,
    };
    if (!hop.keyfile && !isAgent) {
      try {
        const p = await call("cred_get", { key: jkeyAt(t, i) });
        if (p) hop.password = p;
      } catch (_) {}
    }
    out.push(hop);
  }
  return out;
}

/* ---------- 本机 ssh-agent ----------
   探测只读：问一次端点与钥匙数，不改 agent 里的任何东西。
   结果在本轮缓存：agent 里装了什么钥匙由用户在系统里管，每开一次弹窗都去问一遍既慢也没意义。 */
let agentCache = null;
async function probeAgent(force) {
  if (agentCache && !force) return agentCache;
  try {
    agentCache = await call("agent_probe", { socket: null });
  } catch (err) {
    agentCache = { available: false, endpoint: "", keys: 0, error: String(err) };
  }
  return agentCache;
}
function agentNote(st) {
  if (!st) return "正在检测…";
  if (st.available && st.keys > 0) return `已就绪：${st.keys} 把钥匙 · ${st.endpoint}`;
  if (st.available) return `已连上，但里面没有钥匙（可先用 ssh-add 加入） · ${st.endpoint}`;
  return `不可用：${st.error || "连不上"}`;
}

function ask(t) {
  pending = t;
  $("ask-who").textContent = `${t.user ? t.user + "@" : ""}${t.host}:${t.port}`;
  $("a-pass").value = "";
  $("a-key").value = t.keyfile || "";
  $("a-keep").checked = true;
  $("ask").hidden = false;
  $("a-pass").focus();
}
function unask() { $("ask").hidden = true; pending = null; $("go").focus(); }

async function submit() {
  const t = parse($("go").value);
  if (!t) { $("tip").textContent = "看不懂这一行，写成 ssh 用户名@主机 -p 端口"; $("tip").classList.add("bad"); return; }
  $("tip").classList.remove("bad");
  $("tip").textContent = `去 ${t.user || "?"}@${t.host}:${t.port}`;
  const known = [...store.values()].find((r) => r.host === t.host && (r.port || 22) === t.port && r.user === t.user);
  const target = {
    ...t,
    jumps: known ? await jumpsOf(known, t) : [],
    name: known?.name || "",
    log: known?.log || null,
    useAgent: known?.auth === "agent" || known?.use_agent === true,
    forwardAgent: known?.forwardAgent === true || known?.forward_agent === true,
  };
  // agent 认证不需要现场口令：本机 agent 里有钥匙就直接走，别用一个问口令的弹窗拦住它
  if (known?.auth === "agent") { connect(target, "", "", false, null); return; }
  if (known && known.keyfile) { connect(target, "", known.keyfile, false, null); return; }
  // 记住过口令就直接走，不再弹一次「补全连接信息」
  if (known && known.remember) {
    try {
      const p = await call("cred_get", { key: ckey(t) });
      if (p) { connect(target, p, "", false, null); return; }
    } catch (_) {}
  }
  ask({ ...target, keyfile: known?.keyfile || "" });
}

// 清单里的 log 是 {on, dir, tpl, scope, mode}；后端要的是 {enabled, name, dir, template, scope, mode}
function logPayload(t) {
  const lg = t?.log;
  if (!lg || !lg.on) return null;
  return {
    enabled: true,
    name: t.name || "",
    dir: lg.dir || "",
    template: lg.tpl || "",
    scope: lg.scope || "text",
    mode: lg.mode || "append",
    // 连接前挑的整条路径：非空时后端不再按目录 + 模板展开
    path: lg.path || "",
  };
}

// 模板展开只认 {name}/{host}/{user}/{port}/{date}/{time}，其余原样留着（后端 expand 同口径）
function logStamp(t) {
  const d = new Date();
  const z = (x) => String(x).padStart(2, "0");
  return {
    name: t.name || `${t.user}@${t.host}`,
    host: t.host, user: t.user, port: String(t.port || 22),
    date: `${d.getFullYear()}${z(d.getMonth() + 1)}${z(d.getDate())}`,
    time: `${z(d.getHours())}${z(d.getMinutes())}${z(d.getSeconds())}`,
  };
}

function expandLogName(tpl, st) {
  return String(tpl || "{name}-{date}.log")
    .replace(/\{(name|host|user|port|date|time)\}/g, (_, k) => st[k]);
}

// 连接前问一次保存位置；取消返回空串，调用方据此本次不记日志
async function pickLogFor(t) {
  const st = logStamp(t);
  try {
    const p = await call("log_pick_path", {
      defaultDir: t.log?.dir || null,
      defaultName: expandLogName(t.log?.tpl, st),
    });
    return p || "";
  } catch (e) {
    toast(String(e && e.message ? e.message : e));
    return "";
  }
}

async function connect(t, password, keyfile, keep, jump, rememberPass, stripReuse) {
  if (!t.user) { showAlert("缺用户名：写成 用户名@主机"); return; }
  // 跳板链：t.jumps（新）优先，参数 jump（老的单跳调用）其次，最后才看 t.jump。
  const jumps = Array.isArray(t.jumps) ? t.jumps : (jump ? [jump] : (t.jump ? [t.jump] : []));
  // 记录里勾了「连接前询问」才问；取消对话框＝本次不记日志，连接照走
  if (t.log?.on && t.log.ask) {
    const picked = await pickLogFor(t);
    t = picked
      ? { ...t, log: { ...t.log, path: picked, ask: false } }
      : { ...t, log: null };
    if (!picked) toast("未选择日志文件，本次不记录会话");
  }
  const btn = $("a-go");
  btn.disabled = true; btn.textContent = "连接中…";

  // 认证阶段的提问走这条通道：只挂交互认证的机器（RHEL 系、堡垒机）靠它才能登进去
  const onAuth = new core.Channel();
  onAuth.onmessage = (m) => openAuthPrompt(m);

  try {
    const id = await call("ssh_connect", {
      host: t.host, port: t.port, user: t.user,
      password: password || null, keyfile: keyfile || null,
      jumps: jumps.length ? jumps : null,
      useAgent: !!t.useAgent,
      forwardAgent: !!t.forwardAgent,
      log: logPayload(t),
      cols: 120, rows: 32, onHandshake: new core.Channel(), onAuth,
      // 归属交给后端记：关这扇窗时由窗口回调按 label 回收它开的会话
      win: WIN_LABEL,
    });
    unask();
    hideAlert();
    creds.set(ckey(t), { password: password || "", keyfile: keyfile || "" });
    const s = newSession(id, t, false, stripReuse);
    // 同一台机器的另一种写法：连接成功后拿指纹比对一次，命中就在运行面板行尾提示一下
    siteTwin(s).then((tw) => { if (tw && S.get(s.id)) { s.twin = tw; twinPaint(); } }).catch(() => {});
    s.cwd = "";
    try { s.logPath = await call("session_log_path", { id }) || ""; } catch (_) { s.logPath = ""; }
    if (s.logPath) toast(`本次会话记日志：${s.logPath}`);
    try { s.home = await call("sftp_home", { id }); } catch (_) { s.home = ""; }
    // 连回这台就把上次没传完的放回队列：队列落盘的落点就在这一句
    qResumeSite(s);
    if (keep) await remember(t, keyfile);
    if (rememberPass && password) {
      call("cred_set", { key: ckey(t), password }).catch(() => {});
    }
    return { ok: true };
  } catch (err) {
    const msg = String(err);
    // 连接已经结束，还挂着的提问没有意义：关掉它，免得用户对着一个死弹窗填答案
    if (!$("authp").hidden) closeAuthPrompt();
    // 主机指纹变了：后端把新旧指纹用 | 分开递上来，这里必须给一条出口，
    // 否则用户会永远卡在这台机器上（旧界面有「已知主机」面板，重写后一度没有）
    // 两段或两段以上时先看跳板那条：它带「第几跳」，只说某台变了等于没说。
    const hopHk = /^HOPHOSTKEY_CHANGED\|(\d+)\|([^|]*)\|([^|]*)\|(.*)$/.exec(msg);
    const hk = hopHk ? null : /^HOSTKEY_CHANGED\|([^|]*)\|(.*)$/.exec(msg);
    // 两个完整 SHA256 摆在一行会把动作钮挤出条外；这里只留前 8 后 6，全量放 title
    const shortFp = (v) => {
      const s = String(v).replace(/^SHA256:/i, "").trim();
      return s.length > 18 ? `${s.slice(0, 8)}…${s.slice(-6)}` : s;
    };
    if (hopHk) {
      const idx = Number(hopHk[1]);
      const hop = jumps[idx - 1] || null;
      const where = hopHk[2].trim();
      const oldFp = hopHk[3].trim() || "（没有记录）";
      const newFp = hopHk[4].trim();
      showAlert(
        `第 ${idx} 跳 ${where} 的主机密钥变了，旧 ${shortFp(oldFp)} · 现 ${shortFp(newFp)}。仅在确认已更换系统或重装过该主机时才应信任。`,
        {
          label: "就是这台，信任并重连",
          title: `旧：${oldFp}\n现：${newFp}`,
          facts: [
            { k: "第几跳", v: String(idx) },
            { k: "地址", v: where },
            { k: "旧指纹", v: oldFp },
            { k: "新指纹", v: newFp },
          ],
          copy: { label: "复制新指纹", value: newFp },
          run: async () => {
            const host = hop?.host || where.replace(/:\d+$/, "");
            const port = hop?.port || Number((where.match(/:(\d+)$/) || [])[1]) || 22;
            await call("hosts_trust", { host, port, fingerprint: newFp });
            twinRescan().catch(() => {});
            await connect(t, password, keyfile, keep, jump, rememberPass);
          },
        }
      );
    } else if (hk) {
      const oldFp = hk[1].trim() || "（没有记录）";
      const newFp = hk[2].trim();
      showAlert(
        `${t.host}:${t.port} 的主机密钥变了，旧 ${shortFp(oldFp)} · 现 ${shortFp(newFp)}。仅在确认已更换系统或重装过该主机时才应信任。`,
        {
          label: "就是这台，信任并重连",
          title: `旧：${oldFp}\n现：${newFp}`,
          facts: [
            { k: "地址", v: `${t.host}:${t.port}` },
            { k: "旧指纹", v: oldFp },
            { k: "新指纹", v: newFp },
          ],
          copy: { label: "复制新指纹", value: newFp },
          run: async () => {
            await call("hosts_trust", { host: t.host, port: t.port, fingerprint: newFp });
            // 刚信任了一台新主机：指纹清单变了，已开着的会话可能因此对上「同机」
            twinRescan().catch(() => {});
            await connect(t, password, keyfile, keep, jump, rememberPass);
          },
        }
      );
    } else {
      showAlert(msg);
    }
    return { ok: false, hostkey: !!hk || !!hopHk };
  } finally {
    btn.disabled = false; btn.textContent = "连接";
  }
}

/* 断线重连：同一台重开一条连接，尽量保住"抽屉是否开着"和本机落点。
   内存里没有口令/私钥（比如上次用的是 ssh-agent 之外的方式），就退回收敛的凭据弹窗，不静默失败。
   返回值给「自动重连」用：{ok:true} / {ok:false, hostkey} / undefined（转人工弹窗）。 */
async function reconnect(s) {
  if (!s || s.demo) return undefined;
  const t = s.t;
  const c = creds.get(ckey(t)) || { password: "", keyfile: t.keyfile || "" };
  if (!c.password && !c.keyfile) {
    hideAlert();
    ask({ ...t, keyfile: "" });
    return undefined;
  }
  const wasOpen = !$("drawer").hidden;
  const land = s.localDir;
  s.bye = true;
  if (s.id) { try { await call("ssh_disconnect", { id: s.id }); } catch (_) {} }
  try { s.term?.dispose(); } catch (_) {}
  s.view?.remove();
  S.delete(s.id);
  cur = null;
  try { mkReload(); } catch (_) {}
  hideAlert();
  const r = await connect(t, c.password, c.keyfile, false, undefined, undefined, s.stripId);
  if (r && r.ok && cur) {
    if (land) cur.localDir = land;
    if (wasOpen) openFiles();
  }
  return r;
}

/* ---------- 掉线自动重连 ----------
   只在这一轮进程里、口令/私钥还在内存时自动连回：不落盘、不跨重启，也不替用户连一台这一轮没连过的机器。
   连回来之后 connect() 会调 qResumeSite()，上次没传完的队列自己接着传——这才是「掉线不丢」的闭环。 */
let AR_WAIT = [1000, 2000, 4000, 8000, 16000];
const AR_MAX = 5;
/** 出厂开：断了没人管才是麻烦；不想被自动连就在设置里关掉。 */
function reconPref() {
  const v = readSettings().recon;
  return v === undefined ? true : v === true;
}
const ars = new Map();   // 站点键 → 一条重连进度
function arName(st) { return (st.t && (st.t.name || `${st.t.user}@${st.t.host}`)) || "这台"; }
/** 断线那一刻接手：能自动就自动，不能就交回原来那条「重连」提示条。 */
function arKick(s) {
  if (!s || s.demo || !s.t) return false;
  if (s.bye) return false;          // 自己点断开的，不该被自动连回来
  if (!reconPref()) return false;
  const c = creds.get(ckey(s.t));
  // 没有内存凭据就只能等用户点：静默失败比不重连更糟
  if (!c || (!c.password && !c.keyfile)) return false;
  const k = ckey(s.t);
  const st = ars.get(k) || { k, t: s.t, land: s.localDir, wasOpen: !$("drawer").hidden, n: 0, timer: null, stop: false };
  st.s = s; st.t = s.t; st.stop = false; st.n = 0;
  if (st.timer) clearTimeout(st.timer);
  st.timer = null;
  ars.set(k, st);
  arNext(st);
  return true;
}
function arNext(st) {
  if (st.stop) return;
  if (st.n >= AR_MAX) { arGiveUp(st); return; }
  st.n += 1;
  const wait = AR_WAIT[Math.min(st.n - 1, AR_WAIT.length - 1)];
  const secs = Math.round(wait / 1000);
  showAlert(`${arName(st)} 断了，正在自动重连（第 ${st.n}/${AR_MAX} 次${secs ? `，${secs} 秒后` : "，马上"}）`, {
    label: "停止重连",
    title: `站点 ${st.t.host}:${st.t.port || 22}`,
    run: () => arStop(st, "已停止自动重连；要连回就点标签页上的「重连」"),
  });
  st.timer = setTimeout(() => { st.timer = null; arTry(st).catch(() => {}); }, wait);
}
async function arTry(st) {
  if (st.stop) return;
  // 期间用户自己连上了同一台（或另一条会话已经起来）：直接收工，别再抢连接
  const live = [...S.values()].find((x) => x.state !== "closed" && x.t && ckey(x.t) === st.k);
  if (live) { arDone(st); return; }
  const old = st.s && S.get(st.s.id) ? st.s : { t: st.t, localDir: st.land, demo: false };
  const r = await reconnect(old);
  if (r && r.ok) { arDone(st); return; }
  // 主机密钥变了：这条得人来拍板，别用重连横幅把「信任并重连」顶掉
  if (r && r.hostkey) { ars.delete(st.k); if (st.timer) clearTimeout(st.timer); st.timer = null; return; }
  arNext(st);
}
function arStop(st, why) {
  if (st.timer) clearTimeout(st.timer);
  st.timer = null; st.stop = true;
  ars.delete(st.k);
  hideAlert();
  if (why) toast(why);
}
function arDone(st) {
  if (st.timer) clearTimeout(st.timer);
  st.timer = null;
  ars.delete(st.k);
  hideAlert();
  toast(`${arName(st)} 已连回`);
}
function arGiveUp(st) {
  ars.delete(st.k);
  if (st.timer) clearTimeout(st.timer);
  st.timer = null;
  notifEmit(`${arName(st)} 断开了`, `自动重连已尝试 ${AR_MAX} 次，均未成功`, "recon");
  showAlert(`${arName(st)} 断了，自动重连已尝试 ${AR_MAX} 次，均未成功`, {
    label: "再次尝试",
    title: `站点 ${st.t.host}:${st.t.port || 22}`,
    run: () => { st.n = 0; st.stop = false; ars.set(st.k, st); arNext(st); },
  });
}
/** 界面上的开关挪动后，正在跑的那几条跟着停（关掉就是真的不再连）。 */
function arToggle(on) {
  if (on) return;
  for (const st of [...ars.values()]) arStop(st);
  toast("已关闭自动重连");
}

async function remember(t, keyfile) {
  let st = { version: 1, records: [] };
  const { text } = await readStore();
  if (text) { try { st = JSON.parse(text); } catch (_) {} }
  const recs = st.records || [];
  const hit = recs.find((r) => r.host === t.host && (r.port || 22) === t.port && r.user === t.user);
  // 已存过的字段（名称、认证方式、跳板机、是否记住口令）不能被一次连接抹掉
  const next = { ...(hit || {}) };
  Object.assign(next, {
    host: t.host, port: t.port, user: t.user,
    keyfile: keyfile || null,
    auth: keyfile ? "key" : (hit?.auth || "password"),
    name: hit?.name || "",
    last_used: Date.now(),
  });
  if (hit) Object.assign(hit, next); else recs.push(next);
  st.records = recs; st.version = st.version || 1;
  try {
    await call("sessions_write", { json: JSON.stringify(st) });
  } catch (err) {
    // 写不进去必须让用户看见，否则下次打开又"一台机器都没有"
    toast(`记录这台机器失败：${err}`);
  }
  await loadRecent();
}

/* ---------- 文件（绑定当前会话） ---------- */

const ICO_UP = `<svg viewBox="0 0 16 16"><path d="M8 12.5V3.8M4.2 7.6L8 3.8l3.8 3.8"/></svg>`;
const ICO_DIR = `<svg viewBox="0 0 16 16"><path d="M2 4.2h4.4l1.3 1.6H14v6.4H2z"/></svg>`;
const ICO_FILE = `<svg viewBox="0 0 16 16"><path d="M4.2 2h4.8L12 4.9V14H4.2z"/><path d="M9 2v3h3"/></svg>`;

let fmode = "remote";   // 单栏时显示哪一栏；双栏时两栏同显，这个值只决定默认主钮方向
let localCwd = "";
let focusPane = "remote";  // 双栏下最后动过的那一栏：主钮按它判方向

/* 双面板（Alpha4）：单栏 / 双栏是这台机器的使用习惯，记本机，不跟站点走 */
const PANE_PREF = "portio.fmpane.v1";
let dual = (() => {
  try { return localStorage.getItem(PANE_PREF) === "dual"; } catch (_) { return false; }
})();

async function openFiles(path) {
  if (!cur) return;
  $("foot-note").hidden = true;
  $("drawer").hidden = false;
  qQueueSit();
  $("drawer").dataset.sid = String(cur.id);
  setMode("remote", path);
  // 双栏：抽屉一打开，本机那栏也要有内容，不能让左半一直空着等用户点
  if (dual && !localRows.length) lsLocal(cur.localDir || localCwd || null);
}
function closeFiles() { $("drawer").hidden = true; qQueueSit(); delete $("drawer").dataset.sid; paintFav(); cur?.term.focus(); }

/* 路径行有三个：单栏用顶部 #crumb，双栏用各自列头的 #crumb-l / #crumb-r。
   id 固定，不让同一块路径在两个位置复用，免得改一处漂两处。 */
function crumbEl(kind) { return dual ? (kind === "remote" ? $("crumb-r") : $("crumb-l")) : $("crumb"); }

function crumb(path, isLocal, kind) {
  const box = crumbEl(kind || (isLocal ? "local" : "remote"));
  box.textContent = "";
  const parts = String(path).split(/[\\/]/).filter(Boolean);
  const drive = isLocal && /^[A-Za-z]:$/.test(parts[0] || "");
  const root = document.createElement("a");
  root.textContent = isLocal ? (drive ? parts[0] + "\\" : "\\") : "/";
  root.addEventListener("click", () => (isLocal ? lsLocal(drive ? parts[0] + "\\" : "\\") : ls("/")));
  box.append(root);
  // 路径行只有一行的宽：段一多就把中间折成「…」，只留头一段和末两段。
  // 原来靠省略号截断，截断点落在最后一段中间（…\cha...），恰好把用户最需要的那节切掉。
  box.title = String(path);
  let acc = isLocal && drive ? parts[0] + "\\" : "";
  const segs = [];
  parts.forEach((p, i) => {
    if (drive && i === 0) return;
    acc = isLocal ? acc.replace(/\\+$/, "") + "\\" + p : acc + "/" + p;
    segs.push({ p, acc });
  });
  const shown = segs.length >= 5 ? segs.slice(0, 1).concat([null], segs.slice(-2)) : segs;
  for (const s of shown) {
    const sep = document.createElement("span");
    sep.textContent = " › ";
    if (!s) {
      const gap = document.createElement("span");
      gap.textContent = "…";
      gap.className = "crumb-gap";
      box.append(sep, gap);
      continue;
    }
    const a = document.createElement("a");
    a.textContent = s.p;
    a.addEventListener("click", () => (isLocal ? lsLocal(s.acc) : ls(s.acc)));
    box.append(sep, a);
  }
}

/* 只画「该显示的那几栏」：单栏画当前 fmode 那栏，双栏两栏都画 */
function renderPane(kind) {
  if (!dual && fmode !== kind) return;
  if (kind === "remote") {
    crumb(cur?.cwd || "/", false, "remote");
    fill(cur?.rows || [], "remote");
  } else {
    crumb(localCwd || "\\", true, "local");
    fill(localRows, "local");
  }
}

/* ---------- 列头排序 / 分页 / 文件名筛选（1.5.3） ----------
   三件事都在后端定型（shape_items：掩码→筛选→排序→切片），前端只存「现在按哪档、朝哪边、筛什么」。
   这样「看得见的行」与「能操作的行」始终是同一批：排序与筛选都发生在列举里，不在 DOM 里搬。 */
const PAGE = 200;
const flt = {
  remote: { sort: "name", desc: false, q: "", mode: "substr" },
  local: { sort: "name", desc: false, q: "", mode: "substr" },
};

function fltOf(kind) { return (kind || fmode) === "remote" ? flt.remote : flt.local; }
function totalOf(kind) {
  const k = kind || fmode;
  return k === "remote" ? (cur?.total || 0) : localTotal;
}
let localTotal = 0;

/* 排序点击：同档翻转方向，换档从升序开始；换完回到第一页（选择也重来，行号已对不上） */
function sortBy(key, kind) {
  const k = kind || fmode;
  const f = fltOf(k);
  if (f.sort === key) f.desc = !f.desc;
  else { f.sort = key; f.desc = false; }
  if (k === "remote") ls(cur?.cwd || "/", false, true);   // 排序要等读完：只排已读一截会把目录排到页外
  else lsLocal(localCwd);
}

/* 列头：三档只亮当前那档，箭头说方向；数量只在这一栏里说 */
function paintHead(kind) {
  const k = kind || fmode;
  const f = fltOf(k);
  const box = $(k === "remote" ? "fhead-r" : "fhead-l");
  if (!box) return;
  for (const b of box.querySelectorAll(".fh")) {
    if (b.dataset.sort === f.sort) b.dataset.dir = f.desc ? "desc" : "asc";
    else delete b.dataset.dir;
  }
  const n = totalOf(k);
  const shown = (k === "remote" ? (cur?.rows || []) : localRows).length;
  const el = $(k === "remote" ? "fcount-r" : "fcount-l");
  if (!el) return;
  // 目录还没读完时不能说「共 N 项」——那个 N 只是当前读到的条数，说了就是谎报
  // 换了视角、还在等整棵目录读完：这时列表是空的，得说清"在等"，否则看着像空目录
  // 「在等」也认 loading：视角请求被后发的请求接手时 viewPending 会先复位，
  // 那一瞬列表还是空的，只看 viewPending 就会把空列表说成「共 0 项」。
  const waiting = k === "remote" && cur && (cur.viewPending || (cur.loading && !(cur.rows || []).length));
  el.textContent = waiting
    ? "载入中…"
    : k === "remote" && cur?.partial
      ? `已载入 ${n} 项 · 载入中`
      : n ? (shown < n ? `共 ${n} 项 · 已显示 ${shown}` : `共 ${n} 项`) : "";
  el.title = f.q ? `按文件名筛选「${f.q}」后的数量（仅当前层）` : "当前目录的项目数量";
}

/* 演示态（截图脚本无连接）也要按同一套规则出图：排序 + 目录恒在前 + 截取首页 */
function shapeDemo(items, f) {
  const needle = f.q ? f.q.toLowerCase() : "";
  let out = needle ? items.filter((x) => String(x.name).toLowerCase().includes(needle)) : items.slice();
  const inner = (a, b) => (f.sort === "size" ? (a.size || 0) - (b.size || 0)
    : f.sort === "time" ? (a.modified || 0) - (b.modified || 0)
      : String(a.name).toLowerCase().localeCompare(String(b.name).toLowerCase()));
  out.sort((a, b) => {
    const d = (b.is_dir ? 1 : 0) - (a.is_dir ? 1 : 0);
    if (d) return d;
    const v = inner(a, b);
    return f.desc ? -v : v;
  });
  return out;
}

async function ls(path, append, full) {
  const s = cur;
  if (!s) return;
  const f = flt.remote;
  const off = append ? (s.rows || []).length : 0;
  // 只挡「追加页并发」：两次同时追加会拿到同一个 offset，行会重复。
  // 被挡下的那一次记下来，等手上这次画完再看一眼是不是还贴着底——用户滚到底了就接着给，
  // 不能因为「正好在画上一页」就把这次滚动丢掉（丢一次之后界面就再也不长了）。
  // 换目录这类新请求不挡——挡住的那个请求会被静默丢掉，面板停在旧目录、看不出为什么。
  if (append && s.loading) {
    s.more = `${f.sort}|${f.desc}|${f.q || ""}`;   // 记住「滚的时候看的是什么」，画完再比
    return;
  }
  const seq = (s.seq = (s.seq || 0) + 1);
  s.loading = true;
  // 点掩码 / 筛选 / 排序是「换一个视角重看」，这一趟要等整棵目录读完才有意义。
  // 等待期间列表还挂着上一视角的行——用户点下去看不到任何变化，以为没生效（T24）。
  // 所以先把旧行收起来、列头写「载入中」，等结果回来再上屏；报错则把旧行原样放回去。
  const viewChange = !append && (!!full || !!f.q || !!msk.remote);
  const prevRows = s.rows;
  if (viewChange) {
    s.viewPending = true;
    s.rows = [];
    renderPane("remote");
  }
  try {
    if (s.demo) {
      const all = shapeDemo(demoRows(path), f);
      s.total = all.length;
      s.rows = append ? (s.rows || []).concat(all.slice(off, off + PAGE)) : all.slice(0, PAGE);
      s.hidden = 0;
      s.partial = false;
    } else {
      // 追加页接着读上一次那份快照：重列一遍整棵目录只会白等一次目录规模。
      // 但「排序」和「筛选/掩码」都要整棵树：只按已读那一截排或筛，命中数与顺序都是假的
      // （子目录可能还没读进来、命中可能在页外），所以这两类请求等读完再算。
      const r = await call("sftp_list", {
        id: s.id, path,
        mask: msk.remote || null,
        q: f.q || null, qMode: f.mode, sort: f.sort, desc: f.desc,
        offset: off, limit: PAGE, reuse: !!append,
        full: !append && (!!full || !!f.q || !!msk.remote),
      });
      // 晚到的旧请求一个字节都不许写进状态：seq 检查必须在落状态之前（2026-12-31 实测：
      // 一条旧列举在换视角之后才回来，把刚上屏的筛选结果刷成「0 项 · 载入中」，而它随后
      // 又被 4117 的 seq 检查静默退掉——列头就此永远停在「载入中」）。
      if (seq !== s.seq) return;
      s.rows = append ? (s.rows || []).concat(r.items) : r.items;
      s.total = r.total;
      s.hidden = r.hidden;
      s.partial = !!r.partial;
    }
  }
  // 以前这里静默吞掉错误：会话断了就剩一个空列表，用户以为目录本来就是空的。
  // 现在把原因打出来，并保留上一次的列表，别让面板变成"看起来正常"的空壳。
  catch (err) {
    // 这次视角变化无论成败都结束了：失败要把旧行放回去，被后发请求接手也要把这个态交出去，
    // 否则「载入中」会挂在一个已经没人管的请求上，列头再也不回计数（T24 自查补）。
    s.viewPending = false;
    if (viewChange) s.rows = prevRows;   // 没换成视角：旧行放回去
    if (seq === s.seq) {
      s.loading = false;
      showAlert(String(err));
      renderPane("remote");
      if (f.q) findCount(`${f.q}：${err}`, true);
    }
    return;
  }
  // 后发的请求赢：先前那次的结果晚到也不能盖回来；这一趟的「载入中」由后发那次接着管
  if (seq !== s.seq) { if (viewChange) s.viewPending = false; return; }
  s.loading = false;
  s.viewPending = false;   // 视角换成了（后发的那次会自己再置上），列头回正常计数
  s.cwd = path;
  if (!append) { s.sel.clear(); s.anchor = -1; }
  // 观察先起：这一步之后还有画面板、记最近目录、画收藏，任何一处出岔子都不能让
  // 「载入中」永远挂着（2026-12-30 实测：partial 落了但观察没起，列头就再不回计数）。
  // 放在下一个任务里起：这几步都是同步的，任一步抛异常都会把后面的（含列头刷新）一起带走。
  if (s.partial) setTimeout(() => { try { watchFill(path); } catch (e) { console.error("watchFill", e); } }, 0);
  const top = listEl("remote").scrollTop;
  try { renderPane("remote"); } catch (e) { console.error("renderPane", e); }
  if (append) listEl("remote").scrollTop = top;
  if (append) return; // 追加页不动面包屑与最近目录
  try { addRecentRemote(path); paintFav(); } catch (e) { console.error("recent/fav", e); }
  paintHead("remote");
  // 刚才那次滚动被「正在画」挡住了：画完接着给。重画会把滚动位置带回顶部，
  // 而用户的手指确实滚到了底——先把位置放回底再追加，别让他滚一次白滚。
  // 但排序 / 筛选这一下是「换一个视角重看」：视角变了就不追加（比 mark），
  // 否则等于把刚排好的一页换成旧快照里的乱序下一页。
  if (s.more) {
    const mark = s.more;
    s.more = false;
    if (mark === `${f.sort}|${f.desc}|${f.q || ""}` && !msk.remote) {
      const el = listEl("remote");
      if (el && (s.rows || []).length < s.total) {
        el.scrollTop = el.scrollHeight;
        ls(path, true);
      }
    }
  }
}

/* 目录还在读的时候（首屏先出了一页，剩下的后台接着读）跟着涨数：每隔一小段问一次
   「又多读到几条」，只改列头那行计数。行不动——用户没滚过去的行不该自己冒出来，
   滚到底追加时再按同一个快照往下取（offset 走的是同一份，不重读整棵目录）。
   用 setTimeout 串行接力而不是 setInterval：后者几次重叠时共用一个变量，
   新的一轮 clear 掉的是新定时器、旧的那条还在跑（这个坑上一版真踩过，列头会自己绕圈）。 */
let fillTick = 0;
function watchFill(path) {
  const s = cur;
  // 只在「真起一轮观察」时换号：这一版不读完就不叫 watchFill 的早退，
  // 若也换号，会把还在跑的那轮误判成「被取代」而永久退场，计数与补排一起停住。
  if (!s || !s.partial) return;
  fillTick += 1;
  const my = fillTick;
  let lastTotal = -1;
  let stalled = 0;
  let fails = 0;
  const step = async () => {
    if (my !== fillTick) return;          // 被下一轮取代：自己退场，别去动别人的定时器
    const c = cur;
    if (!c || c.cwd !== path || !c.partial || c.id !== s.id) return;
    const f = flt.remote;
    let r;
    try {
      r = await call("sftp_list", {
        id: c.id, path,
        mask: msk.remote || null,
        q: f.q || null, qMode: f.mode, sort: f.sort, desc: f.desc,
        offset: 0, limit: PAGE, reuse: true,
      });
    } catch (_) {
      // 单次问不到不是终点：连着几次都问不到才收手（计数停在「已载入 X · 载入中」也比转个不停强，
      // 下一次进目录会重算）。一问失败就退场，partial 会永远挂着，界面上再没人把它落下来。
      fails += 1;
      if (fails <= 6) { setTimeout(step, 800); return; }
      return;
    }
    if (my !== fillTick || cur !== c || c.cwd !== path) return;
    fails = 0;
    c.total = r.total;
    c.hidden = r.hidden;
    c.partial = !!r.partial;
    paintHead("remote");
    if (c.partial) {
      // 连着几次问回来的条目数都一样，说明这份快照根本没在长（走读器不再给新条目了）。
      // 与其让列头永远写「载入中」，不如就地收尾：按已知条数报数，等下一次进目录或重列时重开一份。
      stalled = r.total === lastTotal ? stalled + 1 : 0;
      lastTotal = r.total;
      if (stalled >= 12) {
        c.partial = false;
        paintHead("remote");
        return;
      }
      setTimeout(step, 350);
      return;
    }
    // 读完了：首屏那 200 条是「读到哪排到哪」给出来的，这里就地把已显示的这些行按当前规则
    // 重排一次（目录恒在前、按列头排序）——不重发请求，免得和用户手上的滚动/点按抢状态。
    // 没选中项、还在顶部才动；用户已经滚开或选了行就不打扰。
    const el = listEl("remote");
    if (!f.q && !c.loading && el && el.scrollTop === 0 && (c.sel ? c.sel.size : 0) === 0) {
      const before = (c.rows || [])[0];
      const sorted = shapeDemo(c.rows || [], f);
      const after = sorted[0];
      if (before && after && before.path !== after.path) {
        c.rows = sorted;
        renderPane("remote");
      }
    }
  };
  setTimeout(step, 350);
}

async function lsLocal(path, append) {
  const f = flt.local;
  let dir = path || localCwd;
  let items = [];
  const off = append ? localRows.length : 0;
  if (cur?.demo) {
    dir = dir || "C:\\Users\\你\\Downloads\\Portio\\10.0.8.12";
    const all = shapeDemo(demoLocal(dir), f);
    localTotal = all.length;
    items = append ? localRows.concat(all.slice(off, off + PAGE)) : all.slice(0, PAGE);
  } else {
    try {
      const r = await call("local_list", {
        path, mask: msk.local || null,
        q: f.q || null, qMode: f.mode, sort: f.sort, desc: f.desc,
        offset: off, limit: PAGE,
      });
      dir = r.path;
      localTotal = r.total;
      localHidden = r.hidden;
      items = append ? localRows.concat(r.items) : r.items;
    } catch (err) {
      showAlert(String(err));
      if (f.q) findCount(`${f.q}：${err}`, true);
      return;
    }
  }
  // 本机那栏的列表必须落进 localRows：renderPane("local") 只认这个变量，
  // 少了这一句本机栏永远只剩一行 ".."（看不出报错，像是目录本来就空）。
  const top = listEl("local").scrollTop;
  localCwd = dir; localRows = items;
  if (!append) { localSel.clear(); localAnchor = -1; }
  renderPane("local");
  if (append) listEl("local").scrollTop = top;
}

/* 两张列表，两处来源：远端走 sftp_list（#files），本机走 local_list（#files-l），
   行样式与选择规则完全一致。每个函数都收一个可选的 kind，不传就按当前单栏看哪一栏。 */
let localRows = [];
const localSel = new Set();
let localAnchor = -1;
let localHidden = 0;

const listEl = (kind) => (kind === "remote" ? $("files") : $("files-l"));
function selSet(kind) { return (kind || fmode) === "remote" ? (cur?.sel || new Set()) : localSel; }
function rowsNow(kind) { return (kind || fmode) === "remote" ? (cur?.rows || []) : localRows; }
function anchorNow(kind) { return (kind || fmode) === "remote" ? (cur?.anchor ?? -1) : localAnchor; }
function setAnchor(i, kind) { if ((kind || fmode) === "remote") { if (cur) cur.anchor = i; } else localAnchor = i; }

/* 单击选一个；Ctrl 增删；Shift 从锚点连选。目录也能选：整棵上传/下载 */
function clickRow(idx, e, kind) {
  const k = kind || fmode;
  const rows = rowsNow(k);
  const set = selSet(k);
  if (!rows[idx]) return;
  focusPane = k;
  if (e.shiftKey && anchorNow(k) >= 0) {
    if (!e.ctrlKey) set.clear();
    const a = anchorNow(k), [lo, hi] = a < idx ? [a, idx] : [idx, a];
    for (let i = lo; i <= hi; i++) if (rows[i]) set.add(i);
  } else if (e.ctrlKey || e.metaKey) {
    if (set.has(idx)) set.delete(idx); else set.add(idx);
    setAnchor(idx, k);
  } else {
    set.clear(); set.add(idx); setAnchor(idx, k);
  }
  paintSel();
}

function picked(kind) {
  const k = kind || fmode;
  const rows = rowsNow(k);
  return [...selSet(k)].sort((a, b) => a - b).map((i) => rows[i]).filter(Boolean);
}

/* 主钮只有一颗：两侧都能选，方向按「动过的那一栏」定；两侧都空时退回单栏的语义。
   两侧各选一批时不做「同时双向」，免得一次点击起两个方向、失败也分不清是谁的。 */
function paintSel() {
  for (const k of ["remote", "local"]) {
    const set = selSet(k);
    for (const li of listEl(k).children) {
      const i = Number(li.dataset.idx);
      li.classList.toggle("sel", Number.isInteger(i) && set.has(i));
    }
    const pane = k === "remote" ? $("pane-r") : $("pane-l");
    if (pane) pane.classList.toggle("focused", dual && focusPane === k);
  }
  const nR = cur ? (cur.sel ? cur.sel.size : 0) : 0;
  const nL = localSel.size;
  const focus = (nL && !nR) ? "local" : (nR && !nL) ? "remote" : focusPane;
  const any = nR + nL > 0;
  const act = any ? (focus === "local" ? "上传" : "下载") : (fmode === "remote" ? "上传" : "下载");
  const n = any ? (focus === "local" ? nL : nR) : 0;
  const main = $("d-main");
  main.dataset.act = act;
  main.textContent = n > 1 ? `${act} ${n} 项` : act;
  main.disabled = !any;
  main.title = any
    ? (act === "下载"
      ? "把选中的远端文件下载到本机下载目录；拖出到资源管理器也行"
      : "把选中的本机文件上传到当前远端目录")
    : (fmode === "remote" ? "先到「本机」栏选文件再上传" : "先到「远端」栏选文件再下载");
}

function fill(rows, kind) {
  const k = kind || fmode;
  const remote = k === "remote";
  const ul = listEl(k);
  ul.textContent = "";
  if (remote) cur.rows = rows; else localRows = rows;

  const up = document.createElement("li");
  up.innerHTML = `<span class="f-ico">${ICO_UP}</span><span class="f-name">..</span><span class="f-size"></span>`;
  up.addEventListener("click", () => (remote ? ls(parent(cur?.cwd || "/")) : lsLocal(parentDir(localCwd))));
  up.addEventListener("contextmenu", (e) => { e.preventDefault(); ctxOpen(e.clientX, e.clientY, null, k); });
  ul.append(up);

  rows.forEach((f, idx) => {
    const li = document.createElement("li");
    li.dataset.idx = idx;
    // 半截文件在列表里要自己说出来：不然它看起来就是个怪名字的垃圾文件
    const half = !f.is_dir && String(f.name).endsWith(".portio-part");
    if (half) li.title = "半截文件：上次没传完的数据，续传会接着写它；确认不要了再删";
    // 目录默认不报大小（要真去算才知道）；算过的那批把结论留在行上，重画不丢
    const dzv = f.is_dir ? dz.get(f.path) : null;
    if (dzv) li.title = dzv.title;
    const sizeText = f.is_dir ? (dzv ? dzv.text : "") : size(f.size);
    li.innerHTML = `<span class="f-ico ${f.is_dir ? "dir" : ""}">${f.is_dir ? ICO_DIR : ICO_FILE}</span>
      <span class="f-name">${esc(f.name)}</span>${half ? '<span class="f-tag">半截</span>' : ""}<span class="f-size">${sizeText}</span>`;
    li.addEventListener("click", (e) => clickRow(idx, e, k));
    li.addEventListener("dblclick", () => {
      if (f.is_dir) { remote ? ls(f.path) : lsLocal(f.path); return; }
      // 媒体双击＝直接播放（两侧一致）；非媒体保持原口径：远端就地编辑、本机上传
      if (isMediaName(f.name)) { playFile(f, k); return; }
      remote ? editRemote(f) : upload(f);
    });
    // 右键菜单是文件管理器的通用手势；行尾再给一个可见的「更多」入口
    li.addEventListener("contextmenu", (e) => {
      e.preventDefault();
      clickRow(idx, { shiftKey: false, ctrlKey: false }, k);
      ctxOpen(e.clientX, e.clientY, f, k);
    });
    const ops = document.createElement("button");
    ops.type = "button";
    ops.className = "f-ops";
    ops.title = "更多";
    ops.innerHTML = `<svg viewBox="0 0 16 16"><path d="M8 4.4v.01M8 8v.01M8 11.6v.01"/></svg>`;
    ops.addEventListener("click", (e) => {
      e.stopPropagation();
      clickRow(idx, { shiftKey: false, ctrlKey: false }, k);
      const r = ops.getBoundingClientRect();
      ctxOpen(r.right - 200, r.bottom + 4, f, k);
    });
    li.append(ops);
    armDragOut(li, f);
    ul.append(li);
  });
  if (remote) mkChip();
  paintSel();
  paintHead(k);
  if (!dlgHidden("file-find")) paintFind();
}

/* 列头 / 分页 / 筛选的接线：三处入口都只改 flt，然后照旧走 ls / lsLocal 重新列举 */
function dlgHidden(id) { const el = $(id); return !el || el.hidden; }

for (const id of ["fhead-r", "fhead-l"]) {
  const box = $(id);
  if (!box) continue;
  const k = id === "fhead-r" ? "remote" : "local";
  for (const b of box.querySelectorAll(".fh")) {
    b.addEventListener("click", () => sortBy(b.dataset.sort, k));
  }
}

/* 滚到底再追加一页：首屏只取 PAGE 条，后面按需取，DOM 不会一次塞进上万行 */
for (const k of ["remote", "local"]) {
  listEl(k).addEventListener("scroll", () => {
    if (!dual && fmode !== k) return;
    if (totalOf(k) <= rowsNow(k).length) return;
    const el = listEl(k);
    if (el.scrollTop + el.clientHeight < el.scrollHeight - 24) return;
    if (k === "remote") ls(cur?.cwd || "/", true);   // 正在画上一页时 ls 会把它记成待办，画完接着给
    else lsLocal(localCwd, true);
  });
}

/* 筛选行作用于「当前在动的这一栏」，两栏各存各的条件；换栏时把条件带到行上 */
let findKind = "remote";
const fin = { timer: 0 };

function findCount(text, bad) {
  const el = $("ff-count");
  el.textContent = text;
  el.classList.toggle("bad", !!bad);
}

function paintFind() {
  const f = fltOf(findKind);
  const who = findKind === "remote" ? "远端" : "本机";
  if (!f.q) { findCount(`${who}：未输入条件`); return; }
  const n = totalOf(findKind);
  const mode = f.mode === "regex" ? "正则" : "子串";
  findCount(`${who} ${mode}命中 ${n} 项 · 仅当前层`);
}

function findOpen() {
  findKind = dual ? (focusPane || fmode) : fmode;
  $("file-find").hidden = false;
  $("ft-find").setAttribute("aria-pressed", "true");
  const f = fltOf(findKind);
  $("ff-q").value = f.q;
  $("ff-mode").textContent = f.mode === "regex" ? "正则" : "子串";
  paintFind();
  $("ff-q").focus();
  $("ff-q").select();
}

function findClose() {
  clearTimeout(fin.timer);
  $("file-find").hidden = true;
  $("ft-find").setAttribute("aria-pressed", "false");
  const f = fltOf(findKind);
  $("ff-q").value = "";
  findCount("");
  if (f.q) { f.q = ""; reloadPane(findKind, true); }
}

function reloadPane(kind, full) {
  // 关掉筛选后回到全量：这时用户看的是「全量的前 200 条」，必须是按当前列头排好的整棵树切出来的，
  // 不然读到哪排到哪的前缀里选出来的那页是假顺序（目录恒在前也保不住）。
  if (kind === "remote") ls(cur?.cwd || "/", false, !!full);
  else lsLocal(localCwd);
}

function findApply() {
  const f = fltOf(findKind);
  const v = $("ff-q").value.trim();
  if (f.q === v) { paintFind(); return; }
  f.q = v;
  reloadPane(findKind);
}

/* 上/下一处：结果本身就是命中集，这里只在命中之间搬选择并滚到位 */
function jumpMatch(dir) {
  const rows = rowsNow(findKind);
  if (!rows.length) return;
  const a = anchorNow(findKind);
  let i = a < 0 ? (dir > 0 ? 0 : rows.length - 1) : a + dir;
  if (i < 0) i = rows.length - 1;
  if (i >= rows.length) i = 0;
  const set = selSet(findKind);
  set.clear(); set.add(i); setAnchor(i, findKind);
  focusPane = findKind;
  paintSel();
  const li = listEl(findKind).querySelector(`li[data-idx="${i}"]`);
  if (li) li.scrollIntoView({ block: "nearest" });
}

$("ft-find").addEventListener("click", () => (dlgHidden("file-find") ? findOpen() : findClose()));
$("ff-close").addEventListener("click", findClose);
$("ff-mode").addEventListener("click", () => {
  const f = fltOf(findKind);
  f.mode = f.mode === "regex" ? "substr" : "regex";
  $("ff-mode").textContent = f.mode === "regex" ? "正则" : "子串";
  if (f.q) reloadPane(findKind); else paintFind();
});
$("ff-q").addEventListener("input", () => {
  clearTimeout(fin.timer);
  fin.timer = setTimeout(findApply, 180);
});
$("ff-q").addEventListener("keydown", (e) => {
  if (e.key === "Enter") { e.preventDefault(); findApply(); }
  else if (e.key === "Escape") { e.preventDefault(); findClose(); }
  e.stopPropagation();
});
$("ff-prev").addEventListener("click", () => jumpMatch(-1));
$("ff-next").addEventListener("click", () => jumpMatch(1));

/* ---------- 目录大小：一趟走完整个子树，可取消，单目录读不动只记一笔 ---------- */
const dz = new Map(); // path → { text, title }
const dsz = { job: "", path: "", kind: "remote" };
let dzTimer = 0;

function dzPaint(path, text) {
  for (const li of listEl(dsz.kind).children) {
    const row = rowsNow(dsz.kind)[Number(li.dataset.idx)];
    if (row && row.path === path) {
      const cell = li.querySelector(".f-size");
      if (cell) cell.textContent = text;
    }
  }
}

function dzFoot(text, onClick) {
  const el = $("foot-note");
  el.textContent = text;
  el.title = text;
  el.hidden = false;
  el.onclick = onClick || null;
  clearTimeout(dzTimer);
  clearTimeout(noteTimer);
}

async function dirSize(f, kind) {
  const k = kind || ctxKind || fmode;
  if (k !== "remote" || !f?.is_dir) return;
  if (dsz.job && dsz.path === f.path) { dzCancel(); return; }
  const job = `dirsize-${Date.now().toString(36)}`;
  dsz.job = job; dsz.path = f.path; dsz.kind = k;
  dzPaint(f.path, "统计中…");
  dzFoot(`正在统计 ${f.name}：点此取消`, dzCancel);
  try {
    const out = await call("sftp_dir_size", { id: cur.id, path: f.path, job });
    const note2 = [size(out.bytes), `${out.files} 个文件`, `${out.dirs} 个目录`];
    if (out.unreadable) note2.push(`${out.unreadable} 个目录读不到`);
    if (out.cancelled) note2.push("中途停止，只算了已走过的部分");
    dz.set(f.path, { text: size(out.bytes) + (out.cancelled ? "+" : ""), title: note2.join(" · ") });
    dzPaint(f.path, dz.get(f.path).text);
    note(`${f.name}：${note2.join(" · ")}`);
  } catch (err) {
    dzPaint(f.path, "");
    note(`${f.name}：统计失败（${err}）`);
  } finally {
    if (dsz.job === job) { dsz.job = ""; dsz.path = ""; }
  }
}

async function dzCancel() {
  if (!dsz.job) return;
  const job = dsz.job;
  dzFoot("正在停止统计…", null);
  try { await call("sftp_cancel_job", { job }); } catch (_) { /* 已经结束就算取消成功 */ }
}

/* 媒体直放：这一列认定「双击就该放出来」的扩展名。只列真能播的音频视频与图片，
   不认识的一律走原来的双击口径，免得双击一个 .zip 反而去拉起播放器。 */
const MEDIA_RE = /\.(mp4|m4v|mkv|mov|avi|webm|flv|wmv|ts|mpg|mpeg|mp3|m4a|aac|flac|wav|ogg|opus|wma|png|jpg|jpeg|gif|webp|bmp)$/i;
const isMediaName = (name) => MEDIA_RE.test(String(name || ""));

/* 取回进度：远端媒体要先落到缓存才打得开，大文件可能等十几秒。
   只在「等下载」这段时间出现，带一条 2 高进度与一颗取消；命中缓存时根本不出现。 */
const play = { id: 0, name: "", stop: false, job: "" };

function pbShow(name) {
  play.name = name;
  $("pb-name").textContent = name;
  $("pb-name").title = name;
  $("pb-fill").style.width = "0%";
  $("pb-pct").textContent = "0%";
  $("playbar").hidden = false;
}
function pbSet(pct) {
  const v = Math.max(0, Math.min(100, Math.round(pct)));
  $("pb-fill").style.width = `${v}%`;
  $("pb-pct").textContent = `${v}%`;
}
function pbHide() {
  $("playbar").hidden = true;
  play.name = "";
  play.job = "";
}
async function pbCancel() {
  if (!play.name) return;
  play.stop = true;
  // 只掐这一条任务：job 令牌是取回时自己生的，同会话并发的上传/下载不受影响。
  if (play.job) {
    try { await call("sftp_cancel_job", { job: play.job }); } catch (_) {}
  }
  note("已取消取回：只停这一条，同会话其它传输继续");
}

/* 远端文件 → 缓存路径。命中直接返回；未命中走一次下载并让出进度。 */
async function fetchRemoteToCache(f, s, bps) {
  const cache = await call("media_cache_path", {
    id: s.id,
    remote: f.path,
    size: Number(f.size) || 0,
    modified: Number(f.modified) || 0,
  });
  if (cache.hit) return { path: cache.path, hit: true };
  play.stop = false;
  play.id = s.id;
  play.job = `media-${s.id}-${Date.now()}`;
  pbShow(f.name);
  pbSet(0);
  try {
    await call("sftp_download", {
      id: s.id,
      job: play.job,
      remote: f.path,
      local: cache.path,
      bps: Number(bps) || null,
    });
  } catch (err) {
    pbHide();
    if (play.stop) { play.stop = false; note(`已取消取回：${f.name}`); return {}; }
    showAlert(`取回 ${f.name} 失败：${err}`);
    return {};
  }
  play.stop = false;
  pbSet(100);
  setTimeout(pbHide, 400);
  return { path: cache.path, hit: false };
}

/* 本机：交给系统默认程序；远端：先落到播放缓存再交给默认程序。
   缓存键含 站点 + 路径 + 大小 + 修改时间，同一份文件重复双击直接命中，不再拉第二遍。 */
async function playFile(f, kind) {
  const s = cur;
  if (!s || !f) return;
  const k = kind || fmode;
  if (s.demo) { note(`演示环境不落地文件：${f.name}`); return; }
  try {
    if (k === "local") {
      await call("file_open", { path: f.path });
      note(`已播放：${f.name}`);
      return;
    }
    const r = await fetchRemoteToCache(f, s);
    if (!r.path) return;
    await call("file_open", { path: r.path });
    note(`已播放：${f.name}`);
  } catch (err) {
    pbHide();
    showAlert(`打不开 ${f.name}：${err}`);
  }
}

/* 双栏开关：两栏同显时，顶部那行只剩队列 / 更多 / 关闭，路径改由每列自己的列头承担。
   宽度随形态走（360 / 660），队列并排的位置也跟着这个变量退，避免和抽屉压在一起。 */
function applyDual(on, remember) {
  dual = !!on;
  const d = $("drawer");
  d.classList.toggle("dual", dual);
  document.documentElement.style.setProperty("--drawer-w", dual ? "640px" : "320px");
  if (remember) { try { localStorage.setItem(PANE_PREF, dual ? "dual" : "single"); } catch (_) {} }
  $("mode").hidden = dual;
  $("crumb").hidden = dual;
  $("pane-l-head").hidden = !dual;
  $("pane-r-head").hidden = !dual;
  $("pane-l").hidden = !dual && fmode !== "local";
  $("pane-r").hidden = !dual && fmode !== "remote";
  paintPaneSeg();
  paintPaneBtn();
  qQueueSit();
  if (remember && !dual) for (const b of $("mode").children) b.classList.toggle("on", b.dataset.m === fmode);
  if (!cur) return;
  if (dual) {
    ls(cur.cwd || cur.home || ".");
    lsLocal(cur.localDir || localCwd || null);
  } else {
    renderPane(fmode);
  }
  paintSel();
}

/* 抽屉「更多」里那行并排双栏跟着实际形态走：点亮 = 现在是两栏 */
function paintPaneBtn() {
  const btn = $("d-pane");
  if (!btn) return;
  btn.classList.toggle("on", dual);
  btn.setAttribute("aria-pressed", dual ? "true" : "false");
  btn.title = dual ? "现在是两栏 · 点了回到单栏" : "现在是单栏 · 点了并排看本机与远端";
}

/* 设置里那颗「文件面板」段器跟着实际状态走 */
function paintPaneSeg() {
  const seg = $("s-fmpane");
  if (!seg) return;
  for (const b of seg.children) b.classList.toggle("on", (b.dataset.v === "dual") === dual);
}

function setMode(m, path) {
  fmode = m;
  focusPane = m;
  const remote = m === "remote";
  for (const b of $("mode").children) b.classList.toggle("on", b.dataset.m === m);
  $("foot-note").hidden = true;
  if (!dual) {
    $("pane-l").hidden = m !== "local";
    $("pane-r").hidden = m !== "remote";
  }
  paintSel();
  paintFav();
  if (!cur) return;
  if (remote) ls(path || cur.cwd || cur.home || ".");
  // 本机栏优先落在「这台机器的下载落点」：刚下过东西，切过来就该看见那些文件
  else lsLocal(cur.localDir || localCwd || null);
}

function parentDir(p) {
  const t = String(p || "").replace(/[\\/]+$/, "");
  if (/^[A-Za-z]:$/.test(t) || !t) return t || "\\";
  const i = Math.max(t.lastIndexOf("/"), t.lastIndexOf("\\"));
  if (i < 0) return t;
  if (i === 2 && /^[A-Za-z]:/.test(t)) return t.slice(0, 3);
  return t.slice(0, i) || "/";
}

function parent(p) {
  const t = String(p).replace(/\/+$/, "");
  const i = t.lastIndexOf("/");
  return i <= 0 ? "/" : t.slice(0, i);
}
function size(n) {
  if (!n) return "0";
  const u = ["B", "K", "M", "G"]; let i = 0, v = n;
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  return `${v < 10 && i ? v.toFixed(1) : Math.round(v)}${u[i]}`;
}

/* ---------- 传输队列：并发 / 总限速 / 单任务暂停 / 取消剩余 ---------- */
// 后端有两把闸：sftp_set_rate（会话级总限速，0 = 不限）与 sftp_cancel（整会话取消）。
// 单任务暂停走 sftp_pause_job：只冻住这一条，SFTP 在 32 KB 分片边界停；
// SCP 没有中途暂停，只能停在这份文件的边界上。

const Q_PREF = "portio.queue.pref.v1";
// 单条上限的档位与上面的会话合计同数，不另造数值；0 = 跟随（只受会话合计约束）
const Q_CAPS = [0, 1048576, 5242880, 10485760];
const qCapLabel = (v) => (v ? `≤${Math.round(v / 1048576)}M` : "跟随");
const q = { jobs: [], seq: 1, group: 0, conc: 2, rate: 0, paused: false, stopAll: false, caps: {}, batch: false };
const qJobKey = (j) => `q-${j.sid}-${j.uid}`;
// 单条上限的记忆键：跨应用重启要能对上「同一条」，所以不能用 sid / uid，
// 用方向 + 站点 + 源 + 落点（上传按 base/名字，下载按远端路径 + 指定落点）
const Q_CAPS_MAX = 60;
function qCapKey(j) {
  const s = S.get(j.sid);
  const site = s && s.t ? `${s.t.host}:${s.t.port || 22}:${s.t.user}` : (j.sname || "");
  const base = j.dir === "up" ? String(j.base || "").replace(/\/+$/, "") : "";
  const to = j.dir === "down" ? (j.to || "default") : "";
  return `${j.dir}|${site}|${base}|${j.from}|${j.name}|${j.isDir ? "d" : "f"}|${to}`;
}

function qPrefRead() {
  try {
    const p = JSON.parse(localStorage.getItem(Q_PREF) || "{}") || {};
    if ([1, 2, 4].includes(p.conc)) q.conc = p.conc;
    if ([0, 1048576, 5242880, 10485760].includes(p.rate)) q.rate = p.rate;
    // caps：记过上限的那些「同一条」；坏值（不在档位里 / 0）直接丢，只留最近的 60 条
    q.caps = {};
    if (p.caps && typeof p.caps === "object") {
      for (const [k, v] of Object.entries(p.caps)) {
        if (typeof k !== "string" || !k || k.length > 400) continue;
        const n = Number(v);
        if (!Q_CAPS.includes(n) || !n) continue;
        q.caps[k] = n;
      }
      const keys = Object.keys(q.caps);
      while (keys.length > Q_CAPS_MAX) delete q.caps[keys.shift()];
    }
  } catch (_) {}
}
qPrefRead();
function qPrefWrite() {
  try { localStorage.setItem(Q_PREF, JSON.stringify({ conc: q.conc, rate: q.rate, caps: q.caps })); } catch (_) {}
}
// 记/撤这一条的上限：撤档（跟随）就把键删掉，不留 0，免得桶越攒越多
function qCapRemember(j, v) {
  const k = qCapKey(j);
  delete q.caps[k];
  if (v) q.caps[k] = v;
  const keys = Object.keys(q.caps);
  while (keys.length > Q_CAPS_MAX) delete q.caps[keys.shift()];
  qPrefWrite();
}

// 队列也要活过重启：关掉应用、下次开还在，连回那台就接着传。
//
// 只落「没传完的」：排队 / 传输中 / 已暂停 / 待续。完成、失败、取消一概不落——
// 那三种是结论，不该在下次开机时又冒出来。
//
// 认领规则（重启后凭什么认定是"同一条"）：站点 host:port:user + 方向 + 源 + 落点 + 名字。
// 同一条只认一次；站点对不上就停在「待续」，不替用户悄悄建连接——口令与私钥不在磁盘上，
// 静默连一台机器比丢一条队列危险得多。
const Q_JOBS = "portio.queue.jobs.v1";
const Q_JOBS_MAX = 60;
const qSite = (t) => `${t.host}:${t.port || 22}:${t.user}`;
const qJobSite = (j) => {
  if (j.site) return j.site;
  const s = S.get(j.sid);
  return s && s.t ? qSite(s.t) : "";
};
const qSiteOf = (t) => (t && t.host ? { name: t.name || "", host: t.host, port: t.port || 22, user: t.user } : null);
const qWait = () => q.jobs.filter((j) => j.state === "wait");

let qSaveTimer = 0;
function qJobsSaveSoon() {
  if (qSaveTimer) return;
  qSaveTimer = setTimeout(() => { qSaveTimer = 0; qJobsSave(); }, 400);
}
function qJobsSave() {
  try {
    const rows = [];
    for (const j of q.jobs) {
      if (j.state !== "queue" && j.state !== "run" && j.state !== "paused" && j.state !== "wait") continue;
      rows.push({
        dir: j.dir, name: j.name, from: j.from, base: j.base || "", to: j.to || "",
        isDir: !!j.isDir, size: j.size || 0, done: j.done || 0, cap: j.cap || 0,
        group: j.group || 0, queuedAt: j.queuedAt || 0, sname: j.sname || "",
        site: qJobSite(j),
        t: j.t || qSiteOf((S.get(j.sid) || {}).t),
      });
    }
    // 只留最近 60 条：这条队列是"没传完的清单"，不是历史
    localStorage.setItem(Q_JOBS, JSON.stringify({ v: 1, at: Date.now(), jobs: rows.slice(-Q_JOBS_MAX) }));
  } catch (_) {}
}

/** 读回上次没传完的队列：一律先进「待续」，连回对应站点才真正排队（见 qResumeSite）。 */
function qJobsRead() {
  let p = null;
  try { p = JSON.parse(localStorage.getItem(Q_JOBS) || "null"); } catch (_) {}
  if (!p || !Array.isArray(p.jobs)) return 0;
  const seen = new Set();
  const back = [];
  for (const r of p.jobs.slice(-Q_JOBS_MAX)) {
    if (!r || typeof r !== "object") continue;
    if (r.dir !== "up" && r.dir !== "down") continue;
    if (!r.name || !r.from || !r.site) continue;
    const k = `${r.dir}|${r.site}|${r.base || ""}|${r.from}|${r.name}`;
    if (seen.has(k)) continue;
    seen.add(k);
    const size = Number(r.size) || 0;
    back.push({
      uid: q.seq++, sid: 0, sname: String(r.sname || r.site),
      dir: r.dir, isDir: !!r.isDir, name: String(r.name), from: String(r.from),
      base: String(r.base || ""), to: String(r.to || ""), then: null,
      size, done: Math.min(Number(r.done) || 0, size || Number(r.done) || 0), total: size,
      state: "wait", err: "", group: 0, started: 0, pausedRun: false,
      queuedAt: Date.now(), rate: 0, avg: 0, samples: [],
      cap: Q_CAPS.includes(Number(r.cap)) ? Number(r.cap) : 0,
      site: String(r.site), t: qSiteOf(r.t), restored: true,
    });
  }
  if (!back.length) return 0;
  // 待续的排在最前：开机第一眼就该看见"上次还有东西没传完"
  q.jobs = back.concat(q.jobs.filter((x) => x.state !== "wait"));
  return back.length;
}

/** 开机那一下：读回上次没传完的队列，画出来，并说一句。 */
function qRestoreBoot() {
  const n = qJobsRead();
  if (n) {
    qPaint();
    note(`上次有 ${n} 条没传完：连回那台就接着传`);
  }
  return n;
}

/** 落盘那几行原样交出去（e2e 用它核"写进去的到底是什么"）。 */
function qSavedRows() {
  try {
    const p = JSON.parse(localStorage.getItem(Q_JOBS) || "null");
    return p && Array.isArray(p.jobs) ? p.jobs.map((r) => ({
      dir: r.dir, name: r.name, from: r.from, site: r.site, done: r.done, size: r.size,
      cap: r.cap, t: r.t ? `${r.t.user}@${r.t.host}:${r.t.port}` : "",
    })) : [];
  } catch (_) { return []; }
}

/** 连回一台之后把它的待续条目放回队列；返回放回去几条。 */
function qResumeSite(s) {
  if (!s || s.demo || !s.t) return 0;
  const site = qSite(s.t);
  const hit = q.jobs.filter((j) => j.state === "wait" && qJobSite(j) === site);
  if (!hit.length) return 0;
  for (const j of hit) {
    j.sid = s.id;
    j.state = "queue";
    j.err = "";
    j.queuedAt = Date.now();
    j.samples = [];
    j.rate = 0;
  }
  qPaint();
  qJobsSaveSoon();
  note(`连回 ${s.t.name || site}：上次没传完的 ${hit.length} 条接着传`);
  qPump();
  return hit.length;
}

/** 行尾「续传」：这台已经连着就立刻排队；没连着就拿记住的站点把连接框填好，不静默连接。 */
function qResumeRow(j) {
  if (!j || j.state !== "wait") return;
  const live = [...S.values()].find((x) => x.state !== "closed" && x.t && qSite(x.t) === qJobSite(j));
  if (live) { qResumeSite(live); return; }
  if (!j.t || !j.t.host) { showAlert("这条没记住站点，连回原站点后会自动接着传"); return; }
  hideAlert();
  ask({ ...j.t, keyfile: "" });
}

const qActive = () => q.jobs.filter((j) => j.state === "queue" || j.state === "run" || j.state === "paused");
const qRunning = () => q.jobs.filter((j) => j.state === "run");
// 暂停中的「已开跑」那条还占着一条 SFTP 通道与一个并发位；排队时按的暂停不占位
const qOccupied = () => q.jobs.filter((j) => j.state === "run" || (j.state === "paused" && j.pausedRun));

function qAdd(spec) {
  const s = S.get(spec.sid);
  if (!s) return 0;
  const j = {
    uid: q.seq++, sid: spec.sid, sname: s.t.name || `${s.t.user}@${s.t.host}`,
    dir: spec.dir, isDir: !!spec.isDir, name: spec.name,
    from: spec.from, base: spec.base || "",
    // to = 调用方指定的下载落点父目录（比较面板用自己填的那一侧）；不传就走会话默认下载目录。
    // then = 收尾钩子（比较面板用它对齐时间、重扫、摘置灰）——这两颗字段不放进来，调用方传了也等于没传。
    to: spec.to || "", then: spec.then || null,
    size: Number(spec.size) || 0, done: 0, total: Number(spec.size) || 0,
    state: "queue", err: "", group: spec.group || 0, started: 0, pausedRun: false,
    // 排队时刻：小文件优先时用它算「等了多久」，等满 Q_FAIR_WAIT 就按原顺序放行（见 qPick）
    queuedAt: Date.now(),
    // 速率样本：[时刻, 已传字节]，只留最近 2 秒那几段（见 qTick）
    rate: 0, avg: 0, samples: [],
    // cap = 这一条的上限（0 = 跟随，只受会话合计约束）；排队时只记着，开跑时随 bps 带给后端
    // 调用方没显式给 cap 时，先查这张表里记过的「同一条」——关应用再传同一份还记得
    cap: 0,
    // 站点身份要跟任务一起活过重启：重启后没有会话，只能靠它认出"这是哪台"
    site: qSite(s.t), t: qSiteOf(s.t), restored: false,
  };
  j.cap = spec.cap === undefined ? (q.caps[qCapKey(j)] || 0) : (Number(spec.cap) || 0);
  q.jobs.push(j);
  // 队列只留最近 60 条已完成，跑长活时不至于越攒越重
  const doneRows = q.jobs.filter((x) => x.state !== "queue" && x.state !== "run");
  if (doneRows.length > 60) {
    const drop = new Set(doneRows.slice(0, doneRows.length - 60).map((x) => x.uid));
    q.jobs = q.jobs.filter((x) => !drop.has(x.uid));
  }
  q.stopAll = false;
  qPaint();
  qJobsSaveSoon();
  // 整批入队时先别派活：要等一批都进来之后，才看得见哪条最小（见 uploadMany / downloadMany）。
  if (!q.batch) qPump();
  return j.uid;
}

// 挑下一条：先把「方向保底」照顾好，再在同方向里让小文件先走。
//
// 方向保底：只要「一个方向一条都没在跑、另一个方向在跑」，就先给空着的方向挑它最前面的那条。
// 上传与下载各保底一条通道，否则两条上传排在前头，下载就得等它们都跑完；
// 同一 SSH 连接本来挂得下多条 SFTP 子系统通道（见 sessions.rs 每条传输单开通道），同时跑不互相等。
//
// 小文件先走：并发位一空出来，如果队列里躺着一堆 8 MB 和一堆几十 KB，按加入顺序派活等于
// 让几十 KB 的那几条排在几个 8 MB 后面少则几秒多则几分钟——用户点完一批、眼见小文件不动，
// 只会以为卡住了。所以同方向里挑「已知大小最小的那条」，同大小仍按加入顺序（稳定）。
// 未知大小（0，目录任务常见）不参与优先，只按原顺序兜底。
//
// 防饿：只按大小排，大的会被后来的小文件一直插队。等满 Q_FAIR_WAIT 的老条目直接按原顺序放行。
// 排队的暂停语义一个字没动——它仍挡在自己那个位置，后面的一律不越过。
const Q_FAIR_WAIT = 8000;
let qFairWait = Q_FAIR_WAIT;

function qPick(dir) {
  const now = Date.now();
  const cand = [];
  for (const x of q.jobs) {
    if (x.dir !== dir) continue;
    if (x.state === "paused" && !x.pausedRun) break; // 排队暂停挡住后面，跟原来一样
    if (x.state === "queue") cand.push(x);
  }
  if (!cand.length) return null;
  const oldest = cand[0];
  if (now - oldest.queuedAt >= qFairWait) return oldest;
  let best = null;
  for (const x of cand) {
    if (!(x.size > 0)) continue;
    if (!best || x.size < best.size) best = x;
  }
  return best || oldest;
}

function qNext() {
  const head = q.jobs.find((x) => x.state === "queue" || (x.state === "paused" && !x.pausedRun));
  if (!head || head.state !== "queue") return null;
  let dir = head.dir;
  const run = qOccupied();
  if (run.length) {
    const ups = run.filter((x) => x.dir === "up").length;
    const idle = dir === "up" ? run.length - ups === 0 : ups === 0;
    if (idle) {
      const peer = q.jobs.find((x) => x.state === "queue" && x.dir !== dir);
      if (peer) dir = peer.dir;
    }
  }
  return qPick(dir);
}

function qPump() {
  if (q.paused || q.stopAll) return;
  while (qOccupied().length < q.conc) {
    const j = qNext();
    if (!j) break;
    qRun(j);
  }
}

/** 传完核对：本地与远端各算一份 sha256 再比。
 *  失败不改传输结论（字节已经落好了、落点没错），只在行里给结论——把「传」和「核」两件事分开报。 */
async function qVerify(j, local, remote, direction) {
  j.vfying = true;
  qPaint();
  try {
    const r = await call("verify_transfer", { id: j.sid, local, remote, direction });
    j.vfy = r && typeof r === "object" ? r : { ok: null, note: "后端没有回结论" };
  } catch (err) {
    j.vfy = { ok: null, note: String(err) };
  }
  j.vfying = false;
  qPaint();
  qSyncProg();
}

async function qRun(j) {
  // 重入闸：qPump 里 qRun 是异步起的，开跑前若还要 await（比如现取下载落点），
  // 状态还停在 queue，下一圈可能把同一条再起一遍 —— 同一份文件两条通道同时写，进度与落盘都会乱。
  if (j.busy) return;
  j.busy = true;
  const s = S.get(j.sid);
  // 早退分支也要走收尾钩子：比较行靠它摘掉「正在传」的置灰，否则一行失败后按钮永远点不动
  const doneHook = async () => { if (j.then) { try { await j.then(j); } catch (_) {} } };
  if (!s || (s.state === "closed" && !s.demo)) {
    j.state = "fail"; j.err = "会话已断开";
    qPaint(); qSyncProg(); qAfter(j); qPump();
    await doneHook();
    j.busy = false;
    return;
  }
  if (j.dir === "down" && !j.to && !s.demo && !s.localDir) {
    s.localDir = await localRoot(s.t);
    if (!s.localDir) {
      j.state = "fail"; j.err = "没有下载落点";
      qPaint(); qSyncProg(); qAfter(j); qPump();
      await doneHook();
      j.busy = false;
      return;
    }
  }
  j.state = "run"; j.started = Date.now(); j.pausedRun = false;
  qPaint(); qSyncProg(); qJobsSaveSoon();
  try {
    if (s.demo) {
      // 演示态：分成几拍把进度走完，截图与录屏才有东西看
      for (let p = 20; p <= 100; p += 20) {
        await new Promise((r) => setTimeout(r, 110));
        j.done = Math.round((j.size || 1024) * p / 100);
        j.total = j.size || 1024;
        qPaint(); qSyncProg();
      }
      j.state = "done";
    } else if (j.dir === "down") {
      // to = 调用方指定的落点父目录（比较面板用自己填的那一侧）；没给才用会话默认下载目录
      const base = j.to || s.localDir;
      const local = j.isDir ? base : joinLocal(base, j.name);
      await call(j.isDir ? "sftp_download_dir" : "sftp_download", { id: s.id, job: qJobKey(j), remote: j.from, local, bps: j.cap || 0 });
      j.state = "done";
      if (!j.isDir && verifyPref()) await qVerify(j, local, j.from, "download");
    } else {
      const remote = j.isDir ? j.base : joinRemote(j.base, j.name);
      await call(j.isDir ? "sftp_upload_dir" : "sftp_upload", { id: s.id, job: qJobKey(j), local: j.from, remote, bps: j.cap || 0 });
      j.state = "done";
      if (!j.isDir && verifyPref()) await qVerify(j, j.from, remote, "upload");
    }
    j.done = j.total || j.size || 0;
  } catch (err) {
    const msg = String(err);
    if (q.stopAll || msg.includes("已取消")) { j.state = "cancel"; j.err = "已取消"; }
    // 掉线不是这条任务的结论：链路没了就先退回「待续」，连回来接着传。
    // 判据是会话自己说断了（不是这条文件出错），所以不会把真失败也吞成待续。
    else if (s.state === "closed" || msg.includes("session closed") || msg.includes("连接已断开")) {
      j.state = "wait"; j.err = ""; j.rate = 0;
    } else { j.state = "fail"; j.err = msg; }
  }
  qPaint(); qSyncProg(); qAfter(j); qPump();
  // 掉线退回「待续」之后要有人把它捡回来：链路还断着就等 connect() 里的 qResumeSite；
  // 可要是自动重连跑得比这条报错快（常见：重连 80ms 就成，传输请求要 10 秒才超时），
  // 那个「连上了」的时点已经过去，再没人叫它。这里补一次，且每代会话只补一次，避免自激。
  if (j.state === "wait") {
    const live = [...S.values()].find((x) => x.state !== "closed" && x.t && qSite(x.t) === qJobSite(j));
    if (live && j.reSid !== live.id) {
      j.reSid = live.id; j.sid = live.id;
      setTimeout(() => { if (j.state === "wait") qResumeSite(live); }, 300);
    }
  }
  // 调用方的收尾钩子（比较面板用它重扫、摘掉「正在传」的置灰）
  await doneHook();
  // 完成行留一个「均速」：队列关掉再看，实时速率已经没有意义，平均才是这条的结论
  if (j.state === "done" && j.started && j.done) {
    const sec = (Date.now() - j.started) / 1000;
    if (sec >= 0.2) j.avg = j.done / sec;
  }
  j.rate = 0;
  j.busy = false;
  qPaint();
}

// 一组跑完才说话：中途每份都弹一句会把脚注刷成流水账
function qAfter(j) {
  const still = q.jobs.some((x) => x.group && x.group === j.group && (x.state === "queue" || x.state === "run" || x.state === "paused"));
  if (!qActive().length) q.stopAll = false;
  if (still) return;
  const g = j.group ? q.jobs.filter((x) => x.group === j.group) : [j];
  const ok = g.filter((x) => x.state === "done").length;
  const bad = g.filter((x) => x.state === "fail").length;
  const stop = g.filter((x) => x.state === "cancel").length;
  const verb = j.dir === "down" ? "下载" : "上传";
  if (g.length > 1) {
    if (bad) note(`${verb}完成 ${ok}/${g.length}，${bad} 项失败`, j.dir === "down" ? S.get(j.sid)?.localDir : undefined);
    else if (stop) note(`${verb}已取消：完成 ${ok}/${g.length}，取消 ${stop}`);
    else note(`${verb}完成 ${ok}/${g.length} 项`, j.dir === "down" ? S.get(j.sid)?.localDir : undefined);
  } else if (j.state === "fail") {
    showAlert(`${verb} ${j.name} 失败：${j.err}`);
  } else if (j.state === "cancel") {
    note("已取消这次传输");
  } else if (j.state === "done" && !j.group) {
    note(`${j.name} 已${verb}`);
  }
  // 一组跑完、队列空了才推一条系统通知：中途每条都推就是刷屏（和脚注同一套判据）。
  if (!qActive().length) {
    const total = g.length;
    const badN = g.filter((x) => x.state !== "done").length;
    notifEmit(
      verb === "下载" ? "下载完成" : "上传完成",
      badN ? `${total} 项里 ${total - badN} 项传完，${badN} 项没成` : `${total} 项已传完`,
      "queue",
    );
  }
  qJobsSaveSoon();
  // 落点变了就刷新，不用用户自己按 F5
  const s = S.get(j.sid);
  if (s && s === cur) {
    if (j.dir === "down" && fmode === "local" && localCwd === s.localDir) lsLocal(localCwd);
    if (j.dir === "up" && fmode === "remote" && (s.cwd || s.home || "/") === j.base) ls(j.base);
  }
}

async function qApplyRate() {
  for (const s of S.values()) {
    if (!s.id || s.demo) continue;
    try { await call("sftp_set_rate", { id: s.id, bps: q.rate }); } catch (_) {}
  }
}

function qSyncProg() {
  for (const s of S.values()) {
    const run = q.jobs.filter((j) => j.sid === s.id && (j.state === "run" || j.state === "paused"));
    if (!run.length) { if (s.xfer != null) setProg(s, null); continue; }
    const tot = run.reduce((a, j) => a + (j.total || 0), 0);
    const done = run.reduce((a, j) => a + (j.done || 0), 0);
    setProg(s, tot ? Math.max(1, Math.min(99, Math.round(done / tot * 100))) : 50);
  }
}

function qPct(j) {
  if (j.state === "done") return 100;
  if (!j.total) return j.state === "run" ? 0 : 0;
  return Math.max(0, Math.min(100, Math.round((j.done / j.total) * 100)));
}

const Q_STATE = { queue: "等待", run: "传输中", paused: "已暂停", wait: "待续", done: "完成", fail: "失败", cancel: "取消" };

// 速率只从传输事件推：后端 64 KB 一条事件，慢链路上相邻两条能隔好几秒。
// 拿相邻两帧相除会一会儿掉到 0、一会儿又爆表，所以取最近 2 秒窗口的两端来算；
// 窗口里样本太少（刚开跑或链路极慢）就沿用上一次估值，不清零。
// 光拉长窗口还不够：事件会成串到达（一次 flush 连着几条），窗口两端跨过的
// 数据量跟时间不是线性的，单次估值能冲到真实值的两三倍，所以再叠一层平滑。
function qTick(j, done) {
  const now = performance.now();
  const s = j.samples;
  s.push([now, done]);
  while (s.length > 3 && now - s[0][0] > 2000) s.shift();
  const [t0, d0] = s[0];
  const dt = (now - t0) / 1000;
  if (dt >= 0.8 && done > d0) {
    const r = (done - d0) / dt;
    j.rate = j.rate > 0 ? j.rate + (r - j.rate) * 0.55 : r;
  }
}

function qEta(sec) {
  const r = Math.max(1, Math.round(sec));
  if (r < 60) return `${r} 秒`;
  const m = Math.floor(r / 60);
  if (m < 60) return r % 60 ? `${m} 分 ${r % 60} 秒` : `${m} 分`;
  return `${Math.floor(m / 60)} 小时 ${m % 60} 分`;
}

// 速率单独占右栏（宽度 72），不再挂在进度那句尾巴上：
// 抽屉里进度那句本来就挤（站点 · 已传/总共 · 百分比），再往后接速率，
// 到 12% 就被 ellipsis 吃掉了——功能做了但看不见，等于没做。
function qRateCell(j) {
  if (j.state === "run" && j.rate > 0) {
    const eta = j.total > j.done ? `剩 ${qEta((j.total - j.done) / j.rate)}` : "";
    return `<b>${size(j.rate)}/s</b>${eta ? `<i>${eta}</i>` : ""}`;
  }
  if (j.state === "done" && j.avg > 0) return `<i>均 ${size(j.avg)}/s</i>`;
  return "";
}
const qRateNow = () => qRunning().reduce((a, j) => a + (j.rate || 0), 0);

// 头部那行字：几条同时跑时，单看行内速率读不出「这台机器一共吃了多少带宽」
function qHeadPaint() {
  const act = qActive().length;
  const run = qRunning().length, queued = q.jobs.filter((j) => j.state === "queue").length;
  const paused = q.jobs.filter((j) => j.state === "paused").length;
  const rsum = qRateNow();
  // 待续不是"空闲"：没在传，但也还没传完，头部必须说出来
  const wait = qWait().length;
  $("q-sum").textContent = act
    ? (q.paused ? `队列暂停 · 剩 ${act} 项` : `${run} 进行 / ${paused} 暂停 / ${queued} 等待${rsum > 0 ? ` · 合计 ${size(rsum)}/s` : ""}`)
    : wait
    ? `待续 ${wait} 项 · 连回那台就接着传`
    : "空闲";
}

// 速率只随事件变，不随状态变：不动一下，行内与头部的数字就停在最后一次状态变化那一刻
// （截图里就出现过「头部只有 2 进行 / 0 暂停 / 0 等待、行内却已经 512K/s」的错位）。
// 每 500 ms 只改这两处文本，不重建行——重建会打断焦点、把正开着的小菜单关掉。
let qLive = 0;
function qLiveArm() {
  const need = qRunning().length > 0;
  if (need && !qLive) {
    qLive = setInterval(() => {
      if (!qRunning().length) { clearInterval(qLive); qLive = 0; qHeadPaint(); return; }
      qLivePaint();
    }, 500);
  } else if (!need && qLive) {
    clearInterval(qLive); qLive = 0;
  }
}
function qLivePaint() {
  const byUid = new Map(q.jobs.map((j) => [String(j.uid), j]));
  for (const li of $("q-list").children) {
    const j = byUid.get(li.dataset.uid);
    const cell = li.querySelector(".q-spd");
    if (j && cell) cell.innerHTML = qRateCell(j);
  }
  qHeadPaint();
}

/** 核对结论的两种说法：行里一句短的，title 里一句带摘要的。 */
function qVfyText(j) {
  if (!j.vfy) {
    return j.vfying ? { short: "核对中…", detail: "正在算两端 sha256" } : null;
  }
  if (j.vfy.ok === true) return { short: "已核对", detail: `sha256 一致（${j.vfy.alg || "sha256"}）` };
  if (j.vfy.ok === false) {
    return {
      short: "内容不一致",
      detail: `sha256 不一致：本机 ${String(j.vfy.local_hex || "").slice(0, 12)}…，远端 ${String(j.vfy.remote_hex || "").slice(0, 12)}…（重传一次）`,
    };
  }
  return { short: "未核对", detail: `未核对：${j.vfy.note || "远端没有能算 sha256 的工具"}` };
}

function qPaint() {
  const act = qActive().length;
  const wait = qWait().length;
  const badge = $("q-badge");
  badge.hidden = !(act + wait);
  badge.textContent = act + wait > 99 ? "99+" : String(act + wait);
  $("d-queue").dataset.active = act + wait ? "1" : "0";
  qHeadPaint();
  $("q-pause").textContent = q.paused ? "继续" : "暂停";
  $("q-pause").disabled = !act && !q.paused;
  $("q-cancel").disabled = !(act + wait);
  $("q-clear").disabled = !q.jobs.some((j) => j.state === "done" || j.state === "fail" || j.state === "cancel");
  for (const b of $("q-conc").children) b.classList.toggle("on", Number(b.dataset.v) === q.conc);
  for (const b of $("q-rate").children) b.classList.toggle("on", Number(b.dataset.v) === q.rate);

  const ul = $("q-list");
  // 一条都没在跑时收起速率列：那不是"留白"，是 72px 的死空位（见 .q-list.q-nospd）
  ul.classList.toggle("q-nospd", !qRunning().length);
  ul.textContent = "";
  if (!q.jobs.length) {
    const li = document.createElement("li");
    li.className = "q-empty";
    li.textContent = "队列是空的：下载或上传会排在这里。";
    ul.append(li);
    qLiveArm();
    return;
  }
  for (const j of q.jobs.slice().reverse()) {
    const li = document.createElement("li");
    li.className = "q-row";
    li.dataset.s = j.state;
    li.dataset.uid = String(j.uid);
    // 站点名不进副行：抽屉这个宽度（约 590）里副行只放得下「已传 / 总共 · 百分比」，
    // 站点名一挤，进度整段就被省略号吃掉（上一版就是这样）。站点名挂 title，鼠标停就知道。
    li.title = j.err ? `${j.sname} · ${j.err}` : j.sname;
    const pct = qPct(j);
    const active = j.state === "queue" || j.state === "run" || j.state === "paused";
    // 待续行不给暂停：它还没开跑；行尾那颗是「续传」——连着就排队，没连着把连接框填好
    const act = j.state === "wait"
      ? `<button class="q-act q-resume" type="button" data-uid="${j.uid}" title="连回 ${esc(j.t ? (j.t.name || j.t.host) : "原站点")} 后接着传">续传</button>`
      : active
      ? `<button class="q-act" type="button" data-uid="${j.uid}" title="${j.state === "paused" ? "继续这一条" : "暂停这一条"}">${j.state === "paused" ? "继续" : "暂停"}</button>`
      : qHasPart(j)
      ? `<button class="q-act q-part" type="button" data-uid="${j.uid}" title="清掉 ${esc(qPartOf(j).path)}（上次没传完的半截文件）">清半截</button>`
      : `<span class="q-act" aria-hidden="true"></span>`;
    // 核对结论只加在「传完之后」：一致、不一致、没法核对三句话，不占新的一行
    const vf = qVfyText(j);
    if (vf) {
      if (j.vfy) li.dataset.vfy = j.vfy.ok === true ? "ok" : j.vfy.ok === false ? "bad" : "none";
      li.title = `${li.title} · ${vf.detail}`;
    }
    li.innerHTML = `<span class="q-dir">${j.dir === "up" ? "↑" : "↓"}</span>
      <span class="q-main"><span class="q-name">${esc(j.name)}${j.isDir ? "/" : ""}</span>
      <span class="q-sub">${j.state === "wait"
        ? (j.total ? `${size(j.done)} / ${size(j.total)} · 上次停在这里` : "上次没传完")
        : (j.total ? `${size(j.done)} / ${size(j.total)} · ${pct}%` : (j.err ? esc(j.err) : "大小未知"))}${j.state !== "wait" && qHasPart(j) ? " · 半截 " + size(j.done) : ""}${vf ? ` · ${vf.short}` : ""}</span>
      <span class="q-bar"><i style="width:${pct}%"></i></span></span>
      <span class="q-spd">${qRateCell(j)}</span>
      <button class="q-capbtn${j.cap ? " on" : ""}" type="button" data-uid="${j.uid}" title="这一条的上限（头部「限速」那行是同一会话的合计，两道串联取更紧的）">${qCapLabel(j.cap)}</button>
      <span class="q-state" data-s="${j.state}">${Q_STATE[j.state] || ""}</span>
      ${act}`;
    ul.append(li);
  }
  qLiveArm();
}

function openQueue() {
  const q = $("queue");
  if (q.hidden) { qPaint(); q.hidden = false; }
  qQueueSit();
  $("q-close").focus();
}
function closeQueue() { qCapClose(); $("queue").hidden = true; }
// 队列是右侧栏：抽屉开着就挨在抽屉左边站，抽屉收起就贴右边框
function qQueueSit() {
  const open = !$("drawer").hidden;
  // 双栏抽屉 660：队列再并排就把终端挤到 100 px，没法用。
  // 这时队列改成贴在窗口右缘、盖在抽屉上（看完就关），终端宽度不动。
  const over = open && dual;
  $("queue").classList.toggle("beside-drawer", open && !over);
  $("queue").classList.toggle("over-drawer", over);
}
function closeQueue() { qCapClose(); $("queue").hidden = true; }

function qSetConc(n) {
  q.conc = n;
  qPrefWrite();
  qPaint();
  qPump();
}

function qTogglePause() {
  if (!q.paused && !qActive().length) return;
  q.paused = !q.paused;
  if (!q.paused) { q.stopAll = false; qPump(); }
  qPaint();
}

// 单条上限的小菜单：挂在行内那颗「跟随 / ≤1M」按钮下面
let qCapFor = 0;
function qCapOpen(btn, j) {
  const box = $("q-capmenu");
  box.textContent = "";
  qCapFor = j.uid;
  for (const v of Q_CAPS) {
    const b = document.createElement("button");
    b.type = "button";
    b.dataset.v = String(v);
    b.innerHTML = `<span>${v ? `${qCapLabel(v)}/s` : "跟随会话"}</span>${v === j.cap ? `<span class="kbd">当前</span>` : ""}`;
    box.append(b);
  }
  box.style.left = "0px";
  box.style.top = "0px";
  box.style.right = "auto";
  box.hidden = false;
  const r = box.getBoundingClientRect();
  const br = btn.getBoundingClientRect();
  box.style.left = Math.max(8, Math.min(br.right - r.width, window.innerWidth - r.width - 8)) + "px";
  box.style.top = Math.max(8, Math.min(br.bottom + 4, window.innerHeight - r.height - 8)) + "px";
}
function qCapClose() { $("q-capmenu").hidden = true; qCapFor = 0; }

// 排队中的只记值，开跑时随 bps 带下去；正在跑的立刻调后端，失败就把显示值退回去
async function qSetJobCap(j, v) {
  if (!j || v === j.cap) return;
  const was = j.cap;
  j.cap = v;
  // 先记档：排队中的那条不碰后端，但这一档要活过重启
  qCapRemember(j, v);
  qPaint();
  const s = S.get(j.sid);
  const live = !s || s.demo ? false : (j.state === "run" || (j.state === "paused" && j.pausedRun));
  if (!live) return;
  const key = qJobKey(j);
  for (let i = 0; i < 2; i += 1) {
    try {
      if (await call("sftp_set_job_rate", { job: key, bps: v })) return;
    } catch (err) {
      j.cap = was; qCapRemember(j, was); qPaint();
      showAlert(`改 ${j.name} 的上限失败：${err}`);
      return;
    }
    if (i === 0) await new Promise((r) => setTimeout(r, 60));
  }
  j.cap = was; qCapRemember(j, was);
  qPaint();
  showAlert(`改 ${j.name} 的上限失败：这条传输已经结束`);
}

// 后端只改已经存在的门。命令刚发出时门可能还没建好，重试一次再判失败。
async function qSetJobPause(j, paused) {
  const key = qJobKey(j);
  for (let i = 0; i < 2; i += 1) {
    if (await call("sftp_pause_job", { job: key, paused })) return true;
    if (i === 0) await new Promise((r) => setTimeout(r, 60));
  }
  return false;
}

// 行尾的暂停只管这一条：排队中的先按住不启动，正在跑的让后端在分片边界冻住。
async function qToggleJob(j) {
  if (!j || (j.state !== "queue" && j.state !== "run" && j.state !== "paused")) return;
  if (j.state === "paused") {
    if (j.pausedRun) {
      let ok = false;
      try { ok = await qSetJobPause(j, false); }
      catch (err) { showAlert(`继续 ${j.name} 失败：${err}`); return; }
      if (!ok) {
        // 门已经收了，多半是后端刚好传完；回到运行态等 qRun 收尾，不再干等
        j.state = "run";
        j.pausedRun = false;
        qPaint();
        return;
      }
      j.state = "run";
    } else {
      j.state = "queue";
      // 继续排队算「重新入队」：否则它带着暂停前那一刻的 queuedAt 回来，
      // 一恢复就立刻满足「等满 8 秒」，把小文件优先那条规则绕过去。
      j.queuedAt = Date.now();
      qPump();
    }
    j.samples = []; j.rate = 0;
    j.pausedRun = false;
    qPaint();
    return;
  }
  const wasRun = j.state === "run";
  j.state = "paused";
  j.pausedRun = wasRun;
  // 冻住的那一刻把速率样本清掉：恢复后第一帧是两个相隔很久的点，拿它算会得出「0 KB/s」这种假读数
  j.samples = []; j.rate = 0;
  qPaint();
  if (!wasRun) return;
  let ok = false;
  try { ok = await qSetJobPause(j, true); }
  catch (err) {
    // 后端没接住就退回运行态，不能留一个假装冻住的进度条
    j.state = "run"; j.pausedRun = false; qPaint();
    showAlert(`暂停 ${j.name} 失败：${err}`);
    return;
  }
  if (!ok) {
    j.state = "run"; j.pausedRun = false; qPaint();
    showAlert(`暂停 ${j.name} 失败：这条传输已经结束`);
  }
}

// 半截文件（`.portio-part`）在哪儿：命名规则只有一份，在 crates/ssh/src/resume.rs，
// 本地与远端都是"原名后面接 .portio-part"。这里只复述这条规则，不另起花名。
const Q_PART = ".portio-part";
function qPartOf(j) {
  if (!j || j.isDir) return null;
  if (j.dir === "down") {
    const s = S.get(j.sid);
    const base = j.to || (s && s.localDir) || "";
    return base ? { side: "local", path: joinLocal(base, j.name) + Q_PART } : null;
  }
  return j.base ? { side: "remote", id: j.sid, path: joinRemote(j.base, j.name) + Q_PART } : null;
}
// 行尾「清半截」只给"已经停下、且停在中途"的行：失败、取消，且已传>0 未传完。
// 还在跑、还在等的行不出现——那时候半截文件是活着的，清掉等于把续传的底料扔掉。
function qHasPart(j) {
  if (j.state !== "fail" && j.state !== "cancel") return false;
  if (!(j.done > 0)) return false;
  if (j.size && j.done >= j.size) return false;
  return !!qPartOf(j);
}

function qCleanPart(j) {
  const p = qPartOf(j);
  if (!p) return toast("未找到该条目的半截文件位置");
  askConfirm({
    title: "清掉半截文件",
    message: p.path,
    note: "上次没传完留下的 .portio-part：清掉后这一条只能从头再传。删除后不可恢复，不进回收站。",
    okText: "清掉",
  }, async () => {
    try {
      if (p.side === "local") await call("local_remove", { path: p.path, isDir: false });
      else await call("sftp_remove", { id: p.id, path: p.path, isDir: false });
    } catch (err) {
      // 文件本来就不在，也算清干净了：用户要的结果是"别留着"，不是"必须删到东西"
      if (!/no such|not found|不存在|找不到/i.test(String(err))) throw err;
    }
    note(`已清掉 ${p.path}`);
    qPaint();
  });
}

async function qCancelRest() {
  if (!qActive().length && !qWait().length) return;
  q.stopAll = true;
  q.paused = false;
  // 待续的不在传，但「取消剩余」也得能一次清掉：否则重启后那几条永远钉在队列顶上
  for (const j of q.jobs) {
    if (j.state === "queue" || j.state === "wait" || (j.state === "paused" && !j.pausedRun)) j.state = "cancel";
  }
  qPaint(); qSyncProg();
  // 取消是结论：落盘跟着收，别让下次开机又把它们读成待续
  qJobsSaveSoon();
  // 正在传的那几条：逐条掐自己的闸（传完当前分片就停，不硬断通道），
  // 也不连累同会话里排队找取回播放的那一条
  for (const j of qOccupied()) {
    if (S.get(j.sid)?.demo) continue;
    try { await call("sftp_cancel_job", { job: qJobKey(j) }); } catch (_) {}
  }
  if (qOccupied().length) note("已取消队列：正在传的这份到文件边界停");
  qPump();
}

function qClearDone() {
  // 「待续」也是活的：它没传完，只是这台还没连回来，不能被"清除已完成"顺手抹掉
  q.jobs = q.jobs.filter((j) => j.state === "queue" || j.state === "run" || j.state === "wait");
  qPaint();
  qJobsSaveSoon();
}

// 测试口：单条限速直接指挥，不靠点坐标
window.__portioAlpha3 = {
  caps: () => Q_CAPS.slice(),
  label: (v) => qCapLabel(Number(v) || 0),
  keyOf: (uid) => {
    const j = q.jobs.find((x) => x.uid === Number(uid));
    return j ? qCapKey(j) : null;
  },
  remembered: () => Object.keys(q.caps).map((k) => ({ key: k, cap: q.caps[k] })),
  // 模拟重启后的读路径：把内存里那张表清掉，只从 localStorage 重建
  reread: () => { qPrefRead(); return { caps: Object.keys(q.caps).length }; },
  // 清空记忆表（e2e 起测前用：上一次跑留下的旧路径键不能混进来）
  forget: () => { q.caps = {}; qPrefWrite(); return 0; },
  // 分片字节数（0 = 默认 256 KB）：只给 e2e 在同一份二进制里换档位用，
  // 界面上没有入口，传输也不会读它做默认值。
  chunkSet: (n) => call("test_chunk_set", { bytes: Number(n) || 0 }),
  chunkGet: () => call("test_chunk_get"),
  // 读前取深度（0 = 默认 3）：同样只给 e2e 在同一份二进制里换档位
  prefetchSet: (n) => call("test_prefetch_set", { depth: Number(n) || 0 }),
  prefetchGet: () => call("test_prefetch_get"),
  jobs: () => q.jobs.map((j) => ({
    uid: j.uid, name: j.name, dir: j.dir, state: j.state, cap: j.cap, label: qCapLabel(j.cap),
    site: j.site || "", done: j.done || 0, size: j.size || 0,
  })),
  // 队列落盘：立即写一次、读回一份原始 JSON、模拟重启（清内存 + 只从 localStorage 重建）
  qSave: () => { qJobsSave(); return qSavedRows(); },
  qSaved: () => qSavedRows(),
  qForget: () => { try { localStorage.removeItem(Q_JOBS); } catch (_) {} return 0; },
  qRestore: () => { const n = qJobsRead(); qPaint(); return n; },
  qWait: () => qWait().map((j) => ({ uid: j.uid, name: j.name, dir: j.dir, site: j.site || "", done: j.done || 0 })),
  // 站点的会话 id（待续行要连的那台）；没连着给 0
  siteOf: (site) => {
    const s = [...S.values()].find((x) => x.state !== "closed" && x.t && qSite(x.t) === site);
    return s ? s.id : 0;
  },
  qResumeRow: (uid) => {
    const j = q.jobs.find((x) => x.uid === Number(uid));
    if (!j) return 0;
    qResumeRow(j);
    return j.state;
  },
  // 小文件优先的防饿阈值（毫秒）：只给 e2e 把「等满 8 秒」压到 0 来验原顺序那条分支，
  // 界面上没有入口，传 0 以外的非数就恢复默认。
  fairWait: (ms) => { qFairWait = Number(ms) >= 0 ? Number(ms) : Q_FAIR_WAIT; return qFairWait; },
  // 掉线自动重连：只给 e2e 拨退避间隔、读正在跑的那几条、手动停一条；界面上就是设置里的那个勾选框
  reconOn: (on) => saveSettings({ recon: !!on }).recon === true,
  reconWaits: (list) => {
    AR_WAIT = Array.isArray(list) && list.length ? list.map((n) => Math.max(0, Number(n) || 0)) : [1000, 2000, 4000, 8000, 16000];
    return AR_WAIT.slice();
  },
  recon: () => [...ars.values()].map((st) => ({ site: st.k, n: st.n, stopping: !!st.stop, name: arName(st) })),
  reconStop: (site) => {
    const st = [...ars.values()].find((x) => x.k === site) || [...ars.values()][0];
    if (!st) return 0;
    arStop(st, "");
    return 1;
  },
  // 传完核对：只给 e2e 拨开关与读结论，界面上就是设置里的那个勾选框
  verifyAfter: (on) => saveSettings({ verifyAfter: !!on }).verifyAfter === true,
  vfy: () => q.jobs.map((j) => ({
    name: j.name,
    state: j.state,
    ok: j.vfy ? j.vfy.ok : null,
    alg: j.vfy ? j.vfy.alg : "",
    note: j.vfy ? j.vfy.note : "",
    text: $("q-list") ? (qVfyText(j) || {}).short || "" : "",
  })),
  verifyNow: (local, remote, direction) => call("verify_transfer", { id: cur.id, local, remote, direction: direction || "upload" }),
  // 核对台账：读最近几条、按指定路径导出 CSV。导出不给路径时才开保存框，
  // e2e 走的是给路径那条分支——原生保存框没法在脚本里点。
  vfyLog: (limit) => call("verify_history", { limit: Number(limit) || 0 }),
  vfyExport: (target) => call("verify_export", { target: target || null }),
  // 最近记录列表本身：重画一次，并把画出来的行交回去（e2e 要对着台账逐条核）
  vfyPaint: () => vfyPaint(),
  vfyRows: () => [...document.querySelectorAll("#vfy-rows .vfy-row")].map((li) => ({
    ok: li.dataset.ok,
    text: [...li.children].map((c) => c.textContent).join(" | "),
    tip: li.title,
    brief: li.querySelector(".vfy-n").textContent,
    briefW: li.querySelector(".vfy-n").scrollWidth,
    briefBox: li.querySelector(".vfy-n").clientWidth,
  })),
  vfyEmpty: () => {
    const p = $("vfy-empty");
    return p ? { hidden: p.hidden, text: p.textContent } : null;
  },
  open: openQueue,
  set: (uid, v) => {
    const j = q.jobs.find((x) => x.uid === Number(uid));
    if (!j) return null;
    qSetJobCap(j, Number(v));
    return { cap: j.cap, label: qCapLabel(j.cap) };
  },
  menu: (uid) => {
    const j = q.jobs.find((x) => x.uid === Number(uid));
    if (!j) return null;
    const btn = $("q-list").querySelector(`.q-capbtn[data-uid="${j.uid}"]`);
    if (!btn) return null;
    qCapOpen(btn, j);
    return {
      hidden: $("q-capmenu").hidden,
      items: [...$("q-capmenu").querySelectorAll("button")].map((b) => ({ v: Number(b.dataset.v), text: b.textContent })),
      target: qCapFor,
    };
  },
  // 1.4.3-Alpha1 事件出应用：托盘与通知。
  // emit 走 force=true 只绕「窗口在前台就不发」这一条，开关（events）照样管着——
  // 否则「关掉通知」这条断言永远是绿的。
  evt: {
    ui: () => readUi(),
    setTray: (on) => { saveUi({ tray: !!on }); traySync(); bgPaint(); },
    setEvents: (on) => { saveUi({ events: !!on }); bgPaint(); },
    emit: (title, body, tag) => notifEmit(title, body, tag, true),
    last: () => call("notify_last"),
    clear: () => call("notify_clear"),
    tray: () => call("tray_state"),
    front: () => notifFront(),
    paint: () => bgPaint(),
  },
  // 1.4.4-Alpha1 标签名与工作区标签组：改名/建组/收组都只走界面上那几条路，
  // 这里只是把手换成参数，供 e2e 逐条对；界面入口是双击标签与标签右键。
  tabs: {
    list: () => [...S.values()].map((s) => ({
      sid: s.id, label: tabLabelOf(s), group: tabGroupOf(s), active: s === cur,
    })),
    bar: () => [...$("tabs").children].map((el) =>
      el.dataset.g ? { g: el.dataset.g, n: Number(el.querySelector(".gn")?.textContent || 0), collapsed: el.classList.contains("collapsed") }
        : el.dataset.pend ? { pend: el.dataset.pend, text: el.querySelector(".name")?.textContent || "", group: tabGroupOfKey((stripAll().list.find((x) => x.id === el.dataset.pend) || {}).key || "") }
          : { sid: Number(el.dataset.sid || 0), text: el.querySelector(".name")?.textContent || "" }
    ),
    rename: (sid, v) => {
      const s = [...S.values()].find((x) => x.id === Number(sid));
      if (!s) return null;
      tabRename(s, v);
      barSig = "";
      renderBar();
      return tabLabelOf(s);
    },
    enter: (sid) => {
      const s = [...S.values()].find((x) => x.id === Number(sid));
      if (!s) return null;
      tabEdit(s);
      return { editing: !!document.querySelector("#tabs .tab-edit"), editingSid: tabEditSid };
    },
    // 只按输入框里的键走与界面同一条路：Enter 提交 / Escape 撤销
    key: (key) => {
      const inp = document.querySelector("#tabs .tab-edit");
      if (!inp) return null;
      inp.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
      return { editing: !!document.querySelector("#tabs .tab-edit") };
    },
    type: (v) => {
      const inp = document.querySelector("#tabs .tab-edit");
      if (!inp) return null;
      inp.value = v;
      return inp.value;
    },
    menu: (sid) => {
      const s = [...S.values()].find((x) => x.id === Number(sid));
      const el = s && document.querySelector(`#tabs .tab[data-sid="${s.id}"]`);
      if (!el) return null;
      el.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: 10, clientY: 10 }));
      return {
        hidden: $("tabmenu").hidden,
        items: [...$("tabmenu").querySelectorAll("button")].map((b) => ({ k: b.dataset.k, text: b.textContent })),
      };
    },
    run: (k) => { tabMenuRun(k); return $("tabmenu").hidden; },
    names: () => tabNameAll(),
    // 按格的名字（1.4.6）：键是 strip 条目的格子号
    idNames: () => ({ ...tabIdNameAll() }),
    groups: () => { const d = tabGroupAll(); return { order: d.order.slice(), collapsed: { ...d.collapsed }, members: { ...d.members } }; },
    groupOf: (sid) => {
      const s = [...S.values()].find((x) => x.id === Number(sid));
      return s ? tabGroupOf(s) : null;
    },
    assign: (sid, g) => {
      const s = [...S.values()].find((x) => x.id === Number(sid));
      if (!s) return null;
      tabGroupAssign(s, g);
      return tabGroupOf(s);
    },
    collapse: (g, on) => {
      const d = tabGroupAll();
      if (!d.order.includes(g)) return null;
      d.collapsed[g] = !!on;
      tabGroupWrite(d);
      return !!tabGroupAll().collapsed[g];
    },
    drop: (g) => { tabGroupDrop(g); return tabGroupAll().order.slice(); },
    // 标签栏落盘（1.4.5）：栏上摆着哪几台、哪台是当前、哪几台只在等连
    strip: () => {
      const live = stripLiveMap();
      const d = stripAll();
      return {
        active: d.active,
        list: d.list.map((e) => ({
          id: e.id, key: e.key, label: stripLabel(e),
          live: live.has(e.id), sid: live.has(e.id) ? live.get(e.id).id : 0,
          group: tabGroupOfKey(e.key),
        })),
        pend: stripPend().map((e) => e.id),
      };
    },
    // 模拟重开窗口：会话全断、内存表清空，只从盘上把栏摆回来（不自动连）
    restart: () => {
      for (const s of [...S.values()]) {
        try { s.term?.dispose(); } catch (_) {}
        s.view?.remove();
        S.delete(s.id);
      }
      cur = null;
      stripCache = null; tabNameCache = null; tabIdNameCache = null; tabGroupCache = null;
      barSig = "";
      renderBar();
      try { mkReload(); } catch (_) {}
      return { tabs: document.querySelectorAll("#tabs .tab").length, pend: document.querySelectorAll("#tabs .tab.pend").length };
    },
    // 点一格「上次开着」的：走的是和鼠标同一条路
    reopen: (id) => {
      const el = document.querySelector(`#tabs .tab.pend[data-pend="${id}"]`);
      if (!el) return false;
      el.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
      return true;
    },
    pendMenu: (id) => {
      const el = document.querySelector(`#tabs .tab.pend[data-pend="${id}"]`);
      if (!el) return null;
      el.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: 10, clientY: 10 }));
      return {
        hidden: $("tabmenu").hidden,
        items: [...$("tabmenu").querySelectorAll("button")].map((b) => ({ k: b.dataset.k, text: b.textContent })),
      };
    },
    forgetTab: (id) => { stripForget(id); return stripAll().list.length; },
    // 模拟重启：清掉两张内存表，只从 localStorage 重建
    reread: () => { tabNameCache = null; tabIdNameCache = null; tabGroupCache = null; stripCache = null; barSig = ""; renderBar(); return { names: Object.keys(tabNameAll()).length, idNames: Object.keys(tabIdNameAll()).length, groups: tabGroupAll().order.length, strip: stripAll().list.length }; },
    forget: () => {
      tabNameCache = {}; tabIdNameCache = {}; tabGroupCache = { order: [], collapsed: {}, members: {} }; stripCache = { seq: 0, list: [], active: "" };
      try { localStorage.removeItem(TABNAME_KEY); } catch (_) {}
      try { localStorage.removeItem(TABIDNAME_KEY); } catch (_) {}
      try { localStorage.removeItem(TABGROUP_KEY); } catch (_) {}
      try { localStorage.removeItem(STRIP_KEY); } catch (_) {}
      try { localStorage.removeItem(STRIP_KEY); } catch (_) {}
      for (const s of S.values()) s.label = "";
      barSig = "";
      renderBar();
      return 0;
    },
  },
};

/* 测试口：远端取回进度与取消。界面入口是双击 / 右键「播放」，
   e2e 不能真弹播放器（会占前台），所以这里只走到「取回到缓存」为止。 */
window.__portioAlpha4 = {
  fetch: (f, bps) => fetchRemoteToCache(f, cur, bps),
  state: () => ({
    shown: !$("playbar").hidden,
    name: play.name,
    pct: $("pb-pct").textContent,
    width: $("pb-fill").style.width,
    stop: play.stop,
  }),
  cancel: () => pbCancel(),
  reset: () => { play.stop = false; pbHide(); return true; },
};

/* 下载 / 上传一律进队列：调用方只负责排队，成败在队列面板里逐条看 */
function download(f, quiet, group) {
  const s = cur;
  if (!s || !f) return false;
  const g = group || ++q.group;
  qAdd({ sid: s.id, dir: "down", isDir: !!f.is_dir, name: f.name, from: f.path, size: f.size, group: g });
  if (!quiet) note(f.is_dir ? `已加入下载队列：${f.name}/` : `已加入下载队列：${f.name}`);
  return true;
}

async function downloadAs(f) {
  const s = cur;
  if (!s || !f) return;
  const dir = await call("local_pick_dir", { default: s.localDir || null });
  if (!dir) return;
  s.localDir = dir;
  download(f);
}

function upload(f, quiet, group) {
  const s = cur;
  if (!s || !f) return false;
  const base = s.cwd || s.home || "/";
  const g = group || ++q.group;
  qAdd({ sid: s.id, dir: "up", isDir: !!f.is_dir, name: f.name, from: f.path, base, size: f.size, group: g });
  if (!quiet) note(f.is_dir ? `已加入上传队列：${f.name}/` : `已加入上传队列：${f.name}`);
  return true;
}

/* 批量：整组一次排进队列，并发与限速按队列设置走，失败不中断 */
// 一批一起入队、入完再派活：否则第一第二条先把并发位占满，后面那条 4 KB 根本没机会被挑中，
// 「小文件先走」就退化成空话（用户是一次选十几个文件点一下，不是一个个点）。
function qBatch(fn) {
  q.batch = true;
  try { fn(); } finally { q.batch = false; qPump(); }
}

function downloadMany(items) {
  const s = cur;
  if (!s || !items.length) return;
  const g = ++q.group;
  qBatch(() => { for (const f of items) download(f, true, g); });
  note(`已加入下载队列 ${items.length} 项`);
  if ($("queue").hidden) openQueue();
}

function uploadMany(items) {
  const s = cur;
  if (!s || !items.length) return;
  const g = ++q.group;
  qBatch(() => { for (const f of items) upload(f, true, g); });
  note(`已加入上传队列 ${items.length} 项`);
  if ($("queue").hidden) openQueue();
}

/* 会话默认落点：<主目录>\Downloads\Portio\<主机>，第一次进入时建好 */
let homeDir = "";

async function localRoot(t) {
  try {
    if (!homeDir) homeDir = (await call("local_list", { path: null })).path || "";
    if (!homeDir) return "";
    const dir = joinLocal(joinLocal(joinLocal(homeDir, "Downloads"), "Portio"), safeHost(t.host));
    try { await call("local_mkdir", { path: dir }); } catch (_) {}
    return dir;
  } catch (_) { return ""; }
}

function joinLocal(dir, name) {
  const sep = dir.includes("\\") ? "\\" : "/";
  return String(dir).replace(/[\\/]+$/, "") + sep + name;
}
function joinRemote(dir, name) {
  return String(dir).replace(/\/+$/, "") + "/" + name;
}
function safeHost(h) { return String(h || "host").replace(/[\\/:*?"<>|]/g, "_"); }
function pretty(p) {
  const s = String(p);
  return homeDir && s.startsWith(homeDir) ? "~" + s.slice(homeDir.length) : s;
}

/* 行内完成提示：占用抽屉脚左侧，点击在系统文件管理器里定位 */
let noteTimer = 0;
function note(text, revealTo) {
  const el = $("foot-note");
  el.textContent = text;
  el.title = revealTo ? "在文件管理器中显示" : text;
  el.hidden = false;
  el.classList.add("done");
  el.onclick = revealTo ? () => call("reveal_path", { path: revealTo }).catch(() => {}) : null;
  clearTimeout(noteTimer);
  noteTimer = setTimeout(() => { el.hidden = true; el.classList.remove("done"); }, 8000);
}

/* ---------- 掩码：只看想看的名字，语法照 WinSCP 的 file mask ---------- */
// 掩码在**后端**生效（sftp_list / local_list 收 mask 参数并回报 hidden），不在前端藏行：
// 藏行会让"看得见的"和"能上传下载的"变成两个集合，选中项与行号也会错位。
// 这里只负责：存两侧的掩码串、把当前那一侧的串递给列举命令、把"隐藏了几项"说出来。

const MK_PREF = "portio.mask.v1";
// 1.2.7-Alpha8：掩码按站点记。key 取会话主机名优先、其次会话名，小写归一（与命令库站点同一套口径）；
// 没连会话时落到 "" 这个通用桶。老版本存的是平铺的 {local, remote}，读到就整份搬进通用桶。
// 「当前生效值」msk 是算出来的：本站桶有就按本站，没设过就回落通用桶（只回落显示，不替人写进本站桶）。
const MK_GENERIC = "";
const MK_SITE_MAX = 60;
let mkBySite = {};
const msk = { local: "", remote: "" };
// localHidden 声明在文件列表那一块（layLocal 用），这里不再重复声明

function mkSiteKey() {
  // 1.2.8-Alpha9：站点键抽成 sessionSiteKey，跟「填过的值」共用同一份归一规则
  return sessionSiteKey(cur) || MK_GENERIC;
}
function mkRead() {
  let p = {};
  try { p = JSON.parse(localStorage.getItem(MK_PREF) || "{}") || {}; } catch (_) { p = {}; }
  const hasFlat = typeof p.local === "string" || typeof p.remote === "string";
  if (hasFlat) {
    mkBySite = { [MK_GENERIC]: { local: String(p.local || ""), remote: String(p.remote || "") } };
    try { localStorage.setItem(MK_PREF, JSON.stringify(mkBySite)); } catch (_) {}
    return;
  }
  mkBySite = {};
  for (const [k, v] of Object.entries(p)) {
    if (!v || typeof v !== "object") continue;
    mkBySite[String(k).toLowerCase()] = {
      local: typeof v.local === "string" ? v.local : "",
      remote: typeof v.remote === "string" ? v.remote : "",
    };
  }
}
function mkPick() {
  const k = mkSiteKey();
  const hit = mkBySite[k] || mkBySite[MK_GENERIC] || { local: "", remote: "" };
  msk.local = hit.local || "";
  msk.remote = hit.remote || "";
  return k;
}
// 切会话、连上、断开都要重算一次：同一台机器两种写法（10.0.0.5 与 web-01）各自一桶，认不出来就各自记
function mkReload() {
  mkPick();
  mkChip();
  if ($("mask-sum")) mkSum();
}
function mkSave() {
  const k = mkSiteKey();
  // 清空 = 这台退回通用那条：本站桶整份不留（留一个空桶会让人以为「这台就是什么都不藏」而不是跟随通用）
  if (!msk.local && !msk.remote) delete mkBySite[k];
  else {
    delete mkBySite[k];
    mkBySite[k] = { local: msk.local, remote: msk.remote };
    const keys = Object.keys(mkBySite);
    for (const old of keys.slice(0, Math.max(0, keys.length - MK_SITE_MAX))) {
      if (old !== MK_GENERIC) delete mkBySite[old];
    }
  }
  try { localStorage.setItem(MK_PREF, JSON.stringify(mkBySite)); } catch (_) {}
}
mkRead();
mkPick();
function mkChip() {
  // 双栏时这颗 chip 跟工具行一样属于远端那列（掩码面板的远端输入），不跟最后点过的那栏
  const n = (dual || fmode === "remote") ? (cur?.hidden || 0) : localHidden;
  const chip = $("ft-mask");
  if (!chip) return;
  // 列表头常显：没有隐藏项时只说「过滤」，它是入口不是状态；N>0 才把数量说进文案
  chip.textContent = n ? `过滤 · 隐藏 ${n}` : "过滤";
  chip.title = n ? `已按掩码隐藏 ${n} 项，点击修改规则` : "掩码：只看想看的名字";
}

function mkSum() {
  const bits = [];
  if (msk.local.trim()) bits.push(`本机 ${msk.local.trim()}`);
  if (msk.remote.trim()) bits.push(`远端 ${msk.remote.trim()}`);
  $("mask-sum").textContent = bits.length ? bits.join(" · ") : "两侧都没设掩码";
  $("mask-who").textContent = cur ? (cur.t.name || `${cur.t.user}@${cur.t.host}`) : "";
  const who = mkSiteKey();
  const own = mkBySite[who];
  $("mask-scope").textContent = !cur
    ? `没连会话：现在编辑的是通用那条（${bits.length ? "其它机器设过按机器的就按机器的" : "哪台没单独设过就用它"}）`
    : own
      ? `按 ${who} 记；这台单独一份，别的机器用通用那条`
      : bits.length
        ? `按 ${who} 记（此站点尚未单独设置，当前显示通用值；修改后将单独保存到本站点）`
        : `按 ${who} 记；哪台没单独设过就两边都不藏`;
}

function openMask() {
  $("mask-local").value = msk.local;
  $("mask-remote").value = msk.remote;
  mkSum();
  $("mask").hidden = false;
  $("mask-local").focus();
}
function closeMask() { $("mask").hidden = true; }

async function applyMask() {
  // 以输入框为准；不写"缓存字段再同步"那一套，避免 DT-452 那种两处真值打架
  msk.local = $("mask-local").value.trim();
  msk.remote = $("mask-remote").value.trim();
  mkSave();
  // 存完再按桶重算一次：清空本站那份时，生效值要立刻回落到通用那条，别让面板和列表各说一套
  mkPick();
  mkSum();
  closeMask();
  if (!cur) return;
  // 只重列当前那一侧；另一侧在切栏时自然按新掩码重列
  if (fmode === "remote") await ls(cur.cwd || cur.home || "/");
  else await lsLocal(localCwd || null);
}

/* ---------- 目录比较：只比一层，照 WinSCP 的「比较目录」 ---------- */
// 后端 dir_compare 只读两边同级条目：子目录不递归进去比内容，要比整棵树用同步。
// 口径三档（大小+时间 / 只比大小 / 只比时间），时间容差 2 秒——FAT、归档解压会把秒级时间抹平，
// 卡死等值必然误报「全都不同」。

const CMP_TAG = {
  same: "相同", dir: "目录", "local-only": "仅本机", "remote-only": "仅远端",
  "local-newer": "本机较新", "remote-newer": "远端较新",
  "size-differ": "大小不同", "type-mismatch": "类型冲突",
};
// tx：正在传的行名（按钮置灰用；传完在 qAdd 的回调里摘掉）
// last：面板上最后一次比较结果，传给一半时据此重画（不重新比较，避免刚点完就改列表）
const cmp = { by: "size-time", onlyDiff: false, busy: false, lastLocal: "", tx: new Set(), last: null };

function cmpSize(n) {
  if (n == null) return "—";
  const v = Number(n) || 0;
  if (v >= 1024 * 1024) return `${(v / 1024 / 1024).toFixed(1)} MB`;
  if (v >= 1024) return `${(v / 1024).toFixed(0)} KB`;
  return `${v} B`;
}

function cmpTime(t) {
  if (!t) return "—";
  const d = new Date(Number(t) * 1000);
  if (Number.isNaN(d.getTime())) return "—";
  const p = (x) => String(x).padStart(2, "0");
  return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

function cmpPaintBy() {
  for (const b of $("cmp-by").children) b.classList.toggle("on", b.dataset.v === cmp.by);
}

/* ---------- 比较行的「一键」：只按方向，不猜 —— 大小不同 / 类型冲突不给按钮 ---------- */
// 方向来自状态本身：本机较新 / 仅本机 = 往上；远端较新 / 仅远端 = 往下。
// 「大小不同」是两边都有、大小对不上但时间一致——这种没法从数据里判谁对，猜错就是拿旧盖新，
// 所以不给一键；「类型冲突」更必须人决定。这两类在脚注里写明去同步面板挑方向。
function cmpActDir(r) {
  if (!r) return "";
  if (r.status === "local-only" || r.status === "local-newer") return "up";
  if (r.status === "remote-only" || r.status === "remote-newer") return "down";
  return "";
}

function cmpAsk(r, dir) {
  if (!cur) { toast("请先连接会话"); return; }
  if (cmp.tx.has(r.name)) { toast("该条目正在传输"); return; }
  const localRoot = $("cmp-local").value.trim();
  const remoteRoot = $("cmp-remote").value.trim();
  if (!localRoot || !remoteRoot) { toast("两侧路径均需填写"); return; }
  const up = dir === "up";
  const both = r.localSize != null && r.remoteSize != null;
  const src = up ? joinLocal(localRoot, r.name) : joinRemote(remoteRoot, r.name);
  const dst = up ? joinRemote(remoteRoot, r.name) : joinLocal(localRoot, r.name);
  const size = up ? r.localSize : r.remoteSize;
  const what = r.isDir ? "（整目录，含子目录）" : (size == null ? "" : `（${cmpSize(size)}）`);
  askConfirm({
    title: `${up ? "上传" : "下载"} ${r.name}`,
    message: `${src}${what} → ${dst}`,
    note: both
      ? `目标那一侧已有同名${r.isDir ? "目录" : "文件"}，${r.isDir ? "同名文件会被覆盖（目录里多出来的条目不动）" : "整份会被覆盖"}；`
        + "传完自动重新比较。按取消，两边都不动。"
      : "目标那一侧还没有这个名字；传完自动重新比较。按取消，两边都不动。",
    okText: both ? (up ? "覆盖并上传" : "覆盖并下载") : (up ? "上传" : "下载"),
  }, () => cmpTransfer(r, dir));
}

// 传输走既有的队列（并发 / 限速 / 暂停 / 取消 / 续传策略全部复用），
// 只是下载落点由面板的本机目录决定（qAdd 的 to），不用会话默认下载目录。
function cmpTransfer(r, dir) {
  if (!cur) return;
  const localRoot = $("cmp-local").value.trim();
  const remoteRoot = $("cmp-remote").value.trim();
  const up = dir === "up";
  cmp.tx.add(r.name);
  if (cmp.last) renderCompare(cmp.last);
  qAdd({
    sid: cur.id, dir, isDir: r.isDir, name: r.name,
    from: up ? joinLocal(localRoot, r.name) : joinRemote(remoteRoot, r.name),
    base: remoteRoot, to: localRoot, size: up ? (r.localSize || 0) : (r.remoteSize || 0),
    then: async (j) => {
      // 传完先把目标时间对齐到源文件，再重扫：不对齐的话远端 mtime 是「刚刚」，
      // 「大小 + 时间」口径会把这一行判成反方向，按钮就从「上传」变成「下载」，点下去等于把内容拉回去。
      // 只有单文件要对齐：目录在比较里恒为 dir，本来就不发按钮，也没有「某一处 mtime」可比。
      if (j && j.state === "done" && !r.isDir) {
        const local = j.dir === "down" ? joinLocal(j.to || "", j.name) : j.from;
        const remote = j.dir === "up" ? joinRemote(j.base || "", j.name) : j.from;
        try {
          await call("cmp_align_mtime", { id: j.sid, dir: j.dir, local, remote });
        } catch (e) {
          // 服务端拒改时间（只读挂载 / 配额 / SCP 通道）不算传输失败，但结论会翻，得让用户看见
          toast(`时间对齐失败：${e}。该行可能仍显示对方较新，可切换「只比大小」确认内容。`);
        }
      }
      cmp.tx.delete(r.name);
      // 传完必须重扫：行状态、汇总计数都是「当时的盘面」，不重扫就停在旧结论上
      if (!$("cmp").hidden) runCompare();
      else if (cmp.last) renderCompare(cmp.last);
    },
  });
}

async function openCompare() {
  if (!cur) { toast("请先连接会话"); return; }
  cmp.by = "size-time";
  cmp.onlyDiff = false;
  cmp.busy = false;
  cmpPaintBy();
  $("cmp-diff").checked = false;
  $("cmp-who").textContent = cur.t.name || `${cur.t.user}@${cur.t.host}`;
  // 本机路径只取已经知道的：本机栏当前目录 / 这条会话自己的落地目录。
  // 不再异步去问 home——那是个 await，晚到的结果会把用户刚填的路径覆盖掉。
  $("cmp-local").value = cur.localDir || localCwd || cmp.lastLocal || "";
  $("cmp").hidden = false;
  const remote = cur.cwd || cur.home || "/";
  $("cmp-remote").value = remote;
  if ($("cmp-local").value && remote) await runCompare();
  else $("cmp-sum").textContent = "本机栏先选个目录，再比较";
}

function closeCompare() {
  $("cmp").hidden = true;
}

async function runCompare() {
  if (!cur || cmp.busy) return;
  const localRoot = $("cmp-local").value.trim();
  const remoteRoot = $("cmp-remote").value.trim();
  if (!localRoot || !remoteRoot) { $("cmp-sum").textContent = "两侧路径均需填写"; return; }
  // 「只看差异」以勾选框为准，不吃缓存字段：程序改 checked 不派发 change 时会两边打架
  cmp.onlyDiff = $("cmp-diff").checked;
  cmp.busy = true;
  $("cmp-sum").textContent = "比较中…";
  try {
    const d = await call("dir_compare", {
      id: cur.id, localRoot, remoteRoot, by: cmp.by, onlyDiff: cmp.onlyDiff,
    });
    cmp.busy = false;
    cmp.lastLocal = localRoot;
    renderCompare(d);
  } catch (e) {
    cmp.busy = false;
    $("cmp-sum").textContent = String(e && e.message ? e.message : e);
    $("cmp-list").textContent = "";
    toast($("cmp-sum").textContent);
  }
}

function renderCompare(d) {
  cmp.last = d;
  const sameTag = d.by === "size-time" ? "大小与时间都一样" : d.by === "size" ? "只比大小，一样" : "只比时间，在 2 秒内";
  $("cmp-sum").textContent = `${d.total} 项：${sameTag} ${d.same}，两边都有目录 ${d.dirs}，`
    + `仅本机 ${d.localOnly}，仅远端 ${d.remoteOnly}，本机较新 ${d.localNewer}，`
    + `远端较新 ${d.remoteNewer}，大小不同 ${d.sizeDiffer}，类型冲突 ${d.typeMismatch}`
    + (d.onlyDiff ? `（只显示差异，列表 ${d.rows.length} 行）` : "");
  const list = $("cmp-list");
  list.textContent = "";
  if (!d.rows.length) {
    const li = document.createElement("li");
    li.className = "cmp-empty";
    li.textContent = d.onlyDiff ? "没有差异" : "两侧均为空，请检查路径";
    list.append(li);
    return;
  }
  for (const r of d.rows) {
    const li = document.createElement("li");
    li.className = `cmp-row st-${r.status}`;
    li.title = r.name;
    const name = document.createElement("span");
    name.className = "cmp-name";
    name.textContent = (r.isDir ? "▸ " : "") + r.name;
    // 目录没有「大小」这回事，写 0 B 会让人以为是个空文件
    const side = (size, time) => (size == null ? "—" : (size === 0 && time === "—" ? "—" : `${cmpSize(size)} · ${cmpTime(time)}`));
    const left = document.createElement("span");
    left.className = "cmp-side";
    left.textContent = r.isDir ? "—" : side(r.localSize, r.localModified);
    const right = document.createElement("span");
    right.className = "cmp-side";
    right.textContent = r.isDir ? "—" : side(r.remoteSize, r.remoteModified);
    const tag = document.createElement("span");
    tag.className = "cmp-tag";
    tag.textContent = CMP_TAG[r.status] || r.status;
    // 一键那一格：有方向的才有按钮；没方向的留空格，五列才对得齐
    const act = document.createElement("span");
    act.className = "cmp-act-cell";
    const dir = cmpActDir(r);
    if (dir) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "btn btn-sm btn-text cmp-act";
      b.textContent = dir === "up" ? "上传" : "下载";
      b.disabled = cmp.tx.has(r.name);
      b.title = b.disabled ? `正在${b.textContent} ${r.name}`
        : dir === "up" ? `本机这一份更新：上传 ${r.name}，覆盖远端前会再确认`
          : `远端这一份更新：下载 ${r.name}，覆盖本机前会再确认`;
      b.addEventListener("click", (e) => { e.stopPropagation(); cmpAsk(r, dir); });
      act.append(b);
    }
    li.append(name, left, right, tag, act);
    list.append(li);
  }
}

/* ---------- 同步：单向 / 双向合并 / 守护上传 ---------- */
// 后端契约（crates/app/src/sessions.rs）：
//   sync_scan 只出计划，不动文件；sync_apply 在运行那一刻按实际计划拷；
//   sync_cancel 只保证「当前文件传完就停」，所以按钮文案不写「立即」。
//   守护上传没有事件推送，只有 sync_watch_status 可轮询；基线是「开之后又变了」的部分，
//   首次全量仍要用户点「开始同步」——这两件事在界面上必须分开说。

const SY_STATUS = {
  new: "新增", update: "更新", overwrite: "覆盖", mkdir: "建目录",
  same: "相同", conflict: "冲突", "type-conflict": "类型冲突",
};
const sy = { dir: "up", plan: null, busy: false };

function openSync() {
  if (!cur) return;
  sy.dir = "up";
  sy.plan = null;
  sy.busy = false;
  $("sy-who").textContent = cur.t.name || `${cur.t.user}@${cur.t.host}`;
  $("sy-over").checked = false;
  $("sy-sum").textContent = "还没扫描";
  $("sy-count").textContent = "";
  $("sy-list").textContent = "";
  $("sy-bar").hidden = true;
  $("sy-fill").style.width = "0%";
  $("sy-apply").disabled = true;
  $("sy-apply").textContent = "开始同步";
  $("sy-cancel").hidden = true;
  $("syncbox").hidden = false;
  paintSyDir();
  $("sy-remote").value = cur.cwd || cur.home || "/";
  fillSyncLocal();
  paintWatch(cur);
  syWatchPoll();
}

// 本机侧默认落抽屉当前目录；没开过抽屉就取主目录
async function fillSyncLocal() {
  if ($("sy-local").value.trim()) return;
  let dir = localCwd;
  if (!dir) {
    try { dir = (await call("local_list", { path: null })).path || ""; } catch (_) {}
  }
  if (dir && !$("sy-local").value.trim()) $("sy-local").value = dir;
}

function closeSync() {
  if (sy.busy) { toast("同步仍在运行，请等待结束或先取消"); return; }
  $("syncbox").hidden = true;
}

function paintSyDir() {
  for (const b of $("sy-dir").children) b.classList.toggle("on", b.dataset.v === sy.dir);
  $("sy-dir-hint").textContent = sy.dir === "up" ? "本机 → 远端"
    : sy.dir === "down" ? "远端 → 本机" : "两边都改过的按较新修改时间走";
  $("sy-over").disabled = sy.dir === "both";
  $("sy-over").closest(".check").classList.toggle("muted", sy.dir === "both");
}

function syPlanTotal(p) { return p ? Number(p.copy_files || 0) + Number(p.mkdirs || 0) : 0; }

function sySetBusy(on) {
  sy.busy = on;
  $("sy-scan").disabled = on;
  $("sy-apply").disabled = on || syPlanTotal(sy.plan) === 0;
  $("sy-local").disabled = on;
  $("sy-remote").disabled = on;
  $("sy-over").disabled = on || sy.dir === "both";
  for (const b of $("sy-dir").children) b.disabled = on;
}

function paintSyPlan(p) {
  const total = syPlanTotal(p);
  const parts = [];
  if (p.copy_files) parts.push(`${p.copy_files} 个文件`);
  if (p.copy_bytes) parts.push(size(p.copy_bytes));
  if (p.mkdirs) parts.push(`${p.mkdirs} 个目录`);
  $("sy-sum").textContent = total ? `要动 ${total} 项：${parts.join(" · ")}` : "两边已一致，没有要传的";
  const bits = [];
  if (p.conflicts) bits.push(`${p.conflicts} 个冲突跳过`);
  if (p.same) bits.push(`${p.same} 项相同`);
  $("sy-count").textContent = bits.join(" · ");

  const ul = $("sy-list");
  ul.textContent = "";
  const rows = (p.entries || []).filter((e) => e.status !== "same");
  for (const e of rows.slice(0, 300)) {
    const li = document.createElement("li");
    li.className = `sy-item ${e.status}`;
    const arrow = e.action === "up" ? "↑" : e.action === "down" ? "↓" : "";
    li.innerHTML = `<span class="sy-badge">${SY_STATUS[e.status] || esc(e.status)}</span>
      <span class="sy-rel" title="${esc(e.rel)}">${esc(e.rel)}${e.is_dir ? "/" : ""}</span>
      <span class="sy-size">${e.is_dir ? "目录" : size(e.size)}</span>
      <span class="sy-act">${arrow}</span>`;
    ul.append(li);
  }
  if (rows.length > 300) {
    const li = document.createElement("li");
    li.className = "sy-item sy-more";
    li.textContent = `还有 ${rows.length - 300} 项没列出来，开始同步时会一起处理`;
    ul.append(li);
  }
  $("sy-apply").disabled = total === 0;
  $("sy-apply").textContent = total ? `开始同步 ${total} 项` : "开始同步";
}

async function syScan() {
  const s = cur;
  if (!s || sy.busy) return;
  const local = $("sy-local").value.trim();
  const remote = $("sy-remote").value.trim();
  if (!local || !remote) { toast("本机与远端目录均需填写"); return; }
  sySetBusy(true);
  $("sy-sum").textContent = "扫描中…";
  $("sy-count").textContent = "";
  try {
    const plan = await call("sync_scan", {
      id: s.id, direction: sy.dir, localRoot: local, remoteRoot: remote,
      overwrite: $("sy-over").checked,
    });
    sy.plan = plan;
    paintSyPlan(plan);
  } catch (err) {
    sy.plan = null;
    $("sy-list").textContent = "";
    $("sy-sum").textContent = "扫描失败";
    $("sy-count").textContent = "";
    $("sy-apply").disabled = true;
    showAlert(String(err));
  } finally {
    sySetBusy(false);
  }
}

async function syApply() {
  const s = cur;
  if (!s || sy.busy) return;
  const local = $("sy-local").value.trim();
  const remote = $("sy-remote").value.trim();
  if (!local || !remote) { toast("本机与远端目录均需填写"); return; }
  sySetBusy(true);
  $("sy-cancel").hidden = false;
  $("sy-bar").hidden = false;
  $("sy-fill").style.width = "0%";
  $("sy-sum").textContent = "同步中…";
  try {
    const r = await call("sync_apply", {
      id: s.id, direction: sy.dir, localRoot: local, remoteRoot: remote,
      overwrite: $("sy-over").checked,
    });
    $("sy-fill").style.width = "100%";
    const bits = [`上传 ${r.uploaded}`, `下载 ${r.downloaded}`];
    if (r.dirs) bits.push(`目录 ${r.dirs}`);
    if (r.bytes) bits.push(size(r.bytes));
    $("sy-sum").textContent = `完成：${bits.join(" · ")}`;
    if (r.skipped_conflicts) $("sy-count").textContent = `${r.skipped_conflicts} 个冲突没动`;
    toast(`同步完成：变更 ${r.copied + r.dirs} 项`);
    sySetBusy(false);
    // 覆盖是「这一次强制执行」：跑完收回，免得下一轮又列出同一批覆盖项
    $("sy-over").checked = false;
    // 传完再扫一遍：让计划回到「两边已一致」，而不是留着上一轮的行
    await syScan();
    if (!$("drawer").hidden) await refreshFiles();
  } catch (err) {
    const msg = String(err || "");
    if (msg.includes("已取消")) {
      $("sy-sum").textContent = "已取消，传完的保留";
      toast("已取消：当前文件传输完成后停止");
    } else {
      $("sy-sum").textContent = "同步失败";
      showAlert(msg);
    }
  } finally {
    $("sy-cancel").hidden = true;
    sySetBusy(false);
  }
}

async function syCancelRun() {
  if (!cur) return;
  try {
    await call("sync_cancel", { id: cur.id });
    toast("已请求取消：当前文件传输完成后停止");
  } catch (err) { showAlert(String(err)); }
}

/* 守护上传：开关在当前会话上，状态按会话存，轮询 2s 一次（没有事件） */
function watchRunning(st) { return !!(st && (st.running || st.stopping)); }

function paintWatch(s) {
  const st = s?.watch;
  const on = watchRunning(st);
  const btn = $("sy-watch-btn");
  const card = $("sy-watch-card");
  if (card) card.classList.toggle("on", on);
  if (btn) {
    btn.textContent = !on ? "开启" : st.stopping ? "停止中…" : "停止";
    btn.disabled = !!(st && st.stopping);
  }
  const state = $("sy-watch-state");
  if (state) {
    if (!on) state.textContent = st?.message || "未开启";
    else {
      const bits = [`已传 ${st.uploaded} · ${size(st.bytes)}`];
      if (st.failed) bits.push(`失败 ${st.failed}`);
      if (st.message) bits.push(st.message);
      state.textContent = bits.join(" · ");
    }
    state.title = state.textContent;
  }
  const entry = $("ft-sync");
  if (entry && s && s === cur) {
    entry.classList.toggle("on", on);
    entry.title = on
      ? `守护上传中：已传 ${st.uploaded} 个 · ${size(st.bytes)}${st.failed ? ` · 失败 ${st.failed}` : ""}`
      : "同步：本机 ⇄ 远端";
  }
}

async function syWatchPoll() {
  if (!cur || cur.demo) return;
  try {
    const st = await call("sync_watch_status", { id: cur.id });
    cur.watch = st;
    paintWatch(cur);
  } catch (_) {}
}

async function syWatchToggle() {
  const s = cur;
  if (!s) return;
  if (watchRunning(s.watch)) {
    try {
      s.watch = await call("sync_watch_stop", { id: s.id });
      paintWatch(s);
      toast("守护上传已停止");
    } catch (err) { showAlert(String(err)); }
    return;
  }
  const local = $("sy-local").value.trim();
  const remote = $("sy-remote").value.trim();
  if (!local || !remote) { toast("本机与远端目录均需填写"); return; }
  $("sy-watch-btn").disabled = true;
  try {
    s.watch = await call("sync_watch_start", { id: s.id, localRoot: local, remoteRoot: remote });
    paintWatch(s);
    toast("守护上传已开启：仅传输开启后变更的文件");
  } catch (err) {
    $("sy-watch-btn").disabled = false;
    showAlert(String(err));
  }
}

// 轮询所有开着守护的会话（最多几条），界面关了也继续跑，图标上能看见
setInterval(() => {
  for (const s of S.values()) {
    if (s.demo || !watchRunning(s.watch)) continue;
    call("sync_watch_status", { id: s.id }).then((st) => {
      s.watch = st;
      if (s === cur && !$("syncbox").hidden) paintWatch(s);
      else if (s === cur) paintWatch(s);
    }).catch(() => {});
  }
}, 2000);

/* ---------- 进度 / 提示 ---------- */

function setProg(s, pct) {
  s.xfer = pct;
  if (pct == null || pct >= 100) s.cancelling = false;
  renderBar();
}

// 传输取消：后端的 sftp_cancel 是"打个标记、当前文件写完就停"，
// 所以 UI 先变成省略号，等后端把这次调用以"已取消"结束再收尾。
function cancelTransfer(s) {
  if (!s || s.demo || s.xfer == null || s.cancelling) return;
  s.cancelling = true;
  renderBar();
  call("sftp_cancel", { id: s.id }).catch(() => { s.cancelling = false; renderBar(); });
}

// 传输失败收口：用户自己按的取消不该弹红条，去脚注说一句就够。
function failXfer(s, err) {
  const msg = String(err);
  s.cancelling = false;
  setProg(s, null);
  if (msg.includes("已取消")) note("已取消这次传输");
  else showAlert(msg);
}

let alertRun = null;
let alertAltRun = null;
let alertMoreOpen = false;
let alertCopyValue = "";

// 条高跟着内容走：展开完整指纹后抽屉定位要跟着下移，所以每次都重新量一遍。
// 更新条也在同一列里叠着，抽屉 / 浮层的起点要把两条都让出来（1.4.9-Alpha2）。
function syncAlertHeight() {
  const a = $("alert"), u = $("updbar");
  const h = (a && !a.hidden ? a.offsetHeight : 0) + (u && !u.hidden ? u.offsetHeight : 0);
  document.documentElement.style.setProperty("--alert-h", h + "px");
}

// act 可选：{ label, run, title, facts, copy }。
// 断开这类"能自己修好"的错误直接给个动作钮，不用把用户扔回门厅重填一遍主机和口令。
// facts/copy 给"要看、要抄"的东西（完整指纹）一条条内出路，不用切到「已知主机」面板。
function showAlert(msg, act) {
  const box = $("alert"), el = $("alert-msg");
  el.textContent = msg;
  el.title = (act && act.title) || "";
  const btn = $("alert-act");
  alertRun = act && typeof act.run === "function" ? act.run : null;
  if (alertRun) { btn.textContent = act.label || "重试"; btn.hidden = false; }
  else { btn.hidden = true; btn.textContent = ""; }
  // 第二条动作（更新提醒的「更多选项」）：和主按钮一样是一行里的动作，只是不用实底。
  const alt = (act && act.alt) || null;
  const altBtn = $("alert-alt");
  alertAltRun = alt && typeof alt.run === "function" ? alt.run : null;
  if (alertAltRun) { altBtn.textContent = alt.label || "更多"; altBtn.hidden = false; }
  else { altBtn.hidden = true; altBtn.textContent = ""; }

  const facts = (act && act.facts) || [];
  const dl = $("alert-facts");
  clearFacts();
  const cp = $("alert-copy");
  alertCopyValue = (act && act.copy && act.copy.value) || "";
  cp.hidden = !alertCopyValue;
  cp.textContent = (act && act.copy && act.copy.label) || "复制";
  for (const f of facts) {
    if (!f || !f.v) continue;
    const dt = document.createElement("dt"); dt.textContent = f.k || "";
    const dd = document.createElement("dd");
    const v = document.createElement("span"); v.className = "v"; v.textContent = String(f.v);
    dd.append(v);
    dl.append(dt, dd);
  }
  // 复制钮贴在新指纹那一行的末尾，不另起一块
  const lastDD = dl.querySelector("dd:last-of-type");
  (lastDD || $("alert-more")).append(cp);
  $("alert-more-btn").hidden = !facts.length;
  $("alert-more").hidden = true;
  alertMoreOpen = false;
  box.hidden = false;
  requestAnimationFrame(syncAlertHeight);
}

function toggleAlertMore() {
  if ($("alert-more-btn").hidden) return;
  alertMoreOpen = !alertMoreOpen;
  $("alert-more").hidden = !alertMoreOpen;
  $("alert-more-btn").textContent = alertMoreOpen ? "收起" : "核对指纹";
  requestAnimationFrame(syncAlertHeight);
}

async function copyAlertValue() {
  if (!alertCopyValue) return;
  try {
    await navigator.clipboard.writeText(alertCopyValue);
    toast("新指纹已复制");
  } catch (_) {
    // WebView 里偶尔没有剪贴板权限，退回"选中 + execCommand"
    const ta = document.createElement("textarea");
    ta.value = alertCopyValue;
    ta.style.position = "fixed"; ta.style.opacity = "0";
    document.body.append(ta); ta.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch (_) { ok = false; }
    ta.remove();
    toast(ok ? "新指纹已复制" : "复制失败：展开详情后手动选中指纹");
  }
}

// 只清 dt/dd，不动其中的复制钮
// 复制钮平时贴在新指纹那一行的末尾，是 lastDD 的子节点；直接连 dd 一起删掉的话，
// hideAlert() 里再取它就成了 null，抛错停在那里——表现为提示条关不掉、动作钮点了没反应。
// 所以清行之前先把它挪回详情块，删完再等下次 showAlert 重新挂。
function clearFacts() {
  const cp = $("alert-copy");
  if (cp && cp.parentElement && cp.parentElement !== $("alert-more")) $("alert-more").append(cp);
  $("alert-facts").querySelectorAll("dt,dd").forEach((n) => n.remove());
}

function hideAlert() {  alertRun = null;
  alertAltRun = null;
  alertMoreOpen = false;
  alertCopyValue = "";
  const btn = $("alert-act");
  btn.hidden = true; btn.textContent = "";
  $("alert-alt").hidden = true; $("alert-alt").textContent = "";
  $("alert-more").hidden = true;
  $("alert-more-btn").hidden = true;
  $("alert-more-btn").textContent = "核对指纹";
  clearFacts();
  const cpbtn = $("alert-copy");
  if (cpbtn) cpbtn.hidden = true;
  $("alert").hidden = true;
  $("alert-msg").title = "";
  syncAlertHeight();
  updBarPaint();
}

/* ---------- 后端事件：按会话 id 路由 ---------- */

// 一条 shell 事件落地。实时事件和「连上时补写」的旧账都走这里，
// 否则同一段输出在两条路上解释两遍，早晚会分叉。
// 放在 if (bus) 外面：`newSession` 认领补写时也要调它。
function shellEvent(p) {
  const s = S.get(p.id);
  if (!s || !s.term) return;
  if (p.kind === "output") {
    const text = p.text || "";
    // 触发规则按这一段输出自己扫行，不等 xterm 的写回调（隐藏窗口里会被节流）
    s.term.write(text);
    triggerChunk(s, text);
  }
  else if (p.kind === "exit") s.term.write(`\r\n\x1b[2m[退出 ${p.text}]\x1b[0m\r\n`);
  else if (p.kind === "error") s.term.write(`\r\n\x1b[31m${p.text}\x1b[0m\r\n`);
  else if (p.kind === "closed") {
    s.term.write("\r\n\x1b[2m[连接已断开]\x1b[0m\r\n");
    s.state = "closed";
    renderBar();
    // 能自动连回就别先甩一条「重连」让用户点：口令还在内存里、这一轮也连着过，就直接退避重试
    if (arKick(s)) return;
    showAlert(`${s.t.name || s.t.host} 已断开`, { label: "重连", run: () => reconnect(s) });
  }
}

if (bus) {
  bus.listen("shell", (e) => shellEvent(e.payload || {}));

  // 后端 transfer 带 id：进度挂回发起传输的那条会话，切走了也不串。
  // 队列里有对应任务时先喂给那一行，标签页上的百分比取同会话所有任务的平均。
  bus.listen("transfer", (e) => {
    const p = e.payload || {};
    const s = p.id != null ? S.get(p.id) : cur;
    if (!s) return;
    const total = Number(p.total) || 0;
    const done = Number(p.done) || 0;
    const name = p.name || "";
    const dir = p.dir === "up" ? "up" : "down";
    const job = q.jobs.find((j) => j.sid === s.id && j.state === "run" && j.dir === dir && (!name || j.name === name))
      || q.jobs.find((j) => j.sid === s.id && j.state === "run");
    // 取回播放缓存的那条下载也在这条通道上：先喂给左下角的进度条，别让它去认队列里的行
    if (play.name && p.id === play.id && dir === "down" && name === play.name && total) {
      pbSet(Math.max(0, Math.min(99, Math.round((done / total) * 100))));
    }
    if (job) {
      if (total) { job.total = total; job.done = Math.min(done, total); }
      else if (done) { job.done = done; }
      qTick(job, job.done);
      qPaint(); qSyncProg();
      return;
    }
    if (total && done >= total) { setProg(s, 100); setTimeout(() => setProg(s, null), 800); return; }
    if (total) setProg(s, Math.max(1, Math.min(99, Math.round((done / total) * 100))));
  });

  // 同步进度：只喂同步面板，不借传输队列的百分比（两边语义不同，混在一起会互相盖掉）
  bus.listen("sync-progress", (e) => {
    const p = e.payload || {};
    if (!cur || Number(p.id) !== cur.id || $("syncbox").hidden) return;
    const total = Number(p.total_bytes) || 0;
    const bytes = Number(p.bytes) || 0;
    const pct = total ? Math.round((bytes / total) * 100) : (p.total ? Math.round((p.done / p.total) * 100) : 0);
    $("sy-bar").hidden = false;
    $("sy-fill").style.width = `${Math.max(1, Math.min(100, pct))}%`;
    const tail = p.name ? ` · ${p.name}` : "";
    $("sy-sum").textContent = `同步中 ${p.done}/${p.total} 项 · ${size(bytes)}/${size(total)}${tail}`;
  });
}

/* ---------- 路径直达：点空白 / Ctrl+L / 粘贴 ---------- */

let editing = false;

function currentPath() {
  if (!cur) return "";
  return fmode === "remote" ? (cur.cwd || cur.home || "/") : localCwd;
}

function nav(p, kind) {
  if (!p) return;
  const k = kind || fmode;
  let t = String(p).trim().replace(/^["']|["']$/g, "");
  if (!t) return;
  if (k === "remote") {
    if (t === "~" || t.startsWith("~/")) t = (cur?.home || "/") + t.slice(1);
    ls(t);
  } else {
    lsLocal(t);
  }
}

/* 面包屑就地变输入：回车直达，Esc 或点别处退回。返回 input 供 Ctrl+V 灌剪贴板 */
function editPath(prefill) {
  if (!cur || editing) return null;
  editing = true;
  const box = $("crumb");
  const input = document.createElement("input");
  input.className = "crumb-edit";
  input.spellcheck = false;
  input.value = prefill != null ? prefill : currentPath();
  box.textContent = "";
  box.append(input);
  input.focus();
  if (prefill == null) input.select();

  const done = (go) => {
    if (!editing) return;
    editing = false;
    const v = input.value.trim();
    input.remove();
    if (go && v) nav(v);
    else if (fmode === "remote") crumb(cur?.cwd || cur?.home || "/", false);
    else crumb(localCwd, true);
  };
  input.addEventListener("keydown", (e) => {
    e.stopPropagation();
    if (e.key === "Enter") { e.preventDefault(); done(true); }
    else if (e.key === "Escape") { e.preventDefault(); done(false); }
  });
  input.addEventListener("blur", () => done(false));
  return input;
}

/* Ctrl+V：剪贴板里的路径直接灌进输入框，粘不进来就留空让人手打 */
function pastePath() {
  const input = editPath("");
  if (!input || !navigator.clipboard?.readText) return;
  try {
    navigator.clipboard.readText().then((t) => {
      const v = String(t || "").trim();
      if (v && !v.includes("\n")) { input.value = v; input.select(); }
    }).catch(() => {});
  } catch (_) {}
}

/* ---------- 拖入：系统文件直接落到当前远端目录 ---------- */

function dropStage() {
  const s = cur;
  $("drop-to").textContent = s ? (s.cwd || s.home || "/") : "还没有会话";
  $("drop-what").textContent = s ? "松手即上传到当前目录" : "请先连接会话";
  $("drop").hidden = false;
}
function dropClear() { $("drop").hidden = true; }

async function dropUpload(paths) {
  const s = cur;
  if (!s || !paths || !paths.length) return;
  const base = s.cwd || s.home || "/";
  const g = ++q.group;
  let added = 0;
  for (const p of paths) {
    const name = String(p).split(/[\\/]/).filter(Boolean).pop() || "file";
    let isDir = false, bytes = 0;
    try {
      const st = await call("local_stat", { path: p });
      isDir = !!st.is_dir; bytes = Number(st.size) || 0;
    } catch (_) {}
    qAdd({ sid: s.id, dir: "up", isDir, name, from: p, base, size: bytes, group: g });
    added++;
  }
  if (!added) return;
  note(`已加入上传队列 ${added} 项`);
  if ($("queue").hidden) openQueue();
}

let webview = null;
try { webview = window.__TAURI__?.webview?.getCurrentWebview?.() || null; } catch (_) { webview = null; }
let hooked = false;
if (webview?.onDragDropEvent) {
  try {
    webview.onDragDropEvent((ev) => {
      const p = ev.payload || {};
      if (p.type === "enter" || p.type === "over") dropStage();
      else if (p.type === "leave") dropClear();
      else if (p.type === "drop") { dropClear(); dropUpload(p.paths || []); }
    });
    hooked = true;
  } catch (_) { hooked = false; }
}
if (!hooked && bus) {
  bus.listen("tauri://drag-enter", dropStage);
  bus.listen("tauri://drag-over", dropStage);
  bus.listen("tauri://drag-leave", dropClear);
  bus.listen("tauri://drag-drop", (e) => { dropClear(); dropUpload((e.payload || {}).paths || []); });
}

/* ---------- 拖出：远端文件直接拖到资源管理器 ---------- */
// 远端没有本地实体，OLE 只认真实路径，所以先落盘再起拖；目录与 >8M 不让人握着鼠标等（D-17）
const DRAG_LIMIT = 8 * 1024 * 1024;

function armDragOut(li, f) {
  if (fmode !== "remote" || !cur || cur.demo) return;
  li.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    const s = cur;
    const x0 = e.clientX, y0 = e.clientY;
    let fired = false;
    const stop = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", stop);
      window.removeEventListener("pointercancel", stop);
    };
    const move = async (ev) => {
      if (fired) return;
      if (Math.hypot(ev.clientX - x0, ev.clientY - y0) < 6) return;
      fired = true; stop();
      if (f.is_dir) { note("目录先在「本机」栏下载，再整棵拖出"); return; }
      if (f.size > DRAG_LIMIT) { note("超过 8M 先下载再拖，免得一直按着鼠标"); return; }
      li.classList.add("drag-src");
      note(`准备 ${f.name}…`);
      try {
        const out = await call("stage_remote_drag", {
          id: s.id, remotes: [f.path], dirs: [false], sizes: [f.size], label: f.name,
        });
        await call("drag_out", { paths: out });
        note(`已拖出 ${f.name}`);
      } catch (err) {
        showAlert(String(err));
      } finally {
        li.classList.remove("drag-src");
      }
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", stop);
    window.addEventListener("pointercancel", stop);
  });
}

/* ---------- 文件操作：新建 / 重命名 / 删除 / 编辑 ---------- */
// 远端与本地共用一套动作，只是后端命令不同。所有删除都不可逆（用户口径：不进回收站），
// 所以删除一律先过确认弹窗，弹窗上明写"不进回收站"。

let nameRun = null;
let confirmRun = null;
let ctxTarget = null;
let ctxKind = "remote";   // 右键菜单作用在哪一栏：双栏下两列同显，不能只看 fmode
let editor = null; // { path, name, original, size }

function fsDir() {
  return fmode === "remote" ? (cur?.cwd || cur?.home || "/") : localCwd;
}
function fsJoin(dir, name) {
  return fmode === "remote" ? joinRemote(dir, name) : joinLocal(dir, name);
}
function fsParent(p) {
  return fmode === "remote" ? parent(p) : parentDir(p);
}
function baseName(p) {
  return String(p || "").split(/[\\/]/).filter(Boolean).pop() || String(p || "");
}

function badName(n) {
  if (!n) return "名字不能空";
  if (n === "." || n === "..") return "不能用 . 或 ..";
  if (/[\\/]/.test(n)) return "名字里不能带 / 或 \\";
  if (n.length > 255) return "名字太长（超过 255 个字符）";
  return "";
}

function selectByName(name, kind) {
  const k = kind || (dual ? focusPane : fmode);
  const rows = rowsNow(k);
  const i = rows.findIndex((r) => r.name === name);
  if (i < 0) return;
  const set = selSet(k);
  set.clear(); set.add(i); setAnchor(i, k);
  paintSel();
  const li = listEl(k).querySelector(`li[data-idx="${i}"]`);
  if (li) li.scrollIntoView({ block: "nearest" });
}

async function refreshFiles(keepName) {
  if (!cur) return;
  if (dual) {
    await ls(cur.cwd || cur.home || "/");
    await lsLocal(localCwd || null);
  } else if (fmode === "remote") await ls(cur.cwd || cur.home || "/");
  else await lsLocal(localCwd);
  if (keepName) selectByName(keepName, dual ? focusPane : fmode);
}

/* 改名 / 新建共用一个小输入框：WebView 里没有 window.prompt */
function askName(opt, run) {
  nameRun = run;
  $("name-title").textContent = opt.title || "新建文件夹";
  $("name-label").textContent = opt.label || "名字";
  $("name-ok").textContent = opt.okText || "确定";
  $("name-where").textContent = opt.where || fsDir();
  const input = $("name-input");
  input.value = opt.value || "";
  $("namebox").hidden = false;
  input.focus();
  const dot = input.value.lastIndexOf(".");
  if (opt.selectStem && dot > 0) input.setSelectionRange(0, dot);
  else input.select();
}
function closeName() { $("namebox").hidden = true; nameRun = null; }

function askConfirm(opt, run) {
  confirmRun = run;
  $("cf-title").textContent = opt.title || "删除";
  $("cf-msg").textContent = opt.message || "";
  $("cf-note").textContent = opt.note || "删除后不可恢复，不进回收站。";
  $("cf-ok").textContent = opt.okText || "删除";
  $("confirm").hidden = false;
  $("cf-cancel").focus();
}
function closeConfirm() { $("confirm").hidden = true; confirmRun = null; }

/* 服务器提问（keyboard-interactive）：后端问一轮、这里答一轮。
   弹窗只做一件事——把服务器原话摆出来，答案原样回传；取消即作废这次连接。 */
let authPrompt = null;

function openAuthPrompt(msg) {
  let req;
  try { req = JSON.parse(msg); } catch (_) { return; }
  authPrompt = req;
  const banner = [req.name, req.instructions].filter((x) => String(x || "").trim()).join(" · ");
  $("authp-note").textContent = banner || "该服务器要求交互式认证，请按提示逐项填写。";
  const box = $("authp-fields");
  box.textContent = "";
  (req.prompts || []).forEach((p, i) => {
    const wrap = document.createElement("div");
    wrap.className = "field";
    const label = document.createElement("span");
    label.className = "label";
    label.textContent = p.text || `第 ${i + 1} 项`;
    const input = document.createElement("input");
    input.type = p.echo ? "text" : "password";
    input.autocomplete = "off";
    input.spellcheck = false;
    input.dataset.i = String(i);
    wrap.append(label, input);
    box.append(wrap);
  });
  $("authp").hidden = false;
  const first = box.querySelector("input");
  if (first) first.focus();
}

function closeAuthPrompt() {
  $("authp").hidden = true;
  $("authp-fields").textContent = "";
  authPrompt = null;
}

async function submitAuthPrompt() {
  const req = authPrompt;
  if (!req) return;
  const answers = [...$("authp-fields").querySelectorAll("input")].map((i) => i.value);
  closeAuthPrompt();
  try {
    const ok = await call("ssh_auth_answer", { promptId: req.id, answers });
    if (!ok) toast("这条提问已过期：连接可能已经超时或断开");
  } catch (e) { toast(String(e && e.message ? e.message : e)); }
}

async function cancelAuthPrompt() {
  const req = authPrompt;
  closeAuthPrompt();
  if (!req) return;
  try { await call("ssh_auth_cancel", { promptId: req.id }); } catch (_) {}
  note("已取消服务器提问，本次连接作废");
}

/* 生成密钥：先选类型，生成完把私钥路径填回调用方（连接表单或凭据表单）。
   记住最后一把的路径，后端的「部署公钥」在没有配私钥的会话里也能用它。 */
const KEY_LAST = "portio.keypath";
let keygenRun = null;

function lastKeyPath() {
  try { return localStorage.getItem(KEY_LAST) || ""; } catch (_) { return ""; }
}
function setLastKeyPath(p) {
  try { if (p) localStorage.setItem(KEY_LAST, p); } catch (_) {}
}

function openKeygen(fill) {
  keygenRun = fill;
  setSeg("kg-kind", "ed25519");
  const last = lastKeyPath();
  $("kg-where").textContent = last
    ? `新密钥写在用户主目录的 .ssh 下，重名自动顺延、绝不覆盖。上次生成：${last}`
    : "新密钥写在用户主目录的 .ssh 下，重名自动顺延，绝不覆盖已有文件。";
  $("keygen").hidden = false;
  $("kg-ok").focus();
}
function closeKeygen() { $("keygen").hidden = true; keygenRun = null; }

async function doKeygen() {
  const kind = segOf("kg-kind") || "ed25519";
  const btn = $("kg-ok");
  btn.disabled = true; btn.textContent = "生成中…";
  try {
    const k = await call("ssh_keygen", {
      kind, comment: "portio",
      // 测试口：e2e 指到临时目录，正式跑留空＝后端默认的 ~/.ssh
      dir: window.__portioKeygenDir || null,
    });
    setLastKeyPath(k.privatePath);
    const run = keygenRun;
    closeKeygen();
    if (run) run(k);
    toast(`已生成 ${k.kind}（${k.bits} 位）：${k.privatePath}`);
  } catch (e) {
    toast(String(e && e.message ? e.message : e));
  } finally {
    btn.disabled = false; btn.textContent = "生成";
  }
}

/* 部署公钥：拿当前会话配的那把（没有就用最近生成的那把）追加到远端 authorized_keys。
   已在就一个字节都不写，也不碰既有权限。 */
async function deployKey() {
  if (!cur) return;
  if (cur.demo) { note("（演示）部署公钥"); return; }
  const key = (cur.t && cur.t.keyfile) || lastKeyPath();
  if (!key) {
    note("本会话没有配置私钥：先在连接设置里指定或生成一把，再部署");
    return;
  }
  try {
    const r = await call("ssh_deploy_key", { id: cur.id, keyPath: key });
    note(r.added ? `已把公钥追加到 ${r.target}` : `${r.target} 里已有这把公钥，未改动`);
  } catch (e) { toast(String(e && e.message ? e.message : e)); }
}

function doMkdir(inside) {
  if (!cur) return;
  const dir = inside || fsDir();
  if (!dir) return toast("请先打开一个目录，再新建文件夹");
  askName({ title: "新建文件夹", label: "文件夹名", where: dir, okText: "创建" }, async (raw) => {
    const name = String(raw || "").trim();
    const bad = badName(name);
    if (bad) return bad;
    const path = fsJoin(dir, name);
    if (cur.demo) { note(`（演示）新建文件夹 ${path}`); return ""; }
    try {
      if (fmode === "remote") await call("sftp_mkdir", { id: cur.id, path });
      else await call("local_mkdir", { path });
    } catch (err) { return String(err); }
    await refreshFiles(name);
    note(`已新建 ${name}`);
    return "";
  });
}

/* ---------- 批量重命名：三档规则（序号 / 正则替换 / 前后缀）共用一张预览表 ----------
   判据（design-spec §19）：预览阶段就把「非法名 / 批内重名 / 目录里已有 / 正则写错」标红，
   红一条就把「应用」关掉——不落盘、不留半套。名字没变的行标灰、不禁用，避免"全选后只想改一部分"被卡死。 */
let brenItems = [];
let brenKind = "remote";
let brenMode = "seq";

function brenJoin(dir, name) { return brenKind === "remote" ? joinRemote(dir, name) : joinLocal(dir, name); }
function brenDir(p) { return brenKind === "remote" ? parent(p) : parentDir(p); }
function brenSplit(name) {
  const i = name.lastIndexOf(".");
  return i > 0 ? { stem: name.slice(0, i), ext: name.slice(i) } : { stem: name, ext: "" };
}

function brenSetMode(m) {
  brenMode = m;
  for (const b of $("bren-mode").children) b.classList.toggle("on", b.dataset.v === m);
  $("bren-f-seq").hidden = m !== "seq";
  $("bren-f-regex").hidden = m !== "regex";
  $("bren-f-affix").hidden = m !== "affix";
  brenPaint();
}

/* 规则 → 新名。扩展名在「序号」与「前后缀」两档里都跟着源走（还能改），
   因为批量改名的场景十有八九是"同一批同类文件"，把扩展名一起抹掉谁都不要。 */
function brenNewName(f, i) {
  const { stem, ext } = brenSplit(f.name);
  if (brenMode === "seq") {
    const pre = $("bren-pre").value;
    const suf = $("bren-suf").value;
    const start = parseInt($("bren-start").value, 10);
    const pad = Math.max(1, Math.min(9, parseInt($("bren-pad").value, 10) || 1));
    const n = (Number.isFinite(start) ? start : 1) + i;
    return `${pre}${String(n).padStart(pad, "0")}${suf}${ext}`;
  }
  if (brenMode === "regex") {
    const pat = $("bren-pat").value;
    if (!pat) return f.name;
    try {
      return f.name.replace(new RegExp(pat, "g"), $("bren-rep").value);
    } catch (_) {
      return null; // 正则写错：整批标红，不静默当成"没匹配上"
    }
  }
  const pre = $("bren-pre2").value;
  const suf = $("bren-suf2").value;
  const raw = $("bren-ext").value.trim();
  const nextExt = raw ? (raw.startsWith(".") ? raw : `.${raw}`) : ext;
  return `${pre}${stem}${suf}${nextExt}`;
}

/* 预览：每行给出 kind（ok / same / bad）与一句 why。冲突判据三处都查——单个名字合不合法、
   批内有没有撞名、目录里有没有同名的（正在改的这一批不算，它们会挪走）。
   批内撞名要**两边都红**：三条都改成 same.log 时，只有后两条飘红会让人以为第一条能落，
   点下去照样整批失败——先把重名的每组数清楚，再逐行判。 */
function brenPlan() {
  const picked = new Set(brenItems.map((f) => f.name));
  const others = new Set(rowsNow(brenKind).map((r) => r.name).filter((n) => !picked.has(n)));
  const names = brenItems.map((f, i) => brenNewName(f, i));
  const tally = new Map();
  names.forEach((n) => {
    if (n === null || badName(n)) return;
    tally.set(n, (tally.get(n) || 0) + 1);
  });
  let regexBad = false;
  const rows = brenItems.map((f, i) => {
    const name = names[i];
    if (name === null) {
      regexBad = true;
      return { f, name: "—", kind: "bad", why: "正则有误" };
    }
    const bad = badName(name);
    if (bad) return { f, name, kind: "bad", why: bad };
    if (name === f.name) return { f, name, kind: "same", why: "未改动" };
    if ((tally.get(name) || 0) > 1) {
      return { f, name, kind: "bad", why: `与另外 ${tally.get(name) - 1} 项重名` };
    }
    if (others.has(name)) return { f, name, kind: "bad", why: "目录里已有同名" };
    return { f, name, kind: "ok", why: "" };
  });
  const bad = rows.filter((r) => r.kind === "bad").length;
  const same = rows.filter((r) => r.kind === "same").length;
  return { rows, bad, same, regexBad, ok: rows.filter((r) => r.kind === "ok").length };
}

function brenPaint() {
  if (!cur) return;
  const plan = brenPlan();
  const box = $("bren-list");
  box.textContent = "";
  if (!plan.rows.length) {
    const p = document.createElement("p");
    p.className = "p-empty";
    p.textContent = "没有选中的项";
    box.append(p);
  }
  for (const r of plan.rows) {
    const row = document.createElement("div");
    row.className = `bren-row ${r.kind}`;
    const old = document.createElement("span");
    old.className = "bren-old";
    old.textContent = r.f.name;
    const arrow = document.createElement("span");
    arrow.className = "bren-arrow";
    arrow.textContent = "→";
    const next = document.createElement("span");
    next.className = "bren-new";
    next.textContent = r.name;
    const why = document.createElement("span");
    why.className = "bren-why";
    why.textContent = r.why;
    row.append(old, arrow, next, why);
    box.append(row);
  }
  const parts = [`${plan.ok} 项将改名`];
  if (plan.same) parts.push(`${plan.same} 项未改动`);
  if (plan.bad) parts.push(`${plan.bad} 项冲突，先把规则改对`);
  $("bren-sum").textContent = parts.join(" · ");
  $("bren-ok").disabled = plan.bad > 0 || plan.ok === 0;
  $("bren-ok").textContent = plan.ok ? `应用（${plan.ok} 项）` : "应用";
}

function openBRename(kind) {
  if (!cur) return;
  brenKind = kind || fmode;
  const items = picked(brenKind);
  if (items.length < 2) {
    toast("批量重命名要选中至少两项");
    return;
  }
  brenItems = items.slice();
  $("bren-title").textContent = `批量重命名 · ${brenItems.length} 项`;
  $("bren-who").textContent = brenDir(brenItems[0].path);
  $("bren-pre").value = "";
  $("bren-suf").value = "";
  $("bren-start").value = "1";
  $("bren-pad").value = "3";
  $("bren-pat").value = "";
  $("bren-rep").value = "";
  $("bren-pre2").value = "";
  $("bren-suf2").value = "";
  $("bren-ext").value = "";
  $("bren").hidden = false;
  brenSetMode("seq");
}
function closeBRename() { $("bren").hidden = true; brenItems = []; }

async function applyBRename() {
  if (!cur || !brenItems.length) return;
  const plan = brenPlan();
  if (plan.bad) { toast("预览里有冲突，先把规则改对"); return; }
  const list = plan.rows.filter((r) => r.kind === "ok");
  if (!list.length) { toast("没有需要改名的项"); return; }
  const pairs = list.map((r) => ({ from: r.f.path, to: brenJoin(brenDir(r.f.path), r.name) }));
  $("bren-ok").disabled = true;
  try {
    if (cur.demo) {
      note(`（演示）已重命名 ${pairs.length} 项`);
    } else {
      const r = brenKind === "remote"
        ? await call("sftp_rename_many", { id: cur.id, pairs })
        : await call("local_rename_many", { pairs });
      const done = r?.done ?? 0;
      const failed = r?.failed || [];
      closeBRename();
      await refreshFiles();
      if (failed.length) {
        note(`已重命名 ${done} 项，${failed.length} 项没成`);
        showAlert(`有 ${failed.length} 项没改成：${failed.map((x) => `${baseName(x.from)} → ${baseName(x.to)}（${x.error}）`).join("；")}`);
      } else {
        note(`已重命名 ${done} 项`);
      }
      return;
    }
    closeBRename();
    await refreshFiles();
  } catch (err) {
    $("bren-sum").textContent = `没改成：${err}`;
  } finally {
    $("bren-ok").disabled = false;
  }
}

function doRename(f) {
  if (!f || !cur) return;
  const dir = fsParent(f.path);
  askName({
    title: "重命名", label: "新名字", value: f.name, where: dir,
    okText: "重命名", selectStem: !f.is_dir,
  }, async (raw) => {
    const name = String(raw || "").trim();
    const bad = badName(name);
    if (bad) return bad;
    if (name === f.name) return "名字没有变";
    const to = fsJoin(dir, name);
    if (cur.demo) { note(`（演示）${f.name} → ${name}`); return ""; }
    try {
      if (fmode === "remote") await call("sftp_rename", { id: cur.id, from: f.path, to });
      else await call("local_rename", { from: f.path, to });
    } catch (err) { return String(err); }
    await refreshFiles(name);
    note(`已重命名为 ${name}`);
    return "";
  });
}

/* 移动到…：只改目录、不改文件名。远端交给服务端的 rename（同盘一次系统调用完成）；
   跨分区时服务端顶回来，这里先什么都不改，再问用户要不要退成「复制后删」——
   「移动」和「复制一份再删」对用户是两种代价，不能替他选。 */
function doMove(f) {
  if (!f || !cur) return;
  const dir = fsParent(f.path);
  askName({
    title: `移动 ${f.name}`,
    label: "目标目录",
    value: dir,
    where: `→ ${f.name}`,
    okText: "移动",
  }, async (raw) => {
    const dest = String(raw || "").trim().replace(/[\\/]+$/, "");
    if (!dest) return "请填写目标目录";
    if (dest === dir) return "目标目录与当前目录相同";
    const to = fsJoin(dest, f.name);
    if (cur.demo) { note(`（演示）移动 ${f.name} 到 ${dest}`); return ""; }
    let r;
    try {
      if (fmode === "remote") r = await call("sftp_move", { id: cur.id, from: f.path, to, copyFallback: false });
      else r = await call("local_move", { from: f.path, to, copyFallback: false });
    } catch (err) { return String(err); }
    if (r && r.kind === "needs-copy") {
      // 目标处一个字节都还没有：先关掉输入框，把选择摆在确认框里
      closeName();
      askConfirm({
        title: `无法直接移动 ${f.name}`,
        message: r.reason || "服务端拒绝了这个路径的移动",
        note: "可改为「复制到目标位置，成功后再删除源」。目录较大时耗时较长。",
        okText: "复制后删除",
      }, async () => {
        const rr = fmode === "remote"
          ? await call("sftp_move", { id: cur.id, from: f.path, to, copyFallback: true })
          : await call("local_move", { from: f.path, to, copyFallback: true });
        await refreshFiles();
        if (rr && rr.kind === "copied") note(`已移动 ${f.name}（复制 ${rr.files} 个文件后删除源）`);
        else note(`已移动 ${f.name}`);
      });
      return "";
    }
    await refreshFiles();
    note(`已移动 ${f.name}`);
    return "";
  });
}

function doDelete(items) {  if (!cur || !items || !items.length) return;
  const one = items.length === 1;
  const list = items.map((f) => f.name).slice(0, 4).join("、") + (items.length > 4 ? ` 等 ${items.length} 项` : "");
  askConfirm({
    title: one ? `删除 ${items[0].name}` : `删除 ${items.length} 项`,
    message: one ? (items[0].is_dir ? `${items[0].name}（整个目录连内容）` : items[0].name) : list,
  }, async () => {
    let ok = 0;
    const fail = [];
    for (const f of items) {
      if (cur.demo) { note(`（演示）删除 ${f.name}`); ok++; continue; }
      try {
        // Tauri 2 的参数按 camelCase 匹配 Rust 的 snake_case（is_dir → isDir），
        // 写成 is_dir 会被判 missing required key，整条删除直接失败
        if (fmode === "remote") await call("sftp_remove", { id: cur.id, path: f.path, isDir: !!f.is_dir });
        else await call("local_remove", { path: f.path, isDir: !!f.is_dir });
        ok++;
      } catch (err) { fail.push(`${f.name}：${err}`); }
    }
    await refreshFiles();
    if (fail.length) showAlert(`有 ${fail.length} 项没删掉：${fail.join("；")}`);
    else note(`已删除 ${ok} 项`);
    return "";
  });
}

async function copyPath(f) {
  if (!f) return;
  const text = f.path;
  try {
    await navigator.clipboard.writeText(text);
    note("路径已复制");
  } catch (_) {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed"; ta.style.opacity = "0";
    document.body.append(ta); ta.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch (_) { ok = false; }
    ta.remove();
    toast(ok ? "路径已复制" : `复制失败：${text}`);
  }
}

/* ---------- 远端权限：rwx 三组与三位八进制互算 ---------- */
// 后端 sftp_chmod 收的是一个整数，语义却是八进制模式（上限 0o777）。
// 所以 755 必须先 parseInt("755", 8) → 493 再传；直接传 755 会被后端按「> 0o777」拒掉。
let permItems = [];

const permOctal = (mode) => (mode & 0o777).toString(8).padStart(3, "0");
function permRwx(mode) {
  const bits = ["r", "w", "x"];
  let out = "";
  for (const shift of [6, 3, 0]) for (let i = 0; i < 3; i++) out += (mode >> (shift + (2 - i))) & 1 ? bits[i] : "-";
  return out;
}
// FileItem.perm 是 `ls -l` 形态的串（`-rw-r--r--`），本地 Windows 给 `—`；解析不了就按 644 起步
function permModeOf(f) {
  const p = String((f && f.perm) || "");
  const m = p.match(/^[-d]([r-])([w-])([x-])([r-])([w-])([x-])([r-])([w-])([x-])$/);
  if (!m) return 0o644;
  const bits = [0o400, 0o200, 0o100, 0o040, 0o020, 0o010, 0o004, 0o002, 0o001];
  let mode = 0;
  for (let i = 0; i < 9; i++) if (m[i + 1] !== "-") mode |= bits[i];
  return mode;
}
function permFromInput() {
  const t = String($("perm-mode").value || "").trim();
  if (!/^[0-7]{1,3}$/.test(t)) return null;
  return parseInt(t, 8);
}
function permPaint(mode) {
  for (const box of $("perm-grid").querySelectorAll("input[data-bit]")) {
    box.checked = (mode & Number(box.dataset.bit)) !== 0;
  }
  $("perm-mode").value = permOctal(mode);
  $("perm-mode").classList.remove("bad");
  $("perm-pre").textContent = permRwx(mode);
}
function permReadGrid() {
  let mode = 0;
  for (const box of $("perm-grid").querySelectorAll("input[data-bit]")) {
    if (box.checked) mode |= Number(box.dataset.bit);
  }
  return mode;
}
function openPerm(items) {
  if (!cur || fmode !== "remote" || !items || !items.length) return;
  permItems = items;
  const one = items.length === 1;
  $("perm-title").textContent = one ? `权限 · ${items[0].name}` : `权限 · ${items.length} 项`;
  $("perm-who").textContent = one
    ? items[0].path
    : items.map((f) => f.name).slice(0, 4).join("、") + (items.length > 4 ? ` 等 ${items.length} 项` : "");
  $("perm-hint").textContent = one
    ? "只改权限位，不动内容与属主；去掉执行位前先确认它不是脚本或目录。"
    : `同一组权限会应用到 ${items.length} 项；只改权限位，不动内容与属主。`;
  permPaint(permModeOf(items[0]));
  $("perm").hidden = false;
  $("perm-mode").focus();
  $("perm-mode").select();
}
function closePerm() { $("perm").hidden = true; permItems = []; }

async function applyPerm() {
  if (!cur || !permItems.length) return;
  const mode = permFromInput();
  if (mode == null) {
    $("perm-mode").classList.add("bad");
    toast("权限需三位八进制数，例如 755");
    return;
  }
  const paths = permItems.map((f) => f.path);
  $("perm-ok").disabled = true;
  try {
    if (cur.demo) {
      note(`（演示）已把 ${paths.length} 项设为 ${permOctal(mode)}`);
    } else {
      const n = await call("sftp_chmod", { id: cur.id, paths, mode });
      note(`已设 ${n} 项权限为 ${permOctal(mode)}`);
    }
    closePerm();
    await ls(cur.cwd || cur.home || "/");
  } catch (err) {
    $("perm-hint").textContent = `没改成：${err}`;
  } finally {
    $("perm-ok").disabled = false;
  }
}

/* 右键 / 行尾「更多」共用一张菜单；空白处右键只有新建与刷新。
   菜单按「这一列是哪一栏」出项：双栏下两列同时可见，不能只看 fmode。 */
function ctxItems(f, kind) {
  const remote = (kind || fmode) === "remote";
  const items = [];
  if (!f) {
    items.push({ k: "mkdir", label: "新建文件夹", kbd: "Ctrl+Shift+N" });
    items.push({ k: "refresh", label: "刷新", kbd: "F5" });
    return items;
  }
  if (remote) {
    if (f.is_dir) items.push({ k: "open", label: "打开" });
    else if (isMediaName(f.name)) items.push({ k: "play", label: "播放" });
    else items.push({ k: "edit", label: "编辑" });
    items.push({ k: "download", label: f.is_dir ? "下载整个目录" : "下载" });
    // 另存：脚部只留一颗主操作，选路径这条出路挪到行的 ⋯ 里（单文件才有意义）
    if (!f.is_dir) items.push({ k: "save", label: "另存到…" });
  } else {
    if (f.is_dir) items.push({ k: "open", label: "打开" });
    else if (isMediaName(f.name)) items.push({ k: "play", label: "播放" });
    items.push({ k: "upload", label: f.is_dir ? "上传整个目录" : "上传" });
  }
  items.push({ sep: true });
  if (f.is_dir) items.push({ k: "mkdir", label: "在此新建文件夹" });
  // 目录大小只有远端才有意义（要真去走一遍子树），且同一目录正在统计时换成取消
  if (remote && f.is_dir) {
    items.push(dsz.job && dsz.path === f.path
      ? { k: "dirsize", label: "取消统计目录大小" }
      : { k: "dirsize", label: "统计目录大小" });
  }
  items.push({ k: "rename", label: "重命名", kbd: "F2" });
  // 批量改名只在多选时出项：单选已经有 F2 / 「重命名」，再多一条同义入口只添乱
  const nSel = selSet(kind || fmode).size;
  if (nSel >= 2) items.push({ k: "bren", label: `批量重命名（${nSel} 项）` });
  // 跨目录移动：远端走服务端 rename，跨分区被拒时再问要不要「复制后删」
  items.push({ k: "move", label: "移动到…" });
  // chmod 只在远端有意义：本机 Windows 没有 POSIX 权限位
  if (remote) items.push({ k: "perm", label: "权限…" });
  items.push({ k: "copy", label: "复制路径" });
  items.push({ sep: true });
  items.push({ k: "delete", label: "删除", kbd: "Del", danger: true });
  return items;
}

function ctxOpen(x, y, f, kind) {
  ctxTarget = f || null;
  ctxKind = kind || fmode;
  if (!cur) return;
  if (f && !selSet(ctxKind).has(rowsNow(ctxKind).indexOf(f))) {
    const rows = rowsNow(ctxKind);
    const idx = rows.indexOf(f);
    if (idx >= 0) clickRow(idx, { shiftKey: false, ctrlKey: false }, ctxKind);
  }
  const box = $("ctxmenu");
  box.textContent = "";
  for (const it of ctxItems(f, ctxKind)) {
    if (it.sep) {
      const s = document.createElement("div");
      s.className = "menu-sep";
      box.append(s);
      continue;
    }
    const b = document.createElement("button");
    b.type = "button";
    b.dataset.k = it.k;
    b.innerHTML = `<span>${esc(it.label)}</span>${it.kbd ? `<span class="kbd">${it.kbd}</span>` : ""}`;
    if (it.danger) b.classList.add("danger");
    box.append(b);
  }
  box.style.left = "0px";
  box.style.top = "0px";
  box.style.right = "auto";
  box.hidden = false;
  const r = box.getBoundingClientRect();
  box.style.left = Math.max(8, Math.min(x, window.innerWidth - r.width - 8)) + "px";
  box.style.top = Math.max(8, Math.min(y, window.innerHeight - r.height - 8)) + "px";
}
function ctxClose() { $("ctxmenu").hidden = true; ctxTarget = null; }

function ctxRun(k, f) {
  if (!cur) return;
  const kind = ctxKind;
  if (k === "mkdir") return doMkdir(f && f.is_dir ? f.path : fsDir());
  if (k === "refresh") return refreshFiles();
  if (!f) return;
  if (k === "open") return f.is_dir ? (kind === "remote" ? ls(f.path) : lsLocal(f.path)) : editRemote(f);
  if (k === "play") return playFile(f, kind);
  if (k === "edit") return editRemote(f);
  if (k === "download") return download(f);
  if (k === "save") return downloadAs(f);
  if (k === "upload") return upload(f);
  if (k === "rename") return doRename(f);
  if (k === "bren") return openBRename(kind);
  if (k === "move") return doMove(f);
  if (k === "perm") return openPerm(picked(kind).length ? picked(kind) : [f]);
  if (k === "delete") return doDelete(picked(kind).length ? picked(kind) : [f]);
  if (k === "copy") return copyPath(f);
  if (k === "dirsize") return dirSize(f, kind);
}

/* ---------- 远端文本编辑：读进来、改完写回原路径 ---------- */

async function editRemote(f) {
  if (!f || f.is_dir) return;
  const s = cur;
  if (!s) return;
  if (s.demo) { openEditor(f.path, demoText(f), f.size); return; }
  try {
    const r = await call("sftp_read_text", { id: s.id, path: f.path });
    openEditor(r.path || f.path, r.text, r.size);
  } catch (err) {
    // 二进制或超过 4 MiB 不往编辑框里塞，直接给一条下载的出路
    showAlert(`打不开 ${f.name}：${err}`, { label: "下载", run: () => download(f) });
  }
}

function openEditor(path, text, bytes) {
  editor = { path, name: baseName(path), original: String(text ?? ""), size: Number(bytes) || 0 };
  $("edit-title").textContent = `编辑 ${editor.name}`;
  $("edit-path").textContent = path;
  $("edit-meta").textContent = `${size(editor.size)} · 保存后写回原路径`;
  const ta = $("edit-text");
  ta.value = editor.original;
  ta.classList.remove("dirty");
  $("edit").hidden = false;
  ta.focus();
}

function editDirty() {
  return !!editor && $("edit-text").value !== editor.original;
}

function closeEditor(force) {
  if (!editor) { $("edit").hidden = true; return; }
  if (!force && editDirty()) {
    askConfirm({
      title: "放弃改动",
      message: `${editor.name} 还有改动没保存。`,
      note: "关掉就没了，远端文件保持原样。",
      okText: "放弃",
    }, () => { closeEditor(true); return ""; });
    return;
  }
  $("edit").hidden = true;
  editor = null;
}

async function saveEditor() {
  if (!editor || !cur) return;
  const s = cur;
  const text = $("edit-text").value;
  if (text === editor.original) { closeEditor(true); note("没有改动"); return; }
  const name = editor.name;
  $("edit-save").disabled = true;
  try {
    if (s.demo) {
      note(`（演示）已保存 ${name}`);
    } else {
      const n = await call("sftp_write_text", { id: s.id, path: editor.path, text });
      note(`已保存 ${name}（${size(n)}）`);
    }
    editor.original = text;
    $("edit-text").classList.remove("dirty");
    closeEditor(true);
    if (fmode === "remote") await ls(s.cwd || s.home || "/");
  } catch (err) {
    showAlert(`保存失败：${err}`);
  } finally {
    $("edit-save").disabled = false;
  }
}

/* ---------- 设置：主题 / 字号 / 密度 / 强调色 / 终端 ---------- */

const SETTINGS_KEY = "portio.settings.v1";
const ACCENTS = ["blue", "cyan", "green", "orange", "purple"];
const SCHEME_KEY = "portio.termScheme";
const SCHEME_ANSI = ["black", "red", "green", "yellow", "blue", "magenta", "cyan", "white"];
const SCHEME_STATUS = [...SCHEME_ANSI, ...SCHEME_ANSI.map((k) => "bright" + k[0].toUpperCase() + k.slice(1))];
// token-ok-begin: xterm ANSI 16 色是终端语义色，由配色方案定义，不是界面令牌
const DEFAULT_ANSI = {
  black: "#000000", red: "#cd0000", green: "#00cd00", yellow: "#cdcd00",
  blue: "#0000ee", magenta: "#cd00cd", cyan: "#00cdcd", white: "#e5e5e5",
  brightBlack: "#7f7f7f", brightRed: "#ff0000", brightGreen: "#00ff00", brightYellow: "#ffff00",
  brightBlue: "#5c5cff", brightMagenta: "#ff00ff", brightCyan: "#00ffff", brightWhite: "#ffffff",
};
// token-ok-end

function readSettings() {
  try { return JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}") || {}; } catch (_) { return {}; }
}

function normHex(v) {
  const m = String(v ?? "").trim().match(/^#?([0-9a-f]{6})(?:[0-9a-f]{2})?$/i);
  return m ? "#" + m[1].toLowerCase() : null;
}
function readTermScheme() {
  try {
    const s = JSON.parse(localStorage.getItem(SCHEME_KEY) || "null");
    if (!s || !normHex(s.background) || !normHex(s.foreground)) return null;
    const out = { name: String(s.name || "导入的配色").slice(0, 40) };
    out.background = normHex(s.background);
    out.foreground = normHex(s.foreground);
    out.selectionBackground = normHex(s.selectionBackground) || null;
    out.cursor = normHex(s.cursor) || null;
    for (const k of SCHEME_ANSI) {
      out[k] = normHex(s[k]) || DEFAULT_ANSI[k];
      out["bright" + k[0].toUpperCase() + k.slice(1)] =
        normHex(s["bright" + k[0].toUpperCase() + k.slice(1)]) || DEFAULT_ANSI["bright" + k[0].toUpperCase() + k.slice(1)];
    }
    return out;
  } catch (_) { return null; }
}
function baseScheme() {
  const s = {
    name: "当前配色",
    background: cssToken("--term-bg") || "#000000", // token-ok: 令牌读不到时兜底黑底
    foreground: cssToken("--term-fg") || "rgba(255,255,255,.85)", // token-ok: 同上，兜底浅字
    selectionBackground: cssToken("--term-selection") || null,
  };
  for (const k of SCHEME_STATUS) s[k] = DEFAULT_ANSI[k];
  return s;
}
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
    const k = line.slice(0, eq).toLowerCase().replace(/\s+/g, "");
    const v = line.slice(eq + 1).trim();
    if (v) sections.get(cur)[k] = v;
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
  for (const [k, v] of Object.entries(m)) {
    const field = aliases[k];
    const hex = normHex(v);
    if (!field || !hex) continue;
    out[field] = hex;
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
  const hex = (v) => (normHex(v) || "#000000").slice(1); // token-ok: 非法色值的占位，导出 xcs 用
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
function schemePalette() {
  const s = readTermScheme();
  if (!s) return null;
  const out = {
    background: s.background,
    foreground: s.foreground,
    cursor: s.cursor || cssToken("--primary") || "#1677ff", // token-ok: 末档兜底品牌蓝
    selectionBackground: s.selectionBackground || "rgba(0,136,255,.35)", // token-ok: 末档兜底选中底色
  };
  for (const k of SCHEME_STATUS) out[k] = s[k];
  return out;
}
function syncSchemeName() {
  const el = $("scheme-name");
  if (!el) return;
  const s = readSettings();
  const mode = s.termTheme || "auto";
  const scheme = readTermScheme();
  if (mode === "custom") {
    el.textContent = scheme ? `${scheme.name} · 自定义` : "还没有自定义配色；先导入 .xcs";
  } else if (mode === "auto") {
    el.textContent = "跟随界面深浅 · 导入 .xcs 可覆盖";
  } else {
    el.textContent = `${mode === "dark" ? "暗" : "亮"}色终端 · 导入 .xcs 可覆盖`;
  }
}
async function schemeImport() {
  let picked = null;
  if (core) {
    try { picked = await call("scheme_pick", {}); }
    catch (err) { toast(`方案读取失败：${err}`); return; }
    if (!picked) return;
  } else {
    picked = await new Promise((resolve) => {
      const input = document.createElement("input");
      input.type = "file";
      input.accept = ".xcs,text/plain";
      input.onchange = () => {
        const f = input.files && input.files[0];
        if (!f) return resolve(null);
        const r = new FileReader();
        r.onload = () => resolve({ name: f.name.replace(/\.xcs$/i, ""), text: String(r.result || "") });
        r.onerror = () => resolve(null);
        r.readAsText(f);
      };
      input.click();
    });
    if (!picked) return;
  }
  try {
    const scheme = parseXcs(picked.text, picked.name);
    localStorage.setItem(SCHEME_KEY, JSON.stringify(scheme));
    saveSettings({ termTheme: "custom" });
    syncSchemeName();
    toast(`已导入配色：${scheme.name}`);
  } catch (err) {
    toast(`方案读取失败：${err && err.message ? err.message : err}`);
  }
}
async function schemeExport() {
  const mode = readSettings().termTheme || "auto";
  const scheme = readTermScheme();
  const pal = mode === "custom" && scheme ? scheme : { ...baseScheme(), ...termPalette() };
  const name = (mode === "custom" && scheme ? scheme.name : (mode === "auto" ? "Portio" : mode)) || "Portio 配色";
  const text = schemeXcs({ ...pal, name });
  if (!core) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
    a.download = `${String(name).replace(/[/\\:*?"<>|]/g, "-") || "Portio 配色"}.xcs`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    toast("浏览器环境按下载处理；桌面端将打开保存对话框");
    return;
  }
  try {
    const path = await call("scheme_save", { defaultName: name, text });
    if (path) toast(`已导出：${path}`);
  } catch (err) { toast(`方案导出失败：${err}`); }
}

function termPalette() {
  const s = readSettings();
  const auto = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  const mode = s.termTheme && s.termTheme !== "auto" ? s.termTheme
    : (s.theme && s.theme !== "auto" ? s.theme : auto);
  if (mode === "custom") {
    const custom = schemePalette();
    if (custom) return custom;
  }
  const light = mode === "light" || (mode === "custom" && !window.matchMedia("(prefers-color-scheme: dark)").matches);
  const primary = getComputedStyle(document.documentElement).getPropertyValue("--primary").trim() || "#1677ff"; // token-ok: 兜底品牌蓝
  // 底色与字色一律取终端令牌：容器那一圈边距就是 var(--term-bg)，
  // 两处各写一套会在暗色下露出「画布比边距更黑」的接缝（历史值 #000000 / #ffffff）。
  const termBg = cssToken("--term-bg");
  const termFg = cssToken("--term-fg");
  return {
    background: termBg || (light ? "#ffffff" : "#000000"), // token-ok: 令牌缺失时兜底
    foreground: termFg || (light ? "rgba(0,0,0,.88)" : "rgba(255,255,255,.85)"), // token-ok: 同上
    cursor: primary,
    selectionBackground: light ? "rgba(0,136,255,.28)" : "rgba(0,136,255,.35)", // token-ok: 选中底色，没有令牌
  };
}

/** 续传设置：档位 + 阈值（KB）。坏值一律回落到「自动 / 100 KB」，跟后端出厂值一致。 */
function resumePref() {
  const s = readSettings();
  const mode = ["off", "auto", "always"].includes(s.resumeMode) ? s.resumeMode : "auto";
  const n = Number(s.resumeMinKb);
  const kb = Number.isFinite(n) && n >= 0 ? Math.min(1048576, Math.floor(n)) : 100;
  return { mode, kb };
}

/** 并发读片深度：只认 1/4/6/8，其余一律回落到出厂 6（跟后端夹紧口径一致）。 */
function prefetchPref() {
  const n = Number(readSettings().prefetchDepth);
  return [1, 4, 6, 8].includes(n) ? n : 6;
}

/** 传完核对：只认 true，其余一律关（出厂关：核对要多跑一次远端 sha256）。 */
function verifyPref() {
  return readSettings().verifyAfter === true;
}

/** 导出核对台账成 CSV。台账在后端，前端只管要一个保存框与一句结果。 */
async function verifyExport() {
  if (!core) {
    toast("导出需在桌面端执行");
    return;
  }
  try {
    const path = await call("verify_export", { target: null });
    if (path) toast(`已导出：${path}`);
  } catch (err) {
    toast(`导出失败：${err}`);
  }
}

/** 最近几条核对记录（只读）：台账在后端，前端只按行画，不做过滤、不给编辑与删除。
    条数固定 8——设置页是一屏一组，写成可翻页就又多一层容器；要全量就看导出的 CSV。 */
const VFY_SHOW = 8;

/** 两端路径压成文件名：一行只有 24 高，路径交给 title。 */
function vfyBrief(p) {
  const s = String(p || "");
  const i = Math.max(s.lastIndexOf("/"), s.lastIndexOf("\\"));
  return i >= 0 ? s.slice(i + 1) : s;
}

/** 三态说法跟队列行、CSV 用同一套词。 */
function vfyVerdict(r) {
  return r.ok === true ? "一致" : r.ok === false ? "不一致" : "未核对";
}

function vfyRowHtml(r) {
  const ok = r.ok === true ? "ok" : r.ok === false ? "bad" : "unk";
  const ts = String(r.ts || "").replace(/^\d{4}-/, "").slice(0, 11);
  const way = r.dir === "download" ? "下载" : "上传";
  const tip = `${r.who || ""}\n${r.local || ""}\n→ ${r.remote || ""}`;
  return `<li class="vfy-row" data-ok="${ok}" title="${esc(tip)}">`
    + `<span class="vfy-t">${esc(ts)}</span>`
    + `<span class="vfy-w">${way}</span>`
    + `<span class="vfy-k ${ok}">${vfyVerdict(r)}</span>`
    + `<span class="vfy-n">${esc(vfyBrief(r.remote || r.local))}</span></li>`;
}

/** 画一次：给设置·传输用，也给 e2e 用来在同一份二进制里重画。返回画出来的条数。 */
async function vfyPaint() {
  const box = $("vfy-recent");
  const ul = $("vfy-rows");
  const empty = $("vfy-empty");
  if (!box || !ul || !empty) return 0;
  if (!core) {
    box.hidden = true;
    empty.hidden = false;
    empty.textContent = "核对记录只在桌面版里读得到";
    return 0;
  }
  let recs = [];
  try { recs = (await call("verify_history", { limit: VFY_SHOW })) || []; } catch (_) { recs = []; }
  ul.innerHTML = recs.map(vfyRowHtml).join("");
  box.hidden = recs.length === 0;
  empty.hidden = recs.length > 0;
  if (!recs.length) empty.textContent = "尚无核对记录。启用核对并完成一次传输后，此处将新增记录。";
  return recs.length;
}

function saveSettings(patch) {
  const s = { ...readSettings(), ...patch };
  try { localStorage.setItem(SETTINGS_KEY, JSON.stringify(s)); } catch (_) {}
  applySettings(s);
  return s;
}

function applySettings(s) {
  const root = document.documentElement;
  root.dataset.theme = s.theme && s.theme !== "auto" ? s.theme : "";
  root.dataset.accent = ACCENTS.includes(s.accent) ? s.accent : "blue";
  root.dataset.uiSize = String(s.uiSize || 14);
  root.dataset.density = s.density || "normal";
  const on = (id, v) => { for (const b of $(id).children) b.classList.toggle("on", b.dataset.v === String(v)); };
  on("s-theme", s.theme || "auto");
  // 主题行右侧那格状态：只在「跟随系统」时写「现在：亮 / 暗」——用户抱怨「跟系统不一致」，
  // 缺的正是「这一档此刻解析成什么」这一个事实。固定档留空（它自己就是答案），但格子始终在，
  // 切档时行宽不跳。系统在运行中换主题会重新走到这里，所以这格跟着变。
  if ($("s-theme-now")) {
    const tm = s.theme === "light" || s.theme === "dark" ? s.theme : "auto";
    $("s-theme-now").textContent =
      tm === "auto" ? (themeResolved("auto") === "dark" ? "现在：暗" : "现在：亮") : "";
  }
  on("s-font", s.uiSize || 14);
  on("s-density", s.density || "normal");
  on("s-splitdef", s.splitDef || "even");
  if ($("s-splitmem")) $("s-splitmem").checked = s.splitMem !== false;
  // 文件面板打开时的两态：浮在上面（默认，终端不变宽）/ 挤开终端（并排一栏）。
  // 只切 body 上的一个类，宽度让位全在 CSS 里（body.drawer-push #views{right:--drawer-w}）。
  const dmode = s.drawerMode === "push" ? "push" : "overlay";
  on("s-drawermode", dmode);
  document.body.classList.toggle("drawer-push", dmode === "push");
  on("s-term-font", s.termFont || 13);
  on("s-term-theme", s.termTheme || "auto");
  if ($("s-accent")) for (const b of $("s-accent").children) b.classList.toggle("on", b.dataset.v === (s.accent || "blue"));
  // 续传：界面状态与后端策略必须同一份。改档位、改阈值都走这里下发，传输线程现取现用。
  const rp = resumePref();
  on("s-resume", rp.mode);
  if ($("s-resume-min")) {
    $("s-resume-min").value = String(rp.kb);
    $("s-resume-min").disabled = rp.mode !== "auto";
  }
  if (core) call("resume_settings_set", { mode: rp.mode, minKb: rp.kb }).catch(() => {});
  // 读前取：档位进后端，之后所有下载现取现用。界面高亮与后端同一个数。
  const pf = prefetchPref();
  if ($("s-prefetch")) on("s-prefetch", pf);
  if (core) call("prefetch_settings_set", { depth: pf }).catch(() => {});
  if ($("s-verify")) $("s-verify").checked = verifyPref();
  if ($("s-recon")) $("s-recon").checked = reconPref();
  // 分屏比例：改默认档 / 打开「记住上次」都要立刻按新口径重画（此刻没分屏就只更新把手状态）
  paintRatio();
  bgPaint();
  traySync();
  syncSchemeName();

  // 终端跟着设置走：字号改 options 后重排，配色改 theme；holder 底色永远跟终端背景同一个色，
  // 不然 padding 那一圈会露出窗口底色（浅色界面 + 深色终端时最刺眼）
  const pal = termPalette();
  for (const sess of S.values()) {
    try {
      sess.term.options.fontSize = Number(s.termFont || 13);
      sess.term.options.theme = pal;
      const holder = sess.view.querySelector(".term-holder");
      if (holder) holder.style.background = pal.background || "";
      sess.fit.fit();
    } catch (_) {}
  }
  // 窗口主题交给后端：解析后的亮/暗决定窗口底色，选的那一档决定要不要钉住系统配色偏好。
  // 「跟随系统」时窗口必须不设主题，否则 WebView2 的 prefers-color-scheme 会被钉死，
  // 系统是浅色而界面还是暗的——这就是「跟随系统跟不动」的根。
  themeSync(s);
}

/** 用户选的主题档位：auto | light | dark。缺省当 auto。 */
function themeMode(s) {
  const m = (s && s.theme) || readSettings().theme;
  return m === "light" || m === "dark" ? m : "auto";
}

/** 现在这一档实际要画成什么：auto 时问系统，其余照抄档位。 */
function themeResolved(mode) {
  if (mode === "light" || mode === "dark") return mode;
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

/** 把「档位 + 解析结果」报给后端：档位落 theme_mode.txt、结果落 theme.txt（下次启动定底色）。 */
function themeSync(s) {
  if (!core) return;
  const mode = themeMode(s);
  call("ui_theme_set", { theme: themeResolved(mode), mode }).catch(() => {});
}

/* ---------- 连接表单：新建 / 编辑 / 删除 ---------- */

let editingRec = null;
let editingKey = "";

function connAuth() {
  return [...$("c-auth").children].find((b) => b.classList.contains("on"))?.dataset.v || "password";
}
function segOf(id) {
  return [...$(id).children].find((b) => b.classList.contains("on"))?.dataset.v || "";
}
function setSeg(id, v) {
  for (const b of $(id).children) b.classList.toggle("on", b.dataset.v === v);
}
function setConnAuth(v) {
  for (const b of $("c-auth").children) b.classList.toggle("on", b.dataset.v === v);
  $("c-pass-field").hidden = v !== "password";
  $("c-key-field").hidden = v !== "key";
  $("c-agent-field").hidden = v !== "agent";
}

/* 跳板链：一跳一段，段序＝连接顺序。最多 3 跳——再多就不是 SSH 客户端该管的事，
   每加一跳多一次握手与一次指纹确认，界面也会长到一屏放不下。 */
const JUMP_MAX = 3;

function jumpRowHtml(hop, i) {
  return `<div class="jump-hop" data-i="${i}">
    <div class="jump-hop-head">
      <span class="jump-no">第 ${i + 1} 跳</span>
      <button type="button" class="btn btn-sm jump-del" aria-label="移除第 ${i + 1} 跳">移除</button>
    </div>
    <div class="grid2">
      <label class="field"><span class="label">主机</span><input data-f="host" value="${esc(hop.host || "")}" spellcheck="false"></label>
      <label class="field field-port"><span class="label">端口</span><input data-f="port" value="${hop.port || 22}" inputmode="numeric" spellcheck="false"></label>
    </div>
    <div class="grid2">
      <label class="field"><span class="label">用户名</span><input data-f="user" value="${esc(hop.user || "")}" spellcheck="false"></label>
      <label class="field"><span class="label">口令</span><input data-f="pass" type="password" autocomplete="off" placeholder="留空则连接时询问"></label>
    </div>
  </div>`;
}

function jumpRows() {
  return [...$("c-jumps").children].map((el) => {
    const v = (f) => el.querySelector(`[data-f="${f}"]`)?.value ?? "";
    return { host: v("host").trim(), port: Number(v("port")) || 22, user: v("user").trim(), password: v("pass") || null };
  });
}

function renderJumps(hops) {
  const box = $("c-jumps");
  box.innerHTML = hops.map(jumpRowHtml).join("");
  const n = box.children.length;
  $("c-jump-add").disabled = n >= JUMP_MAX;
  $("c-jump-hint").textContent = n
    ? `共 ${n} 跳，从第一跳排到最后一跳`
    : `从第一跳排到最后一跳，最多 ${JUMP_MAX} 跳`;
  for (const b of box.querySelectorAll(".jump-del")) {
    b.addEventListener("click", () => {
      const rows = jumpRows();
      rows.splice(Number(b.closest(".jump-hop").dataset.i), 1);
      renderJumps(rows);
    });
  }
}

// agent 能不能用直接决定「ssh-agent」这一档点不点得动；选了却在保存后连不上，比不给这个选项更糟。
async function paintAgentOption() {
  const st = await probeAgent(false);
  const ok = !!st.available && st.keys > 0;
  $("c-auth-agent").disabled = !ok;
  $("c-agent-note").textContent = agentNote(st);
  $("c-fwd-agent").disabled = !ok;
  if (!ok) {
    $("c-fwd-agent").checked = false;
    if (connAuth() === "agent") setConnAuth("password");
  }
}

async function openConn(rec) {
  editingRec = rec || null;
  editingKey = rec ? key(rec) : "";
  $("conn-title").textContent = rec ? "编辑连接" : "新建连接";
  $("c-del").hidden = !rec;
  $("c-name").value = rec?.name || "";
  $("c-host").value = rec?.host || "";
  $("c-port").value = rec?.port || 22;
  $("c-user").value = rec?.user || "";
  $("c-pass").value = "";
  $("c-key").value = rec?.keyfile || "";
  setConnAuth(rec?.auth === "key" ? "key" : rec?.auth === "agent" ? "agent" : "password");
  $("c-fwd-agent").checked = rec?.forwardAgent === true || rec?.forward_agent === true;
  const t0 = { user: rec?.user || "", host: rec?.host || "", port: rec?.port || 22 };
  const hops = rec ? await jumpsOf(rec, t0) : [];
  renderJumps(hops);
  $("c-jump-wrap").open = hops.length > 0;
  paintAgentOption();
  const lg = rec?.log || null;
  $("c-log-on").checked = !!lg?.on;
  $("c-log-ask").checked = !!lg?.ask;
  $("c-log-dir").value = lg?.dir || "";
  $("c-log-tpl").value = lg?.tpl || "{name}-{date}.log";
  setSeg("c-log-scope", lg?.scope === "all" ? "all" : "text");
  setSeg("c-log-mode", lg?.mode === "new" ? "new" : "append");
  $("c-log-wrap").open = !!lg?.on;
  $("c-keep-pass").checked = !!rec?.remember;
  $("conn").hidden = false;
  (rec?.host ? $("c-name") : $("c-host")).focus();
}
function closeConn() { $("conn").hidden = true; editingRec = null; editingKey = ""; }

async function upsertRecord(rec, replaceKey) {
  const { text } = await readStore();
  let st = { version: 1, records: [] };
  if (text) { try { st = JSON.parse(text); } catch (_) {} }
  const recs = Array.isArray(st.records) ? st.records : [];
  if (replaceKey && replaceKey !== key(rec)) {
    const old = recs.findIndex((r) => key(r) === replaceKey);
    if (old >= 0) recs.splice(old, 1);
  }
  const i = recs.findIndex((r) => key(r) === key(rec));
  if (i >= 0) recs[i] = { ...recs[i], ...rec }; else recs.push(rec);
  st.records = recs;
  st.version = st.version || 1;
  try {
    await call("sessions_write", { json: JSON.stringify(st) });
  } catch (err) {
    toast(`保存连接失败：${err}`);
    return false;
  }
  await loadRecent();
  return true;
}

// 删除走两步：第一次点变成"再点一次"，第二次才真删。比 confirm() 顺手，也不会误删。
async function delRecord(li, r) {
  const btn = li.querySelector('[data-op="del"]');
  if (li.dataset.arm !== "1") {
    li.dataset.arm = "1";
    btn.style.color = "var(--error)";
    btn.title = "再点一次删除";
    setTimeout(() => { if (li.isConnected) { li.dataset.arm = ""; btn.style.color = ""; btn.title = "删除这台"; } }, 3000);
    return;
  }
  await removeRecord(r);
}

async function removeRecord(r) {
  const { text } = await readStore();
  let st = { version: 1, records: [] };
  if (text) { try { st = JSON.parse(text); } catch (_) {} }
  st.records = (st.records || []).filter((x) => key(x) !== key(r));
  try {
    await call("sessions_write", { json: JSON.stringify(st) });
    toast(`已删除 ${r.name || r.user + "@" + r.host}`);
  } catch (err) {
    toast(`删除失败：${err}`);
  }
  await loadRecent();
}

async function saveConn(e) {
  e.preventDefault();
  const host = $("c-host").value.trim();
  const user = $("c-user").value.trim();
  const port = Number($("c-port").value) || 22;
  if (!host) { toast("主机不能为空"); $("c-host").focus(); return; }
  if (!user) { toast("用户名不能为空"); $("c-user").focus(); return; }
  const auth = connAuth();
  const keyfile = auth === "key" ? $("c-key").value.trim() : "";
  const password = auth === "password" ? $("c-pass").value : "";
  const forwardAgent = auth === "agent" ? $("c-fwd-agent").checked : false;

  // 跳板链：逐段校验，错在哪一段就报哪一段——三跳里只说「跳板机填错了」等于没说。
  const typed = jumpRows();
  const jumps = [];
  for (let i = 0; i < typed.length; i++) {
    const h = typed[i];
    if (!h.host) { toast(`第 ${i + 1} 跳的主机不能为空`); return; }
    if (!h.user) { toast(`第 ${i + 1} 跳的用户名不能为空`); return; }
    jumps.push({
      host: h.host,
      port: h.port,
      user: h.user,
      keyfile: null,
      // 本次选了 agent 认证，跳板机默认同样走 agent；不记这一项就只能靠猜
      useAgent: auth === "agent" ? true : null,
      password: h.password,
    });
  }

  const rememberPass = $("c-keep-pass").checked;
  const logOn = $("c-log-on").checked;
  const log = {
    on: logOn,
    dir: logOn ? $("c-log-dir").value.trim() : "",
    tpl: logOn ? ($("c-log-tpl").value.trim() || "{name}-{date}.log") : "{name}-{date}.log",
    scope: logOn ? segOf("c-log-scope") : "text",
    mode: logOn ? segOf("c-log-mode") : "append",
    ask: logOn ? $("c-log-ask").checked : false,
  };
  const rec = {
    name: $("c-name").value.trim(),
    host, port, user, auth,
    keyfile: keyfile || null,
    useAgent: auth === "agent",
    forwardAgent,
    // 清单里只存跳板「是谁」，口令一个字都不许落进 sessions.json
    jumps: jumps.length ? jumps.map((h) => ({ host: h.host, port: h.port, user: h.user, keyfile: null, useAgent: h.useAgent })) : null,
    log: logOn ? log : null,
    remember: rememberPass,
    last_used: Date.now(),
  };
  if (!(await upsertRecord(rec, editingKey))) return;

  const t = { host, port, user, keyfile: keyfile || "", name: rec.name, log: rec.log, useAgent: auth === "agent", forwardAgent };
  // 每跳口令按序号分开存：三跳共用一条键会互相覆盖
  if (rememberPass) {
    for (let i = 0; i < jumps.length; i++) {
      const pw = jumps[i].password;
      if (pw) { try { await call("cred_set", { key: jkeyAt(t, i), password: pw }); } catch (_) {} }
    }
  }
  // 取消勾选就把各跳口令全从凭据库里撤掉，别留个还在生效的尾巴
  if (!rememberPass) { try { await call("cred_forget", { key: ckey(t) }); } catch (_) {} }
  for (let i = 0; i < JUMP_MAX; i++) {
    const k = jkeyAt(t, i);
    if (!rememberPass) { try { await call("cred_forget", { key: k }); } catch (_) {} }
    else if (i >= jumps.length) { try { await call("cred_forget", { key: k }); } catch (_) {} }
  }
  closeConn();
  // 口令留空时不硬连一次再报"缺少认证方式"，直接进补全弹窗。
  // 这里带的是内存里那份 jumps（含刚填的跳板口令），不是落盘用的副本。
  if (auth === "password" && !password) {
    ask({ ...t, jumps });
    return;
  }
  await connect(t, rememberPass ? password : "", keyfile, false, null, rememberPass && (!!password || auth === "agent"));
}

/* ---------- 已知主机 ---------- */

let hostRows = [];

async function openHosts() {
  $("hosts").hidden = false;
  $("hosts-q").value = "";
  const ul = $("hosts-list");
  ul.innerHTML = `<li class="h-empty">读取中…</li>`;
  try { $("hosts-path").textContent = await call("hosts_path"); } catch (_) { $("hosts-path").textContent = ""; }
  try { hostRows = await call("hosts_list") || []; } catch (err) { ul.innerHTML = `<li class="h-empty">读不到：${esc(String(err))}</li>`; return; }
  renderHosts("");
}

function renderHosts(q) {
  const ul = $("hosts-list");
  const needle = String(q || "").trim().toLowerCase();
  if (!hostRows.length) { ul.innerHTML = `<li class="h-empty">还没有记过任何主机指纹</li>`; return; }
  const rows = needle
    ? hostRows.filter((r) => `${r.host}:${r.port} ${r.fingerprint}`.toLowerCase().includes(needle))
    : hostRows;
  if (!rows.length) { ul.innerHTML = `<li class="h-empty">没有匹配的主机</li>`; return; }
  ul.textContent = "";
  for (const r of rows) {
    const li = document.createElement("li");
    li.innerHTML = `<span class="h-main"><span class="h-host">${esc(r.host)}:${esc(r.port)}</span>
      <button class="btn btn-sm btn-text" data-copy="1" title="复制完整指纹">复制</button>
      <button class="btn btn-sm btn-text danger-text" data-forget="1">忘记</button></span>
      <span class="h-fp">${esc(r.fingerprint)}</span>`;
    li.querySelector("[data-copy]").addEventListener("click", async () => {
      if (await writeClipboardText(r.fingerprint)) {
        toast(`已复制 ${r.host}:${r.port} 的完整指纹`);
      } else {
        toast("复制失败：剪贴板不可用");
      }
    });
    li.querySelector("[data-forget]").addEventListener("click", async () => {
      try {
        await call("hosts_forget", { host: r.host, port: r.port });
        hostRows = hostRows.filter((x) => !(x.host === r.host && Number(x.port) === Number(r.port)));
        renderHosts($("hosts-q").value);
        // 指纹记录被删：同机判断的凭据没了，活会话的提示要跟着退场
        twinRescan().catch(() => {});
        toast(`已忘记 ${r.host}:${r.port}`);
      } catch (err) { toast(`忘记失败：${err}`); }
    });
    ul.append(li);
  }
}

/* ---------- 会话面板：已打开 + 已保存 ---------- */
// 终端里换机器不该先关掉当前连接、退回门厅再找一遍。
// 这里把「已经开着的」和「存过的」放在一张列表里，搜索 + 方向键 + 回车即可。

let palRows = [];
let palIdx = -1;

const recLabel = (r) => String(r?.name || "").trim();
const recAddr = (r) => `${r?.user || "?"}@${r?.host || "?"}${r?.port && r.port !== 22 ? ":" + r.port : ""}`;

async function openSessions() {
  $("palette").hidden = false;
  $("btn-sessions").dataset.open = "1";
  $("p-q").value = "";
  palIdx = -1;
  palTab("sess");
  renderSessions("");
  $("p-q").focus();
  // 清单以磁盘为准：门厅那次读到的可能已经被别的窗口改过
  try { await loadRecent(); } catch (_) {}
  if (!$("palette").hidden) renderSessions($("p-q").value);
}

function closeSessions() {
  $("palette").hidden = true;
  delete $("btn-sessions").dataset.open;
  if (cur) { try { cur.term.focus(); return; } catch (_) {} }
  $("go")?.focus();
}

/* ---------- 端口转发：local / remote / dynamic ---------- */
// 参数坑：Tauri 只把命令顶层参数转 camelCase，spec 里的字段走 serde 原名，
// 所以必须是 bind_host / bind_port / target_host / target_port；写成驼峰会被判 missing key。

let fwdKind = "local";
let fwdRows = [];
const FWD_LABEL = { local: "本地", remote: "远程", dynamic: "动态" };

function fwdSession() {
  return cur && !cur.demo && cur.state !== "closed" ? cur : null;
}

function palTab(t) {
  for (const b of $("p-tabs").children) {
    const on = b.dataset.t === t;
    b.classList.toggle("on", on);
    b.setAttribute("aria-selected", on ? "true" : "false");
  }
  $("p-sess").hidden = t !== "sess";
  $("p-fwd").hidden = t !== "fwd";
  if (t === "fwd") { fwdPaintKind(); fwdRefresh(); }
}

function fwdPaintKind() {
  for (const b of $("fwd-kind").children) b.classList.toggle("on", b.dataset.v === fwdKind);
  const dynamic = fwdKind === "dynamic";
  $("fwd-arrow").hidden = dynamic;
  $("fwd-host").closest(".fwd-target").hidden = dynamic;
  $("fwd-tport-wrap").hidden = dynamic;
  $("fwd-hint").textContent = dynamic
    ? "动态转发只要本地端口：把浏览器或系统的 SOCKS5 指向 127.0.0.1:该端口即可。"
    : fwdKind === "remote"
      ? "远程转发：在服务器上监听这个端口，流量送回本机目标。默认只绑服务器 127.0.0.1，需对外时在高级里显式开启。"
      : "本地转发：本机监听这个端口，经 SSH 送到服务器侧能访问的目标。本地端口填 0 由系统分配。";
  $("fwd-lan-label").textContent = fwdKind === "remote" ? "高级 · 服务器对外" : "高级 · 局域网";
  $("fwd-lan-wrap").title = fwdKind === "remote"
    ? "默认只在服务器 127.0.0.1 监听；勾选后按 0.0.0.0 监听，能否从外部连入还取决于服务器防火墙与安全组。"
    : "默认只绑 127.0.0.1，仅本机可用；勾选后按 0.0.0.0 监听，同网段设备可连到这个端口。";
  $("fwd-port").placeholder = "0 自动";
}

function fwdRoute(f) {
  const b = `${f.bind_host}:${f.bind_port}`;
  if (f.kind === "dynamic") return `SOCKS5 <b>${b}</b>`;
  return `<b>${b}</b> → ${esc(`${f.target_host}:${f.target_port}`)}`;
}

async function fwdRefresh() {
  const s = fwdSession();
  const ul = $("fwd-list");
  ul.textContent = "";
  $("fwd-who").textContent = s ? `${s.t.name || s.t.host} · ${s.t.user}@${s.t.host}` : "没有可用会话";
  if (!s) {
    const li = document.createElement("li");
    li.className = "p-empty";
    li.textContent = cur && cur.demo ? "演示态不创建实际转发规则：连接会话后可用。" : "请先打开会话，再添加转发规则。";
    ul.append(li);
    $("fwd-add").disabled = true;
    fwdRows = [];
    return;
  }
  $("fwd-add").disabled = false;
  try {
    fwdRows = await call("forward_list", { id: s.id });
  } catch (err) {
    fwdRows = [];
    $("fwd-hint").textContent = `读转发列表失败：${err}`;
  }
  if (!fwdRows.length) {
    const li = document.createElement("li");
    li.className = "p-empty";
    li.textContent = "暂无转发规则。填写端口与目标后点击「开始」。";
    ul.append(li);
    return;
  }
  for (const f of fwdRows) {
    const li = document.createElement("li");
    li.className = "fwd-item";
    li.innerHTML = `<span class="fwd-kind-tag">${FWD_LABEL[f.kind] || esc(f.kind)}</span>
      <span class="fwd-route">${fwdRoute(f)}</span>
      <button class="btn btn-sm btn-text" type="button">停止</button>`;
    li.querySelector("button").addEventListener("click", () => fwdStop(f));
    ul.append(li);
  }
}

async function fwdStart() {
  const s = fwdSession();
  if (!s) return toast("请先打开会话，再添加转发规则");
  const port = Number(String($("fwd-port").value || "").trim() || 0);
  const dynamic = fwdKind === "dynamic";
  const tport = Number(String($("fwd-tport").value || "").trim() || 0);
  const host = String($("fwd-host").value || "").trim() || "127.0.0.1";
  if (!Number.isInteger(port) || port < 0 || port > 65535) return toast("端口需在 0–65535 之间");
  if (!dynamic && (!Number.isInteger(tport) || tport < 1 || tport > 65535)) return toast("目标端口需在 1–65535 之间");
  const lan = !!$("fwd-lan").checked;
  const spec = {
    kind: fwdKind,
    // 默认只绑回环；0.0.0.0 必须由「高级：绑定地址」显式开启，不记住、下一条复位
    bind_host: lan ? "0.0.0.0" : "127.0.0.1",
    bind_port: port,
    target_host: dynamic ? "" : host,
    target_port: dynamic ? 0 : tport,
  };
  $("fwd-add").disabled = true;
  try {
    const v = await call("forward_start", { id: s.id, spec });
    note(`${FWD_LABEL[v.kind] || v.kind}转发已开：${v.bind_host}:${v.bind_port}${v.kind === "dynamic" ? "" : ` → ${v.target_host}:${v.target_port}`}${v.bind_host === "0.0.0.0" ? "（绑定全部网卡）" : ""}`);
    $("fwd-lan").checked = false;
    await fwdRefresh();
  } catch (err) {
    $("fwd-hint").textContent = `没开起来：${err}`;
  } finally {
    $("fwd-add").disabled = false;
  }
}

async function fwdStop(f) {
  const s = fwdSession();
  if (!s || !f) return;
  try {
    await call("forward_stop", { fid: f.id });
    note(`已停止 ${f.bind_host}:${f.bind_port}`);
    await fwdRefresh();
  } catch (err) { $("fwd-hint").textContent = `停止失败：${err}`; }
}

function renderSessions(q) {
  const ul = $("p-list");
  ul.textContent = "";
  palRows = [];
  palIdx = -1;

  const needle = String(q || "").trim().toLowerCase();
  const hit = (r) => !needle || `${recLabel(r)} ${recAddr(r)}`.toLowerCase().includes(needle);
  const openKeys = new Set();
  for (const s of S.values()) openKeys.add(key(s.t));
  const opened = [...S.values()].filter((s) => hit(s.t));
  const saved = [...store.values()].filter((r) => !openKeys.has(key(r)) && hit(r));

  const group = (text, n) => {
    const li = document.createElement("li");
    li.className = "p-group";
    li.textContent = `${text} · ${n}`;
    ul.append(li);
  };
  $("p-count").textContent = needle
    ? `${opened.length + saved.length} 个匹配`
    : `${store.size} 台已保存`;

  // 名字为空时只印一次地址，不把同一串并排写两遍
  const mid = (r) => recLabel(r)
    ? `<span class="p-name">${esc(recLabel(r))}</span><span class="p-addr">${esc(recAddr(r))}</span>`
    : `<span class="p-addr">${esc(recAddr(r))}</span>`;

  const add = (li, run) => {
    li.dataset.plain = recLabel(li._rec || {}) ? "0" : "1";
    ul.append(li);
    palRows.push({ li, run });
  };

  if (opened.length) {
    group("已打开", opened.length);
    for (const s of opened) {
      const li = document.createElement("li");
      li.className = "p-item";
      li._rec = s.t;
      const tag = s === cur ? "当前" : (s.state === "closed" ? "已断开" : "");
      li.innerHTML = `<i class="dot ${s.state === "closed" ? "off" : "on"}"></i>${mid(s.t)}
        <span class="p-right"><span class="p-tag">${tag}</span></span>`;
      const run = () => { closeSessions(); setActive(s); };
      li.addEventListener("click", run);
      add(li, run);
    }
  }

  if (saved.length) {
    group(opened.length ? "已保存" : "已保存的机器", saved.length);
    for (const r of saved) {
      const li = document.createElement("li");
      li.className = "p-item";
      li._rec = r;
      li.innerHTML = `${mid(r)}
        <span class="p-right">
          <span class="p-meta">${esc(ago(r.last_used))}${r.remember ? " · 记住口令" : (r.auth === "key" ? " · 密钥" : "")}</span>
          <span class="p-ops">
            <button class="icon-btn" data-p="edit" title="编辑这台"><svg viewBox="0 0 16 16"><path d="M11.2 2.6l2.2 2.2-8 8-3 .8.8-3z"/></svg></button>
            <button class="icon-btn" data-p="del" title="删除这台"><svg viewBox="0 0 16 16"><path d="M3 4.5h10M6.4 4.5V3h3.2v1.5M4.6 4.5l.6 8.4h5.6l.6-8.4"/></svg></button>
          </span>
        </span>`;
      li.addEventListener("click", (e) => {
        const op = e.target.closest("[data-p]");
        if (op) {
          e.stopPropagation();
          if (op.dataset.p === "edit") { closeSessions(); openConn(r); }
          else palDelete(li, r, op);
          return;
        }
        openRecord(r);
      });
      add(li, () => openRecord(r));
    }
  }

  if (!palRows.length) {
    const li = document.createElement("li");
    li.className = "p-empty";
    li.textContent = needle ? `没有匹配「${q}」的会话` : "尚未保存任何主机。点击左上角「+」新建连接。";
    ul.append(li);
  }
}

// 删除同样两步：第一次变红、第二次真删，和门厅列表一致
async function palDelete(li, r, btn) {
  if (li.dataset.arm !== "1") {
    li.dataset.arm = "1";
    btn.style.color = "var(--error)";
    btn.title = "再点一次删除";
    setTimeout(() => {
      if (li.isConnected) { li.dataset.arm = ""; btn.style.color = ""; btn.title = "删除这台"; }
    }, 3000);
    return;
  }
  await removeRecord(r);
  if (!$("palette").hidden) renderSessions($("p-q").value);
}

function palMove(step) {
  if (!palRows.length) return;
  palIdx = (palIdx + step + palRows.length) % palRows.length;
  palRows.forEach((r, i) => r.li.classList.toggle("sel", i === palIdx));
  palRows[palIdx].li.scrollIntoView({ block: "nearest" });
}

// 打开一条已保存的会话：已经开着就直接切；有私钥直接连；记住过口令就用口令补全
async function openRecord(r) {
  closeSessions();
  const same = [...S.values()].find((s) => key(s.t) === key(r));
  if (same) { setActive(same); return; }
  const t = {
    host: r.host, port: r.port || 22, user: r.user, keyfile: r.keyfile || "",
    name: r.name || "", log: r.log || null,
    useAgent: r.auth === "agent" || r.useAgent === true || r.use_agent === true,
    forwardAgent: r.forwardAgent === true || r.forward_agent === true,
  };
  const jumps = await jumpsOf(r, t);
  // 哪一跳既没私钥也没口令、又不走 agent，就先别连：直连过去会连到别的机器的 22，等于白白失败一次
  const needPw = jumps.findIndex((j) => !j.keyfile && !j.password && j.useAgent !== true);
  if (needPw >= 0) {
    openConn(r);
    toast(jumps.length > 1
      ? `第 ${needPw + 1} 跳的口令尚未保存：请填写一次，或勾选「记住口令」`
      : "此连接经由跳板机，跳板机口令尚未保存：请填写一次，或勾选「记住口令」");
    return;
  }
  const target = { ...t, jumps };
  if (t.useAgent) { await connect(target, "", "", false, null); return; }
  if (r.keyfile) { await connect(target, "", r.keyfile, false, null); return; }
  if (r.remember) {
    try {
      const p = await call("cred_get", { key: ckey(t) });
      if (p) { await connect(target, p, "", false, null); return; }
    } catch (_) {}
  }
  ask(target);
}

/* ---------- 更多菜单 / 导入 ---------- */

function openMenu() {
  $("menu").hidden = false;
  $("btn-more").setAttribute("aria-expanded", "true");
}
function closeMenu() {
  $("menu").hidden = true;
  $("btn-more").setAttribute("aria-expanded", "false");
}

/* 文件栏「更多」：360 宽里七个图标会把路径挤到 48 以下、最后两个被窗口右缘裁掉，
   所以只留「队列（带角标，状态位）+ 更多 + 关闭」三个钮，其余收进这条菜单。
   菜单贴按钮下方、右缘对齐按钮右缘；越界时夹到窗口内 8px。 */
function placeUnder(panel, btn) {
  const r = btn.getBoundingClientRect();
  panel.hidden = false;
  panel.style.top = `${Math.round(r.bottom + 2)}px`;
  const w = panel.offsetWidth || 208;
  let left = r.right - w;
  left = Math.max(8, Math.min(left, window.innerWidth - w - 8));
  panel.style.left = `${Math.round(left)}px`;
}
function openDrawerMenu() {
  placeUnder($("dmenu"), $("d-more"));
  paintPaneBtn();
  paintFav();
  $("d-more").setAttribute("aria-expanded", "true");
}
function closeDrawerMenu() {
  $("dmenu").hidden = true;
  $("d-more").setAttribute("aria-expanded", "false");
}

/* 终端条 ⋯：菜单是全局一份，位置贴当前会话那颗按钮；动作仍走 cur，所以只在这条会话里出现。 */
let tmlBtn = null;
function openTml(btn) {
  tmlBtn = btn;
  placeUnder($("tml"), btn);
  btn.setAttribute("aria-expanded", "true");
}
function closeTml() {
  $("tml").hidden = true;
  if (tmlBtn) tmlBtn.setAttribute("aria-expanded", "false");
  tmlBtn = null;
}

/* 会话面板脚的「导入」：菜单贴按钮，选完就收起面板去跑导入。 */
function openImportMenu() {
  placeUnder($("p-import-menu"), $("p-import"));
  $("p-import").setAttribute("aria-expanded", "true");
}
function closeImportMenu() {
  $("p-import-menu").hidden = true;
  $("p-import").setAttribute("aria-expanded", "false");
}

async function runImport(kind) {
  closeMenu();
  const cmd = { ssh: "sessions_import_ssh_config", xshell: "sessions_import_xshell", winscp: "sessions_import_winscp" }[kind];
  if (!cmd) return;
  try {
    const rep = await call(cmd, {});
    const added = rep?.added ?? 0;
    const skipped = rep?.skipped ?? 0;
    toast(added ? `已从 ${rep.source || "默认位置"} 导入 ${added} 个，跳过 ${skipped} 个` : `未找到可导入的会话（跳过 ${skipped} 个）：${rep?.source || ""}`);
    await loadRecent();
  } catch (err) {
    toast(`导入失败：${err}`);
  }
}

/* ---------- 终端查找 ---------- */

let findHits = [];
let findAt = -1;
let findSid = null;
let findQuery = "";

function openFind() {
  if (!cur) return;
  findSid = cur.id;
  $("find").hidden = false;
  $("find-q").focus();
  $("find-q").select();
  if ($("find-q").value) searchFind($("find-q").value, 1);
}
function closeFind() {
  $("find").hidden = true;
  findHits = []; findAt = -1; findSid = null; findQuery = "";
  $("find-count").textContent = "";
  cur?.term?.clearSelection();
  cur?.term?.focus();
}
function searchFind(q, dir) {
  if (!cur) return;
  q = String(q || "");
  if (findSid !== cur.id) { findSid = cur.id; findAt = -1; }
  if (q !== findQuery) { findQuery = q; findAt = -1; }
  if (!q) { $("find-count").textContent = ""; findHits = []; return; }
  const buf = cur.term.buffer.active;
  const hits = [];
  const needle = q.toLowerCase();
  for (let i = 0; i < buf.length; i++) {
    const line = buf.getLine(i);
    if (!line) continue;
    const text = line.translateToString(true).toLowerCase();
    let at = text.indexOf(needle);
    while (at >= 0) { hits.push({ row: i, col: at, len: q.length }); at = text.indexOf(needle, at + Math.max(1, q.length)); }
    if (hits.length > 2000) break;
  }
  findHits = hits;
  if (!hits.length) { $("find-count").textContent = "无"; findAt = -1; return; }
  if (dir < 0) findAt = findAt <= 0 ? hits.length - 1 : findAt - 1;
  else findAt = findAt < 0 || findAt >= hits.length - 1 ? 0 : findAt + 1;
  jumpFind();
}
function jumpFind() {
  const h = findHits[findAt];
  if (!h) return;
  $("find-count").textContent = `${findAt + 1}/${findHits.length}`;
  cur.term.scrollToLine(Math.max(0, h.row - Math.floor(cur.term.rows / 2)));
  cur.term.select(h.col, h.row, h.len);
}

/* ---------- 软件更新：检查 → 下载 → 安装 → 重启 ---------- */

// 2026-12-05 的界面重写把旧前端整段删掉，更新入口随之消失：后端 updater.rs 一直在，
// 前端一次都没调过，于是装着的版本永远查不到新版本。这里按既定的更新口径接回来：
// 检查（稳定 / 预览双通道，默认每次启动）→ 提醒 → 下载（条上带百分比/速率）→ 校验
// → 就绪（默认停在这里，等用户点「重新启动并安装」）→ 安装 → 自动拉起新版本。
// 仅下载（下载目录，完成后给安装与打开文件夹）另一条路。

const UPD_API = "https://api.github.com/repos/yunyu697/portio";
// api.github.com 对匿名请求按出口 IP 限流，办公 / CI 出口很容易吃 403；
// 直连拿不到再走同一份 JSON 的代理，不让「查不到」冒充「已是最新」。
const UPD_API_BASES = [UPD_API, `https://gh-proxy.com/${UPD_API}`];
const UPD_HOME = "https://github.com/yunyu697/portio";
const UPD_K = {
  channel: "portio.update.channel",
  freq: "portio.update.frequency",
  skip: "portio.update.skipVersion",
  muted: "portio.update.muted",
  last: "portio.update.lastAttempt",
  // 下载完之后干什么：manual 停在「已就绪」等用户点，auto 直接装并重启。
  // 默认 manual——原来那条路是下完 800ms 就退出装，界面上一个字节的进度都没露过。
  auto: "portio.update.autoInstall",
};
// 国内优先、直连兜底。后端只认这几个主机，拼错会被 updater.rs 拒掉。
const UPD_MIRRORS = [
  { name: "gh-proxy.com", prefix: "https://gh-proxy.com/" },
  { name: "ghproxy.net", prefix: "https://ghproxy.net/" },
  { name: "ghfast.top", prefix: "https://ghfast.top/" },
  { name: "GitHub 直连", prefix: "" },
];

const upd = {
  state: "idle", // idle | checking | newer | ok | older | error | downloading | verifying | installing | ready
  current: "",
  channel: "",
  latest: "",
  release: null,
  asset: null,
  error: "",
  // 失败是从哪一步来的：download / install 才在更新条上给「重试」，
  // 「查不到 Release」是检查那一步的事，留给设置页那行，不占门厅。
  errFrom: "",
  checkedAt: 0,
  downloaded: null, // { path, sha256, size }
  // 下载中的读数（进度条与那一行字都从这里来，不另算一遍）
  got: 0,
  total: 0,
  pct: 0,
  rate: 0, // 字节/秒，滑动平均
  mirror: "",
  // 用户在哪个状态下按过 ×：只压住那一个状态，状态一变（下完了、失败了）条自己回来
  barHide: "",
};

let updInstallTimer = 0;

function updAuto() {
  return localStorage.getItem(UPD_K.auto) === "auto";
}

// 版本号解析：1.2.6-Alpha1 / 1.2.5-RC4 → { major, minor, patch, stage, n }；正式版 stage 为 null。
// 预发布阶段按 docs/versioning.md 走 Alpha → RC，两段都要认，否则换成 Alpha 之后
// 版本串解析不出来，界面会把「查到了新版本」显示成「版本号读不出来」。
function updParse(v) {
  const m = String(v ?? "").trim().replace(/^v/i, "").match(/^(\d+)\.(\d+)\.(\d+)(?:-(Alpha|Beta|RC)(\d+))?$/i);
  if (!m) return null;
  return {
    major: +m[1], minor: +m[2], patch: +m[3],
    stage: m[4] ? m[4].toLowerCase() : null,
    n: m[5] ? +m[5] : null,
  };
}

// 同基数下 Alpha < Beta < RC < 正式版，同阶段比编号。a>b 回 1，相等 0，a<b 回 -1。
const UPD_STAGE_RANK = { alpha: 0, beta: 1, rc: 2 };
function updCmp(a, b) {
  for (const k of ["major", "minor", "patch"]) if (a[k] !== b[k]) return a[k] < b[k] ? -1 : 1;
  const ra = a.stage ? UPD_STAGE_RANK[a.stage] : 3;
  const rb = b.stage ? UPD_STAGE_RANK[b.stage] : 3;
  if (ra !== rb) return ra < rb ? -1 : 1;
  if (a.stage && a.n !== b.n) return a.n < b.n ? -1 : 1;
  return 0;
}

function updCurrent() {
  return (document.querySelector(".ver")?.textContent || "").trim();
}

function updIsPre() {
  const v = updParse(updCurrent());
  return !!(v && v.stage);
}

function updChannel() {
  const saved = localStorage.getItem(UPD_K.channel);
  if (saved === "preview") return "preview";
  // 装的是预发布（Alpha / Beta / RC）就没有正式版可查：稳定通道直接不可选，
  // 检查一律走预览通道，否则用户看到的是"稳定通道坏了"（G12）。
  if (updIsPre()) return "preview";
  if (saved === "stable") return "stable";
  return "stable";
}

function updFreq() {
  const v = localStorage.getItem(UPD_K.freq);
  return ["startup", "daily", "weekly", "manual"].includes(v) ? v : "startup";
}

function updMuted() {
  return localStorage.getItem(UPD_K.muted) === "1";
}

function updPlatform() {
  const ua = navigator.userAgent || "";
  const pf = navigator.platform || "";
  if (/Win/i.test(pf) || /Windows/i.test(ua)) return "windows";
  if (/Mac/i.test(pf) || /Macintosh/i.test(ua)) return "macos";
  return "linux";
}

// 只认当前平台的那一个包：Windows 必须是 NSIS 的 x64-setup.exe，
// macOS 优先 universal.dmg，Linux 优先 AppImage。
function updAssetOf(rel) {
  const assets = Array.isArray(rel?.assets) ? rel.assets : [];
  const pf = updPlatform();
  const rank = (name) => {
    const n = String(name || "").toLowerCase();
    if (pf === "windows") return /x64-setup\.exe$/.test(n) ? 0 : /setup\.exe$/.test(n) ? 1 : 99;
    if (pf === "macos") return /universal\.dmg$/.test(n) ? 0 : /\.dmg$/.test(n) ? 1 : 99;
    return /\.appimage$/.test(n) ? 0 : /\.deb$/.test(n) ? 1 : 99;
  };
  const pick = assets.map((a) => ({ a, r: rank(a?.name) })).filter((x) => x.r < 99).sort((x, y) => x.r - y.r)[0];
  return pick ? pick.a : null;
}

// GitHub 资产带 digest（sha256:…）；没有 digest 的包一律不下载——没法校验的包不装。
function updDigest(asset) {
  const m = String(asset?.digest || "").match(/^sha256:([a-f0-9]{64})$/i);
  return m ? m[1].toLowerCase() : "";
}

function updMirrorUrls(assetUrl) {
  const base = String(assetUrl || "");
  if (!/^https:\/\/github\.com\//i.test(base)) return [];
  return UPD_MIRRORS.map((m) => m.prefix + base);
}

function updBytes(n) {
  const v = Number(n) || 0;
  if (v >= 1024 * 1024) return `${(v / 1024 / 1024).toFixed(1)} MB`;
  if (v >= 1024) return `${(v / 1024).toFixed(0)} KB`;
  return `${v} B`;
}

async function updFetch(path) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 16000);
  let last = null;
  try {
    for (const base of UPD_API_BASES) {
      try {
        const res = await fetch(`${base}${path}`, {
          headers: { Accept: "application/vnd.github+json" }, cache: "no-store", signal: ctrl.signal,
        });
        if (res.ok) return res.json();
        const err = new Error(`HTTP ${res.status}`);
        err.status = res.status;
        // 404 是「没有这个 Release」，换代理也变不出来；只有限流 / 5xx 值得换一条路。
        if (!(res.status === 403 || res.status === 429 || res.status >= 500)) throw err;
        last = err;
      } catch (err) {
        if (err?.name === "AbortError") throw err;
        if (err?.status && !(err.status === 403 || err.status === 429 || err.status >= 500)) throw err;
        last = err;
      }
    }
    throw last || new Error("Release 查询失败");
  } finally {
    clearTimeout(timer);
  }
}

function updPick(list, channel) {
  const rows = [];
  for (const rel of list) {
    if (!rel || rel.draft || !rel.tag_name) continue;
    if (channel === "stable" && rel.prerelease) continue;
    const v = updParse(rel.tag_name);
    if (v) rows.push({ rel, v });
  }
  rows.sort((x, y) => updCmp(x.v, y.v));
  return rows.length ? rows[rows.length - 1].rel : null;
}

async function updLatest(channel) {
  const body = await updFetch("/releases?per_page=30");
  const list = Array.isArray(body) ? body : [];
  const rel = updPick(list, channel);
  if (rel) return rel;
  // 稳定通道空着不是故障：这个仓库现在只发 RC，得把话说清楚。
  throw new Error(channel === "stable" ? "稳定通道还没有正式版（本仓库目前只发预览版），切到预览版再查" : "预览通道没有可识别版本");
}

function updEls() {
  return {
    state: $("u-state"), note: $("u-note"), act: $("u-act"), dl: $("u-dl"),
    check: $("u-check"), install: $("u-install"), folder: $("u-folder"),
    skip: $("u-skip"), mute: $("u-mute"), unmute: $("u-unmute"),
    bar: $("u-bar"), fill: $("u-fill"), channel: $("u-channel"), freq: $("u-freq"),
    hint: $("u-hint"),
  };
}

function updPaint() {
  const e = updEls();
  if (!e.state) return;
  for (const b of e.channel.children) b.classList.toggle("on", b.dataset.v === upd.channel);
  if (e.freq && e.freq.value !== updFreq()) e.freq.value = updFreq();
  const autoSeg = $("u-auto");
  if (autoSeg) for (const b of autoSeg.children) b.classList.toggle("on", (b.dataset.v === "auto") === updAuto());

  // 预发布版本下稳定通道没有可查的东西：置灰并把原因写在旁边，而不是等用户点完再报错
  const pre = updIsPre();
  const stable = [...e.channel.children].find((b) => b.dataset.v === "stable");
  if (stable) {
    stable.disabled = pre;
    stable.title = pre ? "当前装的是预发布版：仓库还没有正式版，稳定通道查不到东西" : "";
  }
  if (e.hint) {
    e.hint.hidden = !pre;
    e.hint.textContent = pre ? "当前是预发布版：稳定通道暂无正式版，检查已走预览通道" : "";
  }

  const skipped = !!upd.latest && localStorage.getItem(UPD_K.skip) === upd.latest;
  const muted = updMuted();
  const hasAsset = !!(upd.asset && updDigest(upd.asset));
  const busy = ["downloading", "verifying", "installing"].includes(upd.state);
  const newer = upd.state === "newer" || upd.state === "ready";

  const when = upd.checkedAt ? ` · 检查于 ${new Date(upd.checkedAt).toTimeString().slice(0, 5)}` : "";
  const chText = upd.channel === "preview" ? "预览版" : "稳定版";
  const size = updBytes(upd.total || (upd.asset && upd.asset.size) || 0);
  let line = `当前 ${upd.current || "未知"} · ${chText}通道${when}`;
  if (upd.state === "checking") line = `当前 ${upd.current} · 正在查询 Release…`;
  if (upd.state === "ok") line = `当前 ${upd.current} · 已是最新（${upd.latest || upd.current}）`;
  if (upd.state === "newer") line = `当前 ${upd.current} → ${upd.latest}${size ? ` · ${size}` : ""}`;
  if (upd.state === "downloading") line = `正在下载 ${upd.latest} · ${Math.round(upd.pct)}% · ${updBytes(upd.got)} / ${size}`;
  if (upd.state === "verifying") line = `正在校验 ${upd.latest}（SHA256 与文件大小）…`;
  if (upd.state === "ready") line = `当前 ${upd.current} → ${upd.latest} · 安装包已就绪（${size}）`;
  if (upd.state === "older") line = `当前 ${upd.current} · 比公开最新 ${upd.latest} 还新`;
  if (upd.state === "error") line = `当前 ${upd.current} · ${upd.errFrom ? "更新没走完" : "检查失败"}`;
  if (upd.state === "installing") line = `正在安装 ${upd.latest}…装好后自动打开新版本`;
  if (skipped && newer) line += " · 已跳过这一版";
  if (muted) line += " · 更新提醒已关闭";
  e.state.textContent = line;

  e.act.hidden = !(newer && !skipped && hasAsset && !upd.downloaded);
  e.dl.hidden = e.act.hidden;
  e.skip.hidden = !(newer && !skipped);
  e.mute.hidden = muted || !newer;
  e.unmute.hidden = !muted;
  e.install.hidden = !upd.downloaded;
  e.folder.hidden = !upd.downloaded;
  for (const b of [e.act, e.dl, e.install, e.folder, e.skip, e.check]) if (b) b.disabled = busy;
  if (e.act) e.act.textContent = upd.latest ? `更新到 ${upd.latest}` : "更新";
  if (e.install) e.install.textContent = "重新启动并安装";
  // 动作那一排（第六刀起是全宽一行）：一个能点的都没有就整排收起来，别留一条 8px 的空隙
  const acts = $("u-actions");
  if (acts) acts.hidden = [e.act, e.dl, e.install, e.folder, e.skip, e.mute, e.unmute].every((b) => !b || b.hidden);

  // 进度条：下载 / 校验时贴着跑，其余状态收起来
  const showBar = upd.state === "downloading" || upd.state === "verifying";
  e.bar.hidden = !showBar;
  if (showBar) {
    e.bar.classList.toggle("indet", upd.state === "verifying");
    e.fill.style.width = `${upd.state === "verifying" ? 100 : upd.pct}%`;
  }
  e.note.hidden = !(showBar || upd.error);
  e.note.classList.toggle("err", !showBar && !!upd.error);
  e.note.textContent = showBar
    ? (upd.state === "downloading"
      ? `${Math.round(upd.pct)}% · ${updBytes(upd.got)} / ${size}${upd.rate ? ` · ${updBytes(upd.rate)}/s` : ""}`
      : "核对 SHA256 与文件大小…")
    : (upd.error || "");

  updBarPaint();
}

/* ---------- 更新条（门厅 / 会话页顶部那一条） ---------- */

const UPD_BAR_STATES = ["newer", "downloading", "verifying", "ready", "installing", "error"];

function updEta() {
  if (!upd.rate || !upd.total || upd.got >= upd.total) return "";
  const left = (upd.total - upd.got) / upd.rate;
  if (!isFinite(left) || left <= 0) return "";
  if (left < 1) return "小于 1 秒";
  if (left < 60) return `约 ${Math.round(left)} 秒`;
  return `约 ${Math.round(left / 60)} 分`;
}

/** 条上那两行字：左边一句说「现在是什么」，右边一句说「数字」。 */
function updBarText() {
  const v = upd.latest || "新版本";
  const size = updBytes(upd.total || (upd.asset && upd.asset.size) || 0);
  const rate = upd.rate ? `${updBytes(upd.rate)}/s` : "";
  switch (upd.state) {
    case "newer":
      return {
        title: `${v} 可用`,
        meta: [`当前 ${upd.current}`, size].filter(Boolean).join(" · "),
        act: "下载并安装", alt: "跳过这一版",
      };
    case "downloading":
      return {
        title: `正在下载 ${v}`,
        meta: [`${Math.round(upd.pct)}%`, `${updBytes(upd.got)} / ${size}`, rate, updEta() && `还剩 ${updEta()}`]
          .filter(Boolean).join(" · "),
        track: true,
      };
    case "verifying":
      return { title: `正在校验 ${v}`, meta: "核对 SHA256 与文件大小，马上就好", track: true, indet: true };
    case "ready":
      return {
        title: `${v} 已下载并校验`,
        meta: `${size} · 点击右侧按钮安装，安装期间 Portio 将退出`,
        act: "重新启动并安装", alt: "打开文件夹",
      };
    case "installing":
      return { title: `正在安装 ${v}`, meta: "Portio 会关闭，装好自动打开新版本", busy: true };
    case "error":
      return { title: "更新没走完", meta: upd.error || "未知原因", act: "重试", err: true };
    default:
      return null;
  }
}

// 条要出现的条件：更新这条路自己有话说，并且不是用户刚按 × 的那个状态。
// 错误条（指纹变更这类）在的时候让它先说完：更新条等那一行收起来再回来，
// 只有正在下 / 正在装这两档例外——那时候用户最需要看见进度。
function updBarShow() {
  if (!UPD_BAR_STATES.includes(upd.state)) return false;
  if (!upd.latest && upd.state !== "error") return false;
  if (upd.state === "error" && !upd.errFrom) return false;
  if (upd.state === "newer") {
    if (updMuted() || localStorage.getItem(UPD_K.skip) === upd.latest) return false;
  }
  if (upd.barHide === upd.state) return false;
  const busy = upd.state === "downloading" || upd.state === "verifying" || upd.state === "installing";
  if (!busy && $("alert") && !$("alert").hidden) return false;
  return true;
}

function updBarPaint() {
  const box = $("updbar");
  if (!box) return;
  const txt = updBarShow() ? updBarText() : null;
  if (!txt) { box.hidden = true; syncAlertHeight(); return; }
  box.hidden = false;
  box.classList.toggle("err", !!txt.err);
  $("updbar-title").textContent = txt.title;
  $("updbar-meta").textContent = txt.meta || "";
  $("updbar-meta").title = txt.meta || "";

  const track = $("updbar-track");
  track.hidden = !txt.track;
  track.classList.toggle("indet", !!txt.indet);
  $("updbar-fill").style.width = `${txt.indet ? 0 : upd.pct}%`;

  const act = $("updbar-act"), alt = $("updbar-alt"), x = $("updbar-x");
  act.hidden = !txt.act;
  if (txt.act) act.textContent = txt.act;
  alt.hidden = !txt.alt;
  if (txt.alt) alt.textContent = txt.alt;
  // 正在下 / 正在装：动作全收起来，只留一个 ×（下载中按 × 只是把条收起来，下载不停）
  act.disabled = !!txt.busy;
  x.hidden = !!txt.busy;
  syncAlertHeight();
}

function updBarAct() {
  if (upd.state === "newer") return updStart("install");
  if (upd.state === "ready") return updInstallNow();
  if (upd.state === "error") {
    if (upd.errFrom === "install" && upd.downloaded) return updInstallNow();
    return updStart("install");
  }
}

function updBarAlt() {
  if (upd.state === "newer") {
    localStorage.setItem(UPD_K.skip, upd.latest);
    upd.barHide = "";
    updPaint();
    toast(`已跳过 ${upd.latest}，有更新的版本再提醒`);
    return;
  }
  if (upd.state === "ready") call("update_reveal").catch((err) => toast(String(err)));
}

function updBarDismiss() {
  upd.barHide = upd.state;
  updBarPaint();
  if (upd.state === "newer") toast("暂不更新：可在 设置 › 更新检查 中随时检查");
}

async function updCheck({ manual = false } = {}) {
  if (!core) {
    if (manual) toast("浏览器预览无后端，更新功能不可用");
    return upd.state;
  }
  if (upd.state === "checking" || ["downloading", "verifying", "installing"].includes(upd.state)) return upd.state;
  const cur = updParse(updCurrent());
  upd.current = updCurrent();
  upd.channel = updChannel();
  if (!cur) {
    upd.state = "error";
    upd.error = `版本串读不出来（${upd.current || "空"}），没法比较`;
    updPaint();
    return upd.state;
  }
  upd.state = "checking";
  upd.error = "";
  upd.errFrom = "";
  upd.downloaded = null;
  upd.barHide = "";
  updPaint();
  try {
    const rel = await updLatest(upd.channel);
    const remote = updParse(rel.tag_name);
    if (!remote) throw new Error(`最新 Release 版本号认不出：${rel.tag_name}`);
    upd.release = rel;
    upd.asset = updAssetOf(rel);
    upd.latest = rel.tag_name;
    upd.total = Number(upd.asset && upd.asset.size) || 0;
    upd.checkedAt = Date.now();
    localStorage.setItem(UPD_K.last, String(Date.now()));
    const order = updCmp(remote, cur);
    upd.state = order > 0 ? "newer" : order === 0 ? "ok" : "older";
    if (upd.state === "newer" && !updDigest(upd.asset)) upd.error = "该版本没有适用于当前平台且可校验的安装包";
  } catch (err) {
    upd.state = "error";
    upd.errFrom = "";
    upd.error = String(err?.message || err || "检查失败");
    upd.checkedAt = Date.now();
    localStorage.setItem(UPD_K.last, String(Date.now()));
    if (manual) toast(`检查更新失败：${upd.error}`);
  }
  if (manual && upd.state === "ok") toast(`已是最新版本（${upd.latest}）`);
  if (manual && upd.state === "older") toast(`本机版本高于公开最新版（${upd.latest}）`);
  aboutLastPaint();
  updPaint();
  return upd.state;
}

// 多久自动查一次：默认每次启动；每天 / 每周按上次尝试时间算；只手动就不查。
function updShouldAuto() {
  if (updMuted()) return false;
  const f = updFreq();
  if (f === "manual") return false;
  if (f === "startup") return true;
  const last = Number(localStorage.getItem(UPD_K.last) || 0);
  const gap = f === "daily" ? 24 * 3600e3 : 7 * 24 * 3600e3;
  return !last || Date.now() - last >= gap;
}

// mode = "install"（下载 → 校验 → 就绪；自动安装开着才直接装）| "download"（只下到系统下载目录，不装）
async function updStart(mode = "install") {
  const asset = upd.asset;
  const sha = updDigest(asset);
  if (!upd.release || !asset || !sha) return toast("该版本没有适用于当前平台且可校验的安装包");
  const urls = updMirrorUrls(asset.browser_download_url);
  if (!urls.length) return toast("更新包地址不是 GitHub Release 资产，已拒绝下载");

  upd.state = "downloading";
  upd.error = "";
  upd.errFrom = "";
  upd.barHide = "";
  upd.pct = 0;
  upd.got = 0;
  upd.total = Number(asset.size) || 0;
  upd.rate = 0;
  upd.mirror = "";
  updPaint();
  const ch = new window.__TAURI__.core.Channel();
  let done = null;
  let t0 = performance.now();
  let b0 = 0;
  ch.onmessage = (ev = {}) => {
    if (ev.kind === "source") {
      upd.mirror = `${ev.name}（${(ev.index || 0) + 1}/${ev.total} 个通道）`;
      updBarPaint();
    } else if (ev.kind === "progress") {
      const now = performance.now();
      upd.got = Number(ev.received) || 0;
      if (ev.total) upd.total = Number(ev.total);
      upd.pct = upd.total ? (upd.got / upd.total) * 100 : 0;
      // 速率取滑动平均：单看两个包之间的差，数字会抖得像坏掉
      const dt = (now - t0) / 1000;
      if (dt >= 0.25) {
        const inst = (upd.got - b0) / dt;
        upd.rate = upd.rate ? upd.rate * 0.65 + inst * 0.35 : inst;
        t0 = now;
        b0 = upd.got;
      }
      updPaint();
    } else if (ev.kind === "verifying") {
      upd.state = "verifying";
      upd.pct = 100;
      upd.got = upd.total;
      upd.rate = 0;
      updPaint();
    } else if (ev.kind === "done") {
      done = ev;
      upd.got = upd.total;
      upd.pct = 100;
      upd.rate = 0;
    }
  };

  try {
    await call("update_download", {
      req: { urls, sha256: sha, size: Number(asset.size) || 0, fileName: asset.name },
      onEvent: ch,
    });
  } catch (err) {
    upd.state = "error";
    upd.errFrom = "download";
    upd.error = `下载失败：${String(err || "未知原因")}`;
    updPaint();
    return;
  }

  upd.downloaded = { path: done?.path || "", sha256: done?.sha256 || sha, size: done?.size || asset.size };
  upd.checkedAt = Date.now();

  if (mode === "download") {
    upd.state = "ready";
    updPaint();
    // 更新包落到下载目录、校验也过了——这时候人多半已经去干别的了，得推一条。
    notifEmit("Portio 更新已就绪", `${asset.name || "更新包"} 已下载，请回到界面点击「重新启动并安装」`, "update");
    toast("更新包已下载到系统下载目录，点击「重新启动并安装」继续");
    return;
  }

  upd.state = "ready";
  updPaint();
  if (updAuto()) {
    // 明确选过「自动安装并重启」才自己装；默认停在就绪，让用户看见并自己按下那一下
    await updInstallNow({ auto: true });
    return;
  }
  toast(`${upd.latest} 已下载并校验，点击「重新启动并安装」后才会安装`);
  if (document.hidden) {
    notifEmit("Portio 更新已就绪", `${upd.latest} 已下载，请回到界面点击「重新启动并安装」`, "update");
  }
}

// 真正装：先把话说到位（Portio 会关、装好自己开），给 1.2 秒让用户看见，再交给后端退出。
// 原来那版是下完直接调 update_install，800ms 后进程就没了——用户眼里就是"突然自动退出"。
async function updInstallNow({ auto = false } = {}) {
  if (!upd.downloaded) return toast("尚无已下载的更新包");
  if (upd.state === "installing") return;
  upd.state = "installing";
  upd.error = "";
  upd.errFrom = "";
  upd.barHide = "";
  updPaint();
  toast(auto
    ? `1.2 秒后关闭 Portio 并安装 ${upd.latest}，装好自动打开`
    : `正在安装 ${upd.latest}：Portio 会关闭，装好自动打开新版本`);
  clearTimeout(updInstallTimer);
  updInstallTimer = setTimeout(async () => {
    try {
      await call("update_install", { mode: "auto" });
    } catch (err) {
      upd.state = "ready";
      upd.errFrom = "install";
      upd.error = `安装程序没起来：${String(err || "未知原因")}`;
      updPaint();
    }
  }, 1200);
}

// 仅下载走完之后想用安装向导，走的是「打开文件夹」那条路（安装包已在下载目录）；
// 设置页的「安装」与更新条的主钮是同一件事：先关自己，再静默装，装好自动拉起。

function updWire() {
  if (!$("u-check")) return;
  // 预发布态下把遗留的 stable 偏好改成 preview，否则每次启动都要在显示上纠正一遍
  if (updIsPre() && localStorage.getItem(UPD_K.channel) === "stable") {
    localStorage.setItem(UPD_K.channel, "preview");
  }
  for (const b of $("u-channel").children) {
    b.addEventListener("click", () => {
      localStorage.setItem(UPD_K.channel, b.dataset.v);
      upd.channel = b.dataset.v;
      upd.state = "idle";
      upd.release = null;
      upd.asset = null;
      upd.error = "";
      updPaint();
      updCheck({ manual: true });
    });
  }
  $("u-freq").value = updFreq();
  $("u-freq").addEventListener("change", (e) => {
    localStorage.setItem(UPD_K.freq, e.target.value);
    toast(e.target.value === "manual" ? "之后仅在点击「检查更新」时查询" : `已改为${e.target.selectedOptions[0].textContent}`);
    if (e.target.value !== "manual" && upd.state === "idle") updCheck({ manual: false });
  });
  $("u-check").addEventListener("click", () => updCheck({ manual: true }));
  $("u-act").addEventListener("click", () => updStart("install"));
  $("u-dl").addEventListener("click", () => updStart("download"));
  $("u-install").addEventListener("click", () => updInstallNow());
  $("u-folder").addEventListener("click", () => call("update_reveal").catch((err) => toast(String(err))));
  const autoSeg = $("u-auto");
  if (autoSeg) {
    for (const b of autoSeg.children) {
      b.addEventListener("click", () => {
        localStorage.setItem(UPD_K.auto, b.dataset.v === "auto" ? "auto" : "manual");
        updPaint();
        toast(b.dataset.v === "auto" ? "下载完成后将直接安装并重启" : "下载完成后停留在「已就绪」，等待手动安装");
      });
    }
  }
  $("u-skip").addEventListener("click", () => {
    localStorage.setItem(UPD_K.skip, upd.latest);
    upd.barHide = "";
    updPaint();
    toast(`已跳过 ${upd.latest}，有更新的版本再提醒`);
  });
  $("u-mute").addEventListener("click", () => {
    localStorage.setItem(UPD_K.muted, "1");
    updPaint();
    toast("已关闭更新提醒；仍可随时手动检查");
  });
  $("u-unmute").addEventListener("click", () => {
    localStorage.removeItem(UPD_K.muted);
    updPaint();
    toast("已恢复更新提醒");
  });
  $("u-page").addEventListener("click", () => call("open_external", { url: UPD_HOME }).catch(() => {}));
  // 更新条自己的三个钮：主动作 / 次动作 / 稍后
  $("updbar-act").addEventListener("click", () => updBarAct());
  $("updbar-alt").addEventListener("click", () => updBarAlt());
  $("updbar-x").addEventListener("click", () => updBarDismiss());
  upd.current = updCurrent();
  upd.channel = updChannel();
  updPaint();
}

// 打开设置时顺手补一次静默检查（只手动模式除外）：上次失败的原因得在界面上看得见，
// 而不是只活在启动的那一秒里。
/* 设置分组：左栏只决定「现在看见哪几行」，每行控件的 id、取值与存盘一个字没动。
   上次停在哪个分组记在本机，下次打开还停在那儿（1.2.10-Alpha3）。 */
const SET_SECS = ["look", "keys", "term", "move", "site", "upd", "bg", "about"];
const SET_SEC_PREF = "portio.setsec.v1";
/* 站点组两个子页：别名 / 同机。页只决定「看见哪一段」，两段里的控件 id 一个字没动。 */
const SITE_PAGES = ["alias", "twin"];
const SITE_PAGE_PREF = "portio.sitepage.v1";
let setSec = "look";
let sitePage = "alias";
function setSitePage(page, remember) {
  const n = SITE_PAGES.includes(page) ? page : "alias";
  sitePage = n;
  const tabs = $("site-tabs");
  if (tabs) for (const b of tabs.querySelectorAll(".site-tab")) {
    const on = b.dataset.page === n;
    b.classList.toggle("on", on);
    b.setAttribute("aria-selected", on ? "true" : "false");
  }
  for (const p of document.querySelectorAll("#setpane-site .site-pane")) p.hidden = p.dataset.page !== n;
  if (remember !== false) { try { localStorage.setItem(SITE_PAGE_PREF, n); } catch (_) {} }
  return n;
}
try { const sp = localStorage.getItem(SITE_PAGE_PREF); if (SITE_PAGES.includes(sp)) sitePage = sp; } catch (_) {}

function setSecGo(name, remember) {
  const n = SET_SECS.includes(name) ? name : "look";
  setSec = n;
  const nav = $("set-nav");
  if (nav) for (const b of nav.querySelectorAll(".set-nav-item")) {
    const on = b.dataset.sec === n;
    b.classList.toggle("on", on);
    b.setAttribute("aria-selected", on ? "true" : "false");
  }
  const panes = $("set-panes");
  if (panes) for (const p of panes.querySelectorAll(".set-pane")) p.hidden = p.dataset.sec !== n;
  if (n === "site") setSitePage(sitePage, false);
  if (n === "move") vfyPaint().catch(() => {});
  if (n === "bg") bgPaint();
  if (remember !== false) { try { localStorage.setItem(SET_SEC_PREF, n); } catch (_) {} }
  if (n === "about") aboutPaint().catch(() => {});
  return n;
}
try { const saved = localStorage.getItem(SET_SEC_PREF); if (SET_SECS.includes(saved)) setSec = saved; } catch (_) {}

/* 关于（1.2.10-Alpha4）：版本 / 安装位 / 数据目录 / 设置迁移。
   导出只带「本机偏好」这一层：外观、终端、续传、更新通道、站点别名、掩码与队列偏好。
   明确不带密码（在后端凭据库）、已知主机、命令库正文、历史/书签/草稿、上次填过的占位值——
   那些要么是别人的机器也能用的凭据，要么是体积很大的内容，混进来就不再是「设置」了。 */
const PREF_KEYS = [
  SETTINGS_KEY, SET_SEC_PREF, SITE_PAGE_PREF, ALIAS_PREF, TWIN_OFF_KEY, SCHEME_KEY, MK_PREF, Q_PREF, LIB_HERE_KEY,
  UPD_K.channel, UPD_K.freq, UPD_K.skip, UPD_K.muted, UPD_K.auto,
];
let aboutInfo = null;

function aboutKind(exe) {
  const p = String(exe || "").replace(/\//g, "\\").toLowerCase();
  if (p.endsWith("\\appdata\\local\\portio\\portio-app.exe")) return "安装版";
  if (p.endsWith("\\portio.app\\contents\\macos\\portio-app")) return "安装版";
  return "开发构建";
}

function aboutPath(id, value) {
  const el = $(id);
  if (!el) return;
  el.textContent = value || "—";
  el.title = value || "";
}

/** 上次检查更新的时间：取 localStorage 里那份（跨启动留着），不是只活在这一次运行里。 */
function aboutWhen(ms) {
  const d = new Date(ms);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function aboutLastPaint() {
  const el = $("ab-last");
  if (!el) return;
  const last = Number(localStorage.getItem(UPD_K.last) || 0);
  el.textContent = last > 0 ? `${aboutWhen(last)}（本机时间）` : "尚未检查";
  el.title = last > 0 ? "上一次检查更新的时间；每次检查（含自动）都会记" : "";
  return el.textContent;
}

async function aboutPaint() {
  const ver = $("ab-ver");
  if (!core) {
    if (ver) ver.textContent = "v" + (updCurrent() || "—");
    $("ab-build").textContent = "浏览器预览";
    aboutLastPaint();
    return null;
  }
  try { aboutInfo = await call("app_info", {}); } catch (_) { aboutInfo = null; }
  const i = aboutInfo || {};
  ver.textContent = "v" + (i.version || updCurrent() || "—");
  $("ab-build").textContent = i.exe ? aboutKind(i.exe) : "";
  aboutPath("ab-exe", i.exe);
  aboutPath("ab-data", i.dataDir);
  aboutPath("ab-log", i.logPath);
  aboutLastPaint();
  return aboutInfo;
}

function prefSnapshot() {
  const pref = {};
  for (const k of PREF_KEYS) {
    try { const v = localStorage.getItem(k); if (v != null) pref[k] = v; } catch (_) {}
  }
  return {
    app: "Portio",
    kind: "settings",
    v: 1,
    version: (aboutInfo && aboutInfo.version) || updCurrent() || "",
    exportedAt: new Date().toISOString(),
    pref,
  };
}

/** 只认白名单里的键、值只认字符串：别人的 JSON、手改坏的字段都不许灌进本机。 */
function prefApply(obj) {
  if (!obj || obj.kind !== "settings" || !obj.pref || typeof obj.pref !== "object" || Array.isArray(obj.pref)) {
    return { ok: false, why: "不是 Portio 设置文件", n: 0, skipped: 0 };
  }
  let n = 0;
  let skipped = 0;
  for (const [k, v] of Object.entries(obj.pref)) {
    if (!PREF_KEYS.includes(k) || typeof v !== "string") { skipped++; continue; }
    try { localStorage.setItem(k, v); n++; } catch (_) { skipped++; }
  }
  if (n > 0) {
    applySettings(readSettings());
    aliasPaint();
    syncSchemeName();
    aliasTouch();
    renderTwinOff();
    twinRescan().catch(() => {});
  }
  return { ok: n > 0, why: n > 0 ? "" : "文件里没有能认的项", n, skipped };
}

function prefNote(text, bad) {
  const el = $("pref-note");
  if (!el) return;
  el.textContent = text;
  el.classList.toggle("err", !!bad);
}

async function prefExport() {
  if (!core) { prefNote("导出需在桌面端执行", true); return; }
  await aboutPaint();
  const snap = prefSnapshot();
  const name = `Portio 设置 ${snap.version}`.trim();
  try {
    const p = await call("pref_save", { defaultName: name, text: JSON.stringify(snap, null, 2) });
    if (!p) return;
    prefNote(`已导出 ${Object.keys(snap.pref).length} 项 → ${String(p).split(/[\\/]/).pop()}`, false);
  } catch (err) {
    prefNote(`导出失败：${err}`, true);
  }
}

async function prefImport() {
  if (!core) { prefNote("导入要在桌面版里做", true); return; }
  let f = null;
  try { f = await call("pref_pick", {}); } catch (err) { prefNote(`导入失败：${err}`, true); return; }
  if (!f) return;
  let obj = null;
  try { obj = JSON.parse(f.text); } catch (_) { prefNote("这份文件不是 JSON，设置没动", true); return; }
  const r = prefApply(obj);
  const file = String(f.path || "").split(/[\\/]/).pop();
  if (!r.ok) { prefNote(`${r.why}（${file}）`, true); return; }
  prefNote(`已导入 ${r.n} 项${r.skipped ? ` · 跳过 ${r.skipped} 项` : ""}（${file}）`, false);
}

function openSettings() {
  aliasPaint();
  setSecGo(setSec, false);
  if (setSec === "about") aboutPaint().catch(() => {});
  $("settings").hidden = false;
  const f = updFreq();
  if ((f !== "manual" && upd.state === "idle") || (upd.state === "error" && !upd.checkedAt)) updCheck({ manual: false });
}

// 端到端测试口：截图脚本 / 门禁从这里发起真实检查与下载，不额外造一套逻辑。
// demo 只摆更新条要看的那几个状态（不联网、不下载），截「下载中 / 就绪 / 安装中 / 失败」用。
function updDemo(state, extra = {}) {
  Object.assign(upd, {
    current: updCurrent() || "1.4.9-Alpha1",
    latest: "1.4.9-Alpha2",
    channel: updChannel(),
    error: "",
    errFrom: "",
    barHide: "",
    got: 0,
    total: 5003385,
    pct: 0,
    rate: 0,
    checkedAt: Date.now(),
    downloaded: null,
    release: null,
    asset: null,
  }, extra);
  if (state === "newer") upd.asset = { name: "Portio_1.4.9-Alpha2_x64-setup.exe", size: 5003385, digest: "sha256:" + "0".repeat(64), browser_download_url: "https://github.com/x/y" };
  if (state === "ready" || state === "installing") upd.downloaded = { path: "C:\\Users\\you\\Downloads\\Portio_1.4.9-Alpha2_x64-setup.exe", sha256: "0".repeat(64), size: 5003385 };
  upd.state = state;
  updPaint();
  return { state: upd.state, shown: !$("updbar").hidden };
}

window.__portioUpdate = {
  state: upd, check: updCheck, start: updStart, demo: updDemo,
  bar: () => $("updbar"), paint: updBarPaint, install: updInstallNow,
  // e2e 用：按下「重新启动并安装」后 1.2 秒内把定时器掐掉，证明"按了不是马上退"
  abortInstall: () => { clearTimeout(updInstallTimer); upd.state = "ready"; updPaint(); return upd.state; },
};


/* ---------- 装配 ---------- */

$("go").addEventListener("keydown", (e) => { if (e.key === "Enter") submit(); });
$("btn-connect").addEventListener("click", submit);
$("form").addEventListener("submit", (e) => {
  e.preventDefault();
  if (!pending) return;
  const pass = $("a-pass").value;
  const keep = $("a-keep").checked;
  connect(pending, pass, $("a-key").value.trim(), keep, pending.jump, keep && !!pass, pending.stripReuse);
});
$("a-cancel").addEventListener("click", unask);
$("ask").addEventListener("click", (e) => { if (e.target === $("ask")) unask(); });

// 服务器提问：回车提交，取消即断开；点遮罩也算取消
$("authp-form").addEventListener("submit", (e) => { e.preventDefault(); submitAuthPrompt(); });
$("authp-cancel").addEventListener("click", cancelAuthPrompt);
$("authp").addEventListener("click", (e) => { if (e.target === $("authp")) cancelAuthPrompt(); });

// 生成密钥：两处入口（连接弹窗、补全信息弹窗）填回各自的私钥输入框
$("c-keygen").addEventListener("click", () => openKeygen((k) => { setConnAuth("key"); $("c-key").value = k.privatePath; }));
$("a-keygen").addEventListener("click", () => openKeygen((k) => { $("a-key").value = k.privatePath; }));
$("kg-ok").addEventListener("click", doKeygen);
$("kg-cancel").addEventListener("click", closeKeygen);
$("keygen").addEventListener("click", (e) => { if (e.target === $("keygen")) closeKeygen(); });
for (const b of $("kg-kind").children) b.addEventListener("click", () => setSeg("kg-kind", b.dataset.v));
// 记满 40 对时挑一条退场：取消就原样不动，点外面也算取消
$("twinpick-cancel").addEventListener("click", twinOffPickClose);
$("twinpick").addEventListener("click", (e) => { if (e.target === $("twinpick")) twinOffPickClose(); });
$("aliaspick-cancel").addEventListener("click", aliasPickClose);
$("aliaspick").addEventListener("click", (e) => { if (e.target === $("aliaspick")) aliasPickClose(); });

// 新建 / 编辑连接
$("btn-new").addEventListener("click", () => openConn(null));
$("conn-form").addEventListener("submit", saveConn);
$("c-cancel").addEventListener("click", closeConn);
$("conn").addEventListener("click", (e) => { if (e.target === $("conn")) closeConn(); });
for (const b of $("c-auth").children) b.addEventListener("click", () => { if (!b.disabled) setConnAuth(b.dataset.v); });
$("c-jump-add").addEventListener("click", () => {
  const rows = jumpRows();
  if (rows.length >= JUMP_MAX) return;
  rows.push({ host: "", port: 22, user: "", password: null });
  renderJumps(rows);
  // 新加的一跳直接给焦点，省得用户自己去找那一段
  $("c-jumps").lastElementChild?.querySelector('[data-f="host"]')?.focus();
});
$("c-del").addEventListener("click", async () => {
  if (!editingRec) return;
  const r = editingRec;
  closeConn();
  await removeRecord(r);
});

// 更多菜单
$("btn-more").addEventListener("click", (e) => {
  e.stopPropagation();
  if ($("menu").hidden) openMenu(); else closeMenu();
});
$("btn-cmdbar").addEventListener("click", () => toggleCmdbar());
$("d-more").addEventListener("click", (e) => {
  e.stopPropagation();
  if ($("dmenu").hidden) openDrawerMenu(); else closeDrawerMenu();
});
$("dmenu").addEventListener("click", () => closeDrawerMenu());
$("menu").addEventListener("click", (e) => {
  const act = e.target.closest("[data-act]")?.dataset.act;
  if (!act) return;
  closeMenu();
  if (act === "settings") openSettings();
  else if (act === "hosts") openHosts();
  else if (act === "about") { openSettings(); setSecGo("about"); }
});
// 终端条 ⋯：五项都回到终端对象里，快捷键只是捷径
$("tml").addEventListener("click", (e) => {
  const id = e.target.closest("[role=menuitem]")?.id;
  if (!id) return;
  closeTml();
  if (id === "tml-history") openHistory();
  else if (id === "tml-compose") toggleCompose(true);
  else if (id === "tml-rules") openRules();
  else if (id === "tml-log") openSessionLog();
  else if (id === "tml-deploy") deployKey();
  else if (id === "tml-find") openFind();
});
// 会话面板脚「导入」
$("p-import").addEventListener("click", (e) => {
  e.stopPropagation();
  if ($("p-import-menu").hidden) openImportMenu(); else closeImportMenu();
});
$("p-import-menu").addEventListener("click", (e) => {
  const kind = e.target.closest("[data-import]")?.dataset.import;
  if (!kind) return;
  closeImportMenu();
  closeSessions();
  runImport(kind);
});
document.addEventListener("click", (e) => {
  if (!$("menu").hidden && !e.target.closest("#menu, #btn-more")) closeMenu();
  if (!$("dmenu").hidden && !e.target.closest("#dmenu, #d-more")) closeDrawerMenu();
  if (!$("tml").hidden && !e.target.closest("#tml, .cmdbar-more")) closeTml();
  if (!$("p-import-menu").hidden && !e.target.closest("#p-import-menu, #p-import")) closeImportMenu();
  if (!$("ctxmenu").hidden && !e.target.closest("#ctxmenu")) ctxClose();
  if (!$("q-capmenu").hidden && !e.target.closest("#q-capmenu, .q-capbtn")) qCapClose();
  if (!$("tabmenu").hidden && !e.target.closest("#tabmenu, #tabs .tab, #tabs .tabgroup")) tabMenuClose();
  if (!$("gripmenu").hidden && !e.target.closest("#gripmenu, #pane-grip")) gripMenuClose();
});

// 设置
for (const b of $("set-nav").querySelectorAll(".set-nav-item")) b.addEventListener("click", () => setSecGo(b.dataset.sec));
for (const b of $("site-tabs").querySelectorAll(".site-tab")) b.addEventListener("click", () => setSitePage(b.dataset.page));
for (const [id, k] of [["s-theme", "theme"], ["s-font", "uiSize"], ["s-density", "density"], ["s-term-font", "termFont"]]) {
  for (const b of $(id).children) b.addEventListener("click", () => saveSettings({ [k]: b.dataset.v }));
}
for (const b of $("s-term-theme").children) b.addEventListener("click", () => {
  if (b.dataset.v === "custom" && !readTermScheme()) { schemeImport(); return; }
  saveSettings({ termTheme: b.dataset.v });
});
$("scheme-import").addEventListener("click", schemeImport);
$("scheme-export").addEventListener("click", schemeExport);
for (const b of $("s-accent").children) b.addEventListener("click", () => saveSettings({ accent: b.dataset.v }));
for (const b of $("s-resume").children) b.addEventListener("click", () => saveSettings({ resumeMode: b.dataset.v }));
for (const b of $("s-prefetch").children) b.addEventListener("click", () => saveSettings({ prefetchDepth: Number(b.dataset.v) }));
/* 默认档：既决定「记住比例」关掉时的宽度，也决定双击把手的回落点；
   点一下当场就把当前比例挪过去，避免「记着这一对的宽度、点默认档却没反应」——
   所以顺手把这一对的记忆删掉：换档就是「这对机器改用默认」，旧记忆不许压着。 */
for (const b of $("s-splitdef").children) b.addEventListener("click", () => {
  const d = b.dataset.v;
  saveSettings({ splitDef: d });
  splitForget(splitPairKey());
  if (splitLive()) splitSetRatio(SPLIT_DEFS[d] ?? 0.5, readSettings().splitMem !== false);
});
$("s-splitmem").addEventListener("change", (e) => saveSettings({ splitMem: !!e.target.checked }));
for (const b of $("s-drawermode").children) b.addEventListener("click", () => saveSettings({ drawerMode: b.dataset.v }));
$("s-verify").addEventListener("change", (e) => saveSettings({ verifyAfter: !!e.target.checked }));
$("s-recon").addEventListener("change", (e) => { saveSettings({ recon: !!e.target.checked }); arToggle(!!e.target.checked); });
/* 后台页两件：关窗去哪、要不要发系统通知。
   勾选只写本机偏好；「留在托盘」还要落到 Rust 那边（关窗是窗口事件，前端接不到）。 */
for (const b of $("s-tray").children) {
  b.addEventListener("click", () => {
    saveUi({ tray: b.dataset.v === "tray" });
    traySync();
    bgPaint();
  });
}
$("s-events").addEventListener("change", (e) => { saveUi({ events: !!e.target.checked }); bgPaint(); });
$("s-verify-export").addEventListener("click", verifyExport);
$("s-resume-min").addEventListener("change", (e) => {
  const n = Number(e.target.value);
  const kb = Number.isFinite(n) && n >= 0 ? Math.min(1048576, Math.floor(n)) : 100;
  saveSettings({ resumeMinKb: kb });
});
$("s-close").addEventListener("click", () => { $("settings").hidden = true; });
$("settings").addEventListener("click", (e) => { if (e.target === $("settings")) $("settings").hidden = true; });
// 关于：导出/导入设置、打开安装位与数据目录（都用后端现取的路径，不在前端拼）
$("pref-export").addEventListener("click", prefExport);
$("pref-import").addEventListener("click", prefImport);
$("ab-exe-open").addEventListener("click", () => {
  const p = aboutInfo && aboutInfo.exe;
  if (!p || !core) return;
  call("reveal_path", { path: p }).catch((e) => prefNote(`打不开：${e}`, true));
});
$("ab-data-open").addEventListener("click", () => {
  const p = aboutInfo && aboutInfo.dataDir;
  if (!p || !core) return;
  call("reveal_path", { path: p }).catch((e) => prefNote(`打不开：${e}`, true));
});
// 运行日志：后端 diag_reveal 会在资源管理器里直接选中 portio.log（没有就先落一份空文件），
// 所以这里不用前端拼路径，也不自己拼 explorer 命令行。
$("ab-log-open").addEventListener("click", () => {
  if (!core) return toast("浏览器预览无后端，无法打开日志目录");
  call("diag_reveal").catch((e) => toast(`打开日志目录失败：${e}`));
});
// 诊断包（F13）：后端组包并让用户选落点；这里只负责把结论说清楚——
// 导到哪、多大、几个条目、其中几条错误摘要。取消对话框不算失败，什么都不说。
let aboutPackPath = "";
function aboutPackSize(bytes) {
  const n = Number(bytes || 0);
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}
/** 导出结果落到界面：真实按钮与 e2e 的测试口都走这一段，免得两边说法不一样。 */
function aboutPackPaint(r) {
  if (!r || !r.path) return;
  aboutPackPath = String(r.path);
  const name = aboutPackPath.split(/[\\/]/).pop() || aboutPackPath;
  const note = $("ab-pack-note");
  note.textContent = `已导出 ${aboutPackSize(r.bytes)}：${name}`;
  note.title = `${aboutPackPath}\n${Number(r.errors || 0)} 条错误摘要`;
  const open = $("ab-pack-open");
  open.hidden = false;
  open.title = aboutPackPath;
  return note.textContent;
}
$("ab-pack").addEventListener("click", async () => {
  const btn = $("ab-pack");
  if (!core) return toast("浏览器预览无后端，无法导出诊断包");
  if (btn.disabled) return;
  const label = btn.textContent;
  btn.disabled = true;
  btn.textContent = "导出中…";
  try {
    const r = await call("diag_export", {});
    if (!r) return; // 用户在选择框里取消了
    aboutPackPaint(r);
    toast(`诊断包已导出：${aboutPackPath.split(/[\\/]/).pop()}`);
  } catch (e) {
    toast(`导出诊断包失败：${e}`);
  } finally {
    btn.disabled = false;
    btn.textContent = label;
  }
});
$("ab-pack-open").addEventListener("click", () => {
  if (!aboutPackPath || !core) return;
  call("reveal_path", { path: aboutPackPath }).catch((e) => toast(`打不开：${e}`));
});
$("ab-check").addEventListener("click", async () => {
  if (!core) return toast("浏览器预览无后端，更新功能不可用");
  await updCheck({ manual: true });
  aboutLastPaint();
});
// 站点别名：两个框 + 添加；回车等于点添加。加完清空两个框，列表当场重画
function aliasAddFromForm() {
  const from = $("alias-from").value;
  const to = $("alias-to").value;
  const res = aliasAdd(from, to);
  if (!res.ok) { toast(res.why); return false; }
  $("alias-from").value = "";
  $("alias-to").value = "";
  $("alias-from").focus();
  const n = (res.added || []).length;
  const skip = (res.skipped || []).length;
  const site = aliasNorm(to);
  toast(n > 1 ? `已将 ${n} 种写法都指向「${site}」${skip ? `（跳过 ${skip} 条）` : ""}`
    : res.existed ? `已将「${aliasNorm(from)}」重定向至「${site}」` : "已添加别名");
  return true;
}
$("alias-add").addEventListener("click", aliasAddFromForm);
$("twin-off-clear").addEventListener("click", () => {
  twinOffClear();
  twinRescan().catch(() => {});
  toast("同机提示已全部恢复");
});
renderTwinOff();
for (const id of ["alias-from", "alias-to"]) {
  $(id).addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    aliasAddFromForm();
  });
}
$("h-close").addEventListener("click", () => { $("hosts").hidden = true; });
$("hosts-q").addEventListener("input", (e) => renderHosts(e.target.value));
$("hosts").addEventListener("click", (e) => { if (e.target === $("hosts")) $("hosts").hidden = true; });

// 终端查找
$("find-q").addEventListener("input", () => { findAt = -1; searchFind($("find-q").value, 1); });
$("find-q").addEventListener("keydown", (e) => {
  e.stopPropagation();
  if (e.key === "Enter") { e.preventDefault(); searchFind($("find-q").value, e.shiftKey ? -1 : 1); }
  else if (e.key === "Escape") { e.preventDefault(); closeFind(); }
});
$("find-next").addEventListener("click", () => searchFind($("find-q").value, 1));
$("find-prev").addEventListener("click", () => searchFind($("find-q").value, -1));
$("find-close").addEventListener("click", closeFind);

$("btn-files").addEventListener("click", () => ($("drawer").hidden ? openFiles() : closeFiles()));
$("btn-split").addEventListener("click", toggleSplit);
$("btn-sync").addEventListener("click", () => syncClear());
splitBindGrip();
$("btn-disc").addEventListener("click", () => closeSession(cur));
$("d-close").addEventListener("click", closeFiles);
$("ft-sync").addEventListener("click", openSync);
$("ft-compare").addEventListener("click", openCompare);
$("ft-mask").addEventListener("click", openMask);
$("mask-close").addEventListener("click", closeMask);
$("mask-apply").addEventListener("click", applyMask);
$("mask-clear").addEventListener("click", () => { $("mask-local").value = ""; $("mask-remote").value = ""; });
$("mask").addEventListener("click", (e) => { if (e.target === $("mask")) closeMask(); });
for (const id of ["mask-local", "mask-remote"]) {
  $(id).addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); applyMask(); } });
}
$("cmp-close").addEventListener("click", closeCompare);
$("cmp").addEventListener("click", (e) => { if (e.target === $("cmp")) closeCompare(); });
for (const b of $("cmp-by").children) {
  b.addEventListener("click", () => { cmp.by = b.dataset.v; cmpPaintBy(); runCompare(); });
}
$("cmp-diff").addEventListener("change", () => { cmp.onlyDiff = $("cmp-diff").checked; runCompare(); });
$("cmp-rescan").addEventListener("click", runCompare);
$("cmp-pick").addEventListener("click", async () => {
  const dir = await call("local_pick_dir", { default: $("cmp-local").value.trim() || null });
  if (dir) { $("cmp-local").value = dir; runCompare(); }
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("mask").hidden) { e.preventDefault(); closeMask(); return; }
  if (e.key === "Escape" && !$("cmp").hidden) { e.preventDefault(); closeCompare(); }
  // 文件筛选行只收自己那一层：Esc 先关筛选，不顺手把整个抽屉也关掉
  if (e.key === "Escape" && !dlgHidden("file-find")) { e.preventDefault(); findClose(); }
});
$("ft-mkdir").addEventListener("click", () => doMkdir());
$("d-queue").addEventListener("click", openQueue);
$("pb-cancel").addEventListener("click", pbCancel);

// 传输队列面板
$("q-close").addEventListener("click", closeQueue);
for (const b of $("q-conc").children) b.addEventListener("click", () => qSetConc(Number(b.dataset.v)));
for (const b of $("q-rate").children) b.addEventListener("click", () => {
  q.rate = Number(b.dataset.v);
  qPrefWrite();
  qPaint();
  qApplyRate();
});
$("q-pause").addEventListener("click", qTogglePause);
$("q-cancel").addEventListener("click", qCancelRest);
$("q-clear").addEventListener("click", qClearDone);
$("q-list").addEventListener("click", (e) => {
  const c = e.target.closest(".q-capbtn");
  if (c && c.dataset.uid) {
    const j = q.jobs.find((x) => x.uid === Number(c.dataset.uid));
    if (j) qCapOpen(c, j);
    return;
  }
  const b = e.target.closest(".q-act");
  if (!b || !b.dataset.uid) return;
  const j = q.jobs.find((x) => x.uid === Number(b.dataset.uid));
  if (!j) return;
  if (j.state === "wait") { qResumeRow(j); return; }
  if (b.classList.contains("q-part")) { qCleanPart(j); return; }
  qToggleJob(j);
});
$("q-capmenu").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-v]");
  if (!b) return;
  const j = q.jobs.find((x) => x.uid === qCapFor);
  qCapClose();
  if (j) qSetJobCap(j, Number(b.dataset.v));
});
// 标签栏菜单：改名 / 移入组 / 收组，两种菜单共用一颗按钮流
$("tabmenu").addEventListener("click", (e) => {
  const k = e.target.closest("button[data-k]")?.dataset.k;
  if (!k) return;
  tabMenuRun(k);
});
// 分屏把手菜单：三档与「忘记这一对」，同样一颗按钮流（禁用项不响应，走 disabled 而不是判断 k）
$("gripmenu").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-k]");
  if (!b || b.disabled) return;
  gripMenuRun(b.dataset.k);
});

// 同步面板：方向 / 路径 / 扫描 / 开始 / 取消 / 守护上传
for (const b of $("sy-dir").children) b.addEventListener("click", () => {
  sy.dir = b.dataset.v;
  paintSyDir();
  // 换方向后旧计划作废：不重扫就点开始会按新方向跑，和眼前列的行对不上
  sy.plan = null;
  $("sy-apply").disabled = true;
  $("sy-sum").textContent = "换了方向，重新扫描";
  $("sy-count").textContent = "";
  $("sy-list").textContent = "";
});
for (const id of ["sy-local", "sy-remote"]) {
  $(id).addEventListener("input", () => {
    sy.plan = null;
    $("sy-apply").disabled = true;
  });
  $(id).addEventListener("keydown", (e) => {
    e.stopPropagation();
    if (e.key === "Enter") { e.preventDefault(); syScan(); }
  });
}
$("sy-over").addEventListener("change", () => {
  sy.plan = null;
  $("sy-apply").disabled = true;
  $("sy-sum").textContent = "覆盖开关变了，重新扫描";
});
$("sy-scan").addEventListener("click", syScan);
$("sy-apply").addEventListener("click", syApply);
$("sy-cancel").addEventListener("click", syCancelRun);
$("sy-watch-btn").addEventListener("click", syWatchToggle);
$("sy-x").addEventListener("click", closeSync);
$("syncbox").addEventListener("click", (e) => { if (e.target === $("syncbox")) closeSync(); });

// 权限弹窗：勾选与三位八进制互相换算$("perm-grid").addEventListener("change", () => permPaint(permReadGrid()));
$("perm-mode").addEventListener("input", () => {
  const t = String($("perm-mode").value || "").trim();
  const m = permFromInput();
  $("perm-mode").classList.toggle("bad", m == null && t.length > 0);
  $("perm-pre").textContent = m == null ? "—" : permRwx(m);
  if (m != null) {
    for (const box of $("perm-grid").querySelectorAll("input[data-bit]")) {
      box.checked = (m & Number(box.dataset.bit)) !== 0;
    }
  }
});
for (const b of document.querySelectorAll("#perm .perm-line [data-p]")) {
  b.addEventListener("click", () => permPaint(parseInt(b.dataset.p, 8)));
}
$("perm-ok").addEventListener("click", applyPerm);
$("perm-cancel").addEventListener("click", closePerm);
$("perm").addEventListener("click", (e) => { if (e.target === $("perm")) closePerm(); });

// 批量重命名：换规则即时重画预览（输入就在预览上方，改一个字就看结果）
for (const b of $("bren-mode").children) b.addEventListener("click", () => brenSetMode(b.dataset.v));
for (const id of ["bren-pre", "bren-suf", "bren-start", "bren-pad", "bren-pat", "bren-rep", "bren-pre2", "bren-suf2", "bren-ext"]) {
  $(id).addEventListener("input", brenPaint);
}
$("bren-ok").addEventListener("click", applyBRename);
$("bren-cancel").addEventListener("click", closeBRename);
$("bren").addEventListener("click", (e) => { if (e.target === $("bren")) closeBRename(); });
$("bren").addEventListener("keydown", (e) => {
  e.stopPropagation();
  if (e.key === "Enter") { e.preventDefault(); applyBRename(); }
  else if (e.key === "Escape") { e.preventDefault(); closeBRename(); }
});
$("perm-mode").addEventListener("keydown", (e) => {
  e.stopPropagation();
  if (e.key === "Enter") { e.preventDefault(); applyPerm(); }
  else if (e.key === "Escape") { e.preventDefault(); closePerm(); }
});

// 会话面板页签 / 转发表单
for (const b of $("p-tabs").children) b.addEventListener("click", () => palTab(b.dataset.t));
for (const b of $("fwd-kind").children) b.addEventListener("click", () => { fwdKind = b.dataset.v; fwdPaintKind(); });
$("fwd-refresh").addEventListener("click", fwdRefresh);
$("fwd-form").addEventListener("submit", (e) => { e.preventDefault(); fwdStart(); });

// 文件右键菜单 / 改名输入 / 删除确认 / 远端编辑
$("ctxmenu").addEventListener("click", (e) => {
  const k = e.target.closest("[data-k]")?.dataset.k;
  if (!k) return;
  const f = ctxTarget;
  ctxClose();
  ctxRun(k, f);
});
$("drawer").addEventListener("contextmenu", (e) => {
  if (e.target.closest("li, .crumb-row, .drawer-foot")) return;
  e.preventDefault();
  ctxOpen(e.clientX, e.clientY, null);
});
$("name-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const run = nameRun;
  if (!run) return;
  $("name-ok").disabled = true;
  let err = "";
  try { err = await run($("name-input").value); } catch (x) { err = String(x); }
  $("name-ok").disabled = false;
  if (err) { toast(String(err)); $("name-input").focus(); return; }
  closeName();
});
// 头部 icon-btn 就是「取消」：脚部只留会改变状态的动作，同一个关闭动作不留两个表达位
$("name-x").addEventListener("click", closeName);
$("namebox").addEventListener("click", (e) => { if (e.target === $("namebox")) closeName(); });
$("cf-cancel").addEventListener("click", closeConfirm);
$("cf-ok").addEventListener("click", async () => {
  const run = confirmRun;
  closeConfirm();
  if (!run) return;
  try { await run(); } catch (err) { showAlert(String(err)); }
});
$("confirm").addEventListener("click", (e) => { if (e.target === $("confirm")) closeConfirm(); });
$("edit-cancel").addEventListener("click", () => closeEditor(false));
$("edit-save").addEventListener("click", saveEditor);
$("edit-text").addEventListener("input", () => $("edit-text").classList.toggle("dirty", editDirty()));
$("edit-text").addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); saveEditor(); }
  else if (e.key === "Escape") { e.preventDefault(); closeEditor(false); }
  e.stopPropagation();
});
$("edit").addEventListener("click", (e) => { if (e.target === $("edit")) closeEditor(false); });

$("d-main").addEventListener("click", () => {
  const act = $("d-main").dataset.act;
  const it = picked(act === "上传" ? "local" : "remote");
  if (!it.length) return;
  if (act === "下载") downloadMany(it); else uploadMany(it);
});
for (const b of $("mode").children) b.addEventListener("click", () => setMode(b.dataset.m));
// 双栏里「最后动过哪一栏」决定主钮方向：两列都挂一次，点行、点空白都算。
// 同时把 fmode 跟过去，改名 / 删除 / 新建这些按 fmode 判远端还是本机的动作才不会打错栏。
for (const [id, k] of [["files", "remote"], ["files-l", "local"]]) {
  $(id).addEventListener("pointerdown", () => {
    if (focusPane === k) return;
    focusPane = k;
    if (dual) fmode = k;
    paintSel();
  });
}
// 双栏里每列自己的路径行：面包屑里的层级链接各自导航，点空白处不算数（避免误触重列）
for (const b of $("s-fmpane").children) b.addEventListener("click", () => applyDual(b.dataset.v === "dual", true));
applyDual(dual, false);
$("crumb-row").addEventListener("click", (e) => {
  if (e.target.closest("a, input, .seg, .icon-btn")) return;
  if (dual) return;  // 双栏下顶部那行不再承担路径
  editPath();
});
$("alert-x").addEventListener("click", hideAlert);
$("alert-more-btn").addEventListener("click", toggleAlertMore);
$("alert-alt").addEventListener("click", () => {
  const run = alertAltRun;
  hideAlert();
  if (run) Promise.resolve(run()).catch((err) => showAlert(String(err)));
});
$("alert-copy").addEventListener("click", copyAlertValue);
$("alert-act").addEventListener("click", () => {
  const run = alertRun;
  hideAlert();
  if (run) Promise.resolve(run()).catch((err) => showAlert(String(err)));
});

// 会话面板
$("btn-sessions").addEventListener("click", (e) => {
  e.stopPropagation();
  if ($("palette").hidden) openSessions(); else closeSessions();
});
$("p-close").addEventListener("click", closeSessions);
$("p-q").addEventListener("input", () => { palIdx = -1; renderSessions($("p-q").value); });
$("p-q").addEventListener("keydown", (e) => {
  e.stopPropagation();
  if (e.key === "ArrowDown") { e.preventDefault(); palMove(1); }
  else if (e.key === "ArrowUp") { e.preventDefault(); palMove(-1); }
  else if (e.key === "Enter") { e.preventDefault(); (palRows[palIdx] || palRows[0])?.run(); }
  else if (e.key === "Escape") { e.preventDefault(); closeSessions(); }
});
$("palette").addEventListener("click", (e) => { if (e.target === $("palette")) closeSessions(); });

// 命令历史浮层：↑↓ 选、Enter 发送、单击只填入
$("hist-close").addEventListener("click", closeHistory);
$("history").addEventListener("click", (e) => { if (e.target === $("history")) closeHistory(); });
$("hist-q").addEventListener("input", (e) => { histIdx = -1; renderHistory(e.target.value); });
$("hist-q").addEventListener("keydown", (e) => {
  e.stopPropagation();
  if (e.key === "ArrowDown") { e.preventDefault(); histMove(1); }
  else if (e.key === "ArrowUp") { e.preventDefault(); histMove(-1); }
  else if (e.key === "Enter") { e.preventDefault(); const cmd = histRows[histIdx >= 0 ? histIdx : 0]; if (cmd) histPick(cmd, true); }
  else if (e.key === "Escape") { e.preventDefault(); closeHistory(); }
});
$("hist-list").addEventListener("keydown", (e) => {
  if (e.key === "ArrowDown") { e.preventDefault(); histMove(1); }
  else if (e.key === "ArrowUp") { e.preventDefault(); histMove(-1); }
  else if (e.key === "Enter") { e.preventDefault(); const cmd = histRows[histIdx >= 0 ? histIdx : 0]; if (cmd) histPick(cmd, true); }
  else if (e.key === "Escape") { e.preventDefault(); closeHistory(); }
});
$("hist-clear").addEventListener("click", () => {
  writeHistory([]);
  histRows = []; histIdx = -1;
  renderHistory($("hist-q").value);
  toast("本机命令历史已清空");
});

// 书签 / 最近目录
$("d-fav").addEventListener("click", () => { closeDrawerMenu(); if ($("favs").hidden) openFavs(); else closeFavs(); });
// 并排双栏：抽屉里就能切，不用再进设置；同一件事两个入口都指向 applyDual，状态各自跟着实际形态走
$("d-pane").addEventListener("click", () => {
  closeDrawerMenu();
  applyDual(!dual, true);
  toast(dual ? "已并排：本机在左、远端在右" : "已回到单栏");
});
$("favs-close").addEventListener("click", closeFavs);
$("favs").addEventListener("click", (e) => { if (e.target === $("favs")) closeFavs(); });
$("fav-add").addEventListener("click", toggleFavCurrent);
$("fav-clear").addEventListener("click", clearRecent);

// 自定义命令：库在浮层里，芯片在 pane 顶上
$("quick-close").addEventListener("click", closeQuick);
$("quick").addEventListener("click", (e) => { if (e.target === $("quick")) closeQuick(); });
$("lib-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const res = libAdd($("lib-name").value, $("lib-cmd").value);
  if (!res.ok) {
    toast(res.why);
    $("lib-cmd").focus();
    return;
  }
  $("lib-name").value = "";
  $("lib-cmd").value = "";
  $("lib-cmd").focus();
});
$("lib-group-add").addEventListener("click", () => {
  const form = $("lib-group-form");
  form.hidden = !form.hidden;
  if (!form.hidden) { $("lib-group-name").value = ""; $("lib-group-name").focus(); }
});
$("lib-group-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const res = libGroupAdd($("lib-group-name").value);
  if (!res.ok) { toast(res.why); $("lib-group-name").focus(); return; }
  $("lib-group-form").hidden = true;
  $("lib-cmd").focus();
});
$("lib-group-del").addEventListener("click", () => {
  const res = libGroupDel();
  toast(res.ok ? `已删除分组，${res.moved} 条命令移至「${res.to}」` : res.why);
});
// 标站点：给当前分组挂一个主机标签，换台机器时这组会灰着显示；留空就是退回「通用」
$("lib-group-site").addEventListener("click", () => {
  const form = $("lib-site-form");
  form.hidden = !form.hidden;
  if (!form.hidden) {
    const lib = readLib();
    const g = lib.groups.find((x) => x.id === libGroupSel);
    $("lib-site-name").value = (g && g.site) || "";
    $("lib-site-name").focus();
  }
});
$("lib-site-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const res = libGroupSite($("lib-site-name").value);
  if (!res.ok) { toast(res.why); return; }
  $("lib-site-form").hidden = true;
  toast(res.site ? `已将「${res.group}」标注为 ${res.site}` : `已将「${res.group}」恢复为通用分组`);
});
// 只看本站：切一下筛不筛，命中数写在分组头。筛掉了不代表删了，再点一下就回来
$("lib-here-only").addEventListener("click", () => {
  const on = libSetHereOnly(!libHereOnly);
  const hidden = readLib().groups.filter((g) => g.site && !siteIsHere(g.site)).length;
  toast(on ? (hidden ? `仅显示本站：已收起的其他站点分组 ${hidden} 个` : "仅显示本站：没有需要收起的其他站点分组") : "显示全部分组");
});
// 全库搜索：输入即筛（≤120 条，不用防抖），Esc 清空；查询非空时右侧列表换成全库命中，
// 「只看本站」那层筛子不参与——搜的就是「那条命令到底在哪台」。
function libSetQuery(q) {
  libQuery = String(q == null ? "" : q);
  renderLib();
  return libQuery.trim();
}
$("lib-search").addEventListener("input", (e) => { libSetQuery(e.target.value); });
$("lib-search").addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    e.preventDefault();
    e.stopPropagation();
    libSetQuery("");
    $("lib-search").value = "";
  }
});
$("lib-search-clear").addEventListener("click", () => {
  libSetQuery("");
  $("lib-search").value = "";
  $("lib-search").focus();
});
$("quick-clear").addEventListener("click", () => {
  const n = quickClear();
  toast(n ? `已取消 ${n} 条星标（命令库内容保留）` : "命令栏当前为空");
});
// 运行命令：回车即发，Esc 关这一层（外层 Esc 链在下面统一处理）
$("cmdrun-close").addEventListener("click", closeRun);
$("cmdrun").addEventListener("click", (e) => { if (e.target === $("cmdrun")) closeRun(); });
$("cmdrun-send").addEventListener("click", () => { sendRun(); });
$("cmdrun").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && e.target && e.target.tagName === "INPUT") { e.preventDefault(); sendRun(); }
});

// 触发规则：类型 / 动作 / 颜色三组分段控件，只有「发送」才露出回发内容
function paintRuleForm() {
  const kind = [...$("rule-kind").children].find((b) => b.classList.contains("on"))?.dataset.v || "text";
  const action = [...$("rule-action").children].find((b) => b.classList.contains("on"))?.dataset.v || "color";
  $("rule-send-wrap").hidden = action !== "send";
  $("rule-color").hidden = action !== "color";
  $("rule-match").placeholder = kind === "regex" ? "正则，例如 ^ERROR|WARN" : "文本，例如 ERROR";
}
for (const b of $("rule-kind").children) b.addEventListener("click", () => {
  for (const x of $("rule-kind").children) x.classList.toggle("on", x === b);
  paintRuleForm();
});
for (const b of $("rule-action").children) b.addEventListener("click", () => {
  for (const x of $("rule-action").children) x.classList.toggle("on", x === b);
  paintRuleForm();
  if (b.dataset.v === "send") setTimeout(() => $("rule-send").focus(), 0);
});
for (const b of $("rule-color").children) b.addEventListener("click", () => {
  for (const x of $("rule-color").children) x.classList.toggle("on", x === b);
});
$("rules-close").addEventListener("click", closeRules);
$("rules").addEventListener("click", (e) => { if (e.target === $("rules")) closeRules(); });
$("rule-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const on = (id) => [...$(id).children].find((b) => b.classList.contains("on"))?.dataset.v;
  const res = ruleAdd({
    match: $("rule-match").value,
    kind: on("rule-kind"),
    action: on("rule-action"),
    color: on("rule-color"),
    send: $("rule-send").value,
  });
  if (!res.ok) { toast(res.why); $("rule-match").focus(); return; }
  $("rule-match").value = "";
  $("rule-send").value = "";
  $("rule-match").focus();
});
$("rules-clear").addEventListener("click", () => {
  ruleClear();
  toast("触发规则已清空（只动本机）");
});

// 测试口：e2e 直接指挥三样新能力，不靠点坐标
window.__portioAlpha10 = {
  ui: () => readUi(),
  cmdbar: {
    read: readQuick, add: quickAdd, remove: quickRemove, clear: quickClear, send: sendQuick,
    toggle: toggleCmdbar, chips: () => (cur?.cmdbarEl ? cur.cmdbarEl.querySelectorAll(".chip").length : 0),
    // 1.2.7-Alpha5 命令库：分组 / 命令 / 星标 / 运行（e2e 直接指挥，不点坐标）
    lib: readLib,
    addCmd: libAdd, del: libDelete, star: libStar,
    groupAdd: libGroupAdd, groupDel: libGroupDel,
    group: () => libGroupSel,
    setGroup: (id) => { libGroupSel = String(id || ""); renderLib(); return libGroupSel; },
    // 1.2.7-Alpha7 站点标签 + 占位符默认值 / 上次值（e2e 直接指挥，不点坐标）
    groupSite: libGroupSite,
    sites: () => readLib().groups.map((g) => ({
      id: g.id, name: g.name, site: g.site,
      here: g.site ? siteIsHere(g.site) : null,
    })),
    here: () => curSiteNames(),
    specs: (cmd) => cmdParamSpecs(cmd),
    vals: () => JSON.parse(JSON.stringify(valBySite)), lastVal, saveVals,
    prefill: () => [...$("cmdrun-params").querySelectorAll("input")].map((i) => ({
      name: i.dataset.param, value: i.value, ph: i.placeholder,
    })),
    params: (cmd) => cmdParams(cmd), fill: (cmd, v) => cmdFill(cmd, v),
    open: openQuick, close: closeQuick,
    run: (cmd, label) => openRun(cmd, label),
    runParams: () => [...$("cmdrun-params").querySelectorAll("input")].map((i) => i.dataset.param),
    runTargets: () => [...$("cmdrun-targets").querySelectorAll(".run-target")].map((li) => ({
      id: li.dataset.id, label: li.querySelector(".p-name").textContent, on: li.querySelector("input").checked,
    })),
    pick: (ids) => {
      const want = new Set(ids);
      for (const li of $("cmdrun-targets").querySelectorAll(".run-target")) {
        li.querySelector("input").checked = want.has(li.dataset.id);
      }
      return want.size;
    },
    setParam: (name, value) => {
      const i = $("cmdrun-params").querySelector(`input[data-param="${name}"]`);
      if (!i) return false;
      i.value = String(value);
      return true;
    },
    sendRun, closeRun,
    runState: () => ({ open: !$("cmdrun").hidden, text: $("cmdrun-text").textContent }),
    // 1.2.7-Alpha8「只看本站」：开关状态 + 当前实际列出来的组 + 被收起的数量（e2e 不点坐标）
    hereOnly: () => libHereOnly, setHereOnly: libSetHereOnly,
    shownGroups: () => libVisibleGroups(readLib()).map((g) => ({
      id: g.id, name: g.name, site: g.site, here: g.site ? siteIsHere(g.site) : null,
    })),
    hiddenGroups: () => readLib().groups.filter((g) => g.site && !siteIsHere(g.site)).length,
    hiddenNote: () => ($("lib-hidden") ? $("lib-hidden").textContent : ""),
    // 1.2.8-Alpha9 全库搜索：查询 / 命中行（名字 + 分组 · 站点徽标）/ 清掉查询
    search: (q) => { if ($("lib-search")) $("lib-search").value = String(q == null ? "" : q); return libSetQuery(q); },
    query: () => libQuery,
    // 1.2.10-Alpha8：解析结果直接给 e2e 看（多站点 / 分组 / 文字三段分得清就不会错配）
    parse: (q) => libQueryParse(q),
    hits: () => [...$("lib-list").querySelectorAll(".lib-cmd")].map((li) => ({
      id: li.dataset.id,
      name: li.querySelector(".p-name") && !li.querySelector(".p-name").hidden ? li.querySelector(".p-name").textContent : "",
      cmd: li.querySelector(".lib-cmd-text") ? li.querySelector(".lib-cmd-text").textContent : "",
      where: li.querySelector(".lib-where") ? li.querySelector(".lib-where").textContent : "",
    })),
    title: () => ($("lib-title") ? $("lib-title").textContent : ""),
    n: () => ($("lib-n") ? $("lib-n").textContent : ""),
  },
  // 1.2.7-Alpha8 掩码按站点：站点 key / 生效值 / 各站桶 / 面板上那两行说明（e2e 不点坐标）
  // 放在顶层而不是 cmdbar 里：掩码不是命令栏的一部分，e2e 也是按 `__portioAlpha10.mask` 读的
  mask: {
    key: () => mkSiteKey(),
    eff: () => ({ local: msk.local, remote: msk.remote }),
    buckets: () => JSON.parse(JSON.stringify(mkBySite)),
    reload: () => { mkRead(); mkReload(); return { key: mkSiteKey(), eff: { local: msk.local, remote: msk.remote } }; },
    sum: () => $("mask-sum").textContent,
    scope: () => $("mask-scope").textContent,
    saved: () => localStorage.getItem(MK_PREF),
  },
  // 1.2.8-Alpha9「填过的值」按站点：站点键 / 当前生效与来源 / 各站桶 / 重读 / 存储原样（e2e 不点坐标）
  vals: {
    key: () => valSiteKey(),
    pick: (name) => valPick(name),
    buckets: () => JSON.parse(JSON.stringify(valBySite)),
    reload: () => { valRead(); return { key: valSiteKey(), buckets: JSON.parse(JSON.stringify(valBySite)) }; },
    saved: () => localStorage.getItem(LIB_VALS_KEY),
    write: (name, value) => { const v = {}; v[name] = value; return saveVals(v); },
    // 1.2.10-Alpha11：多台下发时每台各记一份（e2e 直接喂站点键，不必真发一遍）
    writeFor: (values, sites) => saveVals(values, sites),
  },
  // 1.2.10-Alpha2「同一台机器的另一种写法」：指纹清单 / 某会话的对照键 / 重扫 / 一键并过去
  twin: {
    hosts: () => hostRecords(true),
    of: (sid) => { const s = [...S.values()].find((x) => x.id === sid); return (s && s.twin) || null; },
    scan: async (sid) => {
      const s = [...S.values()].find((x) => x.id === sid);
      if (!s) return null;
      s.twin = await siteTwin(s);
      twinPaint();
      return s.twin;
    },
    adopt: (sid) => { const s = [...S.values()].find((x) => x.id === sid); return twinAdopt(s); },
    rescan: () => twinRescan(),
    // 1.2.10-Alpha7 忽略项：成对记录 / 查 / 全部恢复 / 设置页那排字
    offList: () => twinOffList(),
    offHas: (a, b) => twinOffHas(a, b),
    offAdd: (a, b) => twinOffAdd(a, b),
    offClear: () => { twinOffClear(); return twinOffList(); },
    // 1.2.10-Alpha9：单对撤销 / 上限与当前条数（e2e 直接读设置页那行字）
    offRemove: (a, b) => twinOffRemove(a, b),
    offMax: () => TWIN_OFF_MAX,
    offCount: () => ($("twin-off-count") ? $("twin-off-count").textContent : ""),
    offFull: () => !!($("twin-off-count") && $("twin-off-count").classList.contains("full")),
    ignore: (sid) => { const s = [...S.values()].find((x) => x.id === sid); return twinIgnore(s); },
    // 1.2.10-Alpha10：满了先挑谁退场（e2e 用假会话喂两个键，不必真连一台）
    offPickOpen: (me, key) => twinOffPickOpen({ t: { host: me }, twin: { key } }),
    offPickCancel: () => { twinOffPickClose(); return true; },
    offPickChoose: (a, b) => twinOffPickChoose(a, b),
    offPickShown: () => {
      const wrap = $("twinpick");
      return {
        open: !!(wrap && !wrap.hidden),
        why: $("twinpick-why") ? $("twinpick-why").textContent : "",
        rows: $("twinpick-list")
          ? [...$("twinpick-list").children].map((b) => ({
            k: b.querySelector(".twin-off-k") ? b.querySelector(".twin-off-k").textContent : "",
            old: !!b.querySelector(".twin-off-old"),
          }))
          : [],
      };
    },
    offOld: () => {
      const chips = [...$("twin-off-list").querySelectorAll(".twin-off-chip")];
      return chips.length && chips[0].querySelector(".twin-off-old")
        ? chips[0].querySelector(".twin-off-old").textContent
        : "";
    },
    offShown: () => ({
      chips: [...$("twin-off-list").querySelectorAll(".twin-off-k")].map((e) => e.textContent),
      dels: document.querySelectorAll("#twin-off-list .twin-off-del").length,
      empty: !!$("twin-off-list").querySelector(".twin-off-empty"),
      clear: $("twin-off-clear").disabled,
      count: $("twin-off-count") ? $("twin-off-count").textContent : "",
      full: !!($("twin-off-count") && $("twin-off-count").classList.contains("full")),
      saved: localStorage.getItem(TWIN_OFF_KEY) || "",
    }),
    offBtns: () => document.querySelectorAll("#cmdrun-targets .run-tag-off").length,
  },
  // 1.2.10-Alpha3 设置左栏：分组名 / 当前组 / 切组 / 现在露出来的组（e2e 不点坐标）
  setnav: {
    secs: () => SET_SECS.slice(),
    cur: () => setSec,
    pick: (n) => setSecGo(n),
    shown: () => [...document.querySelectorAll("#set-panes .set-pane")].filter((p) => !p.hidden).map((p) => p.dataset.sec),
    saved: () => localStorage.getItem(SET_SEC_PREF),
    // 1.4.0-Alpha3 站点两子页：页名 / 当前页 / 切页 / 露出来的那一段
    pages: () => SITE_PAGES.slice(),
    page: () => sitePage,
    pageGo: (p) => setSitePage(p),
    pageShown: () => [...document.querySelectorAll("#setpane-site .site-pane")].filter((p) => !p.hidden).map((p) => p.dataset.page),
    pageSaved: () => localStorage.getItem(SITE_PAGE_PREF),
  },
  // 1.2.10-Alpha4 关于：现取的后端信息 / 偏好快照 / 按快照灌回去（e2e 不点文件对话框）
  about: {
    info: () => aboutInfo,
    paint: () => aboutPaint(),
    snap: () => prefSnapshot(),
    apply: (obj) => prefApply(obj),
    keys: () => PREF_KEYS.slice(),
    note: () => $("pref-note").textContent,
    shown: () => ({
      ver: $("ab-ver").textContent,
      kind: $("ab-build").textContent,
      exe: $("ab-exe").title,
      data: $("ab-data").title,
      log: $("ab-log").title,
      last: $("ab-last").textContent,
    }),
    // 1.3.0-Alpha2：运行日志目录一键打开（走后端 diag_reveal，前端不拼命令行）
    revealLog: () => call("diag_reveal"),
    // 1.5.1-Alpha1（F13）：诊断包导出。给了 path 就绕过保存对话框（自动化用），
    // 界面上的文案仍走 aboutPackPaint，所以 e2e 断言的是真实那一段结论。
    packExport: async (path) => {
      const r = await call("diag_export", path ? { target: path } : {});
      aboutPackPaint(r);
      return r;
    },
    pack: () => ({
      path: aboutPackPath,
      note: $("ab-pack-note").textContent,
      open: !$("ab-pack-open").hidden,
    }),
    lastPaint: () => aboutLastPaint(),
  },
  // 1.4.0-Alpha7 第六刀：更新页「动作那排」有两种态（空态收起 / 有可做的事展开），
  // e2e 要能在不联网、不下载的前提下把两态都过一遍，所以这里给一个只改内存的造假态。
  upd: {
    paint: () => updPaint(),
    peek: () => ({ state: upd.state, latest: upd.latest, error: upd.error }),
    fakeNewer: (tag) => {
      upd.__before = { state: upd.state, latest: upd.latest, asset: upd.asset, error: upd.error, downloaded: upd.downloaded };
      upd.current = updCurrent();
      upd.channel = updChannel();
      upd.latest = tag || "v9.9.9";
      upd.asset = {
        name: "portio_x.exe", browser_download_url: "https://example.invalid/x",
        size: 1, digest: "sha256:" + "0".repeat(64),
      };
      upd.state = "newer";
      upd.downloaded = null;
      upd.error = "";
      updPaint();
      return upd.state;
    },
    restore: () => {
      if (upd.__before) { Object.assign(upd, upd.__before); delete upd.__before; updPaint(); }
      return upd.state;
    },
  },
  // 1.2.9-Alpha10 站点别名：表 / 增删 / 归一键 / 存储原样（e2e 不点坐标）
  alias: {
    list: () => aliasRows(),
    groups: () => aliasGroups(),
    add: aliasAdd,
    del: aliasDel,
    resolve: aliasResolve,
    saved: () => localStorage.getItem(ALIAS_PREF),
    reload: () => { aliasRead(); aliasPaint(); aliasTouch(); return aliasRows(); },
    // 1.2.10-Alpha10：顶层计数那行字 + 每个站点头后面的条数（e2e 直接读界面）
    count: () => ($("alias-count") ? $("alias-count").textContent : ""),
    countFull: () => !!($("alias-count") && $("alias-count").classList.contains("full")),
    nums: () => [...$("alias-list").querySelectorAll(".alias-group")].map((g) => ({
      site: g.dataset.site || "",
      n: g.querySelector(".alias-n") ? g.querySelector(".alias-n").textContent : "",
    })),
    // 1.2.11-Alpha1：满 40 挑退场——开面板 / 取消 / 挑一条 / 面板现状（e2e 不点坐标）
    pickOpen: (from, to) => aliasPickOpen(aliasTokens(from), aliasNorm(to)),
    pickCancel: () => { aliasPickClose(); return true; },
    pickChoose: (from) => aliasPickChoose(aliasNorm(from)),
    pickShown: () => {
      const wrap = $("aliaspick");
      return {
        open: !!(wrap && !wrap.hidden),
        why: $("aliaspick-why") ? $("aliaspick-why").textContent : "",
        rows: $("aliaspick-list")
          ? [...$("aliaspick-list").children].map((b) => ({
            k: b.querySelector(".twin-off-k") ? b.querySelector(".twin-off-k").textContent : "",
            old: !!b.querySelector(".twin-off-old"),
          }))
          : [],
      };
    },
    // 列表里最早那条有没有「最早」徽标（满 40 才标）
    oldest: () => {
      const chips = [...$("alias-list").querySelectorAll(".alias-chip")];
      const hit = chips.find((c) => c.querySelector(".twin-off-old"));
      return hit ? `${hit.dataset.from} → ${hit.dataset.to}` : "";
    },
    dist: () => ({ n: Object.keys(aliasMap).length, first: Object.keys(aliasMap)[0] || "" }),
  },
  compose: {
    open: () => toggleCompose(true), close: () => toggleCompose(false),
    text: () => (cur?.composeTa ? cur.composeTa.value : ""),
    setText: (v) => { if (!cur) return false; cur.composeTa.value = String(v); draftSet(siteOf(cur), cur.composeTa.value); paintCompose(cur); return true; },
    send: composeSend, record: toggleRecord, rec: () => !!(cur && cur.rec),
  },
  rules: {
    read: readRules, add: ruleAdd, remove: ruleRemove, clear: ruleClear, toggle: ruleToggle,
    feed: (text) => {
      const s = cur;
      if (!s) return 0;
      s.term.write(String(text));
      return triggerChunk(s, String(text));
    },
    hit: (line) => readRules().filter((r) => r.on !== false && ruleHit(r, line)).map((r) => r.id),
  },
  decos: () => document.querySelectorAll(".xterm-decoration").length,
  // 1.2.7-Alpha6 比较行一键：方向判定 / 确认框 / 开传 / 行上按钮现状（e2e 直接指挥，不点坐标）
  cmp: {
    open: openCompare, close: closeCompare, run: runCompare,
    dir: cmpActDir, ask: cmpAsk, act: cmpTransfer,
    tx: () => [...cmp.tx],
    rows: () => [...$("cmp-list").children].map((li) => ({
      name: li.title,
      status: li.className.replace("cmp-row st-", ""),
      act: li.querySelector(".cmp-act") ? li.querySelector(".cmp-act").textContent : "",
      off: li.querySelector(".cmp-act") ? li.querySelector(".cmp-act").disabled : null,
    })),
  },
};
paintRuleForm();

/* 窗口三钮：Rust 侧 window_control / window_state 会回一个状态串，
   这里把它落到 :root[data-win] 上，Windows 支据此在"最大化"和"还原"两个 SVG 之间换字形。 */
function paintWinState(st) {
  if (st) document.documentElement.dataset.win = st;
}
const winAct = (action) =>
  call("window_control", { action }).then(paintWinState).catch(() => {});
$("btn-min").addEventListener("click", () => winAct("minimize"));
$("btn-max").addEventListener("click", () => winAct("maximize"));
$("btn-close").addEventListener("click", () => winAct("close"));
call("window_state").then(paintWinState).catch(() => {});
/* 双击拖拽区由 Tauri 自己最大化，状态也得跟上，所以窗口尺寸一变就重问一次。 */
let winStateTimer = 0;
window.addEventListener("resize", () => {
  clearTimeout(winStateTimer);
  winStateTimer = setTimeout(() => call("window_state").then(paintWinState).catch(() => {}), 120);
});

window.addEventListener("keydown", (e) => {
  const k = e.key.toLowerCase();
  const mod = e.ctrlKey || e.metaKey;
  if (mod && !e.shiftKey && k === "n") {
    e.preventDefault();
    openConn(null);
  }
  // Ctrl+P：会话面板（终端里换机器，不退回门厅）
  if (mod && !e.shiftKey && k === "p") {
    e.preventDefault();
    if ($("palette").hidden) openSessions(); else closeSessions();
  }
  // Ctrl+J：传输队列（跟 Ctrl+K 文件栏、Ctrl+P 会话面板同一组）
  if (mod && !e.shiftKey && k === "j" && cur) {
    e.preventDefault();
    if ($("queue").hidden) openQueue(); else closeQueue();
  }
  // Ctrl+\：分屏 / 退出分屏（Windows 下 \ 在键盘右上，和终端里不冲突）
  if (mod && !e.shiftKey && e.key === "\\") {
    e.preventDefault();
    toggleSplit();
  }
  // Ctrl+Shift+B：当前这台加入 / 退出同步键入（与 Ctrl+B 侧栏、Ctrl+Shift+F 筛名同层）
  if (mod && e.shiftKey && k === "b" && cur) {
    e.preventDefault();
    syncToggle(cur);
  }
  if (mod && k === ",") {
    e.preventDefault();
    openSettings();
  }
  if (mod && !e.shiftKey && k === "f" && cur) {
    e.preventDefault();
    openFind();
  }
  // Ctrl+Shift+F：文件抽屉里的文件名筛选（与终端 Ctrl+F 分开，两个查找不抢同一个键）
  if (mod && e.shiftKey && k === "f" && cur && !$("drawer").hidden) {
    e.preventDefault();
    if (dlgHidden("file-find")) findOpen(); else $("ff-q").focus();
  }
  // Ctrl+R / Ctrl+H：命令历史。输入框里不抢，避免过滤时按不出来
  if (mod && !e.shiftKey && (k === "r" || k === "h") && cur && !e.target.closest("input, textarea, [contenteditable=true]")) {
    e.preventDefault();
    if ($("history").hidden) openHistory(); else closeHistory();
  }
  if (e.ctrlKey && !e.shiftKey && k === "k") {
    e.preventDefault();
    if ($("drawer").hidden) openFiles(); else closeFiles();
  }
  // Ctrl+Shift+K / Ctrl+Shift+E：命令栏与撰写窗格（Ctrl+Shift+R 给触发规则）
  if (mod && e.shiftKey && k === "k" && cur) {
    e.preventDefault();
    toggleCmdbar();
  }
  if (mod && e.shiftKey && k === "e" && cur) {
    e.preventDefault();
    toggleCompose();
  }
  if (mod && e.shiftKey && k === "r" && cur) {
    e.preventDefault();
    if ($("rules").hidden) openRules(); else closeRules();
  }
  if (mod && !e.shiftKey && k === "l" && cur) {
    e.preventDefault();
    if ($("drawer").hidden) openFiles();
    editPath();
  }
  // Ctrl+Shift+D：文件抽屉 单栏 ⇄ 双栏（抽屉开着才管，跟设置里那颗段器同一个动作）
  if (mod && e.shiftKey && k === "d" && !$("drawer").hidden) {
    e.preventDefault();
    applyDual(!dual, true);
    toast(dual ? "已并排：本机在左、远端在右" : "已回到单栏");
  }
  if (mod && !e.shiftKey && k === "v" && cur && !$("drawer").hidden) {
    const t = e.target;
    if (!(t && /^(INPUT|TEXTAREA)$/.test(t.tagName))) { e.preventDefault(); pastePath(); }
  }
  if (mod && !e.shiftKey && k === "a" && cur && !$("drawer").hidden) {
    const t = e.target;
    if (!(t && /^(INPUT|TEXTAREA)$/.test(t.tagName))) {
      e.preventDefault();
      const set = selSet(dual ? focusPane : fmode);
      set.clear();
      rowsNow(dual ? focusPane : fmode).forEach((f, i) => { if (!f.is_dir) set.add(i); });
      paintSel();
    }
  }
  // 文件抽屉里的键盘动作：F2 改名、Del 删除、F5 刷新、Ctrl+Shift+N 新建文件夹
  if (!$("drawer").hidden && cur) {
    const t = e.target;
    const typing = t && /^(INPUT|TEXTAREA)$/.test(t.tagName);
    if (!typing && mod && e.shiftKey && k === "n") {
      e.preventDefault();
      doMkdir();
    } else if (!typing && !mod && e.key === "F2") {
      const it = picked(dual ? focusPane : fmode);
      if (it.length === 1) { e.preventDefault(); doRename(it[0]); }
    } else if (!typing && !mod && e.key === "Delete") {
      const it = picked(dual ? focusPane : fmode);
      if (it.length) { e.preventDefault(); doDelete(it); }
    } else if (!typing && !mod && e.key === "F5") {
      e.preventDefault();
      refreshFiles();
    } else if (!typing && !mod && (e.key === "ContextMenu" || (e.shiftKey && e.key === "F10"))) {
      const k = dual ? focusPane : fmode;
      const it = picked(k);
      const first = [...selSet(k)][0];
      const li = Number.isInteger(first) ? listEl(k).querySelector(`li[data-idx="${first}"]`) : null;
      if (li) {
        e.preventDefault();
        const r = li.getBoundingClientRect();
        ctxOpen(r.left + 24, r.bottom, it[0] || null, k);
      }
    }
  }
  if (e.key === "Escape") {
    if (!$("cmdrun").hidden) closeRun();
    else if (!$("rules").hidden) closeRules();
    else if (!$("quick").hidden) closeQuick();
    else if (!$("perm").hidden) closePerm();
    else if (!$("syncbox").hidden) closeSync();
    else if (!$("queue").hidden) closeQueue();
    else if (!$("q-capmenu").hidden) qCapClose();
    else if (!$("tabmenu").hidden) tabMenuClose();
    else if (!$("ctxmenu").hidden) ctxClose();
    else if (!$("edit").hidden) closeEditor(false);
    else if (!$("confirm").hidden) closeConfirm();
    else if (!$("namebox").hidden) closeName();
    else if (!$("find").hidden) closeFind();
    else if (!$("history").hidden) closeHistory();
    else if (!$("favs").hidden) closeFavs();
    else if (!$("palette").hidden) closeSessions();
    else if (!$("dmenu").hidden) closeDrawerMenu();
    else if (!$("menu").hidden) closeMenu();
    else if (!$("conn").hidden) closeConn();
    else if (!$("settings").hidden) $("settings").hidden = true;
    else if (!$("hosts").hidden) $("hosts").hidden = true;
    else if (!$("ask").hidden) unask();
    else if (!$("drawer").hidden) closeFiles();
    else if (!$("alert").hidden) hideAlert();
  }
});

window.addEventListener("beforeunload", () => {
  for (const s of S.values()) if (s.id && !s.demo) call("ssh_disconnect", { id: s.id }).catch(() => {});
});

/* ---------- 演示态（无后端，供截图） ---------- */

function demoRows(p) {
  if (!p || p === "/") {
    return [
      { name: "etc", path: "/etc", is_dir: true, size: 0 },
      { name: "home", path: "/home", is_dir: true, size: 0 },
      { name: "srv", path: "/srv", is_dir: true, size: 0 },
      { name: "var", path: "/var", is_dir: true, size: 0 },
      { name: "docker-compose.yml", path: "/docker-compose.yml", is_dir: false, size: 1240 },
      { name: "app.log", path: "/app.log", is_dir: false, size: 884736 },
    ];
  }
  return [
    { name: "current", path: p + "/current", is_dir: true, size: 0 },
    { name: "releases", path: p + "/releases", is_dir: true, size: 0 },
    { name: "shared", path: p + "/shared", is_dir: true, size: 0 },
    { name: ".env", path: p + "/.env", is_dir: false, size: 512 },
    { name: "deploy.sh", path: p + "/deploy.sh", is_dir: false, size: 3072 },
    { name: "sidekiq.log", path: p + "/sidekiq.log", is_dir: false, size: 5242880 },
  ];
}

function demoText(f) {
  if (/\.env$/.test(f.name)) {
    return "APP_ENV=production\nDATABASE_URL=postgres://app@db.internal:5432/app\nREDIS_URL=redis://127.0.0.1:6379/0\nSIDEKIQ_CONCURRENCY=8\n";
  }
  return `#!/usr/bin/env bash\nset -euo pipefail\n\n# ${f.name}\ncd /srv/app/current\nbundle exec rake db:migrate\nsystemctl restart app.target\n`;
}

function demoLocal(dir) {
  return [
    { name: "备份", path: dir + "\\备份", is_dir: true, size: 0 },
    { name: "截图", path: dir + "\\截图", is_dir: true, size: 0 },
    { name: "app.log", path: dir + "\\app.log", is_dir: false, size: 884736 },
    { name: "deploy.sh", path: dir + "\\deploy.sh", is_dir: false, size: 3072 },
  ];
}

const sample = [
  "Last login: Fri Dec  5 09:12:44 2026 from 10.0.8.1",
  "root@prod-gz-a:~# uptime",
  " 09:24:01 up 42 days,  3:11,  2 users,  load average: 0.18, 0.24, 0.31",
  "root@prod-gz-a:~# docker ps --format 'table {{.Names}}\t{{.Status}}'",
  "NAMES             STATUS",
  "api               Up 12 days (healthy)",
  "worker            Up 12 days",
  "redis             Up 42 days",
  "root@prod-gz-a:~# ",
];

if (demo) {
  const a = { host: "10.0.8.12", port: 2222, user: "root", name: "生产 · 广州 A" };
  const s1 = newSession("demo-1", a, true);
  setTimeout(() => s1.term.write(sample.map((l) => l + "\r\n").join("")), 80);
  if (demo === "tabs" || demo === "split") {
    const b = { host: "web-01.example.com", port: 2222, user: "deploy", name: "Web 01" };
    const s2 = newSession("demo-2", b, true);
    setTimeout(() => s2.term.write("deploy@web-01:~$ systemctl status nginx --no-pager\r\n● nginx.service - A high performance web server\r\n     Active: active (running)\r\ndeploy@web-01:~$ "), 120);
    if (demo === "split") setTimeout(() => { toggleSplit(); }, 420);
  }
  if (demo === "files") setTimeout(async () => {
    await openFiles(); await ls("/srv/app");
    setProg(s1, 62);
    note("sidekiq.log → ~\\Downloads\\Portio\\10.0.8.12");
  }, 220);
  if (demo === "local") setTimeout(async () => {
    await openFiles(); cur.cwd = "/srv/app"; cur.home = "/root";
    setMode("local");
  }, 220);
  if (demo === "drop") setTimeout(async () => {
    await openFiles(); await ls("/srv/app");
    dropStage();
  }, 220);
  if (demo === "path") setTimeout(async () => {
    await openFiles(); await ls("/srv/app");
    editPath();
  }, 220);
  if (demo === "multi") setTimeout(async () => {
    await openFiles(); await ls("/srv/app");
    cur.sel.add(3); cur.sel.add(4); cur.sel.add(5); paintSel();
  }, 220);
  if (demo === "ask") setTimeout(() => ask({ ...a, keyfile: "" }), 160);
  if (demo === "ctx") setTimeout(async () => {
    await openFiles(); await ls("/srv/app");
    const f = (cur.rows || []).find((r) => r.name === ".env") || (cur.rows || [])[0];
    const idx = (cur.rows || []).indexOf(f);
    if (!f) return;
    clickRow(idx, { shiftKey: false, ctrlKey: false });
    const li = $("files").querySelector(`li[data-idx="${idx}"]`);
    const r = li ? li.getBoundingClientRect() : { left: 900, bottom: 260 };
    ctxOpen(r.left + 40, r.bottom + 2, f);
  }, 260);
  if (demo === "edit") setTimeout(async () => {
    await openFiles(); await ls("/srv/app");
    const f = (cur.rows || []).find((r) => r.name === ".env") || (cur.rows || []).find((r) => !r.is_dir);
    if (f) editRemote(f);
  }, 260);
}

applySettings(readSettings());
// 跟随系统：系统在亮/暗之间切换时，CSS 由媒体查询自己翻；JS 侧算出来的那部分（终端配色、
// holder 底色）与后端记的解析结果得自己补一次，不然界面翻了、终端还是旧底。
// 只在「界面真的交给媒体查询」时才补：显式选了亮/暗（以及门禁里临时摆的 data-theme）不吃这条，
// 否则我们自己 set_theme 引起的那次 change 会把别人摆好的主题又抹回设置里的那一档。
try {
  const scheme = window.matchMedia("(prefers-color-scheme: dark)");
  const onScheme = () => {
    if (document.documentElement.dataset.theme) return;
    if (themeMode() !== "auto") return;
    applySettings(readSettings());
  };
  if (scheme.addEventListener) scheme.addEventListener("change", onScheme);
  else if (scheme.addListener) scheme.addListener(onScheme);
} catch (_) {}
// 开机先把上次没传完的队列读回来（一律待续，连回那台才动）
qRestoreBoot();
loadRecent();
$("go").focus();
renderBar();
updWire();
// 新开的窗口：先问后端「我要连哪一台」。有就连上去；没有（比如用户直接起的新窗）
// 就停在门厅，什么都不做。指令取完即删，重复问只会拿到空。
//
// 口令不能指望本窗内存里的 `creds`——那是上一扇窗的 Map，新窗是空的一份。
// 顺序：后端存着口令就直接连；没存（私钥 / agent / 从没勾过记住）就把门厅表单按这一台填好，
// 由用户补齐再连。少了这一步，新窗会拿「交互认证」去撞只认口令的机器，直接报认证失败。
if (IS_SUB_WIN) {
  call("window_take_intent")
    .then(async (cfg) => {
      if (!cfg || !cfg.host) return;
      let pw = "";
      try { pw = (await call("cred_get", { key: ckey(cfg) })) || ""; } catch (_) {}
      if (pw) { connect(cfg, pw); return; }
      ask({ ...cfg, keyfile: "" });
    })
    .catch(() => {});
}
call("window_ready").catch(() => {});
// 启动后按「检查周期」静默查一次：有新版就一条提醒，不拦启动；查不到就只在设置里留原因。
setTimeout(() => { if (core && updShouldAuto()) updCheck({ manual: false }); }, 1500);

// 端到端测试口：命令历史 / 书签 / .xcs 的纯函数与状态直接从门禁断言，不另造一套逻辑。
window.__portioAlpha9 = {
  readHistory, writeHistory, pushHistory, readBookmarks, writeBookmarks,
  normRemotePath, bookmarkSite, addRecentRemote, toggleFavCurrent, removeFav, clearRecent,
  parseXcs, schemeXcs, readTermScheme, termPalette, schemePalette,
  openHistory, closeHistory, openFavs, closeFavs, renderHistory, renderFavs,
};
// 主题档位自检口：档位 / 解析结果 / 系统偏好三件一起看，门禁据此判「跟随系统」有没有跟对。
window.__portioTheme = { mode: () => themeMode(), resolved: () => themeResolved(themeMode()),
  sysDark: () => window.matchMedia("(prefers-color-scheme: dark)").matches };

// #clip-test：复制粘贴按键映射自检，结果写进 <title>，供无头门禁读取。
// 只测纯函数 clipboardAction，不依赖真实键盘 / 系统剪贴板。
if (location.hash.includes("clip-test")) {
  const cases = [
    [{ ctrl: true, shift: true, key: "C" }, false, "copy"], // Ctrl+Shift+C
    [{ ctrl: true, shift: false, key: "Insert" }, false, "copy"], // Ctrl+Insert
    [{ ctrl: true, shift: false, key: "c" }, true, "copy"], // Ctrl+C 有选中 → 复制
    [{ ctrl: true, shift: false, key: "c" }, false, null], // Ctrl+C 无选中 → 照发 ^C
    [{ ctrl: true, shift: false, key: "v" }, false, "paste"], // Ctrl+V
    [{ ctrl: true, shift: true, key: "V" }, false, "paste"], // Ctrl+Shift+V
    [{ ctrl: false, shift: true, key: "Insert" }, false, "paste"], // Shift+Insert
    [{ ctrl: true, shift: true, key: "d" }, false, null], // 不抢分屏键
    [{ ctrl: true, shift: false, key: "w" }, false, null], // 不抢关标签键
    [{ ctrl: true, alt: true, shift: false, key: "f" }, false, null], // Ctrl+Alt+F 留给应用
  ];
  const bad = cases.filter(([m, sel, want]) => clipboardAction(m, sel) !== want);
  document.title = bad.length
    ? `CLIP-SELFTEST-FAIL ${bad.length}/${cases.length}`
    : `CLIP-SELFTEST-OK ${cases.length}`;
}


