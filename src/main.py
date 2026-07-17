from fastapi import FastAPI, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import List, Optional
import uuid
import json
from datetime import datetime

from src.database import get_db, init_db, SessionLocal, DocumentVersion, TreeNode, Selection, SelectionNode, TestGeneration, TestCase, TestCaseTrace
from src.schemas import NodeResponse, NodeDetailResponse, DiffResponse, SelectionCreate, SelectionResponse, TestCaseResponse, TestGenerationResponse
from src.versioning import get_node_change_status, generate_diff_summary
from src.generator import generate_qa_test_cases
from src.parser import ingest_document_version
import logging

logger = logging.getLogger(__name__)

app = FastAPI(
    title="CardioTrack CT-200 Backend API",
    description="Backend API for medical device technical documentation ingestion, browse hierarchy, selection pinning, and QA test-case generation with dynamic staleness detection.",
    version="1.0.0"
)

@app.on_event("startup")
def on_startup():
    # Make sure tables exist
    init_db()
    
    # Auto-ingest manuals on startup if db is empty (essential for Render free tier ephemeral disk)
    db = SessionLocal()
    try:
        count = db.query(TreeNode).count()
        if count == 0:
            logger.info("Database is empty. Auto-ingesting CT-200 manuals...")
            ingest_document_version(db, "data/ct200_manual.pdf", "v1")
            ingest_document_version(db, "data/ct200_manual_v2.pdf", "v2")
            logger.info("Auto-ingestion complete.")
    except Exception as e:
        logger.error(f"Error during startup auto-ingestion: {e}")
    finally:
        db.close()

def get_latest_version(db: Session) -> str:
    latest = db.query(DocumentVersion).order_by(DocumentVersion.created_at.desc()).first()
    if not latest:
        raise HTTPException(status_code=404, detail="No document versions found in database. Please ingest first.")
    return latest.version

# --- BROWSE API ---

@app.get("/nodes", response_model=List[NodeResponse], tags=["Browse API"])
def list_top_level_nodes(version: Optional[str] = None, db: Session = Depends(get_db)):
    """
    List all top-level sections (where parent_logical_id is null) for a given version.
    Defaults to the latest version in the database.
    """
    if not version:
        version = get_latest_version(db)
        
    nodes = db.query(TreeNode).filter(
        TreeNode.version == version,
        TreeNode.parent_logical_id == None
    ).order_by(TreeNode.logical_id).all()
    
    return nodes

@app.get("/nodes/search", response_model=List[NodeResponse], tags=["Browse API"])
def search_nodes(query: str, version: Optional[str] = None, db: Session = Depends(get_db)):
    """
    Search for nodes whose heading or body_text contains the query string (case-insensitive).
    """
    if not version:
        version = get_latest_version(db)
        
    nodes = db.query(TreeNode).filter(
        TreeNode.version == version,
        (TreeNode.heading.ilike(f"%{query}%") | TreeNode.body_text.ilike(f"%{query}%"))
    ).all()
    
    return nodes

@app.get("/nodes/{logical_id}", response_model=NodeDetailResponse, tags=["Browse API"])
def get_node_by_id(logical_id: str, version: Optional[str] = None, db: Session = Depends(get_db)):
    """
    Retrieve a specific node by its logical ID and version (defaults to latest), 
    including its immediate children.
    """
    if not version:
        version = get_latest_version(db)
        
    node = db.query(TreeNode).filter(
        TreeNode.logical_id == logical_id,
        TreeNode.version == version
    ).first()
    
    if not node:
        raise HTTPException(status_code=404, detail=f"Node {logical_id} not found in version {version}")
        
    # Fetch children
    children = db.query(TreeNode).filter(
        TreeNode.version == version,
        TreeNode.parent_logical_id == logical_id
    ).order_by(TreeNode.logical_id).all()
    
    # Map to detail schema
    node_detail = NodeDetailResponse(
        logical_id=node.logical_id,
        heading=node.heading,
        level=node.level,
        body_text=node.body_text,
        parent_logical_id=node.parent_logical_id,
        content_hash=node.content_hash,
        children=[NodeResponse.model_validate(c) for c in children]
    )
    return node_detail

@app.get("/nodes/{logical_id}/diff", response_model=DiffResponse, tags=["Browse API"])
def get_node_diff(
    logical_id: str, 
    version1: str = "v1", 
    version2: str = "v2", 
    db: Session = Depends(get_db)
):
    """
    Get the semantic change status and unified diff summary for a logical node between two versions.
    """
    status_info = get_node_change_status(db, logical_id, version1, version2)
    return DiffResponse(
        logical_id=logical_id,
        status=status_info["status"],
        changed=status_info["changed"],
        diff=status_info["diff"]
    )

# --- SELECTION API ---

@app.post("/selections", response_model=SelectionResponse, tags=["Selection API"])
def create_selection(selection_in: SelectionCreate, db: Session = Depends(get_db)):
    """
    Submit a set of node IDs to save as a named, version-pinned selection.
    """
    # Verify version exists
    db_version = db.query(DocumentVersion).filter(DocumentVersion.version == selection_in.version).first()
    if not db_version:
        raise HTTPException(status_code=404, detail=f"Document version {selection_in.version} not found.")
        
    # Verify all logical_ids exist in that version
    for lid in selection_in.logical_ids:
        node = db.query(TreeNode).filter(
            TreeNode.logical_id == lid,
            TreeNode.version == selection_in.version
        ).first()
        if not node:
            raise HTTPException(
                status_code=404, 
                detail=f"Logical node {lid} does not exist in version {selection_in.version}"
            )
            
    selection_id = str(uuid.uuid4())
    db_selection = Selection(
        id=selection_id,
        name=selection_in.name,
        version=selection_in.version
    )
    db.add(db_selection)
    
    for lid in selection_in.logical_ids:
        sel_node = SelectionNode(selection_id=selection_id, logical_id=lid)
        db.add(sel_node)
        
    db.commit()
    
    return SelectionResponse(
        id=selection_id,
        name=selection_in.name,
        version=selection_in.version,
        logical_ids=selection_in.logical_ids,
        created_at=db_selection.created_at
    )

@app.get("/selections", response_model=List[SelectionResponse], tags=["Selection API"])
def list_selections(db: Session = Depends(get_db)):
    """
    List all selections.
    """
    selections = db.query(Selection).all()
    result = []
    for s in selections:
        node_ids = [n.logical_id for n in s.nodes]
        result.append(SelectionResponse(
            id=s.id,
            name=s.name,
            version=s.version,
            logical_ids=node_ids,
            created_at=s.created_at
        ))
    return result

# --- LLM TEST-CASE GENERATION API ---

@app.post("/selections/{selection_id}/generate", response_model=TestGenerationResponse, tags=["LLM Generation API"])
def generate_test_cases(selection_id: str, db: Session = Depends(get_db)):
    """
    Given a selection, retrieve the pinned nodes' content, send it to the LLM (Gemini),
    and generate 3-5 QA test cases. 
    Implements caching: if a generation for this selection already exists and the content hashes
    of all selected nodes remain unchanged, returns the cached test cases.
    """
    selection = db.query(Selection).filter(Selection.id == selection_id).first()
    if not selection:
        raise HTTPException(status_code=404, detail="Selection not found")
        
    # Get current nodes content & hashes
    nodes_data = []
    current_hashes = {}
    for sel_node in selection.nodes:
        node = db.query(TreeNode).filter(
            TreeNode.logical_id == sel_node.logical_id,
            TreeNode.version == selection.version
        ).first()
        if not node:
            raise HTTPException(status_code=500, detail=f"Pinned node {sel_node.logical_id} missing in DB for version {selection.version}")
        nodes_data.append({
            "logical_id": node.logical_id,
            "heading": node.heading,
            "body_text": node.body_text
        })
        current_hashes[node.logical_id] = node.content_hash

    # Check for existing generation
    prev_gen = db.query(TestGeneration).filter(TestGeneration.selection_id == selection_id).order_by(TestGeneration.created_at.desc()).first()
    if prev_gen:
        # Check if all content hashes match the recorded traces
        hashes_match = True
        for tc in prev_gen.test_cases:
            for trace in tc.traces:
                if current_hashes.get(trace.logical_id) != trace.content_hash:
                    hashes_match = False
                    break
            if not hashes_match:
                break
                
        if hashes_match:
            # Return cached output!
            logger_cases = []
            for tc in prev_gen.test_cases:
                logger_cases.append(TestCaseResponse(
                    id=tc.id,
                    name=tc.name,
                    steps=json.loads(tc.steps),
                    expected_result=tc.expected_result,
                    is_stale=False
                ))
            return TestGenerationResponse(
                generation_id=prev_gen.id,
                selection_id=selection_id,
                created_at=prev_gen.created_at,
                test_cases=logger_cases
            )

    # If no cached output or hashes differ, generate new test cases
    gen_result = generate_qa_test_cases(nodes_data)
    
    generation_id = str(uuid.uuid4())
    db_gen = TestGeneration(
        id=generation_id,
        selection_id=selection_id,
        prompt=gen_result["prompt"],
        raw_output=gen_result["raw_output"]
    )
    db.add(db_gen)
    
    response_cases = []
    for item in gen_result["test_cases"]:
        tc_id = str(uuid.uuid4())
        db_tc = TestCase(
            id=tc_id,
            generation_id=generation_id,
            name=item["name"],
            steps=json.dumps(item["steps"]),
            expected_result=item["expected_result"]
        )
        db.add(db_tc)
        
        # Link trace for each selected node
        for node_info in nodes_data:
            lid = node_info["logical_id"]
            db_trace = TestCaseTrace(
                test_case_id=tc_id,
                logical_id=lid,
                content_hash=current_hashes[lid]
            )
            db.add(db_trace)
            
        response_cases.append(TestCaseResponse(
            id=tc_id,
            name=item["name"],
            steps=item["steps"],
            expected_result=item["expected_result"],
            is_stale=False
        ))
        
    db.commit()
    
    return TestGenerationResponse(
        generation_id=generation_id,
        selection_id=selection_id,
        created_at=db_gen.created_at,
        test_cases=response_cases
    )

# --- RETRIEVAL API & STALENESS DETECTION ---

def check_test_case_staleness(db: Session, test_case: TestCase, target_version: str) -> tuple:
    """
    Check if a test case is stale compared to a target version.
    Returns (is_stale, stale_reason)
    """
    for trace in test_case.traces:
        # Get active node in target version
        active_node = db.query(TreeNode).filter(
            TreeNode.logical_id == trace.logical_id,
            TreeNode.version == target_version
        ).first()
        
        if not active_node:
            return True, f"Source node {trace.logical_id} was deleted in version {target_version}."
            
        if active_node.content_hash != trace.content_hash:
            # Retrieve node at generation time (we can look at the version of the selection)
            gen_node = db.query(TreeNode).filter(
                TreeNode.logical_id == trace.logical_id,
                TreeNode.version == test_case.generation.selection.version
            ).first()
            
            diff_text = ""
            if gen_node:
                diff_text = generate_diff_summary(gen_node.body_text, active_node.body_text)
                
            return True, f"Source node {trace.logical_id} has been modified in version {target_version}.\nDiff:\n{diff_text}"
            
    return False, None

@app.get("/selections/{selection_id}/test-cases", response_model=List[TestCaseResponse], tags=["Retrieval API"])
def get_test_cases_by_selection(
    selection_id: str, 
    check_against_version: Optional[str] = None, 
    db: Session = Depends(get_db)
):
    """
    Retrieve previously generated test cases by Selection ID. 
    Checks the test cases against a target version (defaults to the latest document version) 
    to detect if they are stale due to text changes in the manual.
    """
    if not check_against_version:
        check_against_version = get_latest_version(db)
        
    # Get latest generation for this selection
    gen = db.query(TestGeneration).filter(TestGeneration.selection_id == selection_id).order_by(TestGeneration.created_at.desc()).first()
    if not gen:
        return []
        
    result = []
    for tc in gen.test_cases:
        is_stale, reason = check_test_case_staleness(db, tc, check_against_version)
        result.append(TestCaseResponse(
            id=tc.id,
            name=tc.name,
            steps=json.loads(tc.steps),
            expected_result=tc.expected_result,
            is_stale=is_stale,
            stale_reason=reason
        ))
    return result

@app.get("/nodes/{logical_id}/test-cases", response_model=List[TestCaseResponse], tags=["Retrieval API"])
def get_test_cases_by_node(
    logical_id: str, 
    check_against_version: Optional[str] = None, 
    db: Session = Depends(get_db)
):
    """
    Retrieve previously generated test cases that trace back to a specific logical node ID.
    Checks for staleness against the latest version (or specific version provided).
    """
    if not check_against_version:
        check_against_version = get_latest_version(db)
        
    # Query all test cases that trace back to this logical_id
    traces = db.query(TestCaseTrace).filter(TestCaseTrace.logical_id == logical_id).all()
    
    seen_test_cases = set()
    result = []
    for trace in traces:
        tc = trace.test_case
        if tc.id in seen_test_cases:
            continue
        seen_test_cases.add(tc.id)
        
        is_stale, reason = check_test_case_staleness(db, tc, check_against_version)
        result.append(TestCaseResponse(
            id=tc.id,
            name=tc.name,
            steps=json.loads(tc.steps),
            expected_result=tc.expected_result,
            is_stale=is_stale,
            stale_reason=reason
        ))
    return result
