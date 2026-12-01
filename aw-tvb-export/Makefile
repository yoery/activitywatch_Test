.PHONY: build test package clean

PYTHON ?= python

# Geen externe pakketten nodig: alleen controleren dat alles compileert.
build:
	$(PYTHON) -m compileall -q aw_tvb_export

test:
	$(PYTHON) -m aw_tvb_export --help > /dev/null
	$(PYTHON) -m unittest discover -s tests -t . -v

package:
	pyinstaller aw-tvb-export.spec --clean --noconfirm

clean:
	rm -rf build dist
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
