from pathlib import Path
import unittest


class LoginFormTests(unittest.TestCase):
    def test_login_form_has_submit_and_password_visibility_controls(self):
        page = Path("app/static/index.html").read_text(encoding="utf-8")
        script = Path("app/static/app.js").read_text(encoding="utf-8")

        self.assertIn('id="login-password"', page)
        self.assertIn('id="toggle-login-password"', page)
        self.assertIn('id="login-submit" class="primary" type="submit"', page)
        self.assertIn('$("#toggle-login-password").onclick=', script)
        self.assertIn('$("#login-submit").onclick=e=>{e.preventDefault();$("#login-form").requestSubmit()}', script)
        self.assertIn('button.textContent="Signing in…"', script)


    def test_admin_can_open_the_add_employee_form(self):
        page = Path("app/static/index.html").read_text(encoding="utf-8")
        script = Path("app/static/app.js").read_text(encoding="utf-8")

        self.assertIn('id="admin-add-btn"', page)
        self.assertIn('$("#admin-add-btn").onclick=', script)
        self.assertIn('id="admin-create-user-form"', script)


if __name__ == "__main__":
    unittest.main()
