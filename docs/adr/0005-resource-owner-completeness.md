# ADR 0005：以资源所有者为起点的完整性对账

- 状态：Accepted
- 日期：2026-12-21

## 背景

到 ADR 0004 为止，OAR 只能回答一个方向的问题：

> 「被批准的这件事，执行得忠实吗？」

这个方向以 Approval 和 Dispatch 为输入，因此**只能覆盖已经有人知道的那次动作**。
它的盲区不是实现缺陷，而是定义使然：一次未经批准的变更，按定义就不存在于
任何审批记录里，也可能不存在于任何 Dispatch 日志里。

同时，`outcome.source.type` 此前只是调用方自己写的字符串。把它写成
`github-api`、`merged: true`，就能得到 `verified`。也就是说当时的 `verified`
只证明了三份 JSON 文档内部自洽，而这三份文档可能由同一方写出。

## Runtime 厂商能做什么、不能做什么

Agent Runtime 厂商（Claude Code、Codex、各家 Agents SDK）会补上，且应当由
他们补上的能力：

- 审批 UI、权限提示、策略执行；
- 「本次工具调用是否符合已授予的权限」；
- 对自身会话 Trace 的签名存证。

这些都发生在单一 runtime 边界之内，是功能，不构成本项目的立足点。应当假定
它们都会被实现，并把它们当作 OAR 的**上游输入**，而不是竞争对象。

Runtime 厂商在结构上无法提供的，是本 ADR 要实现的方向：

1. **枚举自己没有做过的变更。** Runtime 只掌握自己发出的调用。资源上发生了
   什么的完整列表只存在于资源所有者处。
2. **为自己提供独立佐证。** 「Runtime 的自我报告不算证明」是本项目的前提。
   厂商为自己的动作签发存证，仍然是加了签名的自我报告。审计独立性无法由
   被审计方自己提供。
3. **把自己的产品列为嫌疑对象。** 本方向的输出，按构造就是「一份当前审批链
   无法解释的变更清单」，其中包含产品自身是成因的情形。

## 决策

### 1. 增加 `ObservedChange` 模型

它是资源所有者侧的事实，**刻意不携带 `dispatch_id`**。

`Outcome` 预设「责任 Dispatch 已知」，这只在从 Approval 出发时成立。从资源
出发时，「是哪次调度造成的、是否存在这样一次调度」正是待查问题，而不是输入。
这个字段上的差异就是两个方向的全部区别。

### 2. 增加完整性对账（`audit`）

输入：窗口内资源所有者记录的全部变更、一组 Approval、一组 Dispatch。
对每一条变更给出 disposition：

| disposition | 含义 |
| --- | --- |
| `reconciled` | 追溯到一次 Dispatch，且与其 Approval 对账为 `verified` |
| `unreconciled` | 有 Dispatch 认领，但对账不通过 |
| `unapproved` | 没有任何 Dispatch 认领这条变更 |

`unapproved` 就是本方向存在的理由。

另一侧同时报告 `approvals_without_change`：批准了但未观察到对应变更。它不
必然是失败（审批可以合法地过期未用），因此单独列出而不计入 Verdict。

报告级 Verdict：`complete`、`unapproved_change_detected`、
`unreconciled_change_detected`、`no_changes_observed`。

### 3. 认领与对账必须分离

判断「某次 Dispatch 是否认领了这条变更」只看 provider、operation 和资源身份。
它是否站得住，交给核心 Reconciler。

一次认领了正确资源但违反其 Approval 的 Dispatch，必须报成 `unreconciled`，
**不能退回 `unapproved`**：后者读起来是另一类事故（无人批准），会把「批准了
但执行越界」误报为「完全没有批准」。两者的处置路径完全不同。

### 4. Live GitHub Outcome Adapter

Adapter 是唯一允许访问网络和读系统时钟的层。核心 Reconciler 和完整性对账
保持离线、确定、无状态。

- 仅读。不合并、不关闭、不写入任何东西。
- 仅用标准库 `urllib`，不新增运行依赖。一个要跑在别人 CI 里的审计工具，应当
  尽量少动对方的依赖树。
- 凭据只从文件或环境变量读取，**不接受命令行参数**：命令行会进入 shell
  history、进程列表和 CI 日志。
- 记录 `source_record_sha256`，即本 Adapter 实际读取字段的摘要，使证据绑定到
  GitHub 返回的内容。摘要只覆盖读取的字段，不覆盖整个响应：后者包含评论数等
  在合并后仍会变动的计数器，会让同一次合并的二次观测看起来像另一个事实。

### 5. 证据等级必须显式

GitHub 的 list 端点返回 "pull request simple" 对象，**根本没有 `merged` 字段**，
只有单条 PR 端点才有。把缺失字段读成 `False` 会让一次扫描把所有合并都报成
未合并。

因此 `merged` 在缺失时由 `merged_at` 推导（GitHub 仅在合并时设置该字段），
并记录 `merged_basis`：`reported` 或 `derived_from_merged_at`。

推导值和 GitHub 直接声明的值是两个等级的证据，读证据的审计方有权区分，
而不是被抹平。扫描默认 `confirm=True`，逐条回读单 PR 端点以取得权威字段；
代价是每条合并一次请求，审计场景负担得起且应当优先。

## 信任边界

本方向把 runtime 从「证人」改成了「嫌疑对象」：证据链的起点不再是它的日志。
但仍有未解决的上限：

- **GitHub 不对 API 响应签名。** 这个「独立事实」的可信度等于 TLS 会话加抓取
  方本身。这是在为一个不可被自证的源头做存证。
- `merge_method` 无法从已合并的 PR 恢复：API 报告结果提交，不报告按了哪个按钮。
  该字段只能由 Approval 与 Dispatch 互校，无法由 GitHub 佐证。
- 完整性仅限于所选 profile。`audit` 只枚举 PR 合并；直接 push、force-push、
  分支保护变更、通过 API 的其他写操作都不在当前 profile 内，因此
  `complete` 的含义严格限定在 scope 字段所描述的范围内。

## 结果

- `verified` 第一次具备实际证明力：Outcome 来自 GitHub，而非手写文件。
- 项目有了一个 runtime 厂商在结构上无法提供的输出：「该仓库在此窗口内发生了
  N 次合并，其中 M 次没有任何审批链」。
- 新增 `oar observe` 与 `oar audit` 两个命令，以及
  `observed-change` 与 `audit-report` 两份已发布 Schema。
- 运行依赖未增加。
- 测试全部离线：Adapter 通过可替换的 transport 注入，不访问网络。
