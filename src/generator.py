import os
import json
import logging
import hashlib
from typing import List, Dict, Any
from pydantic import BaseModel, Field
import google.generativeai as genai
from dotenv import load_dotenv

# Load env variables from .env
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Configure Gemini
api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
if api_key:
    genai.configure(api_key=api_key)
else:
    # Try default credentials
    try:
        genai.configure()
    except Exception as e:
        logger.warning(f"Gemini API key not configured. Fallback generation will be used: {e}")

class TestCaseModel(BaseModel):
    name: str = Field(description="Actionable, concise title of the test case")
    steps: List[str] = Field(description="Step-by-step instructions to execute the check")
    expected_result: str = Field(description="What the expected outcome is after executing the steps")

class TestCasesListModel(BaseModel):
    test_cases: List[TestCaseModel] = Field(description="List of 3 to 5 test case ideas")

def get_heuristic_fallback_cases(nodes_content: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Generate fallback test cases using deterministic heuristics if LLM is unavailable or fails.
    """
    test_cases = []
    for node in nodes_content:
        heading = node.get("heading", "Device Function")
        body_text = node.get("body_text", "")
        
        # Simple heuristic based on contents of the node
        if "error" in body_text.lower() or "code" in body_text.lower():
            test_cases.append({
                "name": f"Verify {heading} Error Handling",
                "steps": [
                    f"Simulate a fault condition described in the section: '{heading}'.",
                    "Observe the device display panel for appropriate error code.",
                    "Verify the device performs safety actions (e.g. deflation, warning sound)."
                ],
                "expected_result": "Correct error code is displayed and device aborts operation safely."
            })
        elif "pressure" in body_text.lower() or "cuff" in body_text.lower():
            test_cases.append({
                "name": f"Verify {heading} Pressure Thresholds",
                "steps": [
                    "Apply the cuff to a patient simulator.",
                    "Initiate the inflation sequence.",
                    "Monitor cuff pressure levels against the specifications."
                ],
                "expected_result": "Inflation behaves according to the designated pressure steps."
            })
        else:
            test_cases.append({
                "name": f"Verify {heading} Standard Operation",
                "steps": [
                    f"Perform steps related to standard device usage for: '{heading}'.",
                    "Verify the device state changes accordingly."
                ],
                "expected_result": "Device operates normally without errors."
            })
            
    # Make sure we have at least 3 test cases
    while len(test_cases) < 3:
        test_cases.append({
            "name": "Verify Device Power and Inactivity Shutoff",
            "steps": [
                "Power on the device.",
                "Leave the device idle without any user interaction for the auto-shutoff period."
            ],
            "expected_result": "Device automatically shuts off to conserve battery."
        })
        
    return test_cases[:5]  # limit to 5 cases

def generate_qa_test_cases(nodes_content: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Generate 3-5 QA test cases using Gemini API with Pydantic structured validation.
    If the API fails, falls back to heuristic generation.
    """
    # Reconstruct text context
    context_blocks = []
    for node in nodes_content:
        context_blocks.append(f"Section {node['logical_id']}: {node['heading']}\n{node['body_text']}")
    context_text = "\n\n".join(context_blocks)
    
    prompt = f"""
You are a Quality Assurance (QA) and regulatory engineer specialized in medical devices (specifically IEC 62304 and ISO 13485).
Your task is to analyze the following technical manual sections for a blood pressure monitor and generate 3 to 5 concrete, actionable, and repeatable QA test cases.

Technical Context:
{context_text}

For each test case:
1. Write a clear, descriptive name (e.g., "Verify Cuff Pressure Limit Deflation").
2. Detail step-by-step instructions. Steps must be specific, mentioning exact thresholds or bounds if specified in the text (e.g. 299 mmHg, 2 seconds, 60 seconds).
3. Specify a precise expected result that can be verified by a tester.

Return the result as a structured JSON object matching the requested schema.
"""

    # Check if Gemini configuration is available
    if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
        logger.warning("No API key configured for Gemini. Falling back to heuristic generation.")
        fallback_cases = get_heuristic_fallback_cases(nodes_content)
        return {
            "prompt": prompt,
            "raw_output": json.dumps({"test_cases": fallback_cases, "fallback_used": True}),
            "test_cases": fallback_cases
        }

    # Attempt LLM generation with 3 retries
    retries = 3
    for attempt in range(retries):
        try:
            # We will try 'gemini-2.5-flash' first, then fallback to 'gemini-1.5-flash'
            model_name = 'gemini-2.5-flash' if attempt < 2 else 'gemini-1.5-flash'
            model = genai.GenerativeModel(model_name)
            
            logger.info(f"Sending request to Gemini ({model_name}), attempt {attempt+1}/{retries}...")
            
            response = model.generate_content(
                prompt,
                generation_config=genai.types.GenerationConfig(
                    response_mime_type="application/json",
                    response_schema=TestCasesListModel,
                    temperature=0.2
                )
            )
            
            # Parse and validate the response
            data = json.loads(response.text)
            
            # Validate structure
            validated_cases = []
            for item in data.get("test_cases", []):
                case = TestCaseModel(**item)
                validated_cases.append(case.model_dump())
                
            if len(validated_cases) >= 3:
                logger.info("Successfully generated and validated test cases from LLM.")
                return {
                    "prompt": prompt,
                    "raw_output": response.text,
                    "test_cases": validated_cases
                }
            else:
                logger.warning("LLM returned fewer than 3 test cases, retrying...")
                
        except Exception as e:
            logger.error(f"Error during attempt {attempt+1}: {e}")
            if attempt == retries - 1:
                break
                
    # If all retries failed, fallback to heuristic
    logger.warning("All LLM generation attempts failed or returned malformed output. Using heuristic fallback.")
    fallback_cases = get_heuristic_fallback_cases(nodes_content)
    return {
        "prompt": prompt,
        "raw_output": json.dumps({"test_cases": fallback_cases, "error_fallback": True}),
        "test_cases": fallback_cases
    }
