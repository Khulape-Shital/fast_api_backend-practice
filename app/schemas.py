from pydantic import BaseModel, EmailStr
from typing import Optional
from datetime import datetime
from uuid import UUID

class UserBase(BaseModel):
    email:EmailStr
    name: str
class UserCreate(BaseModel):
    email : EmailStr
    name :str
    password: str


class UserLogin(BaseModel):
    email :EmailStr
    password:str

class GoogleAuth(BaseModel):
    token:str


class UserResponse(BaseModel):
    id: UUID
    email:EmailStr
    name:str
    profile_picture :Optional[str]=None
    
    class Config:
        from_attributes =True

class Authresponse(BaseModel):
    access_token:str
    user : UserResponse

class ChatSessionCreate(BaseModel):
    title :Optional[str]="New Chat"

class ChatSessionUpdate(BaseModel):
    title: str

class ChatSessionResponse(BaseModel):
    id :UUID
    title:str
    created_at:datetime

    class Config:
        from_attributes =True


class MessageCreate(BaseModel):
    message:Optional[str]=None

class EditMessage(BaseModel):
    message :str

class MessageFeedback(BaseModel):
    feedback: Optional[str] = None

class MessageResponse(BaseModel):
    id:UUID
    role:str
    message:str
    ai_response:Optional[str]=None
    feedback: Optional[str] = None
    file: Optional[str] = None
    file_name: Optional[str] = None
    file_type: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True
