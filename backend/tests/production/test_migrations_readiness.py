from pathlib import Path
from secrets import token_urlsafe
from types import SimpleNamespace
from uuid import uuid4
import json
import logging

from alembic import command
from alembic.config import Config
import httpx
import pytest
from sqlalchemy import select, text, inspect
from sqlalchemy.exc import DBAPIError

from app.models import User, Document, DocumentChunk, ReleaseConsent, utcnow
from app.services import readiness
from app.services.object_storage import SupabasePDFStorage
from app.core.preview_health_host import deployment_health_host
from .test_release import production_config


def migration_config(factory):
    cfg=Config(str(Path(__file__).resolve().parents[2]/"alembic.ini"))
    cfg.attributes["url"]=factory.kw["bind"].url
    return cfg


def test_additive_migration_roundtrip_preserves_vectors_and_preview(factory):
    cfg=migration_config(factory)
    command.downgrade(cfg,"0005")
    owner,doc,storage=uuid4(),uuid4(),uuid4()
    with factory.begin() as db:
        db.add(User(id=owner,full_name="Synthetic",email="migration@example.com",password_hash="synthetic"))
        db.flush()
        db.add(Document(id=doc,owner_id=owner,original_name="synthetic.pdf",storage_id=storage,
                        size=100,page_count=1,chunk_count=1,content_hash="a"*64,
                        embedding_model="existing-model",chunk_size=700,chunk_overlap=100,index_hash="b"*64))
        db.flush()
        db.add(DocumentChunk(document_id=doc,page=1,text="Synthetic preserved fact",position=0,vector=b"stored-vector"))
    command.upgrade(cfg,"0007")
    command.check(cfg)
    for target in ("0006","0005","0007"):
        if target=="0007": command.upgrade(cfg,target)
        else: command.downgrade(cfg,target)
        with factory() as db:
            assert db.scalar(select(DocumentChunk.vector).where(DocumentChunk.document_id==doc))==b"stored-vector"
            assert db.get(User,owner).email=="migration@example.com"
            assert db.scalar(text("SELECT version_num FROM askmydocs_preview_vercel.alembic_version"))=="0006"
    command.check(cfg)


def test_downgrade_refuses_losing_consent(factory):
    with factory.begin() as db:
        user=User(full_name="Synthetic",email="consent@example.com",password_hash="synthetic")
        db.add(user);db.flush()
        db.add(ReleaseConsent(user_id=user.id,policy_version="synthetic",accepted_at=utcnow()))
    with pytest.raises(DBAPIError): command.downgrade(migration_config(factory),"0006")
    with factory() as db:
        assert db.scalar(text("SELECT version_num FROM public.alembic_version"))=="0007"


class FakeSession:
    def __init__(self):
        self.schemas=["public"]; self.head=["0007"]; self.preview=["0006"]; self.allowed=True
        self.parameters=dict(readiness.STRICT_TLS); self.active=True; self.closed=False
    def execute(self,statement,params=None):
        sql=str(statement)
        scalar=True
        rows=[]
        if "current_schemas(false)" in sql: scalar=self.schemas
        elif "public.alembic_version" in sql: rows=self.head
        elif "askmydocs_preview_vercel.alembic_version" in sql: rows=self.preview
        elif "has_table_privilege" in sql: scalar=self.allowed
        return SimpleNamespace(scalar_one=lambda:scalar,scalars=lambda:SimpleNamespace(all=lambda:rows))
    def connection(self):
        return SimpleNamespace(connection=SimpleNamespace(driver_connection=SimpleNamespace(
            pgconn=SimpleNamespace(ssl_in_use=self.active),info=SimpleNamespace(get_parameters=lambda:self.parameters))))
    def close(self): self.closed=True


@pytest.fixture
def diagnostic(monkeypatch,tmp_path):
    monkeypatch.setenv("VERCEL","1");monkeypatch.setenv("VERCEL_ENV","production")
    bundle=tmp_path/"ca.pem";bundle.write_text("synthetic bundle readability")
    monkeypatch.setenv("SSL_CERT_FILE",str(bundle));monkeypatch.setattr(readiness,"DEBIAN_CA_BUNDLE",bundle)
    monkeypatch.setattr(readiness.pq,"__impl__","binary")
    db=FakeSession()
    storage=SupabasePDFStorage("https://lgimxeorcsofqoufbjdu.supabase.co","private-pdfs","sb_secret_synthetic",
                              max_bytes=10485760,transport=httpx.MockTransport(lambda request:httpx.Response(
                              200,json={"public":False,"allowed_mime_types":["application/pdf"],"file_size_limit":11534336})))
    library=SimpleNamespace(remote_pdfs=storage,indexes=None)
    yield db,library
    storage.close()


def test_production_readiness_passes(diagnostic):
    db,library=diagnostic
    assert readiness.check_dependencies(lambda:db,production_config(),library)
    assert db.closed

@pytest.mark.parametrize("field,value",[
    ("schemas",["askmydocs_preview_vercel"]),("schemas",["public","other"]),
    ("head",["0006"]),("head",["0007","0007"]),("preview",["0007"]),("allowed",False),("active",False),
    ("parameters",{"sslmode":"require","sslrootcert":"system","channel_binding":"require"}),
])
def test_production_readiness_fails_closed(diagnostic,field,value,caplog):
    db,library=diagnostic
    setattr(db,field,value)
    with caplog.at_level(logging.INFO,logger="uvicorn.error"):
        assert not readiness.check_dependencies(lambda:db,production_config(),library)
    events=[json.loads(record.message) for record in caplog.records]
    assert all(set(event)=={"check","status","error_category","elapsed_ms"} for event in events)
    assert "synthetic" not in caplog.text
    assert db.closed

def test_production_mode_cannot_run_in_preview(diagnostic,monkeypatch):
    db,library=diagnostic
    monkeypatch.setenv("VERCEL_ENV","preview")
    assert not readiness.check_dependencies(lambda:db,production_config(),library)

@pytest.mark.parametrize("payload",[
    {"public":True}, {"public":False,"allowed_mime_types":["application/pdf"],"file_size_limit":99999999},
    {"public":False,"allowed_mime_types":["*"],"file_size_limit":11534336},
])
def test_bucket_limits_are_verified(payload):
    with httpx.Client(): pass
    storage=SupabasePDFStorage("https://lgimxeorcsofqoufbjdu.supabase.co","private-pdfs","sb_secret_synthetic",
                              max_bytes=10485760,transport=httpx.MockTransport(lambda r:httpx.Response(200,json=payload)))
    try:
        with pytest.raises(OSError): storage.require_private_bucket(require_pdf_limits=True)
    finally: storage.close()

def test_generated_production_host_requires_explicit_mode(monkeypatch):
    monkeypatch.setenv("VERCEL","1");monkeypatch.setenv("VERCEL_ENV","production")
    monkeypatch.setenv("VERCEL_URL","synthetic-demo.vercel.app")
    assert deployment_health_host() is None
    assert deployment_health_host(production=True)=="synthetic-demo.vercel.app"


def test_production_quota_grants_are_limited(factory):
    from sqlalchemy.exc import ProgrammingError
    from sqlalchemy.orm import Session
    from app.services.gemini_budget import GeminiBudget

    with factory.begin() as db:
        db.execute(text("CREATE ROLE ci_release_quota NOLOGIN"))
        db.execute(text("GRANT USAGE ON SCHEMA askmydocs_preview_vercel TO ci_release_quota"))
        db.execute(text("GRANT SELECT, INSERT, DELETE ON askmydocs_preview_vercel.gemini_call_reservations TO ci_release_quota"))
    engine = factory.kw["bind"]
    with engine.connect() as connection:
        connection.execute(text("SET ROLE ci_release_quota"))
        connection.commit()
        from sqlalchemy.orm import sessionmaker
        GeminiBudget(sessionmaker(connection), per_minute=2, per_day=10,
                     schema="askmydocs_preview_vercel").reserve()
        with pytest.raises(ProgrammingError):
            connection.execute(text("SELECT id FROM askmydocs_preview_vercel.users LIMIT 1"))
        connection.rollback()
        connection.execute(text("RESET ROLE"))
        connection.commit()
