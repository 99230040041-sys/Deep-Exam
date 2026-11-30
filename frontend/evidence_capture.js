/**
 * DeepExam Automated Evidence Capture Engine (evidence_capture.js)
 * 
 * Automatically captures high-resolution watermarked snapshots and thumbnails from the webcam & consensual
 * browser display feed when suspicious proctoring events or pattern anomalies are triggered.
 * 
 * Features:
 * 1. captureScreenshot(eventType, metadata): Full-res JPEG (0.7 quality) with event, risk, and timestamp watermarks.
 * 2. captureScreenshotWithThumbnail(eventType, metadata): Generates full image + 200x150 thumbnail.
 * 3. Consensual Screen Capture: Supports browser getDisplayMedia with fallback to webcam.
 * 4. uploadEvidence(evidenceData, sessionId): Uploads evidence payload to /api/evidence/record.
 * 5. captureAndUpload(eventType, metadata): Combined workflow with rate limiting, queue management, and student toast notification.
 * 6. Rate Limiting: Max 1 screenshot per event type per 3 seconds; max 5-item FIFO upload queue.
 * 
 * Global Export: window.DeepExamEvidence
 * Zero external library dependencies.
 */

(function (global) {
    'use strict';

    // -------------------------------------------------------------
    // Configuration & State
    // -------------------------------------------------------------
    const CONFIG = {
        jpegQuality: 0.7,
        thumbnailWidth: 200,
        thumbnailHeight: 150,
        rateLimitCooldownMs: 3000, // 3 seconds per event type
        maxQueueSize: 5,           // Drop oldest if upload is slow
        uploadEndpoint: '/api/evidence/record',
        legacyUploadEndpoint: '/api/evidence/upload',
        defaultSessionId: 'sess_default',
        defaultStudentId: 'ST-1084',
        defaultExamId: 'CS401'
    };

    // Rate Limiting & Queue State
    const lastCaptureTimes = new Map(); // Map<string, number> -> eventType: timestampMs
    const uploadQueue = [];             // Array<{ evidenceData, sessionId, studentId, examId, resolve, reject, retries }>
    let isProcessingQueue = false;
    let customVideoElement = null;
    let screenStream = null;
    let screenVideoElement = null;
    let currentSessionId = CONFIG.defaultSessionId;
    let currentStudentId = CONFIG.defaultStudentId;
    let currentExamId = CONFIG.defaultExamId;

    // -------------------------------------------------------------
    // Helper Utilities
    // -------------------------------------------------------------

    /**
     * Resolves the active camera video element
     * @returns {HTMLVideoElement|null}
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
     * Formats current timestamp as "YYYY-MM-DD HH:MM:SS"
     * @param {Date} [date]
     * @returns {string}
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
     * Displays a student-facing toast notification when evidence is captured
     */
    function notifyStudentEvidenceLogged(eventType, severity) {
        try {
            const toast = document.getElementById('nudge-toast');
            const toastText = document.getElementById('nudge-text');
            const cleanName = String(eventType || 'Activity').replace(/_/g, ' ');
            const message = `📸 Integrity Evidence Logged: ${cleanName}`;

            if (toast && toastText) {
                toastText.textContent = message;
                toast.classList.add('show');
                setTimeout(() => {
                    toast.classList.remove('show');
                }, 4000);
            } else {
                console.log(`[EvidenceCapture Notification] ${message} [Severity: ${severity || 'MEDIUM'}]`);
            }
        } catch (e) {
            console.warn('[EvidenceCapture] Toast display error:', e);
        }
    }

    /**
     * Draws rounded rectangle for watermark pills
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
            ctx.lineWidth = 1;
            ctx.stroke();
        }
        ctx.restore();
    }

    // -------------------------------------------------------------
    // Screen Capture API (Consensual)
    // -------------------------------------------------------------

    /**
     * Requests explicit browser screen-capture permission with user consent
     * @returns {Promise<boolean>}
     */
    async function requestScreenCapturePermission() {
        if (!navigator.mediaDevices || !navigator.mediaDevices.getDisplayMedia) {
            console.warn('[EvidenceCapture] getDisplayMedia API is not supported in this browser.');
            return false;
        }

        try {
            screenStream = await navigator.mediaDevices.getDisplayMedia({
                video: { cursor: 'always' },
                audio: false
            });

            screenVideoElement = document.createElement('video');
            screenVideoElement.srcObject = screenStream;
            screenVideoElement.autoplay = true;
            screenVideoElement.playsInline = true;
            screenVideoElement.muted = true;
            await screenVideoElement.play();

            // Handle user stopping screen share via browser bar
            screenStream.getVideoTracks()[0].onended = () => {
                console.info('[EvidenceCapture] User stopped screen sharing stream.');
                screenStream = null;
                screenVideoElement = null;
            };

            console.info('[EvidenceCapture] Screen sharing permission granted by candidate.');
            return true;
        } catch (err) {
            console.info('[EvidenceCapture] Screen capture permission was declined or cancelled. Gracefully falling back to webcam/canvas evidence.');
            screenStream = null;
            screenVideoElement = null;
            return false;
        }
    }

    // -------------------------------------------------------------
    // Core Screenshot Functions
    // -------------------------------------------------------------

    /**
     * 1. captureScreenshot(eventType, metadata)
     * Grabs the current frame from webcam or screen, applies watermarks, and returns a base64 JPEG data URL.
     * 
     * @param {string} eventType - Name of suspicious event (e.g. "BROWSER_TAB_BLUR", "MULTIPLE_FACES_DETECTED")
     * @param {Object} [metadata] - Optional metadata { severity, riskScore, confidence, ... }
     * @returns {string|null} - Base64 JPEG data URL (quality 0.7)
     */
    function captureScreenshot(eventType = 'ANOMALY_DETECTED', metadata = {}) {
        let sourceVideo = (screenVideoElement && screenVideoElement.readyState >= 2) ? screenVideoElement : getVideoElement();

        let width = 640;
        let height = 480;

        if (sourceVideo) {
            width = sourceVideo.videoWidth || 640;
            height = sourceVideo.videoHeight || 480;
        }

        const canvas = document.createElement('canvas');
        canvas.width = width;
        canvas.height = height;
        const ctx = canvas.getContext('2d');

        if (!ctx) {
            console.error('[EvidenceCapture] Failed to acquire 2D canvas context.');
            return null;
        }

        if (sourceVideo) {
            ctx.drawImage(sourceVideo, 0, 0, width, height);
        } else {
            ctx.fillStyle = '#0F172A';
            ctx.fillRect(0, 0, width, height);
            ctx.fillStyle = '#6366F1';
            ctx.font = 'bold 20px Inter, sans-serif';
            ctx.fillText('DEEPEXAM EVIDENCE SNAPSHOT', 30, 60);
        }

        const scale = Math.max(0.75, width / 640);
        const fontSize = Math.round(13 * scale);
        const padX = Math.round(12 * scale);
        const pillHeight = Math.round(26 * scale);
        const margin = Math.round(12 * scale);

        ctx.font = `600 ${fontSize}px 'Inter', system-ui, -apple-system, sans-serif`;

        // 1. Top-Left Watermark: Event Label
        const eventLabel = (eventType || 'ANOMALY DETECTED').toUpperCase().replace(/_/g, ' ');
        const eventText = `⚠ ${eventLabel}`;
        const eventTextWidth = ctx.measureText(eventText).width;
        const eventPillWidth = eventTextWidth + (padX * 2);

        drawPill(ctx, margin, margin, eventPillWidth, pillHeight, 6 * scale, 'rgba(15, 23, 42, 0.90)', 'rgba(239, 68, 68, 0.6)');
        ctx.fillStyle = '#EF4444';
        ctx.textBaseline = 'middle';
        ctx.fillText(eventText, margin + padX, margin + (pillHeight / 2));

        // 2. Top-Right Watermark: Risk Level & Candidate
        const severity = (metadata && metadata.severity) ? String(metadata.severity).toUpperCase() : 'MEDIUM';
        const riskColor = severity === 'HIGH' ? '#EF4444' : (severity === 'LOW' ? '#10B981' : '#F59E0B');
        const riskText = `Risk: ${severity} | ${currentStudentId}`;
        const riskTextWidth = ctx.measureText(riskText).width;
        const riskPillWidth = riskTextWidth + (padX * 2);
        const riskX = width - margin - riskPillWidth;

        drawPill(ctx, riskX, margin, riskPillWidth, pillHeight, 6 * scale, 'rgba(15, 23, 42, 0.90)', 'rgba(255, 255, 255, 0.15)');
        ctx.fillStyle = riskColor;
        ctx.fillText(riskText, riskX + padX, margin + (pillHeight / 2));

        // 3. Bottom-Right Watermark: Timestamp
        const timeString = formatTimestamp(new Date());
        const timeText = `⏱ ${timeString}`;
        const timeTextWidth = ctx.measureText(timeText).width;
        const timePillWidth = timeTextWidth + (padX * 2);
        const timeX = width - margin - timePillWidth;
        const timeY = height - margin - pillHeight;

        drawPill(ctx, timeX, timeY, timePillWidth, pillHeight, 6 * scale, 'rgba(15, 23, 42, 0.90)', 'rgba(255, 255, 255, 0.15)');
        ctx.fillStyle = '#F8FAFC';
        ctx.fillText(timeText, timeX + padX, timeY + (pillHeight / 2));

        // 4. Bottom-Left Watermark: DeepExam Proctor Watermark
        const brandText = `DeepExam • Exam: ${currentExamId}`;
        const brandTextWidth = ctx.measureText(brandText).width;
        const brandPillWidth = brandTextWidth + (padX * 2);
        const brandY = height - margin - pillHeight;

        drawPill(ctx, margin, brandY, brandPillWidth, pillHeight, 6 * scale, 'rgba(15, 23, 42, 0.90)', 'rgba(99, 102, 241, 0.4)');
        ctx.fillStyle = '#A5B4FC';
        ctx.fillText(brandText, margin + padX, brandY + (pillHeight / 2));

        try {
            return canvas.toDataURL('image/jpeg', CONFIG.jpegQuality);
        } catch (err) {
            console.error('[EvidenceCapture] Error exporting canvas image:', err);
            return null;
        }
    }

    /**
     * 2. captureScreenshotWithThumbnail(eventType, metadata)
     */
    function captureScreenshotWithThumbnail(eventType = 'ANOMALY_DETECTED', metadata = {}) {
        const fullImage = captureScreenshot(eventType, metadata);
        if (!fullImage) return null;

        const timestamp = formatTimestamp(new Date());

        const thumbCanvas = document.createElement('canvas');
        thumbCanvas.width = CONFIG.thumbnailWidth;
        thumbCanvas.height = CONFIG.thumbnailHeight;
        const thumbCtx = thumbCanvas.getContext('2d');

        let thumbnail = fullImage;

        if (thumbCtx) {
            const tempImg = new Image();
            tempImg.src = fullImage;
            thumbCtx.drawImage(tempImg, 0, 0, CONFIG.thumbnailWidth, CONFIG.thumbnailHeight);
            thumbnail = thumbCanvas.toDataURL('image/jpeg', 0.65);
        }

        return {
            fullImage,
            thumbnail,
            timestamp,
            eventType,
            metadata: metadata || {}
        };
    }

    /**
     * 3. uploadEvidence(evidenceData, sessionId)
     */
    async function uploadEvidence(evidenceData, sessionId = currentSessionId, studentId = currentStudentId, examId = currentExamId) {
        if (!evidenceData || !evidenceData.fullImage) {
            throw new Error('Invalid evidenceData: fullImage payload is required.');
        }

        const severity = (evidenceData.metadata && evidenceData.metadata.severity) ? 
                         String(evidenceData.metadata.severity).toUpperCase() : 'MEDIUM';

        const payload = {
            student_id: studentId || currentStudentId || CONFIG.defaultStudentId,
            exam_id: examId || currentExamId || CONFIG.defaultExamId,
            session_id: sessionId || currentSessionId || CONFIG.defaultSessionId,
            activity_type: evidenceData.eventType || 'ANOMALY_DETECTED',
            event_type: evidenceData.eventType || 'ANOMALY_DETECTED',
            timestamp: evidenceData.timestamp || formatTimestamp(new Date()),
            full_image: evidenceData.fullImage,
            thumbnail: evidenceData.thumbnail || null,
            severity: severity,
            metadata: evidenceData.metadata || {}
        };

        const targetEndpoint = CONFIG.uploadEndpoint;

        try {
            const response = await fetch(targetEndpoint, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Accept': 'application/json'
                },
                body: JSON.stringify(payload)
            });

            if (!response.ok) {
                const errText = await response.text();
                throw new Error(`Upload failed with HTTP ${response.status}: ${errText}`);
            }

            const data = await response.json();
            return data;
        } catch (error) {
            console.error('[EvidenceCapture] uploadEvidence error:', error);
            throw error;
        }
    }

    async function processUploadQueue() {
        if (isProcessingQueue || uploadQueue.length === 0) return;
        isProcessingQueue = true;

        while (uploadQueue.length > 0) {
            const item = uploadQueue[0];
            try {
                const result = await uploadEvidence(item.evidenceData, item.sessionId, item.studentId, item.examId);
                uploadQueue.shift();
                if (item.resolve) item.resolve(result);
            } catch (err) {
                console.warn('[EvidenceCapture] Queue upload failed:', err.message);
                item.retries = (item.retries || 0) + 1;
                if (item.retries >= 2) {
                    uploadQueue.shift();
                    if (item.reject) item.reject(err);
                } else {
                    await new Promise(r => setTimeout(r, 1000));
                }
            }
        }

        isProcessingQueue = false;
    }

    /**
     * 4. captureAndUpload(eventType, metadata)
     */
    function captureAndUpload(eventType = 'ANOMALY_DETECTED', metadata = {}) {
        const now = Date.now();
        const cleanType = String(eventType || 'ANOMALY_DETECTED').trim();

        let severity = 'MEDIUM';
        if (metadata && metadata.severity) {
            severity = String(metadata.severity).toUpperCase();
        } else if (cleanType.includes('MULTIPLE') || cleanType.includes('PHONE') || cleanType.includes('REPEATED')) {
            severity = 'HIGH';
        } else if (cleanType.includes('FULLSCREEN')) {
            severity = 'LOW';
        }
        metadata.severity = severity;

        const lastCapture = lastCaptureTimes.get(cleanType) || 0;
        if (now - lastCapture < CONFIG.rateLimitCooldownMs) {
            const remaining = Math.round((CONFIG.rateLimitCooldownMs - (now - lastCapture)) / 100) / 10;
            return Promise.resolve({
                status: 'RATE_LIMITED',
                skipped: true,
                message: `Capture for '${cleanType}' rate-limited (${remaining}s cooldown remaining).`
            });
        }

        lastCaptureTimes.set(cleanType, now);

        notifyStudentEvidenceLogged(cleanType, severity);

        const evidenceData = captureScreenshotWithThumbnail(cleanType, metadata);
        if (!evidenceData) {
            return Promise.resolve(null);
        }

        if (uploadQueue.length >= CONFIG.maxQueueSize) {
            const dropped = uploadQueue.shift();
            console.warn('[EvidenceCapture] Upload queue overflow. Dropped oldest capture:', dropped.evidenceData.eventType);
            if (dropped.reject) {
                dropped.reject(new Error('Dropped from queue due to overflow.'));
            }
        }

        return new Promise((resolve, reject) => {
            uploadQueue.push({
                evidenceData,
                sessionId: currentSessionId,
                studentId: currentStudentId,
                examId: currentExamId,
                resolve,
                reject,
                retries: 0
            });

            processUploadQueue();
        });
    }

    // -------------------------------------------------------------
    // Global API Export
    // -------------------------------------------------------------
    const DeepExamEvidence = {
        captureScreenshot,
        captureScreenshotWithThumbnail,
        uploadEvidence,
        captureAndUpload,
        requestScreenCapturePermission,

        setVideoElement: function (videoElement) {
            customVideoElement = videoElement;
        },

        setSessionId: function (sessionId) {
            if (sessionId) currentSessionId = sessionId;
        },

        setStudentId: function (studentId) {
            if (studentId) currentStudentId = studentId;
        },

        setExamId: function (examId) {
            if (examId) currentExamId = examId;
        },

        showNotification: notifyStudentEvidenceLogged,

        getQueueStatus: function () {
            return {
                queueLength: uploadQueue.length,
                isProcessing: isProcessingQueue,
                screenSharingActive: !!screenStream,
                activeCooldowns: Array.from(lastCaptureTimes.entries()).map(([k, v]) => ({
                    eventType: k,
                    secondsSince: Math.round((Date.now() - v) / 1000)
                }))
            };
        },

        clearQueue: function () {
            uploadQueue.length = 0;
            lastCaptureTimes.clear();
        }
    };

    global.DeepExamEvidence = DeepExamEvidence;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = DeepExamEvidence;
    }

})(typeof window !== 'undefined' ? window : this);
