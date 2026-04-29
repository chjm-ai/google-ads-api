# 踩坑清单

本文件把 SKILL.md 顶部那 6 条关键坑点展开，再加一批调用过程中会遇到但不致命的小坑。从"卡半天才发现"到"只是烦人"按严重度排序。

## 目录
- [A. 认证 & 网络](#a-认证--网络)
- [B. SDK 调用形式](#b-sdk-调用形式)
- [C. GAQL 查询](#c-gaql-查询)
- [D. 权限与配额](#d-权限与配额)
- [E. 数据含义的误区](#e-数据含义的误区)
- [F. 变更安全](#f-变更安全)

---

## A. 认证 & 网络

### A1. 【高】gRPC 必须用小写 `grpc_proxy`
- 症状：查询挂起几十秒后 `ConnectionResetError` 或 `DEADLINE_EXCEEDED`。
- 原因：Google Ads Python SDK 走 gRPC，不认 `HTTPS_PROXY` / `HTTP_PROXY` 大写变量。
- 处理：每次调用都加上：
  ```bash
  grpc_proxy=http://127.0.0.1:7890 \
  http_proxy=http://127.0.0.1:7890 \
  https_proxy=http://127.0.0.1:7890 \
  python xxx.py
  ```
  或 `export` 到 shell profile（不会污染其他工具，因为这三个变量极少被其他工具使用）。

### A2. 【高】OAuth 端口 8080 几乎必冲突
- 症状：`Address already in use`，浏览器回调 404。
- 原因：AirPlay（macOS）、Docker Desktop、本地开发服务器常占 8080。
- 处理：OAuth flow 固定用 **8765**（已写进 `get_refresh_token.py`）。

### A3. 【中】OAuth 同意屏幕"未验证的应用"
- 症状：授权页红色告警，"前往高级 → 继续"才能过。
- 原因：应用没过 Google 审核。对于内部使用足够了。
- 处理：Cloud Console → OAuth 同意屏幕 → 把自己加进 **测试用户** 列表即可消除告警（应用仍是"测试"状态）。

### A4. 【中】refresh_token 只在首次授权返回一次
- 症状：第二次跑 `get_refresh_token.py` 却拿不到新 refresh_token。
- 原因：Google OAuth 默认只在 `access_type=offline` **且** `prompt=consent` 时返回。
- 处理：脚本里 `flow.run_local_server(prompt="consent", ...)` 已经写死。如果从别的地方复制代码要确认这一点。

### A5. 【低】`login_customer_id` 必须是 MCC ID，不是投放账户 ID
- 症状：`AuthenticationError.CUSTOMER_NOT_ENABLED` 或 "USER_PERMISSION_DENIED"。
- 原因：`google-ads.yaml` 里的 `login_customer_id` 是登录身份；客户 ID 是 `search(customer_id=...)` 里的。搞混就会拒绝。
- 处理：账户挂在 MCC 下 → 填 MCC 的 10 位 ID（去横线）；如果是独立账户 → 可以留空。

---

## B. SDK 调用形式

### B1. 【高】mutate 必须用 request 对象
- 症状：`TypeError: mutate_campaign_criteria() got an unexpected keyword argument 'partial_failure'`
- 原因：v19+ SDK 取消了 kwargs 形式。
- 错：
  ```python
  method(customer_id=..., operations=ops, partial_failure=True)
  ```
- 对：
  ```python
  req = client.get_type("MutateCampaignCriteriaRequest")
  req.customer_id = CUSTOMER_ID
  req.operations.extend(ops)
  req.partial_failure = True
  resp = method(request=req)
  ```

### B2. 【中】每个 Operation 只能选一个 oneof
- 症状：`OPERATION_REQUIRES_ONE_OF`。
- 原因：`op.create` / `op.update` / `op.remove` 三选一，不能同时赋值。
- 处理：做 update 时只写 `op.update.xxx`，做 remove 时只写 `op.remove = resource_name`，不要复用同一个 `op` 对象。

### B3. 【中】update 必须配 update_mask
- 症状：`REQUIRED_FIELD_MISSING: update_mask`。
- 原因：Protobuf update 的标准约定，必须告诉 API 哪些字段要改。
- 处理：每改一个字段，追加一次：
  ```python
  op.update_mask.paths.append("status")
  op.update_mask.paths.append("cpc_bid_micros")
  ```

### B4. 【中】enum 取值用 `.ENABLED` 不是字符串
- 对：`client.enums.AdGroupCriterionStatusEnum.ENABLED`
- 错：`"ENABLED"`（会报 `int expected` 之类）。

### B5. 【低】资源路径不能手拼
- 错：`f"customers/{CUSTOMER_ID}/campaigns/{id}"`（偶尔会错编码）。
- 对：`camp_svc.campaign_path(CUSTOMER_ID, id)` — 各 Service 都暴露 `xxx_path()` helper。

### B6. 【低】`partial_failure_error` 解析需要匹配 SDK 版本号
- 症状：`ImportError: cannot import name 'google_ads_failure' from 'google.ads.googleads.v23'`
- 原因：装的 SDK 是 `v24`，代码 import 了 `v23`。
- 处理：要么写死跟 `requirements.txt` 对齐，要么用更稳的方式：
  ```python
  _GAF = client.get_type("GoogleAdsFailure")
  failure = type(_GAF).deserialize(resp.partial_failure_error.details[0].value)
  ```

---

## C. GAQL 查询

### C1. 【高】没有 `LAST_90_DAYS`
- 可用的 literal：`TODAY / YESTERDAY / LAST_7_DAYS / LAST_14_DAYS / LAST_30_DAYS / THIS_MONTH / LAST_MONTH / ALL_TIME`。
- 超过 30 天用 `BETWEEN`：
  ```sql
  WHERE segments.date BETWEEN '2026-01-19' AND '2026-04-19'
  ```

### C2. 【中】`metrics.*` 必须和某个 FROM 匹配
- 症状：`REQUESTED_METRICS_FOR_MANAGER` 或字段不存在。
- 原因：不同 FROM 支持的 metrics/segments 不同，例如 `FROM customer_client` 不能带 metrics。
- 处理：官方文档有"可用字段"矩阵，或用 `GoogleAdsFieldService` 查。

### C3. 【中】`cost_micros` 单位是货币 × 1e6
- 症状：数字大得离谱（`12340000` = 12.34，不是 1234 万）。
- 处理：展示前统一 `/ 1e6`。同理 `cpc_bid_micros`、`amount_micros`。

### C4. 【低】字符串要单引号，不要双引号
- 错：`WHERE campaign.name = "My_Campaign"` → `UnexpectedInput`。
- 对：`WHERE campaign.name = 'My_Campaign'`。

### C5. 【低】`segments.date` 会让行爆炸
- 有 `segments.date` 就是按日拆行；没有就是汇总。聚合指标时别加 `segments.*`，除非你要趋势图。

---

## D. 权限与配额

### D1. 【高】Explorer 等级 → `KeywordPlanIdeaService` 基本没用
- 症状：`DEVELOPER_TOKEN_NOT_APPROVED` 或 `CUSTOMER_NOT_ENABLED`。
- 原因：Explorer 每天 15k 次，且很多接口被限制（预测类、建议类最明显）。
- 处理：接受现实，改用自己账户的 `search_term_view` 数据做种子词扩展；或申请 Basic Access。

### D2. 【中】MCC 查询必须传 MCC 作为 customer_id
- 想列 MCC 下的子账户：`search(customer_id=MCC_ID, query=customer_client...)`
- 想查某个子账户：`search(customer_id=CHILD_ID, ...)`，同时 `yaml.login_customer_id = MCC_ID`

### D3. 【低】配额超限先降频再找原因
- 症状：`QUOTA_ERROR.RESOURCE_EXHAUSTED`。
- 短期：sleep + retry；长期：减少 segments.date、合并多个 query。

---

## E. 数据含义的误区

### E1. 【高】"转化数"和"真实订单"不是一回事
- 症状：API 显示 10 次转化，业务系统只有 1 单。
- 原因：
  - 转化动作可能配的是"加购"、"页面停留"、"联系表单"。
  - 视频观看、Page View 这类软转化会被计入。
  - 归因窗口可能长达 30/90 天，报告"今日转化"含前几天的延迟归因。
- 处理：用 `segments.conversion_action_name` 拆，确认业务用的是哪个 action。

### E2. 【中】Broad Match 的搜索词和关键词常常看不出关联
- 现象：词 `knit fabric` Broad 开了，搜索词报告里出现 `zara`、`nike`。
- 原因：Broad Match 靠主题相关，不靠字面。
- 处理：对策是积极否定，或直接改 Exact + Phrase。

### E3. 【中】实际流量国家 ≠ Campaign 锁定国家
- 现象：Campaign 锁印尼，`geographic_view` 报告里却有一堆美国流量。
- 原因：`presence_or_interest`（默认行为）会给"对印尼感兴趣"的任何位置曝光。
- 处理：Campaign 设置 `geo_target_type_setting.positive_geo_target_type = PRESENCE`（只对在目标国家的人展示）。

### E4. 【低】质量分 0 不代表"差"，代表"数据不够"
- 症状：新加关键词质量分 `0`。
- 原因：Google 还没有足够展现数据来打分（通常几百次展现后出现）。
- 处理：不要据此暂停，再观察 3-7 天。

---

## F. 变更安全

### F1. 【高】先查后写，防 DUPLICATE_KEYWORD
- 症状：整批 500 条里有 200 条命中 DUPLICATE_KEYWORD，污染错误日志。
- 处理：mutate 前先跑 `get_existing_negatives()` / `get_existing_keywords()`，客户端去重。`apply_mutations.py` 已内置。

### F2. 【中】先 `validate_only=True` 试跑再正式提交
- 骚操作：
  ```python
  req.validate_only = True
  resp = method(request=req)   # 只返回校验结果，不真正写
  ```
- 建议大批量变更（> 1000 op）先这么试一次。

### F3. 【中】`partial_failure=True` 永远开
- 不开的话一条坏 op 会让整批 500 条都回滚，损失惨重。
- 开了以后成功的保留，失败的在 `partial_failure_error` 里；业务损失可控。

### F4. 【低】改预算前先 snapshot 当前值
- 查一次旧值打印出来，再写。出错时知道回退到多少。
- `apply_mutations.py` 的 `update_campaign_budget` 已经这么做。

### F5. 【低】Remove 不可恢复；优先用 PAUSE
- PAUSE 保留历史数据和质量分；REMOVE 后只有同样 text+match_type 新创建，但是重新积累数据。
- 除非明确要"永远清除"，默认 PAUSE。
