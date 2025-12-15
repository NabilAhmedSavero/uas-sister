import asyncio
import httpx
import uuid
import random
import os
import time
from datetime import datetime

TARGET_URL = os.getenv("TARGET_URL", "http://localhost:8080/publish")

async def run_publisher():
    print(f"Starting publisher to {TARGET_URL}")
    # Tunggu aggregator up
    await asyncio.sleep(5)
    
    # List event ID bekas untuk sengaja dikirim ulang (test duplikasi)
    recent_ids = []

    async with httpx.AsyncClient() as client:
        while True:
            # 30% kemungkinan kirim DUPLIKAT
            if recent_ids and random.random() < 0.3:
                evt_id = random.choice(recent_ids)
                is_duplicate = True
            else:
                evt_id = str(uuid.uuid4())
                is_duplicate = False
                # Simpan 20 ID terakhir
                recent_ids.append(evt_id)
                if len(recent_ids) > 20:
                    recent_ids.pop(0)

            event = {
                "topic": random.choice(["sensor-a", "sensor-b", "logs"]),
                "event_id": evt_id,
                "timestamp": datetime.utcnow().isoformat(),
                "source": "publisher-service",
                "payload": {"value": random.randint(1, 100)}
            }

            try:
                resp = await client.post(TARGET_URL, json=event)
                log_prefix = "[DUP SENT]" if is_duplicate else "[NEW SENT]"
                print(f"{log_prefix} {evt_id} | Status: {resp.status_code}")
            except Exception as e:
                print(f"Error: {e}")

            await asyncio.sleep(0.5) # Kirim 2 event per detik

if __name__ == "__main__":
    asyncio.run(run_publisher())