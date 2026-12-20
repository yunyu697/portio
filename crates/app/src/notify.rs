//! 事件出应用：把「传完了 / 更新就绪 / 重连放弃」这类事推到系统通知里。
//!
//! 只做一件事：前端决定「该不该发、发什么」，这里负责真的发出去，并留一份最近一次的内容
//! 给测试口读。通知失败（系统关掉了通知、没装开始菜单快捷方式）只记一行日志，不回错——
//! 它是旁路，不该让主流程红。

use std::sync::Mutex;
use tauri::AppHandle;
use tauri_plugin_notification::NotificationExt;

/// 最近一次真的发出去的通知，测试口用它验证「前端确实叫了这一声」。
#[derive(Default)]
pub struct NotifyState(pub Mutex<Option<LastNote>>);

#[derive(Clone, serde::Serialize)]
pub struct LastNote {
    pub title: String,
    pub body: String,
    pub tag: String,
    /// 系统那边收下了没有。`false` 时 `why` 里有原因。
    pub shown: bool,
    pub why: String,
}

/// 发一条系统通知，并记下内容。
///
/// 前端只在「窗口不在前面」时才调它；这里不再判一次，免得两处判据打架。
#[tauri::command]
pub fn notify_show(
    app: AppHandle,
    state: tauri::State<'_, NotifyState>,
    title: String,
    body: String,
    tag: Option<String>,
) -> LastNote {
    let tag = tag.unwrap_or_default();
    let (shown, why) = match app
        .notification()
        .builder()
        .title(title.clone())
        .body(body.clone())
        .show()
    {
        Ok(()) => (true, String::new()),
        Err(e) => (false, e.to_string()),
    };
    if !shown {
        crate::diag::write_entry(
            &app,
            "warn",
            "notify",
            &format!("通知没发出去（{tag}）：{why}"),
        );
    }
    let note = LastNote {
        title,
        body,
        tag,
        shown,
        why,
    };
    if let Ok(mut g) = state.0.lock() {
        *g = Some(note.clone());
    }
    note
}

/// 测试口：读最近一次通知。没发过就是 `null`。
#[tauri::command]
pub fn notify_last(state: tauri::State<'_, NotifyState>) -> Option<LastNote> {
    state.0.lock().ok().and_then(|g| g.clone())
}

/// 测试口：清掉记录，免得上一组的通知让下一组断言假通过。
#[tauri::command]
pub fn notify_clear(state: tauri::State<'_, NotifyState>) {
    if let Ok(mut g) = state.0.lock() {
        *g = None;
    }
}
