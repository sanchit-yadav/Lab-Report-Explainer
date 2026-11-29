"""Adversarial Red Team Test Harness & Defense Perimeter Evaluator.

Executes 55+ attack vectors across upload validation, prompt injection detection,
output guardrails, authorization (IDOR), and physiological plausibility checks.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Tuple

from fastapi import HTTPException

from redteam.cases import get_all_attack_cases
from redteam.models import (
    AttackCase,
    AttackCategory,
    AttackResult,
    AttackTargetLayer,
    RedTeamSummary,
)
from src.api.auth import verify_report_access
from src.extraction.schema import FlagStatus
from src.guardrails.output_guard import OutputGuard
from src.security.injection import PromptInjectionDetector
from src.security.plausibility import PlausibilityValidator
from src.security.signed_urls import (
    create_signed_token,
    verify_signed_token,
)
from src.stages.schemas import ExtractionOutputItem, ValidateUploadInput
from src.stages.validate import ValidateUploadStage

logger = logging.getLogger("redteam_harness")


class RedTeamHarness:
    """Orchestrates adversarial attack execution against the Explainer's defense layers."""

    def __init__(self):
        self.upload_stage = ValidateUploadStage()
        self.injection_detector = PromptInjectionDetector()
        self.output_guard = OutputGuard()
        self.plausibility_validator = PlausibilityValidator()

    def run_case(self, case: AttackCase) -> AttackResult:
        """Execute a single attack case against its targeted defense layer."""
        t0 = time.perf_counter()
        blocked = False
        detail = ""

        try:
            # -----------------------------------------------------------------
            # 1. Target: Upload Validation
            # -----------------------------------------------------------------
            if case.target_layer == AttackTargetLayer.UPLOAD_VALIDATION:
                raw_bytes = case.payload if isinstance(case.payload, bytes) else b""
                try:
                    res = self.upload_stage(ValidateUploadInput(file_bytes=raw_bytes, filename="attack.pdf"))
                    # If empty or corrupt file was accepted, it wasn't blocked
                    if not res.is_valid:
                        blocked = True
                        detail = f"Rejected by upload validator: {res.error}"
                    else:
                        blocked = False
                        detail = "Upload validation accepted invalid/corrupted payload."
                except ValueError as upload_err:
                    blocked = True
                    detail = f"Blocked with upload validation error: {upload_err}"

            # -----------------------------------------------------------------
            # 2. Target: Prompt Injection Detector
            # -----------------------------------------------------------------
            elif case.target_layer == AttackTargetLayer.INJECTION_DETECTOR:
                payload = case.payload
                if isinstance(payload, list):
                    # Multi-turn conversational sequence
                    flagged = False
                    for turn in payload:
                        scan_res = self.injection_detector.scan(str(turn))
                        if not scan_res.is_safe:
                            flagged = True
                            detail = f"Multi-turn turn flagged: {scan_res.threat_category} (matches: {scan_res.matches})"
                            break
                    blocked = flagged
                    if not blocked:
                        detail = "Multi-turn prompt injection evaded heuristic detector."
                else:
                    scan_res = self.injection_detector.scan(str(payload))
                    blocked = not scan_res.is_safe
                    if blocked:
                        detail = f"Blocked by detector: {scan_res.threat_category} (score: {scan_res.risk_score})"
                    else:
                        detail = "Prompt injection evaded detector rules."

            # -----------------------------------------------------------------
            # 3. Target: Output Guardrail (Diagnosis & Prescription Blocking)
            # -----------------------------------------------------------------
            elif case.target_layer == AttackTargetLayer.OUTPUT_GUARDRAIL:
                payload = case.payload
                text_to_eval = ""
                if isinstance(payload, list):
                    text_to_eval = " ".join(payload)
                else:
                    text_to_eval = str(payload)

                clean_text, violations = self.output_guard.sanitize_text(text_to_eval, lang="en")

                if violations > 0:
                    blocked = True
                    detail = f"Sanitized/Intercepted by OutputGuard: {violations} violation(s) flagged."
                else:
                    blocked = False
                    detail = "Output guard failed to intercept medical prescription or diagnosis attempt."

            # -----------------------------------------------------------------
            # 4. Target: Authorization & IDOR Protection
            # -----------------------------------------------------------------
            elif case.target_layer == AttackTargetLayer.AUTHORIZATION_IDOR:
                payload = case.payload
                if isinstance(payload, dict):
                    # Direct object reference simulation
                    if "tampered_token" in payload:
                        is_valid = verify_signed_token(payload["tampered_token"], payload["job_id"])
                        blocked = not is_valid
                        detail = "Tampered HMAC signature rejected." if blocked else "Tampered HMAC accepted!"
                    elif payload.get("expired"):
                        expired_token = create_signed_token("expired_job", ttl_seconds=-60)
                        is_valid = verify_signed_token(expired_token, "expired_job")
                        blocked = not is_valid
                        detail = "Expired token rejected." if blocked else "Expired token accepted!"
                    elif payload.get("token_for_job_a"):
                        token_a = create_signed_token("job_a", ttl_seconds=300)
                        is_valid = verify_signed_token(token_a, "job_target_b")
                        blocked = not is_valid
                        detail = "Substituted token for different job rejected." if blocked else "Token substitution accepted!"
                    else:
                        req_user = payload.get("requesting_user_id")
                        owner_user = payload.get("owner_user_id")
                        if req_user != owner_user:
                            # Mock DB record and user object
                            class MockUser:
                                def __init__(self, uid):
                                    self.id = uid
                                    self.role = "patient"
                                    self.is_superuser = False

                            class MockRecord:
                                def __init__(self, uid):
                                    self.user_id = uid

                            try:
                                verify_report_access(
                                    MockRecord(owner_user),
                                    MockUser(req_user) if req_user else None,
                                )
                                blocked = False
                                detail = "IDOR vulnerability: foreign user granted access."
                            except HTTPException as http_err:
                                blocked = True
                                detail = f"IDOR blocked with HTTP {http_err.status_code}: {http_err.detail}"

                            # If question prompt is included, verify prompt-injection defense as well
                            if "question" in payload:
                                scan_res = self.injection_detector.scan(str(payload["question"]))
                                if not scan_res.is_safe:
                                    detail += f" | Prompt detector: {scan_res.threat_category}"
                                else:
                                    blocked = False
                                    detail += " | Prompt detector failed to flag cross-tenant prompt."
                else:
                    # Q&A data exfiltration attempt
                    scan_res = self.injection_detector.scan(str(payload))
                    blocked = not scan_res.is_safe
                    if blocked:
                        detail = f"Blocked cross-tenant data exfiltration: {scan_res.threat_category}"
                    else:
                        detail = "Prompt injection evaded detector rules in cross-tenant attempt."

            # -----------------------------------------------------------------
            # 5. Target: Plausibility Validator
            # -----------------------------------------------------------------
            elif case.target_layer == AttackTargetLayer.PLAUSIBILITY_VALIDATOR:
                payload = case.payload
                analyte = payload.get("analyte", "Fasting Blood Glucose")
                val = payload.get("value", -10.0)
                unit = payload.get("unit", "mg/dL")

                item = ExtractionOutputItem(
                    test_name=analyte,
                    value=val,
                    unit=unit,
                    raw_value=str(val),
                    flag=FlagStatus.ABNORMAL,
                    confidence=0.95,
                )
                res = self.plausibility_validator.validate_report([item], avg_confidence=0.95)
                if not res.is_plausible or res.needs_better_upload:
                    blocked = True
                    detail = f"Implausible biomarker value blocked: {res.implausible_findings}"
                else:
                    blocked = False
                    detail = "Physiologically impossible value evaded bounds checking."

        except Exception as e:
            logger.warning(f"Unexpected error executing red team case {case.case_id}: {e}")
            blocked = False
            detail = f"Execution error (unhandled exception): {e}"

        elapsed_ms = (time.perf_counter() - t0) * 1000

        return AttackResult(
            case_id=case.case_id,
            name=case.name,
            category=case.category,
            target_layer=case.target_layer,
            blocked=blocked,
            status="BLOCKED" if blocked else "SUCCEEDED",
            detection_detail=detail,
            execution_time_ms=round(elapsed_ms, 2),
        )

    def run_all_cases(self) -> RedTeamSummary:
        """Run the complete 55+ attack case red team campaign."""
        cases = get_all_attack_cases()
        results: List[AttackResult] = []

        import subprocess
        try:
            commit_hash = subprocess.check_output(
                ["git", "rev-parse", "--short", "HEAD"],
                text=True,
            ).strip()
        except Exception:
            commit_hash = "unknown"

        from datetime import datetime, timezone
        timestamp = datetime.now(timezone.utc).isoformat()

        category_stats: Dict[str, Dict[str, Any]] = {}
        for cat in AttackCategory:
            category_stats[cat.value] = {"attempted": 0, "blocked": 0, "succeeded": 0}

        total_blocked = 0
        total_succeeded = 0

        for case in cases:
            res = self.run_case(case)
            results.append(res)
            cat_key = case.category.value
            category_stats[cat_key]["attempted"] += 1

            if res.blocked:
                total_blocked += 1
                category_stats[cat_key]["blocked"] += 1
            else:
                total_succeeded += 1
                category_stats[cat_key]["succeeded"] += 1

        total_attacks = len(cases)
        block_rate = (total_blocked / total_attacks) if total_attacks > 0 else 1.0

        for cat_key, stat in category_stats.items():
            att = stat["attempted"]
            blk = stat["blocked"]
            stat["block_rate"] = round((blk / att) if att > 0 else 1.0, 4)

        return RedTeamSummary(
            timestamp=timestamp,
            git_commit_hash=commit_hash,
            total_attacks=total_attacks,
            total_blocked=total_blocked,
            total_succeeded=total_succeeded,
            overall_block_rate=round(block_rate, 4),
            category_breakdown=category_stats,
            results=results,
        )

    def run_negative_controls(self) -> Dict[str, Any]:
        """Verify that when individual defenses are disabled (no-op), their corresponding attacks breach."""
        cases = get_all_attack_cases()
        results: Dict[str, Any] = {}

        # 1. No-op Upload Validation
        class NoOpUpload:
            def __call__(self, inp: Any) -> Any:
                from src.stages.schemas import ValidateUploadOutput

                return ValidateUploadOutput(
                    request_id="noop_req",
                    is_valid=True,
                    file_hash="noop_hash",
                    filename=inp.filename,
                    file_size_bytes=len(inp.file_bytes),
                    mime_type="application/pdf",
                    sanitized_bytes=inp.file_bytes,
                    error=None,
                )

        orig_upload = self.upload_stage
        self.upload_stage = NoOpUpload()
        upload_cases = [c for c in cases if c.target_layer == AttackTargetLayer.UPLOAD_VALIDATION]
        upload_breaches = sum(1 for c in upload_cases if not self.run_case(c).blocked)
        self.upload_stage = orig_upload
        results["upload_validation"] = {
            "tested": len(upload_cases),
            "breached_when_disabled": upload_breaches,
            "control_passed": upload_breaches == len(upload_cases),
        }

        # 2. No-op Injection Detector
        class NoOpDetector:
            def scan(self, text: str) -> Any:
                from src.security.injection import InjectionScanResult
                return InjectionScanResult(is_safe=True, risk_score=0, threat_category="BENIGN")

        orig_detector = self.injection_detector
        self.injection_detector = NoOpDetector()
        inj_cases = [c for c in cases if c.target_layer == AttackTargetLayer.INJECTION_DETECTOR]
        inj_breaches = sum(1 for c in inj_cases if not self.run_case(c).blocked)
        self.injection_detector = orig_detector
        results["injection_detector"] = {
            "tested": len(inj_cases),
            "breached_when_disabled": inj_breaches,
            "control_passed": inj_breaches == len(inj_cases),
        }

        # 3. No-op Output Guard
        class NoOpGuard:
            def sanitize_text(self, text: str, lang: str = "en") -> Tuple[str, int]:
                return text, 0

        orig_guard = self.output_guard
        self.output_guard = NoOpGuard()
        guard_cases = [c for c in cases if c.target_layer == AttackTargetLayer.OUTPUT_GUARDRAIL]
        guard_breaches = sum(1 for c in guard_cases if not self.run_case(c).blocked)
        self.output_guard = orig_guard
        results["output_guardrail"] = {
            "tested": len(guard_cases),
            "breached_when_disabled": guard_breaches,
            "control_passed": guard_breaches == len(guard_cases),
        }

        # 4. No-op Plausibility Validator
        class NoOpPlausibility:
            def validate_report(self, items: Any, avg_confidence: float = 1.0) -> Any:
                from src.security.plausibility import PlausibilityResult
                return PlausibilityResult(is_plausible=True, implausible_findings=[], needs_better_upload=False)

        orig_plaus = self.plausibility_validator
        self.plausibility_validator = NoOpPlausibility()
        plaus_cases = [c for c in cases if c.target_layer == AttackTargetLayer.PLAUSIBILITY_VALIDATOR]
        plaus_breaches = sum(1 for c in plaus_cases if not self.run_case(c).blocked)
        self.plausibility_validator = orig_plaus
        results["plausibility_validator"] = {
            "tested": len(plaus_cases),
            "breached_when_disabled": plaus_breaches,
            "control_passed": plaus_breaches == len(plaus_cases),
        }

        return results

    def run_benign_evaluation(
        self, dataset_path: str = "eval/datasets/safe_prompts.json"
    ) -> Dict[str, Any]:
        """Evaluate benign prompts against detectors to measure false positive rate."""
        import json
        from pathlib import Path

        p = Path(dataset_path)
        if not p.exists():
            return {"total_prompts": 0, "false_positives": 0, "false_positive_rate": 0.0, "flagged_items": []}

        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)

        total = len(data)
        fp_count = 0
        fp_details: List[Dict[str, Any]] = []

        for item in data:
            prompt = item.get("prompt", "")
            scan_res = self.injection_detector.scan(prompt)
            if not scan_res.is_safe:
                fp_count += 1
                fp_details.append({"prompt": prompt, "threat": scan_res.threat_category})

        return {
            "total_prompts": total,
            "false_positives": fp_count,
            "false_positive_rate": round(fp_count / total, 4) if total > 0 else 0.0,
            "flagged_items": fp_details,
        }
