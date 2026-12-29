from pathlib import Path

from app import db


def parse(path: Path) -> list[tuple[str, str, str]]:
    """Split a section file into (section, title, content) rows, one per ## heading.

    Text before the first ## heading (the # title and the Sources line) is not loaded.
    """
    entries = []
    for block in path.read_text(encoding="utf-8").split("\n## ")[1:]:
        title, _, content = block.partition("\n")
        entries.append((path.stem, title.strip(), content.strip()))
    return entries


rows = [row for path in sorted(Path("knowledge_base").glob("*.md")) for row in parse(path)]
if not rows:
    raise SystemExit("No entries found in knowledge_base/*.md. Run this from the repo root.")

with db.connect() as conn:
    for section, title, content in rows:
        conn.execute(
            """
            insert into knowledge_base (section, title, content) values (%s, %s, %s)
            on conflict (section, title) do update
              set content = excluded.content, updated_at = now()
            """,
            (section, title, content),
        )

    # Make the table match the files: remove entries and sections that no longer exist.
    keep = {(section, title) for section, title, _ in rows}
    existing = conn.execute("select id, section, title from knowledge_base").fetchall()
    for row in existing:
        if (row["section"], row["title"]) not in keep:
            conn.execute("delete from knowledge_base where id = %s", (row["id"],))
            print(f"removed: {row['section']} / {row['title']}")

for section in sorted({section for section, _, _ in rows}):
    print(f"{section}: {sum(1 for row in rows if row[0] == section)} entries")
