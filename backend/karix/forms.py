from pydantic import BaseModel, ConfigDict, model_validator


class Model(BaseModel):
    """The base of all data sent by the panel."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def storable(cls, data):
        """Without the characters that the database cannot keep."""
        return _storable(data)


def _storable(value):
    if isinstance(value, str):
        return value.replace("\x00", "").encode("utf-8", "ignore").decode()
    if isinstance(value, list):
        return [_storable(v) for v in value]
    if isinstance(value, dict):
        return {k: _storable(v) for k, v in value.items()}
    return value
