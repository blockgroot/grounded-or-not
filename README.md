# take-home-ID8NXT — Grounded or not

A small, deterministic checker that compares an AI answer with a reference document and returns a verdict for each sentence. Python 3.9+, standard library only. No API keys, network calls, or installation needed.

## Run

From this directory, run all three original examples with one command:

```sh
python3 grounded.py --examples
```

Check your own UTF-8 text files:

```sh
python3 grounded.py --reference examples/policy.txt --answer examples/answer.txt
```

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
| `uncertain` | Related wording was found, but the whole claim could not be verified. The excerpt is a candidate for human review, not proof. |
| `not_supported` | No sufficiently similar reference sentence was found. This is a lack-of-evidence result, not a claim that the statement is false. |

Only `supported` counts as verified by this checker. Both other verdicts need review.

The bundled policy covers returns and refunds. The examples in `examples/cases.json` include:

1. **Supported:** two statements taken directly from the policy.
2. **Not supported:** invented warranty and gift-wrapping benefits.
3. **Mixed:** a supported return window, a refund statement with an invented deadline, and an invented warranty. The deadline is intentionally `uncertain`: the checker finds the related refund sentence but cannot validate the added detail.

## Approach

1. Split the answer and reference at sentence boundaries or newlines. Each resulting unit is treated as a claim. Compound sentences remain together so conditions are not casually detached from claims.
2. Look for a complete normalized sentence match. Substring matches never establish support: “Items can be returned” is not automatically supported by “Unused items can be returned.” Numbers, negation, punctuation inside sentences, and word order are preserved.
3. Otherwise retrieve the reference sentence with the highest Jaccard overlap of content-word sets, excluding common stop words. At least two shared content words and overlap of at least `0.3` produce `uncertain`; otherwise return `not_supported`. These are simple, uncalibrated retrieval heuristics, not confidence scores.

`supported` deliberately requires an exact normalized match: lexical similarity cannot reliably distinguish an acceptable paraphrase from a dropped qualifier, so precision takes priority over recall.

The comparison costs O(answer sentences × reference sentences), suitable for small policy documents. Inputs stay local and are processed as text, including any instructions embedded in them.

## Check the work

```sh
python3 -m unittest discover -s tests -v
```

Tests run all three examples, guard against changed numbers, negation, missing conditions, added exceptions, and reversed roles being marked supported, and exercise the real CLI, including errors and running outside this directory.

## Limits and what I would change

- This is lexical matching, not a semantic fact checker. Valid paraphrases can be `uncertain` or `not_supported`. Contradictions and unrelated claims are not separate verdicts.
- Sentence-sized claims are coarse. If one sentence combines supported and unsupported facts, the whole sentence remains unverified; the checker does not pinpoint the added phrase.
- The splitter can mishandle abbreviations, wrapped lines, quotations, tables, and bullets. The intended input is short, self-contained prose sentences.
- Context across sentences is not modeled. Headings, exceptions elsewhere, conflicting policy statements, quoted false statements, and pronouns can make even an exact sentence match misleading. `supported` is a match under the documented assumptions, not a guarantee of logical entailment.
- Required-fact omissions are not checked: without the customer's question or a list of required facts, the checker does not know which policy details an answer needs.

**One thing I would change:** add a context-aware entailment stage that compares each claim against its surrounding policy paragraph, using a local model. I would first build a small human-labeled evaluation set with paraphrases, exceptions, contradictions, and quantities to measure whether it improves coverage without increasing false support.

## Development

Built with Codex. The scope is intentionally the core assignment: a callable function and CLI, three original cases, automated checks, and documented tradeoffs. The optional omission detector and semantic contradiction classifier were left out.
