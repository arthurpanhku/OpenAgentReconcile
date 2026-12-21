# ADR 0004：重放比较只覆盖语义核心，并引入 Reconciler 语义版本

- 状态：Accepted
- 日期：2026-12-21
- 取代：[ADR 0003](0003-in-toto-dsse-attestations.md) 验证边界中"逐字节比较规范化后的 Checks 与 Verdict"一条

## 背景

ADR 0003 规定 `oar verify` 重新执行 Reconciler，并对规范化后的完整
predicate 做逐字节比较。实测表明该规则使签名证据不具备前向兼容性：

```text
把 "GitHub confirms the pull request is merged"
改成 "GitHub confirms that the pull request was merged"
→ verification failed: signed evidence does not match deterministic reconciliation
```

一次纯文案修改，就让此前签发的全部存证无法验证。对于设计用于归档、事后
审计的 attestation 格式，这意味着任何一次发布都可能作废历史证据，而失败
信息与真正的篡改无法区分。

同时，predicate 没有记录生成它的 Reconciler 语义版本，因此验证方无法分辨
"签名方声明了其输入不支持的结论"与"引擎在此期间发生了合法演进"。

## 决策

### 1. 重放比较只覆盖语义核心

重放比较的输入是 predicate 的一个投影，包含：

- `verdict`；
- `generated_at`；
- 每条 Check 的 `name`、`status`，以及存在 `path` 时的 `path`、`expected`、
  `actual`；
- Check 的顺序，因为它反映 Reconciler 的求值顺序。

**排除每条 Check 的 `message`。** 理由是：

- `message` 不承载任何断言，它是给人读的说明；
- DSSE 签名与 subject 摘要已经逐字节覆盖了整个 predicate，`message` 在
  未重签的情况下无法被修改；
- 因此排除它不损失任何完整性，而包含它会让每次措辞调整作废历史证据。

重放的职责被明确限定为：**抓出签名方声明了其自身输入不支持的结论**。
防篡改由签名负责，两者不应混用同一套比较。

### 2. 引入 `reconciler_version`

Evidence 增加 `reconciler_version` 字段，记录生成该证据的**对账语义版本**，
与包版本和 evidence schema version 相互独立。

- 语义发生变化时递增：Check 的 `name`/`status`/`path`/`expected`/`actual`、
  Check 的产生顺序、Verdict 映射、`generated_at` 的推导方式。
- 仅修改 `message` 措辞时**不**递增。

### 3. 版本不匹配时降级而非拒绝

- 记录版本与当前实现一致 → 执行严格语义重放，不一致即失败；
- 记录版本与当前实现不一致 → 跳过重放，`replay_status` 报告
  `skipped-version-mismatch`，退出码仍为 `0`，但 stderr 输出警告；
- 没有该字段（本 ADR 之前签发的证据）→ 视为版本 `1`，执行严格重放。

跳过的理由是：当前构建无法复现它未实现的语义，比较结果不能说明证据是否
被篡改，而篡改已由签名覆盖。把"引擎演进"报成"验证失败"会掩盖真正的失败。

### 4. `--require-replay` 严格模式

`oar verify --require-replay` 将跳过重放视为失败并返回 `1`，供不接受"仅签名
有效"的审计方使用。

## 验证结果结构

`oar verify` 的输出增加三个字段，使"验证了什么"显式可见：

| 字段 | 含义 |
| --- | --- |
| `reconciler_version` | 证据记录的语义版本；旧证据为 `null` |
| `verifier_reconciler_version` | 当前构建实现的语义版本 |
| `replay_status` | `verified` 或 `skipped-version-mismatch` |

## 结果

- 仅修改 Check 措辞的发布不再作废历史证据。
- 重放对语义字段的强度不变：伪造 `status`、`expected`、`actual`、删除 Check
  或改写 `verdict` 后重签，仍然被拒绝。
- 未重签的 `message` 篡改仍由签名验证拦截。
- `reconciler_version` 在 schema 中为**可选**字段。一个兼容性修复不应当
  自己造成不兼容：本 ADR 之前生成的 Evidence 仍然通过 schema 校验。
- 验证方从"通过/失败"二元结果，变为能够区分"签名有效且语义已重放"与
  "签名有效但语义未重放"。

## 未决问题

`generated_at` 实际填入的是 `outcome.observed_at` 或 `dispatch.observed_at`，
以保证重放确定性。字段名与内容不符，重命名属于破坏性 schema 变更，留待
下一个 schema 版本处理。
