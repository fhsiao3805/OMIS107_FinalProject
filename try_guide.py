from pprint import pprint

from ai_helper import generate_study_guide


if __name__ == "__main__":
    topics = (
        "Week 1: SQL basics (SELECT, WHERE). Week 2: JOINs (INNER, LEFT). "
        "Week 3: Aggregation (GROUP BY, HAVING). Midterm covers weeks 1-3."
    )
    pprint(generate_study_guide(topics, 60), sort_dicts=False)
