from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from avagent.schemas import Text

GuardText = Annotated[str, Field(
    pattern=r"^\s*(?:true|false|\{[\s\S]*\})\s*$",
    description="A complete JSON boolean or expression object serialized as one JSON string. Escape every inner double quote; never return only an opening brace.",
    examples=["true", '{"op":"==","args":[{"var":"state"},"PAD"]}'])]
ActionText = Annotated[str, Field(
    pattern=r"^\s*\[[\s\S]*\]\s*$",
    description="A complete JSON action list serialized as one JSON string. Escape inner double quotes. Use [] when there are no actions; never return a partial prefix.",
    examples=["[]", '[{"set":"armed","value":false}]'])]


class Node(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: Text
    kind: Literal["sensor", "processor", "actuator", "radio"]


class Module(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: Text
    node_id: Text
    component_ids: list[Text]


class PhysicalArch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    nodes: list[Node]
    modules: list[Module]


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    message_id: Text
    call_id: Text
    producer_module: Text
    consumer_modules: list[Text]
    period_ms: Annotated[int, Field(ge=0)]


class MessageFlow(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    messages: list[Message]


class DesignProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    physical_arch: PhysicalArch
    message_flow: MessageFlow


class State(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: Text
    terminal: bool
    safety: bool


class Transition(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: Annotated[str, Field(pattern=r"^TR-\d+$")]
    call_id: Text
    source: Text = Field(alias="from")
    to: Text
    event: Text
    guard: GuardText
    action: ActionText
    req_ids: list[Text]
    evidence_chunks: list[Text]
    safety_critical: bool


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: Text
    event: Text
    guard: GuardText
    action: ActionText
    req_ids: list[Text]
    period_ms: Annotated[int, Field(ge=0)] = 0


class StateModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    initial_state: Text
    states: list[State]
    transitions: list[Transition]
    rules: list[Rule] = []
    state_entry_actions: dict[str, ActionText] = {}
    initial_memory: dict = {}
