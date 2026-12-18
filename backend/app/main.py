"""Parking Fine Record Management System API.
For college evaluation and authorized parking operators. Not an official government challan API.
"""
from __future__ import annotations
import os, csv, io, uuid, secrets
from datetime import datetime, timedelta, timezone
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Depends, HTTPException, status, UploadFile, File, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, Response
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
import jwt
from jwt import PyJWTError
from argon2 import PasswordHasher, exceptions as argon2_exc
from pydantic import BaseModel, Field, ConfigDict, EmailStr
from sqlalchemy import create_engine, String, Integer, Boolean, DateTime, ForeignKey, Numeric, Text, select, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker, Session
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
import qrcode

BASE = Path(__file__).resolve().parent
def utcnow(): return datetime.now(timezone.utc).replace(tzinfo=None)
UPLOAD_DIR = BASE / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./parking_fine.db")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
elif DATABASE_URL.startswith("postgresql://") and "+psycopg" not in DATABASE_URL:
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {"sslmode": "require"} if "supabase" in DATABASE_URL else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
SECRET_KEY = os.getenv("JWT_SECRET", "LOCAL-ONLY-CHANGE-ME-" + secrets.token_urlsafe(32))
ALGORITHM = "HS256"
TOKEN_MINUTES = int(os.getenv("TOKEN_MINUTES", "720"))
pwd = PasswordHasher()
oauth2 = OAuth2PasswordBearer(tokenUrl="/api/auth/token")

class Base(DeclarativeBase): pass
class Organization(Base):
    __tablename__="organizations"
    id: Mapped[int]=mapped_column(primary_key=True); name: Mapped[str]=mapped_column(String(160)); slug: Mapped[str]=mapped_column(String(100), unique=True); created_at: Mapped[datetime]=mapped_column(DateTime, default=utcnow)
class User(Base):
    __tablename__="users"
    id: Mapped[int]=mapped_column(primary_key=True); org_id: Mapped[int]=mapped_column(ForeignKey("organizations.id"), index=True); name: Mapped[str]=mapped_column(String(120)); email: Mapped[str]=mapped_column(String(255), unique=True, index=True); password_hash: Mapped[str]=mapped_column(String(255)); role: Mapped[str]=mapped_column(String(30), default="officer"); active: Mapped[bool]=mapped_column(Boolean, default=True); created_at: Mapped[datetime]=mapped_column(DateTime, default=utcnow)
class Zone(Base):
    __tablename__="zones"
    id: Mapped[int]=mapped_column(primary_key=True); org_id: Mapped[int]=mapped_column(ForeignKey("organizations.id"), index=True); name: Mapped[str]=mapped_column(String(120)); address: Mapped[str]=mapped_column(String(255), default=""); zone_type: Mapped[str]=mapped_column(String(30), default="campus"); active: Mapped[bool]=mapped_column(Boolean, default=True)
class Vehicle(Base):
    __tablename__="vehicles"
    id: Mapped[int]=mapped_column(primary_key=True); org_id: Mapped[int]=mapped_column(ForeignKey("organizations.id"), index=True); registration: Mapped[str]=mapped_column(String(20), index=True); owner_name: Mapped[str]=mapped_column(String(120)); phone: Mapped[str]=mapped_column(String(20), default=""); vehicle_type: Mapped[str]=mapped_column(String(40), default="Car"); created_at: Mapped[datetime]=mapped_column(DateTime, default=utcnow)
class Violation(Base):
    __tablename__="violations"
    id: Mapped[int]=mapped_column(primary_key=True); org_id: Mapped[int]=mapped_column(ForeignKey("organizations.id"), index=True); name: Mapped[str]=mapped_column(String(120)); description: Mapped[str]=mapped_column(Text, default=""); default_fine: Mapped[Decimal]=mapped_column(Numeric(10,2)); active: Mapped[bool]=mapped_column(Boolean, default=True)
class FineRule(Base):
    __tablename__="fine_rules"
    id: Mapped[int]=mapped_column(primary_key=True); org_id: Mapped[int]=mapped_column(ForeignKey("organizations.id"), index=True); zone_id: Mapped[int]=mapped_column(ForeignKey("zones.id")); violation_id: Mapped[int]=mapped_column(ForeignKey("violations.id")); amount: Mapped[Decimal]=mapped_column(Numeric(10,2)); active: Mapped[bool]=mapped_column(Boolean, default=True)
class Challan(Base):
    __tablename__="challans"
    id: Mapped[int]=mapped_column(primary_key=True); org_id: Mapped[int]=mapped_column(ForeignKey("organizations.id"), index=True); zone_id: Mapped[int]=mapped_column(ForeignKey("zones.id")); vehicle_id: Mapped[int]=mapped_column(ForeignKey("vehicles.id")); violation_id: Mapped[int]=mapped_column(ForeignKey("violations.id")); officer_id: Mapped[int]=mapped_column(ForeignKey("users.id")); reference: Mapped[str]=mapped_column(String(32), unique=True, index=True); amount: Mapped[Decimal]=mapped_column(Numeric(10,2)); status: Mapped[str]=mapped_column(String(20), default="unpaid"); notes: Mapped[str]=mapped_column(Text, default=""); created_at: Mapped[datetime]=mapped_column(DateTime, default=utcnow); due_at: Mapped[Optional[datetime]]=mapped_column(DateTime, nullable=True)
class Evidence(Base):
    __tablename__="evidence"
    id: Mapped[int]=mapped_column(primary_key=True); org_id: Mapped[int]=mapped_column(ForeignKey("organizations.id"), index=True); challan_id: Mapped[int]=mapped_column(ForeignKey("challans.id")); filename: Mapped[str]=mapped_column(String(255)); stored_name: Mapped[str]=mapped_column(String(255)); uploaded_at: Mapped[datetime]=mapped_column(DateTime, default=utcnow)
class Payment(Base):
    __tablename__="payments"
    id: Mapped[int]=mapped_column(primary_key=True); org_id: Mapped[int]=mapped_column(ForeignKey("organizations.id"), index=True); challan_id: Mapped[int]=mapped_column(ForeignKey("challans.id")); amount: Mapped[Decimal]=mapped_column(Numeric(10,2)); method: Mapped[str]=mapped_column(String(20)); transaction_ref: Mapped[str]=mapped_column(String(100), default=""); received_by: Mapped[int]=mapped_column(ForeignKey("users.id")); status: Mapped[str]=mapped_column(String(20), default="verified"); created_at: Mapped[datetime]=mapped_column(DateTime, default=utcnow)
class Dispute(Base):
    __tablename__="disputes"
    id: Mapped[int]=mapped_column(primary_key=True); org_id: Mapped[int]=mapped_column(ForeignKey("organizations.id"), index=True); challan_id: Mapped[int]=mapped_column(ForeignKey("challans.id")); reason: Mapped[str]=mapped_column(Text); status: Mapped[str]=mapped_column(String(20), default="open"); resolution: Mapped[str]=mapped_column(Text, default=""); created_at: Mapped[datetime]=mapped_column(DateTime, default=utcnow)
class Notice(Base):
    __tablename__="notifications"
    id: Mapped[int]=mapped_column(primary_key=True); org_id: Mapped[int]=mapped_column(ForeignKey("organizations.id"), index=True); user_id: Mapped[int]=mapped_column(ForeignKey("users.id"), nullable=True); message: Mapped[str]=mapped_column(Text); read: Mapped[bool]=mapped_column(Boolean, default=False); created_at: Mapped[datetime]=mapped_column(DateTime, default=utcnow)
class Audit(Base):
    __tablename__="audit_logs"
    id: Mapped[int]=mapped_column(primary_key=True); org_id: Mapped[int]=mapped_column(ForeignKey("organizations.id"), index=True); user_id: Mapped[int]=mapped_column(ForeignKey("users.id")); action: Mapped[str]=mapped_column(String(120)); entity: Mapped[str]=mapped_column(String(60)); entity_id: Mapped[int]=mapped_column(Integer, default=0); detail: Mapped[str]=mapped_column(Text, default=""); created_at: Mapped[datetime]=mapped_column(DateTime, default=utcnow)

def db():
    s=SessionLocal()
    try: yield s
    finally: s.close()
class RegisterIn(BaseModel):
    organization: str=Field(min_length=2,max_length=160); name: str=Field(min_length=2,max_length=120); email: EmailStr; password: str=Field(min_length=10,max_length=128)
class UserOut(BaseModel): id:int; name:str; email:str; role:str; org_id:int
class TokenOut(BaseModel): access_token:str; token_type:str="bearer"; user:UserOut
class ZoneIn(BaseModel): name:str=Field(min_length=2,max_length=120); address:str=""; zone_type:str="campus"
class VehicleIn(BaseModel): registration:str=Field(min_length=4,max_length=20); owner_name:str=Field(min_length=2,max_length=120); phone:str=""; vehicle_type:str="Car"
class ViolationIn(BaseModel): name:str; description:str=""; default_fine:Decimal=Field(gt=0)
class RuleIn(BaseModel): zone_id:int; violation_id:int; amount:Decimal=Field(gt=0)
class ChallanIn(BaseModel): zone_id:int; vehicle_id:int; violation_id:int; notes:str=""; due_days:int=7
class PaymentIn(BaseModel): amount:Decimal=Field(gt=0); method:str="cash"; transaction_ref:str=""
class DisputeIn(BaseModel): reason:str=Field(min_length=10,max_length=2000)
class ResolveIn(BaseModel): status:str; resolution:str=""
class UserCreate(BaseModel): name:str; email:EmailStr; password:str=Field(min_length=10); role:str="officer"

def audit(s,u,action,entity,eid=0,detail=""):
    s.add(Audit(org_id=u.org_id,user_id=u.id,action=action,entity=entity,entity_id=eid,detail=detail))
def current_user(token:str=Depends(oauth2),s:Session=Depends(db)):
    try: data=jwt.decode(token,SECRET_KEY,algorithms=[ALGORITHM]); uid=int(data["sub"])
    except (PyJWTError,ValueError,KeyError): raise HTTPException(401,"Invalid or expired session")
    u=s.get(User,uid)
    if not u or not u.active: raise HTTPException(401,"Account disabled or not found")
    return u
def admin(u=Depends(current_user)):
    if u.role not in ("super_admin","admin"): raise HTTPException(403,"Administrator permission required")
    return u
def owned(s,model,ident,u):
    obj=s.get(model,ident)
    if not obj or obj.org_id!=u.org_id: raise HTTPException(404,"Record not found")
    return obj
def token_for(u): return jwt.encode({"sub":str(u.id),"exp":datetime.now(timezone.utc)+timedelta(minutes=TOKEN_MINUTES)},SECRET_KEY,algorithm=ALGORITHM)
def user_dict(u): return {"id":u.id,"name":u.name,"email":u.email,"role":u.role,"org_id":u.org_id}
def notify(s,u,msg): s.add(Notice(org_id=u.org_id,user_id=None,message=msg))

@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    yield
app=FastAPI(title="Parking Fine Record Management System",version="1.0.0",description="Multi-organization parking fine management API",lifespan=lifespan)
origins=os.getenv("FRONTEND_ORIGINS","http://localhost:5173,http://127.0.0.1:5173").split(",")
app.add_middleware(CORSMiddleware,allow_origins=[x.strip() for x in origins],allow_credentials=True,allow_methods=["*"],allow_headers=["*"])
@app.get("/")
def root(): return {"app":"Parking Fine Record Management System","version":"1.0.0","docs":"/docs"}
@app.get("/health")
def health(s:Session=Depends(db)):
    try: s.execute(select(1)); return {"status":"healthy","database":"connected"}
    except Exception: raise HTTPException(503,"Database unavailable")
@app.post("/api/auth/register",response_model=TokenOut)
def register(data:RegisterIn,s:Session=Depends(db)):
    email=data.email.lower()
    if s.scalar(select(User).where(User.email==email)): raise HTTPException(409,"Email already registered")
    slug="".join(c.lower() if c.isalnum() else "-" for c in data.organization).strip("-")[:80]+"-"+uuid.uuid4().hex[:6]
    org=Organization(name=data.organization,slug=slug); s.add(org); s.flush()
    u=User(org_id=org.id,name=data.name,email=email,password_hash=pwd.hash(data.password),role="super_admin"); s.add(u); s.flush(); audit(s,u,"organization_created","organization",org.id); s.commit(); s.refresh(u)
    return {"access_token":token_for(u),"user":user_dict(u)}
@app.post("/api/auth/token",response_model=TokenOut)
def login(form:OAuth2PasswordRequestForm=Depends(),s:Session=Depends(db)):
    u=s.scalar(select(User).where(User.email==form.username.lower()))
    if not u or not u.active: raise HTTPException(401,"Incorrect email or password")
    try: pwd.verify(u.password_hash,form.password)
    except argon2_exc.VerifyMismatchError: raise HTTPException(401,"Incorrect email or password")
    return {"access_token":token_for(u),"user":user_dict(u)}
@app.get("/api/auth/me")
def me(u=Depends(current_user)): return user_dict(u)
@app.get("/api/dashboard")
def dashboard(s:Session=Depends(db),u=Depends(current_user)):
    q=lambda model: s.scalar(select(func.count()).select_from(model).where(model.org_id==u.org_id)) or 0
    pending=s.scalar(select(func.coalesce(func.sum(Challan.amount),0)).where(Challan.org_id==u.org_id,Challan.status=="unpaid")) or 0
    collected=s.scalar(select(func.coalesce(func.sum(Payment.amount),0)).where(Payment.org_id==u.org_id,Payment.status=="verified")) or 0
    recent=s.scalars(select(Challan).where(Challan.org_id==u.org_id).order_by(Challan.created_at.desc()).limit(5)).all()
    return {"vehicles":q(Vehicle),"challans":q(Challan),"zones":q(Zone),"pending_amount":float(pending),"collected_amount":float(collected),"open_disputes":s.scalar(select(func.count()).select_from(Dispute).where(Dispute.org_id==u.org_id,Dispute.status=="open")) or 0,"recent_challans":[{"id":c.id,"reference":c.reference,"amount":float(c.amount),"status":c.status,"created_at":c.created_at.isoformat()} for c in recent]}
@app.get("/api/zones")
def zones(s:Session=Depends(db),u=Depends(current_user)): return [{"id":x.id,"name":x.name,"address":x.address,"zone_type":x.zone_type,"active":x.active} for x in s.scalars(select(Zone).where(Zone.org_id==u.org_id)).all()]
@app.post("/api/zones")
def add_zone(d:ZoneIn,s:Session=Depends(db),u=Depends(admin)):
    if d.zone_type not in ("campus","private","public"): raise HTTPException(422,"zone_type must be campus, private or public")
    x=Zone(org_id=u.org_id,**d.model_dump()); s.add(x); s.flush(); audit(s,u,"created","zone",x.id); s.commit(); return {"id":x.id,"name":x.name}
@app.patch("/api/zones/{ident}")
def edit_zone(ident:int,d:ZoneIn,s:Session=Depends(db),u=Depends(admin)):
    x=owned(s,Zone,ident,u); [setattr(x,k,v) for k,v in d.model_dump().items()]; audit(s,u,"updated","zone",x.id); s.commit(); return {"ok":True}
@app.get("/api/vehicles")
def vehicles(search:str="",s:Session=Depends(db),u=Depends(current_user)):
    q=select(Vehicle).where(Vehicle.org_id==u.org_id)
    if search: q=q.where(Vehicle.registration.ilike(f"%{search}%") if not DATABASE_URL.startswith("sqlite") else Vehicle.registration.like(f"%{search}%"))
    return [{"id":x.id,"registration":x.registration,"owner_name":x.owner_name,"phone":x.phone,"vehicle_type":x.vehicle_type} for x in s.scalars(q.order_by(Vehicle.id.desc()).limit(300)).all()]
@app.post("/api/vehicles")
def add_vehicle(d:VehicleIn,s:Session=Depends(db),u=Depends(current_user)):
    reg=d.registration.replace(" ","").upper()
    if s.scalar(select(Vehicle).where(Vehicle.org_id==u.org_id,Vehicle.registration==reg)): raise HTTPException(409,"Vehicle already registered")
    x=Vehicle(org_id=u.org_id,registration=reg,owner_name=d.owner_name,phone=d.phone,vehicle_type=d.vehicle_type); s.add(x); s.flush(); audit(s,u,"created","vehicle",x.id); s.commit(); return {"id":x.id,"registration":reg}
@app.get("/api/violations")
def violations(s:Session=Depends(db),u=Depends(current_user)): return [{"id":x.id,"name":x.name,"description":x.description,"default_fine":float(x.default_fine),"active":x.active} for x in s.scalars(select(Violation).where(Violation.org_id==u.org_id)).all()]
@app.post("/api/violations")
def add_violation(d:ViolationIn,s:Session=Depends(db),u=Depends(admin)):
    x=Violation(org_id=u.org_id,**d.model_dump()); s.add(x); s.flush(); audit(s,u,"created","violation",x.id); s.commit(); return {"id":x.id}
@app.post("/api/fine-rules")
def set_rule(d:RuleIn,s:Session=Depends(db),u=Depends(admin)):
    owned(s,Zone,d.zone_id,u); owned(s,Violation,d.violation_id,u)
    x=s.scalar(select(FineRule).where(FineRule.org_id==u.org_id,FineRule.zone_id==d.zone_id,FineRule.violation_id==d.violation_id))
    if x: x.amount=d.amount; x.active=True
    else: x=FineRule(org_id=u.org_id,**d.model_dump()); s.add(x)
    s.flush(); audit(s,u,"upserted","fine_rule",x.id); s.commit(); return {"id":x.id,"amount":float(x.amount)}
@app.get("/api/fine-rules")
def rules(s:Session=Depends(db),u=Depends(current_user)):
    rows=s.scalars(select(FineRule).where(FineRule.org_id==u.org_id, FineRule.active==True)).all()
    return [{"id":r.id,"zone_id":r.zone_id,"violation_id":r.violation_id,"amount":float(r.amount)} for r in rows]
@app.get("/api/challans")
def challans(search:str="",status_filter:str="",s:Session=Depends(db),u=Depends(current_user)):
    q=select(Challan).where(Challan.org_id==u.org_id)
    if status_filter: q=q.where(Challan.status==status_filter)
    rows=s.scalars(q.order_by(Challan.created_at.desc()).limit(500)).all()
    out=[]
    for c in rows:
        v=s.get(Vehicle,c.vehicle_id); z=s.get(Zone,c.zone_id); viol=s.get(Violation,c.violation_id)
        if search and search.lower() not in (c.reference+" "+v.registration+" "+v.owner_name).lower(): continue
        out.append({"id":c.id,"reference":c.reference,"zone":z.name,"registration":v.registration,"owner":v.owner_name,"violation":viol.name,"amount":float(c.amount),"status":c.status,"created_at":c.created_at.isoformat(),"due_at":c.due_at.isoformat() if c.due_at else None})
    return out
@app.post("/api/challans")
def add_challan(d:ChallanIn,s:Session=Depends(db),u=Depends(current_user)):
    z=owned(s,Zone,d.zone_id,u); v=owned(s,Vehicle,d.vehicle_id,u); viol=owned(s,Violation,d.violation_id,u)
    rule=s.scalar(select(FineRule).where(FineRule.org_id==u.org_id,FineRule.zone_id==z.id,FineRule.violation_id==viol.id,FineRule.active==True))
    amount=rule.amount if rule else viol.default_fine
    c=Challan(org_id=u.org_id,zone_id=z.id,vehicle_id=v.id,violation_id=viol.id,officer_id=u.id,reference="PF-"+uuid.uuid4().hex[:10].upper(),amount=amount,notes=d.notes,due_at=utcnow()+timedelta(days=max(1,min(d.due_days,90))))
    s.add(c); s.flush(); notify(s,u,f"New challan {c.reference} issued for {v.registration}"); audit(s,u,"issued","challan",c.id,c.reference); s.commit(); return {"id":c.id,"reference":c.reference,"amount":float(amount)}
@app.post("/api/challans/{ident}/evidence")
def upload_evidence(ident:int,file:UploadFile=File(...),s:Session=Depends(db),u=Depends(current_user)):
    c=owned(s,Challan,ident,u)
    if file.content_type not in ("image/jpeg","image/png","image/webp"): raise HTTPException(415,"Only JPG, PNG or WEBP images allowed")
    data=file.file.read(5*1024*1024+1)
    if len(data)>5*1024*1024: raise HTTPException(413,"Maximum file size is 5 MB")
    ext={"image/jpeg":".jpg","image/png":".png","image/webp":".webp"}[file.content_type]; stored=uuid.uuid4().hex+ext
    (UPLOAD_DIR/stored).write_bytes(data); x=Evidence(org_id=u.org_id,challan_id=c.id,filename=file.filename or stored,stored_name=stored); s.add(x); audit(s,u,"uploaded_evidence","challan",c.id); s.commit(); return {"id":x.id,"filename":x.filename}
@app.get("/api/challans/{ident}/evidence")
def evidence(ident:int,s:Session=Depends(db),u=Depends(current_user)):
    owned(s,Challan,ident,u); return [{"id":x.id,"filename":x.filename,"url":f"/api/evidence/{x.id}"} for x in s.scalars(select(Evidence).where(Evidence.challan_id==ident,Evidence.org_id==u.org_id)).all()]
@app.get("/api/evidence/{ident}")
def get_evidence(ident:int,s:Session=Depends(db),u=Depends(current_user)):
    x=s.get(Evidence,ident)
    if not x or x.org_id!=u.org_id: raise HTTPException(404,"Evidence not found")
    path=UPLOAD_DIR/x.stored_name
    if not path.exists(): raise HTTPException(404,"File missing")
    from fastapi.responses import FileResponse
    return FileResponse(path,filename=x.filename)
@app.post("/api/challans/{ident}/payments")
def pay(ident:int,d:PaymentIn,s:Session=Depends(db),u=Depends(current_user)):
    if u.role not in ("super_admin","admin","cashier"): raise HTTPException(403,"Cashier or administrator permission required")
    c=owned(s,Challan,ident,u)
    if c.status=="paid": raise HTTPException(409,"Challan already paid")
    if d.method not in ("cash","bank_transfer","upi_manual","card_external"): raise HTTPException(422,"Unsupported payment method")
    if Decimal(d.amount)!=Decimal(c.amount): raise HTTPException(422,"Payment amount must exactly match challan amount")
    if d.method!="cash" and not d.transaction_ref.strip(): raise HTTPException(422,"Transaction reference required for non-cash payment")
    p=Payment(org_id=u.org_id,challan_id=c.id,amount=d.amount,method=d.method,transaction_ref=d.transaction_ref,received_by=u.id,status="verified")
    c.status="paid"; s.add(p); notify(s,u,f"Payment recorded for {c.reference}"); audit(s,u,"payment_recorded","challan",c.id,d.method); s.commit(); return {"id":p.id,"status":"verified","challan_status":"paid"}
@app.post("/api/challans/{ident}/disputes")
def dispute(ident:int,d:DisputeIn,s:Session=Depends(db),u=Depends(current_user)):
    c=owned(s,Challan,ident,u)
    if c.status=="paid": raise HTTPException(409,"Paid challan cannot be disputed in this workflow")
    x=Dispute(org_id=u.org_id,challan_id=c.id,reason=d.reason); s.add(x); s.flush(); audit(s,u,"dispute_submitted","challan",c.id); s.commit(); return {"id":x.id,"status":x.status}
@app.get("/api/disputes")
def disputes(s:Session=Depends(db),u=Depends(current_user)):
    return [{"id":x.id,"challan_id":x.challan_id,"reference":s.get(Challan,x.challan_id).reference,"reason":x.reason,"status":x.status,"resolution":x.resolution,"created_at":x.created_at.isoformat()} for x in s.scalars(select(Dispute).where(Dispute.org_id==u.org_id).order_by(Dispute.id.desc())).all()]
@app.patch("/api/disputes/{ident}")
def resolve(ident:int,d:ResolveIn,s:Session=Depends(db),u=Depends(admin)):
    x=owned(s,Dispute,ident,u)
    if d.status not in ("open","approved","rejected","resolved"): raise HTTPException(422,"Invalid dispute status")
    x.status=d.status; x.resolution=d.resolution; audit(s,u,"dispute_updated","dispute",x.id,d.status); s.commit(); return {"ok":True}
@app.get("/api/challans/{ident}/pdf")
def challan_pdf(ident:int,s:Session=Depends(db),u=Depends(current_user)):
    c=owned(s,Challan,ident,u); v=s.get(Vehicle,c.vehicle_id); z=s.get(Zone,c.zone_id); viol=s.get(Violation,c.violation_id); org=s.get(Organization,u.org_id)
    buf=io.BytesIO(); p=canvas.Canvas(buf,pagesize=A4); p.setTitle(c.reference); p.setFont("Helvetica-Bold",18); p.drawString(48,790,"PARKING FINE RECORD"); p.setFont("Helvetica",10); p.drawString(48,770,org.name); p.line(48,758,545,758)
    lines=[("Challan reference",c.reference),("Vehicle registration",v.registration),("Vehicle owner",v.owner_name),("Parking zone",z.name),("Violation",viol.name),("Fine amount",f"INR {c.amount}"),("Status",c.status.upper()),("Issued on",c.created_at.strftime("%d %b %Y %H:%M UTC")),("Due date",c.due_at.strftime("%d %b %Y") if c.due_at else "-"),("Notes",c.notes or "-")]
    y=725
    for k,val in lines: p.setFont("Helvetica-Bold",10); p.drawString(55,y,k+":"); p.setFont("Helvetica",10); p.drawString(190,y,str(val)[:65]); y-=30
    qr=qrcode.make(c.reference); qbuf=io.BytesIO(); qr.save(qbuf,format="PNG"); qbuf.seek(0)
    from reportlab.lib.utils import ImageReader
    p.drawImage(ImageReader(qbuf),420,560,width=90,height=90); p.setFont("Helvetica-Oblique",8); p.drawString(48,80,"This is an operator-issued parking record, not an official government traffic challan."); p.save(); buf.seek(0)
    return StreamingResponse(buf,media_type="application/pdf",headers={"Content-Disposition":f'attachment; filename="{c.reference}.pdf"'})
@app.get("/api/challans/{ident}/qr")
def challan_qr(ident:int,s:Session=Depends(db),u=Depends(current_user)):
    c=owned(s,Challan,ident,u); img=qrcode.make(f"Parking Fine Verification | {c.reference} | {c.status}"); b=io.BytesIO(); img.save(b,format="PNG"); return Response(b.getvalue(),media_type="image/png")
@app.get("/api/verify/{reference}")
def verify(reference:str,s:Session=Depends(db)):
    c=s.scalar(select(Challan).where(Challan.reference==reference))
    if not c: raise HTTPException(404,"Challan reference not found")
    v=s.get(Vehicle,c.vehicle_id); z=s.get(Zone,c.zone_id); org=s.get(Organization,c.org_id)
    return {"valid":True,"reference":c.reference,"organization":org.name,"registration":v.registration,"zone":z.name,"amount":float(c.amount),"status":c.status,"issued_at":c.created_at.isoformat()}
@app.get("/api/reports/summary")
def reports(s:Session=Depends(db),u=Depends(current_user)):
    rows=s.execute(select(Challan.status,func.count(Challan.id),func.coalesce(func.sum(Challan.amount),0)).where(Challan.org_id==u.org_id).group_by(Challan.status)).all()
    return {"by_status":[{"status":r[0],"count":r[1],"amount":float(r[2])} for r in rows],"total_vehicles":s.scalar(select(func.count()).select_from(Vehicle).where(Vehicle.org_id==u.org_id)) or 0,"total_collected":float(s.scalar(select(func.coalesce(func.sum(Payment.amount),0)).where(Payment.org_id==u.org_id,Payment.status=="verified")) or 0)}
@app.get("/api/reports/challans.csv")
def export_csv(s:Session=Depends(db),u=Depends(current_user)):
    output=io.StringIO(); w=csv.writer(output); w.writerow(["Reference","Vehicle","Owner","Zone","Violation","Amount INR","Status","Created UTC"])
    for c in s.scalars(select(Challan).where(Challan.org_id==u.org_id).order_by(Challan.id.desc())).all():
        w.writerow([c.reference,s.get(Vehicle,c.vehicle_id).registration,s.get(Vehicle,c.vehicle_id).owner_name,s.get(Zone,c.zone_id).name,s.get(Violation,c.violation_id).name,c.amount,c.status,c.created_at.isoformat()])
    return StreamingResponse(iter([output.getvalue()]),media_type="text/csv",headers={"Content-Disposition":"attachment; filename=parking-challans.csv"})
@app.get("/api/notifications")
def notifications(s:Session=Depends(db),u=Depends(current_user)):
    return [{"id":x.id,"message":x.message,"read":x.read,"created_at":x.created_at.isoformat()} for x in s.scalars(select(Notice).where(Notice.org_id==u.org_id).order_by(Notice.id.desc()).limit(100)).all()]
@app.patch("/api/notifications/{ident}/read")
def read_notice(ident:int,s:Session=Depends(db),u=Depends(current_user)):
    x=owned(s,Notice,ident,u); x.read=True; s.commit(); return {"ok":True}
@app.get("/api/audit-logs")
def logs(limit:int=Query(100,ge=1,le=500),s:Session=Depends(db),u=Depends(admin)):
    return [{"id":x.id,"user_id":x.user_id,"action":x.action,"entity":x.entity,"entity_id":x.entity_id,"detail":x.detail,"created_at":x.created_at.isoformat()} for x in s.scalars(select(Audit).where(Audit.org_id==u.org_id).order_by(Audit.id.desc()).limit(limit)).all()]
@app.get("/api/users")
def users(s:Session=Depends(db),u=Depends(admin)): return [{"id":x.id,"name":x.name,"email":x.email,"role":x.role,"active":x.active} for x in s.scalars(select(User).where(User.org_id==u.org_id)).all()]
@app.post("/api/users")
def create_user(d:UserCreate,s:Session=Depends(db),u=Depends(admin)):
    if d.role not in ("admin","officer","cashier"): raise HTTPException(422,"Role must be admin, officer or cashier")
    if s.scalar(select(User).where(User.email==d.email.lower())): raise HTTPException(409,"Email already exists")
    x=User(org_id=u.org_id,name=d.name,email=d.email.lower(),password_hash=pwd.hash(d.password),role=d.role); s.add(x); s.flush(); audit(s,u,"created","user",x.id); s.commit(); return {"id":x.id}
@app.patch("/api/users/{ident}/active")
def toggle_user(ident:int,active:bool,s:Session=Depends(db),u=Depends(admin)):
    x=owned(s,User,ident,u)
    if x.id==u.id and not active: raise HTTPException(400,"You cannot deactivate your own account")
    x.active=active; audit(s,u,"updated","user",x.id,f"active={active}"); s.commit(); return {"ok":True}
