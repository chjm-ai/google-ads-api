"""
拉取最近 N 天搜索词 + 关键词报告，导 CSV 并做基础分类。

用法：
  export CUSTOMER_ID=1234567890
  export DAYS=90                    # 可选，默认 90
  grpc_proxy=... python search_term_analysis.py

输出：
  search_terms_{DAYS}d.csv          — 聚合搜索词
  keywords_{DAYS}d.csv              — 聚合关键词
  控制台：分类打印（转化词 / 高花费无转化 / 本地语言 / 批发市场 / 竞品 / 信息型）

分类默认规则较通用，可改 CATEGORIES 里的正则以适配你的行业。
"""
import os, csv, pathlib, re, time, sys, datetime as dt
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
print(f"▶ 账户 {CUSTOMER_ID}  {start} → {today}  ({DAYS} 天)")


def retry(query, tries=4):
    svc = client.get_service("GoogleAdsService")
    for i in range(tries):
        try:
            return list(svc.search(customer_id=CUSTOMER_ID, query=query))
        except Exception as e:
            if i == tries - 1: raise
            print(f"   重试 {i+1}/{tries}  ({str(e)[:60]})")
            time.sleep(2)


# ===== 1. 搜索词 =====
print("▶ 拉搜索词报告...")
rows = retry(f"""
SELECT search_term_view.search_term, campaign.name, ad_group.name,
       metrics.impressions, metrics.clicks, metrics.cost_micros,
       metrics.conversions, metrics.conversions_value
FROM search_term_view WHERE segments.date {DATE_RANGE}
""")
print(f"   {len(rows)} 行")

agg = defaultdict(lambda: {"imp":0,"clk":0,"cost":0,"conv":0.0,"campaigns":set()})
for r in rows:
    t = r.search_term_view.search_term.strip().lower()
    m = r.metrics; a = agg[t]
    a["imp"] += m.impressions; a["clk"] += m.clicks
    a["cost"] += m.cost_micros / 1e6; a["conv"] += m.conversions
    a["campaigns"].add(r.campaign.name)

st_csv = HERE / f"search_terms_{DAYS}d.csv"
with open(st_csv, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["search_term","impressions","clicks","cost","conversions","ctr","cpc","campaigns"])
    for t, a in sorted(agg.items(), key=lambda x: -x[1]["cost"]):
        ctr = a["clk"]/a["imp"]*100 if a["imp"] else 0
        cpc = a["cost"]/a["clk"] if a["clk"] else 0
        w.writerow([t, a["imp"], a["clk"], f'{a["cost"]:.2f}', f'{a["conv"]:.1f}',
                    f"{ctr:.2f}", f"{cpc:.2f}", "|".join(sorted(a["campaigns"]))])
print(f"   ✅ {st_csv.name}  ({len(agg)} unique)")


# ===== 2. 关键词 =====
print("\n▶ 拉关键词报告...")
kw_rows = retry(f"""
SELECT ad_group_criterion.keyword.text,
       ad_group_criterion.keyword.match_type, campaign.name,
       metrics.impressions, metrics.clicks, metrics.cost_micros, metrics.conversions
FROM keyword_view WHERE segments.date {DATE_RANGE}
  AND ad_group_criterion.status = 'ENABLED'
""")
kw_agg = defaultdict(lambda: {"imp":0,"clk":0,"cost":0,"conv":0.0,"campaigns":set()})
for r in kw_rows:
    k = r.ad_group_criterion.keyword
    key = (k.text.lower(), k.match_type.name)
    m = r.metrics; a = kw_agg[key]
    a["imp"] += m.impressions; a["clk"] += m.clicks
    a["cost"] += m.cost_micros / 1e6; a["conv"] += m.conversions
    a["campaigns"].add(r.campaign.name)

kw_csv = HERE / f"keywords_{DAYS}d.csv"
with open(kw_csv, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["keyword","match_type","impressions","clicks","cost","conversions","campaigns"])
    for (t, mt), a in sorted(kw_agg.items(), key=lambda x: -x[1]["cost"]):
        w.writerow([t, mt, a["imp"], a["clk"], f'{a["cost"]:.2f}', f'{a["conv"]:.1f}',
                    "|".join(sorted(a["campaigns"]))])
print(f"   ✅ {kw_csv.name}  ({len(kw_agg)} unique)")


# ===== 3. 分类（可按行业调整规则） =====
CATEGORIES = {
    "批发市场/线下档口": re.compile(
        r"\b(zhongda|baima|shahe|shisanhang|merter|sahinbey|"
        r"guangzhou fabric market|dubai wholesale|bali market|jakarta market)\b", re.I),
    "竞品/大平台": re.compile(
        r"\b(alibaba|made-in-china|global sources|dhgate|shein|zara|temu|h&m|nike|adidas)\b", re.I),
    "信息型低意向": re.compile(
        r"\b(what|how|vs|near me|job|salary|meaning|definition|course|school|university)\b", re.I),
}

buckets = defaultdict(list)
for t, a in agg.items():
    if a["conv"] > 0:
        buckets["✅ 转化词（扩展）"].append((t, a)); continue
    matched = False
    for cat, pat in CATEGORIES.items():
        if pat.search(t):
            buckets[f"🚫 {cat}"].append((t, a)); matched = True; break
    if matched: continue
    if a["cost"] >= 10 and a["conv"] == 0:
        buckets["⚠️ 高花费零转化（观察/压价）"].append((t, a))
    elif a["imp"] >= 5 and a["clk"] == 0:
        buckets["💤 高曝光零点击"].append((t, a))
    else:
        buckets["其他长尾"].append((t, a))

print("\n" + "="*70 + "\n  分类\n" + "="*70)
for cat, items in buckets.items():
    items.sort(key=lambda x: -x[1]["cost"] if x[1]["cost"] else -x[1]["imp"])
    print(f"\n━━ {cat}（{len(items)}） ━━")
    for t, a in items[:12]:
        print(f"   {t[:55]:55} imp={a['imp']:>4} clk={a['clk']:>3} "
              f"cost={a['cost']:>6.2f} conv={a['conv']:>3.1f}")
    if len(items) > 12:
        print(f"   ...还有 {len(items)-12} 条（见 {st_csv.name}）")

total_cost = sum(a["cost"] for a in agg.values())
total_conv = sum(a["conv"] for a in agg.values())
wasted = sum(a["cost"] for t, a in agg.items()
             if any(p.search(t) for p in CATEGORIES.values()))
print(f"\n{'='*70}")
print(f"  {DAYS} 天花费 {total_cost:.2f}，转化 {total_conv:.0f}")
print(f"  可否定节省（保守）：{wasted:.2f}")
print(f"{'='*70}")
