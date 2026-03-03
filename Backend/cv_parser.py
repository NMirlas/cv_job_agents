import docx
import pypdf
import os
import re
from presidio_analyzer import AnalyzerEngine, PatternRecognizer
from presidio_anonymizer import AnonymizerEngine

# initialize engines once (global scope) to save time on each request
analyzer = AnalyzerEngine()
anonymizer = AnonymizerEngine()

def extract_text(file_path: str) -> str:
    """ extracts raw text from a local file (DOCX or PDF) """

    # define empty string for the parsed cv
    text = ""

    try:
        # check if its a word file
        if file_path.endswith(".docx"):
            doc = docx.Document(file_path)
            # joining each paragraph to one string
            # each paragraph seperated by \n
            text = "\n".join([para.text for para in doc.paragraphs])

        # check if its a pdf file
        elif file_path.endswith(".pdf"):
            reader = pypdf.PdfReader(file_path)
            # the pdf seperated by pages
            for page in reader.pages:
                page_text = page.extract_text()
                if page_text:
                    text += page_text + "\n"

        # return the parsed cv text
        return text.strip()

    except Exception as e:
        # return an error if the file is not in the correct format
        print(f"Error extracting text: {e}")
        return ""

def _extract_names_from_filename(filename: str) -> list[str]:
    """ helper function splits the file name because it probably contains the first and/or last name """
    # remove extension
    clean_name = os.path.splitext(filename)[0]

    # split by common separators or CamelCase
    parts = re.split(r'[_ \-]+|(?=[A-Z])', clean_name)

    potential_names = []
    for p in parts:
        if p and len(p) > 2:
            # Add the exact word
            potential_names.append(p)
            # Add UPPERCASE version
            potential_names.append(p.upper())
            # Add lowercase version
            potential_names.append(p.lower())
            # Add Title case
            potential_names.append(p.title())

    # return unique values only
    return list(set(potential_names))

def anonymize_text(text: str, filename: str = "") -> str:
    """
    Replaces PII with placeholders.
    """

    # if the string is empty/didnt parsed the return emptystring
    if not text:
        return ""

    # define a list for custom recognizers
    ad_hoc_recognizers = []

    # check if filename provided to extract potential names
    if filename:
        names_from_file = _extract_names_from_filename(filename)
        if names_from_file:
            print(f"DEBUG: adding custom names from file: {names_from_file}")

            # create a custom rule to flag these specific words as PERSON
            filename_recognizer = PatternRecognizer(
                supported_entity="PERSON",
                deny_list=names_from_file
            )
            ad_hoc_recognizers.append(filename_recognizer)

    # trying to identify pii headers
    # removed git/github/linkedin as they are covered by url or not supported
    results = analyzer.analyze(
        text=text,
        entities=["PERSON", "PHONE_NUMBER", "EMAIL_ADDRESS", "LOCATION", "URL"],
        language='en',
        ad_hoc_recognizers=ad_hoc_recognizers
    )

    # if the headers found, replace it with placeholders
    anonymized_result = anonymizer.anonymize(
        text=text,
        analyzer_results=results
    )

    return anonymized_result.text