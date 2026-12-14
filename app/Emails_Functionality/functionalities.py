import logging
from typing import Iterable, List
import re
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build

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
}

CREDENTIALS_FILE = "app/Credentials/Credentials.json"

GOOGLE_SHEET_MIMETYPE = "application/vnd.google-apps.spreadsheet"


class SheetFunctionalities : 
    def __init__(self , enable_logging : bool = True) -> None:
        self.logger = logging.getLogger(__name__)
        if enable_logging : 
            logging.basicConfig(
                level=logging.INFO,
                format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
            )

        else : 
            self.logger.setLevel(logging.CRITICAL + 1)

    def normalize_headers(self, raw_header: Iterable[str | None]) -> dict[int, str]:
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
        self.logger.info(f"Recognized {len(mapping)}/{len(COLUMN_MAP)} expected columns")

        self.logger.info(f"Recognized {len(existing_targets)}/{len(expected_targets)} expected unique columns")

        if unrecognized:
            self.logger.error(f"Unrecognized headers in sheet (ignored): {unrecognized}")

        if missing:
            self.logger.warning(f"Expected columns not found in sheet: {missing}")    
        return mapping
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


    def find_file(self,drive_service, file_name: str):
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

        self.logger.info(f"\nReading sheet: {sheet_title}")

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

    def listing_emails(
        self,
        data_rows,
        column_map,
    ) -> List[str]:
        email_index = None

        for index, field in column_map.items():
            if field == "email":
                email_index = index
                break

        if email_index is None:
            self.logger.warning(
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

        self.logger.info(f"Total emails found : {len(emails)}")
        return emails


    def grab_emails_by_category(self,data_row , column_map , category)-> List[str] : 
        email_index = None 
        category_index = None 

        for index , field in column_map.items() : 
            if field == "email" : 
                email_index = index 
            elif field == "category" : 
                category_index = index

        if email_index is None : 
            self.logger.warning("Email column not found -- CHECK HEADERS/COLUMN_MAP")
            return []
        if category_index is None : 
            self.logger.warning("category column not found -- CHECK HEADERS/COLUMN_MAP")
            return []

        emails_based_on_category = []
        for row in data_row : 
            if(email_index < len(row) and category_index < len(row)) : 
                row_email = row[email_index]
                row_category = row[category_index]
                if(row_email and row_category  and str(row_category).strip().lower() == category.strip().lower()) : 
                    emails_based_on_category.append(str(row_email).strip())
        self.logger.info(f"Found {len(emails_based_on_category)} emails for the category {category}")
        return emails_based_on_category


    def grab_emails_by_language(self,data_row , column_map , language) -> list[str] : 
        email_index = None 
        email_language_index = None 
        for index , field in column_map.items() : 
            if field == "email" : 
                email_index = index 
            elif field == "language" :
                email_language_index = index 
        if email_index is None : 
            self.logger.warning("Email column not found -- CHECK HEADERS/COLUMN_MAP")
            return [] 
        if email_language_index is None : 
            self.logger.warning("Language column not found -- CHECK HEADERS/COLUMN_MAP")
            return []
        emails_based_on_language = []
        for row in data_row : 
            if(email_index < len(row) and email_language_index < len(row)) : 
                row_email = row[email_index]
                row_language = row[email_language_index]
                if(row_email and row_language and str(row_language).strip().lower() == language.strip().lower()) : 
                    emails_based_on_language.append(str(row_email).strip())

        self.logger.info(f"Found {len(emails_based_on_language)} emails for the category {language}")
        return emails_based_on_language


    def grab_emails_by_source(self , data_row , column_map , source) -> List[str]: 
        email_index = None 
        source_index = None 
        for index , field in column_map.items() : 
            if field == "email" : 
                email_index = index
            elif field == "source" : 
                source_index = index
        if email_index is None : 
            self.logger.warning("Email column not found -- CHECK HEADERS/COLUMN_MAP")
            return []
        if source_index is None : 
            self.logger.warning("Source column not found -- CHECK HEADERS/COLUMN_MAP")
            return []
        emails_based_on_source = []
        for row in data_row : 
            if(email_index < len(row) and source_index < len(row)) : 
                row_email = row[email_index]
                row_source = row[source_index]
                if(row_email and row_source and str(row_source).strip().lower()== source.strip().lower()): 
                    emails_based_on_source.append(str(row_email).strip())
        self.logger.info(f"Found {len(emails_based_on_source)} emails for the category {source}")

        return emails_based_on_source


    def grab_emails_by_country(self , data_row , column_map , country)-> List[str] : 
        email_index = None 
        country_index = None 
        for index , field in column_map.items() : 
            if field == "email" : 
                email_index = index
            elif field == "country" : 
                country_index = index
        if email_index is None : 
            self.logger.warning("Email column not found -- CHECK HEADERS/COLUMN_MAP")
            return []
        if country_index is None : 
            self.logger.warning("Country column not found -- CHECK HEADERS/COLUMN_MAP")
            return []
        emails_based_on_countries = []
        for row in data_row : 
            if(email_index < len(row) and country_index < len(row)) : 
                row_email = row[email_index]
                row_country = row[country_index]
                if(row_email and row_country and str(row_country).strip().lower()== country.strip().lower()):
                    emails_based_on_countries.append(str(row_email).strip())
        self.logger.info(f"Found {len(emails_based_on_countries)} emails for the category {country}")
        return emails_based_on_countries

    def grab_emails_by_job_titles(self , data_row , column_map , job_title)-> List[str] : 
        email_index = None 
        job_title_index = None 
        for index , field in column_map.items() : 
            if field == "email" : 
                email_index = index
            elif field == "job title" : 
                job_title_index = index
        if email_index is None : 
            self.logger.warning("Email column not found -- CHECK HEADERS/COLUMN_MAP")
            return []
        if job_title_index is None : 
            self.logger.warning("Job title column not found -- CHECK HEADERS/COLUMN_MAP")
            return []
        emails_based_on_job_titles = []
        for row in data_row : 
            if(email_index < len(row) and job_title_index < len(row)) : 
                row_email = row[email_index]
                row_title = row[job_title_index]
                if(row_email and row_title and str(row_title).strip().casefold()== job_title.strip().casefold()):
                    emails_based_on_job_titles.append(str(row_email).strip())
        self.logger.info(f"Found {len(emails_based_on_job_titles)} emails for the category {job_title}")
        return  emails_based_on_job_titles
    

    def grab_emails_by_category_and_country(
        self, data_row, column_map, *, country, category
    ) -> List[tuple]:

        # Create an empty dictionary.
        # We will use it to remember where each column is located.
        indexes = {}

        # Look at every column in our column map.
        # "index" tells us the column number.
        # "field" tells us what the column contains (email, country, category).
        for index, field in column_map.items():

            # We only care about these three columns.
            if field in ("email", "country", "category"):

                # Save the column name and its position.
                # Example: indexes["email"] = 0
                indexes[field] = index

        # Check if we found all three columns.
        for field in ("email", "country", "category"):

            # If a column is missing, we cannot do our job.
            if field not in indexes:

                # Write a warning to tell us what went wrong.
                self.logger.warning(
                    f"{field.capitalize()} COLUMN NOT FOUND -- "
                    "check the header or column name"
                )

                # Stop the function and return an empty list.
                return []

        # Remove unnecessary spaces and make everything lowercase.
        # This allows "FRANCE", "France" and " france " to match.
        wanted_country = country.strip().casefold()
        wanted_category = category.strip().casefold()

        # Find the position of the last column we need.
        # We use this to check whether each row has enough columns.
        last_needed = max(indexes.values())

        # Create an empty list where we will store matching emails.
        results = []

        # Look at each row, one by one.
        for row in data_row:

            # Check if this row contains all the columns we need.
            # If it doesn't, skip this row and move to the next one.
            if last_needed >= len(row):
                continue

            # Get the email, country and category from this row.
            # We use indexes to know exactly where to look.
            row_email = row[indexes["email"]]
            country_row = row[indexes["country"]]
            category_row = row[indexes["category"]]

            # Check if any of these values is missing or empty.
            # If something is missing, skip this row.
            if not all((row_email, country_row, category_row)):
                continue

            # Convert the values into text and remove extra spaces.
            email = str(row_email).strip()
            country_value = str(country_row).strip()
            category_value = str(category_row).strip()

            # Check three things:
            # 1. The email must not be empty.
            # 2. The country must match the country we are looking for.
            # 3. The category must match the category we are looking for.
            if (
                email
                and country_value.casefold() == wanted_country
                and category_value.casefold() == wanted_category
            ):

                # If everything matches, save the information.
                # We save it as a tuple containing email, country and category.
                results.append((email, country_value, category_value))

        # Tell us how many matching emails we found.
        self.logger.info(
            f"Found {len(results)} emails for category "
            f"'{category}' and country '{country}'"
        )

        # Give back the list containing all matching results.
        return results


