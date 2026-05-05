# Authorization System — как всё работает вместе

> Единый документ, описывающий систему управления доступом в репо: от момента, когда пользователь нажимает «войти» в UI, до записи «разрешено/запрещено» в аудит-лог. Собран по итогам проектирования интеграции Keycloak ↔ [vault_acl](vault_acl/) с оглядкой на референс-VKR о FreeIPA+LDAP+Keycloak.

Документ отвечает на вопросы:
- Какие компоненты участвуют в принятии решения «можно/нельзя»?
- Кто за что отвечает, а за что осознанно **не** отвечает?
- Как это физически проходит по слоям для одного запроса?
- Как это масштабируется на несколько клиентов/тенантов?
- Что готово прямо сейчас, а что ещё предстоит собрать?

Подробности по отдельным компонентам — в:
- [vault_acl/README.md](vault_acl/README.md) — движок политик
- [vault_acl/ALGO.md](vault_acl/ALGO.md) — алгоритм разрешения коллизий правил
- [keycloak_guide/README.md](keycloak_guide/README.md) — учебник по Keycloak и глоссарий терминов
- [vault_acl/keycloak_adapter.py](vault_acl/keycloak_adapter.py) — код интеграции

---

## 1. Quick map

```mermaid
flowchart TB
    users(["External users<br/>browser · telegram · CLI · MCP"])

    subgraph keycloak["Keycloak realm 'vault'"]
        direction TB
        kc_flows["Authentication Flows<br/>(password + TOTP)"]
        kc_clients["Clients<br/>vault-ui · vault-backend"]
        kc_jwks["JWKS endpoint"]
    end

    ldap[("LDAP / FreeIPA<br/>directory<br/>(optional)")]

    subgraph app["Application (FastAPI · MCP · dagster · voice_bot)"]
        direction TB
        mw["middleware: get_principal"]
        idp["KeycloakIdentityProvider<br/>verify JWT (JWKS cache)<br/>enforce MFA (acr/amr)<br/>extract tenant"]
        principal{{"AuthenticatedPrincipal"}}
        router["TenantRouter<br/>tenant → VaultGatekeeper"]
        resolver["vault_acl.RuleResolver<br/>policy.yaml + grants<br/>+ inline ACL"]
        logic["business logic<br/>rag_tools · vault_parser<br/>raptor_pipeline"]
    end

    audit[("LoggingAuditLogger<br/>stdout · Loki · Prometheus")]

    users -- "1. login" --> keycloak
    ldap -. "2. user federation" .-> keycloak
    keycloak -- "3. JWT (access_token)" --> users
    users -- "4. API call<br/>Authorization: Bearer" --> mw
    mw --> idp
    idp -. "JWKS fetch" .-> kc_jwks
    idp --> principal
    principal --> router
    router --> resolver
    resolver -- "decision (bool)" --> logic
    resolver --> audit
    logic --> audit
```

---

## 2. Четыре слоя системы (зоны ответственности)

Вся авторизация разбита на **4 дисциплинированных слоя**. Каждый слой имеет чёткую входящую границу и не лезет в соседей.

### 2.1 Directory layer — источник истины о людях

**Что делает:** хранит учётные записи, пароли, группы, атрибуты пользователей.
**Кто:** LDAP (обычно 389 Directory Server внутри FreeIPA) или Active Directory. Для dev'а — встроенная БД Keycloak.
**Что НЕ делает:** не знает про приложения, про токены, про правила доступа к файлам.

Этот слой опционален: для MVP достаточно хранить пользователей прямо в Keycloak. Появится корпоративный LDAP — Keycloak подключится к нему через User Federation без изменений в коде.

### 2.2 Federation layer — выдача identity + SSO + MFA

**Что делает:** проверяет пароль/OTP, выдаёт JWT, поддерживает SSO между приложениями, логирует попытки входа, предлагает восстановление пароля, управляет сессиями.
**Кто:** Keycloak realm `vault` (см. [keycloak_guide/conf/realm-export.json](keycloak_guide/conf/realm-export.json)).
**Что НЕ делает:** не знает путей в vault'е, не хранит правила `secrets/** запрещено`, не принимает бизнес-решения.

Ключевые артефакты:
- **Clients**: `vault-backend` (confidential, для serверных API) и `vault-ui` (public + PKCE, для SPA).
- **Роли**: `vault-admin`, `vault-editor`, `vault-viewer`, `vault-hr`, `vault-pm` — имена специально с префиксом `vault-`, чтобы они не конфликтовали с ролями других приложений в общем realm'е.
- **MFA**: включается в Authentication Flow для ролей из `require_mfa_for_roles`.

### 2.3 Policy layer — принятие решения «можно/нельзя»

**Что делает:** получает identity + роли + tenant + путь + действие → возвращает `True/False`. Применяет priority-based разрешение коллизий, учитывает inline ACL во frontmatter и временные гранты.
**Кто:** [vault_acl/engine.py](vault_acl/engine.py) (`RuleResolver`) + [vault_acl/gatekeeper.py](vault_acl/gatekeeper.py) (`VaultGatekeeper`) + [vault_acl/conf/policy.yaml](vault_acl/conf/policy.yaml).
**Что НЕ делает:** не аутентифицирует, не валидирует токены, не знает о существовании Keycloak. Работает с готовым `UserIdentity(username, roles)` — откуда он взялся, ему всё равно.

Ключевые особенности:
- Правила описываются декларативно в YAML (legко ревьюить в git).
- Поддержка glob-паттернов (`secrets/**`, `daily/*.md`, `**/DRAFT-*.md`).
- Три источника правил с разным приоритетом: глобальные (0–100), inline во frontmatter (200), активные гранты (250).
- Алгоритм разрешения коллизий: per-bit (отдельно для READ/WRITE/DELETE/CREATE), priority → specificity → deny-wins.

### 2.4 Telemetry layer — аудит и наблюдаемость

**Что делает:** пишет каждое решение авторизации как structured-событие (user, tenant, path, action, allowed, mfa, iat). Собирает метрики Keycloak и наши собственные counter'ы.
**Кто:** [vault_acl/keycloak_adapter.py](vault_acl/keycloak_adapter.py) (`LoggingAuditLogger`), Prometheus, Loki/Grafana.
**Что НЕ делает:** не принимает решения, не влияет на flow. Это пассивный наблюдатель — упавший Loki **не должен** ломать авторизацию.

---

## 3. Компоненты: что каждый делает

### 3.1 Keycloak realm

Определение — в [keycloak_guide/conf/realm-export.json](keycloak_guide/conf/realm-export.json). Ключевые роли:

| Keycloak role | policy.yaml role | Назначение |
|---------------|------------------|-----------|
| `vault-admin` | `admin` | Полный доступ ко всему vault'у |
| `vault-editor` | `editor` | Чтение и запись, кроме secrets и hr |
| `vault-viewer` | `viewer` | Только чтение |
| `vault-hr` | `hr` | Доступ к `hr/**` |
| `vault-pm` | `project_manager` | Доступ к `projects/**` с правом удаления |

**Перевод имён** — через `KeycloakRoleMapper` в [vault_acl/keycloak_adapter.py](vault_acl/keycloak_adapter.py). Префикс `vault-` в Keycloak специально, чтобы роли не конфликтовали с ролями других сервисов в общем realm'е (grafana, dagster-ui и т.п.).

### 3.2 KeycloakIdentityProvider

Класс в [vault_acl/keycloak_adapter.py](vault_acl/keycloak_adapter.py). Обязанности:

1. **Fetch JWKS** с TTL-кешем (15 мин по умолчанию; выдерживает ротацию подписывающего ключа).
2. **Validate JWT** через `python-jose`: подпись, `iss`, `aud`, `exp`, `nbf`.
3. **Extract roles** из `realm_access.roles` + `resource_access.<client>.roles`.
4. **Translate role names** через `KeycloakRoleMapper`.
5. **Enforce MFA**: если у пользователя есть роль из `require_mfa_for_roles`, проверить `acr >= "2"` или `amr` содержит `"mfa"`/`"otp"`/`"webauthn"` — иначе `MFARequiredError`.
6. **Extract tenant** из кастомного claim'а (по умолчанию `vault_tenant`) или fallback'ом из группы.
7. Вернуть `AuthenticatedPrincipal` — обогащённую identity.

### 3.3 AuthenticatedPrincipal

Dataclass, который путешествует по приложению вместо голого `UserIdentity`:

```python
@dataclass
class AuthenticatedPrincipal:
    identity: UserIdentity      # username + roles, совместимо с RuleResolver
    tenant: str | None          # tenant id, None если однотенантно
    mfa: bool                   # прошёл ли MFA
    issued_at: int | None       # iat из токена (для аудита)
    raw_claims: dict            # полный payload на крайний случай
```

Это **главная структура данных** во всём слое middleware: именно её видят handler'ы, и от неё принимаются дальнейшие решения.

### 3.4 TenantRouter

Диспетчер для multi-tenancy: `tenant → VaultGatekeeper`. Для однотенантного деплоя — один `default_gatekeeper`, без tenant claim'а. Для multi-tenant — словарь `{tenant_id: VaultGatekeeper}`, каждый со своим `policy.yaml`.

Два режима параллельно: можно зарегистрировать специфичные tenant'ы **и** default — default сработает для пользователей, у которых в токене нет `vault_tenant`.

### 3.5 VaultGatekeeper + RuleResolver

`RuleResolver` — сердце policy layer. Реализует алгоритм из [vault_acl/ALGO.md](vault_acl/ALGO.md):

1. Собрать все правила, применимые к (user, file_path): глобальные + inline + гранты.
2. Для каждого бита permission (`READ`, `WRITE`, `DELETE`, `CREATE`) найти правило-победитель:
   - sort key: `(priority, specificity, deny_flag)`.
   - побеждает `max` — при равных `priority` и `specificity` deny перевешивает allow.
3. Если ни одно правило не покрывает бит — применяется `default_deny`.

`VaultGatekeeper` — удобный фасад (`can_read`, `can_write`, `filter_readable`), скрывающий битовую арифметику.

### 3.6 policy.yaml

YAML-файл, описывающий все правила. Структура:

```yaml
default_deny: true              # закрыто, пока явно не открыто
roles:                          # опционально: локальный реестр, если нет Keycloak
  admin: [alice]
rules:
  - pattern: "secrets/**"
    roles: [editor, viewer]
    permissions: [all]
    deny: true
    priority: 60
```

**Где живёт:** рекомендация — в git, рядом с Ansible-ролью развёртывания. Для multi-tenant — отдельный файл на каждый tenant, например `conf/tenants/acme/policy.yaml`.

### 3.7 GrantStore

[vault_acl/grants.py](vault_acl/grants.py) — система временных доступов:

```mermaid
stateDiagram-v2
    [*] --> PENDING: user.create_request()
    PENDING --> APPROVED: owner.approve()
    PENDING --> DENIED: owner.deny()
    APPROVED --> REVOKED: owner.revoke()
    APPROVED --> EXPIRED: TTL elapsed
    DENIED --> [*]
    REVOKED --> [*]
    EXPIRED --> [*]

    note right of APPROVED
        AccessGrant active
        priority = 250
    end note
```

Гранты имеют priority=250 — выше inline (200) и глобальных (0–100), но ниже админского override. Привязка к `RuleResolver` — через параметр `grant_store`.

**Зачем это, если есть Keycloak?** GrantStore решает задачу «раздать временный доступ к конкретному файлу конкретному человеку» — без заведения роли и без похода в Keycloak. Это операционный инструмент для владельцев файлов, а не для админа identity-системы. Альтернатива на Keycloak-стороне — UMA 2.0, но она сильно сложнее и привязывает нас к Keycloak.

### 3.8 LoggingAuditLogger

Протокол `AuditLogger` + дефолтная реализация через `logging.Logger`. Записывает для каждого решения:

```
event:    vault_acl.decision
user:     alice
roles:    [admin]
tenant:   acme
mfa:      true
path:     projects/plan.md
action:   READ
allowed:  true
iat:      1712345678
```

Все поля — в `extra` у logging-записи, так что `python-json-logger` (или loguru) автоматически превратит их в JSON для Loki.

**Замена в проде:** реализуйте протокол, пишите куда угодно (ClickHouse / Kafka / Prometheus counter). Вызов **синхронный** — путь горячий, асинхронщина только мешает.

---

## 4. Жизненный цикл запроса (end-to-end)

Сценарий: *Alice заходит в dag_builder UI и пытается открыть `projects/plan.md`.*

### Шаг 1. Первый визит UI → редирект на Keycloak

Alice открывает `https://app.example.com/dag_builder`. SPA обнаруживает, что токена нет, и редиректит на Keycloak:

```
https://sso.example.com/realms/vault/protocol/openid-connect/auth
  ?client_id=vault-ui
  &response_type=code
  &scope=openid
  &redirect_uri=https://app.example.com/dag_builder/callback
  &code_challenge=<PKCE_S256>
  &state=<random>
```

### Шаг 2. Keycloak принимает пароль + TOTP

Alice вводит логин/пароль. Keycloak видит, что у Alice роль `vault-admin`, а в Authentication Flow настроено «для admin-ролей требовать OTP Form». Показывает поле для TOTP. Alice вводит код из Google Authenticator.

### Шаг 3. Keycloak редиректит обратно с authorization code

```
https://app.example.com/dag_builder/callback?code=abc123&state=<same>
```

### Шаг 4. SPA обменивает code на токены

```http
POST https://sso.example.com/realms/vault/protocol/openid-connect/token
Content-Type: application/x-www-form-urlencoded

grant_type=authorization_code
&code=abc123
&client_id=vault-ui
&redirect_uri=https://app.example.com/dag_builder/callback
&code_verifier=<PKCE_original>
```

В ответе:
```json
{
  "access_token":  "eyJhbGciOi...",  // JWT, ~5 min
  "refresh_token": "eyJhbGciOi...",  // longer-lived
  "id_token":      "eyJhbGciOi...",
  "expires_in":    300
}
```

SPA кладёт `access_token` **в memory** (не в localStorage — защита от XSS), `refresh_token` — в httpOnly-cookie.

### Шаг 5. SPA делает API-вызов

```http
GET /api/vault/read?path=projects/plan.md
Authorization: Bearer eyJhbGciOi...
```

### Шаг 6. Backend middleware извлекает principal

В FastAPI-хендлере:

```python
@app.get("/api/vault/read")
async def read_file(
    path: str,
    principal: AuthenticatedPrincipal = Depends(get_principal),
):
    ...
```

`get_principal` — это dependency, которая:
1. Берёт заголовок `Authorization`, снимает префикс `Bearer `.
2. Зовёт `keycloak_gatekeeper.principal_for(token)`.
3. Внутри `KeycloakIdentityProvider` прогоняет валидацию (JWKS + exp + iss + aud).
4. Проверяет MFA: `acr="2"`, `amr=["pwd","otp"]` → OK.
5. Извлекает `vault_tenant="acme"` из claim'а.
6. Возвращает `AuthenticatedPrincipal(identity=UserIdentity("alice", ["admin"]), tenant="acme", mfa=True, ...)`.

### Шаг 7. TenantRouter выбирает vault

`TenantRouter.resolve("acme")` → `VaultGatekeeper` с policy.yaml для клиента `acme`.

### Шаг 8. RuleResolver принимает решение

`resolver.can(alice_identity, "projects/plan.md", Permission.READ)`:
1. Собирает правила: базовое `**/*` для `admin` (priority=100, allow all) + per-file inline → нет.
2. Для бита READ: единственное правило — allow → `True`.

### Шаг 9. Audit

`LoggingAuditLogger.log_decision(principal, "projects/plan.md", READ, True)` пишет в stdout → json-logger → Loki:

```json
{"event": "vault_acl.decision", "user": "alice", "roles": ["admin"],
 "tenant": "acme", "mfa": true, "path": "projects/plan.md",
 "action": "READ", "allowed": true}
```

### Шаг 10. Бизнес-логика выполняется

Handler открывает файл, парсит через [vault_parser/](vault_parser/), возвращает контент. SPA рисует редактор.

### Шаг 11. Через 5 минут — refresh

Access token истёк. SPA ловит `401`, делает POST на `/token` с `grant_type=refresh_token`, получает новый access_token. Пользователь ничего не заметил.

### Шаг 12. Через 10 часов — SSO max lifetime

Refresh-token тоже истёк (см. `ssoSessionMaxLifespan=36000` в realm-export). SPA редиректит на Keycloak заново. Если SSO session в браузере ещё жива — Keycloak молча даст новый код. Если нет — Alice логинится снова.

---

## 5. Жизненный цикл пользователя

| Событие | Кто делает | Как |
|---------|------------|-----|
| **Onboarding** | HR → админ IAM | `keycloak-admin create-user --realm vault --username <n>` или Admin API (`python-keycloak.KeycloakAdmin.create_user()`). Роли назначаются через группу — `vault-editors` и т.п. |
| **Смена роли** | админ IAM | Переместить в другую группу в Keycloak. **vault_acl не трогаем** — правила те же, роли изменились в токене. |
| **Временный доступ к конкретному файлу** | владелец файла (не админ) | `GrantStore.create_request()` → `approve()`. TTL по умолчанию 60 мин. |
| **Сброс пароля** | пользователь | Self-service через Keycloak Account Console (`/realms/vault/account`). |
| **Offboarding** | HR → админ IAM | Disable user в Keycloak. Все токены перестают валидироваться на следующей проверке `exp`. В течение ≤5 мин (время жизни access_token) пользователь полностью теряет доступ. |
| **Подозрительная активность** | SOC / security | Либо ручной disable, либо Keycloak Brute Force Protection сам залочит. Audit vault_acl + audit Keycloak login events помогают расследовать. |

**Важно:** мы не храним пользователей в двух местах. Единственный источник истины — Keycloak (или LDAP через федерацию). В `policy.yaml` **не должно быть** секции `roles:` с именами пользователей в production — роли приходят из токена.

---

## 6. Macro/micro split: где что живёт

| Решение | Где живёт | Как меняется |
|---------|-----------|-------------|
| Какие пользователи существуют | Keycloak (или LDAP) | Admin API / UI / Ansible |
| Кто какую роль имеет | Keycloak (group membership) | Переместить в другую группу |
| Требуется ли для роли MFA | `KeycloakConfig.require_mfa_for_roles` | Правка конфига, рестарт приложения |
| Какая роль имеет доступ к `secrets/**` | `vault_acl/conf/policy.yaml` | Git commit + merge |
| Может ли конкретный файл быть доступен dave'у на час | `GrantStore` в runtime | API-запрос владельца файла |
| К какому tenant'у относится пользователь | Keycloak user attribute `vault_tenant` | Admin API |

**Правило большого пальца:** если вопрос про *человека* — Keycloak. Если вопрос про *файл/путь* — vault_acl. Если это пересечение (имя роли, которое должно совпадать в обеих сторонах) — решается через `KeycloakRoleMapper` **в одном месте**.

---

## 7. Multi-tenancy: два режима

### 7.1 Общий realm + tenant claim (дефолт)

Один Keycloak realm `vault`, все пользователи и роли — в нём. Tenant определяется кастомным claim'ом `vault_tenant`, который проставляется User Attribute mapper'ом или выводится из группы (`/tenants/acme/editors` → tenant=`acme`).

```python
idp = KeycloakIdentityProvider(config=KeycloakConfig(
    ...,
    tenant_claim="vault_tenant",
))
router = TenantRouter(gatekeepers={
    "acme":   load_gatekeeper("conf/tenants/acme/policy.yaml"),
    "globex": load_gatekeeper("conf/tenants/globex/policy.yaml"),
})
```

**Плюсы:** один SSO, один audit, общие composite-роли, дешевле эксплуатировать.
**Минусы:** все tenant'ы под одним security-доменом; компрометация админа realm'а = компрометация всех.

### 7.2 Realm-per-tenant

Для каждого клиента — отдельный realm в Keycloak. Это разные `KeycloakConfig`, разные `KeycloakIdentityProvider`, разные `VaultGatekeeper`.

**Плюсы:** максимальная изоляция, независимая настройка MFA и flows на каждого клиента, independent audit.
**Минусы:** сложнее эксплуатация, каждый realm — это отдельная конфигурация и обслуживание.

**Рекомендация:** старт с 7.1. Переход на 7.2 — только для крупных клиентов с особыми compliance-требованиями.

---

## 8. MFA: когда и как

**Какие роли требуют MFA** — решается в `KeycloakConfig.require_mfa_for_roles`. По умолчанию — пустое множество (MFA не обязательна).

**Рекомендация:**
```python
require_mfa_for_roles=frozenset({"admin", "hr"})
```

**Как проверяется** (в `_check_mfa` в [vault_acl/keycloak_adapter.py](vault_acl/keycloak_adapter.py)):

1. Если ни одна роль пользователя не в `require_mfa_for_roles` — MFA не проверяется, сразу идёт дальше.
2. Иначе ищем в токене признак MFA:
   - `acr >= mfa_acr_threshold` (дефолт `"2"`) — формальный уровень аутентификации.
   - `amr` содержит любой из `["mfa", "otp", "hwk", "sms", "webauthn"]`.
3. Если ни одного признака нет — `MFARequiredError`, запрос отклоняется **до** vault_acl.

**Что настроить в Keycloak**, чтобы `acr/amr` реально проставлялись:
1. *Authentication → Flows → Browser flow → Copy → add step OTP Form (Required)*.
2. *Authentication → Required actions → Configure OTP → On*.
3. *Authentication → Policies → Password*: задать OTP policy (TOTP, SHA1, 30s).

Без этих шагов Keycloak выдаёт `acr="1"`, и adapter корректно его блокирует для админских ролей — это фичa, а не баг.

---

## 9. Аудит: что пишется

На каждое решение `can_read/can_write/can_delete/can_create` через `KeycloakGatekeeper` уходит запись:

```json
{
  "event":   "vault_acl.decision",
  "user":    "alice",
  "roles":   ["admin"],
  "tenant":  "acme",
  "mfa":     true,
  "path":    "projects/plan.md",
  "action":  "READ",
  "allowed": true,
  "iat":     1712345678
}
```

**Что НЕ пишется:**
- Сам токен (его никогда в логи, даже обрезанный).
- Содержимое файла.
- Причина решения (какое именно правило победило). Это доступно через `RuleResolver.effective_rules()` в debug-режиме, но по умолчанию не логируется.

**Куда уходит:**
- Dev — stdout через `logging.INFO`.
- Prod — рекомендация: `python-json-logger` → файл → Promtail → Loki → Grafana. Либо прямо в Kafka, если есть event-bus.

**События Keycloak** (логины, сессии, admin-действия) пишутся самим Keycloak в отдельный audit log. Для prod включите *Events → Save events* и *Save admin events* в настройках realm'а.

**Корреляция** двух логов идёт по `sub` (user ID) и `iat` (время выдачи токена): если vault_acl залогировал `allowed=false`, можно поднять Keycloak-событие о выдаче этого же токена.

---

## 10. Точки интеграции с остальными модулями репо

### 10.1 [rag_tools/](rag_tools/) — MCP-сервер и LangGraph tools

**Сейчас:** инструменты принимают `username: str` или вообще без identity.
**После интеграции:** каждый tool получает `principal: AuthenticatedPrincipal` через middleware FastMCP / LangGraph. Вместо ручного `username` — `principal.identity`. Это даёт tool'ам доступ к tenant и MFA-флагу.

Поток:
```mermaid
flowchart LR
    client["MCP client"] -- "Authorization: Bearer jwt" --> mw["FastMCP middleware<br/>get_principal"]
    mw --> tool["tool(principal, input)"]
    tool --> resolver["resolver.can<br/>(principal.identity,<br/>path, READ)"]
    resolver --> audit["audit.log_decision"]
    resolver --> logic["бизнес-логика"]
```

**Файлы, которые придётся тронуть:** [rag_tools/mcp_server.py](rag_tools/mcp_server.py), [rag_tools/bootstrap.py](rag_tools/bootstrap.py) (добавить dependency), [rag_tools/tools.py](rag_tools/tools.py) (сигнатуры).

### 10.2 [dagster_dsl/](dagster_dsl/) — оркестрация пайплайнов

**Два режима запуска:**
- **User-triggered** (из UI или CLI): запрос приходит с JWT пользователя → token кладётся в metadata запуска Dagster → аудит показывает, кто запустил пайплайн.
- **Scheduled / sensor-triggered**: нет пользователя. Dagster daemon логинится через Client Credentials flow от service account `vault-dagster-daemon`, получает токен с ролью `vault-automation`. Права у этой роли описываются в `policy.yaml` как и у обычных пользователей.

**Файлы:** [dagster_dsl/callbacks.py](dagster_dsl/callbacks.py) (добавить audit hook), [dagster_dsl/cli.py](dagster_dsl/cli.py) (поддержка `--as-user` для подстановки токена).

### 10.3 [voice_bot/](voice_bot/) — Telegram-бот

**Проблема:** Telegram-user не равен Keycloak-user.
**Решение:**
1. В Keycloak у каждого пользователя — custom attribute `telegram_id: 12345`.
2. Бот при первом сообщении ищет Keycloak-user по telegram_id (Admin API `GET /users?q=telegram_id:12345`).
3. Кеширует mapping в Redis на 5 минут.
4. Делает impersonation через Token Exchange (requires `impersonation` scope у service account'а бота) — получает user-level access token.
5. Дальше — обычный flow через `KeycloakGatekeeper`.

**Альтернатива:** бот работает от имени service account `voice-bot-runner` с ограниченными правами, а telegram_id просто пробрасывается в audit-поле для корреляции. Это проще, но теряется принцип «каждый действует от себя».

### 10.4 [ui/apps/dag_builder/](ui/apps/dag_builder/) — React SPA

**Подключить `keycloak-js`:**
```bash
cd ui/apps/dag_builder && pnpm add keycloak-js
```
```ts
import Keycloak from "keycloak-js";
const kc = new Keycloak({
  url: "https://sso.example.com",
  realm: "vault",
  clientId: "vault-ui",
});
await kc.init({ onLoad: "login-required", pkceMethod: "S256" });
// kc.token — в каждый fetch:
fetch("/api/...", { headers: { Authorization: `Bearer ${kc.token}` } });
```

**UI-решения:**
- Prefilter списков через `filter_readable` — пользователь не видит то, к чему нет доступа (один из главных UX-требований из VKR).
- Grey-out кнопок по результату `get_user_permissions()`.
- Баннер «Access denied» на уровне route'а, если пользователь не имеет роли.

### 10.5 [vault_parser/](vault_parser/) и [document_parser/](document_parser/)

Парсеры **не знают** про авторизацию — они читают то, что им дали. Проверка идёт уровнем выше (в tool / handler), через `gatekeeper.can_read` перед вызовом парсера. Это правильный слой: парсеру не должно быть важно, кто его зовёт.

---

## 11. Режимы деплоя

### 11.1 Local dev (обучение, примеры)

- [keycloak_guide/docker-compose.yml](keycloak_guide/docker-compose.yml) — Keycloak + Postgres.
- Пользователи из [realm-export.json](keycloak_guide/conf/realm-export.json) (alice, bob, dave).
- Примеры в [keycloak_guide/examples/](keycloak_guide/examples/).
- Без LDAP, без HTTPS, без MFA по умолчанию.

### 11.2 Single-tenant production

- Keycloak + Postgres за nginx/traefik с TLS.
- Единственный `VaultGatekeeper`, один `policy.yaml` в git.
- `TenantRouter(default_gatekeeper=...)` — tenant-логика формально есть, фактически не используется.
- MFA обязательна для `admin` и `hr`.
- Audit в Loki.

### 11.3 Multi-tenant SaaS

- Общий realm + `vault_tenant` claim.
- Директория `conf/tenants/<tenant>/policy.yaml` на каждого клиента.
- `TenantRouter` с динамической регистрацией при старте (читает все файлы).
- Audit отдельно за каждого tenant'а (теги в Loki).

### 11.4 Corporate с LDAP/FreeIPA

- Добавлен шаг: Keycloak → User Federation → LDAP → 389 DS или FreeIPA.
- Group→Role mapper: LDAP-группа `vault-admins` → realm-role `vault-admin`.
- Пользователи **не создаются** в Keycloak, они приходят из корпоративного каталога.
- Синхронизация — через federation (периодический sync или read-through).
- **Код не меняется.** Это единственный шаг, который целиком в плоскости Keycloak-настроек.

---

## 12. Что вне скоупа (явные non-goals)

Эти вопросы система **не решает** — чтобы не было завышенных ожиданий:

| Чего НЕ делает | Почему | Где делать |
|----------------|--------|-----------|
| Шифрование файлов vault'а at-rest | Это задача storage-слоя, не ACL | Дисковое шифрование, LUKS, SSE |
| Защита от инсайдера с прямым доступом к диску | vault_acl работает только через свои API | Физическая изоляция, separation of duties |
| Rate limiting и DDoS | Это задача edge-слоя | nginx, Cloudflare, Keycloak Brute Force |
| Одобрение изменений policy.yaml | Это задача git-процесса | PR + code review + CODEOWNERS |
| Compliance-отчёты (SOC 2, ISO 27001) | Это задача audit + governance | Loki-запросы, отдельные скрипты |
| AI-детекция аномалий | Пока не реализовано | Roadmap, см. раздел 13 |
| Management пользователей конечником | Это UI Keycloak Account Console | Встроенный в Keycloak |

---

## 13. Текущее состояние и дорожная карта

### 13.1 Готово прямо сейчас

| Компонент | Статус | Где лежит |
|-----------|:------:|-----------|
| Policy engine (RuleResolver + VaultGatekeeper + policy.yaml) | ✅ mature | [vault_acl/](vault_acl/) |
| Inline ACL (frontmatter) | ✅ | [vault_acl/frontmatter.py](vault_acl/frontmatter.py) |
| Grants (temporary access) | ✅ | [vault_acl/grants.py](vault_acl/grants.py) |
| KeycloakIdentityProvider + JWKS + MFA | ✅ написано, ⏸ не протестировано | [vault_acl/keycloak_adapter.py](vault_acl/keycloak_adapter.py) |
| TenantRouter + AuthenticatedPrincipal | ✅ | там же |
| LoggingAuditLogger | ✅ | там же |
| Dev-Keycloak (docker-compose + realm) | ✅ | [keycloak_guide/](keycloak_guide/) |
| Учебник + примеры | ✅ | [keycloak_guide/README.md](keycloak_guide/README.md) |

### 13.2 Что осталось для включения

| # | Задача | Объём | Приоритет |
|---|--------|-------|-----------|
| 1 | Добавить `python-jose[cryptography]` и `httpx` в [pyproject.toml](pyproject.toml) | 2 строки | must |
| 2 | Unit-тесты для `KeycloakIdentityProvider` (fake JWKS + fake claims) | ~150 строк | must |
| 3 | FastAPI dependency `get_principal()` + общая middleware | ~50 строк | must |
| 4 | Миграция [rag_tools/mcp_server.py](rag_tools/mcp_server.py) на `AuthenticatedPrincipal` | средне | must |
| 5 | Миграция [rag_tools/tools.py](rag_tools/tools.py) (сигнатуры) | средне | must |
| 6 | Переписать [policy.yaml](vault_acl/conf/policy.yaml) под реальные роли, убрать alice/bob | малый | must |
| 7 | End-to-end тест через живой Keycloak в docker-compose | ~200 строк | should |
| 8 | `keycloak-js` в [ui/apps/dag_builder/](ui/apps/dag_builder/) + PKCE flow | средне | should |
| 9 | Service account для dagster daemon + Client Credentials flow | малый | should |
| 10 | Интеграция с voice_bot (impersonation через Token Exchange) | большой | nice-to-have |
| 11 | Ansible-роль для prod-развёртывания Keycloak + LDAP | большой | prod-only |
| 12 | Prometheus metrics из keycloak_adapter (counter decisions, histogram latency) | малый | nice-to-have |

### 13.3 Долгая roadmap (из VKR)

- **Anomaly detection**: ML-модель поверх audit-лога, ищущая нетипичные паттерны доступа.
- **Self-service portal**: пользователи сами запрашивают роли, approval идёт в Keycloak workflow.
- **UMA 2.0**: если появится сценарий «владелец файла сам раздаёт доступ из UI» — рассмотреть миграцию на Keycloak Authorization Services.

---

## 14. Архитектурные инварианты (что нельзя ломать)

1. **vault_acl не знает про Keycloak.** Policy layer работает с `UserIdentity` — любой IdP заменяем.
2. **Keycloak не знает про пути файлов.** Realm хранит только identity и роли.
3. **Audit пассивен.** Упавший Loki не должен ломать авторизацию.
4. **Решения on-hot-path синхронны.** Никакой asyncio внутри `can_read` — только для I/O на внешние сервисы.
5. **Правила — в git.** policy.yaml редактируется через PR, не через API.
6. **Токены — короткоживущие.** access_token ≤5 мин, никогда не кешируем `AuthenticatedPrincipal` дольше `exp`.
7. **Default deny.** При отсутствии правила — отказ. `default_deny: false` допустим только в dev.
8. **Один источник истины о пользователе.** Либо Keycloak, либо LDAP через федерацию. Никогда не дублируем список пользователей в `policy.yaml` в production.

---

## 15. Быстрые ссылки

- Учебник по Keycloak и глоссарий терминов: [keycloak_guide/README.md](keycloak_guide/README.md)
- Адаптер интеграции: [vault_acl/keycloak_adapter.py](vault_acl/keycloak_adapter.py)
- Алгоритм разрешения правил: [vault_acl/ALGO.md](vault_acl/ALGO.md)
- Dev-запуск Keycloak: [keycloak_guide/docker-compose.yml](keycloak_guide/docker-compose.yml)
- Пример политики: [vault_acl/conf/policy.yaml](vault_acl/conf/policy.yaml)
- Пример realm: [keycloak_guide/conf/realm-export.json](keycloak_guide/conf/realm-export.json)
- Примеры кода: [keycloak_guide/examples/](keycloak_guide/examples/)
- Общий обзор репо: [OVERVIEW.md](OVERVIEW.md)
