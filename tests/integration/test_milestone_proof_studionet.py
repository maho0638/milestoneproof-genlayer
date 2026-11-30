import hashlib
import json
import os
import re
from pathlib import Path

import pytest
from genlayer_py.provider import GenLayerProvider
from gltest import get_gl_client
from gltest.assertions import tx_execution_succeeded
from gltest_cli.config.general import get_general_config

RPC = "https://studio.genlayer.com/api"
CHAIN_ID = 61999
MAX_FEE = 10**18
ACCOUNT_OFFSET = 0
PROOF = Path("studionet-proof.jsonl")

def record(**entry):
    with PROOF.open("a") as f:
        f.write(json.dumps(entry, default=str)+"\n")
    print("PROOF="+json.dumps(entry, default=str), flush=True)

def rpc(method, params):
    return GenLayerProvider(RPC).make_request(method, params)["result"]

def fees_for(account):
    config = rpc("sim_getFeeConfig", [])
    assert config["enabled"] is True
    fees = config["defaultFees"]
    fee = int(fees["feeValue"])
    distribution = fees["distribution"]
    assert 0 < fee <= MAX_FEE, "Fee exceeds per-transaction test-token safety cap"
    assert int(distribution["executionBudgetPerRound"]) >= int(config["policy"]["genvmStartBudgetFloor"])
    assert len(distribution["rotations"]) == int(distribution["appealRounds"])+1
    for key in ("leaderTimeunitsAllocation","validatorTimeunitsAllocation","executionBudgetPerRound","maxPriceGenPerTimeUnit","storageFeeMaxGasPrice","receiptFeeMaxGasPrice"):
        assert int(distribution[key]) > 0, key
    balance = int(str(rpc("eth_getBalance", [str(account.address),"latest"])),0)
    assert balance >= fee, "Insufficient Studio test tokens"
    record(fee_wei=fee, sender=str(account.address), balance_wei=balance)
    return fees

def preflight(accounts, count):
    assert os.environ.get("GITHUB_RUN_ATTEMPT") == "1", "No blind reruns of live writes"
    assert get_general_config().get_network_name() == "studionet"
    assert not get_general_config().get_leader_only()
    assert int(str(rpc("eth_chainId", [])), 0) == CHAIN_ID
    selected = accounts[ACCOUNT_OFFSET:ACCOUNT_OFFSET+count]
    assert len(selected) == count
    assert len({str(a.address).lower() for a in selected}) == count
    record(chain_id=CHAIN_ID, accounts=[str(a.address) for a in selected], sdk="0.19.2")
    # Fund only the already recorded Studio test accounts, never create wallets.
    expected = ["0xfe003df42de86189eb9cdc6101a4f046b5037146","0x0bbef5bf7b16cdbdc87665ac354acf28f8d3f8f0","0x6f65031018393dd27624541a5a4f83ca39c58e19"]
    assert [str(a.address).lower() for a in selected] == expected, "Existing account identities changed"
    target = 10**16
    for account in selected:
        address = str(account.address)
        before = int(str(rpc("eth_getBalance", [address, "latest"])), 0)
        if before < target:
            amount = target - before
            # Official built-in Studio faucet; one call per underfunded account.
            tx = rpc("sim_fundAccount", [address, amount])
            record(faucet_tx=tx, account=address, amount_wei=amount)
            assert isinstance(tx, str) and re.fullmatch(r"0x[0-9a-fA-F]{64}", tx)
        after = int(str(rpc("eth_getBalance", [address, "latest"])), 0)
        record(account=address, before_wei=before, after_wei=after)
        assert after >= target, "Faucet balance not verified; stop before deployment"
    client = get_gl_client()
    original = client.provider.make_request
    def traced(method, params):
        response = original(method, params)
        if str(method) == "eth_sendRawTransaction":
            # Save only the returned public hash, never signed payloads or keys.
            record(outer_tx=response.get("result"))
        return response
    client.provider.make_request = traced
    return selected

def verify(label, h, semantic=False):
    assert re.fullmatch(r"0x[0-9a-fA-F]{64}", str(h)), "Missing consensus ID"
    record(label=label, submitted_tx=h)
    client = get_gl_client()
    client.wait_for_finalization(transaction_hash=h, interval=5000, retries=360)
    tx = rpc("eth_getTransactionByHash",[h])
    status = tx.get("status")
    consensus = tx.get("consensus_data") or {}
    counts = {}
    for vote in (consensus.get("votes") or {}).values():
        key = str(vote).lower()
        counts[key] = counts.get(key,0)+1
    leader = consensus.get("leader_receipt") or []
    execution = leader[0].get("execution_result") if isinstance(leader,list) and leader else None
    record(label=label, tx_hash=h, status=status, execution_result=execution, validator_votes=counts)
    assert str(status).upper() in ("FINALIZED","7"), status
    assert execution == "SUCCESS", execution
    if semantic:
        assert counts.get("agree",0) >= 3, counts
    return tx

class Bound:
    def __init__(self,address,account):
        self.address,self.account=address,account
    def connect(self,account):
        return Bound(self.address,account)
    def __getattr__(self,method):
        class View:
            def __init__(self,call):
                self.call=call
        def bind(args=None):
            return View(lambda: get_gl_client().read_contract(address=self.address,function_name=method,args=args or [],account=self.account))
        return bind

def deploy(stem, account):
    path=Path(f"contracts/{stem}.py")
    code=path.read_bytes()
    record(source_sha256=hashlib.sha256(code).hexdigest())
    h=get_gl_client().deploy_contract(code=code.decode("utf-8"),args=[],account=account,leader_only=False,fees=fees_for(account))
    tx=verify("DEPLOY",h)
    address=(tx.get("tx_data_decoded") or {}).get("contract_address") or (tx.get("data") or {}).get("contract_address") if isinstance(tx.get("data"),dict) else (tx.get("tx_data_decoded") or {}).get("contract_address")
    assert isinstance(address,str) and re.fullmatch(r"0x[0-9a-fA-F]{40}",address), "Deployment address not available; do not redeploy blindly"
    record(contract=address,deploy_tx=h)
    return Bound(address,account)

def write(contract,method,args,semantic=False):
    h=get_gl_client().write_contract(address=contract.address,function_name=method,args=args,account=contract.account,leader_only=False,value=0,fees=fees_for(contract.account))
    return verify(method.upper(),h,semantic)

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
