from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Integer, String

from . import Base


class InterviewVenue(Base):
    __tablename__ = "interview_venue"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    name = Column(String(100), nullable=False, unique=True)
    description = Column(String(255), default="")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __repr__(self):
        return f"<InterviewVenue(id={self.id}, name='{self.name}')>"
