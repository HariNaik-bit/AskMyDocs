from collections import defaultdict
from time import perf_counter
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import delete, func, select

from app.api.auth import CurrentUser, Db
from app.models import CitationRecord, Conversation, Document, Message, utcnow
from app.rag.gemini import ProviderUnavailable
from app.schemas.conversations import ConversationInfo, Dashboard, RenameConversation, SavedMessage
from app.schemas.workspace import Answer, AskRequest, Citation
from app.services.library import document_info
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
    return [SavedMessage(id=row.id, role=row.role, content=row.content, created_at=row.created_at,
                         response_ms=row.response_ms, document_ids=row.document_ids,
                         citations=citations[row.id]) for row in rows]


@router.delete("/conversations/{conversation_id}/messages", status_code=204)
def clear_messages(conversation_id: UUID, user: CurrentUser, db: Db):
    row = owned_conversation(db, user.id, conversation_id, lock=True)
    db.execute(delete(Message).where(Message.conversation_id == conversation_id))
    row.updated_at = utcnow()
    db.commit()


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
    start = perf_counter()
    owner = user.id
    library = request.app.state.library
    conversation_id, revision, replace_id, position, question, ids, recent = prepare_question(
        db, owner, body, request.app.state.settings.chat_context_questions)
    try:
        indexes = library.load_indexes(db, owner, ids)
        db.commit()
        result = library.rag.answer_for_documents(AskRequest(question=question, previous_questions=recent), indexes)
    except KeyError:
        raise HTTPException(404, "A selected document was not found.") from None
    except (ProviderUnavailable, IndexUnavailable) as error:
        raise HTTPException(503, str(error)) from None
    except OSError:
        raise HTTPException(503, "Document storage is temporarily unavailable.") from None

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
    db.commit()
    return result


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
