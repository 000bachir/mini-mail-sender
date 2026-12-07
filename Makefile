# ========================
# venv activation
# ========================

.PHONY: venv activate

venv:
	python3 -m venv .venv

activate:
	. .venv/bin/activate

# ========================
# Variables
# ========================

VENV=.venv
PYTHON=$(VENV)/bin/python
PIP=$(VENV)/bin/pip

PYTEST=pytest
APP_MODULE=app.src.main
APP_FILE=app/src/main.py

# ========================
# Run commands
# ========================

run:
	PYTHONPATH=. $(PYTHON) -m $(APP_MODULE)

# ========================
# Hot Reload (Qt-safe)
# ========================
# Uses full process restart instead of in-process reload (IMPORTANT for PySide6)

hot:
	PYTHONPATH=. $(PYTHON) -m watchfiles "$(PYTHON) -m $(APP_MODULE)" app

# ========================
# Alternative manual run (no reload)
# ========================

run-file:
	PYTHONPATH=. $(PYTHON) $(APP_FILE)

# ========================
# Tests
# ========================

test:
	PYTHONPATH=. $(PYTHON) -m pytest

test-main:
	PYTHONPATH=. $(PYTHON) -m pytest app/src/test_main.py

test-mailer:
	PYTHONPATH=. $(PYTHON) -m pytest app/Mailer/test_email_sender.py

test-supabase:
	PYTHONPATH=. $(PYTHON) -m pytest app/supabase/test_supabase_client.py

test-scheduler:
	PYTHONPATH=. $(PYTHON) -m pytest app/scheduler/test_scheduler.py

test-database : 
	PYTHONPATH=. $(PYTHON) -m pytest app/LocalDatabase/test_database.py

test_google_sheet : 
	PYTHONPATH=. $(PYTHON) -m pytest app/GoogleConnection/test_google_sheet.py
test_sheet_func:
	PYTHONPATH=. $(PYTHON) -m pytest app/Emails_Functionality/test_sheet_functionalities.py


	# ========================
# Cleanup
# ========================

clean:
	find . -type d -name "__pycache__" -exec rm -r {} +
	find . -type f -name "*.pyc" -delete

# ========================
# Helpers
# ========================

install:
	$(PIP) install -r requirements.txt

format:
	$(PYTHON) -m black .

lint:
	$(PYTHON) -m ruff .

# just to experiment : 
func : 
	python -m app.Emails_Functionality.functionalities
job : 
	python -m app.JobMatching.job_matching_logic
job_test : 
	python -m app.JobMatching.test
test_two : 
	python -m app.JobMatching.test_semantic



# main entry point : 
main:
	python -m app.src.main
