import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from grounded import check, report, split_claims


ROOT = Path(__file__).resolve().parent.parent


class GroundingTests(unittest.TestCase):
    def test_contradiction_signals(self):
        pairs = [
            ("Refunds take three days.", "Refunds take 5 days.", "Number differs"),
            ("The return shipping fee is $3.50.", "The return shipping fee is $350.", "Number differs"),
            ("Final-sale items cannot be returned.", "Final-sale items can be returned.", "Polarity differs"),
        ]
        for reference, answer, signal in pairs:
            with self.subTest(answer=answer):
                result = check(reference, answer)[0]
                self.assertEqual(result["verdict"], "contradicted")
                self.assertEqual(result["reference_excerpt"], reference)
                self.assertIn(signal, result["reason"])

    def test_equivalent_numbers_and_negation_do_not_conflict(self):
        pairs = [
            ("Refunds take three days.", "Refunds take 3 days."),
            ("The return shipping fee is $3.50.", "The return shipping fee is $3.5."),
            ("Final-sale items cannot be returned.", "Final-sale items can not be returned."),
            ("Final-sale items can't be returned.", "Final-sale items can’t be returned."),
        ]
        for reference, answer in pairs:
            with self.subTest(answer=answer):
                self.assertEqual(check(reference, answer)[0]["verdict"], "uncertain")

    def test_examples(self):
        reference = (ROOT / "examples/policy.txt").read_text(encoding="utf-8")
        cases = json.loads((ROOT / "examples/cases.json").read_text(encoding="utf-8"))
        for case in cases:
            with self.subTest(case=case["name"]):
                results = check(reference, case["answer"])
                self.assertEqual(
                    [result["verdict"] for result in results], case["expected_verdicts"]
                )
                for result in results:
                    if result["reference_excerpt"] is not None:
                        self.assertIn(result["reference_excerpt"], reference)

    def test_small_but_meaningful_changes_are_not_supported(self):
        contradictions = [
            ("Returns are accepted within 30 days.", "Returns are accepted within 90 days."),
            ("Returns are accepted.", "Returns are not accepted."),
            ("Returns are not accepted.", "Returns are accepted."),
        ]
        for reference, answer in contradictions:
            with self.subTest(answer=answer):
                self.assertEqual(check(reference, answer)[0]["verdict"], "contradicted")
        pairs = [
            ("Unused items can be returned.", "Items can be returned."),
            ("Customers pay return shipping costs.", "Customers pay return shipping costs unless the item is damaged."),
            ("Refunds are available if a receipt is provided.", "Refunds are available."),
            ("The customer pays the merchant.", "The merchant pays the customer."),
            ("The fee is $3.50.", "The fee is $350."),
        ]
        for reference, answer in pairs:
            with self.subTest(answer=answer):
                self.assertNotEqual(check(reference, answer)[0]["verdict"], "supported")

    def test_number_only_in_answer_is_an_unverified_added_detail(self):
        reference = "Refunds are issued to the original payment method."
        for number in ("five", "5"):
            with self.subTest(number=number):
                answer = "Refunds are issued to the original payment method within {} business days.".format(number)
                self.assertEqual(check(reference, answer)[0]["verdict"], "uncertain")

    def test_added_number_alongside_matching_number_is_uncertain(self):
        reference = (ROOT / "examples/policy.txt").read_text(encoding="utf-8")
        for number in ("5", "five"):
            with self.subTest(number=number):
                answer = (
                    "Unused items can be returned within 30 days of delivery, "
                    "and refunds take {} days.".format(number)
                )
                results = check(reference, answer)
                self.assertEqual([result["verdict"] for result in results], ["uncertain"])

    def test_case_and_spacing_are_ignored(self):
        result = check("Customers pay return shipping costs.", "CUSTOMERS  pay return shipping costs")
        self.assertEqual(result[0]["verdict"], "supported")

    def test_decimal_and_compound_claims_stay_intact(self):
        text = "The fee is $3.50 and includes packaging. Returns require a receipt."
        self.assertEqual(split_claims(text), [
            "The fee is $3.50 and includes packaging.", "Returns require a receipt."
        ])

    def test_abbreviations_do_not_end_claims(self):
        examples = [
            "Items can be returned within 30 days, e.g. shoes.",
            "Return unused items, i.e. unworn items.",
            "Shoes, shirts, etc. can be returned.",
            "Compare delivery vs. collection costs.",
            "Mr. Smith pays return shipping costs.",
            "Mrs. Smith pays return shipping costs.",
            "Dr. Smith pays return shipping costs.",
        ]
        for sentence in examples:
            with self.subTest(sentence=sentence):
                self.assertEqual(split_claims(sentence + " Refunds take five days."), [
                    sentence, "Refunds take five days."
                ])

    def test_best_passage_is_selected(self):
        reference = "Refunds take seven days. Customers pay return shipping costs."
        result = check(reference, "Customers pay all return shipping costs.")[0]
        self.assertEqual(result["verdict"], "uncertain")
        self.assertEqual(result["reference_excerpt"], "Customers pay return shipping costs.")

    def test_no_reply_does_not_swallow_next_claim(self):
        reference = (ROOT / "examples/policy.txt").read_text(encoding="utf-8")
        for claim in (
            "Final-sale items cannot be returned.",
            "Unused items can be returned within 30 days of delivery.",
        ):
            with self.subTest(claim=claim):
                answer = "No. " + claim
                self.assertEqual(split_claims(answer), ["No.", claim])
                results = check(reference, answer)
                self.assertEqual([result["verdict"] for result in results], ["supported"])
                self.assertEqual(results[0]["claim"], claim)

    def test_empty_inputs(self):
        self.assertEqual(check("Policy.", " \n "), [])
        self.assertEqual(report("Policy.", "")["summary"], {
            "supported": 0, "not_supported": 0, "uncertain": 0, "contradicted": 0
        })
        result = check("", "Shipping is free.")[0]
        self.assertEqual(result["verdict"], "not_supported")
        self.assertIsNone(result["reference_excerpt"])

    def test_filler_sentences_are_dropped(self):
        reference = "Sure. Customers pay return shipping costs."
        results = check(reference, "Yes! Sure. Customers pay return shipping costs.")
        self.assertEqual([result["claim"] for result in results], [
            "Customers pay return shipping costs."
        ])
        self.assertEqual(results[0]["verdict"], "supported")
        self.assertEqual(check(reference, "Yes! Sure."), [])
        self.assertEqual(check(reference, "No!"), [])


class CliTests(unittest.TestCase):
    def run_cli(self, *args, cwd=None):
        return subprocess.run(
            [sys.executable, str(ROOT / "grounded.py"), *args],
            capture_output=True, text=True, cwd=cwd,
        )

    def test_examples_run_outside_project_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_cli("--examples", cwd=directory)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(json.loads(result.stdout)), 5)

    def test_file_inputs_produce_json(self):
        result = self.run_cli(
            "--reference", str(ROOT / "examples/policy.txt"),
            "--answer", str(ROOT / "examples/answer.txt"),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["summary"], {
            "supported": 1, "not_supported": 1, "uncertain": 1, "contradicted": 0
        })
        self.assertNotIn("missing_required", json.loads(result.stdout))

    def test_required_facts_check_mentions_not_correctness(self):
        # Covers a contradicted fact, an uncertain fact, and an exact match.
        answer = (
            "Unused items can be returned within 90 days of delivery. "
            "Refunds are issued to the original payment method within five business days. "
            "Customers pay return shipping costs."
        )
        with tempfile.TemporaryDirectory() as directory:
            answer_file = Path(directory) / "answer.txt"
            required_file = Path(directory) / "required.txt"
            answer_file.write_text(answer, encoding="utf-8")
            required_file.write_text(
                (ROOT / "examples/policy.txt").read_text(encoding="utf-8") + "\n \n",
                encoding="utf-8",
            )
            result = self.run_cli(
                "--reference", str(ROOT / "examples/policy.txt"),
                "--answer", str(answer_file), "--required", str(required_file),
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        output = json.loads(result.stdout)
        self.assertEqual(output["missing_required"], ["Final-sale items cannot be returned."])
        self.assertEqual(output["summary"], {
            "supported": 1, "not_supported": 0, "uncertain": 1, "contradicted": 1
        })

    def test_invalid_arguments_and_missing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = str(Path(directory) / "missing.txt")
            commands = [
                [],
                ["--reference", missing],
                ["--examples", "--answer", missing],
                ["--reference", missing, "--answer", missing],
                ["--reference", str(ROOT / "examples/policy.txt"),
                 "--answer", str(ROOT / "examples/answer.txt"), "--required", missing],
            ]
            for command in commands:
                with self.subTest(command=command):
                    result = self.run_cli(*command)
                    self.assertEqual(result.returncode, 2)
                    self.assertIn("error:", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
