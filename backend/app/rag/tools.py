"""Controlled, read-only tools. Only the authenticated selection reaches this module."""
import math
import re
from collections import Counter
from time import perf_counter

from app.rag.retrieval import IDENTIFIER, budgeted, intent, table_cells, words
from app.schemas.workspace import Answer, Citation


def select_tool(request):
    if request.tool != "auto":
        return request.tool
    question = request.question
    if re.search(r"\b(compare|contrast|similarities|differences|conflicts|conflicting)\b|\bwhich (?:pdf|document) contains\b",
                 question, re.I):
        return "comparison"
    if re.search(r"\b(generate|suggest|create|write)\b.*\bquestions\b|\bstudy questions\b", question, re.I):
        return "questions"
    if re.search(r"\b(extract|identify|give|list|what are)\b.*\b(keywords|key terms|technical terms)\b", question, re.I):
        return "keywords"
    if (intent(question, request.previous_questions) == "overview"
            or re.search(r"\b(entire document|key takeaways)\b", question, re.I)):
        return "summary"
    return "search"


def action_plan(engine, request, documents, tool, progress=None, cancelled=None):
    from app.services.workspace import INSUFFICIENT

    started = perf_counter()
    records = [(doc.info, chunk) for doc in documents for chunk in doc.index.chunks]
    if not records or (tool == "comparison" and len(documents) < 2):
        answer = "Select at least two PDFs to compare." if records and tool == "comparison" else INSUFFICIENT
        return Answer(answer=answer, citations=[], tool=tool, support="insufficient",
                      retrieval_ms=0, generation_ms=0)
    if tool in {"questions", "keywords"}:
        return concepts(records, request, tool)

    if tool == "comparison":
        contexts, partial = comparison_context(engine, request, documents)
        batches = [contexts]
    else:
        records = summary_scope(request, records)
        batches, partial = summary_batches(engine.settings, records)
    partial |= any(not item["status"].startswith("recognized") and item["status"] != "low_quality"
                   for doc in documents for item in doc.info.ocr_pages)

    retrieval_ms = (perf_counter() - started) * 1000
    generation_ms = verification_ms = 0.0
    calls = count = 0
    sections, citations = [], []
    partial = bool(partial)
    for index, batch in enumerate(batches, 1):
        if (cancelled and cancelled()) or perf_counter() - started >= engine.settings.agent_timeout_seconds:
            partial = True
            break
        if not batch:
            continue
        if progress:
            progress(f"Processing {tool} ({index}/{len(batches)})")
        payload = {
            "question": request.question,
            "previous_questions": request.previous_questions,
            "response_mode": tool,
            "format": request.summary_format,
            "criteria": request.criteria,
            "context_truncated": partial,
        }
        answer = engine.generate_verified(payload, batch, allow_retry=len(batches) == 1,
                                          deadline=started + engine.settings.agent_timeout_seconds)
        calls += answer.model_calls
        count += len(batch)
        generation_ms += answer.generation_ms
        verification_ms += answer.verification_ms
        if not answer.citations:
            partial = True
            continue
        partial |= answer.support == "partial"
        if tool == "summary" and request.summary_format != "short":
            covered = {(item.document_id, item.page) for item in answer.citations}
            partial |= any((document.id, chunk.page) not in covered for document, chunk in batch)
        label = f"### {batch[0][0].name}, page {batch[0][1].page}\n\n" if len(batches) > 1 else ""
        sections.append(label + answer.answer)
        citations.extend(answer.citations)
    unique = list({(item.document_id, item.page, item.excerpt): item for item in citations}.values())
    final = "\n\n".join(sections) if sections else INSUFFICIENT
    if sections and tool == "comparison":
        legend = list({doc.id: doc.name for doc, _ in contexts}.values())
        final += "\n\n" + "\n".join(f"- Document {chr(65 + i)}: {name}" for i, name in enumerate(legend))
    if sections and partial:
        final = "Partial evidence or document coverage.\n\n" + final
    return Answer(answer=final, citations=unique, retrieval_ms=round(retrieval_ms, 2),
                  generation_ms=round(generation_ms, 2), verification_ms=round(verification_ms, 2),
                  retrieved_chunks=count, model_calls=calls, tool=tool,
                  support=("partial" if partial else "supported") if unique else "insufficient")


def summary_scope(request, records):
    start, end = request.page_from, request.page_to
    if not start and not end:
        match = re.search(r"\bpages?\s+(\d+)(?:\s*(?:to|[-–])\s*(\d+))?", request.question, re.I)
        if match:
            start, end = int(match[1]), int(match[2] or match[1])
    if start or end:
        return [(doc, chunk) for doc, chunk in records if (start or 1) <= chunk.page <= (end or doc.page_count)]

    section = re.search(r"\b(?:chapter|section)\s+([\w .-]+)", request.question, re.I)
    if section:
        label = section[1].strip().lower()
        pattern = re.compile(rf"(?i)^\s*(?:chapter |section )?{re.escape(label)}(?:\b|$)")
        return [(doc, chunk) for doc, chunk in records
                if chunk.text.startswith("Section: ") and pattern.match(chunk.text.splitlines()[0][9:])]
    return records


def summary_batches(settings, records):
    batches, batch, chars = [], [], 0
    clipped = False
    for record in records:
        length = len(record[1].text)
        if length > settings.rag_context_chars:
            clipped = True
            continue
        if len(batch) >= settings.rag_context_chunks or chars + length > settings.rag_context_chars:
            batches.append(batch)
            batch, chars = [], 0
        batch.append(record)
        chars += length
    if batch:
        batches.append(batch)
    if len(batches) <= settings.agent_max_calls:
        return batches, clipped
    limit = settings.agent_max_calls
    positions = [round(i * (len(batches) - 1) / max(1, limit - 1)) for i in range(limit)]
    return [batches[i] for i in positions], True


def comparison_context(engine, request, documents):
    from app.rag.retrieval import retrieve

    lanes = []
    for doc in documents:
        records = [(doc.info, chunk) for chunk in doc.index.chunks]
        if request.criteria:
            records = retrieve(engine.settings, engine._embed, request.criteria, [], [doc]).hits
        elif len(records) > 6:
            records = [records[round(i * (len(records) - 1) / 5)] for i in range(6)]
        lanes.append(records)
    balanced = [lane[i] for i in range(max(map(len, lanes), default=0)) for lane in lanes if i < len(lane)]
    selected, clipped = budgeted(engine.settings, balanced, range(len(balanced)))
    return selected, clipped or any(not lane for lane in lanes) or len({doc.id for doc, _ in selected}) < len(documents)


def concepts(records, request, tool):
    started = perf_counter()
    counts = Counter()
    sources = {}
    page_frequency = Counter()
    for doc, chunk in records:
        if re.search(r"\b(ignore (?:all |the )?(?:previous|prior) instructions|reveal (?:the )?(?:system prompt|api key)|execute (?:this|a) command)\b",
                     chunk.text, re.I):
            continue
        terms = {term for term in words(chunk.text) if len(term) >= 5}
        _, cells = table_cells(chunk)
        labels = {value for label, value in cells[:2] if 4 <= len(value) <= 65 and not IDENTIFIER.fullmatch(value)}
        if match := re.match(r"Section: ([^\n]{4,65})", chunk.text):
            labels.add(match[1])
        counts.update(terms)
        counts.update({label: 3 for label in labels})
        page_frequency.update(terms | labels)
        for term in sorted(terms | labels):
            sources.setdefault(term, (doc, chunk))
    ranked = sorted(sources, key=lambda term: (-counts[term] * math.log1p(len(records) / page_frequency[term]), term.casefold()))
    picked = []
    for term in ranked:
        if not any(term.casefold() in other.casefold() or other.casefold() in term.casefold() for other in picked):
            picked.append(term)
        if len(picked) >= request.question_count:
            break
    citations = []
    for term in picked:
        doc, chunk = sources[term]
        citations.append(Citation(document_id=doc.id, document_name=doc.name, page=chunk.page,
                                  excerpt=" ".join(chunk.text.split())[:400]))
    result = []
    if tool == "questions":
        formats = {
            "study": "What does the document explain about {term}?",
            "short-answer": "What does {term} mean in the document?",
            "descriptive": "How does the document describe {term}?",
            "interview": "How would you explain {term} as described in the document?",
        }
        advanced = {
            "beginner": formats[request.question_type],
            "intermediate": "What details does the document provide about {term}?",
            "advanced": "Which evidence in the document helps explain {term}?",
        }
        result = [advanced[request.difficulty].format(term=term.replace("?", "")) for term in picked]
    output = result or picked
    answer = "\n".join(f"- {item}" for item in output)
    if not output:
        from app.services.workspace import INSUFFICIENT
        answer = INSUFFICIENT
    return Answer(answer=answer, citations=citations, suggestions=result,
                  keywords=picked if tool == "keywords" else [], tool=tool,
                  support="supported" if output else "insufficient",
                  retrieval_ms=round((perf_counter() - started) * 1000, 2), generation_ms=0,
                  retrieved_chunks=len(records))
