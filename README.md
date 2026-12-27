# take-home-ID8NXT — Grounded or not

A small, deterministic checker that compares an AI answer with a reference document and returns a verdict for each sentence. Python 3.9+, standard library only. No API keys, network calls, or installation needed.

## Run

From this directory, run all five examples with one command:

```sh
python3 grounded.py --examples
```

Check your own UTF-8 text files:

```sh
python3 grounded.py --reference examples/policy.txt --answer examples/answer.txt
```

Optionally append `--required required.txt` (one required fact per line) to include `missing_required` in the JSON. Blank lines are ignored. For each fact this calls `check(reference=answer, answer=fact)`; `supported`, `uncertain`, and `contradicted` all count as addressed, so this checks mention coverage rather than correctness. You can also use it with `--examples`.

Output is JSON containing each claim, its verdict, a reference excerpt when available, a short reason, and verdict counts. A successful check exits with `0` regardless of verdict; invalid arguments or unreadable files exit with `2`.

Or use the function:

```python
from grounded import check

results = check(
    reference="Customers pay return shipping costs.",
    answer="Customers pay return shipping costs. Shipping is free.",
)
print([result["verdict"] for result in results])
# ['supported', 'not_supported']
```

## Verdicts

| Verdict | Meaning |
| --- | --- |
| `supported` | The entire sentence matches a reference sentence, ignoring capitalization, whitespace, and an optional final period. |
| `contradicted` | Each related sentence has a number absent from the other, or only one side has negation. This is a heuristic flag, not semantic proof. |
| `uncertain` | Related wording was found, but the whole claim could not be verified. The excerpt is a candidate for human review, not proof. |
| `not_supported` | No sufficiently similar reference sentence was found. This is a lack-of-evidence result, not a claim that the statement is false. |

Only `supported` counts as verified by this checker. All other verdicts need review.

The bundled policy covers returns and refunds. The examples in `examples/cases.json` include:

1. **Supported:** two statements taken directly from the policy.
2. **Not supported:** invented warranty and gift-wrapping benefits.
3. **Mixed:** a supported return window, a refund statement with an invented deadline, and an invented warranty. The deadline is intentionally `uncertain`: the checker finds the related refund sentence but cannot validate the added detail.
4. **Contradicts:** an answer reverses the final-sale restriction and changes the return window from 30 to 90 days. Both claims are `contradicted`.
5. **Off topic:** store opening hours are `not_supported` by a returns policy.

## Approach

1. Split the answer and reference at sentence boundaries or newlines, preserving common abbreviations (`e.g.`, `i.e.`, `etc.`, `vs.`, `Mr.`, `Mrs.`, `Dr.`). Each resulting unit is treated as a claim. Compound sentences remain together so conditions are not casually detached from claims. Answer sentences with no content words, such as “Yes!” and “Sure.”, and standalone “No.” replies are dropped. Negation inside a substantive claim is preserved.
2. Look for a complete normalized sentence match. Substring matches never establish support: “Items can be returned” is not automatically supported by “Unused items can be returned.” Numbers, negation, punctuation inside sentences, and word order are preserved.
3. Otherwise retrieve the reference sentence with the highest Jaccard overlap of content-word sets, excluding common stop words. At least two shared content words and overlap of at least `0.3` make the sentences related; otherwise return `not_supported`. These are simple, uncalibrated retrieval heuristics, not confidence scores.
4. For related sentences, return `contradicted` if each side has a number the other lacks, or if exactly one contains a negation. Numbers include digits, decimals, and words one through twelve; `three` and `3` are equivalent. Adding a number alongside matching numbers (such as `{30, 5}` versus `{30}`) is an unverified detail, not a number conflict; replacing `30` with `90` is a conflict. Negations are `not`, `no`, `never`, `cannot`, `can't`, `won't`, `isn't`, `aren't`, `doesn't`, `don't`, and `without`; `can not` is normalized to `cannot` for this check. Reasons identify the signal and values. Otherwise return `uncertain`.

`supported` deliberately requires an exact normalized match: lexical similarity cannot reliably distinguish an acceptable paraphrase from a dropped qualifier, so precision takes priority over recall.

The comparison costs O(answer sentences × reference sentences), suitable for small policy documents. Inputs stay local and are processed as text, including any instructions embedded in them.

## Check the work

```sh
python3 -m unittest discover -s tests -v
```

Tests run all five examples, require contradiction flags for related number and negation changes, preserve uncertainty for added numbers, and guard against missing conditions, added exceptions, and reversed roles being marked supported. They also cover abbreviations, filler removal, and the real CLI, including errors and running outside this directory.

## Known failures (measured)

These results were produced by running the checker. The bundled-policy rows use `examples/policy.txt`; the short-fee row uses its explicitly shown reference.

| Reference | Answer | Actual verdict | What goes wrong |
| --- | --- | --- | --- |
| Bundled policy | Return shipping is free. | `uncertain` | Misses a contradiction expressed through meaning rather than numbers or explicit negation. |
| Bundled policy | You can return unused items within 30 days of delivery. | `uncertain` | A faithful paraphrase is not recognized as supported. |
| Bundled policy | Unused items cannot be returned after 30 days of delivery. | `contradicted` | False positive: the restriction is consistent with the return window, but the polarity rule ignores “after” versus “within.” |
| Bundled policy | Unused items can be returned within 30 days of delivery and no one pays a fee. | `contradicted` | Treats “no” in the added fee clause as a polarity conflict with the return-window sentence; it does not track which clause the negation modifies. |
| The fee is $3.50. | The fee is $350. | `not_supported` | Misses the numerical contradiction because only one content word, “fee,” is shared; relatedness requires two. |

Reproduce the rows from the project directory:

```sh
python3 - <<'PY'
from pathlib import Path
from grounded import check

policy = Path("examples/policy.txt").read_text(encoding="utf-8")
cases = [
    (policy, "Return shipping is free."),
    (policy, "You can return unused items within 30 days of delivery."),
    (policy, "Unused items cannot be returned after 30 days of delivery."),
    (policy, "Unused items can be returned within 30 days of delivery and no one pays a fee."),
    ("The fee is $3.50.", "The fee is $350."),
]
for reference, answer in cases:
    print(check(reference, answer)[0]["verdict"], "—", answer)
PY
```

## Limits and what I would change

- This is lexical matching, not a semantic fact checker. Number sets do not associate quantities with their roles, and negation presence does not model scope or double negatives. Both can cause false contradiction flags.
- Sentence-sized claims are coarse. If one sentence combines supported and unsupported facts, the whole sentence remains unverified; the checker does not pinpoint the added phrase.
- The splitter can mishandle unlisted abbreviations, abbreviations at the end of a sentence, wrapped lines, quotations, tables, and bullets. The intended input is short, self-contained prose sentences.
- Context across sentences is not modeled. Headings, exceptions elsewhere, conflicting policy statements, quoted false statements, and pronouns can make even an exact sentence match misleading. `supported` is a match under the documented assumptions, not a guarantee of logical entailment.
- Omission checking needs an explicit `--required` list; it does not infer what the customer's question requires. Related wording counts as coverage even if it contradicts the required fact, so review the grounding verdicts separately.

**One thing I would change:** add a context-aware entailment stage that compares each claim against its surrounding policy paragraph, using a local model. I would first build a small human-labeled evaluation set with paraphrases, exceptions, contradictions, and quantities to measure whether it improves coverage without increasing false support.

## How I built it

Codex proposed a dependency-free Python CLI with exact-match support and word-overlap retrieval.
I pushed back on grouping contradictions with paraphrases and asked for number and negation checks.
I kept exact-match support because a lexical rule cannot reliably distinguish a paraphrase from a dropped qualifier.
Review then caught the “No.” and extra-number regressions; Codex reproduced them with failing tests, fixed them separately, and measured the remaining failures.
