"""Deterministic, repeatable adversarial state-machine tests (fake SDK only)."""
import json
import random
import pytest
from test_milestone_proof import A,B,C,D,DELIVERABLE,RUBRIC,EVIDENCE,FakeUserError,create,state,active,env

TERMINAL={'ACCEPTED','REJECTED','EXPIRED','CANCELLED','DECLINED'}
ACTIVE={'INVITED','ACTIVE','REVISION','REVIEW'}

@pytest.mark.parametrize('seed',list(range(10)))
def test_random_authorized_transitions_never_double_release(env, seed):
    _,_,obj,clock,actor,answer=env
    rng=random.Random(seed)
    ids=[]
    for i in range(18):
        # More than one rate window, forcing terminal transitions and slot reuse.
        actor(A)
        candidates=[x for x in ids if state(obj,x)['status'] in ACTIVE]
        if candidates and (len(candidates)>=2 or rng.randrange(3)==0):
            target=rng.choice(candidates)
            status=state(obj,target)['status']
            if status=='INVITED':
                actor(A);obj.cancel_invitation(target)
            elif status in ('ACTIVE','REVISION'):
                clock[0]=max(clock[0],state(obj,target)['work_deadline'])
                actor(D);obj.expire_unfinished(target)
            else:
                clock[0]=max(clock[0],state(obj,target)['review_deadline'])
                actor(D);obj.expire_unfinished(target)
        else:
            mid='prop_'+str(seed)+'_'+str(i)
            count=int(obj.get_active_count(A))
            if count<3:
                # Weekly quota recovered independently; no permanent saturation.
                clock[0]+=8*24*3600
                create(obj,mid)
                ids.append(mid)
                if rng.choice([True,False]):
                    actor(B);obj.accept_invitation(mid)
                    if rng.choice([True,False]):
                        answer('ALIGNED')
                        obj.submit_evidence(mid,EVIDENCE+' iteration '+str(seed)+' '+str(i))
                        actor(C)
                        if rng.choice([True,False]):
                            obj.review_evidence(mid,True,'Reviewer checked the supplied milestone evidence.')
                        else:
                            obj.review_evidence(mid,False,'Reviewer requests another independent supporting check.')
        live=sum(state(obj,x)['status'] in ACTIVE for x in ids)
        assert obj.get_active_total()==live
        assert obj.get_active_count(A)==live
        assert 0 <= live <= 3
        for x in ids:
            s=state(obj,x)
            assert 0<=s['attempts']<=3
            if s['status']=='ACCEPTED':
                assert s['last_verdict']=='ALIGNED' and s['review_reason_sha256']
            if s['status'] in TERMINAL:
                assert s['closed_at']>=s['created_at']


def test_third_attempt_reviewer_rejection_closes_exactly_once(env):
    _,_,obj,_,actor,answer=env
    active(env)
    for i in range(3):
        actor(B);answer('ALIGNED');obj.submit_evidence('milestone_1',EVIDENCE+' revision '+str(i))
        actor(C);obj.review_evidence('milestone_1',False,'Independent reviewer found unproven acceptance criteria.')
    assert state(obj)['status']=='REJECTED' and state(obj)['attempts']==3
    assert obj.get_active_total()==0
    with pytest.raises(FakeUserError):obj.expire_unfinished('milestone_1')
    assert obj.get_active_total()==0


def test_invalid_milestone_id_not_accepted(env):
    _,_,obj,_,actor,_=env
    invalid=['ab','A'*49,'weird.id','a:b:c','slash/id','\u202eabcde','\u2066abcde','x\n9999','weird id']
    for s in invalid:
        with pytest.raises(FakeUserError):
            obj.create_milestone(s,B,C,DELIVERABLE,RUBRIC)
    assert obj.get_milestone_count()==0


def test_invitation_time_boundary_exactly_closed(env):
    _,_,obj,clock,actor,_=env
    create(obj)
    clock[0]=state(obj)['invitation_expires']
    actor(B)
    with pytest.raises(FakeUserError,match='Invitation expired'):
        obj.accept_invitation('milestone_1')
    actor(D);obj.expire_invitation('milestone_1')
    assert state(obj)['status']=='EXPIRED'
