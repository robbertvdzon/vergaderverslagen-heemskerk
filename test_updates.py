import unittest

import updates


def release():
    asset = dict(name=updates.PACKAGE, state="uploaded", size=123,
                 browser_download_url=updates.Release("1.10.0", 123).download)
    return dict(tag_name="v1.10.0", draft=False, prerelease=False, assets=[asset])


class UpdatesTest(unittest.TestCase):
    def test_numeric(self):
        data = release()
        self.assertEqual(updates.latest_release(data, "1.9.9").version, "1.10.0")
        for installed in ("1.10.0", "1.10.1", "2.0.0"):
            self.assertIsNone(updates.latest_release(data, installed))
        for flag in ("draft", "prerelease"):
            self.assertIsNone(updates.latest_release(data | {flag: True}, "1.9.9"))

    def test_require_exact_public_installer(self):
        for changes in ({"name": "other.pkg"}, {"state": "starting"}, {"size": 0},
                        {"browser_download_url": "https://example.org/other.pkg"}):
            data = release()
            data["assets"][0].update(changes)
            with self.assertRaises(ValueError):
                updates.latest_release(data, "1.9.0")
        with self.assertRaises(ValueError):
            updates.latest_release(release() | {"tag_name": "v1.9.1/other"}, "1.9.0")
