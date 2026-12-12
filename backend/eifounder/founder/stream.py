import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, suppress
from time import monotonic
from uuid import UUID

from anyio import CancelScope
from fastapi.responses import StreamingResponse
from openai import AsyncOpenAI
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from ..config import settings
from ..db import SessionLocal
from ..models import Business
from ..release.pilot import pilot_active
from ..security import now
from ..usage import estimate
from .engine import OPENAI_BASE_URL, Completion, Delta, OpenAIProvider, TestProvider
from .models import Generation, Message
from .runs import MAX_OUTPUT_BYTES, Admission, persist_candidates


def frame(event: str, **data) -> bytes:
    return (json.dumps({"event": event, **data}, ensure_ascii=True) + "\n").encode("ascii")


def checkpoint(run_id: UUID, content: str) -> bool:
    with SessionLocal.begin() as db:
        run, archived = db.execute(
            select(Generation, Business.archived_at)
            .join(Business, Business.id == Generation.business_id)
            .where(Generation.id == run_id)
        ).one()
        if run.status != "running" or run.cancel_requested or archived:
            return False
        message = db.get(Message, run.assistant_message_id)
        if message.content != content:
            message.content = content
        return True


def finalize(
    admission: Admission,
    state: str,
    code: str | None,
    content: str,
    completion: Completion | None = None,
) -> tuple[str, str | None]:
    with SessionLocal.begin() as db:
        run = db.get(Generation, admission.run_id, with_for_update=True)
        if run is None:
            return "interrupted", "generation_interrupted"
        if run.status != "running":
            return run.status, run.error_code
        business = db.get(Business, run.business_id)
        if run.cancel_requested or not business or business.archived_at:
            state, code = "interrupted", "generation_interrupted"
        run.status, run.error_code, run.finished_at = state, code, now()
        message = db.get(Message, run.assistant_message_id)
        message.status = state
        if len(content) >= len(message.content):
            message.content = content
        if completion and completion.usage:
            usage = completion.usage
            run.provider_id = usage.provider_id[:160]
            run.input_tokens = usage.input_tokens
            run.output_tokens = usage.output_tokens
            run.cached_tokens = usage.cached_tokens
            if usage.input_tokens is not None and usage.output_tokens is not None:
                run.estimated_microusd = estimate(
                    usage.input_tokens,
                    usage.output_tokens,
                    run.input_price,
                    run.output_price,
                )
        if state == "completed" and completion and admission.prepared:
            persist_candidates(db, run, admission.prepared, completion)
        return state, code


async def stream(admission: Admission) -> AsyncIterator[bytes]:
    content = ""
    output_bytes = 0
    completion = None
    state, code = "interrupted", "generation_interrupted"
    if admission.prepared is None:
        yield frame("start", **admission.payload())
        yield frame("replay", status=admission.status)
        return

    deadline = monotonic() + settings.founder_timeout_seconds
    next_event = None
    async with AsyncExitStack() as resources:
        try:
            yield frame("start", **admission.payload())
            if admission.pilot and not pilot_active():
                yield frame("error", status="interrupted", code="generation_interrupted")
                return
            if admission.selection.mode == "openai":
                client = await resources.enter_async_context(
                    AsyncOpenAI(
                        api_key=settings.openai_api_key.get_secret_value(),
                        base_url=OPENAI_BASE_URL,
                        timeout=settings.founder_timeout_seconds,
                        max_retries=0,
                    )
                )
                provider = OpenAIProvider(client)
            else:
                provider = TestProvider()
            events = provider.events(admission.prepared.request)
            resources.push_async_callback(events.aclose)
            if await run_in_threadpool(checkpoint, admission.run_id, content) and (
                not admission.pilot or pilot_active()
            ):
                next_event = asyncio.ensure_future(anext(events, None))
            last_check = monotonic()
            while next_event:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    state, code = "interrupted", "generation_timeout"
                    break
                done, _ = await asyncio.wait({next_event}, timeout=min(0.5, remaining))
                if monotonic() - last_check >= 0.5:
                    if not await run_in_threadpool(checkpoint, admission.run_id, content):
                        break
                    last_check = monotonic()
                    if not done:
                        yield frame("heartbeat")
                if not done:
                    continue
                event = next_event.result()
                next_event = None
                if isinstance(event, Delta):
                    output_bytes += len(event.text.encode("utf-8"))
                    if output_bytes > MAX_OUTPUT_BYTES:
                        state, code = "failed", "provider_output_limit"
                        break
                    content += event.text
                    yield frame("delta", content=event.text)
                    next_event = asyncio.ensure_future(anext(events, None))
                elif isinstance(event, Completion):
                    completion = event
                    if not event.failed and content.strip():
                        state, code = "completed", None
                    else:
                        state, code = "failed", "provider_failed"
                else:
                    state, code = "failed", "provider_failed"
        except Exception:
            # Provider exceptions may include prompts, bodies or credentials.
            state, code = "failed", "provider_failed"
        finally:
            with CancelScope(shield=True):
                if next_event:
                    next_event.cancel()
                    with suppress(asyncio.CancelledError, Exception):
                        await next_event
                with suppress(Exception):
                    await resources.aclose()
                state, code = await run_in_threadpool(
                    finalize, admission, state, code, content, completion
                )
    yield frame("done" if state == "completed" else "error", status=state, code=code)


class GenerationResponse(StreamingResponse):
    def __init__(self, admission: Admission):
        self.admission = admission
        self.events = stream(admission)
        super().__init__(
            self.events,
            media_type="application/x-ndjson",
            headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store, no-transform"},
        )

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            with CancelScope(shield=True):
                await self.events.aclose()
                if self.admission.prepared is not None:
                    await run_in_threadpool(
                        finalize, self.admission, "interrupted", "generation_interrupted", ""
                    )
