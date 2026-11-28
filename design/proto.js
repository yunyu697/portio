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

  // 布局三态：只终端 / 双栏 / 只文件；双栏时中间一条可拖，宽度与模式都记在本地
  const split = $(".split");
  const pageKey = "portio.proto." + (location.pathname.split("/").pop() || "page");
  const modeLabel = { term: "只看终端", split: "双栏", files: "只看文件" };
  const setMode = (mode) => {
    if (!split || !modeLabel[mode]) return;
    split.dataset.mode = mode;
    $$("[data-layout]").forEach((b) => {
      const on = b.dataset.layout === mode;
      b.classList.toggle("on", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
    try {
      localStorage.setItem(pageKey + ".mode", mode);
    } catch (e) {}
  };
  $$("[data-goto-layout]").forEach((b) => {
    b.addEventListener("click", () => {
      setMode(b.dataset.gotoLayout);
      toast("回到双栏：传输队列在文件面板底部");
    });
  });
  $$("[data-layout]").forEach((b) => {
    b.addEventListener("click", () => {
      setMode(b.dataset.layout);
      toast("布局：" + modeLabel[b.dataset.layout] + (b.dataset.layout === "split" ? " · 拖动中间分隔条调宽" : " · Ctrl+2 回双栏"));
    });
  });
  if (split) {
    let savedMode = "split";
    let savedRatio = null;
    try {
      savedMode = localStorage.getItem(pageKey + ".mode") || "split";
      savedRatio = localStorage.getItem(pageKey + ".ratio");
    } catch (e) {}
    setMode(savedMode);
    if (savedRatio) split.style.setProperty("--split-left", savedRatio + "%");

    const sp = $(".splitter", split);
    let dragging = false;
    const applyRatio = (pct, persist) => {
      const clamped = Math.min(72, Math.max(28, pct));
      split.style.setProperty("--split-left", clamped.toFixed(2) + "%");
      if (persist) {
        try {
          localStorage.setItem(pageKey + ".ratio", clamped.toFixed(2));
        } catch (e) {}
      }
    };
    const ratioFromEvent = (ev) => {
      const box = split.getBoundingClientRect();
      return ((ev.clientX - box.left) / box.width) * 100;
    };
    if (sp) {
      sp.addEventListener("pointerdown", (ev) => {
        if (split.dataset.mode !== "split") return;
        dragging = true;
        sp.setPointerCapture(ev.pointerId);
        document.body.classList.add("dragging-split");
        ev.preventDefault();
      });
      sp.addEventListener("pointermove", (ev) => {
        if (!dragging) return;
        applyRatio(ratioFromEvent(ev), false);
      });
      sp.addEventListener("pointerup", (ev) => {
        if (!dragging) return;
        dragging = false;
        applyRatio(ratioFromEvent(ev), true);
        document.body.classList.remove("dragging-split");
      });
      sp.addEventListener("dblclick", () => applyRatio(50, true));
      sp.addEventListener("keydown", (ev) => {
        if (ev.key !== "ArrowLeft" && ev.key !== "ArrowRight") return;
        const cur = parseFloat(split.style.getPropertyValue("--split-left")) || 50;
        applyRatio(cur + (ev.key === "ArrowLeft" ? -4 : 4), true);
        ev.preventDefault();
      });
    }
    window.addEventListener("keydown", (ev) => {
      if (!ev.ctrlKey || ev.altKey || ev.metaKey) return;
      const m = { 1: "term", 2: "split", 3: "files" }[ev.key];
      if (!m) return;
      ev.preventDefault();
      setMode(m);
      toast("布局：" + modeLabel[m]);
    });
    // 窗口变窄时只提示，不替用户改布局（改布局会让人以为界面自己乱了）
    const narrowHint = () => {
      const narrow = window.innerWidth < 980;
      document.body.classList.toggle("narrow", narrow);
    };
    narrowHint();
    window.addEventListener("resize", narrowHint);
  }

  // 会话栏折叠：展开时推让内容（不盖终端）；收起是 56px 图标坞，点开原位展开，失焦自动收回
  const rail = $(".rail, .nav");
  if (rail) {
    const railKey = "portio.proto.rail";
    const railToggle = $(".rail-toggle", rail);
    const setRail = (openState) => {
      rail.classList.toggle("open", openState);
      if (railToggle) {
        railToggle.setAttribute("aria-expanded", openState ? "true" : "false");
        railToggle.setAttribute("aria-label", openState ? "收起会话栏" : "展开会话栏");
        railToggle.title = openState ? "收起会话栏（Esc）" : "展开会话栏";
      }
      try {
        localStorage.setItem(railKey, openState ? "open" : "closed");
      } catch (e) {}
    };
    let railOpen = window.innerWidth >= 1100;
    try {
      const saved = localStorage.getItem(railKey);
      if (saved) railOpen = saved === "open";
    } catch (e) {}
    const hashRail = (location.hash.match(/^#rail=(open|collapsed)/) || [])[1];
    if (hashRail) {
      railOpen = hashRail === "open";
      rail.style.transition = "none"; // 直达态不做宽度过渡，截图不落在中间帧
    }
    setRail(railOpen);
    if (hashRail) setTimeout(() => { rail.style.transition = ""; }, 260);

    railToggle?.addEventListener("click", () => setRail(!rail.classList.contains("open")));

    $$(".sess", rail).forEach((row) => {
      row.tabIndex = 0;
      row.setAttribute("aria-label", (row.dataset.name || "") + " · " + (row.dataset.host || ""));
      row.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          row.click();
        }
      });
    });

    rail.addEventListener("click", (ev) => {
      const wasOpen = rail.classList.contains("open");
      if (ev.target.closest(".rail-toggle,.dock-add,.icon-btn,.nav-add")) return;
      const sess = ev.target.closest(".sess");
      if (!sess) {
        if (!wasOpen) setRail(true);
        return;
      }
      if (!wasOpen) {
        setRail(true);
        return;
      }
      setRail(false);
      railToggle?.focus({ preventScroll: true });
    });

    document.addEventListener("pointerdown", (ev) => {
      if (rail.classList.contains("open") && !rail.contains(ev.target)) setRail(false);
    });
    rail.addEventListener("focusout", () => {
      setTimeout(() => {
        if (rail.classList.contains("open") && !rail.contains(document.activeElement)) setRail(false);
      }, 0);
    });

    document.addEventListener("keydown", (ev) => {
      if (ev.key !== "Escape" || !rail.classList.contains("open")) return;
      const blocking = ["#sheet-editor", "#dlg-hostkey", "#dlg-connect"].some(
        (sel) => $(sel)?.classList.contains("open")
      );
      if (blocking) return;
      setRail(false);
      railToggle?.focus({ preventScroll: true });
      ev.preventDefault();
    });

  // #rail-test：折叠/展开、点选后收回、失焦收回、Esc 收回
  if (location.hash === "#rail-test" && rail) {
    setTimeout(() => {
      const out = [];
      const ok = (name, pass) => out.push((pass ? "+" : "-") + name);
      const finish = () => {
        document.title = (out.every((x) => x[0] === "+") ? "RAIL-SELFTEST-OK " : "RAIL-SELFTEST-FAIL ") + out.join(" ");
        rail.style.transition = "";
        setRail(true);
      };
      rail.style.transition = "none";
      setRail(false);
      ok("collapsed-width", Math.round(rail.getBoundingClientRect().width) === 56 || Math.round(rail.getBoundingClientRect().width) === 0);
      rail.click();
      ok("dock-click-opens", rail.classList.contains("open"));
      const first = $$(".sess", rail)[0];
      first.focus();
      ok("sess-focusable", document.activeElement === first);
      first.click();
      ok("pick-collapses", !rail.classList.contains("open"));
      setRail(true);
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
      ok("esc-collapses", !rail.classList.contains("open"));
      setRail(true);
      first.focus();
      const outside = $("#q-remote") || $(".term-body", $(".pane"));
      outside?.focus();
      setTimeout(() => {
        ok("blur-collapses", !rail.classList.contains("open"));
        setRail(true);
        ok("toggle-aria", railToggle && railToggle.getAttribute("aria-expanded") === "true");
        finish();
      }, 30);
    }, 90);
  }

  }

  // 地址栏 #mode=term / #mode=files / #mode=split 直达某一形态
  const wantMode = (location.hash.match(/^#mode=(term|files|split)/) || [])[1];
  if (split && wantMode) {
    setTimeout(() => {
      setMode(wantMode);
      split.setAttribute("data-hash-mode", wantMode);
    }, 40);
  }

  // #layout-test：自检三态切换与分隔条宽度变量
  if (location.hash === "#layout-test" && split) {
    setTimeout(() => {
      const out = [];
      const ok = (name, pass) => out.push((pass ? "+" : "-") + name);
      setMode("term");
      ok("term", split.dataset.mode === "term" && $$("[data-layout].on").length === 1);
      setMode("files");
      ok("files", split.dataset.mode === "files");
      setMode("split");
      ok("split", split.dataset.mode === "split" && $$("[data-layout].on")[0].dataset.layout === "split");
      const sp = $(".splitter", split);
      ok("splitter", !!sp && sp.tabIndex === 0);
      split.style.setProperty("--split-left", "40%");
      ok("ratio", Math.abs(parseFloat(split.style.getPropertyValue("--split-left")) - 40) < 0.01);
      ok("buttons-not-shrunk", $$("[data-layout]").every((b) => b.getBoundingClientRect().width >= 44));
      document.title = (out.every((x) => x[0] === "+") ? "LAYOUT-SELFTEST-OK " : "LAYOUT-SELFTEST-FAIL ") + out.join(" ");
    }, 80);
  }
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
