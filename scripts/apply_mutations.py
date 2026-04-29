"""
通用变更脚本：通过 Google Ads API 写入账户。支持三种用法：

1) 从 CSV 批量导入（格式兼容 google-ads-creator）
   export CUSTOMER_ID=1234567890
   python apply_mutations.py --neg-csv negative_keyword.csv --kw-csv keyword.csv

2) 代码内联配置（改本文件底部的 INLINE_NEG / INLINE_KW）
   python apply_mutations.py --inline

3) 单个操作（作为函数库，import 后调用）
   from apply_mutations import add_negatives, add_keywords,
                                pause_keywords, update_campaign_budget

关键特性：
- 自动拉线上已有否定词/关键词做去重（防 DUPLICATE_KEYWORD 报错）
- 所有 mutate 使用 request 对象 + partial_failure=True
- 分批 500 条

CSV 格式（google-ads-creator 风格）：
  negative_keyword.csv:
    Row Type,Action,Keyword status,Customer ID,Level,Campaign,Ad group,Negative keyword,Type
    Negative keyword,Add,Enabled,123-456-7890,Campaign,My_Campaign,,zara,Phrase match

  keyword.csv:
    Row Type,Action,Customer ID,Keyword status,Campaign,Ad group,Keyword,Type,Default max. CPC
    Keyword,Add,123-456-7890,Enabled,My_Campaign,My_AdGroup,knit fabric supplier,Exact match,
"""
from google.ads.googleads.errors import GoogleAdsException
import os, csv, pathlib, argparse, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from _common import load_client

HERE = pathlib.Path(__file__).parent
client = load_client(__file__)
CUSTOMER_ID = os.environ.get("CUSTOMER_ID", "").replace("-", "")

ga_svc = client.get_service("GoogleAdsService")
camp_svc = client.get_service("CampaignService")
ag_svc = client.get_service("AdGroupService")
camp_crit_svc = client.get_service("CampaignCriterionService")
ag_crit_svc = client.get_service("AdGroupCriterionService")
budget_svc = client.get_service("CampaignBudgetService")

MATCH_TYPE = {
    "Phrase match": "PHRASE", "Exact match": "EXACT", "Broad match": "BROAD",
    "PHRASE": "PHRASE", "EXACT": "EXACT", "BROAD": "BROAD",
}


# ================== 查询助手 ==================
def get_campaign_map():
    m = {}
    for r in ga_svc.search(customer_id=CUSTOMER_ID, query="""
        SELECT campaign.id, campaign.name FROM campaign
        WHERE campaign.status = 'ENABLED' """):
        m[r.campaign.name] = r.campaign.id
    return m


def get_adgroup_map():
    m = {}
    for r in ga_svc.search(customer_id=CUSTOMER_ID, query="""
        SELECT campaign.name, ad_group.id, ad_group.name FROM ad_group
        WHERE ad_group.status = 'ENABLED' AND campaign.status = 'ENABLED' """):
        m[(r.campaign.name, r.ad_group.name)] = r.ad_group.id
    return m


def get_existing_negatives():
    s = set()
    for r in ga_svc.search(customer_id=CUSTOMER_ID, query="""
        SELECT campaign.id, campaign_criterion.keyword.text,
               campaign_criterion.keyword.match_type
        FROM campaign_criterion WHERE campaign_criterion.type = 'KEYWORD'
          AND campaign_criterion.negative = TRUE """):
        s.add((r.campaign.id,
               r.campaign_criterion.keyword.text.lower(),
               r.campaign_criterion.keyword.match_type.name))
    return s


def get_existing_keywords():
    s = set()
    for r in ga_svc.search(customer_id=CUSTOMER_ID, query="""
        SELECT ad_group.id, ad_group_criterion.keyword.text,
               ad_group_criterion.keyword.match_type
        FROM ad_group_criterion WHERE ad_group_criterion.type = 'KEYWORD'
          AND ad_group_criterion.negative = FALSE """):
        s.add((r.ad_group.id,
               r.ad_group_criterion.keyword.text.lower(),
               r.ad_group_criterion.keyword.match_type.name))
    return s


# ================== 批量提交核心 ==================
def _batch_mutate(method, request_type_name, ops, batch=500):
    created, failed = 0, 0
    msgs = []
    for i in range(0, len(ops), batch):
        chunk = ops[i:i+batch]
        try:
            req = client.get_type(request_type_name)
            req.customer_id = CUSTOMER_ID
            req.operations.extend(chunk)
            req.partial_failure = True
            resp = method(request=req)
            ok = sum(1 for r in resp.results if r.resource_name)
            created += ok
            if resp.partial_failure_error.code != 0:
                from google.ads.googleads.v23.errors.types import google_ads_failure
                failure = google_ads_failure.GoogleAdsFailure.deserialize(
                    resp.partial_failure_error.details[0].value)
                for err in failure.errors:
                    failed += 1
                    if len(msgs) < 10:
                        msgs.append(err.message[:120])
            print(f"   批 {i//batch+1}: +{ok} / {len(chunk)-ok} 失败")
        except GoogleAdsException as e:
            print(f"   ✗ 批 {i//batch+1}: {e.failure.errors[0].message[:200]}")
            failed += len(chunk)
    return created, failed, msgs


# ================== 高层函数 ==================
def add_negatives(items, level="Campaign"):
    """items: list of dicts {campaign, ad_group(optional), text, match_type}"""
    camp_map = get_campaign_map()
    ag_map = get_adgroup_map() if level == "AdGroup" else {}
    existing = get_existing_negatives()

    ops = []
    for it in items:
        camp_name = it["campaign"]
        if camp_name not in camp_map:
            print(f"   ⚠ Campaign 不存在：{camp_name}"); continue
        camp_id = camp_map[camp_name]
        text = it["text"].strip()
        mt = MATCH_TYPE.get(it.get("match_type", "Phrase match"), "PHRASE")
        if (camp_id, text.lower(), mt) in existing:
            continue
        op = client.get_type("CampaignCriterionOperation")
        c = op.create
        c.campaign = camp_svc.campaign_path(CUSTOMER_ID, camp_id)
        c.negative = True
        c.keyword.text = text
        c.keyword.match_type = client.enums.KeywordMatchTypeEnum[mt]
        ops.append(op)

    print(f"▶ 否定词：待创建 {len(ops)} / 总 {len(items)}（去重后）")
    if ops:
        c, f, m = _batch_mutate(camp_crit_svc.mutate_campaign_criteria,
                                 "MutateCampaignCriteriaRequest", ops)
        print(f"   ✅ +{c}  失败 {f}")
        for msg in m: print(f"     - {msg}")


def add_keywords(items):
    """items: list of {campaign, ad_group, text, match_type, cpc(optional)}"""
    ag_map = get_adgroup_map()
    existing = get_existing_keywords()

    ops = []
    for it in items:
        key = (it["campaign"], it["ad_group"])
        if key not in ag_map:
            print(f"   ⚠ AdGroup 不存在：{key}"); continue
        ag_id = ag_map[key]
        text = it["text"].strip()
        mt = MATCH_TYPE.get(it.get("match_type", "Exact match"), "EXACT")
        if (ag_id, text.lower(), mt) in existing:
            continue
        op = client.get_type("AdGroupCriterionOperation")
        c = op.create
        c.ad_group = ag_svc.ad_group_path(CUSTOMER_ID, ag_id)
        c.status = client.enums.AdGroupCriterionStatusEnum.ENABLED
        c.keyword.text = text
        c.keyword.match_type = client.enums.KeywordMatchTypeEnum[mt]
        if it.get("cpc"):
            c.cpc_bid_micros = int(float(it["cpc"]) * 1e6)
        ops.append(op)

    print(f"▶ 正向关键词：待创建 {len(ops)} / 总 {len(items)}（去重后）")
    if ops:
        c, f, m = _batch_mutate(ag_crit_svc.mutate_ad_group_criteria,
                                 "MutateAdGroupCriteriaRequest", ops)
        print(f"   ✅ +{c}  失败 {f}")
        for msg in m: print(f"     - {msg}")


def pause_keywords(criterion_ids):
    """criterion_ids: list of (ad_group_id, criterion_id) tuples 或 list of resource_name"""
    ops = []
    for item in criterion_ids:
        op = client.get_type("AdGroupCriterionOperation")
        if isinstance(item, tuple):
            ag_id, crit_id = item
            op.update.resource_name = ag_crit_svc.ad_group_criterion_path(
                CUSTOMER_ID, ag_id, crit_id)
        else:
            op.update.resource_name = item
        op.update.status = client.enums.AdGroupCriterionStatusEnum.PAUSED
        op.update_mask.paths.append("status")
        ops.append(op)
    print(f"▶ 暂停关键词：{len(ops)} 条")
    if ops:
        c, f, _ = _batch_mutate(ag_crit_svc.mutate_ad_group_criteria,
                                 "MutateAdGroupCriteriaRequest", ops)
        print(f"   ✅ 暂停 {c}  失败 {f}")


def update_campaign_budget(campaign_name, new_daily_amount):
    """改某 Campaign 的日预算（货币单位）。"""
    rows = list(ga_svc.search(customer_id=CUSTOMER_ID, query=f"""
        SELECT campaign.id, campaign.name, campaign_budget.id,
               campaign_budget.amount_micros
        FROM campaign WHERE campaign.name = '{campaign_name}' LIMIT 1 """))
    if not rows:
        print(f"   ✗ Campaign 找不到：{campaign_name}"); return
    r = rows[0]
    old = r.campaign_budget.amount_micros / 1e6
    budget_id = r.campaign_budget.id

    op = client.get_type("CampaignBudgetOperation")
    op.update.resource_name = budget_svc.campaign_budget_path(CUSTOMER_ID, budget_id)
    op.update.amount_micros = int(new_daily_amount * 1e6)
    op.update_mask.paths.append("amount_micros")

    req = client.get_type("MutateCampaignBudgetsRequest")
    req.customer_id = CUSTOMER_ID
    req.operations.append(op)
    resp = budget_svc.mutate_campaign_budgets(request=req)
    print(f"   ✅ {campaign_name}: 日预算 {old:.2f} → {new_daily_amount:.2f}")


# ================== CSV 入口 ==================
def load_neg_csv(path):
    items = []
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            items.append({
                "campaign": row["Campaign"],
                "ad_group": row.get("Ad group", ""),
                "text": row["Negative keyword"],
                "match_type": row.get("Type", "Phrase match"),
            })
    return items


def load_kw_csv(path):
    items = []
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            items.append({
                "campaign": row["Campaign"],
                "ad_group": row["Ad group"],
                "text": row["Keyword"],
                "match_type": row.get("Type", "Exact match"),
                "cpc": row.get("Default max. CPC", ""),
            })
    return items


# ================== 内联配置示例（改这里直接用） ==================
INLINE_NEG = [
    # {"campaign": "My_Campaign_EN", "text": "clothing manufacturer", "match_type": "Phrase match"},
]
INLINE_KW = [
    # {"campaign": "My_Campaign_EN", "ad_group": "Core Products",
    #  "text": "knit fabric supplier", "match_type": "Exact match"},
]


if __name__ == "__main__":
    if not CUSTOMER_ID:
        print("❌ 设置 CUSTOMER_ID 环境变量"); sys.exit(1)

    ap = argparse.ArgumentParser()
    ap.add_argument("--neg-csv", help="否定词 CSV 路径")
    ap.add_argument("--kw-csv", help="关键词 CSV 路径")
    ap.add_argument("--inline", action="store_true", help="用 INLINE_NEG / INLINE_KW 里的配置")
    args = ap.parse_args()

    if args.neg_csv:
        add_negatives(load_neg_csv(args.neg_csv))
    if args.kw_csv:
        add_keywords(load_kw_csv(args.kw_csv))
    if args.inline:
        if INLINE_NEG: add_negatives(INLINE_NEG)
        if INLINE_KW: add_keywords(INLINE_KW)
    if not any([args.neg_csv, args.kw_csv, args.inline]):
        ap.print_help()
