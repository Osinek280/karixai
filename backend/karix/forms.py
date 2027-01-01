from pydantic import BaseModel, ConfigDict


class Model(BaseModel):
    """The base of all data sent by the panel."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
