PYTHON ?= python3
JOBS ?= 1
export PYTHONDONTWRITEBYTECODE := 1
export MPLBACKEND := Agg

.PHONY: check test verify figures paper equities check-events withdrawal windows quotes
check:
	$(PYTHON) -S -B -m study.withdrawal_summary
test:
	$(PYTHON) -B -m unittest discover -s tests -v -b
verify: test check
figures:
	$(PYTHON) -m scripts.tables
	$(PYTHON) -m scripts.figures
paper: figures
	cd paper && tectonic -X compile --untrusted favorites-and-underdogs.tex

withdrawal:
	@test -n "$(STUDY_WORK)" && test -n "$(STUDY_TRANSFER)" && test -n "$(STUDY_TAQ)" && test -n "$(STUDY_FRESH)" && test -n "$(STUDY_BX)" && test -n "$(STUDY_PSX)" || (echo "Set the six roots in docs/equity-replay.md" && exit 1)
	$(PYTHON) -S -m study.withdrawal_panel --work "$(STUDY_WORK)/scratch" --out "$(STUDY_WORK)/evidence/withdrawal"
	diff -rq evidence/withdrawal "$(STUDY_WORK)/evidence/withdrawal"
windows:
	@test -n "$(STUDY_WORK)" && test -n "$(STUDY_FRESH)" || (echo "Set STUDY_WORK and STUDY_FRESH" && exit 1)
	$(PYTHON) -S -m study.withdrawal_horizons --work "$(STUDY_WORK)/scratch" --out "$(STUDY_WORK)/evidence/validation/limits.csv"
	diff -q evidence/validation/limits.csv "$(STUDY_WORK)/evidence/validation/limits.csv"
quotes:
	@test -n "$(STUDY_WORK)" && test -n "$(STUDY_TAQ)" || (echo "Set STUDY_WORK and STUDY_TAQ" && exit 1)
	$(PYTHON) -S -m study.withdrawal_quotes --out "$(STUDY_WORK)/evidence/validation"
	diff -q evidence/validation/quote_files.csv "$(STUDY_WORK)/evidence/validation/quote_files.csv"
	diff -q evidence/validation/quote_check.csv "$(STUDY_WORK)/evidence/validation/quote_check.csv"
equities: withdrawal windows quotes
	$(PYTHON) -S -m study.withdrawal_identity --out "$(STUDY_WORK)/evidence/validation/calendar.csv"
	diff -q evidence/validation/calendar.csv "$(STUDY_WORK)/evidence/validation/calendar.csv"
	$(PYTHON) -S -m study.withdrawal_summary --root "$(STUDY_WORK)/evidence/withdrawal" --out "$(STUDY_WORK)/evidence/withdrawal_summary"
	diff -rq evidence/withdrawal_summary "$(STUDY_WORK)/evidence/withdrawal_summary"
check-events:
	$(PYTHON) -S -B -m study.withdrawal_reference --jobs "$(JOBS)"

# The complete private repository also carries the historical supplement.
ifneq ($(wildcard study/supplement.py),)
include supplement.mk
else
.PHONY: reproduce
reproduce: equities
endif
