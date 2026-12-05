// Portio · 门厅前端
// 只有三件事：连上、敲命令、搬文件。界面结构：一个提示符 → 终端 → 文件清单。
// 后端命令名按 crates 里的 #[tauri::command]，事件形状按 "shell" / "transfer"。

const core = window.__TAURI__?.core ?? null;
const bus = window.__TAURI__?.event ?? null;
const $ = (id) => document.getElementById(id);
const call = (cmd, args) => (core ? core.invoke(cmd, args) : Promise.reject(new Error("no backend")));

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
  } else {
    recs = [
      { host: "10.0.8.12", port: 22, user: "root", name: "生产 · 广州 A", last_used: Date.now() - 9 * 60000 },
      { host: "web-01.example.com", port: 2222, user: "deploy", name: "Web 01", last_used: Date.now() - 2 * 3600000 },
      { host: "db-02.internal", port: 22, user: "dba", name: "数据库只读", last_used: Date.now() - 30 * 3600000 },
    ];
  }
  recs.sort((a, b) => (b.last_used || 0) - (a.last_used || 0));
  store.clear();
  recs.forEach((r) => store.set(key(r), r));

  const ul = $("recent");
  ul.textContent = "";
  if (!recs.length) {
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = "还没有连过任何机器。上面输入一台，回车。";
    ul.append(li);
    return;
  }
  for (const r of recs.slice(0, 8)) {
    const li = document.createElement("li");
    li.innerHTML = `<span class="r-addr">${esc(r.user)}@${esc(r.host)}${r.port && r.port !== 22 ? ":" + r.port : ""}</span>`
      + `<span class="r-name">${esc(r.name || "")}</span>`
      + `<span class="r-when">${ago(r.last_used)}</span>`;
    li.addEventListener("click", () => target(r));
    ul.append(li);
  }
}

const key = (r) => `${r.user}@${r.host}:${r.port || 22}`;
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

function ago(ms) {
  if (!ms) return "";
  const s = (Date.now() - ms) / 1000;
  if (s < 3600) return `${Math.max(1, Math.round(s / 60))} 分钟前`;
  if (s < 86400) return `${Math.round(s / 3600)} 小时前`;
  return `${Math.round(s / 86400)} 天前`;
}

// 从一行里读出 user / host / port。认三种写法：ssh u@h -p N、u@h:N、裸主机。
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

function target(rec) {
  $("go").value = `${rec.user}@${rec.host}${rec.port && rec.port !== 22 ? " -p " + rec.port : ""}`;
  $("go").focus();
  ask(rec);
}

/* ---------- 补口令 ---------- */

let pending = null;

function ask(t) {
  pending = t;
  $("a-err").hidden = true;
  $("ask-who").textContent = t.user ? `${t.user}@${t.host}:${t.port}` : `${t.host}:${t.port}`;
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
  setPipe(`连接 ${t.user}@${t.host}…`);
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
    showShell(true);
    setPipe(`${t.user}@${t.host}`);
    $("btn-files").disabled = false;
    $("btn-back").hidden = false;
    term.write(`\r\n\x1b[2m—— ${t.user}@${t.host}:${t.port} ——\x1b[0m\r\n`);
    term.focus();
    if (keep) await remember(t, keyfile);
    try { home = await call("sftp_home", { id }); } catch (_) { home = ""; }
  } catch (err) {
    $("a-err").textContent = String(err);
    $("a-err").hidden = false;
    setPipe("未连接");
  } finally {
    btn.disabled = false; btn.textContent = "连接";
  }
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

function setPipe(text) { $("pipe").textContent = text; }

/* ---------- 终端 ---------- */

function ensureTerm() {
  if (term) return;
  const css = getComputedStyle(document.documentElement);
  term = new Terminal({
    fontFamily: css.getPropertyValue("--mono").trim() || "Consolas, monospace",
    fontSize: 13, lineHeight: 1.25, cursorBlink: true, allowProposedApi: true,
    theme: {
      background: css.getPropertyValue("--term-bg").trim(),
      foreground: css.getPropertyValue("--term-fg").trim(),
      cursor: css.getPropertyValue("--accent").trim(),
      selectionBackground: css.getPropertyValue("--accent-soft").trim(),
    },
  });
  fit = new FitAddon.FitAddon();
  term.loadAddon(fit);
  term.open($("term"));
  fit.fit();
  term.onData((d) => { if (sid != null) call("ssh_input", { id: sid, data: d }).catch(() => {}); });
  new ResizeObserver(() => {
    if (!fit) return;
    try { fit.fit(); } catch (_) {}
    if (sid != null) call("ssh_resize", { id: sid, cols: term.cols, rows: term.rows }).catch(() => {});
  }).observe($("shell"));
}

function showShell(on) {
  $("gate").hidden = on;
  $("shell").hidden = !on;
  if (on) requestAnimationFrame(() => { fit.fit(); term.focus(); });
  else $("go").focus();
}

/* ---------- 文件 ---------- */

async function openFiles() {
  if (sid == null) return;
  $("palette").hidden = false;
  await ls(cwd || home || ".");
}

async function ls(path) {
  try { rows = await call("sftp_list", { id: sid, path }); } catch (_) { rows = []; }
  cwd = path; picked = -1;
  $("path").textContent = path;
  $("pdown").disabled = true;
  const ul = $("plist");
  ul.textContent = "";

  const up = document.createElement("li");
  up.innerHTML = `<span class="ico">↑</span><span class="nm">..</span><span class="sz"></span>`;
  up.addEventListener("click", () => ls(parent(path)));
  ul.append(up);

  for (const f of rows) {
    const li = document.createElement("li");
    li.innerHTML = `<span class="ico">${f.is_dir ? "▸" : "·"}</span><span class="nm">${esc(f.name)}</span><span class="sz">${f.is_dir ? "" : size(f.size)}</span>`;
    li.addEventListener("click", () => {
      [...ul.children].forEach((n) => n.classList.toggle("sel", n === li));
      picked = f.is_dir ? -1 : rows.indexOf(f);
      $("pdown").disabled = !!f.is_dir;
    });
    li.addEventListener("dblclick", () => (f.is_dir ? ls(f.path) : download(f)));
    ul.append(li);
  }
}

function parent(p) {
  const t = p.replace(/\/+$/, "");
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
      sid = null; $("btn-files").disabled = true; setPipe("已断开");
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

$("go").addEventListener("keydown", (e) => {
  if (e.key !== "Enter") return;
  const t = parse($("go").value);
  if (!t) { $("tip").textContent = "看不懂这一行。写成 ssh 用户名@主机 -p 端口"; $("tip").classList.add("bad"); return; }
  $("tip").classList.remove("bad");
  $("tip").textContent = `去 ${t.user || "?"}@${t.host}:${t.port}`;
  const known = [...store.values()].find((r) => r.host === t.host && (r.port || 22) === t.port && r.user === t.user);
  if (known && known.keyfile) connect(t, "", known.keyfile, false);
  else ask({ ...t, keyfile: known?.keyfile || "" });
});

$("form").addEventListener("submit", (e) => {
  e.preventDefault();
  if (!pending) return;
  connect(pending, $("a-pass").value, $("a-key").value.trim(), $("a-keep").checked);
});
$("a-cancel").addEventListener("click", unask);
$("ask").addEventListener("click", (e) => { if (e.target === $("ask")) unask(); });

$("btn-files").addEventListener("click", () => openFiles());
$("pclose").addEventListener("click", () => { $("palette").hidden = true; term?.focus(); });
$("pup").addEventListener("click", () => { if (cwd) ls(parent(cwd)); });
$("pdown").addEventListener("click", () => { if (picked >= 0) download(rows[picked]); });
$("btn-back").addEventListener("click", () => showShell(false));
$("btn-min").addEventListener("click", () => call("window_control", { action: "minimize" }).catch(() => {}));
$("btn-max").addEventListener("click", () => call("window_control", { action: "maximize" }).catch(() => {}));
$("btn-close").addEventListener("click", () => call("window_control", { action: "close" }).catch(() => {}));

window.addEventListener("keydown", (e) => {
  const k = e.key.toLowerCase();
  if (e.ctrlKey && !e.shiftKey && k === "k") {
    e.preventDefault();
    if (!$("palette").hidden) { $("palette").hidden = true; term?.focus(); } else openFiles();
  }
  if (e.ctrlKey && e.shiftKey && k === "o") { e.preventDefault(); showShell(false); }
  if (e.key === "Escape") {
    if (!$("ask").hidden) unask();
    else if (!$("palette").hidden) { $("palette").hidden = true; term?.focus(); }
    else if (!$("shell").hidden) showShell(false);
  }
});

window.addEventListener("beforeunload", () => { if (sid != null) call("ssh_disconnect", { id: sid }).catch(() => {}); });

loadRecent();
$("go").focus();
call("window_ready").catch(() => {});
