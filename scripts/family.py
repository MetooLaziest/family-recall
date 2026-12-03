"""One trusted local database per household. CLI output is UTF-8 JSON."""
import argparse
from datetime import datetime, timezone
import json
import os
import sqlite3
import sys
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS person (
    id TEXT PRIMARY KEY NOT NULL, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS link (
    origin TEXT NOT NULL REFERENCES person(id), label TEXT NOT NULL,
    target TEXT NOT NULL REFERENCES person(id), PRIMARY KEY(origin,label,target));
CREATE TABLE IF NOT EXISTS alias (
    label TEXT NOT NULL, target TEXT NOT NULL REFERENCES person(id), PRIMARY KEY(label,target));
CREATE TABLE IF NOT EXISTS fact (
    owner TEXT NOT NULL REFERENCES person(id), subject TEXT NOT NULL REFERENCES person(id),
    topic TEXT NOT NULL, audience TEXT NOT NULL CHECK(audience IN ('private','family')),
    value TEXT NOT NULL, said_at TEXT, PRIMARY KEY(owner,subject,topic,audience));
"""
COMPOUNDS = {"外婆": ("妈妈", "妈妈"), "奶奶": ("爸爸", "妈妈")}


def timestamp(raw):
    if raw == "unknown":
        return None
    if raw == "now":
        moment = datetime.now(timezone.utc)
    else:
        moment = datetime.fromisoformat(raw[:-1] + "+00:00" if raw.endswith("Z") else raw)
        if moment.tzinfo is None:
            raise ValueError("--said-at 需要带时区的时间，或使用 unknown")
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def prepare(db):
    db.executescript(SCHEMA)
    def has_time():
        return any(row[1] == "said_at" for row in db.execute("PRAGMA table_info(fact)"))
    if not has_time():
        # Another process may have completed the upgrade while we waited for the lock.
        db.execute("BEGIN IMMEDIATE")
        if not has_time():
            db.execute("ALTER TABLE fact ADD COLUMN said_at TEXT")
        db.commit()


def matches(db, speaker, label, include_names):
    ids = {r[0] for r in db.execute(
        "SELECT target FROM link WHERE origin=? AND label=?", (speaker, label))}
    if include_names:
        ids.update(r[0] for r in db.execute(
            "SELECT id FROM person WHERE name=? UNION SELECT target FROM alias WHERE label=?",
            (label, label)))
    return ids


def resolve(db, speaker, path):
    if not speaker or not db.execute("SELECT 1 FROM person WHERE id=?", (speaker,)).fetchone():
        return {"status": "need_speaker"}
    current = speaker
    for i, label in enumerate(path):
        if i == 0 and label in ("我", "自己"):
            continue
        ids = matches(db, current, label, i == 0)
        # A confirmed direct form of address takes precedence over a customary chain.
        if not ids and label in COMPOUNDS:
            intermediate = resolve(db, current, ["我", *COMPOUNDS[label]])
            if intermediate["status"] != "ok":
                return intermediate
            ids = {intermediate["id"]}
        if not ids:
            return {"status": "unknown", "from": current, "label": label}
        if len(ids) > 1:
            candidates = [{"id": pid, "name": db.execute(
                "SELECT name FROM person WHERE id=?", (pid,)).fetchone()[0]} for pid in sorted(ids)]
            return {"status": "ambiguous", "from": current, "label": label, "candidates": candidates}
        current = ids.pop()
    name = db.execute("SELECT name FROM person WHERE id=?", (current,)).fetchone()[0]
    return {"status": "ok", "id": current, "name": name}


def demo(db):
    if db.execute("SELECT 1 FROM person LIMIT 1").fetchone():
        raise ValueError("演示需要一份空数据库")
    db.executemany("INSERT INTO person VALUES (?,?)", [
        ("he","小禾"), ("lan","林岚"), ("min","周敏"), ("yuan","陈远"), ("qin","许琴")])
    db.executemany("INSERT INTO link VALUES (?,?,?)", [
        ("he","妈妈","lan"), ("he","爸爸","yuan"), ("lan","妈妈","min"),
        ("yuan","妈妈","qin"), ("yuan","老婆","lan"), ("min","女儿","lan"),
        ("qin","媳妇","lan"), ("he","阿岚","lan"), ("yuan","岚岚","lan"),
        ("min","宝宝","he"), ("min","宝宝","lan")])
    db.executemany("INSERT INTO fact(owner,subject,topic,audience,value) VALUES (?,?,?,?,?)", [
        ("lan","lan","茶","family","茉莉花茶"), ("min","min","茶","family","普洱茶"),
        ("he","lan","礼物","private","小禾打算送妈妈一只茶杯")])
    return {"status":"ok","fixture":"虚构三代家庭"}


def run(db, args):
    cmd = args.command
    if cmd == "demo":
        return demo(db)
    if cmd == "person":
        old = db.execute("SELECT name FROM person WHERE id=?", (args.id,)).fetchone()
        if old and old[0] != args.name:
            raise ValueError("这个 ID 已分配给其他名字，请核实")
        db.execute("INSERT OR IGNORE INTO person VALUES (?,?)", (args.id, args.name))
    elif cmd == "alias":
        db.execute("INSERT OR IGNORE INTO alias VALUES (?,?)", (args.label, args.target))
    elif cmd in ("link", "correct"):
        if cmd == "correct":
            # Removing and adding the replacement happen in the same transaction.
            removed = db.execute("DELETE FROM link WHERE origin=? AND label=? AND target=?",
                                 (args.origin, args.label, args.old))
            if not removed.rowcount:
                raise ValueError("待更正的旧关系不存在")
        db.execute("INSERT OR IGNORE INTO link VALUES (?,?,?)", (args.origin, args.label, args.target))
    elif cmd == "remember":
        changed = db.execute("""INSERT INTO fact(owner,subject,topic,audience,value,said_at)
                      VALUES (?,?,?,?,?,?) ON CONFLICT(owner,subject,topic,audience)
                      DO UPDATE SET value=excluded.value, said_at=excluded.said_at
                      WHERE fact.said_at IS NULL OR excluded.said_at >= fact.said_at""",
                   (args.owner, args.subject, args.topic, args.audience, args.value, timestamp(args.said_at)))
        if not changed.rowcount:
            raise ValueError("该来源已有时间更新的说法，或传入的发言时间未知；保留原记录")
    else:
        result = resolve(db, args.speaker, args.path)
        if cmd == "recall" and result["status"] == "ok":
            # A known speaker is enough for kinship resolution. Private recall also
            # needs a trusted host to identify the sole listener for this turn.
            viewer = os.environ.get("FAMILY_RECALL_VIEWER")
            rows = db.execute("""SELECT owner,person.name,value,said_at FROM fact
                JOIN person ON person.id=fact.owner WHERE subject=? AND topic=?
                AND (audience='family' OR (owner=? AND owner=?))
                ORDER BY said_at DESC, owner, audience""",
                (result["id"], args.topic, viewer, args.speaker))
            result["facts"] = [
                {"source": owner, "source_name": name, "value": value, "said_at": said_at,
                 "perspective": "self_report" if owner == result["id"] else "other_report"}
                for owner, name, value, said_at in rows]
        return result
    return {"status":"ok"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", required=True, type=Path, help="由宿主选择的家庭 SQLite 文件")
    sub = p.add_subparsers(dest="command", required=True)
    for name, fields in {"person":"id name", "alias":"label target", "link":"origin label target",
                         "correct":"origin label old target", "remember":"owner subject topic value",
                         "resolve":"", "recall":"topic", "demo":""}.items():
        parser = sub.add_parser(name)
        for field in fields.split():
            parser.add_argument(field)
        if name in ("resolve", "recall"):
            parser.add_argument("path", nargs="+", help="以当前说话人为起点，每个称呼单列")
            parser.add_argument("--speaker")
        if name == "remember":
            parser.add_argument("--audience", choices=["private","family"], default="private")
            parser.add_argument("--said-at", default="now", help="发言时间：带时区的 ISO 8601、now 或 unknown")
    args = p.parse_args()
    os.umask(0o077)
    db = sqlite3.connect(args.db)
    try:
        db.execute("PRAGMA foreign_keys=ON")
        prepare(db)
        db.execute("BEGIN" if args.command in ("resolve","recall") else "BEGIN IMMEDIATE")
        result = run(db, args)
        db.commit()
    finally:
        db.close()
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (sqlite3.Error, ValueError, OSError) as exc:
        sys.exit(str(exc))
