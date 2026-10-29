"""Unit tests for the matcher — pure functions, no checkpoint, no network."""

from app.services.matcher import OVERLAP_WEIGHT, TFIDF_WEIGHT, compare_skills, hybrid_score

JD_BACKEND = ["python", "fastapi", "postgresql", "docker", "kubernetes"]


def test_identical_skill_sets_score_one():
    result = compare_skills(JD_BACKEND, JD_BACKEND)
    assert result.matched == JD_BACKEND
    assert result.missing == []
    assert result.extra == []
    assert result.score == 1.0
    assert result.tfidf_cosine == 1.0
    assert result.overlap_ratio == 1.0


def test_gap_is_split_into_matched_missing_and_extra():
    result = compare_skills(["python", "fastapi", "react"], JD_BACKEND)

    assert result.matched == ["python", "fastapi"]
    assert result.missing == ["postgresql", "docker", "kubernetes"]
    assert result.extra == ["react"]
    assert result.matched_count + result.missing_count == len(JD_BACKEND)


def test_missing_follows_job_description_order():
    result = compare_skills([], ["docker", "python", "kubernetes"])
    assert result.missing == ["docker", "python", "kubernetes"]


def test_extra_follows_cv_order():
    result = compare_skills(["react", "golang", "vue"], ["python"])
    assert result.extra == ["react", "go", "vue"]


def test_synonyms_are_matched_not_reported_as_gaps():
    """The whole reason the normaliser exists: K8s must satisfy kubernetes."""
    result = compare_skills(["K8S", "ReactJS", "Postgres"], ["kubernetes", "react", "postgresql"])
    assert result.missing == []
    assert result.matched == ["kubernetes", "react", "postgresql"]
    assert result.score == 1.0


def test_matching_is_case_insensitive():
    result = compare_skills(["PYTHON", "Docker"], ["python", "docker"])
    assert result.missing == []
    assert result.score == 1.0


def test_partial_words_do_not_match():
    """`java` must not satisfy `javascript` — skills are atomic TF-IDF tokens."""
    result = compare_skills(["java"], ["javascript"])
    assert result.missing == ["javascript"]
    assert result.extra == ["java"]
    assert result.score == 0.0


def test_compound_and_multiword_skills_survive_tokenisation():
    skills = ["machine learning", "c/c++", "node.js", "rest api", ".net"]
    result = compare_skills(skills, skills)
    assert result.missing == []
    assert result.score == 1.0


def test_disjoint_skill_sets_score_zero():
    result = compare_skills(["cobol", "fortran"], ["python", "docker"])
    assert result.matched == []
    assert result.score == 0.0
    assert result.tfidf_cosine == 0.0
    assert result.overlap_ratio == 0.0


def test_empty_cv_means_everything_is_missing():
    result = compare_skills([], JD_BACKEND)
    assert result.matched == []
    assert result.missing == JD_BACKEND
    assert result.score == 0.0


def test_empty_job_description_scores_zero_without_crashing():
    result = compare_skills(["python", "docker"], [])
    assert result.matched == []
    assert result.missing == []
    assert result.extra == ["python", "docker"]
    assert result.score == 0.0


def test_duplicates_and_blank_entries_are_dropped():
    result = compare_skills(["python", "python", "  "], ["python", "python"])
    assert result.matched == ["python"]
    assert result.missing == []
    assert result.extra == []


def test_extra_skills_lower_the_cosine_but_not_the_overlap():
    """This is the reason for the hybrid score, so it gets its own test.

    A CV that covers the stack but also lists ten unrelated tools still covers
    every requirement (overlap == 1.0), yet the TF-IDF cosine drops because the
    extra skills inflate the CV vector's norm. Overlap alone cannot see that
    noise; cosine alone would punish a lean CV too much. The hybrid does both.
    """
    job = ["python", "docker"]
    lean = compare_skills(["python", "docker"], job)
    noisy = compare_skills(
        ["python", "docker", "photoshop", "excel", "figma", "seo", "salesforce", "jira"],
        job,
    )

    assert lean.overlap_ratio == noisy.overlap_ratio == 1.0
    assert noisy.tfidf_cosine < lean.tfidf_cosine
    assert noisy.score < lean.score


def test_score_stays_within_zero_and_one():
    for cv in ([], ["python"], JD_BACKEND, ["a", "b", "c", "d", "e", "f"]):
        score = hybrid_score(cv, JD_BACKEND)
        assert 0.0 <= score <= 1.0


def test_hybrid_score_matches_the_compare_result():
    cv = ["python", "docker", "react"]
    assert hybrid_score(cv, JD_BACKEND) == compare_skills(cv, JD_BACKEND).score


def test_score_is_the_documented_linear_combination():
    result = compare_skills(["python", "fastapi"], JD_BACKEND)
    expected = TFIDF_WEIGHT * result.tfidf_cosine + OVERLAP_WEIGHT * result.overlap_ratio
    assert result.score == round(expected, 4)


def test_weights_sum_to_one():
    assert TFIDF_WEIGHT + OVERLAP_WEIGHT == 1.0
