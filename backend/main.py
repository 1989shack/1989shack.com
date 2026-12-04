from fastapi import FastAPI
from fastapi.responses import JSONResponse
import os

app = FastAPI(title="1989shack")

@app.get("/")
def home():
    return {"status": "live", "site": "1989shack.com", "parent": "1989SHACK", "child": "joinbuilderhub.com"}

@app.get("/health")
def health():
    return {"ok": True}

@app.get("/plans")
def plans():
    return [
        {"name": "Hosting", "price": 5, "currency": "USD", "ssl": "FREE"},
        {"name": "Domain", "price": 12, "currency": "USD"},
    ]