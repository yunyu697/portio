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

/* ---------- 门厅 ---------- */

async function loadRecent() {
  let recs = [];
  if (core) {
    try { const raw = await call("sessions_read"); recs = raw ? (JSON.parse(raw).records || []) : []; } catch (_) {}
  }
  if (!recs.length) {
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
  const s = { id, t, demo: !!demoMode, home: "", cwd: "", rows: [], picked: -1, xfer: null };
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

function renderBar() {
  const tabs = $("tabs");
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
      el.innerHTML = `<i class="dot ${s.state === "closed" ? "off" : "on"}"></i>
        <span class="name">${esc(s.t.name || `${s.t.user}@${s.t.host}`)}</span>
        ${s.xfer != null ? `<span class="pct">${s.xfer}%</span>` : ""}`;
      el.addEventListener("click", () => setActive(s));
      tabs.append(el);
    }
  }
  $("gate").hidden = S.size > 0;
  $("btn-files").hidden = !cur;
  $("btn-disc").hidden = !cur;
}

function closeSession(s) {
  if (!s) return;
  if (s.id && !s.demo) call("ssh_disconnect", { id: s.id }).catch(() => {});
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

async function remember(t, keyfile) {
  let st = { version: 1, records: [] };
  try { const raw = await call("sessions_read"); if (raw) st = JSON.parse(raw); } catch (_) {}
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

async function openFiles() {
  if (!cur) return;
  $("drawer").hidden = false;
  $("drawer").dataset.sid = String(cur.id);
  await ls(cur.cwd || cur.home || ".");
}
function closeFiles() { $("drawer").hidden = true; delete $("drawer").dataset.sid; cur?.term.focus(); }

function crumb(s, path) {
  const parts = String(path).split("/").filter(Boolean);
  const box = $("crumb");
  box.textContent = "";
  const root = document.createElement("a");
  root.textContent = "/";
  root.addEventListener("click", () => ls("/"));
  box.append(root);
  let acc = "";
  parts.forEach((p) => {
    acc += "/" + p;
    const sep = document.createElement("span");
    sep.textContent = " › ";
    const a = document.createElement("a");
    a.textContent = p;
    a.addEventListener("click", () => ls(acc));
    box.append(sep, a);
  });
}

async function ls(path) {
  const s = cur;
  if (!s) return;
  if (s.demo) s.rows = demoRows(path);
  else { try { s.rows = await call("sftp_list", { id: s.id, path }); } catch (_) { s.rows = []; } }
  s.cwd = path; s.picked = -1;
  crumb(s, path);
  $("d-down").disabled = true;
  const ul = $("files");
  ul.textContent = "";

  const up = document.createElement("li");
  up.innerHTML = `<span class="f-ico">${ICO_UP}</span><span class="f-name">..</span><span class="f-size"></span>`;
  up.addEventListener("click", () => ls(parent(path)));
  ul.append(up);

  for (const f of s.rows) {
    const li = document.createElement("li");
    li.innerHTML = `<span class="f-ico ${f.is_dir ? "dir" : ""}">${f.is_dir ? ICO_DIR : ICO_FILE}</span>
      <span class="f-name">${esc(f.name)}</span><span class="f-size">${f.is_dir ? "" : size(f.size)}</span>`;
    li.addEventListener("click", () => {
      [...ul.children].forEach((n) => n.classList.toggle("sel", n === li));
      s.picked = f.is_dir ? -1 : s.rows.indexOf(f);
      $("d-down").disabled = !!f.is_dir;
    });
    li.addEventListener("dblclick", () => (f.is_dir ? ls(f.path) : download(f)));
    ul.append(li);
  }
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

async function download(f) {
  const s = cur;
  if (!s || s.demo) return;
  try {
    const dir = await call("local_pick_dir");
    if (!dir) return;
    const local = /[\\/]$/.test(dir) ? dir + f.name : `${dir}\\${f.name}`;
    setProg(s, 0);
    await call("sftp_download", { id: s.id, remote: f.path, local });
    setProg(s, 100);
    setTimeout(() => setProg(s, null), 800);
  } catch (err) { showAlert(String(err)); setProg(s, null); }
}

/* ---------- 进度 / 提示 ---------- */

function setProg(s, pct) {
  s.xfer = pct;
  renderBar();
}

function showAlert(msg) {
  $("alert-msg").textContent = msg;
  $("alert").hidden = false;
  document.documentElement.style.setProperty("--alert-h", "32px");
}
function hideAlert() {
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
      showAlert(`${s.t.name || s.t.host} 已断开`);
    }
  });

  // 注意：transfer 事件目前没有会话 id，只能记在当前会话上；多会话时必须由后端补 id。
  bus.listen("transfer", (e) => {
    const p = e.payload || {};
    if (!cur) return;
    if (p.done) { setProg(cur, 100); setTimeout(() => setProg(cur, null), 800); return; }
    const pct = p.total ? Math.round(((p.done_bytes || p.done || 0) / p.total) * 100) : null;
    if (pct != null) setProg(cur, pct);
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
$("d-down").addEventListener("click", () => { if (cur && cur.picked >= 0) download(cur.rows[cur.picked]); });
$("alert-x").addEventListener("click", hideAlert);

$("btn-min").addEventListener("click", () => call("window_control", { action: "minimize" }).catch(() => {}));
$("btn-max").addEventListener("click", () => call("window_control", { action: "maximize" }).catch(() => {}));
$("btn-close").addEventListener("click", () => call("window_control", { action: "close" }).catch(() => {}));

window.addEventListener("keydown", (e) => {
  const k = e.key.toLowerCase();
  if (e.ctrlKey && !e.shiftKey && k === "k") {
    e.preventDefault();
    if ($("drawer").hidden) openFiles(); else closeFiles();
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
  if (demo === "files") setTimeout(async () => { await openFiles(); await ls("/srv/app"); setProg(s1, 62); }, 220);
  if (demo === "ask") setTimeout(() => ask({ ...a, keyfile: "" }), 160);
}

loadRecent();
$("go").focus();
renderBar();
call("window_ready").catch(() => {});




