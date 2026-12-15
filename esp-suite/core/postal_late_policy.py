"""Late eligibility check extracted from the accepted isolated V1.8 worker."""

from postal_receipt import SYNTHETIC

ACCEPTANCE_TENANT_PREFIX = "e6-accept-"


def allowed(db, job):
    if job["submission"] == SYNTHETIC or job["tenant"].startswith(ACCEPTANCE_TENANT_PREFIX):
        return False
    domain = job["sender"].rsplit("@", 1)[1]
    return db.execute("""
        SELECT 1 FROM v18_tenants t JOIN v18_credentials k ON k.tenant=t.id
        JOIN v18_domains d ON d.tenant=t.id
        JOIN v18_consent c ON c.tenant=t.id
        WHERE t.id=? AND t.active=1 AND k.id=? AND k.channel=? AND k.active=1
          AND k.revoked_at IS NULL AND d.domain=? AND d.active=1 AND d.verified_at IS NOT NULL
          AND c.recipient=? AND c.status='granted'
          AND NOT EXISTS (SELECT 1 FROM suppressions s WHERE s.tenant=t.id AND s.recipient=c.recipient)
    """, (job["tenant"], job["credential"], job["channel"], domain, job["recipient"])).fetchone() is not None
