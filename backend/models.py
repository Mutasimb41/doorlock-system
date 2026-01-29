from sqlalchemy import Column, Integer, String, Text, ForeignKey, DateTime
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from db import Base


class Person(Base):
    __tablename__ = "persons"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(150), nullable=False)
    type = Column(String(20), nullable=False)  # student/staff
    code = Column(String(50), unique=True, nullable=False)
    status = Column(String(20), nullable=False, default="ACTIVE")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    credentials = relationship("Credential", back_populates="person", cascade="all, delete-orphan")


class Credential(Base):
    __tablename__ = "credentials"

    id = Column(Integer, primary_key=True, index=True)
    person_id = Column(Integer, ForeignKey("persons.id", ondelete="CASCADE"), nullable=False, index=True)

    card_uid = Column(String(100), unique=True, nullable=False, index=True)
    type = Column(String(20), nullable=False, default="CARD")      # CARD / PIN / etc
    status = Column(String(20), nullable=False, default="ACTIVE")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    person = relationship("Person", back_populates="credentials")


class Door(Base):
    __tablename__ = "doors"

    id = Column(Integer, primary_key=True, index=True)
    door_name = Column(String(100), nullable=False)
    location = Column(String(150), nullable=True)
    controller_sn = Column(String(100), nullable=True)
    status = Column(String(20), nullable=False, default="ACTIVE")
    # created_at not in your Day 1 plan, so not included


class AccessEvent(Base):
    __tablename__ = "access_events"

    id = Column(Integer, primary_key=True, index=True)
    event_time = Column(DateTime(timezone=True), nullable=False, index=True)

    door_id = Column(Integer, ForeignKey("doors.id", ondelete="CASCADE"), nullable=False, index=True)
    card_uid = Column(String(100), nullable=False, index=True)

    person_id = Column(Integer, ForeignKey("persons.id", ondelete="SET NULL"), nullable=True, index=True)

    result = Column(String(20), nullable=False)                     # GRANTED / DENIED
    direction = Column(String(20), nullable=False, default="UNKNOWN")  # IN/OUT/UNKNOWN
    raw_payload = Column(Text, nullable=True)

    # Optional relationships (not required, but nice)
    door = relationship("Door")
    person = relationship("Person")
