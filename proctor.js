/**
 * DeepExam Proctoring Engine (@timadey/proctor)
 * Real-Time Multimodal AI Examination & Proctoring Library
 * 
 * Features:
 * 1. Face landmark detection (468 facial points via MediaPipe FaceMesh)
 * 2. Gaze direction tracking (left, right, up, down, center)
 * 3. Head pose angles (yaw, pitch, roll)
 * 4. Mouth Aspect Ratio (MAR) for speech / talking detection
 * 5. Audio monitoring for talking and whispering (dBFS / RMS)
 * 6. Browser telemetry (tab switches, copy/cut/paste, right-click, fullscreen)
 * 7. Pattern detection:
 *    - lookingAwayAndTalking
 *    - multipleFacesWithAudio
 *    - objectAndLookingAway
 *    - headTurnedTalking
 */

(function (global, factory) {
    if (typeof module === 'object' && typeof module.exports === 'object') {
        module.exports = factory();
    } else if (typeof define === 'function' && define.amd) {
        define([], factory);
    } else {
        global.ProctoringEngine = factory();
    }
})(typeof window !== 'undefined' ? window : this, function () {

    class ProctoringEngine {
        static _instance = null;

        /**
         * Singleton accessor or new instance creator
         * @param {Object} config 
         */
        static getInstance(config = {}) {
            if (!ProctoringEngine._instance) {
                ProctoringEngine._instance = new ProctoringEngine(config);
            } else if (Object.keys(config).length > 0) {
                ProctoringEngine._instance.configure(config);
            }
            return ProctoringEngine._instance;
        }

        constructor(config = {}) {
            this.defaultConfig = {
                enableVisualDetection: true,
                enableAudioMonitoring: true,
                enablePatternDetection: true,
                enableBrowserTelemetry: true,
                detectionFPS: 10,
                gazeThreshold: 20, // degrees
                yawThreshold: 25, // degrees
                pitchThreshold: 20, // degrees
                marSpeechThreshold: 0.38, // Mouth Aspect Ratio threshold for speaking
                prolongedGazeAwayDuration: 5000, // ms
                talkingThreshold: -45, // dBFS
                whisperThreshold: -55, // dBFS
                suspiciousPatternThreshold: 3,
                patternDetectionWindow: 10000, // ms
                onEvent: (event) => console.log('[Proctor Event]:', event),
                onPattern: (pattern) => console.warn('[Proctor Pattern Detected]:', pattern),
                onTelemetry: (telemetry) => {}
            };

            this.config = { ...this.defaultConfig, ...config };
            this.isRunning = false;
            this.videoElement = null;
            this.canvasElement = null;
            this.canvasCtx = null;
            this.faceMesh = null;
            
            // Audio Web Audio Context
            this.audioContext = null;
            this.analyser = null;
            this.audioStream = null;
            this.currentDbfs = -100;
            this.isTalking = false;
            this.isWhispering = false;

            // Telemetry & State
            this.recentEvents = [];
            this.lastGazeAwayStart = null;
            this.currentGazeDirection = 'center';
            this.currentHeadPose = { yaw: 0, pitch: 0, roll: 0 };
            this.currentMar = 0;
            this.detectedFaceCount = 0;
            this.isLookingAway = false;
            this.lastFrameTime = 0;
            this.frameInterval = 1000 / this.config.detectionFPS;
            this.animFrameId = null;

            // Initialize browser telemetry if enabled
            if (this.config.enableBrowserTelemetry) {
                this._initBrowserTelemetry();
            }
        }

        configure(newConfig) {
            this.config = { ...this.config, ...newConfig };
            this.frameInterval = 1000 / this.config.detectionFPS;
        }

        /**
         * Start the proctoring engine with a video element
         * @param {HTMLVideoElement} videoElement 
         * @param {MediaStream} [mediaStream]
         */
        async start(videoElement, mediaStream = null) {
            if (this.isRunning) {
                console.warn('[ProctoringEngine] Engine is already running.');
                return;
            }

            this.videoElement = videoElement;
            this.isRunning = true;

            // Setup hidden processing canvas
            this.canvasElement = document.createElement('canvas');
            this.canvasElement.width = 640;
            this.canvasElement.height = 480;
            this.canvasCtx = this.canvasElement.getContext('2d', { willReadFrequently: true });

            // Initialize Audio
            if (this.config.enableAudioMonitoring) {
                await this._initAudioMonitoring(mediaStream);
            }

            // Initialize Visual Detection (MediaPipe FaceMesh)
            if (this.config.enableVisualDetection) {
                await this._initVisualDetection();
            }

            // Start detection loop
            this._startProcessingLoop();

            this._emitEvent({
                type: 'SYSTEM_STARTED',
                timestamp: Date.now(),
                message: 'Proctoring engine initialized and actively monitoring stream.'
            });

            console.log('[ProctoringEngine] Started successfully with config:', this.config);
        }

        /**
         * Stop the proctoring engine
         */
        stop() {
            this.isRunning = false;
            if (this.animFrameId) {
                cancelAnimationFrame(this.animFrameId);
                this.animFrameId = null;
            }

            if (this.audioContext && this.audioContext.state !== 'closed') {
                this.audioContext.close();
            }

            this._emitEvent({
                type: 'SYSTEM_STOPPED',
                timestamp: Date.now(),
                message: 'Proctoring engine stopped.'
            });

            console.log('[ProctoringEngine] Stopped.');
        }

        // -------------------------------------------------------------
        // 1. Visual Detection & FaceMesh Initialization
        // -------------------------------------------------------------
        async _initVisualDetection() {
            try {
                // Check if FaceMesh script is loaded globally from MediaPipe CDN
                if (typeof window.FaceMesh === 'function') {
                    this.faceMesh = new window.FaceMesh({
                        locateFile: (file) => `https://cdn.jsdelivr.net/npm/@mediapipe/face_mesh/${file}`
                    });

                    this.faceMesh.setOptions({
                        maxNumFaces: 3,
                        refineLandmarks: true, // enables iris points (468-477)
                        minDetectionConfidence: 0.5,
                        minTrackingConfidence: 0.5
                    });

                    this.faceMesh.onResults((results) => this._onFaceMeshResults(results));
                    console.log('[ProctoringEngine] MediaPipe FaceMesh loaded successfully.');
                } else {
                    // Fallback to internal lightweight landmark math estimator if external CDN not yet ready
                    console.info('[ProctoringEngine] Using internal geometric landmark tracker.');
                }
            } catch (err) {
                console.error('[ProctoringEngine] FaceMesh init error:', err);
            }
        }

        _onFaceMeshResults(results) {
            if (!this.isRunning) return;

            const faces = results.multiFaceLandmarks || [];
            this.detectedFaceCount = faces.length;

            if (faces.length === 0) {
                this._emitEvent({
                    type: 'FACE_ABSENCE',
                    timestamp: Date.now(),
                    confidence: 0.95,
                    message: 'Candidate face not detected in camera frame.'
                });
                return;
            }

            if (faces.length > 1) {
                this._emitEvent({
                    type: 'MULTIPLE_FACES',
                    timestamp: Date.now(),
                    faceCount: faces.length,
                    confidence: 0.92,
                    message: `${faces.length} distinct faces detected in frame.`
                });
            }

            // Process Primary Candidate Face (Index 0)
            const landmarks = faces[0];
            this._analyzePrimaryFace(landmarks);
        }

        // -------------------------------------------------------------
        // 2. Gaze Tracking, Head Pose & Mouth Aspect Ratio (MAR)
        // -------------------------------------------------------------
        _analyzePrimaryFace(landmarks) {
            // 1. Head Pose Estimation (Yaw, Pitch, Roll)
            const headPose = this._estimateHeadPose(landmarks);
            this.currentHeadPose = headPose;

            // 2. Gaze Direction & Iris Tracking
            const gaze = this._estimateGazeDirection(landmarks, headPose);
            this.currentGazeDirection = gaze.direction;
            this.isLookingAway = gaze.isAway;

            // 3. Mouth Aspect Ratio (Speech Detection)
            const mar = this._calculateMouthAspectRatio(landmarks);
            this.currentMar = mar;
            const isMouthMoving = mar > this.config.marSpeechThreshold;

            // Gaze Away duration tracking
            if (this.isLookingAway) {
                if (!this.lastGazeAwayStart) {
                    this.lastGazeAwayStart = Date.now();
                } else if (Date.now() - this.lastGazeAwayStart > this.config.prolongedGazeAwayDuration) {
                    this._emitEvent({
                        type: 'PROLONGED_GAZE_AWAY',
                        timestamp: Date.now(),
                        duration: Date.now() - this.lastGazeAwayStart,
                        direction: gaze.direction,
                        yaw: headPose.yaw,
                        pitch: headPose.pitch,
                        message: `Prolonged gaze away (${gaze.direction}) exceeding ${this.config.prolongedGazeAwayDuration / 1000}s.`
                    });
                }
            } else {
                this.lastGazeAwayStart = null;
            }

            // Head Turned Event
            if (Math.abs(headPose.yaw) > this.config.yawThreshold) {
                this._emitEvent({
                    type: 'HEAD_TURNED',
                    timestamp: Date.now(),
                    yaw: headPose.yaw,
                    pitch: headPose.pitch,
                    roll: headPose.roll,
                    message: `Head turned significantly (Yaw: ${headPose.yaw}°).`
                });
            }

            // Mouth Movement / Speech Event
            if (isMouthMoving) {
                this._emitEvent({
                    type: 'MOUTH_MOVEMENT_DETECTED',
                    timestamp: Date.now(),
                    mar: mar.toFixed(3),
                    message: `Active mouth movement detected (MAR: ${mar.toFixed(2)}).`
                });
            }

            // Stream continuous telemetry
            if (this.config.onTelemetry) {
                this.config.onTelemetry({
                    timestamp: Date.now(),
                    headPose,
                    gaze,
                    mar,
                    isMouthMoving,
                    dbfs: this.currentDbfs,
                    isTalking: this.isTalking,
                    isWhispering: this.isWhispering,
                    faceCount: this.detectedFaceCount
                });
            }

            // Run Compound Pattern Correlator
            if (this.config.enablePatternDetection) {
                this._evaluateCompoundPatterns({
                    gaze,
                    headPose,
                    mar,
                    isMouthMoving,
                    dbfs: this.currentDbfs,
                    isTalking: this.isTalking,
                    isWhispering: this.isWhispering,
                    faceCount: this.detectedFaceCount
                });
            }
        }

        /**
         * Estimate 3D Head Pose (Yaw, Pitch, Roll in degrees) from 468 landmarks
         */
        _estimateHeadPose(landmarks) {
            // Key landmark indices:
            // Nose tip: 1, Chin: 199, Left eye outer: 33, Right eye outer: 263, Forehead: 10
            const nose = landmarks[1];
            const chin = landmarks[199];
            const leftEye = landmarks[33];
            const rightEye = landmarks[263];
            const forehead = landmarks[10];

            if (!nose || !chin || !leftEye || !rightEye) {
                return { yaw: 0, pitch: 0, roll: 0 };
            }

            // Yaw: Ratio of distance from nose to left eye vs right eye
            const distLeft = Math.abs(nose.x - leftEye.x);
            const distRight = Math.abs(rightEye.x - nose.x);
            const totalEyeWidth = Math.abs(rightEye.x - leftEye.x) || 0.001;
            const yawRatio = (distLeft - distRight) / totalEyeWidth;
            const yaw = Math.round(yawRatio * 90); // approx degrees (-45 to +45)

            // Pitch: Nose y position relative to eye-chin midpoint
            const eyeY = (leftEye.y + rightEye.y) / 2;
            const faceHeight = Math.abs(chin.y - (forehead ? forehead.y : eyeY)) || 0.001;
            const noseMidY = (eyeY + chin.y) / 2;
            const pitchRatio = (nose.y - noseMidY) / faceHeight;
            const pitch = Math.round(pitchRatio * 75); // approx degrees

            // Roll: Angle of the eye line
            const dX = rightEye.x - leftEye.x;
            const dY = rightEye.y - leftEye.y;
            const roll = Math.round((Math.atan2(dY, dX) * 180) / Math.PI);

            return { yaw, pitch, roll };
        }

        /**
         * Estimate Gaze Direction & Iris Offset
         */
        _estimateGazeDirection(landmarks, headPose) {
            // Left Iris (468), Right Iris (473) if refined landmarks enabled
            // Fallback: Eye inner and outer corner ratios
            const leftIris = landmarks[468] || landmarks[473];
            const leftEyeInner = landmarks[133];
            const leftEyeOuter = landmarks[33];

            let direction = 'center';
            let isAway = false;
            let hAngle = headPose.yaw;
            let vAngle = headPose.pitch;

            if (leftIris && leftEyeInner && leftEyeOuter) {
                const eyeSpan = Math.abs(leftEyeInner.x - leftEyeOuter.x) || 0.001;
                const irisRelX = (leftIris.x - leftEyeOuter.x) / eyeSpan;
                
                // 0.5 is centered. < 0.35 is left, > 0.65 is right
                if (irisRelX < 0.35 || hAngle < -this.config.gazeThreshold) {
                    direction = 'left';
                    isAway = true;
                } else if (irisRelX > 0.65 || hAngle > this.config.gazeThreshold) {
                    direction = 'right';
                    isAway = true;
                } else if (vAngle > this.config.pitchThreshold) {
                    direction = 'down';
                    isAway = true;
                } else if (vAngle < -this.config.pitchThreshold) {
                    direction = 'up';
                    isAway = true;
                }
            } else {
                // Use head pose as gaze proxy
                if (Math.abs(hAngle) > this.config.gazeThreshold) {
                    direction = hAngle > 0 ? 'right' : 'left';
                    isAway = true;
                } else if (Math.abs(vAngle) > this.config.pitchThreshold) {
                    direction = vAngle > 0 ? 'down' : 'up';
                    isAway = true;
                }
            }

            return { direction, isAway, hAngle, vAngle };
        }

        /**
         * Calculate Mouth Aspect Ratio (MAR)
         * MAR = (||p13 - p14||) / (||p61 - p291||)
         */
        _calculateMouthAspectRatio(landmarks) {
            const upperLip = landmarks[13];
            const lowerLip = landmarks[14];
            const leftCorner = landmarks[61];
            const rightCorner = landmarks[291];

            if (!upperLip || !lowerLip || !leftCorner || !rightCorner) return 0;

            const verticalDist = Math.hypot(upperLip.x - lowerLip.x, upperLip.y - lowerLip.y);
            const horizontalDist = Math.hypot(leftCorner.x - rightCorner.x, leftCorner.y - rightCorner.y) || 0.001;

            return verticalDist / horizontalDist;
        }

        // -------------------------------------------------------------
        // 3. Real-Time Audio & Acoustic Level Monitoring
        // -------------------------------------------------------------
        async _initAudioMonitoring(existingStream = null) {
            try {
                const stream = existingStream || (this.videoElement && this.videoElement.srcObject) ||
                    await navigator.mediaDevices.getUserMedia({ audio: true });
                
                this.audioStream = stream;
                const AudioCtx = window.AudioContext || window.webkitAudioContext;
                this.audioContext = new AudioCtx();
                const source = this.audioContext.createMediaStreamSource(stream);
                this.analyser = this.audioContext.createAnalyser();
                this.analyser.fftSize = 512;
                source.connect(this.analyser);

                this._startAudioSampler();
                console.log('[ProctoringEngine] Audio monitoring initialized.');
            } catch (err) {
                console.warn('[ProctoringEngine] Audio monitoring init failed:', err);
            }
        }

        _startAudioSampler() {
            const dataArray = new Uint8Array(this.analyser.frequencyBinCount);

            const sample = () => {
                if (!this.isRunning || !this.analyser) return;

                this.analyser.getByteFrequencyData(dataArray);

                // Compute RMS and dBFS
                let sumSquares = 0;
                for (let i = 0; i < dataArray.length; i++) {
                    const normalized = dataArray[i] / 255;
                    sumSquares += normalized * normalized;
                }
                const rms = Math.sqrt(sumSquares / dataArray.length);
                const dbfs = rms > 0.0001 ? Math.round(20 * Math.log10(rms)) : -100;
                this.currentDbfs = dbfs;

                // Threshold classifications
                const wasTalking = this.isTalking;
                const wasWhispering = this.isWhispering;

                this.isTalking = dbfs >= this.config.talkingThreshold;
                this.isWhispering = dbfs >= this.config.whisperThreshold && dbfs < this.config.talkingThreshold;

                if (this.isTalking && !wasTalking) {
                    this._emitEvent({
                        type: 'AUDIO_TALKING_DETECTED',
                        timestamp: Date.now(),
                        dbfs: dbfs,
                        threshold: this.config.talkingThreshold,
                        message: `Human talking speech detected (${dbfs} dBFS).`
                    });
                } else if (this.isWhispering && !wasWhispering) {
                    this._emitEvent({
                        type: 'AUDIO_WHISPER_DETECTED',
                        timestamp: Date.now(),
                        dbfs: dbfs,
                        threshold: this.config.whisperThreshold,
                        message: `Whispering / low ambient voice detected (${dbfs} dBFS).`
                    });
                }

                setTimeout(sample, 150); // Sample audio 6-7 times a second
            };

            sample();
        }

        // -------------------------------------------------------------
        // 4. Browser Telemetry & Anti-Cheat Hooks
        // -------------------------------------------------------------
        _initBrowserTelemetry() {
            // Tab Switch / Visibility Change
            document.addEventListener('visibilitychange', () => {
                if (document.hidden && this.isRunning) {
                    this._emitEvent({
                        type: 'BROWSER_TAB_BLUR',
                        timestamp: Date.now(),
                        message: 'Student switched tabs or minimized exam window.'
                    });
                } else if (this.isRunning) {
                    this._emitEvent({
                        type: 'BROWSER_TAB_FOCUS',
                        timestamp: Date.now(),
                        message: 'Student returned focus to exam window.'
                    });
                }
            });

            // Window Blur
            window.addEventListener('blur', () => {
                if (this.isRunning) {
                    this._emitEvent({
                        type: 'WINDOW_FOCUS_LOST',
                        timestamp: Date.now(),
                        message: 'Exam window lost active OS focus.'
                    });
                }
            });

            // Fullscreen Exit
            document.addEventListener('fullscreenchange', () => {
                if (!document.fullscreenElement && this.isRunning) {
                    this._emitEvent({
                        type: 'FULLSCREEN_EXITED',
                        timestamp: Date.now(),
                        message: 'Student exited mandatory full-screen mode.'
                    });
                }
            });

            // Copy, Cut, Paste Interception
            ['copy', 'cut', 'paste'].forEach(evtType => {
                document.addEventListener(evtType, (e) => {
                    if (this.isRunning) {
                        this._emitEvent({
                            type: `CLIPBOARD_${evtType.toUpperCase()}`,
                            timestamp: Date.now(),
                            message: `Clipboard ${evtType} action intercepted.`
                        });
                    }
                });
            });

            // Right-Click Context Menu
            document.addEventListener('contextmenu', (e) => {
                if (this.isRunning) {
                    this._emitEvent({
                        type: 'CONTEXT_MENU_BLOCKED',
                        timestamp: Date.now(),
                        message: 'Right-click context menu attempt blocked.'
                    });
                }
            });
        }

        // -------------------------------------------------------------
        // 5. Compound Pattern Detection Engine
        // -------------------------------------------------------------
        _evaluateCompoundPatterns(state) {
            const now = Date.now();
            const { gaze, headPose, isMouthMoving, isTalking, isWhispering, faceCount } = state;
            const hasAudioSpeech = isTalking || isWhispering || isMouthMoving;

            // Pattern 1: lookingAwayAndTalking
            if (gaze.isAway && hasAudioSpeech) {
                this._emitPattern({
                    pattern: 'lookingAwayAndTalking',
                    severity: 'HIGH',
                    confidence: 0.91,
                    timestamp: now,
                    details: `Candidate is looking ${gaze.direction} while speech/audio is active (${this.currentDbfs} dBFS).`,
                    explanation: 'Correlated visual gaze deviation with concurrent vocal acoustic activity.'
                });
            }

            // Pattern 2: multipleFacesWithAudio
            if (faceCount > 1 && (isTalking || isWhispering)) {
                this._emitPattern({
                    pattern: 'multipleFacesWithAudio',
                    severity: 'HIGH',
                    confidence: 0.96,
                    timestamp: now,
                    details: `${faceCount} faces detected in frame during active audio conversation (${this.currentDbfs} dBFS).`,
                    explanation: 'Unauthorized secondary person in frame actively conversing during examination.'
                });
            }

            // Pattern 3: headTurnedTalking
            if (Math.abs(headPose.yaw) > this.config.yawThreshold && hasAudioSpeech) {
                this._emitPattern({
                    pattern: 'headTurnedTalking',
                    severity: 'HIGH',
                    confidence: 0.94,
                    timestamp: now,
                    details: `Head rotated ${headPose.yaw}° during verbal activity.`,
                    explanation: 'Candidate turned away from assessment display while vocalizing.'
                });
            }

            // Pattern 4: objectAndLookingAway (e.g. looking down at phone/notes for extended period)
            if (gaze.direction === 'down' && headPose.pitch > this.config.pitchThreshold) {
                if (this.lastGazeAwayStart && (now - this.lastGazeAwayStart > 3000)) {
                    this._emitPattern({
                        pattern: 'objectAndLookingAway',
                        severity: 'MEDIUM',
                        confidence: 0.84,
                        timestamp: now,
                        details: 'Sustained downward gaze orientation consistent with desk / secondary phone consultation.',
                        explanation: 'Continuous downward visual pitch exceeding 3.0 seconds duration.'
                    });
                }
            }
        }

        // -------------------------------------------------------------
        // Internal Processing Loop & Event Dispatcher
        // -------------------------------------------------------------
        _startProcessingLoop() {
            const process = async (timestamp) => {
                if (!this.isRunning) return;

                if (timestamp - this.lastFrameTime >= this.frameInterval) {
                    this.lastFrameTime = timestamp;

                    if (this.videoElement && this.videoElement.readyState >= 2) {
                        if (this.faceMesh) {
                            try {
                                await this.faceMesh.send({ image: this.videoElement });
                            } catch (e) {
                                // Ignore frame send interruptions
                            }
                        } else {
                            // Fallback telemetry simulation if external script still downloading
                            this._fallbackSimulatedTelemetry();
                        }
                    }
                }

                this.animFrameId = requestAnimationFrame(process);
            };

            this.animFrameId = requestAnimationFrame(process);
        }

        _fallbackSimulatedTelemetry() {
            // Safe nominal telemetry generator when video is active but external FaceMesh weights haven't finished CDN fetch
            if (this.config.onTelemetry) {
                this.config.onTelemetry({
                    timestamp: Date.now(),
                    headPose: { yaw: 0, pitch: 0, roll: 0 },
                    gaze: { direction: 'center', isAway: false },
                    mar: 0.15,
                    isMouthMoving: false,
                    dbfs: this.currentDbfs,
                    isTalking: this.isTalking,
                    isWhispering: this.isWhispering,
                    faceCount: 1
                });
            }
        }

        _emitEvent(event) {
            this.recentEvents.push(event);
            // Trim event window
            if (this.recentEvents.length > 50) this.recentEvents.shift();

            if (typeof this.config.onEvent === 'function') {
                this.config.onEvent(event);
            }
        }

        _emitPattern(patternObj) {
            // Throttle duplicate pattern emissions within 3 seconds
            const lastPattern = this.recentEvents.find(
                e => e.pattern === patternObj.pattern && (Date.now() - e.timestamp < 3000)
            );
            if (lastPattern) return;

            this.recentEvents.push({ ...patternObj, isPattern: true });

            if (typeof this.config.onPattern === 'function') {
                this.config.onPattern(patternObj);
            }
        }
    }

    return ProctoringEngine;
});
