# ascend-npu-lease · V2.0

多位同事的 Agent 可以通过同一套租约中心，共享一台双 OS、每侧 16 张昇腾 NPU 的服务器。**每个 Agent 只登记一次，需要用卡时再选任务。** 同一个身份可以获准多个任务，多个身份也可以运行同一种任务。没有提交作业的成员不占卡。

- **新成员**直接复制[动态 Agent 接入 Prompt](prompts/dynamic.md)给自己的 Agent。可用 `perf-lin`、`team_b`、`agent5` 等团队内唯一的 ID，无需修改代码或等待旧身份空出。
- **已有成员**保留配置、密钥和原命令。可继续使用 [agent1](prompts/agent1.md)、[agent2](prompts/agent2.md)、[agent3](prompts/agent3.md)、[agent4](prompts/agent4.md) 的专属提示词。
- **管理员**核对登记人、申请号和公钥指纹，为新增身份明确批准任务模板。成员直接向中心提交公钥，管理员无需代收文件。登记、审批、查看状态和预览都不占卡。

本仓库发布客户端 Skill、接入提示词和离线测试。团队需要已有[兼容的调度中心](references/protocol.md)和可访问 OS1 的工作 SSH 权限。服务器、账号、授权文件、数据库和真实站点参数由团队内部管理。

## 选任务

| `--task` | 用途 | 一张票分配的物理卡 | 省略模板时的旧身份 |
|---|---|---|---|
| `train-32p` | 双 OS 训练 | OS1、OS2 各 16 张 | [agent1](prompts/agent1.md) |
| `train-16p` | 单 OS 训练 | 任一完整 OS，可指定一侧 | [agent2](prompts/agent2.md) |
| `infer-8p` | 单 OS 推理 | 一侧的 0–7 或 8–15 | [agent3](prompts/agent3.md) |
| `infer-16p` | 双 OS 推理 | 两侧各一个 8 卡组 | [agent4](prompts/agent4.md) |

例如 `perf-lin` 同时获准 `infer-8p` 和 `train-16p`，可以上午做 8 卡推理，下午换作业 ID 做 16 卡训练。另一位同事用自己的身份也能申请 8 卡推理。两人可在不同卡组上同时运行。若队首有整机任务等卡，后来的小任务也按先来先服务的顺序等待。没有抢占。**分配粒度仍为 8 张卡。**

## 安装或升级

准备 Python 3.9+、OpenSSH 客户端和 Git，无需第三方 Python 依赖。以下以 Codex 为例。Windows 可用 `py -3` 代替 `python3`。其他 Agent 可以直接读取 [SKILL.md](SKILL.md) 并按手册调用 CLI。

```bash
git clone https://github.com/RunhangZhang/ascend-npu-lease.git ~/.codex/skills/ascend-npu-lease
cd ~/.codex/skills/ascend-npu-lease
python3 scripts/lease.py --version
```

已从本仓库安装且位于干净的 `main` 分支时，在该目录执行 `git pull --ff-only`。已有本地改动、固定版本或内部定制包时，先保留本地配置和修改，再安装指定版本。重新打开 Agent 会话后使用 `$ascend-npu-lease`。

V2 中心兼容旧版客户端。`--role` 依然可用。原有 agent1–4 不带 `--task` 时保留默认行为，新增身份和显式 `--task` 需要 V2 中心。旧站点配置若只有 `config.json`，先用同一集群参数补做一次 `setup`，再执行 `status`。不需要重新提交已经获批的公钥。

## 第一次接入

先通过内部渠道取得两端 IP、集群 UUID、登记脚本路径、队列账号及主机指纹，核对本人工作 SSH 别名。以下为文档示例，务必换成真实参数。默认使用个人专用密钥 `~/.ssh/npu-queue-perf-lin` 及其 `.pub` 文件。没有密钥时先看[接入手册](references/join.md)。

```bash
python3 scripts/lease.py setup --os1 192.0.2.11 --os2 192.0.2.12 --cluster 00000000-0000-4000-8000-000000000001 --enroll-path /opt/queue/enroll.py
python3 scripts/lease.py onboard --agent perf-lin --via work-os1 --queue-user queuebot --wait-min 10
```

收到 `pending` 时将申请号、Agent ID、指纹及所需模板告知管理员。超时仍待审，稍后重复原命令即可。管理员批准后，以客户端返回 `connected` 为准。确认 `role` 是本人 ID，`allowed_tasks` 包含所需模板，再按需预览。

```bash
python3 scripts/lease.py status --live
python3 scripts/lease.py plan --task infer-8p --live
python3 scripts/lease.py plan --task train-16p --live
```

## 提交一个任务

只有 `run` 会排队。下面的例子会真实申请卡，须先按[运行手册](references/run.md)检查两侧工作 SSH 别名、前台脚本和物理卡绑定。将脚本路径换成自己的可执行程序。

```bash
python3 scripts/lease.py run infer8-01 --task infer-8p -- python3 scripts/launch_ssh.py --os1 work-os1 --os2 work-os2 /opt/work/infer8.sh
```

保持客户端在线，等待复核、启动、续租和释放。需要查票时在另一终端执行 `python3 scripts/lease.py get infer8-01`。失联先查原票，避免重复提交。双 OS 也只提交一张票。该队列依靠成员协作，请把统一通过 `run` 启动的约定加入各自的项目规则。绕过队列直接使用设备的进程仍可能造成冲突。

## 离线测试

```bash
python3 -B -m unittest discover -s tests -v
```

测试使用临时目录和模拟连接，无需真实服务器、NPU 或个人密钥。部分依赖 POSIX shell 的用例在其他系统上跳过。`scripts/rehearse.py` 配合 `run` 会持有真实租约，不能用于离线测试。

请勿将真实 IP、集群 UUID、主机指纹、SSH 文件、配置或业务日志提交到仓库和公开 Issue。项目采用 [MIT 许可](LICENSE)。
