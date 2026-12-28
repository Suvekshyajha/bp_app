"""ExportRows: everything this service keeps about one user, page by page, and nothing of anyone else."""

import json
from datetime import date, datetime, timezone

import grpc
import pytest
from sqlalchemy import Boolean, Date, Integer

import records_pb2
import user_data
from common.database import UTCDateTime
from database import Base, SessionLocal


def fill(user_id: str, count: int = 1) -> None:
    """Rows in every table there is, whatever its columns are."""

    with SessionLocal() as db:
        for mapper in Base.registry.mappers:
            for n in range(count):
                values = {}
                for column in mapper.columns:
                    kind = column.type
                    values[column.key] = (
                        f"{user_id}-{column.table.name}-{n:04}" if column.primary_key else user_id if column.key == "user_id" else True if isinstance(kind, Boolean)
                        else 7 if isinstance(kind, Integer) else date(2026, 12, 28) if isinstance(kind, Date)
                        else datetime.now(timezone.utc) if isinstance(kind, UTCDateTime) else f"{user_id} {column.key} ह"
                    )
                db.add(mapper.class_(**values))
        db.commit()


async def everything(records, user_id: str, table: str, limit: int = 200) -> list[dict]:
    rows, after = [], ""
    while True:
        page = await records.ExportRows(records_pb2.ExportRowsRequest(user_id=user_id, table=table, after=after, limit=limit))
        rows += [json.loads(row) for row in page.rows]
        after = page.next
        if not after:
            return rows


@pytest.mark.asyncio
async def test_every_table_is_given_whole_and_only_the_users_own(records):
    fill("alice", 5)
    fill("bob", 2)

    for table in Base.metadata.tables:
        rows = await everything(records, "alice", table, limit=2)
        assert len({row["id"] for row in rows}) == len(rows) == 5, table
        assert "bob" not in json.dumps(rows)


@pytest.mark.asyncio
async def test_a_row_is_readable_and_holds_no_vector_and_no_user_id(records):
    fill("alice")
    row = (await everything(records, "alice", "journal_entries"))[0]

    assert row["content"] == "alice content ह" and row["entry_date"] == "2026-12-28"
    assert not {"vector", "user_id"} & set(row)


@pytest.mark.asyncio
async def test_a_page_stays_small_enough_to_send(records, monkeypatch):
    monkeypatch.setattr(user_data, "PAGE_BYTES", 1)
    fill("alice", 3)

    page = await records.ExportRows(records_pb2.ExportRowsRequest(user_id="alice", table="spaces", limit=200))
    assert len(page.rows) == 1 and page.next
    assert len(await everything(records, "alice", "spaces")) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize("user_id, table", [("", "spaces"), ("alice", "sqlite_master"), ("alice", "")])
async def test_an_unknown_table_or_no_user_is_refused(records, user_id, table):
    with pytest.raises(grpc.aio.AioRpcError) as error:
        await records.ExportRows(records_pb2.ExportRowsRequest(user_id=user_id, table=table))
    assert error.value.code() == grpc.StatusCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_erasing_a_user_empties_every_table_of_them_and_of_nobody_else(records):
    fill("alice", 3)
    fill("bob", 2)

    assert (await records.EraseUser(records_pb2.UserRequest(user_id="alice"))).deleted == 3 * len(Base.metadata.tables)
    assert (await records.EraseUser(records_pb2.UserRequest(user_id="alice"))).deleted == 0

    for table in Base.metadata.tables:
        assert await everything(records, "alice", table) == [] and len(await everything(records, "bob", table)) == 2

    with pytest.raises(grpc.aio.AioRpcError) as error:
        await records.EraseUser(records_pb2.UserRequest())
    assert error.value.code() == grpc.StatusCode.INVALID_ARGUMENT
