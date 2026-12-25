//! 生成密钥对。
//!
//! 只做本地这一半：挑一个不冲突的文件名、按 OpenSSH 格式写盘、把公钥行返回出去。
//! 部署到远端（往 `authorized_keys` 追加）在 `app` 层用 exec 做——那一半要会话、
//! 要处理"已经在了"和"权限别动"，属于编排，不属于协议。

use std::io::Write;
use std::path::{Path, PathBuf};

use russh::keys::ssh_key::private::{KeypairData, RsaKeypair};
use russh::keys::ssh_key::{Algorithm, HashAlg, LineEnding, PrivateKey};

/// 支持生成的两种钥型。只留这两种：ed25519 是当下默认，rsa-3072 是给只认 RSA 的老系统。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum KeyKind {
    Ed25519,
    Rsa3072,
}

impl KeyKind {
    pub fn parse(raw: &str) -> Option<Self> {
        match raw.trim() {
            "ed25519" => Some(Self::Ed25519),
            "rsa3072" | "rsa-3072" => Some(Self::Rsa3072),
            _ => None,
        }
    }

    pub fn as_str(&self) -> &'static str {
        match self {
            Self::Ed25519 => "ed25519",
            Self::Rsa3072 => "rsa3072",
        }
    }

    /// 默认文件名主干。带 `portio` 后缀是有意的：不跟用户已有的 `id_ed25519` 抢名字。
    fn stem(&self) -> &'static str {
        match self {
            Self::Ed25519 => "id_ed25519_portio",
            Self::Rsa3072 => "id_rsa3072_portio",
        }
    }

    fn bits(&self) -> usize {
        match self {
            Self::Ed25519 => 256,
            Self::Rsa3072 => 3072,
        }
    }
}

/// 生成结果。`public_line` 就是能直接贴进 `authorized_keys` 的那一行（带注释）。
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct KeyFiles {
    pub kind: KeyKind,
    pub private_path: PathBuf,
    pub public_path: PathBuf,
    pub public_line: String,
    pub fingerprint: String,
    pub bits: usize,
}

#[derive(Debug)]
pub enum KeyError {
    /// 本地文件这一层的失败（建目录、写盘、同名排满）。
    Io(String),
    /// 生成或序列化密钥本身的失败。
    Gen(String),
}

impl std::fmt::Display for KeyError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            KeyError::Io(m) | KeyError::Gen(m) => f.write_str(m),
        }
    }
}

impl std::error::Error for KeyError {}

/// 在 `dir` 下生成一把新私钥，绝不覆盖已有文件。
///
/// 同名时往后排 `-2`、`-3`……；私钥与同名 `.pub` 必须同时空着才用这个名字，
/// 否则会出现「私钥是新的、pub 还是旧的」这种最难查的错位。
pub fn generate(kind: KeyKind, comment: &str, dir: &Path) -> Result<KeyFiles, KeyError> {
    std::fs::create_dir_all(dir)
        .map_err(|e| KeyError::Io(format!("无法创建目录 {}：{e}", dir.display())))?;

    let comment = {
        let c = comment.trim();
        if c.is_empty() {
            "portio"
        } else {
            c
        }
    };

    let mut rng = rand::rng();
    let mut key = match kind {
        KeyKind::Ed25519 => PrivateKey::random(&mut rng, Algorithm::Ed25519)
            .map_err(|e| KeyError::Gen(format!("生成 ed25519 密钥失败：{e}")))?,
        KeyKind::Rsa3072 => {
            let pair = RsaKeypair::random(&mut rng, 3072)
                .map_err(|e| KeyError::Gen(format!("生成 rsa-3072 密钥失败：{e}")))?;
            PrivateKey::new(KeypairData::from(pair), "")
                .map_err(|e| KeyError::Gen(format!("组装私钥失败：{e}")))?
        }
    };
    key.set_comment(comment);

    let public_line = key
        .public_key()
        .to_openssh()
        .map_err(|e| KeyError::Gen(format!("导出公钥失败：{e}")))?;
    let fingerprint = key.public_key().fingerprint(HashAlg::Sha256).to_string();
    let pem = key
        .to_openssh(LineEnding::LF)
        .map_err(|e| KeyError::Gen(format!("导出私钥失败：{e}")))?;

    let (private_path, public_path) = pick_names(dir, kind.stem())?;
    write_new(&private_path, pem.as_bytes())?;
    write_new(&public_path, format!("{public_line}\n").as_bytes())?;

    Ok(KeyFiles {
        kind,
        private_path,
        public_path,
        public_line,
        fingerprint,
        bits: kind.bits(),
    })
}

/// 读一把无口令私钥。给「私钥在、同名 `.pub` 不在」时现导公钥用。
pub fn load_private(path: &Path) -> Result<PrivateKey, KeyError> {
    russh::keys::load_secret_key(path, None)
        .map_err(|e| KeyError::Io(format!("读取 {} 失败：{e}", path.display())))
}

/// 找一个私钥与 `.pub` 都还不存在的名字。
fn pick_names(dir: &Path, stem: &str) -> Result<(PathBuf, PathBuf), KeyError> {
    for round in 1..=99 {
        let base = if round == 1 {
            stem.to_string()
        } else {
            format!("{stem}-{round}")
        };
        let private_path = dir.join(&base);
        let public_path = dir.join(format!("{base}.pub"));
        if !private_path.exists() && !public_path.exists() {
            return Ok((private_path, public_path));
        }
    }
    Err(KeyError::Io(format!(
        "{} 下同名密钥已排到 99 个，请先清理",
        dir.display()
    )))
}

/// 新建文件写入，已存在就失败（绝不复用旧文件）。
///
/// Unix 上顺手把权限收到 0600；Windows 上没有等价的 std 接口，退而靠
/// 「目录在用户 profile 下、继承其 ACL」这一层（和 OpenSSH for Windows 的做法一致）。
fn write_new(path: &Path, bytes: &[u8]) -> Result<(), KeyError> {
    let mut open = std::fs::OpenOptions::new();
    open.write(true).create_new(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        open.mode(0o600);
    }
    let mut file = open
        .open(path)
        .map_err(|e| KeyError::Io(format!("无法写入 {}：{e}", path.display())))?;
    file.write_all(bytes)
        .map_err(|e| KeyError::Io(format!("写入 {} 失败：{e}", path.display())))?;
    file.sync_all()
        .map_err(|e| KeyError::Io(format!("落盘 {} 失败：{e}", path.display())))?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn tmp(name: &str) -> PathBuf {
        let p = std::env::temp_dir().join(format!("portio-keys-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&p);
        p
    }

    #[test]
    fn ed25519_lands_as_openssh_and_reloads() {
        let dir = tmp("ed");
        let k = generate(KeyKind::Ed25519, "portio@test", &dir).expect("生成 ed25519");
        assert_eq!(k.private_path.file_name().unwrap(), "id_ed25519_portio");
        assert!(k.public_path.exists());
        let pem = std::fs::read_to_string(&k.private_path).unwrap();
        assert!(pem.contains("BEGIN OPENSSH PRIVATE KEY"));
        // 生成出来就能立刻当私钥用：口令为空，读得回来，公钥对得上
        let reloaded = russh::keys::load_secret_key(&k.private_path, None).expect("读回私钥");
        assert_eq!(reloaded.public_key().to_openssh().unwrap(), k.public_line);
        assert!(k.public_line.starts_with("ssh-ed25519 "));
        assert!(k.fingerprint.starts_with("SHA256:"));
        assert_eq!(k.bits, 256);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn rsa_is_3072_bits() {
        let dir = tmp("rsa");
        let k = generate(KeyKind::Rsa3072, "", &dir).expect("生成 rsa");
        assert!(k.public_line.starts_with("ssh-rsa "));
        let reloaded = russh::keys::load_secret_key(&k.private_path, None).expect("读回私钥");
        // 位数从公钥本身量，不信我们自己的常数：模数去掉符号位与高位零再数
        let n = reloaded
            .public_key()
            .key_data()
            .rsa()
            .map(|r| r.n.as_bytes().to_vec())
            .unwrap_or_default();
        let first = n.iter().position(|b| *b != 0).unwrap_or(n.len());
        let bits = if first < n.len() {
            (n.len() - first - 1) * 8 + (8 - n[first].leading_zeros() as usize)
        } else {
            0
        };
        assert_eq!(bits, 3072, "rsa 密钥应是 3072 位");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn never_overwrites_existing_files() {
        let dir = tmp("twice");
        let a = generate(KeyKind::Ed25519, "", &dir).expect("第一次");
        let b = generate(KeyKind::Ed25519, "", &dir).expect("第二次");
        assert_ne!(a.private_path, b.private_path);
        assert_eq!(b.private_path.file_name().unwrap(), "id_ed25519_portio-2");
        // 第一把没被动过
        let still = std::fs::read_to_string(&a.private_path).unwrap();
        assert!(still.contains("BEGIN OPENSSH PRIVATE KEY"));
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn parse_accepts_the_two_shapes_the_ui_sends() {
        assert_eq!(KeyKind::parse("ed25519"), Some(KeyKind::Ed25519));
        assert_eq!(KeyKind::parse("rsa-3072"), Some(KeyKind::Rsa3072));
        assert_eq!(KeyKind::parse("rsa3072"), Some(KeyKind::Rsa3072));
        assert_eq!(KeyKind::parse("dsa"), None);
    }
}
