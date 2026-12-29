# 新活动与词库的数据口径

以下平台事实依据 2026-12-29 SparkX AI MCP 工具说明及只读查询；接口变化时重核。先调用 `get_user_authorized_context`，只使用返回的授权 profile ID。

- `get_entity_metadata(entity=campaign)` 可读取 `campaignId`、`campaignName`、`campaignType`、`targetingType`、`campaignState`、`processStatus`、`startDate` 等，但 2026-12-29 查询时 `createTime` 不在可选字段中。`startDate` 是投放起始日期，不等于创建时间。需创建事件、可靠操作日志或用户提供的活动清单识别“本周新建”；缺失时标待确认。
- 继续用 `get_entity_metadata` 查目标广告组、推广商品、现有关键词与否词，处理所有分页；内部 `campaignId` / `adGroupId` 与 Amazon ID 不混用。只靠活动名不推断产品线；商品归属、站点与词库绑定共同核对。
- `get_keyword_list` 只列普通非规则型词库，列表不含词文本；详情用 `include=keywords` 按页取完。`keywordListId` 是复制入广告组所需 ID。词库关键词无匹配方式、品牌标签；匹配方式由目标投放场景指定。源词库更新不会自动更新已复制的目标词。
- 当前 `batch_update_ads` 的 `keyword/negativeKeyword + createFromKeywordList` 是一次性复制，需要目标、匹配方式与词库 ID；确认流程先预览再提交，第二阶段若词库变化会拒绝。SP 自动活动不能承接优质关键词；SP/SB 手动关键词广告组可按其能力承接。否词可在支持的活动/广告组层级应用，SD 或不支持的组合不得套用 SP/SB 的规则。
- 新建活动时也可能由 `create_sp_sb_campaign` 或 `create_sp_ad_group` 引用词库；这属于**创建时预埋**而非对已建活动补种。不同创建工具的原子性、同步状态和词库数量限制不同，执行者需按当时接口说明核对，不可用一种路径的结果代表另一种。
