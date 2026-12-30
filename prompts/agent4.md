# agent4 · 双 OS 各 8 卡推理调优

复制下面整段给本人的 Agent。首次接入时，请通过团队内部渠道提供站点参数。无需把真实参数写回本文件。

```text
请帮我安装并接入团队的昇腾租约队列。我已分配的角色是 agent4，负责双 OS 各 8 卡推理调优。本次只做接入和只读验证，不申请卡、不执行演练、不启动模型。

从 https://github.com/RunhangZhang/ascend-npu-lease 克隆到临时目录，检出并核验版本 7bd24200c732eb5cd4e6f11c7e07669ed8be4514。阅读 SKILL.md、references/join.md 和 references/run.md，安装到当前 Agent 的个人技能目录。保留已存在的本地配置和修改。若已连到正确集群且角色为 agent4，直接做只读验证。发现身份不符时停止，不覆盖原配置。

先检查 Python 3.9+、Git、OpenSSH 和我已有的 OS1 工作 SSH 别名，确认工作身份可非交互登录，并核对团队提供的主机指纹。不要关闭主机校验。优先使用可信的本地配置或我通过内部渠道提供的站点参数。缺失时一次问我所缺信息，不要猜测或使用 README 的示例值。不要向公开仓库上传任何站点信息。

首次接入时，先按下文检查专用密钥，把大写占位符换成已核实的值后，在 Skill 根目录执行。OS1_IP、OS2_IP 是两端的 IP，CLUSTER_UUID 是团队集群编号，ENROLL_PATH 是 OS1 上以 /enroll.py 结尾的绝对路径，WORK_ALIAS 是我的工作 SSH 别名，QUEUE_USER 是受限队列账号。Windows 可用 py -3 代替 python3。

python3 scripts/lease.py setup --os1 OS1_IP --os2 OS2_IP --cluster CLUSTER_UUID --enroll-path ENROLL_PATH
python3 scripts/lease.py onboard --role agent4 --via WORK_ALIAS --queue-user QUEUE_USER --wait-min 10

先检查个人专用公钥 ~/.ssh/npu-queue-agent4.pub。若使用其他专用密钥，给 onboard 加 --pubkey 指定对应的 .pub 文件。缺少密钥时先征得我同意，在个人终端创建。使用 --generate 前说明它会创建无口令密钥。不要覆盖已有密钥、查看私钥内容或索要密码。通过 onboard 将公钥直接提交到中心，不经他人转交。

pending 时回报申请编号、角色和指纹。即使退出码为 0，pending 也表示尚未获批。等待审核超时后保留原申请，稍后重用同一条 onboard 命令。rejected 时停止并反馈。approved 后等客户端确认 connected。只有确认已连接，才执行以下只读命令。

python3 scripts/lease.py status --live
python3 scripts/lease.py plan --live

核对集群编号、角色、排队情况、硬件探测错误和候选卡组。每个候选组合都应在 OS1、OS2 各包含一组 0–7 或 8–15，共 16 张。两侧的组号可以不同。请向我报告结果，区分候选组合和真实获批的卡号。

将以下约定保存到本项目的 Agent 常驻规则中，仅适用于这个集群。以后只有收到我明确的运行请求，才用 $ascend-npu-lease 的 run 排队，每轮有结束条件，保持客户端在线续租。两侧 8+8 只排一张票。在 OS1 运行一个前台控制器，分别读取 LEASE_OS1_DEVICES、LEASE_OS2_DEVICES，给 OS2 显式传递它自己的卡号和 rank 信息。若两侧必须同组，用 --half low 或 --half high。等两侧服务全部退出后释放。先核对脚本和容器的物理卡绑定，无法保证时先停止。断线先查原票，禁止重复启动、抢卡或清理其他人的进程。
```
