#!/usr/bin/env python3

import admin
import hashlib
import sqlite3
import time
import re
import secrets
import tempfile
import importlib.util
from email.parser import BytesParser
from email.policy import default
from concurrent.futures import ThreadPoolExecutor

SCANNER="/usr/local/sbin/esp-v17/scanner.py"


class Rejected(Exception):
    pass


def require(condition, reason):
    if not condition:
        raise Rejected(reason)


def mailbox(value):
    require(
        isinstance(value,str)
        and len(value)<=254
        and re.fullmatch(
            r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+"
            r"@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}",
            value
        ),
        "Invalid mailbox"
    )
    return value.lower()


def scanner_gate(raw):
    spec=importlib.util.spec_from_file_location(
        "esp_scanner",SCANNER
    )
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    require(
        mod.gate(raw,store=True) is True,
        "Scanner did not approve message"
    )


def validate_message(raw,sender,recipient):
    require(
        isinstance(raw,bytes)
        and 0<len(raw)<=1048576,
        "Invalid message size"
    )

    msg=BytesParser(policy=default).parsebytes(raw)

    require(not msg.defects,"Malformed message")

    for header,expected in (
        ("From",sender),("To",recipient)
    ):
        fields=msg.get_all(header,[])

        require(
            len(fields)==1,
            "Missing or duplicate address header"
        )

        addresses=fields[0].addresses

        require(
            len(addresses)==1
            and addresses[0].addr_spec.lower()==expected,
            "Envelope/header mismatch"
        )

    for header in (
        "Cc","Bcc","Resent-From","Resent-To",
        "Resent-Cc","Resent-Bcc","Sender"
    ):
        require(
            not msg.get_all(header),
            "Unsupported address header"
        )


def policy(db,key,channel,sender,recipient,now):
    identity=admin.authenticate(db,key,channel)
    require(identity is not None,"Authentication failed")
    return recipient_policy(db,identity,sender,recipient,now)


def recipient_policy(db,identity,sender,recipient,now):
    """Check recipient eligibility for a credential authenticated by the caller."""
    tenant=identity["tenant"]

    account=db.execute(
        "SELECT * FROM v18_tenants WHERE id=?",
        (tenant,)
    ).fetchone()

    domain=sender.rsplit("@",1)[1]

    require(db.execute(
        """SELECT 1 FROM v18_domains
        WHERE tenant=? AND domain=?
        AND active=1 AND verified_at IS NOT NULL""",
        (tenant,domain)
    ).fetchone(),"Sender domain not verified")

    require(db.execute(
        """SELECT 1 FROM v18_consent
        WHERE tenant=? AND recipient=?
        AND status='granted'""",
        (tenant,recipient)
    ).fetchone(),"Recipient consent missing")

    require(not db.execute(
        """SELECT 1 FROM suppressions
        WHERE tenant=? AND recipient=?""",
        (tenant,recipient)
    ).fetchone(),"Recipient suppressed")

    for column,seconds in (
        ("rpm",60),
        ("hourly",3600),
        ("daily",86400),
        ("monthly",2592000)
    ):
        used=db.execute(
            """SELECT COALESCE(SUM(recipients),0)
            FROM v18_usage
            WHERE tenant=? AND ts>?""",
            (tenant,now-seconds)
        ).fetchone()[0]

        require(
            used+1<=account[column],
            column+" quota exceeded"
        )

    return identity


def _admit(path,key,ident,channel,sender,
           recipient,raw,scan):

    require(channel in ("api","smtp"),
            "Invalid channel")

    require(
        isinstance(ident,str)
        and re.fullmatch(r"[a-f0-9]{32}",ident),
        "Invalid submission ID"
    )

    sender=mailbox(sender)
    recipient=mailbox(recipient)

    validate_message(raw,sender,recipient)

    digest=hashlib.sha256(raw).hexdigest()

    db=admin.connect(path)

    try:
        # Reject unauthorized requests before expensive scanning.
        policy(
            db,key,channel,sender,recipient,
            int(time.time())
        )

        require(not db.execute(
            "SELECT 1 FROM v18_submissions WHERE id=?",
            (ident,)
        ).fetchone(),"Duplicate submission")

        # Actual content scan outside the database write lock.
        scan(raw)

        # Recheck all policies atomically after scanning.
        db.execute("BEGIN IMMEDIATE")

        now=int(time.time())

        identity=policy(
            db,key,channel,sender,recipient,now
        )

        require(not db.execute(
            "SELECT 1 FROM v18_submissions WHERE id=?",
            (ident,)
        ).fetchone(),"Duplicate submission")

        db.execute(
            """INSERT INTO v18_submissions
            (id,tenant,credential,channel,sender,
            recipient,content_hash,state,created_at)
            VALUES(?,?,?,?,?,?,?,'reserved',?)""",
            (
                ident,identity["tenant"],
                identity["id"],channel,sender,
                recipient,digest,now
            )
        )

        db.execute(
            """INSERT INTO v18_usage
            (submission,tenant,channel,recipients,ts)
            VALUES(?,?,?,1,?)""",
            (ident,identity["tenant"],channel,now)
        )

        db.execute(
            """INSERT INTO v18_dispatch
            (submission,state,created_at,updated_at)
            VALUES(?,'held',?,?)""",
            (ident,now,now)
        )

        admin.audit(
            db,identity["tenant"],
            "submission_reserve","success"
        )

        db.commit()

        return {"id":ident,"state":"reserved"}

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


def admit(key,ident,channel,sender,recipient,raw):
    # Production entry point always uses the real scanner.
    import storage
    import fcntl

    with open("/run/lock/esp-v18-admission.lock","a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)

        db=admin.connect(admin.DB)
        try:
            require(not db.execute(
                "SELECT 1 FROM v18_submissions WHERE id=?",
                (ident,)
            ).fetchone(),"Duplicate submission")
        finally:
            db.close()

        def scan_and_store(message):
            scanner_gate(message)
            storage.store(ident,message)

        # If the database transaction fails after storage,
        # preserve the encrypted orphan for reconciliation.
        # Never automatically acknowledge or dispatch it.
        return _admit(
            admin.DB,key,ident,channel,
            sender,recipient,raw,scan_and_store
        )


def selftest():
    with tempfile.TemporaryDirectory() as d:
        path=d+"/test.sqlite"

        with sqlite3.connect(
            "file:"+admin.DB+"?mode=ro",uri=True
        ) as src:
            with sqlite3.connect(path) as dst:
                src.backup(dst)

        db=admin.connect(path)

        tenant="fixture_"+secrets.token_hex(8)
        domain=tenant.replace("_","-")+".example.com"
        sender="test@"+domain
        recipient="recipient@example.com"

        admin.create_tenant(
            db,tenant,"Quota fixture",7,7,7,7
        )

        api=admin.issue_key(db,tenant,"api")
        smtp=admin.issue_key(db,tenant,"smtp")

        now=int(time.time())

        with db:
            db.execute(
                "UPDATE v18_tenants SET active=1 WHERE id=?",
                (tenant,)
            )

            db.execute(
                """UPDATE v18_credentials
                SET active=1 WHERE tenant=?""",
                (tenant,)
            )

            db.execute(
                """INSERT INTO v18_domains
                VALUES(?,?,?,?,1)""",
                (tenant,domain,"fixture",now)
            )

            db.execute(
                """INSERT INTO v18_consent
                VALUES(?,?,'granted','fixture',?)""",
                (tenant,recipient,now)
            )

        db.close()

        raw=(
            f"From: {sender}\r\n"
            f"To: {recipient}\r\n"
            "Subject: Local quota test\r\n"
            "\r\nLocal fixture only.\r\n"
        ).encode()

        def attempt(i):
            channel="api" if i%2 else "smtp"
            key=api if channel=="api" else smtp

            try:
                _admit(
                    path,key["secret"],
                    secrets.token_hex(16),channel,
                    sender,recipient,raw,lambda _:None
                )
                return 1
            except Rejected:
                return 0

        with ThreadPoolExecutor(max_workers=8) as pool:
            accepted=sum(pool.map(attempt,range(24)))

        assert accepted==7

        db=admin.connect(path)

        assert db.execute(
            """SELECT SUM(recipients)
            FROM v18_usage WHERE tenant=?""",
            (tenant,)
        ).fetchone()[0]==7

        # Reset only isolated fixture quotas.
        with db:
            db.execute(
                """UPDATE v18_tenants
                SET rpm=100,hourly=100,
                daily=100,monthly=100 WHERE id=?""",
                (tenant,)
            )

        db.close()

        ident=secrets.token_hex(16)

        _admit(
            path,api["secret"],ident,"api",
            sender,recipient,raw,lambda _:None
        )

        def must_reject(fn):
            try:
                fn()
            except Rejected:
                return
            raise AssertionError("Expected rejection")

        must_reject(lambda:_admit(
            path,api["secret"],ident,"api",
            sender,recipient,raw,lambda _:None
        ))

        def unavailable(_):
            raise Rejected("Scanner unavailable")

        must_reject(lambda:_admit(
            path,api["secret"],secrets.token_hex(16),
            "api",sender,recipient,raw,unavailable
        ))

        db=admin.connect(path)

        assert db.execute(
            """SELECT SUM(recipients)
            FROM v18_usage WHERE tenant=?""",
            (tenant,)
        ).fetchone()[0]==8

        with db:
            db.execute(
                """UPDATE v18_consent
                SET status='withdrawn'
                WHERE tenant=? AND recipient=?""",
                (tenant,recipient)
            )

        must_reject(lambda:_admit(
            path,api["secret"],secrets.token_hex(16),
            "api",sender,recipient,raw,lambda _:None
        ))

        assert db.execute(
            "PRAGMA quick_check"
        ).fetchone()[0]=="ok"

        db.close()

    print("PASS: 24 concurrent API/SMTP requests")
    print("PASS: exactly 7 accepted; 17 rejected")
    print("PASS: duplicate submission rejected")
    print("PASS: scanner failure blocks admission")
    print("PASS: failed scans do not consume quota")
    print("PASS: withdrawn consent blocks admission")
    print("PASS: isolated database integrity")


if __name__=="__main__":
    import sys

    if sys.argv[1:]==["selftest"]:
        selftest()
    else:
        raise SystemExit("Supported command: selftest")
