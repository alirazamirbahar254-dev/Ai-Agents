from fastapi import APIRouter;
from agent.loop import run_agent
from controllers import memory
from schemas.schema import ChatModel;
router = APIRouter()

@router.post("/chat")
def chat(data: ChatModel):
    response = run_agent(data.message)
    return{"response": response}

# memory endpoint to get the current memory
@router.get("/memory")
def get_memory():
    memory_data = memory.get_memory()
    return {"memory": memory_data}
