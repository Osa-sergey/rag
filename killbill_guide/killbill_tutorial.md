# Kill Bill — полное руководство по платформе биллинга с открытым исходным кодом

> Kill Bill — ведущая open-source платформа подписочного биллинга и платежей, развивающаяся более 10 лет. Лицензия Apache 2.0, полный контроль над данными, горизонтальное масштабирование.

---

## Содержание

1. [Введение и архитектура](#1-введение-и-архитектура)
2. [Быстрый старт — Docker Compose](#2-быстрый-старт--docker-compose)
3. [Kaui — административный интерфейс](#3-kaui--административный-интерфейс)
4. [Каталог продуктов — сердце биллинга](#4-каталог-продуктов--сердце-биллинга)
5. [Подписки и Entitlement](#5-подписки-и-entitlement)
6. [Система инвойсов](#6-система-инвойсов)
7. [Платежи и платёжные плагины](#7-платежи-и-платёжные-плагины)
8. [Overdue (Dunning) — управление просрочками](#8-overdue-dunning--управление-просрочками)
9. [Usage-based биллинг](#9-usage-based-биллинг)
10. [Мультитенантность](#10-мультитенантность)
11. [Безопасность: RBAC, аудит, PCI DSS](#11-безопасность-rbac-аудит-pci-dss)
12. [Плагины — расширение платформы](#12-плагины--расширение-платформы)
13. [REST API — программное управление](#13-rest-api--программное-управление)
14. [Аналитика и отчётность](#14-аналитика-и-отчётность)
15. [Продвинутые сценарии](#15-продвинутые-сценарии)
16. [Продакшн-деплой и масштабирование](#16-продакшн-деплой-и-масштабирование)
17. [Реальные кейсы использования](#17-реальные-кейсы-использования)

---

## 1. Введение и архитектура

### Что такое Kill Bill

Kill Bill — это **платёжная и биллинговая платформа**, а не «монолитное» SaaS-решение. Она предоставляет набор модульных строительных блоков:

```
┌─────────────────────────────────────────────────────────┐
│                   Ваше приложение                       │
│              (веб-сайт, мобильное приложение)            │
└────────────────────────┬────────────────────────────────┘
                         │ REST API (JSON/XML)
┌────────────────────────▼────────────────────────────────┐
│                    Kill Bill Core                        │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌───────────┐  │
│  │ Account  │ │Entitlement│ │ Invoice  │ │  Payment  │  │
│  │ Mgmt     │ │& Subscrip.│ │ Engine   │ │  Engine   │  │
│  └──────────┘ └──────────┘ └──────────┘ └───────────┘  │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌───────────┐  │
│  │ Catalog  │ │ Overdue  │ │   Tag    │ │  Custom   │  │
│  │ Engine   │ │ (Dunning)│ │  System  │ │  Fields   │  │
│  └──────────┘ └──────────┘ └──────────┘ └───────────┘  │
│  ┌──────────────────────────────────────────────────┐   │
│  │         Шина событий (Event Bus)                 │   │
│  └──────────────────────────────────────────────────┘   │
│  ┌──────────────────────────────────────────────────┐   │
│  │         OSGI Plugin Framework                    │   │
│  └──────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────┘
         │                              │
    ┌────▼────┐                   ┌─────▼──────┐
    │   БД    │                   │  Платёжные  │
    │ (MySQL/ │                   │  шлюзы      │
    │ PgSQL)  │                   │ (Stripe,    │
    └─────────┘                   │  Adyen...)  │
                                  └────────────┘
```

### Ключевые принципы архитектуры

| Принцип | Описание |
|---------|----------|
| **Модульность** | Каждый core-сервис — отдельный JAR со своим API |
| **Event-driven** | Шина событий обеспечивает слабую связанность модулей |
| **OSGI-изоляция** | Плагины изолированы друг от друга и от ядра |
| **Stateless-ноды** | Горизонтальное масштабирование без sticky-сессий |
| **Multi-tenancy** | Один деплой — множество логических инстансов |

### Core-модули

- **Account Management** — создание и управление аккаунтами клиентов
- **Catalog** — определение продуктов, тарифных планов, фаз и прайс-листов
- **Entitlement** — что клиент имеет право использовать (доступ к сервису)
- **Subscription** — привязка к биллинговому циклу, выставление счетов
- **Invoice** — генерация и управление инвойсами
- **Payment** — обработка платежей через плагины шлюзов
- **Overdue** — управление просроченными платежами (dunning)
- **Tag & Custom Fields** — расширяемая метадата

---

## 2. Быстрый старт — Docker Compose

### Предварительные требования

- Docker Desktop (включает Docker Compose)
- 4 GB свободной RAM
- `curl` для работы с API

### docker-compose.yml

```yaml
version: '3.2'
services:
  killbill:
    image: killbill/killbill:latest
    ports:
      - "8080:8080"
    environment:
      - KILLBILL_DAO_URL=jdbc:mysql://db:3306/killbill
      - KILLBILL_DAO_USER=root
      - KILLBILL_DAO_PASSWORD=killbill
      - KILLBILL_CATALOG_URI=SpyCarAdvanced.xml
    depends_on:
      - db

  kaui:
    image: killbill/kaui:latest
    ports:
      - "9090:8080"
    environment:
      - KAUI_CONFIG_DAO_URL=jdbc:mysql://db:3306/kaui
      - KAUI_CONFIG_DAO_USER=root
      - KAUI_CONFIG_DAO_PASSWORD=killbill
      - KAUI_KILLBILL_URL=http://killbill:8080
    depends_on:
      - killbill
      - db

  db:
    image: killbill/mariadb:latest
    environment:
      - MYSQL_ROOT_PASSWORD=killbill
    ports:
      - "3306:3306"
```

### Запуск

```bash
# Запуск стека
docker-compose up -d

# Ожидание готовности (~2-3 минуты)
until curl -s http://localhost:8080/1.0/kb/nodesInfo | grep -q "boot_time"; do
  sleep 5
done
echo "Kill Bill is ready!"
```

### Первая проверка

```bash
# Проверка здоровья системы
curl -s http://localhost:8080/1.0/kb/nodesInfo | python -m json.tool

# Создание тенанта (обязательно для работы с API)
curl -X POST \
  -u admin:password \
  -H "Content-Type: application/json" \
  -H "X-Killbill-CreatedBy: tutorial" \
  -d '{
    "apiKey": "bob",
    "apiSecret": "lazar"
  }' \
  http://localhost:8080/1.0/kb/tenants
```

После этого:
- **Kill Bill API**: http://localhost:8080
- **Kaui UI**: http://localhost:9090 (логин: `admin` / пароль: `password`)

---

## 3. Kaui — административный интерфейс

**Kaui** (Kill Bill Admin User Interface) — самостоятельное Rails-приложение для управления биллингом через веб-интерфейс.

### Возможности Kaui

| Раздел | Функции |
|--------|---------|
| **Accounts** | Создание, поиск, просмотр аккаунтов клиентов |
| **Subscriptions** | Управление подписками, апгрейды, даунгрейды, отмены |
| **Invoices** | Просмотр инвойсов, ручные корректировки, кредиты |
| **Payments** | Рефанды, чарджбэки, повторные списания |
| **Catalog** | Загрузка и управление каталогом продуктов |
| **Overdue** | Загрузка конфигурации dunning |
| **Tags** | Управление системными и пользовательскими тегами |
| **Analytics** | Кастомные метрики (при установке аналитического плагина) |
| **Admin** | Управление тенантами, пользователями, правами |

### Основные операции через Kaui

1. **Создание аккаунта** — имя, email, валюта, часовой пояс, платёжный метод
2. **Привязка платёжного метода** — добавление карты через интеграцию со Stripe/Adyen
3. **Создание подписки** — выбор плана из каталога, дата начала
4. **Обработка рефанда** — полный или частичный возврат средств
5. **Применение кредита** — ручной кредит на аккаунт

---

## 4. Каталог продуктов — сердце биллинга

Каталог определяет **что** вы продаёте, **как** начисляете плату и **какие правила** действуют при изменении подписки.

### Структура каталога

```
Каталог
├── Продукты (Products)
│   ├── BASE — основные продукты
│   ├── ADD_ON — дополнения
│   └── STANDALONE — самостоятельные
├── Планы (Plans)
│   └── Фазы (Phases)
│       ├── TRIAL — пробный период
│       ├── DISCOUNT — скидочный период
│       ├── FIXEDTERM — ограниченный срок
│       └── EVERGREEN — бессрочный
├── Прайс-листы (Price Lists)
├── Правила (Rules)
│   ├── Правила смены плана
│   ├── Правила отмены
│   └── Правила выравнивания (alignment)
└── Единицы использования (Units)
```

### Пример каталога: SaaS-платформа

```xml
<?xml version="1.0" encoding="UTF-8" standalone="no"?>
<catalog xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:noNamespaceSchemaLocation="CatalogSchema.xsd ">

    <effectiveDate>2026-01-01T00:00:00+00:00</effectiveDate>
    <catalogName>SaaSPlatform</catalogName>

    <!-- Валюты -->
    <currencies>
        <currency>USD</currency>
        <currency>EUR</currency>
        <currency>RUB</currency>
    </currencies>

    <!-- ═══════════════════════════════════════════ -->
    <!-- ПРОДУКТЫ                                    -->
    <!-- ═══════════════════════════════════════════ -->
    <products>
        <!-- Базовые продукты -->
        <product name="Starter">
            <category>BASE</category>
            <!-- Какие аддоны доступны -->
            <available>
                <addonProduct>ExtraStorage</addonProduct>
                <addonProduct>PrioritySupport</addonProduct>
            </available>
        </product>

        <product name="Professional">
            <category>BASE</category>
            <available>
                <addonProduct>ExtraStorage</addonProduct>
                <addonProduct>PrioritySupport</addonProduct>
                <addonProduct>APIAccess</addonProduct>
            </available>
        </product>

        <product name="Enterprise">
            <category>BASE</category>
            <available>
                <addonProduct>ExtraStorage</addonProduct>
                <addonProduct>PrioritySupport</addonProduct>
                <addonProduct>APIAccess</addonProduct>
                <addonProduct>DedicatedInfra</addonProduct>
            </available>
        </product>

        <!-- Дополнения (Add-ons) -->
        <product name="ExtraStorage">
            <category>ADD_ON</category>
        </product>
        <product name="PrioritySupport">
            <category>ADD_ON</category>
        </product>
        <product name="APIAccess">
            <category>ADD_ON</category>
        </product>
        <product name="DedicatedInfra">
            <category>ADD_ON</category>
        </product>
    </products>

    <!-- ═══════════════════════════════════════════ -->
    <!-- ПРАВИЛА                                     -->
    <!-- ═══════════════════════════════════════════ -->
    <rules>
        <!-- Правила смены тарифа -->
        <changePolicy>
            <changePolicyCase>
                <fromBillingPeriod>MONTHLY</fromBillingPeriod>
                <toProduct>Enterprise</toProduct>
                <policy>IMMEDIATE</policy>
            </changePolicyCase>
            <changePolicyCase>
                <policy>END_OF_TERM</policy>
            </changePolicyCase>
        </changePolicy>

        <!-- Правила отмены подписки -->
        <cancelPolicy>
            <cancelPolicyCase>
                <phaseType>TRIAL</phaseType>
                <policy>IMMEDIATE</policy>
            </cancelPolicyCase>
            <cancelPolicyCase>
                <policy>END_OF_TERM</policy>
            </cancelPolicyCase>
        </cancelPolicy>

        <!-- Выравнивание биллинга при создании подписки -->
        <createAlignment>
            <createAlignmentCase>
                <alignment>ACCOUNT</alignment>
            </createAlignmentCase>
        </createAlignment>

        <!-- Выравнивание для аддонов -->
        <addOnCreateAlignment>
            <addOnCreateAlignmentCase>
                <alignment>BUNDLE</alignment>
            </addOnCreateAlignmentCase>
        </addOnCreateAlignment>
    </rules>

    <!-- ═══════════════════════════════════════════ -->
    <!-- ПЛАНЫ                                       -->
    <!-- ═══════════════════════════════════════════ -->
    <plans>
        <!-- ──── Starter Monthly ──── -->
        <plan name="starter-monthly">
            <product>Starter</product>
            <initialPhases>
                <!-- 14-дневный бесплатный пробный период -->
                <phase type="TRIAL">
                    <duration>
                        <unit>DAYS</unit>
                        <number>14</number>
                    </duration>
                    <fixed type="ONE_TIME">
                        <fixedPrice/>  <!-- бесплатно -->
                    </fixed>
                </phase>
            </initialPhases>
            <finalPhase type="EVERGREEN">
                <duration>
                    <unit>UNLIMITED</unit>
                </duration>
                <recurring>
                    <billingPeriod>MONTHLY</billingPeriod>
                    <recurringPrice>
                        <price><currency>USD</currency><value>29.99</value></price>
                        <price><currency>EUR</currency><value>27.99</value></price>
                        <price><currency>RUB</currency><value>2990.00</value></price>
                    </recurringPrice>
                </recurring>
            </finalPhase>
        </plan>

        <!-- ──── Professional Annual с 3-месячной скидкой ──── -->
        <plan name="professional-annual">
            <product>Professional</product>
            <initialPhases>
                <phase type="TRIAL">
                    <duration>
                        <unit>DAYS</unit>
                        <number>30</number>
                    </duration>
                    <fixed type="ONE_TIME">
                        <fixedPrice/>
                    </fixed>
                </phase>
                <phase type="DISCOUNT">
                    <duration>
                        <unit>MONTHS</unit>
                        <number>3</number>
                    </duration>
                    <recurring>
                        <billingPeriod>ANNUAL</billingPeriod>
                        <recurringPrice>
                            <price><currency>USD</currency><value>599.00</value></price>
                        </recurringPrice>
                    </recurring>
                </phase>
            </initialPhases>
            <finalPhase type="EVERGREEN">
                <duration>
                    <unit>UNLIMITED</unit>
                </duration>
                <recurring>
                    <billingPeriod>ANNUAL</billingPeriod>
                    <recurringPrice>
                        <price><currency>USD</currency><value>999.00</value></price>
                    </recurringPrice>
                </recurring>
            </finalPhase>
        </plan>

        <!-- ──── Enterprise Monthly ──── -->
        <plan name="enterprise-monthly">
            <product>Enterprise</product>
            <initialPhases>
                <phase type="TRIAL">
                    <duration>
                        <unit>DAYS</unit>
                        <number>14</number>
                    </duration>
                    <fixed type="ONE_TIME">
                        <fixedPrice/>
                    </fixed>
                </phase>
            </initialPhases>
            <finalPhase type="EVERGREEN">
                <duration>
                    <unit>UNLIMITED</unit>
                </duration>
                <recurring>
                    <billingPeriod>MONTHLY</billingPeriod>
                    <recurringPrice>
                        <price><currency>USD</currency><value>299.00</value></price>
                    </recurringPrice>
                </recurring>
            </finalPhase>
        </plan>

        <!-- ──── Add-on: Extra Storage ──── -->
        <plan name="extra-storage-monthly">
            <product>ExtraStorage</product>
            <finalPhase type="EVERGREEN">
                <duration>
                    <unit>UNLIMITED</unit>
                </duration>
                <recurring>
                    <billingPeriod>MONTHLY</billingPeriod>
                    <recurringPrice>
                        <price><currency>USD</currency><value>9.99</value></price>
                    </recurringPrice>
                </recurring>
            </finalPhase>
        </plan>

        <!-- ──── Add-on: Priority Support ──── -->
        <plan name="priority-support-monthly">
            <product>PrioritySupport</product>
            <finalPhase type="EVERGREEN">
                <duration>
                    <unit>UNLIMITED</unit>
                </duration>
                <recurring>
                    <billingPeriod>MONTHLY</billingPeriod>
                    <recurringPrice>
                        <price><currency>USD</currency><value>49.99</value></price>
                    </recurringPrice>
                </recurring>
            </finalPhase>
        </plan>
    </plans>

    <!-- ═══════════════════════════════════════════ -->
    <!-- ПРАЙС-ЛИСТЫ                                 -->
    <!-- ═══════════════════════════════════════════ -->
    <priceLists>
        <defaultPriceList name="DEFAULT">
            <plans>
                <plan>starter-monthly</plan>
                <plan>professional-annual</plan>
                <plan>enterprise-monthly</plan>
                <plan>extra-storage-monthly</plan>
                <plan>priority-support-monthly</plan>
            </plans>
        </defaultPriceList>
    </priceLists>
</catalog>
```

### Загрузка каталога

```bash
curl -X POST \
  -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  -H "Content-Type: text/xml" \
  -H "X-Killbill-CreatedBy: admin" \
  -d @catalog.xml \
  http://localhost:8080/1.0/kb/catalog/xml
```

### Версионирование каталога

Kill Bill поддерживает **версионирование каталога**: каждая новая загрузка с новой `effectiveDate` создаёт новую версию. Существующие подписки продолжают использовать свою версию каталога, а новые — последнюю.

```
Каталог v1 (2026-01-01)     Каталог v2 (2026-07-01)
├── Starter: $29.99/мес      ├── Starter: $34.99/мес    ← новая цена
├── Professional: $999/год   ├── Professional: $999/год
└── Enterprise: $299/мес     ├── Enterprise: $299/мес
                              └── Team: $149/мес         ← новый план
```

### Типы фаз (Phase Types)

| Тип | Назначение | Пример |
|-----|-----------|--------|
| `TRIAL` | Бесплатный пробный период | 14 дней бесплатно |
| `DISCOUNT` | Скидочный период | 3 месяца по $5/мес |
| `FIXEDTERM` | Фиксированный срок | Контракт на 12 месяцев |
| `EVERGREEN` | Бессрочная подписка | $29.99/мес навсегда |

### Типы выравнивания (Alignment)

| Тип | Описание |
|-----|----------|
| `ACCOUNT` | Все подписки выравниваются по Bill Cycle Day аккаунта |
| `SUBSCRIPTION` | Каждая подписка использует свою дату |
| `BUNDLE` | Группа подписок выравнивается вместе |

---

## 5. Подписки и Entitlement

### Entitlement vs Billing — ключевое разделение

Kill Bill разделяет два понятия:

```
Entitlement (право доступа)          Billing (выставление счетов)
─────────────────────────            ──────────────────────────
"Клиент может использовать           "Клиенту выставлен счёт
 наш сервис"                          за использование"

Управляется немедленно               Может быть отложено
Влияет на доступ к фичам             Влияет на инвойсы
```

Это разделение позволяет обрабатывать сложные сценарии:
- **Отмена с END_OF_TERM**: entitlement снимается сразу, но биллинг продолжается до конца оплаченного периода
- **Overdue**: биллинг продолжается, а entitlement блокируется
- **Кредитный период**: доступ предоставлен, биллинг начнётся позже

### Жизненный цикл подписки

```
CREATE ──► TRIAL ──► DISCOUNT ──► EVERGREEN ──► CANCEL
  │           │          │            │            │
  │        (авто-      (авто-      (renewal)    (немедленно
  │        переход)    переход)                  или EOT)
  │
  └──► CHANGE PLAN (upgrade/downgrade)
         │
         └──► Пересчёт инвойса (pro-ration)
```

### Создание аккаунта и подписки через API

```bash
# 1. Создание аккаунта
curl -X POST \
  -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  -H "Content-Type: application/json" \
  -H "X-Killbill-CreatedBy: tutorial" \
  -d '{
    "name": "Иван Петров",
    "email": "ivan@example.com",
    "currency": "USD",
    "timeZone": "Europe/Moscow",
    "locale": "ru_RU"
  }' \
  http://localhost:8080/1.0/kb/accounts

# Ответ содержит accountId в заголовке Location

# 2. Добавление платёжного метода (внешний)
curl -X POST \
  -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  -H "Content-Type: application/json" \
  -H "X-Killbill-CreatedBy: tutorial" \
  -d '{
    "pluginName": "__EXTERNAL_PAYMENT__",
    "pluginInfo": {},
    "isDefault": true
  }' \
  "http://localhost:8080/1.0/kb/accounts/{accountId}/paymentMethods"

# 3. Создание подписки
curl -X POST \
  -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  -H "Content-Type: application/json" \
  -H "X-Killbill-CreatedBy: tutorial" \
  -d '{
    "accountId": "{accountId}",
    "planName": "starter-monthly"
  }' \
  http://localhost:8080/1.0/kb/subscriptions
```

### Смена тарифного плана (Upgrade/Downgrade)

```bash
# Переход на Enterprise
curl -X PUT \
  -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  -H "Content-Type: application/json" \
  -H "X-Killbill-CreatedBy: tutorial" \
  -d '{
    "planName": "enterprise-monthly"
  }' \
  "http://localhost:8080/1.0/kb/subscriptions/{subscriptionId}"
```

При смене плана Kill Bill автоматически:
1. Рассчитывает **pro-ration** за неиспользованный период старого плана
2. Создаёт **REPAIR_ADJ** — корректировочный item на инвойсе
3. Генерирует **CBA_ADJ** — кредит на аккаунт
4. Применяет кредит к следующему инвойсу

### Отмена подписки

```bash
# Отмена с политикой END_OF_TERM
curl -X DELETE \
  -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  -H "X-Killbill-CreatedBy: tutorial" \
  "http://localhost:8080/1.0/kb/subscriptions/{subscriptionId}?policy=END_OF_TERM"

# Немедленная отмена
curl -X DELETE \
  ... \
  "http://localhost:8080/1.0/kb/subscriptions/{subscriptionId}?policy=IMMEDIATE"
```

### Bundles — группировка подписок

**Bundle** — контейнер, объединяющий базовую подписку и add-on'ы:

```
Bundle (externalKey: "user-123")
├── Base Subscription: Professional Annual
├── Add-on: Extra Storage Monthly
└── Add-on: Priority Support Monthly
```

```bash
# Добавление add-on к существующему бандлу
curl -X POST \
  -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  -H "Content-Type: application/json" \
  -H "X-Killbill-CreatedBy: tutorial" \
  -d '{
    "accountId": "{accountId}",
    "bundleId": "{bundleId}",
    "planName": "extra-storage-monthly",
    "productCategory": "ADD_ON"
  }' \
  http://localhost:8080/1.0/kb/subscriptions
```

---

## 6. Система инвойсов

### Принцип работы

Система инвойсов в Kill Bill **event-driven** и работает на уровне аккаунта:

```
Событие подписки ──►  Invoice Engine  ──► Инвойс ──► Payment Engine
(создание, фаза,      │                    │
 смена плана,         Каталог              Шаблон
 отмена)              Правила              уведомления
                      CTD
```

### Триггеры генерации инвойсов

1. **Bus Events** — события жизненного цикла подписки
2. **Future Notifications** — запланированные callback'и для recurring-биллинга
3. **API Calls** — ручная генерация через REST API

### Типы invoice items

| Тип | Описание | Пример |
|-----|----------|--------|
| `FIXED` | Разовый платёж | Setup fee $100 |
| `RECURRING` | Периодический платёж | $29.99/мес за подписку |
| `USAGE` | Плата за использование | $0.01 за API-вызов |
| `ITEM_ADJ` | Ручная корректировка | Скидка -$10 |
| `REPAIR_ADJ` | Автокорректировка при смене плана | -$15.50 за неиспользованные дни |
| `CBA_ADJ` | Кредитный баланс аккаунта | +$15.50 кредит |

### Charged Through Date (CTD)

**CTD** — ключевая концепция: дата, до которой подписка уже оплачена.

```
Подписка создана: 1 января
Первый инвойс: $29.99 (1 января - 1 февраля)
CTD = 1 февраля

1 февраля: CTD достигнут → новый инвойс $29.99 (1 фев - 1 мар)
CTD = 1 марта
```

Инвойс генерируется **только если targetDate превышает CTD**.

### Режимы биллинга

**IN_ADVANCE** (по умолчанию):
```
   Оплата           Период использования          Следующая оплата
     │◄──────────────────────────────────────────────►│
   1 янв                                           1 фев
   $29.99                                          $29.99
```
- Наиболее распространённый режим
- При отмене/смене плана — пересчёт (pro-ration)

**IN_ARREAR**:
```
   Период использования           Оплата
     │◄──────────────────────────────►│
   1 янв                           1 фев
                                   $29.99
```
- Оплата по факту
- Нет pro-ration при отмене

### Пример pro-ration при смене плана

```
Старый план: $249.95/мес, оплачен до 15 февраля
Смена плана 5 февраля на: $9.95/мес

Инвойс:
┌─────────────────────────────────────────────────────────┐
│ REPAIR_ADJ  Starter Monthly (5 фев - 15 фев)  -$83.32 │
│ RECURRING   Enterprise Monthly (5 фев - 15 фев) +$3.32 │
│ CBA_ADJ     Credit Balance                     +$80.00 │
└─────────────────────────────────────────────────────────┘
```

### Draft-инвойсы

Тег `AUTO_INVOICING_DRAFT` переводит автоматически создаваемые инвойсы в статус **DRAFT** для ручной проверки перед коммитом:

```bash
# Установка тега на аккаунт
curl -X POST \
  -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  -H "Content-Type: application/json" \
  -H "X-Killbill-CreatedBy: admin" \
  -d '[{"tagDefinitionId": "00000000-0000-0000-0000-000000000008"}]' \
  "http://localhost:8080/1.0/kb/accounts/{accountId}/tags"
```

### Dry Run — предварительный расчёт

```bash
# Предварительный просмотр инвойса без его создания
curl -X POST \
  -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  -H "Content-Type: application/json" \
  -H "X-Killbill-CreatedBy: tutorial" \
  -d '{
    "dryRunType": "TARGET_DATE",
    "dryRunAction": "START_BILLING"
  }' \
  "http://localhost:8080/1.0/kb/invoices/dryRun?accountId={accountId}&targetDate=2026-02-01"
```

### Parked Accounts — защитный механизм

Если при генерации инвойса обнаружена аномалия (>15 items/день по умолчанию или ошибка целостности данных), аккаунт автоматически «паркуется» — все дальнейшие инвойсы блокируются до ручного исправления.

---

## 7. Платежи и платёжные плагины

### Архитектура платежей

```
┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│  Kill Bill   │────►│   Payment    │────►│   Payment    │
│  Payment     │     │   Plugin     │     │   Gateway    │
│  Engine      │◄────│  (Stripe,    │◄────│  (Stripe     │
│              │     │   Adyen...)  │     │   servers)   │
└──────────────┘     └──────────────┘     └──────────────┘
      │
      ├── Идемпотентность
      ├── Ретраи
      ├── Состояния (FSM)
      └── Payment Control Plugins
```

### Поддерживаемые шлюзы (из коробки)

| Шлюз | Плагин | Особенности |
|------|--------|-------------|
| **Stripe** | killbill-stripe | Карты, SEPA, 3DS2 |
| **Adyen** | killbill-adyen | Глобальные методы, 3DS |
| **Braintree** | killbill-braintree | PayPal, Venmo |
| **PayPal** | killbill-paypal | Express Checkout |
| **Authorize.Net** | killbill-authorize-net | Карты, ACH |
| **GoCardless** | killbill-gocardless | Direct Debit |

### Платёжные методы

Один аккаунт может иметь **множество платёжных методов**, привязанных к разным шлюзам:

```bash
# Добавление Stripe-метода
curl -X POST \
  -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  -H "Content-Type: application/json" \
  -H "X-Killbill-CreatedBy: tutorial" \
  -d '{
    "pluginName": "killbill-stripe",
    "pluginInfo": {
      "properties": [
        {"key": "token", "value": "tok_visa"}
      ]
    },
    "isDefault": true
  }' \
  "http://localhost:8080/1.0/kb/accounts/{accountId}/paymentMethods"
```

### Состояния платежа

```
                     ┌──────────┐
                     │ PENDING  │
                     └────┬─────┘
                          │
              ┌───────────┼───────────┐
              ▼           ▼           ▼
        ┌──────────┐ ┌──────────┐ ┌──────────┐
        │ SUCCESS  │ │ FAILURE  │ │ ABORTED  │
        └────┬─────┘ └────┬─────┘ └──────────┘
             │            │        (нулевой баланс)
             ▼            ▼
        ┌──────────┐ ┌──────────┐
        │ REFUND   │ │ RETRIED  │
        └────┬─────┘ └──────────┘
             │
             ▼
        ┌──────────┐
        │CHARGEBACK│
        └──────────┘
```

### Ретраи платежей

Kill Bill автоматически повторяет неуспешные платежи. Конфигурация:

```
org.killbill.payment.retry.days=8,8,8
```

Означает: повторить через 8, 16, 24 дня после первого неуспеха.

### Рефанды

```bash
# Полный рефанд
curl -X POST \
  -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  -H "Content-Type: application/json" \
  -H "X-Killbill-CreatedBy: tutorial" \
  -d '{
    "amount": 29.99,
    "isAdjusted": true,
    "adjustments": [
      {
        "invoiceItemId": "{invoiceItemId}",
        "amount": 29.99
      }
    ]
  }' \
  "http://localhost:8080/1.0/kb/invoicePayments/{paymentId}/refunds"
```

### Payment Control Plugins

Payment Control Plugins перехватывают платёж **до** и **после** обработки:

```
Запрос на оплату
       │
       ▼
┌──────────────────┐
│ priorCall()      │ ← Проверка фрода, лимитов, routing
│ Payment Control  │
│ Plugin           │
└───────┬──────────┘
        │
        ▼
┌──────────────────┐
│ Обработка через  │
│ Payment Plugin   │
└───────┬──────────┘
        │
        ▼
┌──────────────────┐
│ onSuccessCall()  │ ← Логирование, уведомления
│ или               │
│ onFailureCall()  │ ← Альтернативный шлюз, alert
└──────────────────┘
```

Примеры использования:
- **Маршрутизация** платежей по разным шлюзам в зависимости от суммы, валюты, региона
- **Антифрод** — блокировка подозрительных транзакций
- **Лимиты** — ограничение суммы списаний в день/месяц

---

## 8. Overdue (Dunning) — управление просрочками

### Что такое Dunning

Dunning — автоматизированный процесс работы с просроченными платежами: уведомления, ограничение сервиса, и в конечном счёте — отмена подписки.

### Конфигурация Overdue (XML)

```xml
<overdueConfig>
   <accountOverdueStates>
       <!-- Начальный интервал проверки -->
       <initialReevaluationInterval>
           <unit>DAYS</unit>
           <number>10</number>
       </initialReevaluationInterval>

       <!-- ⚠️ ВАЖНО: порядок состояний — от последнего к первому! -->

       <!-- Состояние 3: Отмена подписки (день 21+) -->
       <state name="CANCELLATION">
           <condition>
               <timeSinceEarliestUnpaidInvoiceEqualsOrExceeds>
                   <unit>DAYS</unit>
                   <number>21</number>
               </timeSinceEarliestUnpaidInvoiceEqualsOrExceeds>
           </condition>
           <externalMessage>Подписка отменена из-за неоплаты</externalMessage>
           <subscriptionCancellationPolicy>END_OF_TERM</subscriptionCancellationPolicy>
       </state>

       <!-- Состояние 2: Блокировка сервиса (день 14-21) -->
       <state name="BLOCKED">
           <condition>
               <timeSinceEarliestUnpaidInvoiceEqualsOrExceeds>
                   <unit>DAYS</unit>
                   <number>14</number>
               </timeSinceEarliestUnpaidInvoiceEqualsOrExceeds>
           </condition>
           <externalMessage>Доступ к сервису заблокирован</externalMessage>
           <blockChanges>true</blockChanges>
           <disableEntitlementAndChangesBlocked>true</disableEntitlementAndChangesBlocked>
           <autoReevaluationInterval>
               <unit>DAYS</unit>
               <number>7</number>
           </autoReevaluationInterval>
       </state>

       <!-- Состояние 1: Предупреждение (день 10-14) -->
       <state name="WARNING">
           <condition>
               <timeSinceEarliestUnpaidInvoiceEqualsOrExceeds>
                   <unit>DAYS</unit>
                   <number>10</number>
               </timeSinceEarliestUnpaidInvoiceEqualsOrExceeds>
           </condition>
           <externalMessage>Ваш платёж просрочен</externalMessage>
           <blockChanges>true</blockChanges>
           <disableEntitlementAndChangesBlocked>false</disableEntitlementAndChangesBlocked>
           <autoReevaluationInterval>
               <unit>DAYS</unit>
               <number>4</number>
           </autoReevaluationInterval>
       </state>
   </accountOverdueStates>
</overdueConfig>
```

### Визуализация Dunning-процесса

```
День 0          День 10         День 14         День 21
  │               │               │               │
  ▼               ▼               ▼               ▼
Инвойс        WARNING          BLOCKED        CANCELLATION
не оплачен    ┌───────────┐    ┌───────────┐    ┌───────────┐
              │Блок смены │    │Блок смены │    │Отмена     │
              │плана      │    │плана      │    │подписки   │
              │           │    │Блок       │    │           │
              │Сервис     │    │entitlement│    │           │
              │доступен   │    │           │    │           │
              │           │    │Сервис     │    │           │
              │Уведомление│    │недоступен │    │           │
              └───────────┘    └───────────┘    └───────────┘
                  │                │
                  ▼                ▼
              Переоценка       Переоценка
              через 4 дня      через 7 дней
```

### Загрузка конфигурации

```bash
curl -X POST \
  -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  -H "Content-Type: text/xml" \
  -H "X-Killbill-CreatedBy: admin" \
  -d @overdue.xml \
  http://localhost:8080/1.0/kb/overdue/xml
```

### Параметры состояния

| Параметр | Описание |
|----------|----------|
| `blockChanges` | Запрет смены тарифного плана |
| `disableEntitlementAndChangesBlocked` | Полная блокировка доступа к сервису |
| `subscriptionCancellationPolicy` | `IMMEDIATE` или `END_OF_TERM` |
| `autoReevaluationInterval` | Как часто пересматривать состояние |
| `externalMessage` | Сообщение для клиента |

---

## 9. Usage-based биллинг

Kill Bill поддерживает биллинг на основе потребления — идеально для API-платформ, облачных сервисов, AI-токенов.

### Типы usage-биллинга

| Тип | Описание | Пример |
|-----|----------|--------|
| `CONSUMABLE` | Оплата за единицу потребления | $0.01 за API-вызов |
| `CAPACITY` | Оплата за уровень (пороги) | до 100 GB — $10, до 1 TB — $50 |

### Политики тарификации (CONSUMABLE)

| Политика | Описание |
|----------|----------|
| `ALL_TIER` | Каждый уровень тарифицируется по своей ставке (прогрессивная шкала) |
| `TOP_TIER` | Весь объём тарифицируется по достигнутому уровню |

### Пример: API-платформа с usage-биллингом

```xml
<!-- Добавляем в каталог единицу измерения -->
<units>
    <unit name="api-calls"/>
    <unit name="storage-gb"/>
</units>

<!-- План с usage-компонентом -->
<plan name="api-platform-monthly">
    <product>APIAccess</product>
    <finalPhase type="EVERGREEN">
        <duration>
            <unit>UNLIMITED</unit>
        </duration>
        <!-- Базовая плата -->
        <recurring>
            <billingPeriod>MONTHLY</billingPeriod>
            <recurringPrice>
                <price><currency>USD</currency><value>49.00</value></price>
            </recurringPrice>
        </recurring>
        <!-- Usage-компонент (IN_ARREAR — оплата по факту) -->
        <usages>
            <usage name="api-calls-usage"
                   billingMode="IN_ARREAR"
                   usageType="CONSUMABLE"
                   tierBlockPolicy="ALL_TIER">
                <billingPeriod>MONTHLY</billingPeriod>
                <tiers>
                    <!-- Первые 10 000 вызовов — бесплатно -->
                    <tier>
                        <blocks>
                            <tieredBlock>
                                <unit>api-calls</unit>
                                <size>1</size>
                                <prices>
                                    <price>
                                        <currency>USD</currency>
                                        <value>0.00</value>
                                    </price>
                                </prices>
                                <max>10000</max>
                            </tieredBlock>
                        </blocks>
                    </tier>
                    <!-- 10 001 — 100 000: $0.001 за вызов -->
                    <tier>
                        <blocks>
                            <tieredBlock>
                                <unit>api-calls</unit>
                                <size>1</size>
                                <prices>
                                    <price>
                                        <currency>USD</currency>
                                        <value>0.001</value>
                                    </price>
                                </prices>
                                <max>100000</max>
                            </tieredBlock>
                        </blocks>
                    </tier>
                    <!-- 100 001+: $0.0005 за вызов -->
                    <tier>
                        <blocks>
                            <tieredBlock>
                                <unit>api-calls</unit>
                                <size>1</size>
                                <prices>
                                    <price>
                                        <currency>USD</currency>
                                        <value>0.0005</value>
                                    </price>
                                </prices>
                                <max>-1</max> <!-- безлимит -->
                            </tieredBlock>
                        </blocks>
                    </tier>
                </tiers>
            </usage>
        </usages>
    </finalPhase>
</plan>
```

### Отправка данных об использовании

```bash
# Запись использования API-вызовов за текущий период
curl -X POST \
  -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  -H "Content-Type: application/json" \
  -H "X-Killbill-CreatedBy: usage-tracker" \
  -d '{
    "subscriptionId": "{subscriptionId}",
    "trackingId": "2026-01-tracking",
    "unitUsageRecords": [
      {
        "unitType": "api-calls",
        "usageRecords": [
          {"recordDate": "2026-01-05", "amount": 3500},
          {"recordDate": "2026-01-10", "amount": 8200},
          {"recordDate": "2026-01-15", "amount": 12400},
          {"recordDate": "2026-01-20", "amount": 6800},
          {"recordDate": "2026-01-25", "amount": 9100}
        ]
      }
    ]
  }' \
  http://localhost:8080/1.0/kb/usages
```

### Расчёт для примера выше (ALL_TIER)

```
Всего вызовов: 40 000

Уровень 1: 10 000 × $0.00   =   $0.00
Уровень 2: 30 000 × $0.001  =  $30.00
                              ────────
Итого usage:                   $30.00
+ Базовая плата:               $49.00
                              ────────
Итого инвойс:                  $79.00
```

---

## 10. Мультитенантность

### Концепция

Kill Bill поддерживает полную мультитенантность — **один деплой** обслуживает множество изолированных бизнесов:

```
Kill Bill (один инстанс)
├── Tenant A (SaaS-компания)
│   ├── Свой каталог
│   ├── Свои плагины
│   ├── Свои overdue-правила
│   └── Изолированные данные
├── Tenant B (Маркетплейс)
│   ├── Свой каталог
│   ├── Свои плагины
│   └── ...
└── Tenant C (White-label)
    └── ...
```

### Создание тенанта

```bash
curl -X POST \
  -u admin:password \
  -H "Content-Type: application/json" \
  -H "X-Killbill-CreatedBy: admin" \
  -d '{
    "apiKey": "tenant-saas",
    "apiSecret": "secret123",
    "externalKey": "saas-company-inc"
  }' \
  http://localhost:8080/1.0/kb/tenants
```

### Работа с конкретным тенантом

Каждый API-запрос идентифицирует тенант через заголовки:

```bash
-H "X-Killbill-ApiKey: tenant-saas"
-H "X-Killbill-ApiSecret: secret123"
```

### Per-tenant конфигурация

Каждый тенант может иметь **собственные**:

| Конфигурация | Описание |
|-------------|----------|
| Каталог | Уникальные продукты, планы, цены |
| Overdue-конфиг | Свои правила dunning |
| Плагины | Разные платёжные шлюзы |
| Invoice-шаблоны | Брендированные инвойсы |
| Email-шаблоны | Свои email-уведомления |
| Свойства плагинов | Индивидуальные API-ключи шлюзов |

```bash
# Загрузка per-tenant свойств плагина
curl -X POST \
  -u admin:password \
  -H "X-Killbill-ApiKey: tenant-saas" \
  -H "X-Killbill-ApiSecret: secret123" \
  -H "X-Killbill-CreatedBy: admin" \
  -H "Content-Type: text/plain" \
  -d 'org.killbill.billing.plugin.stripe.apiKey=sk_live_xxx' \
  "http://localhost:8080/1.0/kb/tenants/uploadPluginConfig/killbill-stripe"
```

---

## 11. Безопасность: RBAC, аудит, PCI DSS

### Role-Based Access Control (RBAC)

Kill Bill использует **Apache Shiro** для авторизации с поддержкой LDAP, Active Directory, Okta.

```
Типы пользователей:
├── Multi-tenant Admin
│   ├── Создание тенантов
│   ├── Управление пользователями
│   └── Глобальная конфигурация
└── Per-tenant User
    ├── Операции в рамках своего тенанта
    └── Ограниченные права (роли)
```

### Создание пользователя с ролью

```bash
# Создание роли
curl -X POST \
  -u admin:password \
  -H "Content-Type: application/json" \
  -H "X-Killbill-CreatedBy: admin" \
  -d '{
    "role": "finance_read",
    "permissions": [
      "account:list",
      "invoice:list",
      "payment:list"
    ]
  }' \
  http://localhost:8080/1.0/kb/security/roles

# Создание пользователя с ролью
curl -X POST \
  -u admin:password \
  -H "Content-Type: application/json" \
  -H "X-Killbill-CreatedBy: admin" \
  -d '{
    "username": "finance-analyst",
    "password": "secure_password",
    "roles": ["finance_read"]
  }' \
  http://localhost:8080/1.0/kb/security/users
```

### Аудит

Kill Bill ведёт **полный аудит всех изменений** в системе:

- Кто (пользователь / API-ключ)
- Что (действие, старое/новое значение)
- Когда (timestamp)
- Откуда (IP, reason, comment)

```bash
# Получение аудит-лога для аккаунта
curl -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  "http://localhost:8080/1.0/kb/accounts/{accountId}/auditLogs"
```

### PCI DSS

Kill Bill предоставляет строительные блоки для PCI-совместимости:

| Механизм | Описание |
|----------|----------|
| **Токенизация** | Данные карт хранятся в платёжном шлюзе, Kill Bill оперирует токенами |
| **Шифрование** | Чувствительные данные шифруются at rest |
| **RBAC** | Гранулярный контроль доступа |
| **Audit Trail** | Полная история всех операций |
| **HTTPS** | Обязательное шифрование канала |

---

## 12. Плагины — расширение платформы

### Типы плагинов

```
Kill Bill Plugin Types
├── Payment Plugins
│   └── Интеграция с платёжными шлюзами (Stripe, Adyen...)
├── Invoice Plugins
│   └── Модификация items перед сохранением инвойса (налоги, скидки)
├── Catalog Plugins
│   └── Динамический каталог вместо XML (из БД, внешней системы)
├── Entitlement Plugins
│   └── Кастомная логика доступа
├── Payment Control Plugins
│   └── Фрод-детекция, маршрутизация, лимиты
├── Payment Routing Plugins
│   └── Умная маршрутизация между шлюзами
└── Notification Plugins
    └── Внешние уведомления (email, SMS, webhook)
```

### Языки разработки плагинов

| Язык | Описание |
|------|----------|
| **Java** | Нативная интеграция, полный доступ к API |
| **Ruby** | JRuby-плагины, удобный DSL |

### Пример: Invoice Plugin для налогов

Invoice Plugin вызывается **после** расчёта items, но **до** сохранения инвойса:

```java
public class TaxInvoicePlugin implements InvoicePluginApi {

    @Override
    public List<InvoiceItem> getAdditionalInvoiceItems(
            Invoice invoice,
            boolean isDryRun,
            Iterable<PluginProperty> properties,
            CallContext context) {

        List<InvoiceItem> taxItems = new ArrayList<>();

        for (InvoiceItem item : invoice.getInvoiceItems()) {
            if (item.getInvoiceItemType() == InvoiceItemType.RECURRING) {
                BigDecimal taxRate = getTaxRate(context.getAccountId());
                BigDecimal taxAmount = item.getAmount()
                    .multiply(taxRate)
                    .setScale(2, RoundingMode.HALF_UP);

                taxItems.add(new PluginInvoiceItem(
                    /* ... */
                    InvoiceItemType.TAX,
                    "Sales Tax (" + taxRate.multiply(new BigDecimal(100)) + "%)",
                    taxAmount,
                    item.getStartDate(),
                    item.getEndDate()
                ));
            }
        }
        return taxItems;
    }
}
```

### Пример: Catalog Plugin для динамических цен

```java
public class DynamicCatalogPlugin implements CatalogPluginApi {

    @Override
    public VersionedPluginCatalog getVersionedPluginCatalog(
            Iterable<PluginProperty> properties,
            TenantContext context) {
        // Получить каталог из внешней системы (CRM, ERP, БД)
        // Сформировать PluginCatalog на основе актуальных данных
        return buildCatalogFromExternalSource(context.getTenantId());
    }
}
```

### Установка плагина

```bash
# Установка плагина Stripe через kpm (Kill Bill Package Manager)
kpm install_java_plugin stripe \
  --destination=/var/tmp/bundles

# Или через API
curl -X POST \
  -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  -H "X-Killbill-CreatedBy: admin" \
  -H "Content-Type: application/json" \
  -d '{
    "pluginKey": "stripe",
    "pluginName": "killbill-stripe",
    "pluginType": "PAYMENT"
  }' \
  "http://localhost:8080/1.0/kb/nodesInfo"
```

---

## 13. REST API — программное управление

### Структура API

Kill Bill предоставляет полный REST API:

```
Base URL: http://localhost:8080/1.0/kb/

Ресурсы:
├── /accounts              — управление аккаунтами
├── /bundles               — группы подписок
├── /subscriptions         — подписки
├── /invoices              — инвойсы
├── /invoicePayments       — платежи по инвойсам
├── /payments              — прямые платежи
├── /paymentMethods        — платёжные методы
├── /catalog               — каталог
├── /overdue               — overdue-конфигурация
├── /usages                — данные об использовании
├── /tenants               — мультитенантность
├── /security              — пользователи и роли
├── /tagDefinitions        — определения тегов
├── /tags                  — теги
├── /customFields          — пользовательские поля
└── /nodesInfo             — информация о кластере
```

### Клиентские библиотеки

| Язык | Пакет |
|------|-------|
| **Java** | `killbill-client-java` |
| **Ruby** | `killbill-client` (gem) |
| **PHP** | `killbill/killbill-client-php` |
| **Python** | `killbill` (pip) |
| **Node.js** | `killbill` (npm) |

### Пример: полный цикл на Python

```python
import killbill

# Настройка клиента
configuration = killbill.Configuration()
configuration.host = "http://localhost:8080"
configuration.username = "admin"
configuration.password = "password"
configuration.api_key["X-Killbill-ApiKey"] = "bob"
configuration.api_key["X-Killbill-ApiSecret"] = "lazar"

# API-клиенты
account_api = killbill.AccountApi(killbill.ApiClient(configuration))
subscription_api = killbill.SubscriptionApi(killbill.ApiClient(configuration))
invoice_api = killbill.InvoiceApi(killbill.ApiClient(configuration))

# 1. Создание аккаунта
account = killbill.Account(
    name="Мария Иванова",
    email="maria@example.com",
    currency="USD",
    time_zone="Europe/Moscow"
)
created_account = account_api.create_account(
    body=account,
    x_killbill_created_by="python-app"
)

account_id = created_account  # ID из заголовка Location

# 2. Добавление платёжного метода
pm = killbill.PaymentMethod(
    account_id=account_id,
    plugin_name="__EXTERNAL_PAYMENT__",
    is_default=True
)
account_api.create_payment_method(
    account_id=account_id,
    body=pm,
    x_killbill_created_by="python-app"
)

# 3. Создание подписки
subscription = killbill.Subscription(
    account_id=account_id,
    plan_name="professional-annual"
)
subscription_api.create_subscription(
    body=subscription,
    x_killbill_created_by="python-app"
)

# 4. Получение инвойсов
invoices = account_api.get_invoices_for_account(
    account_id=account_id
)
for inv in invoices:
    print(f"Invoice #{inv.invoice_number}: "
          f"${inv.amount} ({inv.status})")
```

### Webhooks — получение событий

Kill Bill отправляет HTTP-уведомления о событиях в реальном времени:

```bash
# Регистрация webhook-эндпоинта
curl -X POST \
  -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  -H "Content-Type: application/json" \
  -H "X-Killbill-CreatedBy: admin" \
  -d '"https://your-app.com/killbill/webhook"' \
  "http://localhost:8080/1.0/kb/tenants/registerNotificationCallback"
```

Типы событий:

| Событие | Описание |
|---------|----------|
| `ACCOUNT_CREATION` | Создан новый аккаунт |
| `SUBSCRIPTION_CREATION` | Создана подписка |
| `SUBSCRIPTION_PHASE` | Смена фазы подписки (trial → paid) |
| `SUBSCRIPTION_CHANGE` | Смена тарифного плана |
| `SUBSCRIPTION_CANCEL` | Отмена подписки |
| `INVOICE_CREATION` | Создан инвойс |
| `INVOICE_PAYMENT_SUCCESS` | Успешный платёж |
| `INVOICE_PAYMENT_FAILED` | Неуспешный платёж |
| `PAYMENT_SUCCESS` | Платёж успешен |
| `PAYMENT_FAILED` | Платёж неуспешен |
| `OVERDUE_CHANGE` | Изменение overdue-состояния |

---

## 14. Аналитика и отчётность

### Analytics Plugin

Kill Bill предоставляет аналитический плагин с предопределёнными представлениями и возможностью создания кастомных:

```bash
# Установка аналитического плагина
kpm install_java_plugin analytics \
  --destination=/var/tmp/bundles
```

### Предопределённые отчёты

| Отчёт | Описание |
|-------|----------|
| **MRR** (Monthly Recurring Revenue) | Ежемесячный повторяющийся доход |
| **ARR** (Annual Recurring Revenue) | Годовой повторяющийся доход |
| **Churn Rate** | Уровень оттока клиентов |
| **Accounts Receivable Aging** | Сроки дебиторской задолженности |
| **Revenue by Product** | Выручка по продуктам |
| **Payment Success Rate** | Процент успешных платежей |
| **Subscription Growth** | Рост числа подписок |

### Кастомные SQL-отчёты

```bash
# Создание кастомного отчёта
curl -X POST \
  -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  -H "Content-Type: application/json" \
  -H "X-Killbill-CreatedBy: admin" \
  -d '{
    "reportName": "revenue_by_plan",
    "reportPrettyName": "Revenue by Plan",
    "sourceTableName": "v_revenue_by_plan",
    "refreshProcedureName": "refresh_revenue_by_plan",
    "refreshFrequency": "DAILY"
  }' \
  http://localhost:8080/plugins/killbill-analytics/reports
```

### Интеграция с внешними системами

```
Kill Bill → Analytics Plugin → SQL Views
                                  │
                    ┌─────────────┼─────────────┐
                    ▼             ▼             ▼
               Grafana        Metabase       Custom
               Dashboard     Reports        BI Tool
```

---

## 15. Продвинутые сценарии

### 15.1 Prepaid-кредитная модель

```bash
# Начисление кредита на аккаунт (prepaid)
curl -X POST \
  -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  -H "Content-Type: application/json" \
  -H "X-Killbill-CreatedBy: tutorial" \
  -d '{
    "accountId": "{accountId}",
    "creditAmount": 500.00,
    "description": "Prepaid credit top-up"
  }' \
  http://localhost:8080/1.0/kb/credits
```

Кредит автоматически применяется к следующим инвойсам.

### 15.2 Pricing Override — индивидуальные цены

```bash
# Создание подписки с переопределённой ценой
curl -X POST \
  -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  -H "Content-Type: application/json" \
  -H "X-Killbill-CreatedBy: sales-team" \
  -d '{
    "accountId": "{accountId}",
    "planName": "enterprise-monthly",
    "priceOverrides": [
      {
        "phaseName": "enterprise-monthly-evergreen",
        "phaseType": "EVERGREEN",
        "recurringPrice": 249.00
      }
    ]
  }' \
  http://localhost:8080/1.0/kb/subscriptions
```

### 15.3 Тегирование и Custom Fields

```bash
# Создание пользовательского определения тега
curl -X POST \
  -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  -H "Content-Type: application/json" \
  -H "X-Killbill-CreatedBy: admin" \
  -d '{
    "name": "VIP_CUSTOMER",
    "description": "Customer with VIP status",
    "applicableObjectTypes": ["ACCOUNT"]
  }' \
  http://localhost:8080/1.0/kb/tagDefinitions

# Добавление custom field к аккаунту
curl -X POST \
  -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  -H "Content-Type: application/json" \
  -H "X-Killbill-CreatedBy: admin" \
  -d '[{
    "objectType": "ACCOUNT",
    "name": "salesforce_id",
    "value": "003xxxxxxxxxxxx"
  }]' \
  "http://localhost:8080/1.0/kb/accounts/{accountId}/customFields"
```

### 15.4 Системные теги Kill Bill

| Tag ID | Имя | Описание |
|--------|-----|----------|
| `00000000-...-000000000001` | `AUTO_PAY_OFF` | Отключить автоплатёж |
| `00000000-...-000000000002` | `AUTO_INVOICING_OFF` | Отключить автогенерацию инвойсов |
| `00000000-...-000000000003` | `OVERDUE_ENFORCEMENT_OFF` | Отключить dunning |
| `00000000-...-000000000004` | `WRITTEN_OFF` | Списание долга |
| `00000000-...-000000000005` | `MANUAL_PAY` | Ручная оплата |
| `00000000-...-000000000006` | `TEST` | Тестовый аккаунт |
| `00000000-...-000000000007` | `PARTNER` | Партнёрский аккаунт |
| `00000000-...-000000000008` | `AUTO_INVOICING_DRAFT` | Инвойсы в режиме draft |
| `00000000-...-000000000009` | `AUTO_INVOICING_REUSE_DRAFT` | Переиспользование draft-инвойсов |

### 15.5 Миграция данных из другой системы

Kill Bill поддерживает миграцию подписок:

```bash
# Миграция существующей подписки с указанием Bill Cycle Day
curl -X POST \
  -u admin:password \
  -H "X-Killbill-ApiKey: bob" \
  -H "X-Killbill-ApiSecret: lazar" \
  -H "Content-Type: application/json" \
  -H "X-Killbill-CreatedBy: migration" \
  -d '{
    "accountId": "{accountId}",
    "planName": "professional-annual",
    "billCycleDayLocal": 15,
    "entitlementDate": "2025-06-15",
    "billingDate": "2025-06-15"
  }' \
  http://localhost:8080/1.0/kb/subscriptions?migrated=true
```

---

## 16. Продакшн-деплой и масштабирование

### Архитектура продакшена

```
                   ┌─────────────┐
                   │  Load       │
                   │  Balancer   │
                   └──────┬──────┘
                          │
              ┌───────────┼───────────┐
              ▼           ▼           ▼
        ┌──────────┐ ┌──────────┐ ┌──────────┐
        │ Kill Bill│ │ Kill Bill│ │ Kill Bill│
        │ Node 1   │ │ Node 2   │ │ Node 3   │
        │(stateless│ │(stateless│ │(stateless│
        └────┬─────┘ └────┬─────┘ └────┬─────┘
             │            │            │
             └────────────┼────────────┘
                          │
              ┌───────────┼───────────┐
              ▼                       ▼
        ┌──────────┐           ┌──────────┐
        │  MySQL   │           │  Redis   │
        │ Primary  │           │ (cache)  │
        │  +       │           └──────────┘
        │ Replicas │
        └──────────┘
```

### Ключевые конфигурации продакшена

```properties
# killbill.properties

# База данных
org.killbill.dao.url=jdbc:mysql://db-primary:3306/killbill
org.killbill.dao.user=killbill
org.killbill.dao.password=<encrypted>
org.killbill.dao.minIdle=10
org.killbill.dao.maxActive=50

# Каталог и плагины
org.killbill.osgi.bundle.install.dir=/var/lib/killbill/bundles

# Ретраи платежей
org.killbill.payment.retry.days=8,8,8

# Безопасность инвойсинга
org.killbill.invoice.maxDailyNumberOfItemsSafetyBound=15

# Уведомления
org.killbill.billing.server.notifications.retries=15m,30m,2h,12h,1d
```

### Мониторинг

Kill Bill предоставляет:
- **Health-check endpoint**: `/1.0/healthcheck`
- **Metrics endpoint**: `/1.0/kb/nodesInfo`
- **JMX**: стандартные JVM-метрики
- **Интеграция** с ELK/TIG стеками (docker-compose рецепты в killbill-cloud)

### Рекомендации для продакшена

| Аспект | Рекомендация |
|--------|-------------|
| **БД** | MySQL 8+ или PostgreSQL 12+ с репликацией |
| **JVM** | Java 11+, heap 2-4 GB |
| **Ноды** | Минимум 2 stateless-ноды за балансировщиком |
| **Бэкапы** | Ежедневный бэкап БД + point-in-time recovery |
| **Мониторинг** | Prometheus + Grafana для метрик, ELK для логов |
| **Безопасность** | HTTPS, RBAC, Network policies |

---

## 17. Реальные кейсы использования

### SaaS-платформа

```
Каталог:
├── Free (бесплатный, 14-дневный TRIAL → заморозка)
├── Starter ($29/мес, TRIAL → EVERGREEN)
├── Team ($99/мес за 5 пользователей)
├── Business ($299/мес, DISCOUNT 3 мес → EVERGREEN)
└── Enterprise (custom pricing через Pricing Override)

Плагины:
├── Stripe (для карт)
├── Invoice Plugin (Sales Tax через Avalara)
└── Custom Notification Plugin (email через SendGrid)
```

### Marketplace / White-label

```
Мультитенантность:
├── Tenant "Reseller A" → свой каталог, свой Stripe-аккаунт
├── Tenant "Reseller B" → свой каталог, свой Adyen-аккаунт
└── Tenant "Reseller C" → свой каталог, свой PayPal-аккаунт

Каждый реселлер:
├── Уникальный брендинг (шаблоны инвойсов)
├── Свои цены
├── Свои dunning-правила
└── Изолированные данные клиентов
```

### AI / API-платформа (usage-based)

```
Каталог:
├── Developer Free ($0 + 1000 токенов бесплатно)
├── Developer Pro ($49 + usage IN_ARREAR)
│   └── Tiers: 0-100K → $0.001, 100K-1M → $0.0008, 1M+ → $0.0005
└── Enterprise ($999 + negotiated rates via Pricing Override)

Отслеживание usage:
├── API Gateway → записывает вызовы → Kill Bill Usage API
└── Ежемесячный инвойс: base + usage items
```

### Телеком (prepaid + postpaid)

```
Prepaid:
├── Пополнение кредита через Credits API
├── Usage-tracking минут/SMS/данных
└── Автоматическое списание с кредитного баланса

Postpaid:
├── Базовый тариф (RECURRING)
├── Превышение пакета (USAGE IN_ARREAR)
└── Dunning при неоплате
```

---

## Полезные ссылки

| Ресурс | URL |
|--------|-----|
| Официальный сайт | https://killbill.io |
| Документация | https://docs.killbill.io |
| API Reference | https://killbill.github.io/slate/ |
| GitHub (core) | https://github.com/killbill/killbill |
| GitHub (cloud/docker) | https://github.com/killbill/killbill-cloud |
| Blog | https://blog.killbill.io |

---

> **Итого**: Kill Bill покрывает весь спектр биллинговых задач — от простой ежемесячной подписки до сложных гибридных моделей с usage-компонентами, мультитенантностью и каскадным dunning. Модульная архитектура и OSGI-плагины позволяют расширять систему без форка ядра, а полный контроль над данными и исходным кодом делают Kill Bill оптимальным выбором для организаций, которым важна data sovereignty.
