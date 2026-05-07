# ui

Web-интерфейс платформы: DAG Builder для сборки пайплайнов и Knowledge Base для работы с графом знаний.

## Приложения

| Приложение | Назначение |
|-----------|-----------|
| `dag_builder` | Визуальный редактор пайплайнов — drag-and-drop сборка графа из steps, настройка конфигурации, запуск, мониторинг |
| `knowledge_base` | Просмотр и поиск по knowledge graph — статьи, концепты, связи, lineage, ACL |

## Технологии

- pnpm monorepo
- Next.js
- Tailwind CSS
- Storybook

## Связь с бэкендом

UI общается с бэкендом через API, который:

- Валидирует Pipeline YAML
- Запускает dry-run / run
- Отдаёт статус выполнения
- Отдаёт данные knowledge graph (статьи, концепты, связи)
- Проверяет ACL через PolicyDecisionPort

## Структура

```
ui/
  package.json
  pnpm-workspace.yaml
  apps/
    dag_builder/       # DAG Builder
    knowledge_base/    # Knowledge Base
  packages/
    shared/            # Общие компоненты и утилиты
```
