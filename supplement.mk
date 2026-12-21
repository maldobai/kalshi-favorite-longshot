.PHONY: supplement check-supplement verify-supplement reproduce reestimate demo prior-equities papers
check: check-supplement
check-supplement:
	$(PYTHON) -S -B -m study.summary_tables
	$(PYTHON) -S -B -m study.supplement_check
	$(PYTHON) -S -B -m study.check
verify: verify-supplement
verify-supplement:
	$(PYTHON) -m study.check --bootstrap
supplement:
	$(PYTHON) -m scripts.kalshi_tables
	cd paper && tectonic -X compile --untrusted kalshi-supplement.tex
papers: paper supplement
demo:
	$(PYTHON) -m study.demo
prior-equities:
	@test -n "$(STUDY_BX)" && test -n "$(STUDY_PSX)" && test -n "$(STUDY_LOBSTER)" && test -n "$(STUDY_WORK)" || (echo "See docs/replication.md for the prior study roots" && exit 1)
	$(PYTHON) -m study.order_panel --work "$(STUDY_WORK)/scratch" --out "$(STUDY_WORK)/equities"
	@for table in order_cells order_results order_flow order_effects itch_replay itch_sources venue_rates venue_contrasts; do $(PYTHON) -m study.compare --benchmark tables/$$table.csv "$(STUDY_WORK)/equities/$$table.csv" || exit 1; done
reestimate:
	@test -n "$(STUDY_ARCHIVE)" && test -n "$(STUDY_BTC_TAPE)" && test -n "$(STUDY_NFL)" && test -n "$(STUDY_QUOTES)" && test -n "$(STUDY_BTC_BOOKS)" && test -n "$(STUDY_LOBSTER)" && test -n "$(STUDY_BX)" && test -n "$(STUDY_PSX)" && test -n "$(STUDY_WORK)" || (echo "See docs/replication.md for required input paths" && exit 1)
	$(PYTHON) -m study.replicate --out "$(STUDY_WORK)/main"
	$(PYTHON) -m study.level2 --out "$(STUDY_WORK)/depth"
	$(PYTHON) -m study.level2 --mirror --out "$(STUDY_WORK)/mirror"
	$(PYTHON) -m study.tables --depth "$(STUDY_WORK)/depth" --private "$(STUDY_WORK)/main" --out "$(STUDY_WORK)/tables"
	$(PYTHON) -m study.compare tables "$(STUDY_WORK)/tables"
	$(PYTHON) -m study.supplement --work "$(STUDY_WORK)"
	diff -rq evidence/supplement "$(STUDY_WORK)/supplement"
reproduce: equities original-equities reestimate
	diff -rq tables "$(STUDY_WORK)/tables"

.PHONY: original-equities fresh development check-priority
fresh:
	@test -n "$(STUDY_WORK)" && test -n "$(STUDY_FRESH)" || (echo "Set STUDY_WORK and STUDY_FRESH" && exit 1)
	$(PYTHON) -m study.price_panels --panel fresh --work "$(STUDY_WORK)/scratch" --out "$(STUDY_WORK)/evidence/fresh"
	diff -rq evidence/fresh "$(STUDY_WORK)/evidence/fresh"
development:
	@test -n "$(STUDY_WORK)" && test -n "$(STUDY_BX)" && test -n "$(STUDY_PSX)" || (echo "Set STUDY_WORK, STUDY_BX and STUDY_PSX" && exit 1)
	$(PYTHON) -m study.price_panels --panel development --work "$(STUDY_WORK)/scratch" --out "$(STUDY_WORK)/evidence/development"
	diff -rq evidence/development "$(STUDY_WORK)/evidence/development"
original-equities: fresh development
	$(PYTHON) -m study.summary_tables --root "$(STUDY_WORK)/evidence" --out "$(STUDY_WORK)/evidence/summary"
	diff -rq evidence/summary "$(STUDY_WORK)/evidence/summary"
check-priority:
	@test -n "$(STUDY_FRESH)" || (echo "Set STUDY_FRESH" && exit 1)
	$(PYTHON) -S -B -m study.price_reference
