# make test_two
from configuration.config import loading_env_variables
from sentence_transformers import SentenceTransformer , util
from pathlib import Path 
from typing import List , Iterable
import re
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from pprint import pprint
from tabulate import tabulate
BASE_DIR = Path(__file__).resolve().parent
ATTACHEMENT_ED = (BASE_DIR / "../templates/assets/Education/Cv_education_.pdf").resolve()
ATTACHEMENT_SALES = (BASE_DIR / "../templates/assets/Sales/Cv_sales_.pdf").resolve()
ATTACHEMENT_TECH = (BASE_DIR / "../templates/assets/Tech/Cv_tech.pdf").resolve()
list_resume : List[Path] = [
    ATTACHEMENT_ED , ATTACHEMENT_SALES , ATTACHEMENT_TECH
]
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


def get_emails_with_category(data_rows , column_map )-> List[tuple] : 
    email_index  = None
    category_index = None
    for index , field in column_map.items() : 
        if field == "email" :  
            email_index = index
            
        elif field == "category" : 
            category_index = index

    if email_index is None or category_index is None : 
        print("No email with category has been found")
        return []

    emails = []
    for row in data_rows  :
        if email_index < len(row) and category_index < len(row) : 
            email = str(row[email_index]).strip()
            row_category = str(row[category_index]).strip()
            if email and row_category.lower()  : 
                emails.append((email , row_category))

    print(f"Total emails found : {len(emails)}")
    return emails

def get_emails_with_country(data_rows , column_map)-> List[tuple] : 
    email_index = None 
    country_index = None 
    for index , field in column_map.items() : 
        if field =="email": 
            email_index = index 
        elif field == "country" : 
            country_index = index
    if email_index is None or country_index is None :
        pprint("No email with country has been found")
        return []

    emails = []
    for row in data_rows : 
        if email_index < len(row) and country_index < len(row) : 
            email = str(row[email_index]).strip()
            row_category = str(row[country_index]).strip()
            if email and row_category.lower() : 
                emails.append((email , row_category))
    print(f"Total emails found : {len(emails)}")
    return emails

def get_emails_with_country_category(data_rows , column_map)-> List[tuple] : 
    email_index = None 
    country_index = None 
    category_index = None
    for index , field in column_map.items() : 
        if field =="email": 
            email_index = index 
        elif field == "country" : 
            country_index = index
        elif field == "category":
            category_index = index
    if email_index is None or country_index is None or category_index is None :
        pprint("No email with country or category found")
        return []
    emails_list = []
    for row in data_rows : 
        if email_index < len(row) and country_index < len(row) : 
            email = str(row[email_index]).strip()
            row_category = str(row[country_index]).strip()
            row_country = str(row[category_index])
            if email and row_category.lower() : 
                emails_list.append((email , row_category , row_country))
    print(f"Total emails found : {len(emails_list)}")
    return emails_list

       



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
        emails = get_emails_with_category(data_rows , column_map)
        emails_country = get_emails_with_country(data_rows , column_map)
        emails_category_country = get_emails_with_country_category(data_rows , column_map)
        # print the emails : 
        print("\n========== Email List ==========")
        if emails:
            sorted_emails = sorted(emails,
                key=lambda item : (item[1].lower() , item[0].lower())
            )
            table_data = [
                (index, email, category)
                for index, (email, category) in enumerate(sorted_emails, start=1)
            ]
            print(
                tabulate(
                    table_data,
                    headers=["#", "Email", "Category"],
                    tablefmt="rounded_outline",  # Other options: "grid", "github", "simple"
                )
            )  
                # print the emails with country : 
        print("\n========== Email List with country ==========")
        if emails_country:
            sorted_emails = sorted(emails_country,
                key=lambda item : (item[1].lower() , item[0].lower())
            )
            table_data = [
                (index, email, country)
                for index, (email, country) in enumerate(sorted_emails, start=1)
            ]
            print(
                tabulate(
                    table_data,
                    headers=["#", "Email", "Country"],
                    tablefmt="rounded_outline",  # Other options: "grid", "github", "simple"
                )
            )    
                        # print both (category country) : 
        print("\n========== Email List with country and category ==========")
        if emails_category_country:
            sorted_emails_list = sorted(emails_category_country,
                key=lambda item : (item[2].lower() , item[1].lower() , item[0].lower())
            )
            table_data = [
                (index, email, country , category)
                for index, (email, country , category) in enumerate(sorted_emails_list, start=1)
            ]
            print(
                tabulate(
                    table_data,
                    headers=["#", "Email", "Country" , "Category"],
                    tablefmt="rounded_outline",  # Other options: "grid", "github", "simple"
                )
            )    
 
    except Exception as e:
        print(f"An error occurred: {e}")
if __name__ == "__main__":
    main()



