/**
 * DeepExam Automated Screenshot Evidence Capture Engine (evidence_capture.js)
 * 
 * Automatically captures high-resolution watermarked snapshots from the webcam
 * when suspicious proctoring triggers fire (phone_detected, book_detected, multiple_faces, etc.).
 * 
 * Features:
 * 1. Automatic triggers for: phone_detected, book_detected, multiple_faces,
 *    talking_detected, gaze_deviation, tab_switch, copy_paste, fullscreen_exit.
 * 2. 4-Corner Overlay Watermarks:
 *    - Top-left: Event Type with Icon (e.g. "📱 PHONE DETECTED")
 *    - Top-right: Risk Score (e.g. "Risk: 91%")
 *    - Bottom-right: Timestamp "YYYY-MM-DD HH:MM:SS"
 *    - Bottom-left: Student ID "ST-1084"
 * 3. Offscreen canvas at native video resolution, encoded as JPEG base64 (quality 0.75).
 * 4. Per-event throttling (max 1 capture per 3s per event type; parallel across different events).
 * 5. FIFO upload queue (up to 5 items) with 5-second automatic retry on failure.
 * 6. POST to /api/evidence/upload.
 */

(function (global) {
    'use strict';

    const CONFIG = {
        jpegQuality: 0.75,
        thumbnailWidth: 200,
        thumbnailHeight: 150,
        cooldownMs: 3000,        // Max 1 capture per 3 seconds per event type
        maxQueueSize: 5,         // Queue up to 5 items if upload fails
        retryIntervalMs: 5000,   // Retry failed uploads every 5s
        uploadEndpoint: '/api/evidence/upload',
        defaultStudentId: 'ST-1084',
        defaultExamId: 'CS401',
        defaultSessionId: 'sess_default'
    };

    // Event Display Configuration & Default Risk Scores
    const EVENT_CONFIGS = {
        'phone_detected': { label: '📱 PHONE DETECTED', riskScore: 91, severity: 'HIGH' },
        'book_detected': { label: '📖 BOOK DETECTED', riskScore: 85, severity: 'HIGH' },
        'multiple_faces': { label: '👥 MULTIPLE FACES', riskScore: 92, severity: 'HIGH' },
        'talking_detected': { label: '🗣 TALKING DETECTED', riskScore: 78, severity: 'HIGH' },
        'gaze_deviation': { label: '👀 GAZE DEVIATION', riskScore: 68, severity: 'MEDIUM' },
        'tab_switch': { label: '🔀 TAB SWITCH', riskScore: 82, severity: 'HIGH' },
        'copy_paste': { label: '📋 COPY PASTE', riskScore: 70, severity: 'MEDIUM' },
        'fullscreen_exit': { label: '🖥 FULLSCREEN EXIT', riskScore: 65, severity: 'MEDIUM' },

        // Alternate naming aliases
        'MULTIPLE_FACES': { label: '👥 MULTIPLE FACES', riskScore: 92, severity: 'HIGH' },
        'AUDIO_TALKING_DETECTED': { label: '🗣 TALKING DETECTED', riskScore: 78, severity: 'HIGH' },
        'PROLONGED_GAZE_AWAY': { label: '👀 GAZE DEVIATION', riskScore: 68, severity: 'MEDIUM' },
        'BROWSER_TAB_BLUR': { label: '🔀 TAB SWITCH', riskScore: 82, severity: 'HIGH' },
        'CLIPBOARD_COPY': { label: '📋 COPY PASTE', riskScore: 70, severity: 'MEDIUM' },
        'CLIPBOARD_PASTE': { label: '📋 COPY PASTE', riskScore: 70, severity: 'MEDIUM' },
        'FULLSCREEN_EXITED': { label: '🖥 FULLSCREEN EXIT', riskScore: 65, severity: 'MEDIUM' }
    };

    // State
    const lastCaptureTimeMap = new Map(); // Map<string, number> -> eventType: timestampMs
    const failedQueue = [];               // FIFO queue for retry (max 5)
    let isRetrying = false;
    let customVideoElement = null;
    let customStudentId = null;
    let customSessionId = null;

    /**
     * Resolves the student ID from Auth helper or defaults.
     */
    function getStudentId() {
        if (customStudentId) return customStudentId;
        if (typeof DeepExamAuth !== 'undefined') {
            const user = DeepExamAuth.getUser();
            if (user && user.student_id) return user.student_id;
            if (user && user.id) return user.id;
        }
        try {
            const stored = localStorage.getItem('deepexam_user') || localStorage.getItem('deepexam_student');
            if (stored) {
                const parsed = JSON.parse(stored);
                if (parsed.student_id) return parsed.student_id;
            }
        } catch (e) {}
        return CONFIG.defaultStudentId;
    }

    /**
     * Resolves active examination session token.
     */
    function getSessionId() {
        if (customSessionId) return customSessionId;
        const sid = localStorage.getItem('deepexam_session_token') || 
                    localStorage.getItem('deepexam_session_id');
        return sid || `sess_${getStudentId()}_${CONFIG.defaultExamId}`;
    }

    /**
     * Resolves active camera video element.
     */
    function getVideoElement() {
        if (customVideoElement && customVideoElement.readyState >= 2) {
            return customVideoElement;
        }
        const el = document.getElementById('webcam-video') ||
                   document.querySelector('video') ||
                   document.getElementById('proctor-video');
        if (el && el.readyState >= 2) {
            return el;
        }
        return null;
    }

    /**
     * Formats timestamp as "YYYY-MM-DD HH:MM:SS"
     */
    function formatTimestamp(date = new Date()) {
        const pad = (n) => String(n).padStart(2, '0');
        const year = date.getFullYear();
        const month = pad(date.getMonth() + 1);
        const day = pad(date.getDate());
        const hours = pad(date.getHours());
        const mins = pad(date.getMinutes());
        const secs = pad(date.getSeconds());
        return `${year}-${month}-${day} ${hours}:${mins}:${secs}`;
    }

    /**
     * Draws rounded pill badge for watermarks.
     */
    function drawPill(ctx, x, y, width, height, radius, fillStyle, strokeStyle) {
        ctx.save();
        ctx.beginPath();
        ctx.moveTo(x + radius, y);
        ctx.lineTo(x + width - radius, y);
        ctx.quadraticCurveTo(x + width, y, x + width, y + radius);
        ctx.lineTo(x + width, y + height - radius);
        ctx.quadraticCurveTo(x + width, y + height, x + width - radius, y + height);
        ctx.lineTo(x + radius, y + height);
        ctx.quadraticCurveTo(x, y + height, x, y + height - radius);
        ctx.lineTo(x, y + radius);
        ctx.quadraticCurveTo(x, y, x + radius, y);
        ctx.closePath();
        if (fillStyle) {
            ctx.fillStyle = fillStyle;
            ctx.fill();
        }
        if (strokeStyle) {
            ctx.strokeStyle = strokeStyle;
            ctx.lineWidth = 1.5;
            ctx.stroke();
        }
        ctx.restore();
    }

    /**
     * Grabs frame from <video>, draws to offscreen <canvas> at native resolution,
     * overlays the 4 required corner watermarks, and encodes to JPEG base64 (quality 0.75).
     * 
     * @param {string} eventType - Event name (e.g. "phone_detected")
     * @param {number} riskScore - e.g. 91
     * @returns {{ imageBase64: string, timestamp: string, studentId: string, riskScore: number }}
     */
    function captureWatermarkedFrame(eventType, riskScore) {
        const video = getVideoElement();
        const studentId = getStudentId();
        const timestamp = formatTimestamp(new Date());

        let width = 640;
        let height = 480;

        if (video) {
            width = video.videoWidth || 640;
            height = video.videoHeight || 480;
        }

        const canvas = document.createElement('canvas');
        canvas.width = width;
        canvas.height = height;
        const ctx = canvas.getContext('2d');

        if (!ctx) {
            console.error('[EvidenceCapture] Failed to acquire 2D canvas context.');
            return null;
        }

        // 1. Grab current video frame or draw fallback
        if (video) {
            ctx.save();
            // Match webcam mirror display
            ctx.drawImage(video, 0, 0, width, height);
            ctx.restore();
        } else {
            ctx.fillStyle = '#0F172A';
            ctx.fillRect(0, 0, width, height);
            ctx.fillStyle = '#6366F1';
            ctx.font = 'bold 24px sans-serif';
            ctx.fillText('DEEPEXAM PROCTOR EVIDENCE FRAME', 30, 60);
        }

        // Proportional sizing based on frame dimensions
        const scale = Math.max(0.85, width / 640);
        const fontSize = Math.round(13 * scale);
        const padX = Math.round(14 * scale);
        const pillHeight = Math.round(28 * scale);
        const margin = Math.round(14 * scale);

        ctx.font = `700 ${fontSize}px 'Inter', system-ui, -apple-system, sans-serif`;
        ctx.textBaseline = 'middle';

        // -------------------------------------------------------------
        // WATERMARK 1: Top-Left -> Event Type (e.g. "📱 PHONE DETECTED")
        // -------------------------------------------------------------
        const cfg = EVENT_CONFIGS[eventType] || {
            label: `⚠ ${eventType.toUpperCase().replace(/_/g, ' ')}`,
            riskScore: riskScore || 85,
            severity: 'HIGH'
        };
        const eventLabel = cfg.label;
        const eventTextWidth = ctx.measureText(eventLabel).width;
        const eventPillWidth = eventTextWidth + (padX * 2);

        drawPill(ctx, margin, margin, eventPillWidth, pillHeight, 6 * scale, 'rgba(11, 15, 25, 0.92)', 'rgba(239, 68, 68, 0.8)');
        ctx.fillStyle = '#EF4444';
        ctx.fillText(eventLabel, margin + padX, margin + (pillHeight / 2));

        // -------------------------------------------------------------
        // WATERMARK 2: Top-Right -> Risk score (e.g. "Risk: 91%")
        // -------------------------------------------------------------
        const effectiveScore = Math.round(riskScore !== undefined ? riskScore : cfg.riskScore);
        const riskText = `Risk: ${effectiveScore}%`;
        const riskTextWidth = ctx.measureText(riskText).width;
        const riskPillWidth = riskTextWidth + (padX * 2);
        const riskX = width - margin - riskPillWidth;
        const riskColor = effectiveScore >= 75 ? '#EF4444' : (effectiveScore >= 40 ? '#F59E0B' : '#10B981');

        drawPill(ctx, riskX, margin, riskPillWidth, pillHeight, 6 * scale, 'rgba(11, 15, 25, 0.92)', riskColor);
        ctx.fillStyle = riskColor;
        ctx.fillText(riskText, riskX + padX, margin + (pillHeight / 2));

        // -------------------------------------------------------------
        // WATERMARK 3: Bottom-Right -> Timestamp (e.g. "2026-10-04 20:38:05")
        // -------------------------------------------------------------
        const timeText = `⏱ ${timestamp}`;
        const timeTextWidth = ctx.measureText(timeText).width;
        const timePillWidth = timeTextWidth + (padX * 2);
        const timeX = width - margin - timePillWidth;
        const timeY = height - margin - pillHeight;

        drawPill(ctx, timeX, timeY, timePillWidth, pillHeight, 6 * scale, 'rgba(11, 15, 25, 0.92)', 'rgba(255, 255, 255, 0.2)');
        ctx.fillStyle = '#F9FAFB';
        ctx.fillText(timeText, timeX + padX, timeY + (pillHeight / 2));

        // -------------------------------------------------------------
        // WATERMARK 4: Bottom-Left -> Student ID (e.g. "ST-1084")
        // -------------------------------------------------------------
        const studentText = `👤 Student ID: ${studentId}`;
        const studentTextWidth = ctx.measureText(studentText).width;
        const studentPillWidth = studentTextWidth + (padX * 2);
        const studentY = height - margin - pillHeight;

        drawPill(ctx, margin, studentY, studentPillWidth, pillHeight, 6 * scale, 'rgba(11, 15, 25, 0.92)', 'rgba(99, 102, 241, 0.6)');
        ctx.fillStyle = '#A5B4FC';
        ctx.fillText(studentText, margin + padX, studentY + (pillHeight / 2));

        // Convert to JPEG base64 (quality 0.75)
        const imageBase64 = canvas.toDataURL('image/jpeg', CONFIG.jpegQuality);

        return {
            imageBase64,
            timestamp,
            studentId,
            riskScore: effectiveScore
        };
    }

    /**
     * Sends the captured payload to POST /api/evidence/upload
     */
    async function sendUploadRequest(payload) {
        const token = (typeof DeepExamAuth !== 'undefined' ? DeepExamAuth.getToken() : null) || 
                      localStorage.getItem('deepexam_token');

        const headers = {
            'Content-Type': 'application/json',
            'Accept': 'application/json'
        };
        if (token) headers['Authorization'] = `Bearer ${token}`;

        const response = await fetch(CONFIG.uploadEndpoint, {
            method: 'POST',
            headers: headers,
            body: JSON.stringify(payload)
        });

        if (!response.ok) {
            const errText = await response.text();
            throw new Error(`Upload returned status ${response.status}: ${errText}`);
        }

        return await response.json();
    }

    /**
     * Background retry worker for queued evidence payloads.
     */
    async function startRetryLoop() {
        if (isRetrying || failedQueue.length === 0) return;
        isRetrying = true;

        while (failedQueue.length > 0) {
            await new Promise(r => setTimeout(r, CONFIG.retryIntervalMs));
            if (failedQueue.length === 0) break;

            const item = failedQueue[0];
            try {
                console.log(`[EvidenceCapture] Retrying upload for '${item.payload.event_type}'...`);
                const res = await sendUploadRequest(item.payload);
                console.log(`[EvidenceCapture] Queued upload succeeded:`, res);
                failedQueue.shift();
                if (item.resolve) item.resolve(res);
            } catch (err) {
                console.warn(`[EvidenceCapture] Retry attempt failed: ${err.message}. Will retry in 5s...`);
                item.retries = (item.retries || 0) + 1;
                // If failed more than 10 times, drop item
                if (item.retries >= 10) {
                    failedQueue.shift();
                    if (item.reject) item.reject(err);
                }
            }
        }

        isRetrying = false;
    }

    /**
     * Enqueues a failed payload into the FIFO queue (max 5).
     */
    function queueForRetry(payload, resolve, reject) {
        if (failedQueue.length >= CONFIG.maxQueueSize) {
            const dropped = failedQueue.shift();
            console.warn(`[EvidenceCapture] Queue full (max ${CONFIG.maxQueueSize}). Dropped oldest capture:`, dropped.payload.event_type);
            if (dropped.reject) dropped.reject(new Error('Dropped from queue due to overflow.'));
        }

        failedQueue.push({
            payload,
            resolve,
            reject,
            retries: 0,
            queuedAt: Date.now()
        });

        startRetryLoop();
    }

    /**
     * Displays a brief student toast notification on capture.
     */
    function notifyStudent(eventType, riskScore) {
        try {
            const toast = document.getElementById('nudge-toast');
            const toastText = document.getElementById('nudge-text');
            const cfg = EVENT_CONFIGS[eventType];
            const eventName = cfg ? cfg.label : eventType.replace(/_/g, ' ').toUpperCase();
            const message = `📸 Evidence Snapshot Logged: ${eventName} (${riskScore}% Risk)`;

            if (toast && toastText) {
                toastText.textContent = message;
                toast.classList.add('show');
                setTimeout(() => toast.classList.remove('show'), 3500);
            } else {
                console.log(`[EvidenceCapture Notification] ${message}`);
            }
        } catch (e) {}
    }

    /**
     * Core Automatic Capture & Upload Dispatcher
     * 
     * @param {string} eventType - e.g. "phone_detected", "book_detected", "multiple_faces", etc.
     * @param {Object} [options] - { riskScore, metadata, skipThrottle }
     * @returns {Promise<Object>}
     */
    async function triggerCapture(eventType, options = {}) {
        const normType = String(eventType || 'phone_detected').trim();
        const now = Date.now();

        // -------------------------------------------------------------
        // Throttling: Max 1 capture per 3 seconds per event type
        // -------------------------------------------------------------
        const lastTime = lastCaptureTimeMap.get(normType) || 0;
        if (!options.skipThrottle && (now - lastTime < CONFIG.cooldownMs)) {
            const remaining = ((CONFIG.cooldownMs - (now - lastTime)) / 1000).toFixed(1);
            console.log(`[EvidenceCapture] Throttled '${normType}' (${remaining}s remaining on cooldown).`);
            return { status: 'THROTTLED', skipped: true, eventType: normType };
        }

        lastCaptureTimeMap.set(normType, now);

        // Resolve risk score
        const defaultCfg = EVENT_CONFIGS[normType] || { riskScore: 85 };
        const riskScore = options.riskScore !== undefined ? options.riskScore : (options.risk || defaultCfg.riskScore);

        // Notify student UI
        notifyStudent(normType, riskScore);

        // Capture watermarked frame
        const frameData = captureWatermarkedFrame(normType, riskScore);
        if (!frameData) {
            console.error('[EvidenceCapture] Failed to grab frame from video element.');
            return null;
        }

        const payload = {
            session_id: getSessionId(),
            student_id: frameData.studentId,
            event_type: normType,
            timestamp: frameData.timestamp,
            image_base64: frameData.imageBase64,
            risk_score: frameData.riskScore,
            metadata: options.metadata || { source: 'automated_proctor_trigger' }
        };

        return new Promise((resolve, reject) => {
            sendUploadRequest(payload)
                .then(res => {
                    console.log(`[EvidenceCapture] Successfully uploaded evidence for '${normType}':`, res);
                    resolve(res);
                })
                .catch(err => {
                    console.warn(`[EvidenceCapture] Initial upload failed for '${normType}': ${err.message}. Queuing for retry...`);
                    queueForRetry(payload, resolve, reject);
                });
        });
    }

    /**
     * Hooks into the ProctoringEngine event stream to automatically capture screenshots.
     * @param {Object} engineInstance - ProctoringEngine instance
     */
    function attachProctorEngineListeners(engineInstance) {
        if (!engineInstance) return;

        const originalOnEvent = engineInstance.config.onEvent;
        const originalOnPattern = engineInstance.config.onPattern;

        engineInstance.config.onEvent = function (event) {
            if (originalOnEvent) originalOnEvent(event);

            const type = event.type || event.eventType;
            if (!type) return;

            if (type === 'MULTIPLE_FACES') {
                triggerCapture('multiple_faces', { riskScore: 92, metadata: event });
            } else if (type === 'AUDIO_TALKING_DETECTED' || type === 'MOUTH_MOVEMENT_DETECTED') {
                triggerCapture('talking_detected', { riskScore: 78, metadata: event });
            } else if (type === 'PROLONGED_GAZE_AWAY' || type === 'HEAD_TURNED') {
                triggerCapture('gaze_deviation', { riskScore: 68, metadata: event });
            } else if (type === 'BROWSER_TAB_BLUR' || type === 'WINDOW_FOCUS_LOST') {
                triggerCapture('tab_switch', { riskScore: 82, metadata: event });
            } else if (type.startsWith('CLIPBOARD_')) {
                triggerCapture('copy_paste', { riskScore: 70, metadata: event });
            } else if (type === 'FULLSCREEN_EXITED') {
                triggerCapture('fullscreen_exit', { riskScore: 65, metadata: event });
            } else if (type.toLowerCase().includes('phone')) {
                triggerCapture('phone_detected', { riskScore: 91, metadata: event });
            } else if (type.toLowerCase().includes('book')) {
                triggerCapture('book_detected', { riskScore: 85, metadata: event });
            }
        };

        engineInstance.config.onPattern = function (pattern) {
            if (originalOnPattern) originalOnPattern(pattern);

            if (pattern.pattern === 'objectAndLookingAway') {
                triggerCapture('phone_detected', { riskScore: 91, metadata: pattern });
            } else if (pattern.pattern === 'multipleFacesWithAudio') {
                triggerCapture('multiple_faces', { riskScore: 96, metadata: pattern });
            } else if (pattern.pattern === 'lookingAwayAndTalking' || pattern.pattern === 'headTurnedTalking') {
                triggerCapture('talking_detected', { riskScore: 88, metadata: pattern });
            }
        };

        console.log('[EvidenceCapture] Proctoring engine triggers attached successfully.');
    }

    // Public Module API
    const DeepExamEvidence = {
        triggerCapture,
        captureWatermarkedFrame,
        attachProctorEngineListeners,
        setVideoElement: (el) => { customVideoElement = el; },
        setStudentId: (id) => { customStudentId = id; },
        setSessionId: (sid) => { customSessionId = sid; },
        getQueueStatus: () => ({
            queueLength: failedQueue.length,
            isRetrying,
            activeCooldowns: Array.from(lastCaptureTimeMap.entries()).map(([k, v]) => ({
                eventType: k,
                cooldownRemainingSec: Math.max(0, ((CONFIG.cooldownMs - (Date.now() - v)) / 1000)).toFixed(1)
            }))
        })
    };

    global.DeepExamEvidence = DeepExamEvidence;
    global.triggerEvidenceCapture = triggerCapture;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = DeepExamEvidence;
    }

})(typeof window !== 'undefined' ? window : this);
