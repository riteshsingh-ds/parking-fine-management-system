import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ.setdefault('DATABASE_URL','sqlite:///./test_parking.db')
os.environ.setdefault('JWT_SECRET','test-secret-that-is-long-enough-for-unit-tests-only')
from fastapi.testclient import TestClient
from app.main import app, Base, engine
import pytest, uuid

@pytest.fixture(scope='module')
def client():
    Base.metadata.drop_all(engine); Base.metadata.create_all(engine)
    with TestClient(app) as c: yield c
    Base.metadata.drop_all(engine)

def auth(client):
    email=f'admin-{uuid.uuid4().hex[:8]}@example.com'
    r=client.post('/api/auth/register',json={'organization':'Test Campus','name':'Test Admin','email':email,'password':'StrongPass123!'})
    assert r.status_code==200, r.text
    return {'Authorization':'Bearer '+r.json()['access_token']}, email

def test_health(client): assert client.get('/health').json()['status']=='healthy'
def test_register_login_and_me(client):
    h,email=auth(client); assert client.get('/api/auth/me',headers=h).json()['role']=='super_admin'
    r=client.post('/api/auth/token',data={'username':email,'password':'StrongPass123!'}); assert r.status_code==200

def test_org_scoped_crud_and_payment(client):
    h,_=auth(client)
    z=client.post('/api/zones',headers=h,json={'name':'Main Campus','address':'Bhopal','zone_type':'campus'}); assert z.status_code==200
    v=client.post('/api/vehicles',headers=h,json={'registration':'MP04AB1234','owner_name':'A Student','phone':'9999999999','vehicle_type':'Bike'}); assert v.status_code==200
    viol=client.post('/api/violations',headers=h,json={'name':'Wrong Parking','description':'Parked in restricted area','default_fine':250}); assert viol.status_code==200
    c=client.post('/api/challans',headers=h,json={'zone_id':z.json()['id'],'vehicle_id':v.json()['id'],'violation_id':viol.json()['id'],'notes':'Test case','due_days':7}); assert c.status_code==200
    cid=c.json()['id']; assert c.json()['amount']==250
    bad=client.post(f'/api/challans/{cid}/payments',headers=h,json={'amount':200,'method':'cash','transaction_ref':''}); assert bad.status_code==422
    good=client.post(f'/api/challans/{cid}/payments',headers=h,json={'amount':250,'method':'cash','transaction_ref':''}); assert good.status_code==200
    assert client.get('/api/challans',headers=h).json()[0]['status']=='paid'
    assert client.get(f'/api/verify/{c.json()["reference"]}').json()['valid'] is True

def test_validation_and_auth(client):
    assert client.get('/api/dashboard').status_code==401
    h,_=auth(client)
    assert client.post('/api/zones',headers=h,json={'name':'Bad','address':'','zone_type':'unknown'}).status_code==422

def test_pdf_qr_evidence_and_dispute(client):
    h,_=auth(client)
    z=client.post('/api/zones',headers=h,json={'name':'North Lot','address':'Bhopal','zone_type':'private'}).json()
    v=client.post('/api/vehicles',headers=h,json={'registration':'MP04CD5678','owner_name':'Owner Two','vehicle_type':'Car'}).json()
    viol=client.post('/api/violations',headers=h,json={'name':'Blocking Gate','default_fine':500}).json()
    c=client.post('/api/challans',headers=h,json={'zone_id':z['id'],'vehicle_id':v['id'],'violation_id':viol['id']}).json()
    assert client.get(f"/api/challans/{c['id']}/pdf",headers=h).headers['content-type']=='application/pdf'
    assert client.get(f"/api/challans/{c['id']}/qr",headers=h).headers['content-type']=='image/png'
    up=client.post(f"/api/challans/{c['id']}/evidence",headers=h,files={'file':('proof.png',b'fake-png-bytes','image/png')})
    assert up.status_code==200
    assert client.get(f"/api/challans/{c['id']}/evidence",headers=h).status_code==200
    d=client.post(f"/api/challans/{c['id']}/disputes",headers=h,json={'reason':'The vehicle was parked in the permitted area.'})
    assert d.status_code==200
    assert client.patch(f"/api/disputes/{d.json()['id']}",headers=h,json={'status':'rejected','resolution':'Evidence reviewed.'}).status_code==200

def test_cross_organization_isolation(client):
    h1,_=auth(client)
    zone=client.post('/api/zones',headers=h1,json={'name':'Private Zone','zone_type':'private'}).json()
    h2,_=auth(client)
    assert client.patch(f"/api/zones/{zone['id']}",headers=h2,json={'name':'Hijack','address':'','zone_type':'private'}).status_code==404
