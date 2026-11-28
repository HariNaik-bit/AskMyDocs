"""Run from backend: python -m evaluation.runner --mode mocked --out evaluation/reports/run."""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
from statistics import mean
from time import perf_counter
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid5

from app.core.config import Settings
from app.rag.gemini import GeminiGenerator, ProviderUnavailable
from app.rag.index import SentenceEncoder, VectorIndex, normalized, split_structured_pages
from app.rag.retrieval import bm25, retrieve, words
from app.rag.tools import comparison_context, select_tool, summary_batches, summary_scope
from app.schemas.workspace import AskRequest, DocumentInfo, Evidence, GeneratedAnswer
from app.services.layout import extract_structured_pages
from app.services.workspace import RagEngine
from evaluation.dataset import CASES, DOCUMENTS, VERSION
from evaluation.fixtures import pdf_bytes
from evaluation import holdout51
from evaluation.metrics import contains, latency, retrieval_metrics, score


class BudgetExhausted(Exception):
    pass


class BudgetGemini(GeminiGenerator):
    def __init__(self, settings, budget):
        super().__init__(settings.gemini_api_key, settings.gemini_model)
        self.budget = budget
        self.calls = 0
        self.trace = None

    def generate(self, payload, **kwargs):
        if self.calls >= self.budget:
            raise BudgetExhausted
        self.calls += 1
        if self.trace is None:
            return super().generate(payload, **kwargs)
        record = {"context": dict(payload)}
        self.trace.append(record)
        reply = super().generate(payload, **kwargs)
        record["parsed_reply"] = reply.model_dump() if reply else None
        return reply


class EvidenceMock:
    """Echo only labeled evidence actually supplied. This tests wiring, not generation."""
    case = None

    def generate(self, payload):
        quotes = []
        for item in payload["excerpts"]:
            for _, _, expected in self.case.evidence:
                if contains(item["text"], expected):
                    body = " ".join(item["text"].split())
                    if len(body) >= 12:
                        quotes.append(Evidence(source_id=item["source_id"], quote=body[:1800]))
                    break
        return GeneratedAnswer(insufficient=not quotes, answer="\n".join(item.quote for item in quotes)[:8000],
                               evidence=quotes[:32])


def build_indexes(settings, encoder, fixtures=DOCUMENTS, raster=()):
    documents = {}
    timing = {"pdf_layout": [], "chunking": [], "embedding": [], "indexing": [], "ocr": []}
    for name, pages in fixtures.items():
        content = pdf_bytes(name, fixtures, raster)
        report = []
        start = perf_counter()
        blocks = extract_structured_pages(content, 100, ocr_settings=settings, ocr_report=report)
        timing["pdf_layout"].append((perf_counter() - start) * 1000)
        timing["ocr"].extend(page["elapsed_ms"] for page in report if page["elapsed_ms"])
        start = perf_counter()
        chunks = split_structured_pages(blocks, settings.chunk_size, settings.chunk_overlap)
        timing["chunking"].append((perf_counter() - start) * 1000)
        if not chunks:
            continue
        start = perf_counter()
        matrix = encoder.encode([chunk.text for chunk in chunks])
        timing["embedding"].append((perf_counter() - start) * 1000)
        start = perf_counter()
        index = VectorIndex(chunks, matrix)
        timing["indexing"].append((perf_counter() - start) * 1000)
        info = DocumentInfo(id=uuid5(NAMESPACE_URL, name), name=name, size=len(content), page_count=len(pages),
                            chunk_count=len(chunks), ocr_pages=report)
        documents[name] = SimpleNamespace(info=info, index=index)
    return documents, timing


def flatten(hits):
    return [(doc.name, chunk.page, chunk.text) for doc, chunk in hits]


def strategy(engine, request, docs):
    records = [(doc.info, chunk) for doc in docs for chunk in doc.index.chunks]
    if not records:
        return {}
    embed = engine._embed
    query = normalized(embed([request.question]))[0].reshape(1, -1)
    semantic = sorted(((value, doc.info, chunk) for doc in docs
                       for value, chunk in doc.index.search(query, 15)), key=lambda row: -row[0])
    ranked_lexical = sorted(zip(bm25(set(words(request.question)), records), records),
                            key=lambda row: -row[0])
    lexical = [record for value, record in ranked_lexical if value > 0]
    tool = select_tool(request)
    start = perf_counter()
    if tool == "summary":
        groups, _ = summary_batches(engine.settings, summary_scope(request, records))
        adaptive = [item for group in groups for item in group]
    elif tool == "comparison":
        adaptive, _ = comparison_context(engine, request, docs)
    else:
        adaptive = retrieve(engine.settings, embed, request.question, request.previous_questions, docs).hits
    return {"semantic": flatten([(doc, chunk) for _, doc, chunk in semantic]),
            "lexical": flatten(lexical), "hybrid": flatten(adaptive),
            "scores": {
                "semantic": [(doc.name, chunk.page, chunk.text, float(value)) for value, doc, chunk in semantic],
                "bm25": [(doc.name, chunk.page, chunk.text, value) for value, (doc, chunk) in ranked_lexical],
            },
            "adaptive_ms": (perf_counter() - start) * 1000}


def evaluate(args):
    settings = Settings(agent_timeout_seconds=args.timeout, agent_max_calls=args.per_case_calls)
    if args.mode == "live" and not settings.gemini_api_key:
        raise SystemExit("GEMINI_API_KEY is required for live evaluation")
    encoder = SentenceEncoder(settings.embedding_model)
    fresh = args.dataset == "holdout51"
    version = holdout51.VERSION if fresh else VERSION
    docs, timing = (build_indexes(settings, encoder, holdout51.DOCUMENTS, holdout51.RASTER)
                    if fresh else build_indexes(settings, encoder))
    provider = BudgetGemini(settings, args.budget) if args.mode == "live" else EvidenceMock()
    engine = RagEngine(settings, provider, encoder)
    cases = [case for case in (holdout51.CASES if fresh else CASES) if (fresh or args.split == "all" or case.split == args.split)
             and (not args.category or args.category == case.category)
             and (not args.case or case.id in args.case)]
    if not cases:
        raise SystemExit("No matching cases")
    rows = []
    quota = False
    for case in cases:
        selected = [docs[name] for name in case.docs if name in docs]
        row = dict(id=case.id, category=case.category, split=case.split, answerable=case.answerable)
        if len(selected) != len(case.docs):
            rows.append(row | {"state": "not_evaluated", "reason": "fixture unavailable"})
            continue
        request = AskRequest(question=case.question, previous_questions=list(case.previous),
                             tool="comparison" if case.tool == "comparison" else "auto")
        results = strategy(engine, request, selected)
        row["retrieval"] = {f"{name}@{k}": retrieval_metrics(case, hits, k)
                            for name in ("semantic", "lexical", "hybrid") if (hits := results.get(name)) is not None
                            for k in (3, 5, 10, 15)}
        row["retrieval"]["adaptive"] = retrieval_metrics(case, results.get("hybrid", []),
                                                         max(1, len(results.get("hybrid", []))))
        row["retrieval_ms"] = round(results.get("adaptive_ms", 0), 3)
        if args.trace:
            row["diagnostics"] = dict(question=case.question, expected_facts=case.facts,
                                      expected_citations=case.evidence, extracted=flatten(
                                          [(doc.info, chunk) for doc in selected for chunk in doc.index.chunks]),
                                      retrieved=results.get("hybrid", []), scores=results.get("scores"), model=[], ocr=[
                                          (doc.info.name, doc.info.ocr_pages) for doc in selected])
            if isinstance(provider, BudgetGemini):
                provider.trace = row["diagnostics"]["model"]
        if quota or args.mode == "local" and case.tool != "catalog" and case.answerable:
            rows.append(row | {"state": "not_evaluated", "reason": "quota" if quota else "local retrieval only"})
            continue
        if args.mode != "live":
            provider.case = case
        started = perf_counter()
        try:
            answer = engine.answer_for_documents(request, selected)
            if args.mode == "local" and answer.model_calls:
                rows.append(row | {"state": "not_evaluated", "reason": "requires generation"})
                continue
        except BudgetExhausted:
            rows.append(row | {"state": "not_evaluated", "reason": "call budget"})
            continue
        except ProviderUnavailable as error:
            quota = "quota" in str(error).lower()
            rows.append(row | {"state": "execution_error", "reason": "quota" if quota else "provider unavailable"})
            continue
        row.update(score(case, answer, {doc.info.id: doc for doc in selected}))
        rows.append(row | dict(state="evaluated", answer=answer.answer,
                               citations=[item.model_dump(mode="json") for item in answer.citations],
                               actual_tool=answer.tool,
                               expected_tool=case.tool, generation_ms=answer.generation_ms,
                               verification_ms=answer.verification_ms, total_ms=(perf_counter()-started)*1000,
                               model_calls=answer.model_calls))
    return dict(dataset=version, date=datetime.now(timezone.utc).isoformat(), mode=args.mode,
                model=settings.gemini_model, split=args.split, revision=args.label,
                environment=dict(platform=platform.system(), python=platform.python_version(), cpu_count=os.cpu_count()),
                model_calls=getattr(provider, "calls", 0), summary=summarize(rows),
                ingestion={name: latency(values) for name, values in timing.items()}, cases=rows)


def summarize(rows):
    evaluated = [row for row in rows if row["state"] == "evaluated"]
    answerable = [row for row in evaluated if row["answerable"]]
    unanswerable = [row for row in evaluated if not row["answerable"]]

    def ratio(count, total):
        return count / total if total else None

    correct = lambda row: row["classification"] in {"correct", "correct_abstention"}
    totals = Counter()
    for row in evaluated:
        for key in ("correct_citations", "cited", "provenance", "evidence_covered", "expected_evidence"):
            totals[key] += row[key]
    retrieval = {}
    for key in sorted({key for row in rows for key in row.get("retrieval", {})}):
        values = [row["retrieval"][key] for row in rows if row.get("retrieval", {}).get(key) is not None]
        if values:
            retrieval[key] = {metric: mean(value[metric] for value in values) for metric in values[0]}
    precision = ratio(totals["correct_citations"], totals["cited"])
    recall = ratio(totals["evidence_covered"], totals["expected_evidence"])
    return dict(n=len(evaluated), selected=len(rows), completion=ratio(len(evaluated), len(rows)),
                execution_errors=sum(row["state"] == "execution_error" for row in rows),
                strict_accuracy=ratio(sum(map(correct, evaluated)), len(evaluated)),
                strict_all_selected=ratio(sum(map(correct, evaluated)), len(rows)),
                partial_credit=ratio(sum(row["credit"] for row in evaluated), len(evaluated)),
                answerable_accuracy=ratio(sum(map(correct, answerable)), len(answerable)),
                abstention_accuracy=ratio(sum(map(correct, unanswerable)), len(unanswerable)),
                incorrect_refusal_rate=ratio(sum(row["classification"] == "incorrect_abstention" for row in answerable), len(answerable)),
                citation_correctness=precision, citation_completeness=recall,
                citation_f1=2 * precision * recall / (precision + recall) if precision and recall else None,
                citation_provenance=ratio(totals["provenance"], totals["cited"]),
                unsupported_claim_rate=None, human_review=sum(row["needs_human_review"] for row in evaluated),
                per_category={kind: {"n": len(group), "strict_accuracy": mean(correct(row) for row in group)}
                              for kind in sorted({row["category"] for row in evaluated})
                              if (group := [row for row in evaluated if row["category"] == kind])},
                support=dict(Counter(row["support"] for row in evaluated)), retrieval=retrieval,
                latency=latency([row["total_ms"] for row in evaluated]),
                factual_latency=latency([row["total_ms"] for row in evaluated if row["category"] == "factual"]),
                generation_latency=latency([row["generation_ms"] for row in evaluated if row["model_calls"]]),
                verification_latency=latency([row["verification_ms"] for row in evaluated if row["model_calls"]]))


def write_reports(report, output, baseline=None):
    output.parent.mkdir(parents=True, exist_ok=True)
    output.with_suffix(".json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    with output.with_suffix(".csv").open("w", newline="", encoding="utf-8") as handle:
        fields = sorted({key for row in report["cases"] for key in row if key != "retrieval"})
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(report["cases"])
    lines = [f"# {report['revision']} · {report['mode']} · {report['dataset']}", "",
             "| Metric | Baseline | Current |", "| --- | ---: | ---: |"]
    old = baseline["summary"] if baseline else {}
    for key in ("n", "completion", "strict_accuracy", "strict_all_selected", "partial_credit", "citation_correctness",
                "citation_completeness", "citation_provenance", "abstention_accuracy", "human_review"):
        def display(value):
            return "Not evaluated" if value is None else f"{value:.4g}"
        lines.append(f"| {key} | {display(old.get(key))} | {display(report['summary'][key])} |")
    lines += ["", "Fact matching is an automated proxy. Rubric-flagged answers require human review.",
              "Mocked and local runs do not measure live model accuracy."]
    output.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--mode", choices=["local", "mocked", "live"], default="local")
    cli.add_argument("--dataset", choices=["phase5", "holdout51"], default="phase5")
    cli.add_argument("--trace", action="store_true", help="Include synthetic evidence and parsed model outputs")
    cli.add_argument("--split", choices=["all", "development", "holdout"], default="all")
    cli.add_argument("--category")
    cli.add_argument("--case", nargs="+")
    cli.add_argument("--budget", type=int, default=0)
    cli.add_argument("--timeout", type=int, default=25)
    cli.add_argument("--per-case-calls", type=int, default=2)
    cli.add_argument("--label", default="working-tree")
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--baseline", type=Path)
    args = cli.parse_args()
    if args.mode == "live" and not 1 <= args.budget <= 25:
        cli.error("Live runs require an explicit budget between 1 and 25 provider calls")
    if args.baseline:
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    else:
        baseline = None
    report = evaluate(args)
    if baseline and (baseline["mode"], baseline["dataset"], [row["id"] for row in baseline["cases"]]) != (
            report["mode"], report["dataset"], [row["id"] for row in report["cases"]]):
        cli.error("baseline must use the same mode, dataset version, and case IDs")
    write_reports(report, args.out, baseline)
    print(f"{report['mode']}: {report['summary']['n']}/{report['summary']['selected']} evaluated; "
          f"{report['model_calls']} live API attempts; {args.out}.json")


if __name__ == "__main__":
    main()
