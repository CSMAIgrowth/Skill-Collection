# 新词测试龄与词级表现口径

以下平台边界依据 2026-12-29 SparkX AI MCP 工具说明及只读调用，接口变化时重核。先调用 `get_user_authorized_context` 确认授权店铺、站点、时区与币种。

- `get_entity_metadata(entity=keyword)` 可读 `keywordId`、`amazonKeywordId`、`keywordText`、`matchType`、`keywordState`、`campaignId`、`adGroupId`、`keywordBid`、`keywordCurrentBid` 等。2026-12-29 实测 `createTime`、`startDate`、`processStatus` 不属于关键词可选字段；不能从当前元数据推出新增日期。需经对象 ID 对齐的创建/启用日志、事件或带时间完整快照；没有则“测试龄未知”。
- `get_ads_perf(factEntity=target, queryType=keyword)` 2026-12-29 只读调用可返回关键词投放目标粒度的 `Impressions`、`Clicks` 与 `targetId`、`targetText`。同日单条只读抽样用 `get_entity_metadata(entity=keyword, filters={amazonKeywordId: targetId})` 找到一条且 Amazon ID 相等，证明这条样本的桥接路径可用；不能据此声称全店无例外。正式运行须逐项核对 ID、店铺和结果唯一性，不能按词面或广告组相似就合并，也不能把广告组指标当单词指标。分页、日期和报告延迟需记录。
- 活动/广告组/商品广告的状态、预算和投放资格影响递送。报告某词“七天没量”前，要区分从创建到现在的日历天数与真正可投放天数；异常暂停、Amazon 同步待定和预算触顶应作为单独候选原因。
- `min_impr` 与 `min_clicks` 使用逻辑“曝光低于阈值**或**点击低于阈值”。曝光达标但点击低时，优先讨论相关性、展示与样本，不直接以“提高竞价”解释。缺失指标为未知，真实 0 才写 0。
