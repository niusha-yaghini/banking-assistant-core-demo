# Five-capability Niusha MiniLM experiment

From the repository root, use an existing Python environment with PyTorch, Transformers, SentencePiece and PyArrow. The commands below use the cached Persian-Banking77 revision, original custom pilot and versioned marked input at `data/generated/niusha_mvp/v0.1/custom/supplement.txt`. The preparation scripts preserve both. Outputs are ignored generated artifacts.

```powershell
$env:USE_TF = '0'
$env:PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION = 'python'
python -B tools/niusha_mvp/prepare.py
python -B tools/niusha_mvp/prepare_banking77.py
python -B tools/niusha_mvp/test_preprocessing.py
python -u -B tools/niusha_mvp/train.py a --epochs 8 --batch-size 8
python -u -B tools/niusha_mvp/train.py b --epochs 20 --min-epochs 10 --batch-size 12 --threads 6 --balance-intents --lr 0.003 --encoder-lr 0.0002 --cache-prefix --output models/weights/niusha_mvp/v0.1/stage_b_tuned
```

Training defaults to the pinned Microsoft checkpoint. Use `--encoder` with a local copy of that checkpoint or with the validated Stage A encoder path. Stage B always initializes fresh capability and BIO heads. Both stages fine-tune the final encoder layer by default and select the best validation epoch. The selected Stage B run caches the frozen layers in evaluation mode. Its final layer and both heads are trained normally. The published source-task run did not improve validation macro-F1 over its baseline, so Stage B uses the pinned base encoder. The reports include arguments, per-class scores and losses. With intent balancing enabled, the training objective uses positive weights from the training split, and the evaluation loss is unweighted. Span metrics decode first-piece predictions and treat orphan I tags as span starts. The 0.5 intent threshold is fixed for this first experiment.

The supplemental annotations are 63 direct requests. Codex reviewed all 63 for the intended capability and literal entity evidence. It marked explicit transfer method text, removed an attached colloquial suffix that straddled a destination span, and preserved unanswered amount/currency slots. Supplemental turns contain no observed banking effects and legacy multi-turn replay fixtures carry the safety outcomes. The custom release remains LLM-reviewed and has no human verification.

The optional `predict.py` command emits model evidence for a single Persian utterance. Scores and raw token pieces are advisory. The application owns routing thresholds, dialogue state, verified Q&A content, authorization and financial effects. Deployment, MCP calls and end-to-end testing remain separate work.

Run the fixed capability probes with `python -B tools/niusha_mvp/predict.py --probes tools/niusha_mvp/probe_cases.json`.


## Continuation release v0.2

The supplement is `data/generated/niusha_mvp/v0.2/reviewed_turns.txt`. Each A–C line is a standalone turn. Blank lines separate D conversations. Clause markers carry an expected typed task. They are authoring evidence for dataset compilation, independent of runtime parsing. During semantic review, check each request and exclude quoted/hypothetical commands, bind entity evidence to its local clause, keep ambiguous amount/recipient evidence unresolved, and keep social controls and financial outcomes separate. All accepted new turns retain reviewer and style provenance. Stage A and the previous custom release are reused without retraining or replacement.

```powershell
python -B tools/niusha_mvp/continue_dataset.py
python -B tools/niusha_mvp/test_continuation.py
python -u -B tools/niusha_mvp/train.py b `
  --encoder models/weights/niusha_mvp/v0.1/base `
  --epochs 20 --min-epochs 10 --batch-size 12 --threads 6 --balance-intents `
  --lr 0.003 --encoder-lr 0.0002 --cache-prefix `
  --data-dir data/generated/niusha_mvp/v0.2/custom --output models/weights/niusha_mvp/v0.2/stage_b
python -B tools/niusha_mvp/predict.py --checkpoint models/weights/niusha_mvp/v0.2/stage_b --probes tools/niusha_mvp/continuation_probes.json
```

The [continuation fixtures](continuation_fixtures.json) represent expected mock history, scope denials, recipient ambiguity, social replies, and provider/verifier/commit traces. They contain no OTP value. Tests validate fixture and dataset consistency. Actual authorization, message delivery, UI, database commits, and executable Task Parser behavior require the application runtime.

## Targeted dataset release v0.3

The v0.3 release adds 163 reviewed Persian turns to the training split. It preserves every v0.2 conversation assignment, and the validation and test files are byte-identical to v0.2. Stage B should use `data/generated/niusha_mvp/v0.3/custom` as its dataset directory. The separate 25-turn colloquial `challenge.jsonl` is for final generalization evaluation after model and threshold selection.

Build and validate the release with the local v0.2 tokenizer and the standard experiment environment:

```powershell
python -B tools/niusha_mvp/prepare_targeted_dataset.py
```

The release root contains the two marked sources, review ledgers, challenge manifest, accepted additions, and `report.json` with split distributions and checksums. The offline Codex semantic review recorded 163 accepted, three rejected, and three uncertain training candidates. Reject and uncertain reasons are in the ledger. The separate challenge authoring pass accepted 25 turns. Codex authored and reviewed the additions using the same offline workflow as v0.2. This was LLM-assisted annotation with no independent human review.

The accepted training additions include 119 colloquial, 28 semi-formal, and 16 formal turns, eight compound turns, ten multi-turn conversations, and 17 turns with no primary capability. New recipient carryover examples record synthetic dialogue context with no observed financial outcomes, raw credentials, or OTP labels. Currency annotations distinguish exact integer IRR conversion from unresolved colloquial or missing units.

The existing Banking77 review yielded 25 usable publisher-training rows for its temporary source-label classifier. The reviewed source labels cover delivery, fee, or pending-transfer language and do not establish eligibility as five-capability joint targets. v0.3 includes zero Banking77 rows. The inherited custom corpus retains its legacy task/control annotations and has no human verification. The 32-turn validation and 29-turn test sets remain small, so measure generalization on the separately reserved challenge and interpret per-intent changes with those sample sizes in mind.

The baseline scan found zero exact canonical repeats or conflicting fully supervised labels on the same text. For example, `pilot-058-01` is an unspecified-rail transfer whose two transfer outputs are masked, and `pilot-092-02` is a rail-selection reply whose legacy control target remains outside the five primary capabilities. Those inherited annotations were preserved. New exclusions cover missing context, fee questions mislabeled as transfers, explicit no-action examples, and nonbank inventory.
