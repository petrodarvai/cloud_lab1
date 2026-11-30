from contextlib import asynccontextmanager
import os
from time import monotonic

from fastapi import Depends, FastAPI, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Column, Integer, String, create_engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

DATABASE_URL = os.environ["DATABASE_URL"]
CACHE_TTL_SECONDS = 45
CACHE_ENABLED = os.environ.get("CACHE_ENABLED", "true").lower() in {"1", "true", "yes", "on"}

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()
_book_cache = {}
_cache_stats = {"hits": 0, "misses": 0}


class Book(Base):
    __tablename__ = "books"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(200), nullable=False)
    author = Column(String(150), nullable=False)
    isbn = Column(String(32), unique=True, nullable=False, index=True)
    available_copies = Column(Integer, nullable=False, default=1)


class BookCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    author: str = Field(..., min_length=1, max_length=150)
    isbn: str = Field(..., min_length=3, max_length=32)
    available_copies: int = Field(default=1, ge=0)


class BookResponse(BaseModel):
    id: int
    title: str
    author: str
    isbn: str
    available_copies: int

    model_config = ConfigDict(from_attributes=True)


def _get_cached(key: str):
    if not CACHE_ENABLED:
        _cache_stats["misses"] += 1
        return None

    entry = _book_cache.get(key)
    if entry is None:
        _cache_stats["misses"] += 1
        return None

    expires_at, value = entry
    if monotonic() >= expires_at:
        _book_cache.pop(key, None)
        _cache_stats["misses"] += 1
        return None

    _cache_stats["hits"] += 1
    return value


def _set_cached(key: str, value):
    if CACHE_ENABLED:
        _book_cache[key] = (monotonic() + CACHE_TTL_SECONDS, value)


def _invalidate_cache():
    _book_cache.clear()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="University Library API", version="1.0.0", lifespan=lifespan)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.get("/cache/status")
def cache_status():
    total = _cache_stats["hits"] + _cache_stats["misses"]
    hit_ratio = (_cache_stats["hits"] / total) if total else 0.0
    return {
        "enabled": CACHE_ENABLED,
        "ttl_seconds": CACHE_TTL_SECONDS if CACHE_ENABLED else 0,
        "hits": _cache_stats["hits"],
        "misses": _cache_stats["misses"],
        "hit_ratio": hit_ratio,
    }


@app.get("/books", response_model=list[BookResponse])
def list_books(db: Session = Depends(get_db)):
    cached_books = _get_cached("books:list")
    if cached_books is not None:
        return cached_books

    books = db.query(Book).order_by(Book.id).all()
    response = [BookResponse.model_validate(book) for book in books]
    _set_cached("books:list", response)
    return response


@app.post("/books", response_model=BookResponse, status_code=status.HTTP_201_CREATED)
def create_book(payload: BookCreate, db: Session = Depends(get_db)):
    existing = db.query(Book).filter(Book.isbn == payload.isbn).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Book with this ISBN already exists",
        )

    book = Book(**payload.model_dump())
    db.add(book)
    db.commit()
    _invalidate_cache()
    db.refresh(book)
    return book


@app.get("/books/{book_id}", response_model=BookResponse)
def get_book(book_id: int, db: Session = Depends(get_db)):
    cache_key = f"book:{book_id}"
    cached_book = _get_cached(cache_key)
    if cached_book is not None:
        return cached_book

    book = db.query(Book).filter(Book.id == book_id).first()
    if not book:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Book not found",
        )

    response = BookResponse.model_validate(book)
    _set_cached(cache_key, response)
    return response


@app.delete("/books/{book_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_book(book_id: int, db: Session = Depends(get_db)):
    book = db.query(Book).filter(Book.id == book_id).first()
    if not book:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Book not found",
        )

    db.delete(book)
    db.commit()
    _invalidate_cache()
