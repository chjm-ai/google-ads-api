# google-ads-api — Claude Code Skill

A [Claude Code](https://claude.ai/code) skill for querying and mutating Google Ads accounts directly via the Google Ads API — no manual CSV imports needed.

## What it does

| Task | How |
|---|---|
| Account audit (10 checks) | `scripts/full_audit.py` |
| Search term analysis (90d) | `scripts/search_term_analysis.py` |
| Bulk add/pause keywords | `scripts/apply_mutations.py` |
| Add negative keywords | `scripts/apply_mutations.py` |
| Adjust budgets & bids | `scripts/apply_mutations.py` |
| Custom GAQL queries | See `references/gaql_cookbook.md` |

## Prerequisites

1. **Google Ads Developer Token** — [API Center](https://ads.google.com/aw/apicenter) (Test or Explorer access is enough to start)
2. **OAuth 2.0 credentials** — Google Cloud Console → Create project → OAuth consent screen → Credentials → Desktop app → download JSON
3. **Google Ads Account ID** — 10-digit number (use MCC ID if accounts are managed under a manager account)

## Setup

```bash
# 1. Install dependencies
pip install google-ads

# 2. Copy and fill in the credentials template
cp assets/google-ads.yaml.example ~/.google-ads.yaml
# Edit ~/.google-ads.yaml with your developer_token, client_id, client_secret

# 3. Get a refresh token (opens browser for Google login)
python scripts/get_refresh_token.py
# Paste the refresh_token into ~/.google-ads.yaml

# 4. Verify connection
CUSTOMER_ID=1234567890 python scripts/probe.py
```

> **China network**: gRPC requires lowercase proxy vars. Always run scripts with:
> ```bash
> grpc_proxy=http://127.0.0.1:7890 https_proxy=http://127.0.0.1:7890 python your_script.py
> ```

## Usage

```bash
# Full account audit
CUSTOMER_ID=1234567890 python scripts/full_audit.py

# Search term analysis
CUSTOMER_ID=1234567890 python scripts/search_term_analysis.py

# Apply mutations (edit the config section in the script first)
CUSTOMER_ID=1234567890 python scripts/apply_mutations.py
```

Credentials are read from `~/.google-ads.yaml` by default. Override with `GOOGLE_ADS_YAML=/path/to/other.yaml`.

## Reference docs

- `references/gaql_cookbook.md` — Common GAQL query patterns
- `references/mutate_patterns.md` — Code patterns for account mutations
- `references/pitfalls.md` — Known API gotchas (proxy, date literals, partial_failure, etc.)

## Using with Claude Code

Add this skill to your Claude Code setup and Claude will automatically use it when you ask things like:

- "查一下最近的搜索词报告"
- "帮我加一批否定词"
- "把这些关键词暂停掉"
- "给我跑一份账户审计"
- "audit my google ads account"
- "bulk pause keywords"

See `SKILL.md` for the full skill definition.

## License

MIT
