from pathlib import Path
import unittest


class FrontendAuthStateTests(unittest.TestCase):
    def test_show_auth_hides_an_open_modal(self):
        script = Path("app/static/app.js").read_text(encoding="utf-8")
        self.assertIn(
            'function hideModal(){ $("#modal").hidden=true}',
            script,
        )
        self.assertIn(
            'function showAuth(){ $("#auth").hidden=false;$("#app").hidden=true;hideModal()}',
            script,
        )
        page = Path("app/static/index.html").read_text(encoding="utf-8")
        self.assertIn(".modal[hidden]{display:none!important}", page)
        self.assertIn("<style>[hidden]{display:none!important}", page)
        self.assertIn('if(ws!==socket)return;if(token)setTimeout(connect,3000)', script)
        self.assertNotIn('if(e.code===1008)', script)


if __name__ == "__main__":
    unittest.main()
