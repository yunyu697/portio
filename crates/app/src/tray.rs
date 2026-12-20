//! 托盘常驻：「关窗口不退出」这件事得有地方落地。
//!
//! 托盘是唯一出口——没有它，把窗口藏起来就等于失联。所以这里同时管两件事：
//! 建托盘（菜单两项：显示 / 退出），以及记录「关窗口是退出还是留在托盘」这条偏好。
//!
//! 偏好落在数据目录的 `close_to_tray.txt`（内容就是 `1` / `0`），启动时读一次进内存；
//! 关窗拦截走的是窗口事件回调，那里拿不到前端，只能读这份内存值。

use std::sync::atomic::{AtomicBool, Ordering};
use tauri::menu::{Menu, MenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Manager};

/// 托盘与关窗偏好的内存态。
#[derive(Default)]
pub struct TrayState {
    /// 托盘真的建起来了没有（建失败也要能说清，别让界面以为一切正常）。
    pub built: AtomicBool,
    /// 关窗口时留在托盘（true）还是退出（false）。
    pub close_to_tray: AtomicBool,
}

fn pref_path(app: &AppHandle) -> Option<std::path::PathBuf> {
    app.path()
        .app_data_dir()
        .ok()
        .map(|d| d.join("close_to_tray.txt"))
}

/// 启动时读一次：文件不存在或读不懂，一律按「关窗口就退出」。
pub fn read_pref(app: &AppHandle) -> bool {
    pref_path(app)
        .and_then(|p| std::fs::read_to_string(p).ok())
        .map(|t| t.trim() == "1")
        .unwrap_or(false)
}

fn write_pref(app: &AppHandle, on: bool) -> Result<(), String> {
    let p = pref_path(app).ok_or_else(|| "拿不到数据目录".to_string())?;
    if let Some(dir) = p.parent() {
        std::fs::create_dir_all(dir).map_err(|e| format!("建目录失败：{e}"))?;
    }
    std::fs::write(&p, if on { "1" } else { "0" }).map_err(|e| format!("写关窗偏好失败：{e}"))
}

/// 把主窗口叫到前面。托盘左键与菜单「显示 Portio」都走这里。
fn show_main(app: &AppHandle) {
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.unminimize();
        let _ = w.show();
        let _ = w.set_focus();
    }
}

/// 建托盘。图标直接编进二进制（32×32 PNG），不额外引资源文件。
pub fn build(app: &AppHandle) -> tauri::Result<()> {
    let show = MenuItem::with_id(app, "show", "显示 Portio", true, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "退出 Portio", true, None::<&str>)?;
    let menu = Menu::with_items(app, &[&show, &quit])?;
    let icon = tauri::image::Image::from_bytes(include_bytes!("../icons/32x32.png"))?;
    TrayIconBuilder::with_id("main")
        .icon(icon)
        .tooltip("Portio")
        .menu(&menu)
        // 左键留给「叫出窗口」，菜单走右键——和大多数常驻应用一致。
        .show_menu_on_left_click(false)
        .on_menu_event(|app, ev| match ev.id.as_ref() {
            "show" => show_main(app),
            "quit" => app.exit(0),
            _ => {}
        })
        .on_tray_icon_event(|tray, ev| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = ev
            {
                show_main(tray.app_handle());
            }
        })
        .build(app)?;
    Ok(())
}

/// 关窗口时该不该拦下来。拦下来就藏窗口。
pub fn intercept_close(app: &AppHandle) -> bool {
    let st = app.state::<TrayState>();
    if !st.close_to_tray.load(Ordering::Relaxed) {
        return false;
    }
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.hide();
    }
    true
}

#[tauri::command]
pub fn tray_pref_get(state: tauri::State<'_, TrayState>) -> bool {
    state.close_to_tray.load(Ordering::Relaxed)
}

#[tauri::command]
pub fn tray_pref_set(
    app: AppHandle,
    state: tauri::State<'_, TrayState>,
    on: bool,
) -> Result<bool, String> {
    write_pref(&app, on)?;
    state.close_to_tray.store(on, Ordering::Relaxed);
    Ok(on)
}

/// 测试口：托盘建起来没有、关窗偏好是什么。
#[derive(serde::Serialize)]
pub struct TrayInfo {
    pub built: bool,
    pub close_to_tray: bool,
}

#[tauri::command]
pub fn tray_state(state: tauri::State<'_, TrayState>) -> TrayInfo {
    TrayInfo {
        built: state.built.load(Ordering::Relaxed),
        close_to_tray: state.close_to_tray.load(Ordering::Relaxed),
    }
}
