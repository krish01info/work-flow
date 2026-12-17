"""
Run this script once to get a fresh DRIVE_REFRESH_TOKEN.
It will open a browser for you to authorize, then print the new token.

It needs google-auth-oauthlib, which the daily publisher does not install:
    python -m pip install google-auth-oauthlib
"""
from dotenv import load_dotenv
load_dotenv()

import os

try:
    from google_auth_oauthlib.flow import InstalledAppFlow
except ImportError:
    raise SystemExit(
        "This helper needs google-auth-oauthlib. Install it with:\n"
        "  python -m pip install google-auth-oauthlib"
    ) from None

CLIENT_ID     = os.getenv("GOOGLE_CLIENT_ID")
CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET")

if not CLIENT_ID or not CLIENT_SECRET:
    raise SystemExit("GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET missing from .env")

client_config = {
    "installed": {
        "client_id":     CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "auth_uri":      "https://accounts.google.com/o/oauth2/auth",
        "token_uri":     "https://oauth2.googleapis.com/token",
        "redirect_uris": ["urn:ietf:wg:oauth:2.0:oob", "http://localhost"],
    }
}

flow = InstalledAppFlow.from_client_config(
    client_config,
    scopes=["https://www.googleapis.com/auth/drive.file"],
)

creds = flow.run_local_server(port=0)

if not creds.refresh_token:
    raise SystemExit(
        "Google did not return a refresh token. Remove this app's access at "
        "https://myaccount.google.com/permissions and run the helper again."
    )

print("\n" + "="*60)
print("SUCCESS! Add this to your .env file:")
print("="*60)
print(f"\nDRIVE_REFRESH_TOKEN={creds.refresh_token}\n")
