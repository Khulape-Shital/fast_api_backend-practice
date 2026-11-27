from fastapi import Depends,HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import jwt, JWTError
from datetime import datetime,timedelta
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import User
from app.config import settings

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/login")

def create_access_token(user_id:str)->str:

    expire = datetime.utcnow()+timedelta(hours=settings.ACCESS_TOKEN_EXPIRE_HOURS)

    payload ={
        "sub":str(user_id),
        "exp":expire
    }
    token = jwt.encode(
        payload,
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM
    )
    return token

def get_current_user(
        token:str =Depends(oauth2_scheme),
        db:Session=Depends(get_db)

    ) ->User:
    
    
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="could not validate Credentials"
        )
    try:
        payload= jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms= [settings.ALGORITHM]
        )
        user_id: str= payload.get("sub")

        if user_id is None:
            raise credentials_exception
        
    except JWTError:
        raise credentials_exception
    
    user = db.query(User).filter(User.id==user_id).first()

    if user is None:
        raise credentials_exception
    
    return user