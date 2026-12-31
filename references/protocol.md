# V2.0 协议与兼容性

本 Skill 连接团队现有的协作式租约中心。仓库提供客户端，不含生产后台。所有身份进入同一套队列。

## 升级顺序

先升级中心，再向客户端开放动态身份和任务参数。原有公钥绑定、配置和排队中的旧作业继续生效。未显式授权其他任务的 agent1–4 分别保留 `train-32p`、`train-16p`、`infer-8p`、`infer-16p`。管理员给旧身份增加权限时应保留原模板，确保旧命令仍可用。

| 场景 | 协议 | 模板来源 |
|---|---|---|
| 登记、查询公钥审批 | 登记 v1 | 仅申请身份，管理员另行授权 |
| agent1–4 省略 `--task` 或旧客户端 | `npu-lease-v1` | 默认模板，受中心授权限制 |
| 动态身份或任何显式 `--task` | `npu-lease-v2` | `plan` 和 `poll` 显式指定，后续操作沿用原票 |

V2 请求失败时客户端不会自动降级。旧身份使用原有 `status` 调用也能在 V2 中心看到 `allowed_tasks`。旧版中心可能不返回该字段。

## 身份和任务

1. OS1 提供工作 SSH 和登记程序。客户端执行 `/usr/bin/python3 -IB <登记脚本绝对路径> submit`，通过标准输入发送单行 JSON。请求含 `v=1`、`cluster`、`role` 和 `key`。`role` 保留兼容字段名，值是 Agent ID。`key` 仅含规范化 Ed25519 公钥类型和公钥体。回执恰含 `v`、`cluster`、`role`、`id`、`fingerprint`、`state`。申请号为 16 位小写十六进制，指纹采用 OpenSSH SHA256 格式。工作身份、Agent 和公钥相同的重试返回原申请。
2. 管理员核实身份和指纹后，把专用公钥绑定到唯一 Agent 和一个或多个允许的模板。动态身份必须指定模板白名单。工作登录权限和受限队列权限分开。客户端不能给自己增加权限。
3. 每次队列 SSH 连接发送一条单行 JSON 请求并返回一个 JSON 对象。标准输出不得附加其他文字。`v` 与 SSH 命令版本必须一致。其余公共字段为 `cluster`、`expect_role`、`op`。中心依据认证公钥确定身份及权限，拒绝身份不符的请求。成功响应包括 `v`、`cluster`、`role`，V2 中心还返回 `allowed_tasks`。错误响应包含 `error`。

## 查询和租约

- `status` 返回 `active` 和 `recent`。`plan` 还返回 `candidates`，V2 中心标明 `task`。带 `live` 时可查看 `hardware` 和 `idle_unleased_snapshot`。两种请求均不申请租约。
- `plan` 和 `poll` 接受 `os`、`half`、`exclusive`。v2 的这两个操作必须指定获批的 `task`。`poll` 另带 `job`、`token`、`wait_min`。身份和作业 ID 共同定位票据，令牌用于同一轮请求的幂等校验。不得将令牌记录到共享日志。入队后不能修改任务和放置约束。
- 中心按 FIFO 在同一事务中分配所需卡组。`begin` 复核授权和空闲状态，`renew` 续租，`finish` 在前台正常结束后复查并释放，`uncertain` 通报异常。`get` 和 `cancel` 只能查看本人的指定票或撤回本人未启动的票。队列概览对成员可见，作业 ID 不应包含敏感信息。
- `ticket` 含 `seq`、`role`、`job`、`state`、`detail`、`host`、`half`、`exclusive`、`allocation` 和 `held`。V2 中心还返回 `task`，旧记录沿用历史默认值。`allocation` 与 `held` 按主机 IP 映射升序物理卡号。独占时 `held` 包含两侧全部卡，启动器只使用 `allocation`。
- `queued` 提供 `position`。`reserved` 与 `running` 的分配必须一致。启动前复核失败会重新排队。超时等待或预留进入 `expired`，主动撤回为 `cancelled`。正常完成为 `done`，运行失联或异常进入 `quarantine`。管理员核实停止、复查空闲后才可转为 `recovered`。
