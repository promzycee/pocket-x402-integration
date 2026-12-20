# Guide: pay for an API call with x402 on Base Sepolia

## What happens, step by step

1. The client sends a normal HTTP request to a paid resource.
2. The server replies `402 Payment Required` with payment requirements: scheme `exact`, network `base-sepolia`, amount in atomic USDC units, the `payTo` address, the USDC contract address, and a timeout.
3. The client checks the requirement against its safety rules: testnet network only, amount at or below the spend cap.
4. The client signs an EIP-3009 `TransferWithAuthorization` as EIP-712 typed data. Domain name `USDC`, version `2`, chain ID 84532, verifying contract is the Base Sepolia USDC contract `0x036CbD53842c5426634e7929541eC2318f3dCF7e`. Signing is off chain and costs no gas.
5. The client retries the same request with the signed payload in the `X-PAYMENT` header, base64 encoded JSON. For x402 v2 services it uses the `PAYMENT-SIGNATURE` header and reads the challenge from the `PAYMENT-REQUIRED` header instead.
6. The server forwards the payload and requirements to a facilitator. `POST /verify` checks the signature, balance, amount, recipient, and validity window. `POST /settle` submits `transferWithAuthorization` on chain and waits for confirmation. The facilitator pays the gas. Funds move directly from payer to `payTo`.
7. The server returns `200` with the resource and an `X-PAYMENT-RESPONSE` header, base64 JSON holding the settlement result, including the transaction hash and payer address.

## Setup from a clean machine

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
```

Expected: 9 tests pass, covering challenge parsing for x402 v1 and v2, spend cap and mainnet rejection, Pocket AgentSearch network selection (Base picked over Tempo), signature recovery to the payer address, and payment header shape.

## Wallet and faucet

Use a fresh wallet that will only ever hold testnet tokens. Export its private key into the environment for the session only:

```bash
export X402_PRIVATE_KEY=0xYOUR_TESTNET_ONLY_KEY
```

Fund the address with test USDC:

1. Open https://faucet.circle.com
2. Select USDC and Base Sepolia.
3. Paste the wallet address and send. Complete the captcha.
4. It sends 20 test USDC, once per address every 2 hours. No account needed. No test ETH is needed for the payer, because the facilitator submits the settlement transaction and pays gas.

Check the balance any time:

```bash
curl -s -X POST https://sepolia.base.org -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"eth_call","params":[{"to":"0x036CbD53842c5426634e7929541eC2318f3dCF7e","data":"0x70a08231000000000000000000000000YOUR_ADDRESS_WITHOUT_0X"},"latest"]}'
```

## Pay a live service

```bash
.venv/bin/python x402_client.py
```

Default target is the public PayDirect demo endpoint, `https://www.paydirect.com/api/x402/weather`, priced at 1000 atomic units, 0.001 test USDC. A successful run prints the payer, balance, amount paid, the HTTP 200 body, and the settlement JSON with the transaction hash. Look the hash up at https://sepolia.basescan.org to see the USDC transfer.

Change target or cap:

```bash
export X402_RESOURCE_URL=https://example.com/paid-endpoint
export X402_MAX_AMOUNT=10000
```

## Run your own paid endpoint

```bash
export X402_PAY_TO=0xYOUR_RECEIVING_ADDRESS
.venv/bin/python x402_server.py
```

The server uses the public facilitator at `https://x402.org/facilitator`, testnet only, no signup. Check what it supports:

```bash
curl -s https://x402.org/facilitator/supported
```

It lists scheme `exact` on `eip155:84532` for x402 v2 and on `base-sepolia` for x402 v1.

## Concrete adaptation: Pocket Agentic Portal AgentSearch

This is a worked example, not theory. It adapts this exact client to a real Pocket Agentic Portal service. No mainnet payment was made while preparing it. The settled proof in `proof.md` is Base Sepolia testnet only. The AgentSearch request and response shapes below are the example from the official service card, labelled as an example.

Service card, checked 20 Dec 2026: https://agent.pocket.network/services/agentsearch-web-search-v1

- Service: AgentSearch, web search built for agents, status Serving
- Endpoint: `POST https://agent.pocket.network/v1/agentsearch-web-search-v1/v1/search`
- Price: $0.005 per call, which is 5000 atomic USDC units (USDC has 6 decimals)
- Networks payable on: Base (`eip155:8453`) and Tempo (`eip155:4217`)
- Request body: `{"query": "Pocket Network", "max_results": 1}`
- No account, no API key. The first call returns `402 Payment Required` with the terms. Sign for those terms and retry the same request with the payment attached.

### What changes from the testnet demo, and what does not

| Setting | Base Sepolia demo (settled proof) | Pocket AgentSearch (this example) |
|---|---|---|
| Resource URL | `https://www.paydirect.com/api/x402/weather` | `https://agent.pocket.network/v1/agentsearch-web-search-v1/v1/search` |
| Method and body | `GET`, no body | `POST`, JSON body `{"query": ..., "max_results": 1}` |
| Network in the 402 challenge | `base-sepolia`, chain ID 84532 | `eip155:8453` (Base mainnet), chain ID 8453 |
| Amount | 1000 atomic units, 0.001 test USDC | 5000 atomic units, $0.005 USDC |
| Spend cap | `X402_MAX_AMOUNT=10000` default | `max_amount=5000`, exactly the listed price, so a price change fails closed |
| Mainnet guard | `allow_mainnet=False` | `allow_mainnet=True`, set deliberately |
| `payTo`, `asset`, amount | Read from the 402 challenge | Read from the 402 challenge, never hardcoded |
| Signing | EIP-3009 `TransferWithAuthorization`, EIP-712 domain from the challenge `extra` fields | Identical code path, only the chain ID and verifying contract come from the new challenge |
| Payment header and receipt | `X-PAYMENT` or `PAYMENT-SIGNATURE`, settlement JSON in the response header | Identical handling |

One real detail: the AgentSearch card lists two payable networks, Base and Tempo. This client signs for Base only, so `select_requirement` skips networks it has no chain ID for and picks the Base requirement from the `accepts` list. A test covers exactly this case.

### The adapted call

Runnable version: `examples/agentsearch_pocket.py`. It refuses to run unless you confirm mainnet payment explicitly, because it spends real USDC.

```bash
export X402_PRIVATE_KEY=0xYOUR_MAINNET_WALLET_KEY
export X402_CONFIRM_MAINNET_PAYMENT=1
.venv/bin/python examples/agentsearch_pocket.py "Pocket Network"
```

The core of that script is one call into the same client used for the settled testnet proof:

```python
from x402_client import pay_and_fetch

result = pay_and_fetch(
    "https://agent.pocket.network/v1/agentsearch-web-search-v1/v1/search",
    private_key,
    method="POST",
    json_body={"query": "Pocket Network", "max_results": 1},
    max_amount=5000,        # $0.005, fail closed if the price changes
    allow_mainnet=True,     # deliberate: this is production, not testnet
)
print(result.amount_atomic, result.network, result.pay_to)
print(result.body)          # search results as one JSON object
print(result.payment_response)  # settlement receipt with transaction hash
```

### Step by step, what the developer's agent does

1. `POST` the search body to the AgentSearch endpoint with no payment attached.
2. Pocket replies `402 Payment Required`. The challenge `accepts` list carries the terms: scheme `exact`, network `eip155:8453`, amount `5000`, plus the `payTo` address and USDC `asset` contract for that service. Read all of them from the challenge. Do not hardcode `payTo` or `asset`, they can differ per service.
3. The client checks the requirement against its rules: scheme `exact`, a network it can sign for, amount at or below the 5000 cap. If Pocket ever raises the price above the cap, the client refuses before signing instead of overpaying.
4. The client signs EIP-3009 `TransferWithAuthorization` for 5000 atomic units to the challenge `payTo`, EIP-712 domain name and version from the challenge `extra` fields, chain ID 8453, verifying contract set to the challenge `asset`. Signing is off chain and costs no gas.
5. The client retries the identical `POST` with the signed payload in the payment header (`X-PAYMENT` for x402 v1, `PAYMENT-SIGNATURE` for v2).
6. Pocket verifies and settles through its production settlement route, then returns `200` with the search results as one JSON object and a settlement receipt in the response header. Record the transaction hash from that receipt as your payment proof, the same way `proof.md` records the Base Sepolia settlement hash.

Example response shape from the official service card (example only, not a payment made by this repo): a JSON object with a `portal` block naming `serviceId: agentsearch-web-search-v1` and a `data` block carrying the `query` and the search results.

### Adapting to any other Pocket service

Pick the service in the catalogue at https://agent.pocket.network/services, open its card, and change three things in the script: the endpoint URL, the JSON body shape from the card, and `max_amount` to the listed price in atomic units ($0.005 is 5000, $0.025 is 25000). Everything else, challenge parsing, network selection, signing, header, receipt, is already handled by `x402_client.py`.

Paid pay per call is the production route. The free Pocket public endpoint is a limited trial with tight rate limits, not a substitute for this.

## Troubleshooting

- `invalid_exact_evm_insufficient_balance` from the facilitator: the signature is valid but the wallet has no test USDC yet. Fund it from the Circle faucet and retry. Each retry signs a fresh nonce, so nothing is double charged.
- `no acceptable payment requirement`: the service asked for a network other than Base Sepolia, a scheme other than `exact`, or an amount above your cap. Read the offered requirements in the error before raising anything.
- 402 again after paying: the authorization may have expired. `validBefore` is set from the requirement timeout, 300 seconds by default. Retry promptly and check the system clock.
