"""x402 paying client for Pocket Network quest S2-HI-01.

Flow: request a paid resource, receive HTTP 402 with payment requirements,
sign an EIP-3009 TransferWithAuthorization (gasless for the payer), retry
with the payment header, receive the resource plus a settlement receipt.

Safety defaults:
- Only Base Sepolia testnet is allowed unless X402_ALLOW_MAINNET=1.
- A hard spend cap (X402_MAX_AMOUNT, atomic units) rejects expensive calls.
- The private key comes only from the X402_PRIVATE_KEY environment variable.
  It is never printed, logged, or written to disk by this code.
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import time
from dataclasses import dataclass

import requests
from eth_account import Account
from eth_account.messages import encode_typed_data

TESTNET_NETWORKS = {"base-sepolia", "eip155:84532"}
CHAIN_IDS = {"base-sepolia": 84532, "eip155:84532": 84532,
             "base": 8453, "eip155:8453": 8453}
BASE_SEPOLIA_USDC = "0x036CbD53842c5426634e7929541eC2318f3dCF7e"


class X402Error(Exception):
    pass


@dataclass
class PaymentResult:
    status_code: int
    body: object
    payment_response: dict | None
    challenge: dict
    amount_atomic: int
    network: str
    pay_to: str
    payer: str


def _b64encode_json(obj: dict) -> str:
    return base64.b64encode(json.dumps(obj, separators=(",", ":")).encode()).decode()


def _b64decode_json(text: str) -> dict:
    return json.loads(base64.b64decode(text).decode())


def parse_challenge(status_code: int, headers: dict, body_text: str) -> dict:
    """Parse an x402 challenge from a 402 response (v1 body or v2 header)."""
    if status_code != 402:
        raise X402Error(f"expected HTTP 402, got {status_code}")
    lowered = {k.lower(): v for k, v in headers.items()}
    if "payment-required" in lowered:  # x402 v2
        return _b64decode_json(lowered["payment-required"])
    try:
        data = json.loads(body_text)
    except json.JSONDecodeError as exc:
        raise X402Error("402 response was not JSON and had no PAYMENT-REQUIRED header") from exc
    if "accepts" not in data:
        raise X402Error("402 response has no accepts list")
    return data


def select_requirement(challenge: dict, max_amount: int, allow_mainnet: bool) -> dict:
    accepts = challenge.get("accepts") or []
    for req in accepts:
        network = req.get("network", "")
        if req.get("scheme") != "exact":
            continue
        if network not in TESTNET_NETWORKS and not allow_mainnet:
            continue
        if network not in CHAIN_IDS:
            continue  # e.g. Tempo on Pocket cards: not signable by this client yet
        amount = int(req.get("maxAmountRequired") or req.get("amount") or 0)
        if amount <= 0 or amount > max_amount:
            continue
        return req
    raise X402Error(
        "no acceptable payment requirement: need scheme exact on Base Sepolia "
        f"at or below the cap of {max_amount} atomic units; offered: "
        + json.dumps(accepts)[:500]
    )


def sign_authorization(private_key: str, requirement: dict, now: int | None = None) -> dict:
    """Sign EIP-3009 TransferWithAuthorization for one requirement."""
    account = Account.from_key(private_key)
    network = requirement["network"]
    chain_id = CHAIN_IDS[network]
    amount = int(requirement.get("maxAmountRequired") or requirement.get("amount"))
    extra = requirement.get("extra") or {}
    valid_after = (now or int(time.time())) - 60
    timeout = int(requirement.get("maxTimeoutSeconds") or 300)
    valid_before = (now or int(time.time())) + timeout
    nonce = "0x" + secrets.token_hex(32)
    authorization = {
        "from": account.address,
        "to": requirement["payTo"],
        "value": str(amount),
        "validAfter": str(valid_after),
        "validBefore": str(valid_before),
        "nonce": nonce,
    }
    typed = {
        "types": {
            "EIP712Domain": [
                {"name": "name", "type": "string"},
                {"name": "version", "type": "string"},
                {"name": "chainId", "type": "uint256"},
                {"name": "verifyingContract", "type": "address"},
            ],
            "TransferWithAuthorization": [
                {"name": "from", "type": "address"},
                {"name": "to", "type": "address"},
                {"name": "value", "type": "uint256"},
                {"name": "validAfter", "type": "uint256"},
                {"name": "validBefore", "type": "uint256"},
                {"name": "nonce", "type": "bytes32"},
            ],
        },
        "primaryType": "TransferWithAuthorization",
        "domain": {
            "name": extra.get("name", "USDC"),
            "version": extra.get("version", "2"),
            "chainId": chain_id,
            "verifyingContract": requirement["asset"],
        },
        "message": {
            "from": authorization["from"],
            "to": authorization["to"],
            "value": amount,
            "validAfter": valid_after,
            "validBefore": valid_before,
            "nonce": nonce,
        },
    }
    signed = Account.sign_message(encode_typed_data(full_message=typed), private_key)
    return {"signature": "0x" + signed.signature.hex().removeprefix("0x"),
            "authorization": authorization}


def build_payment_header(challenge: dict, requirement: dict, signed: dict) -> tuple[str, str]:
    """Return (header name, header value) for the challenge version."""
    version = int(challenge.get("x402Version") or 1)
    if version >= 2:
        payload = {
            "x402Version": 2,
            "accepted": requirement,
            "payload": signed,
        }
        return "PAYMENT-SIGNATURE", _b64encode_json(payload)
    payload = {
        "x402Version": 1,
        "scheme": requirement["scheme"],
        "network": requirement["network"],
        "payload": signed,
    }
    return "X-PAYMENT", _b64encode_json(payload)


def pay_and_fetch(url: str, private_key: str, method: str = "GET",
                  json_body: dict | None = None, max_amount: int = 10_000,
                  allow_mainnet: bool = False, timeout: int = 60,
                  session: requests.Session | None = None) -> PaymentResult:
    """Full x402 flow against one paid URL. Raises X402Error on failure."""
    http = session or requests.Session()
    first = http.request(method, url, json=json_body, timeout=timeout)
    if first.status_code == 200:
        raise X402Error("resource returned 200 without payment; nothing to pay")
    challenge = parse_challenge(first.status_code, dict(first.headers), first.text)
    requirement = select_requirement(challenge, max_amount, allow_mainnet)
    signed = sign_authorization(private_key, requirement)
    header_name, header_value = build_payment_header(challenge, requirement, signed)
    second = http.request(method, url, json=json_body,
                          headers={header_name: header_value}, timeout=timeout)
    payment_response = None
    lowered = {k.lower(): v for k, v in second.headers.items()}
    for key in ("payment-response", "x-payment-response"):
        if key in lowered:
            try:
                payment_response = _b64decode_json(lowered[key])
            except Exception:
                payment_response = {"raw": lowered[key]}
            break
    try:
        body = second.json()
    except ValueError:
        body = second.text
    if second.status_code != 200:
        raise X402Error(f"paid request failed with HTTP {second.status_code}: {str(body)[:500]}")
    return PaymentResult(
        status_code=second.status_code,
        body=body,
        payment_response=payment_response,
        challenge=challenge,
        amount_atomic=int(requirement.get("maxAmountRequired") or requirement.get("amount")),
        network=requirement["network"],
        pay_to=requirement["payTo"],
        payer=signed["authorization"]["from"],
    )


def usdc_balance(address: str, rpc_url: str = "https://sepolia.base.org",
                 token: str = BASE_SEPOLIA_USDC) -> int:
    data = "0x70a08231" + address.lower().removeprefix("0x").rjust(64, "0")
    resp = requests.post(rpc_url, json={
        "jsonrpc": "2.0", "id": 1, "method": "eth_call",
        "params": [{"to": token, "data": data}, "latest"],
    }, timeout=30)
    resp.raise_for_status()
    return int(resp.json()["result"], 16)


def main() -> int:
    url = os.environ.get("X402_RESOURCE_URL",
                         "https://www.paydirect.com/api/x402/weather")
    private_key = os.environ.get("X402_PRIVATE_KEY", "")
    if not private_key:
        print("Set X402_PRIVATE_KEY in your environment first. "
              "Use a fresh testnet-only wallet, never a wallet with real funds.")
        return 2
    max_amount = int(os.environ.get("X402_MAX_AMOUNT", "10000"))
    allow_mainnet = os.environ.get("X402_ALLOW_MAINNET") == "1"
    payer = Account.from_key(private_key).address
    print(f"Payer: {payer}")
    print(f"Resource: {url}")
    try:
        balance = usdc_balance(payer)
        print(f"Base Sepolia test USDC balance: {balance / 1e6:.6f}")
        if balance == 0:
            print("Balance is zero. Fund this address with test USDC first: "
                  "https://faucet.circle.com (select USDC, Base Sepolia).")
            return 3
    except Exception as exc:
        print(f"Balance check skipped: {exc}")
    result = pay_and_fetch(url, private_key, max_amount=max_amount,
                           allow_mainnet=allow_mainnet)
    print(f"Paid {result.amount_atomic / 1e6:.6f} test USDC on {result.network} "
          f"to {result.pay_to}")
    print(f"HTTP {result.status_code} body: {json.dumps(result.body)[:1000]}")
    print(f"Settlement: {json.dumps(result.payment_response)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
