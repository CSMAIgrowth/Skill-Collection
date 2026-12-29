# 季节词切换的数据口径

以下是 2026-12-29 SparkX AI MCP 工具说明及只读查询得到的平台边界，未来接口变化时重核。先经 `get_user_authorized_context` 确定授权店铺和时区。

- `get_keyword_list` 列表仅有词库元数据、ID 与词数；详情 `include=keywords` 需分页拉完。仅支持普通非规则型词库。词库本身没有匹配方式，不能仅靠库名推断否词级别和作用层级。
- `get_entity_metadata(entity=negativeKeyword)` 可读 `negativeKeywordId`、`keywordText`、`matchType`、`campaignId`、`adGroupId`、`businessType`、`negativeKeywordState` 等。2026-12-29 实测 `createTime` 不是可选字段；当前否词状态不能证明何时、由谁添加。单店总量很大，必须缩小目标范围并处理分页，不能拿首页当全量。
- `get_ads_perf(factEntity=searchTerm)` 可用于指定时间窗口的搜索词表现；指标常在广告组/活动粒度，需要核对 ID 映射与多商品归因。近 14 天只是源卡片默认观察窗，归因未成熟、缺失分母或自然流量影响应标不确定。
- `batch_update_ads` 可对支持的否词对象创建或更新状态；实际“释放”的动作取决于平台、广告类型与层级。SP/SB 能力不同，SB 否词不能暂停；归档可能不可逆。必须先锁定具体否词 ID 与恢复方案，再按当前接口说明生成执行请求。不要把“从词库删除”当成解除已复制到活动中的否词。
- 当前否词可能同时存在活动级与广告组级，也可能有词组覆盖或其他否词规则；释放一条后需检查其他层是否仍阻断。词库只作候选来源，最终执行以目标当前配置为准。
