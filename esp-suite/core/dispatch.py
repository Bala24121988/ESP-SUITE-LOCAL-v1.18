#!/usr/bin/env python3

import admin
import sqlite3
import tempfile
import secrets
import time
import json
import os

DISABLED="/var/lib/esp-commercial-v18/dispatch.disabled"


def initialize(db):
    with db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS v18_dispatch (
                submission TEXT PRIMARY KEY
                    REFERENCES v18_submissions(id),
                state TEXT NOT NULL CHECK(state IN (
                    'held','ready','processing',
                    'accepted','unknown','failed','cancelled'
                )),
                attempts INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                next_attempt INTEGER,
                postal_id TEXT,
                last_error TEXT
            )
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS v18_dispatch_due
            ON v18_dispatch(state,next_attempt)
        """)


def enqueue(db,ident):
    try:
        db.execute("BEGIN IMMEDIATE")

        row=db.execute("""
            SELECT id,state FROM v18_submissions
            WHERE id=?
        """,(ident,)).fetchone()

        if not row or row["state"]!="reserved":
            raise ValueError("Invalid submission")

        now=int(time.time())

        cur=db.execute("""
            INSERT OR IGNORE INTO v18_dispatch
            (submission,state,created_at,updated_at)
            VALUES(?,'held',?,?)
        """,(ident,now,now))

        db.commit()
        return cur.rowcount==1

    except Exception:
        db.rollback()
        raise


def status(db):
    return {
        "delivery":"disabled",
        "kill_switch_present":os.path.isfile(DISABLED),
        "jobs":{
            row["state"]:row["total"]
            for row in db.execute("""
                SELECT state,COUNT(*) AS total
                FROM v18_dispatch GROUP BY state
            """)
        }
    }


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

        admin.create_tenant(
            db,tenant,"Dispatch fixture",5,10,20,100
        )

        credential=admin.issue_key(db,tenant,"api")
        ident=secrets.token_hex(16)

        with db:
            db.execute("""
                INSERT INTO v18_submissions
                (id,tenant,credential,channel,sender,
                 recipient,content_hash,state,created_at)
                VALUES(?,?,?,?,?,?,?,'reserved',?)
            """,(
                ident,tenant,credential["credential_id"],
                "api","sender@example.com",
                "recipient@example.com","0"*64,
                int(time.time())
            ))

        assert enqueue(db,ident)
        assert not enqueue(db,ident)

        assert db.execute("""
            SELECT state FROM v18_dispatch
            WHERE submission=?
        """,(ident,)).fetchone()[0]=="held"

        try:
            enqueue(db,secrets.token_hex(16))
        except ValueError:
            pass
        else:
            raise AssertionError("Unknown submission accepted")

        assert db.execute(
            "PRAGMA quick_check"
        ).fetchone()[0]=="ok"

        db.close()

    print("PASS: Durable dispatch ledger")
    print("PASS: Duplicate job prevention")
    print("PASS: Default HOLDING state")
    print("PASS: Unknown submission rejected")
    print("PASS: Database integrity")


if __name__=="__main__":
    import sys

    if os.geteuid()!=0:
        raise SystemExit("Root required")

    if sys.argv[1:]==["selftest"]:
        selftest()

    elif sys.argv[1:]==["initialize"]:
        db=admin.connect(admin.DB)
        initialize(db)
        db.close()
        print("Dispatch schema installed")

    elif sys.argv[1:]==["status"]:
        db=admin.connect(admin.DB)
        print(json.dumps(status(db),indent=2))
        db.close()

    else:
        raise SystemExit("Unsupported command")
