import json
from pathlib import Path
from typing import List
from fastapi import APIRouter, UploadFile, File, HTTPException, Header
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from app.core.config import get_settings
from app.rag.workflow import ask, stream_ask
from app.rag.vectorstore import add_documents
from app.services.ingestion import load_file, chunk_documents, SUPPORTED
from app.services.audit import write_audit, get_recent_audits, get_recent_tickets

router = APIRouter(prefix="/api")
settings = get_settings()


class ChatTurn(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=3000)
    history: List[ChatTurn] = Field(default_factory=list)


@router.get("/health")
def health():
    return {"status": "ok", "service": settings.app_name}


@router.get("/audit")
def list_audits():
    return {"audits": get_recent_audits(25)}


@router.get("/tickets")
def list_tickets():
    return {"tickets": get_recent_tickets(25)}


@router.post("/chat")
def chat(payload: ChatRequest):
    try:
        history_dicts = [m.model_dump() for m in payload.history]
        result = ask(payload.question, history=history_dicts)
        write_audit(payload.question, result["source_used"], result.get("trace", []))
        return {
            "answer": result["answer"],
            "source_used": result["source_used"],
            "trace": result.get("trace", []),
            "citations": result.get("citations", []),
            "rewritten_query": result.get("current_query", payload.question),
            "ticket": result.get("ticket"),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/chat/stream")
async def chat_stream(payload: ChatRequest):
    history_dicts = [m.model_dump() for m in payload.history]

    async def event_generator():
        try:
            async for event in stream_ask(payload.question, history=history_dicts):
                if event["type"] == "done":
                    write_audit(
                        payload.question,
                        event.get("source_used", ""),
                        event.get("trace", []),
                    )
                yield f"data: {json.dumps(event)}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'type': 'error', 'detail': str(exc)})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/ingest")
async def ingest(file: UploadFile = File(...), x_admin_key: str = Header(default="")):
    if x_admin_key != settings.admin_api_key:
        raise HTTPException(status_code=401, detail="Invalid admin key")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in SUPPORTED:
        raise HTTPException(status_code=400, detail=f"Supported: {', '.join(sorted(SUPPORTED))}")
    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    dest = upload_dir / Path(file.filename).name
    dest.write_bytes(await file.read())
    docs = load_file(dest)
    chunks = chunk_documents(docs)
    ids = add_documents(chunks)
    return {"message": "Document indexed", "file": dest.name, "chunks": len(chunks), "ids_created": len(ids)}