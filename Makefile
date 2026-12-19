PYTHON ?= python3
export PYTHONDONTWRITEBYTECODE := 1
export MPLBACKEND := Agg

.PHONY: check test verify figures paper reproduce
check:
	$(PYTHON) -m study.check
test:
	$(PYTHON) -m unittest discover -s tests -v
verify: test
	$(PYTHON) -m study.check --bootstrap
figures:
	$(PYTHON) scripts/tables.py
	$(PYTHON) scripts/figures.py
paper: figures
	cd paper && tectonic -X compile --untrusted favorites-and-underdogs.tex
reproduce:
	@test -n "$(STUDY_ARCHIVE)" && test -n "$(STUDY_BTC_TAPE)" && test -n "$(STUDY_WORK)" || (echo "See docs/replication.md for the three input paths" && exit 1)
	$(PYTHON) -m study.replicate --out "$(STUDY_WORK)/main"
	$(PYTHON) -m study.tables --private "$(STUDY_WORK)/main" --out "$(STUDY_WORK)/tables"
	diff -rq tables "$(STUDY_WORK)/tables"
