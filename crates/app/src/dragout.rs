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
