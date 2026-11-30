# UX/UI Design Document: DeepExam
**Interface Architecture, Design System & User Experience Specification**

---

## 1. UX Philosophy & Design Principles

1. **Calm, Transparent Feedback (No "Black-Box Panic"):** Traditional proctoring induces panic with loud red warnings and immediate lockouts. DeepExam treats minor drifts as calibration or posture adjustments and communicates state with calm, clear visual cues.
2. **Explainability First:** Every alert, score, and flag provides immediate visual provenance—showing the student or instructor *why* a signal occurred (e.g., eye gaze angle vector, background noise spike, or detected secondary device).
3. **Low Cognitive Load During Testing:** The student interface is distraction-free. Proctoring elements reside unobtrusively in the periphery, maintaining focus on the assessment questions.
4. **Actionable Proctor Triage:** Examiners can inspect flagged sessions in seconds through color-coded timeline scrubbing and SHAP feature attribution cards, eliminating hours of video playback.

---

## 2. Design System & Style Guide

### 2.1 Color Palette

```
Surface & Neutral:
  --bg-primary:      #0F172A (Slate 900 - Deep dark surface)
  --bg-secondary:    #1E293B (Slate 800 - Card / Panel container)
  --bg-tertiary:     #334155 (Slate 700 - Hover / Highlight)
  --text-primary:    #F8FAFC (Slate 50 - High contrast readable text)
  --text-secondary:  #94A3B8 (Slate 400 - Subtitle / Secondary label)
  --border-color:    #334155 (Subtle container border)

Brand & Accents:
  --brand-primary:   #6366F1 (Indigo 500 - Interactive buttons / Primary actions)
  --brand-hover:     #4F46E5 (Indigo 600)
  --brand-glow:      rgba(99, 102, 241, 0.25)

Explainability & Severity Tokens:
  --status-normal:   #10B981 (Emerald 500 - Verified / Safe / Normal Gaze)
  --status-nudge:    #F59E0B (Amber 500 - Calibration Drift / Ambient Noise / Warning)
  --status-flag:     #EF4444 (Rose 500 - High-Confidence Anomaly / Unauthorized Device)
  --shap-positive:   #EF4444 (Increases Suspicion Contribution)
  --shap-negative:   #10B981 (Decreases Suspicion / Supports Normalcy)
```

### 2.2 Typography & Badges
- **Font Stack:** Inter, system-ui, -apple-system, sans-serif for clean legibility.
- **Code & Timestamp Font:** JetBrains Mono / Fira Code for frame timestamps, telemetry values, and coordinate readings.
- **Explainability Badges:**
  - `[Normal · 99%]` (Emerald pill, subtle glow)
  - `[Gaze Drift · 3.2s]` (Amber pill)
  - `[Object: Mobile Phone · 0.94]` (Rose pill, bold tag)

---

## 3. Screen Breakdown & Wireframe Layouts

```mermaid
graph LR
    S1[Screen 1: Examiner Dashboard] --> S2[Screen 2: Student Calibration]
    S2 --> S3[Screen 3: Student Exam View]
    S1 --> S4[Screen 4: Live Proctor Monitor]
    S3 --> S5[Screen 5: Explainable Audit Report]
    S4 --> S5
```

---

### Screen 1: Examiner Dashboard & Exam Configurator

**Purpose:** Allows instructors to configure exam parameters, set multimodal sensitivity thresholds, and view all ongoing or completed sessions.

```
+------------------------------------------------------------------------------------+
|  DeepExam  |  Exams  ·  Live Monitor  ·  Audit Reports  ·  Settings      [Admin Profile] |
+------------------------------------------------------------------------------------+
|                                                                                    |
|  +-- Create New Assessment -----------------------------------------------------+  |
|  | Exam Title: [ Advanced Computer Systems Midterm                     ]         |  |
|  | Duration:   [ 90 mins ]   Total Questions: [ 30 ]                             |  |
|  |                                                                               |  |
|  | Multimodal Sensitivity Preset:                                                |  |
|  | ( ) Strict (Closed-book)   (*) Standard Balanced   ( ) Open-Scratchpad        |  |
|  |                                                                               |  |
|  | Fine-Tuning Flags:                                                            |  |
|  | [x] Eye Gaze Tracking (Tolerance: 25 deg)    [x] Audio Speech Spike (>65 dB)  |  |
|  | [x] YOLO Device Detection (Phone/Earphone)   [x] Multiple Face Detection      |  |
|  |                                                         [ Save & Publish Exam ]|  |
|  +-------------------------------------------------------------------------------+  |
|                                                                                    |
|  Active & Completed Exams:                                                         |
|  +-------------------------------------+-----------------------------------------+  |
|  | CS401 Midterm  | 42 Students Active | 3 Pending Reviews | [ Open Live Monitor ]|  |
|  | MATH202 Final  | Completed          | 1 Flagged Session | [ View Audit Reports]|  |
|  +-------------------------------------+-----------------------------------------+  |
+------------------------------------------------------------------------------------+
```

---

### Screen 2: Student Pre-Check & 5-Point Calibration Room

**Purpose:** Ensures camera/mic health and establishes a personalized gaze/head-pose baseline so natural screen scanning is never penalized.

```
+------------------------------------------------------------------------------------+
|  DeepExam  ·  Exam Setup & Calibration                       Step 2 of 3: Gaze Baseline|
+------------------------------------------------------------------------------------+
|                                                                                    |
|       (1) Top-Left [ * ]                              (2) Top-Right [   ]          |
|                                                                                    |
|                         +-----------------------+                                  |
|                         |    [Live Video Feed]  |                                  |
|                         |                       |                                  |
|                         |  (+) Head Pose Centered|                                 |
|                         |  (+) Lighting: Good   |                                  |
|                         |  (+) Mic Level: OK    |                                  |
|                         +-----------------------+                                  |
|                                                                                    |
|                                 (3) Center [   ]                                   |
|                                                                                    |
|       (4) Bottom-Left [   ]                           (5) Bottom-Right [   ]       |
|                                                                                    |
|  "Look directly at the glowing dot (1/5) without turning your head. Tracking..."   |
|  [ Progress Bar: ==================> 20% ]                                          |
|                                                                                    |
|                                                     [ Proceed to Exam (Disabled) ] |
+------------------------------------------------------------------------------------+
```

---

### Screen 3: Student Active Exam Interface

**Purpose:** Clean, distraction-free examination view with non-intrusive status indicators and gentle auto-adjust nudges.

```
+------------------------------------------------------------------------------------+
|  DeepExam | CS401 Midterm Exam          Time Remaining: 01:14:22   [ Proctor: Active ]|
+------------------------------------------------------------------------------------+
|  Question 14 of 30                                 |  Proctor Feed (PiP - Minimizable)|
|  ------------------------------------------------- |  +-----------------------------+ |
|  What is the primary role of a Memory Management   |  | [Live Camera Feed]          | |
|  Unit (MMU) in modern operating systems?           |  |                             | |
|                                                    |  | Status: (•) Good Framing    | |
|  ( ) A. Translates virtual addresses to physical   |  +-----------------------------+ |
|  ( ) B. Manages CPU instruction pipelining         |                                  |
|  ( ) C. Controls L1 cache write-back invalidation  |  Gentle Nudge Notification:      |
|  ( ) D. Handles disk DMA bus arbitration           |  +-----------------------------+ |
|                                                    |  | ℹ Camera tilted slightly.    | |
|                                                    |  |   Please center your face.  | |
|  [ << Previous ]   [ Flag for Review ]   [ Next >>]|  +-----------------------------+ |
|                                                    |                                  |
|  Question Grid:                                    |                                  |
|  [1] [2] [3] [4] [5] [6] [7] [8] [9] [10] [11] ... |                                  |
+------------------------------------------------------------------------------------+
```

---

### Screen 4: Real-Time Live Proctoring Grid (Examiner)

**Purpose:** Real-time multi-stream grid with instant priority sorting based on multimodal anomaly vectors.

```
+------------------------------------------------------------------------------------+
|  DeepExam · Live Monitor | CS401 Midterm (42 Active Candidates)    Filter: [ All | Flagged ]|
+------------------------------------------------------------------------------------+
|  [🚨 Priority Review: 2 Candidates]                                                |
|                                                                                    |
|  +--------------------------+  +--------------------------+  +-------------------+ |
|  | John Doe (ID: #1084)     |  | Emma Watson (ID: #1092)  |  | Alex Chen (#1055) | |
|  | [Video: YOLO Phone Box]  |  | [Video: Gaze Off-Screen] |  | [Video: Normal]   | |
|  |                          |  |                          |  |                   | |
|  | 🚨 PHONE DETECTED (94%)   |  | ⚠ GAZE DRIFT (8s)        |  | 🟢 NORMAL (99%)   | |
|  | [ Inspect Candidate ]    |  | [ Inspect Candidate ]    |  | [ Quick View ]    | |
|  +--------------------------+  +--------------------------+  +-------------------+ |
|                                                                                    |
|  Candidate Live Inspector (Drawer):                                                |
|  • Live Gaze Vector: Pitch -34°, Yaw +48° (Off-screen bottom-right)                |
|  • Object Detections: Cell phone (conf: 0.94, bbox: [320, 410, 480, 590])         |
|  • Audio Peak: 72 dB @ 11:42:05                                                    |
|  • Action: [ Send Gentle Warning ]  [ Mark for Audit ]  [ Pause Exam ]             |
+------------------------------------------------------------------------------------+
```

---

### Screen 5: Post-Exam Explainable Integrity Audit Report

**Purpose:** The centerpiece of DeepExam—comprehensive, transparent, SHAP-driven forensic audit for examiners and academic review boards.

```
+------------------------------------------------------------------------------------+
|  DeepExam  ·  Integrity Audit Report: John Doe (CS401 Midterm)                     |
+------------------------------------------------------------------------------------+
|  Summary Metrics:                                                                  |
|  • Integrity Confidence: 62% (Review Recommended)                                  |
|  • Total Flags: 2 High-Severity, 1 Moderate                                        |
|  • Exam Duration: 58m 12s | Submitted: 11:58 AM                                    |
|                                                                                    |
|  +-- Chronological Anomaly Timeline --------------------------------------------+  |
|  | 00:00        00:15         00:32 (🚩 #1)        00:44 (🚩 #2)         00:58   |  |
|  | [============|=============|====================|====================|]      |  |
|  |                             ^ 11:32:15 Phone     ^ 11:44:10 Multi-face        |  |
|  +-------------------------------------------------------------------------------+  |
|                                                                                    |
|  Selected Incident #1 (Timestamp 11:32:15 - Duration 6s):                         |
|  +-----------------------------------+-------------------------------------------+  |
|  | Synchronized Video Snippet        | SHAP Feature Attribution Analysis         |  |
|  | [ Video Replay with YOLO BBox ]   |                                           |  |
|  |                                   | Phone Detection Confidence:  [+48% =====] |  |
|  | Frame: 11:32:18                   | Gaze Yaw/Pitch Deviation:   [+28% ===  ] |  |
|  | [<< Step] [Play Clip] [Step >>]   | Voice Activity Level (dB):   [+16% ==   ] |  |
|  |                                   | Stable Head Baseline:        [-12% --   ] |  |
|  | Bounding Box: 'cell phone' (0.94) | ----------------------------------------- |  |
|  | Iris Gaze Vector: Lower-left 42°  | Net Anomaly Score: 80% (High Confidence)  |  |
|  +-----------------------------------+-------------------------------------------+  |
|                                                                                    |
|  Natural Language Audit Summary:                                                   |
|  "At 11:32:15, a high-confidence smartphone object (94%) was detected in the       |
|   lower-left frame, correlated with sustained downward gaze divergence (42°) and   |
|   a simultaneous 18dB ambient audio elevation."                                    |
|                                                                                    |
|  Instructor Action: [ Exonerate / Dismiss Flag ]   [ Confirm Academic Violation ]  |
+------------------------------------------------------------------------------------+
```

---

## 4. Interaction States, Transitions & Error Handling

| Scenario | UI State & Transition | Fallback / Graceful Degradation |
| :--- | :--- | :--- |
| **Temporary Camera Disconnect** | Screen shows amber modal: *"Camera feed paused. Reconnecting (3s)..."* Exam timer pauses for up to 60 seconds. | If not restored within 60s, session state is safely saved to local storage/backend and candidate is prompted to refresh. |
| **Poor Lighting / Low Contrast** | Sub-bar displays: *"Lighting low. Adjust your room light or screen brightness."* | Does not flag as cheating; marks frame telemetry as `low_confidence_visibility`. |
| **Network Jitter / Packet Drop** | Multimodal metrics batch locally in IndexedDB/session buffer and sync when connection stabilizes. | Audio/frame features downsampled to keep telemetry continuity unbroken. |
| **Accidental Tab Switch** | Toast notification: *"Please stay focused on the exam tab. Event logged."* | Recorded on timeline with exact duration in seconds. |
