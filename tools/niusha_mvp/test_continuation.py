"""Validate continuation data and synthetic contract expectations."""
import json
import unittest
from pathlib import Path

from transformers import AutoTokenizer

from continue_dataset import RELEASE, validate
from prepare import BIO, LABELS
from train import MODEL, REVISION, encode, load_rows


class ContinuationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.splits = {name: load_rows(RELEASE / "custom" / f"{name}.jsonl")
                      for name in ("train", "validation", "test")}
        cls.rows = {r["sample_id"]: r for rows in cls.splits.values() for r in rows}
        cls.fixture = json.loads(Path(__file__).with_name("continuation_fixtures.json").read_text(
            encoding="utf-8-sig"))

    def test_review_scope_and_split(self):
        seen = {}
        for name, rows in self.splits.items():
            self.assertEqual({label for r in rows for label in r["intent_labels"]}, set(LABELS))
            for r in rows:
                self.assertEqual(seen.setdefault(r["conversation_id"], name), name)
        additions = sorted((r for r in self.rows.values() if r["sample_id"].startswith("continuation-")),
                           key=lambda r: (r["conversation_id"], r["turn_id"]))
        validate(additions)
        self.assertEqual({r["source_provenance"]["dataset_group"] for r in additions}, set("ABCD"))
        self.assertEqual({r["source_provenance"]["language_style"] for r in additions},
                         {"colloquial", "semi_formal", "formal"})
        self.assertTrue(all(r["source_provenance"]["semantic_review"] == "ACCEPT" for r in additions))
        self.assertTrue(any(len(r["task_associations"]) > len(r["intent_labels"]) for r in additions))
        self.assertTrue(any(r["dialogue_annotations"]["control_labels"] == ["GRATITUDE"]
                            and r["intent_labels"] for r in additions))

    def test_compound_and_history_fixture(self):
        fixture = self.fixture["compound_history_balance"]
        record = self.rows[fixture["request_fixture"]]
        self.assertEqual(set(record["intent_labels"]), {"ACCOUNT_CARD_INQUIRY", "BALANCE_INQUIRY"})
        self.assertEqual([t["expected_operation"] for t in record["task_associations"]],
                         [step["tool"] for step in fixture["steps"]])
        self.assertTrue(all(not t["depends_on"] for t in record["task_associations"]))
        own = [r for r in fixture["tenant_records"] if r["owner"] == fixture["trusted_user"]]
        self.assertEqual(len(own), 1)
        self.assertTrue(own[0]["mask"].startswith("\u2022" * 4))
        self.assertEqual(own[0]["amount_irr"], fixture["steps"][0]["expected_amount_irr"])
        self.assertEqual(own[0]["status"], fixture["steps"][0]["expected_status"])
        self.assertEqual(fixture["balance_irr"], fixture["steps"][1]["expected_amount_irr"])
        self.assertEqual({case["expected"] for case in fixture["denials"]},
                         {"UNAUTHORIZED_RESOURCE", "INVALID_SESSION"})

    def test_mock_sms_fixture_order_and_money(self):
        fixture = self.fixture["mock_sms"]
        steps = {step["event"]: step for step in fixture["steps"]}
        order = list(steps)
        self.assertLess(order.index("EXPLICIT_CONFIRMATION_ACCEPTED"), order.index("MOCK_SMS_DELIVERED"))
        self.assertLess(order.index("MOCK_SMS_DELIVERED"), order.index("SUBMIT_MOCK_OTP"))
        self.assertEqual(steps["SUBMIT_MOCK_OTP"]["channel"], "structured_ingress")
        self.assertEqual(steps["MOCK_SMS_DELIVERED"]["delivery_id"], steps["SUBMIT_MOCK_OTP"]["request_id"])
        self.assertEqual(steps["OTP_VERIFIED"]["balance_irr"], fixture["initial_balance_irr"])
        self.assertEqual(steps["OTP_VERIFIED"]["history_size"], fixture["initial_history_size"])
        self.assertLess(order.index("OTP_VERIFIED"), order.index("EXECUTION_COMMITTED"))
        self.assertLess(order.index("EXECUTION_COMMITTED"), order.index("BALANCE_AND_HISTORY_REFRESHED"))
        refreshed = steps["BALANCE_AND_HISTORY_REFRESHED"]
        self.assertEqual(fixture["initial_balance_irr"] - refreshed["balance_irr"],
                         fixture["transfer_amount_irr"])
        self.assertEqual(refreshed["destination_balance_irr"] - fixture["initial_destination_balance_irr"],
                         fixture["transfer_amount_irr"])
        self.assertEqual(refreshed["history_size"] - fixture["initial_history_size"],
                         steps["EXECUTION_COMMITTED"]["financial_effect_count"])

    def test_full_offset_projection(self):
        tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=REVISION, use_fast=True, local_files_only=True)
        for record in self.rows.values():
            with self.subTest(sample=record["sample_id"]):
                ids, tags = encode(record, tokenizer)
                self.assertEqual(len(ids), len(tags))
                self.assertEqual([tag for tag in tags if tag != -100],
                                 [BIO.index(t["bio"]) for t in record["token_labels"] if t["bio"]])
                self.assertEqual((tags[0], tags[-1]), (-100, -100))


if __name__ == "__main__":
    unittest.main()
