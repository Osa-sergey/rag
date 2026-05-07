# acl

Модуль контроля доступа — ядро политики безопасности системы.

## Назначение

Определяет **кто** может делать **что** с **каким ресурсом** и **почему**. Интегрирован во все слои: от чтения файла в vault до выдачи RAG-ответа агентом.

## Принципы

1. **Deny wins** — при конфликте разрешающих и запрещающих правил запрет побеждает
2. **Производные данные не виднее исходных** — chunk/embedding/summary наследуют ACL источника
3. **Явное优于неявное** — каждое решение логируется как PolicyDecision
4. **Приоритет правил**: глобальные (0-100) → inline frontmatter (200) → гранты (250)
5. **Keycloak отвечает за человека, acl отвечает за ресурс**

## Модели

### Permission (битовые флаги)

```python
class Permission(IntFlag):
    READ    = 1
    WRITE   = 2
    DELETE  = 4
    CREATE  = 8
    PROCESS = 16    # обработка пайплайном (RAPTOR, chunking)
    EMBED   = 32    # создание embeddings
    SHARE   = 64    # передача агенту
    ALL     = READ | WRITE | DELETE | CREATE | PROCESS | EMBED | SHARE
```

### AccessRule

```python
class AccessRule(BaseModel):
    pattern: str              # glob: "daily/*.md", "secrets/**"
    roles: list[str] = []
    users: list[str] = []
    permissions: Permission
    deny: bool = False
    priority: int = 0
    purpose: list[str] = []   # допустимые цели: user_answer, knowledge_update, ...
```

### AclPolicy

```python
class AclPolicy(BaseModel):
    default_deny: bool = True
    roles: dict[str, list[str]] = {}    # role → [user_ids]
    rules: list[AccessRule] = []
    inline_rules: dict[str, list[AccessRule]] = {}  # path → rules from frontmatter
```

## Компоненты

| Компонент | Назначение |
|-----------|-----------|
| `RuleResolver` | Вычисляет победившее правило для каждого бита прав |
| `VaultGatekeeper` | Фасад: can_read, can_write, filter_readable |
| `GrantStore` | Система запросов доступа с TTL и approval flow |
| `AclInheritance` | Вычисление унаследованных прав для derived artifacts |
| `PolicyDecisionPort` | Порт (ABC) для интеграции с common |

## Приоритеты правил

```
Глобальные правила   → priority: 0-100
Inline frontmatter   → priority: 200
Гранты (approved)    → priority: 250
```

При равном приоритете: deny побеждает allow.

## Grant flow

```
Пользователь → create_request() → PENDING
                                      ↓
                    Владелец → approve() → APPROVED → AccessGrant (active)
                             → deny()    → DENIED
                             → revoke()  → REVOKED
                                                       ↓ (через TTL)
                                                    EXPIRED
```

## ACL Inheritance

Когда пайплайн создаёт производный артефакт (chunk, embedding, summary, concept), его видимость вычисляется из источников:

```python
def compute_inherited_acl(source_refs: list[SourceRef]) -> InheritedAcl:
    # 1. Собрать ACL-метки всех источников
    # 2. Взять пересечение (пересечение — самый строгий)
    # 3. Если хоть один источник "confidential" → артефакт "confidential"
    # 4. Записать inherited_acl_labels в DerivedArtifact
```

## Структура

```
acl/
  __init__.py
  models.py            # Permission, AccessRule, AclPolicy, InheritedAcl
  resolver.py          # RuleResolver — ядро вычисления прав
  gatekeeper.py        # VaultGatekeeper — фасад
  grants.py            # GrantStore — запросы доступа
  inheritance.py       # AclInheritance — наследование для derived artifacts
  frontmatter.py       # Парсер inline ACL из markdown frontmatter
  loader.py            # YAML → AclPolicy
  ports.py             # PolicyDecisionPort ABC (реэкспорт из common/ports)
```

## Связь с common

- Использует `PrincipalContext` из `common.contracts.identity`
- Использует `PolicyRequest` / `PolicyDecision` из `common.contracts.policy`
- Реализует `PolicyDecisionPort` из `common.ports.policy_decision`
- Возвращает `AuditEvent` через `AuditSinkPort`
