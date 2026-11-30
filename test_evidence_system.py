"""
DeepExam Evidence Capture & Proctoring Adjudication Test Suite
Tests suspicious activity detection, base64 screenshot evidence capture,
metadata serialization, instructor review/adjudication, and security audit trail.
"""

import unittest
import os
import json
import base64
import numpy as np
import cv2

import database as db
import image_processor as img_proc
from app import app


def create_dummy_base64_image(width=320, height=240, color=(100, 150, 200)):
    img = np.zeros((height, width, 3), dtype=np.uint8)
    img[:] = color
    cv2.putText(img, "TEST EVIDENCE FRAME", (20, height // 2),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    _, buffer = cv2.imencode('.jpg', img)
    b64_str = base64.b64encode(buffer).decode('utf-8')
    return f"data:image/jpeg;base64,{b64_str}"


class TestEvidenceSystem(unittest.TestCase):

    def setUp(self):
        app.config['TESTING'] = True
        self.client = app.test_client()
        db.init_db()
        login_res = self.client.post('/api/auth/instructor/login', json={
            "email": "sarah.jenkins@deepexam.edu",
            "password": "demo123"
        })
        token = login_res.get_json()['token']
        self.auth_headers = {'Authorization': f'Bearer {token}'}

    def test_db_suspicious_activities_crud(self):
        meta = {
            'risk_score': 85.5,
            'blur_count': 3,
            'fullscreen_exits': 2,
            'details': 'Student switched to external browser window'
        }
        record = db.log_suspicious_activity(
            student_id='ST-1084',
            exam_id='CS401',
            session_id='test_sess_001',
            activity_type='TAB_SWITCH',
            screenshot_path='/static/evidence/test_snap.jpg',
            thumbnail_path='/static/evidence/test_thumb.jpg',
            severity='HIGH',
            metadata=meta
        )
        
        self.assertIsNotNone(record)
        self.assertIsNotNone(record['id'])
        activity_id = record['id']
        
        # 2. Retrieve by ID
        item = db.get_suspicious_activity_by_id(activity_id)
        self.assertIsNotNone(item)
        self.assertEqual(item['student_id'], 'ST-1084')
        self.assertEqual(item['activity_type'], 'TAB_SWITCH')
        self.assertEqual(item['severity'], 'HIGH')
        self.assertEqual(item['review_status'], 'PENDING')
        self.assertEqual(item['metadata']['risk_score'], 85.5)
        
        # 3. Update review status
        db.update_activity_review_status(
            activity_id=activity_id,
            review_status='FLAGGED',
            review_notes='Confirmed intentional tab switch during exam.',
            admin_id='PROF-01',
            ip_address='127.0.0.1'
        )
        
        updated_item = db.get_suspicious_activity_by_id(activity_id)
        self.assertEqual(updated_item['review_status'], 'FLAGGED')
        self.assertIn('Confirmed intentional', updated_item['review_notes'])
        
        # 4. Check audit logs
        audit_logs = db.get_evidence_audit_logs(evidence_id=activity_id)
        self.assertGreaterEqual(len(audit_logs), 1)
        self.assertTrue(audit_logs[0]['action'].startswith('STATUS_UPDATE') or audit_logs[0]['action'] == 'REVIEW')
        self.assertEqual(audit_logs[0]['admin_id'], 'PROF-01')
        
        # 5. Filter queries
        high_items = db.get_suspicious_activities(severity='HIGH')
        self.assertTrue(any(i['id'] == activity_id for i in high_items))
        
        flagged_items = db.get_suspicious_activities(status='FLAGGED')
        self.assertTrue(any(i['id'] == activity_id for i in flagged_items))

    def test_api_evidence_record_and_list(self):
        full_b64 = create_dummy_base64_image(400, 300, (40, 40, 180))
        thumb_b64 = create_dummy_base64_image(200, 150, (40, 40, 180))
        
        payload = {
            'student_id': 'ST-1092',
            'exam_id': 'CS401',
            'session_id': 'sess_test_1092',
            'activity_type': 'MULTIPLE_FACES',
            'full_image': full_b64,
            'thumbnail': thumb_b64,
            'severity': 'HIGH',
            'metadata': {
                'risk_score': 88.0,
                'face_count': 2,
                'confidence': 0.92
            }
        }
        
        # POST /api/evidence/record
        res = self.client.post('/api/evidence/record',
                               data=json.dumps(payload),
                               content_type='application/json')
        self.assertIn(res.status_code, [200, 201])
        data = json.loads(res.data)
        self.assertEqual(data['status'], 'SUCCESS')
        self.assertIn('activity_id', data)
        activity_id = data['activity_id']
        self.assertEqual(data['severity'], 'HIGH')
        
        # GET /api/evidence/list
        res_list = self.client.get('/api/evidence/list')
        self.assertEqual(res_list.status_code, 200)
        list_data = json.loads(res_list.data)
        self.assertEqual(list_data['status'], 'SUCCESS')
        self.assertGreaterEqual(list_data['count'], 1)
        
        # GET /api/evidence/<id> (Detail + Audit view)
        res_detail = self.client.get(f'/api/evidence/{activity_id}', headers=self.auth_headers)
        self.assertEqual(res_detail.status_code, 200)
        detail_data = json.loads(res_detail.data)
        self.assertEqual(detail_data['activity']['student_id'], 'ST-1092')
        self.assertEqual(detail_data['activity']['activity_type'], 'MULTIPLE_FACES')
        
        # POST /api/evidence/<id>/review
        review_payload = {
            'review_status': 'REVIEWED',
            'review_notes': 'Verified transient background person; candidate warned.'
        }
        res_review = self.client.post(f'/api/evidence/{activity_id}/review',
                                      data=json.dumps(review_payload),
                                      content_type='application/json')
        self.assertEqual(res_review.status_code, 200)
        review_data = json.loads(res_review.data)
        self.assertEqual(review_data['activity']['review_status'], 'REVIEWED')
        
        # GET /api/evidence/audit
        res_audit = self.client.get('/api/evidence/audit')
        self.assertEqual(res_audit.status_code, 200)
        audit_data = json.loads(res_audit.data)
        self.assertGreaterEqual(audit_data['count'], 1)

    def test_api_evidence_delete_and_retention(self):
        full_b64 = create_dummy_base64_image(300, 200, (60, 120, 60))
        payload = {
            'student_id': 'ST-1055',
            'exam_id': 'CS401',
            'session_id': 'sess_del_test',
            'activity_type': 'FACE_ABSENT',
            'full_image': full_b64,
            'severity': 'LOW',
            'metadata': { 'duration_seconds': 4.2 }
        }
        
        # Record
        res = self.client.post('/api/evidence/record',
                               data=json.dumps(payload),
                               content_type='application/json')
        self.assertIn(res.status_code, [200, 201])
        activity_id = json.loads(res.data)['activity_id']
        
        # Delete
        res_del = self.client.delete(f'/api/evidence/{activity_id}')
        self.assertEqual(res_del.status_code, 200)
        
        # Verify deleted
        res_get = self.client.get(f'/api/evidence/{activity_id}', headers=self.auth_headers)
        self.assertEqual(res_get.status_code, 404)
        
        # Verify deletion is logged in audit trail
        audit_logs = db.get_evidence_audit_logs()
        del_logs = [l for l in audit_logs if l['evidence_id'] == activity_id and l['action'] == 'DELETE']
        self.assertGreaterEqual(len(del_logs), 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
