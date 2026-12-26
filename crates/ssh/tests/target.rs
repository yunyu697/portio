use portio_core::HostId;
use portio_ssh::{AuthMethod, ConnectOptions};

#[test]
fn connect_options_carry_host_and_user() {
    let opts = ConnectOptions {
        host: HostId::new("10.20.8.11"),
        user: "deploy".into(),
        auth: AuthMethod::PrivateKeyFile {
            path: "~/.ssh/id_ed25519".into(),
        },
        forward_agent: false,
    };
    assert_eq!(opts.host.to_target(&opts.user), "deploy@10.20.8.11");
    // 不带转发的常用形态：新建默认就是关，省得每处构造都写一遍
    let plain = ConnectOptions::new(
        HostId::new("10.20.8.11"),
        "deploy",
        AuthMethod::PrivateKeyFile {
            path: "~/.ssh/id_ed25519".into(),
        },
    );
    assert!(!plain.forward_agent);
}
