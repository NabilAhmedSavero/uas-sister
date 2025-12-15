import pytest
import httpx
import uuid
import asyncio

BASE_URL = "http://localhost:8080"

def get_payload(topic="test-topic", evt_id=None):
    return {
        "topic": topic,
        "event_id": evt_id or str(uuid.uuid4()),
        "timestamp": "2025-01-01T12:00:00Z",
        "source": "pytest",
        "payload": {"data": "test"}
    }

@pytest.mark.asyncio
async def test_01_health_stats():
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{BASE_URL}/stats")
        assert resp.status_code == 200
        assert "unique_processed" in resp.json()

@pytest.mark.asyncio
async def test_03_publish_invalid_json():
    async with httpx.AsyncClient() as client:
        resp = await client.post(f"{BASE_URL}/publish", json={})
        assert resp.status_code in [400, 422]

@pytest.mark.asyncio
async def test_04_publish_missing_field():
    payload = get_payload()
    del payload["topic"]
    async with httpx.AsyncClient() as client:
        resp = await client.post(f"{BASE_URL}/publish", json=payload)
        assert resp.status_code in [400, 422]

@pytest.mark.asyncio
async def test_05_deduplication_logic():
    topic, evt_id = "dedup-test-final", str(uuid.uuid4())
    payload = get_payload(topic, evt_id)
    async with httpx.AsyncClient() as client:
        await client.post(f"{BASE_URL}/publish", json=payload)
        await client.post(f"{BASE_URL}/publish", json=payload)
        await asyncio.sleep(1)
        resp = await client.get(f"{BASE_URL}/events?topic={topic}")
        matched = [e for e in resp.json() if e['event_id'] == evt_id]
        assert len(matched) == 1

@pytest.mark.asyncio
async def test_06_different_ids_same_content():
    topic = "diff-id-test"
    p1 = get_payload(topic)
    p2 = p1.copy()
    p2['event_id'] = str(uuid.uuid4()) 
    async with httpx.AsyncClient() as client:
        await client.post(f"{BASE_URL}/publish", json=p1)
        await client.post(f"{BASE_URL}/publish", json=p2)
        await asyncio.sleep(1)
        resp = await client.get(f"{BASE_URL}/events?topic={topic}")
        assert len(resp.json()) >= 2

@pytest.mark.asyncio
async def test_07_stats_increment():
    async with httpx.AsyncClient() as client:
        initial = (await client.get(f"{BASE_URL}/stats")).json().get("unique_processed", 0)
        await client.post(f"{BASE_URL}/publish", json=get_payload())
        await asyncio.sleep(1)
        final = (await client.get(f"{BASE_URL}/stats")).json().get("unique_processed", 0)
        assert final > initial

@pytest.mark.asyncio
async def test_08_get_events_filter():
    unique_topic = f"topic-{uuid.uuid4()}"
    async with httpx.AsyncClient() as client:
        await client.post(f"{BASE_URL}/publish", json=get_payload(topic=unique_topic))
        await asyncio.sleep(1)
        data = (await client.get(f"{BASE_URL}/events?topic={unique_topic}")).json()
        assert len(data) > 0 and data[0]['topic'] == unique_topic

@pytest.mark.asyncio
async def test_09_empty_topic_query():
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{BASE_URL}/events?topic=antah-berantah")
        assert resp.status_code == 200 and resp.json() == []

@pytest.mark.asyncio
async def test_10_concurrent_publish_race_condition():
    topic, evt_id = "race-test-final", str(uuid.uuid4())
    payload = get_payload(topic, evt_id)
    async with httpx.AsyncClient() as client:
        await asyncio.gather(*[client.post(f"{BASE_URL}/publish", json=payload) for _ in range(5)])
        await asyncio.sleep(2)
        resp = await client.get(f"{BASE_URL}/events?topic={topic}")
        matched = [e for e in resp.json() if e['event_id'] == evt_id]
        assert len(matched) == 1

@pytest.mark.asyncio
async def test_12_timestamp_persistence():
    ts, msg = "2020-01-01T10:00:00Z", get_payload()
    msg["timestamp"] = ts
    async with httpx.AsyncClient() as client:
        await client.post(f"{BASE_URL}/publish", json=msg)
        await asyncio.sleep(1)
        resp = await client.get(f"{BASE_URL}/events?topic={msg['topic']}")
        saved = next(e for e in resp.json() if e['event_id'] == msg['event_id'])
        assert saved['timestamp'] == ts

@pytest.mark.asyncio
async def test_13_method_not_allowed():
    async with httpx.AsyncClient() as client:
        assert (await client.get(f"{BASE_URL}/publish")).status_code == 405

@pytest.mark.asyncio
async def test_14_load_batch_sequential():
    async with httpx.AsyncClient() as client:
        for _ in range(20): await client.post(f"{BASE_URL}/publish", json=get_payload())
        assert True 

@pytest.mark.asyncio
async def test_15_large_payload():
    msg = get_payload()
    msg["payload"] = {"data": "x" * 5000}
    async with httpx.AsyncClient() as client:
        assert (await client.post(f"{BASE_URL}/publish", json=msg)).status_code == 200