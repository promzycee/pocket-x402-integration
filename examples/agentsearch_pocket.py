"""Concrete Pocket Agentic Portal adaptation: AgentSearch web search.

Service card (checked 20 Dec 2026): https://agent.pocket.network/services/agentsearch-web-search-v1
Endpoint: POST https://agent.pocket.network/v1/agentsearch-web-search-v1/v1/search
Price: $0.005 per call. Payable networks listed: Base (eip155:8453), Tempo (eip155:4217).
Request body: {"query": "...", "max_results": 1}

This is the exact adaptation of the Base Sepolia demo in x402_client.py:
same 402 challenge parsing, same EIP-3009 signing, same payment header.
Only the resource URL, the HTTP method and JSON body, the network
(mainnet Base instead of Base Sepolia), and the spend cap change.
The payTo address, asset contract, and amount are read from the
service 402 challenge at runtime. Nothing is hardcoded.

WARNING: this spends real USDC on Base mainnet, $0.005 per call.
It refuses to run unless X402_CONFIRM_MAINNET_PAYMENT=1 is set.
No mainnet payment was made while preparing this example. The settled
proof in proof.md is Base Sepolia testnet only.

Usage:
    export X402_PRIVATE_KEY=0xYOUR_MAINNET_WALLET_KEY
    export X402_CONFIRM_MAINNET_PAYMENT=1
    python3 examples/agentsearch_pocket.py "Pocket Network"
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from x402_client import pay_and_fetch  # noqa: E402

AGENTSEARCH_URL = (
    "https://agent.pocket.network/v1/agentsearch-web-search-v1/v1/search"
)
# $0.005 per call = 5000 atomic USDC units (6 decimals). Cap at exactly
# the listed price so a changed price fails closed instead of overpaying.
MAX_AMOUNT_ATOMIC = 5000


def main() -> int:
    if os.environ.get("X402_CONFIRM_MAINNET_PAYMENT") != "1":
        print("Refusing to run: this spends real USDC ($0.005) on Base mainnet.")
        print("Set X402_CONFIRM_MAINNET_PAYMENT=1 only if you mean to pay.")
        return 2
    private_key = os.environ.get("X402_PRIVATE_KEY", "")
    if not private_key:
        print("Set X402_PRIVATE_KEY in your environment first.")
        return 2
    query = sys.argv[1] if len(sys.argv) > 1 else "Pocket Network"
    result = pay_and_fetch(
        AGENTSEARCH_URL,
        private_key,
        method="POST",
        json_body={"query": query, "max_results": 1},
        max_amount=MAX_AMOUNT_ATOMIC,
        allow_mainnet=True,
    )
    print(f"Paid {result.amount_atomic / 1e6:.6f} USDC on {result.network} "
          f"to {result.pay_to}")
    print(f"HTTP {result.status_code} body: {json.dumps(result.body)[:2000]}")
    print(f"Settlement: {json.dumps(result.payment_response)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
