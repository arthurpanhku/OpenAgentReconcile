# ADR 0002：不在 MVP 中自创密码学证据格式

- 状态：Accepted
- 日期：2025-01-01

## 背景

Provetrail 已定义可移植、第三方可验证的 Agent 执行来源记录，并采用确定性 CBOR、COSE、Ed25519 和 Merkle 证明。in-toto 与 SCITT 也提供成熟的声明和供应链证据模型。自行发布另一套 JSON 哈希链和签名协议会增加实现风险和生态碎片。

## 决策

阶段 1 输出明确标记为 `unsigned-preview` 的 JSON Evidence。该格式用于调试、测试和确定核心语义，不声称防篡改。

正式签名功能开始前必须完成兼容性研究，并在后续 ADR 中选择：

- Provetrail profile；
- in-toto Statement predicate；
- 或能够说明必要性的组合封装。

## 结果

- 当前核心模型不依赖特定密码学库。
- unsigned preview 不能作为合规证明。
- 稳定证据格式可能与 v1alpha1 JSON 不兼容，因此必须保持明确版本号。

后续 [ADR 0003](0003-in-toto-dsse-attestations.md) 完成了该兼容性选择：
使用 in-toto Statement v1 作为声明结构、DSSE 作为签名封装，并将 OAR
Evidence 作为版本化 predicate。

