# 首次登记和自动接入

从 Skill 根目录执行命令。示例值只用于说明。向团队取得两套 OS 的 IP、集群 UUID、OS1 上以 /enroll.py 结尾的登记脚本绝对路径、专用队列账号、自己的角色。用自己的工作 SSH 别名连接 OS1。先通过可信渠道核实主机指纹，配置 known_hosts。客户端启用非交互认证和严格主机校验，无法用密码弹窗登录。需要跳板时使用本人已获授权的 SSH 配置。

## 保存站点参数

```bash
python3 scripts/lease.py setup --os1 192.0.2.11 --os2 192.0.2.12 --cluster 00000000-0000-4000-8000-000000000001 --enroll-path /opt/queue/enroll.py
```

setup 不联网。站点保存在 `~/.config/ascend-npu-lease/config.site.json`。成功连接后写入同目录的 `config.json`，仅含别名、身份路径和队列参数。不要把配置写入仓库。多个站点或身份共用一台个人电脑时，在每条命令的子命令前指定不同的 `--config 路径`，例如 `python3 scripts/lease.py --config ~/.config/ascend-npu-lease/lab.json setup ...`。客户端拒绝覆盖不一致的配置。

## 登记本人身份

默认公钥名为 `~/.ssh/npu-queue-角色.pub`。可用 `--pubkey` 指向本人专用的单行 Ed25519 公钥。onboard 需要同目录下去掉 .pub 后缀的本地私钥文件。不要把私钥复制到服务器或其他人的电脑。

如尚无专用密钥，可在自己的终端执行下列命令。已有同名文件时不要覆盖。建议设置口令并使用本地 ssh-agent 解锁。

```bash
ssh-keygen -t ed25519 -f ~/.ssh/npu-queue-agent3 -C npu-queue-agent3
python3 scripts/lease.py onboard --role agent3 --via work-os1 --queue-user queuebot --wait-min 10
```

经本人明确允许，也可以在 onboard 命令中加 `--generate`。它仅在两个文件都不存在时新建一对**无口令**专用密钥，用于无人值守。只应在访问受限的个人终端使用，所用文件系统需支持硬链接。不要在共享账号下生成个人密钥。

`--via` 指向已有的工作 SSH 别名。客户端固定连接站点配置中的 OS1 IP，复用别名的端口及跳板设置。登记时使用工作身份，获批后指定队列用户名和独立密钥连接，核对集群、角色并保存配置。不会改写用户的 SSH 配置。若工作别名通过代理映射到与 OS1 IP 不同的目标，先让运维提供能到达该 IP 的跳板路线。

| 回执 | 如何处理 |
|---|---|
| pending | 中心已收件。指定等待时间时每 30 秒复查一次，到期仍待审可重复原命令。不能开跑 |
| rejected | 已拒绝，核对身份及原因。不要换角色规避审批 |
| approved | 公钥已批准，继续验证队列登录 |
| connected | 已验证并保存。执行 status --live 和 plan --live 核对环境 |

默认等待 0 分钟，最大 120 分钟。pending 时进程也可能正常退出，需读取回执。后续重复同一条 onboard 命令会优先复查已保存的队列身份。多名成员共用同一工作登录账号时，管理员还需要在可信渠道核对角色和指纹。请勿在公开仓库提交任何真实接入资料。

## 分步登记

只有公钥文件的终端可执行 enroll。使用 `--local` 时，必须已经在 OS1 且拥有该处公钥文件及本 Skill。两条登记命令任选其一。保持工作账号、角色与公钥不变即可查回原申请。

```bash
python3 scripts/lease.py enroll --role agent3 --via work-os1
python3 scripts/lease.py enroll --role agent3 --local --pubkey /path/to/my-queue-key.pub
```

收到 approved 后，在有对应私钥的个人终端执行 setup，再通过自己已设置好的队列 SSH 别名配置。该别名应指向队列账号，并使用登记过的密钥和 IdentitiesOnly。也可以改用同一工作账号的 onboard。

```bash
python3 scripts/lease.py configure --alias queue-a3 --role agent3
python3 scripts/lease.py status --live
python3 scripts/lease.py plan --live
```

如果没有 OS1 工作账号、网络路由、可用的非交互认证或可核验的主机指纹，请先找运维解决具体缺失项。无需向他人转交密钥文件。
