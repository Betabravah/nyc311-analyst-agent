PYTHON ?= python
MODEL  ?=
MODEL_FLAG = $(if $(MODEL),--model $(MODEL),)

.PHONY: setup data warehouse test validate ask eval eval-all safety report

setup:            ## install the project and its tools into the current environment
	$(PYTHON) -m pip install --upgrade pip
	$(PYTHON) -m pip install -e ".[warehouse,dev]"

data:             ## download six months of NYC 311 requests (about 2M rows, 50 MB)
	$(PYTHON) ingest/download_311.py

warehouse:        ## build and test the dbt models into data/warehouse.duckdb
	cd warehouse && dbt build --profiles-dir .

test:             ## unit tests; no data or API key needed
	$(PYTHON) -m pytest -q

validate:         ## check that every gold query runs against the warehouse
	$(PYTHON) evals/validate_gold.py

ask:              ## interactive agent in the terminal
	$(PYTHON) -m analyst_agent.cli -v $(MODEL_FLAG)

eval:             ## score the agent on the full question set
	$(PYTHON) evals/run_eval.py --system agent $(MODEL_FLAG)

eval-all:         ## score the agent, its ablation, both baselines and the safety suite
	$(PYTHON) evals/run_eval.py --system baseline $(MODEL_FLAG)
	$(PYTHON) evals/run_eval.py --system baseline_docs $(MODEL_FLAG)
	$(PYTHON) evals/run_eval.py --system agent_no_docs $(MODEL_FLAG)
	$(PYTHON) evals/run_eval.py --system agent $(MODEL_FLAG)
	$(PYTHON) evals/run_eval.py --system agent --suite safety $(MODEL_FLAG)
	$(PYTHON) evals/report.py

safety:           ## run the safety suite only
	$(PYTHON) evals/run_eval.py --system agent --suite safety $(MODEL_FLAG)

report:           ## rebuild evals/RESULTS.md from evals/results/
	$(PYTHON) evals/report.py
