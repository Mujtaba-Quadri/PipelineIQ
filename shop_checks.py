"""Unattended acceptance checks for the scheduler. Use only in the integration schema."""
import time

def check(client,post):
    post('shop/start',dict(speed=3,repeat=False),400)
    post('shop/stop',{})
    real=post('shop/start',dict(speed=1,repeat=False)).json()
    assert real['periods']==[30,45,60,120,180]
    post('shop/start',dict(speed=1,repeat=False),409)
    assert post('shop/stop',{}).json()['run']['state']=='Stopped'
    run=post('shop/start',dict(speed=10,repeat=True)).json()['run']['id']
    # Leave the scheduler alone, with no dashboard polling, through the first faults.
    time.sleep(13)
    snapshot=client.get('shop',params={'id':run}).json()
    assert snapshot['run']['imported']==2 and snapshot['run']['report']=='INR 2050 sales / 98 units left'
    assert any(e['status']=='Failed' for e in snapshot['events'])
    deadline=time.time()+45
    while time.time()<deadline:
        result=client.get('shop').json()
        if result['run']['id']!=run:
            break
        time.sleep(1)
    assert result['run']['id']!=run
    post('shop/stop',{})
    data=client.get('shop',params={'id':run}).json()
    assert data['run']['state']=='Finished' and len(data['events'])==36
    events={(e['job'],e['tick']):e for e in data['events']}
    assert 'Duplicate' in events[0,60]['detail']
    assert 'missing' in events[0,90]['detail']
    assert events[0,150]['transition']=='Recovered'
    assert events[1,90]['status']==events[2,120]['status']==events[3,120]['status']==events[4,180]['status']=='Blocked'
    assert events[3,240]['status']=='Slow'
    assert events[3,360]['transition']==events[4,360]['transition']=='Recovered'
    assert all(events[j,360]['status']=='Healthy' for j in range(5))
    assert data['run']['report']=='INR 2500 sales / 97 units left'
    assert data['run']['cleaned']==data['run']['imported']==3
    print("PASS: isolated scheduler, rollback, missing feed, four blocked jobs, slow query, five recoveries, repeat and stop")
