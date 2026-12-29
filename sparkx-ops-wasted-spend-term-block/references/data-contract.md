# 搜索词与否定建议的数据口径

使用 SparkX AI MCP 前先以 `get_user_authorized_context` 确认 profile、币种和权限。本文件依据 2026-12-29 的只读工具说明与验证；接口变化时重核。

- `get_ads_perf(factEntity=searchTerm)` 的搜索词与广告组分组字段为 `p.query_`、`p.adGroupId_`；无分组的结果只是整体汇总。返回分页时按 `hasNextPage` 继续，否则明确标“部分记录”。
- 若按商品范围筛查，`get_entity_metadata(entity=productAd)` 先返回本地 `adGroupId`；再通过 `entity=adGroup` 得到 `amazonAdGroupId`，用于过滤事实表 `p.adGroupId_`。多商品组的搜索词指标仍是广告组范围，不能算作单个 ASIN 的订单。
- `get_entity_metadata(entity=keyword/negativeKeyword)` 用于核对正向关键词、已有否词、匹配类型和作用层级；当前配置不证明历史全程状态。必要时查 `get_operation_log`，但日志截断要继续缩小范围，不把缺记录当没有变化。
- 本窗口订单为 0 只说明该窗口记录为零；空值、未授权或归因未成熟应记 `未知`。ACoS = 花费 ÷ 归因销售额，销售额为零或未知则为 `None`。不同币种、不同归因窗不直接比较。
- 建议精准或词组否定前需核对影响范围；同组正向关键词和保护词的冲突必须显式列出。默认阈值是候选筛选参数，不是客户签字红线或直接写入许可。
