#!/usr/bin/env python3

import admin
import dispatch
import sqlite3
import time
import json
import tempfile
import secrets


def transition(db,ident,expected,target):
    allowed={
        "held":{"cancelled"},
        "ready":{"held","cancelled"},
        "processing":{"unknown"},
        "unknown":set(),
        "accepted":set(),
        "failed":set(),
        "cancelled":set()
    }

    if target not in allowed.get(expected,set()):
        raise ValueError("Forbidden dispatch transition")

    try:
        db.execute("BEGIN IMMEDIATE")

        cur=db.execute("""
            UPDATE v18_dispatch
            SET state=?,updated_at=?,next_attempt=NULL
            WHERE submission=? AND state=?
        """,(target,int(time.time()),ident,expected))

        if cur.rowcount!=1:
            raise ValueError("Job state mismatch")

        db.commit()

    except Exception:
        db.rollback()
        raise


def recover_interrupted(db):
    try:
        db.execute("BEGIN IMMEDIATE")

        cur=db.execute("""
            UPDATE v18_dispatch
            SET state='unknown',
                updated_at=?,
                next_attempt=NULL,
                last_error='Interrupted dispatch; reconciliation required'
            WHERE state='processing'
        """,(int(time.time()),))

        count=cur.rowcount
        db.commit()
        return count

    except Exception:
        db.rollback()
        raise


def inspect_queue(db):
    missing=db.execute("""
        SELECT COUNT(*)
        FROM v18_submissions s
        LEFT JOIN v18_dispatch d ON d.submission=s.id
        WHERE s.state='reserved'
        AND d.submission IS NULL
    """).fetchone()[0]

    unsafe=db.execute("""
        SELECT COUNT(*) FROM v18_dispatch
        WHERE state IN ('ready','processing')
    """).fetchone()[0]

    unknown=db.execute("""
        SELECT COUNT(*) FROM v18_dispatch
        WHERE state='unknown'
    """).fetchone()[0]

    result={
        "missing_dispatch_jobs":missing,
        "unsafe_dispatch_jobs":unsafe,
        "unknown_delivery_jobs":unknown,
        "delivery":"disabled"
    }

    result["status"]="ready" if (
        missing==0 and unsafe==0 and unknown==0
    ) else "attention_required"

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

        tenant="fixture_"+secrets.token_hex(8)

        admin.create_tenant(
            db,tenant,"Dispatch safety fixture",5,10,20,100
        )

        key=admin.issue_key(db,tenant,"api")

        def fixture(state):
            ident=secrets.token_hex(16)
            now=int(time.time())

            with db:
                db.execute("""
                    INSERT INTO v18_submissions
                    (id,tenant,credential,channel,sender,
                     recipient,content_hash,state,created_at)
                    VALUES(?,?,?,?,?,?,?,'reserved',?)
                """,(
                    ident,tenant,key["credential_id"],
                    "api","sender@example.com",
                    "recipient@example.com","0"*64,now
                ))

                db.execute("""
                    INSERT INTO v18_dispatch
                    (submission,state,created_at,updated_at)
                    VALUES(?,?,?,?)
                """,(ident,state,now,now))

            return ident

        held=fixture("held")

        try:
            transition(db,held,"held","ready")
        except ValueError:
            print("PASS: Unauthorized release blocked")
        else:
            raise AssertionError("Release unexpectedly allowed")

        transition(db,held,"held","cancelled")
        print("PASS: Held job cancellation")

        processing=fixture("processing")

        assert recover_interrupted(db)>=1

        assert db.execute("""
            SELECT state FROM v18_dispatch
            WHERE submission=?
        """,(processing,)).fetchone()[0]=="unknown"

        print("PASS: Interrupted dispatch becomes unknown")

        try:
            transition(db,processing,"unknown","ready")
        except ValueError:
            print("PASS: Ambiguous delivery cannot automatically retry")
        else:
            raise AssertionError("Unsafe retry allowed")

        assert db.execute(
            "PRAGMA quick_check"
        ).fetchone()[0]=="ok"

        db.close()

    print("PASS: Isolated dispatch safety tests")


if __name__=="__main__":
    import sys

    if sys.argv[1:]==["selftest"]:
        selftest()

    elif sys.argv[1:]==["status"]:
        db=admin.connect(admin.DB)
        result=inspect_queue(db)
        db.close()
        print(json.dumps(result,indent=2))
        raise SystemExit(
            0 if result["status"]=="ready" else 1
        )

    else:
        raise SystemExit("Supported commands: selftest, status")
