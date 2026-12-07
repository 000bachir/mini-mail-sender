# make job_test
"""
TODO : i need to use the semantinc semilarity in python 
"""
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from typing import Iterable , List
import re 
from pprint import pprint
from torch.functional import _return_inverse
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ATTACHEMENT = (BASE_DIR / "../src/templates/assets/Cv_.pdf").resolve()
TECH_ATTACHEMENT = (BASE_DIR / "../templates/assets/Tech/Cv_tech.pdf")
EDUCATION_ATTACHEMENT = (BASE_DIR / "../templates/assets/Education/Cv_education_.pdf")
SALES_ATTACHEMENT = (BASE_DIR / "../templates/assets/Sales/Cv_sales_.pdf")


SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets.readonly",
    "https://www.googleapis.com/auth/drive.readonly",
]

COLUMN_MAP = {
    "email": "email",
    "full_name": "full_name",
    "category": "category",
    "language": "language",
    "source": "source",
    "country" : "country",
    "job title" : "job title",
    "notes": "notes",
    "job description" : "job description"
}
CREDENTIALS_FILE = "app/Credentials/Credentials.json"
GOOGLE_SHEET_MIMETYPE = "application/vnd.google-apps.spreadsheet"
FILE_NAME = "test_contacts"
def normalize_headers(raw_header: Iterable[str | None]) -> dict[int, str]:
        mapping: dict[int, str] = {}
        unrecognized: list[str] = []

        for i, header in enumerate(raw_header):
            if header is None:
                continue

            normalized = re.sub(r'\s+' , ' ', str(header)).strip().lower()
            if normalized in COLUMN_MAP:
                mapping[i] = COLUMN_MAP[normalized]
            else:
                unrecognized.append(str(header))

        existing_targets = set(mapping.values())
        expected_targets = set(COLUMN_MAP.values())
        missing = list(expected_targets - existing_targets)
        print(f"Recognized {len(mapping)}/{len(COLUMN_MAP)} expected columns")

        print(f"Recognized {len(existing_targets)}/{len(expected_targets)} expected unique columns")

        if unrecognized:
            print(f"Unrecognized headers in sheet (ignored): {unrecognized}")

        if missing:
            print(f"Expected columns not found in sheet: {missing}")    
        return mapping
def get_credentials() -> Credentials:
    print(f"Auth with service account file: {CREDENTIALS_FILE}")
    return Credentials.from_service_account_file(
        CREDENTIALS_FILE,
        scopes=SCOPES,
    )
def get_drive_service():
    creds = get_credentials()

    return build(
        "drive",
        "v3",
        credentials=creds,
        always_use_jwt_access=False,
    )

def get_sheets_service():
    creds = get_credentials()

    return build(
        "sheets",
        "v4",
        credentials=creds,
    )


def find_file(drive_service, file_name: str):
    query = (
        f"name='{file_name}' "
        f"and mimeType='{GOOGLE_SHEET_MIMETYPE}' "
        f"and trashed=false"
    )

    print(f"Searching Drive with query: {query}")

    results = (
        drive_service.files()
        .list(
            q=query,
            fields="files(id, name, mimeType, modifiedTime, owners, parents)",
            spaces="drive",
        )
        .execute()
    )

    files = results.get("files", [])

    if not files:
        print(
            f"No Google Sheet named '{file_name}' found "
            "-- CHECK SHARING/PERMISSION"
        )

        raise FileNotFoundError(
            f"No Google Sheet named '{file_name}' has been found"
        )

    if len(files) > 1:
        print(
            f"{len(files)} Google Sheets named '{file_name}' found "
            "— using the first match. Candidates:"
        )

        for f in files:
            print(
                f"  id={f['id']} "
                f"mimeType={f['mimeType']} "
                f"modified={f.get('modifiedTime')}"
            )

    else:
        print(
            f"Found file: "
            f"id={files[0]['id']} "
            f"mimeType={files[0]['mimeType']} "
            f"modified={files[0].get('modifiedTime')}"
        )

    return files[0]

def read_google_sheet(
    sheets_service,
    spreadsheet_id: str,
) -> list[list]:
    """
    Read all values from the first sheet.
    """

    spreadsheet = (
        sheets_service.spreadsheets()
        .get(spreadsheetId=spreadsheet_id)
        .execute()
    )

    sheets = spreadsheet.get("sheets", [])

    if not sheets:
        raise ValueError("Google Spreadsheet contains no sheets.")

    first_sheet = sheets[0]
    sheet_title = first_sheet["properties"]["title"]

    print(f"\nReading sheet: {sheet_title}")

    result = (
        sheets_service.spreadsheets()
        .values()
        .get(
            spreadsheetId=spreadsheet_id,
            range=sheet_title,
        )
        .execute()
    )

    rows = result.get("values", [])

    print(f"Read {len(rows)} rows")

    return rows
def listing_emails( data_rows, column_map,) -> List[str]:
    email_index = None

    for index, field in column_map.items():
        if field == "email":
            email_index = index
            break

    if email_index is None:
        print(
            "No email has been found in the file "
            "-- CHECK HEADERS/COLUMN_MAP"
        )
        return []
    emails = []
    for row in data_rows:
        if email_index < len(row) and row[email_index]:
            email = str(row[email_index]).strip()
            if email : 
                emails.append(email)

    print(f"Total emails found : {len(emails)}")
    return emails


def grab_all_job_descriptions(
    data_row,
    column_map
) -> List[str]:

    job_desc_index = None

    for index, field in column_map.items():
        if field.strip().lower() == "job description":
            job_desc_index = index
            break

    if job_desc_index is None:
        pprint("Job description column not found")
        return []

    descriptions = []

    for row in data_row:
        if job_desc_index < len(row):
            description = row[job_desc_index]

            if description and str(description).strip():
                descriptions.append(str(description).strip())

    pprint(f"Retrieved {len(descriptions)} job descriptions")
    return descriptions

def grab_all_job_titles(data_row , column_map)-> List[str] : 
    job_title_index = None

    for index, field in column_map.items():
        if field.strip().lower() == "job title":
            job_title_index = index
            break

    if job_title_index is None:
        pprint("Job titles column not found")
        return []

    titles = []

    for row in data_row:
        if job_title_index < len(row):
            title = row[job_title_index]
            if title and str(title).strip():
                titles.append(str(title).strip())

    pprint(f"Retrieved {len(titles)} job titles")
    return titles


def matching_resume_with_job_desc() : 
    return












def main() : 
    try :
        # connect to google drive 
        drive_service = get_drive_service()
        # find the sheet file by it's name 
        spreadsheet_file = find_file(drive_service , FILE_NAME)
        spreadsheet_id = spreadsheet_file["id"]

        # connect to google sheet api  
        sheet_service = get_sheets_service()

        # read the spreadsheet rows 
        rows = read_google_sheet(sheet_service , spreadsheet_id)
        if not rows : 
            print("google sheet file is empty")
            return 
        # first row that co
        headers = rows[0]

        # normalize the headers and then identify the emails 
        column_map = normalize_headers(headers)

        # the remaining rows contains the actutal data  
        data_rows = rows[1:]
        # extracting the emails 
        emails = listing_emails(data_rows , column_map)

        # print the emails : 
        # print("\n========== Email List ========== ")
        # if emails : 
        #     for index , email in enumerate(emails ,start=1):
        #         pprint(f"{index}. {email}")
        # else : 
        #     pprint(f"No email has been found in {FILE_NAME}")
        #
        # getting the eamils based on the description : 
        # print("printing emails based on the job descriptoin")
        # job_desc = grab_all_job_descriptions(data_rows , column_map)
        # if job_desc : 
        #     for index , job in enumerate(job_desc , start=1) : 
        #         pprint(f"{index}. {job}")
        #
        # else : 
        #     pprint(f"No email has been found in {FILE_NAME}")

        # getting the eamils based on the description : 
        print("printing emails based on the job title ")
        job_title = grab_all_job_titles(data_rows , column_map)
        if job_title : 
            for index , job in enumerate(job_title , start=1) : 
                pprint(f"{index}. {job}")
        else : 
            pprint(f"No email has been found in {FILE_NAME}")




    
    except Exception as e:
        print(f"An error occurred: {e}")
if __name__ == "__main__":
    main()

