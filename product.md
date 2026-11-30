# Product Design Document: DeepExam
**Explainable Multimodal AI Framework for Secure Online Examination and Intelligent Proctoring**

---

## 1. Executive Summary & Vision

### 1.1 The Problem
Current commercial remote proctoring systems (e.g., Proctorio, Honorlock, Respondus) suffer from three critical flaws:
1. **The "Black Box" Problem:** Algorithms produce opaque "suspicion scores" (e.g., *78% Suspicious*) without interpretable evidence, leading to unfair accusations and student anxiety.
2. **High False Positive Rates:** Innocent behaviors—such as reading aloud to comprehend, looking off-screen to think, poor room lighting, or ethnic skin tone calibration biases—frequently trigger punitive lockouts.
3. **Privacy and Trust Deficits:** Intrusive full-disk scanning and opaque data retention foster adversarial relationships between students and educational institutions.

### 1.2 The Vision
**DeepExam** redefines automated proctoring by pairing **multimodal sensory monitoring** (vision, gaze, audio, object presence) with **Explainable AI (XAI)**. Every anomaly score is decomposed into auditable, human-understandable visual, acoustic, and behavioral feature attributions (via SHAP / SHapley Additive exPlanations and temporal confidence logs). DeepExam shifts the paradigm from *accusatory surveillance* to *transparent, evidence-based academic integrity assurance*.

---

## 2. Target Personas

| Persona | Role | Primary Needs & Pain Points |
| :--- | :--- | :--- |
| **Alex (Student / Test-Taker)** | Takes high-stakes remote exams from home | • Terrified of false-positive disqualifications.<br>• Needs clear, non-disruptive feedback if they accidentally drift out of frame.<br>• Demands fair, transparent post-exam explanations rather than arbitrary automated bans. |
| **Prof. Sarah (Examiner / Instructor)** | Creates assessments and reviews flagged sessions | • Lacks time to review hours of video per student.<br>• Needs an explainable dashboard pinpointing exact timestamps with attribution heatmaps and reasoning.<br>• Wants customizable sensitivity thresholds for diverse exam formats (e.g., open-scratchpad vs. closed-book). |
| **Dean Martinez (Admin / Compliance Auditor)** | Oversees institutional trust and academic appeals | • Requires immutable, tamper-evident audit logs to arbitrate grade appeals.<br>• Needs GDPR/FERPA compliant, privacy-respecting telemetry logs. |

---

## 3. User Journeys & Core Workflows

```mermaid
flowchart TD
    A[Student: System Check & Calibration] --> B[Gaze & Audio Baseline Capture]
    B --> C[Active Exam Session]
    C --> D{Multimodal AI Pipeline}
    D -->|Vision: Pose/Gaze/YOLO| E[Feature Extraction]
    D -->|Audio: Energy/Voice| E
    D -->|Environment: Multi-Face/Tab| E
    E --> F[Explainability & Anomaly Engine]
    F -->|Benign Drift| G[Subtle In-UI Gentle Nudge]
    F -->|High-Confidence Violation| H[Timestamped Evidence & SHAP Vector]
    G --> C
    C --> I[Exam Submission]
    H --> J[Post-Exam Explainable Audit Report]
    I --> J
    J --> K[Instructor Review & Decision]
```

### 3.1 Step 1: Pre-Exam Verification & Personalized Calibration
1. **Camera/Microphone Diagnostic:** Verifies audio levels, lighting conditions, and camera framing.
2. **Gaze & Head Pose Calibration:** Establishes normal screen-reading bounding boxes (students look at 5 anchor points) to prevent natural scanning from being flagged as looking away.
3. **Environment Scan:** Quick background noise floor baseline.

### 3.2 Step 2: Live In-Exam Monitoring (Non-Intrusive)
1. Real-time background analysis of:
   - **Gaze vector & head pose** (MediaPipe Face Mesh).
   - **Unauthorized objects** (YOLO for phones, secondary screens, books, earphones).
   - **Multi-person presence** (Face detection & tracking).
   - **Acoustic abnormalities** (sudden speech or whisper patterns).
2. **Gentle Student Feedback:** If the student's face is partially obscured or lighting dims, a subtle, non-punitive UI pill notifies them ("*Camera angle low - please center your face*").

### 3.3 Step 3: Post-Exam Explainable Review & Audit
1. Generates an **Explainable Integrity Report**.
2. Instead of a single raw score, the instructor sees:
   - **Chronological Anomaly Timeline:** Interactive event markers with clip previews.
   - **SHAP Feature Attribution:** Breakdown of what contributed to suspicion (e.g., *Head Yaw: +42%, Phone Detected (0.91 conf): +38%, Gaze Out-of-Bounds: +20%*).
   - **Direct Video Snippets:** Synchronized evidence clips around anomalous events.

---

## 4. Key Functional Features

### 4.1 Multimodal Anomaly Detection
- **Visual Gaze & Head Tracking:** 3D Head pose estimation (Yaw, Pitch, Roll) and Iris gaze tracking.
- **Unauthorized Object Identification:** Real-time detection of smartphones, headphones, notes, secondary displays.
- **Multi-Person & Absence Detection:** Instant detection if student leaves the frame or an unauthorized person appears.
- **Audio Energy & Voice Activity Detection (VAD):** Ambient sound level tracking and human speech spike detection.

### 4.2 Explainable AI (XAI) Engine
- **SHAP-Based Attribution Scorecard:** Translates raw multi-model feature vectors into percentage-based contribution bars for every flagged incident.
- **Natural Language Reason Generator:** Automatically formulates transparent justification strings (e.g., *"Event #4 flagged due to continuous 12s gaze divergence toward lower-left quadrant coinciding with 85dB speech spike"*).

### 4.3 Instructor/Auditor Triage Dashboard
- **Priority Queue:** Sorts submissions by anomaly count and severity index.
- **Interactive Timeline Player:** Scrub directly to flagged intervals with overlay bounding boxes and feature weight radars.
- **One-Click Override / Approval:** Instructors can mark false positives as "Excused" with feedback to calibrate future model adjustments.

---

## 5. Success Metrics & KPIs

| Metric | Target | Rationale |
| :--- | :--- | :--- |
| **False Positive Rate (FPR)** | $< 3.5\%$ | Minimizes student anxiety and unwarranted administrative escalations. |
| **Instructor Review Time Reduction** | $\ge 75\%$ reduction | Explainable summary snippets prevent instructors from watching full hours-long videos. |
| **Student Trust & Clarity Index** | $\ge 90\%$ satisfaction | Post-exam survey rating on fairness and transparency. |
| **Inference Latency** | $< 150\text{ ms}$ / frame | Ensures real-time processing without video stream buffering lag. |

---

## 6. Deliberate Non-Goals (Scope Boundaries)

To ensure rapid execution, zero architectural bloat, and maximum reliability, DeepExam explicitly excludes:
1. **Kernel-Level OS Lockdowns / Rootkits:** We do not install invasive ring-0 drivers or hook system kernel interrupts. Monitoring is browser/application-level.
2. **Biometric Keystroke / Typing Rhythm Profiling:** Focus remains strictly on computer vision, audio, and explainable behavioral telemetry.
3. **Full Custom LMS / Gradebook Engine:** DeepExam acts as a modular proctoring & examination engine with standardized REST/JSON APIs, not a replacement for Canvas or Moodle.
4. **Mobile Native Applications:** Focused entirely on standard desktop/laptop modern web browsers (Chrome, Edge, Firefox) with WebRTC capabilities.
