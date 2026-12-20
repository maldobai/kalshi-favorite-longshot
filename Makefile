PYTHON ?= python3
export PYTHONDONTWRITEBYTECODE := 1
export MPLBACKEND := Agg

.PHONY: check test verify figures paper fresh development equities check-events
check:
	$(PYTHON) -S -B -m study.summary_tables
test:
	$(PYTHON) -B -m unittest discover -s tests -v -b
verify: test check
figures:
	$(PYTHON) -m scripts.tables
	$(PYTHON) -m scripts.figures
paper: figures
	cd paper && tectonic -X compile --untrusted favorites-and-underdogs.tex

fresh:
	@test -n "$(STUDY_WORK)" && test -n "$(STUDY_FRESH)" || (echo "Set STUDY_WORK and STUDY_FRESH" && exit 1)
	$(PYTHON) -m study.price_panels --panel fresh --work "$(STUDY_WORK)/scratch" --out "$(STUDY_WORK)/evidence/fresh"
	diff -rq evidence/fresh "$(STUDY_WORK)/evidence/fresh"
development:
	@test -n "$(STUDY_WORK)" && test -n "$(STUDY_BX)" && test -n "$(STUDY_PSX)" || (echo "Set STUDY_WORK, STUDY_BX and STUDY_PSX" && exit 1)
	$(PYTHON) -m study.price_panels --panel development --work "$(STUDY_WORK)/scratch" --out "$(STUDY_WORK)/evidence/development"
	diff -rq evidence/development "$(STUDY_WORK)/evidence/development"
equities: fresh development
	$(PYTHON) -m study.summary_tables --root "$(STUDY_WORK)/evidence" --out "$(STUDY_WORK)/evidence/summary"
	diff -rq evidence/summary "$(STUDY_WORK)/evidence/summary"
check-events:
	@test -n "$(STUDY_FRESH)" || (echo "Set STUDY_FRESH" && exit 1)
	$(PYTHON) -S -B -m study.price_reference

# The complete private repository also carries the historical supplement.
ifneq ($(wildcard study/supplement.py),)
include supplement.mk
else
.PHONY: reproduce
reproduce: equities
endif
