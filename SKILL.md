---
name: google-ads-api
description: 通过 Google Ads API 直接操作线上广告账户——查询结构/表现/搜索词/质量分，以及批量新增否定词、新增/暂停关键词、调预算、改设备出价。Use this whenever the user wants to read data from or make changes to a Google Ads account programmatically, says things like "查一下账户里最近搜索词"、"帮我加一批否定词"、"把某某关键词停掉"、"调一下预算"、"给我一份账户审计"、"Google Ads API 怎么用"、"look at my google ads account"、"bulk pause keywords"、"audit my google ads"。区别于 google-ads-creator（仅离线生成 CSV 供用户手动上传），本 skill 直接写入账户。**重要**：默认全局凭据固定放在 `~/.google-ads.yaml`。只有用户明确指定其他路径时，才通过 `GOOGLE_ADS_YAML` 覆盖。不要再搜索一堆项目目录里的 `google-ads.yaml`。
---

# Google Ads API 操作助手

## 定位

- **google-ads-creator**：离线「规划 + 生成 CSV」，用户在 Google Ads Editor 手动导入
- **google-ads-api（本 skill）**：直接通过 API 对线上账户查询和变更，免去人工导入步骤

当用户已经有运行中的 Google Ads 账户，想快速取数据或改配置，用本 skill。想从 0 做策略+素材的放到 google-ads-creator。

## 前提

用户需要有：
1. Google Ads Developer Token（API Center 申请，访问权限至少 Test/Explorer）
2. OAuth 2.0 credential JSON（Google Cloud Console 创建"桌面应用"）
3. Google Ads 账户 ID（10 位数字，如 `2997923150`；MCC 则填 `login_customer_id`）

没有上述条件的用户，先去 https://developers.google.com/google-ads/api/docs/first-call/overview 走流程，或用 google-ads-creator 先出 CSV。

## 快速流程

**第一次用（初始化）：**
1. 准备 `google-ads.yaml`（模板见 `assets/google-ads.yaml.example`）
2. 运行 `scripts/get_refresh_token.py` 拿 refresh_token（需要浏览器访问 Google 登录）
3. 运行 `scripts/probe.py` 验证连接 + 探测账户结构和访问权限等级

**日常查询：**
- 搜索词分析 → `scripts/search_term_analysis.py`
- 全账户审计（10 项）→ `scripts/full_audit.py`
- 自定义查询 → 参考 `references/gaql_cookbook.md` 写 GAQL

**变更账户：**
- 批量加否定词 / 加关键词 / 暂停关键词 / 改预算 → `scripts/apply_mutations.py`
- 具体 mutate 代码范式 → `references/mutate_patterns.md`

## 环境关键坑点（务必阅读）

### 1. 中国网络必须用小写 `grpc_proxy`

gRPC 客户端**不认** `HTTPS_PROXY`（大写），即便 requests 正常也会 `UNAVAILABLE`/`tcp handshaker shutdown`。运行时必须：

```bash
grpc_proxy=http://127.0.0.1:7890 \
http_proxy=http://127.0.0.1:7890 \
https_proxy=http://127.0.0.1:7890 \
python your_script.py
```

三个都要设。只设 `grpc_proxy` 有时也不够。

### 2. GAQL 没有 `LAST_90_DAYS` 日期字面量

合法的只有 `LAST_7_DAYS` / `LAST_14_DAYS` / `LAST_30_DAYS` 等。要查 90 天必须用范围：

```sql
WHERE segments.date BETWEEN '2026-01-19' AND '2026-04-19'
```

### 3. mutate 方法不能直接传 `partial_failure=True` kwarg

会 `TypeError: got an unexpected keyword argument 'partial_failure'`。必须构造 request 对象：

```python
req = client.get_type("MutateCampaignCriteriaRequest")
req.customer_id = customer_id
req.operations.extend(ops)
req.partial_failure = True
resp = svc.mutate_campaign_criteria(request=req)
```

所有 mutate 方法（`mutate_ad_group_criteria` / `mutate_campaign_budgets` 等）同理。

### 4. 变更前先查线上已有，做去重

mutate 对已存在的 criterion 会报 `DUPLICATE_KEYWORD` / `CRITERION_EXISTS`。加否定词 / 加关键词前，先跑一次查询把现有 `(campaign_id, text, match_type)` 或 `(ad_group_id, text, match_type)` 收集到 set，过滤后再提交。`scripts/apply_mutations.py` 已内置这个逻辑。

### 5. 访问权限等级的限制

| 等级 | 日调用 | 关键限制 |
|---|---|---|
| Test | 无限 | 只能操作测试账户 |
| Explorer（默认） | 15,000 ops/日 | **KeywordPlanIdeaService 不能用**（关键词创意 + 搜索量） |
| Basic | 更高 | 需申请 + 审批（填产品 PDF） |
| Standard | 最高 | 生产级 |

如果用户说"查搜索量"但跑 `KeywordPlanIdeaService` 失败，多半是 Explorer 权限。建议他先申请 Basic。

### 6. 字段名陷阱

- `campaign_criterion.location.geo_target_constant` ✅  
  `campaign_criterion.geo_target_constant` ❌（会 UNRECOGNIZED_FIELD）
- `metrics.cost_micros`（单位是微元，除以 1e6 得货币单位）
- `search_impression_share` 范围 0~1，乘 100 得百分比

更多字段索引见 `references/gaql_cookbook.md`。

## 凭据文件查找（重要）

所有脚本（除 `get_refresh_token.py`）调用 `_common.load_client()` 按如下顺序查找 `google-ads.yaml`：

1. `$GOOGLE_ADS_YAML` 环境变量指向的路径（**最推荐**）
2. `~/.google-ads.yaml`（默认全局共享凭据）

**默认直接用 `~/.google-ads.yaml`，不要再扫描其他目录**。如果用户确实要用项目内另一份凭据，再显式设置 `GOOGLE_ADS_YAML`。

如果用户已有 yaml，最省事是：
```bash
export GOOGLE_ADS_YAML=/path/to/existing/google-ads.yaml
export CUSTOMER_ID=1234567890
python /path/to/skill/scripts/probe.py
```

## 脚本与参数约定

`CUSTOMER_ID` 通过环境变量传入；凭据查找见上。

| 脚本 | 作用 | 常用参数 |
|---|---|---|
| `get_refresh_token.py` | 一次性拿 refresh_token 并写入 yaml | 无 |
| `probe.py` | 8 项能力探测（账户/结构/表现/关键词/搜索词/创意） | `CUSTOMER_ID` env |
| `search_term_analysis.py` | 90 天搜索词+关键词，导 CSV + 分类 | `CUSTOMER_ID`, 日期范围 |
| `full_audit.py` | 10 项审计（设置/地理/语言/设备/时段/QS/IS/素材/转化） | `CUSTOMER_ID` |
| `apply_mutations.py` | 批量变更：读 CSV 或代码配置，API 写入 | `CUSTOMER_ID`, CSV 路径 |

## 提交变更的安全习惯

1. **先只读，再写**。跑 probe/audit 看清账户现状，再决定变更。
2. **变更都用 Add/Edit，不用 Remove**，除非用户明确要删。
3. **分批 500 条**，避免单次 request 超过 5000 operation 上限。
4. **partial_failure=True**，单行错误不影响其他。
5. **打印 + 确认规模**：提交前告诉用户"将添加 X 条到 Y 个 Campaign"。用户同意再跑。
6. **记录回滚方式**：Add 的后台选中删除即可；Edit 需要先记下原值（可跑查询导出当前状态）。

## 复用到新项目

复制 `scripts/` 所有文件到用户项目目录，默认仍然使用 `~/.google-ads.yaml`。如果该项目必须绑定另一份凭据，再单独设置 `GOOGLE_ADS_YAML`。脚本之间独立，可单独用。

## 进一步阅读

- `references/gaql_cookbook.md` — 常用 GAQL 查询片段（按主题分）
- `references/mutate_patterns.md` — 变更操作代码范式（按变更类型分）
- `references/pitfalls.md` — 详细踩坑清单（本 SKILL.md 只列了关键几条）
