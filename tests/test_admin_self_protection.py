from types import SimpleNamespace
import unittest

from fastapi import HTTPException

from app.main import UserUpdate, update_user


class AdminSelfProtectionTests(unittest.TestCase):
    def test_admin_cannot_disable_their_own_account(self):
        admin = SimpleNamespace(id=1)

        with self.assertRaises(HTTPException) as raised:
            update_user(1, UserUpdate(is_active=False), admin, None)

        self.assertEqual(raised.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
