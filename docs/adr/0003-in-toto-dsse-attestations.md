# ADR 0003：使用 in-toto Statement 与 DSSE 封装签名证据

- 状态：Accepted
- 日期：2026-12-20

## 背景

阶段 1 的 `unsigned-preview` Evidence 可以重放语义对账，但无法证明文件在
生成后没有被修改。ADR 0002 要求在增加签名功能前选择已有的证据与签名
标准，而不是给 JSON 自创签名字段或序列化协议。

OAR 需要满足以下约束：

- 离线生成和验证；
- 对签名字节有无歧义定义；
- 不绑定特定 Agent Runtime；
- 可以被现有供应链证据工具理解或扩展；
- 使用成熟密码学实现。

## 决策

OAR 签名证据采用：

1. **in-toto Statement v1** 作为声明结构；
2. **DSSE** 作为签名封装和 Pre-Authentication Encoding；
3. **Ed25519** 作为首个支持的签名算法；
4. `https://openagentreconcile.dev/attestation/reconciliation/v1alpha1`
   作为版本化 predicate type；
5. OAR Evidence 作为 Statement predicate；
6. 规范化 Evidence 的 SHA-256 作为唯一 subject 的摘要；
7. Ed25519 原始公钥 SHA-256 作为 `keyid`。
8. **RFC 8785 JSON Canonicalization Scheme (JCS)** 生成确定的 payload 与摘要字节。

未签名 Evidence 继续使用 `unsigned-preview`。签名 predicate 中的
`evidence_format` 必须是 `in-toto-dsse`。

实现使用 Python `cryptography` 与 `rfc8785` 包，不实现新的椭圆曲线、签名
算法或 JSON 规范化协议。私钥采用
PKCS#8 PEM，公钥采用 SubjectPublicKeyInfo PEM。`oar keygen` 默认以 `0600`
创建私钥，并拒绝覆盖已有密钥。

## 验证边界

`oar verify` 验证：

- DSSE payload type；
- 与指定公钥匹配的 key ID；
- Ed25519 签名；
- in-toto Statement 和 predicate type；
- Evidence schema version 与格式标记；
- subject 名称和 Evidence SHA-256 绑定。
- 重新执行确定性 Reconciler，并比较规范化后的 Checks 与 Verdict。
  该条已由 [ADR 0004](0004-replay-semantics-versioning.md) 修订：比较只覆盖
  语义核心（不含 Check 的 `message`），且仅在证据记录的 `reconciler_version`
  与当前实现一致时执行。

签名只证明持有该私钥的一方封装了这些字节。它不证明 Approval、Dispatch 或
Outcome 的来源真实，也不证明签名密钥值得信任。部署方必须通过独立渠道分发
和信任公钥。

## 结果

- 项目增加 `cryptography` 运行依赖。
- 签名证据可由离线 CLI 独立验证。
- DSSE payload 保留完整 OAR 检查结果和 Verdict。
- 未来可以增加 KMS、Sigstore 或多签支持，而无需更改 Reconciler。
- Provetrail 兼容性仍可作为未来 profile 实现，但不是当前签名格式的前置条件。

后续 [ADR 0004](0004-replay-semantics-versioning.md) 修订了重放比较的范围，
以使签名证据在 Reconciler 措辞变化时保持可验证。
