/**
 * DeepExam Unified Authentication & Route Protection System
 * Handles JWT storage, decoding, role checking, route guards,
 * 30-min inactivity timers with 28-min refresh warnings,
 * global fetch 401 interception, and unified logout modals.
 */

(function (global) {
    'use strict';

    const TOKEN_KEY = 'deepexam_token';
    const USER_KEY = 'deepexam_user';
    const ROLE_KEY = 'deepexam_role';
    const TOAST_KEY = 'deepexam_auth_toast';
    const LAST_ACTIVITY_KEY = 'deepexam_last_activity';

    // Inactivity Timeout Configuration
    const INACTIVITY_WARNING_MS = 28 * 60 * 1000; // 28 minutes
    const INACTIVITY_LOGOUT_MS = 30 * 60 * 1000;  // 30 minutes

    let inactivityTimer = null;
    let warningModalTimer = null;
    let countdownInterval = null;
    let lastActivityTime = Date.now();

    /**
     * Decodes Base64Url JWT token payload safely.
     */
    function decodeJWT(token) {
        if (!token || typeof token !== 'string') return null;
        try {
            const parts = token.split('.');
            if (parts.length !== 3) return null;
            const base64Url = parts[1];
            const base64 = base64Url.replace(/-/g, '+').replace(/_/g, '/');
            const jsonPayload = decodeURIComponent(
                atob(base64)
                    .split('')
                    .map(c => '%' + ('00' + c.charCodeAt(0).toString(16)).slice(-2))
                    .join('')
            );
            return JSON.parse(jsonPayload);
        } catch (e) {
            console.warn('[DeepExamAuth] JWT Decode error:', e);
            return null;
        }
    }

    /**
     * Reads JWT token from localStorage.
     */
    function getToken() {
        return localStorage.getItem(TOKEN_KEY) || 
               localStorage.getItem('deepexam_inst_token') || 
               localStorage.getItem('token') || 
               null;
    }

    /**
     * Retrieves decoded user object, verifying expiration.
     */
    function getUser() {
        const token = getToken();
        if (!token) {
            // Check stored user object fallback
            const cachedUserStr = localStorage.getItem(USER_KEY) || localStorage.getItem('deepexam_student') || localStorage.getItem('deepexam_inst_user');
            if (cachedUserStr) {
                try { return JSON.parse(cachedUserStr); } catch (e) { return null; }
            }
            return null;
        }

        const payload = decodeJWT(token);
        if (!payload) {
            return null;
        }

        // Check expiration
        const nowSec = Math.floor(Date.now() / 1000);
        if (payload.exp && payload.exp < nowSec) {
            console.warn('[DeepExamAuth] Token has expired.');
            clearSession();
            return null;
        }

        // Merge with any cached user attributes
        let cached = {};
        try {
            const raw = localStorage.getItem(USER_KEY) || localStorage.getItem('deepexam_student') || localStorage.getItem('deepexam_inst_user');
            if (raw) cached = JSON.parse(raw);
        } catch (e) {}

        return { ...cached, ...payload };
    }

    /**
     * Retrieves effective role of current user.
     */
    function getRole() {
        const user = getUser();
        if (user && user.role) return String(user.role).toLowerCase();
        const role = localStorage.getItem(ROLE_KEY);
        if (role) return role.toLowerCase();
        if (localStorage.getItem('deepexam_inst_token') || localStorage.getItem('deepexam_inst_user')) {
            return 'instructor';
        }
        if (localStorage.getItem('deepexam_student')) {
            return 'student';
        }
        return null;
    }

    /**
     * Checks if current user is a student.
     */
    function isStudent() {
        const role = getRole();
        return role === 'student';
    }

    /**
     * Checks if current user is an instructor or administrator.
     */
    function isInstructor() {
        const role = getRole();
        return ['instructor', 'examiner', 'admin', 'instructor:admin', 'proctor'].includes(role);
    }

    /**
     * Checks if any authenticated user session is active.
     */
    function isAuthenticated() {
        return getToken() !== null && getUser() !== null;
    }

    /**
     * Clears all auth session data in localStorage.
     */
    function clearSession() {
        localStorage.removeItem(TOKEN_KEY);
        localStorage.removeItem(USER_KEY);
        localStorage.removeItem(ROLE_KEY);
        localStorage.removeItem('deepexam_inst_token');
        localStorage.removeItem('deepexam_inst_user');
        localStorage.removeItem('deepexam_student');
        localStorage.removeItem('deepexam_exam_code');
        localStorage.removeItem(LAST_ACTIVITY_KEY);
    }

    /**
     * Logs out the user, notifies backend if possible, and redirects to landing page.
     */
    async function logout(skipConfirm) {
        if (!skipConfirm) {
            showLogoutConfirmModal();
            return;
        }

        const token = getToken();
        if (token) {
            try {
                await fetch('/api/auth/logout', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'Authorization': `Bearer ${token}`
                    },
                    body: JSON.stringify({ token: token })
                }).catch(() => {});
            } catch (e) {
                // Ignore network failure on logout
            }
        }

        clearSession();
        window.location.href = '/';
    }

    /**
     * Route protection guard.
     * @param {'student'|'instructor'|'any'} requiredRole
     */
    function requireAuth(requiredRole) {
        const token = getToken();
        const user = getUser();
        const path = window.location.pathname.toLowerCase();

        // 1. Not Authenticated
        if (!token || !user) {
            clearSession();
            if (requiredRole === 'instructor' || path.startsWith('/dashboard') || path.startsWith('/instructor')) {
                window.location.replace('/instructor/login');
            } else {
                window.location.replace('/student/login');
            }
            return false;
        }

        // 2. Cross-Role Redirection Logic
        if (requiredRole === 'student') {
            if (isInstructor()) {
                console.warn('[DeepExamAuth] Instructor visiting /exam, redirecting to /dashboard');
                window.location.replace('/dashboard');
                return false;
            }
            if (!isStudent()) {
                window.location.replace('/student/login');
                return false;
            }
        } else if (requiredRole === 'instructor') {
            if (isStudent()) {
                console.warn('[DeepExamAuth] Student visiting /dashboard, redirecting to /exam');
                window.location.replace('/exam');
                return false;
            }
            if (!isInstructor()) {
                window.location.replace('/instructor/login');
                return false;
            }
        }

        // Initialize inactivity tracker for authenticated session
        initInactivityTracker();
        return true;
    }

    /**
     * Inactivity Auto-Logout Tracker
     * Listens for mousemove, keydown, click, scroll, touchstart, input
     * Shows modal at 28 minutes, logs out at 30 minutes.
     */
    function updateActivity() {
        lastActivityTime = Date.now();
        localStorage.setItem(LAST_ACTIVITY_KEY, String(lastActivityTime));
    }

    function initInactivityTracker() {
        if (!isAuthenticated()) return;

        updateActivity();

        // Throttle activity event listener to at most once per 2 seconds
        let lastLoggedEvent = 0;
        const handleUserEvent = () => {
            const now = Date.now();
            if (now - lastLoggedEvent > 2000) {
                lastLoggedEvent = now;
                updateActivity();
            }
        };

        ['mousemove', 'keydown', 'click', 'scroll', 'touchstart', 'input'].forEach(evt => {
            window.addEventListener(evt, handleUserEvent, { passive: true });
        });

        // Periodic check every 10 seconds
        if (inactivityTimer) clearInterval(inactivityTimer);
        inactivityTimer = setInterval(() => {
            const now = Date.now();
            const storedLast = parseInt(localStorage.getItem(LAST_ACTIVITY_KEY) || String(now), 10);
            const idleTime = now - Math.min(now, storedLast);

            if (idleTime >= INACTIVITY_LOGOUT_MS) {
                // Inactivity limit reached: Auto-logout
                clearInterval(inactivityTimer);
                hideInactivityWarningModal();
                clearSession();
                localStorage.setItem(TOAST_KEY, 'Your session expired due to inactivity. Please sign in again.');
                const role = getRole();
                window.location.href = role === 'instructor' ? '/instructor/login?expired=1' : '/student/login?expired=1';
            } else if (idleTime >= INACTIVITY_WARNING_MS) {
                // 28 minutes reached: Show warning modal
                const secondsLeft = Math.max(0, Math.ceil((INACTIVITY_LOGOUT_MS - idleTime) / 1000));
                showInactivityWarningModal(secondsLeft);
            } else {
                hideInactivityWarningModal();
            }
        }, 5000);
    }

    /**
     * Inactivity Warning Modal
     */
    function showInactivityWarningModal(secondsLeft) {
        let modal = document.getElementById('deepexam-inactivity-modal');
        if (!modal) {
            modal = document.createElement('div');
            modal.id = 'deepexam-inactivity-modal';
            modal.className = 'deepexam-auth-modal-backdrop';
            modal.innerHTML = `
                <div class="deepexam-auth-modal-card">
                    <div class="deepexam-modal-icon warning">
                        <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <circle cx="12" cy="12" r="10"></circle>
                            <line x1="12" y1="8" x2="12" y2="12"></line>
                            <line x1="12" y1="16" x2="12.01" y2="16"></line>
                        </svg>
                    </div>
                    <h3 class="deepexam-modal-title">Session Inactivity Warning</h3>
                    <p class="deepexam-modal-desc">
                        You have been inactive. Your session expires in <strong id="inactivity-countdown-display" style="color: #F59E0B; font-family: monospace; font-size: 1.1em;">2:00</strong>.
                    </p>
                    <div class="deepexam-modal-actions">
                        <button type="button" class="deepexam-modal-btn secondary" id="btn-inactivity-signout">Sign Out</button>
                        <button type="button" class="deepexam-modal-btn primary" id="btn-inactivity-refresh">Stay signed in</button>
                    </div>
                </div>
            `;
            document.body.appendChild(modal);

            document.getElementById('btn-inactivity-signout').addEventListener('click', () => {
                hideInactivityWarningModal();
                logout(true);
            });

            document.getElementById('btn-inactivity-refresh').addEventListener('click', async () => {
                const btn = document.getElementById('btn-inactivity-refresh');
                btn.textContent = 'Refreshing...';
                btn.disabled = true;
                await refreshToken();
                btn.textContent = 'Stay signed in';
                btn.disabled = false;
                hideInactivityWarningModal();
                updateActivity();
            });
        }

        const display = document.getElementById('inactivity-countdown-display');
        if (display) {
            const mins = Math.floor(secondsLeft / 60);
            const secs = secondsLeft % 60;
            display.textContent = `${mins}:${secs < 10 ? '0' : ''}${secs}`;
        }

        modal.classList.add('active');
    }

    function hideInactivityWarningModal() {
        const modal = document.getElementById('deepexam-inactivity-modal');
        if (modal) modal.classList.remove('active');
    }

    /**
     * Token Refresh Helper
     */
    async function refreshToken() {
        const token = getToken();
        if (!token) return false;

        try {
            const res = await fetch('/api/auth/refresh', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${token}`
                },
                body: JSON.stringify({ token })
            });

            const data = await res.json();
            if (res.ok && data.status === 'SUCCESS' && data.token) {
                localStorage.setItem(TOKEN_KEY, data.token);
                if (localStorage.getItem('deepexam_inst_token')) {
                    localStorage.setItem('deepexam_inst_token', data.token);
                }
                updateActivity();
                return true;
            }
        } catch (e) {
            console.error('[DeepExamAuth] Failed to refresh token:', e);
        }
        return false;
    }

    /**
     * Logout Confirmation Modal
     */
    function showLogoutConfirmModal() {
        let modal = document.getElementById('deepexam-logout-confirm-modal');
        if (!modal) {
            modal = document.createElement('div');
            modal.id = 'deepexam-logout-confirm-modal';
            modal.className = 'deepexam-auth-modal-backdrop';
            modal.innerHTML = `
                <div class="deepexam-auth-modal-card">
                    <div class="deepexam-modal-icon danger">
                        <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"></path>
                            <polyline points="16 17 21 12 16 7"></polyline>
                            <line x1="21" y1="12" x2="9" y2="12"></line>
                        </svg>
                    </div>
                    <h3 class="deepexam-modal-title">Sign Out Confirmation</h3>
                    <p class="deepexam-modal-desc">Are you sure you want to sign out?</p>
                    <div class="deepexam-modal-actions">
                        <button type="button" class="deepexam-modal-btn secondary" id="btn-logout-cancel">Cancel</button>
                        <button type="button" class="deepexam-modal-btn danger" id="btn-logout-confirm">Sign Out</button>
                    </div>
                </div>
            `;
            document.body.appendChild(modal);

            document.getElementById('btn-logout-cancel').addEventListener('click', () => {
                modal.classList.remove('active');
            });

            document.getElementById('btn-logout-confirm').addEventListener('click', () => {
                modal.classList.remove('active');
                logout(true);
            });

            // Close on clicking backdrop
            modal.addEventListener('click', (e) => {
                if (e.target === modal) modal.classList.remove('active');
            });
        }

        modal.classList.add('active');
    }

    /**
     * Injects Shared Auth Modal & Toast CSS Styles
     */
    function injectAuthStyles() {
        if (document.getElementById('deepexam-auth-injected-styles')) return;

        const style = document.createElement('style');
        style.id = 'deepexam-auth-injected-styles';
        style.textContent = `
            .deepexam-auth-modal-backdrop {
                position: fixed;
                top: 0;
                left: 0;
                width: 100vw;
                height: 100vh;
                background: rgba(10, 14, 26, 0.88);
                backdrop-filter: blur(10px);
                -webkit-backdrop-filter: blur(10px);
                display: flex;
                align-items: center;
                justify-content: center;
                z-index: 99999;
                opacity: 0;
                pointer-events: none;
                transition: opacity 0.25s cubic-bezier(0.16, 1, 0.3, 1);
            }
            .deepexam-auth-modal-backdrop.active {
                opacity: 1;
                pointer-events: auto;
            }
            .deepexam-auth-modal-card {
                background: #111827;
                border: 1px solid #374151;
                border-radius: 16px;
                width: 90%;
                max-width: 440px;
                padding: 32px 28px;
                box-shadow: 0 20px 45px -10px rgba(0, 0, 0, 0.7), 0 0 25px rgba(99, 102, 241, 0.2);
                text-align: center;
                transform: scale(0.94);
                transition: transform 0.25s cubic-bezier(0.16, 1, 0.3, 1);
                color: #F9FAFB;
                font-family: 'Inter', system-ui, -apple-system, sans-serif;
            }
            .deepexam-auth-modal-backdrop.active .deepexam-auth-modal-card {
                transform: scale(1);
            }
            .deepexam-modal-icon {
                width: 56px;
                height: 56px;
                border-radius: 50%;
                display: flex;
                align-items: center;
                justify-content: center;
                margin: 0 auto 18px auto;
            }
            .deepexam-modal-icon.warning {
                background: rgba(245, 158, 11, 0.15);
                border: 1px solid rgba(245, 158, 11, 0.35);
                color: #F59E0B;
            }
            .deepexam-modal-icon.danger {
                background: rgba(239, 68, 68, 0.15);
                border: 1px solid rgba(239, 68, 68, 0.35);
                color: #EF4444;
            }
            .deepexam-modal-title {
                font-size: 1.25rem;
                font-weight: 700;
                color: #FFFFFF;
                margin-bottom: 8px;
                letter-spacing: -0.01em;
            }
            .deepexam-modal-desc {
                font-size: 0.92rem;
                color: #9CA3AF;
                line-height: 1.55;
                margin-bottom: 24px;
            }
            .deepexam-modal-actions {
                display: flex;
                gap: 12px;
                justify-content: center;
            }
            .deepexam-modal-btn {
                flex: 1;
                padding: 11px 18px;
                border-radius: 8px;
                font-size: 0.9rem;
                font-weight: 600;
                cursor: pointer;
                border: 1px solid transparent;
                transition: all 0.2s ease;
                display: flex;
                align-items: center;
                justify-content: center;
                gap: 8px;
                font-family: inherit;
            }
            .deepexam-modal-btn.secondary {
                background: #1F2937;
                border-color: #374151;
                color: #D1D5DB;
            }
            .deepexam-modal-btn.secondary:hover {
                background: #374151;
                color: #FFFFFF;
            }
            .deepexam-modal-btn.primary {
                background: linear-gradient(135deg, #6366F1 0%, #8B5CF6 100%);
                color: #FFFFFF;
                box-shadow: 0 4px 14px rgba(99, 102, 241, 0.4);
            }
            .deepexam-modal-btn.primary:hover {
                box-shadow: 0 6px 20px rgba(99, 102, 241, 0.6);
                transform: translateY(-1px);
            }
            .deepexam-modal-btn.danger {
                background: #DC2626;
                color: #FFFFFF;
                box-shadow: 0 4px 14px rgba(220, 38, 38, 0.4);
            }
            .deepexam-modal-btn.danger:hover {
                background: #B91C1C;
                box-shadow: 0 6px 18px rgba(220, 38, 38, 0.6);
            }
            .deepexam-auth-toast {
                position: fixed;
                top: 24px;
                right: 24px;
                background: rgba(17, 24, 39, 0.96);
                border: 1px solid rgba(239, 68, 68, 0.4);
                color: #F9FAFB;
                padding: 14px 20px;
                border-radius: 10px;
                font-size: 0.88rem;
                font-family: 'Inter', system-ui, sans-serif;
                display: flex;
                align-items: center;
                gap: 12px;
                box-shadow: 0 10px 30px rgba(0, 0, 0, 0.5), 0 0 15px rgba(239, 68, 68, 0.25);
                z-index: 100000;
                backdrop-filter: blur(10px);
                transform: translateY(-20px);
                opacity: 0;
                transition: all 0.3s cubic-bezier(0.16, 1, 0.3, 1);
            }
            .deepexam-auth-toast.show {
                transform: translateY(0);
                opacity: 1;
            }
            .btn-logout-header {
                background: rgba(239, 68, 68, 0.12);
                border: 1px solid rgba(239, 68, 68, 0.35);
                color: #F87171;
                padding: 7px 12px;
                border-radius: 6px;
                cursor: pointer;
                display: flex;
                align-items: center;
                gap: 6px;
                font-size: 0.8rem;
                font-weight: 500;
                transition: all 0.2s ease;
                font-family: inherit;
            }
            .btn-logout-header:hover {
                background: #EF4444;
                color: #FFFFFF;
                border-color: #EF4444;
                box-shadow: 0 2px 8px rgba(239, 68, 68, 0.4);
            }
            .btn-logout-sidebar {
                background: transparent;
                border: 1px solid #374151;
                color: #9CA3AF;
                padding: 6px 10px;
                border-radius: 6px;
                cursor: pointer;
                display: flex;
                align-items: center;
                justify-content: center;
                transition: all 0.2s ease;
            }
            .btn-logout-sidebar:hover {
                background: rgba(239, 68, 68, 0.15);
                border-color: rgba(239, 68, 68, 0.4);
                color: #F87171;
            }
        `;
        document.head.appendChild(style);
    }

    /**
     * Global Toast Notification Display
     */
    function showToast(message) {
        injectAuthStyles();
        let toast = document.getElementById('deepexam-auth-toast-element');
        if (!toast) {
            toast = document.createElement('div');
            toast.id = 'deepexam-auth-toast-element';
            toast.className = 'deepexam-auth-toast';
            toast.innerHTML = `
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#EF4444" stroke-width="2">
                    <circle cx="12" cy="12" r="10"></circle>
                    <line x1="12" y1="8" x2="12" y2="12"></line>
                    <line x1="12" y1="16" x2="12.01" y2="16"></line>
                </svg>
                <span id="deepexam-auth-toast-text">${message}</span>
            `;
            document.body.appendChild(toast);
        } else {
            document.getElementById('deepexam-auth-toast-text').textContent = message;
        }

        setTimeout(() => toast.classList.add('show'), 50);
        setTimeout(() => toast.classList.remove('show'), 5000);
    }

    /**
     * Check for stored toast messages or expired params on load
     */
    function checkStoredToast() {
        const stored = localStorage.getItem(TOAST_KEY);
        if (stored) {
            localStorage.removeItem(TOAST_KEY);
            setTimeout(() => showToast(stored), 300);
        } else if (window.location.search.includes('expired=1')) {
            setTimeout(() => showToast('Your session expired. Please sign in again.'), 300);
        }
    }

    /**
     * Global Fetch Interceptor:
     * 1. Injects Authorization: Bearer <token> for /api/ requests.
     * 2. Detects HTTP 401: Clears session, displays toast, redirects to login.
     */
    function setupFetchInterceptor() {
        const originalFetch = window.fetch;
        window.fetch = async function (...args) {
            let [resource, config] = args;
            config = config || {};
            config.headers = config.headers || {};

            const token = getToken();
            const url = typeof resource === 'string' ? resource : resource.url;

            // Only attach token to /api/ calls (excluding login routes)
            if (token && url && url.includes('/api/') && !url.includes('/api/auth/student/login') && !url.includes('/api/auth/instructor/login')) {
                if (config.headers instanceof Headers) {
                    if (!config.headers.has('Authorization')) {
                        config.headers.set('Authorization', `Bearer ${token}`);
                    }
                } else if (Array.isArray(config.headers)) {
                    const hasAuth = config.headers.some(([k]) => k.toLowerCase() === 'authorization');
                    if (!hasAuth) {
                        config.headers.push(['Authorization', `Bearer ${token}`]);
                    }
                } else {
                    if (!config.headers['Authorization'] && !config.headers['authorization']) {
                        config.headers['Authorization'] = `Bearer ${token}`;
                    }
                }
            }

            try {
                const response = await originalFetch(resource, config);
                if (response.status === 401 && !url.includes('/api/auth/student/login') && !url.includes('/api/auth/instructor/login')) {
                    console.warn('[DeepExamAuth] HTTP 401 detected on API call:', url);
                    clearSession();
                    localStorage.setItem(TOAST_KEY, 'Your session expired. Please sign in again.');
                    const role = getRole();
                    window.location.href = role === 'instructor' ? '/instructor/login?expired=1' : '/student/login?expired=1';
                }
                return response;
            } catch (err) {
                throw err;
            }
        };
    }

    /**
     * Landing Page Dynamic Session State:
     * If user visits "/" and is logged in:
     * Shows "Continue as [Role]" instead of login cards.
     */
    function setupLandingPageAuth() {
        if (window.location.pathname !== '/' && window.location.pathname !== '/index.html') return;

        const user = getUser();
        const role = getRole();

        if (isAuthenticated() && user) {
            const portalGrid = document.querySelector('.portal-grid');
            if (portalGrid) {
                const isStudentUser = role === 'student';
                const roleLabel = isStudentUser ? 'Student' : (user.role ? (user.role.charAt(0).toUpperCase() + user.role.slice(1)) : 'Instructor');
                const nameDisplay = user.name || (isStudentUser ? user.student_id : user.email);
                const targetUrl = isStudentUser ? '/exam' : '/dashboard';
                const accentColor = isStudentUser ? '#3B82F6' : '#8B5CF6';

                const activeSessionCard = document.createElement('div');
                activeSessionCard.className = 'portal-card active-user-card';
                activeSessionCard.style.cssText = `
                    grid-column: 1 / -1;
                    background: linear-gradient(135deg, rgba(17, 24, 39, 0.95) 0%, rgba(31, 41, 55, 0.8) 100%);
                    border: 1.5px solid ${accentColor};
                    box-shadow: 0 16px 40px -10px ${isStudentUser ? 'rgba(59, 130, 246, 0.35)' : 'rgba(139, 92, 246, 0.35)'};
                    padding: 36px 32px;
                    display: flex;
                    flex-direction: column;
                    gap: 24px;
                    animation: modalEnter 0.3s ease-out;
                `;

                activeSessionCard.innerHTML = `
                    <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 16px;">
                        <div style="display: flex; align-items: center; gap: 16px;">
                            <div style="width: 52px; height: 52px; border-radius: 14px; background: ${isStudentUser ? 'rgba(59, 130, 246, 0.2)' : 'rgba(139, 92, 246, 0.2)'}; border: 1px solid ${accentColor}; display: flex; align-items: center; justify-content: center; font-size: 1.5rem;">
                                ${isStudentUser ? '🎓' : '🛡️'}
                            </div>
                            <div>
                                <div style="display: flex; align-items: center; gap: 8px;">
                                    <span style="font-size: 0.75rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em; background: ${isStudentUser ? 'rgba(59, 130, 246, 0.2)' : 'rgba(139, 92, 246, 0.2)'}; color: ${accentColor}; padding: 3px 10px; border-radius: 9999px;">
                                        Signed in as ${roleLabel}
                                    </span>
                                </div>
                                <h2 style="font-size: 1.5rem; font-weight: 700; color: #FFFFFF; margin-top: 4px;">Welcome back, ${nameDisplay}</h2>
                                <p style="font-size: 0.9rem; color: #9CA3AF; margin-top: 2px;">
                                    ${isStudentUser ? `Exam: <strong>${user.exam_code || 'CS401'}</strong>` : `Department: <strong>${user.department || 'CS Dept'}</strong>`}
                                </p>
                            </div>
                        </div>

                        <div style="display: flex; gap: 12px; align-items: center; flex-wrap: wrap;">
                            <button type="button" id="btn-landing-signout" class="deepexam-modal-btn secondary" style="flex: none; padding: 12px 20px;">
                                Switch Account / Sign Out
                            </button>
                            <a href="${targetUrl}" class="deepexam-modal-btn primary" style="flex: none; padding: 12px 24px; text-decoration: none;">
                                <span>Continue as ${roleLabel}</span>
                                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                    <line x1="5" y1="12" x2="19" y2="12"></line>
                                    <polyline points="12 5 19 12 12 19"></polyline>
                                </svg>
                            </a>
                        </div>
                    </div>
                `;

                portalGrid.innerHTML = '';
                portalGrid.appendChild(activeSessionCard);

                document.getElementById('btn-landing-signout').addEventListener('click', () => {
                    showLogoutConfirmModal();
                });
            }
        }
    }

    // Initialize module features
    injectAuthStyles();
    setupFetchInterceptor();

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => {
            checkStoredToast();
            setupLandingPageAuth();
        });
    } else {
        checkStoredToast();
        setupLandingPageAuth();
    }

    // Public API Object
    const DeepExamAuth = {
        getToken,
        getUser,
        getRole,
        isStudent,
        isInstructor,
        isAuthenticated,
        logout,
        requireAuth,
        refreshToken,
        showLogoutModal: showLogoutConfirmModal,
        showToast
    };

    // Expose both namespaces and top-level functions
    global.DeepExamAuth = DeepExamAuth;
    global.getToken = getToken;
    global.getUser = getUser;
    global.getRole = getRole;
    global.isStudent = isStudent;
    global.isInstructor = isInstructor;
    global.logout = logout;
    global.requireAuth = requireAuth;
    global.showLogoutModal = showLogoutConfirmModal;

})(typeof window !== 'undefined' ? window : this);
