"""FastAPI 请求与响应 Pydantic 模型定义"""

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


CampusCode = Literal["SHAHE", "BENBU"]
EnergyMode = Literal["STUDY", "ERRAND", "RECOVERY"]
WaitLevel = Literal["FREE", "MODERATE", "CROWDED"]
ABGroup = Literal["TREATMENT", "CONTROL"]


class WxLoginRequest(BaseModel):
    code: str = Field(default="demo_student_001", description="微信登录 code 或测试学号标识")
    campus_code: CampusCode = Field(default="SHAHE")
    nickname: str = Field(default="北邮同学")


class UserProfileResponse(BaseModel):
    user_id: str
    nickname: str
    campus_code: CampusCode
    default_dorm_node: str
    ab_group: ABGroup
    walk_speed_factor: float = 1.0
    calendar_token: str
    ics_subscribe_url: str


class UpdateUserRequest(BaseModel):
    campus_code: Optional[CampusCode] = None
    default_dorm_node: Optional[str] = None
    ab_group: Optional[ABGroup] = None  # 允许演示答辩时切换 A/B 视角
    walk_speed_factor: Optional[float] = Field(default=None, ge=0.7, le=1.35)


class ScheduleTextImportRequest(BaseModel):
    user_id: str
    campus_code: CampusCode = "SHAHE"
    raw_text: str = Field(min_length=4, description="WakeUp 课程表 JSON 或逐行中文课表文本")


class DismissTaskRequest(BaseModel):
    user_id: str
    task_id: str
    category: Optional[str] = None


class ResolveConflictRequest(BaseModel):
    user_id: str
    keep_slot_id: int
    drop_slot_ids: list[int]


class ScheduleSlotItem(BaseModel):
    weekday: int = Field(ge=1, le=7)
    course_name: str
    start_time: str  # HH:MM
    end_time: str    # HH:MM
    building_node_id: str
    floor: int = Field(default=1, ge=1, le=15)
    course_intensity: Literal["HIGH", "NORMAL"] = "NORMAL"


class ScheduleImportRequest(BaseModel):
    user_id: str
    campus_code: CampusCode = "SHAHE"
    slots: list[ScheduleSlotItem] = Field(default_factory=list)
    use_demo_preset: bool = False


class GapWindowItem(BaseModel):
    gap_id: str
    label: str
    start_time: str
    end_time: str
    gap_minutes: int
    start_node_id: str
    start_node_name: str
    start_floor: int
    end_node_id: str
    end_node_name: str
    end_floor: int
    suggested_energy_mode: EnergyMode


class RecommendRequest(BaseModel):
    user_id: str
    campus_code: CampusCode = "SHAHE"
    start_node_id: str
    start_floor: int = Field(default=1, ge=1, le=15)
    end_node_id: str
    end_floor: int = Field(default=1, ge=1, le=15)
    gap_minutes: int = Field(ge=5, le=120)
    current_time: Optional[str] = Field(default=None, description="HH:MM，不传则默认当前系统时间")
    energy_mode: EnergyMode = "ERRAND"
    walk_speed_factor: Optional[float] = Field(default=None, ge=0.7, le=1.35)
    exclude_task_ids: list[str] = Field(default_factory=list)
    override_ab_group: Optional[ABGroup] = None


class TimeBreakdown(BaseModel):
    direct_travel_min: float
    total_travel_min: float
    detour_min: float
    wait_min: float
    task_work_min: float
    buffer_min: float
    arrive_early_min: float
    must_leave_in_min: float
    must_leave_at: str


class RecommendCard(BaseModel):
    card_id: str
    is_bundle: bool = False
    task_ids: list[str]
    title: str
    category: str
    poi_id: Optional[str] = None
    poi_name: str
    pickup_code: Optional[str] = None
    cognitive_load: str
    score: float
    detour_badge: str
    time_summary: str
    crowd_badge: str
    crowd_level: WaitLevel
    reason_tags: list[str]
    breakdown: TimeBreakdown


class RecommendResponse(BaseModel):
    ab_group: ABGroup
    campus_code: CampusCode
    context_summary: str
    cards: list[RecommendCard]
    filtered_out_count: int
    compute_ms: float


class CustomTaskRequest(BaseModel):
    user_id: str
    raw_text: str = Field(min_length=1, max_length=120)
    campus_code: CampusCode = "SHAHE"
    target_poi_id: Optional[str] = Field(default=None, description="用户手动绑定的具体到达地点 ID")
    category: Optional[Literal["ERRAND", "STUDY", "LIFE", "RECOVERY"]] = None
    est_duration_min: Optional[int] = Field(default=None, ge=1, le=60)


class ActivateTemplateRequest(BaseModel):
    user_id: str
    template_id: str


class ExecutionStartRequest(BaseModel):
    user_id: str
    task_ids: list[str]
    campus_code: CampusCode = "SHAHE"
    poi_id: Optional[str] = None
    end_node_id: str
    end_floor: int = 1
    gap_minutes: int
    current_time: Optional[str] = None


class ExecutionFinishRequest(BaseModel):
    user_id: str
    task_ids: list[str]
    campus_code: CampusCode = "SHAHE"
    poi_id: Optional[str] = None
    outcome: Literal["COMPLETED", "SUSPENDED_CROWDED", "PAUSED"]
    wait_level: Optional[WaitLevel] = None
    worked_minutes: Optional[int] = None


class CrowdReportRequest(BaseModel):
    campus_code: CampusCode = "SHAHE"
    poi_id: str
    wait_level: WaitLevel
    current_time: Optional[str] = None


class TelemetryEventItem(BaseModel):
    session_id: str
    event_type: str
    payload: dict[str, Any] = Field(default_factory=dict)


class TelemetryBatchRequest(BaseModel):
    user_id: str
    ab_group: ABGroup = "TREATMENT"
    events: list[TelemetryEventItem]
