"""Minimal x402 resource server (seller side) for S2-HI-01.

Serves one paid endpoint, GET /weather, priced in Base Sepolia test USDC.
Unpaid requests get HTTP 402 with x402 v1 payment requirements. Paid
requests are verified and settled through the public x402.org facilitator
(testnet only), then the resource is returned with an X-PAYMENT-RESPONSE
header carrying the settlement result, including the transaction hash.

The server holds no private key. X402_PAY_TO is only a receiving address.
"""
from __future__ import annotations

import base64
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

import requests

FACILITATOR = os.environ.get("X402_FACILITATOR_URL", "https://x402.org/facilitator")
PAY_TO = os.environ.get("X402_PAY_TO", "")
PRICE_ATOMIC = int(os.environ.get("X402_PRICE_ATOMIC", "1000"))  # 0.001 USDC
USDC = "0x036CbD53842c5426634e7929541eC2318f3dCF7e"
PORT = int(os.environ.get("PORT", "4021"))


def requirements(resource: str) -> dict:
    return {
        "scheme": "exact",
        "network": "base-sepolia",
        "maxAmountRequired": str(PRICE_ATOMIC),
        "resource": resource,
        "description": "Pocket x402 demo weather data, paid per call",
        "mimeType": "application/json",
        "payTo": PAY_TO,
        "maxTimeoutSeconds": 300,
        "asset": USDC,
        "extra": {"name": "USDC", "version": "2"},
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep logs clean, never log payment headers
        pass

    def _send_json(self, code: int, obj: dict, extra_headers: dict | None = None):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/weather":
            self._send_json(404, {"error": "not found"})
            return
        resource = f"http://{self.headers.get('Host', 'localhost')}/weather"
        req = requirements(resource)
        payment = self.headers.get("X-PAYMENT")
        if not payment:
            self._send_json(402, {
                "x402Version": 1,
                "error": "X-PAYMENT header is required",
                "accepts": [req],
            })
            return
        try:
            payload = json.loads(base64.b64decode(payment).decode())
        except Exception:
            self._send_json(400, {"error": "invalid X-PAYMENT header"})
            return
        facilitator_body = {
            "x402Version": 1,
            "paymentPayload": payload,
            "paymentRequirements": req,
        }
        verify = requests.post(f"{FACILITATOR}/verify", json=facilitator_body, timeout=60)
        verify_data = verify.json() if verify.headers.get("content-type", "").startswith("application/json") else {}
        if not verify_data.get("isValid"):
            self._send_json(402, {"x402Version": 1, "error": "payment invalid",
                                  "detail": verify_data, "accepts": [req]})
            return
        settle = requests.post(f"{FACILITATOR}/settle", json=facilitator_body, timeout=120)
        settle_data = settle.json() if settle.headers.get("content-type", "").startswith("application/json") else {}
        if not settle_data.get("success"):
            self._send_json(402, {"x402Version": 1, "error": "settlement failed",
                                  "detail": settle_data, "accepts": [req]})
            return
        receipt = base64.b64encode(json.dumps(settle_data).encode()).decode()
        self._send_json(200, {
            "city": "Kano",
            "condition": "sunny",
            "temperatureC": 34,
            "note": "Demo data unlocked by an x402 testnet payment.",
        }, {"X-PAYMENT-RESPONSE": receipt})


def main() -> int:
    if not PAY_TO:
        print("Set X402_PAY_TO to the receiving address first.")
        return 2
    print(f"x402 demo server on http://localhost:{PORT}/weather "
          f"price {PRICE_ATOMIC / 1e6:.6f} test USDC, payTo {PAY_TO}")
    HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
