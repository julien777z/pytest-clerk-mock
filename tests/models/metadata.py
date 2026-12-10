from pydantic import BaseModel


class MetadataMergeCase(BaseModel):
    """Stored metadata, a merge update applied to it, and the metadata Clerk keeps."""

    name: str
    stored: dict[str, object]
    update: dict[str, object]
    expected: dict[str, object]
