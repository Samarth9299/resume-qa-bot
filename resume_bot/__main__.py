"""Command line: python -m resume_bot resume.pdf "What are the main skills?" """
import sys

from .bot import ask_protected, make_client
from .pdf_text import read_resume


def main():
    if len(sys.argv) != 3:
        sys.exit('Usage: python -m resume_bot resume.pdf "your question"')
    answer = ask_protected(make_client(), read_resume(sys.argv[1]), sys.argv[2])
    print(answer.text)
    for warning in answer.warnings:
        print(f"Warning: {warning}")
    for reason in answer.blocked:
        print(f"Withheld: {reason}")


if __name__ == "__main__":
    main()
