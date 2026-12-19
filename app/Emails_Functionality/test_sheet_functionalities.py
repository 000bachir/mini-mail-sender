import logging
from typing import Counter
from unittest.mock import MagicMock, patch

import pytest

# Adjust this import to wherever the class lives in your project
from functionalities import (
    COLUMN_MAP,
    CREDENTIALS_FILE,
    GOOGLE_SHEET_MIMETYPE,
    SCOPES,
    SheetFunctionalities,
)

MODULE = "functionalities"


@pytest.fixture
def sf():
    """Quiet instance: logging disabled."""
    return SheetFunctionalities(enable_logging=False)


@pytest.fixture
def sf_logging():
    """Instance with logging on, for tests that assert on log output."""
    return SheetFunctionalities(enable_logging=True)


# --------------------------------------------------------------------------
# __init__
# --------------------------------------------------------------------------
def test_logging_disabled_silences_logger():
    inst = SheetFunctionalities(enable_logging=False)
    assert inst.logger.level > logging.CRITICAL


# --------------------------------------------------------------------------
# normalize_headers
# --------------------------------------------------------------------------
def test_normalize_headers_maps_recognized_columns(sf):
    result = sf.normalize_headers(["email", "full_name", "category"])
    assert result == {0: "email", 1: "full_name", 2: "category"}


def test_normalize_headers_is_case_and_whitespace_insensitive(sf):
    result = sf.normalize_headers(["  EMAIL ", "Full_Name", "COUNTRY"])
    assert result == {0: "email", 1: "full_name", 2: "country"}


def test_normalize_headers_skips_none_but_keeps_original_indexes(sf):
    result = sf.normalize_headers([None, "email", None, "language"])
    assert result == {1: "email", 3: "language"}


def test_normalize_headers_ignores_unrecognized(sf):
    result = sf.normalize_headers(["email", "favorite color"])
    assert result == {0: "email"}


def test_normalize_headers_empty_input(sf):
    assert sf.normalize_headers([]) == {}


def test_normalize_headers_includes_every_column_map_entry(sf):
    result = sf.normalize_headers(list(COLUMN_MAP.keys()))
    assert set(result.values()) == set(COLUMN_MAP.values())


def test_normalize_headers_logs_unrecognized(sf_logging, caplog):
    with caplog.at_level(logging.INFO, logger=MODULE):
        sf_logging.normalize_headers(["email", "mystery"])
    assert "mystery" in caplog.text


def test_normalize_headers_warns_about_missing_columns(sf_logging, caplog):
    with caplog.at_level(logging.INFO, logger=MODULE):
        sf_logging.normalize_headers(["email"])
    assert "Expected columns not found" in caplog.text


# --------------------------------------------------------------------------
# credentials / service builders
# --------------------------------------------------------------------------
@patch(f"{MODULE}.Credentials.from_service_account_file")
def test_get_credentials_uses_configured_file_and_scopes(mock_from_file, sf):
    result = sf.get_credentials()
    mock_from_file.assert_called_once_with(CREDENTIALS_FILE, scopes=SCOPES)
    assert result is mock_from_file.return_value


@patch(f"{MODULE}.build")
@patch(f"{MODULE}.Credentials.from_service_account_file")
def test_get_drive_service_builds_drive_v3(mock_from_file, mock_build, sf):
    result = sf.get_drive_service()
    mock_build.assert_called_once_with(
        "drive", "v3", credentials=mock_from_file.return_value, always_use_jwt_access=False
    )
    assert result is mock_build.return_value


@patch(f"{MODULE}.build")
@patch(f"{MODULE}.Credentials.from_service_account_file")
def test_get_sheets_service_builds_sheets_v4(mock_from_file, mock_build, sf):
    result = sf.get_sheets_service()
    mock_build.assert_called_once_with(
        "sheets", "v4", credentials=mock_from_file.return_value
    )
    assert result is mock_build.return_value


# --------------------------------------------------------------------------
# find_file
# --------------------------------------------------------------------------
def make_drive(files):
    drive = MagicMock()
    drive.files.return_value.list.return_value.execute.return_value = {"files": files}
    return drive


def test_find_file_returns_the_match(sf):
    meta = {"id": "abc", "name": "test_contacts", "mimeType": GOOGLE_SHEET_MIMETYPE}
    assert sf.find_file(make_drive([meta]), "test_contacts") == meta


def test_find_file_returns_first_when_multiple(sf):
    first = {"id": "1", "mimeType": GOOGLE_SHEET_MIMETYPE}
    second = {"id": "2", "mimeType": GOOGLE_SHEET_MIMETYPE}
    assert sf.find_file(make_drive([first, second]), "dup") == first


def test_find_file_raises_when_nothing_found(sf):
    with pytest.raises(FileNotFoundError):
        sf.find_file(make_drive([]), "ghost")


def test_find_file_query_filters_name_mimetype_and_trash(sf):
    drive = make_drive([{"id": "1", "mimeType": GOOGLE_SHEET_MIMETYPE}])
    sf.find_file(drive, "test_contacts")
    query = drive.files.return_value.list.call_args.kwargs["q"]
    assert "name='test_contacts'" in query
    assert f"mimeType='{GOOGLE_SHEET_MIMETYPE}'" in query
    assert "trashed=false" in query


# --------------------------------------------------------------------------
# read_google_sheet
# --------------------------------------------------------------------------
def make_sheets(sheets_meta, values):
    svc = MagicMock()
    ss = svc.spreadsheets.return_value
    ss.get.return_value.execute.return_value = {"sheets": sheets_meta}
    ss.values.return_value.get.return_value.execute.return_value = {"values": values}
    return svc


def test_read_google_sheet_returns_rows_from_first_sheet(sf):
    rows = [["email", "category"], ["a@x.com", "vip"]]
    svc = make_sheets([{"properties": {"title": "Contacts"}}, {"properties": {"title": "Other"}}], rows)

    assert sf.read_google_sheet(svc, "sheet-id") == rows

    svc.spreadsheets.return_value.values.return_value.get.assert_called_once_with(
        spreadsheetId="sheet-id", range="Contacts"
    )


def test_read_google_sheet_raises_when_no_sheets(sf):
    with pytest.raises(ValueError):
        sf.read_google_sheet(make_sheets([], []), "sheet-id")


def test_read_google_sheet_returns_empty_list_when_no_values(sf):
    svc = make_sheets([{"properties": {"title": "Empty"}}], [])
    svc.spreadsheets.return_value.values.return_value.get.return_value.execute.return_value = {}
    assert sf.read_google_sheet(svc, "sheet-id") == []


# --------------------------------------------------------------------------
# listing_emails
# --------------------------------------------------------------------------
def test_listing_emails_returns_only_filled_emails(sf):
    rows = [["a@x.com"], [""], ["b@x.com"], []]
    assert sf.listing_emails(rows, {0: "email"}) == ["a@x.com", "b@x.com"]


def test_listing_emails_strips_whitespace(sf):
    assert sf.listing_emails([["  a@x.com \n"]], {0: "email"}) == ["a@x.com"]


def test_listing_emails_skips_whitespace_only_cells(sf):
    assert sf.listing_emails([["   "], ["a@x.com"]], {0: "email"}) == ["a@x.com"]


def test_listing_emails_uses_mapped_index_not_position(sf):
    assert sf.listing_emails([["Ann", "a@x.com"]], {0: "full_name", 1: "email"}) == ["a@x.com"]


def test_listing_emails_without_email_column_returns_empty_list(sf):
    assert sf.listing_emails([["Ann"]], {0: "full_name"}) == []


def test_listing_emails_with_no_rows_returns_empty_list(sf):
    assert sf.listing_emails([], {0: "email"}) == []


def test_listing_emails_does_not_print(sf, capsys):
    sf.listing_emails([["a@x.com"]], {0: "email"})
    assert capsys.readouterr().out == ""


def test_listing_emails_warns_when_email_column_missing(sf_logging, caplog):
    with caplog.at_level(logging.WARNING, logger=MODULE):
        sf_logging.listing_emails([["Ann"]], {0: "full_name"})
    assert "CHECK HEADERS/COLUMN_MAP" in caplog.text


# --------------------------------------------------------------------------
# grab_emails_by_* (category / language / source / country)
# --------------------------------------------------------------------------
FILTERS = [
    ("grab_emails_by_category", "category"),
    ("grab_emails_by_language", "language"),
    ("grab_emails_by_source", "source"),
    ("grab_emails_by_country", "country"),
]

ROWS = [
    ["a@x.com", "Match"],        # exact (case differs)
    ["b@x.com", "other"],        # different value
    ["c@x.com", "  match "],     # whitespace around value
    ["", "match"],               # no email
    ["d@x.com", ""],             # no value
    ["e@x.com"],                 # short row (trailing cells trimmed by Sheets API)
    ["  f@x.com ", "match"],     # whitespace around the email itself
]


@pytest.mark.parametrize("method, field", FILTERS)
def test_filter_matches_case_and_whitespace_insensitively(sf, method, field):
    result = getattr(sf, method)(ROWS, {0: "email", 1: field}, "MATCH")
    assert result == ["a@x.com", "c@x.com", "f@x.com"]


@pytest.mark.parametrize("method, field", FILTERS)
def test_filter_strips_whitespace_from_returned_emails(sf, method, field):
    result = getattr(sf, method)([["  a@x.com \n", "match"]], {0: "email", 1: field}, "match")
    assert result == ["a@x.com"]


@pytest.mark.parametrize("method, field", FILTERS)
def test_filter_preserves_row_order(sf, method, field):
    rows = [["z@x.com", "m"], ["a@x.com", "m"], ["m@x.com", "m"]]
    result = getattr(sf, method)(rows, {0: "email", 1: field}, "m")
    assert result == ["z@x.com", "a@x.com", "m@x.com"]


@pytest.mark.parametrize("method, field", FILTERS)
def test_filter_no_match_returns_empty_list(sf, method, field):
    assert getattr(sf, method)(ROWS, {0: "email", 1: field}, "nope") == []


@pytest.mark.parametrize("method, field", FILTERS)
def test_filter_with_no_rows_returns_empty_list(sf, method, field):
    assert getattr(sf, method)([], {0: "email", 1: field}, "match") == []


@pytest.mark.parametrize("method, field", FILTERS)
def test_filter_without_email_column_returns_empty_list(sf, method, field):
    assert getattr(sf, method)(ROWS, {1: field}, "match") == []


@pytest.mark.parametrize("method, field", FILTERS)
def test_filter_without_filter_column_returns_empty_list(sf, method, field):
    assert getattr(sf, method)(ROWS, {0: "email"}, "match") == []


@pytest.mark.parametrize("method, field", FILTERS)
def test_filter_respects_non_default_column_positions(sf, method, field):
    rows = [["match", "x", "a@x.com"], ["other", "x", "b@x.com"]]
    assert getattr(sf, method)(rows, {0: field, 2: "email"}, "match") == ["a@x.com"]


@pytest.mark.parametrize("method, field", FILTERS)
def test_filter_does_not_print(sf, capsys, method, field):
    getattr(sf, method)(ROWS, {0: "email", 1: field}, "match")
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("method, field", FILTERS)
def test_filter_missing_email_column_logs_warning(sf_logging, caplog, method, field):
    with caplog.at_level(logging.WARNING, logger=MODULE):
        getattr(sf_logging, method)(ROWS, {1: field}, "match")
    assert "Email column not found" in caplog.text


# --------------------------------------------------------------------------
# End-to-end (mocked API): header row -> normalize -> filter
# --------------------------------------------------------------------------
# def test_pipeline_header_row_to_filtered_emails(sf):
#     sheet_rows = [
#         ["Email", "Full_Name", "Category", "Language", "Country"],
#         ["a@x.com", "Ann", "vip", "fr", "DZ"],
#         ["b@x.com", "Bob", "lead", "en"],         # trailing Country cell trimmed
#         ["c@x.com", "Cy", "VIP", "ar", "dz"],
#     ]
#     column_map = sf.normalize_headers(sheet_rows[0])
#     data_rows = sheet_rows[1:]                     # header must be excluded
#
#     assert sf.listing_emails(data_rows, column_map) == ["a@x.com", "b@x.com", "c@x.com"]
#     assert sf.grab_emails_by_category(data_rows, column_map, "vip") == ["a@x.com", "c@x.com"]
#     assert sf.grab_emails_by_language(data_rows, column_map, "EN") == ["b@x.com"]
#     assert sf.grab_emails_by_country(data_rows, column_map, "DZ") == ["a@x.com", "c@x.com"]
#     assert sf.grab_emails_by_source(data_rows, column_map, "web") == []   # no source column
#


# --------------------------------------------------------------------------
# job titles test 
# --------------------------------------------------------------------------
JOB_ROWS = [
    ["a@x.com", "Software Engineer"],
    ["b@x.com", "Engineer"],
    ["c@x.com", "  software engineer  "],
    ["d@x.com", "Senior Software Engineer"],
    ["e@x.com", "Software Engineering Manager"],
]
JOB_MAP = {0: "email", 1: "job title"}


def test_job_title_multi_word_match_is_case_insensitive(sf):
    result = sf.grab_emails_by_job_titles(JOB_ROWS, JOB_MAP, "SOFTWARE ENGINEER")
    assert result == ["a@x.com", "c@x.com"]


def test_job_title_match_is_exact_not_substring(sf):
    """'Engineer' must not pull in 'Software Engineer' / 'Senior Software Engineer'."""
    assert sf.grab_emails_by_job_titles(JOB_ROWS, JOB_MAP, "Engineer") == ["b@x.com"]


def test_job_title_search_value_is_stripped(sf):
    assert sf.grab_emails_by_job_titles(JOB_ROWS, JOB_MAP, "  Engineer  ") == ["b@x.com"]


def test_job_title_non_string_cell_does_not_crash(sf):
    rows = [["a@x.com", 42], ["b@x.com", "42"]]
    assert sf.grab_emails_by_job_titles(rows, JOB_MAP, "42") == ["a@x.com", "b@x.com"]


@pytest.mark.parametrize(
    "method, field",
    [
        ("grab_emails_by_category", "category"),
        ("grab_emails_by_language", "language"),
        ("grab_emails_by_source", "source"),
        ("grab_emails_by_country", "country"),
        ("grab_emails_by_job_titles", "job title"),
    ],
)
def test_missing_filter_column_warning_names_the_right_column(sf_logging, caplog, method, field):
    with caplog.at_level(logging.WARNING, logger=MODULE):
        getattr(sf_logging, method)(ROWS, {0: "email"}, "match")
    assert field.split("_")[0] in caplog.text.lower()


# --------------------------------------------------------------------------
# End-to-end (mocked API): header row -> normalize -> filter
# --------------------------------------------------------------------------
def test_pipeline_header_row_to_filtered_emails_first(sf):
    sheet_rows = [
        ["Email", "Full_Name", "Category", "Language", "Country", "Job Title"],
        ["a@x.com", "Ann", "vip", "fr", "DZ", "Engineer"],
        ["b@x.com", "Bob", "lead", "en"],         # trailing Country + Job_Title cells trimmed
        ["c@x.com", "Cy", "VIP", "ar", "dz", "engineer"],
    ]
    column_map = sf.normalize_headers(sheet_rows[0])
    data_rows = sheet_rows[1:]                     # header must be excluded

    assert sf.listing_emails(data_rows, column_map) == ["a@x.com", "b@x.com", "c@x.com"]
    assert sf.grab_emails_by_category(data_rows, column_map, "vip") == ["a@x.com", "c@x.com"]
    assert sf.grab_emails_by_language(data_rows, column_map, "EN") == ["b@x.com"]
    assert sf.grab_emails_by_country(data_rows, column_map, "DZ") == ["a@x.com", "c@x.com"]
    assert sf.grab_emails_by_source(data_rows, column_map, "web") == []   # no source column
    assert sf.grab_emails_by_job_titles(data_rows, column_map, "ENGINEER") == ["a@x.com", "c@x.com"]
# --------------------------------------------------------------------------
# Grab email by country and category : 
# --------------------------------------------------------------------------
CC_MAP = {0 : "email" , 1 : "country" , 2 : "category"}


CC_ROWS = [
    ["a@x.com", "DZ", "vip"],           # both match
    ["b@x.com", "DZ", "lead"],          # country only
    ["c@x.com", "US", "vip"],           # category only
    ["  D@x.com ", "  dz ", " VIP "],   # both match, messy cells
    ["", "DZ", "vip"],                  # no email
    ["   ", "DZ", "vip"],               # whitespace-only email
    ["e@x.com", "", "vip"],             # no country
    ["f@x.com", "DZ", ""],              # no category
    ["g@x.com", "DZ"],                  # short row (category cell trimmed by Sheets)
]
CC_EXPECTED = [("a@x.com", "DZ", "vip"), ("D@x.com", "dz", "VIP")]


def test_cc_returns_email_country_category_tuples(sf) : 
    result = sf.grab_emails_by_category_and_country(
        CC_ROWS , CC_MAP , country="dz" , category="vip"
    )
    assert result == CC_EXPECTED


def test_cc_cell_values_are_matched_case_insensitively_and_stripped(sf): 
    """Row 'D@x.com' has ' VIP ' / '  dz ' in the sheet and still matches."""
    result = sf.grab_emails_by_category_and_country(
    CC_ROWS , CC_MAP , country="Dz" , category="Vip")
    assert ("D@x.com" , "dz" , "VIP") in result

def test_search_value_are_stripped(sf):
    result = sf.grab_emails_by_category_and_country(
        CC_ROWS , CC_MAP , country=" Dz " , category=" Vip  "
    )
    assert result == CC_EXPECTED


def test_cc_both_criteria_must_match(sf) : 
    f = sf.grab_emails_by_category_and_country
    assert f(CC_ROWS , CC_MAP , country="dz" , category="lead") == [("b@x.com" , "DZ" , "lead")]
    assert f(CC_ROWS , CC_MAP , country="us" , category="vip") == [(
        "c@x.com" , "US" , "vip"
    )]
    assert f(CC_ROWS , CC_MAP , country="us" , category="lead") == []


def test_cc_returned_email_is_stripped_but_keeps_its_case(sf):
    result = sf.grab_emails_by_category_and_country(
        [["  Ann@X.com \n", "DZ", "vip"]], CC_MAP, country="dz", category="vip"
    )
    assert result == [("Ann@X.com", "DZ", "vip")]


def test_cc_preserve_row_order(sf) : 
    rows = [["z@x.com" , "dz" , "vip"] , ["a@x.com" , "dz" , "vip"],["m@x.com","dz","vip"]]
    result = sf.grab_emails_by_category_and_country(
        rows , CC_MAP , country="dz" , category="vip"
    )
    assert [r[0] for r in result] == ["z@x.com" , "a@x.com" , "m@x.com"]


def test_cc_non_string_cells_do_not_crash(sf):
    result = sf.grab_emails_by_category_and_country(
        [["a@x.com", 213, 7]], CC_MAP, country="213", category="7"
    )
    assert result == [("a@x.com", "213", "7")]



def test_cc_respects_non_default_colum_position(sf) : 
    column_map = {0 : "category" , 1 : "email" , 2 : "country"}
    rows = [["vip" , "a@x.com" , "DZ"],["lead" , "b@x.com" , "DZ"]]
    result = sf.grab_emails_by_category_and_country(
        rows , column_map , country="dz" , category="vip"
    )
    assert result == [("a@x.com","DZ","vip")]


def test_cc_no_match_and_no_rows_return_empty_list(sf):
    f = sf.grab_emails_by_category_and_country
    assert f(CC_ROWS, CC_MAP, country="fr", category="none") == []
    assert f([], CC_MAP, country="dz", category="vip") == []


def test_cc_positional_order_is_country_then_category(sf):
    """Checks that country and category are passed by name."""
    result = sf.grab_emails_by_category_and_country(
        CC_ROWS,
        CC_MAP,
        country="dz",
        category="vip"
    )
    assert result == CC_EXPECTED
    assert sf.grab_emails_by_category_and_country(
        CC_ROWS,
        CC_MAP,
        country="vip",
        category="dz"
    ) == []




@pytest.mark.parametrize(
    "column_map , missing_word" , 
    [
        ({
            1 : "country" , 2 : "category"
        } , "email"),
        ({0 : "email" , 2 : "category"}, "country"),
        ({0 : "email" , 1 : "country"} , "category"),
    ],
)

def test_cc_missing_column_return_empty_list_and_names_it(sf_logging , caplog , column_map , missing_word) : 
    with caplog.at_level(logging.WARNING , logger=MODULE) : 
        result = sf_logging.grab_emails_by_category_and_country(
            CC_ROWS , column_map , country="dz" , category="vip"
        )
    assert result == []
    assert f"{missing_word} column not found" in caplog.text.lower()

def test_cc_does_not_print(sf , capsys) : 
    sf.grab_emails_by_category_and_country(CC_ROWS , CC_MAP , country="dz" , category="vip")  
    assert capsys.readouterr().out == ""

def test_cc_logs_one_summary_line_not_one_per_match(sf_logging, caplog):
    with caplog.at_level(logging.INFO, logger=MODULE):
        sf_logging.grab_emails_by_category_and_country(
            CC_ROWS, CC_MAP, country="dz", category="vip"
        )
    found_lines = [r for r in caplog.records if "Found" in r.getMessage()]
    assert len(found_lines) == 1
    assert "2" in found_lines[0].getMessage()


# --------------------------------------------------------------------------
# End-to-end (mocked API): header row -> normalize -> filter
# --------------------------------------------------------------------------
def test_pipeline_header_row_to_filtered_emails_second(sf):
    sheet_rows = [
        ["Email", "Full_Name", "Category", "Language", "Country", "Job Title"],
        ["a@x.com", "Ann", "vip", "fr", "DZ", "Engineer"],
        ["b@x.com", "Bob", "lead", "en"],         # trailing Country + Job_Title cells trimmed
        ["c@x.com", "Cy", "VIP", "ar", "dz", "engineer"],
    ]
    column_map = sf.normalize_headers(sheet_rows[0])
    data_rows = sheet_rows[1:]                     # header must be excluded

    assert sf.listing_emails(data_rows, column_map) == ["a@x.com", "b@x.com", "c@x.com"]
    assert sf.grab_emails_by_category(data_rows, column_map, "vip") == ["a@x.com", "c@x.com"]
    assert sf.grab_emails_by_language(data_rows, column_map, "EN") == ["b@x.com"]
    assert sf.grab_emails_by_country(data_rows, column_map, "DZ") == ["a@x.com", "c@x.com"]
    assert sf.grab_emails_by_source(data_rows, column_map, "web") == []   # no source column
    assert sf.grab_emails_by_job_titles(data_rows, column_map, "ENGINEER") == ["a@x.com", "c@x.com"]
    assert sf.grab_emails_by_category_and_country(
        data_rows, column_map, country="DZ", category="vip"
    ) == [("a@x.com", "DZ", "vip"), ("c@x.com", "dz", "VIP")]









