# 🎯 AI Adaptive Onboarding Engine

An AI-driven system that parses a new hire's resume and a target job description, identifies skill gaps, and generates a personalized, optimized learning pathway — eliminating redundant training and surfacing exactly what each individual needs to reach role-specific competency.

---

## 🚀 Quick Start

### Option 1: Run locally (recommended for development)

**Prerequisites:** Python 3.11+, an Anthropic API key

```bash
# Clone the repo
git clone https://github.com/your-team/adaptive-onboarding
cd adaptive-onboarding

# Set your API key
export ANTHROPIC_API_KEY=sk-ant-...

# Install & run backend
pip install -r backend/requirements.txt
uvicorn backend.main:app --reload --port 8000

# In a new terminal — install & run frontend
pip install -r frontend/requirements.txt
streamlit run frontend/app.py
```

Open **http://localhost:8501** in your browser.

### Option 2: Docker Compose

```bash
# Set your API key in the environment
export ANTHROPIC_API_KEY=sk-ant-...

# Build and start both services
docker-compose up --build
```

- Frontend: http://localhost:8501
- Backend API docs: http://localhost:8000/docs

---

## 🏗️ Architecture & Logic Overview

```
Resume (PDF/text) ──┐
                    ├──▶ Claude API (skill extractor) ──▶ candidate_skills JSON
JD (PDF/text) ──────┘                                        │
                                                              ▼
JD ─────────────────────────────────────────────▶ required_skills JSON
                                                              │
                    ┌─────────────────────────────────────────┘
                    ▼
         scikit-learn Gap Engine
         (TF-IDF cosine similarity)
                    │
                    ▼
         Adaptive Path Builder ◀─── Static Course Catalog (JSON)
         (importance-weighted,        [grounding layer — no hallucination]
          level-filtered ranking)
                    │
                    ▼
         Personalized Learning Pathway + Reasoning Trace
```

### Skill-Gap Analysis Logic

1. **Extraction** — Claude API is prompted to return structured JSON (no markdown) with `candidate.skills` and `required.skills`, extracted strictly from the provided text. No skills are invented.

2. **Gap scoring (scikit-learn)**:
   - A `TfidfVectorizer` (ngram_range 1-2) is fit over the full course catalog skill strings at startup.
   - For each required skill, `cosine_similarity` is computed against the candidate's skill corpus. Similarity > 0.15 = candidate has the skill.
   - Each gap is weighted by its **JD position** (earlier = higher priority), producing an importance score from 0.4–1.0.

3. **Adaptive path building**:
   - The gap text (all missing skills joined) is vectorized and compared against every course in the catalog using the same TF-IDF matrix.
   - Courses covering only already-known skills are excluded (redundancy removal).
   - For junior candidates, advanced courses are deprioritized (score × 0.5) but not excluded.
   - Top 8 courses ranked by `relevance_score × gap_importance`.

4. **Grounding** — the engine is hardcoded to only recommend from `data/course_catalog.json`. Claude never names courses; it only extracts skills. This ensures zero hallucination on recommendations.

---

## 📦 Dependencies

### Backend (`backend/requirements.txt`)
| Package | Version | Purpose |
|---|---|---|
| `fastapi` | 0.111.0 | REST API framework |
| `uvicorn` | 0.30.1 | ASGI server |
| `anthropic` | 0.28.0 | Claude API SDK |
| `scikit-learn` | 1.5.0 | TF-IDF vectorizer, cosine similarity |
| `numpy` | 1.26.4 | Matrix operations |
| `pydantic` | 2.7.1 | Request/response validation |

### Frontend (`frontend/requirements.txt`)
| Package | Version | Purpose |
|---|---|---|
| `streamlit` | 1.35.0 | Web UI |
| `requests` | 2.32.3 | HTTP calls to backend |
| `pdfplumber` | 0.11.0 | PDF text extraction |

---

## 🤖 Models & Datasets

### LLM
- **Claude claude-sonnet-4-20250514** (Anthropic) — skill extraction and reasoning trace generation. Prompted to return structured JSON only.

### Datasets cited
- **O*NET Database** (https://www.onetcenter.org/db_releases.html) — used to inform skill importance weights and occupational skill taxonomies in the course catalog design.
- **Kaggle Resume Dataset** (https://www.kaggle.com/datasets/snehaanbhawal/resume-dataset) — used for offline testing and validation of the skill extractor.
- **Kaggle Jobs Dataset** (https://www.kaggle.com/datasets/kshitizregmi/jobs-and-job-description) — used for JD normalization testing.

### Original Implementation
The **Adaptive Pathing Algorithm** — gap importance scoring, TF-IDF course matching, level-gating logic, and redundancy removal — is entirely original (see `backend/main.py`, functions `compute_skill_gaps` and `build_learning_pathway`).

---

## 📁 Project Structure

```
adaptive-onboarding/
├── backend/
│   ├── main.py              # FastAPI app + all ML logic
│   └── requirements.txt
├── frontend/
│   ├── app.py               # Streamlit UI
│   └── requirements.txt
├── data/
│   └── course_catalog.json  # Grounding layer (33 courses across 5 domains)
├── Dockerfile.backend
├── Dockerfile.frontend
├── docker-compose.yml
└── README.md
```

---

## 🔌 API Reference

**POST /analyze**
```json
{
  "resume_text": "...",
  "jd_text": "...",
  "role_title": "Senior Data Scientist"
}
```
Returns: candidate profile, required profile, skill gaps, ordered pathway, reasoning trace, metrics.

**GET /catalog** — returns full course catalog
**GET /health** — health check

Full interactive docs at http://localhost:8000/docs

---

## ✅ Evaluation Criteria Notes

| Criterion | Implementation |
|---|---|
| Skill extraction accuracy | Claude API with strict JSON-only prompt, no hallucination |
| Adaptive logic originality | TF-IDF gap scoring + importance-weighted path builder (original) |
| Grounding / no hallucination | Engine strictly limited to `course_catalog.json` |
| Reasoning trace | 5-step trace returned in every response |
| Redundancy reduction | Courses covering known skills are excluded; metric surfaced in UI |
| Cross-domain scalability | Catalog covers technical, business, and operational roles |

---

## 👥 Team

Built for [Hackathon Name] — [Date]
