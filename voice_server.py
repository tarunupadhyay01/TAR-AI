
import os
import asyncio
import base64
import requests

from dotenv import load_dotenv
from google import genai
from starlette.applications import Starlette
from starlette.routing import WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID")

client = genai.Client(api_key=GEMINI_API_KEY)

async def voice_connection(websocket: WebSocket):
    await websocket.accept()

    await websocket.send_json({
        "type": "connected",
        "message": "VISION is ready"
    })

    try:
        while True:
            data = await websocket.receive_json()

            if data.get("type") != "text":
                continue

            user_message = data.get("message", "").strip()

            if not user_message:
                continue

            response = await asyncio.to_thread(
                client.models.generate_content,
                model="gemini-3.5-flash-lite",
                contents=(
                    "You are VISION, the voice assistant of TAR AI. "
                    "Speak naturally and conversationally. "
                    "Reply in the user's language: Hindi, English, or Hinglish. "
                    "Keep voice replies concise. "
                    f"User says: {user_message}"
                )
            )

            reply = response.text or "Sorry, I could not understand that."

            def generate_audio():
                return requests.post(
                    f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}",
                    headers={
                        "xi-api-key": ELEVENLABS_API_KEY,
                        "Content-Type": "application/json"
                    },
                    json={
                        "text": reply,
                        "model_id": "eleven_multilingual_v2"
                    },
                    timeout=60
                )

            audio_response = await asyncio.to_thread(generate_audio)

            if not audio_response.ok:
                await websocket.send_json({
                    "type": "error",
                    "message": "ElevenLabs audio generation failed."
                })
                continue

            audio_base64 = base64.b64encode(
                audio_response.content
            ).decode("utf-8")

            await websocket.send_json({
                "type": "response",
                "text": reply,
                "audio": audio_base64
            })

    except WebSocketDisconnect:
        print("VISION client disconnected")

app = Starlette(
    routes=[WebSocketRoute("/voice", voice_connection)]
)
