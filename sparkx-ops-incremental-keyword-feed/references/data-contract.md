# 数据口径与可复核字段

本文件只描述方法，不包含客户数据或凭据。使用 SparkX AI MCP 时先以 `get_user_authorized_context` 确认 profile、站点、币种、时区及工具权限。

- `get_ads_perf(factEntity=searchTerm)` 提供店铺广告搜索词花费、点击、销售与订单。查询需显式给窗口和维度；该 fact 的词和广告组分组字段分别为 `p.query_`、`p.adGroupId_`。未分组只得到整体汇总。分页未取完须标“部分记录”。
- 商品范围不能直接把 searchTerm 归因为单个 ASIN。先用 `get_entity_metadata(entity=productAd)` 在目标 ASIN 范围取全**本地** `adGroupId`，再用 `get_entity_metadata(entity=adGroup)` 映射成 `amazonAdGroupId`，以 Amazon ID 过滤搜索词事实表的 `p.adGroupId_`。不能把本地 ID 直接传入事实表并把空结果当成零。结果仍是**广告组范围**指标；若一组含多个商品，不能把该组订单说成目标商品订单。单商品广告表现需用 `factEntity=productAd`，但它不是逐搜索词归因。
- `get_entity_metadata` 用于查询当前关键词、否词和广告组等配置；当前状态不等于历史全程状态。`get_keyword_list` 列表模式不返回词文本，详情需读取关键词并分页。
- SQP/ABA 是周粒度的市场与自家搜索数据；SQP 同时含广告和自然，不能称为纯自然订单。ABA 排名不是搜索量；第三方关键词指标要单独标“估计”。
- ACoS = 同币种同窗口的广告花费 ÷ 广告归因销售额；销售额为零或未知则为 `None`。CPC = 花费 ÷ 点击；点击为零或未知则为 `None`。不同站点和币种分开处理。
- 每个结论记录来源、字段值、窗口、对象、比较基线、分页/覆盖状态和不确定性。客户目标、阈值、排期和权限属于客户配置，不写死为通用规则。

上述字段与边界依据 2026-12-29 SparkX AI MCP 工具返回的字段校验提示及只读查询；本地/ Amazon ID 的转换已用授权商品范围映射和非空搜索词结果验证。适用当时接口版本，接口改版时重核。权限缺失时不构造私有 HTTP 请求或猜测字段。
