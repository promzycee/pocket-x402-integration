# Proof: S2-HI-01 x402 integration

Date: 19 Dec 2026. Network: Base Sepolia testnet, chain ID 84532. No mainnet funds were used or requested. Test USDC has no monetary value.

## What was built

- `x402_client.py`: paying client. Requests a paid resource, parses the HTTP 402 challenge (x402 v1 body and v2 header), enforces testnet-only and a spend cap, signs EIP-3009 `TransferWithAuthorization`, retries with the payment header, returns the resource and settlement receipt.
- `x402_server.py`: resource server selling `GET /weather` for 0.001 test USDC, verifying and settling through the public x402.org facilitator.
- `tests/test_x402_client.py`: 8 offline tests.
- `guide.md`: clean machine setup, faucet steps, live payment, own server, Pocket mainnet mapping.

## Facilitator verified live, 19 Dec 2026 07:15 UTC

Command:

```bash
curl -s https://x402.org/facilitator/supported
```

Relevant result: scheme `exact` on `eip155:84532` for x402Version 2, and scheme `exact` on `base-sepolia` for x402Version 1. The public facilitator is testnet only and needs no signup.

## Live 402 challenge from a real external service, 19 Dec 2026 07:16 UTC

Command:

```bash
curl -si https://www.paydirect.com/api/x402/weather
```

Result: `HTTP/1.1 402 Payment Required` with body:

```json
{"x402Version":1,"error":"X-PAYMENT header is required","accepts":[{"scheme":"exact","network":"base-sepolia","maxAmountRequired":"1000","resource":"https://www.paydirect.com/api/x402/weather","description":"Real-time weather data","mimeType":"application/json","payTo":"0x5accED5F1Cc3E80058D968FF6DC663bCFd04A5e1","maxTimeoutSeconds":300,"asset":"0x036CbD53842c5426634e7929541eC2318f3dCF7e","outputSchema":{"input":{"type":"http","method":"GET","discoverable":true}},"extra":{"name":"USDC","version":"2"}}]}
```

Price: 1000 atomic units, 0.001 test USDC. Asset is the Base Sepolia USDC contract.

## Signing verified against the facilitator, 19 Dec 2026 07:19 UTC

A fresh testnet-only payer wallet was generated locally. Public address: `0xe4b341b8c15f914c5540e5Dab4FA37c5F2909848`. The private key is stored outside this repo with restricted file permissions and appears nowhere in this repo, logs, or chat.

The client signed the EIP-3009 authorization for the live requirement above and submitted it to the facilitator verify endpoint:

```bash
POST https://x402.org/facilitator/verify
{"x402Version":1,"paymentPayload":{...},"paymentRequirements":{...}}
```

Facilitator response, HTTP 200:

```json
{"isValid":false,"invalidReason":"invalid_exact_evm_insufficient_balance","payer":"0xe4b341b8c15f914c5540e5Dab4FA37c5F2909848"}
```

This is the expected result for an unfunded wallet, and it proves the important part: the facilitator accepted the signature format, domain, amount, recipient, and validity window, recovered the correct payer, and rejected only on balance. On chain balance check the same minute, `eth_call balanceOf` on the Base Sepolia USDC contract via https://sepolia.base.org, returned 0.

## Tests, 19 Dec 2026

```bash
.venv/bin/python -m unittest discover -s tests -v
```

Result: 8 tests ran, all passed. Coverage: v1 and v2 challenge parsing, non-402 rejection, spend cap rejection, mainnet rejection by default, EIP-712 signature recovery to the payer, payment header shape.

## Faucet funding (completed 19 Dec 2026)

The payer wallet was funded with 20 test USDC from the Circle faucet at https://faucet.circle.com, selecting USDC and Base Sepolia for payer address `0xe4b341b8c15f914c5540e5Dab4FA37c5F2909848`. The HTTP 200 body, settlement transaction hash, and timestamps are recorded in the funded settlement section below.

## Limitations, stated plainly

- Settlement completed on Base Sepolia testnet on 19 Dec 2026, see funded settlement section. No mainnet payment was made.
- The default paid target is a third party demo endpoint on testnet. The included server provides the same flow against a self hosted endpoint if that demo goes offline.
- Pocket Agentic Portal services are mainnet paid per call. No Pocket testnet x402 route was found, so this integration proves the x402 flow on Base Sepolia and includes a concrete adaptation example for Pocket AgentSearch (`examples/agentsearch_pocket.py`, endpoint, price, networks, and request shape checked against the official service card on 20 Dec 2026). That example is labelled as an example. No mainnet payment was made. Paid pay per call is the production route. The free public endpoint is a limited trial.
- The client implements scheme `exact` with EIP-3009 tokens. Permit2 and other schemes are out of scope.

## Funded settlement completed, 19 Dec 2026 07:21 UTC

The Circle faucet sent 20 test USDC on Base Sepolia to payer `0xe4b341b8c15f914c5540e5Dab4FA37c5F2909848` at about 07:20 UTC on 19 Dec 2026.

Balance before payment, checked on chain at 07:20:54 UTC via `eth_call balanceOf` on the Base Sepolia USDC contract `0x036CbD53842c5426634e7929541eC2318f3dCF7e`: 20000000 atomic units, 20.000000 test USDC.

Command run at 07:20:56 UTC, finished 07:21:00 UTC, exit code 0:

```bash
X402_RESOURCE_URL=https://www.paydirect.com/api/x402/weather .venv/bin/python x402_client.py
```

Output:

```text
Payer: 0xe4b341b8c15f914c5540e5Dab4FA37c5F2909848
Resource: https://www.paydirect.com/api/x402/weather
Base Sepolia test USDC balance: 20.000000
Paid 0.001000 test USDC on base-sepolia to 0x5accED5F1Cc3E80058D968FF6DC663bCFd04A5e1
HTTP 200 body: {"source": "PayDirect x402 Weather API", "protocol": "x402", "data": {"city": "New York", "temp": 45, "condition": "Cloudy", "humidity": 65, "tempF": 45, "tempC": 7, "timestamp": "2026-12-19T07:21:01.433Z"}}
Settlement: {"success": true, "transaction": "0xc3bf43202380a9c3c8aac488062b131beed04cdc8c88a135c16d5bc04e4fcd0a", "network": "base-sepolia", "payer": "0xe4b341b8c15f914c5540e5Dab4FA37c5F2909848"}
```

Settlement transaction hash: `0xc3bf43202380a9c3c8aac488062b131beed04cdc8c88a135c16d5bc04e4fcd0a`
Explorer: https://sepolia.basescan.org/tx/0xc3bf43202380a9c3c8aac488062b131beed04cdc8c88a135c16d5bc04e4fcd0a

On chain verification at 07:21:03 UTC: transaction receipt status 1 (success), block 73714965. The USDC Transfer log shows 1000 atomic units, 0.001 test USDC, from payer `0xe4b341b8c15f914c5540e5Dab4FA37c5F2909848` to `0x5accED5F1Cc3E80058D968FF6DC663bCFd04A5e1`. The facilitator submitted the transaction, so the payer paid no gas.

Balance after payment, checked on chain at 07:21:06 UTC: 19999000 atomic units, 19.999000 test USDC. Exactly 0.001 test USDC was spent.

End to end flow now proven live: HTTP 402 challenge, requirement selection, spend cap and testnet checks, EIP-3009 signing, payment header retry, HTTP 200 resource, facilitator settlement on Base Sepolia with a public transaction hash.
