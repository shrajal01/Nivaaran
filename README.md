# Nivaaran — Enterprise IT Support Agentic RAG Copilot

**Nivaaran** is a production-oriented **Enterprise IT Support Agentic RAG Copilot** built using **LangGraph, FastAPI, Groq, Pinecone, Tavily, and SQLite**. Designed as an end-to-end Forward Deployed Engineering (FDE) solution, it resolves internal IT issues using trusted company documentation first, falls back to verified external web search when evidence is weak, maintains multi-turn conversational context, and automatically escalates unresolved incidents into structured IT Service Desk tickets (`NIV-XXXXXX`) with P1–P4 SLA triage.

---

## Key Capabilities

- **Multi-Turn Conversational Memory:** Rewrites follow-up questions (e.g., *"What if it fails to connect?"*) into standalone technical queries using recent chat history before retrieval.
- **Intelligent Intent Routing:** Classifies incoming requests into **Private Knowledge Base (`KB`)**, **Direct Ticket Creation (`TICKET`)**, or **Conversational (`DIRECT`)** paths without wasting retrieval calls on greetings.
- **Self-Corrective Agentic RAG Loop:** Retrieves internal runbooks from Pinecone, grades evidence quality via LLM-as-a-Judge, falls back to Tavily web search when internal evidence is weak, and rewrites queries on low-confidence results.
- **Automated IT Ticket Escalation:** Automatically generates structured Service Desk tickets (`NIV-XXXXXX`) with normalized categories (`Network/VPN`, `Access/Identity`, `Hardware`, `Software`, `Security`, `General IT`) and priority levels (`P1`–`P4`) when evidence is insufficient or escalation is requested.
- **Real-Time Streaming & Live Agent Trace:** Streams tokens over Server-Sent Events (SSE) alongside a live LangGraph execution trace panel and source citations.
- **Audit Trail & Ticket Dashboard:** Persists every query decision path and generated support ticket in SQLite, viewable directly inside the UI's **Audit Logs & Tickets** modal.
- **Admin Document Ingestion:** Supports live upload, chunking, embedding, and indexing of `.pdf`, `.txt`, `.md`, and `.docx` company policies protected by an Admin API key.

---

## Architecture & LangGraph Workflow

```text
User Message + Chat History
            │
            ▼
  [1] Contextualize Query (Multi-turn standalone rewrite)
            │
            ▼
  [2] Route Question
      ├── Greeting / Chat ──────────────► Direct Response
      ├── Explicit Ticket Request ──────► [6] Create Support Ticket (NIV-XXXXXX)
      └── IT Support Query
                  │
                  ▼
      [3] Retrieve Private KB (Pinecone)
                  │
                  ▼
      [4] Grade KB Evidence
            ├── GOOD ───────────────────► Generate Grounded KB Answer
            └── WEAK
                  │
                  ▼
      [5] Tavily Web Search Fallback
                  │
                  ▼
          Grade Web Evidence
            ├── GOOD ───────────────────► Generate Web Answer (with IT validation note)
            ├── WEAK (retry < max) ─────► Rewrite Query ──► Retry KB Retrieval
            └── WEAK (max retries) ─────► [6] Auto-Escalate IT Ticket (P1–P4)
```

---

## Tech Stack

| Layer | Technology | Role |
|---|---|---|
| **Orchestration** | LangGraph | Stateful cyclic workflow, conditional routing, and retry control |
| **LLM Inference** | Groq (`openai/gpt-oss-20b`) | Query contextualization, routing, evidence grading, ticket drafting, and generation |
| **Embeddings** | HuggingFace `all-MiniLM-L6-v2` | Local 384-dimensional dense embeddings |
| **Vector Store** | Pinecone (Serverless) | Enterprise private knowledge base storage and similarity search |
| **Web Search** | Tavily API | Real-time vendor and outage fallback search |
| **Backend API** | FastAPI + Uvicorn | REST & SSE streaming endpoints |
| **Persistence** | SQLite | Query audit logs (`query_audit`) and IT tickets (`support_tickets`) |
| **Frontend** | HTML5, CSS3, Vanilla JS, `marked.js`, `DOMPurify` | Responsive 3-pane copilot UI with sanitized Markdown rendering |

---

## Project Structure

```text
Nivaaran/
├── app/
│   ├── api/
│   │   └── routes.py              # /chat, /chat/stream, /ingest, /audit, /tickets, /health
│   ├── core/
│   │   ├── config.py              # Centralized Pydantic environment settings
│   │   └── logging.py             # Application logging setup
│   ├── rag/
│   │   ├── state.py               # LangGraph state & validated Pydantic schemas (TicketDraft)
│   │   ├── vectorstore.py         # Pinecone index management & MiniLM retriever
│   │   └── workflow.py            # Complete multi-turn Agentic RAG & ticketing graph
│   ├── services/
│   │   ├── audit.py               # SQLite audit trail & support ticket persistence
│   │   └── ingestion.py           # PDF/TXT/MD/DOCX document loaders & text splitter
│   └── main.py                    # FastAPI app entrypoint & static/template mounting
├── data/
│   └── sample_kb/
│       ├── company_it_handbook.md # VPN, Password, MFA, Software & Lost Laptop policies
│       └── service_desk_runbook.md# Troubleshooting runbook & P1–P4 SLA definitions
├── static/
│   ├── css/style.css              # Dark enterprise UI, Markdown tables & modal styling
│   └── js/app.js                  # SSE client, multi-turn history, Markdown & Audit modals
├── templates/
│   └── index.html                 # Main 3-column Nivaaran Copilot interface
├── ingest_sample_kb.py            # CLI script to seed sample IT policies into Pinecone
├── requirements.txt               # Python dependencies
└── run.py                         # Uvicorn development server launcher
```

---

## Quickstart Setup

### 1. Clone & Create Virtual Environment
```bash
git clone [https://github.com/shrajal01/Nivaaran.git](https://github.com/shrajal01/Nivaaran.git)
cd Nivaaran
python -m venv venv
```

Activate the environment:
- **Windows:** `venv\Scripts\activate`
- **macOS/Linux:** `source venv/bin/activate`

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

### 3. Configure `.env`
Create a `.env` file in the root directory:

```env
GROQ_API_KEY=your_groq_api_key
TAVILY_API_KEY=your_tavily_api_key
PINECONE_API_KEY=your_pinecone_api_key

PINECONE_INDEX_NAME=fde-it-support-rag-minilm-384
PINECONE_NAMESPACE=company-it-kb
GROQ_MODEL=openai/gpt-oss-20b
EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
ADMIN_API_KEY=change-me-in-production
APP_ENV=development
```

### 4. Index Sample Enterprise Knowledge Base
```bash
python ingest_sample_kb.py
```

### 5. Run Nivaaran
```bash
python run.py
```
Open **`http://127.0.0.1:8080`** in your browser (API docs available at `http://127.0.0.1:8080/docs`).

---

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | Service health check |
| `POST` | `/api/chat` | Synchronous multi-turn chat response with trace, citations & ticket metadata |
| `POST` | `/api/chat/stream` | Server-Sent Events (SSE) stream emitting live trace steps and response tokens |
| `POST` | `/api/ingest` | Upload & index new KB documents (requires `X-Admin-Key` header) |
| `GET` | `/api/tickets` | Fetch recent auto-generated and manual IT support tickets |
| `GET` | `/api/audit` | Fetch query routing and execution audit logs |

---

## Demo Scenarios

1. **Private KB Policy Lookup:** *"How do I connect to the company VPN?"* → Retrieves from Pinecone, grades evidence `GOOD`, and returns grounded steps with citations.
2. **Multi-Turn Follow-Up:** *"What if it fails to connect?"* → Rewrites query using prior VPN context and returns compliance-safe troubleshooting steps.
3. **External Vendor Fallback:** *"What is the latest Microsoft Teams outage guidance?"* → Detects weak internal KB evidence and falls back to Tavily web search.
4. **Automated Ticket Escalation:** *"Raise a P2 ticket: Outlook is crashing for our finance team"* → Generates ticket `NIV-XXXXXX` (`P2`, `Software`) and stores it in SQLite.