"""
一次性获取 refresh_token 并写入 google-ads.yaml。

前置：
  - 在 Google Cloud Console 创建"OAuth 客户端 ID"（类型：桌面应用），下载 JSON
  - 把 JSON 放在本脚本同目录，命名 client_secret.json
  - pip install google-auth-oauthlib google-ads

运行：
  python get_refresh_token.py
  → 弹出浏览器让你登录 Google 账号并授权
  → 生成/更新 google-ads.yaml

已知坑：
  - port 8080 常被占用（本地服务、Docker、AirPlay），改用 8765
  - 如果浏览器显示"未验证的应用"：在 OAuth 同意屏幕把自己加为测试用户
  - 如果中国网络打不开 Google 登录：先全局代理再跑
"""
from google_auth_oauthlib.flow import InstalledAppFlow
import pathlib, json, sys

import os
SCOPES = ["https://www.googleapis.com/auth/adwords"]
HERE = pathlib.Path(__file__).parent
# client_secret.json：先看当前工作目录，再看脚本同目录
_cs_candidates = [pathlib.Path.cwd() / "client_secret.json", HERE / "client_secret.json"]
CLIENT_SECRET_PATH = next((p for p in _cs_candidates if p.is_file()), _cs_candidates[0])
# yaml 输出位置：$GOOGLE_ADS_YAML > ~/.google-ads.yaml
_yaml_env = os.environ.get("GOOGLE_ADS_YAML", "").strip()
if _yaml_env:
    YAML_PATH = pathlib.Path(_yaml_env).expanduser()
else:
    YAML_PATH = pathlib.Path.home() / ".google-ads.yaml"
PORT = 8765  # 避开 8080

if not CLIENT_SECRET_PATH.exists():
    print(f"❌ 找不到 {CLIENT_SECRET_PATH}")
    print("   请从 Google Cloud Console 下载 OAuth 客户端 JSON 并放在此处。")
    sys.exit(1)

flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET_PATH), SCOPES)
creds = flow.run_local_server(port=PORT, prompt="consent", open_browser=True)

with open(CLIENT_SECRET_PATH) as f:
    cs = json.load(f)["installed"]

# 如果已有 yaml，保留 developer_token 和 login_customer_id
existing = {}
if YAML_PATH.exists():
    for line in YAML_PATH.read_text().splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            existing[k.strip()] = v.strip().strip('"')

dev_token = existing.get("developer_token") or "REPLACE_WITH_YOUR_DEVELOPER_TOKEN"
mcc_id = existing.get("login_customer_id") or ""

yaml_content = f'''developer_token: "{dev_token}"
client_id: "{cs['client_id']}"
client_secret: "{cs['client_secret']}"
refresh_token: "{creds.refresh_token}"
login_customer_id: "{mcc_id}"
use_proto_plus: true
'''
YAML_PATH.write_text(yaml_content)

print(f"\n✅ 已写入 {YAML_PATH}")
print(f"   refresh_token: {creds.refresh_token[:20]}...")
if dev_token == "REPLACE_WITH_YOUR_DEVELOPER_TOKEN":
    print("\n⚠️  记得打开 google-ads.yaml 填 developer_token（Google Ads → 工具与设置 → API Center）")
if not mcc_id:
    print("⚠️  如果账户挂在 MCC 下，填 login_customer_id（MCC 的 10 位 ID，不带横线）")
