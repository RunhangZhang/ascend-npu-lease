# 运行与收尾

## 提交前

用 `status --live` 查看整个队列和两边实际占用，核对 `role` 和 `allowed_tasks`。例如已获批 8 卡推理时，用 `plan --task infer-8p --live` 查看候选组合。两套 OS 的物理卡号均为 0–15。检查 hardware 是否含 error，确认可见进程和健康状态。候选组合可能包含忙卡，空闲快照也不等于已预留。

| 任务模板 | 旧身份默认值 | 所需资源 | 可选限制 |
|---|---|---|---|
| `train-32p` | agent1 | OS1 和 OS2 各 16 张 | 整机 |
| `train-16p` | agent2 | 任一 OS 完整 16 张 | --os os1 或 os2 |
| `infer-8p` | agent3 | 任一 OS 连续半组 8 张 | --os os1 或 os2，--half low 或 high |
| `infer-16p` | agent4 | 每侧各半组 8 张，允许两侧组号不同 | --half low 或 high 可指定同组 |

low 对应 0–7，high 对应 8–15。性能基线怕干扰时，加 `--exclusive` 等整机空闲。所需设备数量不变，队列会同时锁住其余卡。已获批任务可以并行，严格 FIFO 队首缺卡时后面等待。没有强制抢占，建议每次只提交一轮有结束条件的工作。

## 提交一轮

以下均是实际提交示例。路径需要替换为已审查的可执行前台脚本。只运行本人获准的模板。动态身份必须传 `--task`，agent1–4 可以省略以使用旧默认值。工作 SSH 别名与受限的队列账号职责不同。脚本只部署一侧时必须固定 --os。同一身份的每轮使用新的作业 ID，由 1–64 个字母、数字、点、下划线或连字符组成，首字符使用字母或数字。不要在 ID 内放敏感信息。

```bash
python3 scripts/lease.py run train32-01 --task train-32p -- python3 scripts/launch_ssh.py --os1 work-os1 /opt/work/controller32.sh
python3 scripts/lease.py run train16-01 --task train-16p --os os2 -- python3 scripts/launch_ssh.py --os2 work-os2 /opt/work/train16.sh
python3 scripts/lease.py run infer8-01 --task infer-8p -- python3 scripts/launch_ssh.py --os1 work-os1 --os2 work-os2 /opt/work/infer8.sh
python3 scripts/lease.py run pair-01 --task infer-16p -- python3 scripts/launch_ssh.py --os1 work-os1 /opt/work/controller8x2.sh
```

run 在客户端执行双横线后的本地程序。launch_ssh.py 复核分配、经工作 SSH 核对目标 IP，再在单 OS 获配的一侧运行一次脚本，或在双 OS 的 OS1 上运行一次控制器。控制器必须负责 OS2 启动及退出。不要再提交第二张票。使用自己的本地工作流时也可在双横线后直接指定一个能读取租约变量的前台程序。

运行中的终端要持续存活。排队默认 360 分钟，可用 `--wait-min` 设为 1–1440 分钟。此值不限制已开始任务的时长。客户端每 15 秒轮询排队状态，运行中每 30 秒续租。标准错误输出状态，业务日志看启动器的输出。

同一 ID 可以按轮切换获准模板，已有票的任务和放置条件不可改变。不同身份同名作业分别排队。查票和撤销时使用原配置和作业 ID，无需再次指定模板。

## 物理卡映射

- `LEASE_OS1_HOST`、`LEASE_OS2_HOST` 和 `LEASE_OS1_DEVICES`、`LEASE_OS2_DEVICES` 给出两端地址及物理卡号。空串表示该侧未获批。禁止将空值解释为全部设备。不能写死 0–7。
- `LEASE_AGENT` 是本人 ID，兼容变量 `LEASE_ROLE` 保持同值。`LEASE_TASK` 是本次执行的任务模板。启动器应按模板选择业务脚本，不能从 ID 推断任务。
- `LEASE_JOB`、`LEASE_AGENT`、`LEASE_TICKET` 可隔离日志和输出目录。`LEASE_MASTER_HOST` 指出控制端。`LEASE_MASTER_PORT` 建议值为 29600–29603，仍应核实端口和文件路径冲突。
- launch_ssh.py 在首个远端进程设置 `LEASE_DEVICES` 和 `ASCEND_RT_VISIBLE_DEVICES`。跨 OS 控制器需通过已授权通道给 OS2 显式传入 OS2 的卡号、端口和 rank。检查容器内设备映射和实际进程所在的物理卡。变量本身不能强制隔离。
- 前台控制器须等全部 rank 和服务停止后才返回 0。不得用后台启动后立即返回的脚本。初次联调可经用户授权运行 `python3 scripts/lease.py run check-01 --task infer-8p -- python3 scripts/rehearse.py 30`。这会真正持有租约 30 秒左右，不运行 NPU 工作负载。

## 查询和异常

```bash
python3 scripts/lease.py status
python3 scripts/lease.py get infer8-01
```

确需撤回自己的 queued 或 reserved 票时用 `python3 scripts/lease.py cancel infer8-01`。连接异常时查询原票，不要重复提交。running 不代表业务一定正常。失联、非零退出、结束检查不通过时，中心可能继续隔离卡组。quarantine 时请管理员核实客户端和两端全部工作进程已停止。不要自行释放或清理其他任务。done 表示租约正常结束，性能指标和业务成功另看业务日志。
