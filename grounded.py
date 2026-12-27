"""A conservative, dependency-free checker for answer grounding."""

import argparse
import json
import re
import sys
import unicodedata
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional


VERDICTS = ("supported", "not_supported", "uncertain", "contradicted")
# This threshold retrieves possible evidence; it never establishes support.
MIN_OVERLAP = 0.3
STOP_WORDS = frozenset(
    "a an the and or but of for to from in on at by with as "
    "is are was were be been being it its this that these those "
    "you your we our can may will must yes sure".split()
)
NUMBER_WORDS = dict(zip(
    "one two three four five six seven eight nine ten eleven twelve".split(),
    range(1, 13),
))
NEGATIONS = frozenset(
    "not no never cannot can't won't isn't aren't doesn't don't without".split()
)
ABBREVIATIONS = frozenset("e.g. i.e. etc. vs. mr. mrs. dr.".split())


def split_claims(text: str) -> List[str]:
    """Treat each sentence or nonempty line as one claim, preserving its wording.

    Do not split on 'and': that can detach conditions from the facts they limit.
    Recognize a few common abbreviations; quotations still need manual review.
    """
    claims = []
    start = 0
    for boundary in re.finditer(r"(?<=[.!?])\s+|\n+", text):
        part = text[start:boundary.start()].strip()
        if part and part.rsplit(None, 1)[-1].casefold() in ABBREVIATIONS:
            continue
        if part:
            claims.append(part)
        start = boundary.end()
    tail = text[start:].strip()
    if tail:
        claims.append(tail)
    return claims


def _normalize(text: str) -> str:
    # Keep internal punctuation, negation, numbers, and word order intact.
    text = unicodedata.normalize("NFC", text).casefold().strip()
    return " ".join(text.removesuffix(".").split())


def _content_words(text: str) -> set:
    return set(re.findall(r"\b\w+(?:['’.-]\w+)*\b", _normalize(text))) - STOP_WORDS


def _overlap(left: set, right: set) -> float:
    union = left | right
    return len(left & right) / len(union) if union else 0.0


def _numbers(text: str) -> set:
    pattern = r"\b(?:\d+(?:\.\d+)?|" + "|".join(NUMBER_WORDS) + r")\b"
    return {
        Decimal(str(NUMBER_WORDS.get(token, token)))
        for token in re.findall(pattern, text.casefold())
    }


def _negations(text: str) -> set:
    text = re.sub(r"\bcan\s+not\b", "cannot", text.casefold().replace("’", "'"))
    return set(re.findall(r"\b[a-z]+(?:'[a-z]+)?\b", text)) & NEGATIONS


def _contradiction_reason(claim: str, passage: str) -> str:
    """Signals for related sentences only; these do not model semantic scope."""
    reasons = []
    claim_numbers, passage_numbers = _numbers(claim), _numbers(passage)
    if (claim_numbers - passage_numbers) and (passage_numbers - claim_numbers):
        claim_values = ", ".join(format(n.normalize(), "f") for n in sorted(claim_numbers))
        passage_values = ", ".join(format(n.normalize(), "f") for n in sorted(passage_numbers))
        reasons.append("Number differs: answer says {}; reference says {}.".format(
            claim_values, passage_values
        ))
    claim_negations, passage_negations = _negations(claim), _negations(passage)
    if bool(claim_negations) != bool(passage_negations):
        reasons.append("Polarity differs: answer negation {}; reference negation {}.".format(
            ", ".join(sorted(claim_negations)) or "(none)",
            ", ".join(sorted(passage_negations)) or "(none)",
        ))
    return " ".join(reasons)


def check(reference: str, answer: str) -> List[Dict[str, object]]:
    """Return one verdict per answer sentence, in input order.

    'supported' requires a complete normalized reference-sentence match.
    'contradicted' flags unmatched numbers on both sides or differing negation.
    'uncertain' means related wording exists, but support is not established.
    'not_supported' means no sufficiently related evidence was found, not false.

    An empty answer has no claims. With an empty reference, every claim is
    not_supported. Inputs are plain text; neither input is executed or sent away.
    """
    passages = split_claims(reference)
    normalized = [_normalize(passage) for passage in passages]
    words = [_content_words(passage) for passage in passages]
    results = []

    for claim in split_claims(answer):
        claim_words = _content_words(claim)
        claim_normalized = _normalize(claim)
        # Ignore a standalone reply, but keep 'no' inside substantive claims.
        if not claim_words or claim_normalized.rstrip(".!?") == "no":
            continue
        if claim_normalized in normalized:
            index = normalized.index(claim_normalized)
            results.append({
                "claim": claim,
                "verdict": "supported",
                "reference_excerpt": passages[index],
                "reason": "Matches a complete reference sentence after case and whitespace normalization.",
            })
            continue

        scores = [_overlap(claim_words, passage_words) for passage_words in words]
        best = max(range(len(scores)), key=scores.__getitem__) if scores else None
        related = (
            best is not None
            and scores[best] >= MIN_OVERLAP
            and len(claim_words & words[best]) >= 2
        )
        contradiction = _contradiction_reason(claim, passages[best]) if related else ""
        results.append({
            "claim": claim,
            "verdict": "contradicted" if contradiction else "uncertain" if related else "not_supported",
            # A related excerpt is a review candidate, not proof.
            "reference_excerpt": passages[best] if related else None,
            "reason": contradiction or (
                "Related wording found, but support is unverified. Check changed or added details."
                if related else
                "No sufficiently similar reference sentence found; this does not prove the claim false."
            ),
        })

    return results


def report(reference: str, answer: str, required: Optional[List[str]] = None) -> Dict[str, object]:
    claims = check(reference, answer)
    output = {
        "claims": claims,
        "summary": {
            verdict: sum(claim["verdict"] == verdict for claim in claims)
            for verdict in VERDICTS
        },
    }
    if required is not None:
        missing = []
        for fact in required:
            if not fact.strip():
                continue
            matches = check(reference=answer, answer=fact)
            # A contradiction still addresses the fact; this checks omissions,
            # not correctness. No result (e.g. filler) cannot establish coverage.
            if not matches or any(match["verdict"] == "not_supported" for match in matches):
                missing.append(fact.strip())
        output["missing_required"] = missing
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, help="UTF-8 reference text file")
    parser.add_argument("--answer", type=Path, help="UTF-8 answer text file")
    parser.add_argument("--required", type=Path, help="UTF-8 file with one required fact per line")
    parser.add_argument("--examples", action="store_true", help="run the five bundled examples")
    args = parser.parse_args()
    if args.examples and (args.reference or args.answer):
        parser.error("use --examples without --reference or --answer")
    if not args.examples and not (args.reference and args.answer):
        parser.error("provide both --reference and --answer, or use --examples")

    try:
        required = args.required.read_text(encoding="utf-8").splitlines() if args.required else None
        if args.examples:
            examples_dir = Path(__file__).resolve().parent / "examples"
            reference = (examples_dir / "policy.txt").read_text(encoding="utf-8")
            cases = json.loads((examples_dir / "cases.json").read_text(encoding="utf-8"))
            output = [
                {"name": case["name"], **report(reference, case["answer"], required)}
                for case in cases
            ]
        else:
            output = report(
                args.reference.read_text(encoding="utf-8"),
                args.answer.read_text(encoding="utf-8"),
                required,
            )
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        print("error: {}".format(error), file=sys.stderr)
        return 2

    print(json.dumps(output, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
