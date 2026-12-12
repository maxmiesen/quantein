"""The same versioned project snapshots and audit log back local and distributed runs."""

import hashlib
import json
import os
import secrets
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from starlette.exceptions import HTTPException

HOME = Path(os.getenv("DATA_DIR", ".local"))
URL = os.getenv("DATABASE_URL", "")
BUCKET = os.getenv("S3_BUCKET")
now = lambda: int(time.time() * 1000)
uid = lambda: uuid.uuid4().hex
digest = lambda data: hashlib.sha256(data).hexdigest()


@contextmanager
def db(write=False):
    if URL:
        import psycopg
        from psycopg.rows import dict_row

        con = psycopg.connect(URL, row_factory=dict_row)
    else:
        HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
        con = sqlite3.connect(HOME / "research.sqlite", timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        if write:
            con.execute("BEGIN IMMEDIATE")
    try:
        yield lambda q, *args: con.execute(q.replace("?", "%s") if URL else q, args)
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def migrate():
    with db(True) as sql:
        sql("CREATE TABLE IF NOT EXISTS migrations(name TEXT PRIMARY KEY)")
        for path in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
            if not sql("SELECT name FROM migrations WHERE name=?", path.name).fetchone():
                for stmt in path.read_text().split(";"):
                    if stmt.strip():
                        sql(stmt)
                sql("INSERT INTO migrations VALUES(?)", path.name)


def audit(sql, owner, event, project=None):
    sql("INSERT INTO audit VALUES(?,?,?,?,?)", uid(), owner, project, event, now())


def quota(key, maximum, duration):
    with db(True) as sql:
        ts = now()
        sql("DELETE FROM throttle WHERE name=? AND stamp<=?", key, ts - duration * 1000)
        row = sql(
            """INSERT INTO throttle VALUES(?,?,1) ON CONFLICT(name)
                     DO UPDATE SET n=throttle.n+1 RETURNING n""",
            key,
            ts,
        ).fetchone()
        if row["n"] > maximum:
            raise HTTPException(429, "Rate limit reached. Please try again later.")


def account(token):
    with db() as sql:
        row = sql(
            """SELECT id, username FROM accounts JOIN sessions ON accounts.id=sessions.owner
                     WHERE digest=? AND expires>?""",
            digest(token.encode()),
            now(),
        ).fetchone()
        return dict(row) if row else None


def password(value, salt):
    return hashlib.scrypt(
        value.encode(), salt=salt.encode(), n=2**15, r=8, p=3, maxmem=64 * 1024**2, dklen=32
    ).hex()


def authenticate(current, mode, username, secret, old):
    with db(True) as sql:
        if mode == "logout":
            sql("DELETE FROM sessions WHERE digest=?", digest(old.encode()))
            if current:
                audit(sql, current["id"], mode)
            return None, None
        if mode == "start":
            if current:
                return current, old
            if os.getenv("ALLOW_GUEST", "1") != "1":
                return None, None
            owner = uid()
            sql("INSERT INTO accounts VALUES(?,NULL,NULL,?)", owner, now())
        elif mode == "register":
            if sql("SELECT id FROM accounts WHERE username=?", username).fetchone():
                raise HTTPException(409, "Choose another username.")
            owner = current["id"] if current and not current["username"] else uid()
            verifier = password(secret, owner)
            if current and current["id"] == owner:
                sql("UPDATE accounts SET username=?, verifier=? WHERE id=?", username, verifier, owner)
                sql("DELETE FROM sessions WHERE owner=?", owner)
            else:
                sql("INSERT INTO accounts VALUES(?,?,?,?)", owner, username, verifier, now())
        else:
            row = sql("SELECT * FROM accounts WHERE username=?", username).fetchone()
            candidate = password(secret, row["id"] if row else uid())
            if not row or not secrets.compare_digest(row["verifier"], candidate):
                raise HTTPException(401, "Check your username and password.")
            owner = row["id"]
        token = secrets.token_urlsafe(36)
        sql("DELETE FROM sessions WHERE digest=? OR expires<=?", digest(old.encode()), now())
        sql("INSERT INTO sessions VALUES(?,?,?)", digest(token.encode()), owner, now() + 14 * 86400000)
        audit(sql, owner, mode)
        return {"id": owner, "username": username or None}, token


def get(sql, owner, pid, lock=False):
    suffix = " FOR UPDATE" if URL and lock else ""
    row = sql("SELECT body FROM projects WHERE id=? AND owner=?" + suffix, pid, owner).fetchone()
    if not row:
        raise HTTPException(404, "Project not found.")
    return json.loads(row["body"])


def projects(owner):
    with db() as sql:
        return [
            json.loads(r["body"])
            for r in sql("SELECT body FROM projects WHERE owner=? ORDER BY updated DESC", owner)
        ]


def save(sql, owner, p, event):
    p["updated"] = now()
    p["rev"] += 1
    data = json.dumps(p, allow_nan=False)
    if len(data) > 1_500_000:
        raise HTTPException(413, "Project history is full. Start a new project.")
    if p["rev"] == 1:
        if URL:
            sql("SELECT id FROM accounts WHERE id=? FOR UPDATE", owner)
        if sql("SELECT COUNT(*) AS n FROM projects WHERE owner=?", owner).fetchone()["n"] >= 100:
            raise HTTPException(429, "This workspace has reached 100 projects.")
        sql(
            "INSERT INTO projects VALUES(?,?,?,?,?,?)", p["id"], owner, p["updated"], 1, p["state"], data
        )
    else:
        if not sql(
            """UPDATE projects SET updated=?,rev=?,state=?,body=?
                      WHERE id=? AND owner=? AND rev=?""",
            p["updated"],
            p["rev"],
            p["state"],
            data,
            p["id"],
            owner,
            p["rev"] - 1,
        ).rowcount:
            raise HTTPException(409, "The project changed. Refresh and retry.")
    audit(sql, owner, event, p["id"])


def storage():
    import boto3

    return boto3.client("s3", endpoint_url=os.getenv("S3_ENDPOINT"))


def put(owner, pid, blob):
    key = f"{owner}/{pid}/{digest(blob)}"
    if BUCKET:
        storage().put_object(Bucket=BUCKET, Key=key, Body=blob, ServerSideEncryption="AES256")
    else:
        path = HOME / "objects" / key
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.write_bytes(blob)
    return digest(blob)


def read(owner, pid, sha):
    key = f"{owner}/{pid}/{sha}"
    if BUCKET:
        blob = storage().get_object(Bucket=BUCKET, Key=key)["Body"].read()
    else:
        blob = (HOME / "objects" / key).read_bytes()
    if digest(blob) != sha:
        raise ValueError("Artifact integrity check failed")
    return blob
