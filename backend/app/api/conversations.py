import asyncio
from collections import defaultdict
from hashlib import sha256
import json
from threading import Event
from time import perf_counter
from uuid import UUID
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from app.api.streaming import stream_bytes
from sqlalchemy import delete, func, select
from sqlalchemy.exc import SQLAlchemyError

from app.api.auth import CurrentUser, Db, limit_ai
from app.models import CitationRecord, Conversation, Document, Message, Operation, User, utcnow
from app.rag.gemini import GeminiBudgetExceeded, ProviderUnavailable
from app.rag.tools import select_tool
from app.schemas.conversations import ConversationInfo, Dashboard, RenameConversation, SavedMessage
from app.schemas.workspace import Answer, AskRequest, Citation
from app.services.library import document_info
from app.services.exports import export_filename, export_pdf, export_text
from app.services.workspace import INSUFFICIENT, IndexUnavailable

router = APIRouter(prefix="/api", tags=["Conversations"])


def conversations(owner):
    return select(Conversation).where(Conversation.owner_id == owner)


def owned_conversation(db, owner, conversation_id, *, lock=False):
    query = conversations(owner).where(Conversation.id == conversation_id)
    row = db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)
    if row is None:
        raise HTTPException(404, "Conversation not found.")
    return row


@router.post("/conversations", status_code=201, response_model=ConversationInfo)
def create_conversation(user: CurrentUser, db: Db):
    row = Conversation(owner_id=user.id)
    db.add(row)
    db.commit()
    return row


@router.get("/conversations", response_model=list[ConversationInfo])
def list_conversations(user: CurrentUser, db: Db):
    return db.scalars(conversations(user.id).order_by(Conversation.updated_at.desc())).all()


@router.get("/conversations/{conversation_id}", response_model=ConversationInfo)
def get_conversation(conversation_id: UUID, user: CurrentUser, db: Db):
    return owned_conversation(db, user.id, conversation_id)


@router.patch("/conversations/{conversation_id}", response_model=ConversationInfo)
def rename(conversation_id: UUID, body: RenameConversation, user: CurrentUser, db: Db):
    row = owned_conversation(db, user.id, conversation_id, lock=True)
    row.title = body.title
    db.commit()
    return row


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: UUID, user: CurrentUser, db: Db):
    db.delete(owned_conversation(db, user.id, conversation_id, lock=True))
    db.commit()


@router.get("/conversations/{conversation_id}/messages", response_model=list[SavedMessage])
def history(conversation_id: UUID, user: CurrentUser, db: Db):
    owned_conversation(db, user.id, conversation_id)
    rows = db.scalars(select(Message).where(Message.conversation_id == conversation_id)
                      .order_by(Message.position)).all()
    citations = defaultdict(list)
    for record in db.scalars(select(CitationRecord).where(CitationRecord.message_id.in_([row.id for row in rows]))
                             .order_by(CitationRecord.document_name, CitationRecord.page, CitationRecord.id)):
        citations[record.message_id].append(Citation(document_id=record.document_id, document_name=record.document_name,
                                                     page=record.page, excerpt=record.excerpt))
    operations = {row.message_id: {key: value for key, value in row.metrics.items() if key != "request_hash"} for row in db.scalars(
        select(Operation).where(Operation.owner_id == user.id, Operation.message_id.in_([row.id for row in rows]))
        .order_by(Operation.created_at))}
    return [SavedMessage(id=row.id, role=row.role, content=row.content, created_at=row.created_at,
                         response_ms=row.response_ms, document_ids=row.document_ids,
                         citations=citations[row.id], assessment=operations.get(row.id, {})) for row in rows]


@router.delete("/conversations/{conversation_id}/messages", status_code=204)
def clear_messages(conversation_id: UUID, user: CurrentUser, db: Db):
    row = owned_conversation(db, user.id, conversation_id, lock=True)
    db.execute(delete(Message).where(Message.conversation_id == conversation_id))
    row.updated_at = utcnow()
    db.commit()


@router.get("/conversations/{conversation_id}/export")
def export_conversation(conversation_id: UUID, user: CurrentUser, db: Db,
                        format: Literal["md", "txt", "pdf"] = "md"):
    conversation = owned_conversation(db, user.id, conversation_id)
    messages = history(conversation_id, user, db)
    date = utcnow().date().isoformat()
    if format == "pdf":
        try:
            content = export_pdf(conversation.title, date, messages)
        except ValueError as error:
            raise HTTPException(413, str(error)) from None
        mime = "application/pdf"
    else:
        content = export_text(conversation.title, date, messages, markdown=format == "md")
        mime = "text/markdown" if format == "md" else "text/plain"
    filename = export_filename(conversation.title, format)
    return stream_bytes(content.encode() if isinstance(content, str) else content, mime, {
        "Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store",
    })


def prepare_question(db, owner, body, limit):
    if body.conversation_id is None:
        if body.regenerate:
            raise HTTPException(422, "Select a conversation to regenerate.")
        return None, None, None, 0, body.question, body.document_ids, []
    conversation = owned_conversation(db, owner, body.conversation_id)
    last = db.scalars(select(Message).where(Message.conversation_id == conversation.id)
                      .order_by(Message.position.desc()).limit(2)).all()
    position = last[0].position + 1 if last else 0
    previous = select(Message.content).where(Message.conversation_id == conversation.id, Message.role == "user")
    question, ids, replace_id = body.question, body.document_ids, None
    if body.regenerate:
        if len(last) < 2 or last[0].role != "assistant" or last[1].role != "user":
            raise HTTPException(409, "There is no answer to regenerate.")
        question = last[1].content
        ids = [UUID(item) for item in last[1].document_ids]
        replace_id = last[0].id
        previous = previous.where(Message.position < last[1].position)
    recent = db.scalars(previous.order_by(Message.position.desc()).limit(limit)).all()
    return conversation.id, conversation.updated_at, replace_id, position, question, ids, list(reversed(recent))


@router.post("/chat/ask", response_model=Answer)
def ask(body: AskRequest, request: Request, user: CurrentUser, db: Db):
    owner = user.id
    try:
        return answer_question(body, request, owner, db)
    except HTTPException as error:
        if error.status_code >= 500:
            record_failure(request, owner, body, error.status_code)
        raise


def record_failure(request, owner, body, code):
    # Only a status code and the selected tool are retained for failures.
    try:
        with request.app.state.db() as database:
            database.add(Operation(owner_id=owner, tool=select_tool(body),
                                   metrics={"error_status": code, "support": "unavailable"}))
            database.commit()
    except SQLAlchemyError:
        pass


def request_hash(body):
    return sha256(body.model_dump_json(exclude={"request_id"}).encode()).hexdigest()


def replay(db, owner, body):
    if not body.request_id:
        return None
    row = db.scalar(select(Operation).where(Operation.owner_id == owner, Operation.request_id == body.request_id))
    if not row:
        return None
    if row.metrics.get("request_hash") not in (None, request_hash(body)):
        raise HTTPException(409, "This request ID was already used for a different question.")
    message = db.get(Message, row.message_id)
    citations = db.scalars(select(CitationRecord).where(CitationRecord.message_id == message.id))
    return Answer(answer=message.content, conversation_id=message.conversation_id, **row.metrics, citations=[
        Citation(document_id=item.document_id, document_name=item.document_name, page=item.page, excerpt=item.excerpt)
        for item in citations
    ])


def answer_question(body, request, owner, db, *, progress=None, cancelled=None):
    start = perf_counter()
    library = request.app.state.library
    if result := replay(db, owner, body):
        return result
    limit_ai(request, owner)
    conversation_id, revision, replace_id, position, question, ids, recent = prepare_question(
        db, owner, body, request.app.state.settings.chat_context_questions)
    control_keys = {"tool", "summary_format", "page_from", "page_to", "criteria",
                    "question_count", "difficulty", "question_type"}
    controls = body.model_dump(include=control_keys)
    if replace_id:
        prior = db.scalar(select(Operation).where(Operation.owner_id == owner, Operation.message_id == replace_id)
                          .order_by(Operation.created_at.desc()).limit(1))
        if prior:
            controls = {**controls, **prior.metrics.get("controls", {}),
                        **body.model_dump(include=control_keys & body.model_fields_set)}
    try:
        indexes = library.load_indexes(db, owner, ids)
        db.commit()
        result = library.rag.answer_for_documents(body.model_copy(update={
            **controls, "question": question, "previous_questions": recent,
        }), indexes, progress=progress, cancelled=cancelled)
    except KeyError:
        raise HTTPException(404, "A selected document was not found.") from None
    except GeminiBudgetExceeded as error:
        raise HTTPException(429, str(error), headers={"Retry-After": str(error.retry_after)}) from None
    except (ProviderUnavailable, IndexUnavailable) as error:
        raise HTTPException(503, str(error)) from None
    except OSError:
        raise HTTPException(503, "Document storage is temporarily unavailable.") from None

    if cancelled and cancelled():
        raise HTTPException(409, "Generation cancelled.")
    if body.request_id:
        db.scalar(select(User.id).where(User.id == owner).with_for_update())
        if result_from_retry := replay(db, owner, body):
            return result_from_retry
    if conversation_id:
        conversation = owned_conversation(db, owner, conversation_id, lock=True)
        if conversation.updated_at != revision:
            raise HTTPException(409, "The conversation changed. Refresh it before trying again.")
    else:
        conversation = Conversation(owner_id=owner)
        db.add(conversation)
        db.flush()
    if position == 0 and conversation.title == "New conversation":
        conversation.title = " ".join(question.split())[:80]
    cited_ids = {citation.document_id for citation in result.citations}
    if cited_ids:
        current = set(db.scalars(select(Document.id).where(Document.owner_id == owner, Document.id.in_(cited_ids))
                                 .order_by(Document.id).with_for_update()))
        if current != cited_ids:
            result.answer, result.citations = INSUFFICIENT, []
            result.support = "insufficient"
    if replace_id:
        answer = db.get(Message, replace_id)
        db.execute(delete(CitationRecord).where(CitationRecord.message_id == replace_id))
        answer.content = result.answer
        answer.created_at = utcnow()
    else:
        db.add(Message(conversation_id=conversation.id, position=position, role="user", content=question,
                       document_ids=[str(index.info.id) for index in indexes]))
        answer = Message(conversation_id=conversation.id, position=position + 1, role="assistant", content=result.answer)
        db.add(answer)
    answer.response_ms = round((perf_counter() - start) * 1000, 2)
    db.flush()
    db.add_all(CitationRecord(message_id=answer.id, **citation.model_dump()) for citation in result.citations)
    conversation.updated_at = utcnow()
    result.conversation_id = conversation.id
    result.total_ms = answer.response_ms
    if cancelled and cancelled():
        db.rollback()
        raise HTTPException(409, "Generation cancelled.")
    db.add(Operation(owner_id=owner, message_id=answer.id, request_id=body.request_id, tool=result.tool,
                     metrics=operation_metrics(result) | {"controls": controls, "request_hash": request_hash(body)}))
    db.commit()
    return result


def operation_metrics(result):
    return result.model_dump(mode="json", exclude={"answer", "citations", "conversation_id", "keywords", "suggestions"}) | {
        "citation_count": len(result.citations),
    }


@router.post("/chat/stream")
async def stream(body: AskRequest, request: Request, user: CurrentUser):
    owner = user.id
    stop = Event()
    loop = asyncio.get_running_loop()
    events = asyncio.Queue(maxsize=16)

    def progress(label):
        if stop.is_set():
            return
        def publish():
            if not events.full():
                events.put_nowait(label)
        loop.call_soon_threadsafe(publish)

    def run():
        with request.app.state.db() as db:
            return answer_question(body, request, owner, db, progress=progress, cancelled=stop.is_set)

    def event(kind, data):
        return f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

    async def stream_events():
        task = asyncio.create_task(asyncio.to_thread(run))
        def discard_failure(work):
            if not work.cancelled():
                work.exception()
        task.add_done_callback(discard_failure)
        try:
            yield event("progress", {"stage": "Loading selected documents"})
            while not task.done():
                try:
                    stage = await asyncio.wait_for(events.get(), timeout=0.5)
                    yield event("progress", {"stage": stage})
                except TimeoutError:
                    if await request.is_disconnected():
                        return
            result = await task
            while not events.empty():
                yield event("progress", {"stage": events.get_nowait()})
            yield event("final", result.model_dump(mode="json"))
        except HTTPException as error:
            if error.status_code >= 500:
                await asyncio.to_thread(record_failure, request, owner, body, error.status_code)
            yield event("error", {"message": error.detail})
        except Exception:
            yield event("error", {"message": "The answer could not be completed."})
        finally:
            stop.set()

    return StreamingResponse(stream_events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.get("/analytics", tags=["Dashboard"])
def analytics(user: CurrentUser, db: Db):
    metrics = Operation.metrics
    values = db.execute(select(
        func.avg(metrics["total_ms"].as_float()), func.avg(metrics["retrieval_ms"].as_float()),
        func.avg(metrics["generation_ms"].as_float()),
        func.coalesce(func.sum(metrics["citation_count"].as_integer()), 0),
        func.count(metrics["error_status"].as_integer()),
    ).where(Operation.owner_id == user.id)).one()
    usage = dict(db.execute(select(Operation.tool, func.count()).where(Operation.owner_id == user.id)
                            .group_by(Operation.tool)).all())
    return dict(average_response_ms=values[0], average_retrieval_ms=values[1],
                average_generation_ms=values[2], verified_citations=values[3], tool_usage=usage,
                processing_errors=values[4])


@router.get("/dashboard", response_model=Dashboard, tags=["Dashboard"])
def dashboard(request: Request, user: CurrentUser, db: Db):
    owner = user.id
    docs = request.app.state.library.documents(db, owner).order_by(Document.uploaded_at.desc()).limit(5)
    chats = conversations(owner).order_by(Conversation.updated_at.desc()).limit(5)
    document_count, chunk_count = db.execute(
        select(func.count(), func.coalesce(func.sum(Document.chunk_count), 0)).where(Document.owner_id == owner)).one()
    return Dashboard(document_count=document_count, chunk_count=chunk_count,
                     conversation_count=db.scalar(select(func.count()).select_from(Conversation)
                                                  .where(Conversation.owner_id == owner)),
                     question_count=db.scalar(select(func.count()).select_from(Message).join(Conversation)
                                             .where(Conversation.owner_id == owner, Message.role == "user")),
                     recent_documents=[document_info(row) for row in db.scalars(docs)],
                     recent_conversations=[ConversationInfo.model_validate(row) for row in db.scalars(chats)])
