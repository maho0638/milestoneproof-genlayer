"""OFFICIAL genlayer-test Direct Mode — not the fake-SDK local suite.

Requires genlayer-test==0.29.2 and the declared GenVM SDK.
These tests MUST run before any claim of official SDK compatibility.
"""
import json

DELIVERABLE = ('Implement a validated data parser with strict schema checking, reproducible '
               'fixtures, deterministic output and explicit errors for invalid records.')
RUBRIC = ('The candidate must explain parser schema validation, reproducible tests, '
          'handling of malformed data, and examples of expected deterministic output.')
EVIDENCE = ('The implemented parser validates every input field, rejects invalid records, '
            'produces stable outputs, and includes documented fixtures plus reproducible tests.')


def address(wallet):
    return '0x' + wallet.hex()


def deploy(direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie, id='direct_milestone'):
    direct_vm.sender = direct_alice
    c = direct_deploy('contracts/milestone_proof.py', sdk_version='v0.2.16')
    c.create_milestone(id, address(direct_bob), address(direct_charlie), DELIVERABLE, RUBRIC)
    direct_vm.sender = direct_bob
    c.accept_invitation(id)
    return c


def test_direct_aligned_requires_independent_reviewer(direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie):
    c = deploy(direct_vm,direct_deploy,direct_alice,direct_bob,direct_charlie)
    direct_vm.mock_llm(r'(?s).*constrained reviewer of a milestone.*', json.dumps({'verdict':'ALIGNED'}))
    c.submit_evidence('direct_milestone', EVIDENCE)
    assert json.loads(c.get_milestone('direct_milestone'))['status']=='REVIEW'
    assert direct_vm.run_validator() is True
    direct_vm.sender = direct_alice
    with direct_vm.expect_revert('Only independent reviewer'):
        c.review_evidence('direct_milestone',True,'Only the independent reviewer may approve.')
    direct_vm.sender = direct_charlie
    c.review_evidence('direct_milestone',True,'Independent human has reviewed the evidence.')
    assert json.loads(c.get_milestone('direct_milestone'))['status']=='ACCEPTED'
    assert c.get_active_total()==0


def test_direct_validator_disagreement(direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie):
    c=deploy(direct_vm,direct_deploy,direct_alice,direct_bob,direct_charlie)
    direct_vm.mock_llm(r'(?s).*constrained reviewer of a milestone.*', json.dumps({'verdict':'ALIGNED'}))
    c.submit_evidence('direct_milestone',EVIDENCE)
    direct_vm.clear_mocks()
    direct_vm.mock_llm(r'(?s).*constrained reviewer of a milestone.*', json.dumps({'verdict':'INCOMPLETE'}))
    assert direct_vm.run_validator() is False


def test_direct_uncertain_never_approves(direct_vm,direct_deploy,direct_alice,direct_bob,direct_charlie):
    c=deploy(direct_vm,direct_deploy,direct_alice,direct_bob,direct_charlie)
    direct_vm.mock_llm(r'(?s).*constrained reviewer of a milestone.*',json.dumps({'verdict':'UNCERTAIN'}))
    c.submit_evidence('direct_milestone',EVIDENCE)
    assert json.loads(c.get_milestone('direct_milestone'))['status']=='REVISION'
    direct_vm.sender=direct_charlie
    with direct_vm.expect_revert('Not awaiting review'):
        c.review_evidence('direct_milestone',True,'No AI alignment for this submission.')


def test_direct_review_timeout_is_neutral(direct_vm,direct_deploy,direct_alice,direct_bob,direct_charlie):
    direct_vm.warp('2026-11-01T00:00:00Z')
    c=deploy(direct_vm,direct_deploy,direct_alice,direct_bob,direct_charlie)
    direct_vm.mock_llm(r'(?s).*constrained reviewer of a milestone.*',json.dumps({'verdict':'ALIGNED'}))
    c.submit_evidence('direct_milestone',EVIDENCE)
    direct_vm.warp('2026-11-04T00:00:00Z')
    direct_vm.sender=direct_charlie
    with direct_vm.expect_revert('Review deadline elapsed'):
        c.review_evidence('direct_milestone',True,'Reviewing three days late is forbidden.')
    direct_vm.sender=direct_alice
    c.expire_unfinished('direct_milestone')
    assert json.loads(c.get_milestone('direct_milestone'))['status']=='EXPIRED'


def test_direct_invitation_expiry_and_reuse(direct_vm,direct_deploy,direct_alice,direct_bob,direct_charlie):
    direct_vm.warp('2026-11-01T00:00:00Z')
    direct_vm.sender=direct_alice
    c=direct_deploy('contracts/milestone_proof.py', sdk_version='v0.2.16')
    for i in range(3):
        c.create_milestone('direct_invite_'+str(i),address(direct_bob),address(direct_charlie),DELIVERABLE,RUBRIC)
    with direct_vm.expect_revert('Sponsor active capacity reached'):
        c.create_milestone('direct_invite_3',address(direct_bob),address(direct_charlie),DELIVERABLE,RUBRIC)
    direct_vm.warp('2026-11-03T00:00:00Z')
    c.expire_invitation('direct_invite_0')
    c.create_milestone('direct_invite_3',address(direct_bob),address(direct_charlie),DELIVERABLE,RUBRIC)
    assert c.get_active_total()==3


def test_direct_replay_evidence_rejected(direct_vm,direct_deploy,direct_alice,direct_bob,direct_charlie):
    c=deploy(direct_vm,direct_deploy,direct_alice,direct_bob,direct_charlie)
    direct_vm.mock_llm(r'(?s).*constrained reviewer of a milestone.*',json.dumps({'verdict':'ALIGNED'}))
    c.submit_evidence('direct_milestone',EVIDENCE)
    direct_vm.sender=direct_charlie
    c.review_evidence('direct_milestone',False,'Evidence requires further verification.')
    direct_vm.sender=direct_bob
    with direct_vm.expect_revert('Duplicate evidence'):
        c.submit_evidence('direct_milestone',EVIDENCE)
