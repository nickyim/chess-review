"""
OAuth login providers.

Each provider knows how to (1) build the URL that sends the user to the
provider's consent screen and (2) turn the callback's `code` into a verified
profile. Everything after that (finding/creating the user, sessions, cookies)
is provider-agnostic and lives in api/routes/auth.py.

To add a provider (GitHub, Apple, ...): subclass OAuthProvider, implement the
two methods, and register it in PROVIDERS. Users are linked by
(provider, subject), never by email, so a new provider can't take over an
existing account just by reporting the same email address.
"""

from dataclasses import dataclass
from typing import Dict, Optional
from urllib.parse import urlencode

import requests

from core.config import settings

HTTP_TIMEOUT_SECONDS = 10


class OAuthError(Exception):
    """The provider rejected the login or returned something unusable."""


@dataclass
class OAuthProfile:
    provider: str
    subject: str          # provider's stable, unique user id (never reused)
    email: Optional[str]
    email_verified: bool
    name: Optional[str]


class OAuthProvider:
    name: str

    def authorization_url(self, state: str) -> str:
        raise NotImplementedError

    def fetch_profile(self, code: str) -> OAuthProfile:
        """Exchange the callback code for a profile. Blocking (does HTTP)."""
        raise NotImplementedError


class GoogleProvider(OAuthProvider):
    name = "google"
    AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
    TOKEN_URL = "https://oauth2.googleapis.com/token"
    USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"

    def authorization_url(self, state: str) -> str:
        query = urlencode({
            "client_id": settings.GOOGLE_CLIENT_ID,
            "response_type": "code",
            "scope": "openid email profile",
            "redirect_uri": settings.GOOGLE_OAUTH_REDIRECT_URI,
            "state": state,
            "prompt": "select_account",
        })
        return f"{self.AUTH_URL}?{query}"

    def fetch_profile(self, code: str) -> OAuthProfile:
        try:
            token_resp = requests.post(
                self.TOKEN_URL,
                data={
                    "code": code,
                    "client_id": settings.GOOGLE_CLIENT_ID,
                    "client_secret": settings.GOOGLE_CLIENT_SECRET,
                    "redirect_uri": settings.GOOGLE_OAUTH_REDIRECT_URI,
                    "grant_type": "authorization_code",
                },
                timeout=HTTP_TIMEOUT_SECONDS,
            )
            token_json = token_resp.json()
        except (requests.RequestException, ValueError) as e:
            raise OAuthError(f"Google token exchange failed: {e}") from e

        access_token = token_json.get("access_token")
        if not token_resp.ok or not access_token:
            raise OAuthError(f"Google token exchange rejected: {token_json.get('error', token_resp.status_code)}")

        try:
            info_resp = requests.get(
                self.USERINFO_URL,
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=HTTP_TIMEOUT_SECONDS,
            )
            info = info_resp.json()
        except (requests.RequestException, ValueError) as e:
            raise OAuthError(f"Google userinfo request failed: {e}") from e

        if not info_resp.ok or not info.get("sub"):
            raise OAuthError("Google userinfo response missing subject")

        return OAuthProfile(
            provider=self.name,
            subject=str(info["sub"]),
            email=info.get("email"),
            email_verified=bool(info.get("email_verified")),
            name=info.get("name"),
        )


PROVIDERS: Dict[str, OAuthProvider] = {
    p.name: p for p in (GoogleProvider(),)
}


def get_provider(name: str) -> Optional[OAuthProvider]:
    return PROVIDERS.get(name)
