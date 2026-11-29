"""LOCAL deterministic state-machine tests. Uses a fake SDK, NOT GenVM or chain."""
import json
from datetime import datetime, timezone
from pathlib import Path
import pytest
from sdk_stub import install_and_load, TreeMap, DynArray, FakeUserError, FakeConsensusError

ROOT = Path(__file__).resolve().parents[2]
A='0x'+'1'*40
B='0x'+'2'*40
C='0x'+'3'*40
D='0x'+'4'*40
DELIVERABLE=('Build a reproducible specification-bound data parser with strict schema '
             'validation, documented failure modes, and deterministic outputs.')
RUBRIC=('The submission must describe schema validation, reproducible tests, '
        'failure handling and verifiable examples for the parser.')
EVIDENCE=('The parser applies strict schema validation with fixtures, deterministic outputs, '
          'tests for valid and invalid records, a documented error guide, and reproducible examples.')

@pytest.fixture
def env(monkeypatch):
    sdk, mod = install_and_load('mproof_local', str(ROOT/'contracts/milestone_proof.py'))
    obj=mod.MilestoneProof.__new__(mod.MilestoneProof)
    for name in ['milestones','submissions','fingerprints','active_by_sponsor','opened_by_period']:
        setattr(obj,name,TreeMap())
    obj.ids=DynArray()
    obj.__init__()
    current=[1700000000]
    monkeypatch.setattr(obj,'_now',lambda: current[0])
    def actor(address): sdk.message.sender_address=address
    def answer(verdict):
        sdk.nondet.answers.extend([{'verdict':verdict},{'verdict':verdict}])
    actor(A)
    return sdk,mod,obj,current,actor,answer

def create(obj,mid='milestone_1',worker=B,reviewer=C):
    obj.create_milestone(mid,worker,reviewer,DELIVERABLE,RUBRIC)
    return json.loads(obj.get_milestone(mid))

def state(obj,mid='milestone_1'):
    return json.loads(obj.get_milestone(mid))

def active(env,mid='milestone_1'):
    _,_,obj,_,actor,_=env
    create(obj,mid)
    actor(B);obj.accept_invitation(mid)
    return obj

def test_approval_is_human_gated_and_replay_protected(env):
    sdk,mod,obj,_,actor,answer=env
    active(env)
    actor(B);answer('ALIGNED');obj.submit_evidence('milestone_1',EVIDENCE)
    assert state(obj)['status']=='REVIEW'
    assert state(obj)['last_verdict']=='ALIGNED'
    assert obj.get_active_total()==1
    record=json.loads(obj.get_submission('milestone_1',1))
    assert record['narrative_sha256']==mod._sha(EVIDENCE)
    assert EVIDENCE not in obj.get_submission('milestone_1',1)
    actor(A)
    with pytest.raises(FakeUserError,match='independent reviewer'):
        obj.review_evidence('milestone_1',True,'Work is independently checked and accepted.')
    actor(C)
    obj.review_evidence('milestone_1',True,'Work is independently checked and accepted.')
    assert state(obj)['status']=='ACCEPTED'
    assert obj.get_active_total()==0 and obj.get_active_count(A)==0
    with pytest.raises(FakeUserError):
        obj.review_evidence('milestone_1',True,'Cannot approve twice after acceptance.')
    actor(B)
    with pytest.raises(FakeUserError):
        obj.submit_evidence('milestone_1',EVIDENCE)

def test_ai_failed_and_uncertain_block_approval(env):
    _,_,obj,_,actor,answer=env
    active(env)
    actor(B)
    for outcome in ('INCOMPLETE','UNCERTAIN'):
        answer(outcome)
        obj.submit_evidence('milestone_1',EVIDENCE+' Note '+outcome)
        assert state(obj)['status']=='REVISION'
    actor(C)
    with pytest.raises(FakeUserError,match='Not awaiting review'):
        obj.review_evidence('milestone_1',True,'Cannot approve semantically incomplete evidence.')
    actor(B);answer('INCOMPLETE')
    obj.submit_evidence('milestone_1',EVIDENCE+' A third incomplete statement')
    assert state(obj)['status']=='REJECTED' and state(obj)['attempts']==3
    assert obj.get_active_total()==0

def test_failed_validator_comparison_cannot_persist(env):
    sdk,_,obj,_,actor,_=env
    active(env);actor(B)
    sdk.nondet.answers.extend([{'verdict':'ALIGNED'},{'verdict':'INCOMPLETE'}])
    with pytest.raises(FakeConsensusError):
        obj.submit_evidence('milestone_1',EVIDENCE)
    assert state(obj)['attempts']==0
    assert len(obj.fingerprints)==0
    assert obj.get_submission('milestone_1',1)==''

def test_invalid_ai_shape_is_uncertain_not_approval(env):
    sdk,_,obj,_,actor,_=env
    active(env);actor(B)
    sdk.nondet.answers.extend([{'verdict':True},{'verdict':True}])
    obj.submit_evidence('milestone_1',EVIDENCE)
    assert state(obj)['status']=='REVISION' and state(obj)['last_verdict']=='UNCERTAIN'

def test_duplicate_evidence_after_reviewer_rejection(env):
    _,_,obj,_,actor,answer=env
    active(env)
    actor(B);answer('ALIGNED');obj.submit_evidence('milestone_1',EVIDENCE)
    actor(C);obj.review_evidence('milestone_1',False,'Acceptance criterion not independently established.')
    assert state(obj)['status']=='REVISION'
    actor(B)
    with pytest.raises(FakeUserError,match='Duplicate evidence'):
        obj.submit_evidence('milestone_1',EVIDENCE)
    assert state(obj)['attempts']==1

def test_invite_cancel_decline_and_unauthorized(env):
    _,_,obj,clock,actor,_=env
    create(obj,'invite_one')
    actor(D)
    with pytest.raises(FakeUserError):obj.accept_invitation('invite_one')
    with pytest.raises(FakeUserError):obj.cancel_invitation('invite_one')
    actor(A);obj.cancel_invitation('invite_one')
    assert state(obj,'invite_one')['status']=='CANCELLED'
    with pytest.raises(FakeUserError):obj.cancel_invitation('invite_one')
    create(obj,'invite_two');actor(B);obj.decline_invitation('invite_two')
    assert state(obj,'invite_two')['status']=='DECLINED'
    assert obj.get_active_total()==0
    actor(A);create(obj,'invite_three')
    actor(D);clock[0]+=2*24*3600
    obj.expire_invitation('invite_three')
    assert state(obj,'invite_three')['status']=='EXPIRED'
    assert obj.get_active_total()==0

def test_work_and_review_expiries_neutral(env):
    _,_,obj,clock,actor,answer=env
    active(env)
    actor(D)
    with pytest.raises(FakeUserError,match='Work period not over'):
        obj.expire_unfinished('milestone_1')
    clock[0]+=14*24*3600
    obj.expire_unfinished('milestone_1')
    assert state(obj)['status']=='EXPIRED' and obj.get_active_total()==0
    actor(A);create(obj,'milestone_two')
    actor(B);obj.accept_invitation('milestone_two')
    answer('ALIGNED');obj.submit_evidence('milestone_two',EVIDENCE)
    clock[0]+=3*24*3600
    actor(D);obj.expire_unfinished('milestone_two')
    assert state(obj,'milestone_two')['status']=='EXPIRED'

def test_review_at_deadline_cannot_approve(env):
    _,_,obj,clock,actor,answer=env
    active(env);actor(B);answer('ALIGNED');obj.submit_evidence('milestone_1',EVIDENCE)
    clock[0]=state(obj)['review_deadline']
    actor(C)
    with pytest.raises(FakeUserError,match='deadline elapsed'):
        obj.review_evidence('milestone_1',True,'Would be too late to approve anymore.')
    assert state(obj)['status']=='REVIEW'
    actor(D);obj.expire_unfinished('milestone_1')
    assert state(obj)['status']=='EXPIRED'

def test_rate_limits_active_slots_reusable_and_weekly_capacity(env):
    _,_,obj,clock,actor,_=env
    for i in range(3):create(obj,'milestone_'+str(i))
    with pytest.raises(FakeUserError,match='active capacity'):
        create(obj,'milestone_3')
    obj.cancel_invitation('milestone_0')
    create(obj,'milestone_3')
    assert obj.get_active_total()==3
    obj.cancel_invitation('milestone_1');obj.cancel_invitation('milestone_2')
    create(obj,'milestone_4')
    with pytest.raises(FakeUserError,match='Weekly sponsor limit'):
        create(obj,'milestone_5')
    clock[0]+=8*24*3600
    create(obj,'milestone_5')
    assert obj.get_milestone_count()==6
    with pytest.raises(FakeUserError,match='already exists'):
        create(obj,'milestone_0')

def test_address_normalization_roles_and_input_spoofing(env):
    _,_,obj,_,actor,_=env
    with pytest.raises(FakeUserError,match='Three distinct'):
        create(obj,worker=A)
    with pytest.raises(FakeUserError,match='Zero address'):
        create(obj,worker='0x'+'0'*40)
    with pytest.raises(FakeUserError):
        obj.create_milestone('forged\u202eid',B,C,DELIVERABLE,RUBRIC)
    with pytest.raises(FakeUserError):
        obj.create_milestone('fine_id',B,C,DELIVERABLE,'\u202e'+RUBRIC)
    actor(A.upper().replace('0X','0x'))
    create(obj,'mixedCase')
    actor(B.upper().replace('0X','0x'));obj.accept_invitation('mixedCase')
    assert state(obj,'mixedCase')['status']=='ACTIVE'

def test_no_acceptance_on_rejection_or_malformed_bool(env):
    _,_,obj,_,actor,answer=env
    active(env);actor(B);answer('ALIGNED');obj.submit_evidence('milestone_1',EVIDENCE)
    actor(C)
    with pytest.raises(FakeUserError,match='boolean'):
        obj.review_evidence('milestone_1',1,'This must fail as integer approval argument.')
    assert state(obj)['status']=='REVIEW'
    obj.review_evidence('milestone_1',False,'Independent audit found unproven required outcomes.')
    assert state(obj)['status']=='REVISION' and obj.get_active_total()==1

def test_len_bounded_log_and_no_leaked_plaintext(env):
    _,mod,obj,_,actor,answer=env
    active(env)
    actor(B)
    with pytest.raises(FakeUserError):obj.submit_evidence('milestone_1','short')
    answer('ALIGNED');obj.submit_evidence('milestone_1',EVIDENCE)
    assert obj.get_milestone_id(0)=='milestone_1'
    with pytest.raises(FakeUserError):obj.get_milestone_id(1)
    with pytest.raises(FakeUserError):obj.get_submission('milestone_1',4)
    assert mod._sha(EVIDENCE) in obj.get_submission('milestone_1',1)
