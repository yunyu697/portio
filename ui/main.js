// Portio · Ant 皮肤的前端行为
// 结构：顶栏 + 门厅卡（ssh 命令 / 最近连接）→ 会话页（tabs + 终端卡）→ 右侧文件抽屉。
// 后端命令沿用 crates 里的 #[tauri::command]，事件沿用 "shell" / "transfer"。

const core = window.__TAURI__?.core ?? null;
const bus = window.__TAURI__?.event ?? null;
const $ = (id) => document.getElementById(id);
const call = (cmd, args) => (core ? core.invoke(cmd, args) : Promise.reject(new Error("no backend")));

const demo = new URLSearchParams(location.search).get("demo");
let term = null, fit = null;
let sid = null;
let home = "", cwd = "", rows = [], picked = -1;
const store = new Map();   // user@host:port → 记录

/* ---------- 门厅 ---------- */

async function loadRecent() {
  let recs = [];
  if (core) {
    try { const raw = await call("sessions_read"); recs = raw ? (JSON.parse(raw).records || []) : []; }
    catch (_) {}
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
  if (!recs.length) {
    ul.innerHTML = `<li class="empty">还没有连过任何机器</li>`;
    return;
  }
  for (const r of recs.slice(0, 8)) {
    const li = document.createElement("li");
    const addr = `${r.user}@${r.host}${r.port && r.port !== 22 ? ":" + r.port : ""}`;
    li.innerHTML = `<span class="avatar">${initials(r.name || r.user)}</span>
      <span class="r-main"><span class="r-name">${esc(r.name || addr)}</span><span class="r-addr">${esc(addr)}</span></span>
      <span class="r-when">${ago(r.last_used)}</span><span class="r-go">连接</span>`;
    li.addEventListener("click", () => ask(r));
    ul.append(li);
  }
}

const key = (r) => `${r.user}@${r.host}:${r.port || 22}`;
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const initials = (s) => String(s || "?").trim().slice(0, 1).toUpperCase();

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

/* ---------- 补口令 ---------- */

let pending = null;

function ask(t) {
  pending = t;
  $("a-err").hidden = true;
  $("ask-who").textContent = `${t.user ? t.user + "@" : ""}${t.host}:${t.port}`;
  $("a-pass").value = "";
  $("a-key").value = t.keyfile || "";
  $("a-keep").checked = true;
  $("ask").hidden = false;
  $("a-pass").focus();
}

function unask() { $("ask").hidden = true; pending = null; $("go").focus(); }

async function connect(t, password, keyfile, keep) {
  if (!t.user) { $("a-err").textContent = "缺用户名：写成 用户名@主机"; $("a-err").hidden = false; return; }
  const btn = $("a-go");
  btn.disabled = true; btn.textContent = "连接中…";
  try {
    ensureTerm();
    const ch = new core.Channel();
    const id = await call("ssh_connect", {
      host: t.host, port: t.port, user: t.user,
      password: password || null, keyfile: keyfile || null, jump: null,
      cols: term.cols, rows: term.rows, onHandshake: ch,
    });
    sid = id;
    unask();
    openSession(t);
    if (keep) await remember(t, keyfile);
    try { home = await call("sftp_home", { id }); } catch (_) { home = ""; }
  } catch (err) {
    $("a-err").textContent = String(err);
    $("a-err").hidden = false;
  } finally {
    btn.disabled = false; btn.textContent = "连接";
  }
}

function openSession(t) {
  $("gate").hidden = true;
  $("shell").hidden = false;
  $("btn-files").disabled = false;
  $("tab-name").textContent = t.name || `${t.user}@${t.host}`;
  $("term-addr").textContent = `${t.user}@${t.host}:${t.port}`;
  $("conn-tag").textContent = "已连接";
  $("conn-tag").classList.add("on");
  $("term-state").textContent = "已连接";
  ensureTerm();
  requestAnimationFrame(() => { try { fit.fit(); } catch (_) {} term.focus(); });
}

function backToGate() {
  $("shell").hidden = true;
  $("gate").hidden = false;
  $("conn-tag").textContent = "未连接";
  $("conn-tag").classList.remove("on");
  $("btn-files").disabled = true;
  $("drawer").hidden = true;
  $("mask").hidden = true;
  $("go").focus();
}

async function remember(t, keyfile) {
  let s = { version: 1, records: [] };
  try { const raw = await call("sessions_read"); if (raw) s = JSON.parse(raw); } catch (_) {}
  const recs = s.records || [];
  const hit = recs.find((r) => r.host === t.host && (r.port || 22) === t.port && r.user === t.user);
  const next = { host: t.host, port: t.port, user: t.user, keyfile: keyfile || null, name: hit?.name || "", last_used: Date.now() };
  if (hit) Object.assign(hit, next); else recs.push(next);
  s.records = recs; s.version = s.version || 1;
  try { await call("sessions_write", { json: JSON.stringify(s) }); } catch (_) {}
  loadRecent();
}

/* ---------- 终端 ---------- */

function ensureTerm() {
  if (term) return;
  const css = getComputedStyle(document.documentElement);
  term = new Terminal({
    fontFamily: css.getPropertyValue("--mono").trim() || "Consolas, monospace",
    fontSize: 13, lineHeight: 1.2, cursorBlink: true,
    theme: {
      background: css.getPropertyValue("--term-bg").trim(),
      foreground: css.getPropertyValue("--term-fg").trim(),
      cursor: css.getPropertyValue("--primary").trim(),
      selectionBackground: "rgba(22,119,255,.35)",
    },
  });
  fit = new FitAddon.FitAddon();
  term.loadAddon(fit);
  term.open($("term"));
  fit.fit();
  term.onData((d) => { if (sid != null && sid !== "demo") call("ssh_input", { id: sid, data: d }).catch(() => {}); });
  new ResizeObserver(() => {
    if (!fit) return;
    try { fit.fit(); } catch (_) {}
    if (sid != null && sid !== "demo") call("ssh_resize", { id: sid, cols: term.cols, rows: term.rows }).catch(() => {});
  }).observe($("shell"));
}

/* ---------- 文件 ---------- */

async function openFiles() {
  if (sid == null) return;
  $("drawer").hidden = false;
  $("mask").hidden = false;
  await ls(cwd || home || ".");
}

function closeFiles() { $("drawer").hidden = true; $("mask").hidden = true; term?.focus(); }

function crumb(path) {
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
  if (demo) rows = demoRows(path);
  else {
    try { rows = await call("sftp_list", { id: sid, path }); } catch (_) { rows = []; }
  }
  cwd = path; picked = -1;
  crumb(path);
  $("d-down").disabled = true;
  const ul = $("files");
  ul.textContent = "";

  const up = document.createElement("li");
  up.innerHTML = `<span class="f-ico">↑</span><span class="f-name">..</span><span class="f-size"></span>`;
  up.addEventListener("click", () => ls(parent(path)));
  ul.append(up);

  for (const f of rows) {
    const li = document.createElement("li");
    li.innerHTML = `<span class="f-ico ${f.is_dir ? "dir" : ""}">${f.is_dir ? "▸" : "·"}</span>
      <span class="f-name">${esc(f.name)}</span>
      <span class="f-size">${f.is_dir ? "" : size(f.size)}</span>`;
    li.addEventListener("click", () => {
      [...ul.children].forEach((n) => n.classList.toggle("sel", n === li));
      picked = f.is_dir ? -1 : rows.indexOf(f);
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
  if (demo) return;
  try {
    const dir = await call("local_pick_dir");
    if (!dir) return;
    const local = /[\\/]$/.test(dir) ? dir + f.name : `${dir}\\${f.name}`;
    $("xfer").hidden = false; $("xname").textContent = f.name; $("xpct").textContent = "…";
    await call("sftp_download", { id: sid, remote: f.path, local });
    $("xpct").textContent = "完成";
    setTimeout(() => { $("xfer").hidden = true; }, 1200);
  } catch (_) { $("xfer").hidden = true; }
}

/* ---------- 事件 ---------- */

if (bus) {
  bus.listen("shell", (e) => {
    const p = e.payload || {};
    if (!term) return;
    if (p.kind === "output") term.write(p.text || "");
    else if (p.kind === "exit") term.write(`\r\n\x1b[2m[退出 ${p.text}]\x1b[0m\r\n`);
    else if (p.kind === "error") term.write(`\r\n\x1b[31m${p.text}\x1b[0m\r\n`);
    else if (p.kind === "closed") {
      term.write("\r\n\x1b[2m[连接已断开]\x1b[0m\r\n");
      sid = null; $("btn-files").disabled = true; $("term-state").textContent = "已断开";
      $("conn-tag").textContent = "未连接"; $("conn-tag").classList.remove("on");
    }
  });
  bus.listen("transfer", (e) => {
    const p = e.payload || {};
    if (!p || p.done) { $("xfer").hidden = true; return; }
    $("xfer").hidden = false;
    if (p.name) $("xname").textContent = p.name;
    const pct = p.total ? Math.round(((p.done_bytes || p.done || 0) / p.total) * 100) : null;
    $("xpct").textContent = pct != null ? `${pct}%` : "";
  });
}

/* ---------- 装配 ---------- */

function submit() {
  const t = parse($("go").value);
  if (!t) { $("tip").textContent = "看不懂这一行，写成 ssh 用户名@主机 -p 端口"; $("tip").classList.add("bad"); return; }
  $("tip").classList.remove("bad");
  $("tip").textContent = `去 ${t.user || "?"}@${t.host}:${t.port}`;
  const known = [...store.values()].find((r) => r.host === t.host && (r.port || 22) === t.port && r.user === t.user);
  if (known && known.keyfile) connect(t, "", known.keyfile, false);
  else ask({ ...t, keyfile: known?.keyfile || "" });
}

$("go").addEventListener("keydown", (e) => { if (e.key === "Enter") submit(); });
$("btn-connect").addEventListener("click", submit);
$("form").addEventListener("submit", (e) => {
  e.preventDefault();
  if (pending) connect(pending, $("a-pass").value, $("a-key").value.trim(), $("a-keep").checked);
});
$("a-cancel").addEventListener("click", unask);
$("ask").addEventListener("click", (e) => { if (e.target === $("ask")) unask(); });

$("btn-files").addEventListener("click", openFiles);
$("btn-open-files").addEventListener("click", openFiles);
$("btn-disc").addEventListener("click", () => { if (sid != null && sid !== "demo") call("ssh_disconnect", { id: sid }).catch(() => {}); backToGate(); });
$("tab-close").addEventListener("click", () => { if (sid != null && sid !== "demo") call("ssh_disconnect", { id: sid }).catch(() => {}); backToGate(); });
$("tab-add").addEventListener("click", () => { if (sid != null && sid !== "demo") call("ssh_disconnect", { id: sid }).catch(() => {}); backToGate(); });
$("d-close").addEventListener("click", closeFiles);
$("mask").addEventListener("click", closeFiles);
$("d-up").addEventListener("click", () => { if (cwd) ls(parent(cwd)); });
$("d-down").addEventListener("click", () => { if (picked >= 0) download(rows[picked]); });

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
  }
});

window.addEventListener("beforeunload", () => { if (sid != null && sid !== "demo") call("ssh_disconnect", { id: sid }).catch(() => {}); });

/* ---------- 演示态：没有后端时给截图用 ---------- */

function demoRows(p) {
  if (p === "/" || p === "") {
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

if (demo) {
  const t = { host: "10.0.8.12", port: 2222, user: "root", name: "生产 · 广州 A" };
  sid = "demo";
  openSession(t);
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
  setTimeout(() => { if (term) term.write(sample.map((l) => l + "\r\n").join("")); }, 60);
  if (demo === "files") setTimeout(async () => { $("drawer").hidden = false; $("mask").hidden = false; await ls("/srv/app"); }, 220);
  if (demo === "ask") setTimeout(() => ask({ ...t, keyfile: "" }), 120);
}

loadRecent();
$("go").focus();
call("window_ready").catch(() => {});

