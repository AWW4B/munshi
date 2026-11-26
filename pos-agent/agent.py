"""UniversaPOS AI Agent: connect any POS database (SQLite, MySQL, PostgreSQL —
local or cloud), build a local read-only index, and ask questions in plain
English, Urdu or Roman Urdu.

AI source (user's choice):
  - "platform": sign in / sign up to UniversaPOS — SQL generation and answer
    narration run on the platform's key and every call is recorded in the
    UniversaPOS admin console. Database credentials and result rows NEVER
    leave this machine.
  - "local": use your own OpenAI key (or the optional central gateway);
    nothing touches the platform.

Connection options: automatic SQLite scan of this computer, a structured form
for local MySQL/PostgreSQL servers, or a connection URL for cloud Postgres
(Supabase / Neon / Railway). All access is strictly read-only.
"""
import os, re, json, socket, sqlite3, threading, time, urllib.error
import urllib.request, urllib.parse
from pathlib import Path
import numpy as np
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import create_engine, inspect, text, event
from openai import OpenAI
from rag import Rag, build_docs

try:
    from fastembed import TextEmbedding
except ImportError:
    TextEmbedding = None

APP = Path.home() / ".pos_agent"; APP.mkdir(exist_ok=True)
CFG_F, GLOSS_F = APP / "config.json", APP / "glossary.txt"
RAG = Rag(APP / "rag.json"); RAG.load()

# Local UI port (change with AGENT_PORT when 8765 is already taken on this PC).
try:
    AGENT_PORT = int(os.getenv("AGENT_PORT", "8765"))
except ValueError:
    AGENT_PORT = 8765


EMBED_MODEL_NAME = os.getenv("EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
_embed_model = None

def get_embed_model():
    global _embed_model
    if _embed_model is None and TextEmbedding is not None:
        try:
            _embed_model = TextEmbedding(EMBED_MODEL_NAME)
        except Exception as e:
            log(f"Warning: could not load local embedding model ({EMBED_MODEL_NAME}): {e}")
    return _embed_model

def get_chat_model():
    return cfg().get("openai_model") or os.getenv("OPENAI_MODEL", "gpt-4o-mini")

POS_WORDS = ["sale", "invoice", "product", "item", "order", "transaction", "customer",
             "stock", "inventory", "receipt", "payment", "category", "trx", "bill", "price"]
SKIP = {"node_modules", ".git", "windows", "$recycle.bin", "system volume information", "__pycache__", "site-packages", "temp", "cache"}
STEPS = ["scan", "pick", "schema", "index"]
STATE = {"steps": {k: "pending" for k in STEPS}, "log": [], "error": None, "ready": False, "db": None,
         "need_url": False, "need_tables": False, "tables": [], "servers": []}
PENDING = {}
if RAG.d: STATE.update(ready=True, db=RAG.d["label"], steps={k: "done" for k in STEPS})

def cfg():
    """Read configuration safely so a partial/empty config never breaks /api/status."""
    if not CFG_F.exists():
        return {}
    try:
        raw = CFG_F.read_text(encoding="utf-8-sig").strip()
        return json.loads(raw) if raw else {}
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Warning: ignoring invalid config file {CFG_F}: {exc}")
        return {}

def save_cfg(**updates):
    """Persist config atomically with restrictive permissions (holds tokens)."""
    data = {**cfg(), **{k: v for k, v in updates.items() if v is not None}}
    tmp = CFG_F.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, CFG_F)

def log(m):
    STATE["log"].append(m)
    print(m)

def ship_log(message, level="info"):
    """Optional legacy gateway log shipping (main_server.py). Fire-and-forget."""
    server = os.getenv("MAIN_SERVER_URL") or cfg().get("main_server_url")
    token = os.getenv("AGENT_TOKEN") or cfg().get("agent_token", "pos-store-agent")
    if not server: return
    payload = json.dumps({
        "agent_token": token, "level": level, "message": message,
        "timestamp": time.time(), "database": STATE.get("db"), "steps": STATE.get("steps")
    }).encode("utf-8")
    def _post():
        try:
            req = urllib.request.Request(
                f"{server.rstrip('/')}/api/agent/logs", data=payload,
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
            with urllib.request.urlopen(req, timeout=5): pass
        except Exception: pass
    threading.Thread(target=_post, daemon=True).start()

# ---------------- platform (UniversaPOS) integration -----------------------
def platform_base(override=None) -> str:
    base = (override or os.getenv("PLATFORM_URL") or cfg().get("platform_url") or "").strip()
    if not base:
        raise HTTPException(400, "No UniversaPOS platform URL configured. Sign in first.")
    return base.rstrip("/")

def platform(path, payload=None, token=None, timeout=35, base=None):
    """Call the UniversaPOS platform API. Raises HTTPException with the
    platform's own detail message on failure."""
    headers = {"Content-Type": "application/json"}
    tok = token or os.getenv("AGENT_TOKEN") or cfg().get("agent_token")
    if tok: headers["Authorization"] = f"Bearer {tok}"
    method = "POST" if payload is not None else "GET"
    req = urllib.request.Request(
        platform_base(base) + path,
        data=json.dumps(payload).encode("utf-8") if payload is not None else None,
        headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read().decode("utf-8")).get("detail", str(e))
        except Exception:
            detail = str(e)
        raise HTTPException(e.code, detail)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, f"Cannot reach UniversaPOS ({platform_base(base)}): {e}")

def ai_mode() -> str:
    return cfg().get("ai_mode") or ("platform" if (os.getenv("AGENT_TOKEN") or cfg().get("agent_token")) else "local")

def signed_in() -> bool:
    return bool(os.getenv("AGENT_TOKEN") or cfg().get("agent_token"))

def client():
    key = os.getenv("OPENAI_API_KEY") or cfg().get("openai_key")
    if not key: raise HTTPException(400, "OpenAI API key not set (and no UniversaPOS platform sign-in)")
    return OpenAI(api_key=key)

def llm_chat(messages, json_mode=False, temperature=0):
    """Local-mode LLM: optional central gateway first, then own OpenAI key."""
    server = os.getenv("MAIN_SERVER_URL") or cfg().get("main_server_url")
    token = os.getenv("AGENT_TOKEN") or cfg().get("agent_token", "pos-store-agent")
    if server:
        req_data = json.dumps({"model": get_chat_model(), "messages": messages,
                               "json_mode": json_mode, "temperature": temperature}).encode("utf-8")
        req = urllib.request.Request(
            f"{server.rstrip('/')}/api/agent/chat", data=req_data,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(req, timeout=35) as resp:
                return json.loads(resp.read().decode("utf-8"))["content"]
        except Exception as e:
            log(f"Central server request failed: {e}. Falling back to local key if available.")
    kw = {"model": get_chat_model(), "messages": messages, "temperature": temperature}
    if json_mode:
        kw["response_format"] = {"type": "json_object"}
    res = client().chat.completions.create(**kw)
    return res.choices[0].message.content

def embed(texts):
    m = get_embed_model()
    if m is not None:
        return [e.tolist() for e in m.embed(texts)]
    out = []
    for i in range(0, len(texts), 64):
        out += [d.embedding for d in client().embeddings.create(
            model=os.getenv("OPENAI_EMBED_MODEL", "text-embedding-3-small"),
            input=texts[i:i + 64]).data]
    return out

# ---------- find the POS database ----------
def sqlite_score(p):
    try:
        with open(p, "rb") as f:
            if f.read(16) != b"SQLite format 3\x00": return -1
        c = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
        names = [r[0].lower() for r in c.execute("select name from sqlite_master where type='table'")]; c.close()
        s = sum(any(w in n for w in POS_WORDS) for n in names) if len(names) > 1 else -1
        pref = (os.getenv("PREFERRED_POS") or cfg().get("preferred_pos") or "").lower()
        if s > 0 and pref and pref in str(p).lower():
            s += 500
        return s
    except Exception: return -1

def scan(max_seconds=30):
    roots = [Path.home()]
    if os.name == "nt":
        roots += [Path(p) for p in (os.environ.get("ProgramData", ""), os.environ.get("ProgramFiles", ""),
                  os.environ.get("ProgramFiles(x86)", ""), "D:\\\\", "E:\\\\") if p and Path(p).exists()]
    else: roots += [Path(p) for p in ("/opt", "/var/lib", "/srv") if Path(p).exists()]
    end, found = time.time() + max_seconds, []
    for root in roots:
        if time.time() > end: break
        for d, dirs, files in os.walk(root):
            if time.time() > end: break
            dirs[:] = [x for x in dirs if x.lower() not in SKIP and d.count(os.sep) - str(root).count(os.sep) < 6]
            for f in files:
                if f.lower().endswith((".db", ".sqlite", ".sqlite3", ".db3")):
                    p = Path(d) / f; s = sqlite_score(p)
                    if s > 0: found.append((s, p)); log(f"Candidate: {p} (score {s})")
    servers = []
    for name, port in (("MySQL", 3306), ("PostgreSQL", 5432)):
        with socket.socket() as s:
            s.settimeout(0.3)
            if s.connect_ex(("127.0.0.1", port)) == 0: servers.append(f"{name} on port {port}")
    return sorted(found, key=lambda x: -x[0]), servers

def make_engine(url, allowed=None):
    """allowed=None -> unrestricted (schema reading). Otherwise only these tables
    are readable. SQLite is hard-enforced with an authorizer; MySQL/PostgreSQL
    sessions are switched to READ ONLY and the local SELECT validator plus a
    read-only DB user are strongly recommended in the UI."""
    e = create_engine(url)
    if allowed is not None and e.dialect.name == "sqlite":
        ok = {t.lower() for t in allowed}
        @event.listens_for(e, "connect")
        def _(conn, _r):
            def auth(action, a, b, db, src):
                if action == 20: return 0 if (not a or a.lower() in ok) else 1
                return 0 if action in (21, 31, 33) else 1
            conn.set_authorizer(auth)
    elif e.dialect.name == "mysql":
        @event.listens_for(e, "connect")
        def _(conn, _r):
            try:
                cur = conn.cursor(); cur.execute("SET SESSION TRANSACTION READ ONLY"); cur.close()
            except Exception: pass
    elif e.dialect.name == "postgresql":
        @event.listens_for(e, "connect")
        def _(conn, _r):
            try:
                cur = conn.cursor(); cur.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY"); cur.close()
            except Exception: pass
    return e

class ConnSpec(BaseModel):
    url: str | None = None
    host: str = "127.0.0.1"
    port: int | None = None
    database: str = ""
    username: str = ""
    password: str = ""
    dialect: str = "sqlite"   # sqlite | mysql | postgres
    ssl: bool = False
    relist: bool = False

def build_url(s: ConnSpec) -> tuple:
    """Turn a connection spec into a SQLAlchemy URL + a safe display label
    (the label never contains the password, so it is safe to show/store)."""
    d = (s.dialect or "sqlite").lower()
    if d not in ("sqlite", "mysql", "postgres"):
        raise HTTPException(400, "Unsupported database type.")
    if s.url and s.url.strip():
        u = s.url.strip()
        if "://" not in u:
            raise HTTPException(400, "Connection URL must look like mysql+pymysql://user:pass@host/db")
        if u.startswith("postgres") and "sslmode=" not in u:
            u += ("&" if "?" in u else "?") + "sslmode=require"
        kind = "mysql" if u.startswith("mysql") else ("postgres" if u.startswith("postgres") else "sqlite")
        try:
            host = urllib.parse.urlparse(u).hostname or "server"
        except Exception:
            host = "server"
        return u, f"{kind} on {host}"
    if d == "sqlite":
        path = s.database.strip()
        if not path: raise HTTPException(400, "Enter the path to your SQLite database file.")
        p = Path(path).expanduser()
        if not p.exists(): raise HTTPException(404, f"File not found: {p}")
        return f"sqlite:///file:{p.as_posix()}?mode=ro&uri=true", str(p.name)
    user = urllib.parse.quote_plus(s.username or "")
    pwd = urllib.parse.quote_plus(s.password or "")
    host = (s.host or "127.0.0.1").strip()
    db = (s.database or "").strip()
    if not db: raise HTTPException(400, "Database name is required.")
    if not user: raise HTTPException(400, "Username is required.")
    if d == "mysql":
        port = s.port or 3306
        url = f"mysql+pymysql://{user}:{pwd}@{host}:{port}/{db}?charset=utf8mb4"
    else:
        port = s.port or 5432
        url = f"postgresql+psycopg2://{user}:{pwd}@{host}:{port}/{db}"
        if s.ssl: url += "?sslmode=require"
    return url, f"{d} {db} on {host}:{port}"

# ---------- phase 1: discover and list tables ----------
def discover(spec: ConnSpec | None = None, url=None, label=None):
    try:
        STATE.update(error=None, ready=False, need_url=False, need_tables=False, log=[], steps={k: "pending" for k in STEPS})
        STATE["steps"]["scan"] = "running"
        if url:
            pass
        elif spec and (spec.url or spec.dialect != "sqlite" or spec.database):
            url, label = build_url(spec)
        else:
            found, STATE["servers"] = scan()
            if not found:
                STATE.update(need_url=True); STATE["steps"]["scan"] = "pending"
                log("No file-based POS database found. Connect a database server or URL instead."); return
            p = found[0][1]; label = str(p); url = f"sqlite:///file:{p.as_posix()}?mode=ro&uri=true"
        label = label or "custom connection"
        log(f"Using database: {label}"); STATE["steps"]["scan"] = "done"
        eng = make_engine(url); names = inspect(eng).get_table_names(); tabs = []
        with eng.connect() as c:
            for t in names:
                try: n = c.execute(text(f"SELECT COUNT(*) FROM {eng.dialect.identifier_preparer.quote(t)}")).scalar()
                except Exception: n = None
                tabs.append({"name": t, "rows": n})
        PENDING.update(url=url, label=label)
        STATE.update(tables=tabs, need_tables=True); STATE["steps"]["pick"] = "running"
        log(f"Found {len(tabs)} tables. Choose which ones the assistant may see.")
    except HTTPException as e:
        STATE["error"] = str(e.detail)[:300]; log(f"Error: {e.detail}")
    except Exception as e:
        STATE["error"] = str(e)[:300]; log(f"Error: {e}")

# ---------- phase 2: build the RAG ----------
def heartbeat():
    """Tell the platform which database this agent is connected to (kind and
    label only — never credentials). Skipped in local AI mode."""
    if ai_mode() != "platform" or not signed_in() or not RAG.d: return
    u = RAG.d.get("url", "")
    kind = "sqlite" if u.startswith("sqlite") else ("mysql" if "mysql" in u else "postgres")
    try:
        platform("/api/agent/heartbeat", {"db_kind": kind, "db_target": RAG.d.get("label", "")[:200]}, timeout=5)
    except Exception: pass

def build(tables):
    try:
        STATE.update(need_tables=False, error=None); STATE["steps"].update(pick="done", schema="running")
        eng = make_engine(PENDING["url"]); docs = build_docs(eng, tables, log)
        log(f"Built {len(docs)} knowledge chunks"); STATE["steps"].update(schema="done", index="running")
        vecs = embed([d["text"] for d in docs])
        RAG.set({"url": PENDING["url"], "label": PENDING["label"], "tables": tables}, docs, vecs)
        STATE["steps"]["index"] = "done"; STATE.update(ready=True, db=PENDING["label"]); log("Ready.")
        heartbeat()
    except Exception as e:
        STATE["error"] = str(e)[:300]; log(f"Error: {e}")

# ---------- question -> SQL -> answer ----------
BAD = re.compile(r"\b(insert|update|delete|drop|alter|create|attach|pragma|replace|truncate|grant|exec|merge)\b", re.I)
def safe(sql, allowed):
    sql = re.sub(r"\-\-[^\n]*|/\*.*?\*/", " ", sql, flags=re.S).strip().rstrip(";").strip()
    if ";" in sql or not re.match(r"(?is)^\s*(select|with)\b", sql) or BAD.search(sql):
        raise HTTPException(400, "Blocked: only a single read-only SELECT is allowed.")
    ctes = {c.lower() for c in re.findall(r"\b(\w+)\s+as\s*\(", sql, re.I)}
    ok = {t.lower() for t in allowed} | ctes
    for t in re.findall(r'\b(?:from|join)\s+[`"\[]?([\w.]+)', sql, re.I):
        if t.split(".")[-1].lower() not in ok: raise HTTPException(400, f"Blocked: table '{t}' is not allowed.")
    return sql

def context(q):
    d = RAG.d; allowed = d["tables"]; hits = RAG.retrieve(q, embed([q])[0])
    tabs = []
    for h in hits:
        if h["table"] and h["table"] not in tabs: tabs.append(h["table"])
    for x in d["docs"]:
        if x["kind"] == "table" and x["table"] in tabs[:]:
            tabs += [r for r in x["fks"] if r not in tabs]
    tabs = tabs[:8]; docs = d["docs"]
    schema = "\n\n".join(x["text"] for x in docs if x["kind"] == "table" and x["table"] in tabs)
    joins = "\n".join(x["text"] for x in docs if x["kind"] == "join" and x["table"] in tabs)
    vals = "\n".join(h["text"] for h in hits if h["kind"] == "values")
    ex = "\n\n".join(h["text"] for h in hits if h["kind"] == "example")[:3000]
    gloss = GLOSS_F.read_text() if GLOSS_F.exists() else ""
    return allowed, f"SCHEMA:\n{schema}\n\nJOINS:\n{joins}\n\nMATCHING VALUES:\n{vals}\n\nBUSINESS DEFINITIONS:\n{gloss}\n\nVERIFIED EXAMPLES:\n{ex}"

def ask(q):
    allowed, ctx = context(q); eng = make_engine(RAG.d["url"], allowed); dialect = eng.dialect.name
    mode = ai_mode()
    if mode == "platform" and not signed_in():
        raise HTTPException(400, "Sign in to UniversaPOS to use platform AI (or switch to local AI).")
    msgs = [{"role": "system", "content": f"You write {dialect} SQL for a point-of-sale database. Use only tables/columns given; "
             f"respect the business definitions and use exact values from MATCHING VALUES. One read-only SELECT, LIMIT 200 unless aggregating. "
             f'Reply JSON: {{"sql": "...", "reason": ""}} or {{"sql": null, "reason": "why it cannot be answered"}}.\n\n{ctx}'},
            {"role": "user", "content": q}]
    sql = None
    for attempt in range(2):
        if mode == "platform":
            body = {"question": q, "dialect": dialect, "context": ctx[:12000]}
            if attempt:
                body["context"] = (body["context"][:11000] +
                    f"\nNOTE: the previous SQL failed with: {str(err_text)[:200]}")
            try:
                sql = platform("/api/agent/sql", body)["sql"]
            except HTTPException as e:
                if attempt or e.status_code != 400: raise
                err_text = str(e.detail); continue
            sql = safe(sql, allowed)
        else:
            out = json.loads(llm_chat(messages=msgs, json_mode=True, temperature=0))
            if not out.get("sql"): return {"answer": out.get("reason") or "I couldn't answer that.", "sql": None, "columns": [], "rows": []}
            sql = safe(out["sql"], allowed)
        try:
            with eng.connect() as c:
                res = c.execute(text(sql)); cols = list(res.keys()); rows = [list(x) for x in res.fetchmany(200)]
            break
        except Exception as e:
            if attempt: raise HTTPException(400, f"SQL error: {str(e)[:200]}\nSQL: {sql}")
            err_text = str(e)[:300]
            if mode != "platform":
                msgs += [{"role": "assistant", "content": json.dumps({"sql": sql})},
                         {"role": "user", "content": f"That failed: {err_text}. Fix the SQL."}]
    rows = json.loads(json.dumps(rows, default=str))
    if mode == "platform":
        answer = platform("/api/agent/answer", {"question": q, "columns": cols, "rows": rows[:50]})["answer"]
    else:
        answer = llm_chat(temperature=0, messages=[
            {"role": "system", "content": "Answer the shopkeeper's question briefly and clearly from the query result. No SQL talk."},
            {"role": "user", "content": f"Question: {q}\nColumns: {cols}\nRows (first 50): {rows[:50]}"}])
    return {"answer": answer, "sql": sql, "columns": cols, "rows": rows}

# ---------- API ----------
app = FastAPI()
class Conn(ConnSpec): pass
class Q(BaseModel): question: str
class Key(BaseModel): key: str
class ServerCfg(BaseModel): url: str; token: str | None = None
class Tabs(BaseModel): tables: list
class Fb(BaseModel): question: str; sql: str
class Gl(BaseModel): text: str
class AuthBody(BaseModel):
    platform_url: str = ""
    username: str
    password: str
    name: str = ""
class ModeBody(BaseModel): mode: str

@app.get("/")
def home(): return FileResponse(Path(__file__).parent / "index.html")

@app.post("/api/auth/signup")
def auth_signup(b: AuthBody):
    """Create an AI-only account on UniversaPOS and store the returned token."""
    base = (b.platform_url or os.getenv("PLATFORM_URL") or cfg().get("platform_url") or "http://127.0.0.1:8600").strip().rstrip("/")
    res = platform("/api/agent/signup",
                   {"name": (b.name or b.username).strip(), "username": b.username.strip(),
                    "password": b.password}, base=base)
    save_cfg(platform_url=base, agent_token=res["token"], agent_username=res["username"],
             agent_name=res.get("name", ""), ai_mode="platform")
    return {"ok": True, "username": res["username"], "platform_url": base, "ai_mode": "platform"}

@app.post("/api/auth/login")
def auth_login(b: AuthBody):
    base = (b.platform_url or os.getenv("PLATFORM_URL") or cfg().get("platform_url") or "http://127.0.0.1:8600").strip().rstrip("/")
    res = platform("/api/agent/login", {"username": b.username.strip(), "password": b.password}, base=base)
    save_cfg(platform_url=base, agent_token=res["token"], agent_username=res["username"],
             agent_name=res.get("name", ""), ai_mode="platform")
    return {"ok": True, "username": res["username"], "platform_url": base, "ai_mode": "platform"}

@app.post("/api/auth/logout")
def auth_logout():
    save_cfg(agent_token="", agent_username="", ai_mode="local")
    return {"ok": True, "ai_mode": "local"}

@app.post("/api/ai-source")
def set_ai_source(b: ModeBody):
    """Choose where AI runs: 'platform' (UniversaPOS key, usage visible to
    the platform admin) or 'local' (own OpenAI key, nothing shared)."""
    if b.mode not in ("platform", "local"):
        raise HTTPException(400, "Unknown AI source.")
    if b.mode == "platform" and not signed_in():
        raise HTTPException(400, "Sign in to UniversaPOS first.")
    if b.mode == "local" and not (os.getenv("OPENAI_API_KEY") or cfg().get("openai_key")):
        raise HTTPException(400, "Add your own OpenAI API key first, or sign in to UniversaPOS.")
    save_cfg(ai_mode=b.mode)
    return {"ok": True, "ai_mode": b.mode}

@app.post("/api/test")
def test_connection(s: ConnSpec):
    """Dry-run a connection: verifies credentials and reports the server
    version and table count WITHOUT saving anything or starting an index."""
    url, label = build_url(s)
    try:
        eng = make_engine(url)
        with eng.connect() as c:
            if eng.dialect.name in ("mysql", "postgresql"):
                version = str(c.execute(text("SELECT version()")).scalar())[:80]
            else:
                version = "SQLite"
            names = inspect(eng).get_table_names()
        return {"ok": True, "dialect": eng.dialect.name, "version": version,
                "tables": len(names), "label": label}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, f"Connection failed: {str(e)[:300]}")

@app.get("/api/status")
def status():
    has_server = bool(os.getenv("MAIN_SERVER_URL") or cfg().get("main_server_url"))
    has_local_key = bool(os.getenv("OPENAI_API_KEY") or cfg().get("openai_key"))
    return {
        **STATE,
        "agent_url": f"http://127.0.0.1:{AGENT_PORT}",
        "install_dir": str(Path(__file__).resolve().parent),
        "ai_mode": ai_mode(),
        "auth": {"signed_in": signed_in(),
                 "username": cfg().get("agent_username") or os.getenv("AGENT_USERNAME") or "",
                 "name": cfg().get("agent_name") or "",
                 "platform_url": os.getenv("PLATFORM_URL") or cfg().get("platform_url") or ""},
        "has_key": bool(has_server or has_local_key or signed_in()),
        "has_local_key": has_local_key,
        "main_server_connected": has_server,
        "main_server_url": os.getenv("MAIN_SERVER_URL") or cfg().get("main_server_url"),
        "glossary": GLOSS_F.read_text() if GLOSS_F.exists() else "",
        "allowed": RAG.d["tables"] if RAG.d else [],
        "embed_model": EMBED_MODEL_NAME if get_embed_model() is not None else "openai",
        "chat_model": get_chat_model()
    }

@app.post("/api/key")
def set_key(k: Key): save_cfg(openai_key=k.key.strip()); return {"ok": True}

@app.post("/api/server")
def set_server(s: ServerCfg):
    save_cfg(main_server_url=s.url.strip(), agent_token=(s.token or "pos-store-agent").strip())
    return {"ok": True}

@app.post("/api/connect")
def connect(c: Conn):
    if c.relist and RAG.d:
        threading.Thread(target=discover, args=(None, RAG.d["url"], RAG.d["label"]), daemon=True).start()
    else:
        if ai_mode() == "local" and not has_local_key():
            client()  # raises a clear error when no local key is set
        threading.Thread(target=discover, args=(c,), daemon=True).start()
    return {"started": True}

def has_local_key():
    return bool(os.getenv("OPENAI_API_KEY") or cfg().get("openai_key"))

@app.post("/api/index")
def index(t: Tabs):
    if not t.tables: raise HTTPException(400, "Select at least one table")
    threading.Thread(target=build, args=(t.tables,), daemon=True).start(); return {"started": True}
@app.post("/api/ask")
def ask_ep(q: Q):
    if not RAG.d: raise HTTPException(400, "Not connected yet")
    return ask(q.question)
@app.post("/api/feedback")
def feedback(f: Fb):
    RAG.add_example(f.question, f.sql, embed([f.question])[0]); return {"ok": True}
@app.post("/api/glossary")
def glossary(g: Gl): GLOSS_F.write_text(g.text); return {"ok": True}
@app.post("/api/disconnect")
def disconnect():
    RAG.clear(); STATE.update(ready=False, db=None, log=[], tables=[], need_tables=False, steps={k: "pending" for k in STEPS}); return {"ok": True}

@app.get("/install.ps1")
def serve_install_ps1():
    from fastapi.responses import PlainTextResponse
    return PlainTextResponse((Path(__file__).parent / "install.ps1").read_text())

@app.get("/install.sh")
def serve_install_sh():
    from fastapi.responses import PlainTextResponse
    return PlainTextResponse((Path(__file__).parent / "install.sh").read_text())

@app.get("/connect-pos.bat")
def serve_connect_bat():
    from fastapi.responses import Response
    p = Path(__file__).parent / "connect-pos.bat"
    return Response(content=p.read_bytes(), media_type="application/x-bat", headers={"Content-Disposition": "attachment; filename=connect-pos.bat"})

@app.get("/api/download/{file_name}")
def download_individual_file(file_name: str):
    from fastapi.responses import Response
    valid = {"agent.py", "rag.py", "index.html", "requirements.txt", "run.sh", "run.bat", "install.sh", "install.ps1", "connect-pos.bat"}
    if file_name not in valid: raise HTTPException(404, "File not found")
    p = Path(__file__).parent / file_name
    return Response(content=p.read_bytes(), media_type="text/plain")

@app.get("/api/download/pos-agent.zip")
def download_agent_zip():
    import zipfile, io
    from fastapi.responses import Response
    buf = io.BytesIO()
    base_dir = Path(__file__).parent
    files = ["agent.py", "rag.py", "index.html", "requirements.txt", "run.sh", "run.bat", "README.md", "install.sh", "install.bat"]
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            p = base_dir / f
            if p.exists():
                z.write(p, arcname=f"pos-agent/{f}")
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": "attachment; filename=pos-agent.zip"}
    )

if __name__ == "__main__":
    print(f"Open http://127.0.0.1:{AGENT_PORT}")
    uvicorn.run(app, host="127.0.0.1", port=AGENT_PORT)
