# 数据口径与来源判定

使用 SparkX AI MCP 时先以 `get_user_authorized_context` 确认 profile、站点、时区与权限。以下接口语义依据 2026-12-29 的只读查询及工具说明，接口变更时重核。

- `get_entity_metadata(entity=negativeKeyword)` 能读当前否定关键词、层级、匹配类型和状态；`entity=negativeTarget` 能读否定商品及类型。两者是当前状态，不直接证明新增时间或 AI 操作主体。本次接口返回分页；须限定范围并按 `hasNextPage` 处理。
- 2026-12-29 只读核对：`negativeKeyword` 允许 `negativeKeywordId`、`keywordText`、`matchType`、`campaignId`、`adGroupId`、`negativeKeywordState` 等字段，`createTime` 不可选。当前状态不足以划出“否定前 60 天”。可靠否定时间需另有可核验日志或带时间的完整快照；没有则只报历史表现线索。
- `get_operation_log` 可查询变更记录，但 `entities` 当前不接受 `negativeKeyword`，使用 `target` 时可能同时返回关键词出价等其他操作，且宽范围结果会截断。不能把一条普通 target 日志当作 AI 否词证据；必须验证操作类型、对象 ID、时间和操作者。若日志无对应记录，可用有版本与时间的前后完整快照识别新增，但仍不能仅凭差集判定操作者为 AI。
- 否定前表现需按同一广告对象、窗口和币种核对。ACoS = 广告花费 ÷ 归因销售额，销售额为零或未知时是 `None`。关键词搜索词表现与否定商品定向表现分开；作用层级不同不可直接拼接。
- 白名单是客户配置，需注明版本、适用商品和匹配方式；命中只提高复核优先级。资料缺失时记录未知、部分覆盖与补证路径，不将其静默当作零或“未发生”。
- “原 AI 否词周检”默认按 `lookback=7` 识别近期新增；“原误否词捞回”默认按 `days=60` 回看否定前表现，触发可设月度。这两个窗口目的不同，不可互换。合并仅共享判定机制，不将人工操作写成 AI 操作。
