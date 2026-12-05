// Portio · v0 前端。只有三件事：连上、敲命令、搬文件。
// 后端命令名与事件形状按 crates 里的 #[tauri::command] 与 "shell" / "transfer" 事件写。

const core = window.__TAURI__?.core ?? null;
const events = window.__TAURI__?.event ?? null;
const $ = (id) => document.getElementById(id);
const call = (cmd, args) => (core ? core.invoke(cmd, args) : Promise.reject(new Error("浏览器预览：没有后端")));

let term = null;
let fit = null;
let sid = null;          // 当前 SSH 会话号
let home = "";           // 远端家目录
let cwd = "";            // 文件当前目录
let list = [];           // 当前目录内容
let picked = -1;         // 选中的文件
const cache = new Map(); // 会话 id → 记录

/* ---------------- 主机 ---------------- */

async function loadHosts() {
  let store = { records: [] };
  if (!core) {
    // 浏览器里没有后端：给一份静态样本，只为能看界面，不影响真实运行
    store = { version: 1, records: [
      { host: "10.0.8.12", port: 22, user: "root", name: "生产 · 广州 A", last_used: Date.now() - 12 * 60000 },
      { host: "deploy@web-01.example.com".split("@")[1], port: 2222, user: "deploy", name: "Web 01", last_used: Date.now() - 3 * 3600000 },
      { host: "dba@db-02.internal".split("@")[1], port: 22, user: "dba", name: "数据库只读", last_used: Date.now() - 26 * 3600000 },
      { host: "10.0.8.31", port: 22, user: "ops", name: "跳板机", last_used: Date.now() - 5 * 86400000 },
    ] };
  } else {
    try {
      const raw = await call("sessions_read");
      store = raw ? JSON.parse(raw) : store;
    } catch (e) { /* 首次运行没有文件，按空处理 */ }
  }
  const rows = (store.records || []).slice().sort((a, b) => (b.last_used || 0) - (a.last_used || 0));
  cache.clear();
  rows.forEach((r) => cache.set(keyOf(r), r));
  renderHosts(rows);
  $("empty").hidden = rows.length > 0;
}

const keyOf = (r) => `${r.user}@${r.host}:${r.port || 22}`;

function renderHosts(rows) {
  const q = $("q").value.trim().toLowerCase();
  const list = rows.filter((r) => {
    if (!q) return true;
    return [r.name, r.host, r.user, String(r.port || 22)].join(" ").toLowerCase().includes(q);
  });
  const ul = $("hosts");
  ul.textContent = "";
  for (const r of list) {
    const li = document.createElement("li");
    li.className = "host";
    li.dataset.k = keyOf(r);
    li.innerHTML =
      `<i class="dot" data-s="off"></i>` +
      `<span class="who"><b></b><span></span></span>` +
      `<span class="when"></span>`;
    li.querySelector("b").textContent = r.name || `${r.user}@${r.host}`;
    li.querySelector(".who span").textContent = `${r.user}@${r.host}:${r.port || 22}`;
    li.querySelector(".when").textContent = r.last_used ? ago(r.last_used) : "";
    li.addEventListener("click", () => {
      $("hosts").querySelectorAll(".host").forEach((n) => n.classList.toggle("sel", n === li));
    });
    li.addEventListener("dblclick", () => openConnect(r));
    ul.append(li);
  }
}

function ago(ms) {
  const s = Math.max(0, (Date.now() - ms) / 1000);
  if (s < 3600) return `${Math.max(1, Math.round(s / 60))} 分钟前`;
  if (s < 86400) return `${Math.round(s / 3600)} 小时前`;
  return `${Math.round(s / 86400)} 天前`;
}

/* ---------------- 连接 ---------------- */

function openConnect(rec) {
  $("cerr").hidden = true;
  $("f-host").value = rec?.host ?? "";
  $("f-port").value = rec?.port ?? 22;
  $("f-user").value = rec?.user ?? "";
  $("f-pass").value = "";
  $("f-key").value = rec?.keyfile ?? "";
  $("f-save").checked = !!rec;
  $("connect").hidden = false;
  ($("f-host").value ? $("f-user") : $("f-host")).focus();
}

function closeConnect() { $("connect").hidden = true; }

async function doConnect(e) {
  e.preventDefault();
  const host = $("f-host").value.trim();
  const port = Number($("f-port").value) || 22;
  const user = $("f-user").value.trim();
  const password = $("f-pass").value || null;
  const keyfile = $("f-key").value.trim() || null;
  const go = $("go");
  go.disabled = true; go.textContent = "连接中…";
  setStatus("wait", user ? `${user}@${host}` : host, `:${port}`);
  try {
    ensureTerm();
    const ch = new core.Channel();
    ch.onmessage = (note) => { if (note) $("addr").textContent = `指纹 ${String(note).split("|")[0]}`; };
    const id = await call("ssh_connect", {
      host, port, user, password, keyfile, jump: null,
      cols: term.cols, rows: term.rows, onHandshake: ch,
    });
    sid = id;
    closeConnect();
    showTerm(true);
    setStatus("ok", `${user}@${host}`, `:${port}`);
    $("btn-files").disabled = false;
    $("btn-home").hidden = false;
    term.focus();
    if ($("f-save").checked) await remember({ host, port, user, keyfile, name: "" });
    try { home = await call("sftp_home", { id }); } catch (_) { home = ""; }
  } catch (err) {
    $("cerr").textContent = String(err);
    $("cerr").hidden = false;
    setStatus("bad", "连接失败", "");
  } finally {
    go.disabled = false; go.textContent = "连接";
  }
}

async function remember(rec) {
  let store = { version: 1, records: [] };
  try {
    const raw = await call("sessions_read");
    if (raw) store = JSON.parse(raw);
  } catch (_) {}
  const rows = store.records || [];
  const hit = rows.find((r) => r.host === rec.host && r.port === rec.port && r.user === rec.user);
  const next = { ...rec, last_used: Date.now() };
  if (hit) Object.assign(hit, next); else rows.push(next);
  store.records = rows;
  store.version = store.version || 1;
  try { await call("sessions_write", { json: JSON.stringify(store) }); } catch (_) {}
  loadHosts();
}

function setStatus(state, who, addr) {
  $("dot").dataset.s = state;
  $("who").textContent = who;
  $("addr").textContent = addr;
}

/* ---------------- 终端 ---------------- */

function ensureTerm() {
  if (term) return;
  term = new Terminal({
    fontFamily: '"Cascadia Mono", Consolas, monospace',
    fontSize: 13, lineHeight: 1.2, cursorBlink: true,
    theme: {
      background: "#070a0c", foreground: "#e8eef4", cursor: "#3ddbb0",
      selectionBackground: "rgba(61,219,176,.28)",
    },
  });
  fit = new FitAddon.FitAddon();
  term.loadAddon(fit);
  term.open($("term"));
  fit.fit();
  term.onData((data) => { if (sid != null) call("ssh_input", { id: sid, data }).catch(() => {}); });
  new ResizeObserver(() => {
    if (!fit) return;
    try { fit.fit(); } catch (_) {}
    if (sid != null) call("ssh_resize", { id: sid, cols: term.cols, rows: term.rows }).catch(() => {});
  }).observe($("termwrap"));
}

function showTerm(on) {
  $("home").hidden = on;
  $("termwrap").hidden = !on;
  if (on) requestAnimationFrame(() => { fit.fit(); term.focus(); });
}

/* ---------------- 文件 ---------------- */

async function openFiles() {
  if (sid == null) return;
  $("files").hidden = false;
  if (!cwd) cwd = home || ".";
  await ls(cwd);
}

async function ls(path) {
  try {
    list = await call("sftp_list", { id: sid, path });
  } catch (e) {
    list = [];
  }
  cwd = path;
  picked = -1;
  $("crumb").textContent = path;
  $("fdown").disabled = true;
  const ul = $("flist");
  ul.textContent = "";
  const up = document.createElement("li");
  up.className = "frow";
  up.innerHTML = `<span class="nm"><i>↑</i><span>..</span></span><span class="sz"></span>`;
  up.addEventListener("dblclick", () => ls(path.replace(/\/?$/, "/").replace(/[^/]+\/$/, "") || "/"));
  ul.append(up);
  for (const f of list) {
    const li = document.createElement("li");
    li.className = "frow";
    li.innerHTML = `<span class="nm"><i>${f.is_dir ? "▸" : "·"}</i><span></span></span><span class="sz">${f.is_dir ? "" : size(f.size)}</span>`;
    li.querySelector(".nm span").textContent = f.name;
    li.dataset.path = f.path;
    li.dataset.dir = String(f.is_dir);
    li.addEventListener("click", () => {
      ul.querySelectorAll(".frow").forEach((n) => n.classList.toggle("sel", n === li));
      picked = f.is_dir ? -1 : list.indexOf(f);
      $("fdown").disabled = f.is_dir;
    });
    li.addEventListener("dblclick", () => {
      if (f.is_dir) ls(f.path);
      else download(f);
    });
    ul.append(li);
  }
}

function size(n) {
  if (!n) return "0";
  const u = ["B", "K", "M", "G"];
  let i = 0, v = n;
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  return `${v < 10 && i ? v.toFixed(1) : Math.round(v)}${u[i]}`;
}

async function download(f) {
  try {
    const dir = await call("local_pick_dir");
    if (!dir) return;
    const local = /[\\/]$/.test(dir) ? dir + f.name : dir + "\\" + f.name;
    $("xfer").hidden = false;
    $("xname").textContent = f.name;
    $("xpct").textContent = "…";
    await call("sftp_download", { id: sid, remote: f.path, local });
    $("xpct").textContent = "完成";
    setTimeout(() => { $("xfer").hidden = true; }, 1200);
  } catch (e) {
    $("xfer").hidden = true;
  }
}

/* ---------------- 事件与装配 ---------------- */

if (events) {
  events.listen("shell", (e) => {
    const p = e.payload || {};
    if (!term || (p.id !== sid && p.id != null && sid != null)) {
      if (!term) return;
    }
    if (p.kind === "output") term.write(p.text || "");
    else if (p.kind === "exit") term.write(`\r\n\x1b[2m[进程退出 ${p.text}]\x1b[0m\r\n`);
    else if (p.kind === "error") term.write(`\r\n\x1b[31m${p.text}\x1b[0m\r\n`);
    else if (p.kind === "closed") {
      term.write("\r\n\x1b[2m[连接已断开]\x1b[0m\r\n");
      sid = null; $("btn-files").disabled = true;
      setStatus("bad", "已断开", "");
    }
  });

  events.listen("transfer", (e) => {
    const p = e.payload || {};
    if (!p || p.done) { $("xfer").hidden = true; return; }
    $("xfer").hidden = false;
    if (p.name) $("xname").textContent = p.name;
    const pct = p.total ? Math.round((p.done_bytes || p.done || 0) / p.total * 100) : null;
    $("xpct").textContent = pct != null ? `${pct}%` : "";
  });
}

$("btn-new").addEventListener("click", () => openConnect(null));
$("btn-home").addEventListener("click", () => { showTerm(false); });
$("btn-files").addEventListener("click", () => { $("files").hidden = false; openFiles(); });
$("fclose").addEventListener("click", () => { $("files").hidden = true; term?.focus(); });
$("fup").addEventListener("click", () => { if (cwd) ls(cwd.replace(/\/?$/, "/").replace(/[^/]+\/$/, "") || "/"); });
$("fdown").addEventListener("click", () => { if (picked >= 0) download(list[picked]); });
$("q").addEventListener("input", () => loadHosts());
$("cancel").addEventListener("click", closeConnect);
$("form").addEventListener("submit", doConnect);
$("connect").addEventListener("click", (e) => { if (e.target === $("connect")) closeConnect(); });
$("btn-min").addEventListener("click", () => call("window_control", { action: "minimize" }).catch(() => {}));
$("btn-max").addEventListener("click", () => call("window_control", { action: "maximize" }).catch(() => {}));
$("btn-close").addEventListener("click", () => call("window_control", { action: "close" }).catch(() => {}));

window.addEventListener("keydown", (e) => {
  if (e.ctrlKey && !e.shiftKey && e.key.toLowerCase() === "e") {
    e.preventDefault();
    if (!$("files").hidden) { $("files").hidden = true; term?.focus(); } else openFiles();
  }
  if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === "o") { e.preventDefault(); showTerm(false); }
  if (e.ctrlKey && !e.shiftKey && e.key.toLowerCase() === "t") { e.preventDefault(); openConnect(null); }
  if (e.key === "Escape") {
    if (!$("connect").hidden) closeConnect();
    else if (!$("files").hidden) { $("files").hidden = true; term?.focus(); }
  }
});

window.addEventListener("beforeunload", () => { if (sid != null) call("ssh_disconnect", { id: sid }).catch(() => {}); });

loadHosts();
call("window_ready").catch(() => {});
