from fastapi import FastAPI
app = FastAPI(title = "Customer Support Email Agent")

@app.get("/health")
def health()->dict:
    return {"status": "ok"}