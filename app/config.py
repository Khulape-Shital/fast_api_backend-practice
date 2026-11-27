from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    DATABASE_URL:str
    SECRET_KEY:str
    ALGORITHM:str
    ACCESS_TOKEN_EXPIRE_HOURS:int 
    GEMINI_API_KEY:str
    GOOGLE_CLIENT_ID:str

    class Config:
        env_file =".env"

settings =  Settings()