# Engineering Design Document: DeepExam
**Technical Architecture, Multimodal AI Pipeline, API Specifications & Testing Strategy**

---

## 1. System Architecture & Tech Stack

DeepExam is engineered as a decoupled, low-latency, multimodal assessment and proctoring platform that combines computer vision, acoustic feature extraction, and explainable machine learning.

```mermaid
flowchart TB
    subgraph Client["Frontend Client (HTML5 / CSS3 / Vanilla ES6+ JS)"]
        UI[Student Exam / Calibration Interface]
        CAM[WebRTC MediaStream / Video Capture]
        MIC[Web Audio API AudioContext / AnalyserNode]
        EVENT[Browser Focus & Fullscreen Telemetry]
        CANVAS[Offscreen Canvas Frame Downsampler]
    end

    subgraph Backend["Flask Backend Server (Python 3.10+)"]
        API[REST & SSE Telemetry Endpoints]
        DISPATCH[Async Stream / Frame Dispatcher]
        DB[(SQLite / JSON Event Store)]
    end

    subgraph AI_Engine["Multimodal AI & Explainability Engine"]
        CV[OpenCV Engine: Pose SolvePnP & Frame Overlays]
        MP[MediaPipe: 468-point FaceMesh & Iris Gaze Tracking]
        YOLO[Ultralytics YOLOv8: Unauthorized Object Detection]
        AUDIO[Acoustic Engine: RMS Energy & VAD Filter]
        FUSION[Multimodal Feature Vector Fusion]
        SHAP_MOD[SHAP Explainability & Attribution Engine]
    end

    subgraph Proctor_UI["Instructor / Auditor Dashboard"]
        LIVE[Live Candidate Grid & Anomaly Triage]
        REPORT[Explainable Audit Report & SHAP Radar]
    end

    CAM --> CANVAS --> API
    MIC --> API
    EVENT --> API
    API --> DISPATCH
    DISPATCH --> CV --> MP --> FUSION
    DISPATCH --> YOLO --> FUSION
    DISPATCH --> AUDIO --> FUSION
    FUSION --> SHAP_MOD --> DB
    DB --> REPORT
    DISPATCH --> LIVE
```

### 1.1 Technology Stack Details

| Layer | Technology | Purpose & Responsibility |
| :--- | :--- | :--- |
| **Frontend** | HTML5, Modern CSS3 (Slate theme), Vanilla JavaScript (ES6+) | Real-time WebRTC media capture, Web Audio API processing, distraction-free student exam room, 5-point gaze calibration HUD, examiner live triage grid, and SHAP visualizer. |
| **Backend Web Framework** | Python 3.10+, Flask, Flask-CORS | API routing, multipart frame ingestion, session state management, SQLite persistence, SSE (Server-Sent Events) live streaming. |
| **Computer Vision Core** | **OpenCV (`cv2`)** | 3D head pose perspective calculation via `cv2.solvePnP`, image resizing, ROI bounding box overlays, evidence frame snapshot generation. |
| **Landmarking & Gaze** | **MediaPipe (`mediapipe.solutions.face_mesh`)** | 468-point 3D facial landmark extraction, eye contour detection, Iris landmark coordinates (left: [468-472], right: [473-477]) for gaze vector estimation. |
| **Object & Person Detection** | **Ultralytics YOLOv8 (`yolov8n.pt`)** | Real-time detection of unauthorized exam items (cell phones, secondary monitors, laptops, books/notes) and multiple person detection in frame. |
| **Explainable AI (XAI)** | **SHAP (`shap`)** | Computes additive feature attributions (Shapley values) for each flagged event against a baseline feature distribution, yielding exact percentage weights for visual, acoustic, and behavioral anomalies. |
| **Storage & Persistence** | **SQLite3 / JSON Lines Store** | Persistent audit records, calibration baselines, timestamped anomaly logs, and SHAP explanation vectors. |

---

## 2. Repository File Structure

```
DeepExam/
├── product.md                     # Product requirements & PM spec
├── ui.md                          # UX/UI design & wireframe spec
├── engineering.md                 # Technical design doc (this file)
├── app.py                         # Flask application entry point & route registration
├── requirements.txt               # Python package dependencies
│
├── config/
│   ├── __init__.py
│   └── settings.py                # Environment configs, model paths, thresholds
│
├── core/
│   ├── __init__.py
│   ├── gaze_tracker.py            # MediaPipe FaceMesh & 3D gaze vector calculation
│   ├── head_pose.py               # 3D Head Pose estimation (Yaw, Pitch, Roll via SolvePnP)
│   ├── object_detector.py         # YOLOv8 unauthorized item and person counter
│   ├── audio_analyzer.py          # Audio energy RMS & voice activity detector
│   ├── fusion_engine.py           # Multimodal feature aggregation & anomaly scoring
│   └── explainer.py               # SHAP feature attribution & natural language reasoning
│
├── models/
│   ├── yolov8n.pt                 # YOLOv8 nano model weights
│   └── anomaly_classifier.joblib  # Trained baseline tabular anomaly ensemble
│
├── storage/
│   ├── __init__.py
│   ├── db.py                      # SQLite connection & schema initialization
│   └── evidence_store.py          # Frame capture & snippet storage manager
│
├── templates/
│   ├── index.html                 # Landing & Role Selection
│   ├── student_calibration.html   # 5-point gaze & hardware calibration
│   ├── student_exam.html          # Clean exam interface with background proctoring
│   ├── proctor_dashboard.html     # Examiner live monitor & candidate triage
│   └── audit_report.html          # Explainable audit report with SHAP breakdowns
│
├── static/
│   ├── css/
│   │   ├── main.css               # Global theme tokens, typography, layout
│   │   ├── exam.css               # Student exam room styles
│   │   └── dashboard.css          # Examiner grid, timeline, and SHAP cards
│   ├── js/
│   │   ├── calibration.js         # 5-point gaze anchor collector
│   │   ├── exam_stream.js         # WebRTC / Canvas frame sampler & audio sender
│   │   ├── live_monitor.js        # SSE live updates & alert handler
│   │   └── shap_visualizer.js     # Interactive SHAP waterfall & radar charts
│   └── assets/                    # Icons, logos, and UI graphics
│
└── tests/
    ├── __init__.py
    ├── test_gaze_tracker.py       # Unit tests for gaze and iris mathematics
    ├── test_head_pose.py          # Unit tests for 3D SolvePnP rotation angles
    ├── test_object_detector.py    # Unit tests for YOLO class filters & person count
    ├── test_audio_analyzer.py     # Unit tests for audio RMS energy & VAD
    ├── test_fusion_engine.py      # Unit tests for multi-sensor score aggregation
    └── test_explainer.py          # Unit tests for SHAP feature attribution calculations
```

---

## 3. API Endpoints Specification

### 3.1 Session & Calibration APIs
- **`POST /api/session/create`**
  - **Body:** `{ "student_id": "ST1042", "exam_id": "CS401", "student_name": "John Doe" }`
  - **Response:** `{ "session_id": "sess_9f8a7b", "status": "CALIBRATION_REQUIRED" }`

- **`POST /api/session/calibrate`**
  - **Body:** `{ "session_id": "sess_9f8a7b", "calibration_points": [{"x": 0.1, "y": 0.1, "iris_left": [x,y], "iris_right": [x,y]}, ...], "audio_noise_floor_db": 34.2 }`
  - **Response:** `{ "status": "CALIBRATED", "baseline_established": true }`

### 3.2 Multimodal Telemetry Ingestion APIs
- **`POST /api/telemetry/frame`**
  - **Body (Multipart/Form-Data or Base64 JSON):**
    - `session_id`: String
    - `timestamp`: Float (epoch ms)
    - `frame`: Base64 JPEG or binary image
    - `audio_rms_db`: Float
    - `tab_focus_state`: Boolean (`true` = focused, `false` = blur)
  - **Response:**
    ```json
    {
      "anomaly_detected": true,
      "severity": "HIGH",
      "anomaly_score": 0.84,
      "flags": ["PHONE_DETECTED", "GAZE_DIVERGENCE"],
      "nudge_message": "Please center your view on the screen."
    }
    ```

### 3.3 Examiner & Explainable Audit APIs
- **`GET /api/proctor/live/<exam_id>`**
  - **Type:** Server-Sent Events (SSE) stream or REST Polling.
  - **Payload:** Stream of active candidates, current states, latest frame preview URLs, and real-time alert flags.

- **`GET /api/reports/<session_id>/explain`**
  - **Response:**
    ```json
    {
      "session_id": "sess_9f8a7b",
      "overall_integrity_score": 0.64,
      "total_incidents": 2,
      "incidents": [
        {
          "incident_id": "inc_01",
          "timestamp": "2026-08-29T11:32:15Z",
          "duration_seconds": 6.4,
          "snapshot_url": "/static/evidence/sess_9f8a7b_inc_01.jpg",
          "anomaly_score": 0.88,
          "shap_attribution": {
            "phone_detected": 0.48,
            "gaze_deviation": 0.28,
            "audio_level_db": 0.16,
            "head_pitch_yaw": 0.08,
            "tab_blur": 0.00
          },
          "explanation_text": "High-confidence smartphone detected (94%) accompanied by sustained downward gaze divergence (42°) and 18dB audio elevation."
        }
      ]
    }
    ```

---

## 4. Multimodal AI Pipeline Details

### 4.1 3D Head Pose & Gaze Vector (MediaPipe + OpenCV)
1. **Facial Landmark Mesh:** MediaPipe FaceMesh produces 468 3D landmarks ($x, y, z$).
2. **Head Pose via `cv2.solvePnP`:**
   - 6 standard 3D canonical facial feature points: Nose tip (landmark 1), Chin (landmark 199), Left eye outer corner (landmark 33), Right eye outer corner (landmark 263), Left mouth corner (landmark 61), Right mouth corner (landmark 291).
   - Camera matrix estimated using frame dimensions with focal length $f = \text{width}$.
   - Solves for Rotation Vector ($R$) and Translation Vector ($T$), converting $R$ to Euler Angles: $\text{Yaw}, \text{Pitch}, \text{Roll}$.
3. **Gaze Estimation:** Computes iris centers (landmarks 468-477) normalized against eye corner bounding boxes. If deviation exceeds calibrated threshold ($\theta > 28^\circ$) for $> 3.0\text{ seconds}$, gaze divergence is logged.

### 4.2 Unauthorized Object Detection (Ultralytics YOLOv8)
1. Ingests downsampled frame (e.g., $640 \times 480$).
2. Target COCO classes filtered:
   - `class 67: cell phone`
   - `class 73: book`
   - `class 63: laptop`
   - `class 0: person` (Flags when `person_count != 1`)
3. Bounding box and confidence scores ($c \ge 0.50$) extracted and annotated onto the evidence frame buffer.

### 4.3 Multimodal Anomaly Fusion & Explainability (SHAP)
1. **Feature Vector:** Each interval produces a normalized 8-dimensional telemetry feature vector:
   $$X = [d_{\text{gaze}}, \theta_{\text{yaw}}, \theta_{\text{pitch}}, c_{\text{phone}}, c_{\text{book}}, n_{\text{person}}, E_{\text{audio}}, t_{\text{blur}}]$$
2. **Anomaly Scoring Ensemble:** A fast Tree-based ensemble evaluates $P(\text{anomaly} \mid X)$.
3. **SHAP Attribution Engine:**
   - Computes local Shapley values: $\phi_i(X)$ where $\sum_{i=1}^M \phi_i(X) = f(X) - E[f(X)]$.
   - Normalizes $\phi_i$ into percentage contributions for the UI bar chart.
   - Generates natural language summary strings based on the top contributing features.

---

## 5. Testing Strategy

```mermaid
graph TD
    T[Test Suite: Pytest] --> T1[Core Mathematical & Tracking Unit Tests]
    T --> T2[Model Wrapper & Object Filtering Unit Tests]
    T --> T3[XAI & Attribution Unit Tests]
    T --> T4[API Integration & Session Workflow Tests]
```

### 5.1 Specific Functions to Unit-Test

| Test Module | Target Function / Class | Test Case & Verification Criteria |
| :--- | :--- | :--- |
| `test_gaze_tracker.py` | `calculate_iris_gaze_ratio(landmarks, eye_corners)` | Verifies normalized iris center ratio is within $[0.0, 1.0]$. Asserts gaze shifts left/right correctly shift ratio. |
| `test_gaze_tracker.py` | `is_gaze_divergent(current_ratio, baseline_ratio, tolerance)` | Returns `True` when ratio deviation exceeds calibrated tolerance for duration threshold; returns `False` during minor micro-saccades. |
| `test_head_pose.py` | `estimate_head_pose_angles(landmarks, frame_shape)` | Returns Euler angles `(yaw, pitch, roll)` in degrees. Asserts frontal face yields yaw/pitch within $\pm 10^\circ$. |
| `test_object_detector.py` | `filter_unauthorized_objects(yolo_detections, confidence_thresh=0.5)` | Filters out non-target COCO classes (e.g., chair, bottle) and returns only target unauthorized items (phone, book) exceeding confidence threshold. |
| `test_object_detector.py` | `evaluate_person_count(detected_persons)` | Returns `MULTIPLE_PERSONS` when count $> 1$, `ABSENCE` when count $== 0$, and `NORMAL` when count $== 1$. |
| `test_audio_analyzer.py` | `compute_rms_db(audio_samples)` | Correctly converts PCM audio buffer to decibel RMS level. Asserts silence yields $< 30\text{ dB}$ and simulated speech yields $> 60\text{ dB}$. |
| `test_fusion_engine.py` | `aggregate_feature_vector(vision_data, audio_data, tab_data)` | Assembles correctly normalized 8-element float numpy array with all bounded values in $[0.0, 1.0]$. |
| `test_fusion_engine.py` | `compute_anomaly_score(feature_vector)` | Output score is bounded between $0.0$ and $1.0$. Asserts phone + diverted gaze produces high score ($> 0.75$). |
| `test_explainer.py` | `explain_anomaly_instance(feature_vector)` | Computes SHAP attributions whose sum matches $f(x) - \text{base\_value}$. Asserts highest feature attribution corresponds to the dominant anomaly. |
| `test_explainer.py` | `generate_natural_language_explanation(shap_values, feature_names)` | Returns human-readable string correctly naming the primary violating factors with percentage attributions. |

---

## 6. What's Deliberately NOT Being Tested

To maintain lean, high-velocity CI/CD and eliminate flaky non-deterministic tests, the following are explicitly out of scope for automated unit testing:

1. **Hardware Driver & Physical Webcam/Mic IO:** We do not test actual physical USB camera or microphone hardware connections. All vision and audio tests use mock frame buffers (NumPy matrices) and synthetic PCM byte arrays.
2. **YOLO Deep Neural Network Weight Convergence:** We do not test the internal PyTorch gradient descent or retraining of YOLOv8; we only test inference output parsing and class filtering logic.
3. **Third-Party OpenCV / MediaPipe Library Internals:** We do not unit-test OpenCV’s internal C++ implementation of `solvePnP` or MediaPipe's internal graph runtime; we validate our wrapper interfaces and input/output contracts.
4. **Browser Hardware Media Permission Dialogs:** We do not run automated browser tests requiring physical user clicks on browser "Allow Camera/Microphone" security prompts in headless CI environments.
5. **GPU Hardware Acceleration Flags:** Tests are designed to run deterministically on standard CPU architectures without requiring dedicated CUDA/TensorRT hardware runners.
