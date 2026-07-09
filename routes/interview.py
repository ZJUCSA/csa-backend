from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from datetime import datetime, timedelta, timedelta
import json
import random
import csv
import io
import os
from collections import defaultdict
import re 

from models import get_db
from models.recruit import Recruitment
from models.interview import Interview, InterviewTimeSlot
from models.venue import InterviewVenue
from models.admin import Admin
from models.user import User
from misc.auth import get_current_admin
from routes.admin import is_manager
from misc.llm_scheduler import generate_schedule_via_llm, MODEL_PRESETS
from misc.week_calendar import build_display_slot, calendar_weeks_after, format_relative_week_label, to_date

router = APIRouter()


def get_interview_format_label(format_type: str) -> str:
    format_labels = {
        'one_to_one': '一对一',
        'one_to_many': '一对多',
        'many_to_many': '多对多'
    }
    return format_labels.get(format_type, '一对一')


def parse_time_slots(time_slots_json: str) -> List[str]:
    try:
        if not time_slots_json or time_slots_json.strip() == "":
            return []
        
        if isinstance(time_slots_json, str):
            parsed = json.loads(time_slots_json)
            if isinstance(parsed, list):
                return parsed
            else:
                return []
        elif isinstance(time_slots_json, list):
            return time_slots_json
        else:
            return []
    except (json.JSONDecodeError, TypeError, ValueError) as e:
        print(f"Failed to parse interview time slots: {e}, raw data: {time_slots_json}")
        return []


def calculate_slot_date(base_date: str, time_slot: str, week_offset: int = 0) -> datetime:
    try:
        base = datetime.strptime(base_date, "%Y-%m-%d")
        parts = time_slot.split()
        
        if len(parts) < 2:
            raise ValueError(f"时间段格式错误: {time_slot}")
            
        day_name = parts[0]
        time_part = parts[1]
        
        day_mapping = {
            "周一": 0, "周二": 1, "周三": 2, "周四": 3, 
            "周五": 4, "周六": 5, "周日": 6
        }
        
        target_day = day_mapping.get(day_name)
        if target_day is None:
            raise ValueError(f"无效的星期: {day_name}")
        
        current_day = base.weekday()
        
        days_to_add = target_day - current_day
        if days_to_add < 0:
            days_to_add += 7
        
        target_date = base + timedelta(days=days_to_add)
        
        if week_offset > 0:
            target_date = target_date + timedelta(days=week_offset * 7)
        
        if not re.match(r'^\d{1,2}:\d{2}-\d{1,2}:\d{2}$', time_part):
            raise ValueError(f"时间格式错误: {time_part}")
        
        start_time = time_part.split("-")[0]
        
        if not re.match(r'^\d{1,2}:\d{2}$', start_time):
            raise ValueError(f"开始时间格式错误: {start_time}")
        
        datetime_str = f"{target_date.strftime('%Y-%m-%d')} {start_time}:00"
        return datetime.strptime(datetime_str, "%Y-%m-%d %H:%M:%S")
        
    except Exception as e:
        print(f"Failed to calculate interview date: {e}, base date: {base_date}, time slot: {time_slot}")
        return datetime.strptime(base_date, "%Y-%m-%d")


def _persist_schedule_results(
    db: Session,
    schedule_results: List[Dict[str, Any]],
    base_date: str,
    interview_format: str = "one_to_one",
) -> List[Interview]:
    created_schedules = []
    for schedule_info in schedule_results:
        recruit = db.query(Recruitment).filter(Recruitment.uid == schedule_info['uid']).first()
        current_stage = recruit.interview_status if recruit else "first_round"

        existing_schedule = db.query(Interview).filter(
            Interview.uid == schedule_info['uid'],
            Interview.stage == current_stage,
        ).first()
        if existing_schedule:
            print(f"Skipping existing schedule: {schedule_info['uid']} ({current_stage})")
            continue

        slot_parts = schedule_info['time_slot'].split('_week_')
        if len(slot_parts) != 2:
            print(f"Error: Invalid time_slot format: {schedule_info['time_slot']}")
            continue

        original_slot = slot_parts[0]
        week_num = int(slot_parts[1])
        slot_name_parts = original_slot.split(' ')
        if len(slot_name_parts) != 2:
            print(f"Error: Invalid original_slot format: {original_slot}")
            continue

        day_name = slot_name_parts[0]
        time_range = slot_name_parts[1]
        time_parts = time_range.split('-')
        if len(time_parts) != 2:
            print(f"Error: Invalid time_range format: {time_range}")
            continue

        start_time, end_time = time_parts
        time_slot = get_or_create_time_slot(db, original_slot, day_name, start_time, end_time, week_num)

        new_schedule = Interview(
            uid=schedule_info['uid'],
            stage=current_stage,
            interview_date=schedule_info['interview_date'],
            interview_format=interview_format,
            interview_duration=40,
            location=schedule_info['venue'],
            notes=f"大模型排班 - {schedule_info['time_slot']} - 第{schedule_info['candidate_index']}位",
            status="scheduled",
            notification_sent=False,
            time_slot_id=time_slot.id,
            is_pinned=False,
        )

        db.add(new_schedule)
        created_schedules.append(new_schedule)
        time_slot.current_count += 1

        if recruit:
            recruit.interview_status = current_stage
            recruit.interview_completed = False

    return created_schedules


class InterviewSchedule(BaseModel):
    uid: str
    stage: str = Field(..., pattern="^(screening|first_round|second_round)$")
    interview_date: datetime
    interview_format: str = Field("one_to_one", pattern="^(one_to_one|one_to_many|many_to_many)$")
    interview_duration: int = 40  
    location: Optional[str] = None
    notes: Optional[str] = None
    status: str = Field("scheduled", pattern="^(scheduled|completed|cancelled)$")
    notification_sent: bool = False
    is_pinned: bool = True


class InterviewScheduleUpdate(BaseModel):
    interview_date: Optional[datetime] = None
    interview_format: Optional[str] = Field(None, pattern="^(one_to_one|one_to_many|many_to_many)$")
    interview_duration: Optional[int] = None
    location: Optional[str] = None
    notes: Optional[str] = None
    status: Optional[str] = Field(None, pattern="^(scheduled|completed|cancelled)$")
    notification_sent: Optional[bool] = None
    is_pinned: Optional[bool] = None


class InterviewScheduleResponse(BaseModel):
    id: int
    uid: str
    stage: str
    interview_date: datetime
    interview_format: str
    interview_duration: int
    location: Optional[str]
    notes: Optional[str]
    status: str
    notification_sent: bool
    created_at: datetime
    updated_at: datetime


class AutoScheduleRequest(BaseModel):
    base_date: str
    max_candidates_per_slot: int = 8
    interview_format: str = Field("one_to_one", pattern="^(one_to_one|one_to_many|many_to_many)$")
    selected_venues: List[str] = Field(default_factory=list)
    model_type: str = Field(..., description="模型类型: openai/deepseek/qwen/moonshot/zhipu/custom")
    api_base_url: str = Field(default="", description="OpenAI 兼容 API Base URL")
    api_key: str = Field(..., description="API Key")
    model_name: str = Field(default="", description="模型名称，留空则使用预设默认值")


class AutoScheduleResponse(BaseModel):
    success: bool
    message: str
    total_candidates: int
    scheduled_candidates: int
    unscheduled_candidates: int
    schedule_details: List[Dict[str, Any]]
    venue_assignments: Dict[str, List[str]]
    csv_file_path: Optional[str] = None
    llm_summary: Optional[str] = None
    model_used: Optional[str] = None
    created_count: int = 0
    token_usage: Optional[Dict[str, int]] = None
    format_recommendation: Optional[str] = None
    format_conflict: Optional[Dict[str, Any]] = None
    unscheduled_details: List[Dict[str, str]] = []
    fallback_scheduled_count: int = 0


class BatchRevokeScheduleRequest(BaseModel):
    schedule_ids: List[int] = Field(default_factory=list)


class VenueCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    description: str = ""


class VenueUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = None
    is_active: Optional[bool] = None


def _decrement_time_slot_count(db: Session, time_slot_id: Optional[int]) -> None:
    if not time_slot_id:
        return
    time_slot = db.query(InterviewTimeSlot).filter(InterviewTimeSlot.id == time_slot_id).first()
    if time_slot:
        time_slot.current_count = max(0, (time_slot.current_count or 0) - 1)


def _ensure_default_venues(db: Session) -> None:
    rename_targets = ("紫金港A101", "紫金港 A101", "紫金港A 101")
    for old_name in rename_targets:
        venue = db.query(InterviewVenue).filter(InterviewVenue.name == old_name).first()
        if venue:
            venue.name = "紫金港 - 东A101"
            venue.updated_at = datetime.utcnow()
            updated_interviews = db.query(Interview).filter(Interview.location == old_name).all()
            for interview in updated_interviews:
                interview.location = "紫金港 - 东A101"
            db.commit()

    if db.query(InterviewVenue).count() == 0:
        db.add(InterviewVenue(name="紫金港 - 东A101", description="默认面试场地"))
        db.commit()


@router.get("/llm-model-presets", tags=["interview"])
def get_llm_model_presets():
    return {
        "presets": [
            {
                "id": key,
                "label": value["label"],
                "api_base_url": value["api_base_url"],
                "default_model": value["default_model"],
            }
            for key, value in MODEL_PRESETS.items()
        ]
    }


@router.post("/schedule", tags=["interview"])
def create_interview_schedule(
    schedule_data: InterviewSchedule,
    db: Session = Depends(get_db),
    
):
    
    recruit = db.query(Recruitment).filter(Recruitment.uid == schedule_data.uid).first()
    if not recruit:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Recruitment record not found"
        )
    
    try:
        new_schedule = Interview(**schedule_data.dict())
        
        db.add(new_schedule)
        
        recruit.interview_status = schedule_data.stage
        recruit.interview_completed = False  # 设置为未完成状态
        
        db.commit()
        db.refresh(new_schedule)
        
        return new_schedule
        
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error occurred when creating interview schedule: {e}"
        )


@router.post("/auto-schedule", tags=["interview"])
def auto_schedule_interviews(
    request: AutoScheduleRequest,
    db: Session = Depends(get_db),
):
    try:
        from misc.ai_schedule_service import execute_ai_schedule

        result = execute_ai_schedule(
            db,
            base_date=request.base_date,
            max_candidates_per_slot=request.max_candidates_per_slot,
            interview_format=request.interview_format,
            selected_venues=request.selected_venues,
            model_type=request.model_type,
            api_base_url=request.api_base_url,
            api_key=request.api_key,
            model_name=request.model_name,
            calculate_slot_date_fn=calculate_slot_date,
            persist_schedule_fn=_persist_schedule_results,
            generate_csv_fn=generate_schedule_csv,
        )
        return AutoScheduleResponse(**result)
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        db.rollback()
        print(f"Auto scheduling failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error occurred during auto scheduling: {e}",
        )


@router.get("/schedule-statistics", tags=["interview"])
def get_schedule_statistics(
    db: Session = Depends(get_db),
    
):
    try:
        total_recruits = db.query(Recruitment).count()
        
        recruits_with_slots = db.query(Recruitment).filter(
            Recruitment.interview_time_slots.isnot(None),
            Recruitment.interview_time_slots != ""
        ).count()
        
        scheduled_recruits = db.query(Recruitment).filter(
            Recruitment.interview_status.in_(["screening", "first_round", "second_round"])
        ).count()
        
        unscheduled_recruits = recruits_with_slots - scheduled_recruits
        
        time_slot_stats = {}
        interviews = db.query(Interview).filter(Interview.status == "scheduled").all()
        
        for interview in interviews:
            day_name = interview.interview_date.strftime("%A")
            day_mapping = {
                "Monday": "周一", "Tuesday": "周二", "Wednesday": "周三",
                "Thursday": "周四", "Friday": "周五", "Saturday": "周六", "Sunday": "周日"
            }
            chinese_day = day_mapping.get(day_name, "未知")
            time_part = interview.interview_date.strftime("%H:%M")
            
            time_slot = f"{chinese_day} {time_part}"
            
            if time_slot not in time_slot_stats:
                time_slot_stats[time_slot] = {
                    'count': 0,
                    'venues': set()
                }
            
            time_slot_stats[time_slot]['count'] += 1
            if interview.location:
                time_slot_stats[time_slot]['venues'].add(interview.location)
        
        
        for slot in time_slot_stats:
            time_slot_stats[slot]['venues'] = list(time_slot_stats[slot]['venues'])
        
        return {
            "total_recruits": total_recruits,
            "recruits_with_time_slots": recruits_with_slots,
            "scheduled_recruits": scheduled_recruits,
            "unscheduled_recruits": unscheduled_recruits,
            "time_slot_statistics": time_slot_stats
        }
        
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error occurred when getting schedule statistics: {e}"
        )


@router.get("/interviews/{uid}", tags=["interview"])
def get_interviews_by_uid(
    uid: str,
    db: Session = Depends(get_db),
    
):
    interviews = db.query(Interview).filter(
        Interview.uid == uid
    ).order_by(Interview.stage, Interview.interview_date.desc()).all()
    
    return interviews

@router.get("/schedule", tags=["interview"])
def get_interview_schedules(
    page: int = 1,
    size: int = 100,  # 增加默认分页大小
    uid: Optional[str] = None,
    stage: Optional[str] = None,
    status: Optional[str] = None,
    db: Session = Depends(get_db),
    
):
    
    query = db.query(Interview)
    
    if uid:
        query = query.filter(Interview.uid.like(f"%{uid}%"))
    if stage:
        query = query.filter(Interview.stage == stage)
    if status:
        query = query.filter(Interview.status == status)
    
    total = query.count()
    
    schedules = query.order_by(Interview.interview_date.asc()).offset((page - 1) * size).limit(size).all()
    
    result_list = []
    for schedule in schedules:
        result_list.append({
            "id": schedule.id,
            "uid": schedule.uid,
            "stage": schedule.stage,
            "interview_date": schedule.interview_date,
            "interview_format": schedule.interview_format,
            "interviewer": get_interview_format_label(schedule.interview_format),  # 添加面试官字段
            "interview_duration": schedule.interview_duration,
            "location": schedule.location,
            "notes": schedule.notes,
            "status": schedule.status,
            "notification_sent": schedule.notification_sent,
            "is_pinned": schedule.is_pinned,
            "created_at": schedule.created_at,
            "updated_at": schedule.updated_at
        })
    
    return {
        "schedules": result_list,
        "total": total,
        "page": page,
        "size": size
    }


@router.put("/schedule/{schedule_id}", tags=["interview"])
def update_interview_schedule(
    schedule_id: int,
    schedule_data: InterviewScheduleUpdate,
    db: Session = Depends(get_db),
    
):
    
    schedule = db.query(Interview).filter(Interview.id == schedule_id).first()
    if not schedule:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Interview schedule record not found"
        )
    
    try:
        update_data = schedule_data.dict(exclude_unset=True)
        for field, value in update_data.items():
            setattr(schedule, field, value)
        
        schedule.updated_at = datetime.utcnow()
        
        db.commit()
        db.refresh(schedule)
        
        return schedule
        
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error occurred when updating interview schedule: {e}"
        )


@router.delete("/schedule/{schedule_id}", tags=["interview"])
def delete_interview_schedule(
    schedule_id: int,
    db: Session = Depends(get_db),
    
):
    
    schedule = db.query(Interview).filter(Interview.id == schedule_id).first()
    if not schedule:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Interview schedule record not found"
        )
    
    try:
        _decrement_time_slot_count(db, schedule.time_slot_id)
        db.delete(schedule)
        db.commit()
        
        return {"message": "面试排班删除成功"}
        
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error occurred when deleting interview schedule: {e}"
        )


@router.get("/recruit_time_slots/{uid}", tags=["interview"])
def get_recruit_time_slots(
    uid: str,
    db: Session = Depends(get_db),
):
    
    try:
        recruit = db.query(Recruitment).filter(Recruitment.uid == uid).first()
        if not recruit:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Recruitment record not found"
            )
        
        time_slots = []
        if recruit.interview_time_slots:
            try:
                time_slots = json.loads(recruit.interview_time_slots)
            except json.JSONDecodeError:
                time_slots = []
        
        return {
            "uid": recruit.uid,
            "name": recruit.name,
            "time_slots": time_slots,
            "formatted_slots": format_time_slots(time_slots)
        }
        
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error occurred when getting interview time slot information: {e}"
        )


def format_time_slots(time_slots):
    if not time_slots:
        return []
    
    formatted = []
    for slot_id in time_slots:
        
        if '_' in slot_id:
            day, hour = slot_id.split('_')
            time_str = f"{hour}:00-{int(hour)+1}:00"
            formatted.append(f"{day} {time_str}")
        else:
            formatted.append(slot_id)
    
    return formatted


@router.get("/recruit_info/{uid}", tags=["interview"])
def get_recruit_info(
    uid: str,
    db: Session = Depends(get_db),
):
    
    try:
        recruit = db.query(Recruitment).filter(Recruitment.uid == uid).first()
        if not recruit:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Recruitment record not found"
            )
        
        return {
            "uid": recruit.uid,
            "name": recruit.name,
            "phone": recruit.phone,
            "major_name": recruit.major_name,
            "college_name": recruit.college_name,
            "grade": recruit.grade,
            "degree": recruit.degree,
            "introduction": recruit.introduction,
            "skill": recruit.skill,
            "interview_status": recruit.interview_status,
            "interview_completed": recruit.interview_completed,
            "first_round_passed": recruit.first_round_passed,
            "second_round_passed": recruit.second_round_passed,
            "assigned_department": recruit.assigned_department
        }
        
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error occurred when getting recruit information: {e}"
        )


@router.get("/schedule_stats", tags=["interview"])
def get_schedule_statistics(
    db: Session = Depends(get_db),
):
    
    try:
        screening_count = db.query(Interview).filter(Interview.stage == "screening").count()
        first_round_count = db.query(Interview).filter(Interview.stage == "first_round").count()
        second_round_count = db.query(Interview).filter(Interview.stage == "second_round").count()
        
        scheduled_count = db.query(Interview).filter(Interview.status == "scheduled").count()
        completed_count = db.query(Interview).filter(Interview.status == "completed").count()
        cancelled_count = db.query(Interview).filter(Interview.status == "cancelled").count()
        
        from datetime import date
        today = date.today()
        today_count = db.query(Interview).filter(
            db.func.date(Interview.interview_date) == today
        ).count()
        
        return {
            "stage_counts": {
                "screening": screening_count,
                "first_round": first_round_count,
                "second_round": second_round_count
            },
            "status_counts": {
                "scheduled": scheduled_count,
                "completed": completed_count,
                "cancelled": cancelled_count
            },
            "today_count": today_count
        }
        
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error occurred when getting interview schedule statistics: {e}"
        )


class BatchInterviewUpdate(BaseModel):
    interview_ids: List[int]
    result: str = Field(..., pattern="^(pass|fail|pending|recommended)$")


@router.post("/batch_update_interviews", tags=["interview"])
def batch_update_interviews(
    data: BatchInterviewUpdate,
    db: Session = Depends(get_db),
):
    
    try:
        for interview_id in data.interview_ids:
            interview = db.query(Interview).filter(Interview.id == interview_id).first()
            if interview:
                interview.result = data.result
                interview.updated_at = datetime.utcnow()
        
        db.commit()
        return {"message": f"成功更新 {len(data.interview_ids)} 条面试记录"}
        
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error occurred when batch updating interview records: {e}"
        )


class ScheduleNotification(BaseModel):
    schedule_id: int
    custom_message: Optional[str] = None


@router.post("/send_schedule_notification", tags=["interview"])
def send_schedule_notification(
    notification_data: ScheduleNotification,
    db: Session = Depends(get_db),
):
    
    try:
        schedule = db.query(Interview).filter(Interview.id == notification_data.schedule_id).first()
        if not schedule:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Interview schedule record not found"
            )
        
        recruit = db.query(Recruitment).filter(Recruitment.uid == schedule.uid).first()
        if not recruit:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Recruitment record not found"
            )
        
        stage_labels = {
            "screening": "简历筛选",
            "first_round": "第一轮面试",
            "second_round": "第二轮面试"
        }
        
        stage_label = stage_labels.get(schedule.stage, schedule.stage)
        interview_date = schedule.interview_date.strftime("%Y年%m月%d日 %H:%M")
        
        title = f"ZJUCSA面试通知 - {stage_label}"
        description = f"亲爱的 {recruit.name} 同学！\n\n您的面试已安排如下：\n\n面试阶段：{stage_label}\n面试时间：{interview_date}\n面试形式：{get_interview_format_label(schedule.interview_format)}\n面试时长：{schedule.interview_duration}分钟"
        
        if schedule.location:
            description += f"\n面试地点：{schedule.location}"
        
        if schedule.notes:
            description += f"\n注意事项：{schedule.notes}"
        
        if notification_data.custom_message:
            description += f"\n\n补充说明：{notification_data.custom_message}"
        
        description += "\n\n请准时参加面试，祝您面试顺利！"
        
        from misc.dingtalk import send_dingtalk_message_to_user
        success = send_dingtalk_message_to_user(
            user_id=schedule.uid,
            title=title,
            description=description
        )
        
        if success:
            schedule.notification_sent = True
            schedule.updated_at = datetime.utcnow()
            db.commit()
            return {"message": "面试通知发送成功"}
        else:
            return {"message": "面试通知发送失败"}
            
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error occurred when sending interview notification: {e}"
        )

def generate_schedule_csv(
    schedule_results: List[Dict[str, Any]],
    base_date: str,
    interview_format: str = "one_to_one",
) -> str:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.table import Table, TableStyleInfo

    uploads_dir = "uploads"
    if not os.path.exists(uploads_dir):
        os.makedirs(uploads_dir)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"interview_schedule_{timestamp}.xlsx"
    file_path = os.path.join(uploads_dir, filename)

    headers = [
        '序号', '学号', '姓名', '面试阶段', '面试日期', '面试时间',
        '时间段', '场地', '面试形式', '面试时长(分钟)', '备注',
    ]

    def _schedule_datetime(value):
        if isinstance(value, datetime):
            return value
        try:
            return datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        except (TypeError, ValueError):
            return datetime.min

    sorted_results = sorted(
        schedule_results,
        key=lambda item: _schedule_datetime(item["interview_date"]),
    )

    wb = Workbook()
    ws = wb.active
    ws.title = "面试排班表"
    ws.append(headers)

    header_fill = PatternFill("solid", fgColor="4472C4")
    header_font = Font(bold=True, color="FFFFFF")
    thin_border = Border(
        left=Side(style="thin", color="BFBFBF"),
        right=Side(style="thin", color="BFBFBF"),
        top=Side(style="thin", color="BFBFBF"),
        bottom=Side(style="thin", color="BFBFBF"),
    )

    for col_idx, title in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx, value=title)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = thin_border

    for i, schedule in enumerate(sorted_results, 1):
        interview_date = schedule['interview_date']
        if isinstance(interview_date, datetime):
            date_str = interview_date.strftime('%Y-%m-%d')
            time_str = interview_date.strftime('%H:%M')
        else:
            try:
                dt = datetime.fromisoformat(str(interview_date).replace('Z', '+00:00'))
                date_str = dt.strftime('%Y-%m-%d')
                time_str = dt.strftime('%H:%M')
            except (TypeError, ValueError):
                date_str = str(interview_date)
                time_str = ""

        row_values = [
            i,
            schedule['uid'],
            schedule['name'],
            '一面',
            date_str,
            time_str,
            schedule['display_slot'],
            schedule['venue'],
            get_interview_format_label(interview_format),
            40,
            f"第{schedule['candidate_index']}位，共{schedule['total_in_slot']}人",
        ]
        ws.append(row_values)
        row_idx = ws.max_row
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.border = thin_border
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            if col_idx in (1, 10):
                cell.alignment = Alignment(horizontal="center", vertical="center")

    last_row = max(ws.max_row, 1)
    last_col = get_column_letter(len(headers))
    table_ref = f"A1:{last_col}{last_row}"
    table = Table(displayName="InterviewScheduleTable", ref=table_ref)
    table.tableStyleInfo = TableStyleInfo(
        name="TableStyleMedium2",
        showFirstColumn=False,
        showLastColumn=False,
        showRowStripes=True,
        showColumnStripes=False,
    )
    ws.add_table(table)
    ws.freeze_panes = "A2"

    column_widths = {
        'A': 8, 'B': 14, 'C': 12, 'D': 10, 'E': 14, 'F': 10,
        'G': 28, 'H': 14, 'I': 12, 'J': 14, 'K': 28,
    }
    for col, width in column_widths.items():
        ws.column_dimensions[col].width = width

    wb.save(file_path)
    return file_path


@router.get("/time-slots", tags=["interview"])
def get_interview_time_slots(
    base_date: Optional[str] = None,
    db: Session = Depends(get_db),
    
):
    
    try:
        if base_date:
            from datetime import datetime, timedelta
            
            base_date_obj = datetime.strptime(base_date, "%Y-%m-%d")
            weekdays = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
            
            base_time_slots = [
                { 'day': 1, 'times': ['19:00-20:00', '20:00-21:00', '21:00-22:00'] }, # 周一
                { 'day': 2, 'times': ['19:00-20:00', '20:00-21:00', '21:00-22:00'] }, # 周二
                { 'day': 3, 'times': ['19:00-20:00', '20:00-21:00', '21:00-22:00'] }, # 周三
                { 'day': 4, 'times': ['19:00-20:00', '20:00-21:00', '21:00-22:00'] }, # 周四
                { 'day': 5, 'times': ['19:00-20:00', '20:00-21:00', '21:00-22:00'] }, # 周五
                { 'day': 6, 'times': ['10:00-11:00', '11:00-12:00', '14:00-15:00', '15:00-16:00', '16:00-17:00', '19:00-20:00', '20:00-21:00', '21:00-22:00'] }, # 周六
                { 'day': 0, 'times': ['10:00-11:00', '11:00-12:00', '14:00-15:00', '15:00-16:00', '16:00-17:00', '19:00-20:00', '20:00-21:00', '21:00-22:00'] }  # 周日
            ]
            
            time_slots_list = []
            
            for week in range(2):
                for day_config in base_time_slots:
                    target_day = day_config['day']
                    current_day = base_date_obj.weekday()  
                    days_to_add = target_day - current_day
                    
                    
                    if days_to_add < 0:
                        days_to_add += 7
                    
                    days_to_add += week * 7
                    
                    target_date = base_date_obj + timedelta(days=days_to_add)
                    date_str = target_date.strftime("%m/%d")
                    day_name = weekdays[target_day]
                    week_label = format_relative_week_label(base_date_obj, target_date)
                    
                    for time_range in day_config['times']:
                        slot_name = f"{day_name} {time_range}"
                        start_hour = int(time_range.split('-')[0].split(':')[0])
                        end_hour = int(time_range.split('-')[1].split(':')[0])
                        
                        start_time = target_date.replace(hour=start_hour, minute=0)
                        end_time = target_date.replace(hour=end_hour, minute=0)
                        
                        scheduled_count = db.query(Interview).filter(
                            Interview.interview_date >= start_time,
                            Interview.interview_date < end_time
                        ).count()
                        
                        time_slots_list.append({
                            "id": f"{slot_name}_{week}",
                            "name": f"{day_name} {date_str} {time_range} ({week_label})",
                            "day_of_week": target_day,
                            "start_time": time_range.split('-')[0],
                            "end_time": time_range.split('-')[1],
                            "week_number": week,
                            "venue": "",
                            "current_count": scheduled_count,
                            "max_capacity": 8
                        })
            
            time_slots_list.sort(key=lambda x: x["name"])
            
            return {
                "success": True,
                "time_slots": time_slots_list
            }
        else:
            time_slots = db.query(InterviewTimeSlot).filter(
                InterviewTimeSlot.is_active == True,
                InterviewTimeSlot.current_count > 0
            ).all()
            
            time_slots_list = []
            for slot in time_slots:
                time_slots_list.append({
                    "id": slot.id,
                    "name": slot.slot_name,
                    "day_of_week": slot.day_of_week,
                    "start_time": slot.start_time,
                    "end_time": slot.end_time,
                    "week_number": slot.week_number,
                    "venue": slot.venue,
                    "current_count": slot.current_count,
                    "max_capacity": slot.max_capacity
                })
            
            time_slots_list.sort(key=lambda x: x["name"])
            
            return {
                "success": True,
                "time_slots": time_slots_list
            }
        
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error occurred when getting interview time slots: {e}"
        )


@router.post("/batch-revoke-schedule", tags=["interview"])
def batch_revoke_schedule(
    request: BatchRevokeScheduleRequest,
    db: Session = Depends(get_db),
):
    if not request.schedule_ids:
        raise HTTPException(status_code=400, detail="请选择要撤销的排班记录")

    try:
        revoked = 0
        for schedule_id in request.schedule_ids:
            schedule = db.query(Interview).filter(Interview.id == schedule_id).first()
            if not schedule:
                continue
            _decrement_time_slot_count(db, schedule.time_slot_id)
            db.delete(schedule)
            revoked += 1
        db.commit()
        return {
            "message": f"已撤销 {revoked} 条排班记录",
            "revoked_count": revoked,
        }
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"批量撤销排班失败: {e}",
        )


@router.get("/venues", tags=["interview"])
def list_interview_venues(db: Session = Depends(get_db)):
    _ensure_default_venues(db)
    venues = db.query(InterviewVenue).order_by(InterviewVenue.id.asc()).all()
    return {
        "venues": [
            {
                "id": venue.id,
                "name": venue.name,
                "description": venue.description or "",
                "is_active": venue.is_active,
                "created_at": venue.created_at,
                "updated_at": venue.updated_at,
            }
            for venue in venues
        ]
    }


@router.post("/venues", tags=["interview"])
def create_interview_venue(
    request: VenueCreateRequest,
    db: Session = Depends(get_db),
):
    name = request.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="场地名称不能为空")
    exists = db.query(InterviewVenue).filter(InterviewVenue.name == name).first()
    if exists:
        raise HTTPException(status_code=400, detail="场地名称已存在")

    venue = InterviewVenue(name=name, description=request.description.strip())
    db.add(venue)
    db.commit()
    db.refresh(venue)
    return {"message": "场地创建成功", "venue": venue}


@router.put("/venues/{venue_id}", tags=["interview"])
def update_interview_venue(
    venue_id: int,
    request: VenueUpdateRequest,
    db: Session = Depends(get_db),
):
    venue = db.query(InterviewVenue).filter(InterviewVenue.id == venue_id).first()
    if not venue:
        raise HTTPException(status_code=404, detail="场地不存在")

    if request.name is not None:
        name = request.name.strip()
        if not name:
            raise HTTPException(status_code=400, detail="场地名称不能为空")
        duplicate = db.query(InterviewVenue).filter(
            InterviewVenue.name == name,
            InterviewVenue.id != venue_id,
        ).first()
        if duplicate:
            raise HTTPException(status_code=400, detail="场地名称已存在")
        venue.name = name
    if request.description is not None:
        venue.description = request.description.strip()
    if request.is_active is not None:
        venue.is_active = request.is_active

    venue.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(venue)
    return {"message": "场地更新成功", "venue": venue}


@router.delete("/venues/{venue_id}", tags=["interview"])
def delete_interview_venue(
    venue_id: int,
    db: Session = Depends(get_db),
):
    venue = db.query(InterviewVenue).filter(InterviewVenue.id == venue_id).first()
    if not venue:
        raise HTTPException(status_code=404, detail="场地不存在")

    in_use = db.query(Interview).filter(Interview.location == venue.name).first()
    if in_use:
        raise HTTPException(status_code=400, detail="该场地已有排班记录，无法删除，可改为停用")

    db.delete(venue)
    db.commit()
    return {"message": "场地删除成功"}


@router.get("/download-schedule-csv/{filename}", tags=["interview"])
def download_schedule_csv(
    filename: str,
    db: Session = Depends(get_db),
    
):
    file_path = os.path.join("uploads", filename)
    
    if not os.path.exists(file_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="File not found"
        )

    lower_name = filename.lower()
    if lower_name.endswith(".xlsx"):
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        media_type = "text/csv"
    
    return FileResponse(
        path=file_path,
        filename=filename,
        media_type=media_type,
        headers={'Content-Disposition': f'attachment; filename="{filename}"'}
    )



class CompleteInterviewRequest(BaseModel):
    time_slot: str  
    week: int  


@router.post("/complete-interview", tags=["interview"])
def complete_interview(
    request: CompleteInterviewRequest,
    db: Session = Depends(get_db),
    
):
    
    try:
        print(f"Received time slot: {request.time_slot}")
        print(f"Week number: {request.week}")
        
        base_time_slot = request.time_slot
        if ' ' in base_time_slot:
            parts = base_time_slot.split()
            if len(parts) >= 3:
                
                base_time_slot = f"{parts[0]} {parts[2]}"
        
        print(f"Processed base time slot: {base_time_slot}")
        
        interviews = db.query(Interview).filter(
            Interview.stage.in_(['first_round', 'second_round'])
        ).all()
        
        print(f"Found {len(interviews)} interview records")
        print(f"Target time slot: {base_time_slot}")
        print(f"Target week number: {request.week}")
        
        target_interviews = []
        for interview in interviews:
            
            matched_slot = matchTimeSlotFromDate(interview.interview_date)
            print(f"Interview {interview.uid}: date={interview.interview_date}, matched time slot={matched_slot}")
            
            if matched_slot == base_time_slot:
                interview_date = interview.interview_date
                base_date = datetime.now().date()
                interview_week = calendar_weeks_after(base_date, interview_date.date())
                interview_week = 0 if interview_week < 0 else interview_week
                
                print(f"  Week check: interview_week={interview_week}, target_week={request.week}")
                
                if interview_week == request.week:
                    target_interviews.append(interview)
                    print(f"  Match successful, added to target list")
                else:
                    print(f"  Week number mismatch")
            else:
                print(f"  Time slot mismatch")
        
        for interview in target_interviews:
            recruit = db.query(Recruitment).filter(Recruitment.uid == interview.uid).first()
            if recruit:
                recruit.interview_completed = True  # 当前阶段面试已完成
                
                stage_label = "第一轮" if interview.stage == 'first_round' else "第二轮"
                title = f"浙江大学学生网络空间安全协会（ZJUCSA）{stage_label}面试完成通知"
                description = f"""亲爱的 {recruit.name} 同学！

你的{stage_label}面试已经完成！

【面试信息】
• 姓名：{recruit.name}
• 学号：{recruit.uid}
• 面试阶段：{stage_label}面试
• 面试时间：{interview.interview_date.strftime('%Y年%m月%d日 %H:%M')}

【后续安排】
面试结果将在近期通过钉钉OA通知，请保持关注。

【重要提醒】
• 请继续关注钉钉OA消息
• 如有任何疑问，请及时联系我们
• 保持手机畅通

【联系方式】
如有任何疑问，请通过以下方式联系我们：
• 邮箱：csa@zju.edu.cn

感谢你参加CSA的面试，我们期待与你再次相见！

连心为网，筑梦为安！
浙江大学学生网络空间安全协会（CSA）"""
                
                try:
                    from misc.dingtalk import send_dingtalk_message_to_user
                    success = send_dingtalk_message_to_user(
                        user_id=recruit.uid,
                        title=title,
                        description=description
                    )
                    if success:
                        print(f"Interview completion notification sent successfully: {recruit.uid}")
                    else:
                        print(f"Interview completion notification failed: {recruit.uid}")
                except Exception as e:
                    print(f"Error sending interview completion notification: {e}")
        
        for interview in target_interviews:
            db.delete(interview)
        
        db.commit()
        
        return {
            "success": True,
            "message": f"成功完成 {len(target_interviews)} 个面试",
            "completed_count": len(target_interviews)
        }
        
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error occurred when completing interview: {e}"
        )


class PassInterviewRequest(BaseModel):
    uid: str
    round_type: str  


@router.post("/pass-interview", tags=["interview"])
def pass_interview(
    request: PassInterviewRequest,
    db: Session = Depends(get_db),
    
):
    """面试通过处理"""
    
    
    
    #     )
    
    try:
        recruit = db.query(Recruitment).filter(Recruitment.uid == request.uid).first()
        if not recruit:
            raise HTTPException(status_code=404, detail="Recruit not found")
        
        if request.round_type == 'first_round':
            recruit.first_round_passed = True
            recruit.interview_status = 'second_round'  # 进入二面
            recruit.interview_completed = False  # 重置为未完成状态，准备二面
            
            interview = db.query(Interview).filter(
                Interview.uid == request.uid,
                Interview.stage == 'first_round'
            ).first()
            if interview:
                interview.result = 'pass'
                interview.status = 'completed'
            
        elif request.round_type == 'second_round':
            recruit.second_round_passed = True
            recruit.interview_status = 'completed'  # 面试完成
            recruit.interview_completed = True  # 面试完成
            
            interview = db.query(Interview).filter(
                Interview.uid == request.uid,
                Interview.stage == 'second_round'
            ).first()
            if interview:
                interview.result = 'pass'
                interview.status = 'completed'
            
            db.query(Interview).filter(Interview.uid == request.uid).delete()
        
        db.commit()
        
        return {
            "success": True,
            "message": f"{request.round_type}面试通过处理成功"
        }
        
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error occurred when processing interview pass: {e}"
        )


def matchTimeSlotFromDate(interview_date: datetime) -> str:
    """从面试日期匹配时间段"""
    weekdays = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
    day_of_week = interview_date.weekday()  
    hour = interview_date.hour
    
    day_name = weekdays[day_of_week]
    
    if hour >= 19 and hour < 20:
        return f"{day_name} 19:00-20:00"
    elif hour >= 20 and hour < 21:
        return f"{day_name} 20:00-21:00"
    elif hour >= 21 and hour < 22:
        return f"{day_name} 21:00-22:00"
    elif hour >= 10 and hour < 11:
        return f"{day_name} 10:00-11:00"
    elif hour >= 11 and hour < 12:
        return f"{day_name} 11:00-12:00"
    elif hour >= 14 and hour < 15:
        return f"{day_name} 14:00-15:00"
    elif hour >= 15 and hour < 16:
        return f"{day_name} 15:00-16:00"
    elif hour >= 16 and hour < 17:
        return f"{day_name} 16:00-17:00"
    
    return f"{day_name} {hour:02d}:00-{(hour+1):02d}:00"


def get_or_create_time_slot(db: Session, slot_name: str, day_of_week: str, start_time: str, end_time: str, week_number: int = 0) -> InterviewTimeSlot:
    """获取或创建时间段"""
    time_slot = db.query(InterviewTimeSlot).filter(
        InterviewTimeSlot.slot_name == slot_name,
        InterviewTimeSlot.week_number == week_number
    ).first()
    
    if time_slot:
        return time_slot
    
    time_slot = InterviewTimeSlot(
        slot_name=slot_name,
        day_of_week=day_of_week,
        start_time=start_time,
        end_time=end_time,
        week_number=week_number,
        venue="场地A",
        max_capacity=10,
        current_count=0,
        is_active=True
    )
    
    db.add(time_slot)
    db.commit()
    db.refresh(time_slot)
    
    return time_slot


def create_interview_with_time_slot(db: Session, candidate, slot_key: str, base_date: datetime, current_stage: str) -> Interview:
    """创建面试记录并关联时间段"""
    slot_parts = slot_key.split('_week_')
    original_slot = slot_parts[0]  
    week_num = int(slot_parts[1])  
    
    day_name = original_slot.split(' ')[0]  # 如 "周一"
    time_range = original_slot.split(' ')[1]  
    start_time, end_time = time_range.split('-')
    
    weekdays = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
    target_day_index = weekdays.index(day_name)
    
    base_weekday = base_date.weekday()
    days_ahead = target_day_index - base_weekday
    if days_ahead <= 0:  # 如果目标日期在本周已经过了，则安排在下周
        days_ahead += 7
    days_ahead += week_num * 7  # 加上周数偏移
    
    interview_date = base_date + timedelta(days=days_ahead)
    
    hour = int(start_time.split(':')[0])
    minute = int(start_time.split(':')[1])
    interview_date = interview_date.replace(hour=hour, minute=minute, second=0, microsecond=0)
    
    time_slot = get_or_create_time_slot(db, original_slot, day_name, start_time, end_time, week_num)
    
    new_schedule = Interview(
        uid=candidate.uid,
        stage=current_stage,
        interview_date=interview_date,
        interview_format="one_to_one",  # 默认一对一面试
        interview_duration=40,
        location=time_slot.venue,
        status='scheduled',
        time_slot_id=time_slot.id  
    )
    
    db.add(new_schedule)
    
    time_slot.current_count += 1
    
    recruit = db.query(Recruitment).filter(Recruitment.uid == candidate.uid).first()
    if recruit:
        recruit.interview_status = current_stage
        recruit.interview_completed = False  # 设置为未完成状态
    
    db.commit()
    
    return new_schedule


def update_time_slot_count(db: Session, time_slot_id: int, increment: bool = True):
    """更新时间段的人数统计"""
    time_slot = db.query(InterviewTimeSlot).filter(InterviewTimeSlot.id == time_slot_id).first()
    if time_slot:
        if increment:
            time_slot.current_count += 1
        else:
            time_slot.current_count = max(0, time_slot.current_count - 1)
        db.commit()



