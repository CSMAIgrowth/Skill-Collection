# 定向收割的数据口径

使用 SparkX AI MCP 时先以 `get_user_authorized_context` 确认 profile、站点、币种、时区和权限。以下字段与限制依据 2026-12-29 只读验证及工具说明，接口变化时重核。

- `get_ads_perf(factEntity=searchTerm)` 的搜索词与广告组维度为 `p.query_`、`p.adGroupId_`；无分组只得整体汇总。事实表 `p.adGroupId_` 是 Amazon ID；`get_entity_metadata(entity=productAd)` 的 `adGroupId` 是本地 ID，应经 `entity=adGroup` 的 `amazonAdGroupId` 映射。分页未读完标部分记录。
- 多商品广告组的搜索词销售/订单属于广告组，不能当作单 ASIN 归因。应核对目标组内商品与来源词意图；单品表现另用 `factEntity=productAd`，但它不是逐词数据。
- `get_entity_metadata(entity=adGroup/keyword/negativeKeyword/productAd)` 用于目标组唯一性、状态、现有精准词与否词、商品映射。当前配置不是历史全程配置；审批后执行前必须再读。
- ACoS = 广告花费 ÷ 归因销售额；销售额为零或未知时是 `None`。CPC = 花费 ÷ 点击；点击为零或未知时是 `None`。同站点、币种和兼容窗口内比较；归因未成熟时不宣称达标。
- 客户配置的来源、目标、门槛和不收割词属于参数层，不是平台通用规则。市场词信号不能代替来源活动实际订单。
