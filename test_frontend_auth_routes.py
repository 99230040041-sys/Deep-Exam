"""
DeepExam Authentication & Route Protection System Tests
Tests student/instructor JWT auth, token revocation blacklist,
refresh endpoint, role validation, and static auth.js assets.
"""

import unittest
import json
import time
from app import app, generate_jwt_token, decode_jwt_token
import database as db

class DeepExamAuthRouteProtectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db()
        cls.client = app.test_client()

    def test_01_static_and_page_routes_exist(self):
        """Test that all required page routes and static JS helper routes return HTTP 200."""
        routes = [
            '/',
            '/student/login',
            '/instructor/login',
            '/exam',
            '/dashboard',
            '/dashboard/active-sessions',
            '/auth.js',
            '/static/js/auth.js',
            '/proctor.js',
            '/evidence_capture.js'
        ]
        for route in routes:
            res = self.client.get(route)
            self.assertEqual(res.status_code, 200, f"Route {route} failed with status {res.status_code}")
            if route.endswith('.js'):
                self.assertIn('application/javascript', res.headers.get('Content-Type', ''))

    def test_02_student_login_success_and_jwt(self):
        """Test valid student login credentials return signed JWT and metadata."""
        res = self.client.post('/api/auth/student/login', json={
            'student_id': 'ST-1084',
            'exam_code': 'CS401',
            'password': 'demo123'
        })
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data['status'], 'SUCCESS')
        self.assertIn('token', data)
        self.assertEqual(data['student']['student_id'], 'ST-1084')
        self.assertEqual(data['redirect'], '/exam')

        # Verify decoded token contents
        payload = decode_jwt_token(data['token'])
        self.assertIsNotNone(payload)
        self.assertEqual(payload['student_id'], 'ST-1084')
        self.assertEqual(payload['role'], 'student')

    def test_03_student_login_invalid_credentials(self):
        """Test invalid credentials reject with proper status codes."""
        # Wrong password
        res = self.client.post('/api/auth/student/login', json={
            'student_id': 'ST-1084',
            'exam_code': 'CS401',
            'password': 'wrongpassword'
        })
        self.assertEqual(res.status_code, 401)

        # Invalid exam code
        res = self.client.post('/api/auth/student/login', json={
            'student_id': 'ST-1084',
            'exam_code': 'INVALID999',
            'password': 'demo123'
        })
        self.assertEqual(res.status_code, 404)

        # Missing fields
        res = self.client.post('/api/auth/student/login', json={
            'student_id': '',
            'exam_code': 'CS401',
            'password': 'demo123'
        })
        self.assertEqual(res.status_code, 400)

    def test_04_instructor_login_success_and_jwt(self):
        """Test instructor login returns token and role."""
        res = self.client.post('/api/auth/instructor/login', json={
            'email': 'sarah.jenkins@deepexam.edu',
            'password': 'demo123'
        })
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data['status'], 'SUCCESS')
        self.assertIn('token', data)
        self.assertEqual(data['instructor']['role'], 'examiner')
        self.assertEqual(data['redirect'], '/dashboard')

        payload = decode_jwt_token(data['token'])
        self.assertIsNotNone(payload)
        self.assertEqual(payload['role'], 'examiner')

    def test_05_auth_me_endpoint(self):
        """Test GET /api/auth/me returns current user."""
        token = generate_jwt_token({'student_id': 'ST-1084', 'name': 'Johnathan Doe', 'role': 'student'})
        res = self.client.get('/api/auth/me', headers={'Authorization': f'Bearer {token}'})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data['status'], 'SUCCESS')
        self.assertEqual(data['user']['student_id'], 'ST-1084')

        # Test unauthorized request
        res_unauth = self.client.get('/api/auth/me')
        self.assertEqual(res_unauth.status_code, 401)

    def test_06_token_refresh(self):
        """Test POST /api/auth/refresh returns new valid token."""
        token = generate_jwt_token({'student_id': 'ST-1084', 'name': 'Johnathan Doe', 'role': 'student'})
        res = self.client.post('/api/auth/refresh', headers={'Authorization': f'Bearer {token}'})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data['status'], 'SUCCESS')
        self.assertIn('token', data)

        # Ensure original token was revoked
        self.assertIsNone(decode_jwt_token(token))

        # Ensure new token is valid
        new_payload = decode_jwt_token(data['token'])
        self.assertIsNotNone(new_payload)
        self.assertEqual(new_payload['student_id'], 'ST-1084')

    def test_07_logout_revokes_token(self):
        """Test POST /api/auth/logout blacklists the JWT."""
        token = generate_jwt_token({'student_id': 'ST-1084', 'name': 'Johnathan Doe', 'role': 'student'})
        self.assertIsNotNone(decode_jwt_token(token))

        res = self.client.post('/api/auth/logout', headers={'Authorization': f'Bearer {token}'})
        self.assertEqual(res.status_code, 200)

        # Verify token is now invalid/blacklisted
        self.assertIsNone(decode_jwt_token(token))

    def test_08_auth_js_contains_required_functions(self):
        """Test that auth.js file exports and defines all required API methods and logic."""
        res = self.client.get('/static/js/auth.js')
        content = res.get_data(as_text=True)
        required_symbols = [
            'getToken',
            'getUser',
            'isStudent',
            'isInstructor',
            'logout',
            'requireAuth',
            'showLogoutModal',
            'INACTIVITY_WARNING_MS',
            'INACTIVITY_LOGOUT_MS',
            'Stay signed in',
            'Continue as'
        ]
        for symbol in required_symbols:
            self.assertIn(symbol, content, f"auth.js missing symbol/concept: {symbol}")

if __name__ == '__main__':
    unittest.main()
