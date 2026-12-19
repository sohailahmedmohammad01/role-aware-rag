"""Load the company documents and the roles allowed to read each one."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Document:
    source: str
    title: str
    allowed_roles: frozenset[str]
    text: str

    @property
    def department(self) -> str:
        """The top folder: company, hr, finance or engineering."""
        return self.source.split("/")[0]


def parse_document(raw: str, source: str) -> Document:
    """Read the title and roles from the header between the two '---' lines."""
    parts = raw.split("---\n", 2)
    if len(parts) != 3 or parts[0].strip():
        raise ValueError(f"{source}: missing header")

    header = {}
    for line in parts[1].splitlines():
        key, _, value = line.partition(":")
        header[key.strip()] = value.strip()

    roles = frozenset(r.strip() for r in header.get("allowed_roles", "").split(",") if r.strip())
    # Refuse to load a document without roles, so a missing line can never make it public.
    if not roles:
        raise ValueError(f"{source}: allowed_roles is required")
    if not header.get("title"):
        raise ValueError(f"{source}: title is required")

    return Document(source, header["title"], roles, parts[2].strip())


def load_documents(folder: str | Path) -> list[Document]:
    folder = Path(folder)
    return [
        parse_document(path.read_text(encoding="utf-8"), path.relative_to(folder).as_posix())
        for path in sorted(folder.rglob("*.md"))
    ]
