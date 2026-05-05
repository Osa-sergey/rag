"""Пример 3: Keycloak + vault_acl — конец в конец с IDaaS-ландшафтом.

ЦЕЛЬ: показать полную цепочку, которая реализована в
vault_acl/keycloak_adapter.py:

    token
      │
      ▼
    KeycloakIdentityProvider.principal_from_token
      │   ├── JWKS verify (TTL cache)
      │   ├── MFA enforcement (acr/amr)
      │   └── tenant extraction
      ▼
    AuthenticatedPrincipal(identity, tenant, mfa)
      │
      ▼
    TenantRouter → VaultGatekeeper(policy.yaml)
      │
      ▼
    RuleResolver.can(...)
      │
      ▼
    LoggingAuditLogger → structured log

Запуск:
    python -m keycloak_guide.examples.ex03_vault_acl_integration
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from vault_acl.engine import RuleResolver
from vault_acl.gatekeeper import VaultGatekeeper
from vault_acl.keycloak_adapter import (
    KeycloakConfig,
    KeycloakGatekeeper,
    KeycloakIdentityProvider,
    KeycloakRoleMapper,
    LoggingAuditLogger,
    MFARequiredError,
    TenantRouter,
)
from vault_acl.loader import load_policy

from .ex01_quickstart import fetch_token


POLICY_PATH = Path(__file__).resolve().parents[2] / "vault_acl" / "conf" / "policy.yaml"


def build_keycloak_gatekeeper(require_mfa: bool = False) -> KeycloakGatekeeper:
    """Собрать полный IDaaS-стек.

    require_mfa=True включает требование MFA для admin/hr ролей — удобно
    для демонстрации MFARequiredError (токен из password-flow не содержит
    acr>=2 и adapter откажет).
    """
    policy = load_policy(POLICY_PATH)
    resolver = RuleResolver(policy)
    vault_gk = VaultGatekeeper(resolver)

    role_mapper = KeycloakRoleMapper(mapping={
        "vault-admin":  "admin",
        "vault-editor": "editor",
        "vault-viewer": "viewer",
        "vault-hr":     "hr",
        "vault-pm":     "project_manager",
    })

    idp = KeycloakIdentityProvider(
        config=KeycloakConfig(
            server_url="http://localhost:8080",
            realm="vault",
            client_id="vault-backend",
            verify_aud=False,
            require_mfa_for_roles=(
                frozenset({"admin", "hr"}) if require_mfa else frozenset()
            ),
        ),
        role_mapper=role_mapper,
    )

    # TenantRouter с одним default'ом — эквивалентно однотенантному режиму,
    # но показывает, как масштабировать на несколько vault'ов.
    router = TenantRouter(default_gatekeeper=vault_gk)

    return KeycloakGatekeeper(
        identity_provider=idp,
        tenant_router=router,
        audit_logger=LoggingAuditLogger(),
    )


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if not POLICY_PATH.exists():
        print(f"[ERR] policy.yaml не найден: {POLICY_PATH}", file=sys.stderr)
        return 1

    # ── Шаг 1: без требования MFA — ожидаем успешный доступ для admin ──
    gk = build_keycloak_gatekeeper(require_mfa=False)
    tokens = fetch_token()
    access_token = tokens["access_token"]

    principal = gk.principal_for(access_token)
    print("=" * 70)
    print("AuthenticatedPrincipal")
    print("=" * 70)
    print(f"  username: {principal.identity.username}")
    print(f"  roles:    {principal.identity.roles}")
    print(f"  tenant:   {principal.tenant}")
    print(f"  mfa:      {principal.mfa}")
    print()

    test_paths = [
        "projects/plan.md",
        "secrets/project-alpha/passwords.md",
        "hr/salary-2026.md",
        "daily/2026-04-15.md",
        "templates/meeting.md",
        ".vault_acl/policy.yaml",
    ]

    print("=" * 70)
    print("  Decisions for alice (vault-admin → admin)")
    print("=" * 70)
    print(f"{'path':<40} {'READ':<6} {'WRITE':<6} {'DELETE':<7}")
    print("-" * 70)
    for path in test_paths:
        r = "Y" if gk.can_read(access_token, path) else "-"
        w = "Y" if gk.can_write(access_token, path) else "-"
        d = "Y" if gk.can_delete(access_token, path) else "-"
        print(f"{path:<40} {r:<6} {w:<6} {d:<7}")
    print()

    # ── Шаг 2: с требованием MFA — ожидаем MFARequiredError ──────────
    print("=" * 70)
    print("  С требованием MFA для admin-роли")
    print("=" * 70)
    gk_mfa = build_keycloak_gatekeeper(require_mfa=True)
    try:
        gk_mfa.can_read(access_token, "projects/plan.md")
        print("[WARN] Ожидался MFARequiredError, но решение прошло. "
              "Видимо, в токене всё-таки есть acr>=2 или amr=['mfa'].")
    except MFARequiredError as exc:
        print(f"[OK] MFARequiredError сработал как и ожидалось:\n  {exc}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
