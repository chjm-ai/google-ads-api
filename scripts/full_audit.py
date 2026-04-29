"""
全账户审计：10 个维度跑一遍，找烧废钱的地方。

用法：
  export CUSTOMER_ID=1234567890
  export DAYS=90                    # 默认 90
  grpc_proxy=... python full_audit.py

输出：控制台打印所有 10 节结果。可用 `python full_audit.py > audit.txt` 存文件。

审计节：
  1. Campaign 设置（出价策略/搜索伙伴/展示网络/日预算）
  2. 地理定向（定向和排除的国家/地区）
  3. 语言定向
  4. 实际流量来源国家（检查地理泄漏）
  5. 设备维度表现（电脑/手机/平板 CVR 对比）
  6. 时段表现（哪些小时烧得最凶）
  7. 关键词质量分（低 QS 烧钱）
  8. 展现份额（预算丢失 vs 排名丢失）
  9. 广告创意表现
 10. 转化追踪配置
"""
import os, pathlib, time, sys, datetime as dt
from collections import defaultdict
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from _common import load_client

HERE = pathlib.Path(__file__).parent
client = load_client(__file__)
CUSTOMER_ID = os.environ["CUSTOMER_ID"].replace("-", "")
DAYS = int(os.environ.get("DAYS", "90"))

today = dt.date.today()
start = today - dt.timedelta(days=DAYS)
DATE_RANGE = f"BETWEEN '{start}' AND '{today}'"


def retry(query, tries=4):
    svc = client.get_service("GoogleAdsService")
    for i in range(tries):
        try:
            return list(svc.search(customer_id=CUSTOMER_ID, query=query))
        except Exception as e:
            if i == tries - 1: raise
            time.sleep(2)


def h(t): print(f"\n{'='*70}\n  {t}\n{'='*70}")


# 1. Campaign 设置
h("1. Campaign 设置审计")
for r in retry("""
    SELECT campaign.id, campaign.name, campaign.status,
           campaign.bidding_strategy_type,
           campaign.network_settings.target_search_network,
           campaign.network_settings.target_content_network,
           campaign.network_settings.target_partner_search_network,
           campaign_budget.amount_micros
    FROM campaign WHERE campaign.status = 'ENABLED' """):
    c, b = r.campaign, r.campaign_budget
    sp = "⚠️ 是" if c.network_settings.target_search_network else "否"
    dn = "⚠️ 是" if c.network_settings.target_content_network else "否"
    print(f"  {c.name[:35]:35} 出价={c.bidding_strategy_type.name:15} "
          f"Search伙伴={sp} 展示网络={dn} 日预算={b.amount_micros/1e6:>7.2f}")


# 2. 地理定向
h("2. 地理定向（定向/排除）")
geo_rows = retry("""
    SELECT campaign.name, campaign_criterion.location.geo_target_constant,
           campaign_criterion.negative
    FROM campaign_criterion WHERE campaign_criterion.type = 'LOCATION'
      AND campaign.status = 'ENABLED' """)
geo_ids = set()
for r in geo_rows:
    g = r.campaign_criterion.location.geo_target_constant
    if g: geo_ids.add(g.split("/")[-1])

geo_names = {}
if geo_ids:
    ids_str = ",".join(f"'geoTargetConstants/{i}'" for i in geo_ids)
    for r in retry(f"""
        SELECT geo_target_constant.id, geo_target_constant.name,
               geo_target_constant.country_code, geo_target_constant.target_type
        FROM geo_target_constant
        WHERE geo_target_constant.resource_name IN ({ids_str}) """):
        g = r.geo_target_constant
        geo_names[str(g.id)] = f"{g.name} ({g.country_code}/{g.target_type})"

by_camp = defaultdict(lambda: {"pos":[],"neg":[]})
for r in geo_rows:
    g = r.campaign_criterion.location.geo_target_constant
    gid = g.split("/")[-1] if g else ""
    key = "neg" if r.campaign_criterion.negative else "pos"
    by_camp[r.campaign.name][key].append(geo_names.get(gid, gid))

for name, d in by_camp.items():
    print(f"\n  {name}")
    print(f"    ✅ 定向: {', '.join(d['pos'][:5])}{'...' if len(d['pos'])>5 else ''}")
    print(f"    ❌ 排除: {', '.join(d['neg']) if d['neg'] else '无'}")


# 3. 语言定向
h("3. 语言定向")
LANG = {"1000":"英","1017":"中","1019":"日","1014":"印尼","1037":"土耳其",
        "1004":"越南","1002":"阿拉伯","1003":"孟加拉","1005":"法","1010":"西"}
lang_by_camp = defaultdict(list)
for r in retry("""
    SELECT campaign.name, campaign_criterion.language.language_constant
    FROM campaign_criterion WHERE campaign_criterion.type = 'LANGUAGE'
      AND campaign.status = 'ENABLED' """):
    lid = r.campaign_criterion.language.language_constant.split("/")[-1]
    lang_by_camp[r.campaign.name].append(LANG.get(lid, f"lang_{lid}"))
for name, ls in lang_by_camp.items():
    print(f"  {name}: {', '.join(ls)}")


# 4. 流量来源国家
h(f"4. 实际流量来源国家 Top 15（{DAYS} 天）")
rows = retry(f"""
    SELECT geographic_view.country_criterion_id, campaign.name,
           metrics.impressions, metrics.clicks, metrics.cost_micros, metrics.conversions
    FROM geographic_view WHERE segments.date {DATE_RANGE}
    ORDER BY metrics.cost_micros DESC LIMIT 50 """)
cids = set(str(r.geographic_view.country_criterion_id) for r in rows)
cnames = {}
if cids:
    ids_str = ",".join(f"'geoTargetConstants/{i}'" for i in cids)
    for r in retry(f"""
        SELECT geo_target_constant.id, geo_target_constant.name, geo_target_constant.country_code
        FROM geo_target_constant WHERE geo_target_constant.resource_name IN ({ids_str}) """):
        g = r.geo_target_constant
        cnames[str(g.id)] = f"{g.name} ({g.country_code})"
print(f"  {'国家':28} {'Campaign':30} {'曝光':>6} {'点击':>5} {'花费':>8} {'转化':>5}")
for r in rows[:15]:
    n = cnames.get(str(r.geographic_view.country_criterion_id), "?")
    m = r.metrics
    print(f"  {n[:28]:28} {r.campaign.name[:30]:30} {m.impressions:>6} "
          f"{m.clicks:>5} {m.cost_micros/1e6:>7.2f} {m.conversions:>5.1f}")


# 5. 设备
h("5. 设备维度表现")
dev = defaultdict(lambda: defaultdict(lambda: [0,0,0,0]))
for r in retry(f"""
    SELECT segments.device, campaign.name,
           metrics.impressions, metrics.clicks, metrics.cost_micros, metrics.conversions
    FROM campaign WHERE segments.date {DATE_RANGE} AND campaign.status = 'ENABLED' """):
    d = r.segments.device.name; c = r.campaign.name; m = r.metrics
    dev[d][c][0] += m.impressions; dev[d][c][1] += m.clicks
    dev[d][c][2] += m.cost_micros; dev[d][c][3] += m.conversions

print(f"  {'设备':10} {'Campaign':35} {'曝光':>6} {'点击':>5} {'花费':>8} {'转化':>5} {'CVR':>6}")
for d in sorted(dev):
    for c, v in sorted(dev[d].items(), key=lambda x: -x[1][2]):
        cvr = v[3]/v[1]*100 if v[1] else 0
        print(f"  {d:10} {c[:35]:35} {v[0]:>6} {v[1]:>5} "
              f"{v[2]/1e6:>7.2f} {v[3]:>5.1f} {cvr:>5.1f}%")


# 6. 时段
h("6. 小时分布（柱状图看烧钱高峰）")
hours = defaultdict(lambda: [0,0,0,0])
for r in retry(f"""
    SELECT segments.hour, metrics.impressions, metrics.clicks, metrics.cost_micros, metrics.conversions
    FROM campaign WHERE segments.date {DATE_RANGE} """):
    hr = r.segments.hour; m = r.metrics
    hours[hr][0] += m.impressions; hours[hr][1] += m.clicks
    hours[hr][2] += m.cost_micros; hours[hr][3] += m.conversions

print(f"  {'h':>3} {'曝光':>6} {'点击':>5} {'花费':>8} {'转化':>5}  {'柱状':30}")
mx = max(v[2] for v in hours.values()) or 1
for h_ in sorted(hours):
    v = hours[h_]
    print(f"  {h_:>3} {v[0]:>6} {v[1]:>5} {v[2]/1e6:>7.2f} {v[3]:>5.1f}  {'█'*int(v[2]/mx*30)}")


# 7. 质量分
h("7. 关键词质量分分布")
scores = list(retry("""
    SELECT ad_group_criterion.keyword.text,
           ad_group_criterion.keyword.match_type,
           ad_group_criterion.quality_info.quality_score,
           ad_group_criterion.quality_info.creative_quality_score,
           ad_group_criterion.quality_info.post_click_quality_score,
           ad_group_criterion.quality_info.search_predicted_ctr,
           campaign.name
    FROM keyword_view WHERE ad_group_criterion.status = 'ENABLED'
      AND campaign.status = 'ENABLED' ORDER BY ad_group_criterion.quality_info.quality_score """))
qs_dist = defaultdict(int)
for r in scores: qs_dist[r.ad_group_criterion.quality_info.quality_score] += 1
print(f"  QS 分布: {dict(sorted(qs_dist.items()))}")
print(f"  {'关键词':30} {'QS':>3} {'创意':12} {'落地':12} {'预测CTR':12}")
for r in scores[:20]:
    qi = r.ad_group_criterion.quality_info
    k = r.ad_group_criterion.keyword
    print(f"  {k.text[:30]:30} {qi.quality_score:>3} "
          f"{qi.creative_quality_score.name[:12]:12} "
          f"{qi.post_click_quality_score.name[:12]:12} "
          f"{qi.search_predicted_ctr.name[:12]:12}")


# 8. 展现份额
h("8. 展现份额（预算丢失 vs 排名丢失）")
print(f"  {'Campaign':35} {'获得':>8} {'预算丢':>8} {'排名丢':>8} {'顶部':>8} {'绝对顶':>8}")
for r in retry(f"""
    SELECT campaign.name, metrics.search_impression_share,
           metrics.search_budget_lost_impression_share,
           metrics.search_rank_lost_impression_share,
           metrics.search_top_impression_share,
           metrics.search_absolute_top_impression_share
    FROM campaign WHERE segments.date {DATE_RANGE} AND campaign.status = 'ENABLED' """):
    m = r.metrics
    pct = lambda v: f"{v*100:.1f}%" if v >= 0 else "N/A"
    print(f"  {r.campaign.name[:35]:35} {pct(m.search_impression_share):>8} "
          f"{pct(m.search_budget_lost_impression_share):>8} "
          f"{pct(m.search_rank_lost_impression_share):>8} "
          f"{pct(m.search_top_impression_share):>8} "
          f"{pct(m.search_absolute_top_impression_share):>8}")


# 9. 广告素材
h(f"9. 广告素材表现（{DAYS} 天）")
print(f"  {'Campaign':25} {'AdGroup':25} {'状态':8} {'曝光':>5} {'点击':>4} {'CTR':>6} {'转化':>5}")
for r in retry(f"""
    SELECT ad_group_ad.ad.id, ad_group_ad.status,
           ad_group.name, campaign.name,
           metrics.impressions, metrics.clicks, metrics.ctr, metrics.conversions
    FROM ad_group_ad WHERE segments.date {DATE_RANGE}
      AND ad_group_ad.status IN ('ENABLED','PAUSED')
    ORDER BY metrics.impressions DESC LIMIT 20 """):
    m = r.metrics
    if m.impressions == 0: continue
    print(f"  {r.campaign.name[:25]:25} {r.ad_group.name[:25]:25} "
          f"{r.ad_group_ad.status.name:8} {m.impressions:>5} {m.clicks:>4} "
          f"{m.ctr*100:>5.2f}% {m.conversions:>5.1f}")


# 10. 转化动作
h("10. 转化动作配置")
print(f"  {'名称':35} {'类型':15} {'类别':20} {'状态':10} {'计入':6}")
for r in retry("""
    SELECT conversion_action.name, conversion_action.type,
           conversion_action.category, conversion_action.status,
           conversion_action.include_in_conversions_metric,
           conversion_action.primary_for_goal
    FROM conversion_action """):
    c = r.conversion_action
    print(f"  {c.name[:35]:35} {c.type.name[:15]:15} {c.category.name[:20]:20} "
          f"{c.status.name:10} {str(c.include_in_conversions_metric):6}")

print(f"\n{'='*70}\n  审计完成\n{'='*70}")
