import asyncio
import json
import uuid
from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_async_session
from app.models.obligation import Category, Status
from app.schemas.obligation import ObligationCreate, ObligationResponse, PaymentRead, UpcomingResponse
from app.services.obligation import ObligationService

router = APIRouter(prefix="/obligations", tags=["obligations"])

_event_queues: list[asyncio.Queue[str]] = []


def _get_service(session: AsyncSession = Depends(get_async_session)) -> ObligationService:
    return ObligationService(session)


@router.post("", response_model=ObligationResponse, status_code=201)
async def create_obligation(
    data: ObligationCreate,
    service: ObligationService = Depends(_get_service),
) -> ObligationResponse:
    return await service.create_obligation(data)


@router.get("", response_model=list)
async def list_obligations(
    category: Annotated[Category | None, Query()] = None,
    status: Annotated[Status | None, Query()] = None,
    service: ObligationService = Depends(_get_service),
):
    return await service.list_obligations(category=category, status=status)


@router.get("/upcoming", response_model=UpcomingResponse)
async def get_upcoming(
    days: Annotated[int, Query(ge=1, le=365)] = 7,
    service: ObligationService = Depends(_get_service),
) -> UpcomingResponse:
    return await service.get_upcoming(days=days)


@router.post("/{obligation_id}/pay", response_model=PaymentRead)
async def pay_obligation(
    obligation_id: uuid.UUID,
    service: ObligationService = Depends(_get_service),
) -> PaymentRead:
    try:
        return await service.pay(obligation_id)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.delete("/{obligation_id}", status_code=204)
async def delete_obligation(
    obligation_id: uuid.UUID,
    service: ObligationService = Depends(_get_service),
) -> None:
    try:
        await service.delete(obligation_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

    event = json.dumps({"event": "obligation_deleted", "id": str(obligation_id)})
    for queue in _event_queues:
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            pass


@router.get("/events")
async def sse_events():
    queue: asyncio.Queue[str] = asyncio.Queue(maxsize=100)
    _event_queues.append(queue)

    async def event_stream() -> AsyncGenerator[str, None]:
        try:
            while True:
                try:
                    data = await asyncio.wait_for(queue.get(), timeout=30)
                    yield f"data: {data}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            _event_queues.remove(queue)

    return StreamingResponse(event_stream(), media_type="text/event-stream")
