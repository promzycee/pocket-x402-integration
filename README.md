# Pocket x402 Pay Per Call Client

A working x402 payment integration built for Pocket Network Season 2 quest S2-HI-01, Build a Working x402 Integration, 500 XP.

An AI agent should be able to buy data the way it buys compute: per call, over plain HTTP, with no account, no API key, and no subscription. That is what x402 does, and it is the same direction Pocket Network is taking with paid pay per call access through the Agentic Portal. Paid pay per call is the production route. The free public endpoint is a limited trial with tight rate limits, not the product.

This repo contains both sides of the flow:

- `x402_client.py`, a paying client. It requests a paid resource, receives HTTP 402 with payment requirements, signs an EIP-3009 `TransferWithAuthorization` in test USDC on Base Sepolia, retries with the payment header, and prints the resource plus the settlement receipt. Signing is gasless for the payer. The facilitator submits the transaction.
- `x402_server.py`, a minimal resource server. It sells one endpoint, `GET /weather`, for 0.001 test USDC, and verifies and settles payments through the public x402.org facilitator, which supports Base Sepolia testnet.

## Quick start

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
```

Create a fresh testnet-only wallet. Never use a wallet that holds real funds, and never put a private key in code or in this repo. The key is read only from the environment.

Fund the wallet address with Base Sepolia test USDC from the Circle faucet: https://faucet.circle.com (select USDC, then Base Sepolia, paste the address). It sends 20 test USDC per address every 2 hours and needs no account. Test USDC has no monetary value.

Then pay a live x402 service:

```bash
export X402_PRIVATE_KEY=0xYOUR_TESTNET_ONLY_KEY
.venv/bin/python x402_client.py
```

By default the client pays the public PayDirect demo weather endpoint, 0.001 test USDC per call on Base Sepolia. Point it anywhere with `X402_RESOURCE_URL`.

Or run the included server and pay yourself:

```bash
export X402_PAY_TO=0xYOUR_RECEIVING_ADDRESS
.venv/bin/python x402_server.py
# in a second terminal
export X402_RESOURCE_URL=http://localhost:4021/weather
export X402_PRIVATE_KEY=0xYOUR_TESTNET_ONLY_KEY
.venv/bin/python x402_client.py
```

## Safety defaults

- Testnet only. The client refuses any network except Base Sepolia unless `X402_ALLOW_MAINNET=1` is set explicitly.
- Hard spend cap. `X402_MAX_AMOUNT` defaults to 10000 atomic units, 0.01 USDC. A requirement above the cap is rejected before signing.
- No keys in code. The private key comes only from `X402_PRIVATE_KEY` and is never printed or logged.
- The server holds no key at all. `X402_PAY_TO` is only a receiving address.

## How it maps to Pocket, concrete example

Pocket Agentic Portal services are paid per call on mainnet. `examples/agentsearch_pocket.py` is the concrete adaptation to a real service, AgentSearch web search: `POST https://agent.pocket.network/v1/agentsearch-web-search-v1/v1/search`, $0.005 per call, payable on Base (`eip155:8453`) and Tempo (`eip155:4217`), body `{"query": "Pocket Network", "max_results": 1}`. Same client, same 402 parsing, EIP-3009 signing, payment header, and receipt handling. Only the URL, method and JSON body, network, and spend cap (5000 atomic units, exactly the listed price) change. The `payTo`, `asset`, and amount are read from the service 402 challenge at runtime, never hardcoded. The script refuses to run without explicit mainnet confirmation, and no mainnet payment was made preparing it. The settled proof is Base Sepolia testnet. See the AgentSearch section in `guide.md` for the full step by step and `proof.md` for the recorded settlement evidence.
