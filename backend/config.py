import os
#the name of model we are useing form llm 
MODEL_NAME = "nvidia/nemotron-3-ultra-550b-a55b"

B_url = "http://127.0.0.1:8000"

# google login configuration
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET")
GOOGLE_REDIRECT_URI = os.getenv("GOOGLE_REDIRECT_URI")