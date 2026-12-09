from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from secrets import token_urlsafe
from uuid import uuid4
import os

from alembic import command
from alembic.config import Config
from fastapi import HTTPException
import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.container_server import configure_environment
from app.models import (User, ReleaseConsent, ReleaseInvitation, ReleaseDocumentApproval,
                        GeminiCallReservation, PreviewUsageEvent, PendingPDFCleanup, utcnow)
from app.services.release_admission import POLICY, digest, require_approved_pdf
from app.services.gemini_budget import GeminiBudget
from app.services.preview_controls import SharedUsage
from app.services.release_storage import reserve_capacity
from app.rag.gemini import GeminiBudgetExceeded, ProviderUnavailable

PASSWORD = "SyntheticPassword123"
def invite(factory, email, **overrides):
    token = token_urlsafe(48)
    fields = dict(token_digest=digest(token), email_digest=digest(email.lower()),
                  reviewed_at=utcnow(), expires_at=utcnow()+timedelta(hours=24))
    fields.update(overrides)
    with factory.begin() as db:
        db.add(ReleaseInvitation(**fields))
    return token

def register(client, factory, email=None, **overrides):
    email = email or uuid4().hex+"@example.com"
    payload = dict(email=email, full_name="Synthetic User", password=PASSWORD, confirm_password=PASSWORD,
                   invitation=invite(factory,email), adult=True, india=True, non_sensitive=True, consent=True)
    payload.update(overrides)
    return email, client.post("/api/auth/register", json=payload)

def login(client, email):
    result=client.post("/api/auth/login",json={"email":email,"password":PASSWORD})
    assert result.status_code==200
    return {"Authorization":"Bearer "+result.json()["access_token"]}

def test_register_login_consent_revocation_and_refresh(client,factory):
    email,response=register(client,factory)
    assert response.status_code==201
    headers=login(client,email)
    assert client.get("/api/private",headers=headers).status_code==200
    old=client.cookies.get("askmydocs_refresh")
    refreshed=client.post("/api/auth/refresh")
    assert refreshed.status_code==200 and client.cookies.get("askmydocs_refresh")!=old
    headers={"Authorization":"Bearer "+refreshed.json()["access_token"]}
    assert client.delete("/api/release/consent",headers=headers).status_code==204
    assert client.get("/api/private",headers=headers).status_code==403
    assert client.post("/api/auth/logout").status_code==204
    assert client.get("/api/private",headers=headers).status_code==401

@pytest.mark.parametrize("name",["adult","india","non_sensitive","consent"])
def test_declarations_required(client,factory,name):
    _,response=register(client,factory,**{name:False})
    assert response.status_code==403
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(User))==0
        assert db.scalar(select(func.count()).select_from(ReleaseConsent))==0

def test_uninvited_and_wrong_email_and_expired(client,factory):
    _,response=register(client,factory,invitation=token_urlsafe(48))
    assert response.status_code==403
    wrong=invite(factory,"wrong@example.com")
    _,response=register(client,factory,invitation=wrong)
    assert response.status_code==403
    expired=invite(factory,"old@example.com",expires_at=utcnow()-timedelta(seconds=1))
    _,response=register(client,factory,email="old@example.com",invitation=expired)
    assert response.status_code==403

def test_replay_invitation_and_user_isolation(client,factory):
    email="reader@example.com"
    token=invite(factory,email)
    _,r=register(client,factory,email=email,invitation=token)
    assert r.status_code==201
    _,r=register(client,factory,email=email,invitation=token)
    assert r.status_code==403
    h1=login(client,email)
    email2,r=register(client,factory)
    assert r.status_code==201
    h2=login(client,email2)
    assert client.delete("/api/release/consent",headers=h1).status_code==204
    assert client.get("/api/private",headers=h1).status_code==403
    assert client.get("/api/private",headers=h2).status_code==200

def test_csrf_and_missing_auth(client,factory):
    assert client.get("/api/private").status_code==401
    _,r=register(client,factory)
    assert r.status_code==201
    assert client.post("/api/auth/login",json={"email":"x@example.com","password":PASSWORD},
                       headers={"X-AskMyDocs-Session":"bad"}).status_code==403

@pytest.mark.parametrize("country",["US","GB","","in","IN,US"])
def test_region_rejected(client,country):
    assert client.get("/api/private",headers={"x-vercel-ip-country":country}).status_code==403

@pytest.mark.parametrize("ip",["","127.0.0.1","8.8.8.8,1.1.1.1","garbage"])
def test_ingress_ip_rejected(client,ip):
    assert client.get("/api/private",headers={"x-vercel-forwarded-for":ip}).status_code==403

def test_missing_runtime_and_large_auth_body(client,monkeypatch):
    monkeypatch.delenv("VERCEL")
    assert client.get("/api/private").status_code==503
    monkeypatch.setenv("VERCEL","1")
    assert client.post("/api/auth/login",content=b"x"*16385).status_code==413

def test_per_ip_and_per_user_windows(client,factory,settings):
    settings.release_ip_requests_per_minute=2
    assert client.get("/api/private").status_code==401
    assert client.get("/api/private").status_code==401
    assert client.get("/api/private").status_code==429

def test_concurrent_enrollment_limit(client,factory,settings):
    settings.release_max_users=2
    settings.release_signups_per_day=5
    payloads=[]
    for _ in range(6):
        email=uuid4().hex+"@example.com"
        payloads.append(dict(email=email,full_name="Synthetic User",password=PASSWORD,confirm_password=PASSWORD,
                             invitation=invite(factory,email),adult=True,india=True,non_sensitive=True,consent=True))
    with ThreadPoolExecutor(max_workers=6) as pool:
        codes=list(pool.map(lambda p:client.post("/api/auth/register",json=p).status_code,payloads))
    assert codes.count(201)==2 and codes.count(429)==4
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(User))==2

def test_daily_enrollment_limit(client,factory,settings):
    settings.release_signups_per_day=1
    assert register(client,factory)[1].status_code==201
    assert register(client,factory)[1].status_code==429

def test_persistent_concurrent_rate_limit(factory):
    limiters=[SharedUsage(factory,"persistent"),SharedUsage(factory,"persistent")]
    with ThreadPoolExecutor(max_workers=8) as pool:
        allowed=list(pool.map(lambda i:limiters[i%2].reserve("same",2),range(8)))
    assert sum(allowed)==2
    assert not SharedUsage(factory,"persistent").reserve("same",2)
    assert SharedUsage(factory,"persistent").reserve("another",2)

def test_shared_gemini_two_environments(factory):
    url=factory.kw["bind"].url.update_query_dict({"options":"-csearch_path=askmydocs_preview_vercel"})
    engine=create_engine(url,hide_parameters=True)
    preview=sessionmaker(engine)
    budgets=[GeminiBudget(preview,per_minute=2,per_day=10),
             GeminiBudget(factory,per_minute=2,per_day=10,schema="askmydocs_preview_vercel")]
    def attempt(i):
        try: budgets[i%2].reserve(); return True
        except GeminiBudgetExceeded: return False
    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            assert sum(pool.map(attempt,range(8)))==2
        with factory() as db:
            assert db.scalar(select(func.count()).select_from(GeminiCallReservation))==0
            assert db.scalar(text("SELECT count(*) FROM askmydocs_preview_vercel.gemini_call_reservations"))==2
        with factory.begin() as db:
            db.execute(text("UPDATE askmydocs_preview_vercel.gemini_call_reservations SET reserved_at=clock_timestamp()-interval '2 minutes'"))
            for _ in range(8):
                db.execute(text("INSERT INTO askmydocs_preview_vercel.gemini_call_reservations(id,reserved_at) VALUES (:id,clock_timestamp()-interval '2 minutes')"),{"id":uuid4()})
        with pytest.raises(GeminiBudgetExceeded): budgets[1].reserve()
    finally: engine.dispose()

def test_shared_budget_fails_closed(factory):
    class Missing:
        def begin(self):
            from sqlalchemy.exc import OperationalError
            raise OperationalError(None,None,Exception("synthetic secret"))
    with pytest.raises(ProviderUnavailable,match="Could not verify"):
        GeminiBudget(Missing(),per_minute=2,per_day=10).reserve()

def test_shared_storage_read_allowance(factory):
    url=factory.kw["bind"].url.update_query_dict({"options":"-csearch_path=askmydocs_preview_vercel"})
    engine=create_engine(url,hide_parameters=True)
    try:
        preview=SharedUsage(sessionmaker(engine),"supabase")
        production=SharedUsage(factory,"supabase",schema="askmydocs_preview_vercel")
        preview.allow_read(100,150)
        with pytest.raises(OSError): production.allow_read(100,150)
    finally: engine.dispose()

def test_reviewed_pdf_and_storage_capacity(factory,settings):
    with factory.begin() as db:
        with pytest.raises(HTTPException): require_approved_pdf(db,"a"*64)
        db.add(ReleaseDocumentApproval(content_hash="a"*64,reviewed_at=utcnow()))
        db.flush()
        require_approved_pdf(db,"a"*64)
        reserve_capacity(db,settings)
        db.add(PendingPDFCleanup(storage_id=uuid4(),owner_id=uuid4(),storage_scope="synthetic",
                                 available_at=utcnow()+timedelta(hours=3)))
    settings.release_storage_bytes=20_971_520
    with factory.begin() as db:
        with pytest.raises(HTTPException): reserve_capacity(db,settings)

def production_config(**updates):
    values=dict(_env_file=None, app_env="production",vercel_production=True,
                database_url="postgresql://synthetic:synthetic@db.example.invalid/db?sslmode=verify-full&sslrootcert=system&channel_binding=require&options=-csearch_path%3Dpublic",
                gemini_api_key="synthetic",jwt_secret_key="abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGH",
                cron_secret="ABCDEFGHIJKLMNOPQRSTUVWXYZ9876543210abcdefgh",
                refresh_cookie_secure=True,pdf_storage_backend="supabase",faiss_cache_enabled=False,
                supabase_storage_url="https://lgimxeorcsofqoufbjdu.supabase.co",supabase_storage_bucket="private-pdfs",
                supabase_storage_key="sb_secret_synthetic",cors_origins=["https://demo.example.invalid"],trusted_hosts=["demo.example.invalid"])
    values.update(updates)
    return Settings(**values)

def test_valid_production_configuration():
    assert production_config().hosted

@pytest.mark.parametrize("patch",[
    {"vercel_preview":True},{"cron_secret":""},{"refresh_cookie_secure":False},
    {"faiss_cache_enabled":True},{"gemini_calls_per_day":11},{"gemini_calls_per_minute":3},
    {"gemini_model":"other"},{"supabase_storage_bucket":"public"},{"trusted_hosts":["other.invalid"]},
    {"release_max_users":21},{"cors_origins":["http://demo.example.invalid"]},
])
def test_invalid_production_configuration(patch):
    with pytest.raises(ValueError): production_config(**patch)

@pytest.mark.parametrize("old,new",[
    ("verify-full","require"),("channel_binding=require","channel_binding=prefer"),
    ("sslrootcert=system","sslrootcert=other"),("search_path%3Dpublic","search_path%3Daskmydocs_preview_vercel"),
    ("db.example.invalid","db-pooler.example.invalid"),
])
def test_tls_and_schema_settings(old,new):
    url=production_config().database_url.replace(old,new)
    with pytest.raises(ValueError): production_config(database_url=url)

@pytest.mark.parametrize("mode",["preview","production"])
def test_entrypoint_selects_mode(monkeypatch,mode):
    for name in ("VERCEL_PREVIEW", "VERCEL_PRODUCTION"):
        # Register the original value even if the variable was absent.
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)
    monkeypatch.setenv("VERCEL","1");monkeypatch.setenv("VERCEL_ENV",mode)
    configure_environment()
    assert os.environ["VERCEL_PRODUCTION"]==str(mode=="production").lower()
    assert os.environ["VERCEL_PREVIEW"]==str(mode=="preview").lower()

@pytest.mark.parametrize("env",["development","","unknown"])
def test_entrypoint_rejects_unknown(monkeypatch,env):
    monkeypatch.setenv("VERCEL","1");monkeypatch.setenv("VERCEL_ENV",env)
    with pytest.raises(RuntimeError): configure_environment()

def test_entrypoint_rejects_conflicting_override(monkeypatch):
    monkeypatch.setenv("VERCEL","1");monkeypatch.setenv("VERCEL_ENV","production")
    monkeypatch.setenv("VERCEL_PREVIEW","true")
    with pytest.raises(RuntimeError): configure_environment()
