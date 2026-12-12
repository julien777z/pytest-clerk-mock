from pydantic import BaseModel


class MetadataMergeCase(BaseModel):
    """A Clerk metadata merge case."""

    name: str
    stored: dict[str, object]
    update: dict[str, object]
    expected: dict[str, object]
