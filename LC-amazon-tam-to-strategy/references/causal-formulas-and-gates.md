# 因果公式账本、弹性方程与八道安全闸门

本文件是 `amazon-tam-to-strategy` 技能的**唯一权威公式源**。数据编译器、策略路由器与前端互动沙盘必须严格共享同一套公式与阈值，严禁前后端各写一套规则。

---

## 一、Layer 0 ~ Layer 1：通道分流与双尺度去重 TAM

### 1.1 物理通道硬分流（优先级严格递增）
对于 `(Country, Parent ASIN)` 下的每一条搜索词或定投目标 `q`（小写去首尾空格）：
1. 若 `q` 包含客户自有品牌词库任一词元 → **`brand_defense`（品牌防御词）**
2. 否则若 `q` 匹配 `^b0[a-z0-9]{8}$` → **`pdp_target`（非搜索商详定投）**
3. 否则 → **`search_intent`（站内搜索词盘）**

### 1.2 六轴通用语义聚类（仅作用于 `search_intent`）
按以下 6 个语义维度归类（具体词典可按卖家类目由配置文件注入，长尾残差归入 `long_tail_residual`）：
1. 核心精准品类 / 材质词
2. 买家痛点 / 使用场景词
3. 尺码规格 / 多件装 / 礼盒词
4. 竞品品牌搜索词（注：仅纯搜索词，与 `pdp_target` 彻底分开）
5. 邻近替代品类 / 跨材质词
6. 泛类目大词 + 长尾残差池（残差占该父体广告费 `> 20%` 时标记 `tail_audit_warn = true`）

### 1.3 国家级去重 TAM 与重算倍数
- `store_dedup_search_vol = Σ_{unique q in Country} vol(q)`
- `core_naive_sum_vol = Σ_{Parent in Country} Σ_{q in Parent} vol(q)`
- `overlap_inflation_ratio = core_naive_sum_vol / core_dedup_vol`

---

## 二、Layer 2：通道差异化「可买广告曝光」上限

1. **`search_intent` 通道（经验边界约束法）**：
   - `monopoly_penalty = 1 - min(0.70, 0.50 * monopoly_head_rate)`（无 ABA 垄断率时默认 `monopoly_head_rate = 0.30`）
   - `achievable_ad_imp_ceiling = max(ad_imp, int(mkt_imp * 0.22 * monopoly_penalty))`
   - `ad_imp_ceiling_util_pct = min(100.0, ad_imp / achievable_ad_imp_ceiling * 100)`
   - **注**：`22%` 广告坑位上限为行业经验先验，预留受控预算实验校准系数 `slot_cap_calibrated`。
2. **`pdp_target` 与 `brand_defense` 通道**：
   - **不适用搜索坑位上限**：`achievable_ad_imp_ceiling = null`，`ad_imp_ceiling_util_pct = null`，`tam_search_vol` 仅作参考或标明「商详页定投（非搜索词盘）」，杜绝假 `100%` 饱和失真。
3. **竞价生态校验**：
   - `cpc_to_price_pct = (avg_cpc / net_price_local) * 100`
   - `price_gap_vs_mkt_pct = ((hm_median_price - mkt_median_price) / mkt_median_price) * 100`

---

## 三、Layer 3：SQP 四段漏斗二元归因与 Halo 飞轮

### 3.1 四段份额与二元拆解
对任意有 SQP 观测的单元或子市场：
- 曝光份额 `SOI = asin_imp / mkt_imp`
- 点击份额 `SOC = asin_clicks / mkt_clicks`
- 加购份额 `SOA = asin_carts / mkt_carts`
- 购买份额 `SOP = asin_purchases / mkt_purchases`
- **货架总放大倍数**：`total_amp = SOP / SOI = RelCTR * RelCVR`
  - **搜索结果吸引力**：`RelCTR = SOC / SOI`（`< 0.85` 提示主图/标题/标价/评分吸引力不足）
  - **商详结账转化力**：`RelCVR = SOP / SOC`（`< 0.85` 提示材质预期落差/价格跳失/详情页与差评问题）

### 3.2 Halo 广告带动自然单（3 周累计实证口径）
- 定义：每新增 `1` 单广告归因订单，在**当周加后两周（共 3 周累计）**内额外撬动的自然订单数为 `γ`，总增量乘数为 `1 + γ`。
- 默认使用经验贝叶斯部分合并实证值 `γ_emp`（样本稀缺新品回退全店合并均值），前端同步提供战略假设对照档 `γ_16x = 0.60`（`1.60x`）。
- **因果对称性**：削减 `ΔAdOrders` 广告单时，必须同步扣减 `ΔNatOrders = ΔAdOrders * γ` 的连带自然单流失。

---

## 四、Layer 4：同口径会计恒等式与双毛利基线

### 4.1 杜绝三大隐藏误差的口径规范
1. **单品真实件/单比**：`unit_upo = m30_units / m30_orders`（绝不用国家均值替代差异单品）。
2. **订单数核对**：若广告报表字段本身已是订单数（如 `ad_order_quantity + nature_order_items == m30_orders`），**严禁再次除以 `unit_upo`**。
3. **同口径退货对齐（消除退货双重扣减）**：
   - 当 ERP 单件贡献 `unit_contribution` **已经扣除了退货损益**并按毛发货件数分摊时：
     - **毛单广告前毛利**：`order_gp_gross = uc_effective * unit_upo`
     - **毛单含自然增量 CPA**：`halo_cpa_gross = ad_spend / (ad_orders * (1 + γ))`
     - **毛单纯广告 CPA**：`ad_cpa_gross = ad_spend / ad_orders`
     - **毛单全盘混合 CPA**：`blended_cpa_gross = ad_spend / total_orders`
     - **等价净留存单口径（去除退货单）**：`order_gp_net = order_gp_gross / (1 - ret_rate)`，`halo_cpa_net = halo_cpa_gross / (1 - ret_rate)`。
   - **会计恒等检验**：两种口径下 `halo_cpa_gross <= order_gp_gross ⟺ halo_cpa_net <= order_gp_net`，保证盈亏判定绝对一致，不重复扣减退货率。

### 4.2 双毛利基线与成本隔离
- **基线 A（近 30 天实时/大促期）**：`uc_effective = raw_uc`（若 `cost_recorded = true`，完全锁定）；否则 `raw_uc - net_price * cogs_pct`（标注 `(估)`）。
- **基线 B（非大促常态月）**：取完整非大促月利润报表 `oct_asp * oct_pre`（若 `cost_recorded = true`，锁定）；否则 `oct_asp * (oct_pre - cogs_pct)`（标注 `(估)`）。
- **含税广告保本线换算**：`breakeven_acos = pre_margin_pct / (1 + site_vat)`。

---

## 五、Layer 5：100% MECE 双层转化策略路由

### 5.1 上位层：单元经营态（直连八道安全闸门 G1 至 G8）
- **`R1 售价倒挂/重构先行`**（命中 `G3 广告付不起` 或 `G5 亏损红线` 且 `order_gp <= 0`）：先改价或切多件装，禁止任何广告加码。
- **`R2 断货控速`**（命中 `G1 库存 < 30 天`）：单元倍数乘 `0.6`、关动态预算、严禁放量（`< 14 天` 仅留品牌防御词）。
- **`R3 积压换挡`**（命中 `G6 可售 > 120 天`）：严禁亏本砸广告冲量，改用促销券加速周转，亏本清仓必须老板拍板。
- **`R4 缺成本冻结扩量`**（命中 `G2 缺成本`）：增长类意图冻结上调，优先出「补录 BOM 成本」任务；收缩控费动作照常允许。
- **`R0 正常可经营`**：按子市场打法自由扩量或控费。
- （注：`G4 步长` 约束单次调幅常规 `<= 20%`、切季 `<= 50%`；`G7 双边冲突` 与 `G8 缺广告位` 直接冻结首位加价。）

### 5.2 下位层：子市场转化打法（严格优先级 P1 → P6，0 死区、0 冲突）
给定当前激活基线的 `order_gp` 与当前激活 Halo 档的 `halo_cpa`：
1. **P1**：`channel == "brand_defense"` → **`T1 品牌防御防蚕食`**（仅守核心品牌词，不盲目扩量）
2. **P2**：`ad_spend < 20` → **`T6 自然收割低广观察`**（当前低花费或自然主导，维持低耗观察）
3. **P3**：`order_gp <= 0` → **`T4 倒挂限流待调价`**（广告前单单已亏，任何投放都在放大亏损，先调价或切装）
4. **P4**：`(ad_orders < 1)` **或** `(channel == "search_intent" and total_amp is not None and total_amp < 0.85 and halo_cpa > order_gp)` → **`T3 货架衰减/无单·精准止漏`**
   - 细分诊断：`ad_orders < 1` → **纯烧无单关停**；`RelCTR < 0.85 and (RelCVR is None or RelCTR <= RelCVR)` → **优先修主图与价格吸引力**；否则 → **优先修商详材质预期与差评**。
5. **P5**：`halo_cpa is not None and halo_cpa <= order_gp` → **`T5 盈利引擎优先扩量`**
   - 细分通道：`channel == "pdp_target"` → **商详 PDP 放量**；否则 → **搜索词扩量**（若上位层命中 `R2` 或 `R4`，自动挂「闸门限流·先补货/补成本再扩量」提示）。
6. **P6**：其余全部情形 → **`T2 转化健康但买贵·精准控费`**（商品转化正常，病根在出价或竞价池偏贵，降竞价/控首位/切精准而非一刀切关停）。

---

## 六、通用互动沙盘显式弹性方程（全部标明 `(假设·可调)`）

1. **搜索通道预算/曝光杠杆（`ΔB_pct`）**：
   - 当利用率 `u` 逼近 `100%` 时施加非线性边际 CPC 递增：`cpc_mult = 1 + 0.45 * max(0, u_new - 0.55)^2`，且广告曝光硬封顶于 `achievable_ad_imp_ceiling`。
   - 减预算削减低效尾词，订单按 `0.88x` 比例减少并对称扣除 `ΔAdOrders * γ` 自然单；加预算新增广告单同步增加 `ΔAdOrders * γ` 自然单。
2. **商详 PDP 通道预算杠杆**：无 `22%` 搜索硬顶，增量订单按边际质量递减 `Δ^0.85` 估算。
3. **竞价/出价控费杠杆（`ΔBid_pct`）**：显式暴露竞价曝光弹性 `e_bid`（默认 `0.65`，可调）：`imp_mult = (1 + ΔBid_pct)^e_bid`，`cpc_new = cpc * (1 + ΔBid_pct)`。
4. **调价杠杆二元拆分**：
   - **同款恢复常态价**：采购与 FBA 不变，`Δuc = Δnet_price * (1 - referral_rate)`；需求弹性较温和（默认 `-0.22` 价升量降）。
   - **升级多件装 / 礼盒装**：增量价格同步扣除 `referral_rate + 0.85 * cogs_pct` 与续重配送费 `min(0.65, Δnet_price * 0.08)`，需求弹性 `-0.32`。
5. **积压清库换挡（`ukCut` 等压广转券）**：将压缩广告费的 `65%` 转为站内促销券，按显式假设的「单单促销券获客成本」（默认 `0.50` 原币/单，可调）估算清库增量订单，扣减 Halo 自然流失后实时联动对应库存池可售天数 `days_cover`。
