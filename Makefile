.PHONY: help install dev test test-real lint hud demo build clean

help:
	@echo "make install   - editable install with HUD"
	@echo "make test      - unit test suite (no network)"
	@echo "make test-real - real Silero + Whisper run (needs CICADA_TEST_AUDIO)"
	@echo "make lint      - ruff"
	@echo "make hud       - launch the overlay"
	@echo "make demo      - end-to-end tour with a public-domain clip"
	@echo "make build     - PyInstaller standalone binary"

install:
	python -m pip install -e ".[ui]"

dev:
	python -m pip install -e ".[ui,dev,build]"

test:
	pytest

test-real:
	CICADA_INTEGRATION=1 CICADA_TEST_AUDIO=$${CICADA_TEST_AUDIO} pytest tests/test_integration_real.py -v

lint:
	ruff check .

hud:
	cicada hud

demo:
	./scripts/demo.sh

build:
	python scripts/build.py

clean:
	rm -rf build dist .pytest_cache .ruff_cache **/__pycache__
