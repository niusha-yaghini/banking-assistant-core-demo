"""Print advisory five-capability scores for a Persian utterance."""
import argparse
import json
import time
from pathlib import Path

import torch
from transformers import AutoModel, AutoTokenizer

from prepare import normalize
from train import Classifier


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--utterance")
    inputs.add_argument("--probes", type=Path)
    parser.add_argument("--checkpoint", type=Path,
                        default=Path("models/weights/niusha_mvp/v0.1/stage_b_tuned"))
    args = parser.parse_args()
    torch.set_num_threads(4)
    encoder_path = args.checkpoint / "encoder"
    encoder = AutoModel.from_pretrained(encoder_path, local_files_only=True)
    tokenizer = AutoTokenizer.from_pretrained(encoder_path, local_files_only=True)
    heads = torch.load(args.checkpoint / "heads.pt", map_location="cpu", weights_only=True)
    labels = heads["intent_labels"]
    model = Classifier(encoder, len(labels), joint=True)
    model.intent.load_state_dict(heads["intent"])
    model.bio.load_state_dict(heads["bio"])
    model.eval()
    cases = (json.loads(args.probes.read_text(encoding="utf-8-sig"))
             if args.probes else [{"text": args.utterance}])
    max_tokens = encoder.config.max_position_embeddings - tokenizer.pad_token_id - 1
    results = []
    for case in cases:
        text, _ = normalize(case["text"])
        if not text:
            parser.error("supply a nonempty utterance")
        start = time.perf_counter()
        encoded = tokenizer(text, return_tensors="pt", return_offsets_mapping=True,
                            truncation=True, max_length=max_tokens)
        with torch.no_grad():
            intent, bio = model(encoded["input_ids"], encoded["attention_mask"])
        scores = dict(zip(labels, intent[0].sigmoid().tolist()))
        latency_ms = (time.perf_counter() - start) * 1000
        predicted = [label for label, score in scores.items() if score >= 0.5]
        result = {**case, "normalized_text": text, "capability_scores": scores,
                  "inference_ms_including_tokenization": latency_ms,
                  "predicted_at_0_5": predicted,
                  "raw_bio_pieces": [{"offset": [a, b], "tag": heads["bio_labels"][i]}
                                     for (a, b), i in zip(encoded["offset_mapping"][0].tolist(),
                                                          bio[0].argmax(-1).tolist()) if a < b]}
        if "expected" in case:
            result["exact_match"] = set(case["expected"]) == set(predicted)
        results.append(result)
    print(json.dumps(results, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
