"""A conservative, dependency-free checker for answer grounding."""

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import Dict, List


VERDICTS = ("supported", "not_supported", "uncertain")
# This threshold retrieves possible evidence; it never establishes support.
MIN_OVERLAP = 0.3
STOP_WORDS = frozenset(
    "a an the and or but of for to from in on at by with as "
    "is are was were be been being it its this that these those "
    "you your we our can may will must".split()
)


def split_claims(text: str) -> List[str]:
    """Treat each sentence or nonempty line as one claim, preserving its wording.

    Do not split on 'and': that can detach conditions from the facts they limit.
    This intentionally small splitter does not handle abbreviations or quotations.
    """
    parts = re.split(r"(?<=[.!?])\s+|\n+", text.strip())
    return [part.strip() for part in parts if part.strip()]


def _normalize(text: str) -> str:
    # Keep internal punctuation, negation, numbers, and word order intact.
    text = unicodedata.normalize("NFC", text).casefold().strip()
    return " ".join(text.removesuffix(".").split())


def _content_words(text: str) -> set:
    return set(re.findall(r"\b\w+(?:['’.-]\w+)*\b", _normalize(text))) - STOP_WORDS


def _overlap(left: set, right: set) -> float:
    union = left | right
    return len(left & right) / len(union) if union else 0.0


def check(reference: str, answer: str) -> List[Dict[str, object]]:
    """Return one verdict per answer sentence, in input order.

    'supported' requires a complete normalized reference-sentence match.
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
        claim_normalized = _normalize(claim)
        if claim_normalized in normalized:
            index = normalized.index(claim_normalized)
            results.append({
                "claim": claim,
                "verdict": "supported",
                "reference_excerpt": passages[index],
                "reason": "Matches a complete reference sentence after case and whitespace normalization.",
            })
            continue

        claim_words = _content_words(claim)
        scores = [_overlap(claim_words, passage_words) for passage_words in words]
        best = max(range(len(scores)), key=scores.__getitem__) if scores else None
        related = (
            best is not None
            and scores[best] >= MIN_OVERLAP
            and len(claim_words & words[best]) >= 2
        )
        results.append({
            "claim": claim,
            "verdict": "uncertain" if related else "not_supported",
            # For uncertain claims this is a review candidate, not proof.
            "reference_excerpt": passages[best] if related else None,
            "reason": (
                "Related wording found, but support is unverified. Check changed or added details."
                if related else
                "No sufficiently similar reference sentence found; this does not prove the claim false."
            ),
        })

    return results


def report(reference: str, answer: str) -> Dict[str, object]:
    claims = check(reference, answer)
    return {
        "claims": claims,
        "summary": {
            verdict: sum(claim["verdict"] == verdict for claim in claims)
            for verdict in VERDICTS
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, help="UTF-8 reference text file")
    parser.add_argument("--answer", type=Path, help="UTF-8 answer text file")
    parser.add_argument("--examples", action="store_true", help="run the three bundled examples")
    args = parser.parse_args()
    if args.examples and (args.reference or args.answer):
        parser.error("use --examples by itself")
    if not args.examples and not (args.reference and args.answer):
        parser.error("provide both --reference and --answer, or use --examples")

    try:
        if args.examples:
            examples_dir = Path(__file__).resolve().parent / "examples"
            reference = (examples_dir / "policy.txt").read_text(encoding="utf-8")
            cases = json.loads((examples_dir / "cases.json").read_text(encoding="utf-8"))
            output = [
                {"name": case["name"], **report(reference, case["answer"])}
                for case in cases
            ]
        else:
            output = report(
                args.reference.read_text(encoding="utf-8"),
                args.answer.read_text(encoding="utf-8"),
            )
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        print("error: {}".format(error), file=sys.stderr)
        return 2

    print(json.dumps(output, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
