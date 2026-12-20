# OpenAgentReconcile 项目需求

> 状态：Draft v0.3
> 目标版本：MVP  
> 文档用途：定义修订后的产品边界与验收标准

## 1. 产品概述

OpenAgentReconcile 是面向 AI Agent 平台与安全团队的开源执行对账桥。它连接已有的审批系统、Agent Runtime 和外部资源系统，将三方提供的事实规范化并生成对账结论：

1. 外部系统批准了什么；
2. Agent Runtime 实际派发了什么；
3. GitHub 等资源所有者最终观察到什么结果。

项目要回答的核心问题是：

> 被批准的动作、实际派发的动作和外部系统最终确认的结果，是否属于同一件事？

MVP 聚焦 GitHub 高风险操作，以合并 Pull Request 作为首个端到端场景。

## 2. 产品定位

### 2.1 核心定位

OpenAgentReconcile 的核心是跨系统语义对账，而不是审批 UI、Agent Runtime、策略引擎或通用 MCP Gateway。

```text
Approval System       Agent Runtime        Resource Owner
      │                     │                    │
      │ Approval            │ Dispatch           │ Outcome
      └──────────────┬──────┴──────────────┬─────┘
                     ▼                     ▼
                    OpenAgentReconcile
                             │
                     Verdict + Evidence
```

### 2.2 已确认决策

| 决策项 | MVP 选择 |
| --- | --- |
| 首批用户 | 部署 MCP/Agent 的平台与安全团队 |
| 首个场景 | GitHub 合并 PR，后续扩展 Release 和仓库修改 |
| 审批职责 | 导入外部 Approval；本地审批 CLI 仅用于演示 |
| 不一致处理 | Adapter 可阻断或审计；核心库只输出确定性 Verdict |
| 外部确认 | 主动查询或导入 GitHub 资源状态，而非只信任工具返回值 |
| 证据策略 | in-toto Statement v1 + DSSE + Ed25519；保留 unsigned preview |
| 明确延期 | 多租户服务、远程透明日志、组织 RBAC、通用 Gateway |

## 3. 竞争边界

OpenAI Agents SDK、Google ADK、Microsoft Agent Framework 等运行时已经支持工具审批、参数绑定、暂停恢复或 Trace。OpenGuardrails、CPEX 和 ToolHive 已覆盖策略执行、Gateway 与审计。Provetrail 已提供带密码学证明的可移植执行来源格式。

因此 MVP 不重复建设这些能力：

- 不与 Agent Runtime 竞争审批暂停和恢复机制；
- 不与策略引擎竞争 allow/deny 决策；
- 不与 MCP 平台竞争托管、身份、沙箱和网关；
- 不自行设计新的签名算法、签名封装或 JSON 规范化协议。

项目的差异点是把不同系统各自持有的事实关联起来，并对资源、操作、参数、时间和最终状态执行可解释的语义对账。

## 4. 目标与非目标

### 4.1 MVP 目标

- 定义版本化的 Approval、Dispatch、Outcome 和 Verdict 模型。
- 提供 Adapter 接口，将外部系统数据转换为核心模型。
- 对 GitHub 合并 PR 执行确定性字段级对账。
- 区分“调用已派发”“工具报告成功”和“外部状态已确认”。
- 输出机器可读的 Evidence 文档和逐项检查结果。
- 提供无网络、无数据库依赖的离线重新对账命令。
- 提供 MCP/JSON 参考输入 Adapter，而非完整 MCP Gateway。
- 为证据格式与 Provetrail/in-toto 的关系形成 ADR。
- 发布 JSON Schema，并提供可离线验证的签名 Evidence。

### 4.2 MVP 非目标

- 不提供 Agent 规划、记忆或多 Agent 编排。
- 不提供通用工具审批工作流或审批管理后台。
- 不提供通用授权、DLP、内容安全或 Guardrail。
- 不托管 MCP Server，不提供容器沙箱或 Kubernetes Operator。
- 不提供多租户 SaaS、组织 RBAC、计费或远程控制台。
- 不把 Agent Runtime 的 Trace 直接等同于外部副作用证明。
- 不自行设计新的签名算法、Merkle Log 或透明日志协议。
- 不在 MVP 中同时实现全部厂商 Adapter。

## 5. 目标用户与角色

### 5.1 平台工程师

负责部署 Agent Runtime、MCP 和审批系统，希望在不替换现有基础设施的前提下获得跨系统对账能力。

### 5.2 安全工程师

负责定义高风险操作的匹配规则，调查批准内容与实际执行之间的偏差，并验证最终资源状态。

### 5.3 审计或事件响应人员

使用导出的 Evidence 文档复现 Verdict，不需要访问原始 Runtime Session、审批数据库或 Agent 推理内容。

## 6. 核心术语

| 术语 | 含义 |
| --- | --- |
| Approval | 外部审批系统对特定操作签发的批准事实 |
| Dispatch | Agent Runtime、Gateway 或 Adapter 观察到的实际派发操作 |
| Outcome | 资源所有者或可信查询接口返回的最终状态 |
| Adapter | 将厂商或协议特定数据转换为核心模型的组件 |
| Reconciler | 对三个事实执行确定性语义匹配的纯逻辑组件 |
| Evidence | 输入事实、检查结果和 Verdict 的可移植文档 |
| Verdict | `verified`、`mismatch` 等最终对账结论 |

## 7. MVP 组件

1. **Core Model**：版本化的 Approval、Dispatch、Outcome、Check 和 Evidence 类型。
2. **Semantic Reconciler**：不依赖网络、数据库和 Agent 框架的纯对账逻辑。
3. **CLI**：从文件或标准输入导入事实并输出 Evidence。
4. **GitHub Outcome Verifier**：验证 PR、仓库、合并状态和 merge commit SHA。
5. **Adapter Contract**：约束输入来源、来源引用和规范化规则。
6. **Reference Adapters**：JSON 输入、MCP 调用事件和 GitHub Outcome 示例。

本地审批 CLI、MCP Proxy 和数据库属于参考集成或后续阶段，不是核心库的前置依赖。

## 8. 核心数据模型

### 8.1 通用 Action

Approval 和 Dispatch 必须共享以下规范化 Action 结构：

- `provider`：资源系统，例如 `github`；
- `operation`：规范化操作，例如 `merge_pull_request`；
- `resource`：资源身份字段；
- `parameters`：影响操作语义的参数。

GitHub 合并 PR 的 `resource` 至少包含：

- `owner`
- `repository`
- `pull_number`

`parameters` 至少包含：

- `merge_method`
- `target_branch`

### 8.2 Approval

必须至少包含：

- `schema_version`
- `approval_id`
- `source.type` 和 `source.reference`
- `decision`
- `issued_at`
- `expires_at`
- `action`

签名、审批人身份和约束可以由 Adapter 作为扩展字段提供。在核心签名格式确定前，系统不得把未验证的签名字段描述为可信。

### 8.3 Dispatch

必须至少包含：

- `schema_version`
- `dispatch_id`
- `runtime.type` 和 `runtime.reference`
- `approval_id`
- `observed_at`
- `action`

Dispatch 必须来自实际运行时事件或执行边界，不得从 Approval 复制生成。

### 8.4 Outcome

必须至少包含：

- `schema_version`
- `outcome_id`
- `source.type` 和 `source.reference`
- `dispatch_id`
- `observed_at`
- `status`
- `resource`
- `details`

GitHub 合并成功的 Outcome 必须包含 `merged: true` 和非空 `merge_commit_sha`。

### 8.5 Verdict

| Verdict | 含义 |
| --- | --- |
| `verified` | Approval、Dispatch 和 Outcome 全部匹配 |
| `mismatch` | 任一身份或语义字段不一致 |
| `expired` | Dispatch 发生时 Approval 已过期 |
| `unapproved` | Approval 不是明确批准状态，或关联不存在 |
| `execution_failed` | 外部系统确认操作失败 |
| `insufficient_evidence` | 缺少 Outcome 或没有适用的 Outcome Verifier |
| `integrity_failure` | 未来证据兼容层确认内容或签名损坏 |

`replayed` 属于需要状态存储的执法 Verdict，在加入持久化 Adapter 后实现，不属于第一个无状态纵向切片。

## 9. 功能需求

### 9.1 Adapter 与来源

- **FR-ADP-001**：每个输入必须声明来源类型和不可为空的来源引用。
- **FR-ADP-002**：Adapter 必须保留足以追溯原始记录的引用，但不得嵌入凭据。
- **FR-ADP-003**：核心模型不得依赖 OpenAI、Google、Microsoft 或 MCP 的内部类型。
- **FR-ADP-004**：未知字段可以被保留为扩展，但不得影响未声明的匹配语义。
- **FR-ADP-005**：解析失败必须产生明确错误，不得静默丢弃字段。

### 9.2 语义对账

- **FR-REC-001**：Reconciler 必须先验证 schema version 和必填字段。
- **FR-REC-002**：必须验证 Dispatch 引用的 `approval_id`。
- **FR-REC-003**：必须比较 provider、operation、resource 和 parameters。
- **FR-REC-004**：差异结果必须包含稳定的字段路径、期望值和实际值。
- **FR-REC-005**：Approval 有效期必须按 Dispatch 的 `observed_at` 判断，而非按复核时钟判断。
- **FR-REC-006**：Outcome 必须引用相同的 `dispatch_id`。
- **FR-REC-007**：Outcome 的资源身份必须与 Dispatch 一致。
- **FR-REC-008**：缺少适用 Verifier 时必须返回 `insufficient_evidence`。
- **FR-REC-009**：同一输入必须产生相同的检查顺序和 Verdict。

### 9.3 GitHub Outcome

- **FR-GH-001**：MVP 必须支持 `github/merge_pull_request`。
- **FR-GH-002**：必须匹配 owner、repository 和 pull_number。
- **FR-GH-003**：必须匹配 merge_method 和 target_branch 的派发语义。
- **FR-GH-004**：成功 Outcome 必须由资源所有者来源提供 `merged: true`。
- **FR-GH-005**：成功 Outcome 必须提供非空 merge commit SHA。
- **FR-GH-006**：工具返回成功但外部查询未确认时不得返回 `verified`。

### 9.4 CLI 与 Evidence

- **FR-CLI-001**：CLI 必须支持从三个 JSON 文件执行对账。
- **FR-CLI-002**：CLI 必须将完整 Evidence 输出到标准输出或指定文件。
- **FR-CLI-003**：`verified` 返回退出码 0，非 verified Verdict 返回退出码 1，输入错误返回退出码 2。
- **FR-EVD-001**：Evidence 必须包含全部规范化输入、逐项 Check、Verdict 和生成版本。
- **FR-EVD-002**：Evidence 必须明确标记当前证据是否经过密码学封装。
- **FR-EVD-003**：未签名预览格式不得被描述为防篡改证明。
- **FR-EVD-004**：Evidence 格式必须预留标准兼容层，不绑定具体 Runtime。
- **FR-EVD-005**：签名 Evidence 必须使用 in-toto Statement v1 与 DSSE 封装。
- **FR-EVD-006**：签名实现必须使用 Ed25519 成熟库，并提供独立离线验证命令。
- **FR-EVD-007**：验证器必须验证签名、key ID、predicate type 与 Evidence 摘要绑定，并重新执行确定性对账。

## 10. GitHub MVP 场景

### 10.1 成功路径

1. 审批系统批准合并 `acme/payments` 的 PR `123` 到 `main`，方式为 `squash`。
2. Runtime Adapter 观察到相同的实际 Dispatch。
3. GitHub Outcome Adapter 独立确认 PR `123` 已合并并取得 merge commit SHA。
4. Reconciler 输出 `verified` 和全部通过的 Check。

### 10.2 参数替换

审批为 PR `123`，实际 Dispatch 为 PR `124`。Reconciler 必须输出 `mismatch`，差异路径为 `action.resource.pull_number`。

### 10.3 只有工具成功响应

Runtime 表示工具调用成功，但没有 GitHub 状态查询结果。系统必须输出 `insufficient_evidence`，不能输出 `verified`。

### 10.4 外部执行失败

Approval 和 Dispatch 匹配，但 GitHub Outcome 明确表示未合并。系统必须输出 `execution_failed`。

## 11. 非功能需求

### 11.1 安全

- **NFR-SEC-001**：默认拒绝缺失、含糊或无法解析的身份字段。
- **NFR-SEC-002**：错误、日志和 Evidence 不得输出 Token、Cookie 或 Authorization Header。
- **NFR-SEC-003**：密码学兼容层必须复用公开标准和成熟实现。
- **NFR-SEC-004**：项目必须发布 threat model，区分“运行时声称”“工具响应”和“资源所有者确认”。

### 11.2 确定性与可移植性

- **NFR-DET-001**：核心对账不得访问网络、数据库或系统当前时间。
- **NFR-DET-002**：时间比较必须使用输入事件时间。
- **NFR-DET-003**：相同输入的 Verdict 和 Check 顺序必须一致。
- **NFR-COMP-001**：公开模型必须版本化。
- **NFR-COMP-002**：GitHub 特定逻辑必须位于 Verifier/Adapter 层。
- **NFR-COMP-003**：核心包必须可以被 CLI 以外的宿主直接调用。

### 11.3 可运维性

- **NFR-OPS-001**：MVP 必须能在无云账户和无外部数据库的环境中运行模拟演示。
- **NFR-OPS-002**：语义 Reconciler 不得依赖网络或数据库；签名兼容层可以依赖成熟密码学包。
- **NFR-OPS-003**：README 必须提供 15 分钟内可运行的示例。

## 12. 信任模型

### 12.1 核心信任假设

- Adapter 能访问它所声明来源的真实记录。
- Approval、Dispatch 和 Outcome 的来源引用可供调查人员追溯。
- Outcome 来源比 Agent 自报的工具结果更接近资源所有者。
- 未签名 JSON Evidence 只是可重放输入，不是防篡改证明；签名 Evidence 的可信度取决于公钥分发与来源 Adapter。

### 12.2 必须检测

- Approval 与 Dispatch 的 ID 错配。
- provider、operation、资源或参数被替换。
- Dispatch 发生在 Approval 过期后。
- Outcome 绑定到其他 Dispatch。
- Outcome 资源与 Dispatch 不一致。
- 外部状态缺失、失败或不足以确认副作用。

### 12.3 不保证检测

- 三个来源同时被同一攻击者控制并提供一致假数据。
- 外部服务自身被完全攻破。
- Adapter 在规范化前伪造或删除原始字段。
- 未签名 Evidence 文件在生成后被整体替换。

## 13. MVP 验收标准

1. CLI 可以使用三个示例 JSON 文件完成 GitHub PR 对账。
2. 完全匹配且外部确认成功时输出 `verified` 和退出码 0。
3. PR 编号、仓库、目标分支或合并方式变化时输出字段级 `mismatch` 和退出码 1。
4. Approval 过期时输出 `expired`。
5. 缺少 Outcome 时输出 `insufficient_evidence`。
6. GitHub 明确未合并时输出 `execution_failed`。
7. 核心单元测试无需网络或数据库；签名测试使用声明的密码学依赖。
8. 未签名 Evidence 明确标记为 `unsigned-preview`。
9. 签名 Evidence 使用 `in-toto-dsse`，修改 payload 或使用错误公钥时验证失败。
10. ADR 明确记录为何不自创密码学证据格式以及所选标准。
11. README 能让新用户在 15 分钟内完成对账、签名和离线验证。

## 14. 开发阶段

### 阶段 1：无状态纵向切片

- 核心模型、GitHub Reconciler、CLI、示例和单元测试。
- 输出 unsigned Evidence preview。
- 完成范围与证据兼容性 ADR。

### 阶段 2：Adapter SDK

- 定义 Approval、Runtime 和 Outcome Adapter 接口。
- 实现 MCP Dispatch 参考 Adapter 和 GitHub Outcome Adapter。
- 增加原始来源摘要和秘密过滤。

### 阶段 3：标准证据兼容层

- 发布 Approval、Dispatch、Outcome、Evidence 与 DSSE Envelope JSON Schema。
- 使用 in-toto Statement v1 + DSSE 封装 Evidence。
- 提供 Ed25519 密钥生成、签名与离线验证命令。
- 后续增加 KMS、Sigstore、Provetrail profile 或多签支持。

### 阶段 4：执法与状态

- 参考 MCP Enforcer Adapter。
- Approval 消耗和重放检测。
- SQLite 或外部状态存储接口。

## 15. 待后续 ADR

- 是否增加 Provetrail profile、Sigstore 身份或 SCITT 发布层。
- Adapter 原始记录摘要和来源认证方式。
- 首个正式 Runtime Adapter 选择 OpenAI Agents SDK、Google ADK 还是原生 MCP。
- GitHub Outcome 使用 REST、GraphQL 还是 GitHub App 事件。
- 约束表达是否需要 CEL；MVP 仅支持精确匹配。
- 长期实现语言与单二进制发布策略。

## 16. 范围判断原则

任何新功能进入核心前都必须满足至少一项：

1. 提高 Approval、Dispatch 和 Outcome 之间的可比性；
2. 提高来源可追溯性或最终状态可信度；
3. 提高跨 Runtime、审批系统或资源系统的可移植性。

审批 UI、Agent 编排、通用策略和基础设施托管默认由外部项目承担。
