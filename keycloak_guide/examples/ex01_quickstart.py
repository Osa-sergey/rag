"""Пример 1: получить токен через Direct Access Grant.

ЦЕЛЬ: минимальная проверка, что локальный Keycloak запущен, realm 'vault'
импортирован, пользователь alice существует и секрет клиента совпадает
с realm-export.json.

ВНИМАНИЕ: `password` grant — только для dev. В продакшене его выключают.

Запуск:
    python -m keycloak_guide.examples.ex01_quickstart
"""
from __future__ import annotations

import json
import sys

import httpx


KEYCLOAK_URL = "http://localhost:8080"
REALM = "vault"
CLIENT_ID = "vault-backend"
CLIENT_SECRET = "vault-backend-secret-change-me"
USERNAME = "alice"
PASSWORD = "alice-pass"


def fetch_token() -> dict[str, str]:
    """Запросить access token через password flow."""
    url = f"{KEYCLOAK_URL}/realms/{REALM}/protocol/openid-connect/token"
    resp = httpx.post(
        url,
        data={
            "grant_type": "password",
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "username": USERNAME,
            "password": PASSWORD,
            "scope": "openid",
        },
        timeout=5.0,
    )
    resp.raise_for_status()
    return resp.json()


def main() -> int:
    try:
        token_response = fetch_token()
    except httpx.HTTPError as exc:
        print(f"[ERR] Не удалось получить токен: {exc}", file=sys.stderr)
        print("      Убедитесь, что Keycloak запущен: `docker compose up -d`")
        return 1

    access_token = token_response["access_token"]
    refresh_token = token_response["refresh_token"]

    print("=" * 70)
    print("OK — токены получены")
    print("=" * 70)
    print(f"expires_in:    {token_response['expires_in']} сек")
    print(f"token_type:    {token_response['token_type']}")
    print(f"scope:         {token_response.get('scope', '-')}")
    print()
    print("access_token (первые 60 символов):")
    print(f"  {access_token[:60]}...")
    print()
    print("refresh_token (первые 60 символов):")
    print(f"  {refresh_token[:60]}...")
    print()
    print("Теперь запустите examples/02_token_validation.py чтобы")
    print("проверить подпись и декодировать claims.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
