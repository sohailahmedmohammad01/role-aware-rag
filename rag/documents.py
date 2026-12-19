"""Load the company documents and the roles allowed to read each one."""

import re
from dataclasses import dataclass
from pathlib import Path

ROLES = ("employee", "hr", "finance", "engineering")
HEADER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)


class UploadError(Exception):
    """A problem the person uploading can fix. The message is shown to them."""


@dataclass(frozen=True)
class Document:
    source: str
    title: str
    allowed_roles: frozenset[str]
    text: str

    @property
    def department(self) -> str:
        """The agent for this document: the top folder, or the only role for an upload."""
        folder = self.source.split("/")[0]
        if folder != "uploads":
            return folder
        only_role = next(iter(self.allowed_roles)) if len(self.allowed_roles) == 1 else "employee"
        return "company" if only_role == "employee" else only_role


def parse_document(raw: str, source: str) -> Document:
    """Read the title and roles from the header between the two '---' lines."""
    match = HEADER.match(raw)
    if not match:
        raise ValueError(f"{source}: missing header")

    header = {}
    for line in match[1].splitlines():
        key, _, value = line.partition(":")
        header[key.strip()] = value.strip()

    roles = frozenset(r.strip() for r in header.get("allowed_roles", "").split(",") if r.strip())
    # Refuse to load a document without roles, so a missing line can never make it public.
    if not roles:
        raise ValueError(f"{source}: allowed_roles is required")
    if not roles <= set(ROLES):
        raise ValueError(f"{source}: unknown role in allowed_roles")
    if not header.get("title"):
        raise ValueError(f"{source}: title is required")

    return Document(source, header["title"], roles, raw[match.end() :].strip())


def load_documents(folder: str | Path, prefix: str = "") -> list[Document]:
    folder = Path(folder)
    return [
        parse_document(path.read_text(encoding="utf-8"), prefix + path.relative_to(folder).as_posix())
        for path in sorted(folder.rglob("*.md"))
    ]
