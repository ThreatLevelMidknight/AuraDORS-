from sqlalchemy import create_engine, Column, String, Integer, Float, Boolean, DateTime, Text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
import uuid
from datetime import datetime
from src.config import DATABASE_URL

from sqlalchemy.exc import OperationalError

Base = declarative_base()

# Intelligent database engine failover:
# If Postgres is not running or unreachable, fall back to SQLite for local development
db_url = DATABASE_URL
try:
    # Use short connection timeout to fail fast if PG is offline
    connect_args = {"connect_timeout": 2} if "postgresql" in db_url else {}
    engine = create_engine(db_url, connect_args=connect_args)
    # Test connection
    with engine.connect() as conn:
        pass
except (OperationalError, Exception):
    # Fallback to local SQLite database file
    db_url = "sqlite:///auradors_poc.db"
    engine = create_engine(db_url, connect_args={"check_same_thread": False} if "sqlite" in db_url else {})

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

class FileMetadataModel(Base):
    __tablename__ = "file_metadata"

    id = Column(String(36), primary key=True, default=lambda: str(uuid.uuid4()))
    bucket = Column(String(255), nullable=False, index=True)
    key = Column(Text, nullable=False, index=True)
    size = Column(Integer, nullable=False, index=True)
    etag = Column(String(64), nullable=True, index=True)
    storage_class = Column(String(50), nullable=False, default="STANDARD")
    last_modified = Column(DateTime, nullable=False)
    
    # Hashing attributes for exact match checking
    chunk_hash = Column(String(64), nullable=True, index=True)
    content_hash = Column(String(64), nullable=True, index=True)
    
    # Clustering identifiers
    exact_duplicate_group = Column(String(36), nullable=True, index=True)
    near_duplicate_group = Column(String(36), nullable=True, index=True)
    
    # Scoring & telemetry analytics
    staleness_score = Column(Float, default=0.0, index=True)
    is_stale = Column(Boolean, default=False, index=True)
    pii_tags = Column(String(255), nullable=True) # e.g. "EMAIL,SSN"
    classification = Column(String(50), default="UNCLASSIFIED")

def init_db():
    Base.metadata.create_all(bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
