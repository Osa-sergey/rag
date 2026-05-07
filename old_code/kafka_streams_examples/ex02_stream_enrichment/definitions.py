"""
Example 02 — Stream-Table Join: Event Enrichment.

Демонстрирует:
  - app.Table() как KTable — stateful lookup
  - Обогащение событий данными из Table
  - Routing обогащённых событий в разные топики

Сценарий: Pipeline Request Enrichment
  1. Событие: user запросил pipeline
  2. JOIN с user_profiles (Table): добавляем роль, предпочтения
  3. ACL check: если нет прав → в rejected topic
  4. Если есть → в enriched topic → pipeline trigger

Ключевая идея:
  Table = materialized view (KTable в Kafka Streams).
  Обновляется через отдельный topic, доступна для lookup.
"""

from __future__ import annotations

import faust


# =========================================================================
# App
# =========================================================================

app = faust.App(
    "stream-enrichment",
    broker="kafka://localhost:9092",
    store="memory://",
)


# =========================================================================
# Models
# =========================================================================

class UserProfile(faust.Record):
    """Профиль пользователя (KTable entry)."""
    user_id: str
    name: str = ""
    role: str = "viewer"  # viewer | editor | admin
    preferences: dict = {}


class PipelineRequest(faust.Record):
    """Запрос на запуск pipeline."""
    request_id: str
    user_id: str
    pipeline_name: str
    params: dict = {}


class EnrichedRequest(faust.Record):
    """Обогащённый запрос (после JOIN)."""
    request_id: str
    user_id: str
    user_name: str
    user_role: str
    pipeline_name: str
    params: dict = {}
    acl_ok: bool = False


# =========================================================================
# Topics
# =========================================================================

profiles_topic = app.topic("user.profiles", value_type=UserProfile)
requests_topic = app.topic("pipeline.requests", value_type=PipelineRequest)
enriched_topic = app.topic("pipeline.enriched", value_type=EnrichedRequest)
rejected_topic = app.topic("pipeline.rejected", value_type=EnrichedRequest)


# =========================================================================
# Tables (KTable analog)
# =========================================================================

# User profiles table — updated via profiles_topic
user_profiles = app.Table("user-profiles", default=UserProfile)

# ACL: какие роли могут запускать какие пайплайны
PIPELINE_ACL = {
    "read_knowledge_graph": {"viewer", "editor", "admin"},
    "update_knowledge_graph": {"editor", "admin"},
    "delete_entities": {"admin"},
    "get_recommendations": {"viewer", "editor", "admin"},
    "manage_users": {"admin"},
}


# =========================================================================
# Agents
# =========================================================================

@app.agent(profiles_topic)
async def update_profiles(stream):
    """
    Обновление таблицы профилей.

    Каждое событие в profiles_topic → обновление KTable.
    Downstream agents видят актуальные данные.
    """
    async for profile in stream:
        user_profiles[profile.user_id] = profile


@app.agent(requests_topic)
async def enrich_and_route(stream):
    """
    Stream-Table JOIN: обогащение + ACL routing.

    1. Lookup user в Table
    2. Добавляем role, name
    3. Проверяем ACL
    4. Route: enriched → ok | rejected → deny
    """
    async for request in stream:
        # Lookup в Table (O(1), in-memory)
        profile = user_profiles.get(request.user_id)

        if profile is None:
            # Unknown user → reject
            enriched = EnrichedRequest(
                request_id=request.request_id,
                user_id=request.user_id,
                user_name="unknown",
                user_role="none",
                pipeline_name=request.pipeline_name,
                params=request.params,
                acl_ok=False,
            )
            await rejected_topic.send(value=enriched)
            continue

        # ACL check
        allowed_roles = PIPELINE_ACL.get(request.pipeline_name, set())
        acl_ok = profile.role in allowed_roles

        enriched = EnrichedRequest(
            request_id=request.request_id,
            user_id=request.user_id,
            user_name=profile.name,
            user_role=profile.role,
            pipeline_name=request.pipeline_name,
            params=request.params,
            acl_ok=acl_ok,
        )

        if acl_ok:
            await enriched_topic.send(value=enriched)
        else:
            await rejected_topic.send(value=enriched)
