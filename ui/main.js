// Portio · Ant 皮肤的前端行为
// 一段会话 = 一个终端 + 一个文件域，全部挂在 sessions 映射里，按会话 id 路由，互不串。
// 常驻只有顶上一行 32px；文件是右侧浮层，错误是行内条，凭据才弹窗。

const core = window.__TAURI__?.core ?? null;
const bus = window.__TAURI__?.event ?? null;
const $ = (id) => document.getElementById(id);
const call = (cmd, args) => (core ? core.invoke(cmd, args) : Promise.reject(new Error("no backend")));
const demo = new URLSearchParams(location.search).get("demo");

const S = new Map();   // id → 会话
let cur = null;
const store = new Map();   // user@host:port → 记录

const key = (r) => `${r.user}@${r.host}:${r.port || 22}`;
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const initials = (s) => String(s || "?").trim().slice(0, 1).toUpperCase();

/* ---------- 会话清单 ---------- */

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
      toast(`会话清单读不懂，已另存为 ${name}，这次从空清单开始`);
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
  if (!recs.length) { ul.innerHTML = `<li class="empty">还没有连过任何机器</li>`; return; }
  for (const r of recs.slice(0, 8)) {
    const li = document.createElement("li");
    const addr = `${r.user}@${r.host}${r.port && r.port !== 22 ? ":" + r.port : ""}`;
    li.innerHTML = `<span class="avatar">${initials(r.name || r.user)}</span>
      <span class="r-main"><span class="r-name">${esc(r.name || addr)}</span><span class="r-addr">${esc(addr)}</span></span>
      <span class="r-when">${ago(r.last_used)}</span>`;
    li.addEventListener("click", () => ask(r));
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
  const theme = () => {
    const css = getComputedStyle(document.documentElement);
    return {
      fontFamily: css.getPropertyValue("--mono").trim() || "Consolas, monospace",
      fontSize: 13, lineHeight: 1.2, cursorBlink: true,
      theme: {
        background: css.getPropertyValue("--term-bg").trim(),
        foreground: css.getPropertyValue("--term-fg").trim(),
        cursor: css.getPropertyValue("--primary").trim(),
        selectionBackground: "rgba(22,119,255,.35)",
      },
    };
  };
  const view = document.createElement("div");
  view.className = "view active";
  const holder = document.createElement("div");
  holder.className = "term-holder";
  view.append(holder);
  $("views").append(view);

  const term = new Terminal(theme());
  const fit = new FitAddon.FitAddon();
  term.loadAddon(fit);
  term.open(holder);
  s.view = view; s.term = term; s.fit = fit;

  term.onData((d) => { if (s.id && !s.demo) call("ssh_input", { id: s.id, data: d }).catch(() => {}); });
  new ResizeObserver(() => {
    if (!s.fit || !s.view.classList.contains("active")) return;
    try { s.fit.fit(); } catch (_) {}
    if (s.id && !s.demo) call("ssh_resize", { id: s.id, cols: s.term.cols, rows: s.term.rows }).catch(() => {});
  }).observe(view);
}

function newSession(id, t, demoMode) {
  const s = { id, t, demo: !!demoMode, home: "", cwd: "", rows: [], sel: new Set(), anchor: -1, xfer: null };
  S.set(id, s);
  ensureTerm(s);
  setActive(s);
  return s;
}

function setActive(s) {
  cur = s;
  for (const v of S.values()) v.view.classList.toggle("active", v === s);
  renderBar();
  // 文件域跟随会话：换会话即换目录，不把上一台的列表留在面板上
  if (!$("drawer").hidden && $("drawer").dataset.sid !== String(s.id)) {
    if (s.cwd || s.home) openFiles(); else closeFiles();
  }
  requestAnimationFrame(() => { try { s.fit.fit(); } catch (_) {} s.term.focus(); });
}

// 进度是 64 KB 一步刷的，几 MB/s 下每秒要刷上百次。骨架没变就只改文本，
// 整条 tab 重建会让按下和松开落在不同的节点上，取消钮点不动。
let barSig = "";
function renderBar() {
  const tabs = $("tabs");
  const sig = !S.size ? "empty" : [...S.values()].map((s) =>
    `${s.id}:${s.t.name || ""}:${s.t.host}:${s.t.user}:${s.state || ""}:${s.xfer != null && !s.demo ? 1 : 0}:${s === cur ? 1 : 0}`
  ).join("|");
  if (sig !== barSig) {
    barSig = sig;
    tabs.textContent = "";
    if (!S.size) {
      const el = document.createElement("div");
      el.className = "tab";
      el.innerHTML = `<i class="dot"></i><span class="name">未连接</span>`;
      tabs.append(el);
    } else {
      for (const s of S.values()) {
        const el = document.createElement("div");
        const on = s === cur;
        el.className = "tab" + (on ? " active" : "");
        el.dataset.sid = String(s.id);
        el.innerHTML = `<i class="dot ${s.state === "closed" ? "off" : "on"}"></i>
        <span class="name">${esc(s.t.name || `${s.t.user}@${s.t.host}`)}</span>
        ${s.xfer != null ? `<span class="pct">${s.xfer}%</span>` : ""}
        ${s.xfer != null && !s.demo ? `<button class="xfer-x" title="取消这次传输">×</button>` : ""}`;
        el.addEventListener("click", () => setActive(s));
        const x = el.querySelector(".xfer-x");
        if (x) x.addEventListener("click", (ev) => { ev.stopPropagation(); cancelTransfer(s); });
        tabs.append(el);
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
}

function closeSession(s) {
  if (!s) return;
  if (s.id && !s.demo) call("ssh_disconnect", { id: s.id }).catch(() => {});
  hideAlert();
  try { s.term?.dispose(); } catch (_) {}
  s.view?.remove();
  S.delete(s.id);
  if ($("drawer").dataset.sid === String(s.id)) closeFiles();
  const next = S.values().next().value || null;
  if (next) setActive(next);
  else { cur = null; renderBar(); $("go").focus(); }
}

/* ---------- 连接 ---------- */

let pending = null;

// 口令/私钥只留在内存：断开后点「重连」不用再问一遍，关掉窗口就没了。
const creds = new Map();
function ckey(t) { return `${t.user || ""}@${t.host}:${t.port || 22}`; }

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

function submit() {
  const t = parse($("go").value);
  if (!t) { $("tip").textContent = "看不懂这一行，写成 ssh 用户名@主机 -p 端口"; $("tip").classList.add("bad"); return; }
  $("tip").classList.remove("bad");
  $("tip").textContent = `去 ${t.user || "?"}@${t.host}:${t.port}`;
  const known = [...store.values()].find((r) => r.host === t.host && (r.port || 22) === t.port && r.user === t.user);
  if (known && known.keyfile) connect(t, "", known.keyfile, false);
  else ask({ ...t, keyfile: known?.keyfile || "" });
}

async function connect(t, password, keyfile, keep) {
  if (!t.user) { showAlert("缺用户名：写成 用户名@主机"); return; }
  const btn = $("a-go");
  btn.disabled = true; btn.textContent = "连接中…";

  try {
    const id = await call("ssh_connect", {
      host: t.host, port: t.port, user: t.user,
      password: password || null, keyfile: keyfile || null, jump: null,
      cols: 120, rows: 32, onHandshake: new core.Channel(),
    });
    unask();
    hideAlert();
    creds.set(ckey(t), { password: password || "", keyfile: keyfile || "" });
    const s = newSession(id, t, false);
    s.cwd = "";
    try { s.home = await call("sftp_home", { id }); } catch (_) { s.home = ""; }
    if (keep) remember(t, keyfile);
  } catch (err) {
    showAlert(String(err));
  } finally {
    btn.disabled = false; btn.textContent = "连接";
  }
}

/* 断线重连：同一台重开一条连接，尽量保住"抽屉是否开着"和本机落点。
   内存里没有口令/私钥（比如上次用的是 ssh-agent 之外的方式），就退回收敛的凭据弹窗，不静默失败。 */
async function reconnect(s) {
  if (!s || s.demo) return;
  const t = s.t;
  const c = creds.get(ckey(t)) || { password: "", keyfile: t.keyfile || "" };
  if (!c.password && !c.keyfile) {
    hideAlert();
    ask({ ...t, keyfile: "" });
    return;
  }
  const wasOpen = !$("drawer").hidden;
  const land = s.localDir;
  if (s.id) { try { await call("ssh_disconnect", { id: s.id }); } catch (_) {} }
  try { s.term?.dispose(); } catch (_) {}
  s.view?.remove();
  S.delete(s.id);
  cur = null;
  hideAlert();
  await connect(t, c.password, c.keyfile, false);
  if (cur) {
    if (land) cur.localDir = land;
    if (wasOpen) openFiles();
  }
}

async function remember(t, keyfile) {
  let st = { version: 1, records: [] };
  const { text } = await readStore();
  if (text) { try { st = JSON.parse(text); } catch (_) {} }
  const recs = st.records || [];
  const hit = recs.find((r) => r.host === t.host && (r.port || 22) === t.port && r.user === t.user);
  const next = { host: t.host, port: t.port, user: t.user, keyfile: keyfile || null, name: hit?.name || "", last_used: Date.now() };
  if (hit) Object.assign(hit, next); else recs.push(next);
  st.records = recs; st.version = st.version || 1;
  try { await call("sessions_write", { json: JSON.stringify(st) }); } catch (_) {}
  loadRecent();
}

/* ---------- 文件（绑定当前会话） ---------- */

const ICO_UP = `<svg viewBox="0 0 16 16"><path d="M8 12.5V3.8M4.2 7.6L8 3.8l3.8 3.8"/></svg>`;
const ICO_DIR = `<svg viewBox="0 0 16 16"><path d="M2 4.2h4.4l1.3 1.6H14v6.4H2z"/></svg>`;
const ICO_FILE = `<svg viewBox="0 0 16 16"><path d="M4.2 2h4.8L12 4.9V14H4.2z"/><path d="M9 2v3h3"/></svg>`;

let fmode = "remote";   // 远端 / 本机，只影响抽屉内容，不影响会话
let localCwd = "";

async function openFiles() {
  if (!cur) return;
  $("foot-note").hidden = true;
  $("drawer").hidden = false;
  $("drawer").dataset.sid = String(cur.id);
  setMode("remote");
}
function closeFiles() { $("drawer").hidden = true; delete $("drawer").dataset.sid; cur?.term.focus(); }

function crumb(path, isLocal) {
  const box = $("crumb");
  box.textContent = "";
  const parts = String(path).split(/[\\/]/).filter(Boolean);
  const drive = isLocal && /^[A-Za-z]:$/.test(parts[0] || "");
  const root = document.createElement("a");
  root.textContent = isLocal ? (drive ? parts[0] + "\\" : "\\") : "/";
  root.addEventListener("click", () => (isLocal ? lsLocal(drive ? parts[0] + "\\" : "\\") : ls("/")));
  box.append(root);
  let acc = isLocal && drive ? parts[0] + "\\" : "";
  parts.forEach((p, i) => {
    if (drive && i === 0) return;
    acc = isLocal ? acc.replace(/\\+$/, "") + "\\" + p : acc + "/" + p;
    const sep = document.createElement("span");
    sep.textContent = " › ";
    const a = document.createElement("a");
    a.textContent = p;
    a.addEventListener("click", () => (isLocal ? lsLocal(acc) : ls(acc)));
    box.append(sep, a);
  });
}

async function ls(path) {
  const s = cur;
  if (!s) return;
  if (s.demo) s.rows = demoRows(path);
  else {
    try { s.rows = await call("sftp_list", { id: s.id, path }); }
    // 以前这里静默吞掉错误：会话断了就剩一个空列表，用户以为目录本来就是空的。
    // 现在把原因打出来，并保留上一次的列表，别让面板变成"看起来正常"的空壳。
    catch (err) {
      showAlert(String(err));
      if (fmode === "remote") { crumb(s.cwd || path, false); fill(s.rows || []); }
      return;
    }
  }
  s.cwd = path; s.sel.clear(); s.anchor = -1;
  if (fmode === "remote") { crumb(path, false); fill(s.rows); }
}

async function lsLocal(path) {
  let dir = path || localCwd, items = [];
  if (cur?.demo) {
    dir = dir || "C:\\Users\\你\\Downloads\\Portio\\10.0.8.12";
    items = demoLocal(dir);
  } else {
    try {
      const r = await call("local_list", { path });
      dir = r[0]; items = r[1];
    } catch (err) { showAlert(String(err)); }
  }
  localCwd = dir; localSel.clear(); localAnchor = -1;
  if (fmode === "local") { crumb(dir, true); fill(items); }
}

/* 一张列表，两处来源：远端走 sftp_list，本机走 local_list，行样式与选择规则完全一致 */
let localRows = [];
const localSel = new Set();
let localAnchor = -1;

function selSet() { return fmode === "remote" ? (cur?.sel || new Set()) : localSel; }
function rowsNow() { return fmode === "remote" ? (cur?.rows || []) : localRows; }
function anchorNow() { return fmode === "remote" ? (cur?.anchor ?? -1) : localAnchor; }
function setAnchor(i) { if (fmode === "remote") { if (cur) cur.anchor = i; } else localAnchor = i; }

/* 单击选一个；Ctrl 增删；Shift 从锚点连选。目录也能选：整棵上传/下载 */
function clickRow(idx, e) {
  const rows = rowsNow();
  const set = selSet();
  if (!rows[idx]) return;
  if (e.shiftKey && anchorNow() >= 0) {
    if (!e.ctrlKey) set.clear();
    const a = anchorNow(), [lo, hi] = a < idx ? [a, idx] : [idx, a];
    for (let i = lo; i <= hi; i++) if (rows[i]) set.add(i);
  } else if (e.ctrlKey || e.metaKey) {
    if (set.has(idx)) set.delete(idx); else set.add(idx);
    setAnchor(idx);
  } else {
    set.clear(); set.add(idx); setAnchor(idx);
  }
  paintSel();
}

function picked() {
  const rows = rowsNow();
  return [...selSet()].sort((a, b) => a - b).map((i) => rows[i]).filter(Boolean);
}

function paintSel() {
  const remote = fmode === "remote";
  const set = selSet();
  for (const li of $("files").children) {
    const i = Number(li.dataset.idx);
    li.classList.toggle("sel", Number.isInteger(i) && set.has(i));
  }
  const n = set.size;
  $("d-down").disabled = !(remote && n > 0);
  $("d-save").disabled = !(remote && n === 1);
  $("d-up").disabled = !(!remote && n > 0);
  $("d-down").textContent = remote && n > 1 ? `下载 ${n} 项` : "下载";
  $("d-up").textContent = !remote && n > 1 ? `上传 ${n} 项` : "上传";
}

function fill(rows) {
  const ul = $("files");
  ul.textContent = "";
  const remote = fmode === "remote";
  if (remote) cur.rows = rows; else localRows = rows;

  const up = document.createElement("li");
  up.innerHTML = `<span class="f-ico">${ICO_UP}</span><span class="f-name">..</span><span class="f-size"></span>`;
  up.addEventListener("click", () => (remote ? ls(parent(cur?.cwd || "/")) : lsLocal(parentDir(localCwd))));
  ul.append(up);

  rows.forEach((f, idx) => {
    const li = document.createElement("li");
    li.dataset.idx = idx;
    li.innerHTML = `<span class="f-ico ${f.is_dir ? "dir" : ""}">${f.is_dir ? ICO_DIR : ICO_FILE}</span>
      <span class="f-name">${esc(f.name)}</span><span class="f-size">${f.is_dir ? "" : size(f.size)}</span>`;
    li.addEventListener("click", (e) => clickRow(idx, e));
    li.addEventListener("dblclick", () => {
      if (f.is_dir) { remote ? ls(f.path) : lsLocal(f.path); return; }
      remote ? download(f) : upload(f);
    });
    armDragOut(li, f);
    ul.append(li);
  });
  paintSel();
}

function setMode(m) {
  fmode = m;
  for (const b of $("mode").children) b.classList.toggle("on", b.dataset.m === m);
  const remote = m === "remote";
  $("d-save").hidden = !remote;
  $("d-down").hidden = !remote;
  $("d-up").hidden = remote;
  $("foot-note").hidden = true;
  if (!cur) return;
  if (remote) ls(cur.cwd || cur.home || ".");
  // 本机栏优先落在"这台机器的下载落点"：刚下过东西，切过来就该看见那些文件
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

async function download(f, quiet) {
  const s = cur;
  if (!s || !f) return false;
  if (s.demo) { note(`（演示）${f.name} → ~\\Downloads\\Portio\\${s.t.host}`); return true; }
  try {
    if (!s.localDir) s.localDir = await localRoot(s.t);
    if (!s.localDir) { await downloadAs(f); return true; }
    // 目录：后端自己会接一层同名叶子（download_dir 把 basename(remote) 拼到 local 后面），
    // 所以这里只给父目录，给了"父/名字"就会变成 mkp/mkp。
    const local = f.is_dir ? s.localDir : joinLocal(s.localDir, f.name);
    const land = joinLocal(s.localDir, f.name);
    setProg(s, 0);
    await call(f.is_dir ? "sftp_download_dir" : "sftp_download", { id: s.id, remote: f.path, local });
    setProg(s, 100);
    setTimeout(() => setProg(s, null), 600);
    if (!quiet) note(`${f.name} → ${pretty(land)}`, s.localDir);
    return true;
  } catch (err) { failXfer(s, err); return false; }
}

async function downloadAs(f) {
  const s = cur;
  if (!s || !f) return;
  const dir = await call("local_pick_dir", { default: s.localDir || null });
  if (!dir) return;
  s.localDir = dir;
  await download(f);
}

/* 上传：本机栏选中的文件，直接送到当前远端目录，不经过另一个窗口 */
async function upload(f, quiet) {
  const s = cur;
  if (!s || !f) return false;
  const base = s.cwd || s.home || "/";
  const remote = joinRemote(base, f.name);
  if (s.demo) { note(`（演示）${f.name} → ${remote}`); return true; }
  try {
    setProg(s, 0);
    // 同下载：upload_dir 自己会在 remote 后面接一层同名叶子，给父目录即可
    await call(f.is_dir ? "sftp_upload_dir" : "sftp_upload",
      { id: s.id, local: f.path, remote: f.is_dir ? base : remote });
    setProg(s, 100);
    setTimeout(() => setProg(s, null), 600);
    if (!quiet) { note(`${f.name} → ${remote}`); lsLocal(localCwd); }
    return true;
  } catch (err) { failXfer(s, err); return false; }
}

/* 批量：串行跑，脚注报「第几项/共几项」，失败不中断，最后汇总 */
async function downloadMany(items) {
  const s = cur;
  if (!s || !items.length) return;
  if (!s.demo && !s.localDir) s.localDir = await localRoot(s.t);
  let ok = 0, i = 0;
  for (const f of items) {
    i++;
    if (items.length > 1) note(`下载 ${i}/${items.length} · ${f.name}`);
    try { await download(f, true); ok++; } catch (_) {}
  }
  if (items.length > 1) note(`已下载 ${ok}/${items.length} → ${pretty(s.localDir || "")}`, s.localDir);
}

async function uploadMany(items) {
  const s = cur;
  if (!s || !items.length) return;
  const dir = s.cwd || s.home || "/";
  let ok = 0, i = 0;
  for (const f of items) {
    i++;
    if (items.length > 1) note(`上传 ${i}/${items.length} · ${f.name}`);
    try { await upload(f, true); ok++; } catch (_) {}
  }
  if (items.length > 1) note(`已上传 ${ok}/${items.length} 项 → ${dir}`);
}

/* 会话默认落点：<主目录>\Downloads\Portio\<主机>，第一次进入时建好 */
let homeDir = "";

async function localRoot(t) {
  try {
    if (!homeDir) homeDir = (await call("local_list", { path: null }))[0] || "";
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

// act 可选：{ label, run }。断开这类"能自己修好"的错误直接给个动作钮，
// 不用把用户扔回门厅重填一遍主机和口令。
function showAlert(msg, act) {
  $("alert-msg").textContent = msg;
  const btn = $("alert-act");
  alertRun = act && typeof act.run === "function" ? act.run : null;
  if (alertRun) { btn.textContent = act.label || "重试"; btn.hidden = false; }
  else { btn.hidden = true; btn.textContent = ""; }
  $("alert").hidden = false;
  document.documentElement.style.setProperty("--alert-h", "32px");
}
function hideAlert() {
  alertRun = null;
  const btn = $("alert-act");
  btn.hidden = true; btn.textContent = "";
  $("alert").hidden = true;
  document.documentElement.style.setProperty("--alert-h", "0px");
}

/* ---------- 后端事件：按会话 id 路由 ---------- */

if (bus) {
  bus.listen("shell", (e) => {
    const p = e.payload || {};
    const s = S.get(p.id);
    if (!s || !s.term) return;
    if (p.kind === "output") s.term.write(p.text || "");
    else if (p.kind === "exit") s.term.write(`\r\n\x1b[2m[退出 ${p.text}]\x1b[0m\r\n`);
    else if (p.kind === "error") s.term.write(`\r\n\x1b[31m${p.text}\x1b[0m\r\n`);
    else if (p.kind === "closed") {
      s.term.write("\r\n\x1b[2m[连接已断开]\x1b[0m\r\n");
      s.state = "closed";
      renderBar();
      showAlert(`${s.t.name || s.t.host} 已断开`, { label: "重连", run: () => reconnect(s) });
    }
  });

  // 后端 transfer 带 id：进度挂回发起传输的那条会话，切走了也不串
  bus.listen("transfer", (e) => {
    const p = e.payload || {};
    const s = p.id != null ? S.get(p.id) : cur;
    if (!s) return;
    const total = p.total || 0;
    const done = p.done || 0;
    if (total && done >= total) { setProg(s, 100); setTimeout(() => setProg(s, null), 800); return; }
    if (total) setProg(s, Math.max(1, Math.min(99, Math.round((done / total) * 100))));
  });
}

/* ---------- 路径直达：点空白 / Ctrl+L / 粘贴 ---------- */

let editing = false;

function currentPath() {
  if (!cur) return "";
  return fmode === "remote" ? (cur.cwd || cur.home || "/") : localCwd;
}

function nav(p) {
  if (!p) return;
  let t = String(p).trim().replace(/^["']|["']$/g, "");
  if (!t) return;
  if (fmode === "remote") {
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
  $("drop-what").textContent = s ? "松手即上传到当前目录" : "先连上一台机器";
  $("drop").hidden = false;
}
function dropClear() { $("drop").hidden = true; }

async function dropUpload(paths) {
  const s = cur;
  if (!s || !paths || !paths.length) return;
  const dir = s.cwd || s.home || "/";
  let ok = 0;
  for (const p of paths) {
    const name = String(p).split(/[\\/]/).filter(Boolean).pop() || "file";
    if (s.demo) { note(`（演示）${name} → ${joinRemote(dir, name)}`); ok++; continue; }
    try {
      let isDir = false;
      try { isDir = !!(await call("local_stat", { path: p })).is_dir; } catch (_) {}
      setProg(s, 0);
      if (isDir) await call("sftp_upload_dir", { id: s.id, local: p, remote: joinRemote(dir, name) });
      else await call("sftp_upload", { id: s.id, local: p, remote: joinRemote(dir, name) });
      ok++;
    } catch (err) { failXfer(s, err); }
  }
  if (!ok) return;
  setProg(s, 100);
  setTimeout(() => setProg(s, null), 600);
  note(`已上传 ${ok} 项 → ${dir}`);
  if (!$("drawer").hidden && fmode === "remote") ls(dir);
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

/* ---------- 装配 ---------- */

$("go").addEventListener("keydown", (e) => { if (e.key === "Enter") submit(); });
$("btn-connect").addEventListener("click", submit);
$("form").addEventListener("submit", (e) => {
  e.preventDefault();
  if (pending) connect(pending, $("a-pass").value, $("a-key").value.trim(), $("a-keep").checked);
});
$("a-cancel").addEventListener("click", unask);
$("ask").addEventListener("click", (e) => { if (e.target === $("ask")) unask(); });

$("btn-files").addEventListener("click", () => ($("drawer").hidden ? openFiles() : closeFiles()));
$("btn-disc").addEventListener("click", () => closeSession(cur));
$("d-close").addEventListener("click", closeFiles);
$("d-down").addEventListener("click", () => downloadMany(picked()));
$("d-save").addEventListener("click", () => { const it = picked(); if (it.length === 1) downloadAs(it[0]); });
$("d-up").addEventListener("click", () => uploadMany(picked()));
for (const b of $("mode").children) b.addEventListener("click", () => setMode(b.dataset.m));
$("crumb-row").addEventListener("click", (e) => {
  if (e.target.closest("a, input, .seg, .icon-btn")) return;
  editPath();
});
$("alert-x").addEventListener("click", hideAlert);
$("alert-act").addEventListener("click", () => {
  const run = alertRun;
  hideAlert();
  if (run) Promise.resolve(run()).catch((err) => showAlert(String(err)));
});

$("btn-min").addEventListener("click", () => call("window_control", { action: "minimize" }).catch(() => {}));
$("btn-max").addEventListener("click", () => call("window_control", { action: "maximize" }).catch(() => {}));
$("btn-close").addEventListener("click", () => call("window_control", { action: "close" }).catch(() => {}));

window.addEventListener("keydown", (e) => {
  const k = e.key.toLowerCase();
  const mod = e.ctrlKey || e.metaKey;
  if (e.ctrlKey && !e.shiftKey && k === "k") {
    e.preventDefault();
    if ($("drawer").hidden) openFiles(); else closeFiles();
  }
  if (mod && !e.shiftKey && k === "l" && cur) {
    e.preventDefault();
    if ($("drawer").hidden) openFiles();
    editPath();
  }
  if (mod && !e.shiftKey && k === "v" && cur && !$("drawer").hidden) {
    const t = e.target;
    if (!(t && /^(INPUT|TEXTAREA)$/.test(t.tagName))) { e.preventDefault(); pastePath(); }
  }
  if (mod && !e.shiftKey && k === "a" && cur && !$("drawer").hidden) {
    const t = e.target;
    if (!(t && /^(INPUT|TEXTAREA)$/.test(t.tagName))) {
      e.preventDefault();
      const set = selSet();
      set.clear();
      rowsNow().forEach((f, i) => { if (!f.is_dir) set.add(i); });
      paintSel();
    }
  }
  if (e.key === "Escape") {
    if (!$("ask").hidden) unask();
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
  if (demo === "tabs") {
    const b = { host: "web-01.example.com", port: 2222, user: "deploy", name: "Web 01" };
    const s2 = newSession("demo-2", b, true);
    setTimeout(() => s2.term.write("deploy@web-01:~$ systemctl status nginx --no-pager\r\n● nginx.service - A high performance web server\r\n     Active: active (running)\r\ndeploy@web-01:~$ "), 120);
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
}

loadRecent();
$("go").focus();
renderBar();
call("window_ready").catch(() => {});





