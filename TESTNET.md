# Base Sepolia pilot

This is a test-only implementation, not a live deployment. Base Sepolia chain ID 84532. RPC https://sepolia.base.org and explorer https://sepolia.basescan.org. Use a dedicated, low-balance test wallet; never reuse a production key. The reward defaults to 1,000 tSAMA (18 decimals), with no participant cap. The initial token funding is illustrative; the owner can mint additional test tokens to replenish the distributor whenever needed. Eligible referred claims additionally pay 500 and burn 500. The referral must already have a confirmed claim.

## Compile and test
Install Foundry and Python 3.10+. From repository root:
```sh
forge install OpenZeppelin/openzeppelin-contracts@v5.2.0 --no-git
forge test -vv
python -m pip install -r requirements-testnet.txt
python -m unittest -v
```

## Deploy (manual, Base Sepolia only)
Obtain test ETH for a dedicated deployer/operator. Import a dedicated test account into Foundry's encrypted keystore using `cast wallet import samagotshi-test --interactive`. Never paste its key into GitHub or Telegram. Set RPC=https://sepolia.base.org and verify `cast chain-id --rpc-url "$RPC"` returns 84532. Set OPERATOR and ADMIN to controlled test wallet addresses. Deploy and note the two contract addresses:
```sh
forge create contracts/TestSamagotshi.sol:TestSamagotshi --rpc-url "$RPC" --account samagotshi-test --broadcast --constructor-args 200000000000000000000000
# Set TOKEN to the printed address before the next command.
forge create contracts/AirdropDistributor.sol:AirdropDistributor --rpc-url "$RPC" --account samagotshi-test --broadcast --constructor-args "$TOKEN" "$ADMIN" "$OPERATOR" 1000000000000000000000
# Set DISTRIBUTOR to the printed address. Fund it with test tokens.
cast send "$TOKEN" "transfer(address,uint256)" "$DISTRIBUTOR" 200000000000000000000000 --rpc-url "$RPC" --account samagotshi-test
```

To replenish the distributor with test tokens using the token owner's test account:
```sh
cast send "$TOKEN" "mint(address,uint256)" "$DISTRIBUTOR" 200000000000000000000000 --rpc-url "$RPC" --account samagotshi-test
```

## Run the Telegram test bot
Create the bot in BotFather; make it an admin in both required Telegram chats. Export the regular Telegram variables from .env.example securely in the host environment, and:
```sh
export PAYOUT_MODE=base_sepolia
export TESTNET_RPC_URL=https://sepolia.base.org
export TESTNET_DISTRIBUTOR="$DISTRIBUTOR"
export TESTNET_DATABASE_PATH=testnet.sqlite3
export CLAIM_AMOUNT=1000
# Inject TESTNET_PRIVATE_KEY through a local secret manager (operator key only).
python testnet_bot.py
```
Do not run the simulation and test bot against the same Telegram token concurrently. Use a fresh database and persistent storage. Run a single instance and never use its dedicated operator wallet concurrently elsewhere. Confirm receipts in the explorer. If an ambiguous or failed transaction stalls the queue, investigate the stored hash; do not delete the database or retry with a new nonce blindly.

## Acceptance test
1. Claim using wallet A; wait for confirmation.
2. Invite a second Telegram account with A's referral link; claim using wallet B.
3. Verify A received 1,500, B received 1,000, and supply fell by 500 tSAMA.
4. Repeat claim and try duplicate wallet; verify no new payout. Verify nonmembers cannot claim.
5. Restart bot while a payout is pending, check that it reconciles the original transaction.
6. Verify a non-84532 RPC is rejected.

Not production-ready: wallet ownership proof, Sybil resistance, robust nonce recovery/fee replacement, audited contracts, operational monitoring, final tokenomics, legal review and load testing remain outstanding. No production funds or mainnet use.
