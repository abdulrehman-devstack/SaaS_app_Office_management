from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, Integer, String, Text
from sqlalchemy.orm import relationship
from app.models.base import Base

# database table creation 
class Client(Base):
    __tablename__ = "clients"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False, index=True)
    contact_person = Column(String(100), nullable=True)
    email = Column(String(120), nullable=True, index=True)
    phone = Column(String(40), nullable=True)
    status = Column(String(30), default="active", nullable=False, index=True)  # active, archived
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    users = relationship("User", back_populates="client")
    projects = relationship("Project", back_populates="client", cascade="all, delete-orphan")