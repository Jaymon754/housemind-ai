.PHONY: install dev start build train beijing-data test rag-eval pdf national-pdf video remote-check review-smoke docker clean package

SRC := 02_项目源码
SCRIPTS := $(SRC)/scripts

install:
	./$(SCRIPTS)/bootstrap.sh

dev:
	./$(SCRIPTS)/dev.sh

start:
	.venv/bin/python run.py

build:
	cd $(SRC)/frontend && pnpm build

train:
	./$(SCRIPTS)/train.sh

beijing-data:
	cd $(SRC) && ../.venv/bin/python -m ml.train_beijing

test:
	cd $(SRC) && ../.venv/bin/python -m pytest tests -q

rag-eval:
	cd $(SRC) && ../.venv/bin/python ml/evaluate_rag.py

pdf national-pdf:
	./$(SCRIPTS)/build_pdf.sh national

video:
	.venv/bin/python $(SCRIPTS)/build_national_demo.py

package:
	.venv/bin/python $(SCRIPTS)/package_national.py

remote-check:
	.venv/bin/python $(SCRIPTS)/check_remote.py

review-smoke:
	.venv/bin/python $(SCRIPTS)/check_review_release.py

docker:
	docker compose up --build

clean:
	rm -rf $(SRC)/frontend/dist .pytest_cache $(SRC)/.pytest_cache
	find $(SRC) -name node_modules -prune -o -name '__pycache__' -type d -prune -exec rm -rf {} +
