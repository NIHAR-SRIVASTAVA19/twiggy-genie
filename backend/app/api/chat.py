"""Genie over server-sent events."""

import json
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agent.llm import ChatModel, get_model
from app.agent.runner import ChatState, Turn, run_turn
from app.agent.toolbox import Toolbox, open_toolbox
from app.api.deps import TokenDep
from app.config import get_settings
from app.db import session_scope
from app.domain.accounts import profile_view
from app.domain.errors import DomainError
from app.domain.memory import usual_orders
from app.models import Conversation, User
from app.schemas import ProfileView
from app.security import RateLimiter, issue_token, user_from_token

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")
_chat_limit = RateLimiter(limit=30, window_seconds=60)

ToolboxOpener = Callable[[str], AbstractAsyncContextManager[Toolbox]]


class ChatBody(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = Field(default=None, max_length=60)
    confirmation_id: str | None = Field(
        default=None,
        max_length=60,
        description="Sent by the Confirm button to say yes to one specific preview",
    )


class _Context(BaseModel):
    conversation_id: str
    profile: ProfileView
    usuals: list[str]
    messages: list[dict[str, Any]]
    pending_confirmation_id: str | None
    order_starts_at: int
    mcp_token: str


def get_toolbox_opener() -> ToolboxOpener:
    return lambda token: open_toolbox(get_settings().resolved_mcp_url, token)


def _load(token: str, conversation_id: str | None) -> _Context:
    with session_scope() as session:
        user: User | None = user_from_token(session, token)
        if user is None:
            raise DomainError("NOT_AUTHENTICATED", "Log in to continue.", status=401)
        _chat_limit.check(user.id)
        if conversation_id:
            conversation = session.get(Conversation, conversation_id)
            if conversation is None or conversation.user_id != user.id:
                raise DomainError("CONVERSATION_NOT_FOUND", "No such conversation for this user.", status=404)
        else:
            conversation = Conversation(user_id=user.id, messages=[])
            session.add(conversation)
            session.flush()
        return _Context(
            conversation_id=conversation.id,
            profile=profile_view(user),
            usuals=usual_orders(session, user),
            messages=conversation.messages,
            pending_confirmation_id=conversation.pending_confirmation_id,
            order_starts_at=conversation.order_starts_at,
            mcp_token=issue_token(user, timedelta(minutes=15)),
        )


def _save(conversation_id: str, state: ChatState) -> None:
    with session_scope() as session:
        conversation = session.get_one(Conversation, conversation_id)
        conversation.messages = list(state.messages)
        conversation.pending_confirmation_id = state.pending_confirmation_id
        conversation.order_starts_at = state.order_starts_at


def _sse(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


@router.post("/chat")
async def chat(
    body: ChatBody,
    token: TokenDep,
    model: Annotated[ChatModel | None, Depends(get_model)],
    open_tools: Annotated[ToolboxOpener, Depends(get_toolbox_opener)],
) -> StreamingResponse:
    context = await run_in_threadpool(_load, token, body.conversation_id)
    if model is None:
        raise DomainError("LLM_NOT_CONFIGURED", "Genie needs LLM_API_KEY and LLM_MODEL to be set.", status=503)

    async def stream() -> AsyncIterator[str]:
        state = ChatState(list(context.messages), context.pending_confirmation_id, context.order_starts_at)
        yield _sse({"type": "start", "conversation_id": context.conversation_id})
        try:
            async with open_tools(context.mcp_token) as toolbox:
                turn = Turn(context.profile, context.usuals, state, toolbox, model)
                async for event in run_turn(turn, body.message, body.confirmation_id):
                    yield _sse(event)
            await run_in_threadpool(_save, context.conversation_id, state)
            yield _sse({"type": "done"})
        except Exception:
            logger.exception("Chat turn failed")
            # Keep the user's words: they may hold an allergy or a limit that must still apply on the next try.
            said = [*context.messages, {"role": "user", "content": body.message}]
            await run_in_threadpool(_save, context.conversation_id, ChatState(said, None, context.order_starts_at))
            yield _sse({"type": "error", "message": "Genie hit a problem reaching the model. Please try again."})

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
