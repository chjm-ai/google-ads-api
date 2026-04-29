"""
共用工具：按顺序查找 google-ads.yaml 凭据文件。

查找优先级（先找到先用）：
  1. $GOOGLE_ADS_YAML      — 显式指定（最灵活）
  2. ~/.google-ads.yaml    — 全局共享凭据（默认）

使用：
    from _common import load_client
    client = load_client()        # 返回 GoogleAdsClient
"""
import os, pathlib, sys
from google.ads.googleads.client import GoogleAdsClient


def find_yaml(script_file=None):
    """返回固定凭据路径；找不到则打印候选列表并 sys.exit(1)。"""
    candidates = []

    env = os.environ.get("GOOGLE_ADS_YAML", "").strip()
    if env:
        candidates.append(pathlib.Path(env).expanduser())

    candidates.append(pathlib.Path.home() / ".google-ads.yaml")

    for p in candidates:
        if p.is_file():
            return p

    print("❌ 找不到 google-ads.yaml 凭据文件。已尝试：")
    for p in candidates:
        print(f"     - {p}")
    print("\n  解决方式（任选其一）：")
    print("   1. 设置 GOOGLE_ADS_YAML=/path/to/google-ads.yaml 指向已有文件")
    print("   2. 把真实凭据放到 ~/.google-ads.yaml")
    print("   3. 运行 get_refresh_token.py 生成或更新 ~/.google-ads.yaml")
    sys.exit(1)


def load_client(script_file=None):
    """加载并返回 GoogleAdsClient。script_file 建议传 __file__。"""
    yaml_path = find_yaml(script_file)
    print(f"▶ 使用凭据：{yaml_path}")
    return GoogleAdsClient.load_from_storage(str(yaml_path))
