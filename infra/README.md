# infra

Инфраструктура для локальной разработки — Docker Compose конфигурации для запуска всех зависимостей.

## Сервисы

| Сервис | Назначение | Порты |
|--------|-----------|-------|
| `qdrant` | Vector store — embeddings чанков, концептов | 6333 (REST), 6334 (gRPC) |
| `neo4j` | Graph store — статьи, концепты, связи | 7474 (Browser), 7687 (Bolt) |
| `postgres` | Реляционная БД — аудит, гранты, lineage | 5432 |
| `pgadmin` | Web-клиент для Postgres | 5050 |
| `mongo` | Document store | 27017 |
| `mongo-express` | Web-клиент для Mongo | 8081 |

## Быстрый старт

```bash
# Минимальный набор для разработки (stores only)
docker compose -f docker-compose.dev.yml up -d

# Полный стек
docker compose up -d
```

## Данные по умолчанию

| Сервис | Пользователь | Пароль | БД / примечание |
|--------|-------------|--------|-----------------|
| Neo4j | `neo4j` | `rag_password` | Browser: http://localhost:7474 |
| Qdrant | — | — | Dashboard: http://localhost:6333/dashboard |
| Postgres | `rag` | `rag_password` | БД: `rag` |
| pgAdmin | `admin@rag.dev` | `admin` | http://localhost:5050 |
| Mongo | `rag` | `rag_password` | БД: `rag` |
| Mongo Express | — | — | http://localhost:8081 |

## Структура

```
infra/
  docker-compose.yml           # Полный стек
  docker-compose.dev.yml       # Минимальный набор (neo4j + qdrant)
  .env.example                 # Переменные окружения
  neo4j/
    init.cypher                 # Начальные индексы и констрейнты
  postgres/
    init.sql                    # Схемы для аудита, lineage
```
