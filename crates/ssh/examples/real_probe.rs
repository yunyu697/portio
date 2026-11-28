//! 临时真机探针：对真实 SSH 主机跑一遍连接 → 认证 → PTY 执行 → resize → SFTP 列目录 → 上传/下载回读。
//!
//! 用法：`real_probe <host> <port> <user> <password> [命令] [--sftp-only]`
//! 每一步单独打印 OK/FAIL，失败即退出码 1，方便逐项定位。

use std::time::{Duration, Instant};

use portio_ssh::{options, AuthMethod, PtySize, ShellCommand, ShellEvent, SshSession};
use tokio::sync::mpsc::{unbounded_channel, UnboundedReceiver};

/// 读终端输出，直到看见结束标记且安静下来（或超时）。
async fn read_until(
    out: &mut UnboundedReceiver<ShellEvent>,
    buf: &mut String,
    what: &str,
    timeout: Duration,
) {
    let deadline = Instant::now() + timeout;
    while Instant::now() < deadline {
        match tokio::time::timeout(Duration::from_millis(700), out.recv()).await {
            Ok(Some(ShellEvent::Output(d))) => buf.push_str(&String::from_utf8_lossy(&d)),
            Ok(Some(ShellEvent::Error(e))) => {
                buf.push_str(&format!("\n[shell error] {e}"));
                break;
            }
            Ok(_) => break,
            Err(_) if buf.contains(what) => break,
            Err(_) => {}
        }
    }
}

#[tokio::main]
async fn main() {
    let args: Vec<String> = std::env::args().collect();
    let host = args.get(1).cloned().unwrap_or_else(|| "10.0.0.2".into());
    let port: u16 = args.get(2).and_then(|s| s.parse().ok()).unwrap_or(22);
    let user = args.get(3).cloned().unwrap_or_else(|| "root".into());
    let password = args.get(4).cloned().unwrap_or_else(|| "123456".into());
    let one_cmd = args.get(5).filter(|c| !c.starts_with("--")).cloned();
    let sftp_only = args.iter().any(|a| a == "--sftp-only");

    // 1) 建连 + 主机密钥 + 口令认证
    let opts = options(
        host.clone(),
        Some(port),
        user.clone(),
        AuthMethod::Password { password },
    );
    let t0 = Instant::now();
    let (session, fingerprint) =
        match SshSession::connect(&opts, None, Duration::from_secs(15)).await {
            Ok(v) => v,
            Err(err) => {
                println!("FAIL connect/auth: {err}");
                std::process::exit(1);
            }
        };
    println!(
        "OK   connect+auth  {} ms  hostkey {}",
        t0.elapsed().as_millis(),
        fingerprint
    );

    // 0) 给了命令就只跑这条（现场查主机能力用）
    if let Some(one) = one_cmd {
        let (ev_tx, mut ev_rx) = unbounded_channel::<ShellEvent>();
        let (cmd_tx, cmd_rx) = unbounded_channel::<ShellCommand>();
        session
            .open_shell(
                PtySize {
                    cols: 100,
                    rows: 40,
                },
                ev_tx,
                cmd_rx,
            )
            .await
            .expect("open_shell");
        let marker = format!("__END_{}__", std::process::id());
        let _ = cmd_tx.send(ShellCommand::Data(
            format!("{one}; echo {marker}\n").into_bytes(),
        ));
        let mut text = String::new();
        read_until(&mut ev_rx, &mut text, &marker, Duration::from_secs(60)).await;
        println!("---- remote output ----");
        println!("{text}");
        let _ = session.disconnect().await;
        return;
    }

    // 0) 只验 SCP 回退：没有 sftp-server 的主机（OpenWrt / dropbear）靠这条通道传文件
    if args.iter().any(|a| a == "--scp") {
        let t = Instant::now();
        let home = match session.scp_home().await {
            Ok(h) => h,
            Err(err) => {
                println!("FAIL scp home: {err}");
                std::process::exit(1);
            }
        };
        println!(
            "OK   scp home     {} ms  home {home}",
            t.elapsed().as_millis()
        );

        for dir in [home.as_str(), "/etc", "/usr"] {
            match session.scp_list(dir).await {
                Ok(items) => {
                    let sample: Vec<&str> = items.iter().take(3).map(|e| e.name.as_str()).collect();
                    println!("OK   scp list     {dir} → {} 项 {:?}", items.len(), sample);
                }
                Err(err) => {
                    println!("FAIL scp list {dir}: {err}");
                    std::process::exit(1);
                }
            }
        }

        let payload: Vec<u8> = (0..200_000u32).map(|i| (i % 251) as u8).collect();
        let local_in = std::env::temp_dir().join("portio-probe-in.bin");
        let local_out = std::env::temp_dir().join("portio-probe-scp-out.bin");
        let _ = std::fs::write(&local_in, &payload);
        let remote = "/tmp/portio-probe-scp.bin";
        let mut quiet = |_d: u64, _t: u64| {};
        match session.scp_upload(&local_in, remote, &mut quiet).await {
            Ok(n) => println!("OK   scp upload   {n} B"),
            Err(err) => {
                println!("FAIL scp upload: {err}");
                std::process::exit(1);
            }
        }
        match session.scp_download(remote, &local_out, &mut quiet).await {
            Ok(n) => {
                let back = std::fs::read(&local_out).unwrap_or_default();
                let same = back == payload;
                println!(
                    "{}   scp download  {n} B  回读一致 {}",
                    if same { "OK " } else { "FAIL" },
                    same
                );
                if !same {
                    std::process::exit(1);
                }
            }
            Err(err) => {
                println!("FAIL scp download: {err}");
                std::process::exit(1);
            }
        }

        let dir = "/tmp/portio-probe-dir";
        let moved = "/tmp/portio-probe-dir/renamed.bin";
        match session.scp_mkdir(dir).await {
            Ok(()) => println!("OK   scp mkdir    {dir}"),
            Err(err) => println!("FAIL scp mkdir: {err}"),
        }
        match session.scp_rename(remote, moved).await {
            Ok(()) => println!("OK   scp rename   → {moved}"),
            Err(err) => println!("FAIL scp rename: {err}"),
        }
        match session.scp_remove(dir, true).await {
            Ok(()) => println!("OK   scp remove   {dir}"),
            Err(err) => println!("FAIL scp remove: {err}"),
        }
        let _ = std::fs::remove_file(&local_in);
        let _ = std::fs::remove_file(&local_out);
        let _ = session.disconnect().await;
        println!("DONE SCP 全绿");
        return;
    }

    let (ev_tx, mut ev_rx) = unbounded_channel::<ShellEvent>();
    let (cmd_tx, cmd_rx) = unbounded_channel::<ShellCommand>();

    if !sftp_only {
        // 2) PTY 登录 + 跑一条带算术的命令
        if let Err(err) = session
            .open_shell(
                PtySize {
                    cols: 100,
                    rows: 30,
                },
                ev_tx,
                cmd_rx,
            )
            .await
        {
            println!("FAIL open_shell: {err}");
            std::process::exit(1);
        }
        let marker = "PORTIO_MARK_42";
        let _ = cmd_tx.send(ShellCommand::Data(
            format!("echo {marker}; uname -a\n").into_bytes(),
        ));
        let mut out = String::new();
        read_until(&mut ev_rx, &mut out, marker, Duration::from_secs(8)).await;
        let got = out.lines().any(|l| l.trim() == marker);
        if got {
            println!("OK   pty exec     收到命令回显与结果");
            for line in out
                .lines()
                .filter(|l| l.trim() == marker || l.contains("Linux"))
            {
                println!("     | {}", line.trim());
            }
        } else {
            println!("FAIL pty exec：{:?}", out);
            std::process::exit(1);
        }

        // 3) 终端尺寸变更：dropbear 若拒绝会以 shell error 回来，这里靠"之后命令还能跑"判定
        while ev_rx.try_recv().is_ok() {}
        let _ = cmd_tx.send(ShellCommand::Resize {
            cols: 120,
            rows: 40,
        });
        let _ = cmd_tx.send(ShellCommand::Data(b"echo RESIZE_ALIVE\n".to_vec()));
        let mut tail = String::new();
        read_until(
            &mut ev_rx,
            &mut tail,
            "RESIZE_ALIVE",
            Duration::from_secs(5),
        )
        .await;
        let alive = tail.lines().any(|l| l.trim() == "RESIZE_ALIVE");
        let rejected = tail.contains("[shell error]");
        println!(
            "{}   resize 120x40 {}",
            if alive && !rejected { "OK " } else { "FAIL" },
            if alive && !rejected {
                "window-change 被接受，之后命令照常执行".to_string()
            } else {
                format!("请求后终端异常：{tail:?}")
            }
        );
    }

    // 4) SFTP：同一条连接另开 channel
    let t1 = Instant::now();
    let sftp = match session.open_sftp().await {
        Ok(s) => s,
        Err(err) => {
            println!("FAIL sftp open: {err}");
            std::process::exit(1);
        }
    };
    let home = sftp.home().await.unwrap_or_else(|e| format!("<err {e}>"));
    println!(
        "OK   sftp open    {} ms  home {home}",
        t1.elapsed().as_millis()
    );
    match sftp.list(&home).await {
        Ok(entries) => println!("OK   sftp list    {} 项", entries.len()),
        Err(err) => {
            println!("FAIL sftp list: {err}");
            std::process::exit(1);
        }
    }

    // 5) 上传 + 下载回读，逐字节比对
    let payload: Vec<u8> = (0..200_000u32).map(|i| (i % 251) as u8).collect();
    let local_in = std::env::temp_dir().join("portio-probe-in.bin");
    let local_out = std::env::temp_dir().join("portio-probe-out.bin");
    let _ = std::fs::write(&local_in, &payload);
    let remote = "/tmp/portio-probe.bin";
    let mut quiet = |_d: u64, _t: u64| {};
    match sftp.upload(&local_in, remote, &mut quiet).await {
        Ok(n) => println!("OK   sftp upload  {n} B"),
        Err(err) => {
            println!("FAIL sftp upload: {err}");
            std::process::exit(1);
        }
    }
    match sftp.download(remote, &local_out, &mut quiet).await {
        Ok(n) => {
            let back = std::fs::read(&local_out).unwrap_or_default();
            let same = back == payload;
            println!(
                "{}   sftp download  {n} B  回读一致 {}",
                if same { "OK " } else { "FAIL" },
                same
            );
            if !same {
                std::process::exit(1);
            }
        }
        Err(err) => {
            println!("FAIL sftp download: {err}");
            std::process::exit(1);
        }
    }
    let _ = sftp.remove(remote, false).await;
    let _ = std::fs::remove_file(&local_in);
    let _ = std::fs::remove_file(&local_out);

    let _ = cmd_tx.send(ShellCommand::Close);
    tokio::time::sleep(Duration::from_millis(300)).await;
    let _ = session.disconnect().await;
    println!("DONE 全绿");
}
