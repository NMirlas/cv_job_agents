from sqlalchemy import Column, Integer, String, DateTime, Text
from sqlalchemy.orm import declarative_base
from datetime import datetime

Base = declarative_base()


class Document(Base):
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)

    filename = Column(String, nullable=False)
    content_type = Column(String, nullable=False)
    file_path = Column(String, nullable=False)

    date_added = Column(DateTime, default=datetime.utcnow, nullable=False)

    # parsed results
    parsed_text = Column(Text, nullable=True)
    anonymized_text = Column(Text, nullable=True)


class Job(Base):
    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, index=True)

    job_name = Column(String, nullable=False)
    job_description = Column(Text, nullable=False)
    job_url = Column(String, nullable=False)

    upload_date = Column(DateTime, default=datetime.utcnow, nullable=False)
