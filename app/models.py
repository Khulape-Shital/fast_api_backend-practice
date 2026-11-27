from sqlalchemy import Column, String, DateTime,Text, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from datetime import datetime
import uuid
from app.database import Base

class User(Base):
    __tablename__ = "users"
    id = Column(UUID(as_uuid=True),primary_key=True, default=uuid.uuid4)
    email= Column(String(255), unique= True)  
    name = Column(String(255) ,nullable=False)
    password = Column(String(255), nullable=True)
    google_id = Column(String(255), nullable=True, unique= True)
    profile_picture = Column(Text,nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)




class ChatSession(Base):
    __tablename__= "chat_chatsession"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(String(255), nullable=False, index=True)
    title = Column(String(255))
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at =Column(DateTime, default=datetime.utcnow ,onupdate=datetime.utcnow)

    messages = relationship("Message", back_populates="chat", cascade="all,delete-orphan")


class Message(Base):
    __tablename__="chat_message"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    chat_id = Column(UUID(as_uuid=True), ForeignKey("chat_chatsession.id", ondelete="CASCADE"), nullable=False)
    role = Column(String(20), nullable=False)
    message = Column(Text, nullable=False)
    ai_response = Column(Text, nullable=True)
    file = Column(String(255), nullable=True)  # Path to uploaded file
    file_name = Column(String(255), nullable=True)
    file_type = Column(String(100), nullable=True)
    feedback = Column(String(10), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    chat = relationship("ChatSession", back_populates="messages")