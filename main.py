"""
Adaptive Onboarding Engine - FastAPI Backend
Skill extraction via Claude API + Gap scoring via scikit-learn
"""

import json
import os
import re
from pathlib import Path
from typing import Optional

import anthropic
import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# ── App setup ────────────────────────────────────────────────────────────────

app = FastAPI(title="Adaptive Onboarding Engine", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Load course catalog ───────────────────────────────────────────────────────

CATALOG_PATH = Path(__file__).parent.parent / "data" / "course_catalog.json"
with open(CATALOG_PATH) as f:
    COURSE_CATALOG = json.load(f)["courses"]

# Pre-build TF-IDF matrix over all course skill strings
COURSE_SKILL_STRINGS = [" ".join(c["skills"]) for c in COURSE_CATALOG]
VECTORIZER = TfidfVectorizer(ngram_range=(1, 2), stop_words="english")
COURSE_MATRIX = VECTORIZER.fit_transform(COURSE_SKILL_STRINGS)

# ── Request / Response models ─────────────────────────────────────────────────

class AnalyzeRequest(BaseModel):
    resume_text: str
    jd_text: str
    role_title: Optional[str] = "the target role"

class SkillProfile(BaseModel):
    skills: list[str]
    experience_years: int
    seniority: str
    domain: str

class GapItem(BaseModel):
    skill: str
    importance: float  # 0-1
    candidate_has: bool

class CourseRecommendation(BaseModel):
    course_id: str
    title: str
    skills_addressed: list[str]
    level: str
    duration_hours: int
    domain: str
    relevance_score: float
    priority_rank: int

class ReasoningStep(BaseModel):
    step: str
    finding: str

class AnalyzeResponse(BaseModel):
    candidate_profile: SkillProfile
    required_profile: SkillProfile
    skill_gaps: list[GapItem]
    pathway: list[CourseRecommendation]
    reasoning_trace: list[ReasoningStep]
    redundancy_saved_hours: int
    competency_coverage_pct: float

# ── Claude skill extractor ────────────────────────────────────────────────────

def extract_skills_with_claude(resume_text: str, jd_text: str, role_title: str) -> dict:
    """
    Calls Claude to extract structured skill profiles from resume + JD.
    Returns JSON with candidate_skills and required_skills.
    """
    client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))

    prompt = f"""You are a precise skill extraction engine. Analyze the resume and job description below.

RESUME:
{resume_text[:3000]}

JOB DESCRIPTION:
{jd_text[:2000]}

Extract and return ONLY a JSON object with this exact structure (no markdown, no explanation):
{{
  "candidate": {{
    "skills": ["skill1", "skill2", ...],
    "experience_years": <integer>,
    "seniority": "<junior|mid|senior>",
    "domain": "<technical|business|operational|mixed>"
  }},
  "required": {{
    "skills": ["skill1", "skill2", ...],
    "experience_years": <integer>,
    "seniority": "<junior|mid|senior>",
    "domain": "<technical|business|operational|mixed>"
  }},
  "reasoning": [
    {{"step": "Resume parsing", "finding": "<what you found>"}},
    {{"step": "JD parsing", "finding": "<what you found>"}},
    {{"step": "Skill comparison", "finding": "<key gaps identified>"}}
  ]
}}

Rules:
- Skills must be lowercase, specific (e.g. "python" not "programming")
- Only extract skills explicitly mentioned in the text
- Do not invent or assume skills not present in the documents
- Return raw JSON only, no code fences"""

    message = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1500,
        messages=[{"role": "user", "content": prompt}],
    )

    raw = message.content[0].text.strip()
    # Strip any accidental markdown fences
    raw = re.sub(r"```json|```", "", raw).strip()
    return json.loads(raw)


# ── Gap scoring engine (scikit-learn) ─────────────────────────────────────────

def compute_skill_gaps(candidate_skills: list[str], required_skills: list[str]) -> list[GapItem]:
    """
    Uses TF-IDF cosine similarity to measure each required skill
    against the candidate's skill corpus. Scores importance by JD position.
    """
    candidate_text = " ".join(candidate_skills)
    gaps = []

    for i, req_skill in enumerate(required_skills):
        # Importance: skills listed earlier in JD are higher priority
        importance = round(1.0 - (i / max(len(required_skills), 1)) * 0.6, 2)

        # Check if candidate has this skill via cosine similarity
        if not candidate_text:
            candidate_has = False
        else:
            vecs = VECTORIZER.transform([req_skill, candidate_text])
            sim = cosine_similarity(vecs[0], vecs[1])[0][0]
            candidate_has = bool(sim > 0.15)

        gaps.append(GapItem(
            skill=req_skill,
            importance=importance,
            candidate_has=candidate_has,
        ))

    return sorted(gaps, key=lambda g: (-g.importance, g.candidate_has))


# ── Adaptive path builder ─────────────────────────────────────────────────────

def build_learning_pathway(
    gaps: list[GapItem],
    candidate_skills: list[str],
    seniority: str,
) -> list[CourseRecommendation]:
    """
    Maps skill gaps to courses in the catalog using TF-IDF similarity.
    Filters out courses the candidate already masters.
    Orders by gap importance × relevance score.
    """
    missing_skills = [g.skill for g in gaps if not g.candidate_has]
    if not missing_skills:
        return []

    gap_text = " ".join(missing_skills)
    gap_vec = VECTORIZER.transform([gap_text])
    scores = cosine_similarity(gap_vec, COURSE_MATRIX)[0]

    # Level filter: don't recommend advanced courses to juniors as first step
    level_order = {"beginner": 0, "intermediate": 1, "advanced": 2}
    candidate_level = {"junior": 0, "mid": 1, "senior": 2}.get(seniority, 1)

    recommendations = []
    seen_ids = set()

    # Sort courses by relevance descending
    ranked_indices = np.argsort(scores)[::-1]

    for idx in ranked_indices:
        course = COURSE_CATALOG[idx]
        score = float(scores[idx])

        if score < 0.05:
            continue
        if course["id"] in seen_ids:
            continue

        # Skip courses that cover only skills the candidate already has
        course_skill_set = set(course["skills"])
        candidate_set = set(candidate_skills)
        if course_skill_set.issubset(candidate_set):
            continue

        # Soft-gate: don't front-load advanced courses for junior candidates
        course_level = level_order.get(course["level"], 1)
        if candidate_level == 0 and course_level == 2:
            score *= 0.5  # Deprioritize, don't exclude

        recommendations.append(CourseRecommendation(
            course_id=course["id"],
            title=course["title"],
            skills_addressed=[s for s in course["skills"] if s in missing_skills],
            level=course["level"],
            duration_hours=course["duration_hours"],
            domain=course["domain"],
            relevance_score=round(score, 3),
            priority_rank=0,  # assigned below
        ))
        seen_ids.add(course["id"])

        if len(recommendations) >= 8:
            break

    # Assign final priority ranks
    for i, rec in enumerate(recommendations):
        rec.priority_rank = i + 1

    return recommendations


# ── Metrics ───────────────────────────────────────────────────────────────────

def compute_metrics(
    gaps: list[GapItem],
    pathway: list[CourseRecommendation],
    candidate_skills: list[str],
    all_courses: list,
) -> tuple[int, float]:
    """
    redundancy_saved_hours: hours NOT wasted on already-known content
    competency_coverage_pct: % of required skills addressed by the pathway
    """
    # Hours saved = courses that would have been assigned but are redundant
    total_catalog_hours = sum(c["duration_hours"] for c in all_courses[:10])
    pathway_hours = sum(r.duration_hours for r in pathway)
    saved = max(0, total_catalog_hours - pathway_hours)

    # Coverage: how many missing skills are addressed by the pathway
    missing = {g.skill for g in gaps if not g.candidate_has}
    addressed = set()
    for rec in pathway:
        addressed.update(rec.skills_addressed)
    coverage = (len(addressed & missing) / max(len(missing), 1)) * 100

    return saved, round(coverage, 1)


# ── Main endpoint ─────────────────────────────────────────────────────────────

@app.post("/analyze", response_model=AnalyzeResponse)
async def analyze(req: AnalyzeRequest):
    if not req.resume_text.strip() or not req.jd_text.strip():
        raise HTTPException(status_code=400, detail="Resume and JD text are required.")

    # Step 1: Claude extracts structured skills
    try:
        extracted = extract_skills_with_claude(req.resume_text, req.jd_text, req.role_title)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Skill extraction failed: {str(e)}")

    cand = extracted["candidate"]
    req_role = extracted["required"]
    claude_reasoning = extracted.get("reasoning", [])

    candidate_profile = SkillProfile(**cand)
    required_profile = SkillProfile(**req_role)

    # Step 2: Compute skill gaps with scikit-learn
    gaps = compute_skill_gaps(cand["skills"], req_role["skills"])

    # Step 3: Build adaptive pathway
    pathway = build_learning_pathway(gaps, cand["skills"], cand["seniority"])

    # Step 4: Compute metrics
    saved_hours, coverage = compute_metrics(gaps, pathway, cand["skills"], COURSE_CATALOG)

    # Step 5: Assemble full reasoning trace
    reasoning_trace = [ReasoningStep(**r) for r in claude_reasoning]
    reasoning_trace.append(ReasoningStep(
        step="Gap analysis",
        finding=f"{sum(1 for g in gaps if not g.candidate_has)} missing skills identified out of {len(gaps)} required",
    ))
    reasoning_trace.append(ReasoningStep(
        step="Pathway construction",
        finding=f"{len(pathway)} courses selected from catalog covering {coverage}% of skill gaps",
    ))
    reasoning_trace.append(ReasoningStep(
        step="Redundancy removal",
        finding=f"~{saved_hours} hours of already-known content skipped for this candidate",
    ))

    return AnalyzeResponse(
        candidate_profile=candidate_profile,
        required_profile=required_profile,
        skill_gaps=gaps,
        pathway=pathway,
        reasoning_trace=reasoning_trace,
        redundancy_saved_hours=saved_hours,
        competency_coverage_pct=coverage,
    )


@app.get("/catalog")
def get_catalog():
    return {"courses": COURSE_CATALOG}


@app.get("/health")
def health():
    return {"status": "ok"}
