import base64
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from eth_account import Account
from eth_account.messages import encode_typed_data

from x402_client import (X402Error, build_payment_header, parse_challenge,
                         select_requirement, sign_authorization)

# Throwaway key generated for tests only. Never fund it.
TEST_KEY = "0x" + "11" * 32
REQ = {
    "scheme": "exact",
    "network": "base-sepolia",
    "maxAmountRequired": "1000",
    "resource": "https://example.com/weather",
    "description": "test",
    "mimeType": "application/json",
    "payTo": "0x5accED5F1Cc3E80058D968FF6DC663bCFd04A5e1",
    "maxTimeoutSeconds": 300,
    "asset": "0x036CbD53842c5426634e7929541eC2318f3dCF7e",
    "extra": {"name": "USDC", "version": "2"},
}


class TestChallenge(unittest.TestCase):
    def test_parse_v1_body(self):
        body = json.dumps({"x402Version": 1, "accepts": [REQ]})
        challenge = parse_challenge(402, {}, body)
        self.assertEqual(challenge["accepts"][0]["network"], "base-sepolia")

    def test_parse_v2_header(self):
        header = base64.b64encode(json.dumps(
            {"x402Version": 2, "accepts": [REQ]}).encode()).decode()
        challenge = parse_challenge(402, {"PAYMENT-REQUIRED": header}, "")
        self.assertEqual(challenge["x402Version"], 2)

    def test_rejects_non_402(self):
        with self.assertRaises(X402Error):
            parse_challenge(200, {}, "{}")


class TestSelection(unittest.TestCase):
    def test_selects_testnet_within_cap(self):
        req = select_requirement({"accepts": [REQ]}, 10_000, False)
        self.assertEqual(req["payTo"], REQ["payTo"])

    def test_rejects_over_cap(self):
        with self.assertRaises(X402Error):
            select_requirement({"accepts": [REQ]}, 999, False)

    def test_rejects_mainnet_by_default(self):
        mainnet = dict(REQ, network="base")
        with self.assertRaises(X402Error):
            select_requirement({"accepts": [mainnet]}, 10_000, False)

    def test_pocket_agentsearch_picks_base_over_tempo(self):
        # AgentSearch card lists Base (eip155:8453) and Tempo (eip155:4217)
        # at $0.005 = 5000 atomic units. This client signs Base only.
        tempo = dict(REQ, network="eip155:4217", maxAmountRequired="5000")
        base = dict(REQ, network="eip155:8453", maxAmountRequired="5000")
        req = select_requirement({"accepts": [tempo, base]}, 5000, True)
        self.assertEqual(req["network"], "eip155:8453")


class TestSigning(unittest.TestCase):
    def test_signature_recovers_payer(self):
        signed = sign_authorization(TEST_KEY, REQ, now=1_800_000_000)
        auth = signed["authorization"]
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
            "domain": {"name": "USDC", "version": "2", "chainId": 84532,
                       "verifyingContract": REQ["asset"]},
            "message": {
                "from": auth["from"], "to": auth["to"],
                "value": int(auth["value"]),
                "validAfter": int(auth["validAfter"]),
                "validBefore": int(auth["validBefore"]),
                "nonce": auth["nonce"],
            },
        }
        recovered = Account.recover_message(
            encode_typed_data(full_message=typed), signature=signed["signature"])
        self.assertEqual(recovered, Account.from_key(TEST_KEY).address)
        self.assertEqual(auth["value"], "1000")

    def test_v1_header_shape(self):
        signed = sign_authorization(TEST_KEY, REQ, now=1_800_000_000)
        name, value = build_payment_header({"x402Version": 1}, REQ, signed)
        self.assertEqual(name, "X-PAYMENT")
        payload = json.loads(base64.b64decode(value).decode())
        self.assertEqual(payload["x402Version"], 1)
        self.assertEqual(payload["scheme"], "exact")
        self.assertIn("authorization", payload["payload"])


if __name__ == "__main__":
    unittest.main()
