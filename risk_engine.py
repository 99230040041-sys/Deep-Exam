"""
DeepExam Dynamic Risk Engine
Continuous probability scoring (0-100%) for exam proctoring with sliding time window,
exponential time-decay, multimodal weighted fusion, pattern correlation bonuses,
and explainability outputs.
"""

from typing import Dict, Any, List, Optional
import math
import time


class DynamicRiskEngine:
    """
    DynamicRiskEngine evaluates behavioral proctoring telemetry over a rolling time window
    to produce a continuous risk score (0.0 to 100.0) with detailed explainability breakdowns.
    """

    DEFAULT_CONFIG: Dict[str, Any] = {
        "window_size_seconds": 10.0,
        "time_decay_lambda": 0.2,  # Half-life ~3.5 seconds: ln(2)/0.2 ≈ 3.465s
        "correlation_window_seconds": 2.0,
        "modality_weights": {
            "visual": 0.45,
            "audio": 0.30,
            "system": 0.25,
        },
        "event_weights": {
            "gaze_deviation": 0.15,
            "multiple_faces": 0.40,
            "phone_detected": 0.50,
            "book_detected": 0.35,
            "talking_detected": 0.40,
            "whisper_detected": 0.25,
            "tab_switch": 0.30,
            "copy_paste": 0.25,
            "fullscreen_exit": 0.35,
        },
        "event_modalities": {
            "gaze_deviation": "visual",
            "multiple_faces": "visual",
            "phone_detected": "visual",
            "book_detected": "visual",
            "talking_detected": "audio",
            "whisper_detected": "audio",
            "tab_switch": "system",
            "copy_paste": "system",
            "fullscreen_exit": "system",
        },
        "correlation_multipliers": {
            2: 1.3,
            3: 1.6,
        },
        "human_readable_labels": {
            "gaze_deviation": "Prolonged gaze deviation",
            "multiple_faces": "Multiple faces detected",
            "phone_detected": "Smartphone detected",
            "book_detected": "Unauthorized notes/book detected",
            "talking_detected": "Background speech/talking",
            "whisper_detected": "Whispering detected",
            "tab_switch": "Tab switch / window blur",
            "copy_paste": "Clipboard copy/paste",
            "fullscreen_exit": "Fullscreen mode exited",
        },
    }

    def __init__(self, session_id: str, config: Optional[Dict[str, Any]] = None):
        """
        Initialize the DynamicRiskEngine with a session identifier and optional custom configuration.

        :param session_id: Unique exam session identifier (e.g., 'sess_1234_ST-1084')
        :param config: Optional custom overrides for weights, decay lambdas, and window sizes.
        """
        self.session_id: str = session_id
        self.config: Dict[str, Any] = self._merge_config(self.DEFAULT_CONFIG, config or {})
        self.events_buffer: List[Dict[str, Any]] = []

    def _merge_config(self, base: Dict[str, Any], custom: Dict[str, Any]) -> Dict[str, Any]:
        """Deep merge base and custom configuration dictionaries."""
        merged = base.copy()
        for k, v in custom.items():
            if isinstance(v, dict) and k in merged and isinstance(merged[k], dict):
                merged[k] = {**merged[k], **v}
            else:
                merged[k] = v
        return merged

    def add_event(self, event: Dict[str, Any], current_time: Optional[float] = None) -> None:
        """
        Add a proctoring event to the rolling buffer and prune events older than window_size_seconds.

        :param event: Dict with keys {timestamp, type, modality (optional), severity (optional), metadata (optional)}
        :param current_time: Optional reference epoch time (defaults to event.get('timestamp') or time.time())
        """
        evt = dict(event)

        # Standardize timestamp
        if "timestamp" not in evt or evt["timestamp"] is None:
            evt["timestamp"] = time.time()
        else:
            evt["timestamp"] = float(evt["timestamp"])

        event_type = evt.get("type", "unknown_event")

        # Auto-infer modality if omitted
        if "modality" not in evt or not evt["modality"]:
            evt["modality"] = self.config["event_modalities"].get(event_type, "visual")

        # Standardize severity multiplier (0.0 to 1.0, default 1.0)
        raw_sev = evt.get("severity", 1.0)
        if isinstance(raw_sev, (int, float)):
            evt["severity"] = max(0.0, min(1.0, float(raw_sev)))
        elif isinstance(raw_sev, str):
            sev_map = {"low": 0.5, "med": 0.75, "medium": 0.75, "high": 1.0, "critical": 1.0}
            evt["severity"] = sev_map.get(raw_sev.lower(), 1.0)
        else:
            evt["severity"] = 1.0

        if "metadata" not in evt:
            evt["metadata"] = {}

        self.events_buffer.append(evt)

        # Auto-prune buffer
        ref_time = current_time if current_time is not None else evt["timestamp"]
        self._prune_old_events(ref_time)

    def _prune_old_events(self, current_time: float) -> None:
        """Remove events outside the sliding time window."""
        window_size = float(self.config.get("window_size_seconds", 10.0))
        cutoff = current_time - window_size
        self.events_buffer = [e for e in self.events_buffer if e["timestamp"] >= cutoff]

    def compute_score(self, current_time: Optional[float] = None) -> Dict[str, Any]:
        """
        Compute the dynamic risk score (0.0 to 100.0) with exponential time decay,
        multimodal weighted fusion, pattern correlation bonuses, and explainability breakdown.

        :param current_time: Optional evaluation reference epoch time.
        :return: Dict containing score, confidence_level, contributing_factors, justification, and modality_breakdown.
        """
        if not self.events_buffer:
            return {
                "score": 0.0,
                "confidence_level": "Low",
                "contributing_factors": [],
                "justification": "Nominal baseline: No suspicious behavioral events in sliding window.",
                "modality_breakdown": {"visual": 0.0, "audio": 0.0, "system": 0.0},
            }

        ref_time = (
            current_time
            if current_time is not None
            else max(e["timestamp"] for e in self.events_buffer)
        )

        # Prune events relative to ref_time
        self._prune_old_events(ref_time)

        if not self.events_buffer:
            return {
                "score": 0.0,
                "confidence_level": "Low",
                "contributing_factors": [],
                "justification": "Nominal baseline: All prior events have aged out of the active window.",
                "modality_breakdown": {"visual": 0.0, "audio": 0.0, "system": 0.0},
            }

        lam = float(self.config.get("time_decay_lambda", 0.2))
        modality_weights: Dict[str, float] = self.config["modality_weights"]
        event_weights: Dict[str, float] = self.config["event_weights"]
        corr_window = float(self.config.get("correlation_window_seconds", 2.0))

        # 1. Calculate time-decayed impact for each event in buffer
        factor_raw_impacts: Dict[str, float] = {}
        factor_weights: Dict[str, float] = {}
        modality_raw_impacts: Dict[str, float] = {"visual": 0.0, "audio": 0.0, "system": 0.0}

        recent_modalities = set()

        for evt in self.events_buffer:
            age = max(0.0, ref_time - evt["timestamp"])
            time_decay = math.exp(-lam * age)

            etype = evt["type"]
            modality = evt["modality"].lower()
            severity = float(evt.get("severity", 1.0))

            m_weight = modality_weights.get(modality, 0.30)
            e_weight = event_weights.get(etype, 0.20)

            # Impact = Modality Base Weight * Event Weight * Severity * Exponential Time Decay
            raw_impact = m_weight * e_weight * severity * time_decay

            modality_raw_impacts[modality] = modality_raw_impacts.get(modality, 0.0) + raw_impact
            factor_raw_impacts[etype] = factor_raw_impacts.get(etype, 0.0) + raw_impact
            factor_weights[etype] = e_weight

            # Check if event is within recent correlation window (e.g. last 2 seconds)
            if age <= corr_window:
                recent_modalities.add(modality)

        # 2. Base Composite Score
        raw_score_sum = sum(modality_raw_impacts.values())

        # 3. Pattern Correlation Bonus
        num_recent_modalities = len(recent_modalities)
        correlation_multiplier = 1.0
        if num_recent_modalities >= 3:
            correlation_multiplier = self.config["correlation_multipliers"].get(3, 1.6)
        elif num_recent_modalities == 2:
            correlation_multiplier = self.config["correlation_multipliers"].get(2, 1.3)

        # Scale raw sum to 0-100 range (raw single violation is typically ~0.15-0.22 -> ~15-25 points)
        # Using a calibrated scaling factor of 100.0
        base_scaled = raw_score_sum * 100.0
        final_score = min(100.0, round(base_scaled * correlation_multiplier, 1))

        # 4. Compute Scale Factor for breakdown consistency
        scale_ratio = (final_score / base_scaled) if base_scaled > 0 else 1.0

        # Modality Breakdown
        modality_breakdown = {
            "visual": round(min(100.0, modality_raw_impacts.get("visual", 0.0) * 100.0 * scale_ratio), 1),
            "audio": round(min(100.0, modality_raw_impacts.get("audio", 0.0) * 100.0 * scale_ratio), 1),
            "system": round(min(100.0, modality_raw_impacts.get("system", 0.0) * 100.0 * scale_ratio), 1),
        }

        # Contributing Factors list sorted by contribution descending
        contributing_factors = []
        for f_type, raw_imp in sorted(factor_raw_impacts.items(), key=lambda x: x[1], reverse=True):
            f_contrib = round(raw_imp * 100.0 * scale_ratio, 1)
            if f_contrib > 0.0:
                contributing_factors.append({
                    "factor": f_type,
                    "weight": factor_weights.get(f_type, 0.20),
                    "contribution": f_contrib,
                })

        # 5. Confidence Level
        confidence_level = self._get_confidence_level(final_score)

        # 6. Natural Language Justification
        justification = self._generate_justification(confidence_level, contributing_factors, correlation_multiplier)

        return {
            "score": final_score,
            "confidence_level": confidence_level,
            "contributing_factors": contributing_factors,
            "justification": justification,
            "modality_breakdown": modality_breakdown,
        }

    def _get_confidence_level(self, score: float) -> str:
        """Categorize risk score into Low, Medium, High, or Critical."""
        if score >= 85.0:
            return "Critical"
        elif score >= 60.0:
            return "High"
        elif score >= 30.0:
            return "Medium"
        else:
            return "Low"

    def _generate_justification(
        self,
        confidence_level: str,
        contributing_factors: List[Dict[str, Any]],
        correlation_multiplier: float
    ) -> str:
        """Formulate a concise, transparent human-readable justification."""
        if not contributing_factors:
            return "Low risk: No suspicious behavioral patterns detected."

        labels = self.config.get("human_readable_labels", {})
        top_labels = [
            labels.get(f["factor"], f["factor"].replace("_", " ").capitalize())
            for f in contributing_factors[:3]
        ]

        factors_text = " + ".join(top_labels)
        correlation_note = ""
        if correlation_multiplier > 1.0:
            correlation_note = f" (Multimodal correlation bonus {correlation_multiplier}x applied)"

        return f"{confidence_level} risk: {factors_text}.{correlation_note}"

    def reset(self) -> None:
        """Clear all events in the rolling buffer for a fresh exam session."""
        self.events_buffer.clear()

    def update_config(self, config: Dict[str, Any]) -> None:
        """
        Dynamically update engine weights, decay rates, or thresholds at runtime.

        :param config: Dictionary of parameters to update.
        """
        self.config = self._merge_config(self.config, config)

    def get_events(self) -> List[Dict[str, Any]]:
        """Return a copy of all currently active events in the rolling window."""
        return [dict(e) for e in self.events_buffer]
