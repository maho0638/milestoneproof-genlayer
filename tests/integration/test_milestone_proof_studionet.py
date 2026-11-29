import hashlib
import json
import re
import urllib.request
from pathlib import Path

import pytest
from gltest import get_contract_factory
from gltest.assertions import tx_execution_succeeded
from gltest.types import TransactionStatus
from gltest.utils import extract_contract_address
from gltest_cli.config.general import get_general_config

RPC = "https://studio.genlayer.com/api"
CHAIN_ID = 61999
WAIT = dict(wait_interval=10000, wait_retries=180, wait_transaction_status=TransactionStatus.FINALIZED, consensus_max_rotations=4)

def rpc(method, params):
    req = urllib.request.Request(RPC, data=json.dumps({"jsonrpc":"2.0","method":method,"params":params,"id":1}).encode(), headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req, timeout=40) as response:
        doc = json.load(response)
    if "error" in doc:
        raise RuntimeError(f"{method}: {doc['error']}")
    return doc["result"]

def preflight(accounts, count):
    assert get_general_config().get_network_name() == "studionet"
    assert not get_general_config().get_leader_only(), "Leader-only is not real consensus"
    chain = rpc("eth_chainId", [])
    assert int(chain, 16) == CHAIN_ID
    assert len(accounts) >= count
    selected = accounts[:count]
    assert len({str(a.address).lower() for a in selected}) == count
    return selected

def verify_receipt(label, receipt, semantic=False):
    h = str(receipt.get("hash") or receipt.get("transaction_hash") or "")
    assert re.fullmatch(r"0x[0-9a-fA-F]{64}", h), "Missing hash"
    print(f"TX_{label}={h}", flush=True)
    assert tx_execution_succeeded(receipt), f"{label}: unsuccessful execution"
    tx = rpc("eth_getTransactionByHash", [h])
    assert isinstance(tx, dict)
    status = tx.get("status")
    assert str(status).upper() in ("FINALIZED", "7"), f"Not finalized: {status}"
    votes = (tx.get("consensus_data") or {}).get("votes") or {}
    counts = {}
    for vote in votes.values():
        key = str(vote).lower()
        counts[key] = counts.get(key, 0) + 1
    if semantic:
        assert counts.get("agree", 0) >= 3, f"Missing validator majority: {counts}"
    entry = {"tx_hash": h, "status": status, "validator_votes": counts, "semantic": semantic}
    with Path("studionet-proof.jsonl").open("a") as f:
        f.write(json.dumps({"label":label, **entry})+"\n")
    print("FINALIZED_"+label+"="+json.dumps(entry), flush=True)
    return h

def deploy(stem, account):
    path = Path(f"contracts/{stem}.py")
    factory = get_contract_factory(contract_file_path=path)
    receipt = factory.deploy_contract_tx(account=account, **WAIT)
    verify_receipt("DEPLOY", receipt)
    address = extract_contract_address(receipt)
    print("CONTRACT="+str(address), flush=True)
    with Path("studionet-proof.jsonl").open("a") as f:
        f.write(json.dumps({"contract":str(address),"source_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),"chain_id":CHAIN_ID})+"\n")
    return factory.build_contract(contract_address=address, account=account)

def write(contract, method, args, semantic=False):
    result = getattr(contract, method)(args=args).transact(**WAIT)
    return verify_receipt(method.upper(), result, semantic)

@pytest.mark.integration
def test_milestoneproof_studionet(accounts):
    sponsor, worker, reviewer = preflight(accounts, 3)
    c = deploy("milestone_proof", sponsor)
    w, r = c.connect(account=worker), c.connect(account=reviewer)
    key = "live_milestone_v1"
    deliverable = "Implement a validated data parser with strict schema checking, reproducible fixtures, deterministic output and explicit errors for invalid records."
    rubric = "The candidate must explain parser schema validation, reproducible tests, handling of malformed data, and examples of expected deterministic output."
    evidence = "The implemented parser validates every input field, rejects invalid records, produces stable outputs, and includes documented fixtures plus reproducible tests. Example: a valid record returns the same normalized data on every run; invalid types raise an explicit validation error."
    state = lambda: json.loads(c.get_milestone(args=[key]).call())
    write(c, "create_milestone", [key, str(worker.address), str(reviewer.address), deliverable, rubric])
    assert state()["status"] == "INVITED"
    write(w, "accept_invitation", [key])
    assert state()["status"] == "ACTIVE"
    write(w, "submit_evidence", [key, evidence], semantic=True)
    assert state()["status"] == "REVIEW" and state()["last_verdict"] == "ALIGNED", state()
    write(r, "review_evidence", [key, True, "Test reviewer confirms the supplied example meets the frozen rubric."])
    assert state()["status"] == "ACCEPTED"
    assert int(c.get_active_total().call()) == 0
    print("LIVE_PROOF=ACCEPTED", flush=True)
