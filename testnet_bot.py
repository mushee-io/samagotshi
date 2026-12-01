"""Base Sepolia only. Uses a fresh test database and a dedicated test key."""
import os
import secrets
from contextlib import closing
from web3 import Web3
from web3.exceptions import TransactionNotFound
from bot import Ledger, Bot, Telegram

CHAIN_ID = 84532
EXPLORER = "https://sepolia.basescan.org/tx/"

def fn(name, inputs, outputs, mutability="view"):
    return {"type":"function","name":name,"stateMutability":mutability,
            "inputs":[{"name":n,"type":t} for n,t in inputs],
            "outputs":[{"name":"","type":t} for t in outputs]}

ABI = [
    fn("distribute", [("claimId","bytes32"),("recipient","address"),("referrer","address")], [], "nonpayable"),
    fn("claimAmount", [], ["uint256"]), fn("maxClaims", [], ["uint256"]),
    fn("token", [], ["address"]), fn("DISTRIBUTOR_ROLE", [], ["bytes32"]),
    fn("hasRole", [("role","bytes32"),("account","address")], ["bool"]),
]
ZERO = "0x" + "0"*40

class TestnetLedger(Ledger):
    def __init__(self, path, reward, cap, rpc, address, key):
        self.w3 = Web3(Web3.HTTPProvider(rpc, request_kwargs={"timeout": 20}))
        if self.w3.eth.chain_id != CHAIN_ID:
            raise RuntimeError("Refusing non-Base-Sepolia RPC")
        self.signer = self.w3.eth.account.from_key(key)
        self.contract = self.w3.eth.contract(address=Web3.to_checksum_address(address), abi=ABI)
        if not self.w3.eth.get_code(self.contract.address):
            raise RuntimeError("Distributor not deployed")
        self.units = 10**18
        if self.contract.functions.claimAmount().call() != reward*self.units:
            raise RuntimeError("Distributor claim amount mismatch")
        if self.contract.functions.maxClaims().call() != cap:
            raise RuntimeError("Distributor cap mismatch")
        if not self.contract.functions.hasRole(self.contract.functions.DISTRIBUTOR_ROLE().call(), self.signer.address).call():
            raise RuntimeError("Test signer lacks distributor role")
        super().__init__(path, reward, cap)
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS test_config (binding TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS payouts (
                    user_id INTEGER PRIMARY KEY REFERENCES claims(user_id),
                    claim_id TEXT NOT NULL UNIQUE,
                    raw_tx TEXT,
                    tx_hash TEXT,
                    state TEXT NOT NULL DEFAULT 'queued'
                );
            """)
            binding = f"{CHAIN_ID}:{self.contract.address}:{self.signer.address}:{reward}:{cap}"
            old = db.execute("SELECT binding FROM test_config").fetchone()
            if old and old[0] != binding:
                raise RuntimeError("Database bound to different campaign")
            if not old:
                if db.execute("SELECT COUNT(*) FROM claims").fetchone()[0]:
                    raise RuntimeError("Use a fresh testnet database, never a simulation database")
                db.execute("INSERT INTO test_config VALUES (?)", (binding,))

    def eligible_referrer(self, db, ref):
        return ref is not None and db.execute(
            "SELECT 1 FROM payouts WHERE user_id=? AND state='confirmed'", (ref,)).fetchone()

    def payout(self, uid):
        # A single polling instance and dedicated signer are required.
        # Persist the signed transaction before broadcasting; retries reuse it.
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT p.*,u.wallet,c.referrer,r.wallet AS ref_wallet
                  FROM payouts p JOIN claims c ON c.user_id=p.user_id
                  JOIN users u ON u.id=p.user_id LEFT JOIN users r ON r.id=c.referrer
                  WHERE p.user_id=?""", (uid,)).fetchone()
            if row is None:
                raise RuntimeError("No recorded claim")
            if row["state"] in ("confirmed","failed"):
                return row["state"], row["tx_hash"]
            if not row["raw_tx"]:
                if db.execute("SELECT 1 FROM payouts WHERE raw_tx IS NOT NULL AND state='queued' AND user_id<>?", (uid,)).fetchone():
                    return "queued", None
                if self.w3.eth.chain_id != CHAIN_ID:
                    raise RuntimeError("RPC chain changed")
                call = self.contract.functions.distribute(
                    bytes.fromhex(row["claim_id"]), Web3.to_checksum_address(row["wallet"]),
                    Web3.to_checksum_address(row["ref_wallet"] or ZERO))
                tx = call.build_transaction({"from":self.signer.address,"chainId":CHAIN_ID,
                    "nonce":self.w3.eth.get_transaction_count(self.signer.address,"pending")})
                signed = self.signer.sign_transaction(tx)
                raw = signed.raw_transaction.hex()
                tx_hash = Web3.to_hex(signed.hash)
                db.execute("UPDATE payouts SET raw_tx=?,tx_hash=? WHERE user_id=?", (raw,tx_hash,uid))
            else:
                raw, tx_hash = row["raw_tx"], row["tx_hash"]
        try:
            receipt = self.w3.eth.get_transaction_receipt(tx_hash)
        except TransactionNotFound:
            try:
                self.w3.eth.send_raw_transaction(bytes.fromhex(raw.removeprefix("0x")))
            except Exception:
                # Never create another transaction on ambiguous RPC failure.
                pass
            return "queued", tx_hash
        state = "confirmed" if receipt.status == 1 else "failed"
        if state == "confirmed" and self.w3.eth.block_number - receipt.blockNumber < 2:
            return "queued", tx_hash
        with closing(self.connect()) as db, db:
            db.execute("UPDATE payouts SET state=? WHERE user_id=?", (state,uid))
        return state, tx_hash

    def queue_claim(self, uid):
        result, fresh = super().claim(uid)
        with closing(self.connect()) as db, db:
            db.execute("INSERT OR IGNORE INTO payouts(user_id,claim_id) VALUES(?,?)", (uid,secrets.token_hex(32)))
        return result, fresh

    def stats(self, uid):
        with closing(self.connect()) as db:
            count,total = db.execute("""SELECT COUNT(*),COALESCE(SUM(c.referral_amount),0)
                FROM claims c JOIN payouts p ON p.user_id=c.user_id
                WHERE c.referrer=? AND p.state='confirmed'""",(uid,)).fetchone()
            paid = db.execute("SELECT 1 FROM payouts WHERE user_id=? AND state='confirmed'",(uid,)).fetchone()
            return count,total,bool(paid)

class TestnetBot(Bot):
    def menu(self, uid):
        buttons = [[{"text":"Join group","url":self.group_url}],
                   [{"text":"Join channel","url":self.channel_url}]]
        if self.x_url:
            buttons.append([{"text":"Visit X (optional)","url":self.x_url}])
        buttons += [[{"text":"Verify / claim / check status","callback_data":"claim"}],
                    [{"text":"My referral link","callback_data":"referral"}]]
        self.tg.send(uid,"Samagotshi — BASE SEPOLIA TESTNET ONLY. Join both Telegram chats, then /wallet 0xYOUR_ADDRESS. Test tokens have no monetary value. Never share private keys.",buttons)

    def claim(self, uid):
        try:
            if not all(self.tg.member(chat,uid) for chat in (self.group,self.channel)):
                self.tg.send(uid,"Join both Telegram communities first.")
                return
        except RuntimeError:
            self.tg.send(uid,"Membership check unavailable. Try again.")
            return
        result,_ = self.ledger.queue_claim(uid)
        try:
            state,tx = self.ledger.payout(uid)
        except Exception:
            self.tg.send(uid,"Testnet claim recorded; payout is not confirmed. Try /claim again.")
            return
        link = "\n"+EXPLORER+tx if tx else ""
        if state == "confirmed":
            self.tg.send(uid,f"Confirmed: {result['amount']} test SAMAGOTSHI. Referral paid: {result['referral_amount']}; burned: {result['burn_amount']}."+link)
        elif state == "failed":
            self.tg.send(uid,"Testnet transaction failed; operator review required."+link)
        else:
            self.tg.send(uid,"Testnet payout pending. Tap claim again to check."+link)

    def referral(self,uid):
        user=self.ledger.register(uid)
        count,total,paid=self.ledger.stats(uid)
        self.tg.send(uid,f"https://t.me/{self.username}?start={user['code']}\nConfirmed referrals: {count}\nTest tokens earned: {total}\n"+("Claim confirmed." if paid else "Confirm your claim before earning referrals."))

def main():
    import time
    if os.getenv("PAYOUT_MODE") != "base_sepolia":
        raise SystemExit("Set PAYOUT_MODE=base_sepolia explicitly.")
    ledger = TestnetLedger(os.getenv("TESTNET_DATABASE_PATH","testnet.sqlite3"),
        int(os.getenv("CLAIM_AMOUNT","1000")),int(os.getenv("TESTNET_CLAIM_CAP","100")),
        os.getenv("TESTNET_RPC_URL","https://sepolia.base.org"),
        os.environ["TESTNET_DISTRIBUTOR"],os.environ["TESTNET_PRIVATE_KEY"])
    tg=Telegram(os.environ["TELEGRAM_BOT_TOKEN"])
    bot=TestnetBot(tg,ledger,os.environ["TELEGRAM_GROUP_ID"],os.environ["TELEGRAM_CHANNEL_ID"],
        os.environ["TELEGRAM_GROUP_URL"],os.environ["TELEGRAM_CHANNEL_URL"],os.getenv("X_URL",""))
    offset=0
    while True:
        try:
            for update in tg.call("getUpdates",offset=offset,timeout=25,allowed_updates=["message","callback_query"]):
                try:
                    bot.handle(update)
                except Exception:
                    pass
                offset=update["update_id"]+1
        except RuntimeError:
            time.sleep(5)
        # Reconcile queued claims even without another user message.
        with closing(ledger.connect()) as db:
            queued=db.execute("SELECT user_id FROM payouts WHERE state='queued' ORDER BY raw_tx IS NULL, user_id LIMIT 10").fetchall()
        for row in queued:
            try:
                state,tx=ledger.payout(row["user_id"])
                if state=="confirmed":
                    tg.send(row["user_id"],"Testnet payout confirmed: "+EXPLORER+tx)
            except Exception:
                pass

if __name__=="__main__":
    main()
