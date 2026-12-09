from pydantic import BaseModel
# ye model React se aane wale data ko validate kare ke data sahi format mein aaya hai ya nahi.
class ChatModel(BaseModel):
    message : str
    chat_id : int | None = None

class SwitchChatModel(BaseModel):
    previous_chat_id: int | None = None

class RegisterModel(BaseModel):
    name: str
    email: str
    password: str

class LoginModel(BaseModel):
    email: str
    password: str