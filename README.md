# Samagotshi

Telegram-first airdrop bot. **Simulation MVP and undeployed Base Sepolia pilot.** See [TESTNET.md](TESTNET.md) for testnet deployment and verification. No real-value token deployment or mainnet launch.

## User flow
1. Start the bot privately.
2. Join the official Telegram group and announcement channel.
3. Optionally visit the X profile; no rewarded follow or follow verification.
4. Register an EVM wallet with `/wallet 0x...`.
5. Tap Verify and claim or use `/claim`. Both Telegram memberships are checked before recording a simulated claim.
6. Use `/referral` for a unique invitation link and simulated earnings.

## Pilot economics
Example: 1,000 test units per claim, with no participant cap. An eligible referred claim adds a separate allocation of 1,000 units: 500 for the referrer and 500 marked for burn. The new user keeps their full 1,000. Only previously claimed referrers qualify. First registration fixes attribution. These are configurable example values, not final tokenomics.

## Run locally
Requires Python 3.10+; no external Python packages.
- Create a bot via BotFather, and make it an administrator in both required Telegram chats.
- Copy .env.example to .env, populate the variables locally, and export them using your shell or deployment host. On Bash: `set -a; source .env; set +a`. Do not commit secrets.
- Run `python bot.py` and message the bot privately.
- Run `python -m unittest -v test_bot` for ledger tests.
- Run one polling instance with persistent SQLite storage; back up the database securely.

## Before mainnet
Select chain and token contract, settle economics, verify wallet control, review anti-Sybil and applicable promotion rules, migrate to scalable persistent storage if needed, implement audited payout and burn operations with a durable transaction outbox, idempotency, receipt reconciliation, key management, and spend limits. Test on testnet and manually verify the pilot end to end before announcing the campaign. SQLite uniqueness alone does not prevent multi-account abuse. Do not enable production payouts without a security review.

Never request users' seed phrases or private keys. No personal wallet records belong in this public repository.
