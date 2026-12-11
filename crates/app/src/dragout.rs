// 拖出到资源管理器：WebView2 的 HTML5 drag 只带文本 / URL，带不出真实文件。
// 桌面端改成在 Rust 侧起一次 OLE 拖源，让 Explorer 直接拿到本机文件路径。
use std::path::PathBuf;
#[cfg(any(target_os = "windows", target_os = "macos"))]
use std::sync::mpsc;
#[cfg(any(target_os = "windows", target_os = "macos"))]
use std::time::Duration;

const DRAG_ICON: &[u8] = include_bytes!("../icons/32x32.png");

#[tauri::command]
pub async fn drag_out(window: tauri::Window, paths: Vec<String>) -> Result<String, String> {
    let files: Vec<PathBuf> = paths
        .into_iter()
        .filter(|p| !p.trim().is_empty())
        .map(PathBuf::from)
        .collect();
    if files.is_empty() {
        return Err("没有可拖出的文件".into());
    }
    for path in &files {
        if !path.is_absolute() {
            return Err(format!("拖出的路径必须是绝对路径：{}", path.display()));
        }
        if !path.exists() {
            return Err(format!("文件已不存在：{}", path.display()));
        }
    }

    #[cfg(any(target_os = "windows", target_os = "macos"))]
    {
        let joined = tauri::async_runtime::spawn_blocking(move || {
            // OLE 的初始化是线程级的，而且 drag crate 只用 Once 记第一次；
            // spawn_blocking 每次可能换线程，所以这里每次都补一次。
            #[cfg(windows)]
            unsafe {
                use windows_sys::Win32::UI::Input::KeyboardAndMouse::{
                    GetAsyncKeyState, VK_LBUTTON,
                };
                // 远端文件要先把临时文件落盘，用户可能已经松手；这时不能再起拖源，
                // 否则 DoDragDrop 会立刻在光标处当作一次投放。
                if (GetAsyncKeyState(VK_LBUTTON as i32) as u16 & 0x8000) == 0 {
                    return Err("鼠标已松开，已取消拖出".into());
                }
                windows_sys::Win32::System::Ole::OleInitialize(std::ptr::null_mut());
            }
            let (tx, rx) = mpsc::channel();
            let cb_tx = tx.clone();
            let started = drag::start_drag(
                &window,
                drag::DragItem::Files(files),
                drag::Image::Raw(DRAG_ICON.to_vec()),
                move |result, _| {
                    let _ = cb_tx.send(result);
                },
                drag::Options::default(),
            );
            if let Err(err) = started {
                return Err(err.to_string());
            }
            rx.recv_timeout(Duration::from_secs(120))
                .map_err(|_| "拖拽超时".to_string())
        })
        .await
        .map_err(|err| err.to_string())?;
        joined.map(|result| match result {
            drag::DragResult::Dropped => "dropped".to_string(),
            drag::DragResult::Cancel => "cancel".to_string(),
        })
    }

    #[cfg(not(any(target_os = "windows", target_os = "macos")))]
    {
        let _ = window;
        let _ = DRAG_ICON;
        Err("当前平台暂不支持拖出到文件管理器".into())
    }
}

/// 远端目录/大文件没赶上用户松手时，把临时落地目录打开，让用户直接拖进去。
#[tauri::command]
pub fn reveal_path(path: String) -> Result<(), String> {
    let p = PathBuf::from(path.trim());
    if !p.is_absolute() {
        return Err("要显示的路径必须是绝对路径".into());
    }
    if !p.exists() {
        return Err(format!("路径已不存在：{}", p.display()));
    }
    // 统一「在父目录里选中这一项」：单个目录也能直接拖走，多个项目时兄弟文件也都看得见。
    // 以前目录会直接进到目录里，选中的是内容而不是目录本身，和资源管理器里的拖拽习惯相反。
    let spawned = {
        #[cfg(target_os = "windows")]
        {
            let mut arg = std::ffi::OsString::from("/select,");
            arg.push(&p);
            std::process::Command::new("explorer").arg(arg).spawn()
        }
        #[cfg(target_os = "macos")]
        {
            std::process::Command::new("open").arg("-R").arg(&p).spawn()
        }
        #[cfg(all(unix, not(target_os = "macos")))]
        {
            std::process::Command::new("xdg-open")
                .arg(p.parent().unwrap_or(&p))
                .spawn()
        }
    };
    spawned.map_err(|e| format!("打开临时目录失败：{e}"))?;
    Ok(())
}

/// 用系统默认程序打开一个本地文件。媒体直放走这里：本机文件直接开，
/// 远端文件先经 `media_cache_path` 落到缓存再开。
///
/// 只认绝对路径且必须存在；Windows 上 `start` 的第一个参数是窗口标题，
/// 必须给空占位，否则带空格的路径会被当成标题、真正要打开的文件反而丢了。
#[tauri::command]
pub fn file_open(path: String) -> Result<(), String> {
    let p = PathBuf::from(path.trim());
    if !p.is_absolute() {
        return Err("要打开的路径必须是绝对路径".into());
    }
    if !p.is_file() {
        return Err(format!("文件已不存在：{}", p.display()));
    }
    let spawned = {
        #[cfg(target_os = "windows")]
        {
            std::process::Command::new("cmd")
                .args(["/C", "start", ""])
                .arg(&p)
                .spawn()
        }
        #[cfg(target_os = "macos")]
        {
            std::process::Command::new("open").arg(&p).spawn()
        }
        #[cfg(all(unix, not(target_os = "macos")))]
        {
            std::process::Command::new("xdg-open").arg(&p).spawn()
        }
    };
    spawned.map_err(|e| format!("打开文件失败：{e}"))?;
    Ok(())
}
