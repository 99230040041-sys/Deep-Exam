"""
DeepExam Backend Unit & Integration Tests
Verifies SQLite database operations, OpenCV image decoding, SHAP XAI engine,
PDF generation, and Flask REST API endpoints using standard unittest.
"""

import unittest
import os
import json
import base64
import numpy as np
import cv2
import tempfile

import database as db
import xai_engine as xai
import image_processor as img_proc
import pdf_generator as pdf_gen
from app import app

class TestDeepExamBackendSuite(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        db.init_db()
        app.config['TESTING'] = True
        cls.client = app.test_client()

    def test_database_init_and_auth(self):
        user = db.authenticate_student('ST-1084')
        self.assertIsNotNone(user)
        self.assertEqual(user['name'], 'Johnathan Doe')
        self.assertEqual(user['role'], 'student')

    def test_session_lifecycle(self):
        session = db.create_exam_session('ST-1055', 'CS401')
        self.assertIsNotNone(session)
        self.assertEqual(session['student_id'], 'ST-1055')
        self.assertEqual(session['status'], 'ACTIVE')
        self.assertEqual(session['integrity_score'], 100.0)

    def test_xai_shap_attributions(self):
        telemetry = {
            'phone_detected': 0.94,
            'gaze_deviation': 42.0,
            'audio_speech_db': -40.0,
            'head_yaw_pitch': 28.0
        }
        shap_pcts, score, risk = xai.compute_shap_attributions(telemetry, 'PHONE_AND_GAZE')
        self.assertEqual(risk, 'HIGH')
        self.assertGreaterEqual(score, 0.70)
        self.assertIn('phone_detected', shap_pcts)
        self.assertGreater(shap_pcts['phone_detected'], 20.0)

        explanation = xai.generate_xai_explanation('PHONE_AND_GAZE', telemetry, shap_pcts)
        self.assertGreater(len(explanation), 20)
        self.assertIn('SHAP XAI', explanation)

    def test_opencv_image_decoding_and_snapshot(self):
        test_img = np.zeros((200, 200, 3), dtype=np.uint8)
        test_img[:] = (100, 150, 200)

        _, buffer = cv2.imencode('.jpg', test_img)
        b64_str = base64.b64encode(buffer).decode('utf-8')

        decoded = img_proc.decode_base64_frame(b64_str)
        self.assertIsNotNone(decoded)
        self.assertEqual(decoded.shape, (200, 200, 3))

        snapshot_path = img_proc.save_evidence_snapshot(decoded, 'sess_test', 'PHONE_DETECTED', bbox=[20, 20, 50, 50])
        self.assertTrue(snapshot_path.startswith('/static/evidence/'))

    def test_pdf_report_generation(self):
        with tempfile.TemporaryDirectory() as tmp_path:
            report_data = {
                'student': {'name': 'Test Student', 'student_id': 'ST-9999'},
                'session': {'exam_code': 'CS401', 'status': 'FLAGGED'},
                'integrity_score': 62.0,
                'risk_level': 'HIGH',
                'violations': [
                    {
                        'violation_type': 'Unauthorized Device',
                        'risk_level': 'HIGH',
                        'confidence': 0.94,
                        'timestamp': '2026-08-29 11:32:15',
                        'shap_values': {'phone_detected': 54.0, 'gaze_deviation': 32.0},
                        'explanation': 'Smartphone detected in lower frame quadrant.'
                    }
                ]
            }
            out_pdf = os.path.join(tmp_path, 'test_report.pdf')
            pdf_gen.create_forensic_pdf(report_data, out_pdf)
            self.assertTrue(os.path.exists(out_pdf))
            self.assertGreater(os.path.getsize(out_pdf), 1000)

    def test_api_endpoints(self):
        # 1. Login
        res = self.client.post('/api/auth/login', json={'student_id': 'ST-1084'})
        self.assertEqual(res.status_code, 200)
        data = json.loads(res.data)
        self.assertEqual(data['status'], 'SUCCESS')

        # 2. Start Exam
        res = self.client.post('/api/exam/start', json={'student_id': 'ST-1084', 'exam_code': 'CS401'})
        self.assertEqual(res.status_code, 201)
        sess_data = json.loads(res.data)
        token = sess_data['session_token']
        self.assertTrue(token.startswith('sess_'))

        # 3. Log Violation
        res = self.client.post('/api/violations/log', json={
            'session_token': token,
            'student_id': 'ST-1084',
            'violation_type': 'lookingAwayAndTalking',
            'confidence': 0.91,
            'telemetry': {'gaze_deviation': 34.0, 'audio_speech_db': -42.0}
        })
        self.assertEqual(res.status_code, 200)
        viol_res = json.loads(res.data)
        self.assertEqual(viol_res['status'], 'LOGGED')
        self.assertIn('shap_attributions', viol_res)

        # 4. Get Report
        res = self.client.get('/api/reports/ST-1084')
        self.assertEqual(res.status_code, 200)
        rep = json.loads(res.data)
        self.assertEqual(rep['report']['student']['student_id'], 'ST-1084')

        # 5. Active Sessions
        res = self.client.get('/api/sessions/active')
        self.assertEqual(res.status_code, 200)
        sessions_list = json.loads(res.data)
        self.assertGreater(sessions_list['count'], 0)

if __name__ == '__main__':
    unittest.main()
