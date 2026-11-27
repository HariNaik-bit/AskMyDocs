from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID


class LocalStorage:
    """Persist bytes under server-generated owner and storage identifiers."""

    def __init__(self, root: Path, suffix: str):
        self.root = root.resolve()
        self.suffix = suffix

    def path(self, owner: UUID, item: UUID):
        parent = (self.root / owner.hex).resolve()
        if parent.parent != self.root:
            raise OSError("Invalid storage directory")
        path = parent / f"{item.hex}{self.suffix}"
        if path.is_symlink():
            raise OSError("Invalid storage file")
        return path

    def write(self, owner: UUID, item: UUID, content: bytes):
        path = self.path(owner, item)
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            try:
                file.write(content)
                file.close()
                temporary.replace(path)
            finally:
                file.close()
                temporary.unlink(missing_ok=True)

    def read(self, owner: UUID, item: UUID):
        return self.path(owner, item).read_bytes()

    def delete(self, owner: UUID, item: UUID):
        self.path(owner, item).unlink(missing_ok=True)
