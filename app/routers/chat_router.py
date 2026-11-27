from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Form, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from typing import List, Optional
import json
import os
from datetime import datetime
from PIL import Image
import io

import google.generativeai as genai

from app.database import get_db
from app.models import User, ChatSession, Message
from app.schemas import (
    ChatSessionCreate, ChatSessionResponse, ChatSessionUpdate,
    MessageResponse, MessageFeedback, MessageCreate
)
from app.auth import get_current_user
from app.config import settings

router = APIRouter()

# Configure Gemini AI
genai.configure(api_key=settings.GEMINI_API_KEY)
gemini_model = genai.GenerativeModel("gemini-2.5-flash")


# ── /api/chats ─────────────────────────────────────────────────────────────

@router.get("/chats", response_model=List[ChatSessionResponse])
async def list_chats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get all chat sessions for the current user.
    """
    sessions = db.query(ChatSession).filter(
        ChatSession.user_id == str(current_user.id)
    ).order_by(ChatSession.created_at.desc()).all()
    
    return sessions


@router.post("/chats", response_model=ChatSessionResponse, status_code=status.HTTP_201_CREATED)
async def create_chat(
    chat_data: ChatSessionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Create a new chat session.
    """
    title = (chat_data.title or "New Chat").strip()
    
    session = ChatSession(
        user_id=str(current_user.id),
        title=title
    )
    
    db.add(session)
    db.commit()
    db.refresh(session)
    
    return session


# ── /api/chats/<chat_id> ────────────────────────────────────────────────────

@router.put("/chats/{chat_id}", response_model=ChatSessionResponse)
async def update_chat(
    chat_id: str,
    chat_data: ChatSessionUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Update chat session title.
    """
    session = db.query(ChatSession).filter(
        ChatSession.id == chat_id,
        ChatSession.user_id == str(current_user.id)
    ).first()
    
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chat not found"
        )
    
    if chat_data.title:
        session.title = chat_data.title.strip()
        session.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(session)
    
    return session


@router.delete("/chats/{chat_id}")
async def delete_chat(
    chat_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Delete a chat session and all its messages.
    """
    session = db.query(ChatSession).filter(
        ChatSession.id == chat_id,
        ChatSession.user_id == str(current_user.id)
    ).first()
    
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chat not found"
        )
    
    db.delete(session)
    db.commit()
    
    return {"message": "Chat deleted successfully"}


# ── /api/chats/<chat_id>/messages ──────────────────────────────────────────

@router.get("/chats/{chat_id}/messages", response_model=List[MessageResponse])
async def list_messages(
    chat_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get all messages in a chat session.
    """
    session = db.query(ChatSession).filter(
        ChatSession.id == chat_id,
        ChatSession.user_id == str(current_user.id)
    ).first()
    
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chat not found"
        )
    
    messages = db.query(Message).filter(
        Message.chat_id == chat_id
    ).order_by(Message.created_at).all()
    
    # Add full URL for file field
    for message in messages:
        if message.file:
            message.file = f"/media/{message.file}"
    
    return messages


@router.post("/chats/{chat_id}/messages")
async def send_message(
    chat_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Send a message and get streaming AI response.
    Supports both JSON request bodies and form-data with file uploads.
    """
    session = db.query(ChatSession).filter(
        ChatSession.id == chat_id,
        ChatSession.user_id == str(current_user.id)
    ).first()
    
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chat not found"
        )
    
    # Parse request based on content-type
    user_text = ""
    file = None
    
    content_type = request.headers.get("content-type", "")
    
    if "application/json" in content_type:
        # Handle JSON request
        try:
            body = await request.json()
            user_text = (body.get("message") or "").strip()
        except json.JSONDecodeError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid JSON body"
            )
    elif "multipart/form-data" in content_type:
        # Handle form-data request
        try:
            form_data = await request.form()
            user_text = (form_data.get("message") or "").strip()
            file = form_data.get("file")
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid form data: {str(e)}"
            )
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Content-Type must be application/json or multipart/form-data"
        )
    
    if not user_text and not file:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Message or file required"
        )
    
    # Get conversation history
    existing_messages = db.query(Message).filter(
        Message.chat_id == chat_id
    ).order_by(Message.created_at).all()
    
    gemini_history = []
    for m in existing_messages:
        if m.role == "user":
            gemini_history.append({
                "role": "user",
                "parts": [m.message],
            })
            if m.ai_response:
                gemini_history.append({
                    "role": "model",
                    "parts": [m.ai_response],
                })
    
    async def stream_response():
        full_response = []
        message_id = None
        file_path = None
        
        try:
            content_parts = []
            
            # Handle file upload
            if file:
                file_type = file.content_type
                file_dir = "media/chat_files"
                os.makedirs(file_dir, exist_ok=True)
                
                # Save file
                file_name = f"{datetime.utcnow().timestamp()}_{file.filename}"
                file_path = f"chat_files/{file_name}"
                full_file_path = os.path.join("media", file_path)
                
                file_content = await file.read()
                with open(full_file_path, "wb") as f:
                    f.write(file_content)
                
                # For images, add to Gemini
                if file_type and file_type.startswith('image/'):
                    img = Image.open(io.BytesIO(file_content))
                    content_parts.append(img)
                    if user_text:
                        content_parts.append(user_text)
                    else:
                        content_parts.append("Describe this image in detail.")
                
                # For text files
                elif file_type and (file_type.startswith('text/') or file_type == 'application/pdf'):
                    text_content = file_content.decode('utf-8', errors='ignore')
                    prompt = f"File content ({file.filename}):\\n\\n{text_content}\\n\\n"
                    if user_text:
                        prompt += f"User question: {user_text}"
                    else:
                        prompt += "Please analyze this file content."
                    content_parts.append(prompt)
                
                # For other files
                else:
                    prompt = f"User uploaded a file: {file.filename} ({file_type})\\n\\n"
                    if user_text:
                        prompt += user_text
                    else:
                        prompt += "Please acknowledge the file."
                    content_parts.append(prompt)
            else:
                content_parts.append(user_text)
            
            # Generate streaming response
            if gemini_history:
                chat_session = gemini_model.start_chat(history=gemini_history)
                response = chat_session.send_message(
                    content_parts if len(content_parts) > 1 else content_parts[0],
                    stream=True
                )
            else:
                response = gemini_model.generate_content(
                    content_parts if len(content_parts) > 1 else content_parts[0],
                    stream=True
                )
            
            # Stream chunks
            for chunk in response:
                if chunk.text:
                    full_response.append(chunk.text)
                    yield f"data: {json.dumps({'type': 'chunk', 'text': chunk.text})}\n\n"
            
            # Save message with AI response
            ai_reply = "".join(full_response)
            
            user_msg = Message(
                chat_id=chat_id,
                role="user",
                message=user_text or f"[Uploaded file: {file.filename}]",
                ai_response=ai_reply,
                file=file_path if file else None,
                file_name=file.filename if file else None,
                file_type=file.content_type if file else None
            )
            
            db.add(user_msg)
            db.commit()
            db.refresh(user_msg)
            
            message_id = str(user_msg.id)
            
            # Update session timestamp
            session.updated_at = datetime.utcnow()
            
            # Auto-generate title for first message
            if not existing_messages:
                try:
                    title_prompt = f"""Generate a very short, concise title (3-7 words max) that summarizes this conversation topic. 
Only return the title text, nothing else.

User message: {user_text or 'File upload'}

Title:"""
                    title_response = gemini_model.generate_content(title_prompt)
                    
                    generated_title = ""
                    if hasattr(title_response, 'text') and title_response.text:
                        generated_title = title_response.text.strip().strip('"').strip("'")
                    
                    if not generated_title or len(generated_title) > 60:
                        generated_title = (user_text or file.filename if file else "New Chat")[:60].strip()
                    
                    session.title = generated_title
                except Exception as e:
                    print(f"Title generation failed: {e}")
                    session.title = (user_text or "New Chat")[:60].strip()
            
            db.commit()
            
            # Send completion
            yield f"data: {json.dumps({'type': 'done', 'message_id': message_id})}\n\n"
        
        except Exception as exc:
            error_message = str(exc)
            
            if "429" in error_message or "quota" in error_message.lower() or "rate limit" in error_message.lower():
                error_message = "⚠️ API quota exceeded. You've reached the daily limit for the Gemini API. Please wait 24 hours for the quota to reset, or upgrade to a paid plan at https://ai.google.dev/"
            
            yield f"data: {json.dumps({'type': 'error', 'error': error_message})}\n\n"
    
    return StreamingResponse(
        stream_response(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        }
    )


# ── /api/messages/<message_id>/feedback ────────────────────────────────────

@router.post("/messages/{message_id}/feedback", response_model=MessageResponse)
async def add_feedback(
    message_id: str,
    feedback_data: MessageFeedback,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Add or update feedback for a message.
    """
    message = db.query(Message).join(ChatSession).filter(
        Message.id == message_id,
        ChatSession.user_id == str(current_user.id)
    ).first()
    
    if not message:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Message not found"
        )
    
    if feedback_data.feedback not in ["like", "dislike", None]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid feedback value"
        )
    
    message.feedback = feedback_data.feedback
    message.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(message)
    
    return message


# ── /api/messages/<message_id>/edit ────────────────────────────────────────

@router.put("/messages/{message_id}/edit")
async def edit_message(
    message_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Edit a user message and regenerate AI response with streaming.
    Supports both JSON request bodies and form-data.
    """
    message = db.query(Message).join(ChatSession).filter(
        Message.id == message_id,
        ChatSession.user_id == str(current_user.id)
    ).first()
    
    if not message:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Message not found"
        )
    
    if message.role != "user":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Can only edit user messages"
        )
    
    # Parse request based on content-type
    message_text = ""
    content_type = request.headers.get("content-type", "")
    
    if "application/json" in content_type:
        # Handle JSON request
        try:
            body = await request.json()
            message_text = (body.get("message") or "").strip()
        except json.JSONDecodeError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid JSON body"
            )
    elif "multipart/form-data" in content_type:
        # Handle form-data request
        try:
            form_data = await request.form()
            message_text = (form_data.get("message_text") or form_data.get("message") or "").strip()
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid form data: {str(e)}"
            )
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Content-Type must be application/json or multipart/form-data"
        )
    
    new_text = message_text
    
    if not new_text:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Message cannot be empty"
        )
    
    # Build conversation history up to this message
    chat_session = message.chat
    all_messages = db.query(Message).filter(
        Message.chat_id == chat_session.id,
        Message.created_at < message.created_at
    ).order_by(Message.created_at).all()
    
    gemini_history = []
    for m in all_messages:
        if m.role == "user":
            gemini_history.append({
                "role": "user",
                "parts": [m.message],
            })
            if m.ai_response:
                gemini_history.append({
                    "role": "model",
                    "parts": [m.ai_response],
                })
    
    async def stream_edit_response():
        full_response = []
        
        try:
            if gemini_history:
                chat = gemini_model.start_chat(history=gemini_history)
                response = chat.send_message(new_text, stream=True)
            else:
                response = gemini_model.generate_content(new_text, stream=True)
            
            # Stream chunks
            for chunk in response:
                if chunk.text:
                    full_response.append(chunk.text)
                    yield f"data: {json.dumps({'type': 'chunk', 'text': chunk.text})}\n\n"
            
            # Update message
            ai_reply = "".join(full_response)
            message.message = new_text
            message.ai_response = ai_reply
            message.updated_at = datetime.utcnow()
            db.commit()
            
            yield f"data: {json.dumps({'type': 'done', 'message_id': str(message.id)})}\n\n"
        
        except Exception as exc:
            error_message = str(exc)
            
            if "429" in error_message or "quota" in error_message.lower() or "rate limit" in error_message.lower():
                error_message = "⚠️ API quota exceeded. You've reached the daily limit for the Gemini API."
            
            yield f"data: {json.dumps({'type': 'error', 'error': error_message})}\n\n"
    
    return StreamingResponse(
        stream_edit_response(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        }
    )
