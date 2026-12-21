import asyncio
import json
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlmodel import Session

from app.auth import get_current_user
from app.database import engine, get_session
from app.models import User
from app.routers.auth import serialize_user
from app.agent.genie import run_genie_turn
from app.services import commerce as svc

router = APIRouter(prefix="/api", tags=["chat"])


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    token: str
    messages: list[ChatMessage]


@router.post("/chat")
async def chat_stream(payload: ChatRequest, user: User = Depends(get_current_user)):
    async def event_generator():
        async for event in run_genie_turn(
            token=payload.token,
            messages=[m.model_dump() for m in payload.messages],
            user_profile=serialize_user(user),
        ):
            yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/orders/{order_id}/stream")
async def stream_order_status(order_id: str, user: User = Depends(get_current_user)):
    async def status_generator():
        last_status = None
        for _ in range(40):
            with Session(engine) as session:
                try:
                    order = svc.track_order(session, user, order_id)
                except ValueError:
                    yield f"data: {json.dumps({'error': 'Order not found'})}\n\n"
                    return
            if order["status"] != last_status:
                last_status = order["status"]
                yield f"data: {json.dumps(order)}\n\n"
            if order["status"] in {"DELIVERED", "CANCELLED"}:
                return
            await asyncio.sleep(3)

    return StreamingResponse(status_generator(), media_type="text/event-stream")