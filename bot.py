"""Samagotshi Telegram MVP. Simulation only: never broadcasts a transaction."""
import os
import json
import logging
import re
import secrets
import sqlite3
import time
import urllib.request
import urllib.error
from contextlib import closing

LOG = logging.getLogger("samagotshi")
WALLET = re.compile(r"^0x[0-9a-fA-F]{40}$")


class Ledger:
    def __init__(self, path, reward=1000, cap=600_000):
        if reward <= 0 or reward % 2 or cap < 1:
            raise ValueError("Reward must be positive and even; cap must be positive")
        self.path, self.reward, self.cap = path, reward, cap
        with closing(self.connect()) as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY,
                    code TEXT NOT NULL UNIQUE,
                    referrer INTEGER REFERENCES users(id),
                    wallet TEXT UNIQUE
                );
                CREATE TABLE IF NOT EXISTS claims (
                    user_id INTEGER PRIMARY KEY REFERENCES users(id),
                    amount INTEGER NOT NULL,
                    referrer INTEGER REFERENCES users(id),
                    referral_amount INTEGER NOT NULL,
                    burn_amount INTEGER NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
            """)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def register(self, uid, code=None):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            parent = db.execute("SELECT id FROM users WHERE code=?", (code,)).fetchone()
            ref = parent["id"] if parent and parent["id"] != uid else None
            db.execute("INSERT OR IGNORE INTO users(id,code,referrer) VALUES(?,?,?)",
                       (uid, secrets.token_urlsafe(12), ref))
            return dict(db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone())

    def set_wallet(self, uid, wallet):
        if not WALLET.fullmatch(wallet) or int(wallet, 16) == 0:
            raise ValueError("Enter a valid nonzero EVM address.")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM claims WHERE user_id=?", (uid,)).fetchone():
                raise ValueError("Wallet is locked after claiming.")
            try:
                db.execute("UPDATE users SET wallet=? WHERE id=?", (wallet.lower(), uid))
            except sqlite3.IntegrityError:
                raise ValueError("That wallet is already registered.") from None

    def eligible_referrer(self, db, ref):
        return ref is not None and db.execute(
            "SELECT 1 FROM claims WHERE user_id=?", (ref,)).fetchone()

    def claim(self, uid):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("SELECT * FROM claims WHERE user_id=?", (uid,)).fetchone()
            if prior:
                return dict(prior), False
            user = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
            if not user or not user["wallet"]:
                raise ValueError("Register your wallet first.")
            if db.execute("SELECT COUNT(*) FROM claims").fetchone()[0] >= self.cap:
                raise ValueError("The claim cap has been reached.")
            # Only already-claimed referrers earn rewards; eligibility is immutable.
            ref = user["referrer"]
            eligible = self.eligible_referrer(db, ref)
            ref = ref if eligible else None
            half = self.reward // 2 if eligible else 0
            db.execute("""INSERT INTO claims(user_id,amount,referrer,referral_amount,burn_amount)
                          VALUES(?,?,?,?,?)""", (uid, self.reward, ref, half, half))
            return dict(db.execute("SELECT * FROM claims WHERE user_id=?", (uid,)).fetchone()), True

    def stats(self, uid):
        with closing(self.connect()) as db:
            count, total = db.execute(
                "SELECT COUNT(*),COALESCE(SUM(referral_amount),0) FROM claims WHERE referrer=?",
                (uid,)).fetchone()
            claimed = db.execute("SELECT 1 FROM claims WHERE user_id=?", (uid,)).fetchone()
            return count, total, bool(claimed)


class Telegram:
    def __init__(self, token):
        self.base = "https://api.telegram.org/bot" + token + "/"

    def call(self, method, **payload):
        req = urllib.request.Request(self.base + method,
            data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=40) as response:
                result = json.load(response)
        except (OSError, ValueError):
            # Never log the request URL: it contains the bot token.
            raise RuntimeError("Telegram request failed") from None
        if not result.get("ok"):
            raise RuntimeError("Telegram rejected request")
        return result["result"]

    def member(self, chat, uid):
        m = self.call("getChatMember", chat_id=chat, user_id=uid)
        return m["status"] in {"creator", "administrator", "member"} or (
            m["status"] == "restricted" and m.get("is_member") is True)

    def send(self, uid, text, buttons=None):
        kwargs = {"chat_id": uid, "text": text}
        if buttons:
            kwargs["reply_markup"] = {"inline_keyboard": buttons}
        self.call("sendMessage", **kwargs)


class Bot:
    def __init__(self, telegram, ledger, group, channel, group_url, channel_url, x_url=""):
        self.tg, self.ledger = telegram, ledger
        self.group, self.channel = group, channel
        self.group_url, self.channel_url, self.x_url = group_url, channel_url, x_url
        self.username = telegram.call("getMe")["username"]

    def menu(self, uid):
        buttons = [[{"text": "Join group", "url": self.group_url}],
                   [{"text": "Join channel", "url": self.channel_url}]]
        if self.x_url:
            buttons.append([{"text": "Follow on X (optional)", "url": self.x_url}])
        buttons.append([{"text": "Verify and claim", "callback_data": "claim"}])
        buttons.append([{"text": "My referral link", "callback_data": "referral"}])
        self.tg.send(uid, "Samagotshi pilot — SIMULATION ONLY\n"
            "Join both Telegram communities, then send /wallet 0xYOUR_ADDRESS. "
            "Tap Verify and claim. No real tokens are transferred or burned. "
            "Never share a seed phrase or private key.", buttons)

    def claim(self, uid):
        try:
            if not all(self.tg.member(chat, uid) for chat in (self.group, self.channel)):
                self.tg.send(uid, "Join both Telegram communities before claiming.")
                return
        except RuntimeError:
            self.tg.send(uid, "Membership verification is unavailable. Try again later.")
            return
        result, fresh = self.ledger.claim(uid)
        prefix = "Recorded simulated claim" if fresh else "Already recorded"
        self.tg.send(uid, f"{prefix}: {result['amount']} SAMAGOTSHI (test units). "
            f"Simulated referral: {result['referral_amount']}; "
            f"simulated burn: {result['burn_amount']}. No on-chain transaction.")

    def referral(self, uid):
        user = self.ledger.register(uid)
        count, total, claimed = self.ledger.stats(uid)
        self.tg.send(uid, f"https://t.me/{self.username}?start={user['code']}\n"
            f"Successful eligible referrals: {count}\nSimulated earnings: {total}\n"
            "Claim first to qualify for referral rewards." if not claimed else
            f"https://t.me/{self.username}?start={user['code']}\n"
            f"Successful eligible referrals: {count}\nSimulated earnings: {total}")

    def handle(self, update):
        cb = update.get("callback_query")
        msg = cb.get("message", {}) if cb else update.get("message", {})
        if msg.get("chat", {}).get("type") != "private":
            return
        sender = cb["from"] if cb else msg.get("from", {})
        if sender.get("is_bot") or not sender.get("id"):
            return
        uid = sender["id"]
        if cb:
            self.tg.call("answerCallbackQuery", callback_query_id=cb["id"])
            command, arg = cb.get("data", ""), ""
        else:
            parts = msg.get("text", "").strip().split(maxsplit=1)
            if not parts:
                return
            command, arg = parts[0].split("@")[0].lstrip("/").lower(), parts[1] if len(parts)>1 else ""
        self.ledger.register(uid, arg if command == "start" else None)
        try:
            if command == "wallet":
                self.ledger.set_wallet(uid, arg)
                self.tg.send(uid, "Wallet registered. Tap Verify and claim or send /claim.")
            elif command == "claim":
                self.claim(uid)
            elif command == "referral":
                self.referral(uid)
            else:
                self.menu(uid)
        except ValueError as exc:
            self.tg.send(uid, str(exc))


def main():
    logging.basicConfig(level=logging.INFO)
    if os.getenv("PAYOUT_MODE", "simulation") != "simulation":
        raise SystemExit("Only simulation mode is implemented; live payouts are disabled.")
    tg = Telegram(os.environ["TELEGRAM_BOT_TOKEN"])
    ledger = Ledger(os.getenv("DATABASE_PATH", "samagotshi.sqlite3"),
                    int(os.getenv("CLAIM_AMOUNT", "1000")), int(os.getenv("CLAIM_CAP", "600000")))
    bot = Bot(tg, ledger, os.environ["TELEGRAM_GROUP_ID"], os.environ["TELEGRAM_CHANNEL_ID"],
              os.environ["TELEGRAM_GROUP_URL"], os.environ["TELEGRAM_CHANNEL_URL"],
              os.getenv("X_URL", ""))
    offset = 0
    LOG.info("Simulation bot started.")
    while True:
        try:
            updates = tg.call("getUpdates", offset=offset, timeout=25,
                              allowed_updates=["message", "callback_query"])
            for update in updates:
                try:
                    bot.handle(update)
                except Exception:
                    LOG.warning("Update could not be processed; user can retry.")
                offset = update["update_id"] + 1
        except RuntimeError:
            LOG.warning("Telegram unavailable; retrying.")
            time.sleep(5)


if __name__ == "__main__":
    main()
