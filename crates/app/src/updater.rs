//! 应用内更新器：外链跳转、多镜像下载、SHA256 校验、安装与定位安装包。
//!
//! 版本发现仍由前端读 GitHub Release API 完成；这里只接受已经由前端解析出的
//! 单个资产（URL 列表、大小、SHA256、文件名）。每一个镜像下载到的内容都必须
//! 与 GitHub Release 资产声明的 `digest`/`size` 完全一致，否则换下一个镜像，
//! 绝不安装来路不明的包。

use futures_util::StreamExt;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::io::Read;
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use std::time::{Duration, Instant};
use tauri::ipc::Channel;
use tauri::{AppHandle, Manager, State};
use tokio::io::AsyncWriteExt;

/// 只允许从这些主机下载更新包。镜像前缀由前端按最新 Release 资产动态拼接，
/// 这里按主机白名单兜底，避免被改成任意地址。
const DOWNLOAD_HOSTS: &[&str] = &[
    "github.com",
    "gh-proxy.com",
    "ghproxy.net",
    "ghfast.top",
    "mirror.ghproxy.com",
];

const MAX_FILE_NAME: usize = 160;

/// 一次下载请求。`file_name` 只能是不带路径分隔符的单段文件名。
#[derive(Clone, Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct DownloadRequest {
    pub urls: Vec<String>,
    pub sha256: String,
    pub size: u64,
    pub file_name: String,
}

/// 已校验完成的下载结果。安装与定位目录都只认这一份状态。
#[derive(Clone, Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Downloaded {
    pub path: String,
    pub sha256: String,
    pub size: u64,
    pub file_name: String,
}

#[derive(Default)]
pub struct UpdateState {
    downloaded: Mutex<Option<Downloaded>>,
    busy: tokio::sync::Mutex<()>,
}

#[derive(Clone, Debug, Serialize)]
#[serde(tag = "kind", rename_all = "camelCase")]
pub enum UpdateEvent {
    Source {
        name: String,
        url: String,
        index: usize,
        total: usize,
    },
    Progress {
        received: u64,
        total: u64,
    },
    Verifying {
        path: String,
    },
    Done {
        path: String,
        sha256: String,
        size: u64,
    },
}

/// 校验链接：必须是 https、带主机名；拒绝 `file://`、`javascript:`、空主机。
fn validate_url(url: &str) -> Result<(), String> {
    let lower = url.trim().to_ascii_lowercase();
    let rest = lower
        .strip_prefix("https://")
        .ok_or_else(|| "只允许打开 https 链接".to_string())?;
    let host = rest.split('/').next().unwrap_or("");
    if host.is_empty() || host.contains(' ') {
        return Err("链接缺少主机名".to_string());
    }
    Ok(())
}

fn validate_download_url(url: &str) -> Result<reqwest::Url, String> {
    let parsed = reqwest::Url::parse(url.trim()).map_err(|e| format!("下载链接无效：{e}"))?;
    if parsed.scheme() != "https" {
        return Err("更新包只允许 https 下载".to_string());
    }
    let host = parsed
        .host_str()
        .ok_or_else(|| "下载链接缺少主机名".to_string())?
        .to_ascii_lowercase();
    if !DOWNLOAD_HOSTS.contains(&host.as_str()) {
        return Err(format!("不允许的下载主机：{host}"));
    }
    Ok(parsed)
}

fn normalize_sha256(value: &str) -> Result<String, String> {
    let v = value.trim().to_ascii_lowercase();
    let hex = v.strip_prefix("sha256:").unwrap_or(&v);
    if hex.len() == 64 && hex.bytes().all(|b| b.is_ascii_hexdigit()) {
        Ok(hex.to_string())
    } else {
        Err("发布资产没有提供可用的 SHA256".to_string())
    }
}

fn validate_file_name(name: &str) -> Result<(), String> {
    if name.is_empty() || name.len() > MAX_FILE_NAME {
        return Err("更新包文件名长度不合法".to_string());
    }
    if name == "." || name == ".." || name.starts_with('.') {
        return Err("更新包文件名不合法".to_string());
    }
    if name.chars().any(|c| {
        c.is_control() || matches!(c, '/' | '\\' | ':' | '*' | '?' | '"' | '<' | '>' | '|')
    }) {
        return Err("更新包文件名不能包含路径分隔符或非法字符".to_string());
    }
    let lower = name.to_ascii_lowercase();
    let ok = cfg!(target_os = "windows") && lower.ends_with(".exe")
        || cfg!(target_os = "macos") && lower.ends_with(".dmg")
        || cfg!(all(unix, not(target_os = "macos")))
            && (lower.ends_with(".appimage") || lower.ends_with(".deb"));
    if !ok {
        return Err("更新包文件名与当前平台不匹配".to_string());
    }
    Ok(())
}

fn downloads_dir(app: &AppHandle) -> Result<PathBuf, String> {
    if let Ok(dir) = app.path().download_dir() {
        return Ok(dir);
    }
    let home = std::env::var_os("USERPROFILE")
        .or_else(|| std::env::var_os("HOME"))
        .ok_or_else(|| "找不到系统下载目录".to_string())?;
    Ok(PathBuf::from(home).join("Downloads"))
}

async fn sha256_file(path: &Path) -> Result<String, String> {
    let path = path.to_path_buf();
    tauri::async_runtime::spawn_blocking(move || sha256_file_sync(&path))
        .await
        .map_err(|e| format!("校验任务失败：{e}"))?
}

fn sha256_file_sync(path: &Path) -> Result<String, String> {
    let file = std::fs::File::open(path).map_err(|e| format!("打开更新包失败：{e}"))?;
    let mut reader = std::io::BufReader::with_capacity(1024 * 256, file);
    let mut hasher = Sha256::new();
    let mut buf = [0u8; 1024 * 64];
    loop {
        let n = reader
            .read(&mut buf)
            .map_err(|e| format!("读取更新包失败：{e}"))?;
        if n == 0 {
            break;
        }
        hasher.update(&buf[..n]);
    }
    Ok(format!("{:x}", hasher.finalize()))
}

#[derive(Clone, Copy)]
struct Reporter<'a>(Option<&'a Channel<UpdateEvent>>);

impl Reporter<'_> {
    fn emit(&self, event: UpdateEvent) {
        if let Some(ch) = self.0 {
            let _ = ch.send(event);
        }
    }
}

async fn download_one(
    client: &reqwest::Client,
    url: &str,
    part: &Path,
    expected_size: u64,
    reporter: Reporter<'_>,
) -> Result<(), String> {
    let resp = client
        .get(url)
        .send()
        .await
        .map_err(|e| format!("请求失败：{e}"))?;
    if !resp.status().is_success() {
        return Err(format!("镜像返回 HTTP {}", resp.status()));
    }
    if let Some(len) = resp.content_length() {
        if len != expected_size {
            return Err(format!("镜像文件大小不符：{len} ≠ {expected_size}"));
        }
    }

    let mut file = tokio::fs::File::create(part)
        .await
        .map_err(|e| format!("创建临时文件失败：{e}"))?;
    let mut stream = resp.bytes_stream();
    let mut received: u64 = 0;
    let mut last_emit = Instant::now() - Duration::from_secs(1);
    while let Some(chunk) = stream.next().await {
        let bytes = chunk.map_err(|e| format!("下载中断：{e}"))?;
        received = received.saturating_add(bytes.len() as u64);
        if received > expected_size {
            return Err("镜像返回的内容超过发布资产大小".to_string());
        }
        file.write_all(&bytes)
            .await
            .map_err(|e| format!("写入更新包失败：{e}"))?;
        if last_emit.elapsed() >= Duration::from_millis(120) {
            last_emit = Instant::now();
            reporter.emit(UpdateEvent::Progress {
                received,
                total: expected_size,
            });
        }
    }
    reporter.emit(UpdateEvent::Progress {
        received,
        total: expected_size,
    });
    file.flush()
        .await
        .map_err(|e| format!("写入更新包失败：{e}"))?;
    drop(file);
    if received != expected_size {
        return Err(format!("下载不完整：{received} ≠ {expected_size}"));
    }
    Ok(())
}

async fn download_verified(
    urls: &[String],
    path: &Path,
    expected_size: u64,
    expected_sha: &str,
    reporter: Reporter<'_>,
) -> Result<(), String> {
    let part = path.with_file_name(format!(
        "{}.part",
        path.file_name()
            .and_then(|n| n.to_str())
            .ok_or_else(|| "更新包文件名无效".to_string())?
    ));
    let client = reqwest::Client::builder()
        .user_agent(format!("Portio-Updater/{}", env!("CARGO_PKG_VERSION")))
        .connect_timeout(Duration::from_secs(15))
        .read_timeout(Duration::from_secs(30))
        .timeout(Duration::from_secs(15 * 60))
        .build()
        .map_err(|e| format!("初始化下载器失败：{e}"))?;

    let mut errors = Vec::new();
    let total = urls.len();
    for (index, raw) in urls.iter().enumerate() {
        let parsed = match validate_download_url(raw) {
            Ok(url) => url,
            Err(e) => {
                errors.push(e);
                continue;
            }
        };
        let name = parsed.host_str().unwrap_or("镜像").to_string();
        reporter.emit(UpdateEvent::Source {
            name: name.clone(),
            url: raw.clone(),
            index,
            total,
        });
        let _ = std::fs::remove_file(&part);
        match download_one(&client, raw, &part, expected_size, reporter).await {
            Ok(()) => {
                reporter.emit(UpdateEvent::Verifying {
                    path: path.to_string_lossy().into_owned(),
                });
                let actual = match sha256_file(&part).await {
                    Ok(v) => v,
                    Err(e) => {
                        let _ = std::fs::remove_file(&part);
                        errors.push(format!("{name}：{e}"));
                        continue;
                    }
                };
                if actual != expected_sha {
                    let _ = std::fs::remove_file(&part);
                    errors.push(format!("{name}：SHA256 与发布资产不符"));
                    continue;
                }
                if path.exists() {
                    let _ = std::fs::remove_file(path);
                }
                std::fs::rename(&part, path).map_err(|e| format!("保存更新包失败：{e}"))?;
                return Ok(());
            }
            Err(e) => {
                let _ = std::fs::remove_file(&part);
                errors.push(format!("{name}：{e}"));
            }
        }
    }
    Err(format!("所有下载通道都失败：{}", errors.join("；")))
}

/// 按镜像顺序下载最新资产，任一镜像内容必须与 `sha256`/`size` 完全一致。
#[tauri::command]
pub async fn update_download(
    app: AppHandle,
    state: State<'_, UpdateState>,
    req: DownloadRequest,
    on_event: Channel<UpdateEvent>,
) -> Result<Downloaded, String> {
    let _guard = state
        .busy
        .try_lock()
        .map_err(|_| "已有更新包正在下载".to_string())?;
    let sha = normalize_sha256(&req.sha256)?;
    if req.size == 0 {
        return Err("发布资产大小无效".to_string());
    }
    validate_file_name(&req.file_name)?;
    if req.urls.is_empty() {
        return Err("没有可用的下载通道".to_string());
    }

    let dir = downloads_dir(&app)?;
    std::fs::create_dir_all(&dir).map_err(|e| format!("创建下载目录失败：{e}"))?;
    let path = dir.join(&req.file_name);

    // 同一个版本的包已经在下载目录里，且哈希一致：直接复用，不重复下载。
    if path.is_file()
        && std::fs::metadata(&path).map(|m| m.len()).ok() == Some(req.size)
        && sha256_file(&path).await? == sha
    {
        let done = Downloaded {
            path: path.to_string_lossy().into_owned(),
            sha256: sha,
            size: req.size,
            file_name: req.file_name,
        };
        *state
            .downloaded
            .lock()
            .map_err(|_| "更新状态锁失败".to_string())? = Some(done.clone());
        let _ = on_event.send(UpdateEvent::Done {
            path: done.path.clone(),
            sha256: done.sha256.clone(),
            size: done.size,
        });
        return Ok(done);
    }

    download_verified(&req.urls, &path, req.size, &sha, Reporter(Some(&on_event))).await?;
    let done = Downloaded {
        path: path.to_string_lossy().into_owned(),
        sha256: sha.clone(),
        size: req.size,
        file_name: req.file_name.clone(),
    };
    *state
        .downloaded
        .lock()
        .map_err(|_| "更新状态锁失败".to_string())? = Some(done.clone());
    let _ = on_event.send(UpdateEvent::Done {
        path: done.path.clone(),
        sha256: done.sha256.clone(),
        size: done.size,
    });
    Ok(done)
}

/// 安装已校验的更新包。`mode` 为 `auto` 时走平台静默安装（Windows 下 `/S /R`），
/// `manual` 时只把安装程序打开给用户。两种方式都会先退出当前进程。
#[tauri::command]
pub async fn update_install(
    app: AppHandle,
    state: State<'_, UpdateState>,
    mode: String,
) -> Result<(), String> {
    let done = state
        .downloaded
        .lock()
        .map_err(|_| "更新状态锁失败".to_string())?
        .clone()
        .ok_or_else(|| "还没有下载完成的更新包".to_string())?;
    let path = PathBuf::from(&done.path);
    if !path.is_file() {
        return Err("更新包已不在下载目录，请重新下载".to_string());
    }
    let dir = downloads_dir(&app)?;
    if path.parent() != Some(dir.as_path()) {
        return Err("更新包不在系统下载目录，拒绝执行".to_string());
    }
    validate_file_name(&done.file_name)?;
    if sha256_file(&path).await? != done.sha256 {
        return Err("更新包校验失败，已拒绝安装".to_string());
    }
    launch_installer(&app, &path, mode == "auto")?;
    Ok(())
}

/// 在文件管理器里定位到已经下载的更新包。
#[tauri::command]
pub fn update_reveal(state: State<'_, UpdateState>) -> Result<(), String> {
    let done = state
        .downloaded
        .lock()
        .map_err(|_| "更新状态锁失败".to_string())?
        .clone()
        .ok_or_else(|| "还没有下载完成的更新包".to_string())?;
    let path = PathBuf::from(&done.path);
    if !path.is_file() {
        return Err("更新包已不在下载目录".to_string());
    }
    reveal_path(&path)
}

fn launch_installer(app: &AppHandle, path: &Path, auto: bool) -> Result<(), String> {
    #[cfg(target_os = "windows")]
    {
        let mut cmd = std::process::Command::new(path);
        if auto {
            // 不把重启交给 NSIS：静默安装（/S）没有结束页，/R 起不起来全看安装器心情。
            // 重启由下面那个独立的看门进程负责，装完再拉新版本。
            cmd.args(["/S", "/UPDATE"]);
        }
        let child = cmd.spawn().map_err(|e| format!("启动安装程序失败：{e}"))?;
        if auto {
            relaunch_after_install(child.id());
        }
    }
    #[cfg(target_os = "macos")]
    {
        let _ = auto;
        std::process::Command::new("open")
            .arg(path)
            .spawn()
            .map_err(|e| format!("打开安装包失败：{e}"))?;
    }
    #[cfg(all(unix, not(target_os = "macos")))]
    {
        let _ = auto;
        std::process::Command::new("xdg-open")
            .arg(path)
            .spawn()
            .map_err(|e| format!("打开安装包失败：{e}"))?;
    }

    // 安装程序已经起来后退出自身，把文件锁和进程让给安装器。
    let app = app.clone();
    std::thread::spawn(move || {
        std::thread::sleep(Duration::from_millis(if auto { 800 } else { 300 }));
        app.exit(0);
    });
    Ok(())
}

/// 静默安装开始后，本进程 800ms 就退了——没人替用户点「运行」。
/// 起一个独立进程等安装器把文件换完，再按原路径拉起新版本；
/// 它必须在本进程之外（进程一退，进程内的线程跟着没了）。
#[cfg(target_os = "windows")]
fn relaunch_after_install(installer_pid: u32) {
    let exe = match std::env::current_exe() {
        Ok(p) => p,
        Err(_) => return,
    };
    // PowerShell 单引号串里，路径里的 ' 要写成 ''。
    let quoted = exe.to_string_lossy().replace('\'', "''");
    // 等安装器退出再拉；十分钟还没退（卡在报错框）就不拉了，别和安装器抢同一个 exe。
    let script = format!(
        "$p = Get-Process -Id {installer_pid} -ErrorAction SilentlyContinue; \
         if ($p) {{ try {{ Wait-Process -Id {installer_pid} -Timeout 600 -ErrorAction Stop }} catch {{ exit }} }}; \
         Start-Sleep -Milliseconds 1200; \
         Start-Process -FilePath '{quoted}'"
    );
    let _ = std::process::Command::new("powershell")
        .args([
            "-NoProfile",
            "-NonInteractive",
            "-WindowStyle",
            "Hidden",
            "-Command",
            &script,
        ])
        .spawn();
}

fn reveal_path(path: &Path) -> Result<(), String> {
    #[cfg(target_os = "windows")]
    {
        std::process::Command::new("explorer.exe")
            .arg("/select,")
            .arg(path)
            .spawn()
            .map_err(|e| format!("打开下载目录失败：{e}"))?;
    }
    #[cfg(target_os = "macos")]
    {
        std::process::Command::new("open")
            .arg("-R")
            .arg(path)
            .spawn()
            .map_err(|e| format!("打开下载目录失败：{e}"))?;
    }
    #[cfg(all(unix, not(target_os = "macos")))]
    {
        let dir = path.parent().unwrap_or(path);
        std::process::Command::new("xdg-open")
            .arg(dir)
            .spawn()
            .map_err(|e| format!("打开下载目录失败：{e}"))?;
    }
    Ok(())
}

#[cfg(target_os = "windows")]
fn open_command(url: &str) -> std::process::Command {
    let mut cmd = std::process::Command::new("cmd");
    // `start` 的第一个带引号参数会被当成窗口标题，所以先塞一个空标题占位。
    cmd.args(["/C", "start", "", url]);
    cmd
}

#[cfg(target_os = "macos")]
fn open_command(url: &str) -> std::process::Command {
    let mut cmd = std::process::Command::new("open");
    cmd.arg(url);
    cmd
}

#[cfg(all(unix, not(target_os = "macos")))]
fn open_command(url: &str) -> std::process::Command {
    let mut cmd = std::process::Command::new("xdg-open");
    cmd.arg(url);
    cmd
}

/// 在系统默认浏览器里打开一个外部 https 链接。
#[tauri::command]
pub fn open_external(url: String) -> Result<(), String> {
    validate_url(&url)?;
    open_command(&url)
        .spawn()
        .map_err(|e| format!("打开浏览器失败：{e}"))?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_https_with_host_allowed() {
        assert!(validate_url("https://github.com/yunyu697/portio").is_ok());
        assert!(validate_url("https://github.com").is_ok());
        assert!(validate_url("http://github.com/x").is_err());
        assert!(validate_url("file:///C:/x").is_err());
        assert!(validate_url("javascript:alert(1)").is_err());
        assert!(validate_url("https://").is_err());
        assert!(validate_url("").is_err());
    }

    #[test]
    fn download_hosts_are_pinned() {
        assert!(validate_download_url(
            "https://gh-proxy.com/https://github.com/yunyu697/portio/releases/download/v1/x.exe"
        )
        .is_ok());
        assert!(validate_download_url("https://evil.example/x.exe").is_err());
        assert!(validate_download_url("http://ghproxy.net/x.exe").is_err());
    }

    #[test]
    fn sha256_accepts_digest_prefix_only() {
        let hex = "4c995b250b833eb61a93f272181270f3867c72896b5ff976201c3fe91edbaa76";
        assert_eq!(
            normalize_sha256(&format!("sha256:{hex}")).unwrap(),
            hex.to_string()
        );
        assert_eq!(normalize_sha256(hex).unwrap(), hex);
        assert!(normalize_sha256("sha256:xyz").is_err());
    }

    #[test]
    fn file_name_rejects_paths() {
        assert!(validate_file_name(sample_asset_name()).is_ok());
        assert!(validate_file_name("../Portio.exe").is_err());
        assert!(validate_file_name("sub\\Portio.exe").is_err());
        assert!(validate_file_name("Portio.txt").is_err());
    }

    fn sample_asset_name() -> &'static str {
        if cfg!(target_os = "windows") {
            "Portio_1.1.2-RC9_x64-setup.exe"
        } else if cfg!(target_os = "macos") {
            "Portio_1.1.2-RC9_universal.dmg"
        } else {
            "Portio_1.1.2-RC9_amd64.AppImage"
        }
    }

    #[test]
    #[ignore = "访问真实 GitHub Release，手动执行"]
    fn real_rc9_download_matches_digest() {
        let sha = "4c995b250b833eb61a93f272181270f3867c72896b5ff976201c3fe91edbaa76";
        let size = 3_820_931u64;
        let base = "https://github.com/yunyu697/portio/releases/download/v1.1.2-RC9/Portio_1.1.2-RC9_x64-setup.exe";
        let urls = vec![
            format!("https://gh-proxy.com/{base}"),
            format!("https://ghproxy.net/{base}"),
            base.to_string(),
        ];
        let path = std::env::temp_dir().join("portio-rc9-update-download-test.exe");
        let _ = std::fs::remove_file(&path);
        tauri::async_runtime::block_on(download_verified(&urls, &path, size, sha, Reporter(None)))
            .expect("镜像下载应成功并通过 SHA256 校验");
        assert_eq!(std::fs::metadata(&path).unwrap().len(), size);
        assert_eq!(sha256_file_sync(&path).unwrap(), sha);
        let _ = std::fs::remove_file(&path);
    }
}
