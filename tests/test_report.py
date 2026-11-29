import unittest

import checkin
from checkin import Accounts, CheckinResult, CheckinStatus, CookieEntry, Report


def entry(index, name, code):
    e = CookieEntry.build(index, "gld:sess=x")
    e.name = name
    e.result = CheckinResult(domain="glados.cloud", code=code, points=20, days=300, points_total=None)
    return e


class ReportRenderTest(unittest.TestCase):
    def test_single_named_account_shows_its_name(self):
        # 只有一个账号时也必须能看出是哪个账号在签到
        text = Report(Accounts([entry(1, "主号", CheckinStatus.REPEAT)])).render()
        self.assertIn("主号", text)

    def test_multiple_named_accounts_show_every_name(self):
        text = Report(Accounts([
            entry(1, "主号", CheckinStatus.SUCCESS),
            entry(2, "小号", CheckinStatus.REPEAT),
        ])).render()
        self.assertIn("主号", text)
        self.assertIn("小号", text)

    def test_unnamed_accounts_still_render(self):
        text = Report(Accounts([
            entry(1, "", CheckinStatus.SUCCESS),
            entry(2, "", CheckinStatus.FAILURE),
        ])).render()
        self.assertIn("#1", text)
        self.assertIn("#2", text)
        self.assertNotIn("未命名", text)


if __name__ == "__main__":
    unittest.main()
