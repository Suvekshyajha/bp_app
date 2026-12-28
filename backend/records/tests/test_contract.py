"""The shape of the contract: every call the chat and the pages need, and no floats."""

import records_pb2
import records_pb2_grpc

EXPECTED_RPCS = {
    # journal
    "ListJournal", "GetJournal", "SaveJournal", "SaveJournalFromChat", "DeleteJournal", "JournalDays",
    "JournalEntryDays", "JournalIdsBetween", "JournalChangeCandidates", "JournalItemsByIds",
    "JournalWithoutVector", "SetJournalVector", "JournalVectorVersions", "ReadJournalVectors",
    "DropJournalForMessages",
    # records
    "ListRecords", "GetRecord", "SaveRecord", "UpdateRecord", "SetRecordDone", "DeleteRecord",
    "LatestRecordInChat", "FindRepeatRecord", "RecordTotals", "RecordUnits", "RecordCategories",
    # lists and budgets
    "ListTrackerLists", "ExistingTrackerLists", "DefaultTrackerList", "GetTrackerList", "CreateTrackerList",
    "RenameTrackerList", "DeleteTrackerList", "ClearTrackerList", "SetBudget", "ClearBudget", "GetBudgetStatus",
    # rates
    "SetRate", "ListRates", "UnitsInUse",
    # study cards
    "SaveStudyCards", "DueStudyCards", "ListStudyCards", "ReviewStudyCard", "StudyCounts", "StudyTopics", "DeleteStudyCard",
    "DeleteStudyCardsForDocument", "UpdateStudyCard", "RateStudyItem", "StudyRatingReasons",
    # spaces
    "CreateSpace", "ListSpaces", "GetSpace", "RenameSpace", "DeleteSpace", "MoveTrackerList", "MoveJournalEntry",
    # reminders
    "SaveReminder", "ListReminders", "DeleteReminder", "SeeReminder", "ClaimDueReminders",
    # recurring expenses
    "SaveRecurring", "ListRecurring", "DeleteRecurring", "AddDueRecurring",
    # the download of a user's data, and the end of an account
    "ExportRows", "EraseUser",
    "Health",
}


def test_every_call_exists_on_the_service():
    service = records_pb2.DESCRIPTOR.services_by_name["RecordsService"]

    assert {method.name for method in service.methods} == EXPECTED_RPCS


def test_the_generated_server_and_client_have_every_call():
    for name in EXPECTED_RPCS:
        assert hasattr(records_pb2_grpc.RecordsServiceServicer, name)


def test_money_is_never_a_float():
    from google.protobuf.descriptor import FieldDescriptor

    floats = []

    for message in records_pb2.DESCRIPTOR.message_types_by_name.values():
        for field in message.fields:
            if field.type in (FieldDescriptor.TYPE_FLOAT, FieldDescriptor.TYPE_DOUBLE):
                floats.append(f"{message.name}.{field.name}")

    # The one allowed float is the day's average mood on the calendar (a 1-5 score, not money)
    assert floats == ["JournalDay.mood"]


def test_every_request_names_its_user():
    service = records_pb2.DESCRIPTOR.services_by_name["RecordsService"]

    for method in service.methods:
        if method.name in ("Health", "ClaimDueReminders", "AddDueRecurring"):  # the last two are for all users: the relay refuses them
            continue

        assert "user_id" in method.input_type.fields_by_name, method.name
