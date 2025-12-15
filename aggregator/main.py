import asyncio
import json
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import asyncpg
import redis.asyncio as redis

# Konfigurasi
DB_URL = os.getenv("DB_URL", "postgresql://user:pass@localhost:5432/events_db")
BROKER_URL = os.getenv("BROKER_URL", "redis://localhost:6379")

# Model Data
class Event(BaseModel):
    topic: str
    event_id: str
    timestamp: str
    source: str
    payload: dict

# Global State
r_pool = None
db_pool = None

# Stats
stats = {
    "received": 0,
    "unique_processed": 0,
    "duplicate_dropped": 0
}

async def process_queue():
    """Worker background: Ambil dari Redis -> Simpan ke Postgres (Transactional)"""
    while True:
        try:
            # Ambil data dari Redis (Blocking pop)
            task = await r_pool.blpop("event_queue", timeout=1)
            if not task:
                continue

            raw_data = task[1]
            event_data = json.loads(raw_data)
            
            # Transaksi Database
            async with db_pool.acquire() as conn:
                async with conn.transaction():
                    try:
                        # DEDUPLIKASI: Insert on Conflict Do Nothing
                        result = await conn.execute("""
                            INSERT INTO events (topic, event_id, source, payload, timestamp)
                            VALUES ($1, $2, $3, $4, $5)
                            ON CONFLICT (topic, event_id) DO NOTHING
                        """, 
                        event_data['topic'], 
                        event_data['event_id'], 
                        event_data['source'], 
                        json.dumps(event_data['payload']),
                        event_data['timestamp']
                        )
                        
                        if result == "INSERT 0 1":
                            stats["unique_processed"] += 1
                            print(f"[OK] Processed: {event_data['event_id']}")
                        else:
                            stats["duplicate_dropped"] += 1
                            print(f"[DUP] Dropped: {event_data['event_id']}")
                            
                    except Exception as e:
                        print(f"Error inserting: {e}")

        except Exception as e:
            print(f"Worker error: {e}")
            await asyncio.sleep(1)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Connect DB & Redis + Create Table
    global r_pool, db_pool
    
    # Tunggu DB siap (simple retry)
    for _ in range(5):
        try:
            db_pool = await asyncpg.create_pool(DB_URL)
            break
        except Exception:
            print("Waiting for DB...")
            await asyncio.sleep(2)

    r_pool = redis.from_url(BROKER_URL, decode_responses=True)

    # CREATE TABLE (Dedup Logic via Constraint)
    async with db_pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id SERIAL PRIMARY KEY,
                topic VARCHAR(100),
                event_id VARCHAR(100),
                source VARCHAR(100),
                payload JSONB,
                timestamp VARCHAR(50),
                received_at TIMESTAMP DEFAULT NOW(),
                CONSTRAINT unique_event_dedup UNIQUE (topic, event_id)
            );
        """)
    
    # Jalankan background worker
    asyncio.create_task(process_queue())
    
    yield
    
    # Shutdown
    await db_pool.close()
    await r_pool.close()

app = FastAPI(lifespan=lifespan)

@app.post("/publish")
async def publish_event(event: Event):
    """Terima event -> Push ke Redis"""
    try:
        await r_pool.rpush("event_queue", event.model_dump_json())
        stats["received"] += 1
        return {"status": "queued", "event_id": event.event_id}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/stats")
async def get_stats():
    async with db_pool.acquire() as conn:
        real_count = await conn.fetchval("SELECT COUNT(*) FROM events")
    stats["unique_processed"] = real_count
    if stats["received"] < real_count:
        stats["received"] = real_count + stats["duplicate_dropped"]
    return stats

@app.get("/events")
async def get_events(topic: str = None):
    query = "SELECT topic, event_id, timestamp FROM events"
    args = []
    if topic:
        query += " WHERE topic = $1"
        args.append(topic)
    
    query += " ORDER BY id DESC LIMIT 50"
    
    async with db_pool.acquire() as conn:
        rows = await conn.fetch(query, *args)
        return [dict(row) for row in rows]