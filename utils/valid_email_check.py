import re
import logging

class EmailManager:
    def __init__(self ) -> None:
        pass

    @staticmethod
    def valid_email_pattern(email) -> bool:
        pattern = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
        if re.fullmatch(pattern, email):
            logging.info("the email provided is valid")
            return True
        else:
            logging.warning("the email provided doesn't have a valid structure")
            return False
