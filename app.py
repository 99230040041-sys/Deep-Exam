"""
DeepExam Python Flask Backend Server
Provides REST APIs for exam session lifecycle, violation telemetry ingestion,
OpenCV snapshot storage, SHAP explainable AI justifications, evidence management,
and forensic PDF report generation.
"""

import os
import json
import time
from functools import wraps
import jwt
from flask import Flask, request, jsonify, render_template, send_file, send_from_directory, g
from flask_cors import CORS

import database as db
import xai_engine as xai
import image_processor as img_proc
import pdf_generator as pdf_gen

# Initialize Flask App
app = Flask(__name__, static_folder='static', template_folder='templates')
CORS(app) # Enable Cross-Origin Resource Sharing

# JWT Configuration
JWT_SECRET = os.environ.get('DEEXAM_JWT_SECRET') or os.environ.get('DEEPEXAM_JWT_SECRET') or 'deepexam_jwt_dev_secret_key_2026_secure'
JWT_ALGORITHM = 'HS256'
JWT_EXPIRY_SECONDS = 86400 # 24 hours

def generate_jwt_token(payload: dict, expires_in: int = JWT_EXPIRY_SECONDS) -> str:
    """Generates a signed JWT token with expiry and unique token ID."""
    token_data = payload.copy()
    now = int(time.time())
    token_data.update({
        'iat': now,
        'exp': now + expires_in,
        'jti': f"tok_{int(time.time() * 1000)}"
    })
    return jwt.encode(token_data, JWT_SECRET, algorithm=JWT_ALGORITHM)

def decode_jwt_token(token: str) -> dict | None:
    """Decodes and validates JWT token, checking revocation blacklist."""
    if not token or db.is_token_revoked(token):
        return None
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except (jwt.ExpiredSignatureError, jwt.InvalidTokenError, Exception):
        return None

def extract_token_from_request() -> str | None:
    """Extracts JWT token from Authorization header (Bearer), query params, or JSON body."""
    auth_header = request.headers.get('Authorization')
    if auth_header and auth_header.startswith('Bearer '):
        return auth_header[7:].strip()
    elif auth_header:
        return auth_header.strip()
    token = request.args.get('token')
    if token:
        return token.strip()
    data = request.get_json(force=True, silent=True) or {}
    if isinstance(data, dict) and data.get('token'):
        return str(data.get('token')).strip()
    return None

def require_auth(role=None):
    """
    JWT Authentication Middleware Decorator.
    role can be: 'student', 'instructor', 'instructor:admin', 'any', or None.
    Returns HTTP 401 if missing, invalid, or revoked token.
    Returns HTTP 403 if role constraint is violated.
    """
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            token = extract_token_from_request()
            if not token:
                return jsonify({
                    'status': 'ERROR',
                    'error': 'Unauthorized: Missing or invalid authentication token.'
                }), 401

            payload = decode_jwt_token(token)
            if not payload:
                return jsonify({
                    'status': 'ERROR',
                    'error': 'Unauthorized: Invalid, expired, or revoked token.'
                }), 401

            user_role = payload.get('role', 'student')
            if role and role not in ['any', None]:
                if role == 'student' and user_role != 'student':
                    return jsonify({
                        'status': 'ERROR',
                        'error': 'Forbidden: Student authorization required.'
                    }), 403
                elif role in ['instructor', 'instructor:admin'] and user_role not in ['instructor', 'examiner', 'admin', 'instructor:admin']:
                    return jsonify({
                        'status': 'ERROR',
                        'error': 'Forbidden: Instructor authorization required.'
                    }), 403

            request.user = payload
            g.user = payload
            return fn(*args, **kwargs)
        return wrapper
    return decorator

# Ensure DB & Evidence dirs exist
db.init_db()
REPORTS_DIR = os.path.join(os.path.dirname(__file__), 'static', 'reports')
os.makedirs(REPORTS_DIR, exist_ok=True)

# --------------------------------------------------------------------
# 1. Web Page UI Routes
# --------------------------------------------------------------------

@app.route('/')
def landing_index_view():
    """Serves the DeepExam landing and portal selection interface."""
    return render_template('index.html')

@app.route('/student/login')
def student_login_view():
    """Serves the Student Login interface."""
    return render_template('student_login.html')

@app.route('/exam')
def student_exam_view():
    """Serves the student examination interface."""
    return render_template('student_exam.html')

@app.route('/dashboard')
@app.route('/dashboard/<path:subpath>')
@app.route('/instructor')
def instructor_dashboard_view(subpath=None):
    """Serves the instructor/proctor triage dashboard."""
    return render_template('instructor_dashboard.html')

@app.route('/instructor/login')
def instructor_login_view():
    """Serves the Instructor / Examiner Login interface."""
    return render_template('instructor_login.html')

@app.route('/auth.js')
def serve_auth_js():
    """Direct root accessor for auth.js library."""
    return send_from_directory('.', 'auth.js', mimetype='application/javascript')

@app.route('/proctor.js')
def serve_proctor_js():
    """Direct root accessor for proctor.js library."""
    return send_from_directory('.', 'proctor.js', mimetype='application/javascript')

@app.route('/evidence_capture.js')
def serve_evidence_capture_js():
    """Direct root accessor for evidence_capture.js library."""
    return send_from_directory('.', 'evidence_capture.js', mimetype='application/javascript')

# --------------------------------------------------------------------
# 2. REST API Endpoints & JWT Authentication
# --------------------------------------------------------------------

@app.route('/api/auth/student/login', methods=['POST'])
def api_student_login():
    """
    POST /api/auth/student/login
    Authenticates student against students table using bcrypt and returns signed JWT.
    Body: { "student_id": "ST-1084", "exam_code": "CS401", "password": "demo123" }
    """
    data = request.get_json(force=True, silent=True) or {}
    student_id = (data.get('student_id') or '').strip()
    exam_code = (data.get('exam_code') or '').strip().upper()
    password = (data.get('password') or '').strip()

    if not student_id or not exam_code or not password:
        return jsonify({
            'status': 'ERROR',
            'error': 'Please fill in all required fields (Student ID, Exam Code, and Access PIN).'
        }), 400

    success, msg, student = db.verify_student_login(student_id, exam_code, password)
    if not success or not student:
        if "not found" in msg.lower() or "expired" in msg.lower():
            return jsonify({'status': 'ERROR', 'error': msg}), 404
        return jsonify({'status': 'ERROR', 'error': msg}), 401

    token_payload = {
        'id': student.get('id'),
        'student_id': student.get('student_id'),
        'name': student.get('name'),
        'exam_code': student.get('exam_code', exam_code),
        'role': 'student'
    }
    token = generate_jwt_token(token_payload)

    return jsonify({
        'status': 'SUCCESS',
        'token': token,
        'student': {
            'id': student.get('id'),
            'student_id': student.get('student_id'),
            'name': student.get('name'),
            'exam_code': student.get('exam_code', exam_code),
            'exam_title': student.get('exam_title', 'CS401: Distributed Systems & Architecture')
        },
        'expires_in': JWT_EXPIRY_SECONDS,
        'redirect': '/exam'
    }), 200

@app.route('/api/auth/instructor/login', methods=['POST'])
def api_instructor_login():
    """
    POST /api/auth/instructor/login
    Authenticates instructor against instructors table using bcrypt and returns signed JWT.
    Body: { "email": "sarah.jenkins@deepexam.edu", "password": "demo123" }
    """
    data = request.get_json(force=True, silent=True) or {}
    email = (data.get('email') or '').strip().lower()
    password = (data.get('password') or '').strip()

    if not email or not password:
        return jsonify({
            'status': 'ERROR',
            'error': 'Please enter both email and password.'
        }), 400

    success, msg, instructor = db.verify_instructor_login(email, password)
    if not success or not instructor:
        return jsonify({'status': 'ERROR', 'error': 'Invalid email or password.'}), 401

    token_payload = {
        'id': instructor.get('id'),
        'email': instructor.get('email'),
        'name': instructor.get('name'),
        'role': instructor.get('role', 'examiner'),
        'department': instructor.get('department', 'CS Dept'),
        'employee_id': instructor.get('employee_id', 'PROF-01')
    }
    token = generate_jwt_token(token_payload)

    return jsonify({
        'status': 'SUCCESS',
        'token': token,
        'instructor': {
            'id': instructor.get('id'),
            'name': instructor.get('name'),
            'role': instructor.get('role', 'examiner'),
            'department': instructor.get('department', 'CS Dept'),
            'employee_id': instructor.get('employee_id', 'PROF-01'),
            'email': instructor.get('email')
        },
        'expires_in': JWT_EXPIRY_SECONDS,
        'redirect': '/dashboard'
    }), 200

@app.route('/api/auth/logout', methods=['POST'])
def api_logout():
    """
    POST /api/auth/logout
    Invalidates the active JWT by adding it to the revocation blacklist.
    """
    token = extract_token_from_request()
    if token:
        db.revoke_token(token)
    return jsonify({'status': 'ok', 'message': 'Logged out successfully.'}), 200

@app.route('/api/auth/me', methods=['GET'])
@require_auth()
def api_get_me():
    """
    GET /api/auth/me
    Reads JWT from Authorization header and returns current authenticated user info.
    """
    user = getattr(request, 'user', None) or {}
    return jsonify({
        'status': 'SUCCESS',
        'user': user,
        'role': user.get('role', 'student')
    }), 200

@app.route('/api/auth/refresh', methods=['POST'])
def api_refresh_token():
    """
    POST /api/auth/refresh
    Refreshes an existing valid JWT token.
    """
    token = extract_token_from_request()
    if not token:
        return jsonify({'status': 'ERROR', 'error': 'Missing token for refresh.'}), 400

    payload = decode_jwt_token(token)
    if not payload:
        return jsonify({'status': 'ERROR', 'error': 'Cannot refresh invalid, expired, or revoked token.'}), 401

    db.revoke_token(token)
    new_payload = {k: v for k, v in payload.items() if k not in ['exp', 'iat', 'jti']}
    new_token = generate_jwt_token(new_payload)

    return jsonify({
        'status': 'SUCCESS',
        'token': new_token,
        'expires_in': JWT_EXPIRY_SECONDS
    }), 200

@app.route('/api/auth/login', methods=['POST'])
def api_login():
    """
    POST /api/auth/login
    Student authentication endpoint.
    Body: { "student_id": "ST-1084", "name": "Johnathan Doe" }
    """
    data = request.get_json(force=True, silent=True) or {}
    student_id = data.get('student_id') or data.get('identifier')
    name = data.get('name', 'Student Candidate')

    if not student_id:
        return jsonify({'error': 'student_id is required'}), 400

    user = db.authenticate_student(student_id, name)
    token = f"auth_token_{student_id}_{int(time.time())}"

    return jsonify({
        'status': 'SUCCESS',
        'message': 'Authentication successful.',
        'token': token,
        'user': user
    }), 200

@app.route('/api/exam/start', methods=['POST'])
def api_exam_start():
    """
    POST /api/exam/start
    Initializes a new proctoring exam session.
    Body: { "student_id": "ST-1084", "exam_code": "CS401" }
    """
    data = request.get_json(force=True, silent=True) or {}
    student_id = data.get('student_id', 'ST-1084')
    exam_code = data.get('exam_code', 'CS401')

    session_data = db.create_exam_session(student_id, exam_code)

    return jsonify({
        'status': 'SESSION_ACTIVE',
        'session_token': session_data['session_token'],
        'student_id': student_id,
        'exam_code': exam_code,
        'start_time': session_data['start_time'],
        'message': 'Exam session started. Real-time proctoring active.'
    }), 201

@app.route('/api/exam/submit', methods=['POST'])
def api_exam_submit():
    """
    POST /api/exam/submit
    Finalizes an exam session and records submission.
    """
    data = request.get_json(force=True, silent=True) or {}
    session_token = data.get('session_token') or data.get('session_id')
    student_id = data.get('student_id', 'ST-1084')
    integrity_score = data.get('integrity_score', 100.0)

    if session_token:
        db.complete_exam_session(session_token, integrity_score)
    else:
        sess = db.create_exam_session(student_id, data.get('exam_code', 'CS401'))
        db.complete_exam_session(sess['session_token'], integrity_score)
        session_token = sess['session_token']

    return jsonify({
        'status': 'SUCCESS',
        'message': 'Exam submitted and recorded successfully.',
        'session_token': session_token
    }), 200

@app.route('/api/violations/log', methods=['POST'])
def api_log_violation():
    """
    POST /api/violations/log
    Ingests multimodal proctoring events, decodes frame via OpenCV,
    computes SHAP feature attributions, and stores in SQLite.
    """
    data = request.get_json(force=True, silent=True) or {}
    session_token = data.get('session_token', 'sess_default')
    student_id = data.get('student_id', 'ST-1084')
    violation_type = data.get('violation_type', 'UNSPECIFIED_ANOMALY')
    confidence = float(data.get('confidence', 0.85))
    telemetry = data.get('telemetry', {})
    frame_b64 = data.get('frame_base64')

    # 1. Process Video Frame using OpenCV
    cv_img = img_proc.decode_base64_frame(frame_b64)
    snapshot_url = img_proc.save_evidence_snapshot(cv_img, session_token, violation_type)

    # 2. Compute Explainable AI (SHAP) Feature Attributions
    shap_percentages, anomaly_score, risk_level = xai.compute_shap_attributions(telemetry, violation_type)
    explanation = xai.generate_xai_explanation(violation_type, telemetry, shap_percentages)

    # 3. Store in SQLite Database
    db.log_proctoring_violation(
        session_token=session_token,
        student_id=student_id,
        violation_type=violation_type,
        confidence=confidence,
        risk_level=risk_level,
        raw_features=telemetry,
        shap_values=shap_percentages,
        explanation=explanation,
        snapshot_path=snapshot_url
    )

    return jsonify({
        'status': 'LOGGED',
        'violation_type': violation_type,
        'risk_level': risk_level,
        'anomaly_score': anomaly_score,
        'shap_attributions': shap_percentages,
        'explanation': explanation,
        'evidence_snapshot_url': snapshot_url
    }), 200

@app.route('/api/evidence/record', methods=['POST'])
@app.route('/api/evidence/upload', methods=['POST'])
def api_record_evidence():
    """
    POST /api/evidence/upload & POST /api/evidence/record
    Receives automated watermarked screenshot captures, saves image and 200x150 thumbnail,
    inserts record into evidence table, and links to alerts table for real-time instructor monitoring.
    Body: {session_id, student_id, event_type, timestamp, image_base64, risk_score, metadata}
    """
    data = request.get_json(force=True, silent=True) or {}
    student_id = data.get('student_id') or 'ST-1084'
    exam_id = data.get('exam_id') or 'CS401'
    session_id = data.get('session_id') or 'sess_default'
    event_type = data.get('event_type') or data.get('activity_type') or 'SUSPICIOUS_ACTIVITY'
    timestamp = data.get('timestamp') or time.strftime('%Y-%m-%d %H:%M:%S')
    image_b64 = data.get('image_base64') or data.get('full_image')
    risk_score_raw = data.get('risk_score', 85)
    
    try:
        risk_score = float(risk_score_raw)
    except (ValueError, TypeError):
        risk_score = 85.0

    metadata = data.get('metadata', {})
    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata)
        except Exception:
            metadata = {'raw': metadata}

    if not image_b64:
        return jsonify({'error': 'image_base64 (or full_image) data is required'}), 400

    # 1. Save Full-Res JPEG & 200x150 Thumbnail
    url, thumb_url = img_proc.save_captured_evidence(
        image_b64=image_b64,
        session_id=session_id,
        event_type=event_type,
        timestamp=timestamp
    )

    # 2. Insert row into 'evidence' table
    ev_id = db.insert_evidence_record(
        session_id=session_id,
        student_id=student_id,
        event_type=event_type,
        timestamp=timestamp,
        image_path=url,
        thumb_path=thumb_url,
        risk_score=risk_score,
        metadata=metadata
    )

    # 3. Determine severity and risk level
    severity = data.get('severity')
    if not severity:
        severity = 'HIGH' if risk_score >= 75 else ('MEDIUM' if risk_score >= 40 else 'LOW')
    severity = str(severity).upper()

    # 4. Insert into 'alerts' table (Foreign Key to evidence_id)
    event_title = event_type.replace('_', ' ').title()
    explanation = metadata.get('explanation') or f"Automated trigger: {event_title} detected with risk score of {int(risk_score)}%."
    alert_record = db.insert_alert_record(
        session_id=session_id,
        student_id=student_id,
        event_type=event_type,
        risk_score=risk_score,
        risk_level=severity,
        explanation=explanation,
        evidence_id=ev_id,
        timestamp=timestamp
    )

    # 5. Sync with suspicious_activities table for backward compatibility
    activity_record = db.log_suspicious_activity(
        student_id=student_id,
        exam_id=exam_id,
        session_id=session_id,
        activity_type=event_type,
        screenshot_path=url,
        thumbnail_path=thumb_url,
        severity=severity,
        metadata=metadata
    )

    return jsonify({
        'status': 'SUCCESS',
        'evidence_id': f"ev_{ev_id}",
        'id': ev_id,
        'url': url,
        'thumb_url': thumb_url,
        'risk_score': risk_score,
        'severity': severity,
        'alert': alert_record,
        'activity_id': activity_record.get('id')
    }), 200

@app.route('/api/alerts/live', methods=['GET'])
def api_get_live_alerts():
    """
    GET /api/alerts/live
    Retrieves real-time alerts stream with linked evidence screenshots and student names.
    """
    limit = request.args.get('limit', 50, type=int)
    alerts = db.get_live_alerts(limit=limit)
    return jsonify({
        'status': 'SUCCESS',
        'count': len(alerts),
        'alerts': alerts
    }), 200

@app.route('/api/alerts/<int:alert_id>/dismiss', methods=['POST'])
def api_dismiss_alert(alert_id):
    """
    POST /api/alerts/:id/dismiss
    Marks an alert as dismissed from the live feed.
    """
    db.dismiss_alert(alert_id)
    return jsonify({'status': 'SUCCESS', 'message': f'Alert #{alert_id} dismissed.'}), 200

@app.route('/api/alerts/<string:instructor_id>', methods=['GET'])
def api_get_instructor_alerts(instructor_id):
    """
    GET /api/alerts/<instructor_id>
    Retrieves live suspicious alerts for instructor review.
    """
    alerts = db.get_live_alerts(limit=50)
    return jsonify({
        'status': 'SUCCESS',
        'instructor_id': instructor_id,
        'count': len(alerts),
        'alerts': alerts
    }), 200

@app.route('/api/evidence/list', methods=['GET'])
def api_get_evidence_list():
    """
    GET /api/evidence/list
    Retrieves all suspicious activity evidence records with optional filtering.
    """
    exam_id = request.args.get('exam_id')
    student_id = request.args.get('student_id')
    status = request.args.get('status')
    severity = request.args.get('severity')

    activities = db.get_suspicious_activities(
        exam_id=exam_id,
        student_id=student_id,
        status=status,
        severity=severity
    )

    return jsonify({
        'status': 'SUCCESS',
        'count': len(activities),
        'activities': activities
    }), 200

@app.route('/api/evidence/<path:identifier>', methods=['GET'])
@require_auth(role='instructor')
def api_get_evidence_detail(identifier):
    """
    GET /api/evidence/:id or /api/evidence/:session_id
    Retrieves single evidence record or all evidence records for a session and logs audit access.
    Protected: Requires instructor role.
    """
    # 1. Check if identifier is an integer activity_id
    if identifier.isdigit():
        activity_id = int(identifier)
        item = db.get_suspicious_activity_by_id(activity_id)
        if not item:
            return jsonify({'error': f'Evidence record #{activity_id} not found'}), 404

        emp_id = getattr(request, 'user', {}).get('employee_id', 'PROF-01')
        db.log_evidence_access(admin_id=emp_id, evidence_id=activity_id, action='VIEW', ip_address=request.remote_addr)
        return jsonify({
            'status': 'SUCCESS',
            'activity': item,
            'evidence': [item]
        }), 200

    # 2. Check if identifier is a session_id in evidence table or suspicious_activities
    ev_list = db.get_evidence_by_session(identifier)
    if not ev_list:
        ev_list = db.get_suspicious_activities(status='ALL')
        ev_list = [e for e in ev_list if e.get('session_id') == identifier]

    return jsonify({
        'status': 'SUCCESS',
        'session_id': identifier,
        'count': len(ev_list),
        'evidence': ev_list
    }), 200

@app.route('/api/evidence/<int:activity_id>/review', methods=['POST'])
def api_review_evidence(activity_id):
    """
    POST /api/evidence/:id/review
    Updates review status and review notes.
    """
    data = request.get_json(force=True, silent=True) or {}
    review_status = data.get('review_status', 'REVIEWED').upper()
    review_notes = data.get('review_notes')

    valid_statuses = ['PENDING', 'REVIEWED', 'FLAGGED', 'DISMISSED']
    if review_status not in valid_statuses:
        return jsonify({'error': f"Invalid review_status. Must be one of {valid_statuses}"}), 400

    item = db.get_suspicious_activity_by_id(activity_id)
    if not item:
        return jsonify({'error': f'Evidence record #{activity_id} not found'}), 404

    db.update_activity_review_status(
        activity_id=activity_id,
        review_status=review_status,
        review_notes=review_notes,
        admin_id='INSTRUCTOR',
        ip_address=request.remote_addr
    )

    updated_item = db.get_suspicious_activity_by_id(activity_id)
    return jsonify({
        'status': 'SUCCESS',
        'message': f'Evidence #{activity_id} marked as {review_status}.',
        'activity': updated_item
    }), 200

@app.route('/api/evidence/<int:activity_id>', methods=['DELETE'])
def api_delete_evidence(activity_id):
    """
    DELETE /api/evidence/:id
    Deletes evidence under data retention & deletion policies with audit log.
    """
    success = db.delete_suspicious_activity(activity_id=activity_id, admin_id='INSTRUCTOR', ip_address=request.remote_addr)
    if not success:
        return jsonify({'error': f'Evidence record #{activity_id} not found'}), 404

    return jsonify({
        'status': 'SUCCESS',
        'message': f'Evidence #{activity_id} deleted successfully under retention policy.'
    }), 200

@app.route('/api/evidence/audit', methods=['GET'])
def api_get_evidence_audit():
    """
    GET /api/evidence/audit
    Retrieves evidence access audit trail.
    """
    evidence_id = request.args.get('evidence_id', type=int)
    logs = db.get_evidence_audit_logs(evidence_id=evidence_id)
    return jsonify({
        'status': 'SUCCESS',
        'count': len(logs),
        'audit_logs': logs
    }), 200

@app.route('/api/reports/<student_id>', methods=['GET'])
def api_get_report(student_id):
    """
    GET /api/reports/:studentId
    Retrieves the complete explainable exam report and SHAP timeline for a student.
    """
    report = db.get_student_report_data(student_id)
    if not report:
        return jsonify({'error': f'No report found for student {student_id}'}), 404

    return jsonify({
        'status': 'SUCCESS',
        'report': report
    }), 200

@app.route('/api/reports/<student_id>/pdf', methods=['GET'])
def api_download_pdf_report(student_id):
    """
    GET /api/reports/:studentId/pdf
    Generates and downloads a forensic PDF report using fpdf2.
    """
    report = db.get_student_report_data(student_id)
    if not report:
        return jsonify({'error': f'No report found for student {student_id}'}), 404

    pdf_filename = f"DeepExam_Forensic_Report_{student_id}.pdf"
    pdf_path = os.path.join(REPORTS_DIR, pdf_filename)
    
    pdf_gen.create_forensic_pdf(report, pdf_path)
    return send_file(pdf_path, as_attachment=True, download_name=pdf_filename)

@app.route('/api/sessions/active', methods=['GET'])
def api_get_active_sessions():
    """
    GET /api/sessions/active
    Retrieves list of all monitored student sessions for instructor dashboard.
    """
    sessions = db.get_all_active_sessions()
    return jsonify({
        'status': 'SUCCESS',
        'count': len(sessions),
        'sessions': sessions
    }), 200

@app.route('/api/admin/metrics', methods=['GET'])
def api_admin_metrics():
    """
    GET /api/admin/metrics
    Metrics endpoint for administrative stats.
    """
    stats = db.get_admin_dashboard_metrics()
    return jsonify({
        'status': 'SUCCESS',
        'metrics': stats
    }), 200

# --------------------------------------------------------------------
# Server Entrypoint
# --------------------------------------------------------------------
if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    print(f"\n=======================================================")
    print(f"  DeepExam Multimodal AI Proctoring Server Started")
    print(f"  Student Exam:       http://127.0.0.1:{port}/")
    print(f"  Exam Workspace:     http://127.0.0.1:{port}/exam")
    print(f"  Instructor Triage:  http://127.0.0.1:{port}/dashboard")
    print(f"=======================================================\n")
    app.run(host='0.0.0.0', port=port, debug=False)