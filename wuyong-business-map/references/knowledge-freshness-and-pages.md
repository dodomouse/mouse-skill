# Knowledge Freshness, Coverage and Pages

在 source digest/state 改变、生成/校验 Knowledge Page、计算 coverage 或刷新 projection 时读取。

Source 状态：unchanged/changed/stale/unavailable/superseded。改变只传播到依赖 claim、entity、
relationship、page 和 CONTEXT；canonical record 不被静默删除。Claim 使用
current/review_required/conflict/superseded/stale。

Coverage 只按 identity、definition、purpose、relationships、business_rules、workflow、
inputs_outputs、constraints、verification、source_coverage 统计 missing/candidate/reviewed/conflict/
verification_gap，不生成总分，也不补造缺失资料。

Knowledge Page 内容由强模型合成；manifest 保存 page/subject/claim/relation/gap/source refs、content
digest 与 generated-from digest。缺任一 canonical ref、引用非 reviewed claim 或源变化时页面不得
保持 current。页面和 CONTEXT 都是 generated projection，不是 Source of Truth。
