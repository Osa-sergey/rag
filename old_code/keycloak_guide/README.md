# Keycloak Guide — учебник по возможностям и настройке

> Отдельный модуль-учебник. Цель: дать практическое понимание Keycloak как identity provider'а для проектов этого репо, и показать, как связать его с [vault_acl](../vault_acl/) поверх OIDC в рамках общего IDaaS-ландшафта.

Keycloak — это open-source сервер управления идентификацией и доступом (IAM). Он берёт на себя аутентификацию, SSO, социальные логины, 2FA, федерацию и выдачу токенов (OIDC / OAuth 2.0 / SAML 2.0), а приложение решает только, **что делать** с предъявленным пользователем.

В нашем случае: Keycloak выдаёт JWT → [vault_acl/keycloak_adapter.py](../vault_acl/keycloak_adapter.py) валидирует его, извлекает tenant и уровень MFA, проверяет обязательность MFA для критичных ролей → `RuleResolver` применяет правила из `policy.yaml` → решение уходит в аудит.

---

## Глоссарий: аббревиатуры и термины

Если встретите незнакомое слово в учебнике — ищите его здесь. Термины упорядочены **не по алфавиту**, а по смысловым группам, чтобы можно было быстро собрать картину мира.

### Базовые понятия безопасности

| Термин | Расшифровка | Что это простыми словами |
|--------|-------------|--------------------------|
| **IAM** | Identity and Access Management | «Управление идентификацией и доступом». Зонтичный термин: *кто есть кто* + *кому что можно*. |
| **IDaaS** | Identity as a Service | IAM, упакованный как готовый сервис (локально или в облаке). Keycloak можно развернуть как IDaaS. |
| **AuthN** | Authentication | Аутентификация — «докажи, что ты это ты» (логин/пароль, токен, отпечаток). |
| **AuthZ** | Authorization | Авторизация — «тебе можно то, что ты хочешь сделать?». AuthN отвечает «кто», AuthZ — «что можно». |
| **RBAC** | Role-Based Access Control | Доступ выдаётся по ролям. Пользователь → роли → права. Это модель vault_acl. |
| **ABAC** | Attribute-Based Access Control | Доступ по атрибутам (отдел, город, время суток). Гибче RBAC, но сложнее. |
| **ACL** | Access Control List | Список «кто имеет какие права» на конкретный объект. vault_acl реализует path-based ACL. |
| **MFA** | Multi-Factor Authentication | Многофакторная аутентификация — несколько разных «факторов»: знаю (пароль) + имею (телефон) + есть (отпечаток). |
| **2FA** | Two-Factor Authentication | Частный случай MFA с ровно двумя факторами. |
| **SSO** | Single Sign-On | Один вход → доступ во все связанные приложения без повторного логина. |
| **OTP** | One-Time Password | Одноразовый пароль (обычно 6 цифр, генерится Google Authenticator, Authy, FreeOTP). |
| **TOTP** | Time-based OTP | OTP, привязанный ко времени (меняется каждые 30 сек). Самый ходовой второй фактор. |
| **HOTP** | HMAC-based OTP | OTP на основе счётчика, не времени. Реже используется. |
| **WebAuthn / FIDO2** | — | Стандарт аутентификации через hardware-ключи (YubiKey) и биометрию браузера. |
| **PII** | Personally Identifiable Information | Персональные данные (имя, email, паспорт). В токены класть нельзя без нужды. |

### Протоколы и стандарты

| Термин | Расшифровка | Что это простыми словами |
|--------|-------------|--------------------------|
| **OAuth 2.0** | — | Протокол **делегирования доступа**. Про AuthZ, не про AuthN. Определяет, как клиент получает access token. RFC 6749. |
| **OIDC** | OpenID Connect | Надстройка над OAuth 2.0, добавляющая **аутентификацию**: клиент узнаёт, *кто* пользователь. Именно OIDC мы используем с Keycloak. |
| **SAML 2.0** | Security Assertion Markup Language | Старый XML-based SSO-протокол. Всё ещё живёт в корпоративном мире (AD FS, многие enterprise-SaaS). |
| **JWT** | JSON Web Token | Формат токена: три base64-части через точку (header.payload.signature). Самодостаточный (не нужен лукап в БД). RFC 7519. |
| **JWS** | JSON Web Signature | Формат подписи JWT. RS256, ES256 и т. п. |
| **JWE** | JSON Web Encryption | Зашифрованный JWT (не просто подписанный, а скрытый от чтения). В Keycloak встречается реже. |
| **JWK** | JSON Web Key | Один ключ (публичный или приватный) в JSON-виде. |
| **JWKS** | JSON Web Key Set | Набор публичных ключей, по которым приложение проверяет подпись JWT. Keycloak выставляет JWKS на `/protocol/openid-connect/certs`. |
| **PKCE** | Proof Key for Code Exchange | Защита от перехвата authorization code в публичных клиентах (SPA, mobile). RFC 7636. Всегда включайте для SPA. |
| **LDAP** | Lightweight Directory Access Protocol | Протокол для иерархических каталогов (пользователи, группы). 389 DS, OpenLDAP, AD — все LDAP-серверы. |
| **Kerberos** | — | Протокол аутентификации через тикеты (Key Distribution Center). Базовая технология Active Directory и FreeIPA. |
| **LDAPS** | LDAP over TLS | Шифрованный вариант LDAP (порт 636). |
| **UMA 2.0** | User-Managed Access | Расширение OAuth 2.0, где **владелец ресурса** сам раздаёт доступ к своим данным. Keycloak умеет (см. раздел 13). |

### JWT claims (что лежит внутри токена)

| Claim | Расшифровка | Значение |
|-------|-------------|----------|
| `iss` | Issuer | Кто выдал токен (URL realm Keycloak). |
| `sub` | Subject | Уникальный ID пользователя (UUID в Keycloak). |
| `aud` | Audience | Для кого токен предназначен (обычно client_id). |
| `exp` | Expiration Time | Время протухания (Unix timestamp). |
| `iat` | Issued At | Время выдачи. |
| `nbf` | Not Before | Токен не валиден до этого момента. |
| `jti` | JWT ID | Уникальный ID токена (для revoke list). |
| `azp` | Authorized Party | Клиент, которому выдали токен. |
| `acr` | Authentication Context Class Reference | **Уровень** аутентификации. `"1"` — просто пароль, `"2"` — MFA. Используется нами для проверки MFA. |
| `amr` | Authentication Methods References | Массив **методов**, которыми логинился пользователь: `["pwd"]`, `["pwd","otp"]`, `["webauthn"]`. |
| `scope` | — | Какие scope'ы клиент запросил (`openid profile email`). |
| `typ` | Type | Обычно `"Bearer"`. |
| `realm_access.roles` | — | Realm-уровневые роли пользователя. **Keycloak-specific**, не из стандарта OIDC. |
| `resource_access.<client>.roles` | — | Client-уровневые роли для конкретного client_id. **Keycloak-specific**. |

### Keycloak-специфичные понятия

| Термин | Что это |
|--------|---------|
| **Realm** | Изолированная «вселенная» в Keycloak: свои пользователи, роли, клиенты. Аналог tenant. |
| **Client** | Приложение, которое доверяет Keycloak (backend, SPA, CLI). Имеет `client_id` и опциональный `client_secret`. |
| **Client scope** | Переиспользуемый набор mapper'ов и ролей. Подключается к клиенту, чтобы не дублировать конфигурацию. |
| **Protocol mapper** | Правило «как положить данные пользователя в JWT». Например, «User Realm Role mapper» кладёт роли в `realm_access.roles`. |
| **Service account** | «Техническая» учётка, которая принадлежит клиенту и логинится через Client Credentials flow. Для machine-to-machine. |
| **Federation** | Механизм, которым Keycloak подключает внешние источники пользователей (LDAP, AD, социальные сети). |
| **Identity broker** | Когда Keycloak сам является OIDC/SAML клиентом к другому IdP (например, Google). |
| **Authentication flow** | Последовательность шагов входа: username form → password → OTP → cookie. Настраиваемая DAG. |

### Инфраструктурные термины

| Термин | Расшифровка | Значение |
|--------|-------------|----------|
| **IdP** | Identity Provider | Сторона, которая знает, кто пользователь, и подтверждает это токеном. Keycloak — IdP. |
| **SP** | Service Provider | Сторона, которая принимает токен и даёт доступ к ресурсу. Наш backend — SP. |
| **RP** | Relying Party | Синоним SP в терминологии OIDC. |
| **PaaS** | Platform as a Service | «Платформа как сервис» — наш репо живёт внутри именно такой модели доставки. |
| **SaaS** | Software as a Service | Готовый продукт в облаке (Okta, Auth0). |
| **IaC** | Infrastructure as Code | Описание инфраструктуры декларативно (Ansible, Terraform). В VKR — Ansible. |
| **CA** | Certificate Authority | Выдаёт TLS-сертификаты. FreeIPA содержит встроенный CA. |
| **FreeIPA** | — | Open-source доменная инфраструктура: LDAP (389 DS) + Kerberos + DNS + CA в одном. Аналог Active Directory для Linux. |
| **389 DS** | 389 Directory Server | Конкретная реализация LDAP внутри FreeIPA. |
| **AD** | Active Directory | Microsoft-овский directory: LDAP + Kerberos + GPO. Доминирует в Windows-инфраструктурах. |
| **AD FS** | Active Directory Federation Services | Федеративный компонент AD, выдающий SAML-токены. |
| **SLA** | Service Level Agreement | Договорённость об уровне доступности сервиса (например, 99.9% uptime). |

### Термины из vault_acl

| Термин | Значение |
|--------|----------|
| **Policy** | YAML-файл с правилами доступа ([vault_acl/conf/policy.yaml](../vault_acl/conf/policy.yaml)). |
| **Rule** | Одно правило внутри policy: pattern + permissions + priority + deny. |
| **Glob pattern** | Шаблон пути с `*`, `**`, `?`. Например, `projects/**/*.md`. |
| **Priority** | Число, которое разруливает конфликты правил. Выше = сильнее. |
| **Deny-wins** | При равных приоритетах запрет побеждает разрешение. |
| **Grant** | Временный/постоянный выданный доступ к конкретному файлу ([vault_acl/grants.py](../vault_acl/grants.py)). |
| **Inline ACL** | Правила, записанные прямо во frontmatter markdown-файла. |
| **Gatekeeper** | Фасад над `RuleResolver` с удобными методами (`can_read`, `can_write`). |
| **Tenant** | Изолированный vault, принадлежащий одному клиенту платформы. Роутинг по tenant — через `TenantRouter`. |
| **Principal** | Проверенная идентичность + контекст (tenant, mfa, iat). В коде — `AuthenticatedPrincipal`. |

---

## Ландшафт IDaaS в нашем репо

Keycloak сам по себе — это не «готовый IDaaS». Полноценная Identity-as-a-Service складывается из четырёх слоёв:

```
┌──────────────────────────────────────────────────────────────────────┐
│ 1. Directory layer      │  LDAP (389 DS) / FreeIPA / AD — источник    │
│                         │  истины о пользователях, паролях, группах   │
├──────────────────────────────────────────────────────────────────────┤
│ 2. Federation layer     │  Keycloak realm — читает LDAP, выдаёт JWT,  │
│                         │  делает SSO, MFA, социальные логины, audit  │
│                         │  login events                               │
├──────────────────────────────────────────────────────────────────────┤
│ 3. Policy layer         │  vault_acl + policy.yaml — тонкие правила   │
│                         │  путей (glob, priority, deny-wins, grants)  │
├──────────────────────────────────────────────────────────────────────┤
│ 4. Telemetry layer      │  Prometheus + Grafana + Loki — метрики      │
│                         │  Keycloak, audit vault_acl, anomaly alerts  │
└──────────────────────────────────────────────────────────────────────┘
```

**Macro vs micro.** Keycloak отвечает за *макроуровень*: «кто этот человек, прошёл ли он MFA, к какому tenant'у принадлежит, какие у него глобальные роли». vault_acl отвечает за *микроуровень*: «может ли пользователь с ролью X читать путь `secrets/project-alpha/**`». Эта граница позволяет менять identity provider без переписывания правил и наоборот.

**Почему не хранить правила путей в Keycloak (UMA).** Теоретически Keycloak Authorization Services позволяет положить туда и правила. Минусы: glob-паттерны в Keycloak писать неудобно, каждое решение — round-trip, а миграция на другой IAM становится крайне болезненной. Мы держим правила в policy.yaml (git-управляемо, легко ревьюить), а Keycloak — только identity.

---

## 0. Оглавление

1. [Зачем Keycloak и когда он не нужен](#1-зачем-keycloak-и-когда-он-не-нужен)
2. [Ключевые концепты](#2-ключевые-концепты)
3. [Локальный запуск через Docker Compose](#3-локальный-запуск-через-docker-compose)
4. [Настройка первого realm вручную](#4-настройка-первого-realm-вручную)
5. [Импорт готового realm (realm-export.json)](#5-импорт-готового-realm-realm-exportjson)
6. [Типы клиентов и OAuth 2.0 flows](#6-типы-клиентов-и-oauth-20-flows)
7. [Роли, группы, composite roles](#7-роли-группы-composite-roles)
8. [Структура JWT и protocol mappers](#8-структура-jwt-и-protocol-mappers)
9. [Валидация токена на стороне приложения](#9-валидация-токена-на-стороне-приложения)
10. [Интеграция с vault_acl](#10-интеграция-с-vault_acl)
11. [Admin API: автоматизация provisioning'а](#11-admin-api-автоматизация-provisioningа)
12. [Identity brokering и федерация](#12-identity-brokering-и-федерация)
13. [UMA 2.0 — ресурсная авторизация (продвинуто)](#13-uma-20--ресурсная-авторизация-продвинуто)
14. [Production checklist](#14-production-checklist)
15. [Частые ошибки и отладка](#15-частые-ошибки-и-отладка)

---

## 1. Зачем Keycloak и когда он не нужен

**Стоит брать, если:**
- нужно **SSO** между несколькими сервисами (dag_builder UI, rag-mcp, voice_bot, Grafana);
- нужны **социальные логины** / LDAP / Active Directory без написания кода;
- нужны **2FA**, брутфорс-защита, audit log, recovery flow — всё из коробки;
- команда хочет **единый источник ролей**, управляемый вне кода.

**Не стоит тащить, если:**
- у проекта один сервис, один пользователь, и единственная «аутентификация» — токен в `.env`;
- нет людей, готовых поддерживать инфру (Keycloak требует Postgres, SMTP, TLS, бэкапов realm);
- нужен только API-to-API — тут достаточно подписанных service tokens.

В нашем репо Keycloak оправдан, когда появится UI ([ui/apps/dag_builder/](../ui/apps/dag_builder/)) с живыми пользователями и нужна проверка прав на путях vault.

---

## 2. Ключевые концепты

| Термин | Что это | Аналогия |
|--------|---------|----------|
| **Realm** | изолированная вселенная: свои пользователи, роли, клиенты, настройки | база данных / tenant |
| **Client** | приложение, которое доверяет Keycloak (UI, backend, CLI) | OAuth 2.0 client |
| **User** | конкретный человек | — |
| **Role** | метка, которую можно назначить пользователю | RBAC role |
| **Group** | набор пользователей с общим набором ролей/атрибутов | LDAP group |
| **Client scope** | переиспользуемый набор protocol mappers / ролей | «профиль» claims |
| **Protocol mapper** | правило, как положить атрибут в JWT | SQL view → JSON |
| **Identity provider** | внешний источник (Google, GitHub, LDAP) | federation link |
| **Session** | живая сессия SSO в браузере | cookie |
| **Access token** | короткоживущий JWT для API (обычно 5 мин) | Bearer |
| **Refresh token** | длинный токен для обновления access token | — |
| **ID token** | JWT с профилем пользователя (OIDC) | OpenID claim set |

Realm **не** расшифровывает `aud` других realm'ов и не знает об их пользователях. Это строгая граница изоляции.

---

## 3. Локальный запуск через Docker Compose

См. [docker-compose.yml](docker-compose.yml). Запускает Keycloak 24+ в dev-режиме с Postgres.

```bash
cd keycloak_guide
docker compose up -d
# UI администратора:  http://localhost:8080
# admin / admin
```

Dev-режим:
- HTTPS отключён (`KC_HTTP_ENABLED=true`), **только для localhost**;
- использует кеш «ispn local» — без кластеризации;
- быстрый старт за счёт `start-dev`.

Для продакшена команда меняется на `start` + реальный Postgres, TLS-сертификат (`KC_HTTPS_CERTIFICATE_FILE`), `KC_HOSTNAME` с публичным именем и отключение admin creation через env.

---

## 4. Настройка первого realm вручную

Цель: realm `vault`, клиент `vault-backend`, роли `vault-admin` / `vault-editor` / `vault-viewer`, тестовый пользователь `alice`.

1. **Создать realm.** Левое меню → выпадающий список вверху → *Create Realm* → name: `vault`.
2. **Создать клиент.** *Clients → Create client*:
   - Client type: **OpenID Connect**
   - Client ID: `vault-backend`
   - Capability config:
     - Client authentication: **On** (confidential)
     - Authorization: Off (UMA не нужен на старте)
     - Standard flow: **On** (Authorization Code)
     - Direct access grants: **On** (включать только в dev, это `password` grant)
     - Service accounts: **On** (для client_credentials)
   - Valid redirect URIs: `http://localhost:5173/*` (пример для UI)
   - Web origins: `+` (наследовать от redirect)
3. **Создать realm-роли.** *Realm roles → Create role*: `vault-admin`, `vault-editor`, `vault-viewer`.
4. **Создать пользователя.** *Users → Add user*: username `alice`, Email verified: On. В табе *Credentials* задать пароль (temporary: Off). В табе *Role mapping* — Assign role → `vault-admin`.
5. **Проверить токен.** *Clients → vault-backend → Credentials* — скопировать секрет. Затем:

```bash
curl -X POST \
  "http://localhost:8080/realms/vault/protocol/openid-connect/token" \
  -d "grant_type=password" \
  -d "client_id=vault-backend" \
  -d "client_secret=<секрет>" \
  -d "username=alice" \
  -d "password=<пароль>"
```

Ответ содержит `access_token` — это JWT. Декодировать можно на [jwt.io](https://jwt.io) (не отправляйте туда прод-токены).

---

## 5. Импорт готового realm (realm-export.json)

Вместо ручной настройки — положите [conf/realm-export.json](conf/realm-export.json) и стартуйте Keycloak с флагом импорта:

```yaml
# docker-compose.yml (фрагмент)
command: ["start-dev", "--import-realm"]
volumes:
  - ./conf/realm-export.json:/opt/keycloak/data/import/realm-export.json:ro
```

Это идемпотентно: при повторном запуске realm создастся только если его ещё нет (поведение `KC_IMPORT_STRATEGY`, по умолчанию `IGNORE_EXISTING`).

Для CI/CD лучше другой путь: Admin API (раздел 11) или оператор `kcadm.sh` — они позволяют обновлять существующий realm без потери данных.

---

## 6. Типы клиентов и OAuth 2.0 flows

| Flow | Когда брать | Client type |
|------|-------------|-------------|
| **Authorization Code + PKCE** | SPA / мобайл / любой публичный клиент | public |
| **Authorization Code** | серверный веб с secret'ом | confidential |
| **Client Credentials** | service-to-service, нет пользователя | confidential |
| **Device Code** | CLI / устройства без браузера | public |
| **Resource Owner Password** (`password`) | **только миграция legacy**, отключите в проде | confidential |
| **Refresh Token** | продление сессии | любой |

Рекомендации для нашего репо:
- **dag_builder UI** (React) → public client + Authorization Code + PKCE;
- **rag-mcp сервер**, **dagster daemon** → confidential client + Client Credentials (service account);
- **voice_bot** (Telegram): bot работает от имени service account, а действия привязываются к telegram-user через custom mapper в атрибутах.

PKCE (RFC 7636) защищает публичных клиентов от перехвата authorization code — SPA никогда не должна работать без PKCE.

---

## 7. Роли, группы, composite roles

**Realm roles** — глобальные для realm.
**Client roles** — принадлежат конкретному клиенту; в токене живут в `resource_access.<client_id>.roles`.

**Composite role** — роль, которая включает другие роли. Полезно для «пакетов прав»:

```
vault-power-user  (composite)
├── vault-editor
└── vault-topic-trainer
```

Пользователю достаточно дать одну composite — остальные наследуются автоматически.

**Группы** удобнее ролей, когда нужно массово назначать *наборы* ролей + атрибутов:

```
/engineering
  ├── /engineering/backend   → [vault-editor]
  └── /engineering/data      → [vault-editor, vault-topic-trainer]
```

Группы передаются в токен через mapper «Group Membership» (claim `groups`). В [vault_acl/keycloak_adapter.py](../vault_acl/keycloak_adapter.py) сейчас читаются только роли — если нужны группы, добавьте мапинг в `_extract_roles`.

---

## 8. Структура JWT и protocol mappers

Пример декодированного access token Keycloak (упрощён):

```json
{
  "exp": 1712345678,
  "iat": 1712345378,
  "iss": "http://localhost:8080/realms/vault",
  "aud": "vault-backend",
  "sub": "a1b2c3d4-...",
  "typ": "Bearer",
  "azp": "vault-backend",
  "preferred_username": "alice",
  "email": "alice@example.org",
  "email_verified": true,
  "realm_access": {
    "roles": ["vault-admin", "offline_access"]
  },
  "resource_access": {
    "vault-backend": {
      "roles": ["project-manager"]
    }
  }
}
```

**Protocol mappers** — правила, которые формируют эти поля. Живут в *Clients → vault-backend → Client scopes → vault-backend-dedicated → Mappers*.

Полезные mappers:
- **User Property** → `preferred_username`, `email`, `given_name`;
- **User Attribute** → кастомные атрибуты из User → Attributes (например `vault_namespace`);
- **User Realm Role** → кладёт realm-роли в `realm_access.roles`;
- **User Client Role** → кладёт роли конкретного клиента в `resource_access.*.roles`;
- **Group Membership** → claim `groups` (full path или short name);
- **Hardcoded Claim** → статичное поле (удобно в тестах);
- **Script Mapper** — JS для вычисляемых claims (в Keycloak 24+ выключен по умолчанию; требует отдельного enablement).

Рекомендация: **держите claims минимальными**. Каждое поле попадает в JWT и путешествует по логам/сети. Секреты и PII в токен класть не нужно.

---

## 9. Валидация токена на стороне приложения

Валидация — это не «декодировать base64». Это:

1. Достать **JWKS** (`/realms/<realm>/protocol/openid-connect/certs`) и кешировать.
2. Проверить подпись токена соответствующим ключом (по `kid` из header).
3. Проверить `exp` (не истёк), `nbf` (уже валиден), `iat`.
4. Проверить `iss` (совпадает с ожидаемым realm URL).
5. Проверить `aud` (совпадает с client_id вашего приложения).
6. Опционально: проверить `azp` и наличие нужных ролей.

**Ни в коем случае** не пропускайте шаги 2–5. Токен без проверки подписи — это просто JSON, который любой может подделать.

См. минимальный пример: [examples/ex02_token_validation.py](examples/ex02_token_validation.py).

В vault_acl эту логику инкапсулирует `KeycloakIdentityProvider.decode_token()` — он использует `python-jose` и `httpx`, кеширует JWKS, проверяет все пять пунктов.

**Ротация ключей.** Keycloak периодически ротирует подписывающий ключ. Если валидация вдруг начала падать с «Unable to find a signing key» — вызовите `idp.refresh_jwks()`, это сбросит кеш и перечитает JWKS.

---

## 10. Интеграция с vault_acl

См. живой пример: [examples/ex03_vault_acl_integration.py](examples/ex03_vault_acl_integration.py).

### 10.1 Мульти-тенантность

В корпоративной IDaaS один Keycloak realm обслуживает несколько клиентов (tenant'ов). Каждому tenant'у соответствует изолированный vault с собственным `policy.yaml`. В адаптере это реализовано через `TenantRouter`:

```python
from vault_acl.keycloak_adapter import (
    KeycloakConfig, KeycloakGatekeeper, KeycloakIdentityProvider, TenantRouter,
)

idp = KeycloakIdentityProvider(config=KeycloakConfig(
    server_url="https://sso.company.ru",
    realm="paas",
    client_id="vault-backend",
    tenant_claim="vault_tenant",   # claim с tenant id, проставляется mapper'ом
))

router = TenantRouter(gatekeepers={
    "acme":     acme_gatekeeper,     # VaultGatekeeper с policy.yaml для acme
    "globex":   globex_gatekeeper,
})

gk = KeycloakGatekeeper(identity_provider=idp, tenant_router=router)
gk.can_read(access_token, "projects/plan.md")  # сам выберет vault по токену
```

Два способа прокинуть tenant в токен:
- **User Attribute mapper**: при создании пользователя ставим атрибут `vault_tenant=acme`, mapper копирует его в claim токена;
- **Group Membership mapper**: tenant = имя верхнеуровневой группы (`/tenants/acme` → `acme`), адаптер сам вытащит через fallback в `_extract_tenant`.

Альтернатива — **отдельный realm на каждого tenant'а**. Плюс: изоляция credentials и audit на уровне Keycloak. Минус: каждый realm требует отдельной конфигурации и админских ролей. Обычно реalm-per-tenant берут для крупных клиентов с собственными идентичными политиками, а для остальных — общий realm + `vault_tenant` claim.

### 10.2 MFA для критичных ролей

VKR-референс: службы безопасности требуют MFA, но FreeIPA из коробки его не даёт — его даёт Keycloak. Адаптер умеет требовать MFA на уровне ролей:

```python
idp = KeycloakIdentityProvider(config=KeycloakConfig(
    ...,
    require_mfa_for_roles=frozenset({"admin", "hr"}),
    mfa_acr_threshold="2",
))
# Для alice (admin) без TOTP — принципал вообще не построится,
# адаптер поднимет MFARequiredError ещё до вызова vault_acl.
```

Проверка идёт по двум claim'ам: `acr` (Authentication Context Class Reference — числовая строка, ">=2" обычно означает multi-factor) и `amr` (Authentication Methods References — список `["pwd", "otp"]`). Настройте в Keycloak: *Authentication → Flows → Browser flow → Add step → OTP Form*, и выставьте уровень в Authorization → Policies → Required Action.

### 10.3 Audit trail

Каждое решение авторизации можно прогонять через `AuditLogger`. Встроенная реализация `LoggingAuditLogger` кладёт structured-запись в стандартный `logging` (уровень INFO), откуда её подхватывает python-json-logger → Loki:

```python
from vault_acl.keycloak_adapter import LoggingAuditLogger

gk = KeycloakGatekeeper(
    identity_provider=idp,
    gatekeeper=vault_gatekeeper,
    audit_logger=LoggingAuditLogger(),
)
gk.can_read(token, "hr/salary.md")  # → INFO vault_acl.decision user=alice ... allowed=True
```

В проде замените на кастомную реализацию протокола `AuditLogger`, которая пишет в ClickHouse / Kafka / Prometheus counter. Протокол намеренно синхронный — путь горячий, асинхронщина там создаёт больше проблем, чем решает.

### 10.4 Федерация с LDAP/FreeIPA

Если в компании уже есть LDAP или FreeIPA, пользователей **не надо** создавать в Keycloak руками. Настраивается федерация:

1. *User federation → Add provider → ldap*.
2. Vendor: «Red Hat Directory Server» (для 389 DS в составе FreeIPA) или «Active Directory».
3. Connection URL: `ldaps://ipa.company.ru:636`.
4. Bind DN и credentials service account'а.
5. Users DN: `cn=users,cn=accounts,dc=company,dc=ru`.
6. *Mappers → Create → group-ldap-mapper*: мапим LDAP-группы → realm roles. Например, LDAP группа `vault-admins` → realm role `vault-admin`.

После этого пользователи FreeIPA автоматически становятся пользователями Keycloak, а их группы — ролями в JWT. **Никаких изменений в коде vault_acl не требуется** — токен всё тот же, просто источник ролей другой. Это ровно тот сценарий, который описывает project proposal: FreeIPA как базовый directory + Kerberos, Keycloak как federation + OIDC поверх.

### 10.5 Интеграция в цепочку запроса

Поток REST-запроса в [rag_tools/mcp_server.py](../rag_tools/mcp_server.py) после миграции:

```
HTTP ─► Authorization: Bearer <jwt>
          │
          ▼
   KeycloakGatekeeper.principal_for(token)
          │              ├── JWKS verify (TTL-cached)
          │              ├── MFA check (acr/amr)
          │              └── tenant extraction
          ▼
   AuthenticatedPrincipal(identity, tenant, mfa, iat)
          │
          ▼
   TenantRouter.resolve(principal.tenant) ─► VaultGatekeeper_acme
          │
          ▼
   RuleResolver.can(principal.identity, path, READ) ─► True
          │
          ▼
   AuditLogger.log_decision(...)  → Loki/ClickHouse
          │
          ▼
   tool_result → client
```

**Важно для MCP.** MCP-клиент (Claude Desktop, LangGraph agent) должен получить токен через Authorization Code flow. Для dev'а можно стартовать с service account + Client Credentials, но настоящие user-level permissions требуют прокинуть токен пользователя до tool call'а — без этого authorization будет «от имени сервиса», что равносильно отсутствию permission'ов.

Поток запроса:

```
HTTP request ──► Authorization: Bearer <jwt>
                     │
                     ▼
       KeycloakIdentityProvider.identity_from_token()
                     │
                     ▼  UserIdentity(username="alice", roles=["admin"])
                     │
                     ▼
              RuleResolver.can(user, path, READ)
                     │
                     ▼  True / False
```

**Ключевые моменты:**
- `RuleResolver._resolve_user()` принимает готовый `UserIdentity` и **не перезатирает** роли, если они уже заполнены — это ровно то, что нам нужно: роли приходят из Keycloak, а не из `policy.yaml`.
- Секция `roles:` в `policy.yaml` становится опциональной. Если вы полностью переехали на Keycloak — оставьте её пустой. Правила (`rules:`) остаются там же.
- Имена ролей должны совпадать. Если в Keycloak роль называется `vault-admin`, а в `policy.yaml` — `admin`, подключите `KeycloakRoleMapper(mapping={"vault-admin": "admin"})`.
- Access tokens живут недолго (обычно 5 мин). Проверяйте токен на **каждом** запросе — не кешируйте `UserIdentity` дольше времени жизни токена.

**Интеграция с [rag_tools/mcp_server.py](../rag_tools/mcp_server.py).** MCP-вызовы сейчас принимают `username` как строку. Вариант миграции:

```python
# было:
tool_ctx.vault_check_access(username="alice", path="projects/plan.md")

# стало (MCP-клиент передаёт токен в headers):
identity = idp.identity_from_token(request.headers["authorization"].removeprefix("Bearer "))
tool_ctx.vault_check_access(identity=identity, path="projects/plan.md")
```

Тогда MCP-клиент (Claude Desktop, LangGraph агент) должен получать токен через Authorization Code flow — это отдельная задача, но flow стандартный.

---

## 11. Admin API: автоматизация provisioning'а

Keycloak отдаёт полноценный REST API для управления realm'ами. Лучший способ — библиотека `python-keycloak`:

```python
from keycloak import KeycloakAdmin

admin = KeycloakAdmin(
    server_url="http://localhost:8080/",
    username="admin",
    password="admin",
    realm_name="vault",
    user_realm_name="master",
    verify=True,
)

# Создать пользователя
user_id = admin.create_user({
    "username": "bob",
    "email": "bob@example.org",
    "enabled": True,
    "emailVerified": True,
    "credentials": [{"type": "password", "value": "TempPass!", "temporary": True}],
})

# Назначить realm-роль
role = admin.get_realm_role("vault-editor")
admin.assign_realm_roles(user_id=user_id, roles=[role])
```

Где это применимо в нашем репо:
- при первом запуске dagster-пайплайна — создаём service account для него автоматически;
- при регистрации нового пользователя через voice_bot — создаём аккаунт в Keycloak;
- при E2E-тестах — realm поднимается, заполняется, сносится.

`KeycloakAdmin` внутри держит admin-токен от `realm=master`, поэтому аккуратно с тем, где хранится его пароль. В проде — отдельный service account в master-realm с минимально необходимыми правами (`manage-users`, `manage-clients`), а не суперюзер.

---

## 12. Identity brokering и федерация

Keycloak умеет быть «фронтом» перед другими identity provider'ами:

- **Социальные логины** (Google, GitHub, Microsoft) — *Identity providers → Add provider*. Пользователь логинится через Google, а Keycloak создаёт (или связывает) локальный аккаунт.
- **LDAP / AD** — *User federation → Add provider → ldap*. Пользователи читаются напрямую из корпоративного каталога; можно настроить «read-only» или «writable» режим.
- **SAML 2.0** — если компания требует SAML SSO, Keycloak подключится к внешнему IdP, а внутри вашего приложения вы всё равно работаете с OIDC JWT.

Это позволяет нашему коду **не знать**, откуда пришёл пользователь. Для vault_acl разницы нет: токен валиден → `UserIdentity` создан → правила применяются.

**First login flow** — отдельно настраиваемый процесс привязки внешней учётки к локальной роли. По умолчанию новый пользователь попадает с пустым набором ролей — настройте *Identity provider → Mappers* для автоматической выдачи стартовой роли (например `vault-viewer`).

---

## 13. UMA 2.0 — ресурсная авторизация (продвинуто)

Мы выбрали модель «правила живут в `policy.yaml`, Keycloak отвечает только за identity». Но Keycloak умеет и больше: **User-Managed Access 2.0** — это когда сам Keycloak становится authorization server для ресурсов.

Идея:
1. Приложение регистрирует ресурсы (файлы, проекты) в Keycloak.
2. Приложение описывает политики (scope-based, role-based, JavaScript).
3. Клиент вместо access token запрашивает у Keycloak **requesting party token (RPT)** для конкретного ресурса.
4. Keycloak прогоняет политики и выдаёт RPT с разрешёнными действиями.

Плюсы:
- правила живут в Keycloak, не в коде → нет пересборки при изменении;
- централизованный audit log решений авторизации;
- поддержка sharing: пользователь сам может раздавать доступ к своему ресурсу.

Минусы:
- сильная связность с Keycloak — миграция на другой IAM станет адом;
- правила glob-путей в Keycloak писать неудобно (в vault_acl они — first class);
- дополнительный round-trip на каждый запрос (RPT надо добыть).

**Рекомендация для нашего репо:** оставаться на модели «Keycloak = identity» и vault_acl = policy. UMA взять только если правил станет слишком много и пользователи захотят сами раздавать доступ из UI.

Альтернативный мост: вместо UMA использовать встроенную в vault_acl систему грантов ([grants.py](../vault_acl/grants.py)). Она уже покрывает «раздать доступ на N минут» без Keycloak.

---

## 14. Production checklist

- [ ] `start` вместо `start-dev`;
- [ ] внешний Postgres с бэкапами (realm — это данные);
- [ ] `KC_HOSTNAME` = публичное имя; `KC_HOSTNAME_STRICT=true`;
- [ ] TLS-терминация: либо `KC_HTTPS_*` на Keycloak, либо reverse proxy (nginx/traefik) с `KC_PROXY_HEADERS=xforwarded`;
- [ ] отключить *Direct Access Grants* на всех клиентах, кроме миграционных;
- [ ] включить **Brute Force Detection** (*Realm settings → Security defenses*);
- [ ] настроить **token lifespan**: access 5 мин, SSO idle 30 мин, SSO max 10 ч;
- [ ] настроить **email SMTP** — без него recovery-flow и verification не работают;
- [ ] создать отдельный admin service account (не использовать `admin/admin`);
- [ ] realm export через `kc.sh export` в CI ежедневно → в git-репозиторий (аудит изменений);
- [ ] **ротация signing keys**: настроить автоматическую ротацию с overlap-периодом, приложения должны читать JWKS с TTL-кешем (не дольше 15 мин).

---

## 15. Частые ошибки и отладка

| Симптом | Причина | Решение |
|---------|---------|---------|
| `invalid_grant` при password flow | Direct access grants выключен | включить в Capability config клиента (только dev) |
| `Invalid token issuer` | `iss` в токене отличается от ожидаемого | проверьте `KC_HOSTNAME` — он должен совпадать с URL, который приложение использует для валидации |
| `Invalid token audience` | `aud` не совпадает с `client_id` | либо добавить *Audience mapper*, либо выключить `verify_aud` |
| `Unable to find signing key` | Keycloak ротировал ключ, JWKS в кеше устарел | вызвать `refresh_jwks()` или поставить TTL-кеш |
| `401` на всех запросах после рестарта Keycloak | сессия/токены сброшены (dev-режим, H2) | использовать внешний Postgres — в dev тоже |
| Пользователь есть в Keycloak, но приходит с пустыми ролями в токене | не добавлен User Realm Role mapper в client scope | *Clients → Client scopes → Mappers → Add → User Realm Role* |
| Роль есть в токене, но vault_acl не видит | имя роли в Keycloak ≠ имя роли в `policy.yaml` | `KeycloakRoleMapper` или переименовать в одной из сторон |
| CORS-ошибка из SPA | не указан Web origin | *Clients → vault-backend → Web origins*: добавить `+` или явный origin |

**Как дебажить токены:**

```bash
# 1. Получить токен
TOKEN=$(curl -s -X POST \
  "http://localhost:8080/realms/vault/protocol/openid-connect/token" \
  -d "grant_type=password" -d "client_id=vault-backend" \
  -d "client_secret=..." -d "username=alice" -d "password=..." \
  | jq -r .access_token)

# 2. Посмотреть payload (без проверки подписи — только для дебага!)
echo $TOKEN | cut -d. -f2 | base64 -d 2>/dev/null | jq
```

---

## Дальнейшие шаги в этом репо

1. **dag_builder UI**: добавить `keycloak-js` в [ui/apps/dag_builder/](../ui/apps/dag_builder/), настроить PKCE flow, пробросить `access_token` в backend через `Authorization: Bearer`.
2. **rag-mcp**: обернуть каждый tool в middleware, извлекающее `AuthenticatedPrincipal` из токена и пробрасывающее его в `ToolContext`. Подключить `LoggingAuditLogger` для аудита tool-вызовов.
3. **dagster_dsl**: service account с `client_credentials` для автоматических запусков; user-triggered запуски приходят с JWT пользователя и логируются в metadata.
4. **voice_bot**: привязка telegram-user → keycloak-user через custom attribute `telegram_id`, resolve при каждом сообщении.
5. **Multi-tenant roadmap**: когда появится второй клиент, переехать на `TenantRouter` — каждый клиент получает свой policy.yaml, своё хранилище, но общий realm Keycloak'а.
6. **Production deployment**: оформить Ansible-роль (по примеру из project proposal) для Keycloak + Postgres + LDAP federation + Prometheus node_exporter. Dev docker-compose из этого учебника — только для локального обучения.

Вся эта миграция не требует менять `RuleResolver` — только фасады, через которые в него попадает `UserIdentity`. Policy layer (правила) остаётся нетронутым при смене identity provider'а, что и есть архитектурный смысл macro/micro разделения.

---

## Контекст: откуда взялись эти решения

Идеи многоуровневого IDaaS-ландшафта, разделения macro/micro, обязательного MFA для критичных ролей и централизованного аудита — взяты из выпускной квалификационной работы по проектированию корпоративной IDaaS-системы на базе FreeIPA + LDAP + Keycloak, которая лежит в этом репо как reference document. В частности:

- **FreeIPA как первичный directory** → Keycloak подключается через LDAP user federation (раздел 10.4);
- **Разделение зон ответственности** между FreeIPA (макро, регионы PaaS) и Keycloak (микро, per-service права) → у нас это Keycloak (identity) и vault_acl (policy);
- **Multi-tenancy как главное требование** нового SSO → `TenantRouter` и `tenant_claim`;
- **MFA через Keycloak** для ролей с повышенным уровнем доступа → `require_mfa_for_roles`;
- **Единый audit log** всех событий авторизации → `AuditLogger` протокол;
- **IaC через Ansible** для развёртывания → упомянуто в production checklist и списке дальнейших шагов;
- **Scoping для внешних партнёров** («видят только то, к чему имеют права») → уже было в vault_acl через `filter_readable`, теперь с федеративной identity из Keycloak.
