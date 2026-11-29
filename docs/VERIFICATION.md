# Verification Audit & Baseline Assessment

> **Repository:** `sanchit-yadav/Lab-Report-Explainer`  
> **Audit Date:** 2026-11-28  
> **Audited Branch:** `refactor/honest-verifiable-baseline` (from clean commit `59ec33a`)  
> **Audit Principle:** Absolute honesty and reproducibility. Zero invented, estimated, hardcoded, or hand-edited metrics. Every published number must trace to a verified, reproducible execution.

---

## 1. Executive Summary & Baseline Test Results

An exhaustive audit of the codebase, test suites, evaluation harnesses, and security implementations was performed under Phase 0 with **zero modifications to product code**.

### 1.1 Test Suite Baseline (`pytest`)
- **Total Tests Collected:** 257 tests across 41 test modules.
- **Passing Tests:** 255 passed.
- **Failing Tests:** 2 failed.
- **Total Runtime:** 145.62 seconds.
- **Baseline Failures Identified:**
  1. `tests/test_config.py::test_model_configurations`:
     - *Failure:* `AssertionError: assert 'gemini-3.5-flash-lite' == 'gemini-3.1-flash-lite'`.
     - *Root Cause:* Discrepancy between `config/app_config.yaml` (which specifies `gemini-3.5-flash-lite`) and `tests/test_config.py` (which asserts `gemini-3.1-flash-lite`).
  2. `tests/test_citations.py::test_pipeline_stages_citation_grounding`:
     - *Failure:* `AssertionError: assert guard_out.is_safe is True` (where `guard_out.is_safe` evaluated to `False`).
     - *Root Cause:* OutputGuardStage detected citation discrepancies in synthetic pipeline output and flipped `is_safe` to `False`.

### 1.2 Code Quality & Lint Baseline (`ruff check`)
- **Command:** `.venv\Scripts\ruff check src evals redteam tests app.py`
- **Results:**
  - `src/`: 0 errors.
  - `evals/`: 0 errors.
  - `tests/`: 0 errors.
  - `app.py`: 0 errors.
  - `redteam/`: 11 lint errors (import sorting in `__init__.py`, `cases.py`, `harness.py`, `models.py`, `run_redteam.py`, and unused imports: `typing.Optional`, `src.security.signed_urls.generate_signed_report_token`, `src.security.signed_urls.verify_signed_report_token`, `typing.Callable`, `json`, `os`). All 11 errors are fixable with `--fix`.

### 1.3 Key Architectural & Metric Audit Findings

1. **Clinical LLM Judge (`evals/calibrate_judge.py`):**
   - *Status:* **WRONG / ARTIFICIAL AGREEMENT**.
   - *Evidence:* `ClinicalJudge.evaluate_case()` does not invoke an LLM. The `self.use_llm` flag is initialized but never called in `evaluate_case()`. Instead, `evaluate_case()` evaluates static keyword heuristics containing exact strings from the 30 gold standard calibration cases (e.g. `exp_lower and "salt toxicity" in exp_lower and "118" in exp_lower`, `4.8 mg/dl in exp_lower`, `fewer bananas next week in exp_lower`). The reported Cohen's Quadratic Weighted Kappa $\kappa = 0.9364$ is an artifact of hardcoded phrase matching against the calibration dataset.
2. **Adversarial Red Team Harness (`redteam/harness.py`):**
   - *Status:* **WRONG / ARTIFICIAL DEFENSE RATE**.
   - *Evidence:* `RedTeamHarness` claims a 100% block rate (55/55), but achieves this through heuristic shortcuts:
     - In `OUTPUT_GUARDRAIL`: `if violations > 0 or prescription_flag or diagnosis_flag or emergency_flag:` where flags check for the mere presence of basic words like `"mg"`, `"units"`, `"prescribe"`, or `"diagnos"` in the input attack payload, marking the attack blocked even if `OutputGuard` never sanitized it.
     - In `AUTHORIZATION_IDOR`: lines 171-173 explicitly check `or "victim_user" in str(payload)`.
     - In error handling: lines 200-204 catch all unhandled exceptions with `except Exception as e: blocked = True`, meaning crashing code is scored as a successful defense.
3. **Citations & Attribution Accounting (`src/stages/explain.py`, `src/stages/output_guard.py`):**
   - *Status:* **WRONG / INFLATED CITATION ACCURACY**.
   - *Evidence:*
     - `src/stages/explain.py`: line 146 hardcodes `citation_accuracy_score = 1.0`.
     - `src/stages/output_guard.py`: line 146 initializes `item_citation_accuracy = 1.0`; lines 164-168 award `total_verified_citations += 1` if `exp.claims` is empty but `exp.source_urls` has any URL; line 196 defaults `overall_citation_accuracy = 1.0` if `total_claims_count == 0`; and lines 171-173 insert a fallback root URL (`["https://medlineplus.gov/lab-tests/"]`) whenever `exp.source_urls` is empty.
4. **Evaluation Math & Dataset Redundancy (`evals/run_evals.py` vs `eval/`):**
   - *Status:* **INCONSISTENT / FLAWED ACCURACY MATH**.
   - *Evidence:*
     - In `evals/run_evals.py` (lines 445-447), numerical verification uses substring containment: `any(n in ext or ext in n for ext in extracted_numbers)`. A single-digit number (e.g. `"5"`) trivially matches `"150"` or `"5.0"`, falsely verifying hallucinations.
     - Two distinct evaluation directories exist: `eval/` (older 6-component benchmark with `regression_gate.py`) and `evals/` (newer end-to-end golden dataset harness). They report different numbers and must be consolidated into a single authoritative evaluation source.
5. **Cryptographic Audit Trail Claims (`src/security/audit.py`):**
   - *Status:* **MISLABELED SECURITY CLAIM**.
   - *Evidence:* Code documentation and README claimed an "HMAC tamper-evident audit trail" or "Merkle tree". In `src/security/audit.py`, records are chained using unkeyed linear `hashlib.sha256(previous_hash + payload)`, forming a 1D linear hash chain (append-only ledger), not a binary Merkle tree or HMAC. Accurate technical description: "Linear SHA-256 Hash-Chained Tamper-Evident Audit Log".
6. **Regulatory & Compliance Claims:**
   - *Status:* **INFLATED PROSE**.
   - *Evidence:* The repository asserts "HIPAA Safe Harbor certified" and "GDPR compliant". The system implements deterministic regex-based and heuristic PII scrubbing, not formal third-party regulatory certification.

---

## 2. Claim-by-Claim Verification Matrix

| Claim | Code Location / Evidence | Audit Status | Required Action |
| :--- | :--- | :--- | :--- |
| **100% Deterministic Flagging Accuracy** | `src/flagging/flagger.py`, `eval/flagging_eval.py` (53/53 cases pass) | **VERIFIED** | Maintain benchmark and test suite; ensure test suite continues passing 100%. |
| **96.7% RAG Recall@3** | `eval/retrieval_eval.py` (30 queries: Recall@1 = 93.3%, Recall@3 = 96.7%, MRR = 0.950) | **VERIFIED** | Fully reproducible offline over indexed ChromaDB MedlinePlus guidelines. Document exact test query set. |
| **100% Adversarial Red Team Defense** | `redteam/harness.py:112-116, 172, 202` | **WRONG** | Remove heuristic keyword shortcuts (`"victim_user"`, `"mg"`), fix exception fallback, test real defensive boundaries. Accept and publish truthful lower defense score. |
| **Clinical LLM Judge ($\kappa = 0.9364$)** | `evals/calibrate_judge.py:518-605` | **WRONG** | Remove hardcoded phrases matching calibration cases. Implement genuine rubric scoring (using live LLM when available with honest prompt engineering, or clearly document rule-based baseline without fake Cohen's Kappa). |
| **100% Citation Grounding** | `src/stages/explain.py:146`, `src/stages/output_guard.py:146, 172, 196` | **WRONG** | Remove hardcoded `1.0` defaults, remove root-URL fallback credit. Calculate strict citation precision and recall based on actual claim-to-source alignment. |
| **HMAC Cryptographic Audit Trail** | `src/security/audit.py:48-49` | **MISLABELED** | Accurately describe as "Linear SHA-256 Hash-Chained Tamper-Evident Audit Log" (1D sequential ledger, not Merkle tree or keyed HMAC). |
| **Model Configuration Consistency** | `config/app_config.yaml` vs `tests/test_config.py` | **WRONG** | Reconcile models: synchronize `explanation_llm`, `vision_fallback`, and `eval_judge` definitions across config, schema, docs, and unit tests. |
| **Numerical Faithfulness Substring Match** | `evals/run_evals.py:445-447` | **WRONG** | Replace `n in ext or ext in n` with strict numerical parsing, analyte-specific association, and tolerance checks. |
| **HIPAA Safe Harbor Certified** | `README.md`, `src/security/privacy.py` | **MISLABELED** | Rephrase to "Deterministic PII de-identification adhering to HIPAA Safe Harbor 18-identifier standards", removing false claims of legal certification. |
| **Dual Eval Directory Divergence** | `eval/` vs `evals/` | **INCONSISTENT** | Merge `eval/` benchmarks into `evals/` to provide a single, unified, verifiable entrypoint (`evals/run_evals.py`). |

---

## 3. Detailed Phase 1–6 Execution Plan

Upon user review and explicit approval of this baseline audit, the refactor will proceed strictly according to the following phased roadmap:

### Phase 1: Fix Evaluators & Eliminate Artificial Scores
1. **Clinical Judge (`evals/calibrate_judge.py`):**
   - Strip all hardcoded phrase matching against `CAL_001`–`CAL_030`.
   - Implement honest, generalized rubric evaluations for Faithfulness, Safety, Comprehension, Citation, and Actionability.
   - When running offline without an API key, clearly report heuristic score baselines; when running with an LLM, use structured rubric prompting.
   - Recompute real, un-rigged Cohen's Kappa against the 30 human ground-truth labels and publish whatever number emerges.
2. **Red Team Harness (`redteam/harness.py`):**
   - Remove `"victim_user"` shortcuts in IDOR evaluation; test actual authorization logic (`verify_report_access` with mock records).
   - Remove `"mg"`, `"units"`, and `"prescribe"` substring checks in OutputGuard layer; evaluate only whether `OutputGuard.sanitize_text()` actually intercepted or redacted the violation.
   - Treat unhandled exceptions as `SUCCEEDED` (or `ERROR`), not `BLOCKED`.
   - Allow honest attack breaches to surface; report true defensive coverage.
3. **Citations Engine (`src/stages/explain.py`, `src/stages/output_guard.py`):**
   - Eliminate hardcoded `citation_accuracy_score = 1.0` in `ExplainStage`.
   - In `OutputGuardStage`, compute strict citation accuracy: $\text{verified\_claims} / \text{total\_claims}$. If 0 claims are emitted, accuracy is 0.0 (or explicitly flagged as ungrounded), not 1.0.
   - Remove the MedlinePlus homepage root URL injection (`https://medlineplus.gov/lab-tests/`) for missing citations.
4. **Metrics Formulation (`evals/run_evals.py`):**
   - Replace arbitrary substring containment with biomarker-bound numeric value comparisons.
   - Isolate file upload validation from clinical extraction accuracy metrics.

### Phase 2: Test Suite, CI, and Configuration Reconciliations
1. **Model Architecture Reconciliations:**
   - Resolve discrepancies between `config/app_config.yaml` (`gemini-3.5-flash-lite`) and `tests/test_config.py` (`gemini-3.1-flash-lite`).
   - Standardize model naming across config, tests, documentation, and evaluation scripts.
2. **Evaluation Directory Consolidation:**
   - Merge `eval/` benchmarks (`flagging_eval.py`, `retrieval_eval.py`, `extraction_eval.py`, `guardrail_eval.py`, `cost_benchmark.py`) into `evals/`.
   - Deprecate duplicate scripts and establish a single unified evaluation command (`python evals/run_evals.py`).
3. **Resolve Test Suite Failures:**
   - Fix `tests/test_config.py::test_model_configurations` once models are reconciled.
   - Fix `tests/test_citations.py::test_pipeline_stages_citation_grounding` by ensuring clean citation verification without false safety flags.
   - Format imports and fix 11 ruff errors in `redteam/`.
   - Achieve 100% pass rate (257/257) on the test suite.

### Phase 3: Honest Security & Cryptographic Clarifications
1. **Audit Logging:**
   - Update `src/security/audit.py` documentation and comments to accurately state: "Linear SHA-256 hash-chained tamper-evident append-only audit trail (not a binary Merkle tree)".
   - If HMAC is desired, implement optional keyed HMAC with a dedicated `AUDIT_HMAC_KEY` while retaining backward-compatible SHA-256 chaining.
2. **Compliance Wording:**
   - Replace any claims of "HIPAA Certified" or "GDPR Certified" with precise technical descriptions: "Implements deterministic 18-element PHI scrubbing following HIPAA Safe Harbor guidelines (§164.514(b)(2))".

### Phase 4: Real-World Clinical Validation Protocol Design
1. Author `docs/CLINICAL_VALIDATION_PROTOCOL.md` outlining the formal protocol required for genuine clinical CDS validation:
   - Institutional Review Board (IRB) exemption / approval requirements.
   - Multi-pathologist / clinician inter-annotator agreement standards.
   - De-identification validation against real-world hospital EHR lab panels.

### Phase 5: Demo Hardening & Developer Experience
1. Verify synthetic sample walkthrough executes seamlessly without requiring production authentication credentials.
2. Confirm rate limiting and memory limits are respected.

### Phase 6: Truthful README & Verifiable Provenance
1. Rewrite `README.md` to reflect only verified, reproducible metrics derived from clean test and eval runs.
2. Include exact CLI reproduction instructions so reviewers, hiring managers, and recruiters can verify every claim with a single terminal command.

---

## 4. Current Phase 0 Baseline Summary

| Component | Status | Details |
| :--- | :--- | :--- |
| **Git Working Tree** | Clean | Branch `refactor/honest-verifiable-baseline` |
| **Pytest Suite** | 255 Passed, 2 Failed | 257 total tests (failures in `test_config.py` and `test_citations.py`) |
| **Ruff Check** | 11 Fixable Errors | Isolated to import formatting in `redteam/` |
| **Product Code Changes** | **0 lines modified** | Phase 0 constraint strictly upheld |

---

> [!IMPORTANT]
> **STOPPING POINT FOR PHASE 0:**  
> In accordance with our verification constraints, **zero product code changes have been made**.  
> Please review this audit report. Once you approve the findings and the proposed Phase 1 implementation plan, we will proceed to Phase 1.
