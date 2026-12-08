 # Creates the FastAPI application instance
from router.router import router 
# FastAPI mein CORS handling enable karna.
from fastapi.middleware.cors import CORSMiddleware

from fastapi import FastAPI;
fastapi_app = FastAPI();
fastapi_app.include_router(router)

# Allow frontend to communicate with backend using CORS, including error responses.
app = CORSMiddleware(
    app=fastapi_app,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
        "http://localhost:5501",
        "http://127.0.0.1:5501",
        "https://ai-agent-wine-nine.vercel.app"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)




