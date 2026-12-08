import json
import os
import unittest
import urllib.error
import urllib.request
import uuid


BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000")


def request(method, path, data=None, token=None):
    headers = {"Content-Type": "application/json"} if data is not None else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(
        f"{BASE_URL}{path}",
        data=json.dumps(data).encode() if data is not None else None,
        headers=headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


@unittest.skipUnless(os.getenv("ADMIN_EMAIL"), "requires the app container environment")
class AdminCreateUserTests(unittest.TestCase):
    def test_admin_can_create_an_approved_employee_who_can_sign_in(self):
        status, admin = request(
            "POST",
            "/api/login",
            {"email": os.environ["ADMIN_EMAIL"], "password": os.environ["ADMIN_PASSWORD"]},
        )
        self.assertEqual(status, 200)
        password = "EmployeeFirstPass-2026!"
        email = f"created.employee.{uuid.uuid4().hex[:10]}@umsbpo.com"
        status, employee = request(
            "POST",
            "/api/admin/users",
            {
                "name": "Created Employee",
                "email": email,
                "department": "Operations",
                "password": password,
            },
            admin["token"],
        )
        self.assertEqual(status, 200)
        self.assertTrue(employee["is_approved"])
        self.assertTrue(employee["is_active"])
        status, signed_in = request("POST", "/api/login", {"email": email, "password": password})
        self.assertEqual(status, 200)
        request(
            "PATCH",
            f"/api/admin/users/{employee['id']}",
            {"is_active": False},
            admin["token"],
        )


if __name__ == "__main__":
    unittest.main()
