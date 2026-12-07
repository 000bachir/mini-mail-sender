"""
NO NEED FOR THREADING RIGHT NOW MAKING IT REALIBLE FIRST 
this will act as a resume selector to deal with the choosing problem : 
for now my main idea was to generate a pool of word that refers to the same position
"""

"""
Instead, I would compare:
1. Job title.
2. Job description.
3. Required skills.
4. Responsibilities.
5. Your resume's actual skills and experience.

"""
import logging
import re
from typing import Iterable
from pathlib import Path
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
import pickle

# TODO : ADD STRING PATH FOR THE RESUME TO BE SENT
BASE_DIR = Path(__file__).resolve().parent
ATTACHEMENT_ED = (BASE_DIR / "../templates/assets/Education/Cv_education_.pdf").resolve()
ATTACHEMENT_SALES = (BASE_DIR / "../templates/assets/Sales/Cv_sales_.pdf").resolve()
ATTACHEMENT_TECH = (BASE_DIR / "../templates/assets/Tech/Cv_tech.pdf").resolve()
TEST_FILE = (BASE_DIR / "utils/education.pkl")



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
    "country": "country",
    "job title": "job title",
    "notes": "notes",
}

CREDENTIALS_FILE = "app/Credentials/Credentials.json"
GOOGLE_SHEET_MIMETYPE = "application/vnd.google-apps.spreadsheet"

# Configure logging
logging.basicConfig(level=logging.INFO)


class GoogleSheetEmailExtractor:
    def __init__(self):
        self.logger = logging.getLogger(self.__class__.__name__)

    def get_credentials(self) -> Credentials:
        self.logger.info(f"Auth with service account file: {CREDENTIALS_FILE}")
        return Credentials.from_service_account_file(
            CREDENTIALS_FILE,
            scopes=SCOPES,
        )

    def get_drive_service(self):
        creds = self.get_credentials()
        return build(
            "drive",
            "v3",
            credentials=creds,
            always_use_jwt_access=False,
        )

    def get_sheets_service(self):
        creds = self.get_credentials()
        return build(
            "sheets",
            "v4",
            credentials=creds,
        )

    def find_file(self, drive_service, file_name: str):
        query = (
            f"name='{file_name}' "
            f"and mimeType='{GOOGLE_SHEET_MIMETYPE}' "
            f"and trashed=false"
        )

        self.logger.info(f"Searching Drive with query: {query}")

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
            self.logger.warning(
                f"No Google Sheet named '{file_name}' found "
                "-- CHECK SHARING/PERMISSION"
            )
            raise FileNotFoundError(
                f"No Google Sheet named '{file_name}' has been found"
            )

        if len(files) > 1:
            self.logger.info(
                f"{len(files)} Google Sheets named '{file_name}' found "
                "— using the first match. Candidates:"
            )
            for f in files:
                self.logger.info(
                    f"  id={f['id']} "
                    f"mimeType={f['mimeType']} "
                    f"modified={f.get('modifiedTime')}"
                )
        else:
            self.logger.info(
                f"Found file: "
                f"id={files[0]['id']} "
                f"mimeType={files[0]['mimeType']} "
                f"modified={files[0].get('modifiedTime')}"
            )

        return files[0]

    def read_google_sheet(
        self,
        sheets_service,
        spreadsheet_id: str,
    ) -> list[list]:
        """Read all values from the first sheet."""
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

        self.logger.info(f"Reading sheet: {sheet_title}")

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
        self.logger.info(f"Read {len(rows)} rows")
        return rows

    def normalize_headers(
        self, raw_header: Iterable[str | None]
    ) -> dict[int, str]:
        mapping: dict[int, str] = {}
        unrecognized: list[str] = []

        for i, header in enumerate(raw_header):
            if header is None:
                continue

            normalized = re.sub(r"\s+", " ", str(header)).strip().lower()
            if normalized in COLUMN_MAP:
                mapping[i] = COLUMN_MAP[normalized]
            else:
                unrecognized.append(str(header))

        existing_targets = set(mapping.values())
        expected_targets = set(COLUMN_MAP.values())
        missing = list(expected_targets - existing_targets)

        self.logger.info(
            f"Recognized {len(mapping)}/{len(COLUMN_MAP)} expected columns"
        )
        self.logger.info(
            f"Recognized {len(existing_targets)}/{len(expected_targets)} expected unique columns"
        )

        if unrecognized:
            self.logger.error(
                f"Unrecognized headers in sheet (ignored): {unrecognized}"
            )
        if missing:
            self.logger.warning(
                f"Expected columns not found in sheet: {missing}"
            )

        return mapping

    def grab_emails_by_source(
        self, data_rows: list[list], source: str
    ) -> list[str]:
        if not data_rows:
            self.logger.warning("No data rows provided.")
            return []

        # 1. Parse header row using normalize_headers
        header_mapping = self.normalize_headers(data_rows[0])

        email_index = None
        source_index = None

        # 2. Find column indices dynamically based on header mapping
        for idx, col_name in header_mapping.items():
            if col_name == "email":
                email_index = idx
            elif col_name == "source":
                source_index = idx

        if email_index is None:
            self.logger.error("Email column not found in headers.")
            return []
        if source_index is None:
            self.logger.error("Source column not found in headers.")
            return []

        # 3. Filter data rows (skipping the header row)
        emails_based_on_source = []
        target_source = source.strip().lower()

        for row in data_rows[1:]:
            if len(row) <= max(email_index, source_index):
                continue

            row_email = str(row[email_index]).strip()
            row_source = str(row[source_index]).strip().lower()

            if row_email and row_source == target_source:
                emails_based_on_source.append(row_email)

        self.logger.info(
            f"Found {len(emails_based_on_source)} emails for source '{source}'"
        )
        return emails_based_on_source

    def run(self, file_name: str, target_source: str) :
        """Main execution flow."""
        creds = self.get_credentials()
        drive_service = build(
            "drive" , 
            "v3",
            credentials=creds,
        )
        sheets_service = build(
            "sheets" , 
            "v4" , 
            credentials=creds,
        )
        file_info = self.find_file(drive_service , file_name)
        rows = self.read_google_sheet(sheets_service , file_info["id"])
        return self.grab_emails_by_source(rows, target_source)


# Usage:
if __name__ == "__main__":
    extractor = GoogleSheetEmailExtractor()
    emails = extractor.run(
        file_name="test_contacts", target_source="linkedIn"
    )
    print("Extracted Emails:", emails)


