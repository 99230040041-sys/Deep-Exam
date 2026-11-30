"""
DeepExam Explainable AI (XAI) Engine
Computes SHAP (SHapley Additive exPlanations) feature attributions and generates
natural language justifications for proctoring anomalies.
"""

import numpy as np

# Canonical feature names evaluated by the multimodal proctoring pipeline
FEATURE_NAMES = [
    'phone_detected',
    'gaze_deviation',
    'head_yaw_pitch',
    'multi_person_count',
    'audio_speech_db',
    'mar_speech_active',
    'tab_blur_duration'
]

# Baseline expected nominal values for a calm, compliant exam session
BASELINE_FEATURES = {
    'phone_detected': 0.0,
    'gaze_deviation': 5.0, # Normal small screen scanning in degrees
    'head_yaw_pitch': 4.0, # Normal posture in degrees
    'multi_person_count': 1.0, # Exactly 1 student in frame
    'audio_speech_db': -65.0, # Ambient background noise floor (dBFS)
    'mar_speech_active': 0.12, # Mouth closed/silent
    'tab_blur_duration': 0.0 # 0 seconds lost focus
}

# Sensitivity weights for the linear Shapley approximation surrogate model
FEATURE_WEIGHTS = {
    'phone_detected': 0.95,
    'gaze_deviation': 0.022,
    'head_yaw_pitch': 0.018,
    'multi_person_count': 0.85,
    'audio_speech_db': 0.020,
    'mar_speech_active': 0.65,
    'tab_blur_duration': 0.25
}

def compute_shap_attributions(telemetry_features, violation_type="ANOMALY"):
    """
    Computes exact local Shapley additive attributions for incoming telemetry features.
    Returns:
        dict of feature_name -> contribution percentage (summing to 100% of anomaly delta)
        float anomaly_score (0.0 to 1.0)
        str risk_level ('LOW', 'MEDIUM', 'HIGH')
    """
    raw_attributions = {}
    total_positive_contrib = 0.0

    # 1. Calculate raw additive difference from baseline
    for feat in FEATURE_NAMES:
        val = float(telemetry_features.get(feat, BASELINE_FEATURES[feat]))
        baseline = BASELINE_FEATURES[feat]
        weight = FEATURE_WEIGHTS[feat]

        if feat == 'multi_person_count':
            delta = max(0.0, val - 1.0) * weight
        elif feat == 'audio_speech_db':
            delta = max(0.0, (val - (-55.0))) * weight if val > -55.0 else 0.0
        elif feat == 'mar_speech_active':
            delta = max(0.0, (val - 0.35)) * weight if val > 0.35 else 0.0
        else:
            delta = max(0.0, (val - baseline)) * weight

        raw_attributions[feat] = delta
        total_positive_contrib += delta

    # If no major deviation detected, provide nominal baseline distribution
    if total_positive_contrib <= 0.01:
        shap_percentages = {feat: 0.0 for feat in FEATURE_NAMES}
        anomaly_score = 0.05
        risk_level = 'LOW'
        return shap_percentages, anomaly_score, risk_level

    # 2. Normalize into interpretable percentages
    shap_percentages = {}
    for feat, raw_val in raw_attributions.items():
        pct = round((raw_val / total_positive_contrib) * 100.0, 1)
        if pct > 0:
            shap_percentages[feat] = pct

    # 3. Determine Anomaly Score and Risk Level
    anomaly_score = min(0.99, round(float(1.0 - np.exp(-total_positive_contrib * 1.4)), 3))
    
    if anomaly_score >= 0.70 or 'phone_detected' in shap_percentages and shap_percentages['phone_detected'] > 30:
        risk_level = 'HIGH'
    elif anomaly_score >= 0.40:
        risk_level = 'MEDIUM'
    else:
        risk_level = 'LOW'

    return shap_percentages, anomaly_score, risk_level

def generate_xai_explanation(violation_type, telemetry_features, shap_percentages):
    """
    Generates a natural language, transparent justification string based on top SHAP contributors.
    """
    if not shap_percentages:
        return f"Nominal baseline maintained. No significant integrity deviation recorded for {violation_type}."

    # Sort features by contribution
    sorted_contributors = sorted(shap_percentages.items(), key=lambda x: x[1], reverse=True)
    top_factor, top_pct = sorted_contributors[0]

    reasons = []
    if 'phone_detected' in shap_percentages and shap_percentages['phone_detected'] > 15:
        conf = telemetry_features.get('phone_detected', 0.9)
        reasons.append(f"unauthorized mobile phone identified ({int(conf * 100)}% conf)")

    if 'gaze_deviation' in shap_percentages and shap_percentages['gaze_deviation'] > 15:
        deg = telemetry_features.get('gaze_deviation', 28)
        reasons.append(f"sustained off-screen gaze shift ({int(deg)}° deviation)")

    if 'multi_person_count' in shap_percentages and shap_percentages['multi_person_count'] > 15:
        cnt = telemetry_features.get('multi_person_count', 2)
        reasons.append(f"presence of {int(cnt)} distinct faces in camera frame")

    if 'audio_speech_db' in shap_percentages and shap_percentages['audio_speech_db'] > 15:
        db = telemetry_features.get('audio_speech_db', -42)
        reasons.append(f"elevated vocal speech acoustic level ({int(db)} dBFS)")

    if 'tab_blur_duration' in shap_percentages and shap_percentages['tab_blur_duration'] > 15:
        sec = telemetry_features.get('tab_blur_duration', 3.5)
        reasons.append(f"browser tab focus loss duration ({sec:.1f}s)")

    if not reasons:
        reasons.append(f"{top_factor.replace('_', ' ')} contributing +{top_pct}% to suspicion vector")

    explanation = f"Flagged with primary attribution: {', '.join(reasons)}. Decomposed via SHAP XAI with dominant factor '{top_factor}' at +{top_pct}% weight."
    return explanation
