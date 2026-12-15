#!/usr/bin/env python3

import argparse
from contextlib import nullcontext
import hashlib
import secrets
import sqlite3
import time
import json
import re
import os
import tempfile

DB = "/var/lib/esp-commercial-stage/policy.sqlite"


def connect(path):
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def audit(db, tenant, action, result):
    db.execute(
        """INSERT INTO v18_audit
        (tenant,action,result,ts)
        VALUES(?,?,?,?)""",
        (tenant, action, result, int(time.time()))
    )


def create_tenant(db, tid, name, rpm, hourly, daily, monthly, *, in_transaction=False):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{2,63}", tid):
        raise ValueError("Invalid tenant ID")

    if not name.strip() or len(name) > 200:
        raise ValueError("Invalid tenant name")

    if not 0 < rpm <= hourly <= daily <= monthly:
        raise ValueError("Invalid quota hierarchy")

    if in_transaction and not db.in_transaction:
        raise ValueError("An active transaction is required")

    with nullcontext() if in_transaction else db:
        db.execute(
            """INSERT INTO v18_tenants
            (id,name,active,rpm,hourly,daily,monthly,created_at)
            VALUES(?,?,0,?,?,?,?,?)""",
            (tid,name,rpm,hourly,daily,monthly,int(time.time()))
        )
        audit(db,tid,"tenant_create","disabled")

    return {"tenant":tid,"active":False}


def issue_key(db, tenant, channel):
    if channel not in ("api","smtp"):
        raise ValueError("Invalid channel")

    cid = secrets.token_hex(16)
    secret = "esp_" + secrets.token_urlsafe(48)
    digest = hashlib.sha256(secret.encode()).hexdigest()

    with db:
        db.execute(
            """INSERT INTO v18_credentials
            (id,tenant,channel,keyhash,active,created_at)
            VALUES(?,?,?,?,0,?)""",
            (cid,tenant,channel,digest,int(time.time()))
        )
        audit(db,tenant,"credential_create","disabled")

    return {
        "credential_id":cid,
        "tenant":tenant,
        "channel":channel,
        "secret":secret,
        "active":False
    }


def suspend(db, tenant):
    with db:
        cur = db.execute(
            "UPDATE v18_tenants SET active=0 WHERE id=?",
            (tenant,)
        )

        if cur.rowcount != 1:
            raise ValueError("Unknown tenant")

        db.execute(
            "UPDATE v18_credentials SET active=0 WHERE tenant=?",
            (tenant,)
        )

        audit(db,tenant,"tenant_suspend","success")


def revoke(db, tenant, cid):
    with db:
        cur = db.execute(
            """UPDATE v18_credentials
            SET active=0,revoked_at=?
            WHERE id=? AND tenant=? AND revoked_at IS NULL""",
            (int(time.time()),cid,tenant)
        )

        if cur.rowcount != 1:
            raise ValueError("Unknown or already revoked credential")

        audit(db,tenant,"credential_revoke","success")


def authenticate(db, secret, channel):
    digest = hashlib.sha256(secret.encode()).hexdigest()

    return db.execute(
        """SELECT c.id,c.tenant,c.channel
        FROM v18_credentials c
        JOIN v18_tenants t ON t.id=c.tenant
        WHERE c.keyhash=?
        AND c.channel=?
        AND c.active=1
        AND c.revoked_at IS NULL
        AND t.active=1""",
        (digest,channel)
    ).fetchone()


def selftest():
    with tempfile.TemporaryDirectory() as d:
        source = sqlite3.connect(
            "file:" + DB + "?mode=ro", uri=True
        )

        path = d + "/test.sqlite"
        target = sqlite3.connect(path)
        source.backup(target)
        source.close()
        target.close()

        db = connect(path)

        tenant = "fixture_" + secrets.token_hex(8)

        create_tenant(
            db,tenant,"Isolated fixture",
            5,100,1000,10000
        )

        api = issue_key(db,tenant,"api")
        smtp = issue_key(db,tenant,"smtp")

        assert api["secret"] != smtp["secret"]

        assert authenticate(
            db,api["secret"],"api"
        ) is None

        with db:
            db.execute(
                "UPDATE v18_tenants SET active=1 WHERE id=?",
                (tenant,)
            )
            db.execute(
                """UPDATE v18_credentials SET active=1
                WHERE tenant=?""",
                (tenant,)
            )

        assert authenticate(db,api["secret"],"api")
        assert authenticate(db,smtp["secret"],"smtp")

        assert authenticate(
            db,api["secret"],"smtp"
        ) is None

        assert authenticate(
            db,"invalid-secret","api"
        ) is None

        revoke(db,tenant,api["credential_id"])

        assert authenticate(
            db,api["secret"],"api"
        ) is None

        suspend(db,tenant)

        assert authenticate(
            db,smtp["secret"],"smtp"
        ) is None

        assert db.execute(
            "PRAGMA quick_check"
        ).fetchone()[0] == "ok"

        db.close()

    print("PASS: tenant creation, disabled defaults")
    print("PASS: credential generation and authentication")
    print("PASS: API/SMTP channel isolation")
    print("PASS: credential revocation")
    print("PASS: tenant suspension")
    print("PASS: isolated database integrity")


def main():
    if os.geteuid() != 0:
        raise SystemExit("Root administration required")

    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="command",required=True)

    sub.add_parser("selftest")
    sub.add_parser("list")

    t = sub.add_parser("create-tenant")
    t.add_argument("tenant")
    t.add_argument("name")
    t.add_argument("rpm",type=int)
    t.add_argument("hourly",type=int)
    t.add_argument("daily",type=int)
    t.add_argument("monthly",type=int)

    k = sub.add_parser("issue-key")
    k.add_argument("tenant")
    k.add_argument("channel",choices=["api","smtp"])

    s = sub.add_parser("suspend")
    s.add_argument("tenant")

    r = sub.add_parser("revoke")
    r.add_argument("tenant")
    r.add_argument("credential")

    args = p.parse_args()

    if args.command == "selftest":
        selftest()
        return

    db = connect(DB)

    try:
        if args.command == "list":
            for row in db.execute(
                "SELECT * FROM v18_tenants ORDER BY id"
            ):
                print(json.dumps(dict(row)))

        elif args.command == "create-tenant":
            print(json.dumps(create_tenant(
                db,args.tenant,args.name,args.rpm,
                args.hourly,args.daily,args.monthly
            )))

        elif args.command == "issue-key":
            print(json.dumps(issue_key(
                db,args.tenant,args.channel
            )))

        elif args.command == "suspend":
            suspend(db,args.tenant)
            print("TENANT SUSPENDED")

        elif args.command == "revoke":
            revoke(db,args.tenant,args.credential)
            print("CREDENTIAL REVOKED")

    finally:
        db.close()


if __name__ == "__main__":
    main()
