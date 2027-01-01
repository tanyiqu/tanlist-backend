"""Pydantic 请求模型与通用字段校验。"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

USERNAME_RE = re.compile(r"^[a-z0-9_]{3,32}$")
COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def normalize_username(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("用户名格式不正确")
    normalized = value.strip().lower()
    if not USERNAME_RE.fullmatch(normalized):
        raise ValueError("用户名需为 3-32 位小写字母、数字或下划线")
    return normalized


def validate_password(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("密码格式不正确")
    if len(value) < 8 or len(value) > 72:
        raise ValueError("密码长度需为 8-72 个字符")
    return value


def clean_display_name(value: str | None) -> str:
    if not isinstance(value, str):
        raise ValueError("显示名称格式不正确")
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 30:
        raise ValueError("显示名称需为 1-30 个字符")
    return cleaned


def clean_name(value: str, max_len: int, label: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label}格式不正确")
    cleaned = value.strip()
    if not cleaned or len(cleaned) > max_len:
        raise ValueError(f"{label}需为 1-{max_len} 个字符")
    return cleaned


def clean_color(value: str) -> str:
    if not isinstance(value, str) or not COLOR_RE.fullmatch(value):
        raise ValueError("颜色必须是 #RRGGBB 格式")
    return value.upper()


def clean_icon(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("图标格式不正确")
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 16:
        raise ValueError("图标需为 1-16 个字符")
    return cleaned


def parse_utc_datetime(value: object) -> datetime:
    """解析 UTC ISO 8601 时间，返回 naive UTC（毫秒精度）。"""
    if isinstance(value, str):
        try:
            text = value.strip()
            if text.endswith("Z") or text.endswith("z"):
                text = text[:-1] + "+00:00"
            dt = datetime.fromisoformat(text)
        except ValueError as exc:
            raise ValueError("时间格式应为 ISO 8601 UTC") from exc
    elif isinstance(value, datetime):
        dt = value
    else:
        raise ValueError("必须是 UTC 时间")
    if dt.tzinfo is None or dt.utcoffset() != timedelta(0):
        raise ValueError("必须是 UTC 时间")
    utc_dt = dt.astimezone(timezone.utc)
    return utc_dt.replace(tzinfo=None, microsecond=(utc_dt.microsecond // 1000) * 1000)


def clean_tag_ids(values: list[int]) -> list[int]:
    deduped: list[int] = []
    for item in values:
        if not isinstance(item, int) or isinstance(item, bool) or item <= 0:
            raise ValueError("标签 ID 不合法")
        if item not in deduped:
            deduped.append(item)
    if len(deduped) > 10:
        raise ValueError("一个任务最多绑定 10 个标签")
    return deduped


class _BaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- 认证与用户 ----------


class RegisterRequest(_BaseRequest):
    username: str
    password: str
    display_name: str | None = None

    @field_validator("username", mode="before")
    @classmethod
    def _v_username(cls, v: object) -> str:
        if not isinstance(v, str):
            raise ValueError("用户名格式不正确")
        return normalize_username(v)

    @field_validator("password", mode="before")
    @classmethod
    def _v_password(cls, v: object) -> str:
        if not isinstance(v, str):
            raise ValueError("密码格式不正确")
        return validate_password(v)

    @field_validator("display_name", mode="before")
    @classmethod
    def _v_display_name(cls, v: object) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str):
            raise ValueError("显示名称格式不正确")
        return clean_display_name(v)


class LoginRequest(_BaseRequest):
    username: str
    password: str

    @field_validator("username", mode="before")
    @classmethod
    def _v_username(cls, v: object) -> str:
        if not isinstance(v, str):
            raise ValueError("用户名格式不正确")
        return normalize_username(v)

    @field_validator("password", mode="before")
    @classmethod
    def _v_password(cls, v: object) -> str:
        if not isinstance(v, str) or not v:
            raise ValueError("请输入密码")
        return v


class RefreshRequest(_BaseRequest):
    refresh_token: str

    @field_validator("refresh_token", mode="before")
    @classmethod
    def _v_token(cls, v: object) -> str:
        if not isinstance(v, str) or not v:
            raise ValueError("刷新令牌不能为空")
        return v


class LogoutRequest(_BaseRequest):
    refresh_token: str

    @field_validator("refresh_token", mode="before")
    @classmethod
    def _v_token(cls, v: object) -> str:
        if not isinstance(v, str) or not v:
            raise ValueError("刷新令牌不能为空")
        return v


class UserUpdateRequest(_BaseRequest):
    display_name: str

    @field_validator("display_name", mode="before")
    @classmethod
    def _v_display_name(cls, v: object) -> str:
        if not isinstance(v, str):
            raise ValueError("显示名称格式不正确")
        return clean_display_name(v)


class PasswordChangeRequest(_BaseRequest):
    old_password: str
    new_password: str

    @field_validator("old_password", mode="before")
    @classmethod
    def _v_old(cls, v: object) -> str:
        if not isinstance(v, str) or not v:
            raise ValueError("请输入原密码")
        return v

    @field_validator("new_password", mode="before")
    @classmethod
    def _v_new(cls, v: object) -> str:
        if not isinstance(v, str):
            raise ValueError("密码格式不正确")
        return validate_password(v)


# ---------- 清单与标签 ----------


class ListCreateRequest(_BaseRequest):
    name: str
    color: str = "#4C7DF0"
    icon: str = "📋"

    @field_validator("name", mode="before")
    @classmethod
    def _v_name(cls, v: object) -> str:
        if not isinstance(v, str):
            raise ValueError("清单名称格式不正确")
        return clean_name(v, 30, "清单名称")

    @field_validator("color", mode="before")
    @classmethod
    def _v_color(cls, v: object) -> str:
        return clean_color(v)  # type: ignore[arg-type]

    @field_validator("icon", mode="before")
    @classmethod
    def _v_icon(cls, v: object) -> str:
        return clean_icon(v)  # type: ignore[arg-type]


class ListUpdateRequest(_BaseRequest):
    name: str | None = None
    color: str | None = None
    icon: str | None = None

    @field_validator("name", mode="before")
    @classmethod
    def _v_name(cls, v: object) -> str:
        if v is None:
            raise ValueError("清单名称不能为 null")
        if not isinstance(v, str):
            raise ValueError("清单名称格式不正确")
        return clean_name(v, 30, "清单名称")

    @field_validator("color", mode="before")
    @classmethod
    def _v_color(cls, v: object) -> str:
        if v is None:
            raise ValueError("颜色不能为 null")
        return clean_color(v)  # type: ignore[arg-type]

    @field_validator("icon", mode="before")
    @classmethod
    def _v_icon(cls, v: object) -> str:
        if v is None:
            raise ValueError("图标不能为 null")
        return clean_icon(v)  # type: ignore[arg-type]


class TagCreateRequest(_BaseRequest):
    name: str
    color: str = "#4C7DF0"

    @field_validator("name", mode="before")
    @classmethod
    def _v_name(cls, v: object) -> str:
        if not isinstance(v, str):
            raise ValueError("标签名称格式不正确")
        return clean_name(v, 20, "标签名称")

    @field_validator("color", mode="before")
    @classmethod
    def _v_color(cls, v: object) -> str:
        return clean_color(v)  # type: ignore[arg-type]


class TagUpdateRequest(_BaseRequest):
    name: str | None = None
    color: str | None = None

    @field_validator("name", mode="before")
    @classmethod
    def _v_name(cls, v: object) -> str:
        if v is None:
            raise ValueError("标签名称不能为 null")
        if not isinstance(v, str):
            raise ValueError("标签名称格式不正确")
        return clean_name(v, 20, "标签名称")

    @field_validator("color", mode="before")
    @classmethod
    def _v_color(cls, v: object) -> str:
        if v is None:
            raise ValueError("颜色不能为 null")
        return clean_color(v)  # type: ignore[arg-type]


# ---------- 任务与重复规则 ----------


class RecurrenceRuleInput(_BaseRequest):
    version: int = 1
    mode: str
    interval: int
    unit: str
    weekdays: list[int] = Field(default_factory=list)
    anchor_date: str | None = None

    @field_validator("version", mode="before")
    @classmethod
    def _v_version(cls, v: object) -> int:
        if isinstance(v, bool) or not isinstance(v, int) or v != 1:
            raise ValueError("version 必须为 1")
        return v

    @field_validator("mode", mode="before")
    @classmethod
    def _v_mode(cls, v: object) -> str:
        if v not in {"scheduled", "after_completion", "fixed_day"}:
            raise ValueError("重复模式不合法")
        return str(v)

    @field_validator("interval", mode="before")
    @classmethod
    def _v_interval(cls, v: object) -> int:
        if isinstance(v, bool) or not isinstance(v, int) or not (1 <= v <= 365):
            raise ValueError("重复间隔需为 1-365 的整数")
        return v

    @field_validator("unit", mode="before")
    @classmethod
    def _v_unit(cls, v: object) -> str:
        if v not in {"day", "week", "month", "year"}:
            raise ValueError("重复单位不合法")
        return str(v)

    @field_validator("weekdays", mode="before")
    @classmethod
    def _v_weekdays(cls, v: object) -> list[int]:
        if v is None:
            return []
        if not isinstance(v, list):
            raise ValueError("weekdays 必须是数组")
        normalized: list[int] = []
        for item in v:
            if isinstance(item, bool) or not isinstance(item, int) or not (1 <= item <= 7):
                raise ValueError("weekdays 只能包含 1-7 的整数")
            normalized.append(item)
        return sorted(set(normalized))

    @field_validator("anchor_date", mode="before")
    @classmethod
    def _v_anchor(cls, v: object) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str) or len(v) != 10:
            raise ValueError("anchor_date 必须是 YYYY-MM-DD")
        try:
            datetime.strptime(v, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError("anchor_date 必须是 YYYY-MM-DD") from exc
        return v

    @model_validator(mode="after")
    def _v_semantics(self) -> "RecurrenceRuleInput":
        if self.mode == "fixed_day":
            if self.unit != "week":
                raise ValueError("固定日重复的单位只能是周")
            if not self.weekdays:
                raise ValueError("固定日重复至少选择一个星期")
        else:
            if self.weekdays:
                raise ValueError("只有固定日重复可以设置 weekdays")
        if self.mode == "after_completion" and self.anchor_date is not None:
            raise ValueError("完成后重复的 anchor_date 必须为 null")
        return self

    def to_stored(self, anchor_date: str | None) -> dict:
        return {
            "version": 1,
            "mode": self.mode,
            "interval": self.interval,
            "unit": self.unit,
            "weekdays": list(self.weekdays),
            "anchor_date": anchor_date,
        }


def _validate_title(v: object) -> str:
    if not isinstance(v, str):
        raise ValueError("标题格式不正确")
    cleaned = v.strip()
    if not cleaned or len(cleaned) > 200:
        raise ValueError("标题需为 1-200 个字符")
    return cleaned


def _validate_notes(v: object) -> str | None:
    if v is None:
        return None
    if not isinstance(v, str):
        raise ValueError("备注必须是文本")
    if len(v) > 10000:
        raise ValueError("备注最多 10000 个字符")
    if v == "":
        return None
    return v


def _validate_priority(v: object) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not (0 <= v <= 3):
        raise ValueError("优先级只能是 0、1、2、3")
    return v


def _validate_reminder(v: object) -> int | None:
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, int) or not (0 <= v <= 10080):
        raise ValueError("提醒时间需为 0-10080 分钟")
    return v


class TaskCreateRequest(_BaseRequest):
    title: str
    notes: str | None = None
    list_id: int | None = None
    due_at: datetime | None = None
    is_all_day: bool = False
    priority: int = 0
    reminder_minutes_before: int | None = None
    recurrence_rule: RecurrenceRuleInput | None = None
    tag_ids: list[int] = Field(default_factory=list)

    @field_validator("title", mode="before")
    @classmethod
    def _v_title(cls, v: object) -> str:
        return _validate_title(v)

    @field_validator("notes", mode="before")
    @classmethod
    def _v_notes(cls, v: object) -> str | None:
        return _validate_notes(v)

    @field_validator("list_id", mode="before")
    @classmethod
    def _v_list_id(cls, v: object) -> int:
        if v is None:
            raise ValueError("清单 ID 不能为 null")
        if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
            raise ValueError("清单 ID 不合法")
        return v

    @field_validator("due_at", mode="before")
    @classmethod
    def _v_due_at(cls, v: object) -> datetime | None:
        if v is None:
            return None
        return parse_utc_datetime(v)

    @field_validator("is_all_day", mode="before")
    @classmethod
    def _v_is_all_day(cls, v: object) -> bool:
        if not isinstance(v, bool):
            raise ValueError("is_all_day 必须是布尔值")
        return v

    @field_validator("priority", mode="before")
    @classmethod
    def _v_priority(cls, v: object) -> int:
        if v is None:
            raise ValueError("优先级不能为 null")
        return _validate_priority(v)

    @field_validator("reminder_minutes_before", mode="before")
    @classmethod
    def _v_reminder(cls, v: object) -> int | None:
        return _validate_reminder(v)

    @field_validator("tag_ids", mode="before")
    @classmethod
    def _v_tag_ids(cls, v: object) -> list[int]:
        if v is None:
            raise ValueError("tag_ids 不能为 null")
        if not isinstance(v, list):
            raise ValueError("tag_ids 必须是数组")
        return clean_tag_ids(v)


class TaskUpdateRequest(_BaseRequest):
    title: str | None = None
    notes: str | None = None
    list_id: int | None = None
    due_at: datetime | None = None
    is_all_day: bool | None = None
    priority: int | None = None
    reminder_minutes_before: int | None = None
    recurrence_rule: RecurrenceRuleInput | None = None
    tag_ids: list[int] | None = None

    @field_validator("title", mode="before")
    @classmethod
    def _v_title(cls, v: object) -> str:
        if v is None:
            raise ValueError("标题不能为 null")
        return _validate_title(v)

    @field_validator("notes", mode="before")
    @classmethod
    def _v_notes(cls, v: object) -> str | None:
        return _validate_notes(v)

    @field_validator("list_id", mode="before")
    @classmethod
    def _v_list_id(cls, v: object) -> int:
        if v is None:
            raise ValueError("清单 ID 不能为 null")
        if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
            raise ValueError("清单 ID 不合法")
        return v

    @field_validator("due_at", mode="before")
    @classmethod
    def _v_due_at(cls, v: object) -> datetime | None:
        if v is None:
            return None
        return parse_utc_datetime(v)

    @field_validator("is_all_day", mode="before")
    @classmethod
    def _v_is_all_day(cls, v: object) -> bool:
        if v is None:
            raise ValueError("is_all_day 不能为 null")
        if not isinstance(v, bool):
            raise ValueError("is_all_day 必须是布尔值")
        return v

    @field_validator("priority", mode="before")
    @classmethod
    def _v_priority(cls, v: object) -> int:
        if v is None:
            raise ValueError("优先级不能为 null")
        return _validate_priority(v)

    @field_validator("reminder_minutes_before", mode="before")
    @classmethod
    def _v_reminder(cls, v: object) -> int | None:
        return _validate_reminder(v)

    @field_validator("tag_ids", mode="before")
    @classmethod
    def _v_tag_ids(cls, v: object) -> list[int]:
        if v is None:
            raise ValueError("tag_ids 不能为 null")
        if not isinstance(v, list):
            raise ValueError("tag_ids 必须是数组")
        return clean_tag_ids(v)
