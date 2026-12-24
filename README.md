# AI-Powered Dyslexia Screening System

A modern, multi-service screening platform leveraging eye-tracking metrics, behavioral assessments, and machine learning to detect early indicators of dyslexia.

---

## 🏛️ System Architecture & Data Flow

```mermaid
graph TD
    subgraph Frontend ["Browser / React + Vite"]
        UI["Assessment Pages"] -->|"WebGazer gaze capture"| Tracker["CameraTracker.tsx"]
        Tracker -->|"Capture Gaze Stream"| Games["Interactive Games & Reading Tasks"]
        Tracker -->|"POST /api/dyslexia/analyze"| Express["Express server.js :5000"]
    end

    subgraph Backend ["Express API / Node.js"]
        Express -->|"Forward payload"| FastAPI["FastAPI Service :8000"]
        Express -->|"INSERT INTO dyslexia_sessions"| DB[("PostgreSQL")]
    end

    subgraph MLService ["Python FastAPI Service"]
        FastAPI -->|"POST /save-data"| Features["Ocular-Motor Feature Extraction via process_gaze.py"]
        Features -->|"13 Model Features"| Model["Serialized GradientBoosting Pipeline"]
        Model -->|"Prediction + Hard Rules"| Risk["Risk Score & Confidence"]
        Risk -->|"JSON + CSV"| FastAPI
    end

    Express -->|"GET /api/dyslexia/sessions/:userId"| DB
    FastAPI -->|"GET /list-results, /result/{file}, /my-result/{id}"| Storage[("data/sessions/ & data/results/")]
```

---

## 🚀 Tech Stack

- **Frontend:** React, TypeScript, Vite, Tailwind CSS, WebGazer (browser-based gaze tracking).
- **Backend:** Node.js (Express), PostgreSQL (`pg`), REST API.
- **ML / Analytics Service:** Python, FastAPI, Uvicorn, Scikit-learn (Gradient Boosting Classifier), NumPy, Pandas, SciPy.

---

## 🧠 Model Choice & Methodology

> **Chose Gradient Boosting over deeper models (e.g., CNNs) because the real ETDD70 clinical dataset contains only 70 subjects, making regularized tree ensembles stronger and less prone to overfitting on small tabular eye-tracking features.**

- **Pipeline:** `ColumnTransformer` with numeric imputation/scaling and categorical encoding, followed by `GradientBoostingClassifier` (`n_estimators=120`, `learning_rate=0.08`, `random_state=42`).
- **Features:** 13 model features (ocular-motor measures like fixations, saccades, regressions, scanpath entropy, reading speed, and demographics). `accuracy` and `errors_count` are excluded from the ML model to prevent label leakage, but are applied via transparent hard rules (e.g., zero accuracy overriding to High risk).

---

## 🔌 API Endpoints

**Express backend (`:5000`):**
- `POST /api/dyslexia/analyze` — validates payload, forwards to the FastAPI service at `/save-data`.
- `POST /api/dyslexia/sessions` — persists a session to the `dyslexia_sessions` PostgreSQL table.
- `GET /api/dyslexia/sessions/:userId` — returns the latest + history of dyslexia assessments for a user.
- `GET /api/dyslexia/health` — health check that pings the ML service.
- `GET /health` — liveness probe.

**FastAPI ML service (`:8000`):**
- `POST /save-data` — accepts the session payload, extracts ocular-motor features, runs the Gradient Boosting pipeline, and returns risk score/confidence.
- `GET /list-results` — lists saved result files.
- `GET /result/{file}` — returns a single saved result file.
- `GET /my-result/{session_id}` — returns a saved result by session id.

---

## 📊 Clinical Datasets & Evaluation

- **Synthetic Dataset:** Used for initial model training (1,500 samples). Committed as data only (`data/synthetic_eye_dyslexia_dataset.csv`).
- **Clinical Dataset (ETDD70):** Not present in this repo yet — no clinical metrics reported until dataset and evaluation script are added.
- **Real-student evaluation:** `src/evaluate.py` builds rows from `data/sessions/*.json` and reports hold-out + grouped-CV metrics. Run it after collecting session data; it does not fabricate metrics.

---

## ⚙️ Setup & Running

See **[SETUP.md](Dyslexia_detection/SETUP.md)** for the full guide (virtual environment, dependencies, model training, running the FastAPI server).

1. **Backend / ML Service:**
   - Python `.venv`: `python -m venv .venv` & install `requirements.txt`.
   - Run FastAPI: `uvicorn src.server:app --reload`
2. **Frontend:**
   - Install dependencies: `npm install`
   - Run dev server: `npm run dev`

---

## 🛡️ Security & Privacy

- Real student assessment data and session records (`data/sessions/`, `data/results/`, CSV logs) are git-ignored.
- Environment variables use `.env.example` templates; no secrets or credentials are committed.
- CORS is restricted via a `CORS_ORIGINS` allowlist; the ML service and Express backend both default to localhost origins.
