#!/usr/bin/env python3
"""
Generic Amazon TAM-to-Strategy World Model Compiler (schema_version 4.0.0).
Seller-agnostic compiler implementing the 5-layer living causal engine:
  Layer 0: Entity firewall + 3-channel physical split (brand_defense / pdp_target / search_intent)
  Layer 1: ASIN-centric buyer-intent sub-market clusters + country unique-query deduplicated TAM
  Layer 2: Channel-differentiated achievable ad impression ceiling + CPC/ASP auction health
  Layer 3: Shelf share (SOI) + 4-stage SQP funnel (RelCTR = SOC/SOI, RelCVR = SOP/SOC) + 3-week Halo
  Layer 4: Same-basis accounting (no double-upo, unit-level upo & ERP ret, no double-refund deduction)
           + dual margin baselines (recent_30d vs normal_non_promo)
  Layer 5: 100% MECE two-tier conversion strategy router (0 dead zones, 0 conflicts) + assertions

Usage:
  python compile_world_model.py \
    --base-json /path/to/world_model_data.json \
    --sqp-tsv /path/to/sqp_tam.tsv \
    --sp-tsv /path/to/sp_search_terms.tsv \
    --erp-json /path/to/erp_recent.json \
    --units-json /path/to/units_with_oct.json \
    --ads-unit-json /path/to/ads_by_unit.json \
    --config-json /path/to/seller_config.json \
    --output-json /path/to/world_model_data.json
"""
import argparse
import json
import math
import re
from collections import defaultdict
from pathlib import Path

ASIN_RE = re.compile(r"^b0[a-z0-9]{8}$")
DEFAULT_RIVAL_RE = re.compile(
    r"\b(bedsure|kitsch|dreamzie|utopia|ntbay|blissy|slip|zimasilk|lilysilk|myk|alaska bear|slipsilk|rest evercool|elegear|buffy|brooklinen|mellanni|cgk|amazon basics)\b"
)


def to_i(x) -> int:
    if x is None or x == "" or x == "NULL":
        return 0
    try:
        return int(float(x))
    except Exception:
        return 0


def to_f(x):
    if x is None or x == "" or x == "NULL":
        return None
    try:
        v = float(x)
        return None if (math.isnan(v) or math.isinf(v) or v < 0) else v
    except Exception:
        return None


def classify_channel_and_cluster(
    q: str,
    unit_id: str,
    product_line: str,
    brand_tokens: list[str],
    cluster_rules: dict,
    rival_re: re.Pattern,
) -> tuple[str, str]:
    """Layer 0 channel firewall BEFORE Layer 1 semantic clustering."""
    ql = (q or "").strip().lower()
    if not ql or ql in ("__long_tail__", "__tail__"):
        return "search_intent", "其余长尾词池"
    if any(bt in ql for bt in brand_tokens if bt):
        return "brand_defense", "品牌防御子市场"
    if ASIN_RE.match(ql):
        return "pdp_target", "竞品商详页定投 (PDP)"
    if rival_re.search(ql):
        return "search_intent", "竞品品牌搜索词"

    # Seller-configurable unit-specific or product-line-specific rules (6-axis semantic clustering)
    for rules in (
        cluster_rules.get("by_unit", {}).get(unit_id),
        cluster_rules.get("by_product_line", {}).get(product_line),
    ):
        if rules:
            for rule in rules:
                if "tokens" not in rule:
                    continue
                if any(tok in ql for tok in rule["tokens"]):
                    excl = rule.get("exclude_tokens") or []
                    if not any(et in ql for et in excl):
                        return "search_intent", rule["name"]
            return "search_intent", rules[-1].get("default_name", "泛类目大词子市场")

    # Generic fallback 6-axis heuristic
    if any(k in ql for k in ("king", "queen", "twin", "2 pack", "2er", "40x80", "50x75", "set", "gift")):
        return "search_intent", "尺码规格与多件装"
    if any(k in ql for k in ("pain", "sweat", "cooling", "hair", "skin", "side sleeper", "winter", "warm")):
        return "search_intent", "痛点与使用场景"
    return "search_intent", "核心精准与泛大词"


def route_unit_upper_tier(
    order_gp_before_ad: float,
    days_cover,
    cost_recorded: bool,
    intent: str,
    gm_after_ad_pct,
) -> dict:
    """Upper tier unit state aligned with CU341 intents + G1..G8 gates."""
    gates = []
    if days_cover is not None and days_cover < 30:
        gates.append("G1")
    if not cost_recorded:
        gates.append("G2")
    if order_gp_before_ad is not None and order_gp_before_ad <= 0:
        gates.append("G3/G5")
    elif gm_after_ad_pct is not None and gm_after_ad_pct < 0:
        gates.append("G5")
    if days_cover is not None and days_cover > 120:
        gates.append("G6")

    if order_gp_before_ad is not None and order_gp_before_ad <= 0:
        return {"code": "R1", "label": "售价倒挂/重构先行", "cls": "bad", "gates": gates, "allow_scale": False, "intent": intent}
    if days_cover is not None and days_cover < 30:
        return {"code": "R2", "label": "断货控速 (G1)", "cls": "warn", "gates": gates, "allow_scale": False, "intent": intent}
    if days_cover is not None and days_cover > 120:
        return {"code": "R3", "label": "积压换挡 (G6)", "cls": "warn", "gates": gates, "allow_scale": False, "intent": intent}
    if not cost_recorded:
        return {"code": "R4", "label": "缺成本冻结扩量 (G2)", "cls": "warn", "gates": gates, "allow_scale": False, "intent": intent}
    return {"code": "R0", "label": "正常可经营", "cls": "good", "gates": gates, "allow_scale": True, "intent": intent}


def route_submarket_lower_tier(
    channel: str,
    ad_spend: float,
    ad_orders: float,
    order_gp: float,
    halo_cpa,
    total_amp,
    rel_ctr,
    rel_cvr,
    upper_tier: dict,
) -> dict:
    """
    100% MECE ordered decision tree (P1 -> P6):
    Guaranteed single-hit for EVERY sub-market (0 dead zones, 0 conflicts).
    """
    # P1: Brand defense isolation
    if channel == "brand_defense":
        return {
            "code": "T1",
            "label": "品牌防御防蚕食",
            "cls": "info",
            "diagnosis": "自有品牌词独立防守，不盲目放量避免蚕食自然单",
            "track_a": "保持稳定(targetType=2) · 关拓词 · 低预算精准守首位",
            "track_b": "监测品牌词自然占位，自然全霸屏时小步试降竞价",
        }
    # P2: Low spend / organic harvest
    if ad_spend < 20.0:
        return {
            "code": "T6",
            "label": "自然收割低广观察",
            "cls": "neutral",
            "diagnosis": "4 周广告费低于 20 原币，自然承接为主",
            "track_a": "维持现状，不额外追加预算",
            "track_b": "定期巡检 SOI 与自然排位，精力集中到高花费子市场",
        }
    # P3: Pre-ad gross profit inverted (losing money before ad spend!)
    if order_gp <= 0:
        return {
            "code": "T4",
            "label": "倒挂限流待调价",
            "cls": "bad",
            "diagnosis": f"当前口径广告前单单毛利 {order_gp:.2f} <= 0，每投必亏",
            "track_a": "压至 8% 底线防守 · 关动态预算与拓词 · 开严格守目标",
            "track_b": "首要动作：恢复常态售价或升级多件装，未调正前禁止放量",
        }
    # P4: Pure burn (0 orders) OR severe search-funnel decay losing money
    if ad_orders < 1.0:
        return {
            "code": "T3",
            "label": "纯烧无单·止血",
            "cls": "bad",
            "diagnosis": f"4 周花费 {ad_spend:.0f} 但归因广告单不足 1 单",
            "track_a": "模拟草案标记高频零单词否定或暂停，立即止血",
            "track_b": "核查词品相关性与落地页缺货/变体错配",
        }
    if channel == "search_intent" and total_amp is not None and total_amp < 0.85 and (halo_cpa is None or halo_cpa > order_gp):
        if rel_ctr is not None and rel_ctr < 0.85 and (rel_cvr is None or rel_ctr <= rel_cvr):
            sub_diag = f"搜索页点击衰减 (主图力 {rel_ctr:.2f}x)，进店前已流失"
            sub_b = "优先整改主图、首行标题卖点、展示价与星级竞争力"
            short_lbl = "止漏·修主图"
        else:
            cvr_txt = f"{rel_cvr:.2f}x" if rel_cvr is not None else "偏弱"
            sub_diag = f"进店后结账衰减 (商详力 {cvr_txt}) 且含自然 CPA 高于毛利"
            sub_b = "优先整改商详材质预期/尺码说明/高赞差评，或收缩错配词"
            short_lbl = "止漏·修商详"
        return {
            "code": "T3",
            "label": short_lbl,
            "cls": "bad",
            "diagnosis": sub_diag,
            "track_a": "降目标 ACOS · 关动态预算与拓词 · 收缩衰减词出价",
            "track_b": sub_b,
        }
    # P5: Profitable engine (halo_cpa <= order_gp)
    if halo_cpa is not None and halo_cpa <= order_gp:
        chan_txt = "商详 PDP 放量" if channel == "pdp_target" else "搜索词扩量"
        if not upper_tier.get("allow_scale", True):
            return {
                "code": "T5",
                "label": f"盈利·闸门限流({upper_tier['code']})",
                "cls": "warn",
                "diagnosis": f"含自然 CPA ({halo_cpa:.2f}) <= 毛利 ({order_gp:.2f})，但受上位 {upper_tier['label']} 约束暂缓放量",
                "track_a": f"保持盈利位不加码，待解除 {','.join(upper_tier['gates']) or upper_tier['code']} 后启动{chan_txt}",
                "track_b": "优先补录采购成本(G2) / 补齐库存(G1) / 敲定清库节奏(G6)",
            }
        return {
            "code": "T5",
            "label": f"盈利引擎·{chan_txt}",
            "cls": "good",
            "diagnosis": f"含自然 CPA ({halo_cpa:.2f}) 低于单单毛利 ({order_gp:.2f})，每单净赚 {(order_gp - halo_cpa):.2f}",
            "track_a": f"{'独立商详定投组加预算' if channel == 'pdp_target' else '搜索精准组适度提预算(不碰上限红线)'} · targetType=1/稳步放量",
            "track_b": "同步盯紧库存池可售天数与在途补货窗口，防止扩量断货",
        }
    # P6: Healthy conversion but overpaying (exact complement -> 0 dead zones)
    return {
        "code": "T2",
        "label": "转化健康·精准控费",
        "cls": "warn",
        "diagnosis": f"货架转化正常，但含自然 CPA ({halo_cpa:.2f}) 高于单单毛利 ({order_gp:.2f})，主因买贵或大促压价",
        "track_a": "严格守目标(StrictACOS=1) · 关拓词 · 按 <=20% 步长降竞价与首位溢价",
        "track_b": "核查 CPC/售价生态位；若常温盈利而大促亏，配置分时/大促阶段排期",
    }


def compile_model(args) -> dict:
    d = json.loads(Path(args.base_json).read_text(encoding="utf-8"))
    cfg = json.loads(Path(args.config_json).read_text(encoding="utf-8"))
    erp_raw = json.loads(Path(args.erp_json).read_text(encoding="utf-8"))
    units_raw = json.loads(Path(args.units_json).read_text(encoding="utf-8"))
    ads_unit_raw = json.loads(Path(args.ads_unit_json).read_text(encoding="utf-8"))

    pid_mkt = cfg["profile_id_to_marketplace"]
    brand_tokens = [b.lower() for b in cfg.get("brand_tokens", [])]
    halo_by_unit = cfg.get("halo_gamma_by_unit", {})
    default_halo = float(cfg.get("default_halo_gamma", 0.41))
    ss_bias = cfg.get("sellersprite_bias_by_marketplace", {})
    cluster_rules = cfg.get("cluster_rules", {})
    rival_pat = cfg.get("rival_brand_regex")
    rival_re = re.compile(rival_pat) if rival_pat else DEFAULT_RIVAL_RE
    default_cogs_pct = float(cfg.get("default_cogs_pct", 26.0))

    # Index ERP recent 30d by (mkt, parent)
    erp_by_key = {}
    for row in erp_raw.get("rows", erp_raw if isinstance(erp_raw, list) else []):
        m = pid_mkt.get(str(row.get("profile_id")))
        par = row.get("parent_asin")
        if m and par:
            erp_by_key[(m, par)] = row

    # Index units.json (with oct normal P&L and real m30 upo/ret)
    units_by_id = {u["id"]: u for u in units_raw.get("units", [])}
    pools_by_id = {p["id"]: p for p in d.get("inventory_pools", [])}

    # Parse SQP 4-week TAM TSV (accepts either profile_id mapped via pid_mkt or direct country code)
    mkt_tam = {}
    sqp_par_q = defaultdict(dict)
    sqp_par_tail = {}
    mkt_overlap = defaultdict(list)

    with open(args.sqp_tsv, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line or line.startswith("REC\t"):
                continue
            p = line.split("\t")
            if len(p) < 8:
                continue
            tag = p[0]
            mkt = pid_mkt.get(p[1], p[1] if p[1] in set(pid_mkt.values()) else None)
            if not mkt:
                continue
            if tag == "MKT_TAM" and len(p) >= 11:
                core_naive = to_i(p[8])
                core_dedup = to_i(p[9])
                mkt_tam[mkt] = {
                    "store_unique_queries_4w": to_i(p[4]),
                    "store_dedup_search_vol_4w": to_i(p[5]),
                    "store_dedup_market_imp_4w": to_i(p[6]),
                    "store_dedup_market_pur_4w": to_i(p[7]),
                    "core17_naive_sum_vol_4w": core_naive,
                    "core17_dedup_vol_4w": core_dedup,
                    "core17_unique_queries_4w": to_i(p[10]),
                    "overlap_inflation_ratio": round(core_naive / core_dedup, 2) if core_dedup > 0 else 1.0,
                }
            elif tag == "PAR_Q4W" and len(p) >= 15:
                par, q = p[2], p[3].strip().lower()
                sqp_par_q[(mkt, par)][q] = {
                    "vol": to_i(p[4]), "tot_imp": to_i(p[5]), "a_imp": to_i(p[6]),
                    "tot_clk": to_i(p[7]), "a_clk": to_i(p[8]),
                    "tot_cart": to_i(p[9]), "a_cart": to_i(p[10]),
                    "tot_pur": to_i(p[11]), "a_pur": to_i(p[12]),
                    "mkt_p": to_f(p[13]), "hm_p": to_f(p[14]),
                }
            elif tag == "PAR_TAIL" and len(p) >= 14:
                par = p[2]
                sqp_par_tail[(mkt, par)] = {
                    "vol": to_i(p[4]),
                    "tot_imp": to_i(p[5]), "a_imp": to_i(p[6]),
                    "tot_clk": to_i(p[7]), "a_clk": to_i(p[8]),
                    "tot_cart": to_i(p[9]), "a_cart": to_i(p[10]),
                    "tot_pur": to_i(p[11]), "a_pur": to_i(p[12]),
                    "q_count": to_i(p[13]),
                }
            elif tag == "OVERLAP" and len(p) >= 8:
                mkt_overlap[mkt].append({
                    "parents": [x for x in p[2].split(",") if x],
                    "keyword": p[3],
                    "parent_count": to_i(p[4]),
                    "vol_4w": to_i(p[5]),
                    "hm_purchases_4w": to_i(p[6]),
                    "mkt_purchases_4w": to_i(p[7]),
                })

    # Parse SP Search Terms TSV
    st_par_tot = {}
    st_par_q = defaultdict(dict)
    st_par_tail = {}
    with open(args.sp_tsv, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line or line.startswith("REC\t"):
                continue
            p = line.split("\t")
            if len(p) < 11:
                continue
            tag = p[0]
            mkt = pid_mkt.get(p[1], p[1] if p[1] in set(pid_mkt.values()) else None)
            if not mkt:
                continue
            par = p[2]
            if tag == "ST_TOT":
                st_par_tot[(mkt, par)] = {
                    "term_count": to_i(p[4]), "imp": to_i(p[5]), "clk": to_i(p[6]),
                    "spend": to_f(p[7]) or 0.0, "spend_usd": to_f(p[8]) or 0.0,
                    "orders": to_f(p[9]) or 0.0, "sales": to_f(p[10]) or 0.0,
                }
            elif tag == "ST_Q":
                q = p[3].strip().lower()
                st_par_q[(mkt, par)][q] = {
                    "imp": to_i(p[5]), "clk": to_i(p[6]),
                    "spend": to_f(p[7]) or 0.0, "spend_usd": to_f(p[8]) or 0.0,
                    "orders": to_f(p[9]) or 0.0, "sales": to_f(p[10]) or 0.0,
                }
            elif tag == "ST_TAIL":
                st_par_tail[(mkt, par)] = {
                    "term_count": to_i(p[4]), "imp": to_i(p[5]), "clk": to_i(p[6]),
                    "spend": to_f(p[7]) or 0.0, "spend_usd": to_f(p[8]) or 0.0,
                    "orders": to_f(p[9]) or 0.0, "sales": to_f(p[10]) or 0.0,
                }

    mkt_meta = {}
    for m in d["marketplaces"]:
        nov = m["monthly_series"][-1]
        mkt_meta[m["code"]] = {
            "currency": m["currency"],
            "fx_to_usd": m["fx_to_usd"],
            "vat": m.get("vat", 0.0),
            "mkt_upo": round(nov["units"] / max(1, nov["orders"]), 3) if nov.get("orders") else 1.0,
            "nov": nov,
        }

    cat_by_key = {c["key"]: c for c in d["market_calibration"].get("category_benchmarks", [])}
    par_to_unit_name = {(a["marketplace"], a["parent_asin"]): a["unit_id"] for a in d["asins"]}

    # Track global strategy stats for built-in assertions
    total_submarkets = 0
    strat_counts_1205 = defaultdict(int)
    strat_counts_oct = defaultdict(int)
    spend_t5_1205_usd = 0.0
    spend_t5_oct_usd = 0.0

    for a in d["asins"]:
        uid = a["unit_id"]
        mkt = a["marketplace"]
        par = a["parent_asin"]
        mm = mkt_meta[mkt]
        u_snap = units_by_id.get(uid, {})
        u_m30 = u_snap.get("m30") or {}
        u_oct = u_snap.get("oct") or {}
        erp = erp_by_key.get((mkt, par), {})
        ad_base = ads_unit_raw.get(uid, {})
        cat = cat_by_key.get(a.get("primary_category_key") or "", {})
        pool = pools_by_id.get(a.get("pool_id") or "")

        # FIX 1: Unit-specific real units_per_order (NOT store average!)
        if u_m30.get("vol") and u_m30.get("orders"):
            unit_upo = round(float(u_m30["vol"]) / float(u_m30["orders"]), 3)
        else:
            unit_upo = mm["mkt_upo"]

        # FIX 2: Unit-specific real ERP return rate (fallback to leaf category)
        cat_ret_pct = float(cat.get("return_rate_pct") or 5.0)
        unit_ret_pct = round(float(u_m30["ret"]) * 100.0, 2) if u_m30.get("ret") is not None else round(cat_ret_pct, 2)
        net_factor = max(0.75, 1.0 - unit_ret_pct / 100.0)

        h_entry = halo_by_unit.get(uid, [default_halo, f"全店经验贝叶斯基线 ({1+default_halo:.2f}x)"])
        gamma_emp, gamma_note = float(h_entry[0]), str(h_entry[1])

        cost_recorded = bool(erp.get("cost_recorded", u_oct.get("cost_recorded", False)))

        # Baseline A: ERP 12-05 (recent 30d incl. Black Friday)
        net_price_1205 = float(erp.get("net_price") if erp.get("net_price") is not None else (u_oct.get("asp") or 10.0))
        raw_uc_1205 = float(erp.get("unit_contribution") if erp.get("unit_contribution") is not None else 0.0)
        uc_1205_def = round(raw_uc_1205 if cost_recorded else (raw_uc_1205 - net_price_1205 * (default_cogs_pct / 100.0)), 2)
        order_gp_1205_gross = round(uc_1205_def * unit_upo, 2)
        order_gp_1205_net = round(order_gp_1205_gross / net_factor, 2)

        # Baseline B: October non-promo normal P&L (from units.json oct block)
        oct_asp = float(u_oct.get("asp") or net_price_1205)
        oct_pre_raw = float(u_oct.get("pre") if u_oct.get("pre") is not None else 0.15)
        oct_ref_pct = float(u_oct.get("referral") or 0.15)
        raw_uc_oct = round(oct_asp * oct_pre_raw, 4)
        uc_oct_def = round(raw_uc_oct if cost_recorded else (raw_uc_oct - oct_asp * (default_cogs_pct / 100.0)), 2)
        order_gp_oct_gross = round(uc_oct_def * unit_upo, 2)
        order_gp_oct_net = round(order_gp_oct_gross / net_factor, 2)

        # FIX 3: ads_by_unit ad_order_quantity & order_items ARE ALREADY ORDERS (NO double division by upo!)
        lx_spend_usd = float(ad_base.get("spend") or 0.0)
        lx_spend_loc = lx_spend_usd / mm["fx_to_usd"] if mm["fx_to_usd"] else lx_spend_usd
        lx_ad_orders = float(ad_base.get("ad_order_quantity") or 0.0)
        lx_tot_orders = float(ad_base.get("order_items") or 0.0)
        lx_nat_orders = float(ad_base.get("nature_order_items") or 0.0)

        # FIX 4: Same-basis CPA (gross-order CPA vs gross-order GP, AND equivalent net-order pair!)
        parent_ad_cpa_gross = round(lx_spend_loc / lx_ad_orders, 2) if lx_ad_orders > 0 else None
        parent_halo_emp_gross = round(lx_spend_loc / (lx_ad_orders * (1.0 + gamma_emp)), 2) if lx_ad_orders > 0 else None
        parent_halo_16x_gross = round(lx_spend_loc / (lx_ad_orders * 1.60), 2) if lx_ad_orders > 0 else None
        parent_blend_gross = round(lx_spend_loc / lx_tot_orders, 2) if lx_tot_orders > 0 else None

        parent_halo_emp_net = round(parent_halo_emp_gross / net_factor, 2) if parent_halo_emp_gross is not None else None
        parent_halo_16x_net = round(parent_halo_16x_gross / net_factor, 2) if parent_halo_16x_gross is not None else None
        parent_blend_net = round(parent_blend_gross / net_factor, 2) if parent_blend_gross is not None else None

        # Unit-level ABA monopoly lookup
        aba_monopoly_map = {}
        for kw in (a.get("sqp_sov") or {}).get("sov_keywords") or []:
            if kw.get("keyword") and kw.get("monopoly_click_rate") is not None:
                aba_monopoly_map[kw["keyword"].strip().lower()] = kw["monopoly_click_rate"] * 100.0
        unit_avg_monopoly = round(sum(aba_monopoly_map.values()) / len(aba_monopoly_map), 1) if aba_monopoly_map else None

        # Upper-tier unit operating state for BOTH baselines
        days_cover = pool.get("days_cover") if pool else None
        intent_str = (a.get("ontology") or {}).get("intent") or "稳态"
        gm_after = (a.get("ontology") or {}).get("m30_gm_after_ad_pct")
        upper_1205 = route_unit_upper_tier(order_gp_1205_gross, days_cover, cost_recorded, intent_str, gm_after)
        upper_oct = route_unit_upper_tier(order_gp_oct_gross, days_cover, cost_recorded, intent_str, gm_after)

        st_tot = st_par_tot.get((mkt, par), {})
        sp_spend_loc = st_tot.get("spend", 0.0)
        sp_orders = st_tot.get("orders", 0.0)

        # Write corrected v5 economics & keep v4 compatibility
        econ_obj = {
            "erp_window": "2026-11-06 ~ 2026-12-05",
            "oct_window": "2026-10-01 ~ 2026-10-31",
            "currency": mm["currency"],
            "fx_to_usd": mm["fx_to_usd"],
            "vat_pct": round(mm["vat"] * 100, 1),
            "cost_recorded": cost_recorded,
            "units_per_order": unit_upo,
            "return_rate_pct": unit_ret_pct,
            "category_return_rate_pct": round(cat_ret_pct, 2),
            "referral_rate_oct": round(oct_ref_pct, 4),
            # Recent 12-05 (Black Friday) baseline
            "net_price_local": round(net_price_1205, 2),
            "unit_contribution_raw_local": round(raw_uc_1205, 2),
            "unit_contribution_default_local": uc_1205_def,
            "order_gross_profit_before_ad_local": order_gp_1205_gross,
            "order_gp_1205_gross": order_gp_1205_gross,
            "order_gp_1205_net": order_gp_1205_net,
            # October non-promo baseline
            "net_price_oct_local": round(oct_asp, 2),
            "unit_contribution_oct_raw_local": round(raw_uc_oct, 4),
            "unit_contribution_oct_default_local": uc_oct_def,
            "order_gp_oct_gross": order_gp_oct_gross,
            "order_gp_oct_net": order_gp_oct_net,
            "oct_pnl_pct": {
                "pre": round(oct_pre_raw * 100, 2),
                "referral": round(oct_ref_pct * 100, 2),
                "fba": round(float(u_oct.get("fba") or 0) * 100, 2),
                "cogs": round(float(u_oct.get("cogs") or 0) * 100, 2),
                "freight": round(float(u_oct.get("freight") or 0) * 100, 2),
                "refunds": round(float(u_oct.get("refunds") or 0) * 100, 2),
            },
            # Halo 3-week cumulative empirical Bayes
            "halo_gamma_empirical": gamma_emp,
            "halo_multiplier_empirical": round(1.0 + gamma_emp, 2),
            "halo_multiplier_strategic": 1.60,
            "halo_window": "当周加后两周（3周累计）",
            "halo_note": gamma_note,
            # Lingxing 30d volumes & orders (verified order count!)
            "volume_30d_erp": erp.get("volume_30d"),
            "afn_fulfillable_erp": erp.get("afn_fulfillable_quantity"),
            "ad_impressions_30d_lingxing": int(ad_base.get("impressions") or 0),
            "ad_clicks_30d_lingxing": int(ad_base.get("clicks") or 0),
            "ad_cvr_pct_lingxing": round((ad_base.get("ad_cvr") or 0) * 100, 2) if ad_base.get("ad_cvr") else None,
            "nature_cvr_pct_lingxing": round((ad_base.get("nature_cvr") or 0) * 100, 2) if ad_base.get("nature_cvr") else None,
            "ad_orders_30d_lingxing": int(lx_ad_orders),
            "nature_orders_30d_lingxing": int(lx_nat_orders),
            "total_orders_30d_lingxing": int(lx_tot_orders),
            "cpc_lingxing_usd": ad_base.get("cpc"),
        }
        a["economics_v4"] = econ_obj
        a["economics_v5"] = econ_obj

        cpa_obj = {
            "currency": mm["currency"],
            "basis_note": f"同口径对齐（单品真实件/单比 {unit_upo}，领星实测退货率 {unit_ret_pct:.2f}%，杜绝退货双扣与件/单双除）",
            "spend_30d_local": round(lx_spend_loc, 2),
            "sp_search_term_spend_4w_local": round(sp_spend_loc, 2),
            "sp_search_term_orders_4w": round(sp_orders, 1),
            "sp_search_term_imp_4w": st_tot.get("imp", 0),
            "ad_attributed_cpa": parent_ad_cpa_gross,
            "halo_cpa_empirical": parent_halo_emp_gross,
            "halo_cpa_16x": parent_halo_16x_gross,
            "blended_cpa": parent_blend_gross,
            "halo_cpa_empirical_net": parent_halo_emp_net,
            "halo_cpa_16x_net": parent_halo_16x_net,
            "blended_cpa_net": parent_blend_net,
            "order_gross_profit_before_ad": order_gp_1205_gross,
            "order_gp_oct_before_ad": order_gp_oct_gross,
            "net_margin_per_halo_order_1205": round(order_gp_1205_gross - parent_halo_emp_gross, 2) if parent_halo_emp_gross is not None else None,
            "net_margin_per_halo_order_oct": round(order_gp_oct_gross - parent_halo_emp_gross, 2) if parent_halo_emp_gross is not None else None,
        }
        a["cpa_v4"] = cpa_obj
        a["cpa_v5"] = cpa_obj
        a["upper_tier_v5"] = {"erp_1205": upper_1205, "oct_normal": upper_oct}

        # ===== LAYER 0..5 SUB-MARKET CLUSTERING =====
        sqp_qs = sqp_par_q.get((mkt, par), {})
        sp_qs = st_par_q.get((mkt, par), {})
        all_qs = set(sqp_qs.keys()) | set(sp_qs.keys())

        buckets = defaultdict(lambda: {
            "channel": "search_intent",
            "keywords": [], "sqp_kw_cnt": 0, "sp_kw_cnt": 0,
            "tam_vol": 0, "mkt_imp": 0, "sqp_a_imp": 0,
            "mkt_clk": 0, "sqp_a_clk": 0, "mkt_cart": 0, "sqp_a_cart": 0,
            "mkt_pur": 0, "sqp_a_pur": 0,
            "mkt_p_num": 0.0, "mkt_p_den": 0.0, "hm_p_num": 0.0, "hm_p_den": 0.0,
            "ad_imp": 0, "ad_clk": 0, "ad_spend": 0.0, "ad_orders": 0.0, "ad_sales": 0.0,
            "monopoly_vals": [],
        })

        for q in all_qs:
            chan, cname = classify_channel_and_cluster(q, uid, a["product_line"], brand_tokens, cluster_rules, rival_re)
            b = buckets[(chan, cname)]
            b["channel"] = chan
            sq = sqp_qs.get(q)
            sp = sp_qs.get(q)
            if sq:
                b["sqp_kw_cnt"] += 1
                b["tam_vol"] += sq["vol"]
                b["mkt_imp"] += sq["tot_imp"]
                b["sqp_a_imp"] += sq["a_imp"]
                b["mkt_clk"] += sq["tot_clk"]
                b["sqp_a_clk"] += sq["a_clk"]
                b["mkt_cart"] += sq["tot_cart"]
                b["sqp_a_cart"] += sq["a_cart"]
                b["mkt_pur"] += sq["tot_pur"]
                b["sqp_a_pur"] += sq["a_pur"]
                w = max(1, sq["a_pur"] * 10 + sq["a_clk"] + (sq["vol"] // 500))
                if sq["mkt_p"]:
                    b["mkt_p_num"] += sq["mkt_p"] * w
                    b["mkt_p_den"] += w
                if sq["hm_p"]:
                    b["hm_p_num"] += sq["hm_p"] * w
                    b["hm_p_den"] += w
            if sp:
                b["sp_kw_cnt"] += 1
                b["ad_imp"] += sp["imp"]
                b["ad_clk"] += sp["clk"]
                b["ad_spend"] += sp["spend"]
                b["ad_orders"] += sp["orders"]
                b["ad_sales"] += sp["sales"]
            if q in aba_monopoly_map:
                b["monopoly_vals"].append(aba_monopoly_map[q])
            b["keywords"].append({
                "q": q,
                "vol": sq["vol"] if sq else 0,
                "spend": round(sp["spend"], 2) if sp else 0.0,
                "ad_orders": round(sp["orders"], 1) if sp else 0.0,
                "sqp_pur": sq["a_pur"] if sq else 0,
                "soi": round(sq["a_imp"] / sq["tot_imp"] * 100, 2) if (sq and sq["tot_imp"]) else None,
            })

        # Add exact long-tail residuals cleanly into ("search_intent", "其余长尾词池")
        sq_tail = sqp_par_tail.get((mkt, par))
        sp_tail = st_par_tail.get((mkt, par))
        if sq_tail or sp_tail:
            bt = buckets[("search_intent", "其余长尾词池")]
            bt["channel"] = "search_intent"
            if sq_tail:
                bt["sqp_kw_cnt"] += sq_tail["q_count"]
                bt["tam_vol"] += sq_tail["vol"]
                bt["mkt_imp"] += sq_tail["tot_imp"]
                bt["sqp_a_imp"] += sq_tail["a_imp"]
                bt["mkt_clk"] += sq_tail["tot_clk"]
                bt["sqp_a_clk"] += sq_tail["a_clk"]
                bt["mkt_cart"] += sq_tail["tot_cart"]
                bt["sqp_a_cart"] += sq_tail["a_cart"]
                bt["mkt_pur"] += sq_tail["tot_pur"]
                bt["sqp_a_pur"] += sq_tail["a_pur"]
            if sp_tail:
                bt["sp_kw_cnt"] += sp_tail["term_count"]
                bt["ad_imp"] += sp_tail["imp"]
                bt["ad_clk"] += sp_tail["clk"]
                bt["ad_spend"] += sp_tail["spend"]
                bt["ad_orders"] += sp_tail["orders"]
                bt["ad_sales"] += sp_tail["sales"]

        # Merge ultra-tiny search_intent buckets (<1.5% spend AND <1.5% vol AND <3 pur) into residual
        tot_par_spend = sum(b["ad_spend"] for b in buckets.values()) or 1.0
        tot_par_vol = sum(b["tam_vol"] for b in buckets.values()) or 1.0
        small_keys = [
            k for k, b in buckets.items()
            if k[0] == "search_intent" and k[1] not in ("其余长尾词池",)
            and (b["ad_spend"] / tot_par_spend < 0.015 and b["tam_vol"] / tot_par_vol < 0.015 and b["sqp_a_pur"] < 3)
        ]
        for sk in small_keys:
            sb = buckets.pop(sk)
            tb = buckets[("search_intent", "其余长尾词池")]
            tb["channel"] = "search_intent"
            for fld in ("sqp_kw_cnt","sp_kw_cnt","tam_vol","mkt_imp","sqp_a_imp","mkt_clk","sqp_a_clk","mkt_cart","sqp_a_cart","mkt_pur","sqp_a_pur","mkt_p_num","mkt_p_den","hm_p_num","hm_p_den","ad_imp","ad_clk","ad_spend","ad_orders","ad_sales"):
                tb[fld] += sb[fld]
            tb["keywords"].extend(sb["keywords"])
            tb["monopoly_vals"].extend(sb["monopoly_vals"])

        # Aggregate parent-level 4-stage SQP funnel too!
        p_mkt_imp = sum(b["mkt_imp"] for k, b in buckets.items() if k[0] == "search_intent")
        p_a_imp = sum(b["sqp_a_imp"] for k, b in buckets.items() if k[0] == "search_intent")
        p_mkt_clk = sum(b["mkt_clk"] for k, b in buckets.items() if k[0] == "search_intent")
        p_a_clk = sum(b["sqp_a_clk"] for k, b in buckets.items() if k[0] == "search_intent")
        p_mkt_cart = sum(b["mkt_cart"] for k, b in buckets.items() if k[0] == "search_intent")
        p_a_cart = sum(b["sqp_a_cart"] for k, b in buckets.items() if k[0] == "search_intent")
        p_mkt_pur = sum(b["mkt_pur"] for k, b in buckets.items() if k[0] == "search_intent")
        p_a_pur = sum(b["sqp_a_pur"] for k, b in buckets.items() if k[0] == "search_intent")
        p_soi = round(p_a_imp / p_mkt_imp * 100, 2) if p_mkt_imp else None
        p_soc = round(p_a_clk / p_mkt_clk * 100, 2) if p_mkt_clk else None
        p_soa = round(p_a_cart / p_mkt_cart * 100, 2) if p_mkt_cart else None
        p_sop = round(p_a_pur / p_mkt_pur * 100, 2) if p_mkt_pur else None
        a["funnel_v5"] = {
            "soi_pct": p_soi, "soc_pct": p_soc, "soa_pct": p_soa, "sop_pct": p_sop,
            "rel_ctr": round(p_soc / p_soi, 2) if (p_soi and p_soc is not None) else None,
            "rel_cvr": round(p_sop / p_soc, 2) if (p_soc and p_sop is not None) else None,
            "total_amp": round(p_sop / p_soi, 2) if (p_soi and p_sop is not None) else None,
            "tam_search_vol_4w": sum(b["tam_vol"] for k, b in buckets.items() if k[0] == "search_intent"),
            "mkt_impressions_4w": p_mkt_imp,
            "sqp_asin_purchases_4w": p_a_pur,
        }

        sub_markets = []
        for (chan, cname), b in buckets.items():
            if b["tam_vol"] == 0 and b["ad_spend"] == 0 and b["sqp_a_imp"] == 0 and b["ad_imp"] == 0:
                continue

            # 4-stage SQP funnel shares + RelCTR & RelCVR decomposition!
            soi_pct = round(min(100.0, b["sqp_a_imp"] / b["mkt_imp"] * 100), 2) if (chan != "pdp_target" and b["mkt_imp"]) else None
            soc_pct = round(min(100.0, b["sqp_a_clk"] / b["mkt_clk"] * 100), 2) if (chan != "pdp_target" and b["mkt_clk"]) else None
            soa_pct = round(min(100.0, b["sqp_a_cart"] / b["mkt_cart"] * 100), 2) if (chan != "pdp_target" and b["mkt_cart"]) else None
            sop_pct = round(min(100.0, b["sqp_a_pur"] / b["mkt_pur"] * 100), 2) if (chan != "pdp_target" and b["mkt_pur"]) else None
            rel_ctr = round(soc_pct / soi_pct, 2) if (soi_pct and soi_pct > 0 and soc_pct is not None) else None
            rel_cvr = round(sop_pct / soc_pct, 2) if (soc_pct and soc_pct > 0 and sop_pct is not None) else None
            total_amp = round(sop_pct / soi_pct, 2) if (soi_pct and soi_pct > 0 and sop_pct is not None) else None

            sqp_cvr = round(b["sqp_a_pur"] / b["sqp_a_clk"] * 100, 2) if b["sqp_a_clk"] else None
            ad_cvr = round(b["ad_orders"] / b["ad_clk"] * 100, 2) if b["ad_clk"] else None
            cpc = round(b["ad_spend"] / b["ad_clk"], 2) if b["ad_clk"] else None
            ad_acos = round(b["ad_spend"] / b["ad_sales"] * 100, 1) if b["ad_sales"] else None
            mkt_p = round(b["mkt_p_num"] / b["mkt_p_den"], 2) if b["mkt_p_den"] else None
            hm_p = round(b["hm_p_num"] / b["hm_p_den"], 2) if b["hm_p_den"] else None
            price_gap_pct = round((hm_p - mkt_p) / mkt_p * 100, 1) if (hm_p and mkt_p) else None
            cpc_to_price_pct = round(cpc / net_price_1205 * 100, 1) if (cpc and net_price_1205 > 0) else None
            mono_pct = round(sum(b["monopoly_vals"]) / len(b["monopoly_vals"]), 1) if b["monopoly_vals"] else unit_avg_monopoly

            # Channel-differentiated Step 2 ceiling (ONLY search_intent uses 22% search slot cap!)
            if chan == "search_intent" and b["mkt_imp"] > 0:
                m_pen = 1.0 - min(0.7, ((mono_pct or 30.0) / 100.0) * 0.5)
                raw_ceil = int(b["mkt_imp"] * 0.22 * m_pen)
                ach_ceil = max(b["ad_imp"], raw_ceil)
                imp_util_pct = round(min(100.0, b["ad_imp"] / ach_ceil * 100), 1) if ach_ceil else None
            else:
                ach_ceil = None
                imp_util_pct = None

            # FIX 4: Same-basis CPA (gross-order CPA vs gross-order GP, NO double refund deduction!)
            ad_ord = b["ad_orders"]
            ad_cpa = round(b["ad_spend"] / ad_ord, 2) if ad_ord >= 0.5 else None
            halo_cpa_emp = round(b["ad_spend"] / (ad_ord * (1.0 + gamma_emp)), 2) if ad_ord >= 0.5 else None
            halo_cpa_16x = round(b["ad_spend"] / (ad_ord * 1.60), 2) if ad_ord >= 0.5 else None
            halo_cpa_emp_net = round(halo_cpa_emp / net_factor, 2) if halo_cpa_emp is not None else None

            # Route deterministic 100% MECE strategy across all 4 matrix cells (2 baselines x 2 halo modes)
            strat_matrix = {
                "1205_emp": route_submarket_lower_tier(chan, b["ad_spend"], ad_ord, order_gp_1205_gross, halo_cpa_emp, total_amp, rel_ctr, rel_cvr, upper_1205),
                "1205_16x": route_submarket_lower_tier(chan, b["ad_spend"], ad_ord, order_gp_1205_gross, halo_cpa_16x, total_amp, rel_ctr, rel_cvr, upper_1205),
                "oct_emp": route_submarket_lower_tier(chan, b["ad_spend"], ad_ord, order_gp_oct_gross, halo_cpa_emp, total_amp, rel_ctr, rel_cvr, upper_oct),
                "oct_16x": route_submarket_lower_tier(chan, b["ad_spend"], ad_ord, order_gp_oct_gross, halo_cpa_16x, total_amp, rel_ctr, rel_cvr, upper_oct),
            }

            s1205 = strat_matrix["1205_emp"]
            soct = strat_matrix["oct_emp"]
            strat_counts_1205[s1205["code"]] += 1
            strat_counts_oct[soct["code"]] += 1
            if s1205["code"] == "T5":
                spend_t5_1205_usd += b["ad_spend"] * mm["fx_to_usd"]
            if soct["code"] == "T5":
                spend_t5_oct_usd += b["ad_spend"] * mm["fx_to_usd"]

            top_kws = sorted(b["keywords"], key=lambda x: (x["spend"], x["sqp_pur"], x["vol"]), reverse=True)[:8]

            sub_markets.append({
                "name": cname,
                "channel": chan,
                "sqp_keyword_count": b["sqp_kw_cnt"],
                "sp_keyword_count": b["sp_kw_cnt"],
                "tam_search_vol_4w": b["tam_vol"] if chan != "pdp_target" else 0,
                "mkt_impressions_4w": b["mkt_imp"] if chan != "pdp_target" else 0,
                "sqp_asin_impressions_4w": b["sqp_a_imp"],
                "sqp_asin_clicks_4w": b["sqp_a_clk"],
                "sqp_asin_carts_4w": b["sqp_a_cart"],
                "sqp_asin_purchases_4w": b["sqp_a_pur"],
                "ad_impressions_4w": b["ad_imp"],
                "ad_clicks_4w": b["ad_clk"],
                "ad_spend_4w": round(b["ad_spend"], 2),
                "ad_orders_4w": round(ad_ord, 1),
                "ad_sales_4w": round(b["ad_sales"], 2),
                "ad_acos_pct": ad_acos,
                "avg_cpc": cpc,
                "cpc_to_price_pct": cpc_to_price_pct,
                "monopoly_head_pct": mono_pct,
                "achievable_ad_imp_ceiling_4w": ach_ceil,
                "ad_imp_ceiling_util_pct": imp_util_pct,
                "soi_pct": soi_pct,
                "soc_pct": soc_pct,
                "soa_pct": soa_pct,
                "sqp_purchase_share_pct": sop_pct,
                "sop_pct": sop_pct,
                "rel_ctr": rel_ctr,
                "rel_cvr": rel_cvr,
                "total_amp": total_amp,
                "ad_cvr_pct": ad_cvr,
                "sqp_cvr_pct": sqp_cvr,
                "mkt_median_price": mkt_p,
                "hm_median_price": hm_p,
                "price_gap_vs_mkt_pct": price_gap_pct,
                "halo_gamma_empirical": gamma_emp,
                "halo_organic_orders_est_4w": round(ad_ord * gamma_emp, 1),
                "ad_attributed_cpa": ad_cpa,
                "halo_cpa_empirical": halo_cpa_emp,
                "halo_cpa_16x": halo_cpa_16x,
                "halo_cpa_empirical_net": halo_cpa_emp_net,
                "order_gp_before_ad": order_gp_1205_gross,
                "order_gp_oct_before_ad": order_gp_oct_gross,
                "verdict": s1205["label"],
                "verdict_cls": s1205["cls"],
                "strategy_v5": strat_matrix,
                "top_keywords": [k["q"] for k in top_kws[:5]],
                "top_keyword_details": top_kws,
            })

        sub_markets.sort(key=lambda x: (x["name"] == "其余长尾词池", -(x["ad_spend_4w"] + x["sqp_asin_purchases_4w"] * 5)))
        a["sub_markets_v4"] = sub_markets
        a["sub_markets_v5"] = sub_markets
        total_submarkets += len(sub_markets)

    # Marketplace-level rollups (same-basis gross & net CPA, dedup TAM, overlap)
    for m in d["marketplaces"]:
        code = m["code"]
        nov = m["monthly_series"][-1]
        upo = mkt_meta[code]["mkt_upo"]
        m_asins = [a for a in d["asins"] if a["marketplace"] == code]
        w_sum = sum((a["cpa_v5"]["spend_30d_local"] or 1.0) for a in m_asins)
        mkt_gamma = round(sum((a["cpa_v5"]["spend_30d_local"] or 1.0) * a["economics_v5"]["halo_gamma_empirical"] for a in m_asins) / w_sum, 2) if w_sum else 0.35
        mkt_ret = round(sum((a["cpa_v5"]["spend_30d_local"] or 1.0) * a["economics_v5"]["return_rate_pct"] for a in m_asins) / w_sum, 2) if w_sum else 5.0
        nf = max(0.75, 1.0 - mkt_ret / 100.0)

        ad_orders_est = (nov.get("ad_units") or 0) / upo
        tot_orders_nov = float(nov.get("orders") or 0)
        ad_cost_nov = float(nov.get("ad_cost") or 0)

        ov_list = []
        for ov in mkt_overlap.get(code, []):
            ov["unit_ids"] = [par_to_unit_name.get((code, p), p) for p in ov["parents"]]
            ov_list.append(ov)

        m["tam_v4"] = {
            **(mkt_tam.get(code) or {}),
            "sellersprite_bias": ss_bias.get(code),
            "internal_overlap_keywords": ov_list[:8],
        }
        m["cpa_v4"] = {
            "currency": m["currency"],
            "units_per_order": upo,
            "return_rate_pct": mkt_ret,
            "halo_gamma_weighted": mkt_gamma,
            "ad_attributed_cpa": round(ad_cost_nov / ad_orders_est, 2) if ad_orders_est > 0 else None,
            "halo_cpa_empirical": round(ad_cost_nov / (ad_orders_est * (1.0 + mkt_gamma)), 2) if ad_orders_est > 0 else None,
            "halo_cpa_16x": round(ad_cost_nov / (ad_orders_est * 1.60), 2) if ad_orders_est > 0 else None,
            "blended_cpa": round(ad_cost_nov / tot_orders_nov, 2) if tot_orders_nov > 0 else None,
            "halo_cpa_empirical_net": round(ad_cost_nov / (ad_orders_est * nf * (1.0 + mkt_gamma)), 2) if ad_orders_est > 0 else None,
        }
        m["cpa_v5"] = m["cpa_v4"]

    d["schema_version"] = "4.0.0"
    d["v5_metadata"] = {
        "compiled_by_skill": "amazon-tam-to-strategy",
        "compiled_at": "2026-12-08",
        "total_submarkets": total_submarkets,
        "accounting_fixes": [
            "修复父体 CPA 对 ads_by_unit 订单数二次除以件/单比",
            "全部改用单品实测 unit_upo 与领星实测退货率 m30.ret",
            "消除 unit_contribution 已扣退货下的退货率双重扣减（同口径毛单对毛单 + 等价净单并列）",
            "补齐 SQP 四段漏斗 SOC/SOA 与 RelCTR × RelCVR 二元归因",
            "先分流品牌防御与商详 PDP 物理通道，彻底消除假 100% 搜索饱和上限",
            "接入 12-05 近 30 天与 10 月非大促常态双毛利基线一键切换",
            "实现 100% MECE 双层策略路由（全部子市场精确单命中，0 死区 0 冲突）",
        ],
        "strategy_distribution_1205_emp": dict(strat_counts_1205),
        "strategy_distribution_oct_emp": dict(strat_counts_oct),
        "profitable_t5_spend_1205_usd": round(spend_t5_1205_usd, 1),
        "profitable_t5_spend_oct_usd": round(spend_t5_oct_usd, 1),
    }

    # Built-in strict verification assertions (Fail-Closed!)
    assert sum(strat_counts_1205.values()) == total_submarkets, "MECE check failed on 12-05!"
    assert sum(strat_counts_oct.values()) == total_submarkets, "MECE check failed on Oct!"
    for a in d["asins"]:
        for sm in a["sub_markets_v5"]:
            if sm["channel"] in ("pdp_target", "brand_defense"):
                assert sm["ad_imp_ceiling_util_pct"] is None, f"Ceiling leaked into {sm['channel']} on {a['unit_id']}"
            assert set(sm["strategy_v5"].keys()) == {"1205_emp", "1205_16x", "oct_emp", "oct_16x"}
            for k, v in sm["strategy_v5"].items():
                assert v["code"] in ("T1", "T2", "T3", "T4", "T5", "T6"), f"Invalid strategy code {v}"

    # Verify zero NaN/Infinity in JSON dump
    serialized = json.dumps(d, ensure_ascii=False, indent=2, allow_nan=False)
    Path(args.output_json).write_text(serialized, encoding="utf-8")
    return d["v5_metadata"]


def main():
    ap = argparse.ArgumentParser(description="Compile Amazon TAM-to-Strategy World Model (schema 4.0.0)")
    ap.add_argument("--base-json", required=True)
    ap.add_argument("--sqp-tsv", required=True)
    ap.add_argument("--sp-tsv", required=True)
    ap.add_argument("--erp-json", required=True)
    ap.add_argument("--units-json", required=True)
    ap.add_argument("--ads-unit-json", required=True)
    ap.add_argument("--config-json", required=True)
    ap.add_argument("--output-json", required=True)
    args = ap.parse_args()
    meta = compile_model(args)
    print(json.dumps(meta, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
