PYTHON ?= python3
export PYTHONDONTWRITEBYTECODE := 1
export MPLBACKEND := Agg

.PHONY: check test verify figures paper reproduce reestimate demo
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
demo:
	$(PYTHON) -m study.demo
reestimate:
	@test -n "$(STUDY_ARCHIVE)" && test -n "$(STUDY_BTC_TAPE)" && test -n "$(STUDY_NFL)" && test -n "$(STUDY_QUOTES)" && test -n "$(STUDY_BTC_BOOKS)" && test -n "$(STUDY_LOBSTER)" && test -n "$(STUDY_WORK)" || (echo "See docs/replication.md for required input paths" && exit 1)
	$(PYTHON) -m study.replicate --out "$(STUDY_WORK)/main"
	$(PYTHON) -m study.level2 --out "$(STUDY_WORK)/depth"
	$(PYTHON) -m study.level2 --mirror --out "$(STUDY_WORK)/mirror"
	$(PYTHON) -m study.tables --depth "$(STUDY_WORK)/depth" --private "$(STUDY_WORK)/main" --out "$(STUDY_WORK)/tables"
	$(PYTHON) -m study.compare tables "$(STUDY_WORK)/tables"
reproduce: reestimate
	diff -rq tables "$(STUDY_WORK)/tables"
