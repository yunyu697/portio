//! 测试用的小口子：只给 e2e 用，界面上没有入口，也不读用户配置。
//!
//! 分片字节数必须在同一份二进制里能换：128 KB 与 256 KB 在高 RTT 下差多少，
//! 只有同一份 exe 在两个档位各跑一遍才量得准；重编两次会把构建噪声混进吞吐结果。
//! 所以单开一个命令，而不是把它做成传输的常规参数——它不是用户可以选的东西。

/// 设置分片字节数（0 = 恢复默认 256 KB），返回生效后的值。
#[tauri::command]
pub fn test_chunk_set(bytes: usize) -> usize {
    portio_ssh::sftp::set_chunk_size(bytes)
}

/// 读当前生效的分片字节数。
#[tauri::command]
pub fn test_chunk_get() -> usize {
    portio_ssh::sftp::chunk_size()
}

/// 设置同时在飞的读片数（0 = 恢复默认 3），返回生效后的值。
///
/// 和分片那个口同理：串行与流水线在同一个 RTT 下差多少，只有同一份二进制各跑一遍才量得准。
#[tauri::command]
pub fn test_prefetch_set(depth: usize) -> usize {
    portio_ssh::sftp::set_prefetch_depth(depth)
}

/// 读当前生效的读前取深度。
#[tauri::command]
pub fn test_prefetch_get() -> usize {
    portio_ssh::sftp::prefetch_depth()
}

/// 强制「移动」走「复制 + 删源」那条分支（跨盘才会走到它），返回生效后的值。
///
/// 同盘的 rename 永远成功：不打开这个口，复制分支在自动化里一次也跑不到。
#[tauri::command]
pub fn test_move_force_copy(on: bool) -> bool {
    portio_ssh::sftp::set_force_copy(on)
}
