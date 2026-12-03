import os
import json
import time
import requests
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")

# Load .env.local first, then .env (without overriding platform env vars like Render)
load_dotenv(os.path.join(BASE_DIR, ".env.local"))
load_dotenv(os.path.join(BASE_DIR, ".env"))

SUPABASE_URL = (
    os.getenv("SUPABASE_URL")
    or os.getenv("NEXT_PUBLIC_SUPABASE_URL")
    or ""
).rstrip("/")

SUPABASE_KEY = (
    os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    or os.getenv("SUPABASE_KEY")
    or os.getenv("SUPABASE_ANON_KEY")
    or os.getenv("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY")
    or os.getenv("NEXT_PUBLIC_SUPABASE_ANON_KEY")
    or ""
).strip()

TABLE_FILES = {
    "colleges": os.path.join(DATA_DIR, "colleges.json"),
    "students": os.path.join(DATA_DIR, "students.json"),
    "skills": os.path.join(DATA_DIR, "skills.json"),
    "requests": os.path.join(DATA_DIR, "requests.json"),
}

# Reuse HTTP connections via Session (avoids repeated TLS handshakes)
_session = requests.Session()
# Cache missing/unavailable tables briefly (seconds) so fallback is instant
_unavailable_until = {}
_CACHE_TTL = 30.0


def is_configured():
    """Return True when both Supabase URL and API key are configured."""
    return bool(SUPABASE_URL and SUPABASE_KEY)


def _headers(extra=None):
    headers = {
        "apikey": SUPABASE_KEY,
        "Content-Type": "application/json",
    }
    # Legacy JWT keys (eyJ...) also use Bearer auth; sb_publishable_/sb_secret_ use apikey header.
    if SUPABASE_KEY.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {SUPABASE_KEY}"
    if extra:
        headers.update(extra)
    return headers


def _is_table_temporarily_unavailable(table_name):
    until = _unavailable_until.get(table_name, 0)
    return time.monotonic() < until


def _mark_table_unavailable(table_name):
    _unavailable_until[table_name] = time.monotonic() + _CACHE_TTL


def _mark_table_available(table_name):
    _unavailable_until.pop(table_name, None)


def read_local_json(table_name):
    path = TABLE_FILES.get(table_name)
    if not path or not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        print(f"Error reading local {table_name}: {exc}")
        return []


def write_local_json(table_name, data):
    path = TABLE_FILES.get(table_name)
    if not path:
        return False
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        return True
    except Exception as exc:
        print(f"Error writing local {table_name}: {exc}")
        return False


def _rest_url(table_name):
    return f"{SUPABASE_URL}/rest/v1/{table_name}"


def _sort_rows(table_name, rows):
    if table_name == "students":
        def key_fn(item):
            rid = str(item.get("id", ""))
            if rid.startswith("stu-") and rid[4:].isdigit():
                return (0, int(rid[4:]), rid)
            return (1, 0, rid)
        return sorted(rows, key=key_fn)
    if table_name in ("skills", "requests"):
        return sorted(rows, key=lambda r: str(r.get("createdAt", "")), reverse=True)
    return rows


def seed_table_if_empty(table_name):
    """Push local JSON seed records into an empty Supabase table."""
    seed_rows = read_local_json(table_name)
    if not seed_rows or not is_configured():
        return seed_rows
    try:
        resp = _session.post(
            _rest_url(table_name),
            headers=_headers({"Prefer": "resolution=ignore-duplicates,return=representation"}),
            json=seed_rows,
            timeout=8,
        )
        if resp.status_code in (200, 201):
            data = resp.json()
            return _sort_rows(table_name, data if isinstance(data, list) and data else seed_rows)
        print(f"Supabase seed failed for {table_name}: {resp.status_code} {resp.text[:200]}")
    except Exception as exc:
        print(f"Supabase seed exception for {table_name}: {exc}")
    return seed_rows


def get_all(table_name):
    """Fetch all rows from Supabase, auto-seeding if empty, or falling back to local JSON."""
    if is_configured() and not _is_table_temporarily_unavailable(table_name):
        try:
            resp = _session.get(
                _rest_url(table_name),
                params={"select": "*"},
                headers=_headers(),
                timeout=5,
            )
            if resp.status_code == 200:
                _mark_table_available(table_name)
                rows = resp.json()
                if isinstance(rows, list):
                    if len(rows) == 0:
                        return seed_table_if_empty(table_name)
                    return _sort_rows(table_name, rows)
            else:
                _mark_table_unavailable(table_name)
                print(f"Supabase read {table_name} returned {resp.status_code}: {resp.text[:200]}")
        except Exception as exc:
            _mark_table_unavailable(table_name)
            print(f"Supabase read exception for {table_name}: {exc}")

    return read_local_json(table_name)


def insert_row(table_name, row):
    """Insert a row into Supabase (if available) and prepend to local JSON fallback."""
    if is_configured() and not _is_table_temporarily_unavailable(table_name):
        try:
            resp = _session.post(
                _rest_url(table_name),
                headers=_headers({"Prefer": "return=representation"}),
                json=row,
                timeout=5,
            )
            if resp.status_code not in (200, 201):
                print(f"Supabase insert {table_name} failed: {resp.status_code} {resp.text[:200]}")
        except Exception as exc:
            print(f"Supabase insert exception for {table_name}: {exc}")

    rows = read_local_json(table_name)
    rows.insert(0, row)
    write_local_json(table_name, rows)
    return row


def update_row(table_name, match_col, match_val, patch):
    """Update matching rows in Supabase and local JSON."""
    if is_configured() and not _is_table_temporarily_unavailable(table_name):
        try:
            resp = _session.patch(
                _rest_url(table_name),
                params={match_col: f"eq.{match_val}"},
                headers=_headers({"Prefer": "return=representation"}),
                json=patch,
                timeout=5,
            )
            if resp.status_code not in (200, 204):
                print(f"Supabase update {table_name} failed: {resp.status_code} {resp.text[:200]}")
        except Exception as exc:
            print(f"Supabase update exception for {table_name}: {exc}")

    rows = read_local_json(table_name)
    updated_row = None
    for row in rows:
        if row.get(match_col) == match_val:
            row.update(patch)
            updated_row = row
    write_local_json(table_name, rows)
    return updated_row


def delete_row(table_name, match_col, match_val, extra_filter=None):
    """Delete matching row(s) from Supabase and local JSON."""
    deleted_from_supabase = False
    if is_configured() and not _is_table_temporarily_unavailable(table_name):
        try:
            params = {match_col: f"eq.{match_val}"}
            if extra_filter:
                for k, v in extra_filter.items():
                    params[k] = f"eq.{v}"
            resp = _session.delete(
                _rest_url(table_name),
                params=params,
                headers=_headers({"Prefer": "return=representation"}),
                timeout=5,
            )
            if resp.status_code in (200, 204):
                deleted_from_supabase = True
            else:
                print(f"Supabase delete {table_name} failed: {resp.status_code} {resp.text[:200]}")
        except Exception as exc:
            print(f"Supabase delete exception for {table_name}: {exc}")

    rows = read_local_json(table_name)
    initial_len = len(rows)

    def matches(r):
        if r.get(match_col) != match_val:
            return False
        if extra_filter:
            return all(r.get(k) == v for k, v in extra_filter.items())
        return True

    new_rows = [r for r in rows if not matches(r)]
    if len(new_rows) < initial_len:
        write_local_json(table_name, new_rows)
        return True
    return deleted_from_supabase


def check_connection():
    """Return connection diagnostics for /api/health."""
    _unavailable_until.clear()
    status = {
        "configured": is_configured(),
        "url": SUPABASE_URL if SUPABASE_URL else None,
        "connected": False,
        "tables": {},
        "mode": "local_json_fallback",
    }
    if not is_configured():
        return status

    all_ready = True
    for table in TABLE_FILES:
        col = "country" if table == "colleges" else "id"
        try:
            resp = _session.get(
                _rest_url(table),
                params={"select": col},
                headers=_headers(),
                timeout=5,
            )
            if resp.status_code == 200:
                _mark_table_available(table)
                status["tables"][table] = {"ready": True, "rows": len(resp.json())}
            else:
                _mark_table_unavailable(table)
                all_ready = False
                err_msg = ""
                try:
                    err_msg = resp.json().get("message", resp.text[:120])
                except Exception:
                    err_msg = resp.text[:120]
                status["tables"][table] = {"ready": False, "status": resp.status_code, "error": err_msg}
        except Exception as exc:
            _mark_table_unavailable(table)
            all_ready = False
            status["tables"][table] = {"ready": False, "error": str(exc)}

    status["connected"] = any(t.get("ready") for t in status["tables"].values())
    if all_ready and status["connected"]:
        status["mode"] = "supabase"
    elif status["connected"]:
        status["mode"] = "partial_supabase"
    return status
