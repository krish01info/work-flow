"""Helper to discover your INSTAGRAM_USER_ID from your META_ACCESS_TOKEN.

Run:
    python get_instagram_id.py

It reads META_ACCESS_TOKEN (or the older INSTAGRAM_ACCESS_TOKEN) from .env,
or asks for it without echoing. It uses the same Graph API version as the
publisher (META_GRAPH_VERSION, default v24.0).
"""

import getpass
import os
import sys
import requests
from dotenv import load_dotenv

load_dotenv()

GRAPH_VERSION = os.getenv("META_GRAPH_VERSION", "v24.0")

token = os.getenv("META_ACCESS_TOKEN") or os.getenv("INSTAGRAM_ACCESS_TOKEN")
if not token:
    token = getpass.getpass("Enter your Meta access token (input hidden): ").strip()

if not token:
    print("Error: No access token provided.")
    sys.exit(1)

print("\nQuerying Meta Graph API for connected Instagram Business / Creator accounts...\n")
url = f"https://graph.facebook.com/{GRAPH_VERSION}/me/accounts"
params = {
    "fields": "id,name,instagram_business_account{id,username}",
    "access_token": token,
}

try:
    resp = requests.get(url, params=params, timeout=20)
    data = resp.json()

    if "error" in data:
        print(f"Meta API Error: {data['error'].get('message')}")
        sys.exit(1)

    pages = data.get("data", [])
    if not pages:
        print("No Facebook Pages found associated with this access token.")
        print("Ensure your token has 'pages_show_list' and 'instagram_basic' permissions.")
        sys.exit(1)

    found = False
    for p in pages:
        page_name = p.get("name")
        page_id   = p.get("id")
        ig_acc    = p.get("instagram_business_account")

        print(f"Facebook Page: {page_name} (ID: {page_id})")
        if ig_acc:
            ig_id = ig_acc.get("id")
            ig_username = ig_acc.get("username", "unknown")
            print(f"  -> Connected Instagram Account: @{ig_username}")
            print(f"  -> INSTAGRAM_USER_ID = {ig_id}\n")
            found = True
        else:
            print("  -> No Instagram Professional account connected to this Page.\n")

    if found:
        print(
            "SUCCESS! Save INSTAGRAM_USER_ID and META_ACCESS_TOKEN in your .env file "
            "and as GitHub Secrets. These are the names the publisher reads."
        )
    else:
        print("Ensure your Instagram account is switched to Professional (Creator or Business) and linked to your Facebook Page.")

except Exception as e:
    # The message can include the request URL and access token.
    print(f"Request failed: {type(e).__name__}")
