"""
DeepExam Authentication & Automatic Screenshot Capture Validation Suite (test_auth_and_capture.py)

Validates:
1. Student login success & JWT generation
2. Student login failure on wrong credentials
3. Instructor login success & role attribution
4. Route protection without token (401 Unauthorized)
5. Route protection with valid instructor token (200 OK)
6. Role-based restriction: student token accessing evidence (403 Forbidden)
7. Automatic screenshot upload, disk persistence & 200x150 thumbnail generation
8. Automatic evidence linking to alerts feed for instructor triage
"""

import unittest
import json
import os
import time
import base64
import numpy as np
import cv2

# Import application components
from app import app
import database as db
import image_processor as img_proc

class TestAuthAndCaptureFlow(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        db.init_db()
        app.config['TESTING'] = True
        cls.client = app.test_client()

        # Create a synthetic mock JPEG base64 image (640x480)
        sample_img = np.zeros((480, 640, 3), dtype=np.uint8)
        sample_img[:] = (20, 24, 38)
        cv2.putText(sample_img, "DEEPEXAM CAPTURE VALIDATION", (40, 80), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (239, 68, 68), 2)
        _, buffer = cv2.imencode('.jpg', sample_img, [cv2.IMWRITE_JPEG_QUALITY, 75])
        cls.mock_jpeg_b64 = f"data:image/jpeg;base64,{base64.b64encode(buffer).decode('utf-8')}"

        # Shared session ID for testing
        cls.test_session_id = f"sess_auth_capture_{int(time.time())}"

    def test_student_login_success(self):
        """1. POST /api/auth/student/login with valid credentials returns 200, JWT token, and student name."""
        payload = {
            "student_id": "ST-1084",
            "exam_code": "CS401",
            "password": "demo123"
        }
        res = self.client.post('/api/auth/student/login', json=payload)
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data.get('status'), 'SUCCESS')
        self.assertIn('token', data)
        self.assertTrue(len(data['token']) > 20)
        self.assertIn('student', data)
        self.assertEqual(data['student']['name'], 'Johnathan Doe')
        self.assertEqual(data['student']['student_id'], 'ST-1084')

    def test_student_login_wrong_password(self):
        """2. POST /api/auth/student/login with invalid password returns 401 Unauthorized."""
        payload = {
            "student_id": "ST-1084",
            "exam_code": "CS401",
            "password": "wrong_password_123"
        }
        res = self.client.post('/api/auth/student/login', json=payload)
        self.assertEqual(res.status_code, 401)
        data = res.get_json()
        self.assertEqual(data.get('status'), 'ERROR')
        self.assertIn('error', data)

    def test_instructor_login_success(self):
        """3. POST /api/auth/instructor/login with valid credentials returns 200 and instructor.role == 'examiner'."""
        payload = {
            "email": "sarah.jenkins@deepexam.edu",
            "password": "demo123"
        }
        res = self.client.post('/api/auth/instructor/login', json=payload)
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data.get('status'), 'SUCCESS')
        self.assertIn('token', data)
        self.assertIn('instructor', data)
        self.assertEqual(data['instructor']['role'], 'examiner')
        self.assertEqual(data['instructor']['name'], 'Prof. Sarah Jenkins')

    def test_protected_route_without_token(self):
        """4. GET /api/evidence/<session_id> without Authorization header returns 401 Unauthorized."""
        res = self.client.get(f'/api/evidence/{self.test_session_id}')
        self.assertEqual(res.status_code, 401)
        data = res.get_json()
        self.assertEqual(data.get('status'), 'ERROR')

    def test_protected_route_with_valid_token(self):
        """5. Login as instructor, use token on GET /api/evidence/<session_id> returns 200 OK."""
        # 1. Login as instructor to acquire valid JWT
        login_res = self.client.post('/api/auth/instructor/login', json={
            "email": "sarah.jenkins@deepexam.edu",
            "password": "demo123"
        })
        self.assertEqual(login_res.status_code, 200)
        inst_token = login_res.get_json()['token']

        # 2. Access protected evidence route with Authorization header
        headers = {'Authorization': f'Bearer {inst_token}'}
        res = self.client.get(f'/api/evidence/{self.test_session_id}', headers=headers)
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data.get('status'), 'SUCCESS')
        self.assertIn('evidence', data)

    def test_role_restriction(self):
        """6. Login as student, use student token to access /api/evidence/<session_id> returns 403 Forbidden."""
        # 1. Login as student to acquire student JWT
        login_res = self.client.post('/api/auth/student/login', json={
            "student_id": "ST-1084",
            "exam_code": "CS401",
            "password": "demo123"
        })
        self.assertEqual(login_res.status_code, 200)
        student_token = login_res.get_json()['token']

        # 2. Student attempts to access instructor-only evidence endpoint
        headers = {'Authorization': f'Bearer {student_token}'}
        res = self.client.get(f'/api/evidence/{self.test_session_id}', headers=headers)
        self.assertEqual(res.status_code, 403)
        data = res.get_json()
        self.assertEqual(data.get('status'), 'ERROR')
        self.assertIn('Forbidden', data.get('error', ''))

    def test_screenshot_upload(self):
        """7. POST /api/evidence/upload saves image & 200x150 thumbnail to disk and creates DB record."""
        session_id = f"sess_upload_{int(time.time())}"
        ts = "2026-10-04 21:15:30"
        payload = {
            "session_id": session_id,
            "student_id": "ST-1084",
            "event_type": "phone_detected",
            "timestamp": ts,
            "image_base64": self.mock_jpeg_b64,
            "risk_score": 91.0,
            "metadata": {"trigger": "phone_detected", "confidence": 0.94}
        }

        res = self.client.post('/api/evidence/upload', json=payload)
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data.get('status'), 'SUCCESS')
        self.assertIn('evidence_id', data)
        self.assertIn('url', data)
        self.assertIn('thumb_url', data)

        # Verify disk file persistence
        base_dir = os.path.dirname(__file__)
        img_disk_path = os.path.join(base_dir, data['url'].lstrip('/'))
        thumb_disk_path = os.path.join(base_dir, data['thumb_url'].lstrip('/'))

        self.assertTrue(os.path.exists(img_disk_path), f"Full image missing on disk: {img_disk_path}")
        self.assertTrue(os.path.exists(thumb_disk_path), f"Thumbnail missing on disk: {thumb_disk_path}")

        # Verify thumbnail dimensions (200x150)
        thumb_img = cv2.imread(thumb_disk_path)
        self.assertIsNotNone(thumb_img)
        h, w, _ = thumb_img.shape
        self.assertEqual(w, 200)
        self.assertEqual(h, 150)

        # Verify DB row created
        db_rows = db.get_evidence_by_session(session_id)
        self.assertGreaterEqual(len(db_rows), 1)
        self.assertEqual(db_rows[0]['event_type'], 'phone_detected')
        self.assertEqual(db_rows[0]['student_id'], 'ST-1084')
        self.assertEqual(db_rows[0]['risk_score'], 91.0)

    def test_evidence_appears_in_alerts(self):
        """8. Upload evidence and GET /api/alerts/<instructor_id> confirms alert present with linked evidence_id."""
        session_id = f"sess_alert_link_{int(time.time())}"
        ts = "2026-10-04 21:18:45"
        payload = {
            "session_id": session_id,
            "student_id": "ST-1092",
            "event_type": "phone_detected",
            "timestamp": ts,
            "image_base64": self.mock_jpeg_b64,
            "risk_score": 91.0,
            "metadata": {"trigger": "phone_detected"}
        }

        # 1. Upload evidence
        upload_res = self.client.post('/api/evidence/upload', json=payload)
        self.assertEqual(upload_res.status_code, 200)
        upload_data = upload_res.get_json()
        new_alert = upload_data.get('alert')
        self.assertIsNotNone(new_alert)
        ev_id = new_alert['evidence_id']
        self.assertIsNotNone(ev_id)

        # 2. Fetch instructor alerts stream via GET /api/alerts/<instructor_id>
        instructor_id = "PROF-01"
        alerts_res = self.client.get(f'/api/alerts/{instructor_id}')
        self.assertEqual(alerts_res.status_code, 200)
        alerts_data = alerts_res.get_json()
        self.assertEqual(alerts_data.get('status'), 'SUCCESS')
        self.assertIn('alerts', alerts_data)

        # 3. Assert the new alert is present with linked evidence_id
        matched_alerts = [a for a in alerts_data['alerts'] if a.get('evidence_id') == ev_id]
        self.assertGreaterEqual(len(matched_alerts), 1)
        alert_record = matched_alerts[0]
        self.assertEqual(alert_record['student_id'], 'ST-1092')
        self.assertEqual(alert_record['event_type'], 'phone_detected')
        self.assertIn(alert_record['risk_level'], ['HIGH', 'high'])
        self.assertIn('image_path', alert_record)

if __name__ == '__main__':
    unittest.main()
