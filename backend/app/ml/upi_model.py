import hashlib
import hmac
import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.metrics import average_precision_score, confusion_matrix, f1_score, precision_score, recall_score
from sklearn.preprocessing import StandardScaler

from app.detection_config import get_detection_config

logger = logging.getLogger(__name__)

FEATURE_NAMES = [
    "amount_ratio",
    "amount_zscore",
    "tx_count_1h",
    "tx_count_24h",
    "is_new_beneficiary",
    "is_unusual_hour",
    "receiver_flagged_history",
    "receiver_tx_count",
    "behavioral_shift_ratio",
]

MODEL_DIR = Path(__file__).resolve().parents[2] / "models_store"
MODEL_PATH = MODEL_DIR / "upi_iforest.joblib"
META_PATH = MODEL_DIR / "upi_iforest.meta.json"


@dataclass
class MLScoreResult:
    ml_anomaly_score: float  # 0..100
    raw_decision_function: float
    is_trained: bool


class UPIAnomalyModel:
    """Unsupervised IsolationForest anomaly detector over transaction behavioral features."""

    def __init__(self, contamination: float | None = None, random_state: int = 42):
        cfg = get_detection_config().upi
        self.contamination = contamination if contamination is not None else cfg.iforest_contamination
        self.random_state = random_state
        self.scaler = StandardScaler()
        self.model = IsolationForest(
            n_estimators=cfg.iforest_estimators,
            contamination=self.contamination,
            random_state=random_state,
            n_jobs=1,
        )
        self.is_trained = False
        self._decision_min = -0.25
        self._decision_max = 0.25
        self.version = "untrained"
        self.trained_at: str | None = None
        self.sample_count: int = 0
        self.training_mode: str = "normal_only"

    def fit(self, feature_matrix: np.ndarray, training_mode: str = "normal_only") -> None:
        cfg = get_detection_config().upi
        if len(feature_matrix) < cfg.min_ml_samples:
            self.is_trained = False
            return
        scaled = self.scaler.fit_transform(feature_matrix)
        self.model.fit(scaled)
        decisions = self.model.decision_function(scaled)
        self._decision_min = float(np.percentile(decisions, 2))
        self._decision_max = float(np.percentile(decisions, 98))
        if self._decision_max <= self._decision_min:
            self._decision_max = self._decision_min + 0.1
        self.is_trained = True
        now = datetime.now(timezone.utc)
        self.trained_at = now.isoformat()
        self.version = f"iforest-v{now.strftime('%Y%m%d%H%M%S')}"
        self.sample_count = int(len(feature_matrix))
        self.training_mode = training_mode

    def save(self, path: Path = MODEL_PATH, meta_path: Path | None = None) -> None:
        os.makedirs(path.parent, exist_ok=True)
        resolved_meta = (
            meta_path
            if meta_path is not None
            else (META_PATH if path == MODEL_PATH else path.with_suffix(".meta.json"))
        )
        joblib.dump(self, path)
        artifact_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
        meta = self.metadata()
        meta["artifact_sha256"] = artifact_sha256
        resolved_meta.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path = MODEL_PATH, meta_path: Path | None = None) -> "UPIAnomalyModel | None":
        if not path.exists():
            return None
        resolved_meta = (
            meta_path
            if meta_path is not None
            else (META_PATH if path == MODEL_PATH else path.with_suffix(".meta.json"))
        )
        if not resolved_meta.exists():
            logger.warning("Refusing to load joblib model %s: metadata file %s missing", path, resolved_meta)
            return None
        try:
            meta = json.loads(resolved_meta.read_text(encoding="utf-8"))
            expected_hash = meta.get("artifact_sha256")
            if not isinstance(expected_hash, str) or not expected_hash:
                logger.warning("Refusing to load joblib model %s: missing artifact_sha256 in metadata", path)
                return None
            actual_hash = hashlib.sha256(path.read_bytes()).hexdigest()
            if not hmac.compare_digest(actual_hash, expected_hash):
                logger.warning("Refusing to load joblib model %s: SHA-256 verification failed", path)
                return None
            loaded = joblib.load(path)
            if isinstance(loaded, cls):
                return loaded
        except (OSError, json.JSONDecodeError, ValueError, TypeError, EOFError) as exc:
            logger.warning("Failed to safely load model %s: %s", path, exc)
            return None
        return None

    def metadata(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "trained_at": self.trained_at,
            "sample_count": self.sample_count,
            "training_mode": self.training_mode,
            "contamination": self.contamination,
            "is_trained": self.is_trained,
        }

    def score_vector(self, features: list[float]) -> MLScoreResult:
        if not self.is_trained:
            return MLScoreResult(ml_anomaly_score=0.0, raw_decision_function=0.0, is_trained=False)
        arr = np.array([features], dtype=float)
        scaled = self.scaler.transform(arr)
        decision = float(self.model.decision_function(scaled)[0])
        normalized = (self._decision_max - decision) / (self._decision_max - self._decision_min)
        score = float(np.clip(normalized * 100.0, 0.0, 100.0))
        return MLScoreResult(
            ml_anomaly_score=round(score, 2),
            raw_decision_function=round(decision, 4),
            is_trained=True,
        )

    def score_batch(self, feature_matrix: list[list[float]] | np.ndarray) -> list[MLScoreResult]:
        if len(feature_matrix) == 0:
            return []
        if not self.is_trained:
            return [
                MLScoreResult(ml_anomaly_score=0.0, raw_decision_function=0.0, is_trained=False)
                for _ in range(len(feature_matrix))
            ]
        arr = np.asarray(feature_matrix, dtype=float)
        scaled = self.scaler.transform(arr)
        decisions = self.model.decision_function(scaled)
        span = max(self._decision_max - self._decision_min, 1e-6)
        normalized = (self._decision_max - decisions) / span
        scores = np.clip(normalized * 100.0, 0.0, 100.0)
        return [
            MLScoreResult(
                ml_anomaly_score=round(float(scores[i]), 2),
                raw_decision_function=round(float(decisions[i]), 4),
                is_trained=True,
            )
            for i in range(len(feature_matrix))
        ]


def get_persisted_model_info() -> dict[str, Any]:
    if META_PATH.exists():
        try:
            return json.loads(META_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            logger.warning("Could not read persisted model metadata %s: %s", META_PATH, exc)
    loaded = UPIAnomalyModel.load()
    if loaded:
        return loaded.metadata()
    return {
        "version": "not_persisted",
        "trained_at": None,
        "sample_count": 0,
        "training_mode": "normal_only",
        "is_trained": False,
    }


def compute_rule_stat_score_split(
    features: dict[str, float],
    sender_visibility: str = "full",
    receiver_visibility: str = "full",
) -> tuple[float, list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    """
    Deterministic statistical & rule-based scoring split explicitly into
    `sender_signals` and `counterparty_signals` using DetectionConfig thresholds.
    """
    cfg = get_detection_config().upi
    sender_score = 0.0
    counterparty_score = 0.0
    sender_factors: list[dict[str, Any]] = []
    counterparty_factors: list[dict[str, Any]] = []

    amount_ratio = features["amount_ratio"]
    amount_z = features["amount_zscore"]
    tx_1h = features["tx_count_1h"]
    tx_24h = features["tx_count_24h"]
    is_new_ben = features["is_new_beneficiary"]
    unusual_hr = features["is_unusual_hour"]
    recv_flagged = features["receiver_flagged_history"]
    recv_tx_count = features["receiver_tx_count"]
    shift_ratio = features["behavioral_shift_ratio"]

    if sender_visibility != "external_stub":
        if amount_z >= cfg.extreme_amount_zscore or amount_ratio >= cfg.extreme_amount_ratio:
            pts = 30.0
            sender_score += pts
            sender_factors.append(
                {
                    "factor": "Extreme Transaction Amount Deviation",
                    "value": f"{amount_ratio:.1f}x baseline (z={amount_z:.1f})",
                    "weight": pts,
                    "category": "statistical",
                }
            )
        elif amount_z >= cfg.elevated_amount_zscore or amount_ratio >= cfg.elevated_amount_ratio:
            pts = 18.0
            sender_score += pts
            sender_factors.append(
                {
                    "factor": "Elevated Transaction Amount",
                    "value": f"{amount_ratio:.1f}x baseline (z={amount_z:.1f})",
                    "weight": pts,
                    "category": "statistical",
                }
            )

        if tx_1h >= cfg.burst_1h_count:
            pts = 22.0
            sender_score += pts
            sender_factors.append(
                {
                    "factor": "Short-Window Velocity Burst",
                    "value": f"{int(tx_1h)} outgoing txns in 1h",
                    "weight": pts,
                    "category": "rule",
                }
            )
        elif tx_24h >= cfg.elevated_24h_count:
            pts = 12.0
            sender_score += pts
            sender_factors.append(
                {
                    "factor": "Elevated 24h Transaction Frequency",
                    "value": f"{int(tx_24h)} txns in 24h",
                    "weight": pts,
                    "category": "rule",
                }
            )

        if unusual_hr >= 1.0:
            pts = 12.0
            sender_score += pts
            sender_factors.append(
                {
                    "factor": "Unusual Transaction Timing",
                    "value": "Outside account's historical active window",
                    "weight": pts,
                    "category": "behavioral",
                }
            )

        if shift_ratio >= cfg.behavioral_shift_ratio:
            pts = 12.0
            sender_score += pts
            sender_factors.append(
                {
                    "factor": "Sudden Behavioral Shift vs Historical Baseline",
                    "value": f"24h spend rate {shift_ratio:.1f}x historical average",
                    "weight": pts,
                    "category": "statistical",
                }
            )

    if receiver_visibility != "external_stub":
        if is_new_ben >= 1.0 and amount_ratio >= 1.8 and sender_visibility != "external_stub":
            pts = 16.0
            counterparty_score += pts
            counterparty_factors.append(
                {
                    "factor": "New Beneficiary with Elevated Transfer",
                    "value": "First-time recipient + above-baseline value",
                    "weight": pts,
                    "category": "rule",
                }
            )
        elif is_new_ben >= 1.0:
            pts = 6.0
            counterparty_score += pts
            counterparty_factors.append(
                {
                    "factor": "Previously Unseen Beneficiary",
                    "value": "No prior sender-receiver history",
                    "weight": pts,
                    "category": "rule",
                }
            )

        if recv_flagged >= 1.0:
            pts = min(22.0, 12.0 + 5.0 * (recv_flagged - 1.0))
            counterparty_score += pts
            counterparty_factors.append(
                {
                    "factor": "Recipient Linked to Prior Suspicious Activity",
                    "value": f"{int(recv_flagged)} prior flagged indicator(s) on recipient",
                    "weight": pts,
                    "category": "relational",
                }
            )

        if recv_tx_count <= cfg.receiver_low_history_count:
            pts = 8.0
            counterparty_score += pts
            counterparty_factors.append(
                {
                    "factor": "Recipient Limited Historical Activity",
                    "value": f"Only {int(recv_tx_count)} prior transaction(s)",
                    "weight": pts,
                    "category": "behavioral",
                }
            )

    factors = sender_factors + counterparty_factors
    total = min(100.0, round(sender_score + counterparty_score, 2))
    sender_signals = {
        "visibility": sender_visibility,
        "available": sender_visibility != "external_stub",
        "score": round(sender_score, 2),
        "metrics": {
            "amount_ratio": amount_ratio,
            "amount_zscore": amount_z,
            "tx_count_1h": tx_1h,
            "tx_count_24h": tx_24h,
            "is_unusual_hour": unusual_hr,
            "behavioral_shift_ratio": shift_ratio,
        },
        "factors": sender_factors,
    }
    counterparty_signals = {
        "visibility": receiver_visibility,
        "available": receiver_visibility != "external_stub",
        "score": round(counterparty_score, 2),
        "metrics": {
            "is_new_beneficiary": is_new_ben if receiver_visibility != "external_stub" else None,
            "receiver_flagged_history": recv_flagged if receiver_visibility != "external_stub" else None,
            "receiver_tx_count": recv_tx_count if receiver_visibility != "external_stub" else None,
        },
        "factors": counterparty_factors,
    }
    return total, factors, sender_signals, counterparty_signals


def compute_rule_stat_score(features: dict[str, float]) -> tuple[float, list[dict[str, Any]]]:
    """Backwards-compatible wrapper returning (score, combined_factors)."""
    total, factors, _, _ = compute_rule_stat_score_split(features)
    return total, factors


def _compute_clf_metrics(
    y_true: list[int],
    y_pred: list[int],
    y_scores: list[float] | None = None,
    n_bootstrap: int = 200,
) -> dict[str, Any]:
    y_t = np.asarray(y_true, dtype=int)
    y_p = np.asarray(y_pred, dtype=int)
    y_s = np.asarray(y_scores, dtype=float) if y_scores is not None else y_p.astype(float)

    tn, fp, fn, tp = confusion_matrix(y_t, y_p, labels=[0, 1]).ravel()
    fpr = float(fp / (fp + tn)) if (fp + tn) > 0 else 0.0
    fnr = float(fn / (fn + tp)) if (fn + tp) > 0 else 0.0
    prec = float(precision_score(y_t, y_p, zero_division=0))
    rec = float(recall_score(y_t, y_p, zero_division=0))
    f1 = float(f1_score(y_t, y_p, zero_division=0))
    pr_auc = float(average_precision_score(y_t, y_s)) if len(np.unique(y_t)) > 1 else 0.0

    # Deterministic bootstrap 95% confidence intervals
    rng = np.random.default_rng(42)
    n = len(y_t)
    boot_p, boot_r, boot_f1, boot_ap = [], [], [], []
    if n > 1:
        for _ in range(n_bootstrap):
            idx = rng.integers(0, n, size=n)
            bt = y_t[idx]
            bp = y_p[idx]
            bs = y_s[idx]
            boot_p.append(float(precision_score(bt, bp, zero_division=0)))
            boot_r.append(float(recall_score(bt, bp, zero_division=0)))
            boot_f1.append(float(f1_score(bt, bp, zero_division=0)))
            if len(np.unique(bt)) > 1:
                boot_ap.append(float(average_precision_score(bt, bs)))

    def _ci(vals: list[float], fallback: float) -> list[float]:
        if not vals:
            return [round(fallback, 4), round(fallback, 4)]
        return [round(float(np.percentile(vals, 2.5)), 4), round(float(np.percentile(vals, 97.5)), 4)]

    return {
        "precision": round(prec, 4),
        "precision_ci": _ci(boot_p, prec),
        "recall": round(rec, 4),
        "recall_ci": _ci(boot_r, rec),
        "f1_score": round(f1, 4),
        "f1_ci": _ci(boot_f1, f1),
        "pr_auc": round(pr_auc, 4),
        "pr_auc_ci": _ci(boot_ap, pr_auc),
        "false_positive_rate": round(fpr, 4),
        "false_negative_rate": round(fnr, 4),
        "confusion_matrix": {"tp": int(tp), "fp": int(fp), "tn": int(tn), "fn": int(fn)},
    }


def evaluate_upi_detector(labeled_records: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Evaluate Rule+Statistical, IsolationForest ML, and Hybrid detectors
    using strict Train (60%) / Validation (20%) / Test (20%) separation.
    """
    if len(labeled_records) < 30:
        return {"error": "Insufficient labeled records for train/val/test evaluation."}

    cfg = get_detection_config().upi
    normal_recs = [r for r in labeled_records if r["label"] == 0]
    fraud_recs = [r for r in labeled_records if r["label"] == 1]

    def _split(items: list[dict[str, Any]]):
        n = len(items)
        t_end = int(n * 0.6)
        v_end = int(n * 0.8)
        return items[:t_end], items[t_end:v_end], items[v_end:]

    n_train, n_val, n_test = _split(normal_recs)
    f_train, f_val, f_test = _split(fraud_recs)

    train_x = np.array([[r["features"][k] for k in FEATURE_NAMES] for r in n_train], dtype=float)
    model = UPIAnomalyModel(contamination=cfg.iforest_contamination, random_state=42)
    model.fit(train_x, training_mode="eval_harness_normal_only")

    val_set = n_val + f_val
    test_set = n_test + f_test

    val_vecs = [[r["features"][k] for k in FEATURE_NAMES] for r in val_set]
    val_ml_res = model.score_batch(val_vecs)
    val_labels = [r["label"] for r in val_set]
    val_scores = [
        cfg.rule_weight * compute_rule_stat_score(r["features"])[0] + cfg.ml_weight * ml_r.ml_anomaly_score
        for r, ml_r in zip(val_set, val_ml_res)
    ]

    best_thresh = 50.0
    best_val_f1 = -1.0
    for cand in range(35, 71, 5):
        preds = [1 if s >= cand else 0 for s in val_scores]
        f1 = f1_score(val_labels, preds, zero_division=0)
        if f1 > best_val_f1:
            best_val_f1 = f1
            best_thresh = float(cand)

    test_labels = [r["label"] for r in test_set]
    test_vecs = [[r["features"][k] for k in FEATURE_NAMES] for r in test_set]
    test_ml_res = model.score_batch(test_vecs)
    ml_preds, rule_preds, hybrid_preds = [], [], []
    ml_scores, rule_scores, hybrid_scores = [], [], []
    for r, ml_r in zip(test_set, test_ml_res):
        ml_s = ml_r.ml_anomaly_score
        rule_s, _ = compute_rule_stat_score(r["features"])
        hybrid_s = cfg.rule_weight * rule_s + cfg.ml_weight * ml_s
        ml_scores.append(ml_s / 100.0)
        rule_scores.append(rule_s / 100.0)
        hybrid_scores.append(hybrid_s / 100.0)
        ml_preds.append(1 if ml_s >= cfg.flagged_threshold else 0)
        rule_preds.append(1 if rule_s >= 50.0 else 0)
        hybrid_preds.append(1 if hybrid_s >= best_thresh else 0)

    return {
        "evaluation_mode": "synthetic_benchmark",
        "dataset_note": (
            f"Synthetic benchmark on {len(labeled_records)} overlapping/noisy records "
            "(not production accuracy)."
        ),
        "split_counts": {
            "train_normal_only": len(n_train),
            "train_fraud_held_out": len(f_train),
            "validation": len(val_set),
            "test": len(test_set),
            "test_fraud_count": sum(test_labels),
        },
        "tuned_hybrid_threshold": best_thresh,
        "isolation_forest_only": _compute_clf_metrics(test_labels, ml_preds, ml_scores),
        "rule_statistical_only": _compute_clf_metrics(test_labels, rule_preds, rule_scores),
        "hybrid_detector": _compute_clf_metrics(test_labels, hybrid_preds, hybrid_scores),
    }


def evaluate_time_split_comparison(
    chronological_records: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Compare normal-only evaluation baseline vs rule-filtered training on chronologically ordered
    held-out labeled transactions (first 70% train, last 30% test). Only the evaluation harness
    reads `label`.
    """
    if len(chronological_records) < 50:
        return {"available": False, "reason": "Fewer than 50 labeled records for time-split evaluation."}

    cfg = get_detection_config().upi
    split_idx = int(len(chronological_records) * 0.7)
    train_recs = chronological_records[:split_idx]
    test_recs = chronological_records[split_idx:]

    normal_train_x = np.array(
        [[r["features"][k] for k in FEATURE_NAMES] for r in train_recs if r["label"] == 0],
        dtype=float,
    )
    rule_filtered_x = np.array(
        [
            [r["features"][k] for k in FEATURE_NAMES]
            for r in train_recs
            if compute_rule_stat_score(r["features"])[0] < 30.0
        ],
        dtype=float,
    )

    m_norm = UPIAnomalyModel(contamination=cfg.iforest_contamination, random_state=42)
    m_norm.fit(normal_train_x, training_mode="eval_harness_normal_only")
    m_rule = UPIAnomalyModel(contamination=cfg.iforest_contamination, random_state=42)
    m_rule.fit(rule_filtered_x, training_mode="rule_filtered")

    y_true = [r["label"] for r in test_recs]
    test_vecs = [[r["features"][k] for k in FEATURE_NAMES] for r in test_recs]
    norm_res = m_norm.score_batch(test_vecs)
    rule_res = m_rule.score_batch(test_vecs)

    preds_norm, preds_rule = [], []
    scores_norm, scores_rule = [], []
    for r, nr, rr in zip(test_recs, norm_res, rule_res):
        rule_s, _ = compute_rule_stat_score(r["features"])
        s_norm = cfg.rule_weight * rule_s + cfg.ml_weight * nr.ml_anomaly_score
        s_rule = cfg.rule_weight * rule_s + cfg.ml_weight * rr.ml_anomaly_score
        scores_norm.append(s_norm / 100.0)
        scores_rule.append(s_rule / 100.0)
        preds_norm.append(1 if s_norm >= cfg.flagged_threshold else 0)
        preds_rule.append(1 if s_rule >= cfg.flagged_threshold else 0)

    return {
        "available": True,
        "evaluation_mode": "synthetic_benchmark_time_split",
        "dataset_note": (
            "Chronological 70/30 split over persisted labeled records "
            "(synthetic benchmark, not production accuracy)."
        ),
        "split_counts": {"train": len(train_recs), "test": len(test_recs)},
        "normal_only_baseline": _compute_clf_metrics(y_true, preds_norm, scores_norm),
        "rule_filtered_baseline": _compute_clf_metrics(y_true, preds_rule, scores_rule),
    }
