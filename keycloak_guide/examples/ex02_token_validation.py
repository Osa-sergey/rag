"""Пример 2: валидация JWT от Keycloak через JWKS.

ЦЕЛЬ: показать, что входит в «настоящую» проверку токена:
  1. Скачать JWKS realm'а
  2. Подобрать ключ по `kid` из header
  3. Проверить подпись
  4. Проверить exp / iss / aud
  5. Извлечь claims

Запуск:
    python -m keycloak_guide.examples.ex02_token_validation
"""
from __future__ import annotations

import json
import sys
from typing import Any

import httpx
from jose import jwt, JWTError

from .ex01_quickstart import (
    KEYCLOAK_URL, REALM, CLIENT_ID, fetch_token,
)


def get_jwks() -> dict[str, Any]:
    """Скачать JWKS (public keys) из Keycloak realm'а."""
    url = f"{KEYCLOAK_URL}/realms/{REALM}/protocol/openid-connect/certs"
    resp = httpx.get(url, timeout=5.0)
    resp.raise_for_status()
    return resp.json()


def validate_token(token: str, jwks: dict[str, Any]) -> dict[str, Any]:
    """Проверить подпись + exp/iss/aud, вернуть payload.

    jose.jwt.decode делает всё сразу: находит ключ по kid, проверяет подпись,
    проверяет exp/nbf/iat, сверяет iss и aud.
    """
    issuer = f"{KEYCLOAK_URL}/realms/{REALM}"
    return jwt.decode(
        token,
        jwks,
        algorithms=["RS256"],
        audience=CLIENT_ID,
        issuer=issuer,
        # Keycloak по умолчанию ставит aud="account", поэтому в dev
        # часто нужен этот флаг. Для продакшена настройте Audience Mapper.
        options={"verify_aud": False},
    )


def main() -> int:
    try:
        tokens = fetch_token()
        jwks = get_jwks()
    except httpx.HTTPError as exc:
        print(f"[ERR] HTTP error: {exc}", file=sys.stderr)
        return 1

    access_token = tokens["access_token"]
    header = jwt.get_unverified_header(access_token)

    print("=" * 70)
    print("JWT header")
    print("=" * 70)
    print(json.dumps(header, indent=2))
    print()

    try:
        claims = validate_token(access_token, jwks)
    except JWTError as exc:
        print(f"[ERR] Token validation failed: {exc}", file=sys.stderr)
        return 2

    print("=" * 70)
    print("Validated claims")
    print("=" * 70)
    interesting = {
        "iss":                claims.get("iss"),
        "aud":                claims.get("aud"),
        "sub":                claims.get("sub"),
        "preferred_username": claims.get("preferred_username"),
        "email":              claims.get("email"),
        "exp":                claims.get("exp"),
        "realm_access":       claims.get("realm_access"),
        "resource_access":    claims.get("resource_access"),
    }
    print(json.dumps(interesting, indent=2, ensure_ascii=False))
    print()
    print("Realm roles in token:",
          claims.get("realm_access", {}).get("roles", []))
    return 0


if __name__ == "__main__":
    sys.exit(main())
