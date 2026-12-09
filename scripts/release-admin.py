"""Operate release invitations and approved PDF hashes through a private console."""
import argparse
from datetime import timedelta
from getpass import getpass, GetPassWarning
from hashlib import sha256
from pathlib import Path
import re
import sys
import warnings

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"backend"))
from app.database import postgres_url
from app.models import ReleaseInvitation, ReleaseDocumentApproval, ReleaseConsent, AuthSession
from app.services.release_admission import ADMISSION_LOCK, digest


def connection_url(raw):
    url=postgres_url(raw.strip())
    expected={"sslmode":"verify-full","sslrootcert":"system","channel_binding":"require","options":"-csearch_path=public"}
    if (not url.host or not url.host.endswith(".neon.tech") or "-pooler" in url.host.split(".")[0]
            or url.database!="neondb" or dict(url.query)!=expected or url.port not in (None,5432)):
        raise ValueError("Use the reviewed direct Neon public URL with all four strict connection options.")
    if sys.platform=="win32":
        import certifi
        url=url.update_query_dict({"sslrootcert":certifi.where()})
    return url


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    action=parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--invite",action="store_true")
    action.add_argument("--approve-pdf",type=Path)
    action.add_argument("--revoke-user",type=str)
    parser.add_argument("--reviewed-adult-in-india",action="store_true")
    parser.add_argument("--reviewed-nonsensitive",action="store_true")
    args=parser.parse_args()
    if args.invite and not args.reviewed_adult_in_india:
        parser.error("Review age eligibility, India access and developer-demo purpose before issuing an invitation.")
    if args.approve_pdf and not args.reviewed_nonsensitive:
        parser.error("Review the entire PDF for personal, confidential and sensitive material first.")
    warnings.simplefilter("error",GetPassWarning)
    url=connection_url(getpass("Existing direct Neon public URL (hidden): "))
    engine=create_engine(url,hide_parameters=True,poolclass=NullPool,connect_args={"connect_timeout":10})
    try:
        with Session(engine) as db, db.begin():
            driver=db.connection().connection.driver_connection
            params=driver.info.get_parameters()
            if not driver.pgconn.ssl_in_use or any(params.get(key)!=url.query[key] for key in ("sslmode","sslrootcert","channel_binding")):
                raise ValueError("Strict TLS verification failed.")
            if (db.scalar(text("SELECT current_schemas(false)"))!=["public"]
                    or db.execute(text("SELECT version_num FROM public.alembic_version")).scalars().all()!=["0007"]
                    or db.execute(text("SELECT version_num FROM askmydocs_preview_vercel.alembic_version")).scalars().all()!=["0006"]):
                raise ValueError("Expected production revision 0007 and Preview 0006.")
            db.execute(select(func.pg_advisory_xact_lock(ADMISSION_LOCK)))
            now=db.scalar(select(func.clock_timestamp()))
            if args.invite:
                from pydantic import TypeAdapter, EmailStr
                email=TypeAdapter(EmailStr).validate_python(getpass("Reviewed recipient email (hidden): ")).lower()
                token=getpass("Independent random invitation from your password manager (hidden, 43+ characters): ")
                if not re.fullmatch(r"[A-Za-z0-9_-]{43,128}",token):
                    raise ValueError("The invitation format is invalid.")
                if db.get(ReleaseInvitation,digest(token)) is not None:
                    raise ValueError("Choose a fresh independent invitation.")
                pending=db.scalar(select(func.count()).select_from(ReleaseInvitation).where(
                    ReleaseInvitation.used_at.is_(None),ReleaseInvitation.expires_at>now))
                if pending>=10:
                    raise ValueError("Ten pending invitations already exist.")
                db.add(ReleaseInvitation(token_digest=digest(token),email_digest=digest(email),
                                         reviewed_at=now,expires_at=now+timedelta(hours=24)))
            elif args.approve_pdf:
                data=args.approve_pdf.read_bytes()
                if not data.startswith(b"%PDF-") or not 0<len(data)<=10485760:
                    raise ValueError("Use a reviewed PDF no larger than 10 MiB.")
                key=sha256(data).hexdigest()
                if db.get(ReleaseDocumentApproval,key) is None:
                    db.add(ReleaseDocumentApproval(content_hash=key,reviewed_at=now))
            else:
                from uuid import UUID
                from sqlalchemy import update
                owner=UUID(args.revoke_user)
                consent=db.get(ReleaseConsent,owner)
                if consent is None:
                    raise ValueError("No release consent exists for that user.")
                consent.revoked_at=now
                db.execute(update(AuthSession).where(AuthSession.user_id==owner).values(revoked_at=now))
        print("Release administration completed. No credentials were recorded.")
    finally:
        engine.dispose()


if __name__=="__main__":
    try:
        main()
    except (Exception,KeyboardInterrupt) as error:
        raise SystemExit("Release administration stopped ("+type(error).__name__+").") from None
