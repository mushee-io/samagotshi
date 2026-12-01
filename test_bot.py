import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from bot import Ledger

def wallet(n):
    return "0x" + format(n, "040x")

class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger = Ledger(str(Path(self.tmp.name) / "test.sqlite3"), reward=1000, cap=3)
    def tearDown(self):
        self.tmp.cleanup()
    def user(self, uid, ref=None):
        user = self.ledger.register(uid, ref)
        self.ledger.set_wallet(uid, wallet(uid))
        return user
    def test_referral_split_and_repeat(self):
        a = self.user(1)
        self.ledger.claim(1)
        self.user(2, a["code"])
        claim, fresh = self.ledger.claim(2)
        self.assertTrue(fresh)
        self.assertEqual((claim["amount"], claim["referral_amount"], claim["burn_amount"]), (1000, 500, 500))
        self.assertEqual(self.ledger.claim(2), (claim, False))
        self.assertEqual(self.ledger.stats(1), (1, 500, True))
    def test_wallet_uniqueness_and_lock(self):
        self.user(1)
        self.ledger.register(2)
        with self.assertRaises(ValueError):
            self.ledger.set_wallet(2, wallet(1))
        self.ledger.claim(1)
        with self.assertRaises(ValueError):
            self.ledger.set_wallet(1, wallet(3))
    def test_invalid_wallet(self):
        self.ledger.register(1)
        for address in ("invalid", wallet(0), "0x1234"):
            with self.assertRaises(ValueError):
                self.ledger.set_wallet(1, address)
    def test_referrer_immutable(self):
        a = self.user(1)
        b = self.user(2, a["code"])
        self.assertEqual(self.ledger.register(2, b["code"])["referrer"], 1)
        result, _ = self.ledger.claim(2)
        self.assertIsNone(result["referrer"])
        self.assertEqual(result["referral_amount"], 0)
    def test_cap(self):
        for uid in range(1, 5):
            self.user(uid)
        for uid in range(1, 4):
            self.ledger.claim(uid)
        with self.assertRaises(ValueError):
            self.ledger.claim(4)
    def test_concurrent_duplicate(self):
        self.user(1)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.ledger.claim(1), range(8)))
        self.assertEqual(sum(fresh for _, fresh in results), 1)

if __name__ == "__main__":
    unittest.main()
