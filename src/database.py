from sqlalchemy import Column, String, Integer, Text, DateTime, ForeignKey, create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship
from datetime import datetime

DATABASE_URL = "sqlite:///./ct200_device.db"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

class DocumentVersion(Base):
    __tablename__ = 'document_versions'
    version = Column(String, primary_key=True)  # 'v1', 'v2', etc.
    created_at = Column(DateTime, default=datetime.utcnow)
    nodes = relationship("TreeNode", back_populates="document_version", cascade="all, delete-orphan")
    selections = relationship("Selection", back_populates="document_version")

class TreeNode(Base):
    __tablename__ = 'tree_nodes'
    version = Column(String, ForeignKey('document_versions.version'), primary_key=True)
    logical_id = Column(String, primary_key=True)  # stable path (e.g. "1.1", "2.1.1.1", "3.4")
    heading = Column(String, nullable=False)
    level = Column(Integer, nullable=False)
    body_text = Column(Text, nullable=False)
    parent_logical_id = Column(String, nullable=True)
    content_hash = Column(String, nullable=False)  # MD5 of heading + body_text

    document_version = relationship("DocumentVersion", back_populates="nodes")

class Selection(Base):
    __tablename__ = 'selections'
    id = Column(String, primary_key=True)  # UUID
    name = Column(String, nullable=False)
    version = Column(String, ForeignKey('document_versions.version'), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    document_version = relationship("DocumentVersion", back_populates="selections")
    nodes = relationship("SelectionNode", back_populates="selection", cascade="all, delete-orphan")
    generations = relationship("TestGeneration", back_populates="selection", cascade="all, delete-orphan")

class SelectionNode(Base):
    __tablename__ = 'selection_nodes'
    selection_id = Column(String, ForeignKey('selections.id'), primary_key=True)
    logical_id = Column(String, primary_key=True)

    selection = relationship("Selection", back_populates="nodes")

class TestGeneration(Base):
    __tablename__ = 'test_generations'
    id = Column(String, primary_key=True)  # UUID
    selection_id = Column(String, ForeignKey('selections.id'), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    prompt = Column(Text, nullable=False)
    raw_output = Column(Text, nullable=False)  # Raw LLM output string

    selection = relationship("Selection", back_populates="generations")
    test_cases = relationship("TestCase", back_populates="generation", cascade="all, delete-orphan")

class TestCase(Base):
    __tablename__ = 'test_cases'
    id = Column(String, primary_key=True)  # UUID
    generation_id = Column(String, ForeignKey('test_generations.id'), nullable=False)
    name = Column(String, nullable=False)
    steps = Column(Text, nullable=False)  # JSON-serialized list of strings
    expected_result = Column(Text, nullable=False)

    generation = relationship("TestGeneration", back_populates="test_cases")
    traces = relationship("TestCaseTrace", back_populates="test_case", cascade="all, delete-orphan")

class TestCaseTrace(Base):
    __tablename__ = 'test_case_traces'
    test_case_id = Column(String, ForeignKey('test_cases.id'), primary_key=True)
    logical_id = Column(String, primary_key=True)
    content_hash = Column(String, nullable=False)  # content hash at time of generation

    test_case = relationship("TestCase", back_populates="traces")

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def init_db():
    Base.metadata.create_all(bind=engine)
