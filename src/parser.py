import pypdf
import re
import hashlib
import os
from sqlalchemy.orm import Session
from src.database import DocumentVersion, TreeNode

def compute_hash(heading: str, body_text: str) -> str:
    content = f"{heading}\n{body_text}"
    return hashlib.md5(content.encode('utf-8')).hexdigest()

def clean_body_text(lines):
    if not lines:
        return ""
    cleaned = []
    current_paragraph = ""
    for line in lines:
        line = line.strip()
        if not line:
            continue
        
        # Heuristic to detect table rows, list items, and special block starts
        is_new_block = (
            re.match(r'^\d+\.\s', line) or  # Numbered list item like "1. Normal"
            re.match(r'^[•\-\*]', line) or  # Bullet list item
            re.match(r'^E\d+\s', line) or   # Error table rows like "E1 Cuff..."
            line.startswith("Code Meaning") or
            line.startswith("Parameter Value") or
            line.startswith("Measurement method") or
            line.startswith("Pressure range") or
            line.startswith("Pulse range") or
            line.startswith("Accuracy") or
            line.startswith("Power source") or
            line.startswith("Display")
        )
        
        if is_new_block:
            if current_paragraph:
                cleaned.append(current_paragraph)
                current_paragraph = ""
            cleaned.append(line)
        else:
            if current_paragraph:
                current_paragraph += " " + line
            else:
                current_paragraph = line
                
    if current_paragraph:
        cleaned.append(current_paragraph)
        
    return "\n".join(cleaned)

def parse_pdf_manual(pdf_path: str):
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"PDF file not found at {pdf_path}")
        
    reader = pypdf.PdfReader(pdf_path)
    all_lines = []
    
    for page in reader.pages:
        text = page.extract_text()
        if text:
            all_lines.extend(text.split('\n'))
            
    sections = []
    # Start with a title/cover page section
    current_section = {
        "logical_id": "0",
        "heading": "Title Page",
        "level": 1,
        "body_lines": []
    }
    
    next_chapter = 1
    
    for line in all_lines:
        line_str = line.strip()
        if not line_str:
            continue
            
        # Match heading pattern (e.g., "1. Device Overview", "1.1 Intended Use", "2.1.1.1 Battery Life")
        match = re.match(r'^(\d+(?:\.\d+)*)\.?\s+(.+)$', line_str)
        if match:
            prefix = match.group(1)
            title = match.group(2).strip()
            
            # Check if it has no dots (e.g. "1", "2", "3")
            if "." not in prefix:
                try:
                    chapter_num = int(prefix)
                    if chapter_num == next_chapter and ":" not in line_str:
                        # Save current section and start a new Level 1 section
                        current_section["body_text"] = clean_body_text(current_section["body_lines"])
                        del current_section["body_lines"]
                        sections.append(current_section)
                        
                        current_section = {
                            "logical_id": prefix,
                            "heading": title,
                            "level": 1,
                            "body_lines": []
                        }
                        next_chapter += 1
                        continue
                except ValueError:
                    pass
                # If it didn't match the next chapter, treat it as body text (list item)
                current_section["body_lines"].append(line_str)
            else:
                # Prefix has dots, so it's a subsection (level 2, 3, or 4)
                current_section["body_text"] = clean_body_text(current_section["body_lines"])
                del current_section["body_lines"]
                sections.append(current_section)
                
                current_section = {
                    "logical_id": prefix,
                    "heading": title,
                    "level": prefix.count('.') + 1,
                    "body_lines": []
                }
        else:
            # Regular text line
            current_section["body_lines"].append(line_str)
            
    # Save the last section
    current_section["body_text"] = clean_body_text(current_section["body_lines"])
    del current_section["body_lines"]
    sections.append(current_section)
    
    # Resolve parent-child relationships
    for i, sec in enumerate(sections):
        if sec["logical_id"] == "0":
            sec["parent_logical_id"] = None
            continue
        
        parent_id = None
        for j in range(i - 1, -1, -1):
            if sections[j]["level"] < sec["level"]:
                parent_id = sections[j]["logical_id"]
                break
        sec["parent_logical_id"] = parent_id
        
    # Compute content hashes
    for sec in sections:
        sec["content_hash"] = compute_hash(sec["heading"], sec["body_text"])
        
    return sections

def ingest_document_version(db: Session, pdf_path: str, version: str):
    # Ingest a version into the DB
    sections = parse_pdf_manual(pdf_path)
    
    # Check if version already exists
    db_version = db.query(DocumentVersion).filter(DocumentVersion.version == version).first()
    if db_version:
        # Delete existing nodes for this version to avoid duplicates on re-ingestion
        db.query(TreeNode).filter(TreeNode.version == version).delete()
    else:
        db_version = DocumentVersion(version=version)
        db.add(db_version)
        
    for sec in sections:
        node = TreeNode(
            version=version,
            logical_id=sec["logical_id"],
            heading=sec["heading"],
            level=sec["level"],
            body_text=sec["body_text"],
            parent_logical_id=sec["parent_logical_id"],
            content_hash=sec["content_hash"]
        )
        db.add(node)
        
    db.commit()
    print(f"Version {version} successfully ingested with {len(sections)} nodes.")
