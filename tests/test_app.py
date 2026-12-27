"""
Automated integration & security test suite for CivicSignal AI.
Run inside venv:
    venv\\Scripts\\python.exe -m unittest discover -s tests -v
"""
import io
import json
import re
import unittest
from PIL import Image
from app import create_app
from config import TestConfig
from extensions import db
from models import CivicCase, Complaint, RelatedComplaint, User
from services.agent_service import (
    calculate_priority,
    classify_issue,
    create_civic_case,
    extract_location,
    find_similar_reports,
    recommend_department,
    request_admin_approval,
)
from services.location_service import haversine_distance_meters


def _extract_csrf(html: bytes) -> str:
    text = html.decode("utf-8", errors="ignore")
    match = re.search(r'name="csrf_token"\s+(?:type="hidden"\s+)?value="([^"]+)"', text)
    if match:
        return match.group(1)
    meta = re.search(r'name="csrf-token"\s+content="([^"]+)"', text)
    return meta.group(1) if meta else ""


def _make_valid_png() -> io.BytesIO:
    buf = io.BytesIO()
    img = Image.new("RGB", (32, 32), color=(15, 43, 76))
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


class CivicSignalTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.client = self.app.test_client()
        with self.app.app_context():
            db.create_all()
            admin = User(full_name="Test Admin", email="admin@test.local", role="admin")
            admin.set_password("AdminPass@123")
            db.session.add(admin)

            citizen_a = User(full_name="Citizen A", email="a@test.local", role="citizen")
            citizen_a.set_password("CitizenPass@123")
            db.session.add(citizen_a)

            citizen_b = User(full_name="Citizen B", email="b@test.local", role="citizen")
            citizen_b.set_password("CitizenPass@123")
            db.session.add(citizen_b)

            db.session.commit()
            self.admin_id = admin.id
            self.citizen_a_id = citizen_a.id
            self.citizen_b_id = citizen_b.id

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def _login(self, email: str, password: str, admin_portal: bool = False):
        url = "/admin/login" if admin_portal else "/login"
        page = self.client.get(url)
        csrf = _extract_csrf(page.data)
        return self.client.post(
            url,
            data={"csrf_token": csrf, "email": email, "password": password},
            follow_redirects=True,
        )

    def _logout(self):
        dash = self.client.get("/citizen/dashboard")
        csrf = _extract_csrf(dash.data)
        if not csrf:
            dash = self.client.get("/admin/dashboard")
            csrf = _extract_csrf(dash.data)
        return self.client.post("/logout", data={"csrf_token": csrf}, follow_redirects=True)

    def test_01_citizen_registration_and_duplicate_email(self):
        page = self.client.get("/register")
        csrf = _extract_csrf(page.data)
        resp = self.client.post(
            "/register",
            data={
                "csrf_token": csrf,
                "full_name": "Priya Verma",
                "email": "priya@test.local",
                "phone": "9999999999",
                "password": "StrongPassword123",
                "confirm_password": "StrongPassword123",
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Welcome, Priya", resp.data)

        # Logout and attempt duplicate email registration
        self._logout()
        page2 = self.client.get("/register")
        csrf2 = _extract_csrf(page2.data)
        dup_resp = self.client.post(
            "/register",
            data={
                "csrf_token": csrf2,
                "full_name": "Duplicate User",
                "email": "priya@test.local",
                "password": "StrongPassword123",
                "confirm_password": "StrongPassword123",
            },
        )
        self.assertEqual(dup_resp.status_code, 400)
        self.assertIn(b"already exists", dup_resp.data)

    def test_02_invalid_login_rejected(self):
        resp = self._login("a@test.local", "WrongPassword")
        self.assertEqual(resp.status_code, 401)
        self.assertIn(b"Invalid email or password", resp.data)

    def test_03_complaint_submission_photo_upload_and_ai_fallback(self):
        self._login("a@test.local", "CitizenPass@123")
        report_page = self.client.get("/citizen/report")
        csrf = _extract_csrf(report_page.data)

        # 1) Call AI draft analysis endpoint (fallback clearly labelled)
        ai_resp = self.client.post(
            "/api/ai/analyze",
            headers={"X-CSRFToken": csrf},
            data=json.dumps({
                "title": "Large pothole near market",
                "description": "There is a very large pothole near our market. Rainwater collects inside it and people may meet with accidents.",
                "category": "Road Damage",
                "location_text": "City Market",
                "latitude": 28.6152,
                "longitude": 77.2098,
            }),
            content_type="application/json",
        )
        self.assertEqual(ai_resp.status_code, 200)
        ai_data = ai_resp.get_json()
        self.assertEqual(ai_data["category"], "Road Damage")
        self.assertEqual(ai_data["department"], "Road Maintenance Department")
        self.assertIn(ai_data["priority"], ("High", "Critical"))
        self.assertTrue(ai_data["is_fallback"])
        self.assertGreaterEqual(len(ai_data["tool_trace"]), 5)

        # 2) Reject disguised non-image file
        bad_resp = self.client.post(
            "/citizen/report",
            data={
                "csrf_token": csrf,
                "title": "Bad image test",
                "description": "Testing that fake image bytes are rejected safely by Pillow.",
                "category": "Road Damage",
                "location_text": "Test Road",
                "photo": (io.BytesIO(b"not really a png"), "evil.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(bad_resp.status_code, 400)
        self.assertIn(b"not a valid", bad_resp.data)

        # 3) Submit valid complaint with real PNG photo and AI analysis payload
        ok_resp = self.client.post(
            "/citizen/report",
            data={
                "csrf_token": csrf,
                "title": "Large pothole near City Market",
                "description": "There is a very large pothole near our market. Rainwater collects inside it and people may meet with accidents.",
                "category": "Road Damage",
                "location_text": "City Market Main Gate",
                "latitude": "28.6152",
                "longitude": "77.2098",
                "photo": (_make_valid_png(), "pothole.png"),
                "ai_analysis_json": json.dumps(ai_data),
                "ai_structured_description": ai_data["structured_description"],
                "ai_priority": ai_data["priority"],
                "ai_department": ai_data["department"],
                "ai_approved": "1",
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(ok_resp.status_code, 200)
        self.assertIn(b"CMP-", ok_resp.data)

        with self.app.app_context():
            c = Complaint.query.first()
            self.assertIsNotNone(c)
            self.assertIsNotNone(c.image_path)
            self.assertIsNone(c.assigned_department)  # Never auto-routed without admin!

    def test_04_agent_tools_and_duplicate_detection(self):
        with self.app.app_context():
            cls = classify_issue("Open manhole overflowing sewage near hospital road")
            self.assertEqual(cls["category"], "Drainage & Sanitation")

            loc = extract_location("Deep pothole near City Market main gate.")
            self.assertIsNotNone(loc["extracted_location"])

            prio = calculate_priority({
                "title": "Exposed live wire",
                "description": "Sparking live wire near school children entrance, electrocution danger.",
                "category": "Broken Streetlight",
            })
            self.assertEqual(prio["priority"], "Critical")

            dept = recommend_department("Water Leakage")
            self.assertEqual(dept["department"], "Water Supply Department")
            self.assertTrue(dept["validated"])

            dist = haversine_distance_meters(28.6152, 77.2098, 28.6156, 77.2102)
            self.assertLess(dist, 120)

            # Seed two paraphrased complaints close together
            c1 = Complaint(
                complaint_code="CMP-TEST-0001",
                user_id=self.citizen_a_id,
                title="Large pothole near City Market",
                original_description="Large pothole near City Market with rainwater.",
                category="Road Damage",
                location_text="City Market",
                latitude=28.6152,
                longitude=77.2098,
            )
            c2 = Complaint(
                complaint_code="CMP-TEST-0002",
                user_id=self.citizen_b_id,
                title="Deep road hole close to the market",
                original_description="Road has a deep hole near City Market area.",
                category="Road Damage",
                location_text="City Market Road",
                latitude=28.6156,
                longitude=77.2102,
            )
            db.session.add_all([c1, c2])
            db.session.commit()

            sims = find_similar_reports(complaint_id=c2.id)
            self.assertTrue(any(m["complaint_code"] == "CMP-TEST-0001" for m in sims))

            # Unprivileged citizen CANNOT invoke create_civic_case
            denied = create_civic_case(c1.id, admin_user_id=self.citizen_a_id)
            self.assertFalse(denied["success"])

            # Requesting admin approval transitions status cleanly without auto-routing
            req = request_admin_approval(complaint_id=c1.id)
            self.assertTrue(req["requires_human_review"])

            # Authorized admin CAN create civic case
            approved = create_civic_case(
                c1.id,
                admin_user_id=self.admin_id,
                department="Road Maintenance Department",
                priority="High",
            )
            self.assertTrue(approved["success"])
            self.assertEqual(CivicCase.query.count(), 1)

    def test_05_rbac_and_privacy_isolation(self):
        with self.app.app_context():
            c_a = Complaint(
                complaint_code="CMP-PRIV-0001",
                user_id=self.citizen_a_id,
                title="Private citizen report",
                original_description="Broken streetlight outside my house lane.",
                category="Broken Streetlight",
                location_text="Lane 4",
            )
            db.session.add(c_a)
            db.session.commit()
            cid = c_a.id

        # Citizen B cannot view Citizen A's complaint or any admin page
        self._login("b@test.local", "CitizenPass@123")
        self.assertEqual(self.client.get(f"/citizen/complaints/{cid}").status_code, 403)
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 403)
        self.assertEqual(self.client.get("/admin/pending").status_code, 403)
        self.assertEqual(self.client.get("/admin/complaints").status_code, 403)
        self.assertEqual(self.client.get("/admin/map").status_code, 403)
        # Verify citizen dashboard, search, category/status filters, and card view render cleanly
        self.assertEqual(self.client.get("/citizen/dashboard").status_code, 200)
        self.assertEqual(self.client.get("/citizen/complaints?view=cards&q=test").status_code, 200)
        self.assertEqual(self.client.get("/citizen/report").status_code, 200)
        self._logout()

        # Admin is blocked from citizen-only report submission
        self._login("admin@test.local", "AdminPass@123", admin_portal=True)
        self.assertEqual(self.client.get("/citizen/report").status_code, 403)
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 200)
        self.assertEqual(self.client.get("/admin/pending").status_code, 200)
        self.assertEqual(self.client.get("/admin/complaints?sort=priority").status_code, 200)
        self.assertEqual(self.client.get("/admin/map").status_code, 200)
        self.assertEqual(self.client.get("/admin/analytics").status_code, 200)
        self.assertEqual(self.client.get("/admin/departments").status_code, 200)
        self.assertEqual(self.client.get("/admin/logs").status_code, 200)
        self.assertEqual(self.client.get("/admin/ai-analysis").status_code, 200)
        detail = self.client.get(f"/admin/complaints/{cid}")
        self.assertEqual(detail.status_code, 200)
        csrf = _extract_csrf(detail.data)
        approve_resp = self.client.post(
            f"/admin/complaints/{cid}/approve",
            data={
                "csrf_token": csrf,
                "department": "Electrical Maintenance Department",
                "priority": "High",
                "remarks": "Verified priority and assigned.",
            },
            follow_redirects=True,
        )
        self.assertEqual(approve_resp.status_code, 200)
        self.assertIn(b"CASE-", approve_resp.data)

        upd_resp = self.client.post(
            f"/admin/complaints/{cid}/update",
            data={
                "csrf_token": csrf,
                "status": "In Progress",
                "priority": "High",
                "department": "Electrical Maintenance Department",
                "remarks": "Crew dispatched (simulated).",
            },
            follow_redirects=True,
        )
        self.assertEqual(upd_resp.status_code, 200)
        self.assertIn(b"In Progress", upd_resp.data)


if __name__ == "__main__":
    unittest.main()
