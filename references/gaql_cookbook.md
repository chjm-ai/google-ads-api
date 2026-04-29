# GAQL 查询速查

> Google Ads Query Language (GAQL) 片段集。全部可直接喂给 `GoogleAdsService.search()`。
> 使用时把 `{DATE}` 替换为 `DURING LAST_30_DAYS` 或 `BETWEEN '2026-01-01' AND '2026-03-31'`。
> **坑**：没有 `LAST_90_DAYS`，需要超过 30 天必须用 BETWEEN。

## 目录
- [1. 账户与结构](#1-账户与结构)
- [2. Campaign 表现](#2-campaign-表现)
- [3. AdGroup / 关键词](#3-adgroup--关键词)
- [4. 搜索词（用户真实搜索）](#4-搜索词用户真实搜索)
- [5. 地域 / 语言 / 设备 / 时段](#5-地域--语言--设备--时段)
- [6. 质量分 & 展示份额](#6-质量分--展示份额)
- [7. 广告素材 & 资产](#7-广告素材--资产)
- [8. 转化追踪](#8-转化追踪)
- [9. 预算 & 出价](#9-预算--出价)
- [10. 排查用](#10-排查用)

---

## 1. 账户与结构

**MCC 下列子账户**（`customer_id` 传 MCC 的 10 位 ID）：
```sql
SELECT customer_client.id, customer_client.descriptive_name,
       customer_client.currency_code, customer_client.time_zone,
       customer_client.manager, customer_client.test_account
FROM customer_client WHERE customer_client.level <= 1
```

**账户基础信息**：
```sql
SELECT customer.id, customer.descriptive_name, customer.currency_code,
       customer.time_zone, customer.auto_tagging_enabled,
       customer.conversion_tracking_setting.conversion_tracking_id
FROM customer LIMIT 1
```

**Campaign 全列表**（含暂停）：
```sql
SELECT campaign.id, campaign.name, campaign.status,
       campaign.advertising_channel_type, campaign.bidding_strategy_type,
       campaign.start_date, campaign.end_date
FROM campaign ORDER BY campaign.status, campaign.name
```

**AdGroup 全列表**：
```sql
SELECT ad_group.id, ad_group.name, ad_group.status,
       campaign.id, campaign.name, ad_group.cpc_bid_micros
FROM ad_group WHERE campaign.status = 'ENABLED'
```

---

## 2. Campaign 表现

**Top Campaign**（按花费）：
```sql
SELECT campaign.name, metrics.impressions, metrics.clicks,
       metrics.cost_micros, metrics.conversions, metrics.conversions_value,
       metrics.average_cpc, metrics.ctr
FROM campaign WHERE segments.date {DATE}
ORDER BY metrics.cost_micros DESC LIMIT 20
```

**按日拆分** Campaign 趋势：
```sql
SELECT campaign.name, segments.date, metrics.impressions,
       metrics.clicks, metrics.cost_micros, metrics.conversions
FROM campaign WHERE segments.date {DATE}
ORDER BY campaign.name, segments.date
```

---

## 3. AdGroup / 关键词

**AdGroup 表现**：
```sql
SELECT campaign.name, ad_group.name, metrics.impressions,
       metrics.clicks, metrics.cost_micros, metrics.conversions
FROM ad_group WHERE segments.date {DATE}
ORDER BY metrics.cost_micros DESC
```

**关键词表现**（`keyword_view` 是正向关键词视图）：
```sql
SELECT ad_group_criterion.keyword.text,
       ad_group_criterion.keyword.match_type,
       ad_group.name, campaign.name,
       metrics.impressions, metrics.clicks, metrics.cost_micros,
       metrics.conversions, metrics.ctr, metrics.average_cpc
FROM keyword_view WHERE segments.date {DATE}
  AND ad_group_criterion.status = 'ENABLED'
ORDER BY metrics.cost_micros DESC
```

**列所有否定词**（Campaign 级）：
```sql
SELECT campaign.id, campaign.name,
       campaign_criterion.keyword.text,
       campaign_criterion.keyword.match_type
FROM campaign_criterion
WHERE campaign_criterion.type = 'KEYWORD'
  AND campaign_criterion.negative = TRUE
```

**列所有否定词**（AdGroup 级）：
```sql
SELECT ad_group.id, ad_group.name,
       ad_group_criterion.keyword.text,
       ad_group_criterion.keyword.match_type
FROM ad_group_criterion
WHERE ad_group_criterion.type = 'KEYWORD'
  AND ad_group_criterion.negative = TRUE
```

---

## 4. 搜索词（用户真实搜索）

**原始搜索词**（每行一次展现匹配，需自行聚合）：
```sql
SELECT search_term_view.search_term, campaign.name, ad_group.name,
       metrics.impressions, metrics.clicks, metrics.cost_micros,
       metrics.conversions, metrics.conversions_value
FROM search_term_view WHERE segments.date {DATE}
```

**有转化的搜索词**（优先扩展来源）：
```sql
SELECT search_term_view.search_term, ad_group.name,
       metrics.conversions, metrics.cost_micros
FROM search_term_view WHERE segments.date {DATE}
  AND metrics.conversions > 0
ORDER BY metrics.conversions DESC
```

**高花费零转化**（直接否定候选）：
```sql
SELECT search_term_view.search_term, ad_group.name,
       metrics.cost_micros, metrics.clicks
FROM search_term_view WHERE segments.date {DATE}
  AND metrics.conversions = 0 AND metrics.cost_micros > 10000000
ORDER BY metrics.cost_micros DESC
```

---

## 5. 地域 / 语言 / 设备 / 时段

**Campaign 锁定的国家/区域**（`geo_target_constants/2840` = 美国）：
```sql
SELECT campaign.name,
       campaign_criterion.location.geo_target_constant,
       campaign_criterion.negative
FROM campaign_criterion
WHERE campaign_criterion.type = 'LOCATION'
```

**Campaign 锁定的语言**（`language_constants/1000` = EN）：
```sql
SELECT campaign.name,
       campaign_criterion.language.language_constant
FROM campaign_criterion
WHERE campaign_criterion.type = 'LANGUAGE'
```

**实际流量来源地**（可能跟锁定不一致！）：
```sql
SELECT campaign.name, geographic_view.country_criterion_id,
       metrics.impressions, metrics.clicks, metrics.cost_micros
FROM geographic_view WHERE segments.date {DATE}
ORDER BY metrics.impressions DESC
```
> `country_criterion_id` 是 `geoTargetConstants/xxx` 的数字部分，查 [Geo Targets CSV](https://developers.google.com/google-ads/api/data/geotargets) 翻译国家名。

**设备维度**：
```sql
SELECT campaign.name, segments.device,
       metrics.impressions, metrics.clicks, metrics.cost_micros,
       metrics.conversions
FROM campaign WHERE segments.date {DATE}
```

**时段（小时）**：
```sql
SELECT campaign.name, segments.hour, segments.day_of_week,
       metrics.impressions, metrics.clicks, metrics.cost_micros
FROM campaign WHERE segments.date {DATE}
```

---

## 6. 质量分 & 展示份额

**质量分（逐关键词）**：
```sql
SELECT ad_group_criterion.keyword.text,
       ad_group_criterion.quality_info.quality_score,
       ad_group_criterion.quality_info.creative_quality_score,
       ad_group_criterion.quality_info.post_click_quality_score,
       ad_group_criterion.quality_info.search_predicted_ctr
FROM keyword_view WHERE ad_group_criterion.status = 'ENABLED'
  AND ad_group_criterion.quality_info.quality_score > 0
```

**展示份额（Campaign）**：
```sql
SELECT campaign.name,
       metrics.search_impression_share,
       metrics.search_budget_lost_impression_share,
       metrics.search_rank_lost_impression_share,
       metrics.search_top_impression_share
FROM campaign WHERE segments.date {DATE}
```

---

## 7. 广告素材 & 资产

**响应式搜索广告（RSA）素材**：
```sql
SELECT ad_group.name, ad_group_ad.ad.id,
       ad_group_ad.ad.responsive_search_ad.headlines,
       ad_group_ad.ad.responsive_search_ad.descriptions,
       ad_group_ad.status, ad_group_ad.ad_strength
FROM ad_group_ad
WHERE ad_group_ad.ad.type = 'RESPONSIVE_SEARCH_AD'
  AND ad_group_ad.status != 'REMOVED'
```

**广告扩展（Asset）**：
```sql
SELECT asset.id, asset.name, asset.type,
       asset.sitelink_asset.link_text,
       asset.sitelink_asset.description1,
       asset.callout_asset.callout_text
FROM asset
```

---

## 8. 转化追踪

**已配置的转化动作**：
```sql
SELECT conversion_action.id, conversion_action.name,
       conversion_action.status, conversion_action.type,
       conversion_action.category,
       conversion_action.primary_for_goal,
       conversion_action.counting_type,
       conversion_action.value_settings.default_value
FROM conversion_action WHERE conversion_action.status != 'REMOVED'
```

**按转化类型拆分花费**：
```sql
SELECT campaign.name, segments.conversion_action_name,
       metrics.conversions, metrics.conversions_value,
       metrics.cost_micros
FROM campaign WHERE segments.date {DATE}
  AND metrics.conversions > 0
```

---

## 9. 预算 & 出价

**Campaign 预算**：
```sql
SELECT campaign.name, campaign_budget.name,
       campaign_budget.amount_micros,
       campaign_budget.delivery_method
FROM campaign WHERE campaign.status = 'ENABLED'
```

**出价策略**：
```sql
SELECT campaign.name, campaign.bidding_strategy_type,
       campaign.target_cpa.target_cpa_micros,
       campaign.target_roas.target_roas,
       campaign.maximize_conversions.target_cpa_micros
FROM campaign WHERE campaign.status = 'ENABLED'
```

---

## 10. 排查用

**change_event**（最近 30 天谁改了什么，上限 30 天 + 10000 行）：
```sql
SELECT change_event.change_date_time, change_event.user_email,
       change_event.resource_type, change_event.change_resource_type,
       change_event.client_type, change_event.changed_fields
FROM change_event
WHERE change_event.change_date_time >= '2026-03-20 00:00:00'
ORDER BY change_event.change_date_time DESC LIMIT 100
```

**最近 30 天策略建议**（Recommendations）：
```sql
SELECT recommendation.type, recommendation.impact.base_metrics,
       recommendation.campaign, recommendation.ad_group
FROM recommendation
```
