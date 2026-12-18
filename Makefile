.PHONY: test evaluate demo lint

test:
	PYTHONPATH=src python3 -m unittest discover -s tests -v

evaluate:
	PYTHONPATH=src python3 -m enterprise_agents.cli evaluate evals/cases.jsonl

demo:
	PYTHONPATH=src python3 -m enterprise_agents.cli run --demo

lint:
	ruff check src tests
