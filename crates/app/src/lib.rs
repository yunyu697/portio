use std::error::Error;
use tauri::utils::config::Color;
use tauri::{Manager, Window};

mod credentials;
mod diag;
mod dragout;
mod notify;
mod session_log;
mod session_store;
mod sessions;
mod testhooks;
mod tray;
mod updater;
mod verify_ledger;

/// 把一条错误的整条来源链拼成一行：顶层消息 → 根因。
///
/// WebView2 建窗失败时，顶层 `tauri::Error` 的消息常常只是笼统的一句，
/// 真正的 HRESULT（如 `0x800700AA` 占用）挂在 source 链上；只记顶层就把根因丢了。
fn error_chain(err: &impl Error) -> String {
    let mut parts = vec![err.to_string()];
    let mut src = err.source();
    while let Some(s) = src {
        parts.push(s.to_string());
        src = s.source();
    }
    parts.join(" → ")
}

/// 上次退出时用户看的是什么主题。前端每次换主题都会写一份，这里启动时读它决定窗口底色。
/// 读不到就按深色（也是产品默认）。
fn read_ui_theme(app: &tauri::AppHandle) -> String {
    let path = app
        .path()
        .app_data_dir()
        .map(|d| d.join("theme.txt"))
        .map_err(|e| e.to_string());
    match path.ok().and_then(|p| std::fs::read_to_string(p).ok()) {
        Some(t) if t.trim() == "light" => "light".into(),
        _ => "dark".into(),
    }
}

/// 主题模式：auto / light / dark。auto 表示「跟随系统」，此时窗口不设主题——
/// 只有不设，WebView2 的 prefers-color-scheme 才真的跟着系统走。
fn read_theme_mode(app: &tauri::AppHandle) -> String {
    let path = app.path().app_data_dir().map(|d| d.join("theme_mode.txt"));
    match path.ok().and_then(|p| std::fs::read_to_string(p).ok()) {
        Some(t) if t.trim() == "light" => "light".into(),
        Some(t) if t.trim() == "dark" => "dark".into(),
        _ => "auto".into(),
    }
}

/// 模式 → 窗口主题。auto 必须给 None：给 Some(..) 会把 WebView2 的配色偏好钉死，
/// 系统是浅色时界面还画成暗的（1.4.9-Alpha3 修的就是这个）。
fn theme_of_mode(mode: &str) -> Option<tauri::Theme> {
    match mode {
        "light" => Some(tauri::Theme::Light),
        "dark" => Some(tauri::Theme::Dark),
        _ => None,
    }
}

/// 窗口底色跟着主题走：深色 #0D1014、浅色 #F4F7F9。
/// 玻璃平台用不到这一层（底色已全透明），留着给「关掉玻璃」的开关和无系统背板的平台用。
#[allow(dead_code)]
fn theme_bg(theme: &str) -> Color {
    if theme == "light" {
        Color(244, 247, 249, 255)
    } else {
        Color(13, 16, 20, 255)
    }
}

/// 玻璃预览：窗口背板的材质。
///
/// macOS 与 Windows 不是同一种东西，别指望一个值两边都对：
/// - Windows 11 只有 Mica（DWM 取桌面壁纸做主色的雾面背板，静态、不跟随窗口后面的内容，
///   所以它像「有色的磨砂底」，不像 macOS 那种实时模糊）；
/// - macOS 26 起才有 Liquid Glass，更早的系统只有 vibrancy（UnderWindowBackground）。
///
/// 亮暗分档必须自己给：Mica 的跟随是跟**系统**的深浅，而这个应用的深浅是用户自己选的，
/// 让系统决定就会出现「应用选了亮色、背板却是暗的」。
#[cfg(target_os = "windows")]
fn window_glass(theme: &str) -> tauri::utils::config::WindowEffectsConfig {
    use tauri::window::{Effect, EffectState, EffectsBuilder};
    let e = if theme == "light" {
        Effect::MicaLight
    } else {
        Effect::MicaDark
    };
    EffectsBuilder::new()
        .effect(e)
        .state(EffectState::Active)
        .build()
}

#[cfg(target_os = "macos")]
fn window_glass(_theme: &str) -> tauri::utils::config::WindowEffectsConfig {
    use tauri::window::{Effect, EffectState, EffectsBuilder};
    EffectsBuilder::new()
        .effect(Effect::LiquidGlassRegular)
        .state(EffectState::Active)
        .build()
}

#[cfg(not(any(target_os = "windows", target_os = "macos")))]
fn window_glass(_theme: &str) -> tauri::utils::config::WindowEffectsConfig {
    use tauri::window::EffectsBuilder;
    EffectsBuilder::new().build()
}

/// 前端每次换主题都会调一次：theme 是**解析后**的 light/dark（落盘给下次启动定窗口底色），
/// mode 是用户在设置里选的那一档（auto/light/dark，落盘决定窗口要不要把配色偏好交给系统）。
#[tauri::command]
fn ui_theme_set(
    app: tauri::AppHandle,
    window: tauri::Window,
    theme: String,
    mode: Option<String>,
) -> Result<(), String> {
    let dir = app.path().app_data_dir().map_err(|e| e.to_string())?;
    std::fs::create_dir_all(&dir).map_err(|e| format!("建目录失败：{e}"))?;
    let theme = if theme == "light" { "light" } else { "dark" };
    std::fs::write(dir.join("theme.txt"), theme).map_err(|e| format!("写主题文件失败：{e}"))?;
    let mode = match mode.as_deref() {
        Some("light") => "light",
        Some("dark") => "dark",
        _ => "auto",
    };
    std::fs::write(dir.join("theme_mode.txt"), mode).map_err(|e| format!("写主题模式失败：{e}"))?;
    // 选了「亮/暗」就把窗口（以及它底下的 WebView2 配色偏好）钉到那一档；
    // 选「跟随系统」立刻还原成不设，系统一切换界面就跟着切。
    window.set_theme(theme_of_mode(mode)).map_err(map_err)
}

fn map_err(err: tauri::Error) -> String {
    err.to_string()
}

/// 自绘标题栏的窗口按钮都走这一个入口，避免前端各调各的 API 导致状态不同步。
/// 返回值是操作后的窗口状态，前端据此把"最大化/还原"的字形换掉。
#[tauri::command]
fn window_control(window: Window, action: &str) -> Result<String, String> {
    match action {
        "minimize" => window.minimize().map_err(map_err)?,
        "maximize" => {
            if window.is_maximized().map_err(map_err)? {
                window.unmaximize().map_err(map_err)?
            } else {
                window.maximize().map_err(map_err)?
            }
        }
        "close" => window.close().map_err(map_err)?,
        "fullscreen" => {
            let now = window.is_fullscreen().map_err(map_err)?;
            window.set_fullscreen(!now).map_err(map_err)?
        }
        other => return Err(format!("未知的窗口动作：{other}")),
    }
    let st = if window.is_fullscreen().map_err(map_err)? {
        "fullscreen"
    } else if window.is_maximized().map_err(map_err)? {
        "maximized"
    } else {
        "normal"
    };
    Ok(st.to_string())
}

/// 窗口刚起来时前端问一次，用来把按钮字形摆到正确状态。
#[tauri::command]
fn window_state(window: Window) -> Result<String, String> {
    let st = if window.is_fullscreen().map_err(map_err)? {
        "fullscreen"
    } else if window.is_maximized().map_err(map_err)? {
        "maximized"
    } else {
        "normal"
    };
    Ok(st.to_string())
}

/// 自动化跑门禁时设这个环境变量：窗口照常显示，但不许把用户的前台顶掉。
const QUIET_ENV: &str = "PORTIO_AUTOMATION";

/// 显示窗口但不激活。
///
/// 一轮门禁要拉八九次 exe，每次都把用户正在用的窗口顶下去——哪怕设了虚拟桌面也一样，
/// 新窗口总会出现在当前桌面上并拿焦点。前端调 `window_ready` 的那一刻改成：
/// 先给窗口挂 `WS_EX_NOACTIVATE`，再用 `SW_SHOWNOACTIVATE` 显示、压到 Z 序最底，
/// 全程 `SWP_NOACTIVATE`。窗口可见、WebView2 照常跑，前台仍在用户那边。
#[cfg(windows)]
fn show_quiet(window: &Window) -> Result<(), String> {
    use windows_sys::Win32::UI::WindowsAndMessaging::{
        GetWindowLongPtrW, SetWindowLongPtrW, SetWindowPos, ShowWindow, GWL_EXSTYLE, HWND_BOTTOM,
        SWP_NOACTIVATE, SWP_NOMOVE, SWP_NOSIZE, SW_SHOWNOACTIVATE, WS_EX_NOACTIVATE,
    };

    let hwnd = window.hwnd().map_err(map_err)?.0;
    unsafe {
        let ex = GetWindowLongPtrW(hwnd, GWL_EXSTYLE) | WS_EX_NOACTIVATE as isize;
        SetWindowLongPtrW(hwnd, GWL_EXSTYLE, ex);
        ShowWindow(hwnd, SW_SHOWNOACTIVATE);
        SetWindowPos(
            hwnd,
            HWND_BOTTOM,
            0,
            0,
            0,
            0,
            SWP_NOACTIVATE | SWP_NOMOVE | SWP_NOSIZE,
        );
    }
    Ok(())
}

/// 前端画完第一帧后调一次，把窗口显示出来。
///
/// 窗口在配置里是 `visible: false`：先藏着建，等 webview 真正画出界面再 show。
/// 这样启动时不会先闪一块空白的窗口底色（深色底 + 用户其实是浅色主题时尤其明显）。
#[tauri::command]
fn window_ready(window: Window) -> Result<(), String> {
    if std::env::var_os(QUIET_ENV).is_some() {
        #[cfg(windows)]
        return show_quiet(&window);
        #[cfg(not(windows))]
        return window.show().map_err(map_err);
    }
    window.show().map_err(map_err)?;
    window.set_focus().map_err(map_err)?;
    Ok(())
}

/// Windows 11 的窗口圆角必须显式要：无装饰窗口（WS_POPUP）DWM 给的是
/// DWMWCP_DEFAULT，实测读回来就是 0、画出来是直角。2 = DWMWCP_ROUND，
/// 半径与系统主题一致（11 上是 8px），最大化时由 DWM 自动取消。
/// 主窗与后来新开的窗口都走这一遍，否则第二扇窗是直角、并排摆着像拼的。
fn round_corners(win: &tauri::WebviewWindow, app: &tauri::AppHandle) {
    #[cfg(target_os = "windows")]
    unsafe {
        #[link(name = "dwmapi")]
        extern "system" {
            fn DwmSetWindowAttribute(
                hwnd: isize,
                attr: u32,
                pv: *const core::ffi::c_void,
                cb: u32,
            ) -> i32;
        }
        if let Ok(h) = win.hwnd() {
            let pref: i32 = 2; // DWMWCP_ROUND
            let hr = DwmSetWindowAttribute(
                h.0 as isize,
                33, // DWMWA_WINDOW_CORNER_PREFERENCE
                &pref as *const i32 as *const core::ffi::c_void,
                4,
            );
            if hr != 0 {
                diag::write_entry(app, "warn", "setup", &format!("设置窗口圆角失败：hr={hr}"));
            }
        }
    }
    #[cfg(not(target_os = "windows"))]
    {
        let _ = (win, app);
    }
}

/// 关掉 WebView2 自带的右键菜单（「重新加载 / 另存为 / 打印 / 检查…」那一套）。
/// Portio 的右键全在页面里自绘（标签、标签组、文件行、抽屉、分栏柄），没自绘的地方右击就是
/// 误触或空白处，原生菜单盖上来只会抢焦点、露出浏览器味；关的只是 WebView2 的默认菜单，
/// `contextmenu` 事件照发，自绘菜单不受影响。主窗与后来新开的窗口都要过这一遍。
fn no_native_context_menu(win: &tauri::WebviewWindow, app: &tauri::AppHandle) {
    #[cfg(target_os = "windows")]
    {
        let handle = app.clone();
        if let Err(e) = win.with_webview(move |wv| unsafe {
            let res = wv
                .controller()
                .CoreWebView2()
                .and_then(|w| w.Settings())
                .and_then(|s| {
                    s.SetAreDefaultContextMenusEnabled(false)?;
                    // 读回一遍：设置调用成功不等于值真落上了，日志里留个读数好核对
                    let mut on: i32 = -1;
                    // 读回参数是 windows-result 的 BOOL（repr(transparent) 的 i32），按指针转过去
                    s.AreDefaultContextMenusEnabled(&mut on as *mut i32 as *mut _)?;
                    Ok(on)
                });
            match res {
                Ok(0) => diag::write_entry(
                    &handle,
                    "info",
                    "setup",
                    "WebView2 默认右键菜单已关闭（读回 0）",
                ),
                Ok(v) => diag::write_entry(
                    &handle,
                    "warn",
                    "setup",
                    &format!("WebView2 默认右键菜单没关掉：读回 {v}"),
                ),
                Err(err) => diag::write_entry(
                    &handle,
                    "warn",
                    "setup",
                    &format!("关 WebView2 默认右键菜单失败：{err}"),
                ),
            }
        }) {
            diag::write_entry(
                app,
                "warn",
                "setup",
                &format!("关 WebView2 默认右键菜单没排上：{e}"),
            );
        }
    }
    #[cfg(not(target_os = "windows"))]
    {
        let _ = (win, app);
    }
}

/// 多窗口的登记表：窗口序号 + 新窗起来时要连哪一台。
///
/// 要连的站点不能塞进 URL：那会把用户名、跳板、日志模板一起摊在地址栏与日志里，
/// 口令虽不在其中，也没有理由把一半凭据散出去。改为后端记一份意图，新窗起来时取走、取完即删。
#[derive(Default)]
struct WinState {
    seq: std::sync::Mutex<u32>,
    intents: std::sync::Mutex<std::collections::HashMap<String, serde_json::Value>>,
}

/// 把某个标签在新窗口里打开：新窗**另开一条**同名会话，不是把已连的终端搬过去。
///
/// 搬不了是硬的：xterm 缓冲、后端 session、SFTP 句柄全长在这扇窗的 webview 里，
/// 跨 webview 迁移等于重连一次；既然要重新握手，不如直接开新窗连。原标签留着，用户在那边关掉即可。
#[tauri::command]
async fn window_open(
    app: tauri::AppHandle,
    state: tauri::State<'_, WinState>,
    cfg: serde_json::Value,
) -> Result<String, String> {
    let label = {
        let mut n = state.seq.lock().map_err(|_| "内部锁出错")?;
        *n += 1;
        format!("w{n}")
    };
    state
        .intents
        .lock()
        .map_err(|_| "内部锁出错")?
        .insert(label.clone(), cfg);
    let theme = read_ui_theme(&app);
    let win = match tauri::WebviewWindowBuilder::new(
        &app,
        &label,
        tauri::WebviewUrl::App(format!("index.html?win={label}").into()),
    )
    .title("Portio")
    .inner_size(1100.0, 700.0)
    .min_inner_size(760.0, 520.0)
    .decorations(false)
    .theme(theme_of_mode(&read_theme_mode(&app)))
    .transparent(true)
    .background_color(Color(0, 0, 0, 0))
    .effects(window_glass(&theme))
    .visible(false)
    .center()
    .build()
    {
        Ok(w) => w,
        Err(e) => {
            // 建不起来就把意图摘掉：留着会让下一扇窗捡到一条不该它连的站点
            if let Ok(mut m) = state.intents.lock() {
                m.remove(&label);
            }
            diag::write_entry(
                &app,
                "error",
                "window",
                &format!("新窗口创建失败：{}", error_chain(&e)),
            );
            return Err(format!("新窗口创建失败：{}", error_chain(&e)));
        }
    };
    round_corners(&win, &app);
    no_native_context_menu(&win, &app);
    // 关窗只收这扇窗的会话：窗口销毁是后端事件，前端有没有机会说话都不影响。
    let handle = app.clone();
    let lab = label.clone();
    win.on_window_event(move |ev| {
        if let tauri::WindowEvent::Destroyed = ev {
            let h = handle.clone();
            let l = lab.clone();
            tauri::async_runtime::spawn(async move {
                let reg = h.state::<sessions::Registry>();
                let n = sessions::close_window_sessions(reg.inner(), &l).await;
                // 收掉 0 条也记一行：关窗回收是「按 label 找会话」，一条都没找到有两种可能——
                // 这扇窗本来就没连过，或者归属没落上。留读数才分得清是哪种。
                diag::write_entry(
                    &h,
                    "info",
                    "window",
                    &format!("窗口 {l} 关闭，收掉 {n} 条会话"),
                );
            });
        }
    });
    diag::write_entry(&app, "info", "window", &format!("新窗口已建：{label}"));
    Ok(label)
}

/// 新窗起来时取一次「我要连哪一台」。取完即删，同一扇窗再来问就是空。
#[tauri::command]
fn window_take_intent(
    window: Window,
    state: tauri::State<'_, WinState>,
) -> Result<Option<serde_json::Value>, String> {
    let label = window.label().to_string();
    Ok(state
        .intents
        .lock()
        .map_err(|_| "内部锁出错")?
        .remove(&label))
}

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_notification::init())
        .manage(sessions::Registry::default())
        .manage(WinState::default())
        .manage(credentials::Credentials::default())
        .manage(updater::UpdateState::default())
        .manage(notify::NotifyState::default())
        .manage(tray::TrayState::default())
        .invoke_handler(tauri::generate_handler![
            window_control,
            window_state,
            window_ready,
            window_open,
            window_take_intent,
            ui_theme_set,
            notify::notify_show,
            notify::notify_last,
            notify::notify_clear,
            tray::tray_pref_get,
            tray::tray_pref_set,
            tray::tray_state,
            diag::diag_log,
            diag::diag_info,
            diag::diag_tail,
            diag::diag_reveal,
            diag::diag_export,
            diag::app_info,
            diag::pref_pick,
            diag::pref_save,
            credentials::cred_get,
            credentials::cred_set,
            credentials::cred_forget,
            credentials::cred_path,
            session_store::sessions_read,
            session_store::sessions_write,
            session_store::sessions_path,
            session_store::sessions_salvage,
            session_store::sessions_import_ssh_config,
            session_store::sessions_import_xshell,
            session_store::sessions_import_winscp,
            sessions::ssh_connect,
            sessions::ssh_auth_answer,
            sessions::ssh_auth_cancel,
            sessions::ssh_keygen,
            sessions::ssh_deploy_key,
            sessions::session_log_path,
            sessions::hosts_list,
            sessions::hosts_forget,
            sessions::hosts_trust,
            sessions::hosts_path,
            sessions::agent_probe,
            sessions::ssh_input,
            sessions::ssh_attach,
            sessions::ssh_resize,
            sessions::ssh_disconnect,
            sessions::forward_start,
            sessions::forward_stop,
            sessions::forward_list,
            sessions::sftp_home,
            sessions::files_status,
            sessions::dir_compare,
            sessions::cmp_align_mtime,
            sessions::log_pick_path,
            sessions::resume_settings,
            sessions::resume_settings_set,
            sessions::prefetch_settings,
            sessions::prefetch_settings_set,
            sessions::local_stat,
            sessions::sftp_list,
            sessions::local_list,
            sessions::sftp_dir_size,
            sessions::media_cache_path,
            sessions::sftp_download,
            sessions::stage_remote_drag,
            sessions::sftp_upload,
            sessions::verify_transfer,
            sessions::verify_history,
            sessions::verify_export,
            sessions::sftp_download_dir,
            sessions::sftp_upload_dir,
            sessions::sync_scan,
            sessions::sync_apply,
            sessions::sync_cancel,
            sessions::sync_watch_start,
            sessions::sync_watch_stop,
            sessions::sync_watch_status,
            sessions::sftp_cancel,
            sessions::sftp_cancel_job,
            sessions::sftp_pause_job,
            sessions::sftp_set_rate,
            sessions::sftp_set_job_rate,
            sessions::sftp_chmod,
            sessions::sftp_read_text,
            sessions::sftp_write_text,
            sessions::local_pick_dir,
            sessions::scheme_pick,
            sessions::scheme_save,
            sessions::sftp_mkdir,
            sessions::sftp_remove,
            sessions::sftp_rename,
            sessions::sftp_rename_many,
            sessions::sftp_move,
            sessions::local_rename,
            sessions::local_rename_many,
            sessions::local_move,
            sessions::local_mkdir,
            sessions::local_remove,
            dragout::drag_out,
            dragout::reveal_path,
            dragout::file_open,
            updater::open_external,
            updater::update_download,
            updater::update_install,
            updater::update_reveal,
            testhooks::test_chunk_set,
            testhooks::test_chunk_get,
            testhooks::test_prefetch_set,
            testhooks::test_prefetch_get,
            testhooks::test_move_force_copy
        ])
        .setup(|app| {
            // 崩溃采集先装钩子：后面任何地方 panic（含 setup 自己、tokio 任务）都能落一行日志。
            diag::install_panic_hook(app.handle().clone());
            diag::write_entry(
                app.handle(),
                "info",
                "app",
                &format!(
                    "Portio {} 启动 · {} {} · 日志 {}",
                    env!("CARGO_PKG_VERSION"),
                    std::env::consts::OS,
                    std::env::consts::ARCH,
                    diag::log_file(app.handle())
                        .map(|p| p.display().to_string())
                        .unwrap_or_else(|e| e)
                ),
            );
            // 窗口不再由 tauri.conf.json 静态建：底色要按用户上次的主题来定，
            // 否则浅色主题的用户每次启动都会先看到一块深色空窗口（就是"黑屏一下"）。
            let theme = read_ui_theme(app.handle());
            // 首窗尺寸要跟屏幕可用区对齐：1180×690 是"逻辑像素"，在 200% 缩放的
            // 1920×1080 屏上逻辑可用区只有 960×540，窗口会顶出屏幕、右侧内容看不见。
            // 这里按主显示器的逻辑可用区收一收，并让 min_inner_size 不超过它。
            let (mut want_w, mut want_h) = (1180.0_f64, 690.0_f64);
            if let Ok(Some(mon)) = app.primary_monitor() {
                let sf = mon.scale_factor();
                let lw = mon.size().width as f64 / sf;
                let lh = mon.size().height as f64 / sf;
                // 给任务栏和窗口圆角留一点余量，同时别小到摆不开两栏。
                want_w = want_w.min(lw - 40.0).max(880.0);
                want_h = want_h.min(lh - 80.0).max(520.0);
            }
            let min_w = want_w.min(1024.0);
            let min_h = want_h.min(620.0);
            // Release 构建里下面那段 devtools 代码会被剥掉，win 就没人用了，
            // 所以显式放行这条"未使用"警告，免得 release 编译每次都刷一行。
            #[allow(unused_variables)]
            let win = match tauri::WebviewWindowBuilder::new(
                app,
                "main",
                tauri::WebviewUrl::App("index.html".into()),
            )
            .title("Portio")
            .inner_size(want_w, want_h)
            .min_inner_size(min_w, min_h)
            .decorations(false)
            // 主题按用户上次选的那一档来：跟随系统就不设（WebView2 才会跟系统），
            // 选了亮/暗就在建窗时就钉住，省得首帧先按系统的画一遍再翻。
            .theme(theme_of_mode(&read_theme_mode(app.handle())))
            // 玻璃预览：底色必须全透明，实色会把系统背板（Mica / Liquid Glass）挡死；
            // CSS 那边的 body 也已经改成透明，两层都不能再铺色。
            .transparent(true)
            .background_color(Color(0, 0, 0, 0))
            .effects(window_glass(&theme))
            .visible(false)
            .center()
            .build()
            {
                Ok(w) => w,
                Err(e) => {
                    // 建窗 / WebView2 失败要把整条错误链落进日志：探针早退归因是靠
                    // 日志尾巴认根因（占用 / panic）的；stderr 在探针里被丢进 DEVNULL，
                    // 这里不记，下一次早退就只剩一个退出码，看不出撞在哪。
                    diag::write_entry(
                        app.handle(),
                        "error",
                        "setup",
                        &format!("窗口 / WebView2 创建失败：{}", error_chain(&e)),
                    );
                    return Err(e.into());
                }
            };
            // 圆角与后续新窗同一遍处理（见 round_corners）
            round_corners(&win, app.handle());
            no_native_context_menu(&win, app.handle());
            // 调试时想开 devtools 就设 PORTIO_DEVTOOLS=1，默认不自动弹，免得挡住窗口截图与演示。
            // 注意 open_devtools 只在 debug 构建里存在，所以用属性宏而不是 cfg! 宏：
            // cfg! 是运行期布尔，Release 编译时这行代码仍然要参与编译，会直接报 E0599。
            #[cfg(debug_assertions)]
            if std::env::var("PORTIO_DEVTOOLS").is_ok() {
                win.open_devtools();
            }
            // 托盘：先读用户上次的选择，再建图标。建失败只记日志——没有托盘时窗口照旧能用，
            // 「关窗口留在托盘」这条偏好也会被关窗回调顺着「没建起来」降级成退出。
            let close_to_tray = tray::read_pref(app.handle());
            app.state::<tray::TrayState>()
                .close_to_tray
                .store(close_to_tray, std::sync::atomic::Ordering::Relaxed);
            match tray::build(app.handle()) {
                Ok(()) => {
                    app.state::<tray::TrayState>()
                        .built
                        .store(true, std::sync::atomic::Ordering::Relaxed);
                    diag::write_entry(
                        app.handle(),
                        "info",
                        "tray",
                        &format!("托盘已就绪（关窗留托盘：{close_to_tray}）"),
                    );
                }
                Err(e) => {
                    diag::write_entry(app.handle(), "warn", "tray", &format!("托盘没建起来：{e}"));
                }
            }
            // 关窗拦截：用户选了「留在托盘」就藏窗口，不退出。托盘那边的「退出 Portio」才真退。
            let handle = app.handle().clone();
            win.on_window_event(move |event| {
                if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                    if tray::intercept_close(&handle) {
                        api.prevent_close();
                    }
                }
                // 主窗真被销毁（没被托盘拦下）时也按「关窗只收自己那批」处理：
                // 还有别的窗口开着时进程不退，主窗的会话不该继续挂在后端当孤儿。
                if let tauri::WindowEvent::Destroyed = event {
                    let h = handle.clone();
                    tauri::async_runtime::spawn(async move {
                        let reg = h.state::<sessions::Registry>();
                        sessions::close_window_sessions(reg.inner(), "main").await;
                    });
                }
            });
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("Portio 启动失败");
}
