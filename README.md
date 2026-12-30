# ascend-npu-lease

让不同电脑上的 Agent 通过同一个调度中心，共享一台双 OS、每侧 16 张 NPU 的昇腾服务器。客户端负责提交公钥、等待审批、排队、复核获配卡号、启动前台任务并自动续租。

**使用前提**是团队已有兼容的 [v1 租约中心](references/protocol.md)，并且成员有权通过工作 SSH 访问 OS1。这个仓库发布客户端 Skill 和离线测试。服务器端的账号、数据库、部署脚本和真实集群参数由团队私下管理。安装客户端不会建立共享队列或自动获得权限。

## 各角色专属 Prompt

选择协调人分配的角色，打开对应链接，复制代码块给自己的 Agent。每份提示词都包含安装、自助登记、审核后验证和后续排队规则。首次执行只做接入和查询，不会占卡。

| 身份 | 用途 | 分配方式 | 接入提示词 |
|---|---|---|---|
| agent1 | 32 卡训练 | 两侧各 16 张 | [复制 agent1 Prompt](prompts/agent1.md) |
| agent2 | 16 卡训练 | 任一完整 OS，可指定一侧 | [复制 agent2 Prompt](prompts/agent2.md) |
| agent3 | 8 卡推理 | 一侧的 0–7 或 8–15 | [复制 agent3 Prompt](prompts/agent3.md) |
| agent4 | 8+8 推理 | 两侧各一个 8 卡组，在一次分配中获得 | [复制 agent4 Prompt](prompts/agent4.md) |

首次使用时，通过可信的内部渠道提供两端 IP、集群 UUID、登记脚本路径、队列账号和主机指纹。每位成员使用自己的工作 SSH 别名。请勿将真实参数写进公开仓库或 Issue。

当 agent2 在 OS1 训练时，agent3 可以用 OS2 的 8 张卡。如果 agent1 已在队首等待整机，后到的 agent4 将等它先获得租约。调度顺序由中心执行。客户端会在启动前检查分配是否符合角色和请求。

## 安装

准备 Python 3.9+、OpenSSH 客户端和 Git，无需第三方 Python 依赖。以下为 Codex 的安装示例。已有同名目录时先核对版本，保留本地配置。

```bash
git clone https://github.com/RunhangZhang/ascend-npu-lease.git ~/.codex/skills/ascend-npu-lease
cd ~/.codex/skills/ascend-npu-lease
python3 scripts/lease.py --help
```

重新打开 Agent 会话后可以用 `$ascend-npu-lease`。其他 Agent 也可以直接阅读 [SKILL.md](SKILL.md)，在本仓库目录按手册调用 CLI。Windows 可用 `py -3` 调用 Python。

## 首次接入

从协调人取得集群参数、自己的角色和已核验的工作 SSH 别名。以下是文档示例，需要替换全部站点参数，并把 agent3 换成本人角色。登记脚本的绝对路径必须以 /enroll.py 结尾。默认使用本人已有的 `~/.ssh/npu-queue-agent3` 及对应的 .pub 文件。

```bash
python3 scripts/lease.py setup --os1 192.0.2.11 --os2 192.0.2.12 --cluster 00000000-0000-4000-8000-000000000001 --enroll-path /opt/queue/enroll.py
python3 scripts/lease.py onboard --role agent3 --via work-os1 --queue-user queuebot --wait-min 10
```

收到 `pending` 表示已登记。审核通过后，客户端验证登录身份并返回 `connected`。等待窗口结束仍未获批时，稍后重复同一条 onboard 命令。客户端只发送公钥及申请元数据。密钥生成方式、手动接入、多身份和错误处理见 [接入手册](references/join.md)。

```bash
python3 scripts/lease.py status --live
python3 scripts/lease.py plan --live
```

这两条命令不会申请卡。按 [运行手册](references/run.md) 适配自己的启动器后，再提交获授权的任务。双 OS 只提交一次。每轮应有结束条件。同事要把统一通过 run 启动的约定加入各自的 Agent 项目规则，队列无法阻止绕过客户端的操作。

## 离线验证

```bash
python3 -B -m unittest discover -s tests -v
```

测试使用临时目录和模拟连接，不需要真实服务器、NPU 或个人密钥。部分依赖 POSIX shell 的集成用例在其他系统上跳过。

请勿把真实 IP、集群 UUID、主机指纹、SSH 文件、配置或业务日志提交到仓库和公开 Issue。项目采用 [MIT 许可](LICENSE)。
