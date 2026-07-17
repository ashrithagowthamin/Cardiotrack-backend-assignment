import difflib
from sqlalchemy.orm import Session
from src.database import TreeNode

def generate_diff_summary(text1: str, text2: str) -> str:
    lines1 = text1.splitlines()
    lines2 = text2.splitlines()
    diff = difflib.unified_diff(lines1, lines2, fromfile="v1", tofile="v2", lineterm="")
    return "\n".join(list(diff))

def get_node_change_status(db: Session, logical_id: str, version1: str = 'v1', version2: str = 'v2'):
    node1 = db.query(TreeNode).filter(
        TreeNode.logical_id == logical_id,
        TreeNode.version == version1
    ).first()
    
    node2 = db.query(TreeNode).filter(
        TreeNode.logical_id == logical_id,
        TreeNode.version == version2
    ).first()
    
    if not node1 and not node2:
        return {"status": "non_existent", "changed": False, "diff": ""}
        
    if node1 and not node2:
        return {
            "status": "deleted",
            "changed": True,
            "diff": f"Node deleted in {version2}"
        }
        
    if not node1 and node2:
        return {
            "status": "added",
            "changed": True,
            "diff": f"Node added in {version2}"
        }
        
    # Both exist
    if node1.content_hash == node2.content_hash:
        return {
            "status": "unchanged",
            "changed": False,
            "diff": ""
        }
        
    # Content has changed
    diff_text = generate_diff_summary(node1.body_text, node2.body_text)
    return {
        "status": "modified",
        "changed": True,
        "diff": diff_text
    }
