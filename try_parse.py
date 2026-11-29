from ai_helper import parse_student_request


if __name__ == "__main__":
    student_requests = [
        "I'm falling behind on SQL joins and need someone free Thursday evenings",
        "need help with calc, any time",
        "looking for a study group for FNCE 121 midterm",
    ]

    for student_request in student_requests:
        print(parse_student_request(student_request))
