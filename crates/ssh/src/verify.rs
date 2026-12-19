//! 传完核对：把远端那份的 sha256 拿回来，和本机算的比。
//!
//! 为什么单开一个模块：这是「传输结果的证据」，和传输本身是两件事——传输成功只说明
//! 字节都交出去了（SFTP 写成功、SCP 收到 ack），不说明落盘的内容就是本机那份。
//! SCP 回退通道尤其如此：它连长度都得自己数。
//!
//! 探针顺序按「服务器上最可能有的」排：GNU coreutils 的 `sha256sum`（Linux）、
//! macOS/BSD 的 `shasum -a 256`、最后 `openssl dgst -sha256`。三条都拿不到就
//! 明确报「没法核对」——不拿一个猜出来的结果冒充核对过。

use std::time::Duration;

use crate::{SshError, SshSession};

/// 等摘要命令的上限。大文件在慢盘上算 sha256 可能几十秒，给足。
const DIGEST_TIMEOUT: Duration = Duration::from_secs(180);

/// 单引号包裹，供远端 shell 使用（`'` 自己换成 `'\''`）。
fn shq(s: &str) -> String {
    format!("'{}'", s.replace('\'', "'\\''"))
}

/// 这东西叫什么、命令长什么样。命令里的占位由调用方拼路径。
pub fn probes() -> &'static [(&'static str, &'static str)] {
    &[
        ("sha256sum", "sha256sum"),
        ("shasum", "shasum -a 256"),
        ("openssl", "openssl dgst -sha256 -r"),
    ]
}

/// 从命令输出里挑出第一段 64 位十六进制。三种工具的输出形状不同：
/// `sha256sum`/`shasum` 是「摘要 + 两空格 + 名字」，`openssl -r` 是「摘要 + 空格 + *名字」。
/// 只认「整段就是 64 位十六进制」的字段，避免把路径里碰巧长得像摘要的片段认成摘要。
pub fn parse_digest(raw: &str) -> Option<String> {
    for line in raw.lines() {
        for field in line.split_whitespace() {
            if field.len() == 64 && field.bytes().all(|b| b.is_ascii_hexdigit()) {
                return Some(field.to_ascii_lowercase());
            }
        }
    }
    None
}

/// 远端摘要：算法名 + 小写十六进制。
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RemoteDigest {
    pub alg: &'static str,
    pub hex: String,
}

impl SshSession {
    /// 问远端要一份文件的 sha256。三条命令按顺序试，第一条给出合法摘要就收。
    ///
    /// 拿不到工具时返回 `SshError::Unverifiable`：调用方据此显示「未核对」而不是
    /// 「不一致」——两者的处置完全不同（前者去装工具或忽略，后者要重传）。
    pub async fn remote_sha256(&self, path: &str) -> Result<RemoteDigest, SshError> {
        let q = shq(path);
        let mut tried = Vec::new();
        for (alg, cmd) in probes() {
            // GNU 的 sha256sum 认 `--`，BusyBox 的不认；先带 `--`（能处理以 - 开头的名字），
            // 不成就退回不带。其余两条没有 `--` 这个概念。
            let tries: Vec<String> = if *alg == "sha256sum" {
                vec![
                    format!("{cmd} -- {q} 2>/dev/null"),
                    format!("{cmd} {q} 2>/dev/null"),
                ]
            } else {
                vec![format!("{cmd} {q} 2>/dev/null")]
            };
            for full in tries {
                match self.exec_collect_within(&full, DIGEST_TIMEOUT).await {
                    Ok((out, _err, code)) => {
                        if code == 0 {
                            if let Some(hex) = parse_digest(&out) {
                                return Ok(RemoteDigest { alg, hex });
                            }
                        }
                        tried.push(format!("{alg} 退出码 {code}"));
                    }
                    Err(_) => tried.push(format!("{alg} 超时")),
                }
            }
        }
        Err(SshError::Unverifiable(tried.join("、")))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const HEX: &str = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855";

    #[test]
    fn reads_gnu_and_bsd_shape() {
        // GNU / BSD：摘要、空白、路径
        assert_eq!(
            parse_digest(&format!("{HEX}  /tmp/a.bin\n")),
            Some(HEX.to_string())
        );
        assert_eq!(
            parse_digest(&format!("{HEX} /tmp/a.bin")),
            Some(HEX.to_string())
        );
    }

    #[test]
    fn reads_openssl_reverse_shape() {
        // openssl dgst -sha256 -r：摘要在前、`*` 加名字在后
        assert_eq!(
            parse_digest(&format!("{HEX} */tmp/a.bin\n")),
            Some(HEX.to_string())
        );
    }

    #[test]
    fn lowercases_upper_hex() {
        let upper = HEX.to_ascii_uppercase();
        assert_eq!(
            parse_digest(&format!("{upper}  x")),
            Some(HEX.to_string()),
            "远端给大写也得按小写比，不然同一份文件会被判成不一致"
        );
    }

    #[test]
    fn rejects_almost_digests() {
        // 63 / 65 位、带非十六进制字符、路径里长得像摘要的片段都不算
        assert_eq!(parse_digest(""), None);
        assert_eq!(parse_digest("sha256sum: /tmp/a.bin: No such file"), None);
        assert_eq!(parse_digest(&format!("{}  x", &HEX[..63])), None);
        assert_eq!(parse_digest(&format!("{}g  x", &HEX[..63])), None);
        assert_eq!(
            parse_digest(&format!("xx{HEX}/backup  x")),
            None,
            "嵌在更长字段里的不算，必须整段就是 64 位"
        );
    }

    #[test]
    fn keeps_first_digest_when_two_files_reported() {
        let other = "0".repeat(64);
        assert_eq!(
            parse_digest(&format!("{HEX}  a\n{other}  b\n")),
            Some(HEX.to_string())
        );
    }
}
