"""
探测脚本：验证连接 + 看访问权限等级下能拿到什么数据。

用法：
  export CUSTOMER_ID=1234567890          # 投放账户 10 位 ID，可选
  export MCC_ID=1234567890               # 如有 MCC，填 MCC ID 自动列出子账户
  grpc_proxy=http://127.0.0.1:7890 \\
  http_proxy=http://127.0.0.1:7890 \\
  https_proxy=http://127.0.0.1:7890 \\
  python probe.py

  如果没给 CUSTOMER_ID 但给了 MCC_ID，会自动选第一个非管理类子账户。
"""
from google.ads.googleads.errors import GoogleAdsException
import os, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from _common import load_client

client = load_client(__file__)

MCC = os.environ.get("MCC_ID", "").replace("-", "") or None
TARGET = os.environ.get("CUSTOMER_ID", "").replace("-", "") or None


def h(title):
    print(f"\n{'='*60}\n  {title}\n{'='*60}")


def try_block(name, fn):
    print(f"\n▶ {name}")
    try:
        fn()
        print("  ✅ 成功")
    except GoogleAdsException as e:
        for err in e.failure.errors:
            print(f"  ❌ {err.error_code}: {err.message[:200]}")
    except Exception as e:
        print(f"  ❌ {type(e).__name__}: {str(e)[:200]}")


svc = client.get_service("GoogleAdsService")


# ---- 1. 列 MCC 下所有子账户（如果 MCC_ID 设置了）----
if MCC and not TARGET:
    h(f"1. MCC {MCC} 下的所有子账户")
    def list_accounts():
        global TARGET
        q = """
        SELECT customer_client.id, customer_client.descriptive_name,
               customer_client.currency_code, customer_client.time_zone,
               customer_client.manager, customer_client.test_account
        FROM customer_client
        WHERE customer_client.level <= 1
        """
        for row in svc.search(customer_id=MCC, query=q):
            c = row.customer_client
            mark = "🧪测试" if c.test_account else ("👔MCC" if c.manager else "📢投放")
            print(f"    {mark} {c.id}  {c.descriptive_name}  {c.currency_code}")
            if not c.manager and not c.test_account and not TARGET:
                TARGET = str(c.id)
        print(f"\n  → 使用账号 {TARGET}")
    try_block("列账号", list_accounts)

if not TARGET:
    print("❌ 未指定 CUSTOMER_ID，也没有 MCC 可枚举。设置环境变量后重试。")
    sys.exit(1)


# ---- 2. 账户基础信息 ----
h(f"2. 账户 {TARGET} 基础信息")
def customer_info():
    q = """
    SELECT customer.id, customer.descriptive_name, customer.currency_code,
           customer.time_zone, customer.auto_tagging_enabled
    FROM customer LIMIT 1
    """
    for row in svc.search(customer_id=TARGET, query=q):
        c = row.customer
        print(f"    ID: {c.id}  名称: {c.descriptive_name}")
        print(f"    币种: {c.currency_code}  时区: {c.time_zone}")
        print(f"    自动标记: {c.auto_tagging_enabled}")
try_block("Customer 信息", customer_info)


# ---- 3. Campaign 列表 ----
h("3. Campaign 列表")
def list_campaigns():
    q = """
    SELECT campaign.id, campaign.name, campaign.status,
           campaign.advertising_channel_type, campaign.bidding_strategy_type
    FROM campaign ORDER BY campaign.status, campaign.name LIMIT 30
    """
    for row in svc.search(customer_id=TARGET, query=q):
        c = row.campaign
        print(f"    [{c.status.name:8}] {c.name[:50]:50}  {c.advertising_channel_type.name}")
try_block("Campaign 列表", list_campaigns)


# ---- 4. 最近 7 天账户表现 ----
h("4. 最近 7 天账户表现")
def account_7d():
    q = """
    SELECT segments.date, metrics.impressions, metrics.clicks,
           metrics.cost_micros, metrics.conversions, metrics.ctr, metrics.average_cpc
    FROM customer WHERE segments.date DURING LAST_7_DAYS
    ORDER BY segments.date
    """
    print(f"    {'日期':12} {'曝光':>8} {'点击':>6} {'花费':>10} {'转化':>6} {'CTR':>7} {'CPC':>8}")
    for row in svc.search(customer_id=TARGET, query=q):
        m = row.metrics
        print(f"    {row.segments.date:12} {m.impressions:>8} {m.clicks:>6} "
              f"{m.cost_micros/1e6:>9.2f} {m.conversions:>6.1f} "
              f"{m.ctr*100:>6.2f}% {m.average_cpc/1e6:>7.2f}")
try_block("账户级指标", account_7d)


# ---- 5. Campaign 级表现 30 天 ----
h("5. Campaign Top10 (最近30天)")
def camp_30d():
    q = """
    SELECT campaign.name, metrics.impressions, metrics.clicks,
           metrics.cost_micros, metrics.conversions
    FROM campaign WHERE segments.date DURING LAST_30_DAYS
    ORDER BY metrics.cost_micros DESC LIMIT 10
    """
    print(f"    {'Campaign':40} {'曝光':>8} {'点击':>6} {'花费':>9} {'转化':>6}")
    for row in svc.search(customer_id=TARGET, query=q):
        c, m = row.campaign, row.metrics
        print(f"    {c.name[:40]:40} {m.impressions:>8} {m.clicks:>6} "
              f"{m.cost_micros/1e6:>8.2f} {m.conversions:>6.1f}")
try_block("Campaign 表现", camp_30d)


# ---- 6. 关键词表现 Top20 ----
h("6. 关键词 Top20 (最近30天)")
def kw_30d():
    q = """
    SELECT ad_group_criterion.keyword.text,
           ad_group_criterion.keyword.match_type,
           metrics.impressions, metrics.clicks, metrics.cost_micros
    FROM keyword_view WHERE segments.date DURING LAST_30_DAYS
      AND ad_group_criterion.status = 'ENABLED'
    ORDER BY metrics.impressions DESC LIMIT 20
    """
    print(f"    {'关键词':40} {'匹配':10} {'曝光':>7} {'点击':>5} {'花费':>8}")
    for row in svc.search(customer_id=TARGET, query=q):
        k, m = row.ad_group_criterion.keyword, row.metrics
        print(f"    {k.text[:40]:40} {k.match_type.name:10} "
              f"{m.impressions:>7} {m.clicks:>5} {m.cost_micros/1e6:>7.2f}")
try_block("关键词 Top20", kw_30d)


# ---- 7. 搜索词报告 Top30 ----
h("7. 用户实际搜索词 Top30 (最近30天)")
def st_30d():
    q = """
    SELECT search_term_view.search_term,
           metrics.impressions, metrics.clicks, metrics.cost_micros
    FROM search_term_view WHERE segments.date DURING LAST_30_DAYS
    ORDER BY metrics.impressions DESC LIMIT 30
    """
    print(f"    {'搜索词':50} {'曝光':>6} {'点击':>5} {'花费':>8}")
    for row in svc.search(customer_id=TARGET, query=q):
        m = row.metrics
        t = row.search_term_view.search_term
        print(f"    {t[:50]:50} {m.impressions:>6} {m.clicks:>5} {m.cost_micros/1e6:>7.2f}")
try_block("搜索词 Top30", st_30d)


# ---- 8. KeywordPlanIdeaService（Explorer 受限）----
h("8. KeywordPlanIdeaService — 探测权限等级")
print("   说明：Explorer 权限下此接口几乎必然受限。失败就说明是 Explorer。")
def kw_ideas():
    kp_svc = client.get_service("KeywordPlanIdeaService")
    req = client.get_type("GenerateKeywordIdeasRequest")
    req.customer_id = TARGET
    req.language = "languageConstants/1000"  # EN
    req.geo_target_constants.append("geoTargetConstants/2840")  # USA
    req.keyword_seed.keywords.extend(["knit fabric wholesale"])
    resp = kp_svc.generate_keyword_ideas(request=req)
    for idea in list(resp)[:5]:
        m = idea.keyword_idea_metrics
        print(f"    {idea.text[:45]:45} 月均搜索={m.avg_monthly_searches}")
try_block("关键词创意", kw_ideas)

print(f"\n{'='*60}\n  探测完成。如果 6 或 7 返回 0 行，说明账号还没投放数据。\n{'='*60}")
