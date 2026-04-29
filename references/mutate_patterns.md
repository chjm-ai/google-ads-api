# 变更操作代码范式

> 所有 mutate 代码通用骨架：`req = client.get_type("MutateXxxRequest")` → `req.customer_id / req.operations / req.partial_failure=True` → `method(request=req)`。
> **切勿** 使用 `method(operations=..., partial_failure=True)` 这种 kwargs 形式（v19+ 不再支持，会抛 `TypeError: unexpected keyword argument`）。

## 目录
- [1. 通用批量骨架](#1-通用批量骨架)
- [2. 新增 Campaign 级否定词](#2-新增-campaign-级否定词)
- [3. 新增 AdGroup 级否定词](#3-新增-adgroup-级否定词)
- [4. 新增正向关键词](#4-新增正向关键词)
- [5. 暂停 / 启用 / 删除关键词](#5-暂停--启用--删除关键词)
- [6. 修改关键词出价 (CPC)](#6-修改关键词出价-cpc)
- [7. 改日预算](#7-改日预算)
- [8. 修改 Campaign 状态 / 启停](#8-修改-campaign-状态--启停)
- [9. 设备 / 时段出价调整](#9-设备--时段出价调整)
- [10. 地域 / 语言定位](#10-地域--语言定位)
- [11. 添加/暂停 RSA 广告](#11-添加暂停-rsa-广告)
- [12. 解析 partial_failure_error](#12-解析-partial_failure_error)

---

## 1. 通用批量骨架

```python
def batch_mutate(method, request_type_name, ops, batch=500):
    """method 是 client.get_service(...).mutate_xxx；request_type_name 是对应 Request 类型名。"""
    created = failed = 0
    for i in range(0, len(ops), batch):
        chunk = ops[i:i+batch]
        req = client.get_type(request_type_name)
        req.customer_id = CUSTOMER_ID
        req.operations.extend(chunk)
        req.partial_failure = True           # 部分失败不回滚已成功的
        resp = method(request=req)
        created += sum(1 for r in resp.results if r.resource_name)
        if resp.partial_failure_error.code != 0:
            # 见 §12 解析失败详情
            ...
    return created, failed
```

> **每次最多 5000 op**（API 硬限），5000 以内分 500/批稳妥。

---

## 2. 新增 Campaign 级否定词

适合"整个 Campaign 都不想要"的词（例：`zara`、`h&m`）。

```python
op = client.get_type("CampaignCriterionOperation")
c = op.create
c.campaign = camp_svc.campaign_path(CUSTOMER_ID, campaign_id)
c.negative = True
c.keyword.text = "zara"
c.keyword.match_type = client.enums.KeywordMatchTypeEnum.PHRASE  # BROAD / PHRASE / EXACT

req = client.get_type("MutateCampaignCriteriaRequest")
req.customer_id = CUSTOMER_ID
req.operations.append(op)
req.partial_failure = True
resp = camp_crit_svc.mutate_campaign_criteria(request=req)
```

---

## 3. 新增 AdGroup 级否定词

适合"只在某个广告组无关"的词（例：在 Core Products 组里否掉 OEM 相关词）。

```python
op = client.get_type("AdGroupCriterionOperation")
c = op.create
c.ad_group = ag_svc.ad_group_path(CUSTOMER_ID, ad_group_id)
c.negative = True
c.keyword.text = "custom logo"
c.keyword.match_type = client.enums.KeywordMatchTypeEnum.PHRASE
# 注意：AdGroupCriterion 的 negative=True 时不需要设置 status
```

---

## 4. 新增正向关键词

```python
op = client.get_type("AdGroupCriterionOperation")
c = op.create
c.ad_group = ag_svc.ad_group_path(CUSTOMER_ID, ad_group_id)
c.status = client.enums.AdGroupCriterionStatusEnum.ENABLED
c.keyword.text = "knit fabric supplier"
c.keyword.match_type = client.enums.KeywordMatchTypeEnum.EXACT
# 可选：单词独立出价
c.cpc_bid_micros = int(0.8 * 1e6)   # $0.80
```

**去重要点**：提交前用 `get_existing_keywords()` 查已有 `(ad_group_id, text.lower(), match_type)` 集合，否则会命中 `DUPLICATE_KEYWORD` 错误（虽然 partial_failure 下不会整批失败，但脏数据）。

---

## 5. 暂停 / 启用 / 删除关键词

**暂停**（保留质量分，推荐优先于删除）：
```python
op = client.get_type("AdGroupCriterionOperation")
op.update.resource_name = ag_crit_svc.ad_group_criterion_path(
    CUSTOMER_ID, ad_group_id, criterion_id)
op.update.status = client.enums.AdGroupCriterionStatusEnum.PAUSED
op.update_mask.paths.append("status")   # 必须写 update_mask
```

**启用**：同上，`status = ENABLED`。

**删除**（不可恢复，质量分会丢失）：
```python
op = client.get_type("AdGroupCriterionOperation")
op.remove = ag_crit_svc.ad_group_criterion_path(
    CUSTOMER_ID, ad_group_id, criterion_id)
```

> **一次 operation 只能走一个 oneof**：`create` / `update` / `remove` 三选一。update 必须配 `update_mask`，否则报 `REQUIRED_FIELD_MISSING`。

---

## 6. 修改关键词出价 (CPC)

```python
op = client.get_type("AdGroupCriterionOperation")
op.update.resource_name = ag_crit_svc.ad_group_criterion_path(
    CUSTOMER_ID, ad_group_id, criterion_id)
op.update.cpc_bid_micros = int(1.20 * 1e6)
op.update_mask.paths.append("cpc_bid_micros")
```

**批量按比例调价**（先查现价，再算新价）：
```sql
SELECT ad_group_criterion.criterion_id, ad_group.id,
       ad_group_criterion.effective_cpc_bid_micros
FROM keyword_view WHERE ad_group_criterion.status = 'ENABLED'
```
读出来 `* 1.1` 后按上面模板写回。

---

## 7. 改日预算

```python
op = client.get_type("CampaignBudgetOperation")
op.update.resource_name = budget_svc.campaign_budget_path(CUSTOMER_ID, budget_id)
op.update.amount_micros = int(50 * 1e6)       # $50/day
op.update_mask.paths.append("amount_micros")

req = client.get_type("MutateCampaignBudgetsRequest")
req.customer_id = CUSTOMER_ID
req.operations.append(op)
resp = budget_svc.mutate_campaign_budgets(request=req)
```

> 先用 `SELECT campaign_budget.id FROM campaign WHERE campaign.name = 'xxx'` 拿到 `budget_id`。
> 多 Campaign 共享同一预算时改的是所有，小心。

---

## 8. 修改 Campaign 状态 / 启停

```python
op = client.get_type("CampaignOperation")
op.update.resource_name = camp_svc.campaign_path(CUSTOMER_ID, campaign_id)
op.update.status = client.enums.CampaignStatusEnum.PAUSED   # / ENABLED / REMOVED
op.update_mask.paths.append("status")
```

---

## 9. 设备 / 时段出价调整

**设备 bid modifier**（桌面 -20%，手机 +10%）：
```python
op = client.get_type("CampaignCriterionOperation")
c = op.create
c.campaign = camp_svc.campaign_path(CUSTOMER_ID, campaign_id)
c.device.type_ = client.enums.DeviceEnum.MOBILE
c.bid_modifier = 1.10    # +10%，减价用 0.80
```

**时段**（工作日上午 9-12 点加价）：
```python
c = op.create
c.campaign = camp_svc.campaign_path(CUSTOMER_ID, campaign_id)
c.ad_schedule.day_of_week = client.enums.DayOfWeekEnum.MONDAY
c.ad_schedule.start_hour = 9
c.ad_schedule.end_hour = 12
c.ad_schedule.start_minute = client.enums.MinuteOfHourEnum.ZERO
c.ad_schedule.end_minute = client.enums.MinuteOfHourEnum.ZERO
c.bid_modifier = 1.15
```

> 一次 op 只能加一个时段；7 天 × 多个小时段要拆成多个 op。

---

## 10. 地域 / 语言定位

**加地域**（印尼 = 2360）：
```python
c = op.create
c.campaign = camp_svc.campaign_path(CUSTOMER_ID, campaign_id)
c.location.geo_target_constant = "geoTargetConstants/2360"
```

**加语言**（英语 = 1000）：
```python
c = op.create
c.campaign = camp_svc.campaign_path(CUSTOMER_ID, campaign_id)
c.language.language_constant = "languageConstants/1000"
```

常见 constant：EN=1000 / ZH=1017 / JA=1019 / ID=1014 / TR=1037 / VI=1004 / AR=1002 / BN=1003 / FR=1005 / ES=1010。

**移除**（先查到 criterion_id，再 `op.remove = path`）。

---

## 11. 添加/暂停 RSA 广告

**新建响应式搜索广告**：
```python
op = client.get_type("AdGroupAdOperation")
a = op.create
a.ad_group = ag_svc.ad_group_path(CUSTOMER_ID, ad_group_id)
a.status = client.enums.AdGroupAdStatusEnum.ENABLED

rsa = a.ad.responsive_search_ad
for h in ["Headline 1", "Headline 2", "...至少 3 条，最多 15"]:
    asset = client.get_type("AdTextAsset")
    asset.text = h
    rsa.headlines.append(asset)
for d in ["Description 1", "Description 2"]:
    asset = client.get_type("AdTextAsset")
    asset.text = d
    rsa.descriptions.append(asset)

a.ad.final_urls.append("https://www.yourdomain.com/")
```

**暂停某条广告**：update `ad_group_ad.status = PAUSED`，update_mask 加 `status`。

---

## 12. 解析 partial_failure_error

`partial_failure=True` 时，失败不抛异常，而是塞在 `resp.partial_failure_error`。

```python
if resp.partial_failure_error.code != 0:
    from google.ads.googleads.v23.errors.types import google_ads_failure
    failure = google_ads_failure.GoogleAdsFailure.deserialize(
        resp.partial_failure_error.details[0].value)
    for err in failure.errors:
        # err.error_code.<具体字段>, err.message, err.location.field_path_elements
        idx = err.location.field_path_elements[0].index  # 对应 ops[idx]
        print(f"op[{idx}] 失败：{err.message}")
```

> **版本号要跟 SDK 对齐**：`from google.ads.googleads.v23.errors.types import ...`。装的 SDK 是 `v24` 就改成 `v24`。脚本里可以写成：
> ```python
> _GAFailure = client.get_type("GoogleAdsFailure")   # 更稳
> failure = type(_GAFailure).deserialize(resp.partial_failure_error.details[0].value)
> ```

常见失败 code：
| code | 含义 | 处理 |
| -- | -- | -- |
| `DUPLICATE_KEYWORD` | 关键词已存在 | 提交前去重（`get_existing_*`） |
| `INVALID_KEYWORD_TEXT` | 词含非法字符 | 去掉 `!`、`?`、过长、过短 |
| `CANNOT_ADD_CRITERION_TO_CAMPAIGN_WITH_NEGATIVE_TYPE` | 类型冲突 | 查下这个 Campaign 是否已有冲突定位 |
| `INVALID_BID` | 出价不合法 | 检查 currency 和微量单位（× 1e6） |
| `OPERATION_NOT_PERMITTED_FOR_REMOVED_RESOURCE` | 对象已删 | 用 `status != 'REMOVED'` 过滤 |
