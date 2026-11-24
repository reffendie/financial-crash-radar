.PHONY: install dev-backend dev-frontend demo test lint

install:
	cd backend && pip install -r requirements-dev.txt
	cd frontend && npm install

dev-backend:
	cd backend && uvicorn app.main:app --reload --port 8000

demo:
	cd backend && DATA_SOURCE=demo DATABASE_URL=sqlite:///./data/demo.db uvicorn app.main:app --reload --port 8000

dev-frontend:
	cd frontend && npm run dev

test:
	cd backend && pytest
	cd frontend && npm run typecheck

lint:
	cd backend && ruff check . && ruff format --check .
