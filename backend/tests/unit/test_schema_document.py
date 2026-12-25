"""The description of the database for people has to describe the database there is."""

from pathlib import Path

import pytest
from sqlalchemy import Column
from sqlalchemy.dialects import postgresql

from docintel.db.models import Base

DOCUMENT = Path(__file__).parents[3] / "docs" / "database-schema.md"
TABLES = Base.metadata.tables
DIAGRAMS = (
    ("documents", "pages", "records", "line_items", "validation_issues", "corrections"),
    ("jobs", "events", "deleted_files"),
    ("chunks", "meanings"),
    ("reconciliations", "reconciliation_pairs"),
    ("users", "sessions", "api_keys"),
)
SHORT = {"timestamp with time zone": "timestamptz", "double precision": "float8"}


def kind(column: Column) -> str:
    """What PostgreSQL calls it, without the lengths and decimals that Mermaid has no room for."""
    name = column.type.compile(dialect=postgresql.dialect()).lower()
    if not name.startswith("vector"):
        name = name.partition("(")[0]
    return SHORT.get(name, name)


def diagram(names: tuple[str, ...]) -> str:
    """The tables in the language of Mermaid."""
    lines = ["erDiagram"]
    for name in names:
        for key in sorted(TABLES[name].foreign_key_constraints, key=lambda key: key.column_keys):
            [column], other = key.columns, key.referred_table.name
            if other in names:
                least = "|o" if column.nullable else "||"
                lines.append(f'  {other} {least}--o{{ {name} : "{column.name}"')
    for name in names:
        lines.append(f"  {name} {{")
        for column in TABLES[name].columns:
            keys = [
                key for key, on in (("PK", column.primary_key), ("FK", column.foreign_keys)) if on
            ]
            lines.append(f"    {kind(column)} {column.name} {', '.join(keys)}".rstrip())
        lines.append("  }")
    return "\n".join(lines)


def test_every_table_is_in_one_of_the_diagrams():
    assert sorted(name for names in DIAGRAMS for name in names) == sorted(TABLES)


@pytest.mark.parametrize("names", DIAGRAMS, ids=lambda names: names[0])
def test_the_diagrams_show_the_tables_as_they_are(names):
    drawn = f"```mermaid\n{diagram(names)}\n```"
    assert drawn in DOCUMENT.read_text(encoding="utf-8"), f"docs/{DOCUMENT.name} needs:\n{drawn}"
