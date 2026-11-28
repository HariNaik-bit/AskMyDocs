import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from app.rag.index import normalized
from app.services.layout import ROW_CODE

IDENTIFIER = re.compile(r"\b[A-Za-z]{1,8}[-.]?\d{1,6}(?:\.\d+)*\b")
SECTIONS = re.compile(r"\b(?:section|chapter|part)\s+(\d+(?:\.\d+)*)\b", re.I)
NUMBERED_LINE = re.compile(r"^(\d{1,4})[.)]\s+(.+)$")
STOP = set("what which why when how the a an for in this that it is are was were does do of to with and all list "
           "tell me about please document pdf explain required suitable recommended suggested mentioned include "
           "project projects technologies information show should their students roles".split())


def words(text, stop=STOP):
    def stem(word):
        if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
            return word[:-1]
        return word
    return [stem(word) for word in re.findall(r"[^\W_]+", text.lower()) if word not in stop and not word.isdigit()]


def topic_words(text):
    return set(words(text, STOP - {"project", "projects"}))


def intent(question, previous):
    question = question.lower().strip()
    if re.search(r"\b(summarize|summary|overview|main points)\b", question):
        return "overview"
    if not re.search(r"\b(for|suitable|using|except|from section|in section)\b", question) and (
        re.match(r"(?:please )?(?:list|enumerate)\b", question)
        or re.match(r"what (?:are|were) (?:the |all )?(?:recommended|suggested)\b", question)
    ):
        return "complete_list"
    if re.search(r"\b(which|section|chapter|suitable|recommended for|present)\b", question):
        return "section"
    if previous and re.search(r"^(and\b|what about\b)|\b(it|they|that one)\b", question):
        return "follow_up"
    return "focused"


def table_cells(chunk):
    lines = chunk.text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("Table columns: "):
            cells = [tuple(pair.split(": ", 1)) for pair in lines[i + 1:] if ": " in pair]
            return line.removeprefix("Table columns: "), cells
    return "", []


@dataclass
class Retrieval:
    mode: str
    hits: list
    truncated: bool = False
    catalog: bool = False


def bm25(query, records, frequencies=None):
    if frequencies is None:
        frequencies = [Counter(words(chunk.text)) for _, chunk in records]
    lengths = [sum(row.values()) for row in frequencies]
    total = len(frequencies)
    average = sum(lengths) / max(total, 1) or 1
    scores = [0.] * total
    for term in query:
        count = sum(term in row for row in frequencies)
        if not count:
            continue
        idf = math.log(1 + (total - count + .5) / (count + .5))
        for i, row in enumerate(frequencies):
            value = row[term]
            if value:
                scores[i] += idf * value * 2.2 / (value + 1.2 * (.25 + .75 * lengths[i] / average))
    return scores


def explicit_rows(question, records):
    """Return complete matching catalog rows only when identifiable by their own keys."""
    topics = topic_words(question)
    if not topics:
        return []
    groups = defaultdict(list)
    for position, (doc, chunk) in enumerate(records):
        header, cells = table_cells(chunk)
        if len(cells) < 2:
            lines = chunk.text.splitlines()
            item = NUMBERED_LINE.fullmatch(lines[-1]) if lines else None
            if item and lines[0].startswith("Section: ") and topics & topic_words(lines[0]):
                groups[doc.id, lines[0]].append((position, item[1], item[2]))
            continue
        item = catalog_table_item(topics, cells)
        if item is None:
            continue
        groups[doc.id, header].append((position, *item))
    return [item for group in groups.values() if len(group) >= 2 for item in group]


def catalog_table_item(topics, cells):
    (first_label, first), (second_label, second) = cells[:2]
    keyed = bool(ROW_CODE.fullmatch(first) or first.isdigit()
                 and topic_words(first_label) & {"id", "number", "no", "code"})
    if keyed and topics & topic_words(second_label):
        return first, second
    if topics & topic_words(first_label) and first:
        return first, ""
    return None


def retrieve(settings, embed, question, previous, documents, *, semantic_only=False):
    mode = "focused" if semantic_only else intent(question, previous)
    records = []
    starts = []
    for doc in documents:
        starts.append(len(records))
        records.extend((doc.info, chunk) for chunk in doc.index.chunks)
    if not records:
        return Retrieval(mode, [])

    # A bounded catalog pass checks keys across continuation pages before generation.
    if mode == "complete_list":
        catalog = explicit_rows(question, records)
        if catalog:
            hits, truncated = budgeted(settings, records, [i for i, _, _ in catalog])
            return Retrieval(mode, hits, truncated, catalog=True)

    ids = {item.upper() for item in IDENTIFIER.findall(question)}
    if not ids and mode == "follow_up":
        previous_ids = {item.upper() for item in IDENTIFIER.findall(previous[-1])}
        if len(previous_ids) == 1:
            ids = previous_ids
    hinted_sections = SECTIONS.findall(question)
    primary, mentions = set(), set()
    if ids or hinted_sections:
        for i, (_, chunk) in enumerate(records):
            _, cells = table_cells(chunk)
            leading = cells[0][1].upper() if cells else chunk.text.splitlines()[-1].split(" ", 1)[0].upper()
            found = {item.upper() for item in IDENTIFIER.findall(chunk.text)}
            if leading in ids or any(re.search(rf"(?im)^\s*(?:Section:\s*)?(?:section\s+)?{re.escape(item)}(?:[.:]\s|\s|$)", chunk.text)
                                     for item in hinted_sections):
                primary.add(i)
            if ids & found:
                mentions.add(i)
        if ids and not (mentions or primary):
            return Retrieval(mode, [])

    query_terms = set(words(question))
    if mode == "follow_up":
        query_terms.update(words(previous[-1]))
    frequencies = [Counter(words(chunk.text)) for _, chunk in records]
    lexical = bm25(query_terms, records, frequencies)
    lex_scale = max(lexical) or 1
    lexical_hit_count = [len(query_terms.intersection(row)) for row in frequencies]
    vectors = normalized(embed([question] + (
        [f"{question} Context: {previous[-1]}"] if mode == "follow_up" else [])))
    semantic = [0.] * len(records)
    for start, doc in zip(starts, documents, strict=True):
        if not doc.index.chunks:
            continue
        for vector in vectors:
            scores, positions = doc.index.index.search(vector.reshape(1, -1),
                                                       min(len(doc.index.chunks), max(settings.retrieval_count * 3, 18)))
            for score, index in zip(scores[0], positions[0]):
                if index >= 0:
                    semantic[start + index] = max(float(score), semantic[start + index])
    candidates = [i for i in range(len(records)) if i in primary or i in mentions
                  or (not ids or hinted_sections) and (
                      semantic[i] >= settings.min_similarity or
                      lexical_hit_count[i] >= (2 if len(query_terms) > 1 else 1))]
    candidates.sort(key=lambda i: (i in primary, i in mentions, semantic[i] + .35 * lexical[i] / lex_scale),
                    reverse=True)
    if primary and ids and not re.search(r"\b(where|which|suitable|recommended for)\b", question, re.I):
        candidates = [i for i in candidates if i in primary]
    if mode == "overview":
        # Small documents fit in source order; for larger ones take representatives across pages first.
        if sum(len(chunk.text) for _, chunk in records) <= settings.rag_context_chars:
            candidates = list(range(len(records)))
        else:
            pages = {}
            for i, (doc, chunk) in enumerate(records):
                key = (doc.id, chunk.page)
                if key not in pages or semantic[i] > semantic[pages[key]]:
                    pages[key] = i
            candidates = list(dict.fromkeys([*pages.values(), *candidates, *range(len(records))]))
    elif mode in {"complete_list", "section"}:
        anchored = [i for i in candidates if lexical_hit_count[i] == len(query_terms)] if query_terms else []
        seeds = (anchored or candidates)[:settings.retrieval_count]
        sections = {(records[i][0].id, records[i][1].text.splitlines()[0]) for i in seeds
                    if records[i][1].text.startswith("Section: ")
                    and (mode == "complete_list" or query_terms.intersection(words(records[i][1].text.splitlines()[0])))}
        neighbors = [j for i in seeds for j in (i - 1, i + 1)
                     if 0 <= j < len(records) and records[j][0].id == records[i][0].id]
        section_matches = [i for i, (doc, chunk) in enumerate(records)
                           if chunk.text and (doc.id, chunk.text.splitlines()[0]) in sections]
        cross_refs = {(records[i][0].id, item.upper()) for i in seeds[:3]
                      for item in IDENTIFIER.findall(records[i][1].text)}
        referenced_rows = [i for i, (doc, chunk) in enumerate(records)
                           if (cells := table_cells(chunk)[1]) and (doc.id, cells[0][1].upper()) in cross_refs]
        remaining = candidates if mode == "complete_list" or not anchored else anchored
        candidates = list(dict.fromkeys([*seeds, *referenced_rows, *neighbors, *section_matches, *remaining]))
    else:
        if primary:
            candidates = [i for i in candidates if i in primary] + [i for i in candidates if i not in primary]
        candidates = candidates[:settings.retrieval_count]
    hits, truncated = budgeted(settings, records, candidates)
    return Retrieval(mode, hits, truncated)


def budgeted(settings, records, positions):
    used = 0
    seen = set()
    hits = []
    truncated = False
    for position in positions:
        doc, chunk = records[position]
        key = (doc.id, " ".join(chunk.text.split()))
        if key in seen:
            continue
        if len(hits) >= settings.rag_context_chunks or used + len(chunk.text) > settings.rag_context_chars:
            truncated = True
            continue
        seen.add(key)
        used += len(chunk.text)
        hits.append((doc, chunk))
    return hits, truncated
