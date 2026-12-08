import asyncio, os, uuid, shutil, mimetypes
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Depends, HTTPException, WebSocket, WebSocketDisconnect, UploadFile, File, Query, Header
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from jose import jwt, JWTError
from passlib.context import CryptContext
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import create_engine, String, Integer, Boolean, DateTime, ForeignKey, Text, Table, Column, select, or_, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker, Session

APP_NAME = os.getenv("APP_NAME", "UMS BPO Chat")
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./chat.db")
SECRET_KEY = os.getenv("SECRET_KEY", "unsafe-dev-key-change-me")
TOKEN_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "720"))
UPLOAD_DIR = Path("/data/uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
MAX_UPLOAD = int(os.getenv("MAX_UPLOAD_MB", "20")) * 1024 * 1024
ALLOWED_DOMAINS = {d.strip().lower() for d in os.getenv("ALLOWED_EMAIL_DOMAINS", "").split(",") if d.strip()}
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

class Base(DeclarativeBase): pass

membership = Table(
    "memberships", Base.metadata,
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("conversation_id", ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True),
)

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="employee")
    department: Mapped[str] = mapped_column(String(100), default="General")
    is_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    conversations: Mapped[list["Conversation"]] = relationship(secondary=membership, back_populates="members")

class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[Optional[str]] = mapped_column(String(180), nullable=True)
    is_group: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    members: Mapped[list[User]] = relationship(secondary=membership, back_populates="conversations")
    messages: Mapped[list["Message"]] = relationship(back_populates="conversation")

class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    sender_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Text, default="")
    attachment_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    attachment_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    edited_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_for_all: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    sender: Mapped[User] = relationship()
    conversation: Mapped[Conversation] = relationship(back_populates="messages")

class ReadReceipt(Base):
    __tablename__ = "read_receipts"
    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

class HiddenMessage(Base):
    __tablename__ = "hidden_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))

class LoginIn(BaseModel):
    email: EmailStr
    password: str
class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    department: str = "General"
class AdminCreateUser(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    department: str = Field(default="General", max_length=100)
class ConversationIn(BaseModel):
    member_ids: list[int]
    title: Optional[str] = None
class MessageIn(BaseModel):
    body: str = Field(default="", max_length=10000)
class UserUpdate(BaseModel):
    is_approved: Optional[bool] = None
    is_active: Optional[bool] = None
    role: Optional[str] = None
    department: Optional[str] = None

def get_db():
    db = SessionLocal()
    try: yield db
    finally: db.close()

def token_for(user: User):
    exp = datetime.now(timezone.utc) + timedelta(minutes=TOKEN_MINUTES)
    return jwt.encode({"sub": str(user.id), "exp": exp}, SECRET_KEY, algorithm="HS256")

def current_user_from_token(token: str, db: Session):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=["HS256"])
        uid = int(payload["sub"])
    except (JWTError, ValueError, KeyError):
        raise HTTPException(401, "Invalid or expired session")
    user = db.get(User, uid)
    if not user or not user.is_active or not user.is_approved:
        raise HTTPException(401, "Account is not active or approved")
    return user

def auth(authorization: str = Header(default=""), token: str = Query(default=""), db: Session = Depends(get_db)):
    bearer = authorization[7:].strip() if authorization.lower().startswith("bearer ") else ""
    actual_token = bearer or token
    if not actual_token: raise HTTPException(401, "Sign in required")
    return current_user_from_token(actual_token, db)

def require_admin(user: User = Depends(auth)):
    if user.role != "admin": raise HTTPException(403, "Administrator access required")
    return user

def user_json(u: User):
    return {"id":u.id,"name":u.name,"email":u.email,"role":u.role,"department":u.department,"is_approved":u.is_approved,"is_active":u.is_active}

def is_member(db, cid, uid):
    return db.execute(select(membership).where(membership.c.conversation_id==cid, membership.c.user_id==uid)).first() is not None

def message_json(m: Message, viewer_id: int, db: Session):
    hidden = db.scalar(select(func.count(HiddenMessage.id)).where(HiddenMessage.message_id==m.id, HiddenMessage.user_id==viewer_id))
    reads = db.scalars(select(ReadReceipt.user_id).where(ReadReceipt.message_id==m.id)).all()
    return {"id":m.id,"conversation_id":m.conversation_id,"sender_id":m.sender_id,
            "sender_name":m.sender.name,"body":"This message was deleted" if m.deleted_for_all else ("" if hidden else m.body),
            "attachment_name":None if m.deleted_for_all or hidden else m.attachment_name,
            "attachment_id":None if m.deleted_for_all or hidden else m.attachment_id,
            "edited":bool(m.edited_at),"deleted":m.deleted_for_all or bool(hidden),
            "created_at":m.created_at.isoformat(),"read_by":reads}

class Hub:
    def __init__(self): self.connections: dict[int,set[WebSocket]] = {}; self.last_seen={}
    async def connect(self, uid, ws):
        self.connections.setdefault(uid,set()).add(ws)
    def disconnect(self, uid, ws):
        self.connections.get(uid,set()).discard(ws)
        if not self.connections.get(uid): self.last_seen[uid]=datetime.now(timezone.utc).isoformat()
    async def send_user(self, uid, data):
        for ws in list(self.connections.get(uid,set())):
            try: await ws.send_json(data)
            except Exception: self.disconnect(uid,ws)
    async def send_conversation(self, db, cid, data):
        conv=db.get(Conversation,cid)
        if conv:
            for u in conv.members: await self.send_user(u.id,data)
hub=Hub()

app=FastAPI(title=APP_NAME, version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

@app.on_event("startup")
def startup():
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        email=os.getenv("ADMIN_EMAIL","").strip().lower()
        password=os.getenv("ADMIN_PASSWORD","")
        if email and password and not db.scalar(select(User).where(User.email==email)):
            admin=User(name=os.getenv("ADMIN_NAME","System Administrator"),email=email,
                       password_hash=pwd_context.hash(password),role="admin",department="Administration",
                       is_approved=True,is_active=True)
            db.add(admin); db.commit()

@app.get("/api/health")
def health(db: Session=Depends(get_db)):
    db.execute(select(1))
    return {"status":"ok","database":"connected"}

@app.post("/api/register")
def register(data:RegisterIn,db:Session=Depends(get_db)):
    email=data.email.lower()
    domain=email.rsplit("@",1)[-1]
    if ALLOWED_DOMAINS and domain not in ALLOWED_DOMAINS: raise HTTPException(400,"Use your company email address")
    if db.scalar(select(User).where(User.email==email)): raise HTTPException(409,"Email is already registered")
    u=User(name=data.name,email=email,password_hash=pwd_context.hash(data.password),
           department=data.department.strip()[:100] or "General",is_approved=False)
    db.add(u); db.commit()
    return {"message":"Registration submitted. An administrator must approve your account before sign-in."}

@app.post("/api/login")
def login(data:LoginIn,db:Session=Depends(get_db)):
    u=db.scalar(select(User).where(User.email==data.email.lower()))
    if not u or not pwd_context.verify(data.password,u.password_hash): raise HTTPException(401,"Incorrect email or password")
    if not u.is_active: raise HTTPException(403,"Your account is disabled")
    if not u.is_approved: raise HTTPException(403,"Your account is awaiting administrator approval")
    return {"token":token_for(u),"user":user_json(u)}

@app.get("/api/me")
def me(user:User=Depends(auth)): return user_json(user)

@app.get("/api/users")
def users(q:str="",user:User=Depends(auth),db:Session=Depends(get_db)):
    stmt=select(User).where(User.is_active==True,User.is_approved==True,User.id!=user.id)
    if q: stmt=stmt.where(or_(User.name.ilike(f"%{q}%"),User.email.ilike(f"%{q}%"),User.department.ilike(f"%{q}%")))
    return [user_json(u) for u in db.scalars(stmt.order_by(User.name)).all()]

@app.get("/api/conversations")
def conversations(user:User=Depends(auth),db:Session=Depends(get_db)):
    result=[]
    for c in user.conversations:
        last=db.scalar(select(Message).where(Message.conversation_id==c.id).order_by(Message.id.desc()).limit(1))
        others=[u for u in c.members if u.id!=user.id]
        title=c.title or (", ".join(u.name for u in others) if others else "Chat")
        result.append({"id":c.id,"title":title,"is_group":c.is_group,
                       "members":[user_json(u) for u in c.members],
                       "last_message":(last.body[:100] if last and not last.deleted_for_all else "") if last else "",
                       "last_at":last.created_at.isoformat() if last else c.created_at.isoformat()})
    return sorted(result,key=lambda x:x["last_at"],reverse=True)

@app.post("/api/conversations")
def create_conversation(data:ConversationIn,user:User=Depends(auth),db:Session=Depends(get_db)):
    ids=list(dict.fromkeys([user.id]+data.member_ids))
    if len(ids)<2: raise HTTPException(400,"Select at least one other employee")
    members=db.scalars(select(User).where(User.id.in_(ids),User.is_active==True,User.is_approved==True)).all()
    if len(members)!=len(ids): raise HTTPException(400,"One or more selected accounts are unavailable")
    group=len(ids)>2
    if not group:
        for c in user.conversations:
            if not c.is_group and {x.id for x in c.members}==set(ids): return {"id":c.id}
    c=Conversation(title=(data.title.strip()[:180] if data.title else None),is_group=group,created_by=user.id,members=members)
    db.add(c);db.commit();db.refresh(c)
    return {"id":c.id}

@app.get("/api/conversations/{cid}/messages")
def get_messages(cid:int,limit:int=Query(100,ge=1,le=200),before:int|None=None,user:User=Depends(auth),db:Session=Depends(get_db)):
    if not is_member(db,cid,user.id): raise HTTPException(403,"Not a conversation member")
    stmt=select(Message).where(Message.conversation_id==cid)
    if before: stmt=stmt.where(Message.id<before)
    rows=db.scalars(stmt.order_by(Message.id.desc()).limit(limit)).all()
    return [message_json(m,user.id,db) for m in reversed(rows)]

@app.post("/api/conversations/{cid}/messages")
async def send_message(cid:int,data:MessageIn,user:User=Depends(auth),db:Session=Depends(get_db)):
    if not is_member(db,cid,user.id): raise HTTPException(403,"Not a conversation member")
    if not data.body.strip(): raise HTTPException(400,"Message cannot be empty")
    m=Message(conversation_id=cid,sender_id=user.id,body=data.body.strip())
    db.add(m);db.commit();db.refresh(m)
    payload={"type":"message","message":message_json(m,user.id,db)}
    await hub.send_conversation(db,cid,payload)
    return payload["message"]

@app.patch("/api/messages/{mid}")
async def edit_message(mid:int,data:MessageIn,user:User=Depends(auth),db:Session=Depends(get_db)):
    m=db.get(Message,mid)
    if not m or m.sender_id!=user.id or m.deleted_for_all: raise HTTPException(404,"Message not found")
    m.body=data.body.strip();m.edited_at=datetime.now(timezone.utc);db.commit()
    payload={"type":"message_updated","message":message_json(m,user.id,db)}
    await hub.send_conversation(db,m.conversation_id,payload)
    return payload["message"]

@app.delete("/api/messages/{mid}")
async def delete_message(mid:int,mode:str=Query("me",pattern="^(me|everyone)$"),user:User=Depends(auth),db:Session=Depends(get_db)):
    m=db.get(Message,mid)
    if not m or not is_member(db,m.conversation_id,user.id): raise HTTPException(404,"Message not found")
    if mode=="everyone":
        if m.sender_id!=user.id and user.role!="admin": raise HTTPException(403,"Only the sender or an administrator can delete for everyone")
        m.deleted_for_all=True;m.body="";m.attachment_name=None;m.attachment_id=None
    else: db.add(HiddenMessage(message_id=mid,user_id=user.id))
    db.commit()
    await hub.send_conversation(db,m.conversation_id,{"type":"message_deleted","message_id":mid,"mode":mode})
    return {"ok":True}

@app.post("/api/conversations/{cid}/read")
async def mark_read(cid:int,user:User=Depends(auth),db:Session=Depends(get_db)):
    if not is_member(db,cid,user.id): raise HTTPException(403,"Not a member")
    msgs=db.scalars(select(Message).where(Message.conversation_id==cid,Message.sender_id!=user.id)).all()
    existing=set(db.scalars(select(ReadReceipt.message_id).where(ReadReceipt.user_id==user.id)).all())
    for m in msgs:
        if m.id not in existing: db.add(ReadReceipt(message_id=m.id,user_id=user.id))
    db.commit()
    await hub.send_conversation(db,cid,{"type":"read_receipt","user_id":user.id})
    return {"ok":True}

@app.post("/api/upload")
async def upload(file:UploadFile=File(...),cid:int=Query(...),user:User=Depends(auth),db:Session=Depends(get_db)):
    if not is_member(db,cid,user.id): raise HTTPException(403,"Not a conversation member")
    raw_name=Path(file.filename or "file").name
    data=await file.read(MAX_UPLOAD+1)
    if len(data)>MAX_UPLOAD: raise HTTPException(413,f"File exceeds {MAX_UPLOAD//(1024*1024)} MB limit")
    ext=Path(raw_name).suffix.lower()
    if ext in {".exe",".bat",".cmd",".sh",".ps1",".js",".html",".htm",".php"}: raise HTTPException(400,"This file type is not allowed")
    key=uuid.uuid4().hex
    (UPLOAD_DIR/key).write_bytes(data)
    m=Message(conversation_id=cid,sender_id=user.id,body="",attachment_name=raw_name,attachment_id=key)
    db.add(m);db.commit();db.refresh(m)
    payload={"type":"message","message":message_json(m,user.id,db)}
    await hub.send_conversation(db,cid,payload)
    return payload["message"]

@app.get("/api/files/{key}")
def download(key:str,user:User=Depends(auth),db:Session=Depends(get_db)):
    m=db.scalar(select(Message).where(Message.attachment_id==key))
    if not m or not is_member(db,m.conversation_id,user.id) or m.deleted_for_all: raise HTTPException(404,"File not found")
    path=UPLOAD_DIR/key
    if not path.exists(): raise HTTPException(404,"File missing")
    return FileResponse(path,filename=m.attachment_name or "download")

@app.get("/api/admin/users")
def admin_users(_:User=Depends(require_admin),db:Session=Depends(get_db)):
    return [user_json(u) for u in db.scalars(select(User).order_by(User.created_at.desc())).all()]

@app.post("/api/admin/users")
def create_user(data:AdminCreateUser,_:User=Depends(require_admin),db:Session=Depends(get_db)):
    email=str(data.email).lower()
    domain=email.rsplit("@",1)[-1]
    if ALLOWED_DOMAINS and domain not in ALLOWED_DOMAINS:
        raise HTTPException(400,"Use an allowed company email address")
    if db.scalar(select(User).where(User.email==email)):
        raise HTTPException(409,"An account with this email already exists")
    name=data.name.strip()
    department=data.department.strip() or "General"
    user=User(name=name,email=email,password_hash=pwd_context.hash(data.password),department=department,
              role="employee",is_approved=True,is_active=True)
    db.add(user);db.commit();db.refresh(user)
    return user_json(user)

@app.patch("/api/admin/users/{uid}")
def update_user(uid:int,data:UserUpdate,admin:User=Depends(require_admin),db:Session=Depends(get_db)):
    protected_fields={"is_active","is_approved","role"}
    if uid==admin.id and protected_fields.intersection(data.model_dump(exclude_unset=True)):
        raise HTTPException(400,"You cannot change your own administrator access")
    u=db.get(User,uid)
    if not u: raise HTTPException(404,"User not found")
    for key,value in data.model_dump(exclude_unset=True).items():
        if key=="role" and value not in ("admin","employee"): raise HTTPException(400,"Invalid role")
        setattr(u,key,value)
    db.commit();db.refresh(u)
    return user_json(u)

@app.websocket("/ws")
async def websocket_endpoint(ws:WebSocket):
    await ws.accept()
    try:
        credentials=await asyncio.wait_for(ws.receive_json(),timeout=10)
        if credentials.get("type")!="auth" or not isinstance(credentials.get("token"),str):
            raise HTTPException(401,"Invalid WebSocket authentication")
        with SessionLocal() as db:
            user=current_user_from_token(credentials["token"],db)
            uid=user.id
    except WebSocketDisconnect:
        return
    except (HTTPException, asyncio.TimeoutError):
        await ws.close(code=1008);return
    await hub.connect(uid,ws)
    await hub.send_user(uid,{"type":"presence","user_id":uid,"online":True})
    try:
        while True:
            data=await ws.receive_json()
            if data.get("type")=="typing":
                cid=int(data.get("conversation_id",0))
                with SessionLocal() as db:
                    if is_member(db,cid,uid):
                        conv=db.get(Conversation,cid)
                        for member in conv.members:
                            if member.id!=uid: await hub.send_user(member.id,{"type":"typing","conversation_id":cid,"user_id":uid,"name":user.name})
    except WebSocketDisconnect: pass
    finally:
        hub.disconnect(uid,ws)
        if not hub.connections.get(uid):
            with SessionLocal() as db:
                for c in (db.get(User,uid).conversations if db.get(User,uid) else []):
                    await hub.send_conversation(db,c.id,{"type":"presence","user_id":uid,"online":False,"last_seen":hub.last_seen.get(uid)})

app.mount("/",StaticFiles(directory="app/static",html=True),name="static")
