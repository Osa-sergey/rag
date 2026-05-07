"""Keycloak adapter for Vault ACL.

Мост между Keycloak (OIDC identity provider) и vault_acl (RBAC engine)
в рамках общего IDaaS-ландшафта проекта:

    ┌───────────────┐                                   ┌──────────────────┐
    │ LDAP/FreeIPA  │ ─── user federation ────────────► │  Keycloak realm  │
    │ (directory)   │       (groups → roles)            │  (OIDC issuer)   │
    └───────────────┘                                   └──────────────────┘
                                                                 │
                                                         access_token (JWT)
                                                                 ▼
                                                   ┌────────────────────────┐
                                                   │ KeycloakIdentityProvider│
                                                   │  • verify JWKS/iss/aud │
                                                   │  • enforce MFA (acr)   │
                                                   │  • pick tenant claim   │
                                                   └────────────────────────┘
                                                                 │
                                           AuthenticatedPrincipal(identity, tenant, mfa)
                                                                 ▼
                                                        ┌────────────────┐
                                                        │ TenantRouter   │
                                                        │ (tenant→vault) │
                                                        └────────────────┘
                                                                 │
                                                                 ▼
                                            VaultGatekeeper + RuleResolver (policy.yaml)
                                                                 │
                                                                 ▼
                                             AuditLogger(principal, path, action, decision)

Ключевые решения (соотнесены с IDaaS-ландшафтом):
* **Macro/micro split** — Keycloak отвечает за identity + глобальные роли (macro),
  vault_acl.policy.yaml — за тонкие правила путей (micro). Это явное разделение
  ответственности: смена identity provider'а не ломает правила vault_acl, и наоборот.
* **Policy (rules) остаётся в policy.yaml** — Keycloak НЕ хранит правила путей.
* **Роли приходят из токена**: realm_access.roles + resource_access.<client>.roles.
  Если Keycloak федерирует LDAP/FreeIPA, то эти роли фактически приходят из
  LDAP-групп через Group→Role mapper в Keycloak.
* **Multi-tenancy** — один Keycloak может обслуживать несколько vault'ов.
  Выбор tenant'а делается по claim'у (по умолчанию custom `vault_tenant`
  или group path); каждому tenant'у соответствует свой `VaultGatekeeper`.
* **MFA enforcement** — для критичных ролей (admin/hr) требуется `acr>=2`
  или `amr=["mfa"]` в токене. Без этого выдаётся MFARequiredError ещё до
  проверки прав — быстрый фейл и явный сигнал.
* **Audit trail** — каждое решение авторизации прогоняется через AuditLogger
  (по умолчанию — no-op, в проде — прокидываем в Loki/ELK/Prometheus).
* **Short-lived tokens** — access_token Keycloak обычно живёт 5 минут;
  не кешируйте результаты валидации дольше. Refresh делается клиентом,
  не адаптером.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Protocol

from .gatekeeper import VaultGatekeeper
from .models import Permission, UserIdentity


logger = logging.getLogger(__name__)


class KeycloakTokenError(Exception):
    """Токен не прошёл валидацию (подпись, срок, audience, issuer)."""


class MFARequiredError(KeycloakTokenError):
    """Пользователь прошёл первичную аутентификацию, но роль требует MFA.

    Keycloak помечает уровень аутентификации в claim'е `acr` (Authentication
    Context Class Reference) или `amr` (Authentication Methods References).
    Для ролей из require_mfa_for_roles мы требуем acr>=2 или "mfa" в amr.
    """


class TenantMismatchError(KeycloakTokenError):
    """Пользователь валиден, но относится к другому tenant'у, чем запрошенный."""


@dataclass
class KeycloakConfig:
    """Параметры подключения к Keycloak realm.

    server_url:             базовый URL, напр. "http://localhost:8080"
    realm:                  имя realm, напр. "vault"
    client_id:              clientId приложения (используется для
                            resource_access.<client>.roles и как audience при валидации)
    audience:               ожидаемое значение `aud` в токене.
                            Если None — берётся client_id.
    verify_aud:             проверять ли audience. Keycloak по умолчанию ставит
                            aud="account", поэтому в dev часто ставят False.
    algorithms:             допустимые алгоритмы подписи (Keycloak по умолчанию RS256).
    tenant_claim:           имя claim'а, в котором лежит tenant id (для multi-tenant).
                            Типично — кастомный mapper на группу или атрибут пользователя.
                            Если None — tenant-роутинг отключён.
    require_mfa_for_roles:  роли, которые обязаны логиниться через MFA.
                            Проверяется по acr/amr claim'у.
    mfa_acr_threshold:      минимальное значение acr (число в строке), при котором
                            считается, что MFA пройдена. По умолчанию "2".
    """
    server_url: str
    realm: str
    client_id: str
    audience: str | None = None
    verify_aud: bool = True
    algorithms: tuple[str, ...] = ("RS256",)
    tenant_claim: str | None = None
    require_mfa_for_roles: frozenset[str] = frozenset()
    mfa_acr_threshold: str = "2"

    @property
    def issuer(self) -> str:
        return f"{self.server_url.rstrip('/')}/realms/{self.realm}"

    @property
    def jwks_uri(self) -> str:
        return f"{self.issuer}/protocol/openid-connect/certs"


@dataclass
class KeycloakRoleMapper:
    """Перевод имён ролей Keycloak → имён ролей, которые ожидает policy.yaml.

    Пример:
        KeycloakRoleMapper(mapping={
            "vault-admin":  "admin",
            "vault-editor": "editor",
            "vault-viewer": "viewer",
        })

    Роли, которых нет в mapping, либо отбрасываются (strict=True),
    либо пропускаются as-is (strict=False, по умолчанию).
    """
    mapping: dict[str, str] = field(default_factory=dict)
    strict: bool = False

    def translate(self, kc_roles: Iterable[str]) -> list[str]:
        out: list[str] = []
        for r in kc_roles:
            if r in self.mapping:
                out.append(self.mapping[r])
            elif not self.strict:
                out.append(r)
        # dedupe, preserve order
        seen: set[str] = set()
        result: list[str] = []
        for r in out:
            if r not in seen:
                seen.add(r)
                result.append(r)
        return result


@dataclass
class AuthenticatedPrincipal:
    """Идентичность, уже проверенная Keycloak-адаптером.

    Это то, что реально передаётся дальше по цепочке: в VaultGatekeeper,
    в audit, в handler'ы. В отличие от голого UserIdentity, несёт контекст
    из токена: tenant, уровень MFA, время выдачи.

    `identity` — UserIdentity, совместимый с vault_acl.RuleResolver.
    `tenant`   — tenant id (для multi-tenant роутинга). None если не multi-tenant.
    `mfa`      — True если в токене зафиксирована MFA (acr>=threshold или amr=["mfa"]).
    `issued_at`— iat из токена, полезен для аудита.
    `raw_claims` — полный payload на случай кастомной логики (не логируйте целиком!).
    """
    identity: UserIdentity
    tenant: str | None = None
    mfa: bool = False
    issued_at: int | None = None
    raw_claims: dict[str, Any] = field(default_factory=dict, repr=False)


class KeycloakIdentityProvider:
    """Валидирует JWT от Keycloak и превращает claims в AuthenticatedPrincipal.

    Зависит от `python-jose` (jose.jwt) для декодирования и `httpx` для JWKS.
    Оба — опциональные зависимости: если их нет, класс поднимает ImportError
    только при первом обращении, чтобы не ломать остальной vault_acl.

    Использование:
        idp = KeycloakIdentityProvider(
            config=KeycloakConfig(
                server_url="http://localhost:8080",
                realm="vault",
                client_id="vault-backend",
                tenant_claim="vault_tenant",
                require_mfa_for_roles=frozenset({"admin", "hr"}),
            ),
            role_mapper=KeycloakRoleMapper(mapping={"vault-admin": "admin"}),
        )
        principal = idp.principal_from_token(access_token)
        gatekeeper.can_read(principal.identity, "projects/plan.md")
    """

    def __init__(
        self,
        config: KeycloakConfig,
        role_mapper: KeycloakRoleMapper | None = None,
        username_claim: str = "preferred_username",
        include_client_roles: bool = True,
    ):
        self.config = config
        self.role_mapper = role_mapper or KeycloakRoleMapper()
        self.username_claim = username_claim
        self.include_client_roles = include_client_roles
        self._jwks_cache: dict[str, Any] | None = None
        self._jwks_fetched_at: float = 0.0

    # ── JWKS ─────────────────────────────────────────────────────────

    # TTL кеша JWKS в секундах. Keycloak по умолчанию ротирует ключи раз в сутки,
    # поэтому 15 минут — разумный компромисс: в прод-нагрузке это ≤4 HTTP вызова
    # в час, а окно «старый ключ продолжает валидировать» остаётся узким.
    JWKS_CACHE_TTL_SECONDS: float = 15 * 60

    def _fetch_jwks(self) -> dict[str, Any]:
        """Скачать JWKS Keycloak с TTL-кешем (обновляется раз в JWKS_CACHE_TTL).

        При ротации подписывающего ключа вызывайте `refresh_jwks()` вручную
        — либо дождитесь истечения TTL.
        """
        now = time.monotonic()
        if (
            self._jwks_cache is not None
            and (now - self._jwks_fetched_at) < self.JWKS_CACHE_TTL_SECONDS
        ):
            return self._jwks_cache
        try:
            import httpx
        except ImportError as exc:
            raise ImportError(
                "KeycloakIdentityProvider requires 'httpx'. "
                "Install: uv add httpx"
            ) from exc
        resp = httpx.get(self.config.jwks_uri, timeout=5.0)
        resp.raise_for_status()
        self._jwks_cache = resp.json()
        self._jwks_fetched_at = now
        return self._jwks_cache

    def refresh_jwks(self) -> None:
        """Принудительно сбросить кеш JWKS (после ротации ключей)."""
        self._jwks_cache = None
        self._jwks_fetched_at = 0.0

    # ── Token → claims ───────────────────────────────────────────────

    def decode_token(self, token: str) -> dict[str, Any]:
        """Проверить подпись, срок, issuer, audience и вернуть payload."""
        try:
            from jose import jwt, JWTError, ExpiredSignatureError
        except ImportError as exc:
            raise ImportError(
                "KeycloakIdentityProvider requires 'python-jose[cryptography]'. "
                "Install: uv add 'python-jose[cryptography]'"
            ) from exc

        jwks = self._fetch_jwks()
        audience = self.config.audience or self.config.client_id
        options = {"verify_aud": self.config.verify_aud}
        try:
            return jwt.decode(
                token,
                jwks,
                algorithms=list(self.config.algorithms),
                audience=audience,
                issuer=self.config.issuer,
                options=options,
            )
        except ExpiredSignatureError as exc:
            raise KeycloakTokenError("access token expired") from exc
        except JWTError as exc:
            raise KeycloakTokenError(f"invalid token: {exc}") from exc

    # ── Claims → UserIdentity ────────────────────────────────────────

    def _extract_roles(self, claims: dict[str, Any]) -> list[str]:
        """Собрать realm roles + client roles (если include_client_roles)."""
        realm_roles: list[str] = (
            claims.get("realm_access", {}).get("roles", []) or []
        )
        all_roles = list(realm_roles)
        if self.include_client_roles:
            client_bucket = (
                claims.get("resource_access", {}).get(self.config.client_id, {})
            )
            client_roles: list[str] = client_bucket.get("roles", []) or []
            all_roles.extend(client_roles)
        return self.role_mapper.translate(all_roles)

    def identity_from_claims(self, claims: dict[str, Any]) -> UserIdentity:
        """Только имя+роли, без tenant и MFA. Оставлено для обратной совместимости."""
        username = claims.get(self.username_claim) or claims.get("sub")
        if not username:
            raise KeycloakTokenError(
                f"token missing username claim '{self.username_claim}' and 'sub'"
            )
        return UserIdentity(
            username=str(username),
            roles=self._extract_roles(claims),
        )

    def identity_from_token(self, token: str) -> UserIdentity:
        """Legacy: token → UserIdentity (без проверки MFA/tenant)."""
        return self.identity_from_claims(self.decode_token(token))

    # ── MFA / tenant enforcement ─────────────────────────────────────

    def _check_mfa(self, roles: Iterable[str], claims: dict[str, Any]) -> bool:
        """Проверить, что пользователь прошёл MFA, если этого требует его роль.

        Возвращает True, если MFA пройдена (или не требовалась).
        Поднимает MFARequiredError, если роль в require_mfa_for_roles,
        но в токене нет признака MFA.
        """
        acr = str(claims.get("acr", "") or "")
        amr: list[str] = claims.get("amr") or []
        has_mfa = False
        if acr and acr >= self.config.mfa_acr_threshold:
            has_mfa = True
        if any(m in ("mfa", "otp", "hwk", "sms", "webauthn") for m in amr):
            has_mfa = True

        requires = self.config.require_mfa_for_roles
        if requires and any(r in requires for r in roles) and not has_mfa:
            role_list = sorted(r for r in roles if r in requires)
            raise MFARequiredError(
                f"roles {role_list} require MFA; token has acr={acr!r} amr={amr!r}"
            )
        return has_mfa

    def _extract_tenant(self, claims: dict[str, Any]) -> str | None:
        """Достать tenant id из claim'а, если config.tenant_claim задан."""
        if not self.config.tenant_claim:
            return None
        value = claims.get(self.config.tenant_claim)
        if value is None:
            # Fallback: первая группа из claim'а `groups`, если он есть
            groups = claims.get("groups") or []
            if groups:
                # path вида "/tenants/acme" → "acme"
                first = str(groups[0]).lstrip("/")
                if "/" in first:
                    first = first.split("/", 1)[-1]
                return first or None
            return None
        return str(value)

    # ── Full principal ───────────────────────────────────────────────

    def principal_from_claims(self, claims: dict[str, Any]) -> AuthenticatedPrincipal:
        identity = self.identity_from_claims(claims)
        mfa_ok = self._check_mfa(identity.roles, claims)
        tenant = self._extract_tenant(claims)
        return AuthenticatedPrincipal(
            identity=identity,
            tenant=tenant,
            mfa=mfa_ok,
            issued_at=claims.get("iat"),
            raw_claims=claims,
        )

    def principal_from_token(self, token: str) -> AuthenticatedPrincipal:
        """Full pipeline: token → validated claims → AuthenticatedPrincipal.

        Это основной метод для нового кода. Старый `identity_from_token()`
        оставлен ради совместимости, но не проверяет MFA и tenant.
        """
        return self.principal_from_claims(self.decode_token(token))


class AuditLogger(Protocol):
    """Минимальный контракт аудита решений авторизации.

    В dev — stdout-логгер ниже. В проде — прокидываем в Loki/Elasticsearch/
    Prometheus counter'ы. Намеренно не async — вызов горячий, хочется синхронно
    и без аллокаций.
    """

    def log_decision(
        self,
        principal: AuthenticatedPrincipal,
        file_path: str,
        action: Permission,
        allowed: bool,
    ) -> None:
        ...


class LoggingAuditLogger:
    """Дефолтная реализация: пишет в стандартный logging (уровень INFO).

    Поля вынесены в `extra` — structured-логгер (python-json-logger, loguru)
    их подхватит как отдельные ключи. Совместимо с Loki/ELK из коробки.
    """

    def __init__(self, level: int = logging.INFO):
        self.level = level

    def log_decision(
        self,
        principal: AuthenticatedPrincipal,
        file_path: str,
        action: Permission,
        allowed: bool,
    ) -> None:
        logger.log(
            self.level,
            "vault_acl.decision user=%s tenant=%s path=%s action=%s allowed=%s",
            principal.identity.username,
            principal.tenant,
            file_path,
            action.name if action.name else str(action),
            allowed,
            extra={
                "event": "vault_acl.decision",
                "user": principal.identity.username,
                "roles": principal.identity.roles,
                "tenant": principal.tenant,
                "mfa": principal.mfa,
                "path": file_path,
                "action": action.name if action.name else str(action),
                "allowed": allowed,
            },
        )


class TenantRouter:
    """Multi-tenant роутер: tenant id → свой VaultGatekeeper с собственной policy.

    Каждый tenant в IDaaS-ландшафте соответствует изолированному vault'у
    (отдельный набор файлов и отдельный policy.yaml). Keycloak realm
    может быть общий, а tenant приходит в claim'е токена.

    Без аргумента tenant router вернёт `default_gatekeeper`, если он задан
    — это покрывает однотенантные деплои без переписывания кода.
    """

    def __init__(
        self,
        gatekeepers: dict[str, VaultGatekeeper] | None = None,
        default_gatekeeper: VaultGatekeeper | None = None,
    ):
        self._by_tenant: dict[str, VaultGatekeeper] = dict(gatekeepers or {})
        self._default = default_gatekeeper

    def register(self, tenant: str, gatekeeper: VaultGatekeeper) -> None:
        self._by_tenant[tenant] = gatekeeper

    def resolve(self, tenant: str | None) -> VaultGatekeeper:
        if tenant is not None and tenant in self._by_tenant:
            return self._by_tenant[tenant]
        if self._default is not None:
            return self._default
        raise TenantMismatchError(
            f"no gatekeeper registered for tenant={tenant!r} and no default set"
        )


class KeycloakGatekeeper:
    """IDaaS-fronted gatekeeper: JWT → AuthenticatedPrincipal → tenant vault → decision.

    Собирает в одну точку:
      * валидацию токена (KeycloakIdentityProvider),
      * multi-tenant роутинг (TenantRouter),
      * аудит решений (AuditLogger),
      * fast-fail на MFA для критичных ролей (через identity_provider).

    Оригинальный `VaultGatekeeper` остаётся нетронутым и пригодным для
    локальных/тестовых сценариев без identity provider'а.
    """

    def __init__(
        self,
        identity_provider: KeycloakIdentityProvider,
        gatekeeper: VaultGatekeeper | None = None,
        tenant_router: TenantRouter | None = None,
        audit_logger: AuditLogger | None = None,
    ):
        if gatekeeper is None and tenant_router is None:
            raise ValueError(
                "KeycloakGatekeeper requires either a single `gatekeeper` "
                "or a `tenant_router` for multi-tenant deployments"
            )
        self.idp = identity_provider
        self._router = tenant_router or TenantRouter(default_gatekeeper=gatekeeper)
        self.audit = audit_logger

    # ── internals ────────────────────────────────────────────────────

    def _resolve(self, token: str) -> tuple[AuthenticatedPrincipal, VaultGatekeeper]:
        principal = self.idp.principal_from_token(token)
        gk = self._router.resolve(principal.tenant)
        return principal, gk

    def _check(
        self,
        token: str,
        file_path: str,
        action: Permission,
    ) -> bool:
        principal, gk = self._resolve(token)
        allowed = gk.engine.can(principal.identity, file_path, action)
        if self.audit is not None:
            self.audit.log_decision(principal, file_path, action, allowed)
        return allowed

    # ── public API ───────────────────────────────────────────────────

    def can_read(self, token: str, file_path: str) -> bool:
        return self._check(token, file_path, Permission.READ)

    def can_write(self, token: str, file_path: str) -> bool:
        return self._check(token, file_path, Permission.WRITE)

    def can_delete(self, token: str, file_path: str) -> bool:
        return self._check(token, file_path, Permission.DELETE)

    def can_create(self, token: str, file_path: str) -> bool:
        return self._check(token, file_path, Permission.CREATE)

    def filter_readable(self, token: str, paths: Iterable[str]) -> list[str]:
        principal, gk = self._resolve(token)
        result = gk.filter_readable(principal.identity, paths)
        if self.audit is not None:
            for p in paths:
                self.audit.log_decision(
                    principal, p, Permission.READ, p in result,
                )
        return result

    def get_user_permissions(self, token: str, file_path: str) -> Permission:
        principal, gk = self._resolve(token)
        return gk.get_user_permissions(principal.identity, file_path)

    def principal_for(self, token: str) -> AuthenticatedPrincipal:
        """Декодировать токен и вернуть principal без проверки прав.

        Удобно для хендлеров, которые сами хотят сделать несколько проверок
        и не тратить по JWKS-верификации на каждую.
        """
        return self.idp.principal_from_token(token)
