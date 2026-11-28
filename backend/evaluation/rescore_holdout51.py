"""Report the Phase 5.1 holdout with the Q104 inflection admitted, offline."""
import argparse
import json
from dataclasses import replace
from pathlib import Path

from evaluation import holdout51
from evaluation.metrics import contains

VERSION = "phase51-holdout-rubric-v2"


def rescore(report):
    if report["dataset"] != holdout51.VERSION or report["mode"] != "live":
        raise ValueError("Use an original live Phase 5.1 holdout report")
    original = next(case for case in holdout51.CASES if case.id == "Q104")
    corrected = replace(original, facts=(*original.facts[:1], ("drain", "draining"), *original.facts[2:]))
    score = report["summary"]
    row = next((case for case in report["cases"] if case["id"] == corrected.id and case["state"] == "evaluated"), None)
    matched = bool(row and all(any(contains(row["answer"], variant) for variant in fact)
                               for fact in corrected.facts))
    change = bool(matched and row["classification"] == "partially_correct")
    n = score["n"]
    return {"rubric": VERSION, "n": n, "updated_case": corrected.id if change else None,
            "original_strict": score["strict_accuracy"],
            "rescored_strict": score["strict_accuracy"] + int(change) / n if n else None}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("original_report", type=Path)
    report = json.loads(cli.parse_args().original_report.read_text(encoding="utf-8"))
    print(json.dumps(rescore(report), indent=2))
