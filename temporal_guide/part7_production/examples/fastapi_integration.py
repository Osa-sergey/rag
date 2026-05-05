"""FastAPI + Temporal: тонкий API-слой поверх workflow.

Запуск (нужны живой Temporal и worker, см. part2_temporal_intro):

    pip install fastapi uvicorn temporalio
    uvicorn temporal_guide.part7_production.examples.fastapi_integration:app --reload
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from temporalio.client import Client, WorkflowExecutionStatus
from temporalio.service import RPCError

from temporal_guide.part2_temporal_intro.examples.hello.workflows import GreetingWorkflow

TASK_QUEUE = "fastapi-temporal-tq"


class GreetingRequest(BaseModel):
    name: str


_client: Client | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _client
    _client = await Client.connect("localhost:7233")
    yield
    _client = None


app = FastAPI(lifespan=lifespan)


def _require_client() -> Client:
    if _client is None:
        raise HTTPException(status_code=503, detail="temporal client not ready")
    return _client


@app.post("/greetings", status_code=202)
async def create_greeting(req: GreetingRequest) -> dict:
    client = _require_client()
    handle = await client.start_workflow(
        GreetingWorkflow.run,
        req.name,
        id=f"greet-{req.name}",
        task_queue=TASK_QUEUE,
        execution_timeout=timedelta(minutes=1),
    )
    return {"workflow_id": handle.id, "run_id": handle.result_run_id}


@app.get("/greetings/{wf_id}")
async def get_greeting(wf_id: str) -> dict:
    client = _require_client()
    handle = client.get_workflow_handle(wf_id)
    try:
        desc = await handle.describe()
    except RPCError:
        raise HTTPException(status_code=404, detail="workflow not found")

    payload: dict[str, object] = {"status": desc.status.name}
    if desc.status == WorkflowExecutionStatus.COMPLETED:
        payload["result"] = await handle.result()
    return payload
