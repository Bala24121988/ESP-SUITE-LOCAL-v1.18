#!/usr/bin/env python3

import admin
import admission
import time
import json
import re
import argparse
import tempfile
import sqlite3
import secrets


def initialize(db):
    with db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS v18_complaints (
                tenant TEXT NOT NULL
                    REFERENCES v18_tenants(id),
                event_id TEXT NOT NULL,
                recipient TEXT NOT NULL,
                reason TEXT NOT NULL,
                ts INTEGER NOT NULL,
                PRIMARY KEY(tenant,event_id)
            )
        """)


def complaint(db,tenant,event_id,recipient,reason):
    recipient=admission.mailbox(recipient)

    if not re.fullmatch(r"[A-Za-z0-9_-]{16,128}",event_id):
        raise ValueError("Invalid event ID")

    if reason not in (
        "verified_complaint",
        "permanent_recipient_failure",
        "manual_suppression"
    ):
        raise ValueError("Invalid complaint reason")

    try:
        db.execute("BEGIN IMMEDIATE")

        existing=db.execute("""
            SELECT recipient,reason FROM v18_complaints
            WHERE tenant=? AND event_id=?
        """,(tenant,event_id)).fetchone()

        if existing:
            if (
                existing["recipient"]!=recipient
                or existing["reason"]!=reason
            ):
                raise ValueError("Conflicting event replay")

            db.commit()
            return {"status":"duplicate"}

        now=int(time.time())

        db.execute("""
            INSERT INTO v18_complaints
            VALUES(?,?,?,?,?)
        """,(tenant,event_id,recipient,reason,now))

        db.execute("""
            INSERT OR IGNORE INTO suppressions
            (tenant,recipient) VALUES(?,?)
        """,(tenant,recipient))

        db.execute("""
            UPDATE v18_consent
            SET status='withdrawn',updated_at=?
            WHERE tenant=? AND recipient=?
        """,(now,tenant,recipient))

        admin.audit(db,tenant,"recipient_suppression",reason)

        db.commit()

        return {"status":"suppressed"}

    except Exception:
        db.rollback()
        raise


def usage(db,tenant):
    account=db.execute("""
        SELECT rpm,hourly,daily,monthly,active
        FROM v18_tenants WHERE id=?
    """,(tenant,)).fetchone()

    if not account:
        raise ValueError("Unknown tenant")

    now=int(time.time())

    result={
        "tenant":tenant,
        "active":bool(account["active"]),
        "windows":{}
    }

    for name,seconds in (
        ("rpm",60),
        ("hourly",3600),
        ("daily",86400),
        ("monthly",2592000)
    ):
        used=db.execute("""
            SELECT COALESCE(SUM(recipients),0)
            FROM v18_usage
            WHERE tenant=? AND ts>?
        """,(tenant,now-seconds)).fetchone()[0]

        limit=account[name]

        result["windows"][name]={
            "used":used,
            "limit":limit,
            "remaining":max(0,limit-used)
        }

    result["channels"]={
        row["channel"]:row["total"]
        for row in db.execute("""
            SELECT channel,SUM(recipients) AS total
            FROM v18_usage WHERE tenant=?
            GROUP BY channel
        """,(tenant,))
    }

    result["submissions"]={
        row["state"]:row["total"]
        for row in db.execute("""
            SELECT state,COUNT(*) AS total
            FROM v18_submissions WHERE tenant=?
            GROUP BY state
        """,(tenant,))
    }

    result["complaints"]=db.execute("""
        SELECT COUNT(*) FROM v18_complaints
        WHERE tenant=?
    """,(tenant,)).fetchone()[0]

    result["suppressed"]=db.execute("""
        SELECT COUNT(*) FROM suppressions
        WHERE tenant=?
    """,(tenant,)).fetchone()[0]

    return result


def selftest():
    with tempfile.TemporaryDirectory() as tmp:

        path=tmp+"/test.sqlite"

        with sqlite3.connect(
            "file:"+admin.DB+"?mode=ro",uri=True
        ) as src:
            with sqlite3.connect(path) as dst:
                src.backup(dst)

        db=admin.connect(path)
        initialize(db)

        tenant="fixture_"+secrets.token_hex(8)
        other="fixture_"+secrets.token_hex(8)
        recipient="recipient@example.com"

        admin.create_tenant(
            db,tenant,"Complaint fixture",5,10,20,100
        )

        admin.create_tenant(
            db,other,"Isolation fixture",5,10,20,100
        )

        event=secrets.token_hex(16)

        result=complaint(
            db,tenant,event,recipient,
            "verified_complaint"
        )

        assert result["status"]=="suppressed"

        assert complaint(
            db,tenant,event,recipient,
            "verified_complaint"
        )["status"]=="duplicate"

        try:
            complaint(
                db,tenant,event,recipient,
                "manual_suppression"
            )
        except ValueError:
            pass
        else:
            raise AssertionError("Conflicting replay accepted")

        assert usage(db,tenant)["complaints"]==1
        assert usage(db,tenant)["suppressed"]==1
        assert usage(db,other)["suppressed"]==0
        assert usage(db,tenant)["windows"]["rpm"]["remaining"]==5

        assert db.execute(
            "PRAGMA quick_check"
        ).fetchone()[0]=="ok"

        db.close()

    print("PASS: Complaint suppression")
    print("PASS: Idempotent complaint replay")
    print("PASS: Conflicting replay rejected")
    print("PASS: Tenant isolation")
    print("PASS: Usage metering")
    print("PASS: Database integrity")


if __name__=="__main__":
    import os

    if os.geteuid()!=0:
        raise SystemExit("Root administration required")

    p=argparse.ArgumentParser()
    sub=p.add_subparsers(dest="command",required=True)

    sub.add_parser("selftest")
    sub.add_parser("initialize")

    u=sub.add_parser("usage")
    u.add_argument("tenant")

    args=p.parse_args()

    if args.command=="selftest":
        selftest()
    else:
        db=admin.connect(admin.DB)

        try:
            if args.command=="initialize":
                initialize(db)
                print("Complaint schema installed")
            elif args.command=="usage":
                print(json.dumps(
                    usage(db,args.tenant),indent=2
                ))
        finally:
            db.close()
