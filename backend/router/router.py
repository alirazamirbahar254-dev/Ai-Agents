
from fastapi import APIRouter, HTTPException
router = APIRouter()
from agent.loop import run_agent
from controllers.chat import create_new_chat
from controllers.chat import save_message
from agent.memory import schedule_memory_save
from controllers import memory
from controllers.chat import get_all_titles
from controllers.chat import get_chat_history, get_owned_chat_history
from schemas.schema import ChatModel, RegisterModel, LoginModel, SwitchChatModel
from controllers.chat import login_user
from controllers.chat import register_user
from auth import create_access_token
from auth import get_current_user
from fastapi import Depends
import asyncio,threading,base64
from fastapi import Request
from fastapi import Form, File, UploadFile
from controllers.chat import delete_chat as delete_chat_controller
import base64
from io import BytesIO
from PIL import Image, ImageOps


@router.post("/chat")
async def chat(request : Request, message: str = Form(...),chat_id: int | None = Form(None),
                file: UploadFile | None = File(None), current_user: dict = Depends(get_current_user)
              
):
    if chat_id is None:
        chat_id = await create_new_chat(message, current_user["user_id"])
   
    save_message(chat_id, "user", message)
    # Image receive, bytes read aur Base64 conversion complete hai.

    image_data = None

    if file:
        image_bytes = await file.read()

        img = Image.open(BytesIO(image_bytes))
        img = ImageOps.exif_transpose(img)
        img.thumbnail((1024, 1024), Image.Resampling.LANCZOS)

        quality = 80

        while True:
            buffer = BytesIO()

            img.convert("RGB").save(
                buffer,
                format="JPEG",
                quality=quality,
                optimize=True
            )

            if len(buffer.getvalue()) <= 150_000:
                break

            if quality > 30:
                quality -= 10
            else:
                img.thumbnail(
                    (max(1, img.width // 2), max(1, img.height // 2)),
                    Image.Resampling.LANCZOS
                )

        image_base64 = base64.b64encode(
            buffer.getvalue()
        ).decode("utf-8")

        image_data = f"data:image/jpeg;base64,{image_base64}"


    chat_history = get_chat_history(chat_id)
    # Run the agent loop with the user's message and get the response
    
    # Ye disconnect detect karke cancellation signal bhejega.
    print("FILE RECEIVED:", file)
    print("IMAGE DATA CREATED:", bool(image_data))
    cancel_event = threading.Event()

    task = asyncio.create_task(
        
        run_agent(
            chat_history,
            current_user["user_id"],
            cancel_event,
            image_data=image_data
            
        )
    )

    while not task.done():
        if await request.is_disconnected():
            cancel_event.set()
            task.cancel()
            break

        await asyncio.sleep(0.1)

    
    try:
        response = await task
    except asyncio.CancelledError:
        return {"message": "Generation stopped"}

    if cancel_event.is_set():
        return {"message": "Generation stopped"}

    save_message(chat_id, "assistant", response)
    chat_history = get_chat_history(chat_id)

    schedule_memory_save(
        chat_history,
        user_id=current_user["user_id"],
        chat_id=chat_id
    )

    return {
        "response": response,
        "chat_id": chat_id
    }

# memory endpoint to get the current memory
@router.get("/memory")
def get_memory(current_user: dict = Depends(get_current_user)):
    memory_data = memory.get_memory(current_user["user_id"])
    return {"memory": memory_data}

# switch chat endpoint
@router.post("/switch_chat")
def switch_chat(
    data: SwitchChatModel,
    current_user: dict = Depends(get_current_user)
):
    if data.previous_chat_id is not None:
        chat_history = get_owned_chat_history(
            data.previous_chat_id,
            current_user["user_id"]
        )
        if chat_history is None:
            raise HTTPException(status_code=404, detail="Chat not found")

        schedule_memory_save(
            chat_history,
            user_id=current_user["user_id"],
            chat_id=data.previous_chat_id
        )

    return {"switch_chat": "Chat context switched successfully."}

# endpoint to get all chat titles
@router.get("/chat_titles")
def chat_titles(current_user: dict = Depends(get_current_user)):
    titles = get_all_titles(current_user["user_id"])
    return {"chat_titles": titles}


@router.get("/chat_history")
def chat_history(chat_id: int):
    history = get_chat_history(chat_id)
    return {"chat_history": history}

@router.post("/auth/register")
# data recive
def register(data: RegisterModel):
    result = register_user(data.name, data.email, data.password)
    if result is False:
            return {"error": "Email already exists"}
    if isinstance(result, dict):
            return result

    return {"message": "User registered successfully"}

@router.post("/auth/login")
def login(data: LoginModel):
    user = login_user(data.email, data.password)

    if user is False:
        raise HTTPException(status_code=401, detail="Incorrect email or password")

    token = create_access_token({
    "user_id": user["id"]
    })

    return {
        **user,
        "token": token
    },

@router.delete("/delete_chat")
def delete_chat ( 
        chat_id: int,
        current_user: dict = Depends(get_current_user)
    ):
        user_id = current_user["user_id"]
        result = delete_chat_controller(chat_id, user_id)

        if not result:
            raise HTTPException(status_code=404, detail="Chat not found")

        return {"message": "Chat deleted successfully"}


    