"""The gRPC side of the records service: checks, calls the repositories, answers.

Every call names its user and every query below filters by that user. Another
user's id, entry or list gets the same answer as one that does not exist.
Nothing here logs record text, names or amounts.
"""

import asyncio
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

import grpc
from google.protobuf.timestamp_pb2 import Timestamp

from common import workout_detail

import date_rules
import journal_repo
import list_kinds
import records_pb2
import records_pb2_grpc
import recurring_repo
import reminder_repo
import space_repo
import study_feedback
import study_repo
import tracker_budget
import tracker_lists
import tracker_rates
import tracker_repo
import user_data
import validation
from models import JournalEntry, TrackerList

MAX_IDS = 200
MAX_MESSAGE_IDS = 1000
MAX_STUDY_CARDS_PER_SAVE = 50
MAX_STUDY_LIST = 200
MAX_REMINDER_CHARS = 200


# ---------- Converting between our data and protobuf ----------

def _stamp(value: datetime | None) -> Timestamp:
    stamp = Timestamp()

    if isinstance(value, datetime):
        stamp.FromDatetime(value if value.tzinfo else value.replace(tzinfo=timezone.utc))

    return stamp


def _moment(stamp: Timestamp) -> datetime:
    """UTC without a label, the way the database keeps and returns times."""

    return stamp.ToDatetime()


def _iso(value) -> str:
    return value.isoformat() if isinstance(value, date) else str(value or "")


def _journal(item: dict) -> records_pb2.JournalEntry:
    return records_pb2.JournalEntry(
        id=item["id"], title=item.get("title") or "", content=item.get("content") or "",
        has_content="content" in item, entry_date=_iso(item.get("entry_date")),
        preview=item.get("preview") or "", mood=item.get("mood") or 0, tags=item.get("tags") or [],
        updated_at=_stamp(item.get("updated_at")), space_id=item.get("space_id") or "",
    )


def _study(item: dict) -> records_pb2.StudyCard:
    return records_pb2.StudyCard(
        id=item["id"], document_id=item["document_id"], source_name=item["source_name"],
        chunk_index=item["chunk_index"], page=item["page"] or 0, has_page=item["page"] is not None,
        passage=item["passage"], question=item["question"], answer=item["answer"],
        topic=item["topic"], origin=item["origin"],
        due_on=_iso(item["due_on"]), interval_days=item["interval_days"], reps=item["reps"], lapses=item["lapses"],
    )


def _space(item: dict) -> records_pb2.Space:
    return records_pb2.Space(id=item["id"], name=item["name"], created_at=_stamp(item["created_at"]))


def _reminder(item: dict, user_id: str = "") -> records_pb2.Reminder:
    found = records_pb2.Reminder(
        id=item["id"], text=item["text"], day=_iso(item["day"]), time=item["time"], zone=item["zone"],
        repeat=item["repeat"], email=item["email"], late=item["late"], seen=item["seen"], user_id=user_id,
    )

    for name in ("next_at", "due_at"):
        if item[name] is not None:
            getattr(found, name).CopyFrom(_stamp(item[name]))

    return found


def _recurring(item: dict) -> records_pb2.Recurring:
    return records_pb2.Recurring(
        id=item["id"], list_id=item["list_id"], amount=item["amount"], unit=item["unit"], category=item["category"],
        repeat=item["repeat"], start=_iso(item["start"]), end=_iso(item["end"]), zone=item["zone"], paused=item["paused"],
        next=_iso(item["next"]), stopped=item["stopped"],
    )


def _detail(detail: dict | None) -> records_pb2.WorkoutDetail:
    detail = detail or {}

    return records_pb2.WorkoutDetail(
        sets=detail.get("sets") or 0, reps=detail.get("reps") or 0, weight=detail.get("weight") or "",
        weight_unit=detail.get("weight_unit") or "", minutes=detail.get("minutes") or 0,
    )


def _detail_dict(message: records_pb2.WorkoutDetail) -> dict:
    """The fields that were given (0 and empty mean "not given")."""

    return {key: value for key, value in {
        "sets": message.sets or None, "reps": message.reps or None, "weight": message.weight or None,
        "weight_unit": message.weight_unit or None, "minutes": message.minutes or None,
    }.items() if value is not None}


def _record(item: dict) -> records_pb2.Record:
    return records_pb2.Record(
        id=item["id"], amount=str(item["amount"]), unit=item["unit"] or "", category=item["category"],
        entry_date=_iso(item["date"]), list_id=item.get("list_id") or "", done=bool(item.get("done")),
        detail=_detail(item.get("detail")),
    )


def _list(item: dict) -> records_pb2.TrackerList:
    return records_pb2.TrackerList(
        id=item["id"], name=item["name"], kind=item["kind"], is_default=item["is_default"],
        count=item["count"], checklist=item["checklist"], budget=item["budget"], budget_unit=item["budget_unit"],
        space_id=item["space_id"],
    )


def _status(card: dict) -> records_pb2.BudgetStatus:
    as_of = Timestamp()
    as_of.FromDatetime(datetime.fromisoformat(card["as_of"]))

    return records_pb2.BudgetStatus(
        list_id=card["list_id"], list_name=card["list_name"], checklist=card["checklist"], budget=card["budget"],
        unit=card["unit"], spent=card["spent"], planned=card["planned"], remaining=card["remaining"],
        over=card["over"], skipped=card["skipped"], missing=card["missing"], converted=card["converted"],
        items=[records_pb2.BudgetItem(**item) for item in card["items"]],
        sentence=card["sentence"], as_of=as_of,
    )


def _decimal(text: str) -> Decimal | None:
    try:
        value = Decimal(str(text).strip())
    except (InvalidOperation, ValueError):
        return None

    return value if value.is_finite() else None


class RecordsServicer(records_pb2_grpc.RecordsServiceServicer):

    # ---------- checks shared by the calls ----------

    @staticmethod
    async def _user(request, context) -> str:
        user = (request.user_id or "").strip()

        if not user or len(user) > 128:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "user_id is required.")

        return user

    @staticmethod
    async def _range(request, context, needed: bool = True) -> tuple[date | None, date | None]:
        first, last = validation.any_day(request.date_from), validation.any_day(request.date_to)

        if (needed and (first is None or last is None)) or (request.date_from and first is None) or (request.date_to and last is None):
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid date.")

        return first, last

    # ---------- Journal ----------

    async def ListJournal(self, request, context):
        user = await self._user(request, context)
        first, last = await self._range(request, context, needed=False)
        limit = min(max(request.limit or 5, 1), 100)

        found = await asyncio.to_thread(
            journal_repo.list_entries, user, request.query[:200], first, last, limit,
            max(min(request.mood, 5), 0), request.tag[:60], request.space_id,
        )

        return records_pb2.ListJournalResponse(
            entries=[_journal(item) for item in found["items"]], total=found["total"], matched=found["matched"],
        )

    async def GetJournal(self, request, context):
        user = await self._user(request, context)

        try:
            return _journal({**await asyncio.to_thread(journal_repo.get_entry, user, request.id), "preview": ""})
        except journal_repo.EntryNotFound:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Entry not found.")

    async def SaveJournal(self, request, context):
        user = await self._user(request, context)
        entry_id, when = validation.identifier(request.id), validation.any_day(request.entry_date)

        if not entry_id or when is None:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "The entry or its date is not valid.")

        try:
            saved = await asyncio.to_thread(
                journal_repo.save_entry, user, entry_id, request.title, request.content, when,
                request.mood, list(request.tags), request.space_id,
            )
        except space_repo.SpaceNotFound:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Space not found.")
        except journal_repo.EntryNotFound:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Entry not found.")
        except journal_repo.TooManyEntries:
            await context.abort(
                grpc.StatusCode.RESOURCE_EXHAUSTED,
                f"You can keep at most {journal_repo.MAX_ENTRIES_PER_USER} journal entries.",
            )
        except ValueError:  # also InvalidEntry
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "The entry or its date is not valid.")

        return _journal(saved)

    async def SaveJournalFromChat(self, request, context):
        user = await self._user(request, context)
        entry_id, when = validation.identifier(request.id), validation.any_day(request.entry_date)

        if not entry_id or when is None:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "The entry or its date is not valid.")

        saved = await asyncio.to_thread(
            journal_repo.save_from_chat, user, entry_id, request.title, request.content, when,
            request.message_id[:validation.MAX_ID_CHARS], request.conversation_id[:validation.MAX_ID_CHARS],
        )

        return records_pb2.SaveJournalFromChatResponse(saved=saved is not None, entry=_journal(saved) if saved else None)

    async def DeleteJournal(self, request, context):
        user = await self._user(request, context)

        return records_pb2.DeletedResponse(deleted=await asyncio.to_thread(journal_repo.delete_entry, user, request.id))

    async def JournalDays(self, request, context):
        user = await self._user(request, context)
        first, last = await self._range(request, context)
        days = await asyncio.to_thread(journal_repo.day_summaries, user, first, last, request.space_id)

        return records_pb2.JournalDaysResponse(days=[
            records_pb2.JournalDay(entry_date=_iso(d["entry_date"]), count=d["count"], mood=d["mood"]) for d in days
        ])

    async def JournalEntryDays(self, request, context):
        user = await self._user(request, context)
        first, last = await self._range(request, context)

        return records_pb2.DaysResponse(
            days=[_iso(d) for d in await asyncio.to_thread(
                journal_repo.days_with_entries, user, first, last, request.space_id,
            )]
        )

    async def JournalIdsBetween(self, request, context):
        user = await self._user(request, context)
        first, last = await self._range(request, context)
        found = await asyncio.to_thread(journal_repo.ids_between, user, first, last, request.space_id)

        return records_pb2.JournalIdsResponse(items=[
            records_pb2.JournalIdPreview(id=i["id"], entry_date=_iso(i["date"]), preview=i["preview"]) for i in found
        ])

    async def JournalChangeCandidates(self, request, context):
        user = await self._user(request, context)
        day = validation.any_day(request.day)

        if request.day and day is None:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid date.")

        found = await asyncio.to_thread(journal_repo.change_candidates, user, request.conversation_id, day)

        return records_pb2.JournalChangeCandidatesResponse(candidates=[
            records_pb2.JournalCandidate(
                id=c["id"], title=c["title"], content=c["content"], entry_date=c["date"], from_this_chat=c["from_this_chat"],
            ) for c in found
        ])

    async def JournalItemsByIds(self, request, context):
        user = await self._user(request, context)
        ids = list(request.ids)[:MAX_IDS]
        found = await asyncio.to_thread(journal_repo.items_by_ids, user, ids, min(max(request.limit or 5, 1), 100))

        return records_pb2.ListJournalResponse(entries=[_journal(item) for item in found], total=len(found), matched=len(found))

    async def JournalWithoutVector(self, request, context):
        user = await self._user(request, context)
        found = await asyncio.to_thread(journal_repo.without_vector, user, min(max(request.limit or 50, 1), 200))

        return records_pb2.JournalWithoutVectorResponse(entries=[
            records_pb2.JournalToEmbed(id=e["id"], text=e["text"], updated_at=_stamp(e["updated_at"])) for e in found
        ])

    async def SetJournalVector(self, request, context):
        user = await self._user(request, context)

        if not request.vector or len(request.vector) > 200_000:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "The vector is not valid.")

        stored = await asyncio.to_thread(
            journal_repo.set_vector, user, request.id, request.vector, _moment(request.updated_at),
        )

        return records_pb2.SetJournalVectorResponse(stored=stored)

    async def JournalVectorVersions(self, request, context):
        user = await self._user(request, context)
        first, last = await self._range(request, context, needed=False)
        found = await asyncio.to_thread(journal_repo.vector_versions, user, first, last, request.space_id)

        return records_pb2.JournalVectorVersionsResponse(versions=[
            records_pb2.JournalVectorVersion(id=i, updated_at=_stamp(at)) for i, at in found
        ])

    async def ReadJournalVectors(self, request, context):
        user = await self._user(request, context)
        found = await asyncio.to_thread(journal_repo.read_vectors, user, list(request.ids)[:MAX_IDS])

        return records_pb2.ReadJournalVectorsResponse(vectors=[records_pb2.JournalVector(id=i, vector=v) for i, v in found])

    async def DropJournalForMessages(self, request, context):
        user = await self._user(request, context)
        ids = list(request.message_ids)

        if len(ids) > MAX_MESSAGE_IDS:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Too many messages.")

        return records_pb2.DropJournalForMessagesResponse(
            dropped=await asyncio.to_thread(journal_repo.drop_for_messages, user, ids)
        )

    # ---------- Tracker records ----------

    async def ListRecords(self, request, context):
        user = await self._user(request, context)
        first, last = await self._range(request, context, needed=False)
        found = await asyncio.to_thread(
            tracker_repo.list_records, user, first, last, request.category or None,
            min(max(request.limit, 0), tracker_repo.MAX_RECORDS_PER_USER), list_id=request.list_id or None,
        )

        return records_pb2.ListRecordsResponse(
            items=[_record(item) for item in found["items"]], total=found["total"], matched=found["matched"],
        )

    async def GetRecord(self, request, context):
        user = await self._user(request, context)
        found = await asyncio.to_thread(tracker_repo.get_record, user, request.id)

        return records_pb2.RecordResponse(found=found is not None, record=_record(found) if found else None)

    async def SaveRecord(self, request, context):
        user = await self._user(request, context)
        record_id = validation.identifier(request.id)
        target = await asyncio.to_thread(tracker_lists.get_list, user, request.list_id) if request.list_id else None

        if request.list_id and target is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, "List not found.")

        is_workout = bool(target and target["kind"] == "workout")
        given = _detail_dict(request.detail) if request.has_detail else {}
        detail = workout_detail.clean(given)

        # Every field given must be valid, and details belong to workout lists
        if given and (not is_workout or len(detail) < len(given)):
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "The workout details are not valid.")

        value = validation.amount(request.amount, allow_zero=bool(target and target["checklist"]) or (is_workout and bool(detail)))
        category = validation.text(request.category, validation.MAX_CATEGORY_CHARS)
        unit = validation.unit(request.unit, validation.MAX_UNIT_CHARS)
        when = validation.day(request.entry_date)

        if not record_id or value is None or not category or unit is None or when is None:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "The record is not valid.")

        kind = target["kind"] if target else "spending"
        problem = list_kinds.shape_error(kind, str(value), unit, category)

        if problem:
            await context.abort(grpc.StatusCode.FAILED_PRECONDITION, problem)

        if kind == "habit" and await self._habit_done(user, request.list_id, category, when, record_id):
            await context.abort(grpc.StatusCode.ALREADY_EXISTS, "That habit is already logged for that day.")

        saved = await asyncio.to_thread(
            tracker_repo.save_record, user, record_id, value, unit, category, when,
            request.message_id[:validation.MAX_ID_CHARS], request.conversation_id[:validation.MAX_ID_CHARS],
            replace=request.replace, list_id=request.list_id or None, detail=detail or None,
        )

        if not saved and request.replace:
            held = await asyncio.to_thread(tracker_repo.list_records, user, None, None, None, 0)

            if held["total"] >= tracker_repo.MAX_RECORDS_PER_USER:
                await context.abort(
                    grpc.StatusCode.RESOURCE_EXHAUSTED, f"You can keep at most {tracker_repo.MAX_RECORDS_PER_USER} records.",
                )

            # The id belongs to someone else: the same answer as for an id that does not exist
            await context.abort(grpc.StatusCode.NOT_FOUND, "Record not found.")

        return records_pb2.SaveRecordResponse(saved=saved)

    async def _habit_done(self, user: str, list_id: str, category: str, day, record_id: str) -> bool:
        """Whether another record of this habit exists for the day in the list (the record being saved does not count)."""

        held = await asyncio.to_thread(
            tracker_repo.list_records, user, day, day, None, tracker_repo.MAX_RECORDS_PER_USER, list_id=list_id or None,
        )

        return any(item["category"] == category and item["id"] != record_id for item in held["items"])

    async def UpdateRecord(self, request, context):
        user = await self._user(request, context)
        current = await asyncio.to_thread(tracker_repo.get_record, user, request.id)

        if current is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Record not found.")

        target = await asyncio.to_thread(tracker_lists.get_list, user, current["list_id"]) if current["list_id"] else None
        is_workout = bool(target and target["kind"] == "workout")
        fields: dict = {}
        invalid = False

        if request.has_amount:
            value = validation.amount(request.amount, allow_zero=bool(target and (target["checklist"] or is_workout)))
            invalid = invalid or value is None
            fields["amount"] = value

        if request.has_unit:
            unit = validation.unit(request.unit, validation.MAX_UNIT_CHARS)
            invalid = invalid or unit is None
            fields["unit"] = unit

        if request.has_category:
            category = validation.text(request.category, validation.MAX_CATEGORY_CHARS)
            invalid = invalid or not category
            fields["category"] = category

        if request.has_day:
            when = validation.day(request.entry_date)
            invalid = invalid or when is None
            fields["day"] = when

        if request.has_detail:
            given = _detail_dict(request.detail)
            detail = workout_detail.clean(given)
            invalid = invalid or not is_workout or len(detail) < len(given)
            fields["detail"] = detail

        kind = target["kind"] if target else "spending"

        if not invalid and kind in list_kinds.EXTRA:
            final = {
                "amount": str(fields.get("amount", current["amount"])), "unit": fields.get("unit", current["unit"]),
                "category": fields.get("category", current["category"]),
            }
            problem = list_kinds.shape_error(kind, final["amount"], final["unit"], final["category"])

            if problem:
                await context.abort(grpc.StatusCode.FAILED_PRECONDITION, problem)

            if kind == "habit" and ("category" in fields or "day" in fields):
                when = fields.get("day") or current["date"]

                if await self._habit_done(user, current["list_id"], final["category"], when, request.id):
                    await context.abort(grpc.StatusCode.ALREADY_EXISTS, "That habit is already logged for that day.")

        if invalid:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "The record is not valid.")

        changed = await asyncio.to_thread(tracker_repo.update_record, user, request.id, **fields)

        if changed is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Record not found.")

        return records_pb2.RecordResponse(found=True, record=_record(changed))

    async def SetRecordDone(self, request, context):
        user = await self._user(request, context)
        found = await asyncio.to_thread(tracker_repo.set_done, user, request.id, request.done)

        if found is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Record not found.")

        return records_pb2.RecordResponse(found=True, record=_record(found))

    async def DeleteRecord(self, request, context):
        user = await self._user(request, context)

        return records_pb2.DeletedResponse(deleted=await asyncio.to_thread(tracker_repo.delete_record, user, request.id))

    async def LatestRecordInChat(self, request, context):
        user = await self._user(request, context)
        found = await asyncio.to_thread(tracker_repo.latest_in_conversation, user, request.conversation_id)

        return records_pb2.RecordResponse(found=found is not None, record=_record(found) if found else None)

    async def FindRepeatRecord(self, request, context):
        user = await self._user(request, context)
        value, when = _decimal(request.amount), validation.any_day(request.entry_date)

        if value is None or when is None:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "The record is not valid.")

        found = await asyncio.to_thread(
            tracker_repo.find_repeat, user, request.conversation_id, value, request.unit, request.category, when,
            min(max(request.within_minutes or 10, 1), 1440),
        )

        return records_pb2.RecordResponse(found=found is not None, record=_record(found) if found else None)

    async def RecordTotals(self, request, context):
        user = await self._user(request, context)
        first, last = await self._range(request, context)
        found = await asyncio.to_thread(
            tracker_repo.totals, user, first, last, request.category or None, list_id=request.list_id or None,
        )

        return records_pb2.RecordTotalsResponse(totals=[
            records_pb2.RecordTotal(category=t["category"], unit=t["unit"], total=str(t["total"]), count=t["count"])
            for t in found
        ])

    async def RecordUnits(self, request, context):
        user = await self._user(request, context)

        return records_pb2.StringsResponse(values=await asyncio.to_thread(tracker_repo.units, user))

    async def RecordCategories(self, request, context):
        user = await self._user(request, context)

        return records_pb2.StringsResponse(values=await asyncio.to_thread(tracker_repo.categories, user))

    # ---------- Tracker lists and budgets ----------

    async def ListTrackerLists(self, request, context):
        user = await self._user(request, context)

        return records_pb2.TrackerListsResponse(
            lists=[_list(item) for item in await asyncio.to_thread(tracker_lists.all_lists, user)]
        )

    async def ExistingTrackerLists(self, request, context):
        user = await self._user(request, context)

        return records_pb2.TrackerListsResponse(
            lists=[_list(item) for item in await asyncio.to_thread(tracker_lists.existing, user)]
        )

    async def DefaultTrackerList(self, request, context):
        user = await self._user(request, context)

        return _list(await asyncio.to_thread(tracker_lists.default_list, user))

    @staticmethod
    def _one(found: dict | None) -> records_pb2.TrackerListResponse:
        return records_pb2.TrackerListResponse(found=found is not None, list=_list(found) if found else None)

    async def GetTrackerList(self, request, context):
        user = await self._user(request, context)

        return self._one(await asyncio.to_thread(tracker_lists.get_list, user, request.list_id))

    async def CreateTrackerList(self, request, context):
        user = await self._user(request, context)
        name = tracker_lists.clean_name(request.name)

        if not name or len(name) > tracker_lists.MAX_NAME_CHARS or request.kind not in tracker_lists.KINDS:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                f"A list needs a name of 1 to {tracker_lists.MAX_NAME_CHARS} characters and a kind.",
            )

        if request.kind in list_kinds.EXTRA and not list_kinds.enabled():
            await context.abort(grpc.StatusCode.FAILED_PRECONDITION, "These list types are switched off.")

        try:
            made = await asyncio.to_thread(
                tracker_lists.create_list, user, name, request.kind, request.checklist, request.space_id,
            )
        except space_repo.SpaceNotFound:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Space not found.")

        if made is None:
            held = await asyncio.to_thread(tracker_lists.all_lists, user)

            if len(held) >= tracker_lists.MAX_LISTS_PER_USER:
                await context.abort(
                    grpc.StatusCode.RESOURCE_EXHAUSTED, f"You can keep at most {tracker_lists.MAX_LISTS_PER_USER} lists.",
                )

            await context.abort(grpc.StatusCode.ALREADY_EXISTS, "You already have a list with that name.")

        return self._one(made)

    async def RenameTrackerList(self, request, context):
        user = await self._user(request, context)
        name = tracker_lists.clean_name(request.name)

        if not request.list_id or not name or len(name) > tracker_lists.MAX_NAME_CHARS:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT, f"A list needs a name of 1 to {tracker_lists.MAX_NAME_CHARS} characters.",
            )

        if not await asyncio.to_thread(tracker_lists.get_list, user, request.list_id):
            await context.abort(grpc.StatusCode.NOT_FOUND, "List not found.")

        renamed = await asyncio.to_thread(tracker_lists.rename_list, user, request.list_id, name)

        if renamed is None:
            await context.abort(grpc.StatusCode.ALREADY_EXISTS, "You already have a list with that name.")

        return self._one(renamed)

    async def DeleteTrackerList(self, request, context):
        user = await self._user(request, context)

        if not request.list_id:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "A list id is required.")

        if await asyncio.to_thread(tracker_lists.get_list, user, request.list_id) is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, "List not found.")

        return records_pb2.DeletedResponse(deleted=await asyncio.to_thread(tracker_lists.delete_list, user, request.list_id))

    async def ClearTrackerList(self, request, context):
        user = await self._user(request, context)

        if not request.list_id:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "A list id is required.")

        if not await asyncio.to_thread(tracker_lists.clear_list, user, request.list_id):
            await context.abort(grpc.StatusCode.NOT_FOUND, "List not found.")

        return records_pb2.DeletedResponse(deleted=True)

    async def SetBudget(self, request, context):
        user = await self._user(request, context)
        value = _decimal(request.amount)

        if value is None:
            return self._one(None)

        return self._one(await asyncio.to_thread(tracker_budget.set_budget, user, request.list_id, value, request.unit))

    async def ClearBudget(self, request, context):
        user = await self._user(request, context)

        return records_pb2.DeletedResponse(deleted=await asyncio.to_thread(tracker_budget.clear_budget, user, request.list_id))

    async def GetBudgetStatus(self, request, context):
        user = await self._user(request, context)
        card = await asyncio.to_thread(tracker_budget.snapshot, user, request.list_id)

        return records_pb2.BudgetStatusResponse(found=card is not None, status=_status(card) if card else None)

    # ---------- Rates ----------

    async def SetRate(self, request, context):
        user = await self._user(request, context)
        first, second = _decimal(request.amount_a), _decimal(request.amount_b)

        if first is None or second is None:
            return records_pb2.SetRateResponse(saved=False)

        return records_pb2.SetRateResponse(saved=await asyncio.to_thread(
            tracker_rates.set_rate, user, first, request.unit_a, second, request.unit_b,
        ))

    async def ListRates(self, request, context):
        user = await self._user(request, context)
        table = await asyncio.to_thread(tracker_rates.table, user)

        return records_pb2.ListRatesResponse(rates=[
            records_pb2.Rate(from_unit=a, to_unit=b, per=str(per)) for (a, b), per in sorted(table.items())
        ])

    async def UnitsInUse(self, request, context):
        user = await self._user(request, context)

        return records_pb2.StringsResponse(values=sorted(await asyncio.to_thread(tracker_rates.units_in_use, user)))

    # ---------- Study cards ----------

    @staticmethod
    async def _study_day(request, context) -> date:
        found = validation.study_today(request.today)

        if found is None:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid day.")

        return found

    @staticmethod
    async def _study_id(value: str, context, what: str) -> str:
        found = validation.identifier(value)

        if found is None:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, f"Invalid {what}.")

        return found

    async def SaveStudyCards(self, request, context):
        user = await self._user(request, context)
        document = await self._study_id(request.document_id, context, "document")
        day = await self._study_day(request, context)

        if len(request.cards) > MAX_STUDY_CARDS_PER_SAVE:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Too many cards in one call.")

        if any(validation.study_origin(item.origin) is None for item in request.cards):
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid origin.")

        cards = [
            {
                "chunk_index": item.chunk_index, "page": item.page if item.has_page else None,
                "passage": item.passage, "question": item.question, "answer": item.answer,
                "topic": item.topic, "origin": item.origin,
            }
            for item in request.cards
        ]
        saved, skipped = await asyncio.to_thread(study_repo.save_cards, user, document, request.source_name, cards, day)

        return records_pb2.SaveStudyCardsResponse(saved=saved, skipped=skipped)

    async def DueStudyCards(self, request, context):
        user = await self._user(request, context)
        day = await self._study_day(request, context)
        topic = request.topic if request.HasField("topic") else None

        if topic is not None and len(topic) > study_repo.MAX_TOPIC_CHARS:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "The topic is too long.")

        found = await asyncio.to_thread(study_repo.due, user, day, min(max(request.limit, 1), 50), topic)

        return records_pb2.StudyCardsResponse(cards=[_study(item) for item in found])

    async def ListStudyCards(self, request, context):
        user = await self._user(request, context)
        limit = min(max(request.limit, 1), MAX_STUDY_LIST)

        if request.document_id:
            document = await self._study_id(request.document_id, context, "document")
            found = await asyncio.to_thread(study_repo.for_document, user, document, limit)
        else:
            found = await asyncio.to_thread(study_repo.all_cards, user, limit)

        return records_pb2.StudyCardsResponse(cards=[_study(item) for item in found])

    async def ReviewStudyCard(self, request, context):
        user = await self._user(request, context)
        grade = validation.study_grade(request.grade)

        if grade is None:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "The grade must be again, good or easy.")

        card = await self._study_id(request.id, context, "card")
        day = await self._study_day(request, context)
        found = await asyncio.to_thread(study_repo.review, user, card, grade, day)

        if found is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Card not found.")

        return _study(found)

    async def UpdateStudyCard(self, request, context):
        user = await self._user(request, context)
        card = await self._study_id(request.id, context, "card")
        question = validation.study_text(request.question, study_repo.MAX_QUESTION_CHARS)
        answer = validation.study_text(request.answer, study_repo.MAX_ANSWER_CHARS)
        topic = validation.study_text(request.topic, study_repo.MAX_TOPIC_CHARS) or ""

        if question is None or answer is None or (request.topic.strip() and not topic):
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "The question, answer or topic is empty or too long.")

        found = await asyncio.to_thread(study_repo.update_card, user, card, question, answer, topic)

        if found is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Card not found.")

        return _study(found)

    async def StudyCounts(self, request, context):
        user = await self._user(request, context)
        day = await self._study_day(request, context)
        found = await asyncio.to_thread(study_repo.counts, user, day)

        return records_pb2.StudyCountsResponse(
            total=found["total"], due=found["due"], new=found["new"], reviewed_today=found["reviewed_today"],
        )

    async def StudyTopics(self, request, context):
        user = await self._user(request, context)
        day = await self._study_day(request, context)
        found = await asyncio.to_thread(study_repo.topics, user, day)

        return records_pb2.StudyTopicsResponse(topics=[records_pb2.StudyTopic(**item) for item in found])

    async def DeleteStudyCard(self, request, context):
        user = await self._user(request, context)
        card = await self._study_id(request.id, context, "card")

        return records_pb2.DeletedResponse(deleted=await asyncio.to_thread(study_repo.delete_card, user, card))

    async def RateStudyItem(self, request, context):
        user = await self._user(request, context)
        item = await self._study_id(request.id, context, "item")

        if not study_feedback.valid(request.kind, request.rating, request.reason):
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid rating.")

        if not await asyncio.to_thread(study_feedback.rate, user, request.kind, item, request.rating, request.reason):
            await context.abort(grpc.StatusCode.NOT_FOUND, "Card not found.")

        return records_pb2.RateStudyItemResponse()

    async def StudyRatingReasons(self, request, context):
        user = await self._user(request, context)

        if request.kind not in study_feedback.KINDS:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid kind.")

        found = await asyncio.to_thread(study_feedback.reasons, user, request.kind)

        return records_pb2.StudyRatingReasonsResponse(
            reasons=[records_pb2.StudyReasonCount(reason=reason, count=count) for reason, count in found],
        )

    async def DeleteStudyCardsForDocument(self, request, context):
        user = await self._user(request, context)
        document = await self._study_id(request.document_id, context, "document")

        return records_pb2.DeletedCountResponse(
            deleted=await asyncio.to_thread(study_repo.delete_for_document, user, document),
        )

    # ---------- Spaces ----------

    @staticmethod
    async def _space_id(request, context) -> str:
        found = validation.identifier(request.id)

        if found is None:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid space.")

        return found

    @staticmethod
    async def _write_space(write, user: str, space: str, name: str, context) -> records_pb2.Space:
        """Create or rename, with the reason when it is refused."""

        try:
            found = await asyncio.to_thread(write, user, space, name)
        except space_repo.InvalidName:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                f"A space needs a name of 1 to {validation.MAX_SPACE_NAME_CHARS} characters.",
            )
        except space_repo.NameTaken:
            await context.abort(grpc.StatusCode.ALREADY_EXISTS, "You already have a space with that name.")
        except space_repo.TooManySpaces:
            await context.abort(
                grpc.StatusCode.RESOURCE_EXHAUSTED,
                f"You can have at most {space_repo.MAX_SPACES_PER_USER} spaces.",
            )

        if found is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Space not found.")

        return _space(found)

    async def CreateSpace(self, request, context):
        user = await self._user(request, context)
        space = await self._space_id(request, context)

        return await self._write_space(space_repo.create, user, space, request.name, context)

    async def RenameSpace(self, request, context):
        user = await self._user(request, context)
        space = await self._space_id(request, context)

        return await self._write_space(space_repo.rename, user, space, request.name, context)

    async def ListSpaces(self, request, context):
        user = await self._user(request, context)
        found = await asyncio.to_thread(space_repo.list_all, user)

        return records_pb2.ListSpacesResponse(spaces=[_space(item) for item in found])

    async def GetSpace(self, request, context):
        user = await self._user(request, context)
        space = await self._space_id(request, context)
        found = await asyncio.to_thread(space_repo.get, user, space)

        if found is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Space not found.")

        return _space(found)

    async def _move(self, model, what: str, request, context) -> records_pb2.MoveToSpaceResponse:
        user = await self._user(request, context)

        try:
            moved = await asyncio.to_thread(space_repo.move, model, user, request.id, request.space_id)
        except space_repo.SpaceNotFound:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Space not found.")

        if not moved:
            await context.abort(grpc.StatusCode.NOT_FOUND, f"{what} not found.")

        return records_pb2.MoveToSpaceResponse()

    async def MoveTrackerList(self, request, context):
        return await self._move(TrackerList, "List", request, context)

    async def MoveJournalEntry(self, request, context):
        return await self._move(JournalEntry, "Entry", request, context)

    async def DeleteSpace(self, request, context):
        user = await self._user(request, context)
        space = await self._space_id(request, context)

        return records_pb2.DeletedResponse(deleted=await asyncio.to_thread(space_repo.delete, user, space))

    # ---------- Reminders ----------

    async def SaveReminder(self, request, context):
        user = await self._user(request, context)
        values = {
            "id": validation.identifier(request.id),
            "text": validation.study_text(request.text, MAX_REMINDER_CHARS),
            "day": validation.future_day(request.day, begun=request.repeat != "none"),
            "time": date_rules.clock(request.time) and request.time,
            "zone": date_rules.zone(request.zone) and request.zone,
            "repeat": request.repeat if request.repeat in date_rules.REPEATS else None,
        }
        wrong = next((name for name, value in values.items() if value is None), None)

        if wrong:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, f"The {wrong} of the reminder is not valid.")

        try:
            found = await asyncio.to_thread(reminder_repo.save, user, *values.values(), request.email)
        except reminder_repo.AlreadyOver:
            await context.abort(grpc.StatusCode.FAILED_PRECONDITION, "That time has already passed.")
        except reminder_repo.TooMany:
            await context.abort(
                grpc.StatusCode.RESOURCE_EXHAUSTED,
                f"You can have at most {reminder_repo.MAX_REMINDERS_PER_USER} reminders.",
            )

        if found is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Reminder not found.")

        return _reminder(found)

    async def ListReminders(self, request, context):
        user = await self._user(request, context)
        found = await asyncio.to_thread(reminder_repo.list_all, user)

        return records_pb2.RemindersResponse(reminders=[_reminder(item) for item in found])

    async def DeleteReminder(self, request, context):
        user = await self._user(request, context)

        return records_pb2.DeletedResponse(deleted=await asyncio.to_thread(reminder_repo.delete, user, request.id))

    async def SeeReminder(self, request, context):
        user = await self._user(request, context)
        seen = await asyncio.to_thread(reminder_repo.mark_seen, user, request.id, _moment(request.due_at))

        return records_pb2.DeletedResponse(deleted=seen)

    async def ClaimDueReminders(self, request, context):
        found = await asyncio.to_thread(reminder_repo.claim_due)

        return records_pb2.RemindersResponse(reminders=[_reminder(item, item["user_id"]) for item in found])

    async def SaveRecurring(self, request, context):
        user = await self._user(request, context)
        values = {
            "id": validation.identifier(request.id),
            "list": validation.identifier(request.list_id),
            "amount": validation.amount(request.amount),
            "unit": validation.unit(request.unit, validation.MAX_UNIT_CHARS),
            "category": validation.text(request.category, validation.MAX_CATEGORY_CHARS) or None,
            "repeat": request.repeat if request.repeat in date_rules.REPEATS and request.repeat != "none" else None,
            "start": validation.rule_day(request.start),
            "end": validation.rule_day(request.end) if request.end else "",
            "zone": date_rules.zone(request.zone) and request.zone,
        }
        wrong = next((name for name, value in values.items() if value is None), None)

        if wrong:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, f"The {wrong} of the recurring expense is not valid.")

        try:
            found = await asyncio.to_thread(
                recurring_repo.save, user, values["id"], list_id=values["list"], amount=values["amount"],
                unit=values["unit"], category=values["category"], repeat=values["repeat"], start=values["start"],
                end=values["end"] or None, zone=values["zone"], paused=request.paused,
            )
        except recurring_repo.NoList:
            await context.abort(grpc.StatusCode.NOT_FOUND, "List not found.")
        except recurring_repo.NeverDue:
            await context.abort(grpc.StatusCode.FAILED_PRECONDITION, "There is no day left before the end date.")
        except recurring_repo.TooMany:
            await context.abort(
                grpc.StatusCode.RESOURCE_EXHAUSTED,
                f"You can have at most {recurring_repo.MAX_RULES_PER_USER} recurring expenses.",
            )

        if found is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Not found.")

        return _recurring(found)

    async def ListRecurring(self, request, context):
        user = await self._user(request, context)

        return records_pb2.RecurringResponse(
            rules=[_recurring(item) for item in await asyncio.to_thread(recurring_repo.list_all, user)]
        )

    async def DeleteRecurring(self, request, context):
        user = await self._user(request, context)

        return records_pb2.DeletedResponse(deleted=await asyncio.to_thread(recurring_repo.delete, user, request.id))

    async def AddDueRecurring(self, request, context):
        return records_pb2.ChangedUsersResponse(user_ids=await asyncio.to_thread(recurring_repo.add_due))

    async def ExportRows(self, request, context):
        user = await self._user(request, context)

        if request.table not in user_data.tables():
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Unknown table.")

        rows, after = await asyncio.to_thread(user_data.rows, user, request.table, request.after, request.limit)

        return records_pb2.ExportRowsResponse(rows=rows, next=after)

    async def EraseUser(self, request, context):
        user = await self._user(request, context)

        return records_pb2.DeletedCountResponse(deleted=await asyncio.to_thread(user_data.erase, user))

    async def Health(self, request, context):
        return records_pb2.HealthResponse(ok=True)
