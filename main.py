import os
import sqlite3
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from openai import AsyncOpenAI
from pydantic import BaseModel
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

load_dotenv()

limiter = Limiter(key_func=get_remote_address)
client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))


def init_db():
    conn = sqlite3.connect("fortune.db")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            age INTEGER,
            reply TEXT
        )
    """)
    conn.commit()
    conn.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, lambda r, e: HTTPException(429, "施主莫急，天机不可泄露太速，请稍后再来"))


class FortuneRequest(BaseModel):
    name: str
    age: int


@app.post("/fortune")
@limiter.limit("2/minute")
async def fortune(request: Request, body: FortuneRequest):
    if not body.name.strip() or not body.age:
        raise HTTPException(400, "姓名与年龄乃天机之钥，缺一不可")

    prompt = f"你是一位赛博算命大师，精通八字、紫微、塔罗、星座。请为「{body.name}」（{body.age}岁）写一段150字左右的玄学运势解读，风格要神秘幽默，带点赛博朋克感。"

    try:
        response = await client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[{"role": "user", "content": prompt}],
            max_tokens=500,
        )
        reply = response.choices[0].message.content
    except Exception as e:
        raise HTTPException(500, f"天机获取失败：{str(e)}")

    conn = sqlite3.connect("fortune.db")
    conn.execute("INSERT INTO records (name, age, reply) VALUES (?, ?, ?)", (body.name, body.age, reply))
    conn.commit()
    conn.close()

    return {"name": body.name, "age": body.age, "reply": reply}


@app.get("/history")
async def history():
    conn = sqlite3.connect("fortune.db")
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT id, name, age, reply FROM records ORDER BY id DESC LIMIT 20").fetchall()
    conn.close()
    return [dict(row) for row in rows]


app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/")
async def root():
    return FileResponse("static/index.html")
