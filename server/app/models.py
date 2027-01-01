from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, JsonValue, model_validator

LOCAL_TIME = timezone(timedelta(hours=8), name="Asia/Shanghai")
Autonomy = Literal["AUTO", "ASK_APPROVAL", "SCHEDULED"]
TaskStatus = Literal["monitoring", "waiting_approval", "scheduled", "completed", "cancelled"]
ActionStatus = Literal["pending", "sent", "acked", "failed"]
ActionType = Literal["SHOW_PLAN_NOTIFICATION", "SET_ALARM", "SHOW_REMINDER", "CALL_SUPER_XIAOAI"]


class EventInput(BaseModel):
    type: Literal["notification", "chat", "share"] = Field(
        default="notification", validation_alias=AliasChoices("type", "event_type")
    )
    source: str = Field(default="", max_length=300, validation_alias=AliasChoices("source", "app", "package_name"))
    title: str = Field(default="", max_length=1000)
    text: str = Field(
        default="", max_length=20000, validation_alias=AliasChoices("text", "content", "body", "message")
    )

    @model_validator(mode="after")
    def require_message(self) -> "EventInput":
        if not (self.title.strip() or self.text.strip()):
            raise ValueError("Provide a title or message text")
        return self


class Option(BaseModel):
    id: str
    mode: str
    description: str
    departure_time: datetime | None = None
    alarm_hour: int | None = Field(default=None, ge=0, le=23)
    alarm_minute: int | None = Field(default=None, ge=0, le=59)


class ChooseInput(BaseModel):
    option_id: str = Field(min_length=1, max_length=100)


class ReplanInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reason: str = Field(default="", max_length=1000)
    delay_minutes: int = Field(default=0, ge=0)
    traffic_delay_minutes: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def require_timing_change(self) -> "ReplanInput":
        if not (self.delay_minutes or self.traffic_delay_minutes):
            raise ValueError("Provide a positive delay_minutes or traffic_delay_minutes")
        return self


class MemoryInput(BaseModel):
    value: JsonValue
    category: str = Field(default="preferences", min_length=1, max_length=100)


class RuleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    autonomy_level: Autonomy | None = None
    enabled: bool | None = None
    description: str | None = Field(default=None, max_length=2000)


class ActionAck(BaseModel):
    status: Literal["acked", "failed"] = "acked"
    result: JsonValue = None


class SocketAck(ActionAck):
    action_id: str = Field(validation_alias=AliasChoices("action_id", "id"))
