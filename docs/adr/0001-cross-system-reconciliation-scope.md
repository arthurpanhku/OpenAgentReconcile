# ADR 0001：核心范围采用跨系统对账

- 状态：Accepted
- 日期：2025-01-01

## 背景

主流 Agent Runtime 已提供工具审批、暂停恢复和 Trace；开源 Gateway 已提供策略执行、MCP 阻断和审计。继续实现另一个通用审批代理会直接与 OpenAI Agents SDK、Google ADK、Microsoft Agent Framework、OpenGuardrails、CPEX 和 ToolHive 重叠。

## 决策

OpenAgentReconcile 核心只负责规范化并对账三类事实：

1. 外部审批系统提供的 Approval；
2. Agent Runtime 或执行边界提供的 Dispatch；
3. GitHub 等资源所有者提供的 Outcome。

MCP Proxy、本地审批和状态数据库作为参考 Adapter 或后续执法组件，不是核心库的前置依赖。

## 结果

- 核心逻辑可以离线、无状态运行。
- 厂商集成通过 Adapter 完成。
- 第一版只支持 GitHub 合并 PR 的精确语义匹配。
- 阻断和重放检测需要 Adapter 或状态层，后续实现。

