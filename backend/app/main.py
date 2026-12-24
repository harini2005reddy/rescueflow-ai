
from fastapi import FastAPI

app = FastAPI(
    title="RescueFlow AI",
    description="AI-powered delivery failure recovery platform",
    version="1.0.0",
)


@app.get("/")
async def root():
    return {
        "message": "Welcome to RescueFlow AI",
        "status": "running",
    }


@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "rescueflow-api",
    }
