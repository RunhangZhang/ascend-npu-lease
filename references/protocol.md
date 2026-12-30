# 兼容条件

此 Skill 连接团队既有的 v1 协作式租约中心。下面列出客户端依赖的接口，便于管理员判断兼容性。仓库不提供生产后台。成员不要自行建立第二个中心。

1. OS1 提供工作 SSH 登录和登记脚本 enroll.py。客户端执行 `/usr/bin/python3 -IB <登记脚本绝对路径> submit`。模型启动使用独立的工作权限。登记请求是标准输入上的单行 JSON，含 v=1、cluster、role、key。key 仅含规范化 Ed25519 公钥类型和公钥体。响应必须恰有 v、cluster、role、id、fingerprint、state。id 为 16 位小写十六进制，fingerprint 为 OpenSSH 的 SHA256 指纹。相同工作身份、角色和公钥重复提交时应返回同一申请。只有管理员核验后才可批准。
2. 队列 SSH 账号接受受限身份，执行固定命令 `npu-lease-v1`。每次连接接收一个 JSON 请求并返回一个 JSON 对象，标准输出不得附加其他文字。请求含 v=1、cluster、expect_role、op。中心从认证公钥绑定角色，拒绝与 expect_role 不符的请求。成功响应含 v、cluster、role。错误响应含 error。
3. status 返回 active 和 recent。plan 额外返回 candidates。可带 live 获取 hardware 和 idle_unleased_snapshot。plan 与 poll 接受 os、half、exclusive。get 和 cancel 按本人角色和 job 查票或撤回未启动的票。
4. poll 携带 job、token、wait_min 和分配约束。中心按请求令牌幂等入队，在同一个事务内分配所需卡组。begin 复查资源并确认启动一次。renew 续租。finish 在前台正常结束后复查并释放。uncertain 通报退出异常。令牌只在当前运行中使用，不能记入共享日志。
5. 租约操作响应内的 ticket 包含 seq、role、job、state、detail、host、half、exclusive、allocation 和 held。后两者按主机 IP 映射本机升序物理卡号数组。queued 阶段提供 position。reserved 和 running 的逻辑分配必须一致。整机独占时 held 覆盖两边全部卡。期望中心对预约和运行分别处理超时，运行异常需保留隔离，避免直接重发。状态包括 queued、reserved、running、done、cancelled、expired、quarantine 和 recovered。
