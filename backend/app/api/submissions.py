"""报送盖章：与证明开具采用同一套办理规则。"""
from ..models import SubmissionRequest
from .document_requests import create_document_workflow

workflow = create_document_workflow(SubmissionRequest, kind="submission", label="报送盖章")
router = workflow.router
student_files = workflow.student_files
