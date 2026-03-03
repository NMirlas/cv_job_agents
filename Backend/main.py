from fastapi import FastAPI, UploadFile, File, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from datetime import datetime
from pathlib import Path
import shutil
from cv_parser import extract_text, anonymize_text
from ranker import score_texts
from models import Base, Document, Job
from search_orchestrator import run_smart_job_search
from schemas import TailorJobRequest
from tailor_agent import tailor_resume
import json
from fastapi import Request

DATABASE_URL = "sqlite:///./database.db"

engine = create_engine(
    DATABASE_URL, connect_args={"check_same_thread": False}
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# create all tables (documents + jobs)
Base.metadata.create_all(bind=engine)

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# where uploaded CV files will be stored locally
UPLOAD_ROOT = Path("data/uploads")
UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)


def get_db():
    """ get_db creates a new database session for each request """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _safe_delete_path(path_str: str) -> None:
    """ delete file or its parent folder if it exists """
    if not path_str:
        return
    path = Path(path_str)
    # prefer removing the document folder: data/uploads/<id>/
    folder = path.parent

    # safely prevent deleting outside of uploads root
    try:
        if folder.exists() and folder.is_dir():
            if UPLOAD_ROOT.resolve() in folder.resolve().parents or folder.resolve() == UPLOAD_ROOT.resolve():
                shutil.rmtree(folder, ignore_errors=True)
                return
    except Exception:
        pass

    if path.exists() and path.is_file():
        try:
            path.unlink()
        except OSError:
            pass


@app.post("/cv")
async def upload_cv(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """
    upload_cv uploads a PDF or Word file and saves it locally
    in the DB we store only metadata + file_path
    if there is a previous file it's deleted (DB row + local folder)
    """
    file_bytes = await file.read()

    if not file_bytes:
        raise HTTPException(status_code=400, detail="Empty file")

    # delete previous CVs (keep only one in the system)
    old_docs = db.query(Document).all()
    for old in old_docs:
        _safe_delete_path(old.file_path)
        db.delete(old)
    db.commit()

    # create DB row first to get an ID (we'll update file_path after saving)
    doc = Document(
        filename=file.filename,
        content_type=file.content_type or "application/octet-stream",
        file_path="",
        date_added=datetime.utcnow(),
        parsed_text=None,
        anonymized_text=None,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    # decide stored extension based on the file name ending
    original_name = (file.filename or "cv").lower()
    if original_name.endswith(".pdf"):
        ext = ".pdf"
    elif original_name.endswith(".docx"):
        ext = ".docx"
    elif original_name.endswith(".doc"):
        ext = ".doc"
    else:
        ext = ""

    # saves to: data/uploads/<doc.id>/original.<ext>
    doc_dir = UPLOAD_ROOT / str(doc.id)
    doc_dir.mkdir(parents=True, exist_ok=True)
    stored_path = doc_dir / f"original{ext}"

    stored_path.write_bytes(file_bytes)

    # update DB with stored_path
    doc.file_path = str(stored_path)
    db.add(doc)
    db.commit()
    db.refresh(doc)

    return {
        "id": doc.id,
        "filename": doc.filename,
        "content_type": doc.content_type,
        "file_path": doc.file_path,
        "date_added": doc.date_added,
    }


@app.get("/cv/download_latest")
def download_latest_cv(db: Session = Depends(get_db)):
    """
    download_latest_cv returns the most recently uploaded CV file
    """
    doc = db.query(Document).order_by(Document.date_added.desc()).first()
    if not doc:
        raise HTTPException(status_code=404, detail="No CV found")

    path = Path(doc.file_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="CV file missing on disk")

    # FileResponse sets proper headers for a downloadable file
    return FileResponse(
        path=doc.file_path,
        media_type=doc.content_type,
        filename=doc.filename,
    )


@app.get("/cv/latest")
def get_cv(db: Session = Depends(get_db)):
    """ return latest/uploaded cv metadata """
    cv = db.query(Document).order_by(Document.date_added.desc()).first()
    if not cv:
        raise HTTPException(status_code=404, detail="No CV found")

    return {
        "id": cv.id,
        "filename": cv.filename,
        "content_type": cv.content_type,
        "file_path": cv.file_path,
        "date_added": cv.date_added,
    }


@app.post("/jobs")
def add_job(job_name: str, job_description: str, job_url: str, db: Session = Depends(get_db)):
    """ add_job inserts a new job entry into the database """
    new_job = Job(
        job_name=job_name,
        job_description=job_description,
        upload_date=datetime.utcnow(),
        job_url=job_url,
    )
    db.add(new_job)
    db.commit()
    db.refresh(new_job)
    return new_job


@app.get("/jobs")
def get_jobs(db: Session = Depends(get_db)):
    """ get_jobs returns all jobs from the database ordered by upload_date """
    jobs = db.query(Job).order_by(Job.upload_date.desc()).all()
    return jobs


@app.post("/cv/parse")
def parse_cv(db: Session = Depends(get_db)):
    """
    triggers parsing and anonymization of the latest CV
    updates the database with the extracted and clean text
    """
    # load the latest cv to a variable
    cv = db.query(Document).order_by(Document.date_added.desc()).first()
    if not cv:
        raise HTTPException(status_code=404, detail="No CV found")

    # check if the file exist
    path = Path(cv.file_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="File not found on disk")

    # block .doc because parser doesn't support it
    if str(path).lower().endswith(".doc"):
        raise HTTPException(status_code=400, detail="DOC format is not supported. Please upload PDF or DOCX.")

    # start with parsing the text
    if not cv.parsed_text:
        print(f"Extracting text from {cv.filename}...")
        raw_text = extract_text(str(path))

        if not raw_text:
            raise HTTPException(status_code=400, detail="Could not extract text from file")

        cv.parsed_text = raw_text
        db.commit()
    else:
        print("Text already extracted, skipping step.")
        raw_text = cv.parsed_text

    # remove pii from the text
    if not cv.anonymized_text:
        print("Anonymizing text...")
        safe_text = anonymize_text(raw_text, filename=cv.filename)
        cv.anonymized_text = safe_text
        db.commit()
    else:
        print("Text already anonymized, skipping step.")
        safe_text = cv.anonymized_text

    db.refresh(cv)

    # return a preview of the parsed, w/o pii cv
    return {
        "message": "CV processed successfully",
        "cv_id": cv.id,
        "filename": cv.filename,
        "anonymized_preview": safe_text
    }



@app.post("/cv/search_jobs")
def search_jobs_from_latest_cv(db: Session = Depends(get_db)):
    """ process : parse+anonymize (if needed) -> agent strategies -> serp search -> dedupe -> returns jobs """
    cv = db.query(Document).order_by(Document.date_added.desc()).first()
    if not cv:
        raise HTTPException(status_code=404, detail="No CV found")

    # ensure we have anonymized text
    if not cv.anonymized_text:
        # use your existing parse flow logic
        parse_cv(db=db)
        db.refresh(cv)

    if not cv.anonymized_text:
        raise HTTPException(status_code=400, detail="CV is missing anonymized text")

    # run orchestrator with your existing functions
    jobs = run_smart_job_search(cv.anonymized_text)

    # return as list of pydantic objects (FastAPI will serialize)
    return jobs


def _improvement_pct(before: float, after: float) -> float:
    """
    percent change relative to 'before'
    clamp a bit so it stays sane in UI
    """
    eps = 1e-6
    base = before if abs(before) > eps else eps
    pct = ((after - before) / base) * 100.0

    # clamp
    if pct > 200:
        pct = 200
    if pct < -200:
        pct = -200

    return float(pct)


@app.post("/cv/tailor")
def tailor_endpoint(role: str, company: str = "", description: str = "", db: Session = Depends(get_db)):
    """ tailor CV to a specific job + return improvement score """
    cv = db.query(Document).order_by(Document.date_added.desc()).first()
    if not cv or not cv.anonymized_text:
        raise HTTPException(status_code=404, detail="No anonymized CV found. Run /cv/parse first.")

    if not role:
        raise HTTPException(status_code=400, detail="Missing role")

    cv_text = cv.anonymized_text

    # first step: score before
    job_text = f"TITLE: {role}\nCOMPANY: {company}\nDESC: {description}".strip()
    before = score_texts(cv_text, job_text)

    # second step: ask agent for tailoring
    data = tailor_cv(
        cv_text=cv_text,
        job_title=role,
        job_company=company,
        job_desc=description,
    )

    # third step: score after (CV + additions)
    additions = (data.get("tailor_additions") or "").strip()
    if additions:
        cv_after = f"{cv_text}\n\nTAILOR ADDITIONS:\n{additions}".strip()
    else:
        # fallback: build something from summary+keywords
        kw = ", ".join(data.get("keywords") or [])
        sl = data.get("summary_line") or ""
        cv_after = f"{cv_text}\n\nTAILOR ADDITIONS:\n{sl}\nKEYWORDS: {kw}".strip()

    after = score_texts(cv_after, job_text)

    return {
        "summary_line": data.get("summary_line", ""),
        "cv_edits": data.get("cv_edits", []),
        "keywords": data.get("keywords", []),
        "similarity_before": float(before),
        "similarity_after": float(after),
        "improvement_pct": _improvement_pct(before, after),
    }

@app.post("/cv/tailor_for_job")
async def tailor_for_job(request: Request, db: Session = Depends(get_db)):
    """
    Tailor suggestions for a specific job.
    We parse raw request bytes to avoid JSON decode crashes caused by control characters.
    """

    def _clean_str(s: str) -> str:
        # keep \n \r \t, remove other control chars
        return "".join(ch if (ch >= " " or ch in "\n\r\t") else " " for ch in (s or ""))

    raw = await request.body()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty request body")

    # decode safely, replace invalid bytes
    text = raw.decode("utf-8", errors="replace")

    # remove control chars that can break JSON parsing
    text = _clean_str(text)

    try:
        data = json.loads(text)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid JSON body: {e}")

    job_title = _clean_str(str(data.get("job_title", "")))
    job_description = _clean_str(str(data.get("job_description", "")))

    if not job_title.strip():
        raise HTTPException(status_code=400, detail="Missing job_title")
    if not job_description.strip():
        raise HTTPException(status_code=400, detail="Missing job_description")

    cv = db.query(Document).order_by(Document.date_added.desc()).first()
    if not cv:
        raise HTTPException(status_code=404, detail="No CV found")

    if not cv.anonymized_text:
        path = Path(cv.file_path)
        if not path.exists():
            raise HTTPException(status_code=404, detail="File not found on disk")

        raw_text = extract_text(str(path))
        if not raw_text:
            raise HTTPException(status_code=400, detail="Could not extract text from file")

        safe_text = anonymize_text(raw_text, filename=cv.filename)
        cv.parsed_text = raw_text
        cv.anonymized_text = safe_text
        db.commit()
        db.refresh(cv)

    result = tailor_resume(
        cv_text=cv.anonymized_text,
        job_title=job_title,
        job_description=job_description,
    )

    if not result.get("ok", False):
        raise HTTPException(status_code=500, detail=result.get("error", "Tailor failed"))

    return result
