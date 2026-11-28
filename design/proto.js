/* Portio 设计稿原型 · 共用交互
   四套稿子共用同一份行为，样式各自独立：点会话切终端、新建连接走指纹变更流程、
   双击远端文件弹出编辑器并回传、传输行可暂停/取消、Esc 逐层关闭、过滤框真实过滤。
   只做原型行为，不接后端。 */
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));

  const toast = (msg) => {
    const t = $("#toast");
    if (!t) return;
    t.textContent = msg;
    t.classList.add("show");
    clearTimeout(t._t);
    t._t = setTimeout(() => t.classList.remove("show"), 2000);
  };

  // 会话切换
  $$(".sess").forEach((row) => {
    row.addEventListener("click", () => {
      $$(".sess").forEach((r) => r.classList.remove("on"));
      row.classList.add("on");
      const name = row.dataset.name || row.textContent.trim();
      const title = $("#term-title");
      if (title) title.textContent = name;
      const host = $("#term-host");
      if (host) host.textContent = row.dataset.host || "";
      toast("已切到 " + name);
    });
  });

  // 会话页签
  $$("[data-tab]").forEach((t) => {
    t.addEventListener("click", () => {
      $$("[data-tab]").forEach((x) => x.classList.remove("on"));
      t.classList.add("on");
      const name = $("#term-title");
      if (name) name.textContent = t.dataset.tab;
    });
  });

  // 面板切换（终端 / 文件）
  $$("[data-pane]").forEach((b) => {
    b.addEventListener("click", () => {
      $$("[data-pane]").forEach((x) => x.classList.remove("on"));
      b.classList.add("on");
      const p = b.dataset.pane;
      $$(".pane").forEach((el) => {
        el.classList.toggle("focus", el.dataset.name === p);
      });
    });
  });

  const open = (sel) => {
    const d = $(sel);
    if (!d) return;
    d.classList.add("open");
    const first = d.querySelector("input, textarea, button");
    if (first) setTimeout(() => first.focus(), 20);
  };
  const close = (sel) => {
    const d = $(sel);
    if (d) d.classList.remove("open");
  };
  $$("[data-open]").forEach((b) => b.addEventListener("click", () => open(b.dataset.open)));
  $$("[data-close]").forEach((b) => b.addEventListener("click", () => close(b.dataset.close)));

  // 新建连接 → 指纹变更 → 信任并重连：这是这版必须能当场办完的一条路
  const goConnect = $("#btn-connect-real");
  if (goConnect) {
    goConnect.addEventListener("click", () => {
      close("#dlg-connect");
      const status = $("#conn-state");
      if (status) status.textContent = "正在握手…";
      setTimeout(() => {
        const s = $("#conn-state");
        if (s) s.textContent = "已停手 · 指纹对不上";
        open("#dlg-hostkey");
      }, 700);
    });
  }
  $$("[data-trust]").forEach((b) => {
    b.addEventListener("click", () => {
      close("#dlg-hostkey");
      const s = $("#conn-state");
      if (s) s.textContent = "正在重连…";
      setTimeout(() => {
        const st = $("#conn-state");
        if (st) st.textContent = "已连接 · SCP 回退";
        const term = $("#term-body");
        if (term) {
          const line = document.createElement("div");
          line.className = "tline ok";
          line.textContent = "已信任新指纹（W9zFu7Xd…）并重连：root@10.0.0.2";
          term.appendChild(line);
        }
        toast("已记下新指纹，连接恢复");
      }, 800);
    });
  });

  // 文件行：选中 / 双击编辑
  $$(".frow").forEach((row) => {
    row.addEventListener("click", (ev) => {
      if (!ev.metaKey && !ev.ctrlKey) $$(".frow").forEach((r) => r.classList.remove("on"));
      row.classList.add("on");
    });
    row.addEventListener("dblclick", () => {
      if (row.dataset.kind === "dir") {
        toast("进入 " + row.dataset.name);
        return;
      }
      const ed = $("#sheet-editor");
      if (!ed) return;
      const name = $("#ed-name");
      if (name) name.textContent = row.dataset.name || "";
      const body = $("#ed-body");
      if (body && row.dataset.preview) body.value = row.dataset.preview;
      open("#sheet-editor");
    });
  });

  $$("[data-save]").forEach((b) => {
    b.addEventListener("click", () => {
      close("#sheet-editor");
      toast("已写回远端 · " + ($("#ed-name")?.textContent || ""));
    });
  });

  // 过滤
  const wireFilter = (inputSel, listSel) => {
    const input = $(inputSel);
    const list = $(listSel);
    if (!input || !list) return;
    input.addEventListener("input", () => {
      const q = input.value.trim().toLowerCase();
      let shown = 0;
      $$(".frow", list).forEach((r) => {
        const hit = !q || (r.dataset.name || "").toLowerCase().includes(q);
        r.style.display = hit ? "" : "none";
        if (hit) shown += 1;
      });
      const cnt = list.parentElement.querySelector(".count");
      if (cnt) cnt.textContent = shown + " 项";
    });
  };
  wireFilter("#q-remote", "#files-remote");
  wireFilter("#q-local", "#files-local");

  // 传输：暂停 / 取消
  $$("[data-pause]").forEach((b) => {
    b.addEventListener("click", () => {
      const row = b.closest(".tq-row");
      if (!row) return;
      const paused = row.classList.toggle("paused");
      b.textContent = paused ? "继续" : "暂停";
      const st = row.querySelector(".tq-state");
      if (st) st.textContent = paused ? "已暂停 · 62%" : "传输中 · 62%";
    });
  });
  $$("[data-kill]").forEach((b) => {
    b.addEventListener("click", () => {
      const row = b.closest(".tq-row");
      if (row) row.remove();
      toast("已取消这一条");
    });
  });

  // 直接看某一层：地址栏 #open=connect / #open=hostkey / #open=editor
  const want = (location.hash.match(/^#open=(connect|hostkey|editor)/) || [])[1];
  if (want) {
    setTimeout(() => {
      if (want === "editor") {
        const body = $("#ed-body");
        if (body && !body.value) {
          body.value = "host: 0.0.0.0\nport: 8080\ntls:\n  cert: /root/certs/fullchain.pem\n  key: /root/certs/privkey.pem\n";
        }
      }
      open(want === "connect" ? "#dlg-connect" : want === "hostkey" ? "#dlg-hostkey" : "#sheet-editor");
    }, 60);
  }

  // Esc 逐层关闭；Tab 焦点由各处 CSS 的 :focus-visible 负责
  document.addEventListener("keydown", (ev) => {
    if (ev.key !== "Escape") return;
    const order = ["#sheet-editor", "#dlg-hostkey", "#dlg-connect"];
    for (const sel of order) {
      const d = $(sel);
      if (d && d.classList.contains("open")) {
        d.classList.remove("open");
        ev.preventDefault();
        return;
      }
    }
  });
})();
