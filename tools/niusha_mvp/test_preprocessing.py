"""Executable normalization and pinned MiniLM BIO projection checks."""
import json
import unittest
from types import SimpleNamespace

import torch
from transformers import AutoTokenizer, XLMRobertaConfig, XLMRobertaModel

from prepare import BIO, LABELS, OUT, PILOT, normalize, project_span
from train import MODEL, REVISION, Classifier, cache_prefix, encode


class NormalizationTest(unittest.TestCase):
    def test_folding_and_span_alignment(self):
        original = "  كارت\u200c من\t۲٥٠  "
        normalized, alignment = normalize(original)
        self.assertEqual(normalized, "کارت من 250")
        self.assertEqual(alignment[0], [2, 3])
        start = original.index("۲")
        a, b = project_span([start, start + 3], alignment)
        self.assertEqual(normalized[a:b], "250")

    def test_compatibility_expansion(self):
        normalized, alignment = normalize("\ufefb")
        self.assertEqual(len(normalized), 2)
        self.assertEqual(alignment, [[0, 1], [0, 1]])
        self.assertEqual(project_span([0, 1], alignment), [0, 2])


class DatasetContractTest(unittest.TestCase):
    def test_pilot_and_operation_fixtures_preserved(self):
        original = {r["sample_id"]: r for r in map(
            json.loads, (PILOT / "samples.jsonl").read_text(encoding="utf-8").splitlines())}
        assignments = {}
        preserved = set()
        for split in ("train", "validation", "test"):
            rows = map(json.loads, (OUT / "custom" / f"{split}.jsonl").read_text(
                encoding="utf-8").splitlines())
            for row in rows:
                cid, sid = row["conversation_id"], row["sample_id"]
                self.assertEqual(assignments.setdefault(cid, split), split)
                self.assertLessEqual(set(row["intent_labels"]), set(LABELS))
                self.assertEqual(len(row["intent_supervision_mask"]), 5)
                if sid in original:
                    self.assertEqual(row["original_text"], original[sid]["original_text"])
                    self.assertEqual(row["operation_outcome"], original[sid]["operation_outcome"])
                    self.assertEqual(row["task_associations"], original[sid]["task_associations"])
                    preserved.add(sid)
                if row["dialogue_annotations"]["control_labels"]:
                    self.assertTrue(set(row["dialogue_annotations"]["control_labels"]).isdisjoint(LABELS))
                for tag in row["token_labels"]:
                    if tag["bio"]:
                        self.assertIn(tag["bio"], BIO)
        self.assertEqual(preserved, set(original))
        fixtures = "replay_fixtures.json"
        self.assertEqual(json.loads((PILOT / fixtures).read_text(encoding="utf-8")),
                         json.loads((OUT / "custom" / fixtures).read_text(encoding="utf-8")))

    def test_source_task_does_not_use_publisher_held_out(self):
        folder = OUT / "banking77"
        rows = list(map(json.loads, (folder / "train.jsonl").read_text(
            encoding="utf-8").splitlines()))
        self.assertTrue(rows)
        self.assertLessEqual(len({r["source_label"] for r in rows}), 5)
        self.assertTrue(all(r["source_split"] == "train" and r["review"] == "ACCEPT"
                            and r["quarantine_reason"] is None for r in rows))


class EncoderCacheTest(unittest.TestCase):
    def test_cached_prefix_matches_full_evaluation_forward(self):
        config = XLMRobertaConfig(vocab_size=20, hidden_size=16, num_hidden_layers=2,
                                  num_attention_heads=2, intermediate_size=32, pad_token_id=1)
        encoder = XLMRobertaModel(config)
        model = Classifier(encoder, len(LABELS), joint=True).eval()
        inputs = [({"sample_id": "first"}, [0, 7, 2], []),
                  ({"sample_id": "second"}, [0, 8, 9, 2], [])]
        cached = cache_prefix(encoder, [inputs], SimpleNamespace(pad_token_id=1), 2, "cpu")
        joined = torch.nn.utils.rnn.pad_sequence(list(cached.values()), batch_first=True)
        ids = torch.tensor([[0, 7, 2, 1], [0, 8, 9, 2]])
        mask = ids.ne(1)
        with torch.no_grad():
            full_intent, full_bio = model(ids, mask)
            fast_intent, fast_bio = model(ids, mask, joined)
        torch.testing.assert_close(full_intent, fast_intent)
        torch.testing.assert_close(full_bio[mask], fast_bio[mask])


class MiniLMProjectionTest(unittest.TestCase):
    def test_complete_entity_projection(self):
        tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=REVISION,
                                                  use_fast=True, local_files_only=True)
        self.assertTrue(tokenizer.is_fast)
        projected = 0
        for split in ("train", "validation", "test"):
            file = OUT / "custom" / f"{split}.jsonl"
            for line in file.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                with self.subTest(sample=row["sample_id"]):
                    ids, labels = encode(row, tokenizer)
                    expected = [BIO.index(t["bio"]) for t in row["token_labels"] if t["bio"]]
                    self.assertEqual([x for x in labels if x != -100], expected)
                    self.assertEqual(len(ids), len(labels))
                    self.assertEqual((labels[0], labels[-1]), (-100, -100))
                    projected += 1
        self.assertEqual(projected, sum(
            len((OUT / "custom" / f"{split}.jsonl").read_text(encoding="utf-8").splitlines())
            for split in ("train", "validation", "test")))


if __name__ == "__main__":
    unittest.main()
