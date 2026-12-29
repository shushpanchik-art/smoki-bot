"""U6.5 — тесты userbot.process_due_stories (публикация мокается)."""
import pytest
from types import SimpleNamespace
from unittest.mock import AsyncMock

import userbot
from db import database


@pytest.mark.asyncio
@pytest.mark.parametrize("target", ["channel", "flood"])
async def test_publish_story_constructs_public_request(monkeypatch, target):
    from telethon.tl.functions.stories import SendStoryRequest
    from telethon.tl.types import InputFile, InputPeerSelf, InputPrivacyValueAllowAll

    monkeypatch.setattr(userbot.config, "CHANNEL_ID", "test-channel")
    monkeypatch.setattr(userbot.config, "STORY_FLOOD_CHANNEL", "test-flood")
    client = AsyncMock()
    client.get_input_entity.return_value = InputPeerSelf()
    client.upload_file.return_value = InputFile(
        id=1, parts=1, name="synthetic.png", md5_checksum=""
    )
    client.return_value = SimpleNamespace(
        updates=[SimpleNamespace(story=SimpleNamespace(id=777))]
    )
    job = {"id": 1, "target": target, "image_path": "synthetic.png", "caption": "x" * 2100}

    assert await userbot._publish_story(client, job) == 777
    request = client.await_args.args[0]
    assert isinstance(request, SendStoryRequest)
    assert len(request.privacy_rules) == 1
    assert isinstance(request.privacy_rules[0], InputPrivacyValueAllowAll)
    assert request.period == 86400
    assert request.caption == "x" * 2048
    assert bytes(request)
    client.get_input_entity.assert_awaited_once_with(
        "test-flood" if target == "flood" else "test-channel"
    )
    client.upload_file.assert_awaited_once_with("synthetic.png")


@pytest.mark.asyncio
async def test_publishes_approved_due(tmp_db, monkeypatch):
    await database.init_db()
    jid = await database.add_story_job(
        target="channel", image_path="/tmp/a.png",
        caption="факт", publish_at="2000-01-01T00:00:00+00:00",
    )
    await database.update_story_job(jid, status="approved")

    calls = {}

    async def fake_publish(client, job):
        calls["job_id"] = int(job["id"])
        return 777

    monkeypatch.setattr(userbot, "_publish_story", fake_publish)
    n = await userbot.process_due_stories(client=object())

    assert n == 1
    assert calls["job_id"] == jid
    row = await database.get_story_job(jid)
    assert row["status"] == "published"
    assert row["story_msg_id"] == 777


@pytest.mark.asyncio
async def test_skips_when_no_due(tmp_db, monkeypatch):
    await database.init_db()
    # pending — не approved: publish не должен вызываться
    await database.add_story_job(
        target="channel", image_path="/tmp/a.png", caption="x")

    async def boom(client, job):
        raise AssertionError("не должно вызываться")

    monkeypatch.setattr(userbot, "_publish_story", boom)
    assert await userbot.process_due_stories(client=object()) == 0


@pytest.mark.asyncio
async def test_error_marks_status_error(tmp_db, monkeypatch):
    await database.init_db()
    jid = await database.add_story_job(
        target="channel", image_path="/tmp/a.png",
        caption="x", publish_at="2000-01-01T00:00:00+00:00",
    )
    await database.update_story_job(jid, status="approved")

    async def boom(client, job):
        raise RuntimeError("api down")

    monkeypatch.setattr(userbot, "_publish_story", boom)
    n = await userbot.process_due_stories(client=object())

    assert n == 0
    row = await database.get_story_job(jid)
    assert row["status"] == "error"


def test_extract_story_id_variants():
    class _Story:
        id = 42

    class _Upd:
        story = _Story()

    class _Res:
        updates = [_Upd()]

    assert userbot._extract_story_id(_Res()) == 42

    class _Flat:
        id = 9
        updates = None

    assert userbot._extract_story_id(_Flat()) == 9

    class _None:
        updates = None
        id = None

    assert userbot._extract_story_id(_None()) is None
