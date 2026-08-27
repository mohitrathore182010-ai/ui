#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
AUTO VENV + SAFE IMPORTS
Works on Replit + VPS without permission issues
"""

import subprocess
import sys
from pathlib import Path

import subprocess, sys, os

def _pip(*pkgs):
    subprocess.run(
        [sys.executable, "-m", "pip", "install", *pkgs,
         "-q", "--break-system-packages", "--exists-action", "i"],
        check=False
    )

try:
    import telebot
except ImportError:
    print("[BOOT] Installing pyTelegramBotAPI …")
    _pip("pyTelegramBotAPI")
    import telebot

try:
    import psutil
except ImportError:
    print("[BOOT] Installing psutil …")
    _pip("psutil")
    import psutil

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SECTION 2 — CONFIG  ← Edit these values
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
BOT_TOKEN = os.getenv("BOT_TOKEN", "8803363586:AAG2Y2W7ehvDo0Zz7v4u70sIblmnC1dW31Q")
ADMIN_IDS = [int(x.strip()) for x in os.getenv("ADMIN_IDS", "6317766201").split(",") if x.strip()]
BOT_USERNAME = ""  # Set after bot initialization

# Limits
MAX_MEMORY_MB        : int   = int(os.getenv("MAX_MEMORY_MB",        "300"))
EXECUTION_TIMEOUT    : int   = int(os.getenv("EXECUTION_TIMEOUT",    "604800"))  # 7 days — practically infinite
SESSION_IDLE_TIMEOUT : int   = int(os.getenv("SESSION_IDLE_TIMEOUT", "604800"))  # 7 days — user must stop manually
INPUT_WAIT_TIMEOUT   : int   = int(os.getenv("INPUT_WAIT_TIMEOUT",   "86400"))  # 24 hours — user can reply anytime
SCRIPTS_PER_PAGE     : int   = 8

# Paths
from pathlib import Path
BASE_DIR    = Path(__file__).parent.resolve()
SCRIPTS_DIR = BASE_DIR / "bot_scripts"
LOGS_DIR    = BASE_DIR / "bot_logs"
DATA_DIR    = BASE_DIR / "bot_data"
VENV_DIR       = BASE_DIR / "bot_venv"
VENV_PY        = VENV_DIR / "bin" / "python"
USER_VENVS_DIR = BASE_DIR / "user_venvs"
DB_PATH        = DATA_DIR / "bot.db"

for _d in (SCRIPTS_DIR, LOGS_DIR, DATA_DIR, USER_VENVS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# Packages pre-installed into shared venv (scripts can import all of these)
# MINIMAL LIST - only most essential packages that MUST work
USER_DEFAULT_PACKAGES = [
    # Core Telegram
    "pyTelegramBotAPI",
    "requests",
    "aiohttp",
    
    # Web scraping
    "beautifulsoup4",
    "lxml",
    "selenium",
    
    # Data
    "numpy",
    "pandas",
    
    # Utilities
    "psutil",
    "colorama",
    "rich",
    
    # Crypto
    "cryptography",
    "pycryptodome",
    
    # API clients
    "openai",
]

# Shared venv — only bot itself needs these
VENV_PACKAGES = ["pyTelegramBotAPI", "psutil"]

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SECTION 3 — STANDARD IMPORTS
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
import hashlib, html, logging, signal, sqlite3, tempfile, textwrap
import threading, time, uuid, venv
from contextlib import contextmanager
from logging.handlers import RotatingFileHandler
from typing import Any, Callable, Dict, Generator, List, Optional, Tuple
from telebot import types

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SECTION 4 — LOGGER
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def _get_logger(name: str) -> logging.Logger:
    log = logging.getLogger(name)
    if log.handlers:
        return log
    log.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
                            datefmt="%H:%M:%S")
    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(fmt)
    log.addHandler(ch)
    fh = RotatingFileHandler(LOGS_DIR / "bot.log", maxBytes=5*1024*1024,
                             backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    log.addHandler(fh)
    eh = RotatingFileHandler(LOGS_DIR / "errors.log", maxBytes=2*1024*1024,
                             backupCount=2, encoding="utf-8")
    eh.setLevel(logging.ERROR)
    eh.setFormatter(fmt)
    log.addHandler(eh)
    log.propagate = False
    return log

log = _get_logger("bot")

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SECTION 5 — DATABASE
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
_SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS users (
    user_id    INTEGER PRIMARY KEY,
    username   TEXT, first_name TEXT,
    is_banned  INTEGER DEFAULT 0,
    created_at REAL DEFAULT (unixepoch()),
    last_seen  REAL DEFAULT (unixepoch())
);
CREATE TABLE IF NOT EXISTS scripts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    filename    TEXT NOT NULL UNIQUE,
    description TEXT DEFAULT '',
    category    TEXT DEFAULT 'General',
    enabled     INTEGER DEFAULT 1,
    uploaded_by INTEGER,
    uploaded_at REAL DEFAULT (unixepoch()),
    run_count   INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sessions (
    session_id  TEXT PRIMARY KEY,
    user_id     INTEGER NOT NULL,
    script_id   INTEGER NOT NULL,
    pid         INTEGER,
    status      TEXT DEFAULT 'idle',
    started_at  REAL,
    last_active REAL DEFAULT (unixepoch())
);
CREATE TABLE IF NOT EXISTS exec_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER, script_id INTEGER,
    session_id  TEXT,
    started_at  REAL, ended_at REAL,
    exit_code   INTEGER, output_lines INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS stats (
    key TEXT PRIMARY KEY, value TEXT
);
CREATE TABLE IF NOT EXISTS approved_users (
    user_id     INTEGER PRIMARY KEY,
    approved_by INTEGER,
    approved_at REAL DEFAULT (unixepoch()),
    expires_at  REAL DEFAULT 0,   -- 0 = never expires
    plan        TEXT DEFAULT 'lifetime',
    note        TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS pending_requests (
    user_id     INTEGER PRIMARY KEY,
    requested_at REAL DEFAULT (unixepoch()),
    username    TEXT
);
CREATE TABLE IF NOT EXISTS required_channels (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id  TEXT NOT NULL UNIQUE,
    channel_name TEXT,
    channel_link TEXT,
    added_at    REAL DEFAULT (unixepoch()),
    added_by    INTEGER
);
CREATE TABLE IF NOT EXISTS referrals (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    referred_by INTEGER NOT NULL,
    referred_user INTEGER NOT NULL UNIQUE,
    referred_at REAL DEFAULT (unixepoch())
);
CREATE TABLE IF NOT EXISTS referral_credits (
    user_id     INTEGER PRIMARY KEY,
    credits     INTEGER DEFAULT 0,
    total_earned INTEGER DEFAULT 0,
    last_updated REAL DEFAULT (unixepoch())
);
CREATE TABLE IF NOT EXISTS user_stats (
    user_id     INTEGER PRIMARY KEY,
    scripts_run INTEGER DEFAULT 0,
    total_executions INTEGER DEFAULT 0,
    total_errors INTEGER DEFAULT 0,
    avg_runtime REAL DEFAULT 0,
    last_run_at REAL DEFAULT 0,
    first_run_at REAL DEFAULT (unixepoch()),
    total_referrals INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS achievements (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    badge_name  TEXT NOT NULL,
    achieved_at REAL DEFAULT (unixepoch()),
    UNIQUE(user_id, badge_name)
);
CREATE TABLE IF NOT EXISTS script_executions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    script_id   TEXT,
    script_name TEXT,
    executed_at REAL DEFAULT (unixepoch()),
    status      TEXT DEFAULT 'success'  -- success, error, timeout
);
CREATE TABLE IF NOT EXISTS user_badges (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    badge_id    TEXT NOT NULL,
    badge_name  TEXT,
    awarded_at  REAL DEFAULT (unixepoch()),
    UNIQUE(user_id, badge_id)
);
CREATE TABLE IF NOT EXISTS user_credits (
    user_id     INTEGER PRIMARY KEY,
    credit_count INTEGER DEFAULT 0,
    earned_at   REAL DEFAULT (unixepoch())
);
CREATE TABLE IF NOT EXISTS referral_links (
    user_id     INTEGER PRIMARY KEY,
    token       TEXT NOT NULL UNIQUE,
    created_at  REAL DEFAULT (unixepoch())
);
INSERT OR IGNORE INTO stats VALUES ('total_runs','0');
"""

@contextmanager
def _db() -> Generator[sqlite3.Connection, None, None]:
    con = sqlite3.connect(DB_PATH, timeout=10, check_same_thread=False)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

def db_init():
    with _db() as c:
        c.executescript(_SCHEMA)

# users
def db_upsert_user(uid: int, username, first_name):
    with _db() as c:
        c.execute("""INSERT INTO users(user_id,username,first_name,last_seen)
                     VALUES(?,?,?,unixepoch())
                     ON CONFLICT(user_id) DO UPDATE SET
                     username=excluded.username,first_name=excluded.first_name,
                     last_seen=unixepoch()""", (uid,username,first_name))

def db_all_users() -> List[Dict]:
    with _db() as c:
        return [dict(r) for r in c.execute("SELECT * FROM users ORDER BY last_seen DESC")]

# scripts
def db_add_script(name,filename,desc,cat,by_uid) -> int:
    with _db() as c:
        cur = c.execute("INSERT INTO scripts(name,filename,description,category,uploaded_by) VALUES(?,?,?,?,?)",
                        (name,filename,desc,cat,by_uid))
        return cur.lastrowid

def db_get_script(sid: int) -> Optional[Dict]:
    with _db() as c:
        r = c.execute("SELECT * FROM scripts WHERE id=?", (sid,)).fetchone()
        return dict(r) if r else None

def db_all_scripts(enabled_only=False) -> List[Dict]:
    with _db() as c:
        q = "SELECT * FROM scripts" + (" WHERE enabled=1" if enabled_only else "") + " ORDER BY category,name"
        return [dict(r) for r in c.execute(q)]

def db_delete_script(sid: int):
    with _db() as c:
        c.execute("DELETE FROM scripts WHERE id=?", (sid,))

def db_toggle_script(sid: int, enabled: bool):
    with _db() as c:
        c.execute("UPDATE scripts SET enabled=? WHERE id=?", (int(enabled),sid))

def db_inc_run(sid: int):
    with _db() as c:
        c.execute("UPDATE scripts SET run_count=run_count+1 WHERE id=?", (sid,))

# sessions
def db_upsert_session(sess_id,uid,sid,pid,status):
    with _db() as c:
        c.execute("""INSERT INTO sessions(session_id,user_id,script_id,pid,status,started_at,last_active)
                     VALUES(?,?,?,?,?,unixepoch(),unixepoch())
                     ON CONFLICT(session_id) DO UPDATE SET
                     pid=excluded.pid,status=excluded.status,last_active=unixepoch()""",
                  (sess_id,uid,sid,pid,status))

def db_update_session(sess_id,status,pid=None):
    with _db() as c:
        if pid is not None:
            c.execute("UPDATE sessions SET status=?,pid=?,last_active=unixepoch() WHERE session_id=?",
                      (status,pid,sess_id))
        else:
            c.execute("UPDATE sessions SET status=?,last_active=unixepoch() WHERE session_id=?",
                      (status,sess_id))

def db_get_active_sessions() -> List[Dict]:
    with _db() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM sessions WHERE status NOT IN ('finished','error')")]

def db_log_exec(uid,sid,sess_id,t0,t1,code,lines):
    with _db() as c:
        c.execute("""INSERT INTO exec_history(user_id,script_id,session_id,
                     started_at,ended_at,exit_code,output_lines) VALUES(?,?,?,?,?,?,?)""",
                  (uid,sid,sess_id,t0,t1,code,lines))
        c.execute("UPDATE stats SET value=CAST(CAST(value AS INTEGER)+1 AS TEXT) WHERE key='total_runs'")

def db_stats() -> Dict:
    with _db() as c:
        d = {r['key']:r['value'] for r in c.execute("SELECT key,value FROM stats")}
        d['users']   = c.execute("SELECT COUNT(*) as n FROM users").fetchone()['n']
        d['scripts'] = c.execute("SELECT COUNT(*) as n FROM scripts").fetchone()['n']
        d['active']  = c.execute(
            "SELECT COUNT(*) as n FROM sessions WHERE status NOT IN ('finished','error')"
        ).fetchone()['n']
        return d

def db_approve_user(uid: int, by: int, plan: str = "lifetime",
                    expires_at: float = 0, note: str = ""):
    with _db() as c:
        c.execute("""INSERT INTO approved_users(user_id,approved_by,plan,expires_at,note)
                     VALUES(?,?,?,?,?)
                     ON CONFLICT(user_id) DO UPDATE SET
                     approved_by=excluded.approved_by,
                     plan=excluded.plan,
                     expires_at=excluded.expires_at,
                     note=excluded.note,
                     approved_at=unixepoch()""",
                  (uid, by, plan, expires_at, note))

def db_unapprove_user(uid: int):
    with _db() as c:
        c.execute("DELETE FROM approved_users WHERE user_id=?", (uid,))

def db_is_approved(uid: int) -> bool:
    with _db() as c:
        r = c.execute("SELECT * FROM approved_users WHERE user_id=?", (uid,)).fetchone()
        if not r: return False
        expires = r["expires_at"]
        if expires and expires > 0 and time.time() > expires:
            # expired — auto revoke
            c.execute("DELETE FROM approved_users WHERE user_id=?", (uid,))
            return False
        return True

def db_get_approval(uid: int) -> Optional[Dict]:
    with _db() as c:
        r = c.execute("SELECT * FROM approved_users WHERE user_id=?", (uid,)).fetchone()
        return dict(r) if r else None

def db_approved_list() -> List[Dict]:
    with _db() as c:
        rows = c.execute("SELECT * FROM approved_users ORDER BY approved_at DESC").fetchall()
        result = []
        for r in rows:
            d = dict(r)
            # check expiry
            if d["expires_at"] and d["expires_at"] > 0 and time.time() > d["expires_at"]:
                c.execute("DELETE FROM approved_users WHERE user_id=?", (d["user_id"],))
            else:
                result.append(d)
        return result

# Free trial config
FREE_TRIAL_ENABLED  : bool  = False   # admin toggles this
FREE_TRIAL_HOURS    : int   = 24      # default trial duration
_free_trial_lock = __import__("threading").Lock()

def db_add_pending(uid: int, username: str = ""):
    with _db() as c:
        c.execute("INSERT OR IGNORE INTO pending_requests(user_id,username) VALUES(?,?)",
                  (uid, username))

def db_remove_pending(uid: int):
    with _db() as c:
        c.execute("DELETE FROM pending_requests WHERE user_id=?", (uid,))

def db_get_pending() -> List[Dict]:
    with _db() as c:
        return [dict(r) for r in c.execute("SELECT * FROM pending_requests ORDER BY requested_at DESC")]

def db_get_setting(key: str, default: str = "") -> str:
    with _db() as c:
        r = c.execute("SELECT value FROM stats WHERE key=?", (key,)).fetchone()
        return r["value"] if r else default

def db_set_setting(key: str, value: str):
    with _db() as c:
        c.execute("INSERT INTO stats(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (key, value))

# Required channels
def db_add_required_channel(channel_id: str, channel_name: str, channel_link: str, added_by: int):
    with _db() as c:
        c.execute("""INSERT INTO required_channels(channel_id,channel_name,channel_link,added_by)
                     VALUES(?,?,?,?)""", (channel_id, channel_name, channel_link, added_by))

def db_remove_required_channel(channel_id: str):
    with _db() as c:
        c.execute("DELETE FROM required_channels WHERE channel_id=?", (channel_id,))

def db_get_required_channels() -> List[Dict]:
    with _db() as c:
        return [dict(r) for r in c.execute("SELECT * FROM required_channels ORDER BY added_at DESC")]

def db_channel_exists(channel_id: str) -> bool:
    with _db() as c:
        r = c.execute("SELECT 1 FROM required_channels WHERE channel_id=?", (channel_id,)).fetchone()
        return r is not None

# Referrals
def db_add_referral(referred_by: int, referred_user: int) -> bool:
    """Add a referral. Returns True if new, False if already referred."""
    with _db() as c:
        try:
            c.execute("""INSERT INTO referrals(referred_by, referred_user)
                         VALUES(?,?)""", (referred_by, referred_user))
            # Add credit
            c.execute("""INSERT INTO referral_credits(user_id, credits, total_earned)
                         VALUES(?,1,1)
                         ON CONFLICT(user_id) DO UPDATE SET
                         credits=credits+1,
                         total_earned=total_earned+1,
                         last_updated=unixepoch()""", (referred_by,))
            return True
        except sqlite3.IntegrityError:
            return False

def db_get_referrals(uid: int) -> List[Dict]:
    """Get all users referred by this user"""
    with _db() as c:
        return [dict(r) for r in c.execute(
            """SELECT r.id, r.referred_user, r.referred_at,
                      u.username, u.first_name
               FROM referrals r
               LEFT JOIN users u ON r.referred_user = u.user_id
               WHERE r.referred_by = ?
               ORDER BY r.referred_at DESC""", (uid,))]

def db_get_credits(uid: int) -> int:
    """Get current credits for user"""
    with _db() as c:
        r = c.execute("SELECT credits FROM referral_credits WHERE user_id=?", (uid,)).fetchone()
        return r['credits'] if r else 0

def db_use_credits(uid: int, credits_to_use: int) -> bool:
    """Subtract credits and return True if successful"""
    with _db() as c:
        c.execute("INSERT INTO referral_credits(user_id, credits) VALUES(?,0) ON CONFLICT DO NOTHING", (uid,))
        current = c.execute("SELECT credits FROM referral_credits WHERE user_id=?", (uid,)).fetchone()
        if current and current['credits'] >= credits_to_use:
            c.execute("UPDATE referral_credits SET credits=credits-? WHERE user_id=?", (credits_to_use, uid))
            return True
        return False

def db_get_total_referred(uid: int) -> int:
    """Get total number of users referred by this user"""
    with _db() as c:
        r = c.execute("SELECT COUNT(*) as cnt FROM referrals WHERE referred_by=?", (uid,)).fetchone()
        return r['cnt'] if r else 0

def db_get_top_referrers(limit: int = 10) -> List[Dict]:
    """Get top referrers by number of referrals"""
    with _db() as c:
        return [dict(r) for r in c.execute("""
            SELECT r.referred_by as user_id,
                   u.username,
                   u.first_name,
                   COUNT(*) as referral_count
            FROM referrals r
            LEFT JOIN users u ON r.referred_by = u.user_id
            GROUP BY r.referred_by
            ORDER BY referral_count DESC
            LIMIT ?
        """, (limit,))]

# Leaderboard & Stats
def db_update_script_run(uid: int, runtime: float = 0, error: bool = False):
    """Track that user ran a script"""
    with _db() as c:
        c.execute("""INSERT INTO user_stats(user_id, scripts_run, total_executions, first_run_at, last_run_at)
                     VALUES(?,1,1,unixepoch(),unixepoch())
                     ON CONFLICT(user_id) DO UPDATE SET
                     total_executions = total_executions + 1,
                     scripts_run = scripts_run + 1,
                     last_run_at = unixepoch(),
                     avg_runtime = (avg_runtime * (total_executions - 1) + ?) / total_executions
                     """, (uid, runtime))
        
        if error:
            c.execute("UPDATE user_stats SET total_errors = total_errors + 1 WHERE user_id = ?", (uid,))

def db_get_top_referrers(limit: int = 10) -> List[Dict]:
    """Get top referrers (all time)"""
    with _db() as c:
        return [dict(r) for r in c.execute(
            """SELECT r.referred_by as user_id,
                      COUNT(*) as referral_count,
                      u.username, u.first_name
               FROM referrals r
               LEFT JOIN users u ON r.referred_by = u.user_id
               GROUP BY r.referred_by
               ORDER BY referral_count DESC
               LIMIT ?""", (limit,))]

def db_get_top_referrers_monthly(limit: int = 10) -> List[Dict]:
    """Get top referrers this month"""
    month_ago = time.time() - (30 * 86400)
    with _db() as c:
        return [dict(r) for r in c.execute(
            """SELECT r.referred_by as user_id,
                      COUNT(*) as referral_count,
                      u.username, u.first_name
               FROM referrals r
               LEFT JOIN users u ON r.referred_by = u.user_id
               WHERE r.referred_at > ?
               GROUP BY r.referred_by
               ORDER BY referral_count DESC
               LIMIT ?""", (month_ago, limit))]

def db_get_top_active_users(limit: int = 10) -> List[Dict]:
    """Get most active users (by script runs)"""
    with _db() as c:
        return [dict(r) for r in c.execute(
            """SELECT s.user_id, s.scripts_run, s.total_executions, s.avg_runtime,
                      u.username, u.first_name,
                      COALESCE(COUNT(r.id), 0) as referrals
               FROM user_stats s
               LEFT JOIN users u ON s.user_id = u.user_id
               LEFT JOIN referrals r ON s.user_id = r.referred_by
               WHERE s.scripts_run > 0
               GROUP BY s.user_id
               ORDER BY s.total_executions DESC
               LIMIT ?""", (limit,))]

def db_get_user_stats(uid: int) -> Dict:
    """Get stats for one user"""
    with _db() as c:
        r = c.execute("SELECT * FROM user_stats WHERE user_id = ?", (uid,)).fetchone()
        if r:
            return dict(r)
        return {"user_id": uid, "scripts_run": 0, "total_executions": 0, "total_errors": 0, "avg_runtime": 0}

def db_award_badge(uid: int, badge_name: str) -> bool:
    """Award a badge to user. Returns True if new badge."""
    with _db() as c:
        try:
            c.execute("INSERT INTO achievements(user_id, badge_name) VALUES(?,?)", (uid, badge_name))
            return True
        except sqlite3.IntegrityError:
            return False

def db_get_user_badges(uid: int) -> List[str]:
    """Get all badges user has earned"""
    with _db() as c:
        r = c.execute("SELECT badge_name FROM achievements WHERE user_id = ? ORDER BY achieved_at DESC", 
                      (uid,)).fetchall()
        return [row['badge_name'] for row in r]

def db_check_and_award_badges(uid: int) -> List[str]:
    """Check if user earned any new badges and award them"""
    new_badges = []
    stats = db_get_user_stats(uid)
    current_badges = set(db_get_user_badges(uid))
    
    # Badge conditions
    badges_to_check = {
        "🚀 First Script": stats['scripts_run'] >= 1,
        "⚡ Power User": stats['total_executions'] >= 10,
        "🔥 Script Master": stats['total_executions'] >= 50,
        "🏆 Legend": stats['total_executions'] >= 100,
        "🎁 Referral King": stats.get('total_referrals', 0) >= 5,
        "👑 Referral Emperor": stats.get('total_referrals', 0) >= 20,
        "⏱️ Speed Demon": stats['avg_runtime'] > 0 and stats['avg_runtime'] < 1,
        "💯 Perfection": stats['total_errors'] == 0 and stats['total_executions'] >= 5,
    }
    
    for badge, condition in badges_to_check.items():
        if condition and badge not in current_badges:
            if db_award_badge(uid, badge):
                new_badges.append(badge)
    
    return new_badges

# Leaderboard & Achievements
def db_track_script_execution(uid: int, script_name: str, status: str = "success"):
    """Track when user runs a script"""
    with _db() as c:
        c.execute("""INSERT INTO script_executions(user_id, script_name, status)
                     VALUES(?,?,?)""", (uid, script_name, status))

def db_get_leaderboard(period: str = "all") -> List[Dict]:
    """Get top referrers. period: 'week', 'month', 'all'"""
    with _db() as c:
        if period == "month":
            cutoff = time.time() - (30 * 86400)
            query = """SELECT referred_by as user_id, COUNT(*) as count,
                              (SELECT first_name FROM users WHERE user_id=referrals.referred_by) as name
                       FROM referrals
                       WHERE referred_at > ?
                       GROUP BY referred_by
                       ORDER BY count DESC
                       LIMIT 10"""
            return [dict(r) for r in c.execute(query, (cutoff,))]
        elif period == "week":
            cutoff = time.time() - (7 * 86400)
            query = """SELECT referred_by as user_id, COUNT(*) as count,
                              (SELECT first_name FROM users WHERE user_id=referrals.referred_by) as name
                       FROM referrals
                       WHERE referred_at > ?
                       GROUP BY referred_by
                       ORDER BY count DESC
                       LIMIT 10"""
            return [dict(r) for r in c.execute(query, (cutoff,))]
        else:  # all
            query = """SELECT referred_by as user_id, COUNT(*) as count,
                              (SELECT first_name FROM users WHERE user_id=referrals.referred_by) as name
                       FROM referrals
                       GROUP BY referred_by
                       ORDER BY count DESC
                       LIMIT 10"""
            return [dict(r) for r in c.execute(query)]

def db_get_most_active(period: str = "all") -> List[Dict]:
    """Get users who ran most scripts. period: 'week', 'month', 'all'"""
    with _db() as c:
        if period == "month":
            cutoff = time.time() - (30 * 86400)
            query = """SELECT user_id, COUNT(*) as executions,
                              (SELECT first_name FROM users WHERE user_id=script_executions.user_id) as name
                       FROM script_executions
                       WHERE executed_at > ? AND status='success'
                       GROUP BY user_id
                       ORDER BY executions DESC
                       LIMIT 10"""
            return [dict(r) for r in c.execute(query, (cutoff,))]
        elif period == "week":
            cutoff = time.time() - (7 * 86400)
            query = """SELECT user_id, COUNT(*) as executions,
                              (SELECT first_name FROM users WHERE user_id=script_executions.user_id) as name
                       FROM script_executions
                       WHERE executed_at > ? AND status='success'
                       GROUP BY user_id
                       ORDER BY executions DESC
                       LIMIT 10"""
            return [dict(r) for r in c.execute(query, (cutoff,))]
        else:  # all
            query = """SELECT user_id, COUNT(*) as executions,
                              (SELECT first_name FROM users WHERE user_id=script_executions.user_id) as name
                       FROM script_executions
                       WHERE status='success'
                       GROUP BY user_id
                       ORDER BY executions DESC
                       LIMIT 10"""
            return [dict(r) for r in c.execute(query)]

def db_award_badge(uid: int, badge_id: str, badge_name: str) -> bool:
    """Award badge to user if they don't have it"""
    with _db() as c:
        try:
            c.execute("""INSERT INTO user_badges(user_id, badge_id, badge_name)
                         VALUES(?,?,?)""", (uid, badge_id, badge_name))
            return True
        except sqlite3.IntegrityError:
            return False  # Already has this badge

def db_get_user_badges(uid: int) -> List[Dict]:
    """Get all badges for a user"""
    with _db() as c:
        return [dict(r) for r in c.execute(
            "SELECT badge_id, badge_name, awarded_at FROM user_badges WHERE user_id=? ORDER BY awarded_at DESC",
            (uid,))]

def db_check_and_award_badges(uid: int):
    """Check conditions and award appropriate badges"""
    badges_awarded = []
    
    # Badge 1: First Script Run
    exec_count = db_get_script_execution_count(uid)
    if exec_count == 1:
        if db_award_badge(uid, "first_script", "🚀 Script Runner"):
            badges_awarded.append("🚀 Script Runner")
    
    # Badge 2: 10 Scripts Run
    if exec_count == 10:
        if db_award_badge(uid, "active_user", "⚡ Active User"):
            badges_awarded.append("⚡ Active User")
    
    # Badge 3: 50 Scripts Run
    if exec_count == 50:
        if db_award_badge(uid, "power_user", "💪 Power User"):
            badges_awarded.append("💪 Power User")
    
    # Badge 4: First Referral
    referral_count = db_get_total_referred(uid)
    if referral_count == 1:
        if db_award_badge(uid, "first_referral", "🎯 Recruiter"):
            badges_awarded.append("🎯 Recruiter")
    
    # Badge 5: 5 Referrals
    if referral_count == 5:
        if db_award_badge(uid, "top_referrer", "⭐ Top Referrer"):
            badges_awarded.append("⭐ Top Referrer")
    
    # Badge 6: 10 Referrals
    if referral_count == 10:
        if db_award_badge(uid, "legend_referrer", "👑 Legend"):
            badges_awarded.append("👑 Legend")
    
    return badges_awarded

def db_get_script_execution_count(uid: int) -> int:
    """Get total script execution count for user"""
    with _db() as c:
        r = c.execute(
            "SELECT COUNT(*) as cnt FROM script_executions WHERE user_id=? AND status='success'",
            (uid,)).fetchone()
        return r['cnt'] if r else 0

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SECTION 6 — VENV SETUP  (runs in background thread at startup)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
_venv_ready   = threading.Event()
_venv_status  = {"done": False, "failed": [], "current": ""}

def _setup_venv():
    """Create venv + install all packages. Runs once in background."""
    try:
        if not VENV_PY.exists():
            log.info("[VENV] Creating virtual environment …")
            venv.create(str(VENV_DIR), with_pip=True, clear=False)
            # upgrade pip silently
            subprocess.run([str(VENV_PY), "-m", "pip", "install", "--upgrade", "pip",
                            "-q", "--break-system-packages"],
                           check=False, capture_output=True)

        # check which packages are already installed
        result = subprocess.run([str(VENV_PY), "-m", "pip", "list", "--format=freeze"],
                                capture_output=True, text=True)
        installed_lower = {line.split("==")[0].lower() for line in result.stdout.splitlines()}

        to_install = [p for p in VENV_PACKAGES
                      if p.lower().replace("-","_") not in
                         {x.replace("-","_") for x in installed_lower}]

        if to_install:
            log.info("[VENV] Installing %d packages …", len(to_install))
            for pkg in to_install:
                _venv_status["current"] = pkg
                r = subprocess.run(
                    [str(VENV_PY), "-m", "pip", "install", pkg, "-q",
                     "--exists-action", "i", "--break-system-packages"],
                    capture_output=True, text=True
                )
                if r.returncode != 0:
                    _venv_status["failed"].append(pkg)
                    log.warning("[VENV] Failed: %s", pkg)
        else:
            log.info("[VENV] All packages already installed.")

        _venv_status["done"]    = True
        _venv_status["current"] = ""
        _venv_ready.set()
        log.info("[VENV] Ready. Failed: %s", _venv_status["failed"] or "none")

    except Exception as exc:
        log.exception("[VENV] Setup crashed: %s", exc)
        _venv_status["done"] = True
        _venv_ready.set()          # unblock so bot still works


def _ensure_pkg(pkg: str) -> bool:
    """Install a single missing package at runtime."""
    r = subprocess.run([str(VENV_PY), "-m", "pip", "install", pkg, "-q",
                        "--break-system-packages"],
                       capture_output=True, text=True)
    return r.returncode == 0

# ── Per-user venv helpers ─────────────────────────────────────────────────────

def _user_venv_py(uid: int) -> Path:
    """Return the python path for a user's personal venv."""
    return USER_VENVS_DIR / str(uid) / "bin" / "python"

def _user_venv_exists(uid: int) -> bool:
    return _user_venv_py(uid).exists()

def _create_user_venv(uid: int, notify_fn=None) -> bool:
    """
    Create a fresh venv for this user and install essential packages.
    notify_fn(text) — optional callback to send progress to user via Telegram.
    """
    uv_dir = USER_VENVS_DIR / str(uid)
    upy    = _user_venv_py(uid)
    try:
        if not upy.exists():
            log.info("Creating user venv uid=%d at %s", uid, uv_dir)
            venv.create(str(uv_dir), with_pip=True, clear=False)

        # Step 1: Upgrade pip first (CRITICAL)
        log.info("Upgrading pip for uid=%d", uid)
        if notify_fn:
            notify_fn("🔧 Upgrading pip...")
            
        r = subprocess.run(
            [str(upy), "-m", "pip", "install", "--upgrade", "pip"],
            capture_output=True, text=True, timeout=120
        )
        
        if r.returncode != 0:
            log.warning("Pip upgrade failed uid=%d: %s", uid, r.stderr[:200])
            if notify_fn:
                notify_fn("⚠️ Pip upgrade had issues, continuing anyway...")
        else:
            log.info("Pip upgrade success uid=%d", uid)
            if notify_fn:
                notify_fn("✅ Pip upgraded. Installing packages...")

        # Step 2: Install packages ONE BY ONE with detailed logging
        total  = len(USER_DEFAULT_PACKAGES)
        done   = 0
        failed = []

        for i, pkg in enumerate(USER_DEFAULT_PACKAGES, 1):
            log.info("Installing package %d/%d: %s for uid=%d", i, total, pkg, uid)
            
            try:
                r = subprocess.run(
                    [str(upy), "-m", "pip", "install", pkg, "--no-cache-dir"],
                    capture_output=True, text=True, timeout=120
                )
                
                if r.returncode == 0:
                    done += 1
                    log.info("✓ Package installed: %s", pkg)
                else:
                    failed.append(pkg)
                    log.error("✗ Package failed: %s\nError: %s", pkg, r.stderr[:200])
                    
            except subprocess.TimeoutExpired:
                failed.append(pkg)
                log.error("✗ Package timeout: %s", pkg)
            except Exception as e:
                failed.append(pkg)
                log.error("✗ Package exception: %s - %s", pkg, str(e)[:100])

            # Progress update every package
            if notify_fn and (i % 5 == 0 or i == total or i == 1):
                msg = f"📦 {i}/{total} packages\n✅ Installed: {done}"
                if failed:
                    msg += f"\n❌ Failed: {', '.join(failed[:3])}"
                notify_fn(msg)

        # Final message
        if notify_fn:
            if not failed:
                msg = f"✅ *All {total} packages installed!*\n🎉 Environment ready!\n\nYou can now run scripts!"
            else:
                msg = f"⚠️ *Setup complete*\n\n✅ Installed: {done}/{total}\n❌ Failed: {len(failed)}"
                if failed:
                    msg += f"\n\nFailed packages:\n{', '.join(failed[:5])}"
                msg += "\n\nYou can still run scripts! Install failed packages later if needed."
            notify_fn(msg)

        log.info("User venv ready uid=%d — %d/%d installed", uid, done, total)
        return True
        
    except Exception as e:
        log.error("Failed to create venv uid=%d: %s", uid, str(e)[:200])
        if notify_fn:
            notify_fn(f"❌ Error: {str(e)[:80]}\n\nContact support if issue persists.")
        return False

def _user_install_pkg(uid: int, pkg: str) -> Tuple[bool, str]:
    """
    Install a package into user's personal venv.
    Creates venv first if needed.
    Returns (success, output_message).
    """
    if not _user_venv_exists(uid):
        _create_user_venv(uid)

    upy = _user_venv_py(uid)
    r   = subprocess.run(
        [str(upy), "-m", "pip", "install", pkg, "--break-system-packages", "--exists-action", "i"],
        capture_output=True, text=True, timeout=120
    )
    if r.returncode == 0:
        return True, f"✅ Installed `{pkg}` successfully."
    else:
        err = r.stderr.strip().split("\n")[-1][:200]
        return False, f"❌ Failed to install `{pkg}`:\n`{err}`"

def _user_list_pkgs(uid: int) -> List[str]:
    """List packages installed in user's venv."""
    if not _user_venv_exists(uid):
        return []
    upy = _user_venv_py(uid)
    r   = subprocess.run([str(upy), "-m", "pip", "list", "--format=columns"],
                         capture_output=True, text=True)
    lines = r.stdout.strip().splitlines()
    return lines[2:] if len(lines) > 2 else []  # skip header rows

def _get_python_for_user(uid: int) -> str:
    """Return best python: user venv > shared venv > system."""
    if _user_venv_exists(uid):
        return str(_user_venv_py(uid))
    if VENV_PY.exists():
        return str(VENV_PY)
    return sys.executable

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SECTION 7 — EXECUTION ENGINE
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

# Sentinel — signals input() call from child to bot
_INPUT_SENTINEL = "||INPUT_REQ||"

def _find_missing_imports(code: str, venv_py: str) -> list:
    """
    Scan script code for import statements,
    check which ones are missing in user venv,
    return list of packages to install.
    """
    import re as _re

    # built-in modules — never need pip install
    BUILTINS = {
        'os','sys','re','json','time','math','random','string',
        'datetime','threading','subprocess','pathlib','hashlib',
        'base64','zlib','io','collections','itertools','functools',
        'typing','abc','copy','struct','socket','logging','uuid',
        'getpass','shutil','tempfile','signal','platform','webbrowser',
        'concurrent','urllib','http','email','html','xml','csv',
        'sqlite3','pickle','queue','heapq','enum','dataclasses',
        'contextlib','weakref','gc','traceback','warnings','inspect',
        'ast','dis','token','tokenize','keyword','operator','builtins',
        'types','site','importlib','pkgutil','secrets','hmac',
        'binascii','codecs','unicodedata','locale','textwrap',
        'pprint','reprlib','numbers','decimal','fractions','statistics',
        'cmath','array','bisect','fnmatch','glob','linecache',
        'stat','filecmp','atexit','sysconfig','compileall',
    }

    # extract all top-level imports
    found = set()
    for m in _re.finditer(
        r'^\s*(?:import|from)\s+([\w]+)', code, _re.MULTILINE
    ):
        pkg = m.group(1).split('.')[0].lower()
        if pkg not in BUILTINS and not pkg.startswith('_'):
            found.add(pkg)

    if not found:
        return []

    # check which are actually missing in user venv
    try:
        r = subprocess.run(
            [venv_py, "-m", "pip", "list", "--format=freeze"],
            capture_output=True, text=True, timeout=10
        )
        installed = {
            line.split('==')[0].lower().replace('-','_')
            for line in r.stdout.splitlines() if '==' in line
        }
    except Exception:
        return []

    # common package name mappings (import name → pip name)
    PKG_MAP = {
        'bs4':          'beautifulsoup4',
        'cv2':          'opencv-python',
        'PIL':          'Pillow',
        'sklearn':      'scikit-learn',
        'yaml':         'pyyaml',
        'dotenv':       'python-dotenv',
        'telegram':     'python-telegram-bot',
        'telebot':      'pyTelegramBotAPI',
        'dateutil':     'python-dateutil',
        'Crypto':       'pycryptodome',
        'jwt':          'PyJWT',
        'gi':           'PyGObject',
        'usergent':     'user-agent',
        'user_agent':   'user-agent',
        'fake_useragent':'fake-useragent',
        'generate_user_agent': 'generate-user-agent',
        'httpx':        'httpx',
        'aiohttp':      'aiohttp',
        'requests':     'requests',
        'rich':         'rich',
        'colorama':     'colorama',
        'faker':        'faker',
        'pyfiglet':     'pyfiglet',
        'pyrogram':     'pyrogram',
    }

    missing = []
    for pkg in found:
        pip_name = PKG_MAP.get(pkg, pkg)
        # check if installed (try both - and _ versions)
        normalized = pip_name.lower().replace('-','_')
        if (normalized not in installed and
            pkg.lower().replace('-','_') not in installed and
            pip_name.lower().replace('-','_') not in installed):
            missing.append(pip_name)

    return missing


def _build_wrapper(user_venv_py: str) -> str:
    """Build the wrapper injected before every user script."""
    import glob as _gl, os as _os

    upy = str(user_venv_py)

    # find site-packages path of user venv
    venv_dir = str(Path(upy).parent.parent)
    sp_pattern = venv_dir + "/lib/python*/site-packages"
    sp_matches = _gl.glob(sp_pattern)
    site_pkg   = sp_matches[0] if sp_matches else ""

    lines = [
        "import builtins as __b, sys as __s, subprocess as __sp, warnings as __w",
        "__w.filterwarnings('ignore')",   # suppress SyntaxWarning etc
        "",
        "# ── inject user venv into sys.path so ALL imports work ───────",
        "# including inside exec() and base64 decoded code",
        "__UVPY__  = " + repr(upy),
        "__SITE__  = " + repr(site_pkg),
        "if __SITE__ and __SITE__ not in __s.path:",
        "    __s.path.insert(0, __SITE__)",
        "# also add venv lib directly",
        "__VENV_DIR__ = " + repr(venv_dir),
        "import glob as __gl",
        "for __sp_path in __gl.glob(__VENV_DIR__ + '/lib/python*/site-packages'):",
        "    if __sp_path not in __s.path:",
        "        __s.path.insert(0, __sp_path)",
        "",
        "# ── force immediate output flush ─────────────────────────────",
        "__s.stdout.reconfigure(line_buffering=True)",
        "__s.stderr.reconfigure(line_buffering=True)",
        "",
        "# ── patch input() to work via Telegram ───────────────────────",
        "def __patched_input(prompt=''):",
        "    __s.stdout.write('||INPUT_REQ||' + str(prompt) + chr(10))",
        "    __s.stdout.flush()",
        "    line = __s.stdin.readline()",
        "    if line == '':",
        "        raise EOFError('Script cancelled.')",
        "    return line.rstrip(chr(10))",
        "__b.input = __patched_input",
        "",
        "# ── patch pip/subprocess → user venv ─────────────────────────",
        "def __fix(cmd):",
        "    if not cmd: return cmd",
        "    c = list(cmd) if not isinstance(cmd, str) else None",
        "    if c:",
        "        if c[0] in ('pip','pip3'): return [__UVPY__,'-m','pip']+c[1:]+['--break-system-packages']",
        "        if len(c)>=3 and c[1]=='-m' and c[2]=='pip': return [__UVPY__,'-m','pip']+c[3:]+['--break-system-packages']",
        "    return cmd",
        "__orig_run   = __sp.run",
        "__orig_popen = __sp.Popen",
        "__sp.run     = lambda cmd,*a,**k: __orig_run(__fix(cmd),*a,**k)",
        "__sp.Popen   = lambda cmd,*a,**k: __orig_popen(__fix(cmd),*a,**k)",
        "__s.executable = __UVPY__",
        "",
        "# ── fake cfonts module (cfonts is Node.js only, pyfiglet used instead) ──",
        "import sys as __sys_cf",
        "import types as __types_cf",
        "__cfonts_mod = __types_cf.ModuleType('cfonts')",
        "def __cfonts_render(text, colors=None, align='left', **kw):",
        "    try:",
        "        import pyfiglet",
        "        return pyfiglet.figlet_format(text.strip('{}'), font='slant')",
        "    except Exception:",
        "        return text",
        "__cfonts_mod.render = __cfonts_render",
        "__sys_cf.modules['cfonts'] = __cfonts_mod",
        "",
        "# ── user script below ─────────────────────────────────────────",
        "",
    ]
    return "\n".join(lines) + "\n"


def _parse_missing_modules(error_output: str) -> list:
    """Extract missing module names from traceback output."""
    import re as _re
    missing = []
    seen    = set()
    # Match: No module named X  or  No module named "X"
    for m in _re.finditer(r"No module named [\'\"](\w+)[\'\"]", error_output):
        raw = m.group(1).strip()
        if raw and raw not in seen:
            seen.add(raw)
            missing.append(_pip_name(raw))
    # Catch bare: No module named X (no quotes)
    for m in _re.finditer(r"No module named (\w+)", error_output):
        raw = m.group(1).strip()
        if raw and raw not in seen:
            seen.add(raw)
            missing.append(_pip_name(raw))
    return missing


def _pip_name(imp: str) -> str:
    """Map import name to pip package name."""
    PKG_MAP = {
        "bs4":      "beautifulsoup4",
        "cv2":      "opencv-python",
        "PIL":      "Pillow",
        "sklearn":  "scikit-learn",
        "yaml":     "pyyaml",
        "dotenv":   "python-dotenv",
        "telegram": "python-telegram-bot",
        "telebot":  "pyTelegramBotAPI",
        "dateutil": "python-dateutil",
        "Crypto":   "pycryptodome",
        "jwt":      "PyJWT",
        "httpx":    "httpx",
        "aiohttp":  "aiohttp",
        "requests": "requests",
        "rich":     "rich",
        "colorama": "colorama",
        "faker":    "Faker",
        "pyfiglet": "pyfiglet",
        "pyrogram": "pyrogram",
        "tqdm":     "tqdm",
        "pandas":   "pandas",
        "numpy":    "numpy",
        "flask":    "flask",
        "fastapi":  "fastapi",
        "selenium": "selenium",
        "paramiko": "paramiko",
        "boto3":    "boto3",
        "sqlalchemy":"SQLAlchemy",
        "pymongo":  "pymongo",
        "redis":    "redis",
        "pydantic": "pydantic",
        "lxml":     "lxml",
        "openpyxl": "openpyxl",
    }
    return PKG_MAP.get(imp, imp)


def _detect_script_type(path: Path) -> str:
    """
    .py file andar se encoded hai ya plain — detect karo.
    Returns:
        "python"    — plain readable Python source
        "encoded"   — kisi bhi tarah se encoded/obfuscated .py
        "pyc"       — compiled bytecode
        "binary"    — ELF/PE binary
    """
    import re as _re, struct

    try:
        raw = path.read_bytes()
    except Exception:
        return "unknown"

    # ── Binary magic bytes ────────────────────────────────────────
    if raw[:4] == b'\x7fELF':           return "binary"   # Linux ELF
    if raw[:2] == b'MZ':                 return "binary"   # Windows PE
    if len(raw) >= 4 and raw[2:4] == b'\r\n':
        try:
            magic = struct.unpack('<H', raw[:2])[0]
            if 3000 <= magic <= 4000:    return "pyc"
        except Exception:
            pass

    # ── Try decode as text ────────────────────────────────────────
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        try:
            text = raw.decode("latin-1")
        except Exception:
            return "binary"

    # ── Encoded .py detection — comprehensive patterns ────────────
    encoded_patterns = [
        # Base64 / zlib / marshal chains
        r'base64\.b64decode',
        r'base64\.decodebytes',
        r'codecs\.decode',
        r'zlib\.decompress',
        r'marshal\.loads',
        r'marshal\.load',

        # exec/eval with encoded payload
        r'exec\s*\(\s*(?:compile|__import__|bytes|bytearray)',
        r'eval\s*\(\s*(?:compile|__import__|bytes|bytearray)',
        r'exec\s*\(\s*[\'"][A-Za-z0-9+/=]{30,}[\'"]',  # long b64 string direct

        # int/byte array obfuscation
        r'bytes\s*\(\s*\[\s*\d+\s*,\s*\d+',          # bytes([112,114,...])
        r'bytearray\s*\(\s*\[\s*\d+',

        # hex escape sequences (10+ consecutive)
        r'(?:\\x[0-9a-fA-F]{2}){10,}',

        # PyArmor
        r'__pyarmor__',
        r'pyarmor_runtime',
        r'from pytransform',
        r'from pytransform2',

        # common obfuscators output
        r'_\s*=\s*lambda\s*.*exec',                         # lambda obfuscation
        r'__import__\s*\([\'"]zlib[\'"]',
        r'__import__\s*\([\'"]marshal[\'"]',
        r'__import__\s*\([\'"]base64[\'"]',
        r'getattr\s*\(__builtins__',
        r'type\s*\(\s*lambda',

        # Hyperion / opy / pyminifier output
        r'exec\(bytes\.fromhex',
        r'\.decode\s*\([\'"]rot.?',
        r'\.decode\s*\([\'"]zip',

        # very long single-line strings (minified/encoded)
        r'[\'"][A-Za-z0-9+/=]{200,}[\'"]',
    ]

    for pat in encoded_patterns:
        if _re.search(pat, text, _re.IGNORECASE):
            return "encoded"

    # ── Plain Python ──────────────────────────────────────────────
    return "python"

def _build_run_command(path: Path, file_type: str, upy: str) -> Optional[list]:
    """
    File type ke hisaab se sahi run command banao.

    Returns list (subprocess cmd) ya None if unsupported.
    """
    sp = str(path)

    if file_type == "python":
        # Caller will inject wrapper — placeholder command
        return [upy, sp]

    if file_type == "pyc":
        # Python directly .pyc run kar sakta hai
        return [upy, sp]

    if file_type in ("base64_py", "marshal_py", "encrypted", "encoded"):
        # Run as-is — script khud apne aap ko decode karta hai
        return [upy, sp]

    if file_type == "cython_so":
        # .so file ko import karke run karo via runner script
        module_name = path.stem  # e.g. "mymodule" from "mymodule.cpython-311.so"
        # strip CPython ABI tag if present: mymodule.cpython-311-x86_64-linux-gnu → mymodule
        module_name = module_name.split('.')[0]
        runner = (
            "import sys, importlib.util\n"
            f"spec = importlib.util.spec_from_file_location('{module_name}', r'{sp}')\n"
            f"mod  = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(mod)\n"
            "if hasattr(mod, 'main'): mod.main()\n"
        )
        return [upy, "-c", runner]

    if file_type == "binary":
        # ELF/PE binary — run directly if executable
        import stat as _stat
        try:
            st = path.stat()
            path.chmod(st.st_mode | _stat.S_IEXEC)
            return [sp]
        except Exception:
            return None

    return None  # unknown — caller will show error


class ExecProcess:
    """Wraps one subprocess running one user script."""

    def __init__(self,
                 session_id  : str,
                 user_id     : int,
                 script_path : Path,
                 on_output   : Callable[[str, bool], None],
                 on_finish   : Callable[[int], None]) -> None:
        self.session_id   = session_id
        self.user_id      = user_id
        self.script_path  = script_path
        self.on_output    = on_output    # (text, is_input_prompt)
        self.on_finish    = on_finish    # (exit_code,)

        self._proc       : Optional[subprocess.Popen] = None
        self._tmpfile    : Optional[str] = None
        self._alive      = threading.Event()
        self._stdin_lock = threading.Lock()
        self._started_at : float = 0.0

    @property
    def pid(self) -> Optional[int]:
        return self._proc.pid if self._proc else None

    @property
    def is_running(self) -> bool:
        return bool(self._proc and self._proc.poll() is None)

    def start(self) -> None:
        self._started_at = time.time()
        self._alive.set()

        upy = _get_python_for_user(self.user_id)

        # ── Step 1: Create user venv if first time ────────────────
        if not _user_venv_exists(self.user_id):
            self.on_output("🔧 Setting up your environment (first time only)...", False)
            _create_user_venv(self.user_id)
            upy = _get_python_for_user(self.user_id)
            self.on_output("✅ Environment ready!", False)

        # ── Step 2: Detect file type ──────────────────────────────
        file_type = _detect_script_type(self.script_path)
        self.on_output(f"📄 File type: {file_type}", False)

        # ── Step 3: Auto-install missing packages (plain .py only) ──
        if file_type == "python":
            try:
                user_code = self.script_path.read_text(encoding="utf-8", errors="replace")
                missing = _find_missing_imports(user_code, upy)
                if missing:
                    self.on_output(
                        "📦 Installing " + str(len(missing)) +
                        " missing package(s): " + ", ".join(missing), False)
                    for pkg in missing:
                        r = subprocess.run(
                            [upy, "-m", "pip", "install", pkg, "-q",
                             "--break-system-packages", "--exists-action", "i"],
                            capture_output=True, text=True, timeout=120
                        )
                        self.on_output(
                            ("  ✅ " if r.returncode == 0 else "  ❌ ") + pkg, False)
                    self.on_output("🚀 Starting script...", False)
            except Exception:
                pass

        # ── Step 4: Build cmd + inject wrapper if plain python ────
        env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
        cmd = [upy, str(self.script_path)]   # default: run directly

        if file_type == "python":
            # Try to inject wrapper (sys.path fix + venv activation)
            # If it fails for any reason → fallback to direct run
            try:
                user_code = self.script_path.read_text(encoding="utf-8", errors="replace")
                wrapped   = _build_wrapper(upy) + user_code
                fd, self._tmpfile = tempfile.mkstemp(suffix=".py", prefix="tbr_")
                os.close(fd)
                Path(self._tmpfile).write_text(wrapped, encoding="utf-8")
                # Quick syntax check before running
                import ast as _ast
                _ast.parse(wrapped)
                cmd = [upy, self._tmpfile]
            except SyntaxError:
                # Wrapper broke the file — skip wrapper, run original
                self.on_output("⚡ Encoded file detected — running directly", False)
                if self._tmpfile:
                    try: os.unlink(self._tmpfile)
                    except: pass
                self._tmpfile = None
                cmd = [upy, str(self.script_path)]
            except Exception as e:
                self.on_output("⚡ Running directly...", False)
                cmd = [upy, str(self.script_path)]

        elif file_type == "encoded":
            # Encoded .py — run as-is, no wrapper
            self.on_output("🔐 Encoded script detected — running directly", False)
            cmd = [upy, str(self.script_path)]

        elif file_type == "pyc":
            self.on_output("⚙️ Compiled bytecode — running directly", False)
            cmd = [upy, str(self.script_path)]

        elif file_type == "binary":
            self.on_output("❌ Binary files cannot be run here.", False)
            self._alive.clear()
            return

        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=env,
            cwd=str(SCRIPTS_DIR),
        )
        threading.Thread(target=self._read_loop, daemon=True).start()
        threading.Thread(target=self._watchdog,  daemon=True).start()

    def feed_input(self, text: str) -> None:
        if not self.is_running or not self._proc or not self._proc.stdin:
            return
        try:
            with self._stdin_lock:
                self._proc.stdin.write((text + "\n").encode("utf-8"))
                self._proc.stdin.flush()
        except BrokenPipeError:
            pass

    def kill(self) -> None:
        self._alive.clear()
        if self._proc and self.is_running:
            try:
                os.killpg(os.getpgid(self._proc.pid), signal.SIGTERM)
            except Exception:
                try:
                    self._proc.terminate()
                except Exception:
                    pass
            try:
                self._proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                try:
                    self._proc.kill()
                    self._proc.wait(timeout=1)
                except Exception:
                    pass
        self._cleanup()
        # close stdin/stdout to unblock any readline()
        try:
            if self._proc:
                if self._proc.stdin:  self._proc.stdin.close()
                if self._proc.stdout: self._proc.stdout.close()
        except Exception:
            pass

    # ── internal ─────────────────────────────────────────────────

    def _read_loop(self) -> None:
        assert self._proc and self._proc.stdout
        try:
            for raw in self._proc.stdout:
                line = raw.decode("utf-8", errors="replace").rstrip("\n")
                if _INPUT_SENTINEL in line:
                    prompt = line.split(_INPUT_SENTINEL, 1)[-1]
                    self.on_output(prompt, True)
                else:
                    self.on_output(line, False)
        except ValueError:
            pass
        finally:
            if self._alive.is_set():
                code = self._proc.wait() if self._proc else -1
                self.on_finish(code)
                self._cleanup()

    def _watchdog(self) -> None:
        while self._alive.is_set():
            time.sleep(30)
            if not self.is_running:
                break
            # Script runs until user presses Stop — no auto kill
            # Only check if process is still alive
            try:
                p = psutil.Process(self._proc.pid)
                _ = p.status()  # just ping to see if alive
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                break

    def _cleanup(self) -> None:
        self._alive.clear()
        if self._tmpfile:
            try:
                Path(self._tmpfile).unlink(missing_ok=True)
            except OSError:
                pass

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SECTION 8 — SESSION MANAGER
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class UserSession:
    MAX_LINES = 30  # max lines shown in terminal at once

    def __init__(self, session_id, user_id, script_id, script_path,
                 send_msg, send_prompt, on_finish):
        self.session_id   = session_id
        self.user_id      = user_id
        self.script_id    = script_id
        self.script_path  = script_path
        self._send_msg_fn    = send_msg
        self._send_prompt_fn = send_prompt
        self._on_finish_fn   = on_finish

        self.started_at    = time.time()
        self.last_active   = time.time()
        self.output_lines  = 0
        self.waiting_input = False
        self.prompt_text   = ""
        self._input_since  = 0.0

        self._proc         = None
        self._all_lines    = []        # every output line
        self._lock         = threading.Lock()
        self._term_msg_id  = None     # message id of the terminal screen
        self._edit_timer   = None
        self._script_name  = script_path.stem[:18]

    @property
    def pid(self): return self._proc.pid if self._proc else None
    @property
    def is_running(self): return bool(self._proc and self._proc.is_running)

    # ── start / stop / feed ──────────────────────────────────────

    def start(self):
        # send terminal screen first, then start process
        self._send_initial()
        self._proc = ExecProcess(
            session_id  = self.session_id,
            user_id     = self.user_id,
            script_path = self.script_path,
            on_output   = self._on_output,
            on_finish   = self._on_finish,
        )
        self._proc.start()
        db_upsert_session(self.session_id, self.user_id, self.script_id,
                          self._proc.pid, "running")
        db_inc_run(self.script_id)

    def stop(self):
        # cancel any pending edit timer first
        if self._edit_timer:
            self._edit_timer.cancel()
            self._edit_timer = None
        if self._proc:
            self._proc.kill()
        db_update_session(self.session_id, "finished")
        # refresh in background — never block the main thread
        def _do_refresh():
            try:
                self._refresh("⏹ Stopped")
            except Exception:
                pass
        threading.Thread(target=_do_refresh, daemon=True).start()

    def feed(self, text: str):
        if self._proc:
            self._proc.feed_input(text)
        with self._lock:
            self._all_lines.append(f"» {text}")
        self.waiting_input = False
        self.last_active   = time.time()
        db_update_session(self.session_id, "running")
        self._schedule_refresh("▶ Running")

    # ── build terminal screen ─────────────────────────────────────

    def _build_screen(self, status="▶ Running") -> str:
        with self._lock:
            lines = list(self._all_lines)

        # show last MAX_LINES lines
        if len(lines) > self.MAX_LINES:
            visible = ["↑ more output above..."] + lines[-self.MAX_LINES:]
        else:
            visible = lines

        body = "\n".join(visible) if visible else ""
        elapsed = int(time.time() - self.started_at)
        mins, secs = divmod(elapsed, 60)
        timer = f"{mins}m{secs}s" if mins else f"{secs}s"

        screen = (
            f"🖥 *{self._script_name}*  `[{timer}]`\n"
            f"```\n"
            f"{body}\n"
            f"\n"
            f"{'─'*30}\n"
            f"{status}\n"
            f"```"
        )
        return screen

    # ── send / edit terminal message ──────────────────────────────

    def _send_initial(self):
        screen = self._build_screen("⏳ Starting...")
        try:
            msg = bot.send_message(
                self.user_id, screen,
                parse_mode="Markdown",
                reply_markup=kb_session_ctrl()
            )
            self._term_msg_id = msg.message_id
        except Exception as e:
            log.warning("send_initial failed: %s", e)

    def _schedule_refresh(self, status="▶ Running"):
        """Max one edit per second — avoid Telegram flood limit."""
        if self._edit_timer:
            self._edit_timer.cancel()
        self._edit_timer = threading.Timer(1.0, lambda: self._refresh(status))
        self._edit_timer.daemon = True
        self._edit_timer.start()

    def _refresh(self, status="▶ Running"):
        if not self._term_msg_id:
            return
        screen = self._build_screen(status)
        try:
            bot.edit_message_text(
                screen, self.user_id, self._term_msg_id,
                parse_mode="Markdown",
                reply_markup=kb_session_ctrl()
            )
        except Exception as e:
            err = str(e)
            if "message is not modified" in err:
                pass
            elif "MESSAGE_ID_INVALID" in err or "message to edit not found" in err:
                # terminal message was deleted — send new one
                self._send_initial()
            else:
                log.debug("refresh failed: %s", e)

    # ── output handler ────────────────────────────────────────────

    def _on_output(self, line: str, is_prompt: bool):
        self.last_active = time.time()

        if is_prompt:
            # add prompt line to terminal then ask user
            with self._lock:
                self._all_lines.append(f"❓ {line}")
            self.waiting_input = True
            self.prompt_text   = line
            self._input_since  = time.time()
            db_update_session(self.session_id, "waiting_input")
            self._refresh("⌨️  Waiting for input...")
            # send separate prompt message so user can reply
            self._send_prompt_fn(self.user_id, line)  # ask user via separate msg
            # input timeout
            t = threading.Timer(INPUT_WAIT_TIMEOUT, self._input_timeout)
            t.daemon = True
            t.start()
            return

        with self._lock:
            self._all_lines.append(line)
            self.output_lines += 1

        self._schedule_refresh("▶ Running")

    def _on_finish(self, exit_code: int):
        if self._edit_timer:
            self._edit_timer.cancel()
            self._edit_timer = None
        # remove from registry first so /start works immediately
        _sm.remove(self.user_id)
        status = "✅ Finished!" if exit_code == 0 else f"❌ Error (exit {exit_code})"
        try:
            self._refresh(status)
        except Exception:
            pass

        # ── Missing module detection on error ─────────────────────
        if exit_code != 0:
            with self._lock:
                full_output = "\n".join(self._all_lines)
            missing = _parse_missing_modules(full_output)
            if missing:
                # Auto install + auto restart
                _auto_install_and_restart(
                    uid         = self.user_id,
                    missing     = missing,
                    script_id   = self.script_id,
                    script_path = self.script_path,
                    send_msg    = self._send_msg_fn,
                    send_prompt = self._send_prompt_fn,
                    on_finish   = self._on_finish_fn,
                )
                # Skip normal finish flow — restart will handle it
                db_update_session(self.session_id, "restarting")
                return

        db_update_session(self.session_id, "finished" if exit_code==0 else "error")
        db_log_exec(self.user_id, self.script_id, self.session_id,
                    self.started_at, time.time(), exit_code, self.output_lines)
        try:
            self._on_finish_fn(self.user_id, exit_code, self.session_id)
        except Exception:
            pass  # notify done

    def _input_timeout(self):
        # Never auto-stop — user must press Stop button
        # Just keep waiting indefinitely
        pass


class _SessionManager:
    def __init__(self):
        self._lock     = threading.Lock()
        self._sessions : Dict[int, UserSession] = {}
        threading.Thread(target=self._idle_loop, daemon=True).start()

    def get(self, uid: int) -> Optional[UserSession]:
        with self._lock:
            return self._sessions.get(uid)

    def has(self, uid: int) -> bool:
        s = self.get(uid)
        return s is not None and s.is_running

    def create(self, uid, script_id, script_path, send_msg, send_prompt, on_finish) -> UserSession:
        self.stop(uid)
        sess_id = f"{uid}_{uuid.uuid4().hex[:10]}"
        sess = UserSession(sess_id, uid, script_id, script_path,
                           send_msg, send_prompt, on_finish)
        with self._lock:
            self._sessions[uid] = sess
        sess.start()
        return sess

    def stop(self, uid: int) -> bool:
        with self._lock:
            sess = self._sessions.pop(uid, None)
        if sess:
            # run in thread with timeout so bot never freezes
            t = threading.Thread(target=sess.stop, daemon=True)
            t.start()
            t.join(timeout=3)  # max 3 seconds wait
            return True
        return False

    def remove(self, uid: int):
        with self._lock:
            self._sessions.pop(uid, None)

    def feed(self, uid: int, text: str) -> bool:
        sess = self.get(uid)
        if sess and sess.waiting_input:
            sess.feed(text)
            return True
        return False

    def all(self) -> Dict[int, UserSession]:
        with self._lock:
            return dict(self._sessions)

    def _idle_loop(self):
        while True:
            time.sleep(60)
            now   = time.time()
            stale = [uid for uid, s in self.all().items()
                     if now - s.last_active > SESSION_IDLE_TIMEOUT]
            for uid in stale:
                log.info("Idle timeout — cleaning session uid=%d", uid)
                self.stop(uid)


_sm = _SessionManager()

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SECTION 9 — UTILITIES
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def _split(text: str, n: int = 3800) -> List[str]:
    if len(text) <= n:
        return [text]
    parts = []
    while text:
        if len(text) <= n:
            parts.append(text); break
        idx = text.rfind("\n", 0, n)
        if idx == -1: idx = n
        parts.append(text[:idx])
        text = text[idx:].lstrip("\n")
    return parts

def _dur(secs: float) -> str:
    s = int(secs)
    if s < 60:  return f"{s}s"
    m, s = divmod(s, 60)
    if m < 60:  return f"{m}m {s}s"
    h, m = divmod(m, 60)
    return f"{h}h {m}m"

def _is_admin(uid: int) -> bool:
    return uid in ADMIN_IDS

def _has_access(uid: int) -> bool:
    """Admin always has access. Others need approval."""
    return _is_admin(uid) or db_is_approved(uid)

def _safe_name(raw: str) -> str:
    return "".join(c for c in raw if c.isalnum() or c in " _-.").strip()[:64]

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SECTION 10 — KEYBOARD BUILDERS
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def kb_scripts(page: int = 0) -> Tuple[str, types.InlineKeyboardMarkup]:
    all_sc = db_all_scripts(enabled_only=True)
    total  = len(all_sc)
    pages  = max(1, (total + SCRIPTS_PER_PAGE - 1) // SCRIPTS_PER_PAGE)
    page   = max(0, min(page, pages - 1))
    chunk  = all_sc[page*SCRIPTS_PER_PAGE:(page+1)*SCRIPTS_PER_PAGE]

    kb = types.InlineKeyboardMarkup(row_width=1)
    if not chunk:
        kb.add(types.InlineKeyboardButton("📭  No Scripts Available", callback_data="noop"))
    for s in chunk:
        desc = f"  ·  {s['description'][:25]}" if s['description'] else ""
        kb.add(types.InlineKeyboardButton(
            f"⚡  {s['name']}{desc}", callback_data=f"run:{s['id']}"))

    nav = []
    if page > 0:
        nav.append(types.InlineKeyboardButton("‹ Prev", callback_data=f"pg:{page-1}"))
    nav.append(types.InlineKeyboardButton(f"  {page+1} / {pages}  ", callback_data="noop"))
    if page < pages - 1:
        nav.append(types.InlineKeyboardButton("Next ›", callback_data=f"pg:{page+1}"))
    if nav:
        kb.row(*nav)
    kb.add(types.InlineKeyboardButton("↺  Refresh",         callback_data=f"pg:{page}"))
    kb.add(types.InlineKeyboardButton("📦  Install Package",  callback_data="pip:install"),
           types.InlineKeyboardButton("🎁 Referral",        callback_data="ref:menu"))
    kb.add(types.InlineKeyboardButton("🏆 Leaderboard",      callback_data="lb:top10"),
           types.InlineKeyboardButton("❓  How to Use",       callback_data="help:guide"))
    kb.add(types.InlineKeyboardButton("🆘  Help & Support",   url="https://t.me/kaal_helpline_bot"))
    kb.add(types.InlineKeyboardButton("🛡  Admin Panel",      callback_data="adm:menu"))

    txt = (
        "```\n"
        "╔══════════════════════════════╗\n"
        "║     ⚡  SCRIPT  RUNNER  ⚡     ║\n"
        "╠══════════════════════════════╣\n"
        f"║  Scripts: {str(total).center(4)}  Page: {str(page+1)+'/'+str(pages):<6}  ║\n"
        "╚══════════════════════════════╝\n"
        "```\n"
        "_Tap any script to launch it_"
    )
    return txt, kb


def kb_session_ctrl() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(types.InlineKeyboardButton("⏹  Stop",     callback_data="ctrl:stop"),
           types.InlineKeyboardButton("↺  Restart",  callback_data="ctrl:restart"))
    kb.add(types.InlineKeyboardButton("‹  Scripts",  callback_data="pg:0"))
    return kb


def kb_cancel_input() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("✖  Cancel Script", callback_data="ctrl:stop"))
    return kb


def kb_admin_menu() -> Tuple[str, types.InlineKeyboardMarkup]:
    st = db_stats()
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(types.InlineKeyboardButton("▶️ Run Scripts",      callback_data="pg:0"))
    kb.add(types.InlineKeyboardButton("👥 Active Users",     callback_data="adm:users"),
           types.InlineKeyboardButton("📊 Stats",            callback_data="adm:stats"))
    trial_on  = db_get_setting("free_trial","off") == "on"
    trial_ico = "🟢" if trial_on else "🔴"
    kb.add(types.InlineKeyboardButton(f"✅ Users & {trial_ico} Trial", callback_data="adm:approved"),
           types.InlineKeyboardButton("📨 Pending",          callback_data="adm:pending"))
    kb.add(types.InlineKeyboardButton("⚙️ Processes",        callback_data="adm:procs"),
           types.InlineKeyboardButton("📢 Broadcast",        callback_data="adm:broadcast"))
    kb.add(types.InlineKeyboardButton("📦 Install Pkg → All Users", callback_data="adm:globalpip"),
           types.InlineKeyboardButton("📢 Required Channels",  callback_data="adm:channels"))
    txt = (f"🛡 *Admin Panel*\n\n"
           f"• Active: `{st['active']}`  • Scripts: `{st['scripts']}`\n"
           f"• Users: `{st['users']}`  • Runs: `{st['total_runs']}`")
    return txt, kb


# kb_admin_scripts and kb_script_detail removed — users manage their own scripts now

def kb_referral_menu(uid: int) -> Tuple[str, types.InlineKeyboardMarkup]:
    """Show referral stats and buttons"""
    credits = db_get_credits(uid)
    total_referred = db_get_total_referred(uid)
    
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(types.InlineKeyboardButton("📋 View Referred Users", callback_data="ref:list"))
    kb.add(types.InlineKeyboardButton("🔗 Copy Referral Link", callback_data="ref:link"))
    
    if credits >= 3:
        kb.add(types.InlineKeyboardButton("✨ Convert 3 Credits → 1 Day", callback_data="ref:convert"))
    
    kb.add(types.InlineKeyboardButton("⬅ Back", callback_data="pg:0"))
    
    txt = (
        f"🎁 *REFERRAL SYSTEM*\n\n"
        f"📊 Stats:\n"
        f"• Referred Users: `{total_referred}`\n"
        f"• Current Credits: `{credits}`\n"
        f"• 1 Referral = 1 Credit\n"
        f"• 3 Credits = 1 Day Extension\n\n"
        f"_Apni referral link share karo aur earn karo!_"
    )
    return txt, kb

def get_referral_link(uid: int) -> str:
    """Generate referral link for user"""
    return f"https://t.me/{BOT_USERNAME}?start=ref_{uid}"

def kb_leaderboard_menu() -> Tuple[str, types.InlineKeyboardMarkup]:
    """Show leaderboard menu with options"""
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(types.InlineKeyboardButton("🏆 Top Referrers (All-Time)", callback_data="lb:ref_all"))
    kb.add(types.InlineKeyboardButton("📅 Top Referrers (This Month)", callback_data="lb:ref_month"))
    kb.add(types.InlineKeyboardButton("⚡ Most Active Users", callback_data="lb:active_all"))
    kb.add(types.InlineKeyboardButton("🎖️ My Badges & Achievements", callback_data="lb:my_badges"))
    kb.add(types.InlineKeyboardButton("📊 My Personal Stats", callback_data="lb:my_stats"))
    kb.add(types.InlineKeyboardButton("⬅ Back", callback_data="pg:0"))
    
    return "🏆 *LEADERBOARD*\n\n_Compete, earn badges, become legendary!_\n", kb

def format_leaderboard_entry(rank: int, name: str, stat: int, stat_name: str = "", use_medal: bool = True) -> str:
    """Format one leaderboard entry"""
    medal = ["🥇", "🥈", "🥉"]
    prefix = medal[rank-1] if rank <= 3 and use_medal else f"{rank}."
    stat_str = f" — {stat} {stat_name}" if stat_name else f" — {stat}"
    return f"{prefix} {name}{stat_str}"

def format_badge_display(badges: List[str]) -> str:
    """Format badges for display"""
    if not badges:
        return "_No badges yet. Start running scripts to earn badges!_"
    return " ".join(badges)

def format_leaderboard(title: str, data: List[Dict], metric_name: str) -> str:
    """Format leaderboard data for display"""
    lines = [f"🏆 *{title}*\n"]
    if not data:
        lines.append("_Koi rank nahi hai abhi._")
        return "\n".join(lines)
    
    for i, row in enumerate(data, 1):
        name = row['name'] or f"User {row['user_id']}"
        count = row['count'] if 'count' in row else row['executions']
        
        emoji = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"#{i}"
        lines.append(f"{emoji} **{name}** — `{count}` {metric_name}")
    
    return "\n".join(lines)

def check_user_in_channels(uid: int) -> Tuple[bool, List[Dict]]:
    """
    Check if user is member of all required channels.
    Returns (all_joined, list_of_missing_channels)
    """
    required = db_get_required_channels()
    if not required:
        return True, []  # No channels required
    
    missing = []
    for ch in required:
        try:
            member = bot.get_chat_member(ch['channel_id'], uid)
            # Check if user is not just left or kicked
            if member.status in ['left', 'kicked', 'restricted']:
                missing.append(ch)
        except Exception:
            # If can't check, assume not member
            missing.append(ch)
    
    return len(missing) == 0, missing

def kb_required_channels(missing_channels: List[Dict]) -> types.InlineKeyboardMarkup:
    """Create keyboard with join buttons for missing channels"""
    kb = types.InlineKeyboardMarkup(row_width=1)
    for ch in missing_channels:
        link = ch['channel_link'] or f"https://t.me/{ch['channel_id'].lstrip('@')}"
        name = ch['channel_name'] or ch['channel_id']
        kb.add(types.InlineKeyboardButton(f"📢 Join {name}", url=link))
    kb.add(types.InlineKeyboardButton("✅ I've Joined", callback_data="ch:verify_join"))
    return kb

def kb_active_users() -> Tuple[str, types.InlineKeyboardMarkup]:
    sessions = _sm.all()
    kb  = types.InlineKeyboardMarkup(row_width=1)
    lines = []
    for uid, s in sessions.items():
        st = "⌨️ input" if s.waiting_input else ("▶ running" if s.is_running else "■")
        lines.append(f"👤 `{uid}` | {st} | {_dur(time.time()-s.started_at)}")
        kb.add(types.InlineKeyboardButton(f"🛑 Kill {uid}", callback_data=f"adm:kill:{uid}"))
    kb.add(types.InlineKeyboardButton("⬅ Menu", callback_data="adm:menu"))
    txt = "👥 *Active Sessions*\n\n" + ("\n".join(lines) or "None.")
    return txt, kb


def kb_procs() -> Tuple[str, types.InlineKeyboardMarkup]:
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("⬅ Menu", callback_data="adm:menu"))
    lines = ["⚙️ *Processes*\n"]
    for uid, s in _sm.all().items():
        line = f"• uid`{uid}` pid`{s.pid or '?'}`"
        if s.pid:
            try:
                p = psutil.Process(s.pid)
                mem = round(p.memory_info().rss/1024/1024,1)
                cpu = p.cpu_percent(interval=0.1)
                line += f" cpu={cpu}% mem={mem}MB"
            except psutil.NoSuchProcess:
                line += " (gone)"
        lines.append(line)
    return "\n".join(lines) if len(lines)>1 else "No processes.", kb

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SECTION 11 — BOT INSTANCE
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def _auto_install_and_restart(uid, missing, script_id, script_path,
                               send_msg, send_prompt, on_finish):
    """
    Missing packages auto install karo user ke venv mein,
    progress user ko dikhao, phir script auto restart karo.
    """
    def _worker():
        # ── Step 1: User ko inform karo ──────────────────────────
        pkg_list = "\n".join(f"  {i}. {p}" for i, p in enumerate(missing, 1))
        info_msg = bot.send_message(
            uid,
            "```\n"
            "╔══════════════════════════════════╗\n"
            "║   ⚠️  MISSING PACKAGES DETECTED   ║\n"
            "╠══════════════════════════════════╣\n"
            "║  Aapki file ke liye yeh packages ║\n"
            "║  zaroori hain:                   ║\n"
            "╠══════════════════════════════════╣\n"
            + "".join(f"║  {p:<32}  ║\n" for p in missing) +
            "╠══════════════════════════════════╣\n"
            "║  ⏳ Download ho rahi hain...      ║\n"
            "║  Kirpiya 1-2 min wait karein.    ║\n"
            "║  Script auto start ho jayegi.    ║\n"
            "╚══════════════════════════════════╝\n"
            "```",
            parse_mode="Markdown"
        )

        # ── Step 2: Venv ensure ───────────────────────────────────
        if not _user_venv_exists(uid):
            _create_user_venv(uid)

        upy = _get_python_for_user(uid)

        # ── Step 3: Install each missing package ──────────────────
        results = []
        for i, pkg in enumerate(missing, 1):
            # Update message — show current install progress
            progress_text = (
                "```\n"
                "╔══════════════════════════════════╗\n"
                "║   📦  INSTALLING PACKAGES         ║\n"
                "╠══════════════════════════════════╣\n"
            )
            for j, p in enumerate(missing, 1):
                if j < i:
                    progress_text += f"║  ✅ {p:<30}  ║\n"
                elif j == i:
                    progress_text += f"║  ⏳ {p:<30}  ║\n"
                else:
                    progress_text += f"║  ⏸  {p:<30}  ║\n"
            progress_text += (
                "╠══════════════════════════════════╣\n"
                f"║  Progress: {i-1}/{len(missing)} done{' '*(18-len(str(i-1))-len(str(len(missing))))}  ║\n"
                "╚══════════════════════════════════╝\n"
                "```"
            )
            try:
                bot.edit_message_text(
                    progress_text, uid, info_msg.message_id,
                    parse_mode="Markdown")
            except Exception:
                pass

            # Install
            try:
                r = subprocess.run(
                    [upy, "-m", "pip", "install", pkg, "-q",
                     "--break-system-packages", "--exists-action", "i"],
                    capture_output=True, text=True, timeout=180
                )
                ok = r.returncode == 0
            except Exception:
                ok = False
            results.append((pkg, ok))

        # ── Step 4: Show final install summary ────────────────────
        all_ok   = all(ok for _, ok in results)
        done_txt = (
            "```\n"
            "╔══════════════════════════════════╗\n"
            "║   " + ("✅  ALL PACKAGES INSTALLED!" if all_ok else "⚠️  INSTALL COMPLETE") + "   ║\n"
            "╠══════════════════════════════════╣\n"
        )
        for pkg, ok in results:
            icon = "✅" if ok else "❌"
            done_txt += f"║  {icon} {pkg:<30}  ║\n"
        done_txt += (
            "╠══════════════════════════════════╣\n"
            "║  🔄 Script restart ho rahi hai...║\n"
            "╚══════════════════════════════════╝\n"
            "```"
        )
        try:
            bot.edit_message_text(
                done_txt, uid, info_msg.message_id,
                parse_mode="Markdown")
        except Exception:
            pass

        # ── Step 5: Auto restart script ───────────────────────────
        time.sleep(1.5)   # brief pause so user can see the summary
        try:
            _sm.create(
                uid         = uid,
                script_id   = script_id,
                script_path = script_path,
                send_msg    = send_msg,
                send_prompt = send_prompt,
                on_finish   = on_finish,
            )
        except Exception as e:
            log.warning("auto-restart failed uid=%d: %s", uid, e)
            kb_back = types.InlineKeyboardMarkup()
            kb_back.add(types.InlineKeyboardButton(
                "▶️ Run Again", callback_data=f"pg:0"))
            bot.send_message(uid,
                "✅ Packages install ho gayi!\n"
                "Script manually run karo.",
                parse_mode="Markdown", reply_markup=kb_back)

    threading.Thread(target=_worker, daemon=True).start()


def _send_missing_modules_msg(uid: int, missing: list):
    """
    User ko missing modules ki list bhejo with Install pip button.
    """
    lines = ["⚠️ *Script error — missing packages detected!*", ""]
    for i, pkg in enumerate(missing, 1):
        lines.append(f"`{i}. {pkg}`")
    lines.append("")
    lines.append("_Neeche Install Pip button se install karo:_")

    kb = types.InlineKeyboardMarkup(row_width=1)
    for pkg in missing:
        kb.add(types.InlineKeyboardButton(
            f"📦 Install  {pkg}",
            callback_data=f"quickpip:{pkg[:40]}"   # max 40 chars for safety
        ))
    kb.add(types.InlineKeyboardButton("↩️ Back to Scripts", callback_data="pg:0"))

    try:
        bot.send_message(uid, "\n".join(lines),
                         parse_mode="Markdown", reply_markup=kb)
    except Exception as e:
        log.warning("send_missing_modules_msg uid=%d: %s", uid, e)


bot = telebot.TeleBot(BOT_TOKEN, parse_mode="Markdown", threaded=True)

# Get bot username
try:
    _me = bot.get_me()
    BOT_USERNAME = _me.username or "bot"
except Exception:
    BOT_USERNAME = "bot"

# ── in-memory wizard states ────────────────────────────────────────
_upload_wiz  : Dict[int, Dict] = {}   # uid → wizard step dict
_broadcast_q    : set  = set()        # uids waiting to send broadcast text
_pip_wiz        : set  = set()        # uids waiting to type pip package name
_global_pip_wiz : set  = set()        # admins waiting to type global pip package name
_add_ch_wizard   : Dict[int, Dict] = {}  # admins adding required channels

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SECTION 12 — SESSION CALLBACKS
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def _send(uid: int, text: str, **kw):
    try:
        for chunk in _split(text, 3800):
            try:
                bot.send_message(uid, chunk, parse_mode="Markdown", **kw)
            except Exception:
                # fallback: plain text (script output may break markdown)
                bot.send_message(uid, chunk, **kw)
    except Exception as e:
        log.warning("send failed uid=%d: %s", uid, e)

def _send_prompt(uid: int, prompt: str):
    p   = (prompt.strip() or "Enter value")[:27]
    msg = (
        "```\n"
        "┌─────────────────────────────┐\n"
        "│  ⌨️   INPUT REQUIRED         │\n"
        "├─────────────────────────────┤\n"
        f"│  {p:<27} │\n"
        "└─────────────────────────────┘\n"
        "```\n"
        "_Type your reply below_ 👇"
    )
    try:
        bot.send_message(uid, msg, parse_mode="Markdown", reply_markup=kb_cancel_input())
    except Exception as e:
        log.warning("send_prompt failed: %s", e)

def _on_finish(uid: int, code: int, sess_id: str):
    if code == 0:
        msg = "```\n✅  Script completed successfully!\n```"
    else:
        msg = f"```\n❌  Script exited with error (code {code})\n```"
    try:
        bot.send_message(uid, msg, parse_mode="Markdown", reply_markup=kb_scripts(0)[1])
    except Exception:
        pass
    _sm.remove(uid)

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SECTION 13 — SAFE EDIT HELPER
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def _edit(cid, mid, text, kb=None):
    try:
        bot.edit_message_text(text, cid, mid, reply_markup=kb, parse_mode="Markdown")
    except telebot.apihelper.ApiTelegramException as e:
        if "message is not modified" not in str(e):
            log.debug("edit_msg: %s", e)

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SECTION 14 — /start  /help  /stop  /restart  /admin  /scripts
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

@bot.message_handler(commands=["start","help"])
def cmd_start(m: types.Message):
    uid  = m.from_user.id
    name = m.from_user.first_name or "User"
    db_upsert_user(uid, m.from_user.username, m.from_user.first_name)

    # ── Check for referral parameter ────────────────────────────
    args = m.text.split()
    if len(args) > 1 and args[1].startswith("ref_"):
        try:
            referrer_id = int(args[1][4:])  # Extract ID from ref_123456
            if referrer_id != uid and db_add_referral(referrer_id, uid):
                # Referral successful
                bot.send_message(uid,
                    f"🎁 *Welcome!*\n\n"
                    f"You've been referred by user `{referrer_id}`!\n"
                    f"They earned 1 credit for referring you.",
                    parse_mode="Markdown")
                
                # Check if referrer now has 3+ credits
                referrer_credits = db_get_credits(referrer_id)
                if referrer_credits >= 3:
                    # Notify referrer about auto-conversion
                    bot.send_message(referrer_id,
                        f"🎉 *3 Credits Earned!*\n\n"
                        f"🎁 Tap Referral button to convert 3 credits to 1 day!\n\n"
                        f"Current Credits: `{referrer_credits}`",
                        parse_mode="Markdown")
                else:
                    # Notify referrer of new credit
                    bot.send_message(referrer_id,
                        f"🎉 *New Referral!*\n\n"
                        f"User `{uid}` joined via your referral link!\n"
                        f"Credits: +1 (Total: `{referrer_credits}`)\n\n"
                        f"Tap 🎁 Referral to check stats.",
                        parse_mode="Markdown")
        except (ValueError, IndexError):
            pass

    # ── Check required channels ────────────────────────────────
    all_joined, missing = check_user_in_channels(uid)
    if not all_joined:
        kb = kb_required_channels(missing)
        msg = "```\n╔══════════════════════════════════╗\n"
        msg += "║   📢  JOIN REQUIRED CHANNELS      ║\n"
        msg += "╠══════════════════════════════════╣\n"
        msg += "║  Bot use karne ke liye ye        ║\n"
        msg += "║  channels join zaroori hain:     ║\n"
        msg += "╚══════════════════════════════════╝\n```\n\n"
        msg += "_Sabhi channels join kar ke ✅ button dabayein._"
        bot.send_message(m.chat.id, msg, reply_markup=kb, parse_mode="Markdown")
        return

    # ── Access denied ──────────────────────────────────────────
    if not _has_access(uid):
        trial_on   = db_get_setting("free_trial", "off") == "on"
        trial_hrs  = int(db_get_setting("free_trial_hours", "24"))

        kb_deny = types.InlineKeyboardMarkup(row_width=1)
        kb_deny.add(types.InlineKeyboardButton(
            "📨 Ask Admin for Permission", callback_data="req:access"))
        if trial_on:
            kb_deny.add(types.InlineKeyboardButton(
                f"🆓 Start Free Trial ({trial_hrs}h)", callback_data="req:trial"))

        bot.send_message(m.chat.id,
            "```\n"
            "╔══════════════════════════════╗\n"
            "║       🔐  ACCESS DENIED       ║\n"
            "╠══════════════════════════════╣\n"
            f"║  Your ID: {str(uid):<20} ║\n"
            "╚══════════════════════════════╝\n"
            "```\n"
            "_You need admin approval to use this bot._",
            parse_mode="Markdown", reply_markup=kb_deny)
        return

    # ── Approved user / admin ───────────────────────────────────
    txt, kb = kb_scripts(0)
    bot.send_message(m.chat.id, txt, reply_markup=kb, parse_mode="Markdown")
    
    # ── Show referral system info ──────────────────────────────
    reflink = get_referral_link(uid)
    credits = db_get_credits(uid)
    
    ref_info = (
        f"🎁 *REFERRAL SYSTEM*\n\n"
        f"Apne jo access paaya, isse aur badhao!\n\n"
        f"📊 *Your Status:*\n"
        f"• Credits: `{credits}/3`\n"
        f"• Total Referred: `{db_get_total_referred(uid)}`\n\n"
        f"💡 *How It Works:*\n"
        f"1. Apni referral link share karo\n"
        f"2. Har naya user = 1 Credit\n"
        f"3. 3 Credits = 1 Day Extra\n\n"
        f"🔗 **Your Link:**\n"
        f"`{reflink}`\n\n"
        f"_Referral button dabao full details ke liye!_"
    )
    
    kb_ref = types.InlineKeyboardMarkup()
    kb_ref.add(types.InlineKeyboardButton("🎁 Referral System", callback_data="ref:menu"))
    kb_ref.add(types.InlineKeyboardButton("✖️ Close", callback_data="noop"))
    
    bot.send_message(m.chat.id, ref_info, reply_markup=kb_ref, parse_mode="Markdown")

    # ── Check and award badges ─────────────────────────────────
    new_badges = db_check_and_award_badges(uid)
    if new_badges:
        badge_msg = f"🎖️ *New Badge Unlocked!*\n\n"
        for badge in new_badges:
            badge_msg += f"• {badge}\n"
        badge_msg += f"\n_View all your badges in 🏆 Leaderboard!_"
        
        kb_badge = types.InlineKeyboardMarkup()
        kb_badge.add(types.InlineKeyboardButton("🏆 View Leaderboard", callback_data="lb:menu"))
        kb_badge.add(types.InlineKeyboardButton("✖️ Close", callback_data="noop"))
        bot.send_message(m.chat.id, badge_msg, reply_markup=kb_badge, parse_mode="Markdown")

    # setup venv in background if first time
    if not _user_venv_exists(uid):
        def _setup():
            msg = bot.send_message(uid,
                f"⚙️ *Setting up your environment...*\n"
                f"📦 Installing {len(USER_DEFAULT_PACKAGES)} packages.\n"
                f"_This happens once and saves permanently._",
                parse_mode="Markdown")
            def _notify(text):
                try:
                    bot.edit_message_text(text, uid, msg.message_id, parse_mode="Markdown")
                except Exception:
                    try: bot.send_message(uid, text, parse_mode="Markdown")
                    except Exception: pass
            _create_user_venv(uid, notify_fn=_notify)
        threading.Thread(target=_setup, daemon=True).start()

@bot.message_handler(commands=["scripts"])
def cmd_scripts(m: types.Message):
    db_upsert_user(m.from_user.id, m.from_user.username, m.from_user.first_name)
    txt, kb = kb_scripts(0)
    bot.send_message(m.chat.id, txt, reply_markup=kb, parse_mode="Markdown")

@bot.message_handler(commands=["stop"])
def cmd_stop(m: types.Message):
    uid = m.from_user.id
    _sm.stop(uid)
    txt, kb = kb_scripts(0)
    bot.send_message(m.chat.id, "⏹ Stopped!", reply_markup=kb, parse_mode="Markdown")

@bot.message_handler(commands=["restart"])
def cmd_restart(m: types.Message):
    uid  = m.from_user.id
    sess = _sm.get(uid)
    if not sess:
        bot.send_message(m.chat.id, "No active session."); return
    sid   = sess.script_id
    spath = SCRIPTS_DIR / db_get_script(sid)["filename"]
    _sm.stop(uid)
    _sm.create(uid, sid, spath, _send, _send_prompt, _on_finish)
    bot.send_message(m.chat.id, "🔄 Restarted.", reply_markup=kb_session_ctrl())

@bot.message_handler(commands=["admin"])
def cmd_admin(m: types.Message):
    if not _is_admin(m.from_user.id):
        bot.send_message(m.chat.id, "⛔ Access denied."); return
    txt, kb = kb_admin_menu()
    bot.send_message(m.chat.id, txt, reply_markup=kb, parse_mode="Markdown")

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SECTION 15 — DOCUMENT UPLOAD (admin only)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


@bot.message_handler(commands=["approve"])
@bot.message_handler(commands=["approve"])
def cmd_approve(m: types.Message):
    """Admin only: /approve USER_ID DURATION"""
    uid = m.from_user.id
    
    # Check if admin
    if uid not in ADMIN_IDS:
        bot.send_message(m.chat.id, "❌ Admin only command")
        return
    
    parts = m.text.strip().split()
    if len(parts) < 3:
        bot.send_message(m.chat.id, 
            "Usage: /approve USER_ID DURATION\n\n"
            "Example: /approve 123456789 1d\n\n"
            "Durations: 1h, 1d, 1w, 1m, life")
        return
    
    try:
        target_uid = int(parts[1])
    except ValueError:
        bot.send_message(m.chat.id, "Invalid user ID")
        return
    
    duration = parts[2].lower()
    dur_map = {"1h": 3600, "1d": 86400, "1w": 604800, "1m": 2592000, "life": 0}
    dur_label = {"1h":"1 Hour", "1d":"1 Day", "1w":"1 Week", "1m":"1 Month", "life":"Lifetime"}
    
    if duration not in dur_map:
        bot.send_message(m.chat.id, f"Invalid duration: {duration}")
        return
    
    # Calculate expiry
    secs = dur_map[duration]
    expires = time.time() + secs if secs else 0
    
    # Approve user
    db_approve_user(target_uid, uid, plan=duration, expires_at=expires)
    
    import datetime
    exp_txt = ""
    if expires:
        exp_str = datetime.datetime.fromtimestamp(expires).strftime("%d %b %H:%M")
        exp_txt = f" - Expires: {exp_str}"
    
    # Notify admin
    bot.send_message(m.chat.id, 
        f"✅ User {target_uid} approved!\n"
        f"Plan: {dur_label[duration]}{exp_txt}")
    
    # Notify user
    try:
        bot.send_message(target_uid,
            f"✅ Access Granted!\n"
            f"Plan: {dur_label[duration]}{exp_txt}\n\n"
            f"Send /start to begin")
    except:
        pass

@bot.message_handler(commands=["unapprove"])
@bot.message_handler(commands=["unapprove"])
def cmd_unapprove(m: types.Message):
    """Admin only: /unapprove USER_ID"""
    uid = m.from_user.id
    
    if uid not in ADMIN_IDS:
        bot.send_message(m.chat.id, "❌ Admin only command")
        return
    
    parts = m.text.strip().split()
    if len(parts) < 2:
        bot.send_message(m.chat.id, "Usage: /unapprove USER_ID")
        return
    
    try:
        target_uid = int(parts[1])
    except ValueError:
        bot.send_message(m.chat.id, "Invalid user ID")
        return
    
    db_unapprove_user(target_uid)
    bot.send_message(m.chat.id, f"❌ User {target_uid} access revoked!")
    
    try:
        bot.send_message(target_uid, "❌ Your access has been revoked.")
    except:
        pass


@bot.message_handler(commands=["pip"])
def cmd_pip(m: types.Message):
    """User installs a package into their personal venv: /pip requests"""
    uid  = m.from_user.id
    db_upsert_user(uid, m.from_user.username, m.from_user.first_name)
    parts = m.text.strip().split(maxsplit=1)
    if len(parts) < 2:
        bot.send_message(m.chat.id,
            "📦 *How to install a package:*\n`/pip package_name`\n\nExample: `/pip requests`",
            parse_mode="Markdown")
        return

    pkg = parts[1].strip()
    # basic safety — no shell injection
    if any(c in pkg for c in (";","&","|",">","<","`","$","\n")):
        bot.send_message(m.chat.id, "❌ Invalid package name.")
        return

    msg = bot.send_message(m.chat.id,
        f"📦 Installing `{pkg}` into your personal environment…\n_This may take a moment._",
        parse_mode="Markdown")

    def _do_install():
        # ensure user venv exists
        if not _user_venv_exists(uid):
            bot.edit_message_text(
                f"🔧 Setting up your personal environment first…\nThen installing `{pkg}`",
                m.chat.id, msg.message_id, parse_mode="Markdown")
            _create_user_venv(uid)

        ok, result = _user_install_pkg(uid, pkg)
        try:
            bot.edit_message_text(result, m.chat.id, msg.message_id, parse_mode="Markdown")
        except Exception:
            bot.send_message(m.chat.id, result, parse_mode="Markdown")

    threading.Thread(target=_do_install, daemon=True).start()


@bot.message_handler(commands=["mypkgs", "mypackages"])
def cmd_mypkgs(m: types.Message):
    """Show user's installed packages."""
    uid = m.from_user.id
    db_upsert_user(uid, m.from_user.username, m.from_user.first_name)
    if not _user_venv_exists(uid):
        bot.send_message(m.chat.id,
            "📦 You have no personal environment yet.\nUse `/pip package_name` to install something.",
            parse_mode="Markdown")
        return
    pkgs = _user_list_pkgs(uid)
    if not pkgs:
        bot.send_message(m.chat.id, "📦 No packages installed yet.")
        return
    text = "📦 *Your installed packages:*\n\n```\n" + "\n".join(pkgs[:60]) + "\n```"
    if len(pkgs) > 60:
        text += f"\n_...and {len(pkgs)-60} more_"
    bot.send_message(m.chat.id, text, parse_mode="Markdown")


@bot.message_handler(commands=["resetenv"])
def cmd_resetenv(m: types.Message):
    """Reset user's personal venv (delete and recreate)."""
    uid = m.from_user.id
    db_upsert_user(uid, m.from_user.username, m.from_user.first_name)
    uv_dir = USER_VENVS_DIR / str(uid)
    if uv_dir.exists():
        import shutil
        shutil.rmtree(uv_dir, ignore_errors=True)
    bot.send_message(m.chat.id,
        "🗑 Your personal environment has been reset.\nUse `/pip package_name` to reinstall packages.",
        parse_mode="Markdown")


@bot.message_handler(content_types=["document"])
def handle_doc(m: types.Message):
    uid = m.from_user.id
    # Any approved user (or admin) can now upload scripts
    if not _has_access(uid):
        bot.send_message(m.chat.id, "🔐 Access denied. Send /start to request access.")
        return
    if not doc.file_name.endswith(".py"):
        bot.send_message(m.chat.id, "❌ Only .py files accepted."); return

    # Start upload wizard
    _upload_wiz[uid] = {"step":"name", "filename":doc.file_name, "file_id":doc.file_id}
    bot.send_message(m.chat.id,
        f"📄 Got `{doc.file_name}`\n\nEnter a *display name* for this script:",
        parse_mode="Markdown")

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SECTION 16 — TEXT MESSAGE ROUTER
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

@bot.message_handler(content_types=["text"])
def handle_text(m: types.Message):
    uid  = m.from_user.id
    text = m.text or ""
    db_upsert_user(uid, m.from_user.username, m.from_user.first_name)
    if not _has_access(uid) and not _is_admin(uid):
        bot.send_message(m.chat.id, "🔐 Access denied. Send /start to request access.")
        return

    # ── broadcast wizard ──
    if uid in _broadcast_q:
        _broadcast_q.discard(uid)
        _do_broadcast(uid, text)
        return

    # ── add channel wizard ──
    if uid in _add_ch_wizard and _is_admin(uid):
        step = _add_ch_wizard[uid].get('step', 0)
        
        if step == 0:
            # Get channel ID/username
            ch_id = text.strip()
            if not ch_id:
                bot.send_message(m.chat.id, "❌ Channel ID nahi diya.")
                return
            _add_ch_wizard[uid] = {'ch_id': ch_id, 'step': 1}
            bot.send_message(m.chat.id,
                "📝 *Channel Name*\n\n"
                "Is channel ka name kya hai? (e.g., 'My Awesome Channel'):\n\n"
                "_Ye naam users ko dikhayega._",
                parse_mode="Markdown")
            return
        
        elif step == 1:
            # Get channel name
            ch_name = text.strip()
            _add_ch_wizard[uid]['ch_name'] = ch_name
            _add_ch_wizard[uid]['step'] = 2
            bot.send_message(m.chat.id,
                "🔗 *Channel Link*\n\n"
                "Channel ka link send karo (e.g., `https://t.me/mychannel`):\n\n"
                "_Users isko click karke channel join kar sakte hain._",
                parse_mode="Markdown")
            return
        
        elif step == 2:
            # Get channel link
            ch_link = text.strip()
            wizard_data = _add_ch_wizard.pop(uid)
            
            ch_id = wizard_data['ch_id']
            ch_name = wizard_data['ch_name']
            
            try:
                db_add_required_channel(ch_id, ch_name, ch_link, uid)
                bot.send_message(m.chat.id,
                    f"✅ *Channel Added!*\n\n"
                    f"ID: `{ch_id}`\n"
                    f"Name: {ch_name}\n\n"
                    f"Ab se naye users ko ye channel join karna zaroori hoga.",
                    parse_mode="Markdown")
            except Exception as e:
                bot.send_message(m.chat.id, f"❌ Error: {str(e)[:100]}")
            return

    # ── global pip wizard (admin only) ──
    if uid in _global_pip_wiz and _is_admin(uid):
        _global_pip_wiz.discard(uid)
        pkg = text.strip()
        bad_chars = set(";|>&<`$")
        if any(c in bad_chars for c in pkg) or not pkg or " " in pkg:
            bot.send_message(m.chat.id, "❌ Invalid package name.", parse_mode="Markdown")
            return

        # get all users who have a venv
        # Sirf approved users jo ab bhi valid hain (expired nahi)
        all_users = db_approved_list()
        users_with_venv = all_users   # install venv bhi nahi hai to _do_global_pip bana dega
        total = len(users_with_venv)

        if total == 0:
            bot.send_message(m.chat.id,
                "⚠️ Abhi koi bhi approved user nahi hai.",
                parse_mode="Markdown")
            return

        status_msg = bot.send_message(m.chat.id,
            f"📦 *Global Install Started*\n\nPackage: `{pkg}`\nUsers: `{total}`\n\n⏳ Installing... 0/{total}",
            parse_mode="Markdown")

        def _do_global_pip(pkg=pkg, users=users_with_venv,
                           total=total, status_msg=status_msg,
                           admin_cid=m.chat.id, admin_uid=uid):
            success = failed = skipped = 0
            failed_list = []

            for i, u in enumerate(users, 1):
                try:
                    # Agar venv nahi hai to pehle bana do
                    if not _user_venv_exists(u["user_id"]):
                        _create_user_venv(u["user_id"])
                    upy = _user_venv_py(u["user_id"])
                    if not upy.exists():
                        skipped += 1
                        continue
                    r = subprocess.run(
                        [str(upy), "-m", "pip", "install", pkg, "-q",
                         "--break-system-packages", "--exists-action", "i"],
                        capture_output=True, text=True, timeout=120
                    )
                    if r.returncode == 0:
                        success += 1
                    else:
                        failed += 1
                        failed_list.append(str(u["user_id"]))
                except Exception as ex:
                    failed += 1
                    failed_list.append(str(u["user_id"]))
                    log.warning("global pip fail uid=%s pkg=%s: %s", u["user_id"], pkg, ex)

                # Progress update every 5 users
                if i % 5 == 0 or i == total:
                    try:
                        prog_txt = (
                            "📦 *Global Install in Progress*\n\n"
                            "Package: `" + pkg + "`\n"
                            "Progress: `" + str(i) + "/" + str(total) + "`\n"
                            "✅ Success: `" + str(success) + "`  "
                            "❌ Failed: `" + str(failed) + "`"
                        )
                        bot.edit_message_text(
                            prog_txt, admin_cid, status_msg.message_id,
                            parse_mode="Markdown")
                    except Exception:
                        pass
                time.sleep(0.1)

            # Final result
            fail_txt = ""
            if failed_list:
                shown = ", ".join(failed_list[:10])
                fail_txt = "\n\nFailed UIDs: `" + shown + "`"
                if len(failed_list) > 10:
                    fail_txt += " _...+" + str(len(failed_list)-10) + " more_"

            final_txt = (
                "📦 *Global Install Complete!*\n\n"
                "Package: `" + pkg + "`\n"
                "Total users: `" + str(total) + "`\n"
                "✅ Installed: `" + str(success) + "`\n"
                "❌ Failed: `" + str(failed) + "`\n"
                "⏭ Skipped: `" + str(skipped) + "`"
                + fail_txt
            )
            try:
                bot.edit_message_text(
                    final_txt, admin_cid, status_msg.message_id,
                    parse_mode="Markdown")
            except Exception:
                bot.send_message(admin_cid, final_txt, parse_mode="Markdown")

                threading.Thread(target=_do_global_pip, daemon=True).start()
        return

    # ── pip install wizard ──
    if uid in _pip_wiz:
        _pip_wiz.discard(uid)
        pkg = text.strip()
        # basic safety check — no shell injection
        bad_chars = set(";|>&<`$")
        if any(c in bad_chars for c in pkg) or not pkg or " " in pkg:
            bot.send_message(m.chat.id, "❌ Invalid package name. Send only the package name, e.g. `requests`",
                             parse_mode="Markdown")
            return
        wait_msg = bot.send_message(m.chat.id,
            "📦 *Installing* `" + pkg + "` *into your environment...*\n_Please wait._",
            parse_mode="Markdown")
        def _do_pip(uid=uid, pkg=pkg, wait_msg=wait_msg, chat_id=m.chat.id):
            if not _user_venv_exists(uid):
                try:
                    bot.edit_message_text(
                        "🔧 Setting up your environment first...\nThen installing `" + pkg + "`",
                        chat_id, wait_msg.message_id, parse_mode="Markdown")
                except Exception:
                    pass
                _create_user_venv(uid)
            ok, result = _user_install_pkg(uid, pkg)
            icon = "✅" if ok else "❌"
            done_lines = [
                "```",
                "╔══════════════════════════════╗",
                "║   " + icon + "  INSTALL RESULT        ║",
                "╠══════════════════════════════╣",
                "║  " + pkg[:28].ljust(28) + " ║",
                "║  " + ("Success ✅" if ok else "Failed  ❌").ljust(28) + " ║",
                "╚══════════════════════════════╝",
                "```",
            ]
            done_text = "\n".join(done_lines)
            try:
                bot.edit_message_text(done_text, chat_id, wait_msg.message_id,
                                      parse_mode="Markdown",
                                      reply_markup=kb_scripts(0)[1])
            except Exception:
                bot.send_message(chat_id, done_text, parse_mode="Markdown",
                                 reply_markup=kb_scripts(0)[1])
        threading.Thread(target=_do_pip, daemon=True).start()
        return

    # ── upload wizard ──
    if uid in _upload_wiz:
        wiz  = _upload_wiz[uid]
        step = wiz["step"]

        if step == "name":
            wiz["name"] = text
            wiz["step"] = "desc"
            bot.send_message(m.chat.id,
                "Enter a *description* (or send `-` to skip):", parse_mode="Markdown")

        elif step == "desc":
            wiz["description"] = "" if text.strip() == "-" else text
            wiz["step"]        = "cat"
            bot.send_message(m.chat.id,
                "Enter a *category* (e.g. Tools) or `-` for General:", parse_mode="Markdown")

        elif step == "cat":
            wiz["category"] = "General" if text.strip() == "-" else text

            # Download and save
            try:
                fi   = bot.get_file(wiz["file_id"])
                data = bot.download_file(fi.file_path)
                filename = wiz["filename"]
                dest     = SCRIPTS_DIR / filename
                # avoid collision
                stem, suf = Path(filename).stem, Path(filename).suffix
                ctr = 1
                while dest.exists():
                    dest = SCRIPTS_DIR / f"{stem}_{ctr}{suf}"
                    ctr += 1
                dest.write_bytes(data)
                db_add_script(_safe_name(wiz.get("name", stem)),
                              dest.name,
                              wiz.get("description",""),
                              wiz.get("category","General"),
                              uid)
                bot.send_message(m.chat.id,
                    f"✅ Script *{wiz.get('name',stem)}* uploaded!", parse_mode="Markdown")
            except Exception as exc:
                log.exception("Upload failed")
                bot.send_message(m.chat.id, f"❌ Upload error: {exc}")
            finally:
                _upload_wiz.pop(uid, None)
        return

    # ── script input passthrough ──
    sess = _sm.get(uid)
    if sess and sess.waiting_input:
        _sm.feed(uid, text)
        bot.send_message(m.chat.id, f"✉️ Sent: `{text}`", parse_mode="Markdown")
        return

    # ── default ──
    if _is_admin(uid):
        txt, kb = kb_admin_menu()
    else:
        txt, kb = kb_scripts(0)
    bot.send_message(m.chat.id, txt, reply_markup=kb, parse_mode="Markdown")

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SECTION 17 — CALLBACK QUERY ROUTER
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

@bot.callback_query_handler(func=lambda c: True)
def handle_cb(call: types.CallbackQuery):
    uid  = call.from_user.id
    data = call.data or ""
    cid  = call.message.chat.id
    mid  = call.message.message_id
    db_upsert_user(uid, call.from_user.username, call.from_user.first_name)
    bot.answer_callback_query(call.id)

    if data == "noop":
        return

    # ── user: page navigation ──
    if data.startswith("pg:"):
        pg = int(data.split(":")[1])
        txt, kb = kb_scripts(pg)
        _edit(cid, mid, txt, kb)
        return

    # ── help guide ──
    if data == "help:guide":
        guide = (
            "```"
            "\n╔══════════════════════════════════╗"
            "\n║        📖  BOT USER GUIDE        ║"
            "\n╠══════════════════════════════════╣"
            "\n║                                  ║"
            "\n║  1. FILE ADD KARNA               ║"
            "\n║  • Seedha .py file bhejo         ║"
            "\n║  • Display name type karo        ║"
            "\n║  • Description add karo (opt)    ║"
            "\n║  • Category chunein (opt)        ║"
            "\n║  • File script menu mein aajaye  ║"
            "\n║                                  ║"
            "\n║  2. SCRIPT RUN KARNA             ║"
            "\n║  • Script ka naam tap karo       ║"
            "\n║  • Live terminal screen dikhega  ║"
            "\n║  • Agar input maange — type karo ║"
            "\n║  • Stop button se band karo      ║"
            "\n║                                  ║"
            "\n║  3. PIP INSTALL KARNA            ║"
            "\n║  • Install Package button tap    ║"
            "\n║  • Package ka naam type karo     ║"
            "\n║  • e.g.  requests                ║"
            "\n║          pandas                  ║"
            "\n║          selenium                ║"
            "\n║  • Aapke venv mein save hoga     ║"
            "\n║  • Permanent rehega              ║"
            "\n║                                  ║"
            "\n║  4. MISSING PIP FIX              ║"
            "\n║  • Script run fail ho to         ║"
            "\n║  • Bot batayega kya missing hai  ║"
            "\n║  • Direct install button milega  ║"
            "\n║                                  ║"
            "\n║  5. HELP & SUPPORT               ║"
            "\n║  • @kaal_helpline_bot pe jao     ║"
            "\n║  • Admin se contact karo         ║"
            "\n║                                  ║"
            "\n╚══════════════════════════════════╝"
            "\n```"
        )
        kb2 = types.InlineKeyboardMarkup()
        kb2.add(
            types.InlineKeyboardButton("📦 Install Package", callback_data="pip:install"),
            types.InlineKeyboardButton("↩️ Back",            callback_data="pg:0")
        )
        kb2.add(types.InlineKeyboardButton("🆘 Help & Support", url="https://t.me/kaal_helpline_bot"))
        bot.send_message(cid, guide, parse_mode="Markdown", reply_markup=kb2)
        bot.answer_callback_query(call.id)
        return

    # ── quick pip install (from missing modules message) ──
    if data.startswith("quickpip:"):
        if not _has_access(uid):
            bot.answer_callback_query(call.id, "🔐 Access denied."); return
        pkg = data[len("quickpip:"):]
        bad = set(";|>&<`$")
        if any(c in bad for c in pkg) or not pkg:
            bot.answer_callback_query(call.id, "❌ Invalid package name."); return
        bot.answer_callback_query(call.id, f"📦 Installing {pkg}...")
        wait_msg = bot.send_message(cid,
            "📦 *Installing* `" + pkg + "` *into your environment...*",
            parse_mode="Markdown")
        def _do_qpip(uid=uid, pkg=pkg, wait_msg=wait_msg, chat_id=cid):
            if not _user_venv_exists(uid):
                _create_user_venv(uid)
            ok, _ = _user_install_pkg(uid, pkg)
            icon = "✅" if ok else "❌"
            result_txt = icon + (" Installed: `" if ok else " Failed: `") + pkg + "`"
            kb_back = types.InlineKeyboardMarkup()
            kb_back.add(types.InlineKeyboardButton("↩️ Back to Scripts", callback_data="pg:0"))
            try:
                bot.edit_message_text(result_txt, chat_id, wait_msg.message_id,
                                      parse_mode="Markdown", reply_markup=kb_back)
            except Exception:
                bot.send_message(chat_id, result_txt,
                                 parse_mode="Markdown", reply_markup=kb_back)
        threading.Thread(target=_do_qpip, daemon=True).start()
        return

    # ── pip install button ──
    if data == "pip:install":
        if not _has_access(uid):
            bot.answer_callback_query(call.id, "🔐 Access denied."); return
        _pip_wiz.add(uid)
        prompt_lines = [
            "```",
            "╔══════════════════════════════╗",
            "║   📦  PACKAGE INSTALLER      ║",
            "╠══════════════════════════════╣",
            "║  Type the pip package name   ║",
            "║                              ║",
            "║  Examples:                   ║",
            "║  requests                    ║",
            "║  pandas                      ║",
            "║  selenium                    ║",
            "╚══════════════════════════════╝",
            "```",
            "_Send the package name now:_",
        ]
        bot.send_message(cid, "\n".join(prompt_lines), parse_mode="Markdown")
        return

    # ── user: run script ──
    if data.startswith("run:"):
        sid = int(data.split(":")[1])
        sc  = db_get_script(sid)
        if not sc or not sc["enabled"]:
            bot.send_message(cid, "❌ Script not available."); return
        spath = SCRIPTS_DIR / sc["filename"]
        if not spath.exists():
            bot.send_message(cid, "❌ Script file missing."); return

        _edit(cid, mid, f"▶️ *{sc['name']}* starting…", kb_session_ctrl())
        _sm.create(uid, sid, spath, _send, _send_prompt, _on_finish)
        return

    # ── user: session controls ──
    if data.startswith("ctrl:"):
        act = data.split(":")[1]
        if act == "stop":
            stopped = _sm.stop(uid)
            txt, kb = kb_scripts(0)
            bot.send_message(cid, "⏹ Script stopped!" if stopped else "No active session.")
            bot.send_message(cid, txt, reply_markup=kb, parse_mode="Markdown")
        elif act == "restart":
            sess = _sm.get(uid)
            if not sess:
                bot.send_message(cid, "No session to restart."); return
            sid   = sess.script_id
            sc    = db_get_script(sid)
            if not sc:
                bot.send_message(cid, "Script not found."); return
            spath = SCRIPTS_DIR / sc["filename"]
            _sm.stop(uid)
            _sm.create(uid, sid, spath, _send, _send_prompt, _on_finish)
            bot.send_message(cid, "🔄 Restarted.", reply_markup=kb_session_ctrl())
        return

    # ── request access (non-admin users) ──
    if data == "req:access":
        name2 = call.from_user.first_name or "User"
        for aid in ADMIN_IDS:
            try:
                kb2 = types.InlineKeyboardMarkup(row_width=2)
                kb2.add(
                    types.InlineKeyboardButton("1 Hour",   callback_data=f"adm:approve:{uid}:1h"),
                    types.InlineKeyboardButton("1 Day",    callback_data=f"adm:approve:{uid}:1d"),
                    types.InlineKeyboardButton("1 Week",   callback_data=f"adm:approve:{uid}:1w"),
                    types.InlineKeyboardButton("1 Month",  callback_data=f"adm:approve:{uid}:1m"),
                    types.InlineKeyboardButton("Lifetime", callback_data=f"adm:approve:{uid}:life"),
                    types.InlineKeyboardButton("❌ Deny",  callback_data=f"adm:deny:{uid}"),
                )
                bot.send_message(aid, f"Access Request from {name2} ({uid})", reply_markup=kb2)
            except:
                pass
        bot.send_message(cid, "✅ Request sent to admin!")
        return

    if data == "req:trial":
        trial_hrs = int(db_get_setting("free_trial_hours", "24"))
        if db_get_approval(uid):
            bot.answer_callback_query(call.id, "Already approved!"); return
        if db_get_setting(f"trial_used_{uid}", "0") == "1":
            bot.send_message(cid, "Trial already used!"); return
        expires = time.time() + (trial_hrs * 3600)
        db_approve_user(uid, 0, plan=f"trial_{trial_hrs}h", expires_at=expires)
        db_set_setting(f"trial_used_{uid}", "1")
        bot.send_message(cid, f"✅ Trial started! {trial_hrs}h access.")
        return

    # ── admin only from here ──
    if not _is_admin(uid):
        bot.send_message(cid, "⛔ Admin only."); return

    if data == "adm:menu":
        txt, kb = kb_admin_menu()
        _edit(cid, mid, txt, kb)

    elif data == "adm:users":
        txt, kb = kb_active_users()
        _edit(cid, mid, txt, kb)

    elif data == "adm:procs":
        txt, kb = kb_procs()
        _edit(cid, mid, txt, kb)

    elif data == "adm:stats":
        st = db_stats()
        txt = (f"📊 *Stats*\n\nUsers: `{st['users']}`\n"
               f"Scripts: `{st['scripts']}`\nActive: `{st['active']}`\n"
               f"Total runs: `{st['total_runs']}`")
        kb  = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("⬅ Menu", callback_data="adm:menu"))
        _edit(cid, mid, txt, kb)

    elif data == "adm:broadcast":
        _broadcast_q.add(uid)
        bot.send_message(cid, "📢 Send the message to broadcast:")

    elif data == "adm:globalpip":
        _global_pip_wiz.add(uid)
        bot.send_message(cid,
            "📦 *Global Package Installer*\n\n"
            "Jo package naam bhejo — vo *har user ke personal venv* mein install ho jaayega.\n\n"
            "_Package name type karo (ek at a time):_\n"
            "Example: `selenium` ya `pandas` ya `httpx`",
            parse_mode="Markdown")

    # ── Access request / free trial (any user) ───────────────────
    if data == "req:access":
        name2 = call.from_user.first_name or "User"
        for aid in ADMIN_IDS:
            try:
                kb2 = types.InlineKeyboardMarkup(row_width=2)
                kb2.add(
                    types.InlineKeyboardButton("1 Hour",   callback_data=f"adm:approve:{uid}:1h"),
                    types.InlineKeyboardButton("1 Day",    callback_data=f"adm:approve:{uid}:1d"),
                    types.InlineKeyboardButton("1 Week",   callback_data=f"adm:approve:{uid}:1w"),
                    types.InlineKeyboardButton("1 Month",  callback_data=f"adm:approve:{uid}:1m"),
                    types.InlineKeyboardButton("Lifetime", callback_data=f"adm:approve:{uid}:life"),
                    types.InlineKeyboardButton("❌ Deny",  callback_data=f"adm:deny:{uid}"),
                )
                bot.send_message(aid,
                    f"🔔 *Access Request*\n\n"
                    f"👤 [{name2}](tg://user?id={uid})\n"
                    f"🆔 `{uid}`\n"
                    f"@{call.from_user.username or 'no username'}\n\n"
                    f"_Choose access duration:_",
                    parse_mode="Markdown", reply_markup=kb2)
            except Exception:
                pass
        bot.answer_callback_query(call.id, "✅ Request sent to admin!")
        bot.send_message(cid, "📩 Your request has been sent to the admin.\n_You will be notified when approved._")
        return

    if data == "req:trial":
        trial_hrs = int(db_get_setting("free_trial_hours", "24"))
        if db_get_approval(uid):
            bot.answer_callback_query(call.id, "You already have access!")
            return
        # check if already used trial
        if db_get_setting(f"trial_used_{uid}", "0") == "1":
            bot.answer_callback_query(call.id, "❌ Trial already used!")
            bot.send_message(cid, "❌ You have already used your free trial.\n_Contact admin for access._")
            return
        # grant trial
        expires = time.time() + (trial_hrs * 3600)
        db_approve_user(uid, 0, plan=f"trial_{trial_hrs}h", expires_at=expires)
        db_set_setting(f"trial_used_{uid}", "1")
        bot.answer_callback_query(call.id, f"✅ {trial_hrs}h free trial started!")
        txt, kb2 = kb_scripts(0)
        bot.send_message(cid,
            f"🎉 *Free Trial Started!*\n\n"
            f"⏰ Duration: *{trial_hrs} hours*\n"
            f"📅 Expires: `{__import__('datetime').datetime.fromtimestamp(expires).strftime('%d %b %Y %H:%M')}`\n\n"
            f"_Enjoy the bot!_",
            parse_mode="Markdown")
        bot.send_message(cid, txt, reply_markup=kb2, parse_mode="Markdown")
        # notify admin
        for aid in ADMIN_IDS:
            try:
                bot.send_message(aid,
                    f"🆓 *Free Trial Started*\n"
                    f"👤 [{call.from_user.first_name}](tg://user?id={uid}) `{uid}`\n"
                    f"⏰ {trial_hrs}h trial",
                    parse_mode="Markdown")
            except Exception:
                pass
        return

    elif data.startswith("adm:approve:"):
        parts    = data.split(":")
        tuid     = int(parts[2])
        duration = parts[3] if len(parts) > 3 else "life"

        # calculate expiry
        dur_map = {
            "1h":   3600,
            "1d":   86400,
            "1w":   604800,
            "1m":   2592000,
            "life": 0,
        }
        dur_label = {"1h":"1 Hour","1d":"1 Day","1w":"1 Week","1m":"1 Month","life":"Lifetime"}
        secs     = dur_map.get(duration, 0)
        expires  = time.time() + secs if secs else 0
        plan     = duration

        db_approve_user(tuid, uid, plan=plan, expires_at=expires)
        db_remove_pending(tuid)
        bot.answer_callback_query(call.id, f"✅ Approved ({dur_label.get(duration,'?')})")

        import datetime
        exp_txt = ""
        if expires:
            exp_txt = f"\n⏰ Expires: `{datetime.datetime.fromtimestamp(expires).strftime('%d %b %Y %H:%M')}`"

        try:
            bot.send_message(tuid,
                f"✅ *Access Granted!*\n\n"
                f"📋 Plan: *{dur_label.get(duration,'Custom')}*{exp_txt}\n\n"
                f"Send /start to begin.",
                parse_mode="Markdown")
        except Exception:
            pass
        try:
            bot.edit_message_reply_markup(cid, mid, reply_markup=None)
        except Exception:
            pass
        bot.send_message(cid,
            f"✅ User `{tuid}` approved — *{dur_label.get(duration,'?')}*",
            parse_mode="Markdown")

    elif data.startswith("adm:unapprove:"):
        tuid = int(data.split(":")[-1])
        db_unapprove_user(tuid)
        bot.send_message(cid, f"❌ User `{tuid}` access revoked.", parse_mode="Markdown")

    elif data.startswith("adm:deny:"):
        tuid = int(data.split(":")[-1])
        try:
            bot.edit_message_reply_markup(cid, mid, reply_markup=None)
        except Exception:
            pass
        try:
            bot.send_message(tuid,
                "❌ *Access Denied*\n\nYour request was not approved.\nTry again later.",
                parse_mode="Markdown")
        except Exception:
            pass
        bot.send_message(cid, f"❌ User `{tuid}` denied.", parse_mode="Markdown")

    elif data == "adm:pending":
        pending = db_get_pending()
        kb2 = types.InlineKeyboardMarkup(row_width=1)
        
        if not pending:
            lines = ["📨 *No Pending Requests*"]
        else:
            lines = ["📨 *Pending Access Requests*", ""]
            for p in pending:
                uid_str = str(p['user_id'])
                uname = p['username'] or 'unknown'
                lines.append(f"• `{uid_str}` (@{uname})")
                kb2.add(types.InlineKeyboardButton(
                    f"✅ Approve {uid_str}", callback_data=f"adm:pend_approve:{uid_str}"))
        
        kb2.add(types.InlineKeyboardButton("⬅ Menu", callback_data="adm:menu"))
        _edit(cid, mid, "\n".join(lines), kb2)

    elif data.startswith("adm:pend_approve:"):
        tuid = int(data.split(":")[-1])
        # Show duration options for pending request
        kb2 = types.InlineKeyboardMarkup(row_width=2)
        kb2.add(
            types.InlineKeyboardButton("1 Hour",   callback_data=f"adm:approve:{tuid}:1h"),
            types.InlineKeyboardButton("1 Day",    callback_data=f"adm:approve:{tuid}:1d"),
            types.InlineKeyboardButton("1 Week",   callback_data=f"adm:approve:{tuid}:1w"),
            types.InlineKeyboardButton("1 Month",  callback_data=f"adm:approve:{tuid}:1m"),
            types.InlineKeyboardButton("Lifetime", callback_data=f"adm:approve:{tuid}:life"),
            types.InlineKeyboardButton("❌ Deny",  callback_data=f"adm:deny:{tuid}"),
        )
        _edit(cid, mid, f"Choose duration for user `{tuid}`:", kb2)

    elif data == "adm:approved":
        import datetime
        approved = db_approved_list()
        kb2 = types.InlineKeyboardMarkup(row_width=1)
        lines = ["👥 *Approved Users*\n"]
        for u in approved:
            exp = u.get("expires_at", 0)
            if exp and exp > 0:
                exp_str = datetime.datetime.fromtimestamp(exp).strftime("%d %b %H:%M")
                plan_str = f"{u.get('plan','?')} (exp: {exp_str})"
            else:
                plan_str = "Lifetime"
            lines.append(f"• `{u['user_id']}` — {plan_str}")
            kb2.add(types.InlineKeyboardButton(
                f"❌ Revoke {u['user_id']}", callback_data=f"adm:unapprove:{u['user_id']}"))

        # Free trial toggle
        trial_on  = db_get_setting("free_trial","off") == "on"
        trial_hrs = db_get_setting("free_trial_hours","24")
        trial_lbl = f"🔴 Free Trial: ON ({trial_hrs}h) — Click to OFF" if trial_on else f"🟢 Free Trial: OFF — Click to ON"
        kb2.add(types.InlineKeyboardButton(trial_lbl, callback_data="adm:trial:toggle"))
        kb2.row(
            types.InlineKeyboardButton("⏰ Set 1h",  callback_data="adm:trial:hrs:1"),
            types.InlineKeyboardButton("⏰ 6h",      callback_data="adm:trial:hrs:6"),
            types.InlineKeyboardButton("⏰ 24h",     callback_data="adm:trial:hrs:24"),
            types.InlineKeyboardButton("⏰ 48h",     callback_data="adm:trial:hrs:48"),
        )
        kb2.add(types.InlineKeyboardButton("⬅ Menu", callback_data="adm:menu"))
        _edit(cid, mid, "\n".join(lines) if approved else "👥 *Approved Users*\n\nNone yet.", kb2)

    elif data == "adm:trial:toggle":
        current = db_get_setting("free_trial","off")
        new_val = "off" if current == "on" else "on"
        db_set_setting("free_trial", new_val)
        bot.answer_callback_query(call.id, f"Free Trial {'ON' if new_val=='on' else 'OFF'}")
        # re-render
        call.data = "adm:approved"
        handle_cb(call)

    elif data.startswith("adm:trial:hrs:"):
        hrs = data.split(":")[-1]
        db_set_setting("free_trial_hours", hrs)
        bot.answer_callback_query(call.id, f"✅ Trial duration set to {hrs}h")
        call.data = "adm:approved"
        handle_cb(call)

    elif data.startswith("adm:kill:"):
        tuid = int(data.split(":")[2])
        _sm.stop(tuid)
        bot.send_message(cid, f"🛑 Killed session uid `{tuid}`.", parse_mode="Markdown")
        txt, kb = kb_active_users()
        _edit(cid, mid, txt, kb)

    elif data == "adm:channels":
        channels = db_get_required_channels()
        kb2 = types.InlineKeyboardMarkup(row_width=1)
        lines = ["📢 *Required Channels*\n"]
        if channels:
            for ch in channels:
                lines.append(f"• `{ch['channel_id']}` — {ch['channel_name'] or 'N/A'}")
                kb2.add(types.InlineKeyboardButton(
                    f"❌ Remove {ch['channel_id']}", callback_data=f"adm:rm_ch:{ch['id']}"))
        else:
            lines.append("_No required channels set._")
        kb2.add(types.InlineKeyboardButton("➕ Add Channel", callback_data="adm:add_ch"))
        kb2.add(types.InlineKeyboardButton("⬅ Menu", callback_data="adm:menu"))
        _edit(cid, mid, "\n".join(lines), kb2)

    elif data == "adm:add_ch":
        _add_ch_wizard.add(uid)
        bot.send_message(cid,
            "📢 *Add Required Channel*\n\n"
            "Channel ID ya username bhejo (e.g., `-1001234567890` ya `@mychannel`):\n\n"
            "_Format:_\n"
            "• Group/Channel ID: `-1001234567890`\n"
            "• Username: `@mychannel`",
            parse_mode="Markdown")

    elif data.startswith("adm:rm_ch:"):
        ch_id = int(data.split(":")[-1])
        with _db() as c:
            r = c.execute("SELECT channel_id FROM required_channels WHERE id=?", (ch_id,)).fetchone()
            if r:
                ch_id_str = r['channel_id']
                db_remove_required_channel(ch_id_str)
                bot.answer_callback_query(call.id, f"✅ Channel removed")
        call.data = "adm:channels"
        handle_cb(call)

    elif data == "ch:verify_join":
        all_joined, missing = check_user_in_channels(uid)
        if all_joined:
            bot.answer_callback_query(call.id, "✅ Sabhi channels verify ho gaye!")
            # Re-show start message
            txt, kb = kb_scripts(0)
            try:
                bot.edit_message_text(txt, cid, mid, reply_markup=kb, parse_mode="Markdown")
            except Exception:
                bot.send_message(cid, txt, reply_markup=kb, parse_mode="Markdown")
        else:
            bot.answer_callback_query(call.id, f"❌ Abhi {len(missing)} channel(s) join karne hain", show_alert=True)

    # ── Referral System ────────────────────────────────────────
    elif data == "ref:menu":
        txt, kb = kb_referral_menu(uid)
        _edit(cid, mid, txt, kb)

    elif data == "ref:list":
        referrals = db_get_referrals(uid)
        kb2 = types.InlineKeyboardMarkup()
        lines = ["📋 *Users You've Referred*\n"]
        if referrals:
            for ref in referrals:
                name = ref['first_name'] or ref['username'] or f"User {ref['referred_user']}"
                referred_at = time.strftime("%d/%m", time.localtime(ref['referred_at']))
                lines.append(f"• {name} (`{ref['referred_user']}`) — {referred_at}")
        else:
            lines.append("_Abhi kisi ko refer nahi kiya._")
        kb2.add(types.InlineKeyboardButton("⬅ Back", callback_data="ref:menu"))
        _edit(cid, mid, "\n".join(lines), kb2)

    elif data == "ref:link":
        link = get_referral_link(uid)
        kb3 = types.InlineKeyboardMarkup()
        kb3.add(types.InlineKeyboardButton("🔗 Open Link", url=link))
        kb3.add(types.InlineKeyboardButton("⬅ Back", callback_data="ref:menu"))
        txt = (
            f"🔗 *Your Referral Link*\n\n"
            f"`{link}`\n\n"
            f"_Is link ko share karo aur earn karo credits!_\n\n"
            f"**Har referral = 1 Credit**\n"
            f"**3 Credits = 1 Day Extension**"
        )
        _edit(cid, mid, txt, kb3)

    elif data == "ref:convert":
        if db_use_credits(uid, 3):
            # Auto-extend user's access by 1 day
            approval = db_get_approval(uid)
            if approval:
                current_expires = approval.get('expires_at', 0)
                if current_expires > 0:
                    new_expires = current_expires + 86400  # +1 day
                else:
                    new_expires = time.time() + 86400  # Lifetime becomes 1 day from now
                db_approve_user(uid, ADMIN_IDS[0] if ADMIN_IDS else uid, 
                               plan="referral_extended", expires_at=new_expires,
                               note="Extended via referral credits")
            
            bot.send_message(uid,
                f"✨ *Success!*\n\n"
                f"3 Credits converted to 1 Day!\n"
                f"Your access extended by 24 hours.",
                parse_mode="Markdown")
            
            # Back to menu
            txt, kb = kb_referral_menu(uid)
            _edit(cid, mid, txt, kb)
        else:
            bot.answer_callback_query(call.id, "❌ Enough credits nahi hain!", show_alert=True)

    # ── Leaderboard System ─────────────────────────────────────
    elif data == "lb:top10":
        leaders = db_get_top_referrers(10)
        txt = "🏆 *TOP 10 REFERRERS*\n\n"
        if leaders:
            for i, leader in enumerate(leaders, 1):
                medal = ["🥇", "🥈", "🥉"]
                prefix = medal[i-1] if i <= 3 else f"{i}."
                # Only show username/first_name, NO user ID
                name = leader.get('first_name') or leader.get('username') or "Anonymous"
                txt += f"{prefix} {name}  •  {leader['referral_count']} referrals\n"
        else:
            txt += "_No referrals yet._"
        
        kb2 = types.InlineKeyboardMarkup()
        kb2.add(types.InlineKeyboardButton("🔄 Refresh", callback_data="lb:top10"))
        kb2.add(types.InlineKeyboardButton("⬅ Back", callback_data="pg:0"))
        _edit(cid, mid, txt, kb2)

    elif data == "lb:menu":
        txt, kb = kb_leaderboard_menu()
        _edit(cid, mid, txt, kb)

    elif data == "lb:ref_all":
        leaders = db_get_top_referrers(10)
        txt = "🏆 *TOP REFERRERS - ALL TIME*\n\n"
        if leaders:
            for i, leader in enumerate(leaders, 1):
                medal = ["🥇", "🥈", "🥉"]
                prefix = medal[i-1] if i <= 3 else f"{i}."
                name = leader.get('first_name') or leader.get('username') or f"User {leader['user_id']}"
                txt += f"{prefix} {name} — {leader['referral_count']} referrals\n"
        else:
            txt += "_No referrals yet._"
        
        kb2 = types.InlineKeyboardMarkup()
        kb2.add(types.InlineKeyboardButton("📅 This Month", callback_data="lb:ref_month"))
        kb2.add(types.InlineKeyboardButton("⬅ Back", callback_data="lb:menu"))
        _edit(cid, mid, txt, kb2)

    elif data == "lb:ref_month":
        leaders = db_get_top_referrers_monthly(10)
        txt = "📅 *TOP REFERRERS - THIS MONTH*\n\n"
        if leaders:
            for i, leader in enumerate(leaders, 1):
                medal = ["🥇", "🥈", "🥉"]
                prefix = medal[i-1] if i <= 3 else f"{i}."
                name = leader.get('first_name') or leader.get('username') or f"User {leader['user_id']}"
                txt += f"{prefix} {name} — {leader['referral_count']} referrals\n"
        else:
            txt += "_No referrals this month yet._"
        
        kb2 = types.InlineKeyboardMarkup()
        kb2.add(types.InlineKeyboardButton("🏆 All Time", callback_data="lb:ref_all"))
        kb2.add(types.InlineKeyboardButton("⬅ Back", callback_data="lb:menu"))
        _edit(cid, mid, txt, kb2)

    elif data == "lb:active_all":
        active = db_get_top_active_users(10)
        txt = "⚡ *MOST ACTIVE USERS - ALL TIME*\n\n"
        if active:
            for i, user in enumerate(active, 1):
                medal = ["🥇", "🥈", "🥉"]
                prefix = medal[i-1] if i <= 3 else f"{i}."
                name = user.get('first_name') or user.get('username') or f"User {user['user_id']}"
                txt += f"{prefix} {name} — {user['total_executions']} scripts run\n"
        else:
            txt += "_No script runs yet._"
        
        kb2 = types.InlineKeyboardMarkup()
        kb2.add(types.InlineKeyboardButton("⬅ Back", callback_data="lb:menu"))
        _edit(cid, mid, txt, kb2)

    elif data == "lb:my_badges":
        badges = db_get_user_badges(uid)
        txt = "🎖️ *YOUR BADGES & ACHIEVEMENTS*\n\n"
        
        if badges:
            txt += "*Earned Badges:*\n"
            for badge in badges:
                txt += f"• {badge}\n"
        else:
            txt += "_No badges earned yet._\n"
        
        txt += "\n*Available Badges:*\n"
        txt += "🚀 First Script — Run your first script\n"
        txt += "⚡ Power User — Run 10 scripts\n"
        txt += "🔥 Script Master — Run 50 scripts\n"
        txt += "🏆 Legend — Run 100 scripts\n"
        txt += "🎁 Referral King — Refer 5 users\n"
        txt += "👑 Referral Emperor — Refer 20 users\n"
        txt += "⏱️ Speed Demon — Average runtime < 1s\n"
        txt += "💯 Perfection — Run 5 scripts with 0 errors\n"
        
        kb2 = types.InlineKeyboardMarkup()
        kb2.add(types.InlineKeyboardButton("⬅ Back", callback_data="lb:menu"))
        _edit(cid, mid, txt, kb2)

    elif data == "lb:my_stats":
        stats = db_get_user_stats(uid)
        badges = db_get_user_badges(uid)
        
        txt = "📊 *YOUR PERSONAL STATS*\n\n"
        txt += f"*Script Execution:*\n"
        txt += f"• Total Runs: `{stats['total_executions']}`\n"
        txt += f"• Unique Scripts: `{stats['scripts_run']}`\n"
        txt += f"• Errors: `{stats['total_errors']}`\n"
        
        if stats['total_executions'] > 0:
            success_rate = ((stats['total_executions'] - stats['total_errors']) / stats['total_executions']) * 100
            txt += f"• Success Rate: `{success_rate:.1f}%`\n"
        
        if stats['avg_runtime'] > 0:
            txt += f"• Avg Runtime: `{stats['avg_runtime']:.2f}s`\n"
        
        txt += f"\n*Referral Stats:*\n"
        total_ref = db_get_total_referred(uid)
        credits = db_get_credits(uid)
        txt += f"• Users Referred: `{total_ref}`\n"
        txt += f"• Current Credits: `{credits}`\n"
        
        txt += f"\n*Achievements:*\n"
        txt += f"• Badges Earned: `{len(badges)}/8`\n"
        
        if badges:
            txt += "\n*Your Badges:*\n"
            for badge in badges:
                txt += f"{badge} "
        
        kb2 = types.InlineKeyboardMarkup()
        kb2.add(types.InlineKeyboardButton("⬅ Back", callback_data="lb:menu"))
        _edit(cid, mid, txt, kb2)

    elif data == "lb:active_month":
        active = db_get_most_active("month")
        txt = format_leaderboard("Most Active Users - This Month", active, "scripts run")
        kb2 = types.InlineKeyboardMarkup()
        kb2.add(types.InlineKeyboardButton("🏆 All Time", callback_data="lb:active_all"))
        kb2.add(types.InlineKeyboardButton("⬅ Back", callback_data="lb:menu"))
        _edit(cid, mid, txt, kb2)

    elif data == "lb:my_badges":
        badges = db_get_user_badges(uid)
        kb2 = types.InlineKeyboardMarkup()
        lines = ["🎖️ *YOUR BADGES*\n"]
        
        if badges:
            for badge in badges:
                lines.append(f"{badge['badge_name']}")
        else:
            lines.append("_Abhi koi badge nahi ho._\n\n"
                        "Scripts run karo aur referrals bhejo badges unlock karne ke liye!")
        
        # Show badge requirements
        lines.append("\n*Badge Requirements:*")
        lines.append("🚀 Script Runner — 1st script run")
        lines.append("⚡ Active User — 10 scripts run")
        lines.append("💪 Power User — 50 scripts run")
        lines.append("🎯 Recruiter — 1st referral")
        lines.append("⭐ Top Referrer — 5 referrals")
        lines.append("👑 Legend — 10 referrals")
        
        kb2.add(types.InlineKeyboardButton("⬅ Back", callback_data="lb:menu"))
        _edit(cid, mid, "\n".join(lines), kb2)

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SECTION 18 — BROADCAST
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def _do_broadcast(admin_uid: int, message: str):
    users = db_all_users()
    sent = failed = 0
    for u in users:
        try:
            bot.send_message(u["user_id"], f"📢 *Broadcast*\n\n{message}",
                             parse_mode="Markdown")
            sent += 1
            time.sleep(0.05)
        except Exception:
            failed += 1
    bot.send_message(admin_uid, f"📢 Done — {sent} sent, {failed} failed.")

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SECTION 19 — PROCESS WATCHDOG (orphan cleanup)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def _watchdog_loop():
    while True:
        time.sleep(30)
        for uid, sess in list(_sm.all().items()):
            if sess.pid is None:
                continue
            try:
                p = psutil.Process(sess.pid)
                if p.status() in (psutil.STATUS_ZOMBIE, psutil.STATUS_DEAD):
                    log.info("Zombie pid=%d uid=%d — cleaning", sess.pid, uid)
                    _sm.stop(uid)
            except psutil.NoSuchProcess:
                _sm.remove(uid)
            except Exception:
                pass

threading.Thread(target=_watchdog_loop, daemon=True).start()

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SECTION 20 — MAIN
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def main():
    if BOT_TOKEN == "YOUR_BOT_TOKEN_HERE":
        print("❌  Set BOT_TOKEN before running!")
        print("    export BOT_TOKEN='your_token'")
        print("    export ADMIN_IDS='your_telegram_id'")
        sys.exit(1)

    if not ADMIN_IDS:
        print("⚠️  ADMIN_IDS not set — nobody can upload scripts.")

    print("=" * 60)
    print(" TeleBot Script Runner  —  Starting up")
    print("=" * 60)

    # Init DB
    db_init()
    log.info("Database ready: %s", DB_PATH)

    # Start venv setup in background
    log.info("Starting venv setup in background thread …")
    vt = threading.Thread(target=_setup_venv, daemon=True)
    vt.start()

    # Notify admins that bot restarted
    def _notify():
        _venv_ready.wait(timeout=10)  # give a moment
        for aid in ADMIN_IDS:
            try:
                bot.send_message(aid,
                    "🤖 *Bot started!*\n\n"
                    "Venv is being prepared in background.\n"
                    "Use /admin to manage scripts.",
                    parse_mode="Markdown")
            except Exception:
                pass
    threading.Thread(target=_notify, daemon=True).start()

    log.info("Bot polling started. Admins: %s", ADMIN_IDS)
    bot.infinity_polling(timeout=30, long_polling_timeout=15, logger_level=None)



# Ensure venv exists when running
if __name__ == "__main__":
    venv_path = Path("bot_venv")
    if not (venv_path / "bin" / "python3").exists():
        print("📦 Setting up virtual environment...")
        subprocess.run([sys.executable, "-m", "venv", str(venv_path)], check=False)
    
    print("✅ Bot starting...")
    print()
    
    main()
