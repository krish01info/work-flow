"""HTTP client for the Instagram calls made through the Meta Graph API."""

import json

import requests


class InstagramGraphClient:
    def __init__(self, base_url: str, version: str, access_token: str | None):
        self._base_url = base_url
        self._version = version
        self._access_token = access_token

    def get(self, path: str, params: dict | None = None, timeout: float = 60):
        return self._request("GET", path, params, timeout)

    def post(self, path: str, data: dict | None = None):
        return self._request("POST", path, data)

    def _request(self, method: str, path: str, fields: dict | None, timeout: float = 60):
        payload = {**(fields or {}), "access_token": self._access_token}
        url = f"{self._base_url}/{self._version}/{path.lstrip('/')}"
        try:
            if method == "GET":
                response = requests.get(url, params=payload, timeout=timeout)
            else:
                response = requests.post(url, data=payload, timeout=60)
        except requests.RequestException as error:
            # The original message can include the full URL and access token.
            # Keep the exception type so callers handle it the same way.
            raise type(error)(
                f"Meta {method} /{path.lstrip('/')} failed: {type(error).__name__}"
            ) from None

        try:
            result = response.json()
        except Exception:
            result = {"raw": response.text}

        if not response.ok:
            raise RuntimeError(
                f"Meta {method} failed ({response.status_code}):\n"
                f"{json.dumps(result, indent=2)}"
            )
        return result
