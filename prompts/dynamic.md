# 动态 Agent 自助接入 · V2.0.0

将下方整段复制给自己的 Agent。站点参数通过团队内部渠道提供，无需写回仓库。

```text
请帮我接入团队的昇腾租约队列。确认唯一身份 AGENT_ID 和预览任务 TASK_TYPE。可用模板为 train-32p、train-16p、infer-8p、infer-16p。新名称以小写字母开头，限小写字母、数字、下划线或连字符，共 1–32 位，避开保留名。使用个人密钥，勿借用 agent1–4。本次只做安装、登记和只读验证，不占卡、不提交任务、不演练、不启动模型。

从 https://github.com/RunhangZhang/ascend-npu-lease 克隆到临时目录，检出提交 4c906e6eab9498e2c1d9294e1135375bf36f0b0d，核对 git rev-parse HEAD 与该提交一致，确认 python3 scripts/lease.py --version 显示 2.0.0。阅读 SKILL.md、references/join.md 和 references/run.md，安装到当前 Agent 的个人技能目录，保留本地配置和修改。

检查 Python 3.9+、Git、OpenSSH。若已有匹配的集群和身份，直接做只读验证，配置冲突时停止。首次接入请核验 OS1 工作 SSH 别名 WORK_ALIAS 的主机指纹与非交互登录，不关闭主机校验。所需信息还包括两端 IP、集群 UUID、OS1 上以 /enroll.py 结尾的绝对路径 ENROLL_PATH 和受限队列账号 QUEUE_USER。一次问清缺失项，勿套用示例值或公开站点信息。

首次接入时检查 ~/.ssh/npu-queue-AGENT_ID.pub。其他专用公钥用 --pubkey 指定 .pub 文件。需要 --generate 时先说明会在本人终端生成无口令密钥，取得我同意后才创建。不覆盖密钥、不查看或转交私钥、不索要密码。公钥通过 onboard 直送中心。替换已核实的占位符后，在 Skill 根目录执行，Windows 可用 py -3 替代 python3。

python3 scripts/lease.py setup --os1 OS1_IP --os2 OS2_IP --cluster CLUSTER_UUID --enroll-path ENROLL_PATH
python3 scripts/lease.py onboard --agent AGENT_ID --via WORK_ALIAS --queue-user QUEUE_USER --wait-min 10

--agent 兼容旧参数 --role，回执的 role 表示本人身份。pending 即使退出码为 0 仍在待审，回报申请编号、身份、公钥指纹和需授权的任务模板，超时后用同一身份和密钥重试原命令。rejected 时停止。approved 后须等客户端确认 connected，才能继续。

先查状态，核对集群、身份和 allowed_tasks。仅当 TASK_TYPE 已获批时再预览，未获批或身份不符时停止并报告。

python3 scripts/lease.py status --live
python3 scripts/lease.py plan --task TASK_TYPE --live

报告排队情况、hardware 探测错误和候选组合。单 OS 16 卡须覆盖一整侧。每组 8 卡只能是同一侧的 0–7 或 8–15。双 OS 任务必须一次覆盖两侧。候选可能包含忙卡，预览不授予租约。发现探测异常时停止并反馈。

将以下约定合并到本项目的 Agent 常驻规则，仅对本集群生效。身份可使用多个获批模板。agent1 默认 train-32p（双 OS 16+16 训练），agent2 默认 train-16p（单 OS 16 卡训练），agent3 默认 infer-8p（单 OS 8 卡推理），agent4 默认 infer-16p（双 OS 8+8 推理）。旧身份可省略 --task 使用获批的原默认值，新身份的 plan 和 run 必须显式指定 --task。禁止切换他人身份。

以后仅收到我明确的运行请求后才用 $ascend-npu-lease 的 run 排队，一次一轮，设定结束条件，保持前台客户端在线续租。只在获配节点启动。单 OS 可用 --os 限定一侧，8 卡组可用 --half 指定半组。双 OS 只排一张票，由前台控制器分别传递两侧卡号和 rank 参数。核实脚本和容器能绑定获配的物理卡，所有进程退出后才能释放。断线先查原票，不重复启动，不绕过队列，不清理他人进程。
```
