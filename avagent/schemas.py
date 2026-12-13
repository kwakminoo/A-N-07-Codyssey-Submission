from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Text = Annotated[str, Field(min_length=1)]
References = Annotated[list[Text], Field(min_length=1)]


class Function(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: Annotated[str, Field(pattern=r"^FN-\d+$")]
    call_id: Text
    name: Text
    req_ids: References
    inputs: list[Text]
    outputs: list[Text]
    evidence_chunks: References = Field(description="Exact retrieved chunk_id strings, including kind prefixes. Must include the requirement_evidence mapping value for EVERY req_id of this function; bare req_ids are invalid.")


class Component(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: Annotated[str, Field(pattern=r"^LC-\d+$")]
    call_id: Text
    name: Text
    function_ids: References
    req_ids: References
    message_ids: list[Text]
    evidence_chunks: References = Field(description="For EVERY req_id of this SOFTWARE component include its requirement_evidence chunk_id (con:/sys:/srs: prefix). Message/sensor/cpu chunks alone NEVER support a requirement citation. Repeat requirement chunks even when grouped functions already cite them.")


class Link(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source: Text = Field(alias="from")
    to: Text
    message_id: Text


class Architecture(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    functions: list[Function]
    components: list[Component]
    links: list[Link]
