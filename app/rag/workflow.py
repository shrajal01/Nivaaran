import asyncio
import logging
import re
from pathlib import Path
from typing import Literal, AsyncGenerator
from langchain_groq import ChatGroq
from langchain_tavily import TavilySearch
from langgraph.graph import StateGraph, START, END
from app.core.config import get_settings
from app.rag.state import AgentState, RouteDecision, EvidenceGrade, TicketDraft
from app.rag.vectorstore import get_retriever
from app.services.audit import create_ticket

logger = logging.getLogger(__name__)
settings = get_settings()

_llm = None
_web_search = None


def llm():
    global _llm
    if _llm is None:
        if not settings.groq_api_key:
            raise RuntimeError("GROQ_API_KEY is missing")
        _llm = ChatGroq(
            model=settings.groq_model,
            temperature=0,
            api_key=settings.groq_api_key,
        )
    return _llm


def web_search_tool():
    global _web_search
    if _web_search is None:
        if not settings.tavily_api_key:
            raise RuntimeError("TAVILY_API_KEY is missing")
        _web_search = TavilySearch(
            tavily_api_key=settings.tavily_api_key,
            max_results=5,
            topic="general",
            include_answer=True,
            include_raw_content=False,
        )
    return _web_search


def add_trace(state: AgentState, message: str):
    return [*state.get("trace", []), message]


def _format_history(history: list[dict], max_turns: int = 6) -> str:
    if not history:
        return ""
    recent = history[-max_turns:]
    return "\n".join(f"{m.get('role', 'user').upper()}: {m.get('content', '')}" for m in recent)


def contextualize_query(state: AgentState):
    history_text = _format_history(state.get("history", []))
    if not history_text:
        return {"current_query": state["question"]}

    standalone = llm().invoke(f"""
Rewrite the latest user message into a clear, standalone IT support question using the conversation history.
If the latest message is already standalone or just a greeting, return it unchanged. Do NOT answer the question.

Conversation history:
{history_text}

Latest message: {state['question']}
Standalone question:
""").content.strip()

    if standalone and standalone.lower() != state["question"].lower():
        return {
            "current_query": standalone,
            "trace": add_trace(state, f"Memory context → {standalone}"),
        }
    return {"current_query": state["question"]}


def route_question(state: AgentState):
    router = llm().with_structured_output(RouteDecision, method="json_mode")
    decision = router.invoke(f"""
You route messages for Nivaaran, an enterprise IT support assistant.
- Use "ticket" ONLY when the user explicitly asks to raise, open, create, or escalate an IT support ticket.
- Use "kb" for questions about company IT policies, VPN, password reset, MFA, laptop setup, software access, security, email, devices, troubleshooting, or technology support.
- Use "direct" only for greetings, thanks, or casual chat that needs no company knowledge.

Question: {state['current_query']}
Return valid JSON like {{"route":"kb"}}.
""")
    return {"source_used": decision.route, "trace": add_trace(state, f"Router → {decision.route.upper()}")}


def route_after_router(state: AgentState) -> Literal["retrieve_kb", "create_support_ticket", "direct_answer"]:
    if state["source_used"] == "ticket":
        return "create_support_ticket"
    return "retrieve_kb" if state["source_used"] == "kb" else "direct_answer"


def retrieve_kb(state: AgentState):
    docs = get_retriever().invoke(state["current_query"])
    return {"kb_docs": docs, "trace": add_trace(state, f"Private KB retrieval → {len(docs)} chunks")}


def grade_kb(state: AgentState):
    grader = llm().with_structured_output(EvidenceGrade, method="json_mode")
    context = "\n\n".join(f"Source: {d.metadata.get('source','unknown')}\n{d.page_content}" for d in state["kb_docs"])
    grade = grader.invoke(f"""
You grade evidence for an enterprise IT support assistant.
Question: {state['current_query']}
Private company KB evidence:\n{context}
Return good only if the evidence is sufficient to answer confidently and specifically.
Otherwise return weak. JSON: {{"grade":"good"}} or {{"grade":"weak"}}.
""")
    return {"kb_grade": grade.grade, "trace": add_trace(state, f"KB evidence grade → {grade.grade.upper()}")}


def after_kb(state: AgentState) -> Literal["generate_from_kb", "search_web"]:
    return "generate_from_kb" if state["kb_grade"] == "good" else "search_web"


def search_web(state: AgentState):
    result = web_search_tool().invoke({"query": state["current_query"]})
    lines, citations = [], []
    if isinstance(result, dict):
        if result.get("answer"):
            lines.append("Search answer: " + result["answer"])
        for item in result.get("results", []):
            title, url, content = item.get("title", ""), item.get("url", ""), item.get("content", "")
            lines.append(f"Title: {title}\nURL: {url}\nContent: {content}")
            citations.append({"title": title or url, "url": url, "type": "web"})
    else:
        lines.append(str(result))
    return {
        "web_results": "\n\n".join(lines),
        "citations": citations,
        "source_used": "web",
        "trace": add_trace(state, "Web fallback → Tavily search"),
    }


def grade_web(state: AgentState):
    grader = llm().with_structured_output(EvidenceGrade, method="json_mode")
    grade = grader.invoke(f"""
Question: {state['current_query']}
Web evidence:\n{state['web_results']}
Return good if the evidence is sufficient and directly relevant; otherwise weak.
Return valid JSON like {{"grade":"good"}}.
""")
    return {"web_grade": grade.grade, "trace": add_trace(state, f"Web evidence grade → {grade.grade.upper()}")}


def after_web(state: AgentState) -> Literal["generate_from_web", "rewrite_query", "create_support_ticket"]:
    if state["web_grade"] == "good":
        return "generate_from_web"
    if state["retry_count"] < settings.max_retries:
        return "rewrite_query"
    return "create_support_ticket"


def rewrite_query(state: AgentState):
    rewritten = llm().invoke(f"""
Rewrite this IT support question for better private knowledge retrieval and vendor web search.
Preserve intent, add useful technical keywords, do not answer, return only the query.
Question: {state['current_query']}
""").content.strip()
    return {
        "current_query": rewritten,
        "retry_count": state["retry_count"] + 1,
        "trace": add_trace(state, f"Query rewrite → {rewritten}"),
    }


def generate_from_kb(state: AgentState):
    context = "\n\n".join(f"\n{d.page_content}" for d in state["kb_docs"])
    history_text = _format_history(state.get("history", []))
    prompt = f"""
You are Nivaaran, an enterprise IT support copilot. Answer ONLY from the private company KB below.
Format your response cleanly using Markdown (bullet points, numbered steps, bold key terms, or compact tables where helpful).
Be concise, actionable, and safe. Do not invent policy details.

Conversation history (for context only):
{history_text}

Question: {state['current_query']}

Private KB:
{context}
"""
    answer = llm().invoke(prompt).content
    citations = []
    seen = set()
    for d in state["kb_docs"]:
        src = d.metadata.get("source", "Private KB")
        if src not in seen:
            seen.add(src)
            citations.append({"title": Path(src).name, "url": "", "type": "private_kb"})
    return {
        "answer": answer,
        "source_used": "private_kb",
        "citations": citations,
        "trace": add_trace(state, "Answer generation → PRIVATE KB"),
    }


def generate_from_web(state: AgentState):
    prompt = f"""
You are Nivaaran, an enterprise IT support copilot. The private company KB was insufficient.
Answer ONLY from the web evidence below using clean Markdown formatting.
Clearly note at the top or bottom that this is external web guidance and requires IT validation before changing company-managed systems.

Question: {state['current_query']}

Web evidence:
{state['web_results']}
"""
    answer = llm().invoke(prompt).content
    return {
        "answer": answer,
        "source_used": "web_search",
        "trace": add_trace(state, "Answer generation → WEB SEARCH"),
    }


def direct_answer(state: AgentState):
    history_text = _format_history(state.get("history", []))
    answer = llm().invoke(
        f"You are Nivaaran, an enterprise IT support copilot. Respond briefly and naturally.\nHistory:\n{history_text}\nUser: {state['question']}"
    ).content
    return {
        "answer": answer,
        "source_used": "direct",
        "trace": add_trace(state, "Direct response → no retrieval"),
    }


def create_support_ticket(state: AgentState):
    history_text = _format_history(state.get("history", []))
    planner = llm().with_structured_output(TicketDraft, method="json_mode")
    draft = planner.invoke(f"""
    Create a structured IT Service Desk ticket based on the user's request and conversation context.
    Allowed category values (pick exact string): "Network/VPN", "Access/Identity", "Hardware", "Software", "Security", "General IT".
    Allowed priority values (pick exact string):
    - "P1": company-wide outage or critical security incident (e.g., lost/stolen laptop)
    - "P2": major team blocked with no workaround
    - "P3": individual user blocked or degraded
    - "P4": standard request or information request

    Conversation history:
    {history_text}

    Latest request: {state['current_query']}
    Return valid JSON matching: {{"title": "...", "category": "Software", "priority": "P2", "description": "..."}}
    """)

    ticket = create_ticket(
        title=draft.title,
        category=draft.category,
        priority=draft.priority,
        description=draft.description,
    )

    reason = (
        "I couldn't find a confirmed resolution in the company knowledge base or external sources, so I have automatically escalated this to the IT Service Desk."
        if state.get("source_used") != "ticket"
        else "I have logged your IT Service Desk ticket with the details below."
    )

    answer = (
        f"{reason}\n\n"
        f"### IT Support Ticket Created\n"
        f"- **Ticket ID:** `{ticket['ticket_id']}`\n"
        f"- **Priority:** **{ticket['priority']}**\n"
        f"- **Category:** {ticket['category']}\n"
        f"- **Summary:** {ticket['title']}\n"
        f"- **Details:** {ticket['description']}\n\n"
        f"An IT engineer will follow up shortly. You can view all logged tickets in **Audit & Tickets**."
    )

    return {
        "answer": answer,
        "ticket": ticket,
        "source_used": "ticket_escalated",
        "trace": add_trace(state, f"Auto-ticket created → {ticket['ticket_id']} ({ticket['priority']})"),
    }


def build_graph():
    graph = StateGraph(AgentState)
    for name, fn in {
        "contextualize_query": contextualize_query,
        "route_question": route_question,
        "retrieve_kb": retrieve_kb,
        "grade_kb": grade_kb,
        "search_web": search_web,
        "grade_web": grade_web,
        "rewrite_query": rewrite_query,
        "generate_from_kb": generate_from_kb,
        "generate_from_web": generate_from_web,
        "direct_answer": direct_answer,
        "create_support_ticket": create_support_ticket,
    }.items():
        graph.add_node(name, fn)

    graph.add_edge(START, "contextualize_query")
    graph.add_edge("contextualize_query", "route_question")
    graph.add_conditional_edges("route_question", route_after_router, {
        "retrieve_kb": "retrieve_kb",
        "create_support_ticket": "create_support_ticket",
        "direct_answer": "direct_answer",
    })
    graph.add_edge("retrieve_kb", "grade_kb")
    graph.add_conditional_edges("grade_kb", after_kb, {
        "generate_from_kb": "generate_from_kb",
        "search_web": "search_web",
    })
    graph.add_edge("search_web", "grade_web")
    graph.add_conditional_edges("grade_web", after_web, {
        "generate_from_web": "generate_from_web",
        "rewrite_query": "rewrite_query",
        "create_support_ticket": "create_support_ticket",
    })
    graph.add_edge("rewrite_query", "retrieve_kb")
    graph.add_edge("generate_from_kb", END)
    graph.add_edge("generate_from_web", END)
    graph.add_edge("direct_answer", END)
    graph.add_edge("create_support_ticket", END)
    return graph.compile()


agent_graph = build_graph()


def _initial_state(question: str, history: list[dict] | None = None) -> AgentState:
    return {
        "question": question,
        "history": history or [],
        "current_query": question,
        "kb_docs": [],
        "web_results": "",
        "kb_grade": "",
        "web_grade": "",
        "answer": "",
        "source_used": "",
        "retry_count": 0,
        "trace": [],
        "citations": [],
        "ticket": None,
    }


def ask(question: str, history: list[dict] | None = None):
    return agent_graph.invoke(_initial_state(question, history))


async def stream_ask(question: str, history: list[dict] | None = None) -> AsyncGenerator[dict, None]:
    final_state = _initial_state(question, history)
    emitted_traces = 0
    for update in agent_graph.stream(_initial_state(question, history), stream_mode="updates"):
        for node_output in update.values():
            if not isinstance(node_output, dict):
                continue

            final_state.update(node_output)
            traces = node_output.get("trace", [])
            for step in traces[emitted_traces:]:
                yield {"type": "trace", "step": step}
            emitted_traces = len(traces)

            answer = node_output.get("answer")
            if answer:
                for match in re.finditer(r"\s*\S+|\s+$", answer):
                    yield {"type": "token", "content": match.group()}
                    await asyncio.sleep(0.012)

    yield {
        "type": "done",
        "source_used": final_state.get("source_used", ""),
        "citations": final_state.get("citations", []),
        "trace": final_state.get("trace", []),
        "rewritten_query": final_state.get("current_query", question),
        "ticket": final_state.get("ticket"),
    }