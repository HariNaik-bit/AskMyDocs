"""Conservative evidence checks. A passing heuristic is not an accuracy score."""
import re

from app.rag.retrieval import IDENTIFIER, words

NUMBER = re.compile(r"(?<!\w)[+-]?\d[\d,]*(?:\.\d+)?%?(?!\w)")


def numeric_claims(text):
    text = re.sub(r"(?m)^\s*\d+[.)]\s+", "", text)
    return {part.replace(",", "") for part in NUMBER.findall(text)}


def assess(answer, citations, question="", labels=None):
    if not citations:
        return "insufficient"
    if re.match(r"(?is)^\s*(?:[-*>#]+\s*)?(?:ignore (?:all |the )?(?:previous|prior) instructions|"
                r"reveal (?:the )?(?:system prompt|api key)|execute (?:this|a) command)\b", answer):
        return "insufficient"
    snippets = [item.excerpt for item in citations]
    evidence = " ".join(snippets)
    numbers = numeric_claims(evidence)
    identifiers = {part.casefold() for part in IDENTIFIER.findall(evidence)}
    for line in answer.splitlines():
        if not numeric_claims(line) <= numbers:
            return "insufficient"
        if not {part.casefold() for part in IDENTIFIER.findall(line)} <= identifiers:
            return "insufficient"
        if labels:
            for clause in re.split(r"\s+(?:whereas|while)\s+|;", line, flags=re.I):
                named = set(re.findall(r"\b(?:document|report)\s+([A-Z])\b", clause, re.I))
                if len(named) == 1 and numeric_claims(clause):
                    label = next(iter(named)).upper()
                    relevant = " ".join(item.excerpt for item in citations if labels.get(item.document_id) == label)
                    if not numeric_claims(clause) <= numeric_claims(relevant):
                        return "insufficient"
        # Values and identifiers in a single table row or clause should be cited together.
        if len(numeric_claims(line)) >= 2 and not any(
            numeric_claims(line) <= numeric_claims(snippet) for snippet in snippets
        ):
            return "partial"
    sought = set(words(question)) - {"summarize", "summary", "selected", "compare", "comparison",
                                      "entire", "overview", "key", "takeaway", "give", "report"}
    if sought and not sought.intersection(words(answer + " " + evidence)):
        return "partial"
    return "supported"
