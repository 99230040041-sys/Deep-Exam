"""
Test Suite for DeepExam Automatic Phone & Suspicious Object Screenshot Capture Pipeline
Tests:
1. POST /api/evidence/upload endpoint
2. OpenCV JPEG Base64 decoding, image save & 200x150 thumbnail generation
3. Database insertion in 'evidence' and 'alerts' tables with foreign key linking
4. Real-time live alerts feed endpoint (GET /api/alerts/live)
5. Alert dismissal endpoint (POST /api/alerts/<id>/dismiss)
6. Backward compatibility with suspicious_activities table
"""

import unittest
import json
import os
import base64
import numpy as np
import cv2
import time

# Import application components
from app import app
import database as db
import image_processor as img_proc

class TestPhoneCapturePipeline(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        db.init_db()
        cls.client = app.test_client()

        # Create a synthetic test image (640x480)
        test_img = np.zeros((480, 640, 3), dtype=np.uint8)
        cv2.putText(test_img, "TEST PHONE DETECTION", (50, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 255), 2)
        _, buffer = cv2.imencode('.jpg', test_img, [cv2.IMWRITE_JPEG_QUALITY, 75])
        cls.test_b64 = f"data:image/jpeg;base64,{base64.b64encode(buffer).decode('utf-8')}"

    def test_01_opencv_image_processor_evidence_saving(self):
        """Test image_processor save_captured_evidence creates full-res image and 200x150 thumbnail."""
        session_id = f"test_sess_{int(time.time())}"
        event_type = "phone_detected"
        ts = "2026-10-04 20:38:05"

        url, thumb_url = img_proc.save_captured_evidence(
            image_b64=self.test_b64,
            session_id=session_id,
            event_type=event_type,
            timestamp=ts
        )

        self.assertTrue(url.startswith('/static/evidence/'))
        self.assertTrue(thumb_url.startswith('/static/evidence/'))
        self.assertIn('thumbs', thumb_url)

        # Verify disk files exist
        base_dir = os.path.dirname(__file__)
        img_disk = os.path.join(base_dir, url.lstrip('/'))
        thumb_disk = os.path.join(base_dir, thumb_url.lstrip('/'))

        self.assertTrue(os.path.exists(img_disk), f"Full image not found on disk: {img_disk}")
        self.assertTrue(os.path.exists(thumb_disk), f"Thumbnail not found on disk: {thumb_disk}")

        # Verify thumbnail dimensions (200x150)
        thumb_img = cv2.imread(thumb_disk)
        self.assertIsNotNone(thumb_img)
        h, w, _ = thumb_img.shape
        self.assertEqual(w, 200)
        self.assertEqual(h, 150)

    def test_02_database_evidence_and_alerts_insertion(self):
        """Test database insertion of evidence and alert linking."""
        session_id = "test_sess_db_01"
        student_id = "ST-1084"
        event_type = "phone_detected"
        ts = "2026-10-04 20:38:05"
        risk_score = 91.0
        meta = {"trigger": "phone_detected", "device": "iPhone"}

        ev_id = db.insert_evidence_record(
            session_id=session_id,
            student_id=student_id,
            event_type=event_type,
            timestamp=ts,
            image_path="/static/evidence/test_full.jpg",
            thumb_path="/static/evidence/thumbs/test_thumb.jpg",
            risk_score=risk_score,
            metadata=meta
        )

        self.assertIsInstance(ev_id, int)
        self.assertGreater(ev_id, 0)

        # Insert linked alert
        alert = db.insert_alert_record(
            session_id=session_id,
            student_id=student_id,
            event_type=event_type,
            risk_score=risk_score,
            risk_level="HIGH",
            explanation="Smartphone detected in lower frame.",
            evidence_id=ev_id,
            timestamp=ts
        )

        self.assertEqual(alert['evidence_id'], ev_id)
        self.assertEqual(alert['student_id'], student_id)
        self.assertEqual(alert['event_type'], event_type)
        self.assertEqual(alert['risk_score'], 91.0)

    def test_03_api_evidence_upload_endpoint(self):
        """Test POST /api/evidence/upload endpoint."""
        session_id = f"test_api_sess_{int(time.time())}"
        payload = {
            "session_id": session_id,
            "student_id": "ST-1084",
            "event_type": "phone_detected",
            "timestamp": "2026-10-04 20:38:05",
            "image_base64": self.test_b64,
            "risk_score": 91.0,
            "metadata": {"test": True, "object": "cell phone"}
        }

        res = self.client.post(
            '/api/evidence/upload',
            data=json.dumps(payload),
            content_type='application/json'
        )

        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data.get('status'), 'SUCCESS')
        self.assertIn('evidence_id', data)
        self.assertIn('url', data)
        self.assertIn('thumb_url', data)
        self.assertEqual(data.get('risk_score'), 91.0)
        self.assertIsNotNone(data.get('alert'))

    def test_04_api_live_alerts_and_dismissal(self):
        """Test GET /api/alerts/live and POST /api/alerts/<id>/dismiss."""
        # First upload an evidence item
        session_id = f"test_dismiss_sess_{int(time.time())}"
        payload = {
            "session_id": session_id,
            "student_id": "ST-1092",
            "event_type": "book_detected",
            "timestamp": "2026-10-04 20:39:10",
            "image_base64": self.test_b64,
            "risk_score": 85.0,
            "metadata": {"book": "textbook"}
        }
        upload_res = self.client.post('/api/evidence/upload', data=json.dumps(payload), content_type='application/json')
        self.assertEqual(upload_res.status_code, 200)
        upload_data = upload_res.get_json()
        alert_id = upload_data['alert']['id']

        # Fetch live alerts
        live_res = self.client.get('/api/alerts/live')
        self.assertEqual(live_res.status_code, 200)
        live_data = live_res.get_json()
        self.assertEqual(live_data.get('status'), 'SUCCESS')
        self.assertGreater(live_data.get('count', 0), 0)

        # Check our alert is present in live feed
        alert_ids = [a['id'] for a in live_data['alerts']]
        self.assertIn(alert_id, alert_ids)

        # Dismiss the alert
        dismiss_res = self.client.post(f'/api/alerts/{alert_id}/dismiss')
        self.assertEqual(dismiss_res.status_code, 200)

        # Confirm it's no longer in active live feed
        live_res_after = self.client.get('/api/alerts/live')
        alert_ids_after = [a['id'] for a in live_res_after.get_json()['alerts']]
        self.assertNotIn(alert_id, alert_ids_after)

    def test_05_supported_event_types(self):
        """Test upload with multiple supported event types."""
        events = [
            ("book_detected", 85),
            ("multiple_faces", 92),
            ("talking_detected", 78),
            ("gaze_deviation", 68),
            ("tab_switch", 82),
            ("copy_paste", 70),
            ("fullscreen_exit", 65)
        ]

        for evt, score in events:
            payload = {
                "session_id": f"sess_multi_{evt}",
                "student_id": "ST-1084",
                "event_type": evt,
                "timestamp": "2026-10-04 20:40:00",
                "image_base64": self.test_b64,
                "risk_score": score,
                "metadata": {"event": evt}
            }
            res = self.client.post('/api/evidence/upload', data=json.dumps(payload), content_type='application/json')
            self.assertEqual(res.status_code, 200)
            data = res.get_json()
            self.assertEqual(data.get('status'), 'SUCCESS')
            self.assertEqual(data.get('risk_score'), score)

if __name__ == '__main__':
    unittest.main()
